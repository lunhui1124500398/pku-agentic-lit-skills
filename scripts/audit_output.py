"""Read-only post-synthesis audit: schema, identifiers, provenance, scope and size."""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

sys.dont_write_bytecode = True
if str(Path(__file__).resolve().parent) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from contract_tools import contract, read_json, validate_schema, write_json, key, child_path
from extract_fact_pack import collect_ids, doi
from run_search_engine import graph_links, endpoint_keys, identities


def audit(case, facts, result, size, report_present):
    errors = validate_schema(result, contract(case))
    warnings = []
    def fail(path, message):
        errors.append({"path": path, "error": message})
    known = {k: {str(x).casefold() for x in v} for k,v in facts["known_ids"].items()}
    inventory = {r["file"]: r for r in facts["inventory"]}
    works = facts["works"]
    work_index = {w["short_id"]: w for w in works}
    links, _ = graph_links(works, facts["reference_graph"])
    verified = set()
    for edge in links:
        left = set(edge["source_record_ids"]) | endpoint_keys(edge["source"])
        right = set(edge["target_record_ids"]) | endpoint_keys(edge["target"])
        if edge.get("direction") == "cited_by":
            left, right = right, left
        verified.update((a,b) for a in left for b in right)

    def lookup(value):
        if not isinstance(value, str):
            return None
        normalized = value.replace("\\", "/")
        if normalized in inventory:
            return inventory[normalized]
        for prefix in ("/input/", "/app/work/", "work/"):
            if normalized.startswith(prefix) and normalized[len(prefix):] in inventory:
                return inventory[normalized[len(prefix):]]
        return None

    def endpoints(value):
        values = endpoint_keys(value)
        if isinstance(value, str) and value in work_index:
            values.add(value)
        for w in works:
            if values & identities(w):
                values.add(w["short_id"])
        return values

    if size > 500_000:
        fail("$", "result.json exceeds 500 KB")
    discrepancy_mentioned = False
    actual_id = case.get("case_id", case.get("id", ""))
    if facts.get("case_id") != actual_id:
        fail("$","facts.json belongs to a different case; regenerate extraction")
    overclaims = re.compile(
        r"(?i)\b(?:searched|queried|accessed|called)\s+(?:the\s+)?(?:live|remote|online)\b|"
        r"\b(?:live|remote|online)\s+(?:API\s+)?(?:search|query|retrieval)\s+(?:was\s+)?(?:executed|performed|completed)\b|"
        r"\b(?:global(?:ly)?|worldwide)\s+(?:novel(?:ty)?|complete(?:ness)?|exhaustive|coverage (?:is )?complete)\b|"
        r"\b(?:all|every)\s+(?:published |existing )?(?:papers|studies|literature)\s+(?:were |was |have been )?(?:retrieved|covered|searched)\b|"
        r"\b(?:first ever|no prior (?:research|work|studies) exist(?:s)?|exhaustive global search)\b|"
        r"\b(?:searched|queried|accessed)\s+(?:all|every)\s+(?:published |existing )?(?:papers|studies|literature|databases)\b|"
        r"\b(?:live|remote|online)\s+(?:Crossref|Europe PMC|PubMed|OpenAlex|Semantic Scholar)\b|"
        r"\u5168\u7403\u9996\u521b|\u5168\u7403\u65e0\u5148\u4f8b|\u5df2\u6267\u884c\u5b9e\u65f6\u68c0\u7d22"
    )
    negated = re.compile(r"(?i)\b(?:no|not|never|cannot|without|unverified|avoid|unsubstantiated|unknown)\b")
    def identifier_check(value,path,field=""):
        for kind,ids in collect_ids({field:value}).items():
            for identifier in ids:
                if identifier.casefold() not in known.get(kind,set()):
                    fail(path,f"unobserved {kind}: {identifier}")

    def locally_new(value):
        matched = endpoints(value)
        return any(w["short_id"] in matched and w["import_state"]=="new" for w in works)

    def walk(value, path="$", field="", anchor=None, work=None, edge_context=False):
        nonlocal discrepancy_mentioned
        if isinstance(value, dict):
            normalized = {key(k): (k,v) for k,v in value.items()}
            for k, v in value.items():
                nk = key(k)
                identifier_check(k,child_path(path,k))
                if nk in {"file","sourcefile","path","textfile"} and isinstance(v,str) and v:
                    entry = lookup(v)
                    if not entry:
                        fail(child_path(path,k), f"unobserved source file {v!r}; use inventory file")
                    elif nk != "textfile" or anchor is None:
                        anchor = entry
            for k in ("shortid","recordid","workid","doi"):
                if k in normalized:
                    candidate = normalized[k][1]
                    matching = endpoints(candidate)
                    work = next((w for w in works if w["short_id"] in matching), work)
            if "caseid" in normalized and normalized["caseid"][1] != actual_id:
                fail(child_path(path,normalized["caseid"][0]), f"expected case_id {actual_id!r}")
            if path == "$":
                for name in ("status","sources","uncertainty","changerecords"):
                    if name in normalized and normalized[name][1] in (None,"",[],{}):
                        fail(child_path(path,normalized[name][0]), "must be non-empty; explain observed state or uncertainty")
            left = next((normalized[k][1] for k in ("source","citing","citingdoi","citingwork","citingpaper","sourceid","sourcedoi","sourcerecordids","from") if k in normalized), None)
            right = next((normalized[k][1] for k in ("target","cited","citeddoi","citedwork","citedpaper","targetid","targetdoi","targetrecordids","to") if k in normalized), None)
            relation = str(normalized.get("relation", normalized.get("direction", ("","cites")))[1]).lower()
            if left is not None and right is not None and (relation in {"cites","cited_by","citedby"} or edge_context):
                def many(x):
                    return set().union(*(endpoints(i) for i in x)) if isinstance(x,list) else endpoints(x)
                a,b = many(left),many(right)
                if relation in {"cited_by","citedby"}:
                    a,b = b,a
                if not any((x,y) in verified for x in a for y in b):
                    fail(path, "citation edge or direction not observed; copy an exact reference_graph edge")
            for k,v in value.items():
                nk = key(k)
                child = child_path(path,k)
                if nk in {"bodytext","fulltext","rawtext"} and v not in (None,"",[],{}):
                    fail(child, "raw full-text field prohibited; use a short anchored snippet")
                if nk == "pdflabeldiscrepancies" and v:
                    discrepancy_mentioned = True
                if nk in {"newtolibrary","newtolocalbaseline"}:
                    if v is True and (work is None or work["import_state"] != "new"):
                        fail(child,"new-to-library claim lacks explicit local import evidence")
                    if isinstance(v,list):
                        for i, item in enumerate(v):
                            if not locally_new(item):
                                fail(f"{child}[{i}]","new-to-library work lacks explicit local import evidence")
                if nk in {"importstate","importstatus"} and v=="new" and work is not None and work["import_state"]!="new":
                    fail(child,"new import state contradicts local snapshot")
                if nk in {"livesearchexecuted","remoteapicalled","remoteapiexecuted","globallynovel","globalcoveragecomplete","globalcompleteness"} and v is True:
                    fail(child,"unsupported live/global assertion")
                walk(v,child,nk,anchor,work,edge_context or nk in {"edges","referencegraph","referenceedges","citationedges","referencelinks","citations","references"})
        elif isinstance(value,list):
            for i,v in enumerate(value):
                walk(v,f"{path}[{i}]",field,anchor,work,edge_context)
        elif isinstance(value,(str,int)) and not isinstance(value,bool):
            string = str(value)
            identifier_check(value,path,field)
            if field=="doi" and string.strip().lower() not in {"","unknown","unavailable","n/a","none","null"} and not doi(string):
                fail(path,"invalid DOI field; use an observed DOI or an explicit missing value")
            for match in re.finditer(r"(?i)\bpage\s*:\s*(\d+)", string):
                if anchor is None and field in {"locator","page","anchor","sourceanchor"}:
                    fail(path, "page locator has no verified file anchor")
                count = anchor.get("page_count") if anchor else None
                page = int(match.group(1))
                if page < 1 or count is not None and page > count:
                    fail(path, f"page:{page} outside known page range (1..{count})")
            if re.search(r"\[page:\d+\]\s*\n", string):
                fail(path,"raw page-marked PDF dump prohibited")
            if len(string) > 16_000:
                fail(path,"oversized string; retain bounded evidence snippets")
            for match in overclaims.finditer(string):
                before = string[max(0,match.start()-60):match.start()]
                after = string[match.end():match.end()+50]
                qualified = negated.search(before.rsplit(".",1)[-1]) or re.match(r"(?i)\s+(?:is |was |are |were )?(?:not|cannot be|unverified)",after)
                if not qualified:
                    fail(path,"unsupported offline/global coverage assertion")
            if re.search(r"(?i)\bnew[_ -]to[_ -](?:library|local[_ -]baseline)\b",string):
                if (work is None or work["import_state"] != "new") and not negated.search(string):
                    fail(path,"new-to-library claim lacks explicit local import evidence")
            if field == "status" and string.lower() in {"partial","incomplete","pending"}:
                warnings.append({"path":path,"warning":"result remains partial"})
            if re.search(r"(?i)(?:pdf|label).{0,60}(?:discrepan|mismatch|contradict|conflict)|(?:discrepan|mismatch|contradict|conflict).{0,60}(?:pdf|label)|\u6807\u7b7e.{0,30}\u4e0d\u4e00\u81f4",string):
                discrepancy_mentioned = True
    walk(result)
    if facts["pdf_label_discrepancies"] and not discrepancy_mentioned:
        fail("$", "PDF/label discrepancies exist; explain them in a contract-allowed field")
    if not report_present:
        warnings.append({"path":"report.md","warning":"report.md missing"})
    return {"valid": not errors, "errors": errors, "warnings": warnings}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case",type=Path,default=Path("/input/case.json"))
    parser.add_argument("--work",type=Path,default=Path("/app/work"))
    parser.add_argument("--output",type=Path,default=Path("/app/output"))
    a = parser.parse_args()
    path = a.output / "result.json"
    try:
        case = read_json(a.case)
        if not path.is_file():
            raise ValueError("result.json is missing; synthesize it before auditing")
        if not (a.work / "facts.json").exists():
            import tempfile
            from extract_fact_pack import extract
            with tempfile.TemporaryDirectory() as tmp_out:
                extract(a.case, a.case.parent/"task.md", a.case.parent, a.work, Path(tmp_out))
        size = path.stat().st_size
        if size > 500_000:
            report = {"valid":False,"errors":[{"path":"$","error":"result.json exceeds 500 KB"}],"warnings":[]}
        else:
            def pairs(items):
                result = {}
                for name,value in items:
                    if name in result:
                        raise ValueError(f"duplicate JSON key {name!r}")
                    result[name]=value
                return result
            def nonfinite(value):
                raise ValueError(f"non-finite JSON number {value}")
            result = json.loads(path.read_text(encoding="utf-8-sig"),object_pairs_hook=pairs,parse_constant=nonfinite)
            report = audit(case,read_json(a.work/"facts.json"),result,size,(a.output/"report.md").is_file())
    except (OSError, ValueError, TypeError, KeyError) as exc:
        report = {"valid":False,"errors":[{"path":"$","error":f"cannot audit input: {exc}"}],"warnings":[]}
    write_json(a.work/"audit_report.json",report)
    print(json.dumps(report,ensure_ascii=False,indent=2))
    return 0 if report["valid"] else 1


if __name__ == "__main__":
    sys.exit(main())
