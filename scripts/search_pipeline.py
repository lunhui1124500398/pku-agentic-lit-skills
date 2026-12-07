"""Harbor entry point. All artifact paths are explicit CLI arguments."""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

sys.dont_write_bytecode = True
if str(Path(__file__).resolve().parent) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from case_io import contract, read_json, shape_result, validate, write_json, write_text
from dedup_merge import merge
from query_engine import compare_import, execute, fallback_plan, normalize, text
from source_loader import fetch_explicit, scan


CONFIG = Path(__file__).resolve().parent.parent / "config"


def task_text(args):
    path = Path(args.task) if args.task else Path(args.input_root) / "task.md"
    return path.read_text(encoding="utf-8-sig", errors="replace") if path.exists() else ""


def case_identifier(case):
    return case.get("case_id", case.get("id", case.get("input_id", "")))


def initial(case):
    return {"case_id": case_identifier(case), "status": "partial",
            "candidates": [], "ranked_results": [], "excluded": [], "sources": [],
            "query_trace": [], "query_plan": {}, "dedup_clusters": [], "incremental_state": {},
            "change_records": [], "reference_graph": [], "quality_audit": {},
            "new_candidates": [], "overlap_candidates": [], "source_coverage": [],
            "search_scope": "provided local inputs", "subquestions": [],
            "uncertainty": ["Initialization only; source discovery and semantic screening pending.",
                            "Coverage limited to supplied local sources; live global coverage unverified."]}


def publish(canonical, case, work, out):
    aliases = read_json(work / "contract_map.json", {})
    result, missing = shape_result(canonical, case, aliases if isinstance(aliases, dict) else {})
    errors = validate(result, contract(case))
    if errors:
        canonical["status"] = "partial"
        canonical["uncertainty"].append("Contract constraints with unresolved evidence/type issues: " + ", ".join(errors[:50]))
        result, missing = shape_result(canonical, case, aliases if isinstance(aliases, dict) else {})
        errors = validate(result, contract(case))
    write_json(work / "canonical_result.json", canonical)
    write_json(out / "result.json", result)
    write_json(out / "contract_check.json", {"valid": not errors, "errors": errors,
                                               "unmapped_or_missing": missing})
    # Keep editable evidence independently available when the case has a narrow schema.
    for name in ("candidates", "ranked_results", "query_trace", "dedup_clusters", "reference_graph",
                 "incremental_state", "change_records", "quality_audit"):
        write_json(out / (name + ".json"), canonical[name])
    report = ["# Literature search report", "", f"Case ID: {canonical['case_id']}",
              f"Status: {canonical['status']}", "", "## Scope and selection", "",
              f"Local candidate clusters: {len(canonical['candidates'])}",
              f"Ranked records: {len(canonical['ranked_results'])}",
              f"Excluded: {len(canonical['excluded'])}", "",
              str(canonical.get("query_plan", {}).get("research_question", "")), "",
              "## Ranked records", ""]
    for record in canonical["ranked_results"]:
        report.extend([f"{record['rank']}. {record['title'] or '[title missing]'} "
                       f"({record['year'] or 'year unavailable'})",
                       f"   - DOI: {record['doi'] or 'unavailable'}",
                       f"   - Decision: {record['decision']}. {record['relevance_rationale']}",
                       "   - Sources: " + ", ".join(f"{s['file']} {s['locator']}" for s in record["sources"])])
    report.extend(["", "## Query and import audit", ""])
    for trace in canonical["query_trace"]:
        report.append(f"- {trace['round']} / {trace['query_id']}: {trace['hit_count']} hits, {trace['new_count']} new")
    for key in ("baseline_count", "incoming_count", "new_count"):
        if key in canonical["incremental_state"]:
            report.append(f"- {key}: {canonical['incremental_state'][key]}")
    report.extend(["", "## Uncertainty", ""] + ["- " + str(x) for x in canonical["uncertainty"]])
    if errors:
        report.extend(["", "## Contract issues", ""] + ["- " + x for x in errors])
    write_text(out / "search_report.md", "\n".join(report) + "\n")
    return errors


def init(args, case, work, out):
    write_json(work / "run_clock.json", {"start_time": time.time()})
    canonical = initial(case)
    publish(canonical, case, work, out)
    indexed = scan(args.input_root)
    write_json(work / "source_index.json", indexed)
    records, clusters = merge(indexed["records"])
    write_json(work / "inventory.json", {"case_id": case_identifier(case), "contract": contract(case),
                                         "files": indexed["inventory"], "record_count": len(records),
                                         "reference_edges": len(indexed["reference_graph"]),
                                         "warnings": indexed["warnings"],
                                         "source_preview": [{"record_id": r["record_id"], "title": r["title"],
                                                             "doi": r["doi"], "year": r["year"],
                                                             "sources": r["sources"]} for r in records]})
    print(f"Initialized partial result; {len(indexed['inventory'])} files, {len(records)} identity clusters.")


def build_canonical(case, work, review=False):
    data = read_json(work / "execution.json")
    records = data["records"]
    uncertainties = ["Coverage is limited to supplied source snapshots and retained graph; no claim of live global coverage or novelty."]
    uncertainties.extend(data["warnings"])
    decisions = read_json(work / "agent_decisions.json", {})
    if isinstance(decisions, dict):
        decisions = decisions.get("decisions", [])
    if not isinstance(decisions, list):
        decisions = []
    reviewed = set()
    invalid = []
    by_id = {r["record_id"]: r for r in records}
    for decision in decisions:
        if not isinstance(decision, dict):
            continue
        record_id = decision.get("record_id", decision.get("candidate_id"))
        record = by_id.get(record_id)
        if not record or decision.get("decision") not in {"include", "exclude", "borderline"}:
            invalid.append(str(record_id))
            continue
        evidence = []
        for item in decision.get("matched_evidence", []):
            if isinstance(item, str):
                item = {"excerpt": item}
            if not isinstance(item, dict):
                continue
            excerpt = str(item.get("excerpt", item.get("quote", item.get("text", "")))).strip()
            field = item.get("field")
            fields = [field] if field in record["field_sources"] else list(record["field_sources"]) if not field else []
            for f in fields:
                if excerpt and normalize(excerpt) in normalize(record.get(f)):
                    evidence.append({"field": f, "excerpt": excerpt, "sources": record["field_sources"][f]})
                    break
        if not evidence and decision["decision"] != "borderline" and not record["filter_reasons"]:
            invalid.append(str(record_id))
            continue
        if record["filter_reasons"] and decision["decision"] == "include":
            invalid.append(str(record_id))
            continue
        record["decision"] = decision["decision"]
        record["relevance_rationale"] = str(decision.get("relevance_rationale", "Semantic screening decision; inspect recorded evidence."))
        record["matched_evidence"] = evidence or record["matched_evidence"]
        record["subquestions"] = decision.get("subquestions", decision.get("subquestion_ids", record.get("subquestions", [])))
        reviewed.add(record_id)
    if invalid:
        uncertainties.append("Unsupported or inconsistent review decisions were ignored: " + ", ".join(sorted(set(invalid))))
    if len(reviewed) < len(records):
        uncertainties.append(f"Semantic review missing for {len(records)-len(reviewed)} candidates; provisional lexical ranking retained.")
    if not records:
        uncertainties.append("No usable local bibliographic records parsed.")
    if not any(r["query_matches"] for r in records):
        uncertainties.append("No query hits; all observed records retained for boundary audit.")
    for field in ("title", "doi", "authors", "year", "abstract", "venue"):
        absent = [r["record_id"] for r in records if not r.get(field)]
        if absent:
            uncertainties.append(f"Missing {field}: " + ", ".join(absent))
    if any(r["conflicts"] for r in records):
        uncertainties.append("Conflicting metadata retained in dedup_clusters and candidate conflicts.")
    if data["api_log"]:
        uncertainties.append("Explicit endpoint request outcomes: " + str(data["api_log"]))
    incremental, changes = compare_import(records)
    if incremental["unknown"]:
        uncertainties.append("Unlabeled records have unknown import state; no new-to-baseline assertion for them.")
    records.sort(key=lambda r: ({"include": 0, "borderline": 1, "exclude": 2}[r["decision"]],
                                -r["score"], r["record_id"]))
    for rank, record in enumerate(records, 1):
        record["rank"] = rank
    ranked = [r for r in records if r["decision"] != "exclude"]
    audit = {"parsed_records": data["raw_count"], "unique_candidates": len(records),
             "duplicate_records_merged": data["raw_count"] - len(records),
             "query_hits": sum(bool(r["query_matches"]) for r in records),
             "semantic_reviewed": len(reviewed), "unreviewed": len(records) - len(reviewed),
             "included": sum(r["decision"] == "include" for r in records),
             "borderline": sum(r["decision"] == "borderline" for r in records),
             "excluded": sum(r["decision"] == "exclude" for r in records),
             "conflict_clusters": sum(bool(r["conflicts"]) for r in records),
             "missing_doi": sum(not r["doi"] for r in records), "missing_abstract": sum(not r["abstract"] for r in records),
             "inventory": data["inventory"], "api_status": data["api_log"]}
    source_coverage = []
    for database in sorted({s["database"] for r in records for s in r["sources"]}):
        subset = [r for r in records if any(s["database"] == database for s in r["sources"])]
        source_coverage.append({"database": database, "candidate_count": len(subset),
                                "record_ids": [r["record_id"] for r in subset],
                                "files": sorted({s["file"] for r in subset for s in r["sources"]
                                                 if s["database"] == database})})
    subquestions = data["plan"].get("subquestions", [])
    audit["subquestion_coverage"] = [
        {"subquestion_id": item.get("id", ""), "question": item.get("question", ""),
         "candidate_ids": [r["record_id"] for r in records if item.get("id") in r["subquestions"]],
         "included_ids": [r["record_id"] for r in records if item.get("id") in r["subquestions"] and r["decision"] == "include"]}
        for item in subquestions if isinstance(item, dict)]
    audit["round_summaries"] = []
    seen = set()
    for round_id in dict.fromkeys(t["round"] for t in data["query_trace"]):
        traces = [t for t in data["query_trace"] if t["round"] == round_id]
        hits = {rid for t in traces for rid in t["hits"]}
        audit["round_summaries"].append({"round": round_id, "hit_count": len(hits), "new_count": len(hits - seen),
                                         "hits": sorted(hits), "new_hits": sorted(hits - seen)})
        seen.update(hits)
    status = "complete" if review and records and len(reviewed) == len(records) and not invalid and not data["warnings"] else "partial"
    return {"case_id": case_identifier(case), "status": status, "candidates": records,
            "ranked_results": ranked, "excluded": [r for r in records if r["decision"] == "exclude"],
            "sources": [s for r in records for s in r["sources"]], "query_plan": data["plan"],
            "query_trace": data["query_trace"], "dedup_clusters": data["clusters"],
            "reference_graph": data["reference_graph"], "incremental_state": incremental,
            "change_records": changes, "quality_audit": audit, "uncertainty": uncertainties,
            "new_candidates": [r for r in records if r["record_id"] in incremental["new"]],
            "overlap_candidates": [r for r in records if r["record_id"] in incremental["overlap"]],
            "source_coverage": source_coverage, "search_scope": "provided local inputs and explicitly authorized endpoint responses",
            "subquestions": subquestions, "research_question": data["plan"].get("research_question", ""),
            "inclusion_criteria": data["plan"].get("inclusion_criteria", []),
            "exclusion_criteria": data["plan"].get("exclusion_criteria", [])}


def run_execute(args, case, work, out):
    plan_path = Path(args.plan) if args.plan else work / "query_plan.json"
    plan = read_json(plan_path, fallback_plan(case, task_text(args)))
    if not isinstance(plan, dict) or not plan.get("rounds"):
        plan = fallback_plan(case, task_text(args))
    write_json(work / "query_plan.json", plan)
    config = read_json(CONFIG / "search_defaults.json")
    clock = read_json(work / "run_clock.json", {"start_time": time.time()})
    write_json(work / "run_clock.json", clock)
    elapsed = max(0, time.time() - clock["start_time"])
    if plan.get("endpoints") and elapsed >= config["budget_seconds"]["stop_optional_expansion"]:
        api_log = [{"status": "skipped", "reason": "optional expansion time budget reached"}]
    else:
        api_log = fetch_explicit(case, plan, work / "api_cache")
    indexed = scan(args.input_root, work / "api_cache")
    records, clusters = merge(indexed["records"])
    records, trace, graph = execute(records, indexed["reference_graph"], plan,
                                    config,
                                    read_json(CONFIG / "synonym_rules.json"))
    write_json(work / "source_index.json", indexed)
    write_json(work / "execution.json", {"records": records, "clusters": clusters, "query_trace": trace,
                                        "reference_graph": graph, "plan": plan, "api_log": api_log,
                                        "inventory": indexed["inventory"], "warnings": indexed["warnings"],
                                        "raw_count": len(indexed["records"])})
    write_json(work / "candidates_ranked.json", records)
    write_json(work / "query_log.json", trace)
    publish(build_canonical(case, work), case, work, out)
    print(f"Executed {len(trace)} queries/graph steps, {len(records)} unique candidates. Partial result saved.")


def finalize(args, case, work, out):
    if not (work / "execution.json").exists():
        run_execute(args, case, work, out)
    errors = publish(build_canonical(case, work, review=True), case, work, out)
    print("Finalized result. Contract errors:", len(errors))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("init", "execute", "finalize"))
    parser.add_argument("--case", default="/input/case.json")
    parser.add_argument("--task")
    parser.add_argument("--input-root", default="/input")
    parser.add_argument("--plan")
    parser.add_argument("--work", default="/app/work")
    parser.add_argument("--output", default="/app/output")
    args = parser.parse_args()
    case = read_json(args.case)
    work, out = Path(args.work), Path(args.output)
    work.mkdir(parents=True, exist_ok=True)
    out.mkdir(parents=True, exist_ok=True)
    {"init": init, "execute": run_execute, "finalize": finalize}[args.command](args, case, work, out)


if __name__ == "__main__":
    main()
