"""Contract normalization, conservative projection, validation and atomic IO."""
from __future__ import annotations

import json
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
        handle.write(text)
        temporary = Path(handle.name)
    try:
        os.replace(temporary, path)
    finally:
        if temporary.exists():
            temporary.unlink()


def write_json(path, value):
    write_text(path, json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n")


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
    if not isinstance(value, dict):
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
        schema.setdefault("type", "object")
        schema["properties"] = {k: schema_of(v) for k, v in value["properties"].items()}
        return schema
    if any(k in value for k in ("type", "items", "$ref", "enum", "const", "anyOf", "oneOf", "allOf", "description")):
        schema = dict(value)
        if isinstance(schema.get("type"), str):
            schema["type"] = TYPE_NAMES.get(schema["type"], schema["type"])
        if "items" in schema:
            schema["items"] = schema_of(schema["items"])
        if "items" in schema:
            schema.setdefault("type", "array")
        return schema
    properties = {k: schema_of(v) for k, v in value.items()}
    return {"type": "object", "properties": properties, "required": list(properties)}


def contract(case):
    raw = case.get("output_contract", {})
    if isinstance(raw, dict):
        for name in ("result.json", "result_json", "json_schema", "result_schema", "output_schema"):
            if name in raw:
                raw = raw[name]
                break
    return schema_of(raw) if raw else {"type": "object"}


def resolve(schema, root):
    ref = schema.get("$ref", "")
    if ref.startswith("#/"):
        try:
            target = root
            for part in ref[2:].split("/"):
                target = target[part.replace("~1", "/").replace("~0", "~")]
            return {**target, **{k: v for k, v in schema.items() if k != "$ref"}}
        except (KeyError, TypeError):
            pass
    return schema


def is_type(value, kind):
    return {
        "object": isinstance(value, dict),
        "array": isinstance(value, list),
        "string": isinstance(value, str),
        "integer": isinstance(value, int) and not isinstance(value, bool),
        "number": isinstance(value, (int, float)) and not isinstance(value, bool),
        "boolean": isinstance(value, bool),
        "null": value is None,
    }.get(kind, True)


def validate(value, schema, path="$", root=None):
    root = schema if root is None else root
    schema = resolve(schema, root)
    errors = []
    for sub in schema.get("allOf", []):
        errors.extend(validate(value, sub, path, root))
    for composition in ("anyOf", "oneOf"):
        if composition in schema:
            count = sum(not validate(value, s, path, root) for s in schema[composition])
            if count == 0 or (composition == "oneOf" and count != 1):
                errors.append(f"{path}: invalid {composition}")
    kind = schema.get("type")
    if kind and not any(is_type(value, k) for k in ([kind] if isinstance(kind, str) else kind)):
        return errors + [f"{path}: expected {kind}"]
    if "enum" in schema and value not in schema["enum"]:
        errors.append(f"{path}: outside enum")
    if "const" in schema and value != schema["const"]:
        errors.append(f"{path}: const mismatch")
    if isinstance(value, dict):
        properties = schema.get("properties", {})
        if len(value) < schema.get("minProperties", 0) or len(value) > schema.get("maxProperties", float("inf")):
            errors.append(f"{path}: object size")
        for name in schema.get("required", []):
            if name not in value:
                errors.append(f"{path}.{name}: missing")
        for name, item in value.items():
            if name in properties:
                errors.extend(validate(item, properties[name], f"{path}.{name}", root))
            elif schema.get("additionalProperties") is False:
                errors.append(f"{path}.{name}: additional property")
            elif isinstance(schema.get("additionalProperties"), dict):
                errors.extend(validate(item, schema["additionalProperties"], f"{path}.{name}", root))
    elif isinstance(value, list):
        if len(value) < schema.get("minItems", 0) or len(value) > schema.get("maxItems", float("inf")):
            errors.append(f"{path}: array size")
        if schema.get("uniqueItems") and len({json.dumps(x, sort_keys=True) for x in value}) != len(value):
            errors.append(f"{path}: duplicate items")
        if isinstance(schema.get("items"), dict):
            for i, item in enumerate(value):
                errors.extend(validate(item, schema["items"], f"{path}[{i}]", root))
    elif isinstance(value, str):
        if len(value) < schema.get("minLength", 0) or len(value) > schema.get("maxLength", float("inf")):
            errors.append(f"{path}: string length")
        if schema.get("pattern") and not re.search(schema["pattern"], value):
            errors.append(f"{path}: pattern mismatch")
    elif is_type(value, "number"):
        for name, bad in (("minimum", lambda x: value < x), ("maximum", lambda x: value > x),
                          ("exclusiveMinimum", lambda x: value <= x), ("exclusiveMaximum", lambda x: value >= x)):
            if name in schema and bad(schema[name]):
                errors.append(f"{path}: {name}")
    return errors


ALIASES = {
    "case_id": ["id", "input_id", "case", "case_identifier"],
    "candidates": ["candidate_set", "candidate_literature", "candidate_papers", "papers", "literature",
                   "literature_candidates", "search_results", "records", "bibliography", "hits", "all_candidates",
                   "candidate_records", "retrieved_records", "retrieved_papers"],
    "ranked_results": ["ranked_papers", "ranked_candidates", "ranked_literature", "results", "selected",
                       "included_papers", "included", "screened_results", "shortlist", "final_results", "ranking",
                       "selected_records", "selected_papers", "ranked_records", "screened_papers"],
    "excluded": ["excluded_papers", "exclusions", "excluded_records"],
    "query_trace": ["query_log", "queries", "search_log", "search_trace", "search_history", "iteration_log",
                    "retrieval_trace", "search_iterations", "rounds", "query_rounds", "search_rounds"],
    "dedup_clusters": ["duplicates", "deduplication", "deduplication_records", "duplicate_clusters", "merge_records"],
    "sources": ["source", "provenance", "evidence_sources", "source_locations", "source_records", "citations"],
    "incremental_state": ["incremental_import", "import_state", "incremental", "delta", "import_diff"],
    "change_records": ["changes", "change_log", "delta_records", "import_changes"],
    "uncertainty": ["limitations", "omissions", "missing", "warnings", "uncertainties", "gaps", "coverage_limits"],
    "relevance_rationale": ["rationale", "reason", "relevance", "selection_reason", "screening_reason"],
    "matched_evidence": ["evidence", "evidence_snippets", "supporting_evidence", "evidence_fragments"],
    "venue": ["journal", "publication", "journal_name", "container_title", "publisher_venue"],
    "year": ["publication_year", "pub_year", "published_year"],
    "authors": ["author", "author_list"],
    "record_id": ["paper_id", "document_id", "candidate_id", "work_id", "id"],
    "score": ["relevance_score", "ranking_score", "rank_score"],
    "decision": ["screening_decision", "selection", "include_exclude"],
    "file": ["path", "source_file", "file_path", "source_path"],
    "locator": ["jsonpath", "json_path", "field_path", "location", "pointer"],
    "query_plan": ["plan", "search_plan", "query_strategy"],
    "reference_graph": ["citation_graph", "references", "reference_edges", "citation_edges"],
    "quality_audit": ["quality_checks", "quality_control", "audit", "verification", "quality_review"],
    "source_coverage": ["coverage", "database_coverage", "source_summary", "source_inventory"],
    "subquestions": ["subquestion_ids", "research_subquestions", "sub_questions"],
    "search_scope": ["scope", "search_boundary", "coverage_scope"],
    "new_candidates": ["new_records", "new_papers", "incremental_candidates", "delta_candidates"],
    "overlap_candidates": ["overlap_records", "already_imported", "existing_matches"],
}


def lookup(mapping, name):
    if not isinstance(mapping, dict):
        return None
    names = {key(k): v for k, v in mapping.items()}
    if key(name) in names:
        return names[key(name)]
    for canonical, variants in ALIASES.items():
        if key(name) in {key(canonical), *(key(x) for x in variants)} and key(canonical) in names:
            return names[key(canonical)]
    return None


def selected(mapping, name, path, aliases):
    aliases = aliases or {}
    selector = aliases.get(re.sub(r"\[\d+\]", "[*]", path), aliases.get(name))
    if not isinstance(selector, str):
        return lookup(mapping, name)
    if selector == ".":
        return mapping
    value = mapping
    for component in selector.split("."):
        if not isinstance(value, dict) or component not in value:
            return None
        value = value[component]
    return value


def default_for(schema):
    kind = schema.get("type")
    if isinstance(kind, list):
        kind = "null" if "null" in kind else kind[0]
    if "const" in schema:
        return schema["const"]
    if "default" in schema:
        return schema["default"]
    return {"array": [], "object": {}, "string": "", "integer": None,
            "number": None, "boolean": None, "null": None}.get(kind)


def project(data, schema, missing, path="$", root=None, aliases=None):
    root = schema if root is None else root
    schema = resolve(schema, root)
    for choice in ("anyOf", "oneOf"):
        if choice in schema:
            for sub in schema[choice]:
                trial_missing = []
                trial = project(data, sub, trial_missing, path, root, aliases)
                if not validate(trial, sub, path, root):
                    missing.extend(trial_missing)
                    return trial
    kind = schema.get("type")
    if isinstance(kind, list):
        if data is None and "null" in kind:
            return None
        kind = next((k for k in kind if is_type(data, k)), kind[0])
    if kind == "object" or "properties" in schema:
        mapping = data if isinstance(data, dict) else {}
        result = dict(mapping) if schema.get("additionalProperties", True) is not False else {}
        for name, sub in schema.get("properties", {}).items():
            item = selected(mapping, name, f"{path}.{name}", aliases)
            if (item is None or not isinstance(item, dict)) and path == "$" and key(name) in {
                    "result", "results", "mainresult", "output", "deliverable"} and sub.get("type") == "object":
                item = mapping
            if item is None and name not in schema.get("required", []) and "default" not in sub:
                continue
            result[name] = project(item, sub, missing, f"{path}.{name}", root, aliases)
        for name in schema.get("required", []):
            if name not in result:
                result[name] = lookup(mapping, name)
                if result[name] is None:
                    missing.append(f"{path}.{name}")
        return result
    if kind == "array":
        if data is None:
            missing.append(path)
            return []
        items = data if isinstance(data, list) else [data]
        return [project(selected(x, "", f"{path}[{i}]", aliases)
                        if aliases and re.sub(r"\[\d+\]", "[*]", f"{path}[{i}]") in aliases else x,
                        schema.get("items", {}), missing, f"{path}[{i}]", root, aliases) for i, x in enumerate(items)]
    if data is None:
        missing.append(path)
        return default_for(schema)
    if kind == "string" and not isinstance(data, str):
        data = "; ".join(str(x) for x in data) if isinstance(data, list) and all(isinstance(x, str) for x in data) else json.dumps(data, ensure_ascii=False)
    if kind in ("integer", "number") and isinstance(data, str):
        try:
            data = int(data) if kind == "integer" else float(data)
        except ValueError:
            pass
    if kind and not is_type(data, kind):
        missing.append(path)
        return default_for(schema)
    if "enum" in schema and data not in schema["enum"]:
        match = next((x for x in schema["enum"] if key(x) == key(data)), None)
        if match is None and path.rsplit(".", 1)[-1] == "status":
            equivalents = {"complete": {"completed", "success", "ok", "done"},
                           "partial": {"incomplete", "partialsuccess", "partialresult", "inprogress"}}
            match = next((x for x in schema["enum"] if key(x) in equivalents.get(str(data), set())), None)
        if match is None:
            missing.append(path)
            return default_for(schema)
        return match
    return data


def shape_result(canonical, case, aliases=None):
    schema = contract(case)
    missing = []
    result = project(canonical, schema, missing, aliases=aliases)
    if missing:
        canonical["uncertainty"].append("Contract fields lacking exact evidence or mapping: " + ", ".join(sorted(set(missing))[:100]))
        if canonical.get("status") in {"complete", "success"}:
            canonical["status"] = "partial"
        result = project(canonical, schema, [], aliases=aliases)
    return result, missing

def success_status(case):
    root = contract(case)
    def values(schema, depth=0):
        if depth > 5:
            return []
        schema = resolve(schema, root)
        status = next((v for k, v in schema.get("properties", {}).items() if key(k) == "status"), None)
        if status is not None:
            return resolve(status, root).get("enum", [])
        for name, child in schema.get("properties", {}).items():
            if key(name) in {"result", "results", "mainresult", "output", "deliverable"}:
                found = values(child, depth + 1)
                if found:
                    return found
        return []
    return "complete" if "complete" in values(root) else "success"
