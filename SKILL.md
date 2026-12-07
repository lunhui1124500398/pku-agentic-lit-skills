---
name: traceable-literature-search
description: >-
  Search, screen and rank scientific literature from supplied local PDFs, database
  snapshots, retained references and incremental import states. Produce evidence-backed
  results with version deduplication, query traces and case-contract validation.
  学术文献检索、多轮查询规划、关键词与同义词扩展、跨库去重与预印本版本合并、
  PDF全文检索、增量入库比较与证据溯源。
---

# Traceable literature search v2

Run from /skills/weekly-skill in Harbor. Use actual local input, the case contract
and task instructions. The workflow is offline. A filename or domain label is not
bibliographic evidence. Read the PDF content digest and inspect page text whenever
the metadata and paper disagree. Aim for 6-10 actions within 900 seconds.

## 1. Initialize and read the corpus brief

    python -I -X utf8 /skills/weekly-skill/scripts/search_pipeline.py init --task /input/task.md

Read /input/case.json and /input/task.md as needed for exact criteria.
Read /app/work/corpus_brief.md for the required fields, source inventory,
actual PDF titles, identifiers, summaries and corpus terms. For ambiguities,
read /app/work/pdf_digest.json or the relevant /app/work/pdf_texts/*.txt.

## 2. Write the query plan

Save /app/work/query_plan.json using actual case terminology and criteria.

    {
      "research_question": "Actual case question",
      "subquestions": [{"id": "Q1", "question": "Specific information need"}],
      "inclusion_criteria": ["Case criterion"],
      "exclusion_criteria": ["Case criterion"],
      "filters": {"year_min": null, "year_max": null, "exclude_types": [], "require_doi": false},
      "rounds": [
        {"id": "R1", "queries": [{"id": "Q1a", "query": "title:term AND (method OR approach)", "subquestion_ids": ["Q1"]}]},
        {"id": "R2", "queries": [{"id": "Q1b", "terms": ["term", "synonym"], "synonyms": [["term", "synonym"]], "subquestion_ids": ["Q1"]}]},
        {"id": "R3", "queries": [{"id": "Q1c", "terms": ["review", "boundary concept"]}], "follow_references": true}
      ]
    }

R1 is precise; R2 broadens spelling, abbreviations and related concepts;
R3 uses gap queries and both directions of the retained citation graph.
Boolean expressions support parentheses, quoted phrases, AND/OR/NOT, implicit
AND and fields title, abstract, body_text, authors, venue, year, doi, pmid,
pmcid, arxiv_id, keywords, reference_context. A terms list uses OR.
Year ranges use year:2020..2024. Apply filters only when the case requires them.

## 3. Execute and read the candidate brief

    python -I -X utf8 /skills/weekly-skill/scripts/search_pipeline.py execute --task /input/task.md

Read /app/work/agent_brief.md. It contains per-query counts and ranked C1, C2,
... candidate IDs, source-backed snippets, version and import states.
For uncertain candidates, open the relevant page text or
/app/work/candidates_ranked.json. One targeted re-execution is enough if a
material gap appears. Stop optional expansion by 720 seconds.

## 4. Write semantic screening decisions

Fill the generated /app/work/agent_decisions.json using the current short IDs.

    {"decisions": {"C1": {"decision": "include", "relevance_rationale": "Concrete case-specific reason based on observed content", "subquestions": ["Q1"]},
                   "C2": {"decision": "borderline", "relevance_rationale": "Specific missing or ambiguous evidence"}}}

Use include, exclude or borderline. Review the small corpus, prioritize
genuine content and case criteria, and explain conflicts or missing evidence.
Optional matched_evidence contains field and excerpt. Quotes must occur in an
observed candidate field. When omitted or unverified, the pipeline attaches
verified lexical/PDF evidence or a source-backed anchor. Never invent
metadata, evidence, citations, or coverage. Low-score filtered candidates
need no repeated exclusion decision. See [field dictionary](docs/field-dictionary.md).

## 5. Finalize and validate

    python -I -X utf8 /skills/weekly-skill/scripts/search_pipeline.py finalize
    python -I -X utf8 /skills/weekly-skill/scripts/validate_result.py

Check /app/output/result.json and validation.json against the case contract.
If specialized fields need mapping, use /app/work/contract_map.json as
described in [output contract mapping](references/output-contract-mapping.md).
Finalize and validate again if needed. Preserve partial status on structural
failures and uncertainty on coverage or heuristic extraction. Finish by 780
seconds where possible. The result never claims global novelty or live coverage.
