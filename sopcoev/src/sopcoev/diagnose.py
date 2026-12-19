"""反例診断：違反ごとに修正対象（workflow / ontology / input）を決める。

辞書式の修正順序：
  1. workflow  … 既存Ontologyで表現できるならWFのみ修正
  2. ontology  … 概念が解決できずWF編集では表現不能な場合のみ保守的拡張
  3. input     … SOPの曖昧性・抽出漏れ・根拠なし要求。固定要求は自動改変せず専門家へ
"""
from __future__ import annotations

from dataclasses import asdict, dataclass

from .evaluate import Evaluation
from .ontology import Ontology, _norm
from .requirements import Requirement
from .workflow import Workflow

PRIORITY = {"workflow": 1, "ontology": 2, "input": 3}


@dataclass
class Diagnosis:
    target: str
    ref: str
    reason: str
    hint: str
    critical: bool
    priority: int = 0

    def __post_init__(self):
        self.priority = PRIORITY[self.target]


def _near(onto: Ontology, term: str, k: int = 3) -> list[str]:
    """語彙が近い既存概念（同義語登録の候補）。"""
    t = set(_tokens(term))
    scored = []
    for cid, c in onto.all_classes().items():
        s = len(t & set(_tokens(c.label) + _tokens(cid)))
        if s:
            scored.append((s, cid))
    return [c for _, c in sorted(scored, reverse=True)[:k]]


def _tokens(s: str) -> list[str]:
    import re
    parts = re.findall(r"[A-Z]?[a-z]+|[A-Z]+(?![a-z])|\d+", s.split(":")[-1])
    return [_norm(p) for p in parts if len(p) > 1]


def diagnose(ev: Evaluation, onto: Ontology, wf: Workflow, reqs: list[Requirement]) -> list[Diagnosis]:
    rmap = {r.id: r for r in reqs}
    out: list[Diagnosis] = []
    for v in ev.violations:
        if v.req_id and v.req_id in rmap:
            r = rmap[v.req_id]
            f = r.formula
            missing = [c for c in f.concepts if onto.resolve(c) is None]
            if r.review == "draft" and r.sop_evidence is None:
                out.append(Diagnosis("input", r.id, "原文根拠のない未確認要求", "専門家に確認（固定要求は自動改変しない）", v.critical))
            elif missing:
                out.append(Diagnosis("ontology", r.id, f"要求の前提概念が未解決: {missing}",
                                     f"近い既存概念 {[_near(onto, m) for m in missing]} を確認し、同義語登録→サブクラス追加の順で最小拡張",
                                     v.critical))
            elif f.kind == "invariant":
                ts = [t.id for t in wf.transitions if t.task == f.never]
                hint = f"{ts} のガードに 'not {f.when_var} or {f.unless_var}' を満たす条件を追加"
                if f.unless_var not in wf.variables:
                    hint += f"。変数 {f.unless_var} と、それを真にするタスク（承認等）が必要"
                out.append(Diagnosis("workflow", r.id, v.message, hint, v.critical))
            elif f.kind in ("reach", "cond_reach"):
                exists = f.task in wf.tasks
                out.append(Diagnosis("workflow", r.id, v.message,
                                     (f"{f.task} を該当経路に挿入" if exists else f"タスク {f.task} を追加し経路に挿入")
                                     + (f"（{f.if_var} 成立後）" if f.if_var else ""), v.critical))
            else:
                out.append(Diagnosis("workflow", r.id, v.message, f"{f.task} の outputs に {f.output} を追加", v.critical))
        else:
            out.append(Diagnosis("workflow", v.kind, v.message, "遷移・終端・ガードを修正", v.critical))
    for u in ev.unresolved:
        near = _near(onto, u)
        out.append(Diagnosis("ontology", u, "概念が標準層・拡張層で解決できない",
                             f"近い既存概念: {near}。同一なら add_synonym、より具体的なら add_class(parents=[...])",
                             False))
    for n in ev.notes:
        if n.startswith("原文に根拠のない"):
            out.append(Diagnosis("input", "IR", n, "IR抽出をやり直す（推測で確定しない）", False))
    return sorted(out, key=lambda d: (not d.critical, d.priority))


def as_dicts(ds: list[Diagnosis]) -> list[dict]:
    return [asdict(d) for d in ds]
