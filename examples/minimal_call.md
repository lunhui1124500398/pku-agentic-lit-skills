# Minimal direct-contract example

The supplied example is entirely synthetic. Copy minimal_input_case.json to an
otherwise empty input directory named input/case.json. From the installed skill
directory, create work and output artifacts:

```sh
python -I -X utf8 scripts/extract_fact_pack.py --case input/case.json --input-root input --task input/task.md --work work --output output
```

Save this plan as work/query_plan.json:

```json
{"rounds":[{"id":"R1","queries":[{"query":"ceramic AND conductivity"}]},
{"id":"R2","queries":[{"query":"thermal modeling"}]},
{"id":"R3","queries":[{"query":"conductivity"}],"follow_references":true}]}
```

```sh
python -I -X utf8 scripts/run_search_engine.py --work work --output output --plan work/query_plan.json
```

Agent-authored work/build_result.py (specific to this example's schema):

```python
import json
from pathlib import Path
work = Path(__file__).parent
out = work.parent / "output"
facts = json.loads((work / "facts.json").read_text(encoding="utf-8"))
search = json.loads((work / "search_evidence.json").read_text(encoding="utf-8"))
result = {
    "case_id": facts["case_id"], "status": "success",
    "screening_matrix": [
        {"short_id": w["short_id"], "title": w["title"], "decision": "include",
         "rationale": "The synthetic abstract explicitly addresses ceramic conductivity."}
        for w in facts["works"]
    ],
    "query_funnel": search["round_summaries"],
    "sources": [{"file": s["file"], "locator": s["locator"]}
                for w in facts["works"] for s in w["sources"]],
    "uncertainty": ["Synthetic demonstration; offline supplied metadata only."],
    "change_records": [{"action": "reviewed", "import_state": "unknown"}],
}
(out / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
(out / "report.md").write_text("Synthetic example addresses the question; no local import state.", encoding="utf-8")
```

```sh
python -I -X utf8 work/build_result.py
python -I -X utf8 scripts/audit_output.py --case input/case.json --work work --output output
```

See minimal_output_result.json for the resulting exact nested-contract example.
For other cases, read the case's schema and write a suitable builder with substantive
scientific decisions and evidence from that case.
