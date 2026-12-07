# Output contract mapping

Read the actual case contract before any search. case_io.contract() recognizes JSON Schema, wrappers such as result.json or json_schema, object field dictionaries, and named fields lists. It recursively maps standard field aliases and supports nested properties/items, nullable types, enums, local $ref, common composition and constraints. The contract check reports detected mismatches and unmapped/null fields. JSON Schema dialect features beyond the implemented validator should be checked against the actual case manually.

| Concept | Canonical key | Typical alternative |
|---|---|---|
| Input identity | case_id | input_id |
| Complete observed candidates | candidates | candidate_set, papers |
| Selected/provisional ranking | ranked_results | results, ranked_papers |
| Exclusions | excluded | exclusions |
| Query plan | query_plan | search_plan |
| Executed steps | query_trace | query_log, search_history |
| Version clusters | dedup_clusters | merge_records |
| Source locations | sources | provenance |
| Citation/retained graph | reference_graph | citation_graph |
| Local import comparison | incremental_state | import_state |
| Import actions | change_records | import_changes |
| Quality counts and issues | quality_audit | audit |
| Evidence limits | uncertainty | limitations, gaps |

At record level, map journal to venue, publication_year to year, rationale to relevance_rationale, evidence to matched_evidence, and source path to file. Use original strings, numbers and arrays without changing facts. Each candidate's record_id links the audit files.

## Handling unusual contracts

Open contract_check.json and the original contract. If a field is specific to the case, identify its semantic meaning and locate the relevant observed canonical values, raw source or trace. Write /app/work/contract_map.json with output field names or paths as keys and canonical paths relative to the current object as values. For example:

    {
      "$.search_question": "query_plan.research_question",
      "$.new_imports": "new_candidates",
      "$.new_imports[*].publication_title": "title",
      "$.paper_names": "candidates",
      "$.paper_names[*]": "title"
    }

The selector "." copies the current canonical object for nested wrappers. Finalize and validate again with the mapping file. It selects observed canonical values and never creates new data. For an unfamiliar enum, map observed statuses only when the meanings agree. Empty arrays/objects can represent no observed evidence. Missing numeric/boolean values must remain unknown unless the schema defines a legitimate missing representation. Do not insert arbitrary zero, false, fake DOI or fake paper. If a contract has an impossible required type or minItems constraint, explain the exact field in uncertainty and retain a valid-as-far-as-possible partial artifact.

For a contract with additionalProperties: false, the main result follows the declared fields. The comprehensive canonical result remains under work and supplementary evidence JSON remains under output. The case identifier must be present when allowed by the declared object shape. If nested result wrappers are used, ensure input identifier is in its designated field.

Run validate_result.py after finalization. It independently rescans original sources and checks projection consistency, identifiers, metadata values, evidence excerpts and source locations. It measures structural and source consistency. The agent must still reason about scientific relevance and field meanings.
