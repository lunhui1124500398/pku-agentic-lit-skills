"""Read local scientific metadata with original source locations."""
from __future__ import annotations

import csv
import hashlib
import html
import json
import os
import re
import shutil
import subprocess
import sys
import urllib.parse
import xml.etree.ElementTree as ET
from pathlib import Path

sys.dont_write_bytecode = True
if str(Path(__file__).resolve().parent) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from contract_tools import key, read_json, write_json, write_text, contract, make_partial_skeleton, describe_contract, validate_schema
import argparse
import tempfile
import time
import unicodedata
from collections import Counter, defaultdict

DOI_PATTERN = re.compile(r"10\.\d{4,9}/[^\s<>\"{}]+", re.I)
STATES = {"existing": "baseline", "baseline": "baseline", "imported": "baseline",
          "previous": "baseline", "current": "baseline", "alreadyimported": "baseline",
          "previouslyimported": "baseline", "staged": "staged", "new": "new",
          "delta": "new", "incoming": "incoming", "added": "new", "overlap": "overlap",
          "newtolibrary":"new","newtolocalbaseline":"new","alreadyinlibrary":"baseline","overlapexisting":"overlap"}
SUPPORTED = {".json", ".jsonl", ".ndjson", ".csv", ".tsv", ".xml", ".bib", ".bibtex",
             ".ris", ".md", ".txt", ".pdf", ".yaml", ".yml"}


def state_for(value):
    value = key(value)
    if value in STATES:
        return STATES[value]
    for label, state in STATES.items():
        if value in {label + suffix for suffix in ("records", "papers", "ids", "dois", "items",
                                                   "works", "documents", "entries", "set", "literature",
                                                   "library", "database", "collection")}:
            return state
    return ""


def doi(value):
    match = DOI_PATTERN.search(urllib.parse.unquote(str(value or "")))
    if not match:
        return ""
    value = match.group(0).rstrip(".,;:")
    while value.endswith(")") and value.count(")") > value.count("("):
        value = value[:-1]
    while value.endswith("]") and value.count("]") > value.count("["):
        value = value[:-1]
    return value.lower()


def clean(value):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", str(value or "")))).strip()


def scalar(value):
    if isinstance(value, list):
        return scalar(value[0]) if value else ""
    if isinstance(value, dict):
        return scalar(value.get("name", value.get("display_name", value.get("value", ""))))
    return clean(value)


def year_of(value):
    if isinstance(value, dict):
        value = value.get("date-parts", value.get("year", value.get("date", "")))
    match = re.search(r"\b(?:18|19|20)\d{2}\b", str(value))
    return int(match.group()) if match else None


def authors_of(value):
    if isinstance(value, str):
        parts = re.split(r"\s*;\s*|\s+and\s+", value)
        if len(parts) == 1 and "," in value:
            candidates = [x.strip() for x in value.split(",")]
            if all(re.search(r"\s+[A-Z]{1,4}$", x) for x in candidates):
                parts = candidates
        return [clean(x) for x in parts if clean(x)]
    if isinstance(value, dict):
        value = value.get("author", [value])
        if isinstance(value, dict):
            value = [value]
    if not isinstance(value, (list, tuple)):
        return []
    answer = []
    for item in value or []:
        if isinstance(item, dict):
            item = item.get("author", item)
            item = item.get("display_name") or item.get("name") or item.get("fullName") or " ".join(
                clean(item.get(k, "")) for k in ("given", "firstName", "family", "lastName") if item.get(k))
        if clean(item):
            answer.append(clean(item))
    return answer


def strings(value):
    if isinstance(value, dict):
        value = list(value.values())
    if isinstance(value, str):
        value = [value]
    if not isinstance(value, (list, tuple)):
        return []
    return [scalar(x) for x in value or [] if scalar(x)]


OUTGOING = {"reference", "references", "referencedworks", "citedpapers", "referencelist"}
INCOMING = {"citation", "citations", "citedby", "citingworks", "citingpapers", "citationlist"}
WRAPPERS = {"paper", "work", "citingpaper", "citedpaper"}


def direction(value):
    k = key(value)
    return "cited_by" if k in INCOMING | {"incoming", "citedby"} else "cites" if k in OUTGOING | {"cites", "outgoing"} else "undirected"


def reference_entries(value, path):
    if isinstance(value, list):
        for i, item in enumerate(value):
            yield from reference_entries(item, f"{path}[{i}]")
    elif isinstance(value, dict):
        wrapper = next((k for k in value if key(k) in OUTGOING | INCOMING | WRAPPERS), None)
        if wrapper and not any(key(k) in {"doi","title","articletitle","pmid","paperid"} for k in value):
            yield from reference_entries(value[wrapper], path + "." + wrapper)
        else:
            yield value, path
    elif value:
        yield value, path


def parse_reference(value, venue):
    # Recognize standard author/title/journal boundaries, not arbitrary prose.
    title = clean(value)
    if venue:
        title = re.split(r"\s+" + re.escape(venue) + r"(?:\s|$)", title, maxsplit=1, flags=re.I)[0]
    else:
        title = re.split(r"\.\s+(?:Preprint at|arXiv|bioRxiv|https?://|[A-Z][\w .&-]+\s+\d+[, :])", title, maxsplit=1)[0]
    prefix = re.match(r"^(.+?\bet al\.(?:\s*\(\d{4}\)\.?)?|[^.]{2,80}\(\d{4}\)\.?|.*\b[A-Z]\.)(?:\s*,?\s+)(?=[A-Z0-9])", title)
    initials = list(re.finditer(r"\b[A-Z]\.\s+(?=[A-Z][a-z]+(?:\s|[-:]))", title))
    if initials and not (prefix and "et al." in prefix.group(1)):
        prefix = initials[-1]
    if not prefix:
        prefix = re.match(r"^(.+?),\s+(?=[A-Z][a-z]+\s+[a-z])", title)
    if not prefix:
        return "", ""
    author = re.split(r"\bet al\.|\(\d{4}\)|,| & ", title[:prefix.end()])[0].strip(" ,.")
    title = title[prefix.end():].strip(" .,:")
    title = re.sub(r"^\(\d{4}\)\.?\s*", "", title)
    title = re.sub(r"\s*\(\d{4}\)\.?$", "", title).strip(" .")
    return (title if len(content_words(title)) >= 3 else ""), author


def record(obj, source, context):
    normalized = {key(k): (k, v) for k, v in obj.items()}
    paths = {}

    def get(field, *names):
        for name in names:
            if key(name) in normalized:
                raw_key, value = normalized[key(name)]
                if value not in (None, "", [], {}):
                    paths[field] = raw_key
                    return value
        return None

    raw_ids = get("external_ids", "externalIds", "ids", "identifiers") or {}
    ids = {key(k): v for k, v in raw_ids.items()} if isinstance(raw_ids, dict) else {}
    id_paths = {key(k): paths.get("external_ids", "externalIds") + "." + k
                for k in raw_ids} if isinstance(raw_ids, dict) else {}
    title = scalar(get("title", "title", "articleTitle", "display_name", "paper_title", "document_title", "citation_title", "dc:title"))
    identifier = doi(get("doi", "DOI", "doi_url", "doiId", "article_doi", "citation_doi", "prism:doi") or ids.get("doi") or get("doi", "id"))
    if identifier and ids.get("doi") and "doi" not in paths:
        paths["doi"] = id_paths["doi"]
    pmid = scalar(get("pmid", "pmid", "pubmedId") or ids.get("pmid") or ids.get("pubmed"))
    pmcid = scalar(get("pmcid", "pmcid", "pmcId") or ids.get("pmcid") or ids.get("pubmedcentral"))
    if not pmid and str(obj.get("source", "")).upper() == "MED":
        pmid = scalar(obj.get("id"))
        paths["pmid"] = "id"
    arxiv = scalar(get("arxiv_id", "arxivId", "arxiv_id") or ids.get("arxiv"))
    for field, alternatives in (("pmid", ("pmid", "pubmed")), ("pmcid", ("pmcid", "pubmedcentral")),
                                ("arxiv_id", ("arxiv",))):
        if field not in paths:
            observed = next((name for name in alternatives if ids.get(name)), None)
            if observed:
                paths[field] = id_paths[observed]
    if not arxiv:
        arxiv_url = re.search(r"arxiv\.org/(?:abs|pdf)/([^\s?#]+)", str(obj.get("id", "")))
        if arxiv_url:
            arxiv = arxiv_url.group(1).removesuffix(".pdf")
            paths["arxiv_id"] = "id"
    pmid = re.sub(r"^(?:https?://(?:www\.)?pubmed\.ncbi\.nlm\.nih\.gov/|PMID:\s*)", "", pmid, flags=re.I).strip("/")
    pmcid = pmcid.rstrip("/").rsplit("/", 1)[-1] if "/" in pmcid else pmcid
    pmcid = re.sub(r"^PMCID:\s*", "", pmcid, flags=re.I)
    if arxiv:
        arxiv = re.sub(r"v\d+$", "", arxiv.replace("https://arxiv.org/abs/", ""))
    abstract = get("abstract", "abstract", "abstractText", "description", "summary", "citation_abstract")
    inverted = obj.get("abstract_inverted_index")
    if not abstract and isinstance(inverted, dict):
        positions = {p: token for token, values in inverted.items() if isinstance(values, list)
                     for p in values if isinstance(p, int)}
        abstract = " ".join(positions[p] for p in sorted(positions))
        paths["abstract"] = "abstract_inverted_index"
    authors = authors_of(get("authors", "author", "authors", "authorships", "authorList", "authorString", "citation_author"))
    venue = scalar(get("venue", "container-title", "journalTitle", "journal-title", "journal", "publicationVenue", "venue", "source_title", "citation_journal_title", "prism:publicationName"))
    if not venue and isinstance(obj.get("primary_location"), dict):
        venue = scalar(obj["primary_location"].get("source"))
        paths["venue"] = "primary_location.source"
    year = year_of(get("year", "publication_year", "pubYear", "year", "publication_date", "citation_publication_date", "published", "published-print",
                       "published-online", "issued", "publicationDate", "firstPublicationDate", "date"))
    reference_text = scalar(get("reference_text", "unstructured", "reference_text", "citation_text"))[:1200]
    parsed_title = False
    if context.get("reference_entry"):
        if reference_text:
            parsed, leading = parse_reference(reference_text, venue)
            if not title and parsed:
                title, parsed_title = parsed, True
                paths["title"] = paths["reference_text"]
            if not authors and leading:
                authors = [leading]
                paths["authors"] = paths["reference_text"]
            if not venue:
                journal = re.search(r"\.\s+([A-Z][A-Za-z. &-]+?)\s+\d+[, :]\s*\d+", reference_text)
                if journal:
                    venue = journal.group(1).strip()
                    paths["venue"] = paths["reference_text"]
            if not year and year_of(reference_text):
                year = year_of(reference_text)
                paths["year"] = paths["reference_text"]
            for field, pattern in REFERENCE_IDS.items():
                match = re.search(pattern, reference_text)
                if match and not locals().get(field):
                    if field == "pmid": pmid = match.group(1)
                    elif field == "pmcid": pmcid = match.group(1)
                    else: arxiv = match.group(1)
                    paths[field] = paths["reference_text"]
            if not identifier and doi(reference_text):
                identifier = doi(reference_text)
                paths["doi"] = paths["reference_text"]
        if not (len(content_words(title)) >= 3 or
                (identifier or pmid or pmcid or arxiv) and (authors or year or venue or abstract or reference_text)):
            return None
        if parsed_title:
            source = {**source, "title_from_reference": True}
    publication_type = scalar(get("type", "type", "publicationType", "publicationTypes", "pubType"))
    url = scalar(get("url", "URL", "landing_page_url", "article_url"))
    open_access = get("open_access", "isOpenAccess", "is_oa", "openAccess", "open_access")
    if isinstance(open_access, dict):
        open_access = open_access.get("is_oa")
    if isinstance(open_access, str):
        open_access = {"y": True, "yes": True, "true": True, "n": False, "no": False, "false": False}.get(open_access.lower())
    if not isinstance(open_access, bool):
        open_access = None
    publication_status = scalar(get("publication_status", "publication_status", "publicationStatus", "pubStatus"))
    state = context.get("state", "")
    explicit_state = scalar(get("import_status", "import_status", "import_state", "state", "status")).lower()
    if state_for(explicit_state):
        state = state_for(explicit_state)
    local_id = scalar(get("source_id", "id", "paperId", "work_id", "record_id", "document_id", "local_id"))
    if not title and not (identifier or pmid or pmcid or arxiv or (state and local_id)):
        return None
    if not (identifier or pmid or pmcid or arxiv or authors or year or venue or abstract or state
            or context.get("paper_container") or context.get("reference_entry")):
        return None
    references = get("references", "reference", "references", "referenced_works", "cited_papers") or []
    keywords = strings(get("keywords", "keywords", "subject", "concepts", "meshHeadingList", "topic"))
    cited = get("citation_count", "is-referenced-by-count", "citedByCount", "cited_by_count", "citationCount")
    try:
        cited = int(cited) if cited is not None and int(cited) >= 0 else None
    except (TypeError, ValueError):
        cited = None
    pdf_label = scalar(get("pdf_label", "pdf_file", "pdf_path", "filename", "file", "document_path", "local_pdf", "pdf", "pdf_filename", "citation_pdf_url"))
    if pdf_label.lower().endswith(".pdf"):
        title = title or scalar(get("title","label","paper_label","document_label"))
        source = {**source, "pdf_label": pdf_label.replace("\\", "/").rsplit("/", 1)[-1]}
    source = {**source, "field_paths": paths, "state": state, "source_id": local_id,
              "query_hint": context.get("query", "")}
    return {"title": title, "doi": identifier, "pmid": pmid, "pmcid": pmcid.upper(),
            "arxiv_id": arxiv, "authors": authors, "year": year, "venue": venue,
            "abstract": scalar(abstract)[:4000], "keywords": keywords[:30], "type": publication_type,
            "citation_count": cited, "url": url, "open_access": open_access,
            "publication_status": publication_status,
            "full_text_status": "local_pdf" if context.get("pdf") else "unverified",
            "reference_text": reference_text, "references": references if isinstance(references, list) else [references],
            "source_id": local_id, "sources": [source]}


def source_kind(file, locator):
    combined = (file + " " + locator).lower()
    for tag, name in (("crossref", "Crossref"), ("europe", "Europe PMC"), ("openalex", "OpenAlex"),
                      ("semantic", "Semantic Scholar"), ("arxiv", "arXiv"), ("publisher", "publisher")):
        if tag in combined:
            return name
    if ".message.items" in locator:
        return "Crossref"
    if ".resultList.result" in locator:
        return "Europe PMC"
    return "local"


def walk(obj, file, locator, context, records, graph):
    if isinstance(obj, list):
        for i, value in enumerate(obj):
            if isinstance(value, str) and context.get("state"):
                value = {"doi": value} if doi(value) else {"id": value}
            walk(value, file, f"{locator}[{i}]", context, records, graph)
    elif isinstance(obj, dict):
        normalized = {key(k): v for k, v in obj.items()}
        database = context.get("database", source_kind(file, locator))
        if "authorships" in obj or "abstract_inverted_index" in obj:
            database = "OpenAlex"
        elif "paperId" in obj or "externalIds" in obj:
            database = "Semantic Scholar"
        origin = {"file": file, "locator": locator, "database": database}
        left = next((normalized[k] for k in ("source", "from", "citing", "citingdoi", "sourceid", "fromdoi", "citingpaper", "sourcedoi") if k in normalized), None)
        right = next((normalized[k] for k in ("target", "to", "cited", "citeddoi", "targetid", "todoi", "citedpaper", "targetdoi") if k in normalized), None)
        if left is not None and right is not None:
            graph.append({"source": left, "target": right, "context": normalized.get("context", ""),
                          "direction": normalized.get("direction", normalized.get("relation", "cites" if set(normalized) & {"citing","cited","citingdoi","citeddoi","citingpaper","citedpaper"} else "undirected")), "provenance": origin})
        if context.get("graph") and not (left is not None and right is not None):
            for name, child in obj.items():
                if isinstance(child,dict) and (doi(name) or re.fullmatch(r"[A-Za-z0-9_-]+",name)):
                    for relation, targets in child.items():
                        if key(relation) in {"cites","references","citedby","citations","citingworks"} and isinstance(targets,list):
                            for i,target in enumerate(targets):
                                graph.append({"source":name,"target":target,
                                              "direction":"cited_by" if key(relation) in {"citedby","citations","citingworks"} else "cites",
                                              "context":"retained adjacency","provenance":{**origin,"locator":locator+"."+name+"."+relation+f"[{i}]"}})
                if isinstance(child, list) and (doi(name) or re.fullmatch(r"[A-Za-z0-9_-]+", name)) and key(name) not in {
                        "nodes", "edges", "records", "papers", "documents", "references", "authors", "keywords",
                        "citations", "citedby", "citingworks", "citingpapers"}:
                    if all(isinstance(item, str) or isinstance(item, dict) and
                           any(key(k) in {"doi", "id", "target", "cited", "title"} for k in item) for item in child):
                        for i, target in enumerate(child):
                            graph.append({"source": name, "target": target, "context": "retained adjacency", "direction": "undirected",
                                          "provenance": {**origin, "locator": locator + "." + name + f"[{i}]"}})
        candidate = record(obj, origin, context)
        if candidate:
            records.append(candidate)
            endpoint = next(({k: candidate[k]} for k in IDS if candidate.get(k)),
                            {"source_id": candidate["source_id"], "database": database} if candidate["source_id"] else {"title":candidate["title"]})
            for name, child in obj.items():
                if key(name) in OUTGOING | INCOMING:
                    for target, target_path in reference_entries(child, locator + "." + name):
                        graph.append({"source": endpoint, "target": target,
                                      "direction": direction(name), "context": "reference list",
                                      "provenance": {**origin, "locator": target_path}})
        for name, child in obj.items():
            if isinstance(child, (dict, list)):
                k = key(name)
                next_context = dict(context)
                if k == "message" and isinstance(child, dict):
                    if "items" in child or "DOI" in child:
                        next_context["database"] = "Crossref"
                elif k == "resultlist":
                    next_context["database"] = "Europe PMC"
                if state_for(k):
                    next_context["state"] = state_for(k)
                if k in {"referencegraph", "citationgraph", "adjacency", "adjacencylist", "retainedgraph", "retainedreferencegraph"}:
                    next_context["graph"] = True
                if k in {"items", "result", "results", "papers", "works", "records", "documents", "articles",
                         "literature", "entries", "nodes", "candidates", "reference", "references"}:
                    next_context["paper_container"] = True
                if left is not None and right is not None and k in {"source","target","from","to","citing","cited"}:
                    next_context.pop("state",None)
                    next_context["reference_entry"] = True
                if k in OUTGOING | INCOMING | WRAPPERS:
                    if k in OUTGOING | INCOMING or context.get("reference_entry") or left is not None and right is not None:
                        next_context.pop("state", None)
                        next_context["reference_entry"] = True
                    next_context["paper_container"] = True
                if isinstance(obj.get("query"), str):
                    next_context["query"] = obj["query"]
                # A record's metadata dictionaries are already interpreted above.
                if candidate and k in {"author", "authors", "authorships", "externalids", "identifiers",
                                        "concepts", "primarylocation", "abstractinvertedindex", "subject"}:
                    continue
                walk(child, file, locator + "." + name, next_context, records, graph)


def origin_field(record_value, field):
    return record_value["sources"][0]["field_paths"].get(field, field)


def xml_object(element):
    children = list(element)
    if not children:
        return clean("".join(element.itertext()))
    result = {}
    for child in children:
        tag = child.tag.rsplit("}", 1)[-1]
        value = xml_object(child)
        if tag in result:
            result[tag] = result[tag] + [value] if isinstance(result[tag], list) else [result[tag], value]
        else:
            result[tag] = value
    tag = element.tag.rsplit("}",1)[-1]
    if tag in {"article-meta","MedlineCitation","Article"}:
        def find_all(name):
            return [node for node in element.iter() if node.tag.rsplit("}",1)[-1] == name]
        for name,target in (("article-title","title"),("ArticleTitle","title"),("abstract","abstract"),("Abstract","abstract"),("year","year"),("Year","year"),("journal-title","venue")):
            nodes = find_all(name)
            if nodes and target not in result:
                result[target] = clean(" ".join(nodes[0].itertext()))
        for node in find_all("article-id") + find_all("ArticleId"):
            ident = key(node.attrib.get("pub-id-type",node.attrib.get("IdType","")))
            if ident in {"doi","pmid","pmcid","pmc"}:
                result["pmcid" if ident=="pmc" else ident] = clean("".join(node.itertext()))
        if find_all("PMID"):
            result["pmid"] = clean("".join(find_all("PMID")[0].itertext()))
        authors = []
        for node in find_all("contrib") + find_all("Author"):
            parts = {n.tag.rsplit("}",1)[-1]:clean("".join(n.itertext())) for n in node.iter()}
            name = " ".join(x for x in (parts.get("given-names",parts.get("ForeName","")),parts.get("surname",parts.get("LastName",""))) if x)
            if name:
                authors.append(name)
        if authors:
            result["authors"] = authors
    return result


def bibtex(text):
    # Balanced braces preserve nested title punctuation.
    for match in re.finditer(r"@\w+\s*\{\s*([^,]+),", text):
        start = match.end()
        cursor, depth = start, 1
        while cursor < len(text) and depth:
            depth += (text[cursor] == "{") - (text[cursor] == "}")
            cursor += 1
        body = text[start:cursor - 1]
        fields = {}
        for field in re.finditer(r"(\w+)\s*=\s*", body):
            offset = field.end()
            if offset >= len(body):
                continue
            opening = body[offset]
            if opening == "{":
                end, nesting = offset + 1, 1
                while end < len(body) and nesting:
                    nesting += (body[end] == "{") - (body[end] == "}")
                    end += 1
                value = body[offset + 1:end - 1]
            elif opening == '"':
                value = body[offset + 1:].split('"', 1)[0]
            else:
                value = body[offset:].split(",", 1)[0].strip()
            fields[field.group(1)] = value
        yield fields, text.count("\n", 0, match.start()) + 1


def ris(text):
    mapping = {"TI": "title", "T1": "title", "DO": "doi", "AU": "authors", "A1": "authors",
               "PY": "year", "Y1": "year", "JO": "venue", "JF": "venue", "T2": "venue",
               "AB": "abstract", "KW": "keywords", "TY": "type"}
    current, start = {}, 1
    for i, line in enumerate(text.splitlines(), 1):
        match = re.match(r"([A-Z0-9]{2})\s+-\s*(.*)", line)
        if not match:
            continue
        tag, value = match.groups()
        if tag == "TY":
            current, start = {}, i
        if tag == "ER":
            yield current, start
            current = {}
        if tag in mapping:
            name = mapping[tag]
            if name in {"authors", "keywords"}:
                current.setdefault(name, []).append(value)
            else:
                current[name] = value
    if current:
        yield current, start


def text_records(text):
    # Read explicit labeled fields in text exports. A DOI mention alone is a reference.
    for block in re.split(r"\n\s*\n(?=\s*(?:[-*]\s*)?(?:title|doi)\s*:)|\n(?=\s*(?:[-*]\s*)?title\s*:)", text, flags=re.I):
        fields = {}
        for match in re.finditer(r"(?im)^\s*(?:[-*]\s*)?(title|doi|authors?|year|journal|venue|abstract|pmid|pmcid|keywords)\s*:\s*(.+)$", block):
            fields[match.group(1).lower()] = match.group(2)
        if fields:
            yield fields, text.find(block)
    lines = text.splitlines()
    for i in range(len(lines)-2):
        if "|" not in lines[i] or not re.fullmatch(r"[\s|:-]+", lines[i+1]):
            continue
        headers = [x.strip() for x in lines[i].strip("|").split("|")]
        if not any(key(x) in {"title", "papertitle", "doi"} for x in headers):
            continue
        for j in range(i+2, len(lines)):
            if "|" not in lines[j]:
                break
            values = [x.strip() for x in lines[j].strip("|").split("|")]
            if len(values) == len(headers):
                yield dict(zip(headers, values)), sum(len(line)+1 for line in lines[:j])


def pdf_text(path):
    """Prefer extraction in reading order; preserve page boundaries."""
    metadata = {}
    if shutil.which("pdfinfo"):
        try:
            info = subprocess.run(["pdfinfo", str(path)], capture_output=True, timeout=4, check=True)
            metadata = dict((k.strip(), v.strip()) for k, v in
                            (line.split(":", 1) for line in info.stdout.decode("utf-8", "replace").splitlines()
                             if ":" in line))
        except (OSError, subprocess.SubprocessError):
            pass
    def poppler(options):
        if shutil.which("pdftotext"):
            try:
                result = subprocess.run(["pdftotext", *options, str(path), "-"],
                                        capture_output=True, timeout=15, check=True)
                if result.stdout.strip():
                    return result.stdout.decode("utf-8", "replace")
            except (OSError, subprocess.SubprocessError):
                pass
        return ""
    plain = poppler([])
    if len(plain.strip()) >= 80:
        return plain, metadata, "pdftotext"
    try:
        import fitz
        with fitz.open(str(path)) as doc:
            value = "\f".join(page.get_text("text") for page in doc)
            metadata.update(doc.metadata or {})
            if len(value.strip()) >= 80:
                return value, metadata, "pymupdf"
    except Exception:
        pass
    try:
        import pypdf
        reader = pypdf.PdfReader(str(path))
        metadata.update(dict(reader.metadata or {}))
        value = "\f".join(page.extract_text() or "" for page in reader.pages)
        if len(value.strip()) >= 80:
            return value, metadata, "pypdf"
    except Exception:
        pass
    layout = poppler(["-layout"])
    if len(layout.strip()) >= 80:
        return layout, metadata, "pdftotext-layout"
    if shutil.which("pdftoppm") and shutil.which("tesseract"):
        deadline = time.monotonic() + 20
        try:
            with tempfile.TemporaryDirectory() as directory:
                prefix = str(Path(directory) / "page")
                subprocess.run(["pdftoppm", "-png", "-f", "1", "-l", "2", "-r", "150",
                                str(path), prefix], capture_output=True, check=True,
                               timeout=max(.1, deadline-time.monotonic()))
                pages = []
                for image in sorted(Path(directory).glob("page-*.png")):
                    result = subprocess.run(["tesseract", str(image), "stdout"], capture_output=True,
                                            check=True, timeout=max(.1, deadline-time.monotonic()))
                    pages.append(result.stdout.decode("utf-8", "replace"))
                if "".join(pages).strip():
                    return "\f".join(pages), metadata, "ocr-tesseract"
        except (OSError, subprocess.SubprocessError):
            pass
    with path.open("rb") as handle:
        data = handle.read(8_000_000)
    # Read only simple uncompressed streams with an explicit, resolved page tree.
    # This preserves actual page indices, including empty pages.
    objects = {int(m.group(1)):m.group(2) for m in re.finditer(rb"(?s)\b(\d+)\s+0\s+obj\b(.*?)endobj",data)}
    catalog = next((obj for obj in objects.values() if re.search(rb"/Type\s*/Catalog\b",obj)),b"")
    root_match = re.search(rb"/Pages\s+(\d+)\s+0\s+R",catalog)
    def page_tree(number,seen):
        if number in seen or number not in objects:
            raise ValueError("incomplete page tree")
        seen.add(number)
        obj = objects[number]
        if re.search(rb"/Type\s*/Page\b",obj):
            return [obj]
        kids = re.search(rb"(?s)/Kids\s*\[(.*?)\]",obj)
        if not kids:
            raise ValueError("incomplete page tree")
        return [page for ref in re.findall(rb"(\d+)\s+0\s+R",kids.group(1)) for page in page_tree(int(ref),seen)]
    pages = []
    try:
        page_objects = page_tree(int(root_match.group(1)),set()) if root_match else []
        for obj in page_objects:
            contents = re.search(rb"(?s)/Contents\s*(\[.*?\]|\d+\s+0\s+R)",obj)
            refs = re.findall(rb"(\d+)\s+0\s+R",contents.group(1)) if contents else []
            lines = []
            for ref in refs:
                stream_obj = objects.get(int(ref),b"")
                stream = re.search(rb"(?s)stream\r?\n(.*?)\r?\nendstream",stream_obj)
                if not stream or b"/Filter" in stream_obj[:stream.start()]:
                    raise ValueError("unsupported content stream")
                lines.extend(re.findall(rb"\(((?:\\.|[^()\\])*)\)\s*Tj",stream.group(1)))
            pages.append("\n".join(re.sub(rb"\\([()\\])",rb"\1",line).decode("latin-1") for line in lines))
        if pages and len("".join(pages)) >= 80:
            metadata["Pages"] = str(len(pages))
            return "\f".join(pages), metadata, "literal-pdf-stream"
    except (ValueError,RecursionError):
        pass
    for field in ("Title", "Author", "Subject"):
        match = re.search(rb"/" + field.encode() + rb"\s*\(([^()]*)\)", data)
        if match:
            metadata[field] = match.group(1).decode("latin-1")
    return plain or layout, metadata, "short-text" if plain or layout else "pdf-info"


REFERENCE_HEADING = re.compile(r"(?im)^\s*(?:\d+\.?\s+)?(?:references(?: and notes)?|bibliography|literature cited|works cited)\s*$")
REFERENCE_ENTRY = re.compile(r"(?m)^[ \t]*(?:\[\d+\]|\d+[.)])\s+|^[ \t]*[A-Z][\w'\-]+(?:,\s*[^\n]{1,70}?|\s+et al\.?)\s*\(?(?:19|20)\d{2}\)?[.,]?")
REFERENCE_IDS = {"arxiv_id": r"(?i)(?:\barxiv\s*:\s*|arxiv\.org/(?:abs|pdf)/)(\d{4}\.\d{4,5})(?:v\d+)?",
                 "pmid": r"(?i)\bPMID\s*:?\s*(\d+)",
                 "pmcid": r"(?i)\b(?:PMCID\s*:?\s*)?(PMC\d+)"}


def load_pdf(path, file, records, graph, warnings, advisory_notes=None, digests=None, work=None):
    advisory_notes = [] if advisory_notes is None else advisory_notes
    digests = [] if digests is None else digests
    raw, meta, method = pdf_text(path)
    pages = raw.split("\f") if raw else []
    if pages and not pages[-1].strip():
        pages.pop()
    first = pages[0] if pages else ""
    opening = "\n".join(pages[:2])
    title = clean(meta.get("/Title") or meta.get("Title") or meta.get("title"))
    heuristic = not title or title.lower() in {"untitled", "unknown", "document", "article", "pdf", "pdf document"} or title.lower().startswith("microsoft word") or title.lower().endswith(".pdf")
    header = re.split(r"(?im)^\s*(?:abstract|summary|introduction|references)\b", first, maxsplit=1)[0]
    if first:
        chunks = []
        for line in header.splitlines()[:30]:
            line = clean(line)
            if not line:
                if chunks:
                    break
                continue
            if line.lower() in {"article", "research", "review", "letter", "open access"}:
                continue
            if re.search(r"(?i)https?://|doi:|copyright|\bjournal\b|volume|research article|\b(?:university|department|affiliation|authors?|correspondence)\b|^\d{4}\b|^year:", line):
                if chunks:
                    break
                continue
            if chunks and (re.fullmatch(r"(?:[A-Z][a-z'-]+[ ,]+){1,8}[A-Z][a-z'-]+[\d*,]*", line) or re.search(r"[,;]\s*[A-Z]\.", line)):
                break
            if len(line) >= 5 and re.search(r"[A-Za-z]", line):
                chunks.append(line)
            if len(chunks) >= 4:
                break
        if chunks:
            title = " ".join(chunks)
        advisory_notes.append(f"{file}: PDF heading heuristic requires title verification")
    labels = dict((k.lower(), v.strip()) for k, v in re.findall(
        r"(?im)^\s*(title|authors?|year)\s*:\s*(.+)$", header))
    title = labels.get("title", title)
    if title.lower().startswith("title:"):
        title = title.split(":", 1)[1].strip()
    author = labels.get("authors", labels.get("author")) or meta.get("/Author") or meta.get("Author") or meta.get("author")
    if not author and title:
        possible = [clean(x) for x in header.splitlines() if clean(x) and clean(x) not in title]
        author = next((x for x in possible if re.fullmatch(r"[A-Z][a-z'-]+(?: [A-Z][a-z'-]+){1,3}(?:[,;] [A-Z][a-z'-]+(?: [A-Z][a-z'-]+){1,3})*", x)), "")
    identifier = doi(header) or doi(meta.get("/Subject") or meta.get("Subject") or meta.get("subject", ""))
    abstract_match = re.search(r"(?is)(?:^|\n)\s*(?:abstract|summary)\b\s*[:.\-\u2014\u2013]?\s*(.+?)(?=\n\s*(?:keywords|(?:1\.?\s+)?introduction|background|methods|results|references)\b|$)", opening)
    abstract = clean(abstract_match.group(1)) if abstract_match else ""
    if not abstract and first:
        paragraphs = re.split(r"\n\s*\n", first)
        abstract = next((clean(x) for x in paragraphs[1:] if len(clean(x)) >= 180 and len(clean(x).split()) >= 30 and not re.search(r"(?i)copyright|correspondence|https?://", x)), "")
        if abstract:
            advisory_notes.append(f"{file}: opening paragraph used as summary heuristic")
    full_text = "\n".join(f"[page:{i}]\n{page.strip()}" for i, page in enumerate(pages, 1))
    body = full_text[:200000]
    obj = {"title": title, "doi": identifier, "abstract": abstract[:2000],
           "authors": author,
           **{field: match.group(1) for field, pattern in REFERENCE_IDS.items() if (match := re.search(pattern, header))},
           "year": year_of(labels.get("year", header)), "type": "document"}
    candidate = record(obj, {"file": file, "locator": "page:1/metadata", "database": "local PDF",
                             "extraction": method}, {"pdf": bool(raw), "paper_container": True})
    if candidate:
        records.append(candidate)
        if heuristic:
            candidate["sources"][0]["title_heuristic"] = True
    else:
        warnings.append(f"{file}: PDF metadata unavailable")
    if not raw:
        (advisory_notes if candidate else warnings).append(f"{file}: no extractable PDF text; only available Info metadata retained")
    count_before = len(graph)
    reference_text = raw.replace("\f", "\n")
    match = REFERENCE_HEADING.search(reference_text)
    if match and candidate:
        tail = reference_text[match.end():]
        starts = list(REFERENCE_ENTRY.finditer(tail))
        spans = [(m.start(), starts[i+1].start() if i+1 < len(starts) else len(tail))
                 for i, m in enumerate(starts)] or [(0, len(tail))]
        for start, end in spans:
            citation = clean(tail[start:end])
            targets = [{"doi": doi(m.group())} for m in DOI_PATTERN.finditer(citation) if doi(m.group())]
            targets += [{field: m.group(1)} for field, pattern in REFERENCE_IDS.items()
                        for m in re.finditer(pattern, citation)]
            if citation and not targets and starts:
                targets = [{"citation_text": citation[:350]}]
            for i, target in enumerate(targets):
                page = raw.count("\f", 0, match.end() + start) + 1
                graph.append({"source": candidate["doi"] or candidate["title"], "target": target,
                              "direction": "cites", "context": citation[:350],
                              "provenance": {"file": file, "locator": f"page:{page}/references:{start}:{i}",
                                             "database": "local PDF", "extraction": method}})
    digest = {"file": file, "extraction_method": method, "title": title, "doi": identifier,
              "year": obj["year"], "page_count": int(meta["Pages"]) if str(meta.get("Pages", "")).isdigit() else (None if method == "ocr-tesseract" else len(pages) or None),
              "abstract_excerpt": abstract[:500], "body_preview": clean(pages[1])[:1200] if len(pages) > 1 else clean(first)[:1200],
              "reference_count": len(graph) - count_before,
              "text_file": "pdf_texts/" + hashlib.sha256(body.encode()).hexdigest()[:24] + ".txt"}
    digest["known_ids"] = collect_ids(raw)
    digests.append(digest)
    if work is not None:
        write_text(Path(work) / digest["text_file"], body + "\n")


def discover(root):
    root = Path(root).resolve()
    return sorted(p for p in root.rglob("*") if p.is_file() and not p.is_symlink()
                  and p.resolve().is_relative_to(root) and not any(q.is_symlink() for q in p.parents if q != root))


def declared_resources(root, include_environment=False, manifests_extra=()):
    """Inventory explicit source paths in the case/task/resource manifest."""
    manifests = [root / "case.json", root / "task.md", root / "environment" / "resources.yaml"]
    if include_environment:
        manifests.extend([Path.cwd() / "environment" / "resources.yaml", Path("/app/environment/resources.yaml"), Path("/environment/resources.yaml"), Path("/organizer/resources.yaml")])
    manifests.extend(manifests_extra)
    seen = set()
    resources = []
    warnings = []
    for manifest in manifests:
        if not manifest.is_file() or manifest.is_symlink() or manifest.resolve() in seen:
            continue
        seen.add(manifest.resolve())
        try:
            data = manifest.read_text(encoding="utf-8-sig", errors="replace")
        except OSError:
            continue
        candidates = re.findall(r'(?:"([^"\n]+)"|\x27([^\x27\n]+)\x27|([^\s,;\[\]{}<>"\x27]+))', data)
        for groups in candidates:
            value = next((x.strip("`.,:") for x in groups if x), "")
            if not value or "://" in value or len(value) > 500:
                continue
            path = Path(value)
            if path.suffix.lower() not in SUPPORTED:
                continue
            locations = [path] if path.is_absolute() else [root / path, manifest.parent / path]
            for candidate in locations:
                if candidate.is_file() and not candidate.is_symlink() and not any(q.is_symlink() for q in candidate.parents):
                    # Only paths in the explicitly supplied input or the organizer resource area.
                    resolved = candidate.resolve()
                    allowed = [root, Path("/app/environment").resolve(), Path("/environment").resolve(), Path("/organizer").resolve()]
                    if include_environment and manifest.name == "resources.yaml":
                        allowed.append(manifest.parent.resolve())
                    if any(resolved.is_relative_to(area) for area in allowed):
                        if resolved not in seen:
                            resources.append(resolved)
                            seen.add(resolved)
                        break
        if manifest.suffix == ".yaml" and not manifest.resolve().is_relative_to(root):
            resources.append(manifest.resolve())
    return resources, warnings


def scan(root, work=None, manifests_extra=()):
    root = Path(root).resolve()
    records, graph, warnings, inventory = [], [], [], []
    advisory_notes, digests = [], []
    discovered = discover(root)
    declared, resource_warnings = declared_resources(root, root == Path("/input").resolve(), manifests_extra)
    warnings.extend(resource_warnings)
    paths = []
    observed_ids = {field:set() for field in IDS}
    for p in sorted(set(discovered + declared)):
        try:
            relative = os.path.relpath(p, root).replace(os.sep, "/")
        except ValueError:
            warnings.append("Declared resource is on a different filesystem volume; resolve it within the input tree.")
            continue
        paths.append((p, relative))
    for path, file in paths:
        if work is not None and path.resolve().is_relative_to(Path(work).resolve()):
            continue
        suffix = path.suffix.lower()
        entry = {"file": file, "bytes": path.stat().st_size, "format": suffix, "records": 0}
        inventory.append(entry)
        before = len(records)
        context = {}
        if "reference_graph" in file.lower() or "citation_graph" in file.lower():
            context["graph"] = True
        for part in Path(file).parts:
            stem = Path(part).stem
            label = state_for(stem)
            if not label and re.search(r"(?i)import|library|snapshot|state|records",stem):
                label = next((state_for(t) for t in re.split(r"[^a-z]+",stem.lower()) if state_for(t)), "")
            if label:
                context["state"] = label
        if context.get("state"):
            entry["explicit_states"] = [context["state"]]
        try:
            if suffix == ".pdf":
                load_pdf(path, file, records, graph, warnings, advisory_notes, digests, work)
            elif suffix in {".json", ".jsonl", ".ndjson", ".csv", ".tsv", ".xml", ".bib", ".bibtex", ".ris", ".md", ".txt"}:
                text = path.read_text(encoding="utf-8-sig", errors="replace")
                if suffix != ".json" and Path(file).name != "task.md":
                    for field,values in collect_ids(text).items():
                        observed_ids[field].update(values)
                if suffix == ".json":
                    data = json.loads(text)
                    if Path(file).name == "case.json" and isinstance(data, dict):
                        data = {k: v for k, v in data.items() if k != "output_contract"}
                    if isinstance(data, dict) and data.get("example_only") and "status" in data and "output_contract" not in data:
                        entry["note"] = "example-only output excluded from source index"
                        continue
                    if Path(file).name != "case.json":
                        for field, values in collect_ids(data).items():
                            observed_ids[field].update(values)
                    if isinstance(data,dict):
                        labels = set()
                        def detect_labels(obj):
                            if isinstance(obj,dict):
                                for name,value in obj.items():
                                    if state_for(name) and isinstance(value,(list,dict)):
                                        labels.add(state_for(name))
                                    if isinstance(value,(list,dict)):
                                        detect_labels(value)
                            elif isinstance(obj,list):
                                for value in obj:
                                    if isinstance(value,(dict,list)):
                                        detect_labels(value)
                        detect_labels(data)
                        if labels:
                            entry["explicit_states"] = sorted(labels | set(entry.get("explicit_states",[])))
                    walk(data, file, "$", context, records, graph)
                elif suffix in {".jsonl", ".ndjson"}:
                    for i, line in enumerate(text.splitlines(), 1):
                        if line.strip():
                            try:
                                walk(json.loads(line), file, f"line:{i}:$", context, records, graph)
                            except ValueError:
                                advisory_notes.append(f"{file}: malformed optional JSON line {i}")
                elif suffix in {".csv", ".tsv"}:
                    for i, row in enumerate(csv.DictReader(text.splitlines(), delimiter="\t" if suffix == ".tsv" else ","), 2):
                        walk(row, file, f"row:{i}", {**context, "paper_container": True}, records, graph)
                elif suffix == ".xml":
                    tree = ET.fromstring(text)
                    walk(xml_object(tree), file, "$xml/" + tree.tag.rsplit("}", 1)[-1], context, records, graph)
                elif suffix in {".bib", ".bibtex", ".ris"}:
                    for obj, line in (ris(text) if suffix == ".ris" else bibtex(text)):
                        walk(obj, file, f"line:{line}", {**context, "paper_container": True}, records, graph)
                else:
                    for obj, offset in text_records(text):
                        walk(obj, file, f"line:{text.count(chr(10), 0, offset)+1}", context, records, graph)
            elif suffix in {".yaml", ".yml"}:
                entry["note"] = "resource manifest inventoried; explicit local paths and input tree scanned"
            else:
                entry["note"] = "unsupported format"
        except (OSError, ValueError, TypeError, ET.ParseError) as exc:
            warnings.append(f"{file}: {type(exc).__name__} while reading source")
        entry["records"] = len(records) - before
    return {"records": records, "reference_graph": graph, "inventory": inventory, "warnings": warnings, "advisory_notes": advisory_notes,
            "pdf_digest": digests, "source_known_ids": {k:sorted(v) for k,v in observed_ids.items()}}



def fingerprint(title):
    text = unicodedata.normalize("NFKC", title or "").casefold()
    return "".join(c for c in text if c.isalnum())


def title_keys(title):
    full = fingerprint(title)
    prefix = fingerprint(re.split(r"[:\u2014\u2013-]", title or "", maxsplit=1)[0])
    return ({full} if full else set()) | ({prefix} if len(prefix) >= 12 else set())


def content_words(title):
    words = re.findall(r"[a-z0-9]+", (title or "").casefold())
    equivalent = dict(zip(map(str, range(11)), "zero one two three four five six seven eight nine ten".split()))
    return {equivalent.get(w, w) for w in words if w not in {"a", "an", "the", "of", "in", "on", "with", "using", "and", "for", "to"}}


def first_author(record):
    author = (record.get("authors") or [""])[0]
    words = author.split(",", 1)[0].split()
    while len(words) > 1 and re.fullmatch(r"[A-Za-z.]{1,3}", words[-1]) and words[-1].rstrip(".").isupper():
        words.pop()
    if "," in author:
        return fingerprint(" ".join(words))
    return fingerprint(words[-1] if words else "")


def preprint(record):
    value = " ".join(str(record.get(k, "")) for k in ("type", "venue", "doi")).lower()
    if "journal-article" in value or "research-article" in value:
        return False
    return bool(record.get("arxiv_id")) or any(x in value for x in ("preprint", "posted-content", "biorxiv", "medrxiv", "10.1101/", "arxiv"))


IDS = ("doi", "pmid", "pmcid", "arxiv_id")


def identity_keys(record):
    return {(field, str(record[field]).casefold()) for field in IDS if record.get(field)}


def title_match(a, b):
    def sequels(title):
        return {m.group(1): m.group(2) for m in re.finditer(
            r"\b(part|method|volume|edition|chapter|phase)\s+([ivxlcdm]+|\d+|one|two|three|four|five)\b", title.casefold())}
    sa, sb = sequels(a["title"]), sequels(b["title"])
    nums = dict(zip(("i","ii","iii","iv","v","one","two","three","four","five"), ("1","2","3","4","5")*2))
    if any(nums.get(sa[k],sa[k]) != nums.get(sb[k],sb[k]) for k in sa.keys() & sb.keys()):
        return False
    if not first_author(a) or first_author(a) != first_author(b):
        return False
    cross_version = preprint(a) != preprint(b)
    formal = b if preprint(a) else a
    formal_type = (formal.get("type") or "").lower()
    cross_version = cross_version and (any(x in formal_type for x in ("journal", "conference", "proceedings", "research-article"))
                                            or bool(formal.get("venue") and formal_type != "document"))
    if a["year"] is None or b["year"] is None or abs(a["year"] - b["year"]) > (2 if cross_version else 1):
        return False
    words_a, words_b = content_words(a["title"]), content_words(b["title"])
    overlap = len(words_a & words_b) / max(1, len(words_a | words_b))
    similar = bool(title_keys(a["title"]) & title_keys(b["title"])) or bool(words_a and words_a == words_b)
    if cross_version:
        similar = similar or (len(words_a & words_b) >= 4 and overlap >= .85)
    disjoint = any(a.get(field) and b.get(field) and a[field] != b[field] for field in IDS)
    return similar and (not disjoint or cross_version)


def priority(record):
    types = (record.get("type") or "").lower()
    formal = int(any(x in types for x in ("journal", "research-article", "review")))
    completeness = sum(bool(record.get(k)) for k in ("title", "doi", "authors", "year", "venue", "abstract"))
    return (bool(record["title"]), not preprint(record), formal, completeness,
            len(record.get("abstract", "")))


FIELDS = ("title", "doi", "pmid", "pmcid", "arxiv_id", "authors", "year", "venue", "abstract",
          "keywords", "type", "citation_count", "url", "open_access", "publication_status", "full_text_status", "reference_text")


def merge(records):
    parent = list(range(len(records)))
    links = []

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    def union(i, j, reason):
        a, b = find(i), find(j)
        if a != b:
            left = [records[k] for k in range(len(records)) if find(k) == a]
            right = [records[k] for k in range(len(records)) if find(k) == b]
            if any(x.get("doi") and y.get("doi") and x["doi"] != y["doi"] and
                   not preprint(x) and not preprint(y) and
                   (not reason.startswith("exact ") or
                    (first_author(x) and first_author(y) and first_author(x) != first_author(y)))
                   for x in left for y in right):
                return
            parent[b] = a
            links.append((i, j, reason))

    identities = {}
    titles = defaultdict(list)
    for i, record in enumerate(records):
        for identity in identity_keys(record):
            if identity in identities:
                union(i, identities[identity], "exact " + identity[0])
            identities[identity] = i
        possible = set()
        for title in title_keys(record["title"]):
            possible.update(titles[title])
            titles[title].append(i)
        if record["title"]:
            possible.update(j for j in range(i) if preprint(record) != preprint(records[j]))
        for j in sorted(possible):
            if find(i) != find(j) and title_match(record, records[j]):
                union(i, j, "compatible title + first author + publication year")
    # An explicit local import ID may match a unique bibliographic source ID.
    by_source_id = defaultdict(list)
    for i, record in enumerate(records):
        if record.get("source_id"):
            by_source_id[record["source_id"]].append(i)
    for candidates in by_source_id.values():
        titled = [i for i in candidates if records[i]["title"]]
        if len({find(i) for i in titled}) != 1:
            continue
        for i in candidates:
            if not records[i]["title"] and any(s.get("state") for s in records[i]["sources"]):
                if not identity_keys(records[i]) or identity_keys(records[i]) & identity_keys(records[titled[0]]):
                    union(i, titled[0], "unique local source ID in import snapshot")
    groups = defaultdict(list)
    for i in range(len(records)):
        groups[find(i)].append(i)
    merged, clusters = [], []
    for indices in groups.values():
        versions = [records[i] for i in indices]
        ordered = sorted(versions, key=priority, reverse=True)
        primary = ordered[0]
        result = {f: primary.get(f) for f in FIELDS}
        field_sources = {}
        conflicts = []
        def field_anchor(source, field):
            anchor = {k:source[k] for k in ("file","locator","database") if k in source}
            if field in source.get("field_paths",{}):
                anchor["field_paths"] = {field:source["field_paths"][field]}
            if source.get("title_from_reference") and field == "title":
                anchor["title_from_reference"] = True
            return anchor
        for field in FIELDS:
            observed = []
            field_order = sorted(ordered, key=lambda v: bool(v["sources"][0].get("title_from_reference"))) if field == "title" else ordered
            for version in field_order:
                value = version.get(field)
                if value is not None and value != "" and value != [] and value != "unverified":
                    found = next((x for x in observed if x["value"] == value), None)
                    if found:
                        found["sources"].extend(field_anchor(s,field) for s in version["sources"])
                    else:
                        observed.append({"value": value, "sources": [field_anchor(s,field) for s in version["sources"]]})
            if observed:
                result[field] = observed[0]["value"]
                field_sources[field] = observed[0]["sources"]
            if len(observed) > 1:
                conflict = {"field": field, "values": observed}
                if field in {"title", "year", "abstract", "keywords"} and any(
                        s["database"] == "local PDF" for v in observed for s in v["sources"]) and any(
                        s["database"] != "local PDF" for v in observed for s in v["sources"]):
                    conflict["kind"] = "pdf_json_discrepancy"
                conflicts.append(conflict)
        # Availability and citation counts describe a specific publication identity.
        if result.get("doi"):
            for field in ("citation_count", "url", "open_access", "publication_status"):
                same_doi = [v for v in ordered if v["doi"] == result["doi"] and v[field] not in (None, "")]
                if same_doi:
                    result[field] = same_doi[0][field]
                    field_sources[field] = [field_anchor(s,field) for s in same_doi[0]["sources"]]
                else:
                    result[field] = None if field in {"citation_count", "open_access"} else ""
                    field_sources.pop(field, None)
        # Full text availability is attached to a specific observed version.
        if result.get("doi") and primary.get("full_text_status") != "local_pdf":
            if not any(v.get("doi") == result["doi"] and v.get("full_text_status") == "local_pdf" for v in versions):
                result["full_text_status"] = "unverified"
                field_sources.pop("full_text_status", None)
        sources = [source for version in versions for source in version["sources"]]
        alternate_ids = {f: sorted({v[f] for v in versions if v.get(f)}) for f in IDS}
        raw_id = "|".join(sorted(f"{f}:{v}" for f, values in alternate_ids.items() for v in values))
        if not raw_id:
            raw_id = (fingerprint(result["title"]) + "|" + first_author(result) + "|" + str(result["year"])
                      if result["title"] else "|".join(sorted({v["source_id"] for v in versions if v["source_id"]})))
        if not raw_id.strip("|"):
            raw_id = str(sources[0])
        record_id = "work-" + hashlib.sha256(raw_id.encode()).hexdigest()[:16]
        result.update({"record_id": record_id, "sources": sources, "field_sources": field_sources,
                       "conflicts": conflicts, "alternate_ids": alternate_ids,
                       "versions": [{k: v.get(k) for k in ("title", "doi", "pmid", "pmcid", "arxiv_id",
                                                          "year", "venue", "type", "sources")} for v in versions],
                       
                       "source_ids": sorted({v["source_id"] for v in versions if v.get("source_id")}),
                       "import_states": sorted({s["state"] for s in sources if s.get("state")})})
        merged.append(result)
        reason = [why for i, j, why in links if i in indices and j in indices]
        clusters.append({"record_id": record_id, "member_count": len(versions), "merge_reasons": reason})
    return merged, clusters


def collect_ids(value):
    """Recognize observed identifier strings, including citation mentions."""
    result = {field: set() for field in IDS}
    def walk(item, field=""):
        if isinstance(item, dict):
            for k, v in item.items():
                walk(v, key(k))
        elif isinstance(item, list):
            for v in item:
                walk(v, field)
        elif isinstance(item, (str, int)) and not isinstance(item, bool):
            value = str(item)
            result["doi"].update(doi(m.group()) for m in DOI_PATTERN.finditer(value))
            result["pmcid"].update(m.group().upper() for m in re.finditer(r"(?i)\bPMC\d+\b", value))
            result["pmid"].update(m.group(1) for m in re.finditer(r"(?i)(?:PMID\s*[:=]?\s*|pubmed\.ncbi\.nlm\.nih\.gov/)(\d+)", value))
            result["arxiv_id"].update(m.group(1) for m in re.finditer(r"(?<![\d.])(\d{4}\.\d{4,5})(?:v\d+)?(?![\d.])", value))
            if (field in {"pmid","pmids","pubmed","pubmedid","pubmedids","pmidlist","knownpmids"} or field.endswith("pmid")) and value.isdigit():
                result["pmid"].add(value)
    walk(value)
    return {k: sorted(v - {""}) for k, v in result.items()}


def compact_endpoint(value):
    if not isinstance(value, dict):
        return str(value)[:500]
    allowed = {"doi", "id", "title", "pmid", "pmcid", "paperid", "recordid", "workid",
               "arxivid", "sourceid", "externalids", "identifiers", "citingpaper", "citedpaper",
               "target", "database", "namespace", "citationtext", "referencetext", "unstructured", "articletitle", "key", "paper", "work"}
    return {k: (compact_endpoint(v) if isinstance(v, dict) else scalar(v)[:500])
            for k, v in value.items() if key(k) in allowed}


def reconcile(works, inventory):
    explicit_baseline = any("baseline" in w["import_states"] for w in works) or any("baseline" in r.get("explicit_states",[]) for r in inventory)
    states = {k: [] for k in ("baseline", "incoming", "staged", "overlap", "new", "unknown")}
    changes = []
    for w in works:
        labels = set(w["import_states"])
        rid = w["short_id"]
        for label in labels & states.keys():
            if label not in {"new","overlap"}:
                states[label].append(rid)
        if "overlap" in labels or "baseline" in labels and labels & {"incoming", "staged", "new"}:
            states["overlap"].append(rid)
            status = "overlap"
        elif "new" in labels or explicit_baseline and "incoming" in labels:
            states["new"].append(rid)
            status = "new"
        elif "baseline" in labels:
            status = "baseline"
        elif "staged" in labels:
            status = "staged"
        elif "incoming" in labels:
            status = "incoming"
        else:
            states["unknown"].append(rid)
            status = "unknown"
        w["import_state"] = status
        if labels:
            changes.append({"short_id":rid,"state":status,"observed_states":sorted(labels),
                            "sources":[{"file":s["file"],"locator":s["locator"],"state":s["state"]} for s in w["sources"] if s.get("state")]})
    return {"scope": "organizer-local explicit snapshots", **states,
            "baseline_present": explicit_baseline, "changes": changes}


def discrepancies(records, case):
    rows = []
    pdfs = [r for r in records if r["sources"][0]["database"] == "local PDF"]
    metadata = [r for r in records if r not in pdfs]
    for pdf in pdfs:
        source = pdf["sources"][0]
        filename = Path(source["file"])
        for rec in metadata:
            origin = rec["sources"][0]
            associated = (filename.name.casefold() == str(origin.get("pdf_label", "")).casefold()
                          or str(filename.with_suffix("")).casefold() == str(Path(origin["file"]).with_suffix("")).casefold()
                          or bool(identity_keys(pdf) & identity_keys(rec)))
            if not associated:
                continue
            for field in ("title", "year", "doi"):
                a, b = pdf.get(field), rec.get(field)
                if a and b and (fingerprint(str(a)) != fingerprint(str(b))):
                    rows.append({"file": source["file"], "label_file": origin["file"],
                                 "label_locator": origin["locator"], "field": field,
                                 "pdf_value": a, "label_value": b})
        # Filename and domain are advisory lexical signals, never identity evidence.
        label = re.sub(r"[_-]+", " ", filename.stem)
        label_year = year_of(label)
        if label_year and pdf.get("year") and label_year != pdf["year"]:
            rows.append({"file": source["file"], "field": "year", "pdf_value": pdf["year"],
                         "label_value": label_year, "label_file": filename.name})
        for kind, label in (("filename_topic", label), ("case_domain", scalar(case.get("domain") or case.get("domain_label") or case.get("task_domain") or case.get("topic")))):
            words = content_words(label) - {"paper", "article", "document", "pdf", "case", "final", "version"}
            actual = content_words(pdf.get("title", "") + " " + pdf.get("abstract", ""))
            if len(words) >= 2 and len(actual) >= 4 and not words & actual and all(not x.isdecimal() for x in words):
                rows.append({"file": source["file"], "field": kind, "pdf_value": pdf.get("title"),
                             "label_value": label, "note": "Possible topic mismatch; verify reading."})
    return rows


def bounded_markdown(sections, limit=8192):
    content = "\n\n".join(sections)
    if len(content.encode("utf-8")) < limit:
        return content + "\n"
    return content.encode("utf-8")[:limit-100].decode("utf-8", "ignore") + "\n\n[Brief truncated; see facts.json for full structured records.]\n"


def fact_pack(facts, schema):
    sections = [describe_contract(schema)]
    if facts["pdf_label_discrepancies"]:
        sections.insert(0, "## \u26a0\ufe0f Label vs PDF Discrepancies\n" + "\n".join(
            f"- {d['file']} | {d['field']}: actual {str(d['pdf_value'])[:110]} / label {str(d['label_value'])[:110]}"
            for d in facts["pdf_label_discrepancies"][:6]))
    sections.append("## Local PDF Content Digest\n" + "\n".join(
        f"- {d['file']}: {d['title']} ({d['year'] or '?'}, {d['doi'] or 'DOI unknown'}); "
        f"{d['page_count']} pages; {d['extraction_method']}; {d['text_file']}\n  {d['abstract_excerpt'][:100]}"
        for d in facts["pdf_digest"]))
    sections.append("## All merged works\n| ID | Title | Year | DOI | Sources / versions | Conflicts | Import |\n"
                    "|---|---|---|---|---|---|---|\n" + "\n".join(
        f"| {w['short_id']} | {w['title'][:120].replace('|',' ')} | {w['year'] or '?'} | {w['doi']} | "
        f"{len(w['sources'])} / {len(w['versions'])} | {', '.join(c['field'] for c in w['conflicts'])} | {w['import_state']} |"
        for w in facts["works"]))
    vocabulary = Counter(word for w in facts["works"] for word in sorted(content_words(w["title"] + " " + w["abstract"])))
    sections.append("## Vocabulary and graph\n" + ", ".join(w for w, _ in vocabulary.most_common(28)) +
                    f"\nRetained edges: {len(facts['reference_graph'])}. See facts.json for exact edge provenance. "
                    "All claims restricted to supplied offline material.")
    contract_index = 1 if facts["pdf_label_discrepancies"] else 0
    remaining = 8192 - sum(len(x.encode("utf-8"))+2 for i,x in enumerate(sections) if i!=contract_index) - 10
    sections[contract_index] = bounded_markdown([sections[contract_index]],max(512,remaining)).rstrip()
    return bounded_markdown(sections)


def extract(case_path, task, root, work, output):
    case = read_json(case_path)
    schema = contract(case)
    work, output, root = Path(work), Path(output), Path(root)
    target = output / "result.json"
    # Preserve any agent-authored result. A checkpoint is only written on first extraction.
    checkpoint_errors = []
    if not target.exists():
        partial = make_partial_skeleton(case, schema, [{"file": Path(case_path).name}])
        write_json(target, partial)
        checkpoint_errors = validate_schema(partial, schema)
        write_text(work / ".auto_draft_hash", hashlib.sha256(target.read_bytes()).hexdigest())
    write_json(work / "case_contract.json", {"case_id":case.get("case_id",case.get("id","")), "output_contract":case.get("output_contract",{})})
    indexed = scan(root, work, (Path(case_path),Path(task)))
    if checkpoint_errors:
        indexed["advisory_notes"].append("Initial partial cannot satisfy every contract constraint without evidence; agent synthesis must resolve: " +
                                          json.dumps(checkpoint_errors,ensure_ascii=False))
    records = indexed.pop("records")
    source_ids = indexed.pop("source_known_ids")
    works, clusters = merge(records)
    for i, (w, cluster) in enumerate(zip(works, clusters), 1):
        w["short_id"] = cluster["short_id"] = f"W{i}"
        w["record_id"] = cluster["record_id"] = w["short_id"]
    ids = collect_ids([records, indexed["reference_graph"]])
    for field, values in source_ids.items():
        ids[field] = sorted(set(ids[field]) | set(values))
    for digest in indexed["pdf_digest"]:
        for field, values in digest.pop("known_ids").items():
            ids[field] = sorted(set(ids[field]) | set(values))
        indexed["inventory"].append({"file": digest["text_file"], "format": ".txt",
                                     "page_count": digest["page_count"], "generated_from": digest["file"]})
        for entry in indexed["inventory"]:
            if entry["file"] == digest["file"]:
                entry["page_count"] = digest["page_count"]
    unique_edges = {}
    for edge in indexed["reference_graph"]:
        edge["direction"] = direction(edge.get("direction"))
        edge["source"] = compact_endpoint(edge["source"])
        edge["target"] = compact_endpoint(edge["target"])
        edge["context"] = scalar(edge.get("context"))[:350]
        signature = json.dumps([edge["source"], edge["target"], edge["direction"]], sort_keys=True, ensure_ascii=False)
        unique_edges.setdefault(signature, edge)
    indexed["reference_graph"] = list(unique_edges.values())
    diff = discrepancies(records, case)
    state = reconcile(works, indexed["inventory"])
    facts = {"case_id": case.get("case_id", case.get("id", "")),
             "contract_summary": describe_contract(schema), **indexed, "works": works,
             "dedup_clusters": clusters, "incremental_state": state,
             "pdf_label_discrepancies": diff, "known_ids": ids}
    write_json(work / "facts.json", facts)
    write_text(work / "fact_pack.md", fact_pack(facts, schema))
    print(json.dumps({"works": len(works), "pdfs": len(facts["pdf_digest"]), "discrepancies": len(diff),
                      "warnings": facts["warnings"]}, ensure_ascii=False))
    return facts


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", type=Path, default=Path("/input/case.json"))
    parser.add_argument("--task", type=Path, default=Path("/input/task.md"))
    parser.add_argument("--input-root", type=Path, default=Path("/input"))
    parser.add_argument("--work", type=Path, default=Path("/app/work"))
    parser.add_argument("--output", type=Path, default=Path("/app/output"))
    a = parser.parse_args()
    extract(a.case, a.task, a.input_root, a.work, a.output)


if __name__ == "__main__":
    main()
