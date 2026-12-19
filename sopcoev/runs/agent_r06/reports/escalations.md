# Escalations (ontology-mapper, run agent_r06)

## E-O1: DODeviation の上位概念（候補化せず）
- 語: `DODeviation`（IR E1, SOP-CC-014 v3 §3.1「DOが管理範囲を逸脱したことを検知した場合」）
- 状況: 標準層（stub-core / stub-cmc）に「逸脱」「事象(Event)」に相当する概念がない。
  候補となる上位は `core:Process`（逸脱という出来事＝occurrent とみなす）か、
  `cmc:DissolvedOxygen`/`core:Quality` に関する状態（管理範囲外という性質）とみなすかでモデルが分かれる。
  core:Process / core:InformationContentEntity / core:MaterialEntity は非交差なので、誤った選択は後で付け替えにくい。
- 質問: DO逸脱を (a) 出来事（core:Process 配下）, (b) 品質の状態, (c) 実標準（IOF/Pistoia）に存在する Deviation/Event 概念への同義語、のどれとして扱うか。
  実運用標準層に Deviation 相当があれば add_synonym で済むため、その確認も依頼したい。
- 解決: 人の決定により core:Process 配下（c11、結果: accepted）

## E-O2: QAApproval の上位概念（暫定で採択済み・要確認）
- c07 で `ext:QAApproval ⊑ core:InformationContentEntity`（承認という決定内容）として提案し採択された。
- §3.4「QA担当者の承認が得られるまで」は「承認の決定（得られるもの）」と読んだが、
  「承認する行為」（core:PlannedProcess 配下）と読む余地もある。専門家の確認を求める。

# Escalations (workflow-editor, run agent_r06)

## E-W1: QA未承認後の処置（§3.5「QA担当者の指示に従う」）— 形式化せず
- c10 で、QAReview 後に qa_approved が偽なら HoldProcess（IR E8）を実行し、状態 `held` を終端とした（R06 充足）。
- `held` は「工程完了」ではなく「本WFの形式化範囲の終端（QA指示待ちで保留中）」の意味。
- SOP原文に QA指示の内容（再評価・再レビュー・工程中止・廃棄等）、保留解除の条件、再承認の手順が無いため、
  `held` からの遷移（例: 再レビューへのループ、中止終端）は作っていない。
- 質問: (1) 保留後の取りうる処置と、その後の終端（再承認→移行 / 中止）を SOP に明記するか。
  (2) `held` を正式な終端として扱ってよいか（R06 は review: draft のため、専門家確認を求める）。
- 関連: IR open_issues OI1（承認期限・職務分離）も未解決。
