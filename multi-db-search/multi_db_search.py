#!/usr/bin/env python3
"""Multi-database literature search: query translation + cross-source merge.

Two deterministic, stdlib-only jobs:

1. translate  -- turn a concept-block query spec (JSON) into per-database
   query strings for several syntax families, stating every known loss
   (features the target syntax cannot express are degraded explicitly,
   never silently dropped).
2. merge      -- normalize result records exported from several databases,
   deduplicate them with explainable match keys, merge duplicate clusters
   field-by-field with provenance, and report coverage (which source
   uniquely contributed what, which fields are systematically missing).

Usage:
  python3 multi_db_search.py translate sample/query_spec.json --out sample/translated_queries.json
  python3 multi_db_search.py merge sample/records_pubmed.json sample/records_scopus.json \
      sample/records_europepmc.json --out sample/merged_result.json --report sample/search_report.md

Input record files: either a JSON list of records, or an object
{"source": "<name>", "profile": "<pubmed|scopus|europepmc|generic>", "records": [...]}.
Records may use each database's native field names; FIELD_MAPS below maps
them onto one canonical schema. Unknown extra fields are preserved under
"extra" so nothing is silently lost.

Nothing here touches the network. Hit counts and database contents are
whatever the input files contain; the script never invents either.
"""

import argparse
import json
import re
import sys
import unicodedata
from collections import Counter, defaultdict

# ---------------------------------------------------------------------------
# Query translation
# ---------------------------------------------------------------------------

def _term_pubmed(term):
    text = term["text"].strip()
    if term.get("truncate"):
        stem = text.rstrip("*")
        return f"{stem}*[tiab]", []
    if term.get("phrase", " " in text):
        return f'"{text}"[tiab]', []
    return f"{text}[tiab]", []


def _term_scopus(term):
    text = term["text"].strip()
    if term.get("truncate"):
        return f"{text.rstrip('*')}*", []
    if term.get("phrase", " " in text):
        return f'"{text}"', []
    return text, []


def _term_wos(term):
    text = term["text"].strip()
    if term.get("truncate"):
        return f"{text.rstrip('*')}*", []
    if term.get("phrase", " " in text):
        return f'"{text}"', []
    return text, []


def _term_europepmc(term):
    text = term["text"].strip()
    if term.get("truncate"):
        return f'TITLE_ABS:"{text.rstrip("*")}*"', []
    return f'TITLE_ABS:"{text}"', []


FAMILIES = {
    "pubmed": {
        "label": "PubMed / MEDLINE (NCBI)",
        "term": _term_pubmed,
        "block_wrap": lambda inner: f"({inner})",
        "controlled": lambda vocab, vals: [f'"{v}"[Mesh]' for v in vals] if vocab == "mesh" else [],
        "proximity": lambda a, b, n: f'"{a} {b}"[tiab:~{n}]',
        "limits": lambda lim: _pubmed_limits(lim),
        "join": " AND ",
    },
    "scopus": {
        "label": "Scopus (Elsevier)",
        "term": _term_scopus,
        "block_wrap": lambda inner: f"TITLE-ABS-KEY({inner})",
        "controlled": lambda vocab, vals: [f'INDEXTERMS("{v}")' for v in vals] if vocab == "emtree" else [],
        "proximity": lambda a, b, n: f"{a} W/{n} {b}",
        "limits": lambda lim: _scopus_limits(lim),
        "join": " AND ",
    },
    "wos": {
        "label": "Web of Science (Clarivate)",
        "term": _term_wos,
        "block_wrap": lambda inner: f"TS=({inner})",
        "controlled": lambda vocab, vals: [],
        "proximity": lambda a, b, n: f"{a} NEAR/{n} {b}",
        "limits": lambda lim: _wos_limits(lim),
        "join": " AND ",
    },
    "europepmc": {
        "label": "Europe PMC / generic fielded Boolean",
        "term": _term_europepmc,
        "block_wrap": lambda inner: f"({inner})",
        "controlled": lambda vocab, vals: [],
        "proximity": None,  # no proximity operator: degrade to AND, with a loss note
        "limits": lambda lim: _europepmc_limits(lim),
        "join": " AND ",
    },
}


def _pubmed_limits(lim):
    out = []
    if lim.get("year_from") or lim.get("year_to"):
        lo = lim.get("year_from", 1800)
        hi = lim.get("year_to", 3000)
        out.append(f"({lo}[dp] : {hi}[dp])")
    for lang in lim.get("languages", []):
        out.append(f"{lang}[la]")
    for t in lim.get("types", []):
        out.append(f'"{t}"[pt]')
    return out


def _scopus_limits(lim):
    out = []
    if lim.get("year_from"):
        out.append(f"PUBYEAR > {int(lim['year_from']) - 1}")
    if lim.get("year_to"):
        out.append(f"PUBYEAR < {int(lim['year_to']) + 1}")
    for lang in lim.get("languages", []):
        out.append(f'LANGUAGE("{lang}")')
    for t in lim.get("types", []):
        out.append(f'DOCTYPE({t})')
    return out


def _wos_limits(lim):
    out = []
    if lim.get("year_from") or lim.get("year_to"):
        lo = lim.get("year_from", 1900)
        hi = lim.get("year_to", 2100)
        out.append(f"PY=({lo}-{hi})")
    for lang in lim.get("languages", []):
        out.append(f"LA=({lang})")
    for t in lim.get("types", []):
        out.append(f"DT=({t})")
    return out


def _europepmc_limits(lim):
    out = []
    if lim.get("year_from") or lim.get("year_to"):
        lo = lim.get("year_from", 1800)
        hi = lim.get("year_to", 3000)
        out.append(f"(FIRST_PDATE:[{lo}-01-01 TO {hi}-12-31])")
    for lang in lim.get("languages", []):
        out.append(f'LANG:"{lang}"')
    for t in lim.get("types", []):
        out.append(f'PUB_TYPE:"{t}"')
    return out


def translate_spec(spec):
    """Return {family: {query, losses[], notes[]}} for every syntax family."""
    blocks = spec.get("blocks", [])
    limits = spec.get("limits", {}) or {}
    proximity = spec.get("proximity", []) or []
    exclude_blocks = spec.get("exclude_blocks", []) or []
    results = {}

    for fam_name, fam in FAMILIES.items():
        losses, notes = [], []
        block_strings = []
        for block in blocks:
            parts = []
            for term in block.get("terms", []):
                rendered, _ = fam["term"](term)
                parts.append(rendered)
                if term.get("truncate") and fam_name == "pubmed":
                    notes.append(
                        f"PubMed: truncation on '{term['text']}' disables automatic term "
                        "mapping for that term and requires >=4 stem characters.")
                if term.get("wildcard_single") and fam_name in ("pubmed", "europepmc"):
                    losses.append(
                        f"{fam['label']}: single-character wildcard in '{term['text']}' "
                        "is not supported; rendered as plain term.")
            controlled = block.get("controlled", {}) or {}
            used_vocab = False
            for vocab, vals in controlled.items():
                rendered = fam["controlled"](vocab, vals)
                if rendered:
                    parts.extend(rendered)
                    used_vocab = True
            if controlled and not used_vocab:
                losses.append(
                    f"{fam['label']}: controlled vocabulary for block '{block['name']}' "
                    f"({', '.join(controlled.keys())}) has no equivalent field here; "
                    "free-text synonyms only — expect recall change vs. the "
                    "vocabulary-backed databases.")
            if fam_name == "pubmed" and controlled.get("emtree") and not controlled.get("mesh"):
                losses.append("PubMed: Emtree terms do not map 1:1 to MeSH; block searched "
                              "as free text only.")
            if fam_name == "scopus" and controlled.get("mesh") and not controlled.get("emtree"):
                losses.append("Scopus: MeSH terms do not map 1:1 to Emtree/INDEXTERMS; "
                              "block searched as free text only.")
            if parts:
                block_strings.append(fam["block_wrap"](" OR ".join(parts)))

        for prox in proximity:
            a, b, n = prox["terms"][0], prox["terms"][1], prox.get("distance", 3)
            if fam["proximity"] is None:
                losses.append(
                    f"{fam['label']}: proximity ({a} NEAR/{n} {b}) unsupported; "
                    "degraded to AND — precision will drop, screen manually.")
                block_strings.append(fam["block_wrap"](f"{a} AND {b}") if fam_name != "europepmc"
                                     else f'(TITLE_ABS:"{a}" AND TITLE_ABS:"{b}")')
            else:
                rendered = fam["proximity"](a, b, n)
                block_strings.append(fam["block_wrap"](rendered))
                if fam_name == "pubmed":
                    notes.append("PubMed proximity [tiab:~N] only applies to two-word "
                                 "phrases; longer phrases must be split.")

        query = fam["join"].join(block_strings)
        for ex in exclude_blocks:
            ex_parts = [fam["term"](t)[0] for t in ex.get("terms", [])]
            if ex_parts:
                query += f" AND NOT {fam['block_wrap'](' OR '.join(ex_parts))}"
                notes.append(f"Exclusion block '{ex['name']}' applied with NOT; NOT can "
                             "remove relevant records that merely mention the excluded "
                             "concept — prefer post-hoc screening when in doubt.")
        lim_parts = fam["limits"](limits)
        if lim_parts:
            query += " AND " + " AND ".join(lim_parts)
        if limits.get("types") and fam_name == "scopus":
            notes.append("Scopus DOCTYPE codes (ar, re, cp, ...) differ from PubMed "
                         "publication types; verify the mapping before running.")
        results[fam_name] = {
            "database_family": fam["label"],
            "query": query,
            "losses": sorted(set(losses)),
            "notes": sorted(set(notes)),
        }
    return results


# ---------------------------------------------------------------------------
# Field normalization
# ---------------------------------------------------------------------------

DOI_PREFIXES = ("https://doi.org/", "http://doi.org/", "https://dx.doi.org/",
                "http://dx.doi.org/", "doi:")

TYPE_MAP = {
    "journal article": "article", "article": "article", "ar": "article",
    "review": "review", "re": "review", "systematic review": "review",
    "meta-analysis": "review", "conference paper": "conference", "cp": "conference",
    "proceedings paper": "conference", "preprint": "preprint", "pp": "preprint",
    "editorial": "editorial", "ed": "editorial", "letter": "letter", "le": "letter",
    "book chapter": "chapter", "ch": "chapter", "dataset": "dataset",
}


def norm_doi(value):
    if not value:
        return None
    v = str(value).strip().lower()
    for p in DOI_PREFIXES:
        if v.startswith(p):
            v = v[len(p):]
    v = v.strip().rstrip(".")
    return v or None


def fold_text(value):
    if not value:
        return ""
    v = unicodedata.normalize("NFKD", str(value))
    v = "".join(c for c in v if not unicodedata.combining(c))
    v = v.lower()
    v = re.sub(r"[^a-z0-9]+", " ", v)
    return re.sub(r"\s+", " ", v).strip()


def norm_title_key(value):
    return fold_text(value)


def extract_year(value):
    if value is None:
        return None
    m = re.search(r"(1[5-9]\d\d|20\d\d)", str(value))
    return int(m.group(1)) if m else None


def parse_authors(raw):
    """Return [{'surname':..., 'initials':...}] from assorted author shapes."""
    authors = []
    if raw is None:
        return authors
    if isinstance(raw, str):
        parts = [p.strip() for p in re.split(r";|, (?=[A-Z])", raw) if p.strip()]
        raw = parts
    if isinstance(raw, list):
        for item in raw:
            if isinstance(item, dict):
                surname = item.get("last") or item.get("surname") or item.get("family") or ""
                fore = item.get("fore") or item.get("first") or item.get("given") or ""
                if not surname and item.get("name"):
                    surname, fore = _split_name(item["name"])
                if surname:
                    authors.append({"surname": surname.strip(),
                                    "initials": _initials(fore)})
            elif isinstance(item, str) and item.strip():
                surname, fore = _split_name(item)
                authors.append({"surname": surname, "initials": _initials(fore)})
    return authors


def _split_name(name):
    name = name.strip()
    if "," in name:
        last, fore = name.split(",", 1)
        return last.strip(), fore.strip()
    bits = name.split()
    if len(bits) == 1:
        return bits[0], ""
    def _is_initial(tok):
        t = tok.rstrip(".")
        return len(t) <= 2 and t.isalpha() and t.isupper()
    # "J Smith" / "Smith J" / "John Smith" heuristics
    if _is_initial(bits[0]):
        return bits[-1], bits[0]
    if _is_initial(bits[-1]):
        return " ".join(bits[:-1]), bits[-1]
    return bits[-1], " ".join(bits[:-1])


def _initials(fore):
    if not fore:
        return ""
    return "".join(w[0].upper() for w in re.findall(r"[A-Za-z]+", fore))


def author_key(author):
    return f"{fold_text(author['surname'])}|{author.get('initials','')[:1]}"


FIELD_MAPS = {
    # canonical field -> candidate source keys, in priority order
    "pubmed": {
        "source_id": ["pmid", "id"], "title": ["title", "articleTitle"],
        "authors": ["authors", "authorList"], "journal": ["journal", "journalTitle", "source"],
        "year": ["year", "pubYear", "date"], "doi": ["doi", "elocationid"],
        "pmid": ["pmid"], "abstract": ["abstract", "abstractText"],
        "type": ["type", "publicationType", "pubType"], "volume": ["volume"],
        "pages": ["pages", "page"], "status": ["status"],
    },
    "scopus": {
        "source_id": ["eid", "id"], "title": ["dc:title", "title"],
        "authors": ["authors", "creator", "dc:creator"],
        "journal": ["prism:publicationName", "publicationName", "journal"],
        "year": ["prism:coverDate", "coverDate", "year"],
        "doi": ["prism:doi", "doi"], "pmid": ["pubmed-id", "pmid"],
        "abstract": ["dc:description", "abstract"], "type": ["subtypeDescription", "subtype", "type"],
        "volume": ["prism:volume", "volume"], "pages": ["prism:pageRange", "pageRange", "pages"],
        "status": ["status"],
    },
    "europepmc": {
        "source_id": ["id", "pmid"], "title": ["title"],
        "authors": ["authorList", "authorString", "authors"],
        "journal": ["journalTitle", "journal", "source"],
        "year": ["pubYear", "year", "firstPublicationDate"],
        "doi": ["doi"], "pmid": ["pmid"], "abstract": ["abstractText", "abstract"],
        "type": ["pubType", "type"], "volume": ["volume", "journalVolume"],
        "pages": ["pageInfo", "pages"], "status": ["status"],
    },
    "crossref": {
        "source_id": ["DOI", "id"], "title": ["title"], "authors": ["author", "authors"],
        "journal": ["container-title", "journal"], "year": ["issued", "published", "year"],
        "doi": ["DOI", "doi"], "pmid": ["pmid"], "abstract": ["abstract"],
        "type": ["type"], "volume": ["volume"], "pages": ["page", "pages"], "status": ["status"],
    },
    "generic": {
        "source_id": ["id", "source_id"], "title": ["title"], "authors": ["authors", "author"],
        "journal": ["journal", "source", "venue"], "year": ["year", "date"],
        "doi": ["doi", "DOI"], "pmid": ["pmid"], "abstract": ["abstract"],
        "type": ["type", "pubType"], "volume": ["volume"], "pages": ["pages", "page"],
        "status": ["status"],
    },
}

CANONICAL_FIELDS = ["title", "authors", "journal", "year", "doi", "pmid",
                    "abstract", "type", "volume", "pages", "status"]


def _first(record, keys):
    for k in keys:
        if k in record and record[k] not in (None, "", []):
            v = record[k]
            if isinstance(v, list):
                v = v[0] if v else None
            if v not in (None, ""):
                return v
    return None


def _crossref_year(record):
    for key in ("issued", "published", "published-print", "published-online", "created"):
        v = record.get(key)
        if isinstance(v, dict):
            parts = v.get("date-parts") or []
            if parts and parts[0]:
                return parts[0][0]
    return None


def normalize_record(record, source, profile, index):
    fmap = FIELD_MAPS.get(profile, FIELD_MAPS["generic"])
    raw = {}
    for canon, keys in fmap.items():
        raw[canon] = _first(record, keys)
    # authors must stay a list/string for parse_authors; _first collapses lists
    for k in fmap.get("authors", []):
        if k in record and record[k] not in (None, "", []):
            raw["authors"] = record[k]
            break
    if profile == "crossref" and raw.get("year") is None:
        raw["year"] = _crossref_year(record)
    title = raw.get("title")
    if isinstance(title, list):
        title = title[0] if title else None
    authors = parse_authors(raw.get("authors"))
    rtype_raw = raw.get("type")
    if isinstance(rtype_raw, list):
        rtype_raw = rtype_raw[0] if rtype_raw else None
    rtype = TYPE_MAP.get(fold_text(rtype_raw), fold_text(rtype_raw) or None) if rtype_raw else None
    journal = raw.get("journal")
    if isinstance(journal, list):
        journal = journal[0] if journal else None
    rec = {
        "record_key": f"{source}#{raw.get('source_id') or index}",
        "source": source,
        "profile": profile,
        "source_id": str(raw.get("source_id")) if raw.get("source_id") is not None else None,
        "title": str(title).strip() if title else None,
        "title_key": norm_title_key(title),
        "authors": authors,
        "first_author_key": author_key(authors[0]) if authors else None,
        "journal": str(journal).strip() if journal else None,
        "journal_key": fold_text(journal),
        "year": extract_year(raw.get("year")),
        "doi": norm_doi(raw.get("doi")),
        "pmid": str(raw["pmid"]).strip() if raw.get("pmid") else None,
        "abstract": str(raw["abstract"]).strip() if raw.get("abstract") else None,
        "type": rtype,
        "volume": str(raw["volume"]) if raw.get("volume") else None,
        "pages": str(raw["pages"]) if raw.get("pages") else None,
        "status": fold_text(raw.get("status")) or None,
        "missing_fields": [],
        "extra": {k: v for k, v in record.items()
                  if k not in {kk for keys in fmap.values() for kk in keys}},
    }
    for f in CANONICAL_FIELDS:
        v = rec.get(f)
        if v in (None, "", []):
            rec["missing_fields"].append(f)
    return rec


# ---------------------------------------------------------------------------
# Dedup + merge
# ---------------------------------------------------------------------------

def title_jaccard(a, b):
    sa, sb = set(a.split()), set(b.split())
    if not sa or not sb:
        return 0.0
    return len(sa & sb) / len(sa | sb)


def match_reason(r1, r2):
    """Explainable duplicate test. Returns (is_duplicate, reason)."""
    if r1["doi"] and r2["doi"] and r1["doi"] == r2["doi"]:
        return True, f"identical DOI {r1['doi']}"
    if r1["pmid"] and r2["pmid"] and r1["pmid"] == r2["pmid"]:
        return True, f"identical PMID {r1['pmid']}"
    same_author = (r1["first_author_key"] and r1["first_author_key"] == r2["first_author_key"])
    year_close = (r1["year"] and r2["year"] and abs(r1["year"] - r2["year"]) <= 1)
    if r1["title_key"] and r1["title_key"] == r2["title_key"]:
        if same_author and year_close:
            return True, "identical normalized title + same first author + year within 1"
        if same_author:
            return True, "identical normalized title + same first author (year differs/absent)"
        return False, "identical title but first authors differ — kept separate (possible distinct works)"
    sim = title_jaccard(r1["title_key"], r2["title_key"])
    if sim >= 0.92 and same_author and year_close:
        return True, f"near-identical title (Jaccard {sim:.2f}) + same first author + year within 1"
    if sim >= 0.92:
        return False, f"title Jaccard {sim:.2f} but author/year guard not met — kept separate, flagged for arbitration"
    return False, ""


class DSU:
    def __init__(self, n):
        self.p = list(range(n))

    def find(self, x):
        while self.p[x] != x:
            self.p[x] = self.p[self.p[x]]
            x = self.p[x]
        return x

    def union(self, a, b):
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.p[rb] = ra


def _pick_longest(values):
    vals = [v for v in values if v]
    return max(vals, key=len) if vals else None


def merge_cluster(records):
    """Field-level merge with provenance and explicit conflicts."""
    merged, provenance, conflicts = {}, {}, []
    sources = sorted({r["source"] for r in records})

    # title: longest (most complete) wins; differing titles are a conflict note
    titles = {r["title"] for r in records if r["title"]}
    merged["title"] = _pick_longest(list(titles))
    provenance["title"] = [r["record_key"] for r in records if r["title"] == merged["title"]]
    if len({norm_title_key(t) for t in titles}) > 1:
        conflicts.append({"field": "title", "values": sorted(titles),
                          "resolution": "longest kept; variants listed for arbitration"})

    # authors: longest list wins
    best_authors = max((r["authors"] for r in records), key=len, default=[])
    merged["authors"] = best_authors
    provenance["authors"] = [r["record_key"] for r in records if r["authors"] == best_authors]

    # journal: longest name (full title beats abbreviation); a preprint
    # server name never beats the journal of record
    journals = {r["journal"] for r in records if r["journal"]}
    non_preprint_journals = {r["journal"] for r in records
                             if r["journal"] and r["type"] != "preprint"}
    merged["journal"] = _pick_longest(list(non_preprint_journals or journals))
    provenance["journal"] = [r["record_key"] for r in records if r["journal"] == merged["journal"]]
    if len({fold_text(j) for j in journals}) > 1:
        conflicts.append({"field": "journal", "values": sorted(journals),
                          "resolution": "journal of record (longest full name) kept; preprint-server/abbreviation variants listed"})

    # year: modal value; online-vs-issue differences surfaced, not hidden.
    # When a preprint/published pair is involved, the published record's
    # year/DOI/journal are primary (cite the version of record).
    preferred = sorted(records,
                       key=lambda r: (r["type"] != "preprint", len(r["abstract"] or "")),
                       reverse=True)[0]
    years = [r["year"] for r in records if r["year"]]
    if years:
        counts = Counter(years)
        if len(counts) > 1 and any(r["type"] == "preprint" for r in records) and preferred["year"]:
            merged["year"] = preferred["year"]
            resolution = "published version's year kept as primary; preprint year listed"
        else:
            merged["year"] = counts.most_common(1)[0][0]
            resolution = "modal year kept; spread usually = online-first vs issue year, verify before citing"
        provenance["year"] = [r["record_key"] for r in records if r["year"] == merged["year"]]
        if len(counts) > 1:
            conflicts.append({"field": "year", "values": sorted(counts),
                              "resolution": resolution})
    else:
        merged["year"] = None
        provenance["year"] = []

    for field in ("doi", "pmid"):
        vals = {r[field] for r in records if r[field]}
        merged[field] = (preferred[field] if preferred.get(field) else
                         (sorted(vals)[0] if vals else None))
        provenance[field] = [r["record_key"] for r in records if r[field] == merged[field]]
        if len(vals) > 1:
            conflicts.append({"field": field, "values": sorted(vals),
                              "resolution": "multiple distinct identifiers — typical of preprint/published pair; published version's identifier is primary, all kept in cluster record"})

    merged["abstract"] = _pick_longest([r["abstract"] for r in records])
    provenance["abstract"] = [r["record_key"] for r in records if r["abstract"] == merged["abstract"]]

    types = {r["type"] for r in records if r["type"]}
    non_preprint_types = sorted(t for t in types if t != "preprint")
    merged["type"] = (non_preprint_types[0] if non_preprint_types
                      else (sorted(types)[0] if types else None))
    provenance["type"] = [r["record_key"] for r in records if r["type"] == merged["type"]]
    if len(types) > 1:
        conflicts.append({"field": "type", "values": sorted(types),
                          "resolution": "types differ across sources (e.g. preprint vs article); published type is primary, all retained in cluster detail"})

    for field in ("volume", "pages"):
        vals = {r[field] for r in records if r[field]}
        merged[field] = sorted(vals)[0] if vals else None
        provenance[field] = [r["record_key"] for r in records if r[field] == merged[field]]

    statuses = {r["status"] for r in records if r["status"]}
    merged["status"] = "retracted" if "retracted" in statuses else (sorted(statuses)[0] if statuses else None)
    if "retracted" in statuses:
        conflicts.append({"field": "status", "values": sorted(statuses),
                          "resolution": "retraction flag propagated to merged record; record kept and flagged, never silently dropped"})

    # status is an opt-in flag (retraction etc.); its absence means "no flag
    # reported", not missing bibliographic data, so it is excluded here.
    missing_everywhere = [f for f in CANONICAL_FIELDS if f != "status"
                          and merged.get(f) in (None, "", [])]
    return {
        "merged": merged,
        "provenance": provenance,
        "conflicts": conflicts,
        "sources": sources,
        "missing_everywhere": missing_everywhere,
    }


def merge_sources(loaded):
    """loaded: list of (source, profile, [normalized records])."""
    all_records = [r for _, _, recs in loaded for r in recs]
    n = len(all_records)
    dsu = DSU(n)
    pair_notes = []
    for i in range(n):
        for j in range(i + 1, n):
            dup, reason = match_reason(all_records[i], all_records[j])
            if dup:
                dsu.union(i, j)
                pair_notes.append({"pair": [all_records[i]["record_key"], all_records[j]["record_key"]],
                                   "decision": "duplicate", "reason": reason})
            elif reason:
                pair_notes.append({"pair": [all_records[i]["record_key"], all_records[j]["record_key"]],
                                   "decision": "kept_separate", "reason": reason})

    clusters = defaultdict(list)
    for i, r in enumerate(all_records):
        clusters[dsu.find(i)].append(r)

    merged_records = []
    for cid, (_, recs) in enumerate(sorted(clusters.items(),
                                           key=lambda kv: min(r["record_key"] for r in kv[1])), 1):
        m = merge_cluster(recs)
        merged_records.append({
            "cluster_id": f"C{cid:03d}",
            "record_count": len(recs),
            "member_records": [r["record_key"] for r in recs],
            "sources": m["sources"],
            "merged": m["merged"],
            "field_provenance": m["provenance"],
            "conflicts": m["conflicts"],
            "missing_everywhere": m["missing_everywhere"],
            "version_pair_suspected": len({r["doi"] for r in recs if r["doi"]}) > 1,
        })

    # coverage
    source_names = [s for s, _, _ in loaded]
    per_source = {}
    for source, profile, recs in loaded:
        field_cov = {}
        for f in CANONICAL_FIELDS:
            have = sum(1 for r in recs if f not in r["missing_fields"])
            field_cov[f] = {"present": have, "of": len(recs),
                            "pct": round(100 * have / len(recs), 1) if recs else 0.0}
        unique_clusters = [c["cluster_id"] for c in merged_records if c["sources"] == [source]]
        per_source[source] = {
            "profile": profile,
            "records_retrieved": len(recs),
            "clusters_contributed": sum(1 for c in merged_records if source in c["sources"]),
            "unique_clusters": unique_clusters,
            "unique_count": len(unique_clusters),
            "field_coverage": field_cov,
        }
    overlap = {}
    for a in source_names:
        for b in source_names:
            if a < b:
                overlap[f"{a} ∩ {b}"] = sum(1 for c in merged_records
                                             if a in c["sources"] and b in c["sources"])
    # saturation in the order sources were supplied (order-dependent; say so)
    seen, saturation = set(), []
    for source in source_names:
        new = [c["cluster_id"] for c in merged_records
               if source in c["sources"] and c["cluster_id"] not in seen]
        seen.update(new)
        saturation.append({"after_adding": source, "new_clusters": len(new),
                           "cumulative_clusters": len(seen)})
    systematic_missing = {}
    for f in CANONICAL_FIELDS:
        if f == "status":
            continue  # opt-in flag, absence is not a data gap
        miss = [s for s in source_names
                if per_source[s]["field_coverage"][f]["pct"] < 50]
        if miss:
            systematic_missing[f] = miss

    return {
        "input_records": n,
        "clusters": len(merged_records),
        "duplicates_removed": n - len(merged_records),
        "merged_records": merged_records,
        "dedup_decisions": pair_notes,
        "coverage": {
            "per_source": per_source,
            "pairwise_overlap": overlap,
            "saturation_in_supplied_order": saturation,
            "saturation_note": "Cumulative counts depend on source order; a source added "
                               "last looks weaker than it is. Judge unique contribution "
                               "from unique_clusters, not from position.",
            "fields_systematically_missing_below_50pct": systematic_missing,
        },
    }


def load_records_file(path):
    with open(path, encoding="utf-8") as fh:
        data = json.load(fh)
    if isinstance(data, list):
        source, profile, records = path.rsplit("/", 1)[-1], "generic", data
    else:
        source = data.get("source") or path.rsplit("/", 1)[-1]
        profile = data.get("profile", "generic")
        records = data.get("records", [])
    normalized = [normalize_record(r, source, profile, i + 1) for i, r in enumerate(records)]
    return source, profile, normalized


# ---------------------------------------------------------------------------
# Report
# ---------------------------------------------------------------------------

def write_report(result, path, translations=None, spec=None):
    lines = ["# Multi-database search report", ""]
    if spec:
        lines += [f"**Research question:** {spec.get('question','(not stated)')}", ""]
    if translations:
        lines += ["## Translated queries (execution-ready; run each in its own database)", ""]
        for fam, t in translations.items():
            lines += [f"### {t['database_family']}", "", "```", t["query"], "```", ""]
            for loss in t["losses"]:
                lines.append(f"- LOSS: {loss}")
            for note in t["notes"]:
                lines.append(f"- Note: {note}")
            lines.append("")
    lines += ["## Merge outcome", "",
              f"- Input records: {result['input_records']}",
              f"- Distinct papers after dedup: {result['clusters']}",
              f"- Duplicates removed: {result['duplicates_removed']}", ""]
    lines += ["## Merged records", ""]
    for c in result["merged_records"]:
        m = c["merged"]
        lines.append(f"### {c['cluster_id']} — {m.get('title') or '(no title)'}")
        lines.append(f"- Sources: {', '.join(c['sources'])} | members: {', '.join(c['member_records'])}")
        lines.append(f"- Year: {m.get('year')} | Journal: {m.get('journal')} | DOI: {m.get('doi')} | "
                     f"Type: {m.get('type')} | Status: {m.get('status')}")
        if c["version_pair_suspected"]:
            lines.append("- Version pair suspected (multiple DOIs): cite the published version.")
        for conf in c["conflicts"]:
            lines.append(f"- Conflict [{conf['field']}]: {conf['values']} — {conf['resolution']}")
        if c["missing_everywhere"]:
            lines.append(f"- Missing in all sources: {', '.join(c['missing_everywhere'])}")
        lines.append("")
    cov = result["coverage"]
    lines += ["## Coverage", ""]
    for src, s in cov["per_source"].items():
        lines.append(f"- **{src}**: {s['records_retrieved']} records, contributed to "
                     f"{s['clusters_contributed']} clusters, {s['unique_count']} unique "
                     f"({', '.join(s['unique_clusters']) or 'none'})")
    lines.append("")
    for k, v in cov["pairwise_overlap"].items():
        lines.append(f"- Overlap {k}: {v} clusters")
    lines.append("")
    for sat in cov["saturation_in_supplied_order"]:
        lines.append(f"- After {sat['after_adding']}: +{sat['new_clusters']} new, "
                     f"cumulative {sat['cumulative_clusters']}")
    lines += ["", f"_{cov['saturation_note']}_", ""]
    if cov["fields_systematically_missing_below_50pct"]:
        lines.append("Fields present in <50% of a source's records (systematic gaps):")
        for f, srcs in cov["fields_systematically_missing_below_50pct"].items():
            lines.append(f"- {f}: weak in {', '.join(srcs)}")
        lines.append("")
    lines += ["## Dedup decisions (audit trail)", ""]
    for d in result["dedup_decisions"]:
        lines.append(f"- {d['pair'][0]} × {d['pair'][1]}: {d['decision']} — {d['reason']}")
    lines += ["", "## Reproducibility", "",
              "Re-run: `python3 multi_db_search.py merge <record files...> --out merged_result.json "
              "--report search_report.md`. Same inputs produce byte-identical outputs. "
              "Hit counts above are counts of the supplied exports, not live database counts."]
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")


# ---------------------------------------------------------------------------

def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)

    t = sub.add_parser("translate", help="concept-block spec -> per-database queries")
    t.add_argument("spec")
    t.add_argument("--out", required=True)

    m = sub.add_parser("merge", help="normalize + dedup + merge record exports")
    m.add_argument("records", nargs="+")
    m.add_argument("--out", required=True)
    m.add_argument("--report")
    m.add_argument("--spec", help="optional query spec, embedded into the report")
    m.add_argument("--translations", help="optional translated_queries.json, embedded into the report")

    args = ap.parse_args(argv)
    if args.cmd == "translate":
        with open(args.spec, encoding="utf-8") as fh:
            spec = json.load(fh)
        out = {"question": spec.get("question"), "translations": translate_spec(spec)}
        with open(args.out, "w", encoding="utf-8") as fh:
            json.dump(out, fh, ensure_ascii=False, indent=2)
        print(f"translated for {len(out['translations'])} syntax families -> {args.out}")
        return 0

    loaded = [load_records_file(p) for p in args.records]
    result = merge_sources(loaded)
    with open(args.out, "w", encoding="utf-8") as fh:
        json.dump(result, fh, ensure_ascii=False, indent=2)
    if args.report:
        spec = translations = None
        if args.spec:
            with open(args.spec, encoding="utf-8") as fh:
                spec = json.load(fh)
        if args.translations:
            with open(args.translations, encoding="utf-8") as fh:
                translations = json.load(fh).get("translations")
        write_report(result, args.report, translations, spec)
    print(f"{result['input_records']} records -> {result['clusters']} distinct papers "
          f"({result['duplicates_removed']} duplicates removed) -> {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
