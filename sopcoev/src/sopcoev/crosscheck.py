"""IR（抽出経路A）と独立抽出要求（経路B）の突き合わせ。

両者が同じ誤りを共有すると内部検証は合格してしまう（自己整合性の罠）。
ここでは一致しない箇所を列挙し、専門家への質問（Active Learning）の優先対象にする。
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import yaml

from .ir import SOPIR
from .requirements import RequirementSet

# 否定・例外・数量・時間条件（重点検査）
RISKY = re.compile(r"(てはならない|しない|禁止|除く|場合を除き|以内|以上|以下|まで|直ちに|ただし)")


def crosscheck(sop: Path, ir_path: Path, req_path: Path) -> dict[str, list[str]]:
    text = sop.read_text(encoding="utf-8")
    ir = SOPIR(**json.loads(ir_path.read_text(encoding="utf-8")))
    reqs = RequirementSet(**yaml.safe_load(req_path.read_text(encoding="utf-8"))).requirements
    ir_sections = {e.evidence.section for e in ir.elements}
    req_sections = {r.sop_evidence.section for r in reqs if r.sop_evidence}
    out: dict[str, list[str]] = {
        "ir_ungrounded": ir.ungrounded(text),
        "req_ungrounded": [r.id for r in reqs if r.sop_evidence and
                           "".join(r.sop_evidence.quote.split()) not in "".join(text.split())],
        "req_without_evidence": [r.id for r in reqs if r.sop_evidence is None],
        "sections_only_in_requirements": sorted(req_sections - ir_sections),
        "guards_without_requirement": [e.id for e in ir.elements
                                       if e.kind in ("guard", "decision") and e.evidence.section not in req_sections],
        "risky_sentences_uncovered": [],
    }
    for line in text.splitlines():
        m = re.match(r"\s*(\d+(?:\.\d+)+)\s+(.*)", line)
        if m and RISKY.search(m.group(2)) and m.group(1) not in req_sections:
            out["risky_sentences_uncovered"].append(f"§{m.group(1)} {m.group(2)}")
    return out
