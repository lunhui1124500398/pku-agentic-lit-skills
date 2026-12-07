# Minimal call

示意输出（非正式评测结果）。 The example input embeds one synthetic bibliographic record. It is unrelated to the three evaluation cases and has no invented DOI.

Copy the example case into a fresh input directory as case.json before running, so the illustrative output is never scanned as source. From the directory containing the skill, use fresh sibling directories for runtime artifacts, outside the submission bundle.

    python -I -X utf8 scripts/search_pipeline.py init --case ../demo_input/case.json --input-root ../demo_input --work ../demo_work --output ../demo_output
    python -I -X utf8 scripts/search_pipeline.py execute --case ../demo_input/case.json --input-root ../demo_input --work ../demo_work --output ../demo_output
    python -I -X utf8 scripts/search_pipeline.py finalize --case ../demo_input/case.json --input-root ../demo_input --work ../demo_work --output ../demo_output
    python -I -X utf8 scripts/validate_result.py --case ../demo_input/case.json --input-root ../demo_input --work ../demo_work --output ../demo_output

The fallback plan runs without an agent plan. A real case should use the explicit semantic plan and review from SKILL.md. The accompanying minimal_output_result.json was generated from this synthetic input and adds an explicit example-only label.
