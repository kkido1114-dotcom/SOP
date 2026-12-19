"""固定要求集合R。最適化ループからは読み取り専用（凍結ハッシュで保護）。"""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from .ir import Evidence


class Formula(BaseModel):
    """検証可能な要求の形式。

    reach       : 開始から終端までの全経路で task が実行される
    cond_reach  : 変数 if_var が真になった全経路で task が実行される。
                  after を指定した場合は「タスク after の実行直後に unless_var が偽」の全経路で task が実行される
    invariant   : when_var が真かつ unless_var が偽の状態で task(never) を実行しない
    evidence    : task の出力に output が含まれる
    """

    kind: Literal["reach", "cond_reach", "invariant", "evidence"]
    task: str | None = None
    if_var: str | None = None
    never: str | None = None
    when_var: str | None = None
    unless_var: str | None = None
    output: str | None = None
    after: str | None = None
    concepts: list[str] = Field(default=[], description="要求が前提とする概念（診断で使用）")


class Requirement(BaseModel):
    id: str
    text: str
    formula: Formula
    priority: Literal["critical", "normal"] = "normal"
    review: Literal["draft", "expert_confirmed"] = "draft"
    source: Literal["independent_extractor", "expert"] = "independent_extractor"
    sop_evidence: Evidence | None = None
    applies_if: str | None = Field(default=None, description="条件付き要求の適用条件（例：原文に要求がある場合）")


class RequirementSet(BaseModel):
    requirements: list[Requirement]

    def critical(self) -> list[Requirement]:
        return [r for r in self.requirements if r.priority == "critical"]


class CompetencyQuestion(BaseModel):
    """IR+Ontologyに対する構造化問い合わせ（SPARQLの簡易代替）。"""

    id: str
    question: str
    ask: Literal["concept_exists", "task_role", "task_output", "subclass_of"]
    args: list[str]
