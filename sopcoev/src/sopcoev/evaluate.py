"""目的関数 L とハード制約。

L = αLcycle + βLcoverage + γLCQ + δLbehavior + λC(Oext) + μC(W) + ηLregression
採否は辞書式 (ハード違反数, L)。重大違反を他のスコアで相殺しない。
"""
from __future__ import annotations

from dataclasses import dataclass, field

from pydantic import BaseModel

from .ir import SOPIR
from .modelcheck import Violation, verify
from .ontology import Ontology
from .requirements import CompetencyQuestion, Requirement
from .workflow import Workflow

HARD_KINDS = {"structure", "deadlock", "no_completion"}


class Weights(BaseModel):
    alpha_cycle: float = 0.0  # Lcycleは独立judgeエージェントの判定キャッシュがある場合のみ有効化
    beta_coverage: float = 1.0
    gamma_cq: float = 1.0
    delta_behavior: float = 1.0
    lambda_onto: float = 0.02
    mu_wf: float = 0.005
    eta_regression: float = 1.0


@dataclass
class RegressionCase:
    name: str
    ir: SOPIR
    workflow: Workflow
    requirements: list[Requirement]
    baseline_unresolved: int


@dataclass
class Evaluation:
    hard: list[str]
    loss: float
    terms: dict[str, float]
    violations: list[Violation]
    unresolved: list[str]
    cq_failed: list[str]
    notes: list[str] = field(default_factory=list)

    @property
    def key(self) -> tuple[int, float]:
        return (len(self.hard), self.loss)

    def as_dict(self) -> dict:
        return {"hard_violations": self.hard, "n_hard": len(self.hard), "loss": round(self.loss, 6),
                "terms": {k: round(v, 6) for k, v in self.terms.items()},
                "violations": [v.as_dict() for v in self.violations],
                "unresolved_concepts": self.unresolved, "cq_failed": self.cq_failed, "notes": self.notes}


def concept_refs(ir: SOPIR, wf: Workflow, reqs: list[Requirement]) -> list[str]:
    refs = set(ir.concept_refs())
    for t in wf.tasks.values():
        refs.update([t.role, *t.inputs, *t.outputs] + ([t.concept] if t.concept else []))
    refs.update(v.concept for v in wf.variables.values() if v.concept)
    for r in reqs:
        refs.update(r.formula.concepts)
    return sorted(refs)


def unresolved_refs(onto: Ontology, refs: list[str]) -> list[str]:
    return [r for r in refs if onto.resolve(r) is None]


def answer_cq(cq: CompetencyQuestion, onto: Ontology, wf: Workflow) -> bool:
    a = cq.args
    if cq.ask == "concept_exists":
        return onto.resolve(a[0]) is not None
    if cq.ask == "subclass_of":
        x, y = onto.resolve(a[0]), onto.resolve(a[1])
        return bool(x and y and (x == y or y in onto.ancestors(x)))
    task = wf.tasks.get(a[0])
    if task is None:
        return False
    if cq.ask == "task_role":
        r1, r2 = onto.resolve(task.role), onto.resolve(a[1])
        return bool(r1 and r1 == r2)
    if cq.ask == "task_output":
        o = onto.resolve(a[1])
        return any(onto.resolve(x) == o for x in task.outputs) if o else False
    return False


def evaluate(onto: Ontology, baseline: Ontology, wf: Workflow, ir: SOPIR, sop_text: str,
             reqs: list[Requirement], cqs: list[CompetencyQuestion], w: Weights,
             cycle_score: float | None = None, regression: list[RegressionCase] = ()) -> Evaluation:
    hard: list[str] = []
    hard += [f"Consistent: {e}" for e in onto.consistency_errors()]
    hard += [f"Preserve: {e}" for e in onto.preserve_errors(baseline)]

    vio = verify(wf, reqs)
    for v in vio:
        if v.kind in HARD_KINDS or (v.kind in ("requirement", "evidence") and v.critical):
            hard.append(f"{v.kind}: {v.message}")

    refs = concept_refs(ir, wf, reqs)
    unres = unresolved_refs(onto, refs)
    ungrounded = ir.ungrounded(sop_text)
    l_cov = (len(unres) + len(ungrounded)) / max(1, len(refs) + len(ir.elements))

    cq_failed = [c.id for c in cqs if not answer_cq(c, onto, wf)]
    l_cq = len(cq_failed) / max(1, len(cqs))

    soft = [v for v in vio if v.kind not in HARD_KINDS and not v.critical]
    l_beh = len(soft) / max(1, len(reqs))

    l_reg = 0.0
    for case in regression:
        u = len(unresolved_refs(onto, concept_refs(case.ir, case.workflow, case.requirements)))
        l_reg += max(0, u - case.baseline_unresolved)
        crit = [v for v in verify(case.workflow, case.requirements) if v.critical]
        hard += [f"Regression[{case.name}]: {v.message}" for v in crit]
    l_reg /= max(1, len(regression))

    notes = []
    if w.alpha_cycle > 0 and cycle_score is None:
        notes.append("cycle judgment missing")
    terms = {
        "cycle": w.alpha_cycle * (cycle_score if cycle_score is not None else 0.0),
        "coverage": w.beta_coverage * l_cov,
        "cq": w.gamma_cq * l_cq,
        "behavior": w.delta_behavior * l_beh,
        "onto_cost": w.lambda_onto * onto.extension_cost(),
        "wf_cost": w.mu_wf * wf.complexity(),
        "regression": w.eta_regression * l_reg,
    }
    if ungrounded:
        notes.append(f"原文に根拠のないIR要素: {ungrounded}")
    return Evaluation(hard, sum(terms.values()), terms, vio, unres, cq_failed, notes)
