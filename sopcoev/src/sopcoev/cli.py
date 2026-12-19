"""CLI。Claude Codeのエージェントはファイル編集ではなく、このCLI経由で状態を変更する。"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import yaml

from .run import Run


def _print(obj) -> None:
    print(json.dumps(obj, indent=2, ensure_ascii=False))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="sopcoev")
    sub = ap.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("init", help="runを作成し、要求・CQ・標準層・評価器を凍結")
    s.add_argument("--config", required=True, help="RunConfigのYAML")
    s.add_argument("--run", required=True)

    for name, hlp in [("eval", "現状態の評価・反例・診断を出力"), ("status", "予算と履歴の要約"),
                      ("export", "Ontology拡張(TTL)とWorkflowを出力")]:
        s = sub.add_parser(name, help=hlp)
        s.add_argument("--run", required=True)
    s.add_argument("--out", required=False)

    s = sub.add_parser("propose", help="候補編集を評価し、辞書式規則で採否")
    s.add_argument("--run", required=True)
    s.add_argument("--candidate", required=True)

    s = sub.add_parser("judge", help="Lcycle判定を記録（状態ダイジェストごとに一度のみ）")
    s.add_argument("--run", required=True)
    s.add_argument("--digest", required=True)
    s.add_argument("--score", type=float, required=True, help="0=完全に双方向含意, 1=全く一致しない")
    s.add_argument("--notes", default="")

    s = sub.add_parser("crosscheck", help="IRと独立抽出要求の突き合わせ（自己整合性の罠の検出）")
    s.add_argument("--sop", required=True)
    s.add_argument("--ir", required=True)
    s.add_argument("--requirements", required=True)

    s = sub.add_parser("tla", help="現WorkflowのTLA+仕様を出力")
    s.add_argument("--run", required=True)

    a = ap.parse_args(argv)
    try:
        if a.cmd == "init":
            cfg_path = Path(a.config).resolve()
            cfg = yaml.safe_load(cfg_path.read_text(encoding="utf-8"))
            base = cfg_path.parent
            for k in ("sop", "ir", "requirements", "cqs", "extension", "workflow"):
                cfg[k] = str((base / cfg[k]).resolve())
            cfg["standard"] = [str((base / x).resolve()) for x in cfg["standard"]]
            for r in cfg.get("regression", []):
                for k in ("ir", "workflow", "requirements"):
                    r[k] = str((base / r[k]).resolve())
            Run.init(Path(a.run), cfg)
            _print({"run": a.run, "frozen": True})
        elif a.cmd == "eval":
            _print(Run(Path(a.run)).report())
        elif a.cmd == "status":
            r = Run(Path(a.run))
            _print({"budget": r.budget(), "history": r.history()[-10:]})
        elif a.cmd == "propose":
            _print(Run(Path(a.run)).propose(Path(a.candidate)))
        elif a.cmd == "judge":
            Run(Path(a.run)).record_cycle(a.digest, a.score, a.notes)
            _print({"recorded": a.digest})
        elif a.cmd == "export":
            r = Run(Path(a.run))
            onto, wf = r.load_current()
            out = Path(a.out or (r.root / "export"))
            out.mkdir(parents=True, exist_ok=True)
            (out / "ontology_ext.ttl").write_text(onto.to_turtle(), encoding="utf-8")
            wf.dump(out / "workflow.yaml")
            from .adapters.tla import to_tla
            (out / "Workflow.tla").write_text(to_tla(wf, r.load_inputs()[1]), encoding="utf-8")
            _print({"exported": str(out)})
        elif a.cmd == "crosscheck":
            from .crosscheck import crosscheck
            res = crosscheck(Path(a.sop), Path(a.ir), Path(a.requirements))
            _print(res)
            return 1 if any(res.values()) else 0
        elif a.cmd == "tla":
            from .adapters.tla import to_tla
            r = Run(Path(a.run))
            print(to_tla(r.load_current()[1], r.load_inputs()[1]))
    except RuntimeError as e:
        _print({"error": str(e)})
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
