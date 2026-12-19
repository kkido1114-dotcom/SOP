"""モジュール型Ontology（標準層：凍結 / 拡張層：編集可）。

標準層は IOF Core → IOF BMIC → Pistoia CMC Process Ontology を想定。
実ファイル（TTL/OWL）は adapters/rdf.py で本形式に取り込む。
OWL推論器（ELK/HermiT）の代わりに、POCで必要な範囲の構造検査をここで行う。
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, Field


class OClass(BaseModel):
    label: str
    parents: list[str] = []
    synonyms: list[str] = []
    source: str | None = Field(default=None, description="根拠（SOP-ID/節）や承認状態")
    status: Literal["proposed", "approved"] = "proposed"


class OProperty(BaseModel):
    label: str
    domain: str
    range: str
    parents: list[str] = []
    source: str | None = None


class Module(BaseModel):
    name: str
    namespace: str
    frozen: bool = False
    version: str = "0"
    imports: list[str] = []
    classes: dict[str, OClass] = {}
    properties: dict[str, OProperty] = {}
    disjoint: list[list[str]] = []
    aliases: dict[str, str] = Field(default={}, description="標準概念への同義語登録（標準層を改変せずに語彙を対応付ける）")

    def digest(self) -> str:
        return hashlib.sha256(json.dumps(self.model_dump(), sort_keys=True, ensure_ascii=False).encode()).hexdigest()


class Ontology(BaseModel):
    modules: list[Module]

    # ---------- 読み書き ----------
    @classmethod
    def load(cls, paths: list[Path]) -> "Ontology":
        mods = [Module(**yaml.safe_load(Path(p).read_text(encoding="utf-8"))) for p in paths]
        return cls(modules=mods)

    def extension(self) -> Module:
        ext = [m for m in self.modules if not m.frozen]
        if len(ext) != 1:
            raise ValueError("編集可能な拡張モジュールはちょうど1つ必要")
        return ext[0]

    # ---------- 参照 ----------
    def all_classes(self) -> dict[str, OClass]:
        out: dict[str, OClass] = {}
        for m in self.modules:
            out.update(m.classes)
        return out

    def all_properties(self) -> dict[str, OProperty]:
        out: dict[str, OProperty] = {}
        for m in self.modules:
            out.update(m.properties)
        return out

    def resolve(self, term: str) -> str | None:
        """ID・ラベル・同義語から概念IDへ解決（大小文字・空白を無視）。"""
        key = _norm(term)
        for m in self.modules:
            for a, target in m.aliases.items():
                if _norm(a) == key:
                    return target
        for cid, c in self.all_classes().items():
            if key in {_norm(cid), _norm(c.label), *(_norm(s) for s in c.synonyms)}:
                return cid
        for pid, p in self.all_properties().items():
            if key in {_norm(pid), _norm(p.label)}:
                return pid
        return None

    def ancestors(self, cid: str) -> set[str]:
        classes = self.all_classes()
        seen: set[str] = set()
        stack = list(classes.get(cid, OClass(label=cid)).parents)
        while stack:
            p = stack.pop()
            if p in seen:
                continue
            seen.add(p)
            stack.extend(classes.get(p, OClass(label=p)).parents)
        return seen

    # ---------- ハード制約 ----------
    def consistency_errors(self) -> list[str]:
        errs: list[str] = []
        classes, props = self.all_classes(), self.all_properties()
        ids = [i for m in self.modules for i in [*m.classes, *m.properties]]
        dup = {i for i in ids if ids.count(i) > 1}
        errs += [f"重複定義: {d}" for d in sorted(dup)]
        for cid, c in classes.items():
            errs += [f"未定義の親クラス: {cid} ⊑ {p}" for p in c.parents if p not in classes]
            if cid in self.ancestors(cid):
                errs.append(f"包含の循環: {cid}")
        for m in self.modules:
            errs += [f"同義語の参照先が未定義: {a} → {t}" for a, t in m.aliases.items() if t not in classes and t not in props]
        for pid, p in props.items():
            for end in (p.domain, p.range):
                if end not in classes:
                    errs.append(f"未定義のdomain/range: {pid} → {end}")
        for m in self.modules:
            for group in m.disjoint:
                for cid in classes:
                    hit = [g for g in group if g == cid or g in self.ancestors(cid)]
                    if len(hit) > 1:
                        errs.append(f"非交差違反: {cid} は {hit} の複数に属する")
        return errs

    def preserve_errors(self, baseline: "Ontology") -> list[str]:
        """Preserve(O0, O)：標準層の不変性と保守的拡張（標準クラス間に新たな包含を作らない）。"""
        errs: list[str] = []
        base = {m.name: m for m in baseline.modules if m.frozen}
        cur = {m.name: m for m in self.modules if m.frozen}
        for name, m in base.items():
            if name not in cur:
                errs.append(f"標準モジュールの削除: {name}")
            elif cur[name].digest() != m.digest():
                errs.append(f"標準モジュールの改変: {name}")
        std_ids = {i for m in base.values() for i in m.classes}
        ext = self.extension()
        for cid in ext.classes:
            if cid in std_ids:
                errs.append(f"標準概念の再定義: {cid}")
        base_onto = Ontology(modules=list(base.values()))
        for a in std_ids:
            new_anc = self.ancestors(a) & std_ids
            if new_anc - base_onto.ancestors(a):
                errs.append(f"非保守的拡張: 標準 {a} に新たな上位 {sorted(new_anc - base_onto.ancestors(a))}")
        return errs

    # ---------- コスト ----------
    def extension_cost(self) -> float:
        """C(O_ext)：MDL的な記述長の代理（クラス1、プロパティ1、同義語0.2）。"""
        ext = self.extension()
        return (len(ext.classes) + len(ext.properties)
                + 0.2 * (sum(len(c.synonyms) for c in ext.classes.values()) + len(ext.aliases)))

    # ---------- 出力 ----------
    def to_turtle(self) -> str:
        lines = ["@prefix owl: <http://www.w3.org/2002/07/owl#> .",
                 "@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .",
                 "@prefix skos: <http://www.w3.org/2004/02/skos/core#> ."]
        pref = {}
        for i, m in enumerate(self.modules):
            pref[m.name] = f"m{i}"
            lines.append(f"@prefix m{i}: <{m.namespace}> .")
        owner = {cid: m.name for m in self.modules for cid in [*m.classes, *m.properties]}

        def q(cid: str) -> str:
            return f"{pref[owner[cid]]}:{_local(cid)}" if cid in owner else f"<{cid}>"

        ext = self.extension()
        lines.append("")
        for cid, c in ext.classes.items():
            lines.append(f'{q(cid)} a owl:Class ; rdfs:label "{c.label}"' +
                         "".join(f" ; rdfs:subClassOf {q(p)}" for p in c.parents) +
                         "".join(f' ; skos:altLabel "{s}"' for s in c.synonyms) + " .")
        for a, target in ext.aliases.items():
            lines.append(f'{q(target)} skos:altLabel "{a}" .')
        for pid, p in ext.properties.items():
            lines.append(f'{q(pid)} a owl:ObjectProperty ; rdfs:label "{p.label}" ; '
                         f"rdfs:domain {q(p.domain)} ; rdfs:range {q(p.range)} .")
        return "\n".join(lines) + "\n"


def _norm(s: str) -> str:
    return "".join(s.lower().split()).replace("_", "").replace("-", "")


def _local(cid: str) -> str:
    return cid.split(":")[-1].split("/")[-1].split("#")[-1]
