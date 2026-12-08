# Usage and methods

## Execution

Install the package at /skills/weekly-skill. Inputs default to /input/case.json,
/input/task.md and /input. Work files default to /app/work, deliverables to /app/output.

```sh
python -I -X utf8 /skills/weekly-skill/scripts/extract_fact_pack.py
python -I -X utf8 /skills/weekly-skill/scripts/run_search_engine.py
python -I -X utf8 /skills/weekly-skill/scripts/audit_output.py
```

The first and last commands accept --case, --work and --output. Extraction also
accepts --task and --input-root. Search accepts --plan, --case, --task, --work,
--output and --auto-plan. Write the exact-contract builder between search and audit.

## Fact extraction

The extractor scans local JSON/JSONL, XML, CSV/TSV, BibTeX, RIS, labeled text,
Markdown tables and PDF files. It preserves original file/field locations, extracts
bibliographic claims and reference/citation directions, and inventories unsupported
files or parse failures. Declared paths are confined to the supplied input and
organizer resource area. It writes an initial partial checkpoint if no result exists.
If the schema requires unavailable evidence, the checkpoint is honest and the
fact-pack records the unresolved schema constraints.

PDF extraction tries plain pdftotext, fitz, pypdf, layout pdftotext and optional
OCR on pages 1?2 under a 20-second OCR budget. A basic literal-stream fallback handles
simple uncompressed text PDFs, then Info metadata is used if text is inaccessible.
Actual first-page title, identifier, year and abstract previews are compared against
associated metadata and label keywords. Full plain page-marked text is capped at
80,000 characters per PDF and saved only in pdf_texts. Inspect the original PDF
when text is unavailable or reading order is uncertain.

Exact observed identifiers identify versions. Cross-version merges additionally
require compatible titles, matching first-author surname and publication years within
two years for a preprint/formal pair. Conflicting formal identifiers and different
first authors constrain merging. Field-level conflicts retain their own provenance.
Local import status is grounded in explicit snapshot labels.

## Query plan

Example query objects use `query` (or `expression`), or `terms` for OR matching.
Each round contains `id`, `queries`, optional `expand_synonyms`, `follow_references`,
and `seed_records` / `seed_dois`. Synonym groups may be lists of equivalent terms or
a mapping of a term to alternatives. Round 2 onwards expands equivalent concepts.
Combine phrases and distinct concepts using NOT > AND (including implicit AND) > OR.
Use parentheses and quoted phrases. Supported fields are title, abstract, body_text,
authors, venue, year (including 2020..2024), doi, pmid, pmcid, arxiv_id, keywords and
reference_context. Filters on plan, round or query accept year_min/year_max,
exclude_types and require_doi. Missing year remains unknown. Trace each filter decision.

Field-weighted BM25 combines term frequency, inverse document frequency and field
length, plus positive-term coverage. Scores are retrieval signals. A one-hop graph
follow round traverses both retained directions from matched or explicit seeds;
additional rounds can extend the traversal. Edges retain their original direction.
Search never writes result.json. Review all ranked works, including zero matches.

## Synthesis and audit

Contract normalization supports local JSON Pointer references, composition, field
lists and type dictionaries. Read the exact case-defined schema. Use a small builder
to join facts and search evidence by short_id, select the requested fields and add
scientific screening decisions and coverage limitations. Avoid copying the entire
fact pack into every contract branch. Write result.json and report.md directly.

The read-only audit checks schema, case identity, observed identifiers, source files,
page range, graph directions, label discrepancies, offline coverage assertions and
JSON size. Diagnostics identify JSONPaths. Fix the builder and rerun it and audit.
The audit report is in work/audit_report.json.
