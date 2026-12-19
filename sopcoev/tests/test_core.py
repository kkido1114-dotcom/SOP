import json
import shutil
from pathlib import Path

import pytest
import yaml

from sopcoev.cli import main
from sopcoev.crosscheck import crosscheck
from sopcoev.modelcheck import verify
from sopcoev.ontology import Ontology
from sopcoev.requirements import RequirementSet
from sopcoev.run import Run
from sopcoev.workflow import Workflow, eval_guard, parse_guard

ROOT = Path(__file__).resolve().parents[1]
EX = ROOT / "examples" / "do_deviation"
ORDER = ["c01_ontology_vocab", "c03_redundant_class", "c02_ontology_qa_approval",
         "c04_workflow_qa_gate", "c05_workflow_rationale"]


def reqs():
    return RequirementSet(**yaml.safe_load((EX / "requirements.yaml").read_text(encoding="utf-8"))).requirements


@pytest.fixture
def run(tmp_path):
    case = tmp_path / "examples" / "do_deviation"
    shutil.copytree(EX, case)
    shutil.copytree(ROOT / "ontology", tmp_path / "ontology")
    assert main(["init", "--config", str(case / "config.yaml"), "--run", str(tmp_path / "run")]) == 0
    return Run(tmp_path / "run"), case


def test_guard_parser():
    g = parse_guard("not a or (b and c)")
    assert eval_guard(g, {"a": True, "b": True, "c": True})
    assert not eval_guard(g, {"a": True, "b": False, "c": True})
    with pytest.raises(ValueError):
        parse_guard("a and")
    with pytest.raises(ValueError):
        parse_guard("__import__('os')")


def test_initial_workflow_has_counterexamples():
    wf = Workflow.load(EX / "workflow_v0.yaml")
    ids = {v.req_id for v in verify(wf, reqs()) if v.critical}
    assert ids == {"R03", "R04"}
    r04 = next(v for v in verify(wf, reqs()) if v.req_id == "R04")
    assert [s.task for s in r04.trace] == ["RecordDeviation", "AssessImpact", "AdvanceProcess"]


def test_demo_converges_and_rejects_bad_candidates(run):
    r, case = run
    decisions = {c: r.propose(case / "candidates" / f"{c}.json")["decision"] for c in ORDER}
    assert decisions == {"c01_ontology_vocab": "accepted", "c03_redundant_class": "rejected",
                         "c02_ontology_qa_approval": "accepted", "c04_workflow_qa_gate": "accepted",
                         "c05_workflow_rationale": "accepted"}
    rep = r.report()
    assert rep["converged"] and rep["n_hard"] == 0 and not rep["violations"]
    # 同じ候補の再適用（重複定義）はハード違反増加で棄却
    assert r.propose(case / "candidates" / "c04_workflow_qa_gate.json")["decision"] == "rejected"


def test_monotone_history(run):
    r, case = run
    for c in ORDER:
        r.propose(case / "candidates" / f"{c}.json")
    acc = [h for h in r.history() if h["decision"] == "accepted"]
    for h in acc:
        o, n = h["old"], h["new"]
        assert n["n_hard"] < o["n_hard"] or n["loss"] <= o["loss"] - r.cfg.epsilon


def test_freeze_detects_requirement_change(run):
    r, case = run
    p = case / "requirements.yaml"
    p.write_text(p.read_text(encoding="utf-8").replace("priority: critical", "priority: normal", 1), encoding="utf-8")
    with pytest.raises(RuntimeError, match="凍結違反"):
        r.report()


def test_preserve_detects_standard_tampering():
    paths = [ROOT / "ontology/standard/stub_core.yaml", ROOT / "ontology/standard/stub_cmc.yaml",
             EX / "ontology_ext_v0.yaml"]
    base = Ontology.load(paths)
    cur = Ontology.load(paths)
    cur.modules[1].classes["cmc:Recipe"].parents = ["core:Record"]
    assert any("改変" in e for e in cur.preserve_errors(base))
    cur2 = Ontology.load(paths)
    cur2.extension().classes["core:Record"] = cur2.modules[0].classes["core:Record"]
    assert any("再定義" in e for e in cur2.preserve_errors(base))


def test_consistency_detects_disjointness():
    paths = [ROOT / "ontology/standard/stub_core.yaml", ROOT / "ontology/standard/stub_cmc.yaml",
             EX / "ontology_ext_v0.yaml"]
    o = Ontology.load(paths)
    from sopcoev.ontology import OClass
    o.extension().classes["ext:Bad"] = OClass(label="Bad", parents=["core:Process", "core:Record"])
    assert any("非交差" in e for e in o.consistency_errors())


def test_crosscheck_flags_uncovered_exception():
    res = crosscheck(EX / "sop.md", EX / "ir.json", EX / "requirements.yaml")
    assert any(s.startswith("§3.5") for s in res["risky_sentences_uncovered"])
    assert not res["ir_ungrounded"]


def test_tla_export(run):
    r, case = run
    for c in ORDER:
        r.propose(case / "candidates" / f"{c}.json")
    from sopcoev.adapters.tla import to_tla
    spec = to_tla(r.load_current()[1], r.load_inputs()[1])
    assert "Inv_R04 ==" in spec and "Prop_R03 ==" in spec and spec.strip().endswith("====")


def test_pending_judgment_when_cycle_enabled(tmp_path):
    case = tmp_path / "examples" / "do_deviation"
    shutil.copytree(EX, case)
    shutil.copytree(ROOT / "ontology", tmp_path / "ontology")
    cfg = yaml.safe_load((case / "config.yaml").read_text(encoding="utf-8"))
    cfg["weights"]["alpha_cycle"] = 1.0
    (case / "config.yaml").write_text(yaml.safe_dump(cfg), encoding="utf-8")
    main(["init", "--config", str(case / "config.yaml"), "--run", str(tmp_path / "run")])
    r = Run(tmp_path / "run")
    res = r.propose(case / "candidates" / "c01_ontology_vocab.json")
    assert res["decision"] == "pending_judgment"
    r.record_cycle(res["state_digest"], 0.4)
    with pytest.raises(RuntimeError):
        r.record_cycle(res["state_digest"], 0.1)
    assert r.propose(case / "candidates" / "c01_ontology_vocab.json")["decision"] == "accepted"


def test_r06_after_qa_rejection_requires_hold(run):
    """R06（§3.5）：QA未承認の後に HoldProcess を経ない経路を反例として検出する。"""
    r, case = run
    for c in ORDER:
        r.propose(case / "candidates" / f"{c}.json")
    reqs6 = RequirementSet(**yaml.safe_load((EX / "requirements_r06.yaml").read_text(encoding="utf-8"))).requirements
    r06 = [x for x in reqs6 if x.id == "R06"]
    wf = Workflow.load(r.root / "current" / "workflow.yaml")
    assert not [v for v in verify(wf, r06) if v.req_id == "R06"]
    bad = wf.model_copy(deep=True)
    for t in bad.transitions:
        if t.id == "t7":
            t.task = "AdvanceProcess"
            t.dst = "done"
    vio = [v for v in verify(bad, r06) if v.req_id == "R06"]
    assert vio and vio[0].critical
    assert [s.task for s in vio[0].trace][-2:] == ["QAReview", "AdvanceProcess"]
