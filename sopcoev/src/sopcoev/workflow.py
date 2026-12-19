"""Workflow DSL：状態・タスク付き遷移・ガード・効果。

ガード式は and / or / not / 括弧 / 変数名のみ（evalは使わない）。
効果は変数に true / false / nondet（環境の非決定的選択）を代入する。
"""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, Field


class Task(BaseModel):
    role: str
    inputs: list[str] = []
    outputs: list[str] = []
    concept: str | None = None
    evidence: str | None = Field(default=None, description="IR要素ID")


class Transition(BaseModel):
    id: str
    src: str
    task: str
    dst: str
    guard: str = "true"
    effects: dict[str, Literal["true", "false", "nondet"]] = {}


class Variable(BaseModel):
    initial: bool = False
    concept: str | None = None


class Workflow(BaseModel):
    name: str
    start: str
    terminals: list[str]
    variables: dict[str, Variable] = {}
    tasks: dict[str, Task]
    transitions: list[Transition]

    @classmethod
    def load(cls, path: Path) -> "Workflow":
        return cls(**yaml.safe_load(Path(path).read_text(encoding="utf-8")))

    def dump(self, path: Path) -> None:
        Path(path).write_text(yaml.safe_dump(self.model_dump(), allow_unicode=True, sort_keys=False), encoding="utf-8")

    def digest(self) -> str:
        return hashlib.sha256(json.dumps(self.model_dump(), sort_keys=True).encode()).hexdigest()

    def states(self) -> set[str]:
        s = {self.start, *self.terminals}
        for t in self.transitions:
            s.update({t.src, t.dst})
        return s

    def structural_errors(self) -> list[str]:
        errs: list[str] = []
        ids = [t.id for t in self.transitions]
        errs += [f"遷移ID重複: {i}" for i in sorted({i for i in ids if ids.count(i) > 1})]
        for t in self.transitions:
            if t.task not in self.tasks:
                errs.append(f"未定義タスク: {t.id} → {t.task}")
            for v in [*guard_vars(t.guard), *t.effects]:
                if v not in self.variables:
                    errs.append(f"未定義変数: {t.id} → {v}")
            try:
                parse_guard(t.guard)
            except ValueError as e:
                errs.append(f"ガード構文エラー: {t.id}: {e}")
        return errs

    def complexity(self) -> float:
        """C(W)：タスク数＋遷移数＋ガードのリテラル数×0.5。"""
        lits = sum(len(guard_vars(t.guard)) for t in self.transitions)
        return len(self.tasks) + len(self.transitions) + 0.5 * lits


# ---------------- ガード式 ----------------
_TOK = re.compile(r"\s*(\(|\)|and\b|or\b|not\b|true\b|false\b|[A-Za-z_][A-Za-z0-9_]*)")


def _tokens(s: str) -> list[str]:
    out, pos = [], 0
    s = s.strip()
    while pos < len(s):
        m = _TOK.match(s, pos)
        if not m:
            raise ValueError(f"不正な文字: {s[pos:]!r}")
        out.append(m.group(1))
        pos = m.end()
        while pos < len(s) and s[pos].isspace():
            pos += 1
    return out


def parse_guard(s: str):
    toks = _tokens(s)
    i = 0

    def peek():
        return toks[i] if i < len(toks) else None

    def eat(t=None):
        nonlocal i
        tok = peek()
        if tok is None or (t and tok != t):
            raise ValueError(f"期待 {t}, 実際 {tok}")
        i += 1
        return tok

    def p_or():
        n = p_and()
        while peek() == "or":
            eat()
            n = ("or", n, p_and())
        return n

    def p_and():
        n = p_not()
        while peek() == "and":
            eat()
            n = ("and", n, p_not())
        return n

    def p_not():
        if peek() == "not":
            eat()
            return ("not", p_not())
        if peek() == "(":
            eat("(")
            n = p_or()
            eat(")")
            return n
        tok = eat()
        if tok in ("and", "or", ")"):
            raise ValueError(f"予期しないトークン {tok}")
        return ("lit", tok)

    node = p_or()
    if i != len(toks):
        raise ValueError(f"余分なトークン {toks[i:]}")
    return node


def eval_guard(node, env: dict[str, bool]) -> bool:
    op = node[0]
    if op == "lit":
        if node[1] == "true":
            return True
        if node[1] == "false":
            return False
        return env[node[1]]
    if op == "not":
        return not eval_guard(node[1], env)
    if op == "and":
        return eval_guard(node[1], env) and eval_guard(node[2], env)
    return eval_guard(node[1], env) or eval_guard(node[2], env)


def guard_vars(s: str) -> list[str]:
    return [t for t in _tokens(s) if t not in ("(", ")", "and", "or", "not", "true", "false")]
