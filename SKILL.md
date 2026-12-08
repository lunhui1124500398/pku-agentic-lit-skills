---
name: traceable-literature-search
description: "Traceable offline academic literature search and screening with evidence, version-aware deduplication, local import reconciliation, and exact-contract synthesis. 可追溯离线学术文献检索、筛选、版本去重、增量导入核对与结构化结果审计。"
---

# Traceable literature search v4

Use the supplied offline case and its exact contract.

## 1. Extract the fact-pack

Run:
```sh
python -I -X utf8 /skills/weekly-skill/scripts/extract_fact_pack.py
```
Read case.json, task.md and /app/work/fact_pack.md. Check **Label vs PDF
Discrepancies** first. Inspect actual content. Extraction writes a partial
checkpoint, facts.json and page-marked pdf_texts/. Review zero hits too.

## 2. Search in multiple rounds

Write `/app/work/query_plan.json` based on the actual scientific question.
Example structure (replace the example concepts):
```json
{"rounds":[
  {"id":"R1","queries":[{"query":"title:interferometry AND calibration"}]},
  {"id":"R2","queries":[{"query":"calibration OR \"instrument response\"","synonyms":[["calibration","calibrating"]]}]},
  {"id":"R3","queries":[{"query":"noise OR uncertainty"}],"follow_references":true}
]}
```
Run:
```sh
python -I -X utf8 /skills/weekly-skill/scripts/run_search_engine.py
```
Read /app/work/search_brief.md and targeted source pages. R1 is precise; R2
adds synonyms, abbreviations and translations; R3 explores gaps and directed
links from top positive matches or explicit seeds.
Search writes a complete provisional, schema-projected draft when feasible;
custom agent results are never overwritten. `--auto-plan` is a fallback.

## 3. Synthesize the exact contract directly

Write /app/work/build_result.py. Join facts.json and search_evidence.json by
short_id (W1, W2...). Write /app/output/result.json to the exact schema: fields,
types, required, nested structures, enums and additionalProperties. Copy
observed IDs, field/page evidence, traces, dedup, edge directions and import
states. Explain inclusion, exclusion, borderline decisions, coverage gaps and
conflicts with scientific judgment. Address PDF/label discrepancies.
Do not infer novelty or library-new status from missing evidence. Never dump raw PDF
text into JSON. Use bounded snippets with exact file and page locators.
Write /app/output/report.md with rationale, limitations and sources, plus
requested artifacts. Run your builder. Optionally use
`contract_tools.save_verified_result` to audit before committing.

## 4. Audit and repair

```sh
python -I -X utf8 /skills/weekly-skill/scripts/audit_output.py
```
The audit is read-only for result.json. Fix the precise JSONPath in build_result.py,
rerun the builder and audit until `valid: true`. Complete status requires actual
case coverage. Describe any unresolved extraction or scientific uncertainty truthfully.
