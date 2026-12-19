"""探索コントローラ：凍結・評価・候補の採否・履歴。

採否規則（辞書式）：
  hard_new < hard_old                         → 採用
  hard_new == hard_old かつ L_new ≤ L_old − ε → 採用
  それ以外                                     → 棄却
各フェーズ（ハード違反数一定）で L ≥ 0 かつ ε 減少を要求するため、採用回数は有限
（フェーズ数 ≤ hard_0 + 1、各フェーズ ≤ floor(L_phase/ε)）。加えて探索予算で上限を設ける。
収束は内部指標の安定であり、SOPの正しさを保証しない。
"""
from __future__ import annotations

import hashlib
import json
import shutil
import time
from pathlib import Path

import yaml
from pydantic import BaseModel

from . import EVALUATOR_VERSION
from .diagnose import as_dicts, diagnose
from .edits import Candidate, apply_ontology, apply_workflow
from .evaluate import Evaluation, RegressionCase, Weights, concept_refs, evaluate, unresolved_refs
from .ir import SOPIR
from .ontology import Module, Ontology
from .requirements import CompetencyQuestion, RequirementSet
from .workflow import Workflow


class RegressionSpec(BaseModel):
    name: str
    ir: str
    workflow: str
    requirements: str


class RunConfig(BaseModel):
    sop: str
    ir: str
    requirements: str
    cqs: str
    standard: list[str]
    extension: str
    workflow: str
    weights: Weights = Weights()
    epsilon: float = 0.005
    max_proposals: int = 200
    regression: list[RegressionSpec] = []


def _sha(p: Path) -> str:
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


class Run:
    def __init__(self, root: Path):
        self.root = Path(root)
        self.cfg = RunConfig(**yaml.safe_load((self.root / "config.yaml").read_text(encoding="utf-8")))

    # ---------- パス ----------
    def p(self, rel: str) -> Path:
        q = Path(rel)
        return q if q.is_absolute() else (self.root / q).resolve()

    @property
    def cur_ext(self) -> Path:
        return self.root / "current" / "ontology_ext.yaml"

    @property
    def cur_wf(self) -> Path:
        return self.root / "current" / "workflow.yaml"

    # ---------- 初期化 ----------
    @classmethod
    def init(cls, root: Path, cfg: dict) -> "Run":
        root = Path(root)
        (root / "current").mkdir(parents=True, exist_ok=True)
        (root / "candidates").mkdir(exist_ok=True)
        (root / "reports").mkdir(exist_ok=True)
        (root / "config.yaml").write_text(yaml.safe_dump(cfg, allow_unicode=True, sort_keys=False), encoding="utf-8")
        run = cls(root)
        shutil.copy(run.p(run.cfg.extension), run.cur_ext)
        shutil.copy(run.p(run.cfg.workflow), run.cur_wf)
        (root / "freeze.json").write_text(json.dumps(run._fingerprint(), indent=2), encoding="utf-8")
        (root / "history.jsonl").write_text("", encoding="utf-8")
        return run

    def _fingerprint(self) -> dict:
        c = self.cfg
        fp = {"evaluator_version": EVALUATOR_VERSION,
              "sop": _sha(self.p(c.sop)), "requirements": _sha(self.p(c.requirements)),
              "cqs": _sha(self.p(c.cqs)), "ir": _sha(self.p(c.ir)),
              "standard": {s: _sha(self.p(s)) for s in c.standard},
              "weights": c.weights.model_dump(), "epsilon": c.epsilon,
              "regression": {r.name: [_sha(self.p(x)) for x in (r.ir, r.workflow, r.requirements)] for r in c.regression}}
        return fp

    def check_freeze(self) -> None:
        saved = json.loads((self.root / "freeze.json").read_text(encoding="utf-8"))
        now = self._fingerprint()
        diff = [k for k in now if now[k] != saved.get(k)]
        if diff:
            raise RuntimeError(f"凍結違反：{diff} が変更されています。Lが反復間で同一関数でなくなるため停止します。"
                               "要求・CQ・評価器の変更は新しいrunとして開始してください。")

    # ---------- 読み込み ----------
    def load_inputs(self):
        c = self.cfg
        ir = SOPIR(**json.loads(self.p(c.ir).read_text(encoding="utf-8")))
        reqs = RequirementSet(**yaml.safe_load(self.p(c.requirements).read_text(encoding="utf-8"))).requirements
        cqs = [CompetencyQuestion(**q) for q in yaml.safe_load(self.p(c.cqs).read_text(encoding="utf-8"))["cqs"]]
        sop = self.p(c.sop).read_text(encoding="utf-8")
        baseline = Ontology.load([self.p(s) for s in c.standard] + [self.p(c.extension)])
        return ir, reqs, cqs, sop, baseline

    def load_current(self) -> tuple[Ontology, Workflow]:
        onto = Ontology.load([self.p(s) for s in self.cfg.standard] + [self.cur_ext])
        return onto, Workflow.load(self.cur_wf)

    def regression_cases(self, baseline: Ontology) -> list[RegressionCase]:
        out = []
        for r in self.cfg.regression:
            ir = SOPIR(**json.loads(self.p(r.ir).read_text(encoding="utf-8")))
            wf = Workflow.load(self.p(r.workflow))
            reqs = RequirementSet(**yaml.safe_load(self.p(r.requirements).read_text(encoding="utf-8"))).requirements
            base = len(unresolved_refs(baseline, concept_refs(ir, wf, reqs)))
            out.append(RegressionCase(r.name, ir, wf, reqs, base))
        return out

    # ---------- Lcycle判定キャッシュ ----------
    def state_digest(self, onto: Ontology, wf: Workflow) -> str:
        return hashlib.sha256((onto.extension().digest() + wf.digest()).encode()).hexdigest()[:16]

    def cycle_cache(self) -> dict:
        p = self.root / "reports" / "cycle_cache.json"
        return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}

    def record_cycle(self, digest: str, score: float, notes: str = "") -> None:
        cache = self.cycle_cache()
        if digest in cache:
            raise RuntimeError("判定は一度だけ記録（キャッシュ固定）。上書きはLを変えるため禁止")
        cache[digest] = {"score": score, "notes": notes, "t": time.time()}
        (self.root / "reports" / "cycle_cache.json").write_text(json.dumps(cache, indent=2, ensure_ascii=False), encoding="utf-8")

    # ---------- 評価 ----------
    def evaluate_state(self, onto: Ontology, wf: Workflow) -> Evaluation:
        ir, reqs, cqs, sop, baseline = self.load_inputs()
        cyc = self.cycle_cache().get(self.state_digest(onto, wf), {}).get("score")
        return evaluate(onto, baseline, wf, ir, sop, reqs, cqs, self.cfg.weights, cyc, self.regression_cases(baseline))

    def report(self) -> dict:
        self.check_freeze()
        onto, wf = self.load_current()
        ev = self.evaluate_state(onto, wf)
        _, reqs, *_ = self.load_inputs()
        rep = {"state_digest": self.state_digest(onto, wf), **ev.as_dict(),
               "diagnosis": as_dicts(diagnose(ev, onto, wf, reqs)),
               "converged": self._converged(ev), "budget": self.budget()}
        (self.root / "reports" / "latest.json").write_text(json.dumps(rep, indent=2, ensure_ascii=False), encoding="utf-8")
        return rep

    def _converged(self, ev: Evaluation) -> bool:
        crit = [v for v in ev.violations if v.critical]
        return not ev.hard and not crit and not ev.unresolved and not ev.cq_failed

    def history(self) -> list[dict]:
        p = self.root / "history.jsonl"
        return [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines() if x.strip()]

    def budget(self) -> dict:
        h = self.history()
        return {"proposals": len(h), "accepted": sum(1 for x in h if x["decision"] == "accepted"),
                "max_proposals": self.cfg.max_proposals, "epsilon": self.cfg.epsilon}

    # ---------- 候補の採否 ----------
    def propose(self, cand_path: Path) -> dict:
        self.check_freeze()
        b = self.budget()
        if b["proposals"] >= self.cfg.max_proposals:
            return {"decision": "budget_exceeded", "message": "探索予算超過：要レビュー"}
        cand = Candidate(**json.loads(Path(cand_path).read_text(encoding="utf-8")))
        onto, wf = self.load_current()
        old = self.evaluate_state(onto, wf)
        try:
            new_ext = apply_ontology(onto.extension(), cand.ops)
            new_wf = apply_workflow(wf, cand.ops)
        except Exception as e:  # 適用不能な編集は棄却
            return self._log(cand, "rejected", old, None, f"適用エラー: {e}")
        new_onto = Ontology(modules=[m for m in onto.modules if m.frozen] + [new_ext])
        if self.cfg.weights.alpha_cycle > 0 and self.state_digest(new_onto, new_wf) not in self.cycle_cache():
            return {"decision": "pending_judgment", "state_digest": self.state_digest(new_onto, new_wf),
                    "message": "cycle-judgeエージェントの判定が必要（`sopcoev judge`で記録後に再提案）",
                    "backgen_input": self._stage(cand, new_onto, new_wf)}
        new = self.evaluate_state(new_onto, new_wf)
        (oh, ol), (nh, nl) = old.key, new.key
        if nh < oh or (nh == oh and nl <= ol - self.cfg.epsilon):
            self.cur_ext.write_text(yaml.safe_dump(new_ext.model_dump(), allow_unicode=True, sort_keys=False), encoding="utf-8")
            new_wf.dump(self.cur_wf)
            return self._log(cand, "accepted", old, new, "")
        why = "ハード違反が増加" if nh > oh else f"改善量不足 ΔL={ol - nl:.4f} < ε={self.cfg.epsilon}"
        return self._log(cand, "rejected", old, new, why)

    def _stage(self, cand: Candidate, onto: Ontology, wf: Workflow) -> str:
        d = self.root / "candidates" / f"_staged_{cand.id}"
        d.mkdir(parents=True, exist_ok=True)
        (d / "ontology_ext.ttl").write_text(onto.to_turtle(), encoding="utf-8")
        wf.dump(d / "workflow.yaml")
        return str(d)

    def _log(self, cand: Candidate, decision: str, old: Evaluation, new: Evaluation | None, why: str) -> dict:
        rec = {"t": time.time(), "candidate": cand.id, "target": cand.target, "decision": decision, "why": why,
               "rationale": cand.rationale, "addresses": cand.addresses,
               "old": {"n_hard": len(old.hard), "loss": round(old.loss, 6)},
               "new": None if new is None else {"n_hard": len(new.hard), "loss": round(new.loss, 6), "terms": new.as_dict()["terms"]}}
        with (self.root / "history.jsonl").open("a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
        return rec
