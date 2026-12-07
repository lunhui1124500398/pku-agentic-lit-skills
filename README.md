# Traceable Literature Search

Harbor Skill for challenge-a2909a72, ARMI:2611.000145v2. Focused on source-bound academic search, evidence-first screening and reproducible local import comparison.

## Quick start

Python 3.10+ and supplied materials. See [SKILL.md](SKILL.md) for the runtime protocol, [usage and methods](docs/USAGE_AND_METHODS.md) for reusable workflows, and [minimal call](examples/minimal_call.md) for a purely synthetic example.

    python scripts/self_test.py

## Structure

    SKILL.md                       Agent workflow
    GITHUB_URL.txt                  Public repository reference
    scripts/
      case_io.py                    Contract mapping and atomic IO
      source_loader.py              Local snapshot/document extraction
      dedup_merge.py                 Version clustering and conflicts
      query_engine.py                Query execution, ranking and import comparison
      search_pipeline.py             Init, execute, finalize
      validate_result.py             Contract and source consistency checks
      self_test.py                   Synthetic end-to-end verification
    config/                         Defaults and terminology rules
    references/                     Mapping and provenance rules
    docs/                           Usage and methods
    examples/                       Example-only interface demonstration

The runtime uses actual input sources. All source locations are retained relative to the input or authorized cache. The optional API path only accepts explicitly case-authorized endpoints. An empty or incomplete result retains its uncertainty. No official evaluation outputs or prepared answers are included.
