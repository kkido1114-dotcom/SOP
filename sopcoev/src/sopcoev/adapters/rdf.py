"""標準オントロジー（IOF Core / IOF BMIC / Pistoia CMC Process Ontology）の取り込みとSHACL検証。

依存：pip install "sopcoev[rdf]"（rdflib, pyshacl）
使い方：
  python -m sopcoev.adapters.rdf import --ttl bmic.ttl --name iof-bmic \
      --namespace https://spec.industrialontologies.org/ontology/biopharma/ --version 202603 \
      --out ontology/standard/iof_bmic.yaml
取り込んだモジュールは frozen: true として扱われ、最適化ループから改変できない。
"""
from __future__ import annotations

import argparse
from pathlib import Path

import yaml


def _need():
    try:
        import rdflib  # noqa: F401
    except ImportError as e:  # pragma: no cover
        raise SystemExit("rdflib が必要です: pip install 'sopcoev[rdf]'") from e


def ttl_to_module(paths: list[Path], name: str, namespace: str, version: str, lang: str = "en") -> dict:
    _need()
    from rdflib import OWL, RDF, RDFS, Graph, URIRef
    from rdflib.namespace import SKOS

    g = Graph()
    for p in paths:
        g.parse(str(p))

    def label(u):
        for o in g.objects(u, RDFS.label):
            if getattr(o, "language", None) in (None, lang):
                return str(o)
        return str(u).rsplit("/", 1)[-1].rsplit("#", 1)[-1]

    classes, props = {}, {}
    for c in set(g.subjects(RDF.type, OWL.Class)):
        if not isinstance(c, URIRef):
            continue
        classes[str(c)] = {"label": label(c),
                           "parents": [str(p) for p in g.objects(c, RDFS.subClassOf) if isinstance(p, URIRef)],
                           "synonyms": [str(s) for s in g.objects(c, SKOS.altLabel)],
                           "status": "approved", "source": name}
    for p in set(g.subjects(RDF.type, OWL.ObjectProperty)):
        d = next((str(x) for x in g.objects(p, RDFS.domain) if isinstance(x, URIRef)), None)
        r = next((str(x) for x in g.objects(p, RDFS.range) if isinstance(x, URIRef)), None)
        if d and r:
            props[str(p)] = {"label": label(p), "domain": d, "range": r, "source": name}
    # 取り込み範囲外の親（BFO等）は空クラスとして補完し、整合性検査を可能にする
    known = set(classes)
    for c in list(classes.values()):
        for par in c["parents"]:
            if par not in known:
                classes[par] = {"label": label(URIRef(par)), "parents": [], "synonyms": [], "status": "approved",
                                "source": f"{name}:external"}
                known.add(par)
    for pr in props.values():
        for end in (pr["domain"], pr["range"]):
            if end not in known:
                classes[end] = {"label": label(URIRef(end)), "parents": [], "synonyms": [], "status": "approved",
                                "source": f"{name}:external"}
                known.add(end)
    return {"name": name, "namespace": namespace, "frozen": True, "version": version,
            "classes": classes, "properties": props, "disjoint": []}


def shacl_validate(data_ttl: Path, shapes_ttl: Path) -> tuple[bool, str]:
    try:
        from pyshacl import validate
    except ImportError as e:  # pragma: no cover
        raise SystemExit("pyshacl が必要です: pip install 'sopcoev[rdf]'") from e
    ok, _, text = validate(str(data_ttl), shacl_graph=str(shapes_ttl), inference="rdfs")
    return bool(ok), str(text)


def main() -> None:  # pragma: no cover
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("import")
    s.add_argument("--ttl", nargs="+", required=True)
    s.add_argument("--name", required=True)
    s.add_argument("--namespace", required=True)
    s.add_argument("--version", required=True)
    s.add_argument("--out", required=True)
    s = sub.add_parser("shacl")
    s.add_argument("--data", required=True)
    s.add_argument("--shapes", required=True)
    a = ap.parse_args()
    if a.cmd == "import":
        m = ttl_to_module([Path(x) for x in a.ttl], a.name, a.namespace, a.version)
        Path(a.out).write_text(yaml.safe_dump(m, allow_unicode=True, sort_keys=False), encoding="utf-8")
        print(f"{a.out}: classes={len(m['classes'])} properties={len(m['properties'])}")
    else:
        ok, text = shacl_validate(Path(a.data), Path(a.shapes))
        print(text)
        raise SystemExit(0 if ok else 1)


if __name__ == "__main__":  # pragma: no cover
    main()
