# Limitations and error handling

- Scope is the supplied local files, organizer import state and retained
  citation graph. Missing records and citation counts reflect snapshot
  coverage. New means new to the organizer-local baseline.
- PDF extraction depends on available local engines. Scanned/image-only pages
  require OCR outside the Skill; raw PDF Info supplies only observed metadata.
  Reading order, wrapped titles, summary heuristics, accents, math and
  reference headings may be imperfect. Consult pdf_digest.json and page text.
  Search indexes up to 60,000 cleaned characters per PDF, while extracted
  page text is exported separately.
- Citation traversal follows observed incoming and outgoing one-hop edges
  from matched seeds in round three. Identifiers are preferred; unresolved
  author-year/numbered reference text remains an edge with uncertain identity.
- Version links rely on observed identity, title similarity, author and year.
  Changed titles, author order, missing years or overlapping groups can
  prevent merges. Similar titles with different first authors and conflicting
  publication DOIs stay separate. A PDF/JSON label discrepancy is visible
  without forcing a merge. Raw differences in formatting or version dates may
  be harmless; all observed differences remain auditable.

## Failure matrix

| Condition | Handling | Final status impact |
|---|---|---|
| No usable bibliographic record | Preserve inventory and uncertainty | partial |
| Unreadable or structurally invalid source | Record fatal warning and keep usable records | partial |
| Malformed optional JSONL line | Skip the line, retain advisory | none |
| PDF title/summary heuristic or Info-only metadata | Record advisory and preserve observed facts | none if record usable |
| PDF no text or metadata | Record warning | partial |
| Missing optional metadata or unknown import state | Preserve uncertainty | none |
| Required field cannot be projected or contract fails | Preserve missing fields and validation errors | partial |
| Missing plan | Execute lexical fallback and record plan | partial if no query executed |
| Missing agent review | Retain provisional lexical decision and disclose coverage | none |
| Optional quote is absent or unverified | Attach verified lexical/field anchor, record dropped quote | none |
| Unknown or contradictory identity / injected metadata | Reject decision and report invalid ID | partial |
| Explicit mechanical filter contradicts inclusion | Keep filter exclusion, disclose override | none |
| Source or contract validation fails | Record errors, retain partial result | partial |

Cases with status enums receive complete when allowed, otherwise success
when allowed. When a schema excludes partial, failures may also surface as
contract errors. A clean validation report attests to local consistency;
semantic relevance and scientific claims still require review.
