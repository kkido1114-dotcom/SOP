# sopcoev — 医薬SOPからのワークフロー自動生成（反例駆動型オントロジー・ワークフロー共進化）

研究構想「医薬SOPからのワークフロー自動生成」のPOC用リファレンス実装です。Claude Code上で動かします。

- **提案者：** Claude Codeのサブエージェント。IR抽出、独立要求抽出、CQ生成、Ontology編集、WF編集、逆生成、cycle判定を担当します。
- **評価・採否：** `sopcoev` CLI が決定的に行います。判断基準はハード制約、モデル検査、目的関数L、凍結チェックです。
- **人のゲート：** 要求の確認（expert_confirmed）と、最終リリースのQAレビューは人が行います。

## 構想スライドとの対応

| スライド | 実装 |
|---|---|
| p4 共進化ループ | `.claude/skills/coevolve/SKILL.md`、`run.py` |
| p5 モジュール型Ontology | `ontology.py`（標準層は `frozen`、拡張層だけ編集可。標準概念への同義語は拡張層の `aliases` に置く） |
| p6 SOP→IR | `ir.py`、`sop-ir-extractor` |
| p7 概念マッピングと拡張判断 | `ontology-mapper`（同義語登録 → サブクラス → プロパティ → エスカレーション） |
| p8 二段階最適化・ハード制約 | `evaluate.py`（Consistent / Preserve / W⊨R_critical / Sound(W)）、影響SOPの再評価は `regression` |
| p9 ゴールドなしの目的関数 | `evaluate.py`（cycle / coverage / CQ / behavior / C(O_ext) / C(W) / regression） |
| p10 反例診断（辞書式順序） | `diagnose.py`（workflow → ontology → input） |
| p11 DO逸脱時のQA承認 | `examples/do_deviation/` |
| p12 候補探索と採否 | `run.py` `propose`（採否は辞書式に (ハード違反数, L)） |
| p13 停止条件（Lの凍結） | `freeze.json`、`check_freeze`、Lcycleの判定キャッシュは上書き禁止 |
| p18 自己整合性の罠 | `crosscheck.py`、`requirement-extractor` の独立性（IRを読まない） |
| p19 多層検証 | 明示状態モデル検査（`modelcheck.py`）、TLA+出力（`adapters/tla.py`）、SHACL（`adapters/rdf.py`） |

## クイックスタート

```bash
pip install -e ".[dev]"      # TTLの取り込みやSHACLも使う場合は ".[rdf,dev]"
pytest -q                    # 10件
bash scripts/demo.sh
```

デモの出力（抜粋）：

```
初期評価  hard: R03（QA報告なしで終了する経路）、R04（重大影響∧QA未承認で次工程へ移行可能）  L=1.674
c01_ontology_vocab        accepted  (2, 1.674) -> (2, 0.994)
c03_redundant_class       rejected  改善量不足 ΔL=-0.0200 < ε   ← 語彙の違いだけで追加したクラス
c02_ontology_qa_approval  accepted  (2, 0.994) -> (2, 0.758)
c04_workflow_qa_gate      accepted  (2, 0.758) -> (0, 0.403)   ← 承認ガードを追加し、反例が消える
c05_workflow_rationale    accepted  (0, 0.403) -> (0, 0.203)
最終評価  converged: True
```

`crosscheck` は、SOP §3.5（QAが承認しない場合は保留を継続する）に対応する要求がないことを指摘します。これは意図したデモ結果で、専門家に確認すべき質問の候補です。

## Claude Codeでの使い方

```
> /coevolve examples/do_deviation を runs/r1 で回して
```

オーケストレーターは `sopcoev eval` の診断を読み、`workflow-editor` または `ontology-mapper` に候補の作成を依頼して、`sopcoev propose` に渡します。
`.claude/settings.json` で、固定要求・標準層・`current/`・履歴・凍結ファイルの直接編集を禁止しています。

新しいSOPを扱う場合は、まず Phase 0（`SKILL.md`）の手順で `ir.json`、要求の草案、CQの草案を作ります。次に `crosscheck` の結果を専門家に確認してもらい、確定してから `init` します。

## 標準オントロジー（IOF Core → IOF BMIC → Pistoia CMC Process Ontology）

`ontology/standard/` に入っているのはデモ用のスタブで、IRIも実在のものではありません。実プロジェクトでは、版を固定して取り込んでください。

```bash
pip install -e ".[rdf]"
python -m sopcoev.adapters.rdf import --ttl <IOF Core TTL> --name iof-core \
  --namespace https://spec.industrialontologies.org/ontology/core/ --version <版> --out ontology/standard/iof_core.yaml
python -m sopcoev.adapters.rdf import --ttl <BMIC TTL群> --name iof-bmic \
  --namespace https://spec.industrialontologies.org/ontology/biopharma/ --version <版> --out ontology/standard/iof_bmic.yaml
python -m sopcoev.adapters.rdf import --ttl <Pistoia CMC TTL> --name pistoia-cmc \
  --namespace <Pistoiaの名前空間> --version 1.1.0 --out ontology/standard/pistoia_cmc.yaml
```

取り込んだら `config.yaml` の `standard:` を差し替え、新しいrunで `init` します（取り込み範囲外の親クラスは自動で空クラスとして補完されます）。

## 現時点の制約（研究POCとしての割り切り）

- **Ontology検査：** 構造的な検査に限っています（未定義参照、循環、非交差、標準層の不変性、保守的拡張）。OWL DLの完全な推論は、ROBOT + ELK/HermiT を併用してください。
- **モデル検査：** 明示状態の探索です。変数が多い場合は `sopcoev export` で出力したTLA+をTLCで検査してください。
- **Lcycle：** 既定では無効（`alpha_cycle: 0`）です。有効にすると、`sop-backgen` → `cycle-judge` の判定がそろってから採否を決めます。
- **収束の意味：** 収束は内部指標が安定したことを意味するだけで、SOPの正しさやGxP適合を保証しません。
