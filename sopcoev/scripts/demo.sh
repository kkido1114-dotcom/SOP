#!/usr/bin/env bash
# DO逸脱例題：反例 → 診断 → 候補の採否 → 収束 を再現する
set -euo pipefail
cd "$(dirname "$0")/.."
RUN=runs/demo
rm -rf "$RUN"
sopcoev crosscheck --sop examples/do_deviation/sop.md --ir examples/do_deviation/ir.json \
  --requirements examples/do_deviation/requirements.yaml || echo "↑ 専門家への質問候補（デモでは§3.5が要求化されていない）"
sopcoev init --config examples/do_deviation/config.yaml --run "$RUN"
echo "== 初期評価"; sopcoev eval --run "$RUN" | python -c "import json,sys;d=json.load(sys.stdin);print('hard:',d['hard_violations']);print('L=',d['loss'])"
for c in c01_ontology_vocab c03_redundant_class c02_ontology_qa_approval c04_workflow_qa_gate c05_workflow_rationale; do
  sopcoev propose --run "$RUN" --candidate examples/do_deviation/candidates/$c.json \
    | python -c "import json,sys;d=json.load(sys.stdin);print(f\"{d['candidate']:28s} {d['decision']:9s} {d['old']} -> {d['new'] and {k:d['new'][k] for k in ('n_hard','loss')}} {d['why']}\")"
done
echo "== 最終評価"; sopcoev eval --run "$RUN" | python -c "import json,sys;d=json.load(sys.stdin);print('converged:',d['converged'],'L=',d['loss'])"
sopcoev export --run "$RUN"
