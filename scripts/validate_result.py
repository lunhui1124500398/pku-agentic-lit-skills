"""Independently rescan source metadata, verify result identity and evidence."""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.dont_write_bytecode = True
if str(Path(__file__).resolve().parent) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from case_io import contract, key, project, read_json, validate, write_json
from dedup_merge import fingerprint
from query_engine import normalize
from source_loader import doi, scan


def validate_result(case, result, canonical, indexed, aliases=None):
    errors = validate(result, contract(case))
    expected = project(canonical, contract(case), [], aliases=aliases)
    if expected != result:
        errors.append("result.json differs from the contract projection of the reviewed canonical data")
    records = indexed["records"]
    known_dois = {r["doi"] for r in records if r["doi"]}
    known_titles = {fingerprint(r["title"]) for r in records if r["title"]}
    source_keys = {(s["file"], s["locator"]): r for r in records for s in r["sources"]}
    graph_keys = {(e["provenance"]["file"], e["provenance"]["locator"]) for e in indexed["reference_graph"]}
    paper_title_keys = {"title", "papertitle", "documenttitle", "canonicaltitle"}
    doi_keys = {"doi", "canonicaldoi", "doiurl"}
    checked = 0

    def inspect(value, path):
        nonlocal checked
        if isinstance(value, list):
            for i, item in enumerate(value):
                inspect(item, f"{path}[{i}]")
        elif isinstance(value, dict):
            for name, item in value.items():
                field = key(name)
                # Title/DOI slots are checked recursively, including version conflicts.
                if field in doi_keys and isinstance(item, str) and item:
                    checked += 1
                    if doi(item) not in known_dois:
                        errors.append(f"{path}.{name}: DOI absent from scanned bibliographic records")
                if field in paper_title_keys and isinstance(item, str) and item:
                    checked += 1
                    if fingerprint(item) not in known_titles:
                        errors.append(f"{path}.{name}: title absent from scanned bibliographic records")
                # Raw reference graph targets are observations, not necessarily resolved papers.
                if field not in {"references", "referencegraph", "citationgraph", "queryplan",
                                 "raw", "inventory", "sourcepreview", "target", "source", "referenceedges",
                                 "fieldpaths", "fieldsources"}:
                    inspect(item, f"{path}.{name}")
    inspect(result, "$")
    inspect(canonical.get("candidates", []), "$canonical.candidates")
    for candidate in canonical.get("candidates", []):
        rid = candidate.get("record_id", "")
        sources = candidate.get("sources", [])
        if not sources:
            errors.append(f"{rid}: no sources")
        local = []
        for source in sources:
            pair = (source.get("file"), source.get("locator"))
            if pair not in source_keys:
                errors.append(f"{rid}: unverified source location {pair}")
            else:
                local.append(source_keys[pair])
        for field in ("title", "doi", "pmid", "pmcid", "arxiv_id", "authors", "year", "venue",
                      "abstract", "type", "citation_count", "url", "open_access", "publication_status"):
            value = candidate.get(field)
            if value is not None and value != "" and value != [] and not any(r.get(field) == value for r in local):
                errors.append(f"{rid}: {field} does not occur in cluster sources")
        if candidate.get("doi"):
            for field in ("citation_count", "open_access", "publication_status", "url"):
                value = candidate.get(field)
                if value not in (None, "") and not any(r["doi"] == candidate["doi"] and r.get(field) == value for r in local):
                    errors.append(f"{rid}: {field} is unsupported for canonical DOI version")
        if candidate.get("full_text_status") == "local_pdf" and not any(
                r["full_text_status"] == "local_pdf" and r["doi"] == candidate.get("doi") for r in local):
            errors.append(f"{rid}: full-text availability unsupported")
        for evidence in candidate.get("matched_evidence", []):
            field, excerpt = evidence.get("field"), evidence.get("excerpt", "")
            evidence_sources = evidence.get("sources", [])
            if not excerpt or not evidence_sources:
                errors.append(f"{rid}: empty evidence or missing source")
                continue
            for s in evidence_sources:
                raw = source_keys.get((s.get("file"), s.get("locator")))
                if raw is None or not normalize(excerpt) in normalize(raw.get(field)):
                    errors.append(f"{rid}: evidence not located in claimed source field")
    for edge in canonical.get("reference_graph", []):
        origin = edge.get("provenance", {})
        if (origin.get("file"), origin.get("locator")) not in graph_keys:
            errors.append("Unverified retained-reference location")
    case_id = case.get("case_id", case.get("id", case.get("input_id", "")))
    if result.get("case_id", case_id) != case_id or canonical.get("case_id") != case_id:
        errors.append("case_id mismatch")
    return {"valid": not errors, "errors": list(dict.fromkeys(errors)), "identity_fields_checked": checked,
            "source_records_checked": len(records), "candidate_clusters_checked": len(canonical.get("candidates", [])),
            "scope": "Local parsed evidence and output contract; relevance judgments require review."}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", default="/input/case.json")
    parser.add_argument("--input-root", default="/input")
    parser.add_argument("--work", default="/app/work")
    parser.add_argument("--output", default="/app/output")
    args = parser.parse_args()
    work, out = Path(args.work), Path(args.output)
    result = read_json(out / "result.json")
    canonical = read_json(work / "canonical_result.json", result)
    indexed = scan(args.input_root, work / "api_cache")
    aliases = read_json(work / "contract_map.json", {})
    report = validate_result(read_json(args.case), result, canonical, indexed,
                             aliases if isinstance(aliases, dict) else {})
    write_json(out / "validation.json", report)
    print(report)
    sys.exit(0 if report["valid"] else 1)


if __name__ == "__main__":
    main()
