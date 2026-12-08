# Public development benchmark

`python -I -X utf8 scripts/run_dev_benchmark.py` runs strictly offline using the
unchanged bundled Crossref (14 records) and Europe PMC (12 records) snapshots.
The topic is computational protein structure prediction. The script defines
work-level relevance grades, three known version pairs and six observed DOI/year
conflicts. Relevance grades are 3 for direct methods, 2 for workflows/resources,
1 for supporting methods, and zero for unjudged/irrelevant records.

Baseline: exact DOI/title grouping, single literal phrase, substring-count ranking.
v3: identical snapshots, version-aware clusters, three search rounds using the
same topic and alternative terminology, and retained-graph traversal. Query round
increments count newly retrieved graded works divided by total graded works.

The metrics are Precision@5 (fixed denominator 5), Recall@10 (unique graded works),
nDCG@10 (graded relevance, first occurrence of a work), version-dedup pairwise F1,
and detection rate for labeled conflicts. Timings use wall-clock elapsed seconds;
baseline JSON bytes describe its ranked output, v3 search evidence bytes include
traces, snippets and provenance, and facts bytes are reported separately. The
baseline and v3 artifacts serve different functions, so byte values are descriptive.

See [dev_benchmark_metrics.json](../benchmark/dev_benchmark_metrics.json) for the
latest locally generated numerical results. The self-test measures a separate
nine-PDF synthetic stress scenario and verifies audit immutability.

All metrics are development_only=true and official_evaluation_claim=false.
They describe only these public snapshots and synthetic regressions.
