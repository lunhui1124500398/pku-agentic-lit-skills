---
name: traceable-literature-search
description: >-
  Execute source-bound academic literature searches with multi-round query planning,
  bilingual terminology expansion, local scientific database/API snapshots, candidate
  ranking, reference traversal, version-aware deduplication, evidence-backed screening,
  incremental import comparison and output-contract validation. Use for requests to
  find, screen, rank, verify or update a scientific bibliography from supplied research
  questions, local documents, Crossref, Europe PMC, OpenAlex, publisher responses or
  retained reference graphs. 学术文献检索、科研问题拆解、关键词和同义词扩展、多轮召回、
  文献排序筛选、跨库合并去重、预印本与期刊版本识别、引用回溯、增量入库比较、
  元数据核验、证据溯源与遗漏说明。
---

# Traceable literature search

## Runtime and outcome

Use the actual case data under /input. Read /input/case.json, /input/task.md and the available environment/resources.yaml for the case-specific constraints. The supplied local snapshots, documents, retained reference graph and import states define the eligible evidence scope. A database name, requested keyword, filename or reference mention alone does not establish publication identity or availability. Never infer global coverage, novelty, current citation counts or full-text status from a local snapshot.

Use Python 3.10+ with the standard library. If PDF extraction tools are missing, retain available metadata and mark the gap. Do not install packages or use remote search unless explicitly authorized for the case.

Working directory:

    cd /skills/weekly-skill

Follow the steps in order. Aim for 8–12 substantive tool actions. Save partial results immediately, stop optional expansion by elapsed 720 seconds, and finish merge/validation before 780 seconds of the 900-second budget. If time is short, finalize using the provisional ranking.

## Step 0 — Initialize and inspect (actions 1–2)

    python scripts/search_pipeline.py init --case /input/case.json --task /input/task.md --input-root /input --work /app/work --output /app/output

This immediately writes a partial result, then inventories and indexes local inputs. Read /app/work/inventory.json with the actual case/task constraints. Inspect source files for ambiguous records, source response status, explicit reference edges and import labels. If a case uses a specialized schema, read [output-contract mapping](references/output-contract-mapping.md).

## Step 1 — Plan precise, broad and reference searches (actions 3–4)

Write /app/work/query_plan.json. Use the real question, source inventory and [synonym rules](config/synonym_rules.json). Split the research question into explicit subquestions and state inclusion/exclusion criteria, source scope, year/type constraints and key metadata requirements. Distinguish genuine synonyms, abbreviations, translated variants and related methods.

The following is a structural template. Replace placeholders with case-specific terms.

    {
      "research_question": "Actual case question",
      "subquestions": [{"id": "Q1", "question": "Specific information need"}],
      "inclusion_criteria": ["Actual inclusion criteria"],
      "exclusion_criteria": ["Actual exclusion criteria"],
      "concepts": [{"concept": "core concept", "terms": ["term", "synonym"]}],
      "filters": {"year_min": null, "year_max": null, "exclude_types": [], "require_doi": false},
      "rounds": [
        {"id": "R1", "purpose": "Precise core search", "queries": [
          {"id": "R1Q1", "query": "title:term AND (method OR approach)", "subquestion_ids": ["Q1"]}
        ]},
        {"id": "R2", "purpose": "Synonyms and methods", "queries": [
          {"id": "R2Q1", "terms": ["term", "synonym", "alternative method"], "subquestion_ids": ["Q1"]}
        ]},
        {"id": "R3", "purpose": "Review/seed and gap search", "queries": [
          {"id": "R3Q1", "terms": ["review", "boundary concept"], "subquestion_ids": ["Q1"]}
        ], "follow_references": true}
      ]
    }

Boolean grammar: parentheses; NOT, AND, OR; implicit AND; quoted phrases; field prefixes including title, abstract, authors, venue, year, doi, pmid, pmcid, arxiv_id, keywords and reference_context. The expression year:2020..2024 is a range. A terms list matches any term and ranks by coverage. Use a narrow Boolean query first and a broader terms list second. Build third-round queries around review papers, seed references, competing terms and underrepresented subquestions. Mandatory filters should be case-derived. Missing dates are kept for review.

Default to local execution. If the case explicitly grants access to exact URLs through allowed_endpoints or authorized_endpoints, the plan may set endpoints to a subset of those URLs. Never add arbitrary endpoints, credentials or live coverage claims.

## Step 2 — Execute searches and merge evidence (action 5)

    python scripts/search_pipeline.py execute --case /input/case.json --input-root /input --plan /app/work/query_plan.json --work /app/work --output /app/output

This parses snapshots, documents, bibliographies and import manifests, normalizes identities, merges compatible versions, scores queries with BM25 plus coverage and field weights, follows retained reference edges, and writes all candidates (including unmatched and filtered candidates). The query log records exact hits, newly found clusters, nonmatches and filter reasons. Use [deduplication and provenance](references/dedup-and-provenance.md) for uncertain identities.

## Step 3 — Semantic screening, omissions and quality audit (actions 6–8)

Read /app/work/candidates_ranked.json, query_log.json and, if needed, source_index.json and original source locations. Review all clusters when the case is small. Check title/abstract relevance against each subquestion, distinguish method overlap from topic overlap, verify identifiers and source versions, and examine low-scoring, filtered and reference-linked records. Audit search gaps by subquestion and actual retained sources. If a meaningful omitted term appears, add a targeted query round and re-execute once; avoid repetitive calls.

Write /app/work/agent_decisions.json with one record per candidate, using exact candidate IDs and evidence excerpts actually present in its normalized source fields:

    {
      "decisions": [
        {
          "record_id": "actual record_id from candidates_ranked.json",
          "decision": "include",
          "subquestions": ["Q1"],
          "relevance_rationale": "Explain precisely how the observed title or abstract meets the case criterion, and what remains uncertain.",
          "matched_evidence": [{"field": "abstract", "excerpt": "Exact observed substring"}]
        }
      ]
    }

Use include or exclude with a concrete case-based reason and observed text or mechanical filter. Use borderline for ambiguous passages, missing abstracts/metadata, unresolved versions, or absent evidence. No inferred conclusions from title alone. Evidence is verified against the source-backed field. Unsupported decisions are ignored. If the case's output contract asks for specialized evidence (e.g. quality criteria, per-round improvement, source comparisons, exact incremental action), inspect the actual sources and add the relevant case-specific information without fabricating metadata.

## Step 4 — Finalize, validate and repair (actions 9–12)

    python scripts/search_pipeline.py finalize --case /input/case.json --input-root /input --work /app/work --output /app/output
    python scripts/validate_result.py --case /input/case.json --input-root /input --work /app/work --output /app/output

Inspect /app/output/result.json, contract_check.json, validation.json and search_report.md. Compare against every contract field, including nested arrays/objects. The script maps common aliases and types; case-specific fields may need explicit mapping. Write /app/work/contract_map.json using [output-contract mapping](references/output-contract-mapping.md) to select observed canonical fields, then finalize and validate again. If a contract cannot represent a missing fact (e.g. mandatory non-null missing citation count), retain partial status and describe the exact issue. Never invent a value to pass validation.

Deliver the original contract result with case identifier, candidate set, ranks, screening, provenance, query trace, deduplication conflicts, incremental change records, uncertainties and a readable report. Narrow contracts may leave additional evidence in the separate JSON artifacts. Preserve unknown import status and actual baseline overlap. New means new relative to the supplied local baseline. Report unavailable or skipped endpoints honestly. Do not claim benchmark improvements or official scores.
