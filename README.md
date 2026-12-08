# Traceable literature search v4

Bohrium 5th Academic Efficiency Track, Challenge 3.

An offline-first skill for evidence-grounded academic literature retrieval, version-aware
deduplication, scientific screening, and reconciliation against a supplied local library.
It reads the exact case contract and combines deterministic extraction, reproducible
multi-round retrieval and agent-authored scientific synthesis.

## Quick start

Python 3.10 or newer is sufficient for the core pipeline. Optional local PDF readers and
OCR tools are detected at runtime. The package makes no network requests and needs no
credentials or services.

The Harbor runtime supplies `/input/case.json`, `/input/task.md` and source documents.
Work files go to `/app/work` and deliverables to `/app/output`. When running locally,
create a separate input directory, place the case and optional task there, and run the
same workflow with explicit locations from the skill directory.

```sh
python -I -X utf8 scripts/extract_fact_pack.py --case input/case.json --task input/task.md --input-root input --work work --output output
python -I -X utf8 scripts/run_search_engine.py --case input/case.json --task input/task.md --plan work/query_plan.json --work work --output output --auto-plan
# Inspect the fact pack, then author and run work/build_result.py.
python -I -X utf8 scripts/audit_output.py --case input/case.json --work work --output output
```

Write a case-specific query plan for scientific retrieval. The auto-plan is a lexical
fallback and is useful for smoke tests. The full four-stage instructions and a minimal
synthetic input/output example are linked below.

## What the workflow produces

| Stage | Main artifacts | Purpose |
|---|---|---|
| Extract | work/facts.json, fact_pack.md, pdf_texts/ | Bibliographic evidence, versions, retained graph, PDF discrepancies and local import state |
| Search | work/search_evidence.json, search_brief.md, output/query_trace.json | Field-weighted Boolean retrieval, query rounds, citation expansion and traceable ranking |
| Synthesize | output/result.json, report.md | Case-specific structured scientific judgment with source anchors |
| Audit | work/audit_report.json | Schema, source, identity, citation and claim validation with JSONPath diagnostics |

Search also creates a provisional schema-projected draft when feasible. The draft uses
observed records and source anchors, including compatible evidence for required custom
arrays. The SHA-256 ownership marker allows script-owned checkpoints to be refreshed
and protects agent-authored results. Inspect the draft and refine the scientific
decisions with a case-specific builder.

Page-marked PDF text resides in work files with a 200,000-character cap per PDF.
JSON carries bounded excerpts and provenance. Review actual PDF metadata and content
when labels disagree, and review zero-hit works before drawing coverage conclusions.

## Reproduce the development checks

Run both scripts from the package directory with any supported Python interpreter.

```sh
python -I -X utf8 scripts/self_test.py
python -I -X utf8 scripts/run_dev_benchmark.py
```

The synthetic suite covers diverse metadata formats, real binary PDFs, strict nested
contracts, reference entries, graph linking, local-library reconciliation, nine-PDF
stress, custom-array drafts, locator warnings and adversarial audit failures.
The public benchmark evaluates fixed offline snapshots and writes
`benchmark/dev_benchmark_metrics.json`. Development scores describe these tests only.

## Documentation

- [Skill workflow](SKILL.md) for the four-step agent procedure.
- [Usage and methods](docs/USAGE_AND_METHODS.md) for inputs, CLI flags, dependencies,
  configuration, extraction, ranking, synthesis and recovery.
- [Field dictionary](docs/field-dictionary.md) for structured intermediate artifacts.
- [Limitations](docs/limitations.md) for extraction and scientific review boundaries.
- [Benchmark](docs/benchmark.md) for metrics, release gates and reproduction.
- [Minimal synthetic example](examples/minimal_call.md) for a local end-to-end run.
