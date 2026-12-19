# sopcoev — 反例駆動型オントロジー・ワークフロー共進化

医薬SOPから、Ontology拡張（O）とWorkflow（W）を共進化させるPOC。
LLM（Claude Codeのサブエージェント）は **編集の提案** を担い、**採否は `sopcoev` CLIの決定的な評価器** が行う。

## 絶対ルール

1. **固定要求は改変しない。** `requirements.yaml`・`cqs.yaml`・標準オントロジー（`ontology/standard/`）・`runs/*/freeze.json` を編集しない。
   変更が必要なら、理由を `runs/<run>/reports/escalations.md` に書いて人に返す。
2. **状態の変更はCLI経由のみ。** `runs/<run>/current/` を直接編集しない。編集は候補JSONを
   `runs/<run>/candidates/` に書き、`sopcoev propose` に渡す。棄却された候補を手で反映しない。
3. **修正の優先順位（辞書式）：** workflow → ontology → input。
   既存Ontologyで表現できるならWFだけを直す。概念が解決できないときだけOntologyを保守的に拡張する
   （同義語登録 `add_synonym` → 標準概念のサブクラス `add_class` の順）。語彙の不一致だけで新規クラスを作らない。
4. **推測で確定しない。** SOP原文にない条件・処置はIRの `open_issues` に置く。引用は原文の逐語。
5. **要求の確認状態を勝手に上げない。** `review: expert_confirmed` は人だけが設定する。
6. **収束は正しさの証明ではない。** 収束時も「内部指標の安定」と報告し、リリースは人のレビューを通す。

## コマンド

```bash
pip install -e ".[dev]"                 # rdflib/pyshacl を使う場合は ".[rdf,dev]"
sopcoev crosscheck --sop S --ir I --requirements R   # 抽出経路A/Bの不一致（専門家への質問候補）
sopcoev init --config examples/do_deviation/config.yaml --run runs/demo   # 凍結
sopcoev eval --run runs/demo            # L・反例・診断 → runs/demo/reports/latest.json
sopcoev propose --run runs/demo --candidate runs/demo/candidates/c01.json
sopcoev status --run runs/demo
sopcoev export --run runs/demo          # TTL・Workflow YAML・TLA+
pytest -q
```

## 構成

- `src/sopcoev/` 評価器（IR・要求・Ontology・Workflow・モデル検査・損失・診断・探索制御）
- `.claude/agents/` 提案者エージェント（IR抽出、独立要求抽出、CQ生成、Ontology編集、WF編集、逆生成、cycle判定）
- `.claude/skills/coevolve/` ループ全体の手順
- `ontology/standard/` 標準層。デモはスタブ。実運用は IOF Core → IOF BMIC → Pistoia CMC Process Ontology を
  `python -m sopcoev.adapters.rdf import ...` で取り込み、版を固定する
- `examples/do_deviation/` DO逸脱時のQA承認の例題（初期WFは承認ガードなし）

## 独立性の確保

- `requirement-extractor` は SOP原文だけを読む。IR・Workflow・Ontologyを読まない。
- `sop-backgen` は SOP原文を読まない（O・Wだけから手順を逆生成）。`cycle-judge` は逆生成文と原文を比較する。
- 提案エージェントと評価器を混ぜない。エージェントは損失関数や重みを変更しない。
