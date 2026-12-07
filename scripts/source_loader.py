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

from case_io import key

DOI_PATTERN = re.compile(r"10\.\d{4,9}/[^\s<>\"{}]+", re.I)
STATES = {"existing": "existing", "baseline": "existing", "imported": "existing",
          "previous": "existing", "current": "existing", "alreadyimported": "existing",
          "previouslyimported": "existing", "staged": "staged", "new": "new",
          "delta": "new", "incoming": "new", "added": "new"}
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
    title = scalar(get("title", "title", "articleTitle", "display_name", "paper_title", "document_title"))
    identifier = doi(get("doi", "DOI", "doi_url", "doiId", "article_doi") or ids.get("doi") or get("doi", "id"))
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
    abstract = get("abstract", "abstract", "abstractText", "description", "summary")
    inverted = obj.get("abstract_inverted_index")
    if not abstract and isinstance(inverted, dict):
        positions = {p: token for token, values in inverted.items() if isinstance(values, list)
                     for p in values if isinstance(p, int)}
        abstract = " ".join(positions[p] for p in sorted(positions))
        paths["abstract"] = "abstract_inverted_index"
    authors = authors_of(get("authors", "author", "authors", "authorships", "authorList", "authorString"))
    venue = scalar(get("venue", "container-title", "journalTitle", "journal", "publicationVenue", "venue", "source_title"))
    if not venue and isinstance(obj.get("primary_location"), dict):
        venue = scalar(obj["primary_location"].get("source"))
        paths["venue"] = "primary_location.source"
    year = year_of(get("year", "publication_year", "pubYear", "year", "published", "published-print",
                       "published-online", "issued", "publicationDate", "firstPublicationDate", "date"))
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
            or context.get("paper_container")):
        return None
    references = get("references", "reference", "references", "referenced_works", "cited_papers") or []
    keywords = strings(get("keywords", "keywords", "subject", "concepts", "meshHeadingList", "topic"))
    cited = get("citation_count", "is-referenced-by-count", "citedByCount", "cited_by_count", "citationCount")
    try:
        cited = int(cited) if cited is not None and int(cited) >= 0 else None
    except (TypeError, ValueError):
        cited = None
    body = get("body_text", "body_text") or ""
    pdf_label = scalar(get("pdf_label", "pdf_file", "pdf_path", "filename", "file", "document_path"))
    if pdf_label.lower().endswith(".pdf"):
        source = {**source, "pdf_label": pdf_label.replace("\\", "/").rsplit("/", 1)[-1]}
    source = {**source, "field_paths": paths, "state": state, "source_id": local_id,
              "query_hint": context.get("query", "")}
    return {"title": title, "doi": identifier, "pmid": pmid, "pmcid": pmcid.upper(),
            "arxiv_id": arxiv, "authors": authors, "year": year, "venue": venue,
            "abstract": scalar(abstract), "body_text": str(body), "keywords": keywords, "type": publication_type,
            "citation_count": cited, "url": url, "open_access": open_access,
            "publication_status": publication_status,
            "full_text_status": "local_pdf" if context.get("pdf") else "unverified",
            "references": references if isinstance(references, list) else [references],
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
                          "direction": normalized.get("direction", "cites"), "provenance": origin})
        if context.get("graph") and not (left is not None and right is not None):
            for name, child in obj.items():
                if isinstance(child, list) and (doi(name) or re.fullmatch(r"[A-Za-z0-9_-]+", name)) and key(name) not in {
                        "nodes", "edges", "records", "papers", "documents", "references", "authors", "keywords",
                        "citations", "citedby", "citingworks", "citingpapers"}:
                    if all(isinstance(item, str) or isinstance(item, dict) and
                           any(key(k) in {"doi", "id", "target", "cited", "title"} for k in item) for item in child):
                        for i, target in enumerate(child):
                            graph.append({"source": name, "target": target, "context": "retained adjacency", "direction": "cites",
                                          "provenance": {**origin, "locator": locator + "." + name + f"[{i}]"}})
        candidate = record(obj, origin, context)
        if candidate:
            records.append(candidate)
            for i, ref in enumerate(candidate["references"]):
                graph.append({"source": candidate["doi"] or candidate["source_id"] or candidate["title"],
                              "target": ref, "context": "reference list", "direction": "cites",
                              "provenance": {**origin, "locator": locator + "." +
                                             origin_field(candidate, "references") + f"[{i}]"}})
        if candidate:
            for name, child in obj.items():
                if key(name) in {"citations", "citedby", "citingworks", "citingpapers"}:
                    targets = child if isinstance(child, list) else [child] if isinstance(child, (dict, str)) else []
                    for i, target in enumerate(targets):
                        graph.append({"source": candidate["doi"] or candidate["source_id"] or candidate["title"],
                                      "target": target, "direction": "cited_by", "context": "citation list",
                                      "provenance": {**origin, "locator": locator + "." + name + f"[{i}]"}})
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
                if k in {"referencegraph", "citationgraph", "adjacency", "adjacencylist"}:
                    next_context["graph"] = True
                if k in {"items", "result", "results", "papers", "works", "records", "documents", "articles",
                         "literature", "entries", "nodes", "candidates", "reference", "references"}:
                    next_context["paper_container"] = True
                if k in {"reference", "references", "referencedworks", "citedpapers", "citations", "citedby", "citingworks", "citingpapers"}:
                    next_context.pop("state", None)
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
    if plain:
        return plain, metadata, "pdftotext"
    try:
        import fitz
        with fitz.open(str(path)) as doc:
            value = "\f".join(page.get_text("text") for page in doc)
            metadata.update(doc.metadata or {})
            if value.strip():
                return value, metadata, "pymupdf"
    except Exception:
        pass
    try:
        import pypdf
        reader = pypdf.PdfReader(str(path))
        metadata.update(dict(reader.metadata or {}))
        value = "\f".join(page.extract_text() or "" for page in reader.pages)
        if value.strip():
            return value, metadata, "pypdf"
    except Exception:
        pass
    layout = poppler(["-layout"])
    if layout:
        return layout, metadata, "pdftotext-layout"
    with path.open("rb") as handle:
        data = handle.read(4_000_000)
    for field in ("Title", "Author", "Subject"):
        match = re.search(rb"/" + field.encode() + rb"\s*\(([^()]*)\)", data)
        if match:
            metadata[field] = match.group(1).decode("latin-1")
    return "", metadata, "pdf-info"


REFERENCE_HEADING = re.compile(r"(?im)^\s*(?:\d+\.?\s+)?(?:references(?: and notes)?|bibliography|literature cited|works cited)\s*$")
REFERENCE_ENTRY = re.compile(r"(?m)^[ \t]*(?:\[\d+\]|\d+[.)])\s+|^[ \t]*[A-Z][\w'\-]+(?:,\s*[^\n]{1,70}?|\s+et al\.?)\s*\(?(?:19|20)\d{2}\)?[.,]?")
REFERENCE_IDS = {"arxiv_id": r"(?i)\barxiv\s*:\s*(\d{4}\.\d{4,5})(?:v\d+)?",
                 "pmid": r"(?i)\bPMID\s*:?\s*(\d+)",
                 "pmcid": r"(?i)\b(?:PMCID\s*:?\s*)?(PMC\d+)"}


def load_pdf(path, file, records, graph, warnings, advisory_notes=None, digests=None, pdf_texts=None):
    advisory_notes = [] if advisory_notes is None else advisory_notes
    digests = [] if digests is None else digests
    pdf_texts = {} if pdf_texts is None else pdf_texts
    raw, meta, method = pdf_text(path)
    pages = raw.rstrip("\f\r\n").split("\f") if raw else []
    first = pages[0] if pages else ""
    opening = "\n".join(pages[:2])
    title = clean(meta.get("/Title") or meta.get("Title") or meta.get("title"))
    heuristic = not title or title.lower() in {"untitled", "unknown", "document", "article", "pdf", "pdf document"} or title.lower().startswith("microsoft word") or title.lower().endswith(".pdf")
    header = re.split(r"(?im)^\s*(?:abstract|summary|introduction|references)\b", first, maxsplit=1)[0]
    if heuristic:
        chunks = []
        for line in header.splitlines()[:30]:
            line = clean(line)
            if not line:
                if chunks:
                    break
                continue
            if line.lower() in {"article", "research", "review", "letter", "open access"}:
                continue
            if re.search(r"(?i)https?://|doi:|copyright|\bjournal\b|volume|research article|\b(?:university|department|affiliation|authors?|correspondence)\b|\d{4}", line):
                if chunks:
                    break
                continue
            if chunks and (re.fullmatch(r"(?:[A-Z][a-z'-]+[ ,]+){1,8}[A-Z][a-z'-]+[\d*,]*", line) or re.search(r"[,;]\s*[A-Z]\.", line)):
                break
            if len(line) >= 5 and re.search(r"[A-Za-z]", line):
                chunks.append(line)
            if len(chunks) >= 4:
                break
        title = " ".join(chunks)
        advisory_notes.append(f"{file}: PDF heading heuristic requires title verification")
    identifier = doi(header) or doi(meta.get("/Subject") or meta.get("Subject") or meta.get("subject", ""))
    abstract_match = re.search(r"(?is)(?:^|\n)\s*(?:abstract|summary)\b\s*[:.\-\u2014\u2013]?\s*(.+?)(?=\n\s*(?:keywords|(?:1\.?\s+)?introduction|background|methods|results|references)\b|$)", opening)
    abstract = clean(abstract_match.group(1)) if abstract_match else ""
    if not abstract and first:
        paragraphs = re.split(r"\n\s*\n", first)
        abstract = next((clean(x) for x in paragraphs[1:] if len(clean(x)) >= 180 and len(clean(x).split()) >= 30 and not re.search(r"(?i)copyright|correspondence|https?://", x)), "")
        if abstract:
            advisory_notes.append(f"{file}: opening paragraph used as summary heuristic")
    full_text = "\n".join(f"[page:{i}]\n{clean(page)}" for i, page in enumerate(pages, 1))
    body = full_text[:60000]
    obj = {"title": title, "doi": identifier, "abstract": abstract[:5000], "body_text": body,
           "authors": meta.get("/Author") or meta.get("Author") or meta.get("author"),
           "year": year_of(header), "type": "document"}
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
                targets = [{"citation_text": citation[:2000]}]
            for i, target in enumerate(targets):
                page = raw.count("\f", 0, match.end() + start) + 1
                graph.append({"source": candidate["doi"] or candidate["title"], "target": target,
                              "direction": "cites", "context": citation[:2000],
                              "provenance": {"file": file, "locator": f"page:{page}/references:{start}:{i}",
                                             "database": "local PDF", "extraction": method}})
    digest = {"file": file, "extraction_method": method, "title": title, "doi": identifier,
              "year": obj["year"], "page_count": len(pages) or (int(meta["Pages"]) if str(meta.get("Pages", "")).isdigit() else None),
              "abstract_excerpt": abstract[:500], "body_preview": clean(pages[1])[:500] if len(pages) > 1 else body[:500],
              "reference_count": len(graph) - count_before,
              "text_file": "pdf_texts/" + hashlib.sha256(file.encode()).hexdigest()[:16] + ".txt"}
    digests.append(digest)
    pdf_texts[digest["text_file"]] = full_text


def discover(root):
    root = Path(root).resolve()
    return sorted(p for p in root.rglob("*") if p.is_file() and not p.is_symlink()
                  and p.resolve().is_relative_to(root))


def declared_resources(root, include_environment=False):
    """Inventory explicit source paths in the case/task/resource manifest."""
    manifests = [root / "case.json", root / "task.md", root / "environment" / "resources.yaml"]
    if include_environment:
        manifests.extend([Path.cwd() / "environment" / "resources.yaml", Path("/app/environment/resources.yaml")])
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
                if candidate.is_file() and not candidate.is_symlink():
                    # Only paths in the explicitly supplied input or the organizer resource area.
                    resolved = candidate.resolve()
                    if resolved.is_relative_to(root) or resolved.is_relative_to(manifest.parent.resolve()):
                        if resolved not in seen:
                            resources.append(resolved)
                            seen.add(resolved)
                        break
        if manifest.suffix == ".yaml" and not manifest.resolve().is_relative_to(root):
            resources.append(manifest.resolve())
    return resources, warnings


def scan(root, extra=None):
    root = Path(root).resolve()
    records, graph, warnings, inventory = [], [], [], []
    advisory_notes, digests, pdf_texts = [], [], {}
    discovered = discover(root)
    declared, resource_warnings = declared_resources(root, root == Path("/input").resolve())
    warnings.extend(resource_warnings)
    paths = []
    for p in sorted(set(discovered + declared)):
        try:
            relative = os.path.relpath(p, root).replace(os.sep, "/")
        except ValueError:
            warnings.append("Declared resource is on a different filesystem volume; resolve it within the input tree.")
            continue
        paths.append((p, relative))
    if extra is not None and Path(extra).exists():
        paths += [(p, "work/api_cache/" + p.name) for p in discover(extra)]
    for path, file in paths:
        suffix = path.suffix.lower()
        entry = {"file": file, "bytes": path.stat().st_size, "format": suffix, "records": 0}
        inventory.append(entry)
        before = len(records)
        context = {}
        if "reference_graph" in file.lower() or "citation_graph" in file.lower():
            context["graph"] = True
        for part in Path(file).parts:
            for token in re.split(r"[^a-z]+", part.lower()):
                if token in STATES:
                    context["state"] = STATES[token]
        try:
            if suffix == ".pdf":
                load_pdf(path, file, records, graph, warnings, advisory_notes, digests, pdf_texts)
            elif suffix in {".json", ".jsonl", ".ndjson", ".csv", ".tsv", ".xml", ".bib", ".bibtex", ".ris", ".md", ".txt"}:
                text = path.read_text(encoding="utf-8-sig", errors="replace")
                if suffix == ".json":
                    data = json.loads(text)
                    if file == "case.json" and isinstance(data, dict):
                        data = {k: v for k, v in data.items() if k != "output_contract"}
                    if isinstance(data, dict) and data.get("example_only") and "status" in data and "output_contract" not in data:
                        entry["note"] = "example-only output excluded from source index"
                        continue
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
            "pdf_digest": digests, "pdf_texts": pdf_texts}

