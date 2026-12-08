# Limitations

- Coverage is the supplied offline corpus, retained citations and local state. No
  remote API queries, live verification, global novelty or completeness claims.
- PDF parsing may be unavailable, especially for image-only pages, unusual fonts,
  encrypted pages and tables. Optional OCR reads only the first two pages. The
  standard-library literal-stream fallback is limited to simple uncompressed PDF
  streams. Page counts may be unknown for incomplete extraction. Original files
  remain necessary for ?lossless? verification of bounded metadata and previews.
- PDF title, author, abstract and topic heuristics require scientific verification.
  A discrepancy is evidence of a label mismatch or potential mismatch, with its
  underlying values retained. A filename is never proof of scholarly identity.
- Version matching is conservative. Missing author/year evidence can prevent a merge.
  A known identifier is observed locally, which alone does not validate its accuracy.
- BM25 is lexical. Synonyms and graph expansion can retrieve tangential papers.
  Review every candidate against the scientific question, including zero-hit papers.
- Incoming without a baseline is not proof of novelty. Staged items require explicit
  state or local reconciliation. Absent state is unknown.
- The dependency-free schema evaluator supports the documented JSON Schema subset,
  including local $ref, compositions and bounds. Remote references and other
  unlisted JSON Schema vocabularies are not supported. Some contracts cannot admit
  an honest schema-valid partial result (e.g. success-only enum or required known
  identifiers); the initial checkpoint remains partial and reports the constraint.
- The audit detects identifier, provenance, direction and overclaim violations through
  deterministic rules. It cannot independently validate paraphrases, full scientific
  correctness, all natural-language claim formulations or whether a source supports
  a nuanced scientific inference. The agent is responsible for these.
- Public dev labels are a small manually specified topic set. Local timing and size
  metrics depend on the machine and available tools; no Harbor score is inferred.
