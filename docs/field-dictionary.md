# Field dictionary

The case's actual output contract controls the final result. The following definitions
describe predictable intermediate artifacts that can be joined by `short_id` (W1,
W2, etc., assigned during extraction). Missing or empty metadata indicates unavailable
evidence. Preserve relevant provenance when transferring fields into the case schema.

## work/facts.json

| Field | Meaning |
|---|---|
| case_id | Identifier copied from the case |
| contract_summary | Concise, recursive description of the required result structure |
| inventory | Files, format, byte and record counts; generated PDF text entries and page counts |
| works | Merged bibliographic records with canonical metadata, alternate IDs, source anchors, versions, field provenance, conflicts and import state |
| dedup_clusters | Member counts, work IDs and reasons for grouping observed versions |
| reference_graph | Original source and target endpoints, direction, context and provenance |
| incremental_state | Baseline, incoming, staged, overlap, new and unknown work memberships, change records, baseline evidence |
| pdf_digest | Actual extracted title/DOI/year, extraction method, page count, bounded abstract/body preview and text file |
| pdf_label_discrepancies | Associated file, differing field and actual/label values, including advisory topic mismatch |
| known_ids | DOI, PMID, PMCID and arXiv identifiers observed in source material or citations |
| warnings | Source reading and resource-discovery issues |
| advisory_notes | Extraction caveats and initial checkpoint constraint diagnostics |

### Merged works

The canonical record can contain title, abstract, authors, year, type, venue, URL,
keywords, global identifiers, source_ids and bounded reference_text. Available
metadata is chosen from observed versions. Important supporting fields include:

| Field | Meaning |
|---|---|
| short_id / record_id | Run-local merged work identifier |
| alternate_ids | Observed identifiers grouped by type, including version identifiers |
| sources | File and locator provenance for observed records, with relevant state and source metadata |
| field_sources | Anchors for the selected canonical fields |
| versions | Observed versions, retaining their source records |
| conflicts | Field values and their provenance when observations disagree |
| reference_text | Bounded original unstructured reference/citation text if available |
| import_states | Explicit observed source-state labels |
| import_state | Reconciled per-work status; used with incremental_state |

A `title_from_reference` flag in a source anchor identifies citation-derived title
metadata. The canonical title favors explicit titles. Keep version-level title
variants and conflicts when explaining disagreements or choosing a preferred version.

### Graph directions and provenance

- `cites` means the recorded source cites the recorded target.
- `cited_by` means the recorded source is cited by the recorded target.
- `undirected` means the supplied evidence does not establish a direction.

Endpoint values may be identifiers, structured identifiers, source-local IDs or titles.
Graph linking yields work IDs only for uniquely resolved endpoints. Retain the
original provenance even when a version is merged into a single work.

### Source anchors

Source anchors pair a relative `file` from the inventory with `locator`.
Common examples include `$`, `/`, `$.message.items[0]`, `/records/0`, `row:2`,
`line:1`, and `page:3`. The last form references a one-based PDF page.
Some anchors also expose `field_paths` describing exact source fields. A coarse
JSON locator may be accepted with a warning if its path cannot be verified.

PDF excerpts should cite the correct `pdf_texts/<hash>.txt` file and `page:N`,
so the audit can compare the excerpt verbatim after case/whitespace normalization.
The PDF digest links that extracted text file to the original PDF.

## work/search_evidence.json

| Field | Meaning |
|---|---|
| ranked_works | Work ID, rank, final score, matched boolean, filtered reasons, query matches, evidence, import state |
| query_matches | Round, query ID, matched terms, score/contribution and optional subquestions; reference traversal also has seed IDs and directions |
| matched_evidence | Field, source file, locator, observed terms and bounded snippet (up to 350 characters) |
| query_trace | Original and expanded query, terms, hits/hit count/new count, filtered results and traversal provenance |
| round_summaries | Round ID, hit count, new count and cumulative unique hit count |
| reference_links | Reference edges augmented with resolved source/target record IDs |
| filtered_works | Work IDs with explicit filtering reasons |
| dedup_clusters / incremental_state | Extraction summaries repeated for convenient synthesis |

For a R3 retained-reference query, `traversals` records the linked work,
`seed_short_ids` and original `edge`; the query match records support and
citation direction. Interpret scores as reproducible lexical/graph retrieval signals.
Zero-hit and filtered works remain present for review. Multiple query hits within a
round share the best score in the final aggregation.

## Other work and output artifacts

| Artifact | Meaning |
|---|---|
| fact_pack.md | Compact extraction brief, discrepancies, PDF digest and contract checklist |
| search_brief.md | Compact round funnel, ranked candidates and representative anchors |
| query_plan.json | Query plan, including explicit seeds and filters if supplied |
| pdf_texts/<hash>.txt | Capped page-marked extract, only in work |
| case_contract.json | Case identity and output schema fallback for search |
| .auto_draft_hash | SHA-256 of the extraction checkpoint or most recent script-owned result |
| draft_validation.json | Diagnostics when an automatic draft fails validation or audit |
| audit_report.json | valid, errors and warnings, with JSONPath and diagnostic message |
| output/query_trace.json | Search scope, query traces and round summaries |
| output/result.json | Exact case-defined contract; provisional automatic or agent-authored result |
| output/report.md | Rationale, uncertainty, scientific review, evidence and source discussion |

The agent's final result should use fields allowed by the contract. Copy only relevant
values and retain bounded evidence snippets, explicit local-state information and
scientific reasoning. The search and extraction artifacts support review of facts and
retrieval decisions; they need not all be copied into a compact submission.
