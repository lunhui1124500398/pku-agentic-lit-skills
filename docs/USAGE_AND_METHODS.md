# Usage and methods

## 1. Runtime and input layout

Use Python 3.10+ with its standard library. Extraction recognizes local JSON and
JSONL/NDJSON snapshots, XML, CSV/TSV, BibTeX, RIS, labeled plain text and Markdown, and
PDF documents. It inventories YAML resource manifests and follows explicit permitted
local resource paths. Unsupported or malformed sources are inventoried and reported
where possible. No external database or service is required.

The case's `output_contract` defines the mandatory result structure. The task text and
case question define scientific intent. Treat source-file names, manifest labels, and
database metadata as evidence requiring comparison with the actual records.

| Flag | Scripts | Default and meaning |
|---|---|---|
| --case | extract, search, audit | /input/case.json, exact case contract |
| --task | extract, search | /input/task.md, task text |
| --input-root | extract | /input, directory to scan |
| --work | all three | /app/work, intermediate artifacts |
| --output | all three | /app/output, deliverables |
| --plan | search | /app/work/query_plan.json, query-plan file |
| --auto-plan | search | Generate a lexical plan if the specified plan is missing |

For a custom layout, explicitly pass `--plan work/query_plan.json` as well as
`--work work`. The default plan path is independent of the work directory flag.
Keep the work and output directories outside the input root to avoid indexing
previous results. The audit resolves input JSON locators relative to the case directory,
so keep the case at the root of its source tree.

### PDF reader selection

The extractor attempts reading-order pdftotext (Poppler), then PyMuPDF (`fitz`),
pypdf, and layout-mode pdftotext. If local pdftoppm and tesseract are available,
a bounded early-page OCR attempt can recover text from scanned documents. A
standard-library literal-stream parser covers simple, uncompressed PDFs when
optional tools are missing, with document metadata as a final source of information.
Tool availability, timeouts and extraction limitations affect coverage. Unicode, tables
and equations may require checking the original PDF.

The stored page-marked text is capped at 200,000 characters per document
in `work/pdf_texts/<hash>.txt`; the compact digest contains only previews and metadata.
Text fields in facts, search evidence and results remain bounded. The fact pack and
search brief are each limited to approximately 8 KiB for efficient agent inspection.

## 2. Fact extraction, identity and citation evidence

Run `scripts/extract_fact_pack.py` with the relevant input locations. The extractor
keeps original source-file and field/page locators. It recognizes Crossref-style
message/item records, Europe PMC result lists and citations, publisher metadata,
OpenAlex/Semantic Scholar-style objects and common bibliographic formats.

### Reference-entry admission

Reference and citation wrapper objects are traversed, including embedded references
in metadata and citing/cited paper wrappers. Parent library/import state is cleared
when entering a reference. An embedded entry becomes a searchable record if it has
a title with at least three content words, or a global ID (DOI, PMID, PMCID or arXiv)
plus a bibliographic attribute such as author, year, venue, abstract or unstructured
citation text. A bare ID remains in the known-ID set and graph as an endpoint.
This distinction restores useful citation recall while avoiding empty works and
incorrect claims about local import state.

Citation text can supply a parsed title, author, year, venue or identifier when
explicit metadata is absent. Its provenance marks a parsed title via
`title_from_reference`. When versions merge, an explicit title takes precedence.
Treat parsed fields as provisional metadata and inspect source records for ambiguous
author/title boundaries.

### Version-aware deduplication and local imports

Exact typed identifier matches are strong evidence. Cross-version title matching
also considers compatible content words, first authors, publication years and
preprint/formal publication relationships. Distinct numbered sequels or editions
are guarded against title-based false merges. The merged record keeps alternate
IDs, versions, field sources, conflicts and merge reasons, which allow reconciliation
to be inspected rather than silently discarded.

Local baseline/incoming/staged labels are collected from supplied snapshots and
their records. The state reconciliation preserves explicit memberships and derives
overlap and new-to-baseline only when there is supporting evidence. A citation by a
baseline paper does not imply membership in the local library. A work without
sufficient state evidence remains unknown or keeps its supplied state.

### Graph and PDF discrepancy evidence

An edge has a source, target, direction, bounded context and provenance. Explicit
outgoing and incoming relations are retained as `cites` and `cited_by`;
ambiguous relations are preserved as `undirected`. Duplicate source/target/direction
triples are consolidated. PDF citations can provide identifiers and contextual
anchors. The PDF digest and discrepancy list separately record actual extracted
titles/years/identifiers and conflicting label metadata. Address these discrepancies
before interpreting topic relevance.

## 3. Multi-round search

Write `work/query_plan.json` from the case question. The plan may use
`research_question`, subquestions, filters, and query objects with
`id`, `query` (or `expression`), `terms`, `synonyms` and
`subquestion_ids`. Round IDs and query IDs are recorded in the trace.

```json
{
  "research_question": "Optical calibration and uncertainty",
  "filters": {"year_min": 2015},
  "rounds": [
    {"id": "R1", "queries": [
      {"id": "Q1", "query": "title:interferometry AND calibration"}
    ]},
    {"id": "R2", "expand_synonyms": true, "queries": [
      {"id": "Q2", "query": "calibration OR \"instrument response\"",
       "synonyms": [["calibration", "calibrating"]]}
    ]},
    {"id": "R3", "follow_references": true, "queries": [
      {"id": "Q3", "query": "noise OR uncertainty"}
    ]}
  ]
}
```

Boolean expressions support quoted terms, field restrictions, parentheses and
precedence NOT > AND > OR. Adjacent terms imply AND. A `terms` list performs OR
matching. Searchable fields include title, abstract, authors, venue, year, DOI, PMID,
PMCID, arxiv_id, keywords, reference_context and body_text (the latter comes from
page-marked PDF files). `year:2020..2024` is a range expression. Filters can be
specified at the plan, round or query level and include `year_min`, `year_max`,
`exclude_types` and `require_doi`. A known excluded value is recorded with its
reason. Missing year metadata requires interpretation rather than an assumed date.

R1 uses focused concepts. R2 can expand alternative spellings, abbreviations,
translations and true synonyms. R3 searches gaps and optionally follows retained
directed references. A query-plan author can override `expand_synonyms` per round.

### Configuration

- `config/defaults.json` supplies active BM25 parameters (`k1=1.2`, `b=0.75`)
  and field weights. Titles receive 3.5, abstracts 1.5, keywords 2.0 and identifiers
  5.0. Reference context and PDF body text have lower weights. The limits section
  documents the package's bounded artifact policy, also enforced in the implementation.
- `config/synonym_rules.json` provides background equivalent-term groups, including
  British/American spellings, abbreviations and multilingual terms. Round/query
  customization is appropriate for the case. Review ambiguous acronyms and use
  distinct recall terms for broader related methods. The trace preserves original
  and expanded expressions.

The engine combines positive-term coverage and field-weighted BM25, retaining
original-source and page anchors. Titles available only from parsed citations receive
a 0.25 confidence multiplier. The final score sums each round's best match score,
reducing repeated-query inflation. Positive, non-filtered matches rank first;
all other works remain available for scientific screening.

### Retained reference expansion

When `follow_references` is enabled, a round can specify `seed_dois`,
`seed_records` or `seed_works`. Otherwise it selects up to ten positive-scoring,
non-filtered matches from search so far. Works are resolved with typed DOI, PMID,
PMCID, arXiv, source-ID and title keys. Ambiguous endpoint matches are left unresolved.
Unlabeled/undirected edges are not traversed. The engine examines the directed edges
incident to seeds in either traversal orientation, preserving the actual citation
direction. Candidate support is counted by distinct seed work and scored as
`0.35 + 0.10 * min(3, supporting_seeds) + 0.25 * matched_terms`.
Round filters still apply. The traversal trace records supporting seed IDs, directions,
original relation provenance and newly retrieved work IDs. A graph hit is a retrieval
signal that still requires screening.

## 4. Exact-contract synthesis and audit

Search first writes evidence, a ranked brief and the query trace. It then attempts
an automatic draft following the case's schema using the real search evidence.
Known semantic fields map to candidates, selected/excluded works, queries, sources,
clusters, import states, reference links, PDF discrepancies and uncertainty.
Recursive item projection handles strict nested property, required, enum, const,
local-reference and array constraints. For an unfamiliar required array with a
minimum length, compatible observed candidates, source anchors or the review note
can supply distinct items. Each fallback item must satisfy the item schema.
Mapped semantic arrays retain their appropriate evidence pool. If the available
evidence cannot satisfy a contract constraint, inspect `work/draft_validation.json`.

The extractor's first partial checkpoint and the auto-draft are recorded by a
SHA-256 marker in `work/.auto_draft_hash`. Only absent results or results matching
that marker can be refreshed. Agent-authored JSON can be written normally by
a case-specific `work/build_result.py`. Join facts and search evidence by short_id,
copy source anchors and observed fields, and provide a scientific inclusion/exclusion
rationale, subquestion coverage, limitations and an accurate report. Optionally call
`contract_tools.save_verified_result(result, case_path, work, output, report_md)`
from the builder to validate and audit before committing.

Run `scripts/audit_output.py` with the same case, work and output paths. It is
read-only for the result, writes `work/audit_report.json` and exits 0 for valid
results or 1 for validation failures. Unknown source files, contradictory identifiers
and titles, unsupported citation directions, fabricated global IDs, out-of-range
PDF pages and nonverbatim PDF excerpts are errors. JSON root locators `$` and `/`
and valid parent locators are accepted. Unresolvable coarse JSON locators generate
an `unverified JSON locator` warning while verified file membership remains strict.

## 5. Recovery and reproduction

- Review extraction warnings and PDF discrepancy records. If a PDF is unreadable,
  inspect source metadata and report any content gap in a schema-allowed field.
- A missing query plan is a CLI error unless `--auto-plan` is enabled. An existing
  plan always takes precedence over auto-plan generation.
- Read `draft_validation.json` for unsatisfied contract/evidence constraints or audit
  problems in the automatic draft. Use actual observed evidence or schema-permitted
  uncertainty to repair the result rather than inventing records.
- For audit errors, use the reported JSONPath to adjust the builder and rerun it.
  Review warnings, especially partial status or coarse metadata locators.
- Re-run the extraction and search for changed input. Verify that work artifacts and
  results have the same case identifier before finalizing.
- Execute both test scripts with the interpreter available locally. See
  [benchmark.md](benchmark.md) for metrics and [field-dictionary.md](field-dictionary.md)
  for intermediate data definitions.
