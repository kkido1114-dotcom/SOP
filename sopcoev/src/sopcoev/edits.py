"""候補編集（LLMエージェントが提案、適用はここで決定的に行う）。"""
from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel

from .ontology import Module, OClass, OProperty
from .workflow import Task, Transition, Variable, Workflow

ONTO_OPS = {"add_class", "add_synonym", "add_property", "remove_class", "set_parents"}
WF_OPS = {"add_task", "update_task", "add_variable", "add_transition", "remove_transition",
          "set_guard", "set_dst", "set_effects", "add_terminal"}


class Edit(BaseModel):
    op: str
    args: dict[str, Any]


class Candidate(BaseModel):
    id: str
    target: Literal["ontology", "workflow", "both"]
    rationale: str
    addresses: list[str] = []  # 対応する違反の req_id / kind
    ops: list[Edit]


def apply_ontology(ext: Module, ops: list[Edit]) -> Module:
    m = ext.model_copy(deep=True)
    for e in ops:
        a = e.args
        if e.op == "add_class":
            if a["id"] in m.classes:
                raise ValueError(f"既存クラス: {a['id']}")
            m.classes[a["id"]] = OClass(**{k: v for k, v in a.items() if k != "id"})
        elif e.op == "add_synonym":
            if a["id"] in m.classes:
                m.classes[a["id"]].synonyms.append(a["synonym"])
            else:  # 標準概念への同義語は拡張層のaliasesに置く（標準層は不変）
                m.aliases[a["synonym"]] = a["id"]
        elif e.op == "add_property":
            m.properties[a["id"]] = OProperty(**{k: v for k, v in a.items() if k != "id"})
        elif e.op == "remove_class":
            m.classes.pop(a["id"])
        elif e.op == "set_parents":
            m.classes[a["id"]].parents = list(a["parents"])
        elif e.op in WF_OPS:
            continue
        else:
            raise ValueError(f"未知の操作: {e.op}")
    return m


def apply_workflow(wf: Workflow, ops: list[Edit]) -> Workflow:
    w = wf.model_copy(deep=True)
    by_id = lambda tid: next(t for t in w.transitions if t.id == tid)  # noqa: E731
    for e in ops:
        a = e.args
        if e.op == "add_task":
            w.tasks[a["name"]] = Task(**{k: v for k, v in a.items() if k != "name"})
        elif e.op == "update_task":
            w.tasks[a["name"]] = w.tasks[a["name"]].model_copy(update=a.get("fields", {}))
        elif e.op == "add_variable":
            w.variables[a["name"]] = Variable(**{k: v for k, v in a.items() if k != "name"})
        elif e.op == "add_transition":
            w.transitions.append(Transition(**a))
        elif e.op == "remove_transition":
            w.transitions = [t for t in w.transitions if t.id != a["id"]]
        elif e.op == "set_guard":
            by_id(a["id"]).guard = a["guard"]
        elif e.op == "set_dst":
            by_id(a["id"]).dst = a["dst"]
        elif e.op == "add_terminal":
            if a["state"] not in w.terminals:
                w.terminals.append(a["state"])
        elif e.op == "set_effects":
            by_id(a["id"]).effects = a["effects"]
        elif e.op in ONTO_OPS:
            continue
        else:
            raise ValueError(f"未知の操作: {e.op}")
    return w
