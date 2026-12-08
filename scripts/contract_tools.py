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
