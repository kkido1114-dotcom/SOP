"""SOP中間表現（IR）。LLMエージェントが生成し、Pythonは検証のみ行う。"""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class Evidence(BaseModel):
    sop_id: str
    version: str
    section: str
    quote: str = Field(description="原文の該当範囲（逐語）")


class IRElement(BaseModel):
    id: str
    kind: Literal["trigger", "action", "decision", "guard", "evidence_requirement"]
    label: str
    role: str | None = None
    inputs: list[str] = []
    outputs: list[str] = []
    concept_refs: list[str] = Field(default=[], description="Ontology上の概念ID/ラベル")
    evidence: Evidence


class OpenIssue(BaseModel):
    id: str
    description: str
    evidence: Evidence | None = None


class SOPIR(BaseModel):
    sop_id: str
    version: str
    elements: list[IRElement]
    open_issues: list[OpenIssue] = Field(default=[], description="原文にない条件は推測で確定せずここに置く")

    def concept_refs(self) -> set[str]:
        refs: set[str] = set()
        for e in self.elements:
            refs.update(e.concept_refs)
            if e.role:
                refs.add(e.role)
            refs.update(e.inputs)
            refs.update(e.outputs)
        return refs

    def ungrounded(self, sop_text: str) -> list[str]:
        """原文に存在しない引用を持つ要素（幻覚の検出）。"""
        norm = "".join(sop_text.split())
        return [e.id for e in self.elements if "".join(e.evidence.quote.split()) not in norm]
