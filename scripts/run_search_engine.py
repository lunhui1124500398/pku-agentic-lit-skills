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

from extract_fact_pack import fingerprint, doi
from contract_tools import read_json, write_json, write_text
import argparse
import json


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
    if isinstance(groups,dict):
        groups = [[k, *(v if isinstance(v,list) else [v])] for k,v in groups.items()]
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
            sources = variant["sources"]
            if sources and (text(variant["value"]), sources) not in values:
                values.append((text(variant["value"]), sources))
    return values


def positive_literals(expression):
    """Return positive leaf literals, respecting nested NOT scope."""
    items = query_tokens(expression)
    cursor = 0
    found = []
    def parse(negative=False):
        nonlocal cursor
        while cursor < len(items):
            token = items[cursor]
            cursor += 1
            if token == ")":
                return
            if token.upper() == "NOT":
                leaf(not negative)
            elif token == "(":
                parse(negative)
            elif token.upper() not in ("AND", "OR") and not negative:
                found.append(token)
    def leaf(negative):
        nonlocal cursor
        if cursor >= len(items):
            return
        token = items[cursor]
        cursor += 1
        if token.upper() == "NOT":
            leaf(not negative)
        elif token == "(":
            parse(negative)
        elif not negative:
            found.append(token)
    parse()
    return found


def compact_snippet(value, term):
    value = re.sub(r"\s+", " ", value).strip()
    pos = normalize(value).find(normalize(term))
    start = max(0, pos - 90)
    return value[start:start+350]


def sources_for(record, field):
    for value, sources in observed_fields(record, field):
        for source in sources:
            locator = source["locator"]
            path = source.get("field_paths", {}).get(field)
            if path:
                locator += "/" + path
            yield value, source["file"], locator


def index_works(facts, work):
    records = facts["works"]
    graph, contexts = graph_links(records, facts["reference_graph"])
    digests = {d["file"]: d for d in facts["pdf_digest"]}
    corpus, anchors = {}, {}
    for record in records:
        rid = record["short_id"]
        per_field = {f: list(sources_for(record, f)) for f in FIELDS if f not in ("body_text", "reference_context")}
        pdfs = [digests[s["file"]] for s in record["sources"] if s["file"] in digests]
        per_field["body_text"] = []
        for pdf in pdfs:
            file = pdf["text_file"]
            with (Path(work) / file).open(encoding="utf-8") as stream:
                page, lines = None, []
                for line in stream:
                    match = re.fullmatch(r"\[page:(\d+)\]\s*", line)
                    if match:
                        if page:
                            per_field["body_text"].append(("".join(lines), file, "page:" + page))
                        page, lines = match.group(1), []
                    else:
                        lines.append(line)
                if page:
                    per_field["body_text"].append(("".join(lines), file, "page:" + page))
        per_field["reference_context"] = [(text(e["context"]), e["provenance"]["file"], e["provenance"]["locator"])
                                          for e in contexts.get(rid, []) if e.get("context")]
        anchors[rid] = per_field
        corpus[rid] = {f: "\n".join(dict.fromkeys(value for value, _, _ in values))
                       for f, values in per_field.items()}
        corpus[rid]["year"] = str(record.get("year") or "")
    return graph, corpus, anchors


def execute(facts, plan, work, synonyms=None):
    config_dir = Path(__file__).resolve().parent.parent / "config"
    synonyms = synonyms if synonyms is not None else read_json(config_dir / "synonym_rules.json")
    defaults = read_json(config_dir / "defaults.json")
    weights = {**WEIGHTS, **defaults.get("field_weights",{})}
    k1, b = defaults["bm25"]["k1"], defaults["bm25"]["b"]
    records = facts["works"]
    graph, corpus, anchors = index_works(facts, work)
    doc_counts = {rid: {f: Counter(tokens(value)) for f, value in fields.items()} for rid, fields in corpus.items()}
    df = Counter()
    for fields in doc_counts.values():
        df.update(set().union(*(set(x) for x in fields.values())))
    average = {f: max(1, sum(sum(x[f].values()) for x in doc_counts.values()) / max(1, len(records))) for f in FIELDS}
    rows = {r["short_id"]: {"short_id": r["short_id"], "score": 0.0,
                           "query_matches": [], "matched_evidence": [], "import_state": r["import_state"]}
            for r in records}
    traces, summaries, seen, filtered_all = [], [], set(), {}
    for index, round_plan in enumerate(plan.get("rounds", []), 1):
        rid = str(round_plan.get("id", f"R{index}"))
        before = set(seen)
        round_hits = set()
        queries = round_plan.get("queries", [])
        queries = [queries] if isinstance(queries, str) else queries
        for i, query in enumerate(queries, 1):
            query = {"query": query} if isinstance(query, str) else query
            qid = str(query.get("id", f"{rid}Q{i}"))
            expression, lexical = expanded_query(query, synonyms, round_plan.get("expand_synonyms", index > 1))
            if expression:
                literals = positive_literals(expression)
            else:
                literals = lexical
            hits, rejected = [], []
            criteria = {**plan.get("filters", {}), **round_plan.get("filters", {}), **query.get("filters", {})}
            for rec in records:
                wid = rec["short_id"]
                fields = corpus[wid]
                if not (boolean_match(expression, fields) if expression else any(literal_match(t, fields) for t in literals)):
                    continue
                reasons = filters(rec, criteria)
                if reasons:
                    rejected.append({"short_id": wid, "reasons": reasons})
                    filtered_all.setdefault(wid, set()).update(reasons)
                    continue
                matching = {}
                for literal in literals:
                    field, sep, value = literal.partition(":")
                    targets = [field] if sep and field in FIELDS else FIELDS
                    term = (value if sep and field in FIELDS else literal).strip('"')
                    for f in targets:
                        if contains(fields.get(f, ""), term) or f == "year" and literal_match(literal, fields):
                            matching.setdefault(f, set()).add(term)
                found = set().union(*matching.values()) if matching else set()
                score = 2 * len(found) / max(1, len(literals))
                for field, terms_here in matching.items():
                    counts = doc_counts[wid][field]
                    length = sum(counts.values())
                    for word in set(w for t in terms_here for w in tokens(t)):
                        n = counts[word]
                        idf = math.log(1 + (len(records) - df[word] + .5) / (df[word] + .5))
                        score += weights[field] * idf * n * (k1+1) / (n + k1 * (1-b + b * length / average[field]))
                score = round(score or .01, 6)
                row = rows[wid]
                row["score"] = max(row["score"], score)
                row["query_matches"].append({"round": rid, "query_id": qid, "matched_terms": sorted(found),
                                             "score": score, "subquestion_ids": query.get("subquestion_ids", [])})
                for field, matched in matching.items():
                    for value, file, locator in anchors[wid][field]:
                        terms_here = sorted(t for t in matched if contains(value,t) or field=="year" and literal_match("year:"+t,{"year":value}))
                        if not terms_here:
                            continue
                        evidence = {"field": field, "file": file, "locator": locator, "terms": terms_here,
                                    "snippet": compact_snippet(value, terms_here[0])}
                        if evidence not in row["matched_evidence"] and len(row["matched_evidence"]) < 20:
                            row["matched_evidence"].append(evidence)
                        # One source-bound snippet per field per query, plus representative PDF page.
                        break
                hits.append(wid)
            trace = {"round": rid, "query_id": qid, "original_query": query.get("query", query.get("expression", "")),
                     "query": expression, "terms": lexical, "hits": hits, "hit_count": len(hits),
                     "new_count": len(set(hits)-seen), "filtered": rejected, "filters":criteria,
                     "subquestion_ids":query.get("subquestion_ids",[]),
                     "nonmatch_count": len(records)-len(hits)-len(rejected)}
            traces.append(trace)
            seen.update(hits)
            round_hits.update(hits)
        if round_plan.get("follow_references"):
            seeds = set(seen)
            explicit = round_plan.get("seed_dois", []) + round_plan.get("seed_records", []) + round_plan.get("seed_works", [])
            for seed in explicit:
                seeds.update(r["short_id"] for r in records if identities(r) & endpoint_keys(seed))
            added, traversals, rejected = set(), [], []
            for edge in graph:
                left, right = set(edge["source_record_ids"]), set(edge["target_record_ids"])
                destinations = (right if left & seeds else set()) | (left if right & seeds else set())
                for wid in sorted(destinations - seeds):
                    rec = next(r for r in records if r["short_id"] == wid)
                    reasons = filters(rec, {**plan.get("filters", {}), **round_plan.get("filters", {})})
                    if reasons:
                        rejected.append({"short_id": wid, "reasons": reasons})
                        filtered_all.setdefault(wid, set()).update(reasons)
                        continue
                    if wid not in added:
                        rows[wid]["score"] = max(rows[wid]["score"], .25)
                        rows[wid]["query_matches"].append({"round": rid, "query_id": "retained-reference", "score": .25})
                    added.add(wid)
                    traversals.append({"short_id": wid, "edge": edge})
            traces.append({"round": rid, "query_id": "retained-reference", "hits": sorted(added),
                           "hit_count": len(added), "new_count": len(added-seen), "filtered": rejected,
                           "seed_count": len(seeds), "traversals": traversals})
            seen.update(added)
            round_hits.update(added)
        summaries.append({"round": rid, "hit_count": len(round_hits), "new_count": len(seen-before),
                          "cumulative_count": len(seen)})
    ranked = sorted(rows.values(), key=lambda r: (-r["score"], int(r["short_id"][1:])))
    for i, row in enumerate(ranked, 1):
        row["rank"] = i
    return {"ranked_works": ranked, "query_trace": traces, "round_summaries": summaries,
            "dedup_clusters": facts["dedup_clusters"], "incremental_state": facts["incremental_state"],
            "reference_links": graph, "filtered_works": [{"short_id": k, "reasons": sorted(v)} for k,v in sorted(filtered_all.items())]}


def search_brief(facts, evidence):
    from extract_fact_pack import bounded_markdown
    records = {w["short_id"]: w for w in facts["works"]}
    sections = ["# Offline multi-round search\n| Round | Hits | New | Cumulative |\n|---|---:|---:|---:|\n" +
                "\n".join(f"| {r['round']} | {r['hit_count']} | {r['new_count']} | {r['cumulative_count']} |" for r in evidence["round_summaries"])]
    lines = ["## Ranked candidates (review all, including zero-hit works)"]
    for row in evidence["ranked_works"]:
        w = records[row["short_id"]]
        terms = ", ".join(sorted({t for m in row["query_matches"] for t in m.get("matched_terms", [])}))
        rounds = ", ".join(sorted({m["round"] for m in row["query_matches"]}))
        best = next((e for e in row["matched_evidence"] if e["locator"].startswith("page:")), None)
        best = best or next(iter(row["matched_evidence"]), {})
        lines.append(f"- {w['short_id']} score {row['score']:.3f} | {w['title'][:100]} | {rounds or 'no hit'} | "
                     f"{terms[:100]} | conflicts: {', '.join(c['field'] for c in w['conflicts']) or 'none'} | {w['import_state']}")
        if best:
            lines.append(f"  {best['file']}#{best['locator']}: {best['snippet'][:200]}")
    sections.append("\n".join(lines))
    sections.append("Synthesize the exact contract in /app/work/build_result.py using facts.json and search_evidence.json. "
                    "Write /app/output/result.json and report.md, then run audit_output.py. Review every discrepancy and avoid global coverage claims.")
    return bounded_markdown(sections)


def search(plan, work, output):
    work, output = Path(work), Path(output)
    facts = read_json(work / "facts.json")
    evidence = execute(facts, plan, work)
    write_json(work / "search_evidence.json", evidence)
    write_json(output / "query_trace.json", {"scope": "offline supplied corpus", "query_trace": evidence["query_trace"],
                                             "round_summaries": evidence["round_summaries"]})
    write_text(work / "search_brief.md", search_brief(facts, evidence))
    print(json.dumps({"round_summaries": evidence["round_summaries"], "ranked": len(evidence["ranked_works"])}))
    return evidence


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", type=Path, default=Path("/app/work/query_plan.json"))
    parser.add_argument("--work", type=Path, default=Path("/app/work"))
    parser.add_argument("--output", type=Path, default=Path("/app/output"))
    parser.add_argument("--case", type=Path, default=Path("/input/case.json"))
    parser.add_argument("--task", type=Path, default=Path("/input/task.md"))
    parser.add_argument("--auto-plan", action="store_true")
    a = parser.parse_args()
    if a.plan.exists():
        plan = read_json(a.plan)
    elif a.auto_plan:
        plan = fallback_plan(read_json(a.case), a.task.read_text(encoding="utf-8") if a.task.exists() else "")
        write_json(a.work / "query_plan.json", plan)
    else:
        parser.error("query plan missing; author it or use --auto-plan")
    search(plan, a.work, a.output)


if __name__ == "__main__":
    main()
