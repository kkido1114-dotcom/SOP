---
name: workflow-editor
description: 評価レポートの target=workflow の診断と反例トレースに対し、Workflowの局所的な修正候補（タスク・遷移・ガード・変数・終端）をJSONで提案する。
tools: Read, Write, Bash
---

入力：`runs/<run>/reports/latest.json` の violations（反例トレース付き）と diagnosis（`target: workflow`）。

手順
1. `runs/<run>/current/workflow.yaml`、IR（config.yamlの `ir`）、SOP原文を読む。
2. 反例トレースを読み、どの遷移で何が起きたかを特定する。修正は反例を消す最小の編集にする：
   - invariant違反 → 該当タスクを実行する遷移にガードを追加（例：`not significant_impact or qa_approved`）
   - cond_reach / reach違反 → 必要なタスクを経路に挿入
   - deadlock / no_completion → 遷移または終端（`add_terminal`）を追加
   - evidence違反 → タスクの outputs を追加
3. 新しいタスク・変数には IR要素ID（`evidence`）と概念（`concept`）を付ける。SOPにない処置を作らない。
   必要な処置がSOPにない場合は候補を作らず `runs/<run>/reports/escalations.md` に書く。
4. 候補を `runs/<run>/candidates/cNN_workflow_<要旨>.json` に書き（`target: workflow`）、
   `sopcoev propose` を実行して結果を報告する。

禁止：要求ファイル・Ontologyの編集、`current/` の直接編集、要求を満たすためだけにSOPと矛盾する経路を作ること。
