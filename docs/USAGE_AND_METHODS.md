# Usage and methods (v2)

Python 3.10+ standard library. All default commands operate on local files.
The optional PDF engines are detected at runtime. See [Skill](../SKILL.md)
for the complete agent workflow.

## Commands

From the Skill directory:

    python -I -X utf8 scripts/search_pipeline.py init --case /input/case.json --task /input/task.md --input-root /input --work /app/work --output /app/output
    # Read corpus_brief.md and write query_plan.json.
    python -I -X utf8 scripts/search_pipeline.py execute --case /input/case.json --input-root /input --work /app/work --output /app/output
    # Read agent_brief.md and fill agent_decisions.json.
    python -I -X utf8 scripts/search_pipeline.py finalize --case /input/case.json --input-root /input --work /app/work --output /app/output
    python -I -X utf8 scripts/validate_result.py --case /input/case.json --input-root /input --work /app/work --output /app/output

Override paths to reuse the Skill outside Harbor. An optional --plan argument
chooses a query-plan file; otherwise work/query_plan.json is used.
Initialization and execution publish a partial result for early recovery.
Finalize projects the current canonical evidence to the case schema and
records validation; the standalone validator independently rescans inputs.

## Retrieval and ranking

1. The loader recognizes local JSON/JSONL, CSV/TSV, XML, BibTeX, RIS, labeled
   text/Markdown, PDF, and explicit organizer resources. PDF text uses plain
   pdftotext, fitz, pypdf, layout fallback and PDF Info in order. It retains
   page-marked text, title/summary heuristics and reference locations.
2. Queries match terms or Boolean expressions. Round two expands equivalent
   terms, and round three walks the retained incoming and outgoing edges.
   Full-text matching uses observed PDF text up to 60,000 characters per
   record. Title, abstract and PDF variants remain searchable.
3. Ranking uses BM25 (k1=1.2, b=0.75) over normalized terms plus query
   coverage and field weights (title 3.5, keywords 2.0, abstract 1.5,
   body_text 0.8, strong identifiers 5.0). The highest score across queries
   is retained; graph-only matches receive 0.25. Semantic screening
   separates include, borderline and exclude records.
4. Exact identifiers link records. Compatible preprint/publication titles,
   first author and years within two years permit version merging; observed
   metadata conflicts and per-field sources remain visible. See
   [deduplication rules](../references/dedup-and-provenance.md).
5. Incremental comparison uses only explicit organizer import states.
   Required schema fields are projected conservatively. The output contract
   can use aliases, nested fields and JSON Schema references.

## Artifacts

| Location | Purpose |
|---|---|
| work/corpus_brief.md | Question, required schema fields, actual PDF digest, corpus keywords and inventory (6 KB) |
| work/pdf_digest.json, pdf_texts/ | Extraction methods, observed metadata and page-marked full text |
| work/source_index.json, inventory.json | Original normalized records, source positions, warnings and advisory notes |
| work/query_plan.json, query_log.json | Query plan, execution trace and filter counts |
| work/agent_brief.md | Ranked candidates and query rounds (8 KB) |
| work/candidates_ranked.json, agent_decisions.json | Full candidate information and editable short-ID decisions |
| work/execution.json, canonical_result.json | Execution state and complete canonical result |
| output/result.json | Contract-shaped result |
| output/candidates.json, ranked_results.json | Full evidence and ranked include/borderline records |
| output/query_trace.json, dedup_clusters.json, reference_graph.json | Queries, versions, conflicts and retained graph |
| output/incremental_state.json, change_records.json | Explicit local baseline, incoming, overlap and changes |
| output/quality_audit.json | Review, conflicts, coverage and invalid decisions |
| output/contract_check.json, validation.json | Schema and independent evidence validation |
| output/search_report.md | Human-readable report and uncertainty |

The generated decision template starts with blank decisions. A valid decision
and rationale can omit a quote; source-backed evidence is attached automatically.
An unverified quote is dropped with an advisory note. Unknown identities and
fabricated metadata are rejected. See [fields](field-dictionary.md) and
[limitations](limitations.md).

## Verification and reuse

    python -I -X utf8 scripts/self_test.py
    python -I -X utf8 scripts/run_dev_benchmark.py

The regression suite uses synthetic fixtures and is offline. The development
benchmark uses public Crossref and Europe PMC snapshots and explicit work-level
labels. Modify the query plan or synonym groups for a new research question.
The results are local development measurements, with no official score claim.
