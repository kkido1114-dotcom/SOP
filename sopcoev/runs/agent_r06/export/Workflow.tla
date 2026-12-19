---- MODULE Workflow ----
EXTENDS TLC
VARIABLES place, done, significant_impact, qa_approved
vars == <<place, done, significant_impact, qa_approved>>

Init == /\ place = "detected"
        /\ done = {}
        /\ significant_impact = FALSE
        /\ qa_approved = FALSE

\* task: RecordDeviation
T_t1 == /\ place = "detected"
      /\ TRUE
      /\ place' = "recorded"
      /\ done' = done \cup {"RecordDeviation"}
      /\ UNCHANGED significant_impact
      /\ UNCHANGED qa_approved

\* task: AssessImpact  (nondet: ['significant_impact'])
T_t2 == /\ place = "recorded"
      /\ TRUE
      /\ place' = "assessed"
      /\ done' = done \cup {"AssessImpact"}
      /\ significant_impact' \in BOOLEAN
      /\ UNCHANGED qa_approved

\* task: AdvanceProcess
T_t3 == /\ place = "assessed"
      /\ ~(significant_impact)
      /\ place' = "done"
      /\ done' = done \cup {"AdvanceProcess"}
      /\ UNCHANGED significant_impact
      /\ UNCHANGED qa_approved

\* task: ReportToQA
T_t4 == /\ place = "assessed"
      /\ significant_impact
      /\ place' = "reported"
      /\ done' = done \cup {"ReportToQA"}
      /\ UNCHANGED significant_impact
      /\ UNCHANGED qa_approved

\* task: QAReview  (nondet: ['qa_approved'])
T_t6 == /\ place = "reported"
      /\ TRUE
      /\ place' = "reviewed"
      /\ done' = done \cup {"QAReview"}
      /\ UNCHANGED significant_impact
      /\ qa_approved' \in BOOLEAN

\* task: AdvanceProcess
T_t7 == /\ place = "reviewed"
      /\ qa_approved
      /\ place' = "done"
      /\ done' = done \cup {"AdvanceProcess"}
      /\ UNCHANGED significant_impact
      /\ UNCHANGED qa_approved

\* task: HoldProcess
T_t8 == /\ place = "reviewed"
      /\ ~(qa_approved)
      /\ place' = "held"
      /\ done' = done \cup {"HoldProcess"}
      /\ UNCHANGED significant_impact
      /\ UNCHANGED qa_approved

Terminated == place = "done" \/ place = "held"
Next == T_t1 \/ T_t2 \/ T_t3 \/ T_t4 \/ T_t6 \/ T_t7 \/ T_t8 \/ (Terminated /\ UNCHANGED vars)
Spec == Init /\ [][Next]_vars /\ WF_vars(Next)

NoDeadlock == Terminated \/ ENABLED(T_t1 \/ T_t2 \/ T_t3 \/ T_t4 \/ T_t6 \/ T_t7 \/ T_t8)
\* R01: DO逸脱の発生時に記録する
Prop_R01 == <>("RecordDeviation" \in done)
\* R02: 品質影響評価を実施する
Prop_R02 == <>("AssessImpact" \in done)
\* R03: 重大影響の疑いがあればQAへ報告する
Prop_R03 == []((significant_impact) => <>("ReportToQA" \in done))
\* R04: 重大影響の疑いがありQA未承認のとき次工程へ移行しない
Inv_R04 == ~(significant_impact /\ ~qa_approved /\ (ENABLED T_t3 \/ ENABLED T_t7))
\* R06: QA担当者が承認しない場合、工程の保留を継続する（「QA担当者の指示に従う」の内容は原文に定義がなく形式化しない）
Prop_R06 == []((None) => <>("HoldProcess" \in done))
====
