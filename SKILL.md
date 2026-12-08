---
name: traceable-literature-search
description: "Traceable offline academic literature search and screening with evidence, version-aware deduplication, local import reconciliation, and exact-contract synthesis. 可追溯离线学术文献检索、筛选、版本去重、增量导入核对与结构化结果审计。"
---

# Traceable literature search v3

Use the supplied offline case and documents. Each case defines its own exact output contract.
Combine shell commands and targeted reads where possible (aim for 5-8 tool actions).

## 1. Extract the fact-pack

Run:
```sh
python -I -X utf8 /skills/weekly-skill/scripts/extract_fact_pack.py
```
Read `/input/case.json`, `/input/task.md` and `/app/work/fact_pack.md`.
Check **Label vs PDF Discrepancies** first. Actual PDF content may contradict the label.
The tool writes an early partial result, compact `facts.json`, and page-marked
PDF text in `/app/work/pdf_texts/`. Review all supplied sources, including zero-hit works.
The contract checklist is a guide. Read the actual schema in case.json.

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
Read `/app/work/search_brief.md`. Inspect targeted pages in `pdf_texts/*.txt` and
original supplied records for scientific screening, especially conflicts and gaps.
R1 is precise, R2 adds spelling/abbreviation/bilingual terminology, R3 targets gaps and
follow-on citations. Record exact local matches and limits. `--auto-plan` is a fallback.

## 3. Synthesize the exact contract directly

Write a short `/app/work/build_result.py` that loads `facts.json` and `search_evidence.json`
and writes `/app/output/result.json` using the exact case-defined field names, types,
required fields, nested structures, enumerations and additionalProperties constraints.
Use `W1`, `W2`, etc. to join works to ranked evidence and traces. Copy deterministic
records, identifier values, field/page evidence, query rounds, dedup clusters, edge
directions and import states where the contract asks for them. Use your own scientific
judgment to explain inclusion/exclusion/borderline decisions, subquestion coverage,
conflicts and coverage gaps for every key paper. Review PDF/label discrepancies explicitly.
Do not infer novelty or library-new status from missing evidence. Never dump raw PDF
text into JSON. Use bounded snippets with exact file and page locators.
Write `/app/output/report.md` with the scientific rationale, limitations and sources,
plus case-requested artifacts. Render a PNG/PDF preview if an Office/slide/diagram
deliverable is requested. Run your builder. Python does not project the result schema.

## 4. Audit and repair

```sh
python -I -X utf8 /skills/weekly-skill/scripts/audit_output.py
```
The audit is read-only for result.json. Fix the precise JSONPath in build_result.py,
rerun the builder and audit until `valid: true`. Complete status requires actual
case coverage. Describe any unresolved extraction or scientific uncertainty truthfully.
