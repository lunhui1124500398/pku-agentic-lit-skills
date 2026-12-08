# Public development benchmark (v4)

## Dataset and comparison

The bundled public development corpus contains fixed Crossref and Europe PMC
snapshots. Evaluation uses 11 manually graded relevant works, three labeled
preprint/formal version pairs and six labeled DOI/year conflicts. Embedded citations
and unrelated records help exercise extraction and precision. The source snapshots
remain byte-for-byte fixed. The benchmark script performs all processing offline
in a temporary working directory.

The baseline groups exact identifiers/titles and searches a single literal phrase.
The v4 engine uses the same fixed source snapshots and a three-round plan with
focused retrieval, expanded terminology, and retained citation traversal.
Metrics use the positive-ranked work IDs and the version/conflict labels in the
benchmark script. Aliases belonging to a labeled version pair are counted as a single
work for retrieval. This keeps multiple versions from inflating recall.

## Metric definitions

| Metric | Definition |
|---|---|
| Precision@5 | Number of relevant unique works credited in the first five positive-ranked entries, divided by five |
| Recall@10 | Unique graded works found in the first ten positive-ranked entries, divided by the 11 labeled relevant works |
| nDCG@10 | Normalized discounted cumulative gain using graded relevance weights and rank discounts |
| Query-Round Incremental Recall | Newly observed graded works in each round divided by all 11 labeled relevant works |
| Version-Dedup F1 | Pairwise F1 comparing DOI pairs grouped into the same merged record with the three labeled version pairs |
| Conflict Detection Rate | Detected labeled DOI/year conflicts divided by the six labeled conflicts |

The benchmark also reports raw extracted records, runtime, serialized search evidence
size and facts size. Runtime and artifact sizes are descriptive and depend on the
local runtime. Raw extraction counts can change as record-entry gates improve.

## Release gates and measured v4 result

| Gate | Required | v4 |
|---|---:|---:|
| Precision@5 | 1.0 | 1.0 |
| Recall@10 | >= 10/11 (0.909091) | 0.909091 |
| R3 incremental relevant works | >= 2, or >= 10 cumulative with genuine R3 traversal | 2 (11 cumulative) |
| Version-Dedup F1 | 1.0 | 1.0 |
| Conflict Detection Rate | 1.0 | 1.0 |

The unchanged corpus yields 73 raw extracted records, 0.924866 nDCG@10,
and R1/R2/R3 increments of 5/4/2 relevant works. All three labeled version pairs and
six labeled conflicts are recovered. See the generated
[dev_benchmark_metrics.json](../benchmark/dev_benchmark_metrics.json) for the full
baseline comparison and latest recorded run.

## Reproduction

From the skill directory, run:

```sh
python -I -X utf8 scripts/self_test.py
python -I -X utf8 scripts/run_dev_benchmark.py
```

Use a real CPython 3.10+ interpreter. The first command constructs independent
synthetic fixtures and runs actual CLI entry points in temporary locations. It
covers bibliographic formats, reference-entry admission and import inheritance,
typed graph endpoints and numbered sequel matching, version conflicts, R3
traversal, nine real multi-page PDF fixtures, nested strict contracts, custom-array
fallback and impossible minima, JSON root/parent/coarse locator handling, automated
draft creation and custom-result protection. Adversarial cases check fabricated
IDs, unknown source files, out-of-range PDF pages, nonverbatim PDF snippets,
unsupported edge directions, identity conflicts and unsupported global claims.
It prints a compact JSON summary and stress artifact sizes.

The second command asserts all five release gates before refreshing the metrics
JSON. For portability, reproduce both scripts in an environment with PyMuPDF and
in an environment with only the standard library. Optional installed PDF command-line
tools may affect which extraction method runs. Both configurations require no
network access or pre-existing generated work files. A failure returns a nonzero exit
code; inspect its fixture, schema/audit diagnostic or metric assertion.

The packaged metrics declare `development_only: true` and
`official_evaluation_claim: false`. The benchmark supports repeatable local
development and regression detection. Official Harbor results are measured separately.
