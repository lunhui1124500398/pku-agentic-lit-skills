"""Reproducible offline development ablation on bundled public snapshots."""
from __future__ import annotations

import json
import math
import sys
from itertools import combinations
from pathlib import Path

sys.dont_write_bytecode = True
if str(Path(__file__).resolve().parent) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from contract_tools import read_json, write_json
from run_search_engine import execute, normalize
from extract_fact_pack import extract, scan
from tempfile import TemporaryDirectory
from time import perf_counter
from shutil import copyfile

ROOT = Path(__file__).resolve().parent.parent
# Explicit work-level grading for computational protein structure prediction.
# 3: direct prediction method; 2: prediction workflow/resource; 1: supporting
# benchmarking/contact-prediction paper. Other records are unjudged/grade zero.
GRADES = {
    "10.1038/s41586-021-03819-2": 3,
    "10.1038/s41586-019-1923-7": 3,
    "10.1073/pnas.1914677117": 3,
    "10.1126/science.abj8754": 3,
    "10.1126/science.ade2574": 3,
    "10.1038/s41592-022-01488-1": 2,
    "10.1093/nar/gkab1061": 2,
    "10.1002/prot.25787": 1,
    "10.1002/prot.25779": 1,
    "10.1073/pnas.1821309116": 3,
    "10.1093/nar/28.1.235": 1,
}
VERSION_PAIRS = (
    ("10.1126/science.abj8754", "10.1101/2021.06.14.448402"),
    ("10.1126/science.ade2574", "10.1101/2022.07.20.500902"),
    ("10.1038/s41592-022-01488-1", "10.1101/2021.08.15.456425"),
)
# Auditable conflicts: the version pairs have distinct DOI values and two have
# distinct publication years. Crossref and Europe PMC disagree on database year.
CONFLICT_LABELS = (
    (VERSION_PAIRS[0], "doi"), (VERSION_PAIRS[1], "doi"),
    (VERSION_PAIRS[2], "doi"), (VERSION_PAIRS[1], "year"),
    (VERSION_PAIRS[2], "year"), (("10.1093/nar/gkab1061",), "year"),
)
DOI_TO_WORK = {preprint: formal for formal, preprint in VERSION_PAIRS}
LITERAL = "protein structure prediction"


def baseline(records):
    """Group exact DOI or exact observed title; literal substring count ranking."""
    groups = []
    for record in records:
        matches = [g for g in groups if any(
            (record["doi"] and r["doi"] == record["doi"]) or
            (record["title"] and normalize(r["title"]) == normalize(record["title"])) for r in g)]
        group = [record]
        for match in matches:
            group.extend(match)
            groups.remove(match)
        groups.append(group)
    rows = []
    for group in groups:
        ids = {r["doi"] for r in group if r["doi"]}
        score = max(sum(normalize(r[f]).count(LITERAL) for f in ("title", "abstract")) for r in group)
        conflicts = {f for f in ("doi", "year") if len({r[f] for r in group if r[f]}) > 1}
        rows.append((ids, score, conflicts))
    return sorted(rows, key=lambda x: (-x[1], sorted(x[0])))


def work_ids(ids):
    return {DOI_TO_WORK.get(identifier, identifier) for identifier in ids}


def metrics(rows):
    ranked = [ids for ids, score, _ in rows if score > 0]
    observed = set()
    gains = []
    for ids in ranked[:10]:
        works = work_ids(ids) - observed
        gains.append(max((GRADES.get(work, 0) for work in works), default=0))
        observed.update(works)
    ideal = sorted(GRADES.values(), reverse=True)[:10]
    dcg = lambda grades: sum((2 ** g - 1) / math.log2(i + 2) for i, g in enumerate(grades))
    predicted = {tuple(sorted(pair)) for ids, _, _ in rows for pair in combinations(ids, 2)}
    actual = {tuple(sorted(pair)) for pair in VERSION_PAIRS}
    tp = len(predicted & actual)
    conflict_hits = sum(any(set(ids) <= cluster and field in conflicts for cluster, _, conflicts in rows)
                        for ids, field in CONFLICT_LABELS)
    return {
        "Precision@5": round(sum(g > 0 for g in gains[:5]) / 5, 6),
        "Recall@10": round(len(observed & GRADES.keys()) / len(GRADES), 6),
        "nDCG@10": round(dcg(gains) / dcg(ideal), 6),
        "Version-Dedup F1": round(2 * tp / (len(predicted) + len(actual)), 6),
        "Conflict Detection Rate": round(conflict_hits / len(CONFLICT_LABELS), 6),
        "version_pair_counts": {"true_positive": tp, "predicted": len(predicted), "labeled": len(actual)},
        "conflict_counts": {"detected": conflict_hits, "labeled": len(CONFLICT_LABELS)},
    }


def main():
    corpus = ROOT / "benchmark" / "public_dev_corpus"
    start = perf_counter()
    indexed = scan(corpus)
    naive = baseline(indexed["records"])
    v1 = metrics(naive)
    relevant = set().union(*(work_ids(ids) for ids, score, _ in naive if score > 0)) & GRADES.keys()
    v1["Query-Round Incremental Recall"] = [{"round":"R1","new_relevant":len(relevant),
                                            "incremental_recall":round(len(relevant)/len(GRADES),6)}]
    v1["runtime_seconds"] = round(perf_counter()-start,6)
    v1["output_json_bytes"] = len(json.dumps([{"ids":sorted(ids),"score":score,"conflicts":sorted(conflicts)}
                                              for ids,score,conflicts in naive],ensure_ascii=False).encode("utf-8"))
    assert len(indexed["records"]) >= 26, len(indexed["records"])
    plan = {"rounds":[
        {"id":"R1","queries":[{"query":'"protein structure prediction"'}]},
        {"id":"R2","queries":[{"query":'"protein structure prediction" OR "protein folding" OR "interresidue orientations"',
                              "synonyms":[["protein structure prediction","structure prediction","tertiary structure prediction"]]}]},
        {"id":"R3","queries":[{"query":"CASP13 OR \"protein data bank\""}],"follow_references":True}
    ]}
    with TemporaryDirectory() as directory:
        root=Path(directory)
        material=root/"input"
        material.mkdir()
        for file in corpus.glob("*.json"):
            copyfile(file,material/file.name)
        case=material/"case.json"
        write_json(case,{"case_id":"public-dev","output_contract":{"type":"object"},"development_only":True})
        start=perf_counter()
        facts=extract(case,material/"task.md",material,root/"work",root/"output")
        evidence=execute(facts,plan,root/"work")
        write_json(root/"work"/"search_evidence.json",evidence)
        elapsed=perf_counter()-start
        records={w["short_id"]:w for w in facts["works"]}
        rows=[(set(records[r["short_id"]]["alternate_ids"]["doi"]),r["score"],
               {c["field"] for c in records[r["short_id"]]["conflicts"]}) for r in evidence["ranked_works"]]
        v4=metrics(rows)
        by_id={wid:work_ids(w["alternate_ids"]["doi"]) for wid,w in records.items()}
        seen=set()
        increments=[]
        for summary in evidence["round_summaries"]:
            rid=summary["round"]
            hits=set().union(*(by_id[wid] for t in evidence["query_trace"] if t["round"]==rid for wid in t["hits"]))
            new=(hits & GRADES.keys())-seen
            seen.update(new)
            increments.append({"round":rid,"new_relevant":len(new),"incremental_recall":round(len(new)/len(GRADES),6)})
        v4["Query-Round Incremental Recall"]=increments
        v4["runtime_seconds"]=round(elapsed,6)
        v4["output_json_bytes"]=(root/"work"/"search_evidence.json").stat().st_size
        v4["facts_json_bytes"]=(root/"work"/"facts.json").stat().st_size
    result={"development_only":True,"official_evaluation_claim":False,
            "dataset":"Bundled public Crossref and Europe PMC snapshots",
            "raw_records":len(indexed["records"]),"relevance_labeled_works":len(GRADES),
            "version_labeled_pairs":len(VERSION_PAIRS),"baseline":v1,"skill_v4":v4}
    assert v4["Precision@5"] == 1.0 and v4["Recall@10"] >= .909091, v4
    assert v4["Version-Dedup F1"] == 1.0 and v4["Conflict Detection Rate"] == 1.0, v4
    assert increments[2]["new_relevant"] >= 2 or len(seen)>=10 and any(t.get("traversals") for t in evidence["query_trace"] if t["round"]=="R3"), increments
    write_json(ROOT/"benchmark"/"dev_benchmark_metrics.json",result)
    print(json.dumps(result,ensure_ascii=False,indent=2))


if __name__ == "__main__":
    main()
