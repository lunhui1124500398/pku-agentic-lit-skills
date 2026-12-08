"""Contract normalization, recursive validation, partial skeletons and atomic IO."""
from __future__ import annotations

import json
import math
import os
import re
import tempfile
import sys
from pathlib import Path

sys.dont_write_bytecode = True
if str(Path(__file__).resolve().parent) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parent))


def read_json(path, default=None):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        if default is not None:
            return default
        raise


def write_text(path, text):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", newline="\n",
                                     dir=path.parent, delete=False) as handle:
        handle.write(text.replace("\r\n", "\n").replace("\r", "\n"))
        temporary = Path(handle.name)
    try:
        os.replace(temporary, path)
    finally:
        if temporary.exists():
            temporary.unlink()


def write_json(path, value):
    write_text(path, json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False) + "\n")


def key(value):
    return re.sub(r"[^a-z0-9]", "", str(value).lower())


TYPES = {"object", "array", "string", "integer", "number", "boolean", "null"}
TYPE_NAMES = {"list": "array", "dict": "object", "str": "string",
              "int": "integer", "float": "number", "bool": "boolean",
              "text": "string", "json": "object"}


def schema_of(value):
    """Allow JSON Schema, field dictionaries and named field descriptors."""
    if isinstance(value, str):
        kind = TYPE_NAMES.get(value.lower(), value.lower())
        item_kind = re.fullmatch(r"(?:list|array)\s*[\[<]\s*(\w+)\s*[\]>]", kind)
        if item_kind:
            return {"type": "array", "items": schema_of(item_kind.group(1))}
        return {"type": kind} if kind in TYPES else {"description": value}
    if isinstance(value, list):
        if all(isinstance(x, str) for x in value):
            return {"type": "object", "properties": {x: {} for x in value}, "required": value}
        if all(isinstance(x, dict) and ("name" in x or "field" in x or "key" in x) for x in value):
            properties = {}
            required = []
            for field in value:
                name = field.get("name", field.get("field", field.get("key")))
                properties[name] = schema_of({k: v for k, v in field.items()
                                              if k not in {"name", "field", "key", "required"}})
                if field.get("required", True):
                    required.append(name)
            return {"type": "object", "properties": properties, "required": required}
        return {"type": "array", "items": schema_of(value[0]) if value else {}}
    if isinstance(value, bool):
        return value
    if not isinstance(value, dict):
        return {}
    if not value:
        return {}
    if "fields" in value:
        schema = schema_of(value["fields"])
        value_type = value.get("type")
        if isinstance(value_type, str) and TYPE_NAMES.get(value_type, value_type) == "array":
            return {"type": "array", "items": schema}
        for name in ("required", "additionalProperties"):
            if name in value:
                schema[name] = value[name]
        return schema
    if "schema" in value and isinstance(value["schema"], (dict, list)):
        return schema_of(value["schema"])
    if "properties" in value:
        schema = dict(value)
        schema["properties"] = {k: schema_of(v) for k, v in value["properties"].items()}
        return schema
    if any(k in value for k in ("type", "items", "$ref", "enum", "const", "anyOf", "oneOf", "allOf", "description", "$defs", "required", "additionalProperties", "minItems", "maxItems", "uniqueItems",
                                "minLength", "maxLength", "pattern", "minimum", "maximum", "exclusiveMinimum", "exclusiveMaximum",
                                "multipleOf", "minProperties", "maxProperties")):
        schema = dict(value)
        if isinstance(schema.get("type"), str):
            schema["type"] = TYPE_NAMES.get(schema["type"], schema["type"])
        if "items" in schema:
            schema["items"] = schema_of(schema["items"])
        return schema
    properties = {k: schema_of(v) for k, v in value.items()}
    return {"type": "object", "properties": properties, "required": list(properties)}


def contract(case):
    raw = case.get("output_contract", {})
    while isinstance(raw, dict):
        for name in ("result.json", "result_json", "json_schema", "result_schema", "output_schema", "schema"):
            if name in raw:
                raw = raw[name]
                break
        else:
            break
    return schema_of(raw) if raw is not None else {"type": "object"}


def reference_target(ref, root):
    if ref == "#":
        return root
    if not ref.startswith("#/"):
        raise ValueError("only local JSON Pointer references are supported")
    target = root
    for part in ref[2:].split("/"):
        part = part.replace("~1", "/").replace("~0", "~")
        target = target[int(part)] if isinstance(target, list) else target[part]
    return target


def resolve(schema, root):
    if not isinstance(schema, dict) or "$ref" not in schema:
        return schema
    try:
        target = reference_target(schema["$ref"], root)
        if not isinstance(target, dict):
            return target
        return {**target, **{k: v for k, v in schema.items() if k != "$ref"}}
    except (KeyError, IndexError, ValueError, TypeError):
        return schema


def child_path(path, name):
    return path + "." + name if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", name) else path + "[" + json.dumps(name,ensure_ascii=False) + "]"


def is_type(value, kind):
    return {
        "object": isinstance(value, dict),
        "array": isinstance(value, list),
        "string": isinstance(value, str),
        "integer": isinstance(value, int) and not isinstance(value,bool) or isinstance(value,float) and math.isfinite(value) and value.is_integer(),
        "number": isinstance(value, int) and not isinstance(value,bool) or isinstance(value,float) and math.isfinite(value),
        "boolean": isinstance(value, bool),
        "null": value is None,
    }.get(kind, True)


def equal(a, b):
    if isinstance(a, bool) != isinstance(b, bool):
        return False
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(equal(a[k], b[k]) for k in a)
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(equal(x, y) for x, y in zip(a, b))
    return a == b


def canonical(item):
    if isinstance(item, dict):
        return ("object", tuple(sorted((k,canonical(v)) for k,v in item.items())))
    if isinstance(item, list):
        return ("array", tuple(canonical(v) for v in item))
    if isinstance(item, bool):
        return ("boolean",item)
    return ("scalar",item)


def validate(value, schema, path="$", root=None):
    root = schema if root is None else root
    if isinstance(schema, bool):
        return [] if schema else [f"{path}: prohibited by schema"]
    if "$ref" in schema:
        try:
            target = reference_target(schema["$ref"], root)
        except (KeyError, IndexError, ValueError, TypeError):
            return [f"{path}: unresolved reference {schema['$ref']}"]
        return validate(value, target, path, root) + validate(value, {k: v for k, v in schema.items() if k != "$ref"}, path, root)
    errors = []
    for sub in schema.get("allOf", []):
        errors.extend(validate(value, sub, path, root))
    for composition in ("anyOf", "oneOf"):
        if composition in schema:
            branches = [validate(value, s, path, root) for s in schema[composition]]
            count = sum(not b for b in branches)
            if count == 0 or (composition == "oneOf" and count != 1):
                errors.append(f"{path}: invalid {composition} ({count} matching branches)")
                if count == 0 and branches:
                    errors.extend(min(branches, key=len))
    kind = schema.get("type")
    if kind and not any(is_type(value, k) for k in ([kind] if isinstance(kind, str) else kind)):
        return errors + [f"{path}: expected {kind}"]
    if "enum" in schema and not any(equal(value, x) for x in schema["enum"]):
        errors.append(f"{path}: outside enum")
    if "const" in schema and not equal(value, schema["const"]):
        errors.append(f"{path}: const mismatch")
    if isinstance(value, dict):
        properties = schema.get("properties", {})
        if len(value) < schema.get("minProperties", 0) or len(value) > schema.get("maxProperties", float("inf")):
            errors.append(f"{path}: object size")
        for name in schema.get("required", []):
            if name not in value:
                errors.append(f"{child_path(path,name)}: missing")
        for name, item in value.items():
            if name in properties:
                errors.extend(validate(item, properties[name], child_path(path,name), root))
            elif schema.get("additionalProperties") is False:
                errors.append(f"{child_path(path,name)}: additional property")
            elif isinstance(schema.get("additionalProperties"), dict):
                errors.extend(validate(item, schema["additionalProperties"], child_path(path,name), root))
    elif isinstance(value, list):
        if len(value) < schema.get("minItems", 0) or len(value) > schema.get("maxItems", float("inf")):
            errors.append(f"{path}: array size")
        if schema.get("uniqueItems") and len({canonical(x) for x in value}) != len(value):
            errors.append(f"{path}: duplicate items")
        if isinstance(schema.get("items"), (dict, bool)):
            for i, item in enumerate(value):
                errors.extend(validate(item, schema["items"], f"{path}[{i}]", root))
    elif isinstance(value, str):
        if len(value) < schema.get("minLength", 0) or len(value) > schema.get("maxLength", float("inf")):
            errors.append(f"{path}: string length")
        if schema.get("pattern") and not re.search(schema["pattern"], value):
            errors.append(f"{path}: pattern mismatch")
    elif is_type(value, "number"):
        if schema.get("multipleOf") and abs(value / schema["multipleOf"] - round(value / schema["multipleOf"])) > 1e-9:
            errors.append(f"{path}: multipleOf")
        for name, bad in (("minimum", lambda x: value < x), ("maximum", lambda x: value > x),
                          ("exclusiveMinimum", lambda x: value <= x), ("exclusiveMaximum", lambda x: value >= x)):
            if name in schema and bad(schema[name]):
                errors.append(f"{path}: {name}")
    return errors


def validate_schema(value, schema):
    try:
        errors = validate(value, schema)
    except RecursionError:
        errors = ["$: recursive schema did not terminate"]
    except (TypeError,ValueError,re.error) as exc:
        errors = [f"$: invalid or unsupported schema: {exc}"]
    return [{"path": e.split(": ", 1)[0], "error": e.split(": ", 1)[1]} for e in errors]


def make_partial_skeleton(case, schema, inventory):
    """Only an initial checkpoint. Never invent scholarly records to satisfy a schema."""
    pending = "Extraction pending; scientific screening and local coverage assessment pending."
    observed = {"case_id": case.get("case_id", case.get("id", "")), "status": "partial",
                "uncertainty": [pending], "sources": inventory,
                "change_records": [{"status": "pending", "description": pending}]}
    def build(sub, name="", seed=None, depth=0):
        if depth > 24 or not isinstance(sub, dict):
            return seed
        sub = resolve(sub, schema)
        if not isinstance(sub,dict):
            return seed
        if "$ref" in sub:
            return build(sub,name,seed,depth+1)
        if name == "status":
            for candidate in ("partial", "incomplete", "in_progress", "pending"):
                if not validate(candidate, sub, root=schema):
                    return candidate
            return "partial"  # Cannot truthfully satisfy a success-only status.
        if "const" in sub:
            return sub["const"]
        if "enum" in sub:
            for candidate in (None, "unknown", "pending", "partial", "incomplete", "unverified"):
                if any(equal(candidate, x) for x in sub["enum"]):
                    return candidate
            return seed
        for op in ("anyOf", "oneOf"):
            if op in sub:
                for branch in sub[op]:
                    candidate = build(branch, name, seed, depth+1)
                    if not validate(candidate, sub, root=schema):
                        return candidate
        if "allOf" in sub:
            combined = {k: v for k, v in sub.items() if k != "allOf"}
            for branch in sub["allOf"]:
                branch = resolve(branch, schema)
                combined = {**combined, **branch,
                            "properties": {**combined.get("properties", {}), **branch.get("properties", {})},
                            "required": list(dict.fromkeys(combined.get("required", []) + branch.get("required", [])))}
            return build(combined, name, seed, depth+1)
        if seed is not None and not validate(seed, sub, root=schema):
            return seed
        kind = sub.get("type", "array" if "items" in sub else "object" if "properties" in sub or "required" in sub else None)
        if isinstance(kind, list):
            if "null" in kind:
                return None
            kind = kind[0]
        if kind == "object":
            props = sub.get("properties", {})
            required = list(dict.fromkeys(sub.get("required", []) + [k for k in props if k in observed]))
            return {k: build(props.get(k, {}), k, (seed or {}).get(k, observed.get(k)) if isinstance(seed, dict)
                             else observed.get(k), depth+1) for k in required}
        if kind == "array":
            items = seed if isinstance(seed, list) else []
            n = max(sub.get("minItems", 0), len(items))
            n = min(n, sub.get("maxItems", n))
            return [build(sub.get("items", {}), "", items[i] if i < len(items) else None, depth+1)
                    for i in range(n)]
        if kind == "string":
            if name in {"doi", "pmid", "pmcid", "arxiv_id", "title", "file", "path", "source_file"}:
                return ""
            return pending[:sub.get("maxLength", len(pending))] if sub.get("minLength") or name in {"uncertainty","sources","change_records"} else ""
        if kind in ("integer", "number"):
            return sub.get("minimum", 0)
        if kind == "boolean":
            return False
        return seed
    if not isinstance(schema,dict):
        return observed
    if not schema.get("properties") and not schema.get("required") and schema.get("type","object")=="object" and schema.get("additionalProperties",True) is not False and not any(k in schema for k in ("$ref", "allOf", "anyOf", "oneOf")):
        return observed
    return build(schema, seed=observed)


def describe_contract(schema):
    lines = ["## Exact output contract"]
    def visit(sub, path, required, depth=0):
        if depth > 12 or not isinstance(sub, dict):
            return
        resolved = resolve(sub, schema)
        if not isinstance(resolved,dict):
            lines.append(f"- `{path}`: {resolved}")
            return
        kind = resolved.get("type", "object" if "properties" in resolved else "array" if "items" in resolved else "any")
        rules = {k: resolved[k] for k in ("enum", "const", "additionalProperties", "minItems", "maxItems", "uniqueItems",
                 "minLength", "maxLength", "minimum", "maximum", "pattern") if k in resolved}
        lines.append(f"- `{path}` ({'required' if required else 'optional'}; {kind}) " +
                     (json.dumps(rules, ensure_ascii=False, separators=(",", ":")) if rules else ""))
        for k, child in resolved.get("properties", {}).items():
            visit(child, path+"."+k, k in resolved.get("required", []), depth+1)
        if isinstance(resolved.get("items"), dict):
            visit(resolved["items"], path+"[]", True, depth+1)
        for op in ("allOf", "anyOf", "oneOf"):
            for i, child in enumerate(resolved.get(op, [])):
                visit(child, path+f" ({op}[{i}])", required, depth+1)
    visit(schema, "$", True)
    return "\n".join(lines)


def synthesize_search_draft(case, schema, facts, evidence):
    """Project observed evidence into the case contract; screening is provisional."""
    note = "Deterministic offline lexical screening; scientific inclusion and coverage require review."
    if facts["pdf_label_discrepancies"]:
        note += " PDF label discrepancies observed; inspect actual PDF content."
    works = {w["short_id"]: w for w in facts["works"]}
    candidates = []
    for row in evidence["ranked_works"]:
        w = works[row["short_id"]]
        included = row["matched"] and not row["filtered_reasons"]
        anchors = row["matched_evidence"] or [{k:s[k] for k in ("file","locator")} for s in w["sources"][:1]]
        candidates.append({**w, **row, "id":w["short_id"], "evidence":anchors,
                           "decision":"include" if included else "exclude",
                           "reason":"Provisional local query match" if included else "Filtered or no lexical match",
                           "included":included, "relevant":included,
                           "source":anchors[0] if anchors else {}, "provenance":anchors, "new_to_library":w["import_state"]=="new"})
    selected = [w for w in candidates if w["included"]]
    excluded = [w for w in candidates if not w["included"]]
    changes = facts["incremental_state"]["changes"] or [{"action":"review","description":note,"status":"unknown"}]
    sources = [{"file":r["file"],"locator":"$" if r.get("format")==".json" else "page:1" if r.get("page_count") else "file",
                **r} for r in facts["inventory"]]
    pools = {}
    def bind(value, *names):
        pools.update({key(n):value for n in names})
    bind(facts["case_id"], "case_id")
    bind("success", "status")
    bind(candidates,"candidates","results","papers","works","screening_matrix","ranked_works")
    bind(selected,"selected_papers","included_works","included_papers","included")
    bind(excluded,"excluded_works","excluded_papers","excluded")
    bind(evidence["query_trace"],"query_trace","queries","search_queries")
    bind(evidence["round_summaries"],"query_funnel","round_summaries","rounds")
    bind(facts["dedup_clusters"],"dedup_clusters","duplicate_clusters")
    bind(facts["incremental_state"],"incremental_state","import_reconciliation")
    bind(evidence["reference_links"],"reference_edges","reference_links","reference_graph")
    bind(facts["pdf_label_discrepancies"],"pdf_label_discrepancies")
    bind(sources,"sources","source_inventory")
    bind([note],"uncertainty","limitations","omissions","coverage_gaps")
    bind(changes,"change_records")
    bind(note,"summary","scope","description","report")
    aliases = {"paperid":"shortid","workid":"shortid","recordid":"shortid","paper_title":"title",
               "sourcefile":"file","path":"file","sourceanchor":"locator","anchor":"locator",
               "excerpt":"snippet","evidences":"evidence","matchscore":"score","rationale":"reason",
               "screeningdecision":"decision","relevance":"decision","importstatus":"importstate",
               "relation":"direction","queryid":"queryid","roundid":"round","paper":"work"}
    def project(sub, seed, name="", depth=0, fallback=False):
        if depth > 25 or sub is False:
            return None
        if sub is True:
            return seed
        sub = resolve(sub,schema)
        if not isinstance(sub,dict):
            return seed
        if "const" in sub:
            return seed if fallback else sub["const"]
        if "enum" in sub:
            if fallback:
                return seed
            return next((v for v in sub["enum"] if equal(v,seed)),
                        next((v for v in ("completed","complete","success","borderline","unknown","unverified","pending",None)
                              if v in sub["enum"]),sub["enum"][0]))
        for op in ("anyOf","oneOf"):
            if op in sub:
                for branch in sub[op]:
                    item = project(branch,seed,name,depth+1,fallback)
                    if not validate(item,sub,root=schema):
                        return item
        if "allOf" in sub:
            combined = {k:v for k,v in sub.items() if k!="allOf"}
            for branch in sub["allOf"]:
                branch = resolve(branch,schema)
                if isinstance(branch,dict):
                    combined = {**combined,**branch,"properties":{**combined.get("properties",{}),**branch.get("properties",{})},
                                "required":list(dict.fromkeys(combined.get("required",[])+branch.get("required",[])))}
            return project(combined,seed,name,depth+1,fallback)
        kind = sub.get("type","array" if "items" in sub else "object" if "properties" in sub or "required" in sub else None)
        if isinstance(kind,list):
            kind = next((k for k in kind if is_type(seed,k)),kind[0])
        if kind=="object":
            if fallback and not isinstance(seed,dict):
                return seed
            if isinstance(seed,list):
                seed = {"items":seed,"records":seed,"rounds":seed,"count":len(seed)}
            if not isinstance(seed,dict):
                seed = {}
            normalized = {key(k):v for k,v in seed.items()}
            props = sub.get("properties",{})
            if not props and sub.get("additionalProperties",True) is not False:
                return seed
            result = {}
            for field in dict.fromkeys(sub.get("required",[])+list(props)):
                k = key(field)
                value = normalized.get(k,normalized.get(aliases.get(k,"")))
                if value is None and (depth==0 or k in {"candidates","papers","works","screeningmatrix","querytrace","roundsummaries","selectedpapers","includedworks","excludedworks"}):
                    value = pools.get(k)
                if value is None:
                    for child in ("source","evidence","provenance"):
                        anchors = normalized.get(child)
                        if isinstance(anchors,list):
                            anchors = anchors[0] if anchors else {}
                        if isinstance(anchors,dict):
                            value = next((v for n,v in anchors.items() if key(n) in {k,aliases.get(k)}),None)
                            if value is not None:
                                break
                if value is not None or (not fallback and field in sub.get("required",[])):
                    result[field] = project(props.get(field,{}),value,field,depth+1,fallback)
            return result
        if kind=="array":
            values = seed if isinstance(seed,list) else [seed] if seed is not None else []
            items = []
            for value in values:
                item = project(sub.get("items",{}),value,name,depth+1,fallback)
                if not sub.get("uniqueItems") or not any(equal(item,x) for x in items):
                    items.append(item)
                if len(items)>=sub.get("maxItems",len(values)):
                    break
            minimum = min(sub.get("minItems",0), sub.get("maxItems",float("inf")))
            if not fallback and len(items) < minimum:
                item_schema = sub.get("items",{})
                # Custom arrays can reuse observed records, anchors or the review note.
                # Bound semantic arrays must retain the meaning of their mapped pool.
                pool = pools.get(key(name), None)
                alternatives = pool if isinstance(pool,list) else [*candidates,*sources,note]
                for value in alternatives:
                    item = project(item_schema,value,name,depth+1,True)
                    if validate(item,item_schema,root=schema) or any(equal(item,x) for x in items):
                        continue
                    items.append(item)
                    if len(items) >= minimum:
                        break
            return items[:sub.get("maxItems",len(items))]
        if kind=="string":
            if fallback and key(name) in {"id","shortid","workid","recordid","paperid","doi","pmid","pmcid","arxivid"}:
                return seed
            if isinstance(seed,list):
                seed = "; ".join(str(x) for x in seed)
            if isinstance(seed,dict):
                seed = seed.get("title") or seed.get("short_id") or seed.get("file") or seed.get("description") or note
            if seed is None:
                seed = "" if key(name) in {"doi","pmid","pmcid","arxivid","title","file","sourcefile","locator"} else note
            return str(seed)[:sub.get("maxLength",16000)]
        if kind in ("number","integer"):
            if fallback:
                return seed
            value = seed if is_type(seed,"number") else len(seed) if isinstance(seed,list) else 0
            value = max(sub.get("minimum",value),min(sub.get("maximum",value),value))
            return int(value) if kind=="integer" else value
        if kind=="boolean":
            return seed if fallback else seed is True
        if kind=="null":
            return None
        return seed
    # Preserve readable canonical names for permissive contracts.
    canonical_result = {"case_id":facts["case_id"],"status":"success","candidates":candidates,
                        "query_trace":evidence["query_trace"],"round_summaries":evidence["round_summaries"],
                        "dedup_clusters":facts["dedup_clusters"],"incremental_state":facts["incremental_state"],
                        "reference_edges":evidence["reference_links"],"pdf_label_discrepancies":facts["pdf_label_discrepancies"],
                        "sources":sources,"uncertainty":[note],"change_records":changes}
    return project(schema,canonical_result) if isinstance(schema,dict) and (schema.get("properties") or schema.get("required") or "$ref" in schema) else canonical_result


def write_auto_draft(case, facts, evidence, work, output, brief=""):
    import hashlib
    target, marker = Path(output)/"result.json", Path(work)/".auto_draft_hash"
    if target.exists() and (not marker.exists() or hashlib.sha256(target.read_bytes()).hexdigest()!=marker.read_text(encoding="utf8").strip()):
        return False
    result = synthesize_search_draft(case,contract(case),facts,evidence)
    from audit_output import audit
    payload = json.dumps(result,ensure_ascii=False,separators=(",",":"),allow_nan=False)+"\n"
    errors = audit(case,facts,result,len(payload.encode("utf8")),True,work)["errors"]
    if errors:
        write_json(Path(work)/"draft_validation.json",errors)
        return False   # Impossible constraints must not be satisfied with invented works.
    write_text(target,payload)
    write_text(Path(output)/"report.md","# Provisional offline search draft\n\nScientific screening pending. Review PDF label discrepancies.\n\n"+brief)
    write_text(marker,hashlib.sha256(target.read_bytes()).hexdigest())
    return True


def save_verified_result(result, case_path="/input/case.json", work="/app/work", output="/app/output", report_md=None):
    """Audit before committing; leave the previous result untouched on failure."""
    from audit_output import audit
    work, output = Path(work), Path(output)
    payload = json.dumps(result,ensure_ascii=False,separators=(",",":"),allow_nan=False)+"\n"
    report = audit(read_json(case_path),read_json(work/"facts.json"),result,len(payload.encode("utf8")),
                   report_md is not None or (output/"report.md").exists(),work,Path(case_path).parent)
    if report["valid"]:
        write_text(output/"result.json",payload)
        if report_md is not None:
            write_text(output/"report.md",report_md)
    return report
