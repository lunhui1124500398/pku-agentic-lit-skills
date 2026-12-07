"""Harbor entry point. All artifact paths are explicit CLI arguments."""
from __future__ import annotations

import argparse
from collections import Counter
import re
import sys
import time
from pathlib import Path

sys.dont_write_bytecode = True
if str(Path(__file__).resolve().parent) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from case_io import contract, read_json, resolve, shape_result, success_status, validate, write_json, write_text
from dedup_merge import merge
from query_engine import compare_import, execute, fallback_plan, normalize, text, terms, observed_fields
from source_loader import doi, scan
from validate_result import validate_result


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


def bounded_brief(path, lines, limit):
    content = "\n".join(lines) + "\n"
    if len(content.encode("utf-8")) > limit:
        notice = "\n[Brief truncated; consult the associated JSON artifacts.]\n"
        kept = []
        used = len(notice.encode("utf-8"))
        for line in lines:
            size = len((line + "\n").encode("utf-8"))
            if used + size > limit:
                break
            kept.append(line)
            used += size
        content = "\n".join(kept) + notice
    write_text(path, content)


def cell(value, limit=160):
    return text(value).replace("|", "/").replace("\n", " ")[:limit]


def write_pdf_artifacts(indexed, work):
    write_json(work / "pdf_digest.json", indexed["pdf_digest"])
    for name, value in indexed["pdf_texts"].items():
        write_text(work / name, value)


def required_paths(schema, root, prefix="", depth=0):
    if depth > 4:
        return []
    schema = resolve(schema, root)
    fields = []
    for name in schema.get("required", []):
        path = prefix + name
        fields.append(path)
        child = resolve(schema.get("properties", {}).get(name, {}), root)
        if child.get("type") == "array" and isinstance(child.get("items"), dict):
            fields.extend(required_paths(child["items"], root, path + "[].", depth + 1))
        else:
            fields.extend(required_paths(child, root, path + ".", depth + 1))
    return fields


def corpus_brief(case, args, indexed, records, work):
    question = fallback_plan(case, task_text(args))["research_question"]
    schema = contract(case)
    words = Counter(word for record in records for word in terms(text([record["title"], record["abstract"], record["keywords"]])))
    lines = ["# Corpus brief", "", "Question: " + cell(question, 650),
             "Required output fields: " + cell(", ".join(required_paths(schema, schema)), 1000),
             "Status enum: " + text(schema.get("properties", {}).get("status", {}).get("enum", [])),
             "Top corpus keywords: " + cell(", ".join(w for w, _ in words.most_common(25)), 250),
             f"Source files: {len(indexed['inventory'])}; full inventory: inventory.json",
             "", "## PDF Content Digest"]
    budget = min(500, max(120, 3000 // max(1, len(indexed["pdf_digest"]))))
    for pdf in indexed["pdf_digest"]:
        lines.extend([f"- {cell(pdf['file'], 100)} | {pdf['extraction_method']} | {pdf['page_count']} pages | {pdf['year']} | {pdf['doi']}",
                      "  Title: " + cell(pdf["title"], budget // 3),
                      "  Abstract: " + cell(pdf["abstract_excerpt"], budget // 3),
                      "  Body: " + cell(pdf["body_preview"], budget // 3),
                      f"  References: {pdf['reference_count']}; text: {pdf['text_file']}"])
    lines.extend(["", "## Source inventory"])
    lines.extend(f"- {cell(x['file'], 100)} ({x['format']}, {x['records']} records)" for x in indexed["inventory"])
    bounded_brief(work / "corpus_brief.md", lines, 6000)


def agent_brief(records, trace, work):
    lines = ["# Agent brief", "", "Review by short ID; use actual source text for uncertain judgments.",
             "", "|Round|Query|Hits|New|Filtered|", "|---|---|---:|---:|---:|"]
    lines.extend(f"|{t['round']}|{cell(t.get('query') or t.get('terms') or t['query_id'], 100)}|{t['hit_count']}|{t['new_count']}|{len(t['filtered'])}|" for t in trace)
    lines.extend(["", "|ID|Record ID|Score|Year|DOI|Rounds / terms|Title / evidence|Versions|Conflicts|Import state|",
                  "|---|---|---:|---|---|---|---|---:|---|---|"])
    for index, record in enumerate(records, 1):
        record["short_id"] = f"C{index}"
        matches = record["query_matches"]
        snippet = next((e["excerpt"] for e in record["matched_evidence"] if e["field"] == "body_text"),
                       record.get("abstract") or record.get("body_text") or "")
        lines.append("|" + "|".join(map(str, [record["short_id"], record["record_id"], record["score"],
                     record["year"], record["doi"], cell(sorted({m["round"] for m in matches}) + sorted({t for m in matches for t in m.get("matched_terms", [])}), 90),
                     cell(record["title"], 110) + " / " + cell(snippet, 160), len(record["versions"]),
                     cell([c["field"] for c in record["conflicts"]], 70), cell(record["import_states"]) or "unknown"])) + "|")
    lines.extend(["", "Fill work/agent_decisions.json using short_id, decision, relevance_rationale and optional subquestions or matched_evidence."])
    bounded_brief(work / "agent_brief.md", lines, 8000)
    write_json(work / "agent_decisions.json", {"decisions": {r["short_id"]: {
        "decision": "", "relevance_rationale": ""} for r in records}})


def init(args, case, work, out):
    write_json(work / "run_clock.json", {"start_time": time.time()})
    canonical = initial(case)
    publish(canonical, case, work, out)
    indexed = scan(args.input_root)
    records, clusters = merge(indexed["records"])
    write_pdf_artifacts(indexed, work)
    write_json(work / "source_index.json", {k: v for k, v in indexed.items() if k != "pdf_texts"})
    corpus_brief(case, args, indexed, records, work)
    write_json(work / "inventory.json", {"case_id": case_identifier(case), "contract": contract(case),
                                         "files": indexed["inventory"], "record_count": len(records),
                                         "reference_edges": len(indexed["reference_graph"]),
                                         "warnings": indexed["warnings"], "advisory_notes": indexed["advisory_notes"],
                                         "source_preview": [{"record_id": r["record_id"], "title": r["title"],
                                                             "doi": r["doi"], "year": r["year"],
                                                             "sources": r["sources"]} for r in records]})
    print(f"Initialized partial result; {len(indexed['inventory'])} files, {len(records)} identity clusters.")


def build_canonical(case, work, review=False):
    data = read_json(work / "execution.json")
    records = data["records"]
    uncertainties = ["Coverage is limited to supplied source snapshots and retained graph; no claim of live global coverage or novelty."]
    uncertainties.extend(data["warnings"])
    advisory_notes = list(data.get("advisory_notes", []))
    invalid = []
    decisions = {}
    if review and (work / "agent_decisions.json").exists():
        try:
            decisions = read_json(work / "agent_decisions.json")
        except (ValueError, OSError):
            invalid.append("unreadable agent_decisions.json")
    if isinstance(decisions, dict):
        decisions = decisions.get("decisions", [])
    if isinstance(decisions, dict):
        decisions = [{**v, "candidate_id": k} if isinstance(v, dict) else {"candidate_id": k} for k, v in decisions.items()]
    if not isinstance(decisions, list):
        invalid.append("decisions must be an array or object")
        decisions = []
    reviewed = set()
    by_id = {identifier: r for r in records for identifier in
             [r["record_id"], r.get("short_id"), *r.get("alternate_ids", {}).get("doi", [])] if identifier}
    for decision in decisions:
        if (isinstance(decision, dict) and decision.get("decision") == ""
                and not decision.get("relevance_rationale")
                and set(decision) <= {"decision", "relevance_rationale", "candidate_id"}
                and isinstance(decision.get("candidate_id"), str)
                and decision["candidate_id"] in by_id):
            continue
        if not isinstance(decision, dict):
            invalid.append("non-object decision")
            continue
        identifier = decision.get("short_id") or decision.get("record_id") or decision.get("candidate_id") or doi(decision.get("doi"))
        if not isinstance(identifier, str):
            invalid.append("missing or non-string candidate identifier")
            continue
        record = by_id.get(identifier) or by_id.get(doi(identifier))
        if not record or decision.get("decision") not in ("include", "exclude", "borderline"):
            invalid.append(str(identifier))
            continue
        metadata = {"title", "doi", "year", "authors", "venue", "abstract", "body_text", "pmid",
                    "pmcid", "arxiv_id", "type", "citation_count", "url", "open_access", "publication_status"}
        conflicting = any(field in decision and decision[field] != record.get(field) for field in metadata - {"doi"})
        aliases = {"publication_year": "year", "pub_year": "year", "journal": "venue",
                   "paper_title": "title", "canonical_title": "title", "author": "authors",
                   "canonical_doi": "doi", "doi_url": "doi"}
        conflicting = conflicting or any(name in decision and
            (doi(decision[name]) not in record["alternate_ids"]["doi"] if field == "doi"
             else decision[name] != record.get(field)) for name, field in aliases.items())
        conflicting = conflicting or ("doi" in decision and doi(decision["doi"]) not in record["alternate_ids"]["doi"])
        conflicting = conflicting or any(decision.get(f) and
                                         (not isinstance(decision[f], str) or
                                          (by_id.get(decision[f]) or by_id.get(doi(decision[f]))) is not record)
                                         for f in ("record_id", "short_id", "candidate_id"))
        if conflicting:
            invalid.append(str(identifier))
            continue
        if record["filter_reasons"] and decision["decision"] == "include":
            advisory_notes.append(f"{identifier}: inclusion overridden by explicit query filters.")
            decision = {**decision, "decision": "exclude",
                        "relevance_rationale": "; ".join(record["filter_reasons"])}
        evidence = []
        items = decision.get("matched_evidence") or []
        if isinstance(items, (str, dict)):
            items = [items]
        if not isinstance(items, list):
            items = []
        for item in items:
            if isinstance(item, str):
                item = {"excerpt": item}
            if not isinstance(item, dict):
                continue
            excerpt = str(item.get("excerpt", item.get("quote", item.get("text", "")))).strip()
            field = item.get("field")
            allowed = {"title", "abstract", "body_text", "venue", "reference_context"}
            fields = [field] if isinstance(field, str) and field in allowed else sorted(allowed) if not field else []
            for f in fields:
                if f == "reference_context" and excerpt:
                    entry = next((e for e in record.get("reference_context_sources", [])
                                  if normalize(excerpt) in normalize(e["excerpt"])), None)
                    if entry:
                        evidence.append({"field": f, "excerpt": excerpt, "sources": entry["sources"]})
                        break
                variant = next(((value, sources) for value, sources in observed_fields(record, f)
                                if excerpt and normalize(excerpt) in normalize(value)), None)
                if variant:
                    value, sources = variant
                    entry = {"field": f, "excerpt": excerpt, "sources": sources}
                    if f == "body_text":
                        for page in re.finditer(r"\[page:(\d+)\].*?(?=\[page:\d+\]|$)", value, re.S):
                            if normalize(excerpt) in normalize(page.group()):
                                entry["locator"] = "page:" + page.group(1)
                                break
                    evidence.append(entry)
                    break
            else:
                advisory_notes.append(f"{identifier}: unverified evidence quote dropped; retained source-backed evidence.")
        if not evidence:
            evidence = record["matched_evidence"]
        if not evidence:
            for field in ("title", "doi", "pmid", "pmcid", "arxiv_id"):
                if record.get(field) and field in record["field_sources"]:
                    evidence = [{"field": field, "excerpt": record[field], "sources": record["field_sources"][field]}]
                    break
        if not evidence:
            source = next((s for s in record["sources"] if s.get("source_id")), None)
            if source:
                evidence = [{"field": "source_id", "excerpt": source["source_id"], "sources": [source]}]
        record["decision"] = decision["decision"]
        record["relevance_rationale"] = str(decision.get("relevance_rationale", "Semantic screening decision; inspect recorded evidence."))
        record["matched_evidence"] = evidence
        subquestions = decision.get("subquestions", decision.get("subquestion_ids", record.get("subquestions", [])))
        if isinstance(subquestions, list) and all(isinstance(x, str) for x in subquestions):
            record["subquestions"] = subquestions
        reviewed.add(record["record_id"])
    uncertainties.extend(advisory_notes)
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
             "query_hits": sum(bool(r["query_matches"]) for r in records), "invalid_decisions": invalid,
             "advisory_notes": advisory_notes,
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
    status = success_status(case) if review and records and data["query_trace"] and not invalid and not data["warnings"] else "partial"
    return {"case_id": case_identifier(case), "status": status, "candidates": records,
            "ranked_results": ranked, "excluded": [r for r in records if r["decision"] == "exclude"],
            "sources": [s for r in records for s in r["sources"]], "query_plan": data["plan"],
            "query_trace": data["query_trace"], "dedup_clusters": data["clusters"],
            "reference_graph": data["reference_graph"], "incremental_state": incremental,
            "change_records": changes, "quality_audit": audit, "uncertainty": uncertainties, "advisory_notes": advisory_notes,
            "new_candidates": [r for r in records if r["record_id"] in incremental["new"]],
            "overlap_candidates": [r for r in records if r["record_id"] in incremental["overlap"]],
            "source_coverage": source_coverage, "search_scope": "provided local inputs and retained references",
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
    api_log = [{"status": "skipped", "reason": "offline execution"}] if plan.get("endpoints") else []
    indexed = scan(args.input_root, work / "api_cache")
    records, clusters = merge(indexed["records"])
    records, trace, graph = execute(records, indexed["reference_graph"], plan,
                                    config,
                                    read_json(CONFIG / "synonym_rules.json"))
    write_pdf_artifacts(indexed, work)
    agent_brief(records, trace, work)
    write_json(work / "source_index.json", {k: v for k, v in indexed.items() if k != "pdf_texts"})
    write_json(work / "execution.json", {"records": records, "clusters": clusters, "query_trace": trace,
                                        "reference_graph": graph, "plan": plan, "api_log": api_log,
                                        "inventory": indexed["inventory"], "warnings": indexed["warnings"],
                                        "advisory_notes": indexed["advisory_notes"], "raw_count": len(indexed["records"])})
    write_json(work / "candidates_ranked.json", records)
    write_json(work / "query_log.json", trace)
    publish(build_canonical(case, work), case, work, out)
    print(f"Executed {len(trace)} queries/graph steps, {len(records)} unique candidates. Partial result saved.")


def finalize(args, case, work, out):
    if not (work / "execution.json").exists():
        run_execute(args, case, work, out)
    canonical = build_canonical(case, work, review=True)
    errors = publish(canonical, case, work, out)
    indexed = read_json(work / "source_index.json")
    aliases = read_json(work / "contract_map.json", {})
    report = validate_result(case, read_json(out / "result.json"), canonical, indexed,
                             aliases if isinstance(aliases, dict) else {})
    if not report["valid"]:
        canonical["status"] = "partial"
        canonical["uncertainty"].extend(report["errors"])
        errors = publish(canonical, case, work, out)
    write_json(out / "validation.json", report)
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
