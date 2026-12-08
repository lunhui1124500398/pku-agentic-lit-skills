# Minimal synthetic example

Copy minimal_input_case.json to input/case.json. From the skill directory:
```sh
python -I -X utf8 scripts/extract_fact_pack.py --case input/case.json --input-root input --work work --output output
python -I -X utf8 scripts/run_search_engine.py --case input/case.json --work work --output output --auto-plan
python -I -X utf8 scripts/audit_output.py --case input/case.json --work work --output output
```
Inspect the draft and synthesize the exact contract with a short build_result.py.
Join facts.json and search_evidence.json by short_id. See minimal_output_result.json
for an example final result. Review scientific decisions and use source anchors.
