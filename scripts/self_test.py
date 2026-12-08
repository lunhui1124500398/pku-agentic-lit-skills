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

from contract_tools import read_json, write_json, write_text, validate_schema, contract, make_partial_skeleton
from extract_fact_pack import scan, extract
from run_search_engine import boolean_match, execute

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
                                       "evidence":{"type":"array","items":{"type":"object"}}}}}}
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
"evidence":rows[w["short_id"]]["matched_evidence"][:3]} for w in facts["works"]],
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
    attacks=[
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


def main():
    schema_tests()
    with tempfile.TemporaryDirectory() as directory:
        root=Path(directory)
        formats(root/"formats")
        graph_and_versions(root/"graph")
        stress(root/"stress")
    print(json.dumps({"valid":True,"development_only":True,"official_evaluation_claim":False,
                      "tests":"schema, formats, real PDFs, adversarial labels, stress, direct synthesis, audit rejections"}))


if __name__=="__main__":
    main()
