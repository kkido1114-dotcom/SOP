"""明示状態モデル検査（Workflow × 変数の有限遷移系）。

POCの規模では明示探索で十分。大規模化時は adapters/tla.py でTLA+へ出力しTLCで検査する。
"""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from itertools import product

from .requirements import Requirement
from .workflow import Workflow, eval_guard, parse_guard

State = tuple[str, frozenset]  # (place, 真の変数集合)


@dataclass
class Step:
    transition: str
    task: str
    place: str
    true_vars: list[str]


@dataclass
class Violation:
    kind: str  # requirement | deadlock | livelock | no_completion | dead_transition | evidence
    req_id: str | None
    message: str
    trace: list[Step] = field(default_factory=list)
    critical: bool = False

    def as_dict(self) -> dict:
        return {"kind": self.kind, "req_id": self.req_id, "message": self.message, "critical": self.critical,
                "trace": [s.__dict__ for s in self.trace]}


class TransitionSystem:
    def __init__(self, wf: Workflow):
        self.wf = wf
        self.guards = {t.id: parse_guard(t.guard) for t in wf.transitions}
        init = frozenset(v for v, d in wf.variables.items() if d.initial)
        self.init: State = (wf.start, init)

    def env(self, s: State) -> dict[str, bool]:
        return {v: (v in s[1]) for v in self.wf.variables}

    def successors(self, s: State):
        place, tv = s
        env = self.env(s)
        for t in self.wf.transitions:
            if t.src != place or not eval_guard(self.guards[t.id], env):
                continue
            nd = [v for v, e in t.effects.items() if e == "nondet"]
            for choice in product([False, True], repeat=len(nd)):
                new = set(tv)
                for v, e in t.effects.items():
                    if e == "true":
                        new.add(v)
                    elif e == "false":
                        new.discard(v)
                for v, val in zip(nd, choice):
                    (new.add if val else new.discard)(v)
                yield t, (t.dst, frozenset(new))

    def reachable(self) -> tuple[set[State], dict[State, tuple[State, object]]]:
        seen, parent = {self.init}, {}
        q = deque([self.init])
        while q:
            s = q.popleft()
            for t, n in self.successors(s):
                if n not in seen:
                    seen.add(n)
                    parent[n] = (s, t)
                    q.append(n)
        return seen, parent


def _trace(parent, s, extra=None) -> list[Step]:
    steps = []
    while s in parent:
        prev, t = parent[s]
        steps.append(Step(t.id, t.task, s[0], sorted(s[1])))
        s = prev
    steps.reverse()
    if extra:
        steps.append(extra)
    return steps


def check_soundness(ts: TransitionSystem) -> list[Violation]:
    wf = ts.wf
    seen, parent = ts.reachable()
    out: list[Violation] = []
    succ = {s: [n for _, n in ts.successors(s)] for s in seen}
    for s in seen:
        if s[0] not in wf.terminals and not succ[s]:
            out.append(Violation("deadlock", None, f"デッドロック: {s[0]} {sorted(s[1])}", _trace(parent, s), True))
    # option to complete：逆向き到達で終端に届かない状態
    rev: dict[State, list[State]] = {s: [] for s in seen}
    for s, ns in succ.items():
        for n in ns:
            rev[n].append(s)
    good = {s for s in seen if s[0] in wf.terminals}
    q = deque(good)
    while q:
        for p in rev[q.popleft()]:
            if p not in good:
                good.add(p)
                q.append(p)
    for s in seen - good:
        if s[0] not in wf.terminals and succ[s]:
            out.append(Violation("no_completion", None, f"終端に到達不能: {s[0]} {sorted(s[1])}", _trace(parent, s), True))
    fired = {t.id for s in seen for t, _ in ts.successors(s)}
    for t in wf.transitions:
        if t.id not in fired:
            out.append(Violation("dead_transition", None, f"一度も発火しない遷移: {t.id}"))
    return out


def check_requirement(ts: TransitionSystem, r: Requirement) -> Violation | None:
    f, wf = r.formula, ts.wf
    crit = r.priority == "critical"
    if f.kind == "evidence":
        task = wf.tasks.get(f.task or "")
        if task is None or f.output not in task.outputs:
            return Violation("evidence", r.id, f"{r.id}: {f.task} の出力に {f.output} がない", critical=crit)
        return None
    if f.kind == "invariant":
        seen, parent = ts.reachable()
        for s in seen:
            env = ts.env(s)
            if not env.get(f.when_var, True if f.when_var is None else False):
                continue
            if f.unless_var and env.get(f.unless_var, False):
                continue
            for t, n in ts.successors(s):
                if t.task == f.never:
                    return Violation("requirement", r.id,
                                     f"{r.id}: {f.when_var}={True} ∧ {f.unless_var}={False} で {f.never} が実行可能",
                                     _trace(parent, s, Step(t.id, t.task, n[0], sorted(n[1]))), crit)
        return None
    # reach / cond_reach：フラグ付き拡張状態で「未充足のまま終端・停止・循環」を探す
    def flag_after(flag: bool, s: State, t, n: State) -> bool:
        if t.task == f.task:
            return False
        if f.kind == "cond_reach" and f.after:
            # タスク after の実行直後に unless_var が偽なら義務を発生させる
            if t.task == f.after and not (f.unless_var and f.unless_var in n[1]):
                return True
            return flag
        # 立ち上がり（偽→真）でのみ義務を発生させる
        if f.kind == "cond_reach" and f.if_var not in s[1] and f.if_var in n[1]:
            return True
        return flag

    start_flag = f.kind == "reach" or (f.kind == "cond_reach" and not f.after and f.if_var in ts.init[1])
    init = (ts.init, start_flag)
    seen, parent = {init}, {}
    q = deque([init])
    while q:
        cur = q.popleft()
        s, flag = cur
        succ = list(ts.successors(s))
        if flag and (s[0] in wf.terminals or not succ):
            return Violation("requirement", r.id, f"{r.id}: {f.task} を実行せずに {s[0]} で終了する経路",
                             _trace_flag(parent, cur), crit)
        for t, n in succ:
            nf = flag_after(flag, s, t, n)
            nxt = (n, nf)
            if nxt not in seen:
                seen.add(nxt)
                parent[nxt] = (cur, t)
                q.append(nxt)
    return None


def _trace_flag(parent, cur) -> list[Step]:
    steps = []
    while cur in parent:
        prev, t = parent[cur]
        steps.append(Step(t.id, t.task, cur[0][0], sorted(cur[0][1])))
        cur = prev
    return list(reversed(steps))


def verify(wf: Workflow, reqs: list[Requirement]) -> list[Violation]:
    errs = wf.structural_errors()
    if errs:
        return [Violation("structure", None, e, critical=True) for e in errs]
    ts = TransitionSystem(wf)
    out = check_soundness(ts)
    for r in reqs:
        v = check_requirement(ts, r)
        if v:
            out.append(v)
    return out
