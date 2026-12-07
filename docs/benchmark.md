# Public-paper offline development ablation

**Development only. Official evaluation claim is false.** These measurements
come from bundled public Crossref REST API and Europe PMC snapshots under
benchmark/public_dev_corpus/. They are not an official Harbor score, and the
three organizer cases are excluded.

The snapshots contain 100 parsed record occurrences (including reference
stubs and duplicate bibliographic records). The fixed question concerns
computational protein structure prediction methods and supporting resources.
Both arms receive the same snapshot files and use explicit labels for eleven
relevant works, three preprint/publication DOI pairs and six conflict events.
The labels, DOI mappings, and query plans are declared in
[run_dev_benchmark.py](../scripts/run_dev_benchmark.py) and can be audited
against the original snapshots. Unlabeled works receive grade zero in this
small experiment. Relevance grades are 3 for direct methods, 2 for workflows
or resources, and 1 for supporting benchmarks or resources.

- Baseline uses the single literal phrase in title/abstract, occurrence count
  ranking, and exact DOI or exact case/whitespace-normalized title deduplication.
  It also reports conflicting DOI/year values within its groups.
- v2 uses multiple query rounds, equivalent terminology expansion, retained
  reference traversal, version-aware deduplication and field-weighted
  BM25/coverage ranking. Neither arm uses agent screening.
- Precision@5 counts unique relevant works in the first five slots (duplicate
  works contribute zero). Recall@10 divides unique relevant works in the first
  ten slots by eleven. nDCG@10 uses graded gain 2^grade - 1 and log2 discount;
  repeats have gain zero. Version-Dedup F1 is pairwise over distinct DOIs,
  against the three declared version pairs. Conflict Detection Rate is the
  fraction of six declared field/cluster discrepancies detected (including
  observed version DOI differences). Query-Round Incremental Recall is the
  number of newly retrieved labeled works divided by eleven, before top-k
  truncation.

## Results

| Metric | Baseline | Skill v2 |
|---|---:|---:|
| Precision@5 | 1.000000 | 1.000000 |
| Recall@10 | 0.454545 | 0.909091 |
| nDCG@10 | 0.804047 | 0.880485 |
| Version-Dedup F1 | 0.000000 | 1.000000 |
| Conflict Detection Rate | 0.166667 | 1.000000 |
| Query-Round Incremental Recall R1 | 0.454545 (5) | 0.454545 (5) |
| Query-Round Incremental Recall R2 | N/A | 0.363636 (4) |
| Query-Round Incremental Recall R3 | N/A | 0.181818 (2) |

The recall denominator is eleven throughout. v2 retrieves all eleven during
the three rounds and ranks ten of them in its first ten slots. It detects
three of three version pairs and six of six labeled conflict events. The
baseline detects zero version pairs and one conflict event.

## Reproduce

From the Skill root, with Python 3.10+:

    python -I -X utf8 scripts/run_dev_benchmark.py

This overwrites [dev_benchmark_metrics.json](../benchmark/dev_benchmark_metrics.json)
with measured results and prints the same values as JSON. No network requests
are made. This is a small, purposive benchmark with hand-coded labels and
partial snapshot coverage. It measures the combined changes, not the
individual causal contribution of each component or generalization to other
topics, PDFs, or official evaluation cases.
