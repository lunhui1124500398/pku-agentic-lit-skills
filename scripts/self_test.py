"""Offline synthetic regression suite. All records and adversarial identifiers are fixtures."""
from __future__ import annotations

import hashlib
import json
import subprocess
import sys
import tempfile
from pathlib import Path
from time import perf_counter

sys.dont_write_bytecode = True
if str(Path(__file__).resolve().parent) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from contract_tools import read_json, write_json, write_text, validate_schema, contract, make_partial_skeleton, synthesize_search_draft
from extract_fact_pack import scan, extract, title_match
from run_search_engine import boolean_match, execute, endpoint_resolver

SCRIPTS = Path(__file__).resolve().parent


def run(name, *args, expected=0):
    command = [sys.executable, "-I", "-X", "utf8", str(SCRIPTS/name), *map(str,args)]
    result = subprocess.run(command, capture_output=True, text=True, encoding="utf-8", timeout=90)
    assert result.returncode == expected, (command, result.returncode, result.stdout, result.stderr)
    return result.stdout


def pdf(path, pages):
    """Write a genuine multi-page PDF with xref and standard Helvetica font."""
    objects = [b"<< /Type /Catalog /Pages 2 0 R >>", b"",
               b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    kids = []
    for lines in pages:
        p = len(objects)+1
        kids.append(f"{p} 0 R")
        objects.append(f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 3 0 R >> >> /Contents {p+1} 0 R >>".encode())
        escaped = [line.replace("\\","\\\\").replace("(","\\(").replace(")","\\)") for line in lines]
        stream = ("BT /F1 9 Tf 30 750 Td 10 TL\n" + "\n".join(f"({line}) Tj T*" for line in escaped) + "\nET").encode("ascii")
        objects.append(f"<< /Length {len(stream)} >>\nstream\n".encode()+stream+b"\nendstream")
    objects[1] = f"<< /Type /Pages /Count {len(kids)} /Kids [{' '.join(kids)}] >>".encode()
    data = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets = [0]
    for i,obj in enumerate(objects,1):
        offsets.append(len(data))
        data.extend(f"{i} 0 obj\n".encode()+obj+b"\nendobj\n")
    xref=len(data)
    data.extend(f"xref\n0 {len(offsets)}\n0000000000 65535 f \n".encode())
    for offset in offsets[1:]:
        data.extend(f"{offset:010d} 00000 n \n".encode())
    data.extend(f"trailer\n<< /Size {len(offsets)} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode())
    path.write_bytes(data)


def formats(root):
    root.mkdir()
    write_json(root/"crossref.json",{"message":{"items":[{"title":["Synthetic optics"],"DOI":"10.0000/synthetic-optics","author":[{"given":"Ada","family":"Sample"}],"issued":{"date-parts":[[2021]]}}]}})
    write_text(root/"epmc.xml","<resultList><result><title>Synthetic XML</title><pmid>999001</pmid><pubYear>2023</pubYear></result></resultList>")
    write_json(root/"openalex.json",{"results":[{"display_name":"Synthetic OpenAlex","publication_year":2024,"authorships":[{"author":{"display_name":"Ada Sample"}}],"abstract_inverted_index":{"fixture":[0],"abstract":[1]}}]})
    write_text(root/"paper.bib","@article{test, title={Synthetic BibTeX}, author={Ada Sample}, year={2022}}")
    write_text(root/"paper.ris","TY  - JOUR\nTI  - Synthetic RIS\nPY  - 2020\nER  - \n")
    write_text(root/"paper.csv","title,year\nSynthetic CSV,2021\n")
    write_text(root/"paper.tsv","title\tyear\nSynthetic TSV\t2022\n")
    write_text(root/"paper.md","| Title | Year |\n|---|---|\n| Synthetic Markdown | 2023 |\n")
    write_text(root/"paper.txt","Title: Synthetic labeled text\nYear: 2024\n")
    write_text(root/"paper.ndjson",'{"title":"Synthetic JSONL","year":2024}\n')
    pdf(root/"paper.pdf",[["Synthetic binary optics paper","Ada Sample","Year: 2024","Abstract",
                           "A synthetic demonstration of optical interferometry and calibrated imaging.",
                           "Introduction","No real scholarly claims are made."]])
    indexed=scan(root,root/"work")
    titles={r["title"] for r in indexed["records"]}
    for title in ("Synthetic optics","Synthetic XML","Synthetic OpenAlex","Synthetic BibTeX","Synthetic RIS","Synthetic CSV",
                  "Synthetic TSV","Synthetic Markdown","Synthetic labeled text","Synthetic JSONL","Synthetic binary optics paper"):
        assert title in titles,(title,titles,indexed["warnings"])
    assert indexed["pdf_digest"][0]["page_count"]==1


def stress(root):
    material,work,out=root/"input",root/"work",root/"output"
    material.mkdir(parents=True)
    case=material/"case.json"
    schema={"type":"object","additionalProperties":False,
            "required":["case_id","status","screening_matrix","query_funnel","import_reconciliation","sources","uncertainty","change_records","reference_edges"],
            "properties":{"case_id":{"type":"string"},"status":{"enum":["success","partial"]},
                          "screening_matrix":{"type":"array","items":{"$ref":"#/$defs/screen"},"minItems":1},
                          "query_funnel":{"type":"array","items":{"type":"object"}},
                          "import_reconciliation":{"type":"object"},"sources":{"type":"array"},
                          "uncertainty":{"type":"array","items":{"type":"string"}},"change_records":{"type":"array"},
                          "reference_edges":{"type":"array","items":{"type":"object"}}},
            "$defs":{"screen":{"type":"object","additionalProperties":False,"required":["short_id","title","decision","evidence"],
                         "properties":{"short_id":{"type":"string"},"title":{"type":"string"},
                                       "decision":{"enum":["include","exclude","borderline","pending"]},
                                       "evidence":{"type":"array","minItems":1,"items":{"type":"object","additionalProperties":False,"required":["file","locator"],"properties":{"file":{"type":"string"},"locator":{"type":"string"},"snippet":{"type":"string"},"field":{"type":"string"},"terms":{"type":"array"}}}}}}}}
    write_json(case,{"case_id":"synthetic-stress","topic":"optical interferometry calibration","output_contract":{"result.json":{"json_schema":schema}}})
    write_text(material/"task.md","Offline synthetic interferometry calibration and photon noise review.")
    for i in range(1,10):
        # Roughly 40KB of extractable text across 10 real pages, with a unique page-2 marker.
        pages=[["Synthetic interferometry calibration paper "+str(i),"Ada Sample","Year: 2024",
                f"DOI: 10.0000/synthetic-{i}","Abstract",
                "Synthetic optics calibration and interferometry evidence for this fixture.","Introduction"]]
        for j in range(2,11):
            pages.append([f"Page evidence marker {i} {j}: photon noise calibration"]+
                         ["Synthetic optical instrument response and interferometry calibration under fixture conditions." for _ in range(49)])
        if i==1:
            pages[-1]+=["References","[1] Sample 2024. Placeholder citation. doi:10.0000/synthetic-2"]
        pdf(material/(f"paper-{i}.pdf" if i!=1 else "unrelated economic finance markets.pdf"),pages)
    write_json(material/"unrelated economic finance markets.json",{"title":"Financial market equilibrium",
               "year":2015,"pdf_file":"unrelated economic finance markets.pdf","doi":"10.0000/synthetic-label"})
    write_json(material/"retained_reference_graph.json",{"edges":[{"source":"10.0000/synthetic-1",
               "target":"10.0000/synthetic-2","direction":"cites"}]})
    write_json(material/"baseline.json",{"records":[{"doi":"10.0000/synthetic-1"}]})
    write_json(material/"incoming.json",{"records":[{"doi":"10.0000/synthetic-1"},{"doi":"10.0000/synthetic-2"}]})
    args=["--case",case,"--input-root",material,"--task",material/"task.md","--work",work,"--output",out]
    start=perf_counter()
    run("extract_fact_pack.py",*args)
    facts=read_json(work/"facts.json")
    assert len(facts["pdf_digest"])==9
    assert facts["pdf_label_discrepancies"],facts["pdf_digest"]
    assert "Label vs PDF Discrepancies" in (work/"fact_pack.md").read_text(encoding="utf-8")
    assert all(d["page_count"]==10 for d in facts["pdf_digest"]),facts["pdf_digest"]
    assert all((work/d["text_file"]).stat().st_size>30_000 for d in facts["pdf_digest"])
    assert facts["incremental_state"]["overlap"] and facts["incremental_state"]["new"],facts["incremental_state"]
    checkpoint=read_json(out/"result.json")
    assert checkpoint["status"]=="partial" and not validate_schema(checkpoint,schema),checkpoint
    plan={"rounds":[{"id":"R1","queries":[{"query":'title:interferometry AND (title:calibration OR title:noise) NOT title:finance'}]},
                    {"id":"R2","queries":[{"query":'body_text:"photon noise"',"synonyms":[["photon noise","shot noise"]]}]},
                    {"id":"R3","queries":[{"query":"year:2020..2024 AND body_text:calibration"}],"follow_references":True}]}
    write_json(work/"query_plan.json",plan)
    run("run_search_engine.py","--plan",work/"query_plan.json","--work",work,"--output",out)
    draft=read_json(out/"result.json")
    assert draft["status"]=="success" and draft["screening_matrix"],draft
    run("audit_output.py","--case",case,"--work",work,"--output",out)
    evidence=read_json(work/"search_evidence.json")
    assert len(evidence["round_summaries"])==3
    anchors=[e for r in evidence["ranked_works"] for e in r["matched_evidence"] if e["file"].startswith("pdf_texts/")]
    assert anchors and any(e["locator"]=="page:2" for e in anchors),anchors[:4]
    # Simulate direct agent synthesis in an ordinary script without projection.
    builder=work/"build_result.py"
    write_text(builder,'''import json
from pathlib import Path
work=Path(__file__).parent
out=work.parent/"output"
facts=json.loads((work/"facts.json").read_text(encoding="utf-8"))
search=json.loads((work/"search_evidence.json").read_text(encoding="utf-8"))
rows={r["short_id"]:r for r in search["ranked_works"]}
result={"case_id":facts["case_id"],"status":"success",
"screening_matrix":[{"short_id":w["short_id"],"title":w["title"],"decision":"include" if w["doi"]!="10.0000/synthetic-label" else "exclude",
"evidence":rows[w["short_id"]]["matched_evidence"][:3] or [{k:w["sources"][0][k] for k in ("file","locator")}]} for w in facts["works"]],
"query_funnel":search["round_summaries"],"import_reconciliation":facts["incremental_state"],
"sources":[{"file":d["file"],"locator":"page:1"} for d in facts["pdf_digest"]],
"uncertainty":["PDF label discrepancy: supplied financial label conflicts with actual optics content. Offline corpus only."],
"change_records":[{"action":"reviewed explicit local snapshots"}],
"reference_edges":[{"source":"10.0000/synthetic-1","target":"10.0000/synthetic-2","relation":"cites"}]}
(out/"result.json").write_text(json.dumps(result,ensure_ascii=False),encoding="utf-8")
(out/"report.md").write_text("Synthetic offline screening. PDF label discrepancy investigated.",encoding="utf-8")
''')
    subprocess.run([sys.executable,"-I","-X","utf8",str(builder)],check=True,timeout=15)
    resultpath=out/"result.json"
    original=resultpath.read_bytes()
    audit_args=["--case",case,"--work",work,"--output",out]
    audit_start=perf_counter()
    run("audit_output.py",*audit_args)
    audit_time=perf_counter()-audit_start
    assert resultpath.read_bytes()==original
    for filename,limit in [(work/"facts.json",150_000),(work/"search_evidence.json",150_000),(resultpath,100_000)]:
        content=filename.read_bytes()
        assert len(content)<limit,(filename.name,len(content))
        assert b'"body_text":' not in content and b'[page:1]\\n' not in content
    assert (work/"fact_pack.md").stat().st_size<=8192
    assert (work/"search_brief.md").stat().st_size<=8192
    result=json.loads(original)
    # Non-citation and multi-hop summary provenance must not be treated as direct edges.
    good=json.loads(original)
    good["reference_edges"].extend([{"source":"10.0000/synthetic-2","target":"10.0000/synthetic-1","hops":2,"direction":"cites"},
                                    {"source":"snapshot","target":"screening","relation":"derived_from"}])
    good["sources"].extend([{"file":"baseline.json","locator":"/"},
                            {"file":"baseline.json","locator":"/records"},
                            {"file":"baseline.json","locator":"$.coarse_summary"}])
    write_json(resultpath,good)
    run("audit_output.py",*audit_args)
    report=read_json(work/"audit_report.json")
    assert report["valid"] and not report["errors"]
    locator_warnings=[w for w in report["warnings"] if w["warning"]=="unverified JSON locator"]
    assert len(locator_warnings)==1 and locator_warnings[0]["path"]==f"$.sources[{len(good['sources'])-1}]"
    attacks=[
        lambda r:r["change_records"].append({"doi":"10.0000/synthetic-1","title":"Oceanic sediment transport dynamics"}),
        lambda r:r["sources"].append({"file":anchors[0]["file"],"locator":anchors[0]["locator"],"snippet":"Fabricated quotation absent from source"}),
        lambda r:r["uncertainty"].append("Unseen DOI 10.0000/fabricated"),
        lambda r:r["uncertainty"].append("Fabricated PMID: 987654321"),
        lambda r:r["uncertainty"].append("Fabricated PMCID PMC987654321"),
        lambda r:r["uncertainty"].append("Fabricated arXiv: 2099.99999"),
        lambda r:r["change_records"].append({"10.0000/fabricated":"unseen identifier key"}),
        lambda r:r["change_records"].append({"short_id":next(w["short_id"] for w in facts["works"] if w["import_state"]=="unknown"),"new_to_library":True}),
        lambda r:r["sources"].append({"file":"missing.pdf","locator":"page:1"}),
        lambda r:r["sources"].append({"file":facts["pdf_digest"][0]["file"],"locator":"page:999"}),
        lambda r:r["reference_edges"].append({"source":"10.0000/synthetic-2","target":"10.0000/synthetic-1","relation":"cites"}),
        lambda r:r.pop("screening_matrix"),
        lambda r:r["uncertainty"].append("x"*510_000),
        lambda r:r["uncertainty"].append("[page:1]\nraw synthetic text"),
        lambda r:r["uncertainty"].append("Live API search was performed"),
        lambda r:r["uncertainty"].append("No prior research exists."),
        lambda r:r.update(uncertainty=["Offline coverage only."]),
    ]
    for attack in attacks:
        bad=json.loads(original)
        attack(bad)
        write_json(resultpath,bad)
        before=resultpath.read_bytes()
        run("audit_output.py",*audit_args,expected=1)
        assert resultpath.read_bytes()==before
    resultpath.write_bytes(original)
    run("run_search_engine.py","--plan",work/"query_plan.json","--work",work,"--output",out)
    assert resultpath.read_bytes()==original
    run("audit_output.py",*audit_args)
    print(json.dumps({"stress_pdf_count":9,"facts_bytes":(work/"facts.json").stat().st_size,
                      "search_bytes":(work/"search_evidence.json").stat().st_size,"result_bytes":len(original),
                      "audit_subprocess_seconds":round(audit_time,3),"elapsed_seconds":round(perf_counter()-start,3)}))


def schema_tests():
    schema={"type":"object","properties":{"x":{"allOf":[{"$ref":"#/$defs/a"},{"minimum":2}]},
             "y":{"oneOf":[{"type":"string","minLength":3},{"type":"null"}]}},
             "required":["x","y"],"additionalProperties":False,"$defs":{"a":{"type":"integer","maximum":4}}}
    assert not validate_schema({"x":3,"y":None},schema)
    assert validate_schema({"x":5,"y":"x","z":0},schema)
    assert validate_schema({"x":True,"y":None},schema)
    normalized=contract({"output_contract":{"result.json":{"schema":{"type":"object","properties":{"x":{"minLength":3},"y":{"type":"array","items":{},"uniqueItems":True}},"required":["x","y"]}}}})
    assert not validate_schema({"x":"abc","y":[1,"text",True]},normalized)
    assert validate_schema({"x":"a","y":[1,1.0]},normalized)
    assert not validate_schema({"x":"abc","y":[1,True]},normalized)
    assert not validate_schema(3,{"$ref":"#/$defs/allowed","$defs":{"allowed":True}})
    assert validate_schema(3,{"$ref":"#/$defs/forbidden","$defs":{"forbidden":False}})
    assert boolean_match('title:optics AND (title:calibration OR abstract:simulation) NOT year:2010..2019',
                         {"title":"optics calibration","abstract":"","year":"2024"})
    records=[{"record_id":"W1","pmid":"123","title":"Optical sample"},
             {"record_id":"W2","source_ids":["123"],"title":"Optical sample"}]
    resolve=endpoint_resolver(records)
    assert resolve({"pmid":"123"})==["W1"] and resolve({"id":"123"})==["W2"]
    assert resolve({"title":"Optical sample"})==[]
    a={"title":"Spectral analysis: Part I","authors":["Ada Sample"],"year":2022}
    assert not title_match(a,{**a,"title":"Spectral analysis: Part II"})
    assert not boolean_match("optics AND NOT (calibration OR simulation)",{"title":"optics calibration"})


def graph_and_versions(root):
    material=root/"input"
    material.mkdir(parents=True)
    case=material/"case.json"
    write_json(case,{"case_id":"synthetic-graph","output_contract":{"type":"object"}})
    write_json(material/"metadata.json",{"papers":[
        {"title":"Synthetic spectral reconstruction method","authors":["Ada Sample"],"year":2022,
         "doi":"10.0000/synthetic-preprint","type":"posted-content"},
        {"title":"Synthetic spectral reconstruction method: a study","authors":["Ada Sample"],"year":2023,
         "doi":"10.0000/synthetic-formal","type":"journal-article"},
        {"title":"Synthetic spectral reconstruction method: a study","authors":["Ben Example"],"year":2023,
         "doi":"10.0000/synthetic-collision","type":"journal-article"},
        {"title":"Synthetic unique graph seed","authors":["Cam Demo"],"year":2024,
         "doi":"10.0000/synthetic-seed","type":"journal-article",
         "cited_by":[{"doi":"10.0000/synthetic-formal"}]}
    ]})
    write_json(material/"local_import_state.json",{"baseline":[],"incoming":[{"doi":"10.0000/synthetic-seed"}]})
    facts=extract(case,material/"task.md",material,root/"work",root/"output")
    assert len(facts["works"])==3
    merged=next(w for w in facts["works"] if "10.0000/synthetic-formal" in w["alternate_ids"]["doi"])
    assert set(merged["alternate_ids"]["doi"])=={"10.0000/synthetic-formal","10.0000/synthetic-preprint"}
    assert {c["field"] for c in merged["conflicts"]}>={"doi","year"}
    seed=next(w for w in facts["works"] if w["doi"]=="10.0000/synthetic-seed")
    assert seed["import_state"]=="new" and merged["import_state"]=="unknown"
    plan={"rounds":[{"id":"R1","queries":["title:unique"]},
                    {"id":"R2","queries":[],"follow_references":True},
                    {"id":"R3","queries":["title:spectral"],"filters":{"year_max":2020}}]}
    evidence=execute(facts,plan,root/"work")
    assert evidence["round_summaries"][1]["new_count"]==1
    graph_trace=next(t for t in evidence["query_trace"] if t["query_id"]=="retained-reference")
    assert graph_trace["traversals"][0]["edge"]["direction"]=="cited_by"
    assert evidence["round_summaries"][2]["hit_count"]==0 and evidence["filtered_works"]


def embedded_references(root):
    root.mkdir()
    case=root/"case.json"
    write_json(case,{"case_id":"embedded","output_contract":{"type":"object"}})
    write_json(root/"baseline.json",{"records":[{"title":"Synthetic optics parent seed","author":"Ada Sample","year":2024,
        "DOI":"10.0000/parent","referenceList":{"reference":[
        {"DOI":"10.0000/child","unstructured":"Example, B. et al. Calibrated optical detector performance. Optics 12, 1-5 (2023).","journal-title":"Optics"},
        {"key":"CR1","DOI":"10.0000/bare"}]},"referenced_works":["10.0000/bare2"]}]})
    facts=extract(case,root/"task.md",root,root/"work",root/"output")
    by_doi={w["doi"]:w for w in facts["works"]}
    assert set(by_doi)=={"10.0000/parent","10.0000/child"},by_doi
    child=by_doi["10.0000/child"]
    assert child["title"]=="Calibrated optical detector performance" and child["import_state"]=="unknown",child
    assert {"10.0000/bare","10.0000/bare2"}<=set(facts["known_ids"]["doi"])
    ev=execute(facts,{"rounds":[{"queries":["title:parent"]},{"queries":[],"follow_references":True}]},root/"work")
    assert ev["round_summaries"][1]["new_count"]==1,ev["query_trace"]
    assert any(r["short_id"]==child["short_id"] and r["matched"] for r in ev["ranked_works"])
    write_json(root/"work/query_plan.json",{"rounds":[{"queries":["title:parent"]},{"queries":[],"follow_references":True}]})
    run("run_search_engine.py","--work",root/"work","--output",root/"output","--plan",root/"work/query_plan.json")
    run("audit_output.py","--case",case,"--work",root/"work","--output",root/"output")
    result=read_json(root/"output/result.json")
    result["change_records"].append({"doi":child["doi"],"title":by_doi["10.0000/parent"]["title"]})
    write_json(root/"output/result.json",result)
    run("audit_output.py","--case",case,"--work",root/"work","--output",root/"output",expected=1)


def draft_fallback(root):
    material,work,out=root/"input",root/"work",root/"output"
    material.mkdir(parents=True)
    case=material/"case.json"
    def custom_array(properties, minimum=1):
        return {"type":"array","minItems":minimum,"maxItems":minimum,"uniqueItems":True,
                "items":{"type":"object","required":list(properties),"properties":properties,"additionalProperties":False}}
    schema={"type":"object","additionalProperties":False,
            "required":["case_id","status","custom_records","custom_anchors","custom_notes"],
            "properties":{"case_id":{"type":"string"},"status":{"enum":["success","partial"]},
                "custom_records":custom_array({"short_id":{"type":"string","pattern":"^W[0-9]+$"},
                                               "title":{"type":"string","minLength":1}},2),
                "custom_anchors":custom_array({"file":{"type":"string","pattern":"^metadata[.]json$"},
                                               "locator":{"type":"string","minLength":1}}),
                "custom_notes":{"type":"array","minItems":1,"uniqueItems":True,
                                "items":{"type":"string","pattern":"^Deterministic offline lexical screening"}}}}
    write_json(case,{"case_id":"custom-arrays","topic":"optical calibration","output_contract":schema})
    write_json(material/"metadata.json",{"papers":[
        {"title":"Synthetic optical calibration fixture","doi":"10.0000/fallback-one","year":2024},
        {"title":"Synthetic optical detector fixture","doi":"10.0000/fallback-two","year":2023}]})
    run("extract_fact_pack.py","--case",case,"--input-root",material,"--work",work,"--output",out)
    run("run_search_engine.py","--case",case,"--work",work,"--output",out,"--auto-plan")
    run("audit_output.py","--case",case,"--work",work,"--output",out)
    draft=read_json(out/"result.json")
    facts=read_json(work/"facts.json")
    assert draft["status"]=="success"
    assert not validate_schema(draft,schema),draft
    assert {(r["short_id"],r["title"]) for r in draft["custom_records"]}=={(w["short_id"],w["title"]) for w in facts["works"]}
    assert draft["custom_anchors"][0]["file"]=="metadata.json"
    assert draft["custom_notes"][0].startswith("Deterministic offline")
    # A minimum beyond the supply of distinct observations remains unsatisfied.
    schema["properties"]["custom_records"]["minItems"]=3
    schema["properties"]["custom_records"]["maxItems"]=3
    impossible=synthesize_search_draft(read_json(case),schema,facts,read_json(work/"search_evidence.json"))
    assert len(impossible["custom_records"])==2 and validate_schema(impossible,schema)


def main():
    schema_tests()
    with tempfile.TemporaryDirectory() as directory:
        root=Path(directory)
        formats(root/"formats")
        embedded_references(root/"embedded")
        graph_and_versions(root/"graph")
        stress(root/"stress")
        draft_fallback(root/"fallback")
    print(json.dumps({"valid":True,"development_only":True,"official_evaluation_claim":False,
                      "tests":"schema, formats, real PDFs, adversarial labels, stress, direct synthesis, custom array fallback, locator warnings, audit rejections"}))


if __name__=="__main__":
    main()
