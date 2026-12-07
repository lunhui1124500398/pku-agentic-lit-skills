# Deduplication and provenance

## Identity rules

1. Normalize DOI URL prefixes, URL escaping and case. Preserve observed PMID, PMCID and arXiv IDs. Exact shared strong IDs link records.
2. For absent or differing identifiers, compare NFKC/case-folded alphanumeric title fingerprints, optionally the title before a colon or a dash, first-author surname and publication year. For preprint versus journal/conference versions, the year difference may be up to two and content-word Jaccard overlap of at least 0.85 on at least four common tokens can support a link. Distinct conflicting journal DOIs stay separate on title-only evidence. Missing authors or years require conservative handling.
3. Choose a well-described formal publication when observed. Keep all variants and conflicts, including year, title, DOI, venue, abstract and snapshot citation counts. A merge links versions. Each field retains the version that supplied it.

Each canonical cluster has a deterministic record_id, sources, field_sources, alternate_ids, versions and conflicts. For ambiguous titles or weak identifiers, inspect the original locations before accepting a cluster. An identifier-only reference has unverified title and abstract.

## Source locations

- JSON uses the relative input filename and a path such as $.message.items[0].
- JSONL uses a line number and nested path. CSV/TSV uses the original row. RIS/BibTeX and labeled text use line numbers.
- XML uses its parsed element path. PDF uses extraction method, page/metadata location and page:N for body evidence. Heuristic titles require checking against actual page text.
- Incoming cited_by and outgoing cites edges retain their original locations and resolved cluster IDs. An unresolved target is still an observed edge, with unknown bibliographic identity.
- Each query match has round and query ID, matched terms and score. Excerpts bind to concrete field_sources. Every source occurrence in a cluster survives merging.

## Local incremental imports

Compare normalized identities from explicit existing/imported/baseline and incoming/new/delta/staged states. Report overlap separately from new-to-local-baseline identities. Staged entries remain staged until evidence says they were imported. Unknown labels or absent states do not imply new. No changes are made to the input library.

Relevance, evidence and bibliographic identity are distinct. Use actual title/abstract excerpts for decisions, preserve conflicts, and report missing metadata and ambiguity.
