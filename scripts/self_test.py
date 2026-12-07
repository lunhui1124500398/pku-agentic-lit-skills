"""Synthetic fixture and regression tests. No official evaluation data."""
from __future__ import annotations

import json
import argparse
import io
from contextlib import redirect_stdout
import subprocess
import sys
import tempfile
from pathlib import Path

sys.dont_write_bytecode = True
if str(Path(__file__).resolve().parent) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from case_io import contract, project, read_json, validate, write_json, write_text
from dedup_merge import merge
from query_engine import boolean_match, compare_import, expanded_query, execute
from source_loader import scan, pdf_text
from search_pipeline import init, run_execute, finalize
from unittest.mock import patch
from validate_result import validate_result

SCRIPTS = Path(__file__).resolve().parent


def run(script, *args, expected=0):
    process = subprocess.run([sys.executable, "-I", "-X", "utf8", str(SCRIPTS / script), *map(str, args)],
                             capture_output=True, text=True, encoding="utf-8", errors="replace")
    if process.returncode != expected:
        raise AssertionError(f"{script} exit {process.returncode}\n{process.stdout}\n{process.stderr}")
    return process.stdout


def test_formats(root):
    material = root / "格式与空格 materials"
    material.mkdir()
    write_json(material / "oa.json", {"results": [{"id": "local-7", "display_name": "Synthetic optical measurement",
                  "publication_year": 2020, "doi": "https://doi.org/10.0000/optical",
                  "authorships": [{"author": {"display_name": "Demo Scientist"}}],
                  "abstract_inverted_index": {"optical": [0], "measurement": [1]}}]})
    write_json(material / "import.json", {"existing_records": ["local-7"], "new_records": ["local-7"]})
    write_text(material / "records.jsonl", '{"title":"Synthetic numerical study","year":2021,"doi":"10.0000/numerical"}\n{bad}\n')
    write_text(material / "europe.xml", "<response><resultList><result><title>Synthetic optical measurement</title>"
               "<doi>10.0000/optical</doi><pubYear>2020</pubYear><authorList><author><fullName>Demo Scientist</fullName>"
               "</author></authorList></result></resultList></response>")
    write_text(material / "example.bib", "@article{synthetic, title={Synthetic {optical} measurement}, "
               "doi={10.0000/optical}, year={2020}, author={Demo Scientist}}")
    write_text(material / "publisher.tsv", "title\tdoi\tyear\tauthors\nSynthetic optical measurement\t10.0000/optical\t2020\tDemo Scientist\n")
    write_text(material / "table.md", "|title|doi|year|\n|---|---|---|\n|Synthetic tabular record|10.0000/table|2020|\n")
    write_text(material / "labeled.txt", "Title: Synthetic labeled record\nAuthors: Demo Scientist\nYear: 2020\n")
    write_text(material / "environment" / "resources.yaml", "resources:\n  - records.jsonl\n")
    # Tiny PDF Info-only fixture to exercise offline extraction/degradation.
    (material / "document.pdf").write_bytes(b"%PDF-1.4\n1 0 obj\n<< /Title (Synthetic PDF metadata) "
                                            b"/Author (Demo Scientist) /Subject (10.0000/pdf) >>\nendobj\n%%EOF\n")
    indexed = scan(material)
    assert any("malformed optional JSON line" in x for x in indexed["advisory_notes"])
    records, clusters = merge(indexed["records"])
    assert {"10.0000/optical", "10.0000/numerical", "10.0000/table"} <= {r["doi"] for r in records}
    optical = next(r for r in records if r["doi"] == "10.0000/optical")
    assert len(optical["sources"]) >= 6 and set(optical["import_states"]) == {"existing", "new"}
    assert compare_import(records)[0]["overlap"] == [optical["record_id"]]
    assert any(r["title"] == "Synthetic labeled record" for r in records)
    assert any(r["title"] == "Synthetic PDF metadata" for r in records) or any("PDF" in w for w in indexed["warnings"])
    expression, vocabulary = expanded_query({"query": "title:modeling"},
                                           {"equivalent_terms": [["modeling", "modelling"]]}, True)
    assert boolean_match(expression, {"title": "modelling"}) and "modelling" in vocabulary



def test_pdf(root):
    material = root / "pdf"
    material.mkdir()
    (material / "paper.pdf").write_bytes(b"%PDF-1.4")
    write_json(material / "paper.json", {"title": "Conflicting catalog title", "doi": "10.0000/pdf",
                                        "year": 2021, "authors": ["Ada Example"]})
    raw = ("Synthetic optical measurements of\nceramic interfaces\nAuthors: Ada Example\n"
           "2023 doi:10.0000/pdf\nAbstract\nFirst portion of summary.\f"
           "Second portion of summary.\nIntroduction\nRare interferometry signal.\n"
           "References and Notes\nExample, A. (2020). A numbered study. PMID: 12345\n"
           "Smith et al. (2019). Another study.\n[3] A third study. arXiv:2001.12345")
    with patch("source_loader.pdf_text", return_value=(raw, {"Author": "Ada Example"}, "synthetic")):
        indexed = scan(material)
    candidate = next(r for r in indexed["records"] if r["body_text"])
    assert candidate["title"] == "Synthetic optical measurements of ceramic interfaces", candidate
    assert "Second portion" in candidate["abstract"]
    assert any(e["target"].get("citation_text", "").startswith("Smith") for e in indexed["reference_graph"])
    assert any(e["target"].get("pmid") == "12345" for e in indexed["reference_graph"])
    assert any(e["target"].get("arxiv_id") == "2001.12345" for e in indexed["reference_graph"])
    records, clusters = merge(indexed["records"])
    assert any(c.get("kind") == "pdf_json_discrepancy" for c in records[0]["conflicts"])
    ranked, trace, graph = execute(records, indexed["reference_graph"], {"rounds": [
        {"id": "R1", "queries": [{"terms": ["interferometry"]}]}]}, {}, {})
    assert any(e.get("locator") == "page:2" and e["field"] == "body_text" for e in ranked[0]["matched_evidence"])
    assert indexed["pdf_digest"][0]["page_count"] == 2
    case = {"case_id": "pdf-synthetic", "research_question": "interferometry",
            "output_contract": {"case_id": "string", "status": "string", "candidates": "array",
                                "uncertainty": "array"}}
    write_json(material / "case.json", case)
    work, out = root / "pdf_work", root / "pdf_output"
    args = argparse.Namespace(input_root=material, task=None, plan=None)
    with patch("source_loader.pdf_text", return_value=(raw, {"Author": "Ada Example"}, "synthetic")), redirect_stdout(io.StringIO()):
        init(args, case, work, out)
        assert (work / "pdf_digest.json").exists()
        digest = read_json(work / "pdf_digest.json")[0]
        assert "[page:2]" in (work / digest["text_file"]).read_text(encoding="utf-8")
        write_json(work / "query_plan.json", {"rounds": [{"id": "R1", "queries": [{"terms": ["interferometry"]}]}]})
        run_execute(args, case, work, out)
        write_json(work / "agent_decisions.json", {"decisions": [{"short_id": "C1", "decision": "include",
                   "relevance_rationale": "Matches optical measurement", "matched_evidence": [
                       {"field": "body_text", "excerpt": "RARE  interferometry\n signal."}]}]})
        finalize(args, case, work, out)
        assert read_json(out / "result.json")["status"] == "success"
        assert read_json(out / "validation.json")["valid"]
        evidence = read_json(out / "candidates.json")[0]["matched_evidence"][0]
        assert evidence["locator"] == "page:2"
        assert any("PDF heading heuristic" in n for n in read_json(out / "result.json")["uncertainty"])
    # Verify plain Poppler is called first (no layout option).
    from subprocess import CompletedProcess
    with patch("source_loader.shutil.which", side_effect=lambda name: name if name == "pdftotext" else None), \
         patch("source_loader.subprocess.run", return_value=CompletedProcess([], 0, b"page text", b"")) as run_pdf:
        assert pdf_text(material / "paper.pdf")[2] == "pdftotext"
        assert run_pdf.call_args.args[0] == ["pdftotext", str(material / "paper.pdf"), "-"]



def main():
    with tempfile.TemporaryDirectory(prefix="lit_skill_test_") as directory:
        root = Path(directory)
        test_formats(root)
        test_pdf(root)
        input_root, work, out = root / "input", root / "work", root / "output"
        input_root.mkdir()
        article = {"title": ["Synthetic ceramic thermal modelling"], "DOI": "10.0000/example-journal",
                   "author": [{"given": "Ada", "family": "Example"}], "published": {"date-parts": [[2024]]},
                   "container-title": ["Synthetic Materials Journal"], "type": "journal-article",
                   "abstract": "Thermal modelling estimates ceramic conductivity.", "is-referenced-by-count": 3,
                   "reference": [{"DOI": "10.0000/example-review"}],
                   "citations": [{"doi": "10.0000/example-forward"}]}
        preprint = {"title": "Synthetic ceramic thermal modeling", "doi": "10.0000/example-preprint",
                    "authors": ["Ada Example"], "year": 2022, "venue": "Preprint archive", "type": "preprint"}
        # Same title punctuation plus formal/preprint year difference.
        preprint["title"] = "Synthetic ceramic thermal modelling: early version"
        review = {"title": "Synthetic review of insulation", "doi": "10.0000/example-review",
                  "authorString": "Test, Bea", "pubYear": "2022", "journalTitle": "Example Review",
                  "abstractText": "Insulation and heat flow methods.", "pmid": "123456",
                  "pubType": "review"}
        write_json(input_root / "crossref.json", {"message": {"items": [article, preprint]}})
        write_json(input_root / "europepmc.json", {"resultList": {"result": [
            {"title": "Synthetic ceramic thermal modelling", "doi": "https://doi.org/10.0000/EXAMPLE-JOURNAL",
             "authorString": "Example, Ada", "pubYear": "2023", "journalTitle": "Synthetic Materials Journal",
             "abstractText": "Ceramic thermal modeling is evaluated.", "pmid": "456789"}, review]}})
        write_json(input_root / "forward.json", {"title": "Synthetic future note", "doi": "10.0000/example-forward",
                                                    "year": 2025, "authors": ["Ada Example"]})
        write_text(input_root / "optional.jsonl", "{bad}\n")
        write_json(input_root / "import_state.json", {"existing": ["10.0000/example-journal"],
                   "staged": ["10.0000/example-preprint", "10.0000/example-review"]})
        write_json(input_root / "reference_graph.json", {"edges": [{"source": article["DOI"],
                   "target": review["doi"], "context": "Retained reference edge"}]})
        write_text(input_root / "extra.ris", "TY  - JOUR\nTI  - Synthetic archival note\nAU  - Test, Sam\nPY  - 2020\nER  -\n")
        write_text(input_root / "extra.csv", "title,doi,year,authors\nSynthetic archival note,10.0000/example-note,2020,Test Sam\n")
        properties = {
            "case_id": {"type": "string"}, "status": {"type": "string", "enum": ["partial", "complete"]},
            "candidate_set": {"type": "array", "items": {"type": "object", "properties": {
                "title": {"type": "string"}, "doi": {"type": "string"},
                "publication_year": {"type": ["integer", "null"]}, "sources": {"type": "array"}},
                "required": ["title", "doi", "publication_year", "sources"]}},
            "ranked_results": {"type": "array"}, "query_trace": {"type": "array"},
            "dedup_clusters": {"type": "array"}, "incremental_state": {"type": "object"},
            "change_records": {"type": "array"}, "uncertainty": {"type": "array", "items": {"type": "string"}},
            "sources": {"type": "array"},
            "paper_names": {"type": "array", "items": {"type": "string"}}
        }
        case = {"example_only": True, "case_id": "synthetic-validation", "research_question": "Ceramic thermal modelling",
                "output_contract": {"type": "object", "properties": properties, "required": list(properties),
                                    "additionalProperties": False}}
        case_path = input_root / "case.json"
        write_json(case_path, case)
        write_text(input_root / "task.md", "Synthetic example only. Search ceramic thermal modelling.")
        flags = ["--case", case_path, "--input-root", input_root, "--work", work, "--output", out]
        run("search_pipeline.py", "init", *flags)
        assert read_json(out / "result.json")["status"] == "partial"
        assert 0 < (work / "corpus_brief.md").stat().st_size <= 6000
        assert not validate(read_json(out / "result.json"), contract(case))
        plan = {"research_question": "Ceramic thermal modelling", "rounds": [
            {"id": "R1", "queries": [{"id": "a", "query": 'title:ceramic AND "thermal modelling"'}]},
            {"id": "R2", "queries": [{"id": "b", "terms": ["modeling"]}]},
            {"id": "R3", "queries": [{"id": "c", "terms": ["unmatched synthetic phrase"]}], "follow_references": True}]}
        write_json(work / "query_plan.json", plan)
        write_json(work / "contract_map.json", {"$.paper_names": "candidates", "$.paper_names[*]": "title"})
        run("search_pipeline.py", "execute", *flags, "--plan", work / "query_plan.json")
        assert 0 < (work / "agent_brief.md").stat().st_size <= 8000
        candidates = read_json(work / "candidates_ranked.json")
        assert candidates[0]["short_id"] == "C1"
        assert {e["direction"] for e in read_json(out / "reference_graph.json")} >= {"cites", "cited_by"}
        forward = next(r for r in candidates if r["doi"] == "10.0000/example-forward")
        assert any(m["query_id"] == "retained-reference" for m in forward["query_matches"])
        backward = next(r for r in candidates if r["doi"] == "10.0000/example-review")
        assert any(m["query_id"] == "retained-reference" for m in backward["query_matches"])

        ceramic = next(r for r in candidates if r["doi"] == article["DOI"])
        assert len(ceramic["versions"]) >= 4, ceramic["versions"]
        assert any(x["field"] == "year" for x in ceramic["conflicts"])
        assert set(ceramic["import_states"]) == {"existing", "staged"}
        assert read_json(out / "incremental_state.json")["new_count"] == 1
        assert any(t["round"] == "R1" and t["hit_count"] >= 1 for t in read_json(work / "query_log.json"))
        run("search_pipeline.py", "finalize", *flags)
        run("validate_result.py", *flags)
        decisions = []
        for record in candidates:
            decisions.append({"short_id": record["short_id"], "decision": "include" if record == ceramic else "borderline",
                              "relevance_rationale": "Synthetic title-based example", "subquestions": ["Q1"]})
        write_json(work / "agent_decisions.json", {"decisions": decisions})
        run("search_pipeline.py", "finalize", *flags)
        run("validate_result.py", *flags)
        report = read_json(out / "validation.json")
        assert report["valid"], report
        result = read_json(out / "result.json")
        assert result["status"] == "complete", result["uncertainty"]
        assert not read_json(out / "quality_audit.json")["invalid_decisions"]
        assert any("malformed optional" in x for x in result["uncertainty"])
        case["output_contract"]["properties"]["status"]["enum"] = ["partial", "success"]
        write_json(case_path, case)
        write_json(work / "agent_decisions.json", {"decisions": {"C1": {"decision": "include",
              "relevance_rationale": "Synthetic test", "matched_evidence": ["Unobserved quote"]}}})
        run("search_pipeline.py", "finalize", *flags)
        run("validate_result.py", *flags)
        result = read_json(out / "result.json")
        assert result["status"] == "success", result["uncertainty"]
        assert any("unverified evidence quote dropped" in x for x in result["uncertainty"])
        assert result["paper_names"] == [r["title"] for r in result["candidate_set"]]
        aliases = read_json(work / "contract_map.json")
        result["candidate_set"][0]["doi"] = "10.0000/not-in-source"
        negative = validate_result(case, result, read_json(work / "canonical_result.json"), scan(input_root), aliases)
        assert not negative["valid"], negative
        write_json(work / "agent_decisions.json", {"decisions": [{"short_id": "C1", "doi": "10.0000/not-in-source",
                   "decision": "include", "relevance_rationale": "Injected identity"}]})
        run("search_pipeline.py", "finalize", *flags)
        assert read_json(out / "result.json")["status"] == "partial"
        assert read_json(out / "quality_audit.json")["invalid_decisions"] == ["C1"]
        write_json(work / "agent_decisions.json", {"decisions": [{"doi": article["DOI"], "decision": "include",
                   "relevance_rationale": "Observed DOI"}]})
        run("search_pipeline.py", "finalize", *flags)
        run("validate_result.py", *flags)
        assert read_json(out / "result.json")["status"] == "success"
        write_json(work / "agent_decisions.json", {"decisions": [{"record_id": ceramic["record_id"],
                   "decision": "include", "relevance_rationale": "Observed record ID"}]})
        run("search_pipeline.py", "finalize", *flags)
        assert read_json(out / "quality_audit.json")["semantic_reviewed"] == 1
        collision_dir = root / "collision"
        collision_dir.mkdir()
        write_json(collision_dir / "journal.json", {"items": [
            {"title": "Synthetic exact same title", "doi": "10.0000/collision-a", "authors": ["Ada Example"], "year": 2024, "type": "journal-article"},
            {"title": "Synthetic exact same title", "doi": "10.0000/collision-b", "authors": ["Bea Other"], "year": 2024, "type": "journal-article"}]})
        assert len(merge(scan(collision_dir)["records"])[0]) == 2
        assert boolean_match('title:ceramic AND ("thermal modelling" OR "heat flow") NOT review',
                             {"title": "ceramic thermal modelling"})
        assert not boolean_match('ceramic AND NOT modelling', {"title": "ceramic thermal modelling"})
        for contract_value in ({"fields": [{"name": "status", "type": "string"}]},
                               {"case_id": "string", "candidates": "array"},
                               {"fields": ["case_id", "status"]}):
            assert contract({"output_contract": contract_value})["type"] == "object"
        nested = contract({"output_contract": {"properties": {"results": {"type": "array",
                           "items": {"$ref": "#/$defs/paper"}}}, "required": ["results"],
                           "$defs": {"paper": {"type": "object", "properties": {"title": {"type": "string"}},
                                               "required": ["title"], "additionalProperties": False}}}})
        shaped = project({"ranked_results": [{"title": "Example"}]}, nested, [])
        assert not validate(shaped, nested)
        empty_input = root / "empty"
        empty_input.mkdir()
        empty_case = {"case_id": "empty", "output_contract": {"case_id": "string", "status": "string",
                      "candidates": "array", "sources": "array", "uncertainty": "array"}}
        write_json(empty_input / "case.json", empty_case)
        empty_flags = ["--case", empty_input / "case.json", "--input-root", empty_input,
                       "--work", root / "empty_work", "--output", root / "empty_output"]
        run("search_pipeline.py", "init", *empty_flags)
        run("search_pipeline.py", "execute", *empty_flags)
        run("search_pipeline.py", "finalize", *empty_flags)
        run("validate_result.py", *empty_flags)
        assert read_json(root / "empty_output" / "result.json")["candidates"] == []
        print(json.dumps({"valid": True, "development_only": True, "official_evaluation_claim": False, "example_only": True, "tests": "pipeline, format adapters, PDF reading order and page evidence, Author-Year references, both citation directions, brief bounds, short ID and DOI decisions, status enums, advisory handling, nested contracts, version conflicts and collisions, import, provenance, empty input, injected DOI rejection"},
                         ensure_ascii=False))


if __name__ == "__main__":
    main()
