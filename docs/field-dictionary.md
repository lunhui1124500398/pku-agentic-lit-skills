# Field dictionary

The case output_contract determines result.json's exact shape. The table
describes the canonical schema before projection; aliases and nested
structures are supported through [contract mapping](../references/output-contract-mapping.md).
Absent values are empty strings/lists or null according to observed type.
Fields outside a narrow contract remain in separate output artifacts.

## result.json / canonical_result.json

| Field | Type and meaning |
|---|---|
| case_id | string; original case identifier |
| status | string; partial, complete or success according to contract |
| research_question | string; actual plan question |
| search_scope | string; provided source boundary |
| subquestions | array of {id, question} |
| inclusion_criteria, exclusion_criteria | string arrays; case-specific criteria |
| query_plan | object; executed plan below |
| candidates, ranked_results, excluded | arrays of candidate objects; all, include/borderline, and exclude respectively |
| new_candidates, overlap_candidates | arrays of candidates matching incremental categories |
| sources | array of source objects |
| query_trace | array of query-step objects |
| dedup_clusters | array of cluster objects |
| reference_graph | array of edge objects |
| incremental_state | object; local import comparison below |
| change_records | array of {record_id, action, states, sources}; action overlap_existing or new_to_local_baseline |
| quality_audit | object; counts, review and coverage summaries below |
| source_coverage | array of {database, candidate_count, record_ids, files} |
| uncertainty | string array; coverage limits, missing facts, fatal warnings and advisories |
| advisory_notes | string array; informational notices |

### Candidate object

| Field | Meaning |
|---|---|
| record_id, short_id | deterministic work hash and rank-based C1/C2 identifier assigned on execute |
| title, doi, pmid, pmcid, arxiv_id | observed bibliographic title and normalized identifiers |
| authors, year, venue, abstract, keywords, type | author list, year integer/null, publication venue, observed abstract, keyword list, publication type |
| body_text | cleaned full text, up to 60,000 characters with [page:N] markers |
| citation_count, open_access | observed count integer/null, boolean/null |
| url, publication_status, full_text_status | observed URL and status; local_pdf or unverified for full text |
| score, rank | numeric retrieval score, final integer rank |
| decision | include, exclude, borderline |
| relevance_rationale | human/agent or provisional reason |
| matched_evidence | array of {field, excerpt, sources, terms?, locator?}; page:N for PDF matches |
| query_matches | array of {round, query_id, matched_terms?, score, subquestion_ids?, edge?} |
| filter_reasons, subquestions | string arrays; mechanical exclusion reasons and linked subquestions |
| sources | source objects for every original occurrence |
| field_sources | object mapping field to the supporting source objects |
| alternate_ids | object mapping each strong ID field to observed distinct strings |
| versions | original observed {title, doi, pmid, pmcid, arxiv_id, year, venue, type, sources} |
| conflicts | array of {field, values:[{value,sources}], kind?}; kind pdf_json_discrepancy marks observed PDF/JSON differences |
| references | observed raw outgoing references |
| source_ids, import_states | lists of source IDs and explicitly observed states |
| reference_context, reference_context_sources | retained edge context text and {excerpt,sources} entries |

A source object contains file (relative path), locator (JSONPath, line/row,
page:1/metadata or reference locator), database, and optionally extraction,
title_heuristic, pdf_label, field_paths, state, source_id, query_hint,
query_rounds and query_rounds_scope. Source evidence identifies the observed
field value; a graph evidence source locates a retained edge.

A query step contains round, query_id, query, original_query, terms,
subquestion_ids, hit_count, new_count, hits (record IDs), filtered
({record_id,reasons}), nonmatch_count and optionally seed_count.
Graph steps omit lexical query fields.

A cluster contains record_id, canonical_title, canonical_doi, member_count,
merge_reasons, versions, conflicts and sources. An edge contains source,
target, direction (cites or cited_by), context, provenance (source object),
source_record_ids and target_record_ids; unresolved IDs are empty arrays.

Quality audit contains parsed_records, unique_candidates,
duplicate_records_merged, query_hits, semantic_reviewed, unreviewed, included,
borderline, excluded, conflict_clusters, missing_doi, missing_abstract,
invalid_decisions, advisory_notes, inventory, api_status (offline skip), 
subquestion_coverage ({subquestion_id,question,candidate_ids,included_ids})
and round_summaries ({round,hit_count,new_count,hits,new_hits}).

## query_plan.json

| Field | Meaning |
|---|---|
| research_question | string |
| subquestions | array of {id, question} |
| inclusion_criteria, exclusion_criteria | arrays of strings |
| concepts | optional descriptive concept/terms groups |
| filters | object with year_min, year_max (integer/null), exclude_types (strings), require_doi (boolean) |
| rounds | array of {id, purpose?, queries, follow_references?, seed_dois?, seed_records?} |
| queries | strings or objects with id, query/expression (Boolean), terms (strings), synonyms (groups), subquestion_ids |
| endpoints | legacy requested endpoints, skipped in offline execution |

## agent_decisions.json

Use either {"decisions":[{"short_id":"C1","decision":"include","relevance_rationale":"..."}]}
or {"decisions":{"C1":{"decision":"include","relevance_rationale":"..."}}}.
IDs may be short_id, record_id, candidate_id or observed DOI. Dict keys identify
the candidate. Optional subquestions/subquestion_ids are string arrays.
Optional matched_evidence is an array of strings or {field,excerpt} where
field is title, abstract, body_text, venue or reference_context.
Decision values include/exclude/borderline; empty generated template slots are
ignored. The rationale explains relevance. Unverified quotes are replaced by
verified evidence; explicit conflicting metadata is rejected.

## incremental_state.json

scope describes the organizer-local snapshot. baseline, incoming, staged,
overlap, new, unknown are arrays of record IDs. baseline_count, incoming_count
and new_count are integers. A staged or new record that overlaps existing
is overlap; a staged or new record without existing is new-to-local-baseline.
Unlabeled records are unknown. change_records records relevant source states.

## validation.json

| Field | Meaning |
|---|---|
| valid | Boolean; schema, projected result and evidence passed |
| errors | array of human-readable violations |
| identity_fields_checked | integer; checked title/DOI slots |
| source_records_checked | integer; parsed local records |
| candidate_clusters_checked | integer; canonical cluster count |
| scope | string; scope of validation |

contract_check.json contains valid, errors and unmapped_or_missing (schema
paths). PDF digest records file, extraction_method, title, doi, year,
page_count, abstract_excerpt, body_preview, reference_count, text_file.
