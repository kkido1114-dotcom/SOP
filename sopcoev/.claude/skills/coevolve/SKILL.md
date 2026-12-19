---
name: coevolve
description: 医薬SOPからOntology拡張とWorkflowを反例駆動で共進化させる。SOPの準備（IR・独立要求・CQ）、凍結、評価→診断→候補提案→採否のループ、収束判定、出力までを実行する。
---

# 反例駆動 Ontology × Workflow 共進化

評価と採否は `sopcoev` CLI が決める。あなた（オーケストレーター）は診断を読み、適切なサブエージェントに提案を依頼し、結果を記録する。

## Phase 0：準備（新しいSOPの場合）

1. `sop-ir-extractor` で `ir.json` を作る。
2. `requirement-extractor` で `requirements_draft.yaml` を作る（IRを見せない）。
3. `cq-generator` で `cqs_draft.yaml` を作る。
4. `sopcoev crosscheck --sop ... --ir ... --requirements requirements_draft.yaml` を実行。
   出力の不一致（`risky_sentences_uncovered`、`sections_only_in_requirements`、`guards_without_requirement` など）を
   **専門家への質問リスト** として `escalations.md` にまとめる。
5. **人の確認ゲート：** 専門家が要求を確認し `review: expert_confirmed` にして `requirements.yaml` / `cqs.yaml` として確定する。
   あなたは確認状態を上げない。確定前にPhase 1へ進まない。

## Phase 1：凍結

`config.yaml` を作り（`examples/do_deviation/config.yaml` を参照）、`sopcoev init --config <cfg> --run runs/<run>`。
以後、要求・CQ・IR・標準層・重み・εを変えたら新しいrunを作る（`check_freeze` が停止させる）。

## Phase 2：ループ

各反復で：
1. `sopcoev eval --run runs/<run>` → `reports/latest.json`。
2. `converged: true` なら Phase 3。
3. diagnosis は「critical優先 → 優先度（1 workflow, 2 ontology, 3 input）」順に並んでいる。先頭から：
   - `target: workflow` → `workflow-editor` に依頼
   - `target: ontology` → `ontology-mapper` に依頼
   - `target: input` → 自動修正しない。`escalations.md` に追記し、その項目はスキップ
   ただし前提概念が未解決のworkflow修正は表現できないので、diagnosisがontologyを指す場合はそれに従う。
4. `alpha_cycle > 0` のとき propose が `pending_judgment` を返したら、`sop-backgen` → `cycle-judge` の順に実行してから同じ候補を再提案。
5. 停止条件：
   - 同じ diagnosis に対して3回連続で棄却 → 停滞。escalations.md に記録して次へ
   - `budget_exceeded` → 失敗または要レビューとして終了
   - 提案できる候補がない → 要レビューとして終了

## Phase 3：出力とリリースゲート

1. `sopcoev export --run runs/<run>`（TTL、Workflow YAML、TLA+）。TLCがある環境では `Workflow.tla` を検査する。
2. `runs/<run>/reports/summary.md` に、採用・棄却の履歴（`sopcoev status`）、残った open_issues、
   escalations、ハード制約の結果を書く。
3. 報告では「収束＝内部指標の安定であり、SOPの正しさやGxP適合を保証しない」と明記し、QAレビューに回す。
