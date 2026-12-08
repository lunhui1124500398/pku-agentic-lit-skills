# Traceable literature search v3

Bohrium 5th Academic Efficiency Track, Challenge 3. Offline-first academic literature
retrieval and evidence-grounded synthesis for case-specific contracts.

The four stages are fact extraction, multi-round search, direct scientific synthesis,
and an independent read-only audit. See [SKILL.md](SKILL.md) for the short agent SOP.
Raw PDF text is stored exclusively in capped page-marked work files. Structured records
contain bounded metadata, snippets and source locators. The case, task and original files
remain the authoritative evidence. The agent writes the final result directly.

## Run locally

Python 3.10+ standard library. Optional PDF tools are detected at runtime.

```sh
python -I -X utf8 scripts/self_test.py
python -I -X utf8 scripts/run_dev_benchmark.py
```

The offline tests exercise actual binary PDFs, deceptive labels, nine large PDFs,
nested custom contracts and adversarial audit failures. Benchmark metrics are
development-only and make no official evaluation claim.

- [Usage and methods](docs/USAGE_AND_METHODS.md)
- [Field dictionary](docs/field-dictionary.md)
- [Benchmark and scoring protocol](docs/benchmark.md)
- [Limitations](docs/limitations.md)
- [Minimal direct synthesis example](examples/minimal_call.md)
