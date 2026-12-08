# Limitations and failure handling

## Evidence scope

All source material is supplied offline. A database snapshot can document records
and citations present in the snapshot at its collection time. It cannot independently
establish worldwide completeness, current database contents or scientific novelty.
A missing DOI, missing abstract or missing reference must be treated as a metadata
or coverage gap. Local-library novelty requires explicit baseline/import evidence.
When a local state is unknown, preserve that uncertainty.

## Extraction

PDF readers and optional OCR have different coverage and reading order. Scans,
unusual fonts, encryption, embedded tables, diagrams, equations or rotated text
may prevent reliable extraction. OCR is limited to early pages with a time budget.
The standard-library PDF fallback handles simple uncompressed literal streams.
Text files are capped at 200,000 characters per PDF; longer documents may have
unavailable tail text in the searchable representation. Use actual source pages
to resolve important ambiguities.

Title, author, date and venue extraction from citation strings is heuristic. Short,
bare ID-only references are retained as endpoints and known IDs, so an unresolved
reference can be traced even when searchable bibliographic metadata is absent.
Inspect the original record before asserting that a parsed title or field is correct.
Explicit title/identifier variants can be inconsistent because of different versions,
database errors, or incorrect labels. The extractor records these conflicts and
PDF-label discrepancies for review.

## Identity, retrieval and scientific judgment

Typed identifiers and conservative version matching reduce incorrect merges.
Metadata collisions, incomplete versions, works with similar titles, and ambiguous
endpoint keys can still leave a true match unresolved. Distinct works may share local
labels while source IDs lack namespaces. Review retained versions and merge reasons
when identity matters.

Field-weighted Boolean/BM25 retrieval and graph expansion favor textual relevance
and retained citation links. A lexical hit or citation relationship alone cannot
determine scientific suitability, claim quality or evidence strength. Abbreviations
can be ambiguous, related methods may be tangential, and missing text can cause zero
hits. Examine zero-hit candidates, exclusions, PDF content and scope-specific
requirements before assigning final screening decisions. R3 follows one hop per
expansion round from bounded seeds, using only observed directed edges with uniquely
resolved endpoints.

## Contract projection and audit

The dependency-free schema checker supports its implemented local JSON Schema subset,
including types, properties, required fields, additionalProperties, local references,
compositions, bounds, enums, const and uniqueness. Complex or unsupported constructs
may require a case-specific builder. The automatic draft provides a starting point
when real evidence satisfies the schema. It can reuse compatible observed records,
source anchors and a review note for unfamiliar required arrays. If there are too few
distinct compatible items to meet a minimum, the draft remains unsatisfied and
`draft_validation.json` records diagnostics. A schema cannot create new evidence.

The audit verifies deterministic constraints and catches common unsupported claims.
It checks known identifiers, observed file anchors, PDF page ranges and verbatim
excerpts, citation directions, unrelated identifier/title pairings and explicit
local-state assertions. JSON locators can be coarse or derived. Unresolved paths
produce warnings instead of forcing unnecessary repair of otherwise valid source
anchors. Review those warnings for downstream usability and precision.

Audit validity indicates the implemented checks passed. Scientific interpretation,
relevance, prose quality, evidence sufficiency and nuanced causal claims still
require expert review. A partial result can pass a schema that permits partial status;
review status and unresolved limitations before declaring scientific completion.

## Recovery

Inspect extraction warnings, `facts.json`, `search_evidence.json` and original files.
If a source is unreadable or evidence remains incomplete, explain the gap in an
allowed uncertainty or limitations field. When the automatic draft fails, use
`draft_validation.json` to identify unsatisfied constraints. When a custom result
fails, use `audit_report.json` to locate the precise JSONPath, revise the builder
and rerun. The audit preserves the submitted result. Changes to the scientific
question, filters or source corpus require a fresh search and contextual screening.

The public development corpus and synthetic self-tests are small, reproducible checks.
A passing development gate demonstrates these measured behaviors and cannot determine
a future official evaluator score.
