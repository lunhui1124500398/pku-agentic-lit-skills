# Field dictionary

All files are UTF-8 JSON or Markdown. Identifiers are observed values normalized for
matching. Empty or null metadata denotes unavailable evidence. `short_id` (W1, W2...)
is stable for a given input inventory and extraction run; use it for joins.

## work/facts.json

| Field | Contents |
|---|---|
| case_id | Supplied case identity |
| contract_summary | Schema checklist; complete contract remains in case.json |
| inventory | Input paths, format, bytes and record count; PDF/generated text page count when available |
| works | All merged clusters, canonical bibliographic fields, alternate_ids, sources, field_sources, conflicts, versions, source_ids, import_states and import_state |
| dedup_clusters | short_id, record_id, member_count and observed merge reasons; join to works for members and conflicts |
| reference_graph | source, target, direction (cites or cited_by), context and original provenance |
| incremental_state | Explicit local baseline, incoming, staged, overlap, new and unknown sets; baseline_present and per-work changes with original state anchors |
| pdf_digest | Actual PDF title/identifier/year, extraction_method, page_count, abstract_excerpt, body_preview (up to 1200 chars), text_file and reference_count |
| pdf_label_discrepancies | Observed PDF file, contradicting label, field and values; topic signals are advisory |
| warnings, advisory_notes | Errors, omissions and extraction qualifications |
| known_ids | DOI, PMID, PMCID and arXiv identifiers observed in sources and citations |

Source anchors use file and locator; field_paths preserve the original metadata field.
Versions retain individual title, DOI, alternate identifiers, year, venue, type and
source provenance. A PDF may correspond to a different version than the primary record.
Raw PDF full text is available only in pdf_texts/<hash>.txt with [page:N] boundaries.

## work/search_evidence.json

| Field | Contents |
|---|---|
| ranked_works | short_id, score, rank, query_matches, matched_evidence and import_state |
| query_matches | round, query_id, matched_terms, score, subquestion_ids (when supplied) |
| matched_evidence | field, file, locator, terms, snippet (<=350 chars); body_text is a field label only |
| query_trace | Original and expanded query, hits, hit_count, new_count, filters, nonmatch_count, traversal provenance |
| round_summaries | Per-round hit, new and cumulative counts |
| reference_links | Original reference_graph edges plus resolved source_record_ids and target_record_ids |
| filtered_works | Works affected by explicit metadata filters, with reasons |
| dedup_clusters, incremental_state | Same compact summaries as facts.json |

output/query_trace.json is the audit sidecar for executed rounds. output/result.json
follows the particular case's output_contract. It is authored by the agent.
work/audit_report.json contains valid, errors (path/error), and warnings (path/warning).
