"""Workflow → TLA+ 仕様（TLCで厳密検査するための出力）。

不変条件(invariant要求)は ENABLED を使った状態述語として出力する。
reach / cond_reach は弱公平性付きの時相論理プロパティとして出力する。
"""
from __future__ import annotations

from ..requirements import Requirement
from ..workflow import Workflow, parse_guard

AND, OR = "/\\", "\\/"
OR_J = " \\/ "


def _g(node) -> str:
    op = node[0]
    if op == "lit":
        return {"true": "TRUE", "false": "FALSE"}.get(node[1], node[1])
    if op == "not":
        return f"~({_g(node[1])})"
    sym = AND if op == "and" else OR
    return f"({_g(node[1])} {sym} {_g(node[2])})"


def to_tla(wf: Workflow, reqs: list[Requirement]) -> str:
    vs = list(wf.variables)
    allv = ["place", "done"] + vs
    L = [f"---- MODULE Workflow ----", "EXTENDS TLC", f"VARIABLES {', '.join(allv)}",
         f"vars == <<{', '.join(allv)}>>", "",
         "Init == /\\ place = \"" + wf.start + "\"", "        /\\ done = {}"]
    L += [f"        /\\ {v} = {'TRUE' if d.initial else 'FALSE'}" for v, d in wf.variables.items()]
    L.append("")
    names = []
    for t in wf.transitions:
        n = f"T_{t.id}"
        names.append(n)
        nd = [v for v, e in t.effects.items() if e == "nondet"]
        body = [f"/\\ place = \"{t.src}\"", f"/\\ {_g(parse_guard(t.guard))}", f"/\\ place' = \"{t.dst}\"",
                f"/\\ done' = done \\cup {{\"{t.task}\"}}"]
        for v in vs:
            e = t.effects.get(v)
            if e == "true":
                body.append(f"/\\ {v}' = TRUE")
            elif e == "false":
                body.append(f"/\\ {v}' = FALSE")
            elif e == "nondet":
                body.append(f"/\\ {v}' \\in BOOLEAN")
            else:
                body.append(f"/\\ UNCHANGED {v}")
        L.append(f"\\* task: {t.task}" + (f"  (nondet: {nd})" if nd else ""))
        L.append(f"{n} == " + "\n      ".join(body))
        L.append("")
    term = " \\/ ".join(f'place = "{x}"' for x in wf.terminals)
    L.append(f"Terminated == {term}")
    L.append("Next == " + OR_J.join(names) + " \\/ (Terminated /\\ UNCHANGED vars)")
    L.append("Spec == Init /\\ [][Next]_vars /\\ WF_vars(Next)")
    L.append("")
    L.append("NoDeadlock == Terminated \\/ ENABLED(" + " \\/ ".join(names) + ")")
    for r in reqs:
        f = r.formula
        if f.kind == "invariant":
            acts = [f"T_{t.id}" for t in wf.transitions if t.task == f.never]
            en = " \\/ ".join(f"ENABLED {a}" for a in acts) or "FALSE"
            cond = f.when_var or "TRUE"
            unless = f"~{f.unless_var}" if f.unless_var else "TRUE"
            L.append(f"\\* {r.id}: {r.text}")
            L.append(f"Inv_{r.id} == ~({cond} /\\ {unless} /\\ ({en}))")
        elif f.kind == "reach":
            L.append(f"\\* {r.id}: {r.text}")
            L.append(f"Prop_{r.id} == <>(\"{f.task}\" \\in done)")
        elif f.kind == "cond_reach":
            L.append(f"\\* {r.id}: {r.text}")
            L.append(f"Prop_{r.id} == [](({f.if_var}) => <>(\"{f.task}\" \\in done))")
    L.append("====")
    return "\n".join(L) + "\n"
