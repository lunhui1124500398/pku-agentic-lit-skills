# Traceable Literature Search v2

Offline-first Harbor Skill for Bohrium 5th Academic Efficiency Track Challenge 3.
It ranks supplied scientific records, searches actual PDF text with page
locators, links publication versions, reviews retained citations and compares
organizer-local import states. Every result remains tied to observed sources.

## Install and verify

Copy this directory as the Skill directory (Harbor uses /skills/weekly-skill).
Python 3.10+ is sufficient for metadata and query execution. Optional local
pdftotext, PyMuPDF or pypdf enables rich PDF extraction. No package installation,
API credentials or live network access is required.

From the Skill directory, run:

    python -I -X utf8 scripts/self_test.py
    python -I -X utf8 scripts/run_dev_benchmark.py

Both emit JSON. The benchmark also writes benchmark/dev_benchmark_metrics.json.
The benchmark is a development-only public-snapshot ablation with explicit
labels and does not represent an official Harbor evaluation.

## Run a case

Follow [SKILL.md](SKILL.md) for the five-step agent workflow. All CLI paths
can be overridden for a local input directory. Keep generated work and
output artifacts outside this distribution and outside the source input tree.

- [Usage and methods](docs/USAGE_AND_METHODS.md) covers commands and ranking.
- [Field dictionary](docs/field-dictionary.md) describes the JSON interfaces.
- [Benchmark](docs/benchmark.md) documents the public snapshots and measured metrics.
- [Limitations](docs/limitations.md) explains scope and failure behavior.
- [Minimal call](examples/minimal_call.md) shows a synthetic example.
- [Deduplication and provenance](references/dedup-and-provenance.md) and
  [contract mapping](references/output-contract-mapping.md) explain tricky cases.

The scripts directory contains source_loader, dedup_merge, query_engine,
case_io, search_pipeline, validate_result, self_test and run_dev_benchmark.
The config directory supplies search weights and terminology groups.
