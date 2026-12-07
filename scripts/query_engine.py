"""Source-bound query planning, Boolean matching, ranking and import comparison."""
from __future__ import annotations

import math
import re
import unicodedata
from collections import Counter
import sys
from pathlib import Path

sys.dont_write_bytecode = True
if str(Path(__file__).resolve().parent) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from dedup_merge import fingerprint
from source_loader import doi


FIELDS = ("title", "abstract", "authors", "venue", "year", "doi", "pmid", "pmcid",
          "arxiv_id", "keywords", "reference_context", "body_text")
WEIGHTS = {"title": 3.5, "abstract": 1.5, "keywords": 2.0, "authors": 1.0, "venue": 1.0,
           "year": 1.0, "doi": 5.0, "pmid": 5.0, "pmcid": 5.0, "arxiv_id": 5.0,
           "reference_context": 0.7, "body_text": 0.8}
STOP = set("a an as at and are be by can for from has have how in into is it of on or paper papers "
           "publication research related study studies that the their to use using with which what "
           "find search literature academic articles relevant results dataset".split())


def text(value):
    if isinstance(value, list):
        return " ".join(text(x) for x in value)
    if isinstance(value, dict):
        return " ".join(text(x) for x in value.values())
    return str(value or "")


def normalize(value):
    return re.sub(r"\s+", " ", unicodedata.normalize("NFKC", text(value)).casefold()).strip()


def tokens(value):
    return re.findall(r"[a-z0-9]+(?:[-.][a-z0-9]+)*|[\u3400-\u9fff]", normalize(value))


def terms(value):
    western = [word for word in tokens(value) if word not in STOP and len(word) > 1 and not word.isdecimal()]
    chinese = [phrase[i:i+2] for phrase in re.findall(r"[\u3400-\u9fff]{2,}", normalize(value))
               for i in range(len(phrase)-1)]
    return western + chinese


def fallback_plan(case, task_text=""):
    question = next((text(case[k]) for k in ("research_question", "question", "topic", "query", "objective", "task") if case.get(k)), "")
    if not question:
        question = task_text[:5000]
    words = list(dict.fromkeys(terms(question)))[:30]
    return {"research_question": question, "subquestions": [{"id": "Q1", "question": question}],
            "inclusion_criteria": [], "exclusion_criteria": [],
            "rounds": [{"id": "R1", "queries": [{"id": "Q1", "terms": words}]},
                       {"id": "R2", "queries": [{"id": "Q2", "terms": words}]},
                       {"id": "R3", "queries": [{"id": "Q3", "terms": words}], "follow_references": True}],
            "note": "Automatic lexical fallback; review all local candidates for semantic relevance."}


def query_tokens(expression):
    return re.findall(r'(?:[\w-]+:)?"[^"]+"|\(|\)|[^\s()]+', expression)


def contains(value, term):
    value, term = normalize(value), normalize(term).strip('"')
    if not term:
        return False
    if re.fullmatch(r"[a-z0-9-]+", term):
        return bool(re.search(r"(?<![a-z0-9])" + re.escape(term) + r"(?![a-z0-9])", value))
    return term in value


def literal_match(literal, fields):
    field, delimiter, value = literal.partition(":")
    field = field.lower()
    if delimiter and field in FIELDS:
        if field == "year":
            match = re.fullmatch(r"(\d{4})\s*(?:\.\.|-|TO)\s*(\d{4})", value, re.I)
            if match:
                try:
                    return int(match.group(1)) <= int(fields[field]) <= int(match.group(2))
                except (ValueError, TypeError):
                    return False
        return contains(fields.get(field, ""), value)
    return any(contains(v, literal) for v in fields.values())


def boolean_match(expression, fields):
    """Recursive descent with NOT > AND (including implicit AND) > OR."""
    items = query_tokens(expression)
    cursor = 0

    def atom():
        nonlocal cursor
        if cursor == len(items):
            raise ValueError("missing operand")
        token = items[cursor]
        cursor += 1
        if token.upper() == "NOT":
            return not atom()
        if token == "(":
            value = disjunction()
            if cursor >= len(items) or items[cursor] != ")":
                raise ValueError("missing closing parenthesis")
            cursor += 1
            return value
        if token.upper() in {"AND", "OR", ")"}:
            raise ValueError("unexpected operator")
        return literal_match(token, fields)

    def conjunction():
        nonlocal cursor
        value = atom()
        while cursor < len(items) and items[cursor].upper() not in {"OR", ")"}:
            if items[cursor].upper() == "AND":
                cursor += 1
            rhs = atom()
            value = value and rhs
        return value

    def disjunction():
        nonlocal cursor
        value = conjunction()
        while cursor < len(items) and items[cursor].upper() == "OR":
            cursor += 1
            rhs = conjunction()
            value = value or rhs
        return value

    try:
        value = disjunction()
        return value if cursor == len(items) else False
    except ValueError:
        return False


def identities(record):
    values = [record.get("record_id"), record.get("title"), *record.get("source_ids", [])]
    values.extend(v for entries in record.get("alternate_ids", {}).values() for v in entries)
    return {fingerprint(text(v)) for v in values if v}


def endpoint_keys(value):
    if isinstance(value, dict):
        keys = set()
        for name, item in value.items():
            field = re.sub(r"[^a-z0-9]", "", name.lower())
            if field in {"doi", "id", "title", "pmid", "pmcid", "paperid", "recordid", "workid", "arxivid"} and item:
                keys.add(fingerprint(doi(item) or text(item)))
            elif field in {"externalids", "identifiers", "citingpaper", "citedpaper", "target"}:
                keys.update(endpoint_keys(item))
        return keys
    return {fingerprint(doi(value) or text(value))} if value else set()


def graph_links(records, graph):
    index = {}
    for record in records:
        for identity in identities(record):
            index.setdefault(identity, set()).add(record["record_id"])
    def resolve_endpoint(endpoint):
        matches = set()
        if isinstance(endpoint, dict):
            strong = {k: v for k, v in endpoint.items() if k.lower() != "title"}
            matches = set().union(*(index.get(k, set()) for k in endpoint_keys(strong)))
        if not matches:
            matches = set().union(*(index.get(k, set()) for k in endpoint_keys(endpoint)))
        if not matches and isinstance(endpoint, dict) and endpoint.get("citation_text"):
            citation = fingerprint(endpoint["citation_text"])
            matches = {r["record_id"] for r in records
                       if len(fingerprint(r["title"])) >= 20 and fingerprint(r["title"]) in citation}
        return sorted(matches) if len(matches) == 1 else []
    paths, contexts = [], {}
    for edge in graph:
        left = resolve_endpoint(edge.get("source"))
        right = resolve_endpoint(edge.get("target"))
        paths.append({**edge, "source_record_ids": left, "target_record_ids": right})
        for record_id in left + right:
            contexts.setdefault(record_id, []).append(edge)
    return paths, contexts


def filters(record, criteria):
    reasons = []
    year = record.get("year")
    if year is not None:
        try:
            if criteria.get("year_min") is not None and year < int(criteria["year_min"]):
                reasons.append("year below requested range")
            if criteria.get("year_max") is not None and year > int(criteria["year_max"]):
                reasons.append("year above requested range")
        except (ValueError, TypeError):
            pass
    types = criteria.get("exclude_types", [])
    if record.get("type") and any(normalize(t) == normalize(record["type"]) for t in types):
        reasons.append("requested publication type exclusion")
    if criteria.get("require_doi") and not record.get("doi"):
        reasons.append("DOI required but absent")
    return reasons


def expanded_query(query, synonym_rules, allow_expand):
    expression = query.get("query", query.get("expression", ""))
    raw_terms = query.get("terms", [])
    if isinstance(raw_terms, str):
        raw_terms = [raw_terms]
    lexical = list(dict.fromkeys(text(x) for x in raw_terms if x))
    if expression:
        lexical.extend(x.strip('"').split(":", 1)[-1].strip('"') for x in query_tokens(expression)
                       if x.upper() not in {"AND", "OR", "NOT", "(", ")"})
    groups = query.get("synonyms", [])
    for group in groups:
        lexical.extend(text(x) for x in (group if isinstance(group, list) else [group]))
    base = list(dict.fromkeys(lexical))
    if allow_expand:
        groups = groups + synonym_rules.get("equivalent_terms", [])
        for group in groups:
            if not isinstance(group, list):
                continue
            if any(normalize(term) == normalize(x) for term in base for x in group):
                lexical.extend(group)
        if expression:
            expanded = []
            for literal in query_tokens(expression):
                field, delimiter, value = literal.partition(":")
                prefix = field + ":" if delimiter and field in FIELDS else ""
                value = (value if prefix else literal).strip('"')
                alternatives = next((g for g in groups if isinstance(g, list) and
                                     any(normalize(value) == normalize(x) for x in g)), [])
                if alternatives and literal.upper() not in {"AND", "OR", "NOT", "(", ")"}:
                    expanded.append("(" + " OR ".join(prefix + '"' + text(x) + '"' for x in alternatives) + ")")
                else:
                    expanded.append(literal)
            expression = " ".join(expanded)
    return expression, list(dict.fromkeys(x for x in lexical if x))


def observed_fields(record, field):
    values = []
    if record.get(field) and field in record["field_sources"]:
        values.append((text(record[field]), record["field_sources"][field]))
    for conflict in record.get("conflicts", []):
        if conflict["field"] != field:
            continue
        for variant in conflict["values"]:
            sources = [s for s in variant["sources"] if s in record["sources"]]
            if sources and (text(variant["value"]), sources) not in values:
                values.append((text(variant["value"]), sources))
    return values


def excerpt_for(value, term, field):
    locator = ""
    if field == "body_text":
        for page in re.finditer(r"\[page:(\d+)\].*?(?=\[page:\d+\]|$)", value, re.S):
            if contains(page.group(), term):
                locator = "page:" + page.group(1)
                value = page.group()
                break
    if len(value) > 500:
        match = re.search(re.escape(term), value, re.I)
        pos = match.start() if match else 0
        begin = max(0, pos - 100)
        value = value[begin:begin + 500]
    return value, locator


def execute(records, graph, plan, config, synonyms):
    graph, contexts = graph_links(records, graph)
    corpus = {}
    for record in records:
        fields = {f: text(record.get(f)) for f in FIELDS}
        for field in ("title", "abstract", "body_text", "doi", "pmid", "pmcid", "arxiv_id"):
            variants = observed_fields(record, field)
            if variants:
                fields[field] = "\n".join(dict.fromkeys(value for value, _ in variants))
        edges = contexts.get(record["record_id"], [])
        record["reference_context"] = text([edge.get("context") for edge in edges])
        record["reference_context_sources"] = [{"excerpt": text(edge.get("context")), "sources": [edge["provenance"]]}
                                               for edge in edges if edge.get("context")]
        fields["reference_context"] = record["reference_context"]
        corpus[record["record_id"]] = fields
        record["score"] = 0.0
        record["query_matches"] = []
        record["matched_evidence"] = []
        record["filter_reasons"] = filters(record, plan.get("filters", {}))
    docs = {rid: Counter(tokens(re.sub(r"\[page:\d+\]", "", " ".join(fields.values())))) for rid, fields in corpus.items()}
    df = Counter(word for counts in docs.values() for word in counts)
    avg = sum(sum(c.values()) for c in docs.values()) / max(1, len(docs)) or 1
    weights = {**WEIGHTS, **config.get("field_weights", {})}
    traces, seen = [], set()
    rounds = plan.get("rounds", [])
    for index, round_plan in enumerate(rounds, 1):
        round_id = str(round_plan.get("id", f"R{index}"))
        queries = round_plan.get("queries", [])
        if isinstance(queries, str):
            queries = [queries]
        before = set(seen)
        round_hits = set()
        for qindex, query in enumerate(queries, 1):
            if isinstance(query, str):
                query = {"query": query}
            query_id = str(query.get("id", f"{round_id}Q{qindex}"))
            original_expression = query.get("query", query.get("expression", ""))
            expression, lexical = expanded_query(query, synonyms, index > 1)
            if not lexical and not expression:
                continue
            hits, filtered = [], []
            for record in records:
                rid = record["record_id"]
                fields = corpus[rid]
                matching = {field: [term for term in lexical if contains(value, term)]
                            for field, value in fields.items()}
                found = {term for values in matching.values() for term in values}
                matched = boolean_match(expression, fields) if expression else bool(found)
                if not matched:
                    continue
                if record["filter_reasons"]:
                    filtered.append({"record_id": rid, "reasons": record["filter_reasons"]})
                    continue
                coverage = len(found) / max(1, len(lexical))
                counts = docs[rid]
                length = sum(counts.values())
                bm25 = 0.0
                for term in sorted(set(word for phrase in found for word in tokens(phrase))):
                    count = counts[term]
                    idf = math.log(1 + (len(docs) - df[term] + 0.5) / (df[term] + 0.5))
                    bm25 += idf * count * 2.2 / (count + 1.2 * (0.25 + .75 * length / avg))
                field_score = sum(weights[field] * len(values) for field, values in matching.items()) / max(1, len(lexical))
                score = round(bm25 + 2 * coverage + field_score, 6)
                record["score"] = max(record["score"], score)
                match = {"round": round_id, "query_id": query_id, "matched_terms": sorted(found), "score": score,
                         "subquestion_ids": query.get("subquestion_ids", [])}
                record["query_matches"].append(match)
                for field, matches in matching.items():
                    if matches and field == "reference_context":
                        for entry in record["reference_context_sources"]:
                            if any(contains(entry["excerpt"], term) for term in matches):
                                evidence = {"field": field, **entry, "terms": matches}
                                if evidence not in record["matched_evidence"]:
                                    record["matched_evidence"].append(evidence)
                    elif matches:
                        for value, sources in observed_fields(record, field):
                            local_matches = [term for term in matches if contains(value, term)]
                            if not local_matches:
                                continue
                            excerpt, locator = excerpt_for(value, local_matches[0], field)
                            evidence = {"field": field, "excerpt": excerpt, "terms": local_matches,
                                        "sources": sources}
                            if locator:
                                evidence["locator"] = locator
                            if evidence not in record["matched_evidence"]:
                                record["matched_evidence"].append(evidence)
                hits.append(rid)
            seen.update(hits)
            round_hits.update(hits)
            traces.append({"round": round_id, "query_id": query_id, "query": expression,
                           "original_query": original_expression, "terms": lexical,
                           "subquestion_ids": query.get("subquestion_ids", []),
                           "hit_count": len(hits), "new_count": len(set(hits) - before), "hits": hits,
                           "filtered": filtered, "nonmatch_count": len(records) - len(hits) - len(filtered)})
            before.update(hits)
        if round_plan.get("follow_references") or index == 3:
            seeds = set(seen)
            explicit_seeds = list(round_plan.get("seed_dois", [])) + list(round_plan.get("seed_records", []))
            for seed in explicit_seeds:
                seeds.update(r["record_id"] for r in records if endpoint_keys(seed) & identities(r))
            additions = []
            for edge in graph:
                left, right = set(edge["source_record_ids"]), set(edge["target_record_ids"])
                if left & seeds or right & seeds:
                    for rid in sorted((left | right) - seen):
                        record = next(r for r in records if r["record_id"] == rid)
                        if record["filter_reasons"]:
                            continue
                        record["query_matches"].append({"round": round_id, "query_id": "retained-reference",
                                                        "score": 0.25, "edge": edge["provenance"]})
                        record["score"] = max(record["score"], 0.25)
                        seen.add(rid)
                        additions.append(rid)
            traces.append({"round": round_id, "query_id": "retained-reference", "hit_count": len(additions),
                           "new_count": len(additions), "hits": additions,
                           "seed_count": len(seeds), "filtered": []})
    for record in records:
        for source in record["sources"]:
            source["query_rounds"] = sorted({m["round"] for m in record["query_matches"]})
            source["query_rounds_scope"] = "candidate cluster"
        if record["filter_reasons"]:
            record["decision"] = "exclude"
            record["relevance_rationale"] = "; ".join(record["filter_reasons"])
        elif record["query_matches"]:
            record["decision"] = "borderline"
            record["relevance_rationale"] = "Local lexical or retained-reference match; semantic review pending."
        else:
            record["decision"] = "borderline"
            record["relevance_rationale"] = "No executed query match; retained for missed-term and boundary audit."
        record["subquestions"] = sorted({sq for match in record["query_matches"]
                                         for sq in match.get("subquestion_ids", [])})
    records.sort(key=lambda r: (bool(r["filter_reasons"]), -r["score"], r["record_id"]))
    for rank, record in enumerate(records, 1):
        record["rank"] = rank
    return records, traces, graph


def compare_import(records):
    baseline, incoming, overlap, new, unknown, staged = [], [], [], [], [], []
    changes = []
    for record in records:
        rid = record["record_id"]
        states = set(record.get("import_states", []))
        prior = "existing" in states
        candidate = bool(states & {"new", "staged"})
        if prior:
            baseline.append(rid)
        if "staged" in states:
            staged.append(rid)
        if candidate:
            incoming.append(rid)
            if prior:
                overlap.append(rid)
                kind = "overlap_existing"
            else:
                new.append(rid)
                kind = "new_to_local_baseline"
            changes.append({"record_id": rid, "action": kind, "states": sorted(states),
                            "sources": [s for s in record["sources"] if s.get("state")]})
        if not states:
            unknown.append(rid)
    return {"scope": "organizer-local import snapshot", "baseline": baseline, "incoming": incoming,
            "staged": staged, "overlap": overlap, "new": new, "unknown": unknown,
            "baseline_count": len(baseline), "incoming_count": len(incoming), "new_count": len(new)}, changes
