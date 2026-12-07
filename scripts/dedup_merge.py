"""Conservative identity clustering, version evidence and conflict tracking."""
from __future__ import annotations

import hashlib
import re
import unicodedata
from collections import defaultdict
import sys
from pathlib import Path

sys.dont_write_bytecode = True
if str(Path(__file__).resolve().parent) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parent))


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
    similar = bool(title_keys(a["title"]) & title_keys(b["title"]))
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
          "keywords", "body_text", "type", "citation_count", "url", "open_access", "publication_status", "full_text_status")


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
        for field in FIELDS:
            observed = []
            for version in ordered:
                value = version.get(field)
                if value is not None and value != "" and value != [] and value != "unverified":
                    found = next((x for x in observed if x["value"] == value), None)
                    if found:
                        found["sources"].extend(version["sources"])
                    else:
                        observed.append({"value": value, "sources": list(version["sources"])})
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
                    field_sources[field] = same_doi[0]["sources"]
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
                       "references": [ref for v in versions for ref in v.get("references", [])],
                       "source_ids": sorted({v["source_id"] for v in versions if v.get("source_id")}),
                       "import_states": sorted({s["state"] for s in sources if s.get("state")})})
        merged.append(result)
        reason = [why for i, j, why in links if i in indices and j in indices]
        clusters.append({"record_id": record_id, "canonical_title": result["title"],
                         "canonical_doi": result["doi"], "member_count": len(versions),
                         "merge_reasons": reason, "versions": result["versions"], "conflicts": conflicts,
                         "sources": sources})
    for result, cluster in zip(merged, clusters):
        for pdf in records:
            pdf_sources = [s for s in pdf["sources"] if s["database"] == "local PDF"]
            if not pdf_sources or not any(s in result["sources"] for s in pdf_sources):
                continue
            for label in records:
                for source in label["sources"]:
                    if Path(source["file"]).suffix.lower() != ".json":
                        continue
                    if not any(Path(s["file"]).with_suffix("") == Path(source["file"]).with_suffix("") or
                               Path(s["file"]).name == source.get("pdf_label") for s in pdf_sources):
                        continue
                    for field in ("title", "year", "doi"):
                        if pdf.get(field) and label.get(field) and pdf[field] != label[field]:
                            conflict = {"field": field, "kind": "pdf_json_discrepancy",
                                        "values": [{"value": pdf[field], "sources": pdf_sources},
                                                   {"value": label[field], "sources": [source]}]}
                            if conflict not in result["conflicts"]:
                                result["conflicts"].append(conflict)
    return merged, clusters
