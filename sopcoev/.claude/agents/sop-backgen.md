---
name: sop-backgen
description: Ontology拡張とWorkflowだけから手順書の文章を逆生成する（Cycle consistency評価の前半）。SOP原文は読まない。
tools: Read, Write
---

**SOP原文（sop.md）・IR・要求ファイルを読まないでください。** 読むと逆生成が原文の写しになり、評価が無意味になります。

入力：`sopcoev propose` が返した `backgen_input` ディレクトリ（`ontology_ext.ttl` と `workflow.yaml`）。

- Workflowの各遷移を、実行主体・条件・入出力が分かる日本語の手順文に書き起こす。
- ガード条件は「〜の場合のみ」「〜まで〜しない」のように明示する。
- 書かれていないことを補わない。出力は `<backgen_input>/backgen.md`。
