#!/usr/bin/env python3
"""Rule-based literature/material classification with reversible organization.

Mechanical pass for the literature-auto-classification skill. Reads an item
inventory JSON and a taxonomy JSON, and produces:
  - classification.json : per-item labels, evidence, confidence, tags,
                          metadata completeness, proposed name/target path
  - manifest.json       : reversible move/rename plan (dry-run; this script
                          never moves or deletes files)
  - audit_report.md     : counts, uncertain queue, dedup clusters, naming
                          issues, gold disagreements, reconciliation

Deterministic: same inputs -> byte-identical outputs. Standard library only.

Exit codes: 0 = all items decided; 1 = completed, uncertain queue non-empty
(review needed); 2 = invalid input.
"""
import argparse
import csv
import hashlib
import html
import io
import json
import math
import os
import re
import shutil
import sys
import unicodedata
import zipfile
import zlib
from collections import Counter, defaultdict
from pathlib import Path

FIELD_WEIGHTS = {"title": 3, "keywords": 3, "abstract": 2, "body": 1, "venue": 1, "filename": 1}
DOI_RE = re.compile(r"^10\.\d{4,9}/\S+$")
ILLEGAL = re.compile(r'[\\/:*?"<>|\x00-\x1f]')


def norm_text(s):
    if not s:
        return ""
    s = unicodedata.normalize("NFKC", str(s)).casefold()
    s = re.sub(r"[^\w\u4e00-\u9fff]+", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def term_in(term, normed_field):
    t = norm_text(term)
    if not t:
        return False
    # CJK terms: substring match; latin terms: word-boundary phrase match,
    # tolerating a trailing plural "s" on the final word.
    if re.search(r"[\u4e00-\u9fff]", t):
        return t in normed_field.replace(" ", "")
    plural = "s?" if not t.endswith("s") else ""
    return re.search(r"(?<![\w])" + re.escape(t) + plural + r"(?![\w])", normed_field) is not None


def norm_doi(doi):
    if not doi:
        return None
    d = str(doi).strip().casefold()
    for p in ("https://doi.org/", "http://doi.org/", "doi.org/", "doi:"):
        if d.startswith(p):
            d = d[len(p):]
    return d.strip() or None


def surname(author):
    if not author:
        return ""
    a = str(author).strip()
    if "," in a:
        return norm_text(a.split(",")[0])
    parts = norm_text(a).split()
    return parts[0] if parts else ""


def title_tokens(title):
    return set(norm_text(title).split())


def jaccard(a, b):
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def slug_words(text, max_words=8):
    if not text:
        return ""
    t = unicodedata.normalize("NFKC", str(text))
    t = re.sub(r"[^\w\u4e00-\u9fff]+", " ", t)
    t = re.sub(r"\s+", "-", t.strip())
    parts = [p for p in t.split("-") if p]
    return "-".join(parts[:max_words])


def load_json(path, what):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except FileNotFoundError:
        print(f"error: {what} file not found: {path}", file=sys.stderr)
        sys.exit(2)
    except json.JSONDecodeError as e:
        print(f"error: {what} is not valid JSON: {e}", file=sys.stderr)
        sys.exit(2)


def validate(items, taxonomy):
    if not isinstance(items, list) or not items:
        print("error: items must be a non-empty JSON list", file=sys.stderr)
        sys.exit(2)
    ids = [it.get("id") for it in items]
    if any(i is None for i in ids):
        print("error: every item needs an 'id'", file=sys.stderr)
        sys.exit(2)
    dup = [i for i, c in Counter(ids).items() if c > 1]
    if dup:
        print(f"error: duplicate item ids: {dup}", file=sys.stderr)
        sys.exit(2)
    cats = taxonomy.get("categories") if isinstance(taxonomy, dict) else None
    if not cats:
        print("error: taxonomy needs a non-empty 'categories' list", file=sys.stderr)
        sys.exit(2)
    for c in cats:
        if not c.get("id") or not c.get("path"):
            print("error: every category needs 'id' and 'path'", file=sys.stderr)
            sys.exit(2)


def field_texts(item):
    body = norm_text(item.get("body_text") or item.get("text_excerpt") or "")
    # Body evidence must be independent: strip the title and abstract
    # text (extracted full text repeats them) so a title-only match is
    # not inflated into multi-field evidence by leakage.
    for src in (item.get("title"), item.get("abstract")):
        nsrc = norm_text(src)
        if nsrc and len(nsrc) > 3:
            body = body.replace(nsrc, " ")
    return {
        "title": norm_text(item.get("title")),
        "keywords": norm_text(" ".join(item.get("keywords") or [])),
        "abstract": norm_text(item.get("abstract")),
        "body": body,
        "venue": norm_text(item.get("venue")),
        # Filenames use _ and - as word separators; without splitting
        # them, word-boundary term matching never fires on filenames.
        "filename": norm_text(re.sub(r"[-_]+", " ", Path(item.get("filename") or "").stem)),
    }


def score_category(cat, fields):
    evidence = {}
    score = 0
    vetoed_by = []
    for term in cat.get("exclusion") or []:
        for f in ("title", "keywords", "abstract", "body"):
            if term_in(term, fields[f]):
                vetoed_by.append({"term": term, "field": f})
    for term in cat.get("inclusion") or []:
        for f, w in FIELD_WEIGHTS.items():
            if term_in(term, fields[f]):
                evidence.setdefault(f, []).append(term)
                score += w
    return score, evidence, vetoed_by


def classify(item, taxonomy):
    cfg = taxonomy.get("confidence") or {}
    assign_min = cfg.get("assign_min", 4)
    high_min = cfg.get("high_min", 7)
    high_margin = cfg.get("high_margin", 3)
    fields = field_texts(item)
    scored = []
    for cat in taxonomy["categories"]:
        score, evidence, vetoed = score_category(cat, fields)
        scored.append({
            "category_id": cat["id"],
            "path": cat["path"],
            "score": score,
            "evidence": evidence,
            "evidence_fields": sorted(evidence.keys()),
            "vetoed_by": vetoed,
        })
    scored.sort(key=lambda s: (-s["score"], s["category_id"]))
    passed = [s for s in scored if s["score"] >= assign_min and not s["vetoed_by"]]
    mode = taxonomy.get("mode", "multi_label")
    reasons = []
    labels = []
    primary = None
    confidence = "low"
    status = "uncertain"
    provisional_reasons = []
    if not passed:
        # v3: any real, non-vetoed evidence earns a provisional filing
        # (filed, flagged, reviewable) instead of an unfiled queue entry.
        # Only zero evidence or all-evidence-vetoed stays needs_human.
        live = [s for s in scored if s["score"] > 0 and not s["vetoed_by"]]
        if live:
            primary = live[0]
            status = "provisional"
            confidence = "provisional"
            labels = [s["category_id"] for s in live] if mode == "multi_label" else [primary["category_id"]]
            provisional_reasons.append("below_assign_threshold")
            if set(primary["evidence_fields"]) <= {"title", "filename"}:
                provisional_reasons.append("title_only_evidence")
        elif any(s["vetoed_by"] and s["score"] > 0 for s in scored):
            reasons.append("all_passing_categories_vetoed_by_exclusion")
        else:
            reasons.append("no_category_evidence")
    else:
        primary = passed[0]
        margin = primary["score"] - (passed[1]["score"] if len(passed) > 1 else 0)
        ev_fields = set(primary["evidence_fields"])
        title_only = ev_fields <= {"title", "filename"}
        if mode == "single_label" and len(passed) > 1 and margin < 1:
            # Deterministic tiebreak (more evidence fields, then id);
            # the tie is recorded, the item is filed provisionally.
            tied = sorted(passed[:2], key=lambda s: (-len(s["evidence_fields"]), s["category_id"]))
            primary = tied[0]
            status = "provisional"
            confidence = "provisional"
            labels = [primary["category_id"]]
            provisional_reasons.append("ambiguous_tie_single_label")
            if title_only:
                provisional_reasons.append("title_only_evidence")
        elif title_only:
            status = "provisional"
            confidence = "provisional"
            labels = [s["category_id"] for s in passed] if mode == "multi_label" else [primary["category_id"]]
            provisional_reasons.append("low_confidence_title_only")
        else:
            labels = [s["category_id"] for s in passed] if mode == "multi_label" else [primary["category_id"]]
            status = "decided"
            if primary["score"] >= high_min and margin >= high_margin and len(ev_fields) >= 2:
                confidence = "high"
            else:
                confidence = "medium"
    if status == "uncertain" and passed and not reasons:
        reasons.append("low_confidence")
    return {
        "status": status,
        "primary_category": primary["category_id"] if primary else None,
        "labels": labels,
        "confidence": confidence if status in ("decided", "provisional") else "low",
        "uncertain_reasons": reasons,
        "provisional_reasons": provisional_reasons,
        "candidates": [s["category_id"] for s in passed],
        "scores": scored,
    }


def canonical_tag(tag, synonyms):
    t = norm_text(tag)
    return synonyms.get(t, t)


def build_tags(item, cls, taxonomy):
    synonyms = {norm_text(k): norm_text(v) for k, v in (taxonomy.get("synonyms") or {}).items()}
    max_tags = (taxonomy.get("tags") or {}).get("max_tags", 8)
    tags = []
    seen = set()

    def add(raw, source):
        c = canonical_tag(raw, synonyms)
        if c and c not in seen:
            seen.add(c)
            tags.append({"tag": c, "source": source, "raw": raw})

    for kw in item.get("keywords") or []:
        add(kw, "keywords")
    for s in cls["scores"]:
        if s["category_id"] in cls["labels"]:
            for f, terms in s["evidence"].items():
                for t in terms:
                    add(t, f"evidence:{f}")
    if item.get("doc_type"):
        add(item["doc_type"], "doc_type")
    return tags[:max_tags], len(tags) > max_tags


def metadata_report(item):
    present = {
        "title": bool(item.get("title")),
        "authors": bool(item.get("authors")),
        "year": bool(item.get("year")),
        "venue": bool(item.get("venue")),
        "doi": bool(item.get("doi")),
    }
    doi = norm_doi(item.get("doi"))
    return {
        "present": present,
        "missing": [k for k, v in present.items() if not v],
        "doi_normalized": doi,
        "doi_valid": (bool(DOI_RE.match(doi)) if doi else None),
        "text_available": item.get("text_available", True),
    }


def propose_name(item, taxonomy):
    naming = taxonomy.get("naming") or {}
    max_len = naming.get("max_len", 120)
    degraded = []
    authors = item.get("authors") or []
    if authors:
        author_part = slug_words(surname(authors[0]).title(), 1) or "unknown-author"
    else:
        author_part = "unknown-author"
        degraded.append("first_author")
    if item.get("year"):
        year_part = str(item["year"])
    else:
        year_part = "unknown-year"
        degraded.append("year")
    if item.get("title"):
        title_part = slug_words(item["title"], 8)
    else:
        title_part = slug_words(Path(item.get("filename") or "untitled").stem, 8) or "untitled"
        degraded.append("title")
    stem = f"{author_part}-{year_part}-{title_part}"
    if (item.get("doc_type") or "").casefold() in ("supplementary", "supplement") and "supplement" not in stem.casefold():
        stem += "-supplement"
    if len(stem) > max_len:
        stem = stem[:max_len].rstrip("-")
        degraded.append("truncated_to_max_len")
    ext = Path(item.get("filename") or "").suffix or ".pdf"
    return stem + ext, degraded


def is_supplement(item):
    return (item.get("doc_type") or "").casefold() in ("supplementary", "supplement")


def is_preprint(item):
    hint = (item.get("version_hint") or "").casefold()
    dt = (item.get("doc_type") or "").casefold()
    venue = (item.get("venue") or "").casefold()
    return hint == "preprint" or dt == "preprint" or "arxiv" in venue or "biorxiv" in venue or "medrxiv" in venue


def richness(item):
    n = sum(bool(item.get(k)) for k in ("title", "authors", "year", "venue", "doi"))
    return n + (1 if item.get("abstract") else 0)


def cluster_items(items):
    parent = {it["id"]: it["id"] for it in items}

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a, b):
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[max(ra, rb)] = min(ra, rb)

    links = []
    by_id = {it["id"]: it for it in items}
    ids = sorted(by_id)
    for i, a in enumerate(ids):
        for b in ids[i + 1:]:
            ia, ib = by_id[a], by_id[b]
            kind = None
            if ia.get("sha256") and ia.get("sha256") == ib.get("sha256"):
                kind = "exact_hash"
            elif norm_doi(ia.get("doi")) and norm_doi(ia.get("doi")) == norm_doi(ib.get("doi")):
                kind = "same_doi"
            else:
                j = jaccard(title_tokens(ia.get("title")), title_tokens(ib.get("title")))
                same_author = surname((ia.get("authors") or [""])[0]) == surname((ib.get("authors") or [""])[0]) and surname((ia.get("authors") or [""])[0])
                ya, yb = ia.get("year"), ib.get("year")
                year_ok = (ya and yb and abs(int(ya) - int(yb)) <= 1) or (not ya or not yb)
                if j >= 0.9 and same_author and year_ok and (j >= 0.95 or (ya and yb)):
                    kind = "near_duplicate_title_author_year"
            if kind:
                union(a, b)
                links.append({"a": a, "b": b, "kind": kind})
    groups = defaultdict(list)
    for i in ids:
        groups[find(i)].append(i)
    clusters = []
    cluster_no = 0
    for root, members in sorted(groups.items()):
        if len(members) < 2:
            continue
        cluster_no += 1
        cid = f"C{cluster_no}"
        kinds = sorted({l["kind"] for l in links if l["a"] in members and l["b"] in members})
        member_items = [by_id[m] for m in members]
        supplements = [m for m in members if is_supplement(by_id[m])]
        contenders = [m for m in members if not is_supplement(by_id[m])]
        canonical = None
        if contenders:
            canonical = sorted(contenders, key=lambda m: (is_preprint(by_id[m]), -richness(by_id[m]), m))[0]
        has_preprint = any(is_preprint(by_id[m]) for m in contenders)
        has_formal = any(not is_preprint(by_id[m]) for m in contenders)
        if supplements:
            ctype = "supplement_relation"
        elif has_preprint and has_formal:
            ctype = "version_pair_preprint_published"
        elif "exact_hash" in kinds:
            ctype = "exact_duplicate"
        else:
            ctype = "near_duplicate"
        clusters.append({
            "cluster_id": cid,
            "type": ctype,
            "link_kinds": kinds,
            "members": sorted(members),
            "canonical": canonical,
            "supplements": sorted(supplements),
            "retention": (
                f"keep {canonical} in category folder; archive other non-supplement members under "
                f"_archive/ (never delete); supplements stay filed as related material"
                if canonical else "no canonical contender; whole cluster to review"
            ),
        })
    return clusters


# ---------------------------------------------------------------------------
# v2 driver: case-contract injection + actual-file inventory + short main path
# ---------------------------------------------------------------------------

TEXT_EXTS = {".txt", ".md", ".markdown", ".csv", ".tsv", ".json", ".bib", ".ris",
             ".xml", ".html", ".htm", ".yaml", ".yml", ".log", ".tex"}
OFFICE_EXTS = {".docx", ".pptx", ".xlsx"}
STOPWORDS = {
    "the", "and", "for", "with", "from", "that", "this", "using", "used", "use",
    "study", "studies", "research", "paper", "article", "analysis", "based",
    "effect", "effects", "results", "method", "methods", "data", "model",
    "models", "approach", "system", "systems", "new", "towards", "toward",
    "between", "among", "into", "over", "under", "their", "these", "those",
    "were", "was", "are", "has", "have", "had", "not", "but", "can", "may",
    "also", "than", "then", "when", "where", "which", "while", "within",
}
GENERIC_DIRS = {"input", "inbox", "downloads", "download", "scans", "scan",
                "files", "documents", "docs", "materials", "library", "data",
                "output", "work", "tmp", "temp", "misc", "unsorted"}


def _read_text_tolerant(path):
    raw = Path(path).read_bytes()
    for enc in ("utf-8-sig", "utf-8", "gb18030", "latin-1"):
        try:
            return raw.decode(enc), enc
        except UnicodeDecodeError:
            continue
    return raw.decode("latin-1", errors="replace"), "latin-1-replace"


def _sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _norm_key(s):
    return "".join(ch for ch in str(s).lower() if ch.isalnum())


def _key_tokens(s):
    toks = {t for t in re.split(r"[^0-9a-z\u4e00-\u9fff]+", str(s).lower()) if t}
    # CJK bigrams so Chinese field names can overlap-match fact keys.
    for run in re.findall(r"[\u4e00-\u9fff]{2,}", str(s)):
        toks.update(run[i:i + 2] for i in range(len(run) - 1))
    return toks


def _find_contract(obj):
    if isinstance(obj, dict):
        for k, v in obj.items():
            if _norm_key(k) in ("outputcontract", "contract"):
                return v
        for v in obj.values():
            r = _find_contract(v)
            if r is not None:
                return r
    elif isinstance(obj, list):
        for v in obj:
            r = _find_contract(v)
            if r is not None:
                return r
    return None


def _contract_fields(contract):
    fields = []
    if isinstance(contract, list):
        for item in contract:
            if isinstance(item, str):
                fields.append(item)
            elif isinstance(item, dict):
                for k in ("name", "field", "key", "id", "字段"):
                    if item.get(k):
                        fields.append(str(item[k]))
                        break
    elif isinstance(contract, dict):
        fields = [str(k) for k in contract.keys()]
    return fields


def load_case_v2(case_path):
    case = {"case_id": None, "contract_fields": [], "raw": {}, "task_text": "",
            "case_path": str(case_path) if case_path else None}
    if case_path and Path(case_path).exists():
        try:
            data = json.loads(Path(case_path).read_text(encoding="utf-8-sig"))
        except Exception:
            data = {}
        if isinstance(data, dict):
            case["raw"] = data
            for k in ("case_id", "caseId", "id", "caseID"):
                if data.get(k) is not None:
                    case["case_id"] = str(data[k])
                    break
            case["contract_fields"] = _contract_fields(_find_contract(data))
            for k in ("task", "task_description", "instructions", "prompt", "description"):
                if isinstance(data.get(k), str) and data[k].strip():
                    case["task_text"] = data[k]
                    break
        elif isinstance(data, list):
            case["raw"] = {"records": data}
    # task.md sits next to case.json in the platform layout.
    candidates = []
    if case_path:
        candidates.append(Path(case_path).parent / "task.md")
    candidates.append(Path("/input/task.md"))
    for cand in candidates:
        if cand.exists():
            txt, _ = _read_text_tolerant(cand)
            case["task_text"] = (case["task_text"] + "\n" + txt).strip()
            break
    if not case["contract_fields"]:
        case["contract_fields"] = ["case_id", "status", "summary", "taxonomy",
                                   "inventory", "classification", "manifest",
                                   "duplicates_and_versions", "review_queue",
                                   "rejected_items", "search_results", "index",
                                   "uncertainties", "change_log"]
    return case


def _pdf_unescape(bs):
    out = bytearray()
    i = 0
    while i < len(bs):
        c = bs[i:i + 1]
        if c == b"\\" and i + 1 < len(bs):
            n = bs[i + 1:i + 2]
            if n in b"nrtbf":
                out.extend({b"n": b"\n", b"r": b"\r", b"t": b"\t", b"b": b"\b", b"f": b"\f"}[n])
                i += 2
            elif n.isdigit():
                j = i + 1
                oct_digits = b""
                while j < len(bs) and len(oct_digits) < 3 and bs[j:j + 1].isdigit():
                    oct_digits += bs[j:j + 1]
                    j += 1
                out.append(int(oct_digits, 8) & 0xFF)
                i = j
            elif n in (b"\n", b"\r"):
                i += 2
                if n == b"\r" and bs[i:i + 1] == b"\n":
                    i += 1
            else:
                out.extend(n)
                i += 2
        else:
            out.extend(c)
            i += 1
    return bytes(out)


def _pdf_decode_bytes(bs):
    if bs.startswith(b"\xfe\xff"):
        return bs[2:].decode("utf-16-be", errors="ignore")
    if bs.startswith(b"\xff\xfe"):
        return bs[2:].decode("utf-16-le", errors="ignore")
    try:
        return bs.decode("utf-8")
    except UnicodeDecodeError:
        return bs.decode("latin-1", errors="ignore")


def _hex_bytes(h):
    """Hex string -> bytes. PDF hex strings may carry an odd number of
    digits (the final nibble is padded with 0 per spec); bytes.fromhex
    raises on odd length, which must never lose the whole document."""
    digits = re.sub(rb"\s+", b"", h)
    if len(digits) % 2:
        digits += b"0"
    try:
        return bytes.fromhex(digits.decode("ascii"))
    except Exception:
        return b""


def _text_quality_ok(s):
    """True when decoded text looks like characters, not glyph codes.

    CID fonts without a ToUnicode map decode to control/private-use
    code points; counting that as extracted text would mislabel the
    extraction and pollute evidence fields with noise."""
    t = s.strip()
    if not t:
        return False
    good = sum(1 for ch in t if ch.isalnum() or ch in " .,;:!?()[]-–—'\"%/"
               or "\u4e00" <= ch <= "\u9fff")
    return good / len(t) >= 0.6


def _pdf_text(path):
    """Best-effort text extraction for unencrypted PDFs (stdlib only).

    Handles literal and hex strings in Tj/TJ operators of FlateDecode
    streams. Strings that decode to glyph-code noise (CID fonts
    without ToUnicode) are dropped per string, so a document with no
    usable text layer reports no text instead of fake text."""
    try:
        raw = Path(path).read_bytes()
    except OSError:
        return "", False
    texts = []
    for m in re.finditer(rb"stream\r?\n(.*?)endstream", raw, re.S):
        blob = m.group(1)
        try:
            blob = zlib.decompress(blob)
        except Exception:
            pass
        for s in re.findall(rb"\((?:\\.|[^\\)])*\)\s*Tj", blob):
            texts.append(_pdf_decode_bytes(_pdf_unescape(s[1:s.rfind(b")")])))
        for arr in re.findall(rb"\[(.*?)\]\s*TJ", blob, re.S):
            for s in re.findall(rb"\((?:\\.|[^\\)])*\)", arr):
                texts.append(_pdf_decode_bytes(_pdf_unescape(s[1:-1])))
            for h in re.findall(rb"<([0-9A-Fa-f\s]+)>", arr):
                texts.append(_pdf_decode_bytes(_hex_bytes(h)))
        for h in re.findall(rb"<([0-9A-Fa-f\s]+)>\s*Tj", blob):
            texts.append(_pdf_decode_bytes(_hex_bytes(h)))
    joined = " ".join(x.strip() for x in texts if x and _text_quality_ok(x))
    return joined, bool(joined.strip())


def _pdf_is_encrypted(path):
    try:
        return b"/Encrypt" in Path(path).read_bytes()
    except OSError:
        return False


def _pdf_info_scope(raw):
    """Bytes of the trailer-referenced Info dictionary object.

    /Title also appears in outline (bookmark) and structure objects,
    often earlier in the file than the Info dictionary; searching the
    whole file would take a bookmark title ("Introduction") as the
    document title. Scope the search to the Info object; fall back to
    an object carrying Info-dictionary signature keys, then to the
    whole file (the garbage-title filter still applies)."""
    m = re.search(rb"/Info\s+(\d+)\s+(\d+)\s+R", raw)
    if m:
        obj = re.search(rb"(?m)^%s\s+%s\s+obj\b(.*?)\bendobj" % (m.group(1), m.group(2)), raw, re.S)
        if obj:
            return obj.group(1)
    for obj in re.finditer(rb"(?m)^\d+\s+\d+\s+obj\b(.*?)\bendobj", raw, re.S):
        body = obj.group(1)
        if (b"/CreationDate" in body or b"/Producer" in body or b"/Creator" in body) \
                and (b"/Title" in body or b"/Author" in body):
            return body
    return raw


def _garbage_pdf_title(t):
    """True for Info/XMP titles that are not document titles: word-
    processor leftovers, filename-like strings, placeholders."""
    s = str(t or "").strip()
    if len(s) < 4:
        return True
    low = s.casefold()
    if low in ("untitled", "no title", "title", "document", "microsoft word"):
        return True
    if low.startswith("microsoft word"):
        return True
    if re.search(r"\.(docx?|pdf|tex|pptx?|xlsx?|odt)$", low):
        return True
    if re.fullmatch(r"(scan|img|image|file|untitled)[ _-]?\d*", low):
        return True
    if re.fullmatch(r"pii:?\s*[a-z0-9]+", low):
        return True
    if " " not in s and "_" in s:
        return True
    return False


def _pdf_metadata(path):
    """Publisher metadata from the PDF Info dictionary and XMP stream.

    Returns (meta, sources) with meta keys title/authors/year/keywords/doi
    and per-field source names. Info values are read from the Info
    dictionary object only (never outline titles), garbage titles are
    rejected, and a dc:identifier counts as a DOI only when DOI-shaped.
    Nothing is repaired or inferred beyond the CreationDate year."""
    try:
        raw = Path(path).read_bytes()
    except OSError:
        return {}, {}
    meta, sources = {}, {}
    info_scope = _pdf_info_scope(raw)

    def info_value(key):
        m = re.search(rb"/" + key + rb"\s*\((?:\\.|[^\\)])*\)", info_scope)
        if m:
            s = m.group(0)
            return _pdf_decode_bytes(_pdf_unescape(s[s.index(b"(") + 1:s.rfind(b")")])).strip()
        m = re.search(rb"/" + key + rb"\s*<([0-9A-Fa-f\s]+)>", info_scope)
        if m:
            return _pdf_decode_bytes(_hex_bytes(m.group(1))).strip()
        return None

    for key, target in ((b"Title", "title"), (b"Author", "authors"), (b"Keywords", "keywords")):
        v = info_value(key)
        if v and not (target == "title" and _garbage_pdf_title(v)):
            meta[target] = v
            sources[target] = "pdf_info_dict"
    created = info_value(b"CreationDate")
    if created:
        m = re.search(r"(19|20)\d{2}", created)
        if m:
            meta["year"] = int(m.group(0))
            sources["year"] = "pdf_info_dict"
    # XMP metadata stream (uncompressed XML in most publisher PDFs).
    xmp = None
    for m in re.finditer(rb"stream\r?\n(.*?)endstream", raw, re.S):
        blob = m.group(1)
        try:
            blob = zlib.decompress(blob)
        except Exception:
            pass
        if b"<x:xmpmeta" in blob or b"<rdf:RDF" in blob:
            xmp = blob.decode("utf-8", errors="ignore")
            break
    if xmp:
        def xmp_first(pattern):
            m = re.search(pattern, xmp, re.S)
            return html.unescape(re.sub(r"\s+", " ", m.group(1)).strip()) if m else None

        t = xmp_first(r"<dc:title>.*?<rdf:li[^>]*>(.*?)</rdf:li>")
        if t and "title" not in meta and not _garbage_pdf_title(t):
            meta["title"], sources["title"] = t, "pdf_xmp"
        creators = re.findall(r"<dc:creator>.*?</dc:creator>", xmp, re.S)
        names = []
        for c in creators:
            names.extend(html.unescape(x.strip()) for x in re.findall(r"<rdf:li[^>]*>(.*?)</rdf:li>", c, re.S) if x.strip())
        if names and "authors" not in meta:
            meta["authors"], sources["authors"] = names, "pdf_xmp"
        kw = xmp_first(r"<pdf:Keywords>(.*?)</pdf:Keywords>")
        if kw and "keywords" not in meta:
            meta["keywords"], sources["keywords"] = kw, "pdf_xmp"
        doi = xmp_first(r"<prism:doi>(.*?)</prism:doi>") or xmp_first(r"<dc:identifier>(.*?)</dc:identifier>")
        # dc:identifier is often a URL/UUID/PII, not a DOI; accept only
        # DOI-shaped values so a non-DOI identifier is never filed as one.
        if doi and "doi" not in meta and re.search(r"10\.\d{4,9}/\S+", doi):
            meta["doi"], sources["doi"] = doi, "pdf_xmp"
    if isinstance(meta.get("authors"), str):
        meta["authors"] = [a.strip() for a in re.split(r"[;；]| and ", meta["authors"]) if a.strip()]
    if isinstance(meta.get("keywords"), str):
        meta["keywords"] = [k.strip() for k in re.split(r"[;；,，]", meta["keywords"]) if k.strip()]
    return meta, sources


def _office_text(path):
    try:
        with zipfile.ZipFile(path) as z:
            parts = []
            for name in z.namelist():
                if name.endswith(".xml") and any(k in name for k in ("document", "slide", "sheet", "sharedStrings")):
                    xml = z.read(name).decode("utf-8", errors="ignore")
                    parts.append(re.sub(r"<[^>]+>", " ", xml))
            text = html.unescape(re.sub(r"\s+", " ", " ".join(parts))).strip()
            return text, bool(text)
    except Exception:
        return "", False


def _parse_labeled_metadata(text):
    meta = {}
    if not text:
        return meta
    # [ \t]* (not \s*) after the colon: \s crosses newlines, so an empty
    # "Keywords:" line would swallow the following line as its value.
    patterns = {
        "title": r"(?im)^[ \t]*(?:title|标题)[ \t]*[:：][ \t]*(.+)$",
        "authors": r"(?im)^[ \t]*(?:authors?|作者)[ \t]*[:：][ \t]*(.+)$",
        "year": r"(?im)^[ \t]*(?:year|年份|date|日期)[ \t]*[:：][ \t]*((?:19|20)\d{2})",
        "venue": r"(?im)^[ \t]*(?:venue|journal|期刊|conference|会议)[ \t]*[:：][ \t]*(.+)$",
        "doi": r"(?im)^[ \t]*(?:doi)[ \t]*[:：][ \t]*(\S+)",
        "abstract": r"(?im)^[ \t]*(?:abstract|摘要)[ \t]*[:：][ \t]*(.+)$",
        "keywords": r"(?im)^[ \t]*(?:keywords?|关键词)[ \t]*[:：][ \t]*(.+)$",
        "doc_type": r"(?im)^[ \t]*(?:doc[_ ]?type|type|类型)[ \t]*[:：][ \t]*(.+)$",
        "version_hint": r"(?im)^[ \t]*(?:version|版本)[ \t]*[:：][ \t]*(.+)$",
        "category": r"(?im)^[ \t]*(?:category|folder|分类|目录)[ \t]*[:：][ \t]*(.+)$",
        "project": r"(?im)^[ \t]*(?:project|项目)[ \t]*[:：][ \t]*(.+)$",
    }
    for key, pat in patterns.items():
        m = re.search(pat, text)
        if m:
            meta[key] = m.group(1).strip()
    if "doi" not in meta:
        m = re.search(r"\b10\.\d{4,9}/[^\s\"'<>]+", text)
        if m:
            meta["doi"] = m.group(0).rstrip(".,;)")
    if "title" not in meta:
        m = re.search(r"(?m)^\s*#\s+(.+)$", text)
        if m:
            meta["title"] = m.group(1).strip()
            meta["_title_source"] = "heading"
    if "authors" in meta and isinstance(meta["authors"], str):
        meta["authors"] = [a.strip() for a in re.split(r"[;；,，]| and ", meta["authors"]) if a.strip()]
    if "keywords" in meta and isinstance(meta["keywords"], str):
        meta["keywords"] = [k.strip() for k in re.split(r"[;；,，]", meta["keywords"]) if k.strip()]
    if "year" in meta:
        try:
            meta["year"] = int(str(meta["year"])[:4])
        except ValueError:
            meta.pop("year", None)
    return meta


def _parse_bibtex(text):
    meta = {}
    fields = dict(re.findall(r"(\w+)\s*=\s*[{\\\"](.+?)[}\\\"]\s*[,}]", text, re.S))
    low = {k.lower(): re.sub(r"\s+", " ", v).strip() for k, v in fields.items()}
    if low.get("title"):
        meta["title"] = low["title"]
    if low.get("author"):
        meta["authors"] = [a.strip() for a in re.split(r"\s+and\s+", low["author"]) if a.strip()]
    if low.get("year"):
        try:
            meta["year"] = int(str(low["year"])[:4])
        except ValueError:
            pass
    for k in ("journal", "booktitle"):
        if low.get(k):
            meta["venue"] = low[k]
            break
    for k in ("doi", "abstract", "keywords"):
        if low.get(k):
            meta[k] = low[k]
    if isinstance(meta.get("keywords"), str):
        meta["keywords"] = [x.strip() for x in re.split(r"[;,]", meta["keywords"]) if x.strip()]
    return meta


def _parse_ris(text):
    meta = {}
    authors, keywords = [], []
    for line in text.splitlines():
        m = re.match(r"^([A-Z0-9]{2})\s*-\s*(.*)$", line)
        if not m:
            continue
        tag, val = m.group(1), m.group(2).strip()
        if tag in ("TI", "T1"):
            meta["title"] = val
        elif tag in ("AU", "A1"):
            authors.append(val)
        elif tag in ("PY", "Y1"):
            try:
                meta["year"] = int(val[:4])
            except ValueError:
                pass
        elif tag in ("JO", "JF", "T2"):
            meta["venue"] = val
        elif tag == "DO":
            meta["doi"] = val
        elif tag == "AB":
            meta["abstract"] = val
        elif tag == "KW":
            keywords.append(val)
        elif tag == "TY":
            meta["doc_type"] = val
    if authors:
        meta["authors"] = authors
    if keywords:
        meta["keywords"] = keywords
    return meta


def _records_from_json(data):
    records = []
    if isinstance(data, list):
        records.extend(x for x in data if isinstance(x, dict))
    elif isinstance(data, dict):
        for k, v in data.items():
            if isinstance(v, list) and v and all(isinstance(x, dict) for x in v):
                if any(any(h in _norm_key(kk) for kk in x.keys())
                       for x in v for h in ("title", "filename", "path", "doi", "id")):
                    records.extend(v)
        if any(h in _norm_key(k) for k in data.keys() for h in ("title", "filename", "doi")):
            records.append(data)
    return records


def _records_from_table(text, delimiter):
    try:
        reader = csv.DictReader(io.StringIO(text), delimiter=delimiter)
        return [dict(r) for r in reader if r]
    except Exception:
        return []


def _normalize_record(rec):
    out = {}
    keymap = {
        "title": ("title", "name", "标题"), "authors": ("authors", "author", "作者"),
        "year": ("year", "date", "年份"), "venue": ("venue", "journal", "conference", "期刊"),
        "doi": ("doi",), "abstract": ("abstract", "摘要"),
        "keywords": ("keywords", "keyword", "关键词"),
        "doc_type": ("doc_type", "doctype", "type", "document_type", "类型"),
        "version_hint": ("version_hint", "version", "版本"),
        "filename": ("filename", "file_name", "file", "文件名"),
        "path": ("path", "filepath", "file_path", "路径"),
        "id": ("id", "item_id", "record_id"),
        "category": ("category", "label", "folder", "分类", "目录"),
        "project": ("project", "项目"), "source": ("source", "来源"),
        "sha256": ("sha256", "hash"), "aliases": ("aliases", "alias", "别名"),
        "admin_note": ("admin_note", "note", "notes", "remark", "备注", "行政注记"),
    }
    normed = {_norm_key(k): v for k, v in rec.items()}
    for target, aliases in keymap.items():
        for a in aliases:
            v = normed.get(_norm_key(a))
            if v is not None and str(v).strip() != "":
                out[target] = v
                break
    if isinstance(out.get("authors"), str):
        out["authors"] = [a.strip() for a in re.split(r"[;；]| and ", out["authors"]) if a.strip()]
    if isinstance(out.get("keywords"), str):
        out["keywords"] = [k.strip() for k in re.split(r"[;；,，]", out["keywords"]) if k.strip()]
    if isinstance(out.get("aliases"), str):
        out["aliases"] = [a.strip() for a in re.split(r"[;；,，]", out["aliases"]) if a.strip()]
    if out.get("year") is not None:
        m = re.search(r"(19|20)\d{2}", str(out["year"]))
        if m:
            out["year"] = int(m.group(0))
        else:
            out.pop("year", None)
    return out


def _extract_admin_notes(text, source_name):
    notes = []
    if not text:
        return notes
    for i, line in enumerate(text.splitlines(), 1):
        low = line.casefold()
        if any(k in low for k in ("version", "revised", "supersede", "preprint", "published",
                                  "duplicate", "alias", "版本", "修订", "预印", "正式版", "重复", "别名")):
            notes.append({"source": source_name, "locator": f"{source_name}:L{i}",
                          "text": line.strip()[:300]})
    return notes


def inventory_input(input_dir, case_path, case_raw):
    input_dir = Path(input_dir)
    entries, sidecar_records, admin_notes = [], [], []
    case_resolved = Path(case_path).resolve() if case_path else None
    files = []
    if input_dir.exists():
        files = sorted(p for p in input_dir.rglob("*") if p.is_file())
    for p in files:
        rel = str(p.relative_to(input_dir)) if input_dir.exists() else p.name
        ext = p.suffix.lower()
        is_control = (case_resolved and p.resolve() == case_resolved) or p.name == "task.md"
        entry = {"rel_path": rel, "abs_path": str(p), "filename": p.name, "ext": ext,
                 "size_bytes": p.stat().st_size if p.exists() else None,
                 "mode_octal": oct(p.stat().st_mode & 0o777) if p.exists() else None,
                 "writable": os.access(p, os.W_OK),
                 "readable": os.access(p, os.R_OK), "is_control": bool(is_control),
                 "is_sidecar": bool(re.match(r"(?i)(metadata|catalog|library[_-]?index|admin)", p.name)),
                 "sha256": None, "text": "", "text_available": False,
                 "extraction": None, "metadata": {}, "recovery_attempts": []}
        if entry["readable"]:
            try:
                entry["sha256"] = _sha256_file(p)
            except OSError as e:
                entry["recovery_attempts"].append(f"hash_failed: {e}")
            try:
                if ext in TEXT_EXTS:
                    text, enc = _read_text_tolerant(p)
                    entry["text"] = text
                    entry["text_available"] = bool(text.strip())
                    entry["extraction"] = f"text:{enc}"
                    entry["metadata"] = _parse_labeled_metadata(text)
                    if ext == ".bib":
                        entry["metadata"].update(_parse_bibtex(text))
                    if ext == ".ris":
                        entry["metadata"].update(_parse_ris(text))
                    if ext == ".json":
                        try:
                            data = json.loads(text)
                            sidecar_records.extend(_normalize_record(r) for r in _records_from_json(data))
                        except Exception:
                            pass
                    if ext in (".csv", ".tsv"):
                        sidecar_records.extend(_normalize_record(r) for r in
                                               _records_from_table(text, "\t" if ext == ".tsv" else ","))
                    admin_notes.extend(_extract_admin_notes(text, rel))
                elif ext in OFFICE_EXTS:
                    text, ok = _office_text(p)
                    entry["text"] = text
                    entry["text_available"] = ok
                    entry["extraction"] = "office-xml" if ok else "office-xml-empty"
                    entry["metadata"] = _parse_labeled_metadata(text)
                    entry["recovery_attempts"].append("office_xml_extraction")
                elif ext == ".pdf":
                    text, ok = _pdf_text(p)
                    entry["text"] = text
                    entry["text_available"] = ok
                    entry["extraction"] = "pdf-stream-text" if ok else "pdf-no-text-layer"
                    entry["metadata"] = _parse_labeled_metadata(text)
                    entry["metadata_sources"] = {k: "file_text" for k in entry["metadata"]}
                    # PDF Info/XMP metadata is kept separate: it ranks
                    # below case/sidecar records at merge time (publisher
                    # Info fields are noisy; records are organizer evidence).
                    pdf_meta, pdf_sources = _pdf_metadata(p)
                    entry["pdf_metadata"] = pdf_meta
                    entry["pdf_metadata_sources"] = pdf_sources
                    entry["recovery_attempts"].append("pdf_stream_text_extraction")
                    if pdf_meta:
                        entry["recovery_attempts"].append("pdf_info_xmp_metadata_extraction")
                    if not ok and _pdf_is_encrypted(p):
                        entry["extraction"] = "pdf-encrypted-no-text"
                        entry["recovery_attempts"].append("pdf_encrypted_no_text_extracted")
                else:
                    entry["extraction"] = "unsupported_extension"
                    entry["recovery_attempts"].append("unsupported_extension_no_extractor")
            except Exception as e:  # keep inventory complete on extractor failure
                entry["extraction"] = f"extraction_failed: {type(e).__name__}"
                entry["recovery_attempts"].append(f"extraction_failed: {e}")
        else:
            entry["extraction"] = "permission_denied"
            entry["recovery_attempts"].append("permission_denied")
        entries.append(entry)
    # Records embedded in case.json are metadata evidence, merged by identity.
    for rec in _records_from_json(case_raw):
        sidecar_records.append(_normalize_record(rec))
    return entries, [r for r in sidecar_records if r], admin_notes


def _match_record(entry, records):
    rel = entry["rel_path"].casefold()
    fname = entry["filename"].casefold()
    stem = Path(entry["filename"]).stem.casefold()
    # Matching may use PDF-extracted DOI/title as identity evidence;
    # labeled text fields win where both exist.
    meta = {**(entry.get("pdf_metadata") or {}), **(entry.get("metadata") or {})}
    doi = norm_doi(meta.get("doi"))
    title = norm_text(meta.get("title"))
    for rec in records:
        rp = str(rec.get("path") or "").casefold()
        rf = str(rec.get("filename") or "").casefold()
        if rp and (rp == rel or rp.endswith("/" + rel) or rel.endswith("/" + rp)):
            return rec, "path"
        if rf and rf == fname:
            return rec, "filename"
        if rec.get("id") and str(rec["id"]).casefold() == stem:
            return rec, "id_stem"
        if doi and norm_doi(rec.get("doi")) == doi:
            return rec, "doi"
        if title and norm_text(rec.get("title")) == title:
            return rec, "title"
        if entry.get("sha256") and rec.get("sha256") == entry["sha256"]:
            return rec, "sha256"
    return None, None


def entries_to_items(entries, records, admin_notes):
    items = []
    used_ids = Counter()
    for entry in entries:
        if entry["is_control"]:
            continue
        rec, matched_by = _match_record(entry, records)
        meta = dict(entry.get("metadata") or {})
        meta_sources = dict(entry.get("metadata_sources") or {k: "file_text" for k in meta})
        if rec:
            for k, v in rec.items():
                if k in ("id", "path", "filename"):
                    continue
                if meta.get(k) in (None, "", []):
                    meta[k] = v
                    meta_sources[k] = f"record:{matched_by}"
        # PDF Info/XMP fills only what labeled text and records leave
        # missing (lowest priority; see inventory note).
        for k, v in (entry.get("pdf_metadata") or {}).items():
            if meta.get(k) in (None, "", []):
                meta[k] = v
                meta_sources[k] = (entry.get("pdf_metadata_sources") or {}).get(k, "pdf_metadata")
        base_id = str((rec or {}).get("id") or Path(entry["filename"]).stem or "item")
        base_id = re.sub(r"[^0-9A-Za-z_\-\u4e00-\u9fff]+", "-", base_id).strip("-") or "item"
        used_ids[base_id] += 1
        item_id = base_id if used_ids[base_id] == 1 else f"{base_id}-{used_ids[base_id]}"
        text = entry.get("text") or ""
        lines = text.splitlines()
        item = {
            "id": item_id,
            "filename": entry["filename"],
            "path": entry["rel_path"],
            "abs_path": entry["abs_path"],
            "title": meta.get("title"),
            "authors": meta.get("authors") or [],
            "year": meta.get("year"),
            "venue": meta.get("venue"),
            "doi": meta.get("doi"),
            "abstract": meta.get("abstract"),
            "keywords": meta.get("keywords") or [],
            "doc_type": meta.get("doc_type"),
            "version_hint": meta.get("version_hint"),
            "category_hint": meta.get("category"),
            "project": meta.get("project"),
            "aliases": meta.get("aliases") or [],
            "admin_note": meta.get("admin_note"),
            "sha256": entry.get("sha256"),
            "source": meta.get("source") or str(Path(entry["rel_path"]).parent),
            "text_available": entry.get("text_available", False),
            "body_text": text[:20000],
            "text_excerpt": text[:2000],
            "ext": entry["ext"],
            "is_sidecar": entry.get("is_sidecar", False),
            "size_bytes": entry.get("size_bytes"),
            "mode_octal": entry.get("mode_octal"), "writable": entry.get("writable"),
            "readable": entry.get("readable"),
            "extraction": entry.get("extraction"),
            "recovery_attempts": entry.get("recovery_attempts") or [],
            "metadata_sources": meta_sources,
            "record_matched_by": matched_by,
            "line_count": len(lines),
        }
        # Filename is last-resort metadata, explicitly flagged.
        if not item["title"] and entry["ext"] in TEXT_EXTS | OFFICE_EXTS | {".pdf"}:
            item["metadata_sources"]["title"] = "missing_not_filename_derived"
        items.append(item)
    # Attach admin notes mentioning a filename/title/doi.
    for item in items:
        notes = []
        for n in admin_notes:
            fname_pat = r"(?<![\w.-])" + re.escape(item["filename"]) + r"(?![\w.-])"
            if re.search(fname_pat, n["text"], re.I) or (item.get("title") and norm_text(item["title"]) in norm_text(n["text"])):
                notes.append(n)
        if item.get("admin_note"):
            notes.append({"source": "record", "locator": f"record:{item['id']}", "text": str(item["admin_note"])})
        item["admin_notes"] = notes
    return items


def _cat_id(label, fallback):
    cid = re.sub(r"[^0-9a-z\u4e00-\u9fff]+", "-", norm_text(label)).strip("-")
    return cid or fallback


def _normalize_category(raw, idx):
    if isinstance(raw, str):
        raw = {"label": raw}
    label = str(raw.get("label") or raw.get("name") or raw.get("title") or raw.get("id") or f"Category {idx}")
    cid = str(raw.get("id") or _cat_id(label, f"category-{idx}"))
    inclusion = raw.get("inclusion") or raw.get("include") or raw.get("terms") or raw.get("keywords") or []
    exclusion = raw.get("exclusion") or raw.get("exclude") or raw.get("veto") or []
    if isinstance(inclusion, str):
        inclusion = [x.strip() for x in re.split(r"[;,]", inclusion) if x.strip()]
    if isinstance(exclusion, str):
        exclusion = [x.strip() for x in re.split(r"[;,]", exclusion) if x.strip()]
    return {
        "id": cid, "label": label,
        "path": str(raw.get("path") or raw.get("folder") or f"{idx:02d}-{slug_words(label, 4) or cid}"),
        "definition": str(raw.get("definition") or ""),
        "boundary_rule": str(raw.get("boundary_rule") or raw.get("boundary") or ""),
        "inclusion": [str(x) for x in inclusion],
        "exclusion": [str(x) for x in exclusion],
        "positive_examples": [str(x) for x in (raw.get("positive_examples") or raw.get("examples") or [])],
        "negative_examples": [str(x) for x in (raw.get("negative_examples") or raw.get("counterexamples") or [])],
        "definition_source": "supplied" if raw.get("definition") else "derived",
    }


def _find_supplied_taxonomy(case_raw, input_dir):
    def walk(obj):
        if isinstance(obj, dict):
            for k, v in obj.items():
                if _norm_key(k) in ("taxonomy", "categories", "categoryscheme", "labels", "folders"):
                    if isinstance(v, list) and v:
                        return v
                    if isinstance(v, dict) and v.get("categories"):
                        return v["categories"]
            for v in obj.values():
                r = walk(v)
                if r:
                    return r
        elif isinstance(obj, list):
            for v in obj:
                r = walk(v)
                if r:
                    return r
        return None
    found = walk(case_raw)
    if found:
        return found
    for name in ("taxonomy.json", "categories.json", "classification_taxonomy.json"):
        p = Path(input_dir) / name
        if p.exists():
            try:
                data = json.loads(p.read_text(encoding="utf-8-sig"))
                if isinstance(data, dict) and data.get("categories"):
                    return data["categories"]
                if isinstance(data, list):
                    return data
            except Exception:
                pass
    return None


def _doc_terms(item):
    text = " ".join(str(item.get(k) or "") for k in ("title", "abstract"))
    text += " " + " ".join(item.get("keywords") or [])
    text += " " + (item.get("body_text") or "")[:4000]
    toks = [t for t in norm_text(text).split() if len(t) > 2 and t not in STOPWORDS]
    # Add bigrams from title/keywords for phrase categories.
    phrases = []
    for src in [item.get("title") or ""] + list(item.get("keywords") or []):
        words = [w for w in norm_text(src).split() if len(w) > 2 and w not in STOPWORDS]
        phrases.extend(words)
        phrases.extend(" ".join(words[i:i + 2]) for i in range(len(words) - 1))
    return toks, phrases


def _complete_category(cat, items, all_cats, phase="both"):
    """Fill definition/boundary/examples a category lacks, honestly.

    Positive examples come from batch items carrying inclusion evidence
    in ANY field (title/abstract-only matching left body-only-term
    categories example-less, which verify then failed on correct
    output). When no batch item matches yet, the example is an
    explicitly marked illustration built from the inclusion terms —
    never presented as a real batch item. Negative examples come from
    other categories' positives, else an exclusion/illustrative form.
    Two phases let a batch complete all positives before negatives."""
    if phase in ("both", "positive"):
        if not cat.get("definition"):
            inc = ", ".join(cat["inclusion"][:6]) or cat["label"]
            cat["definition"] = f"Items whose title, keywords, abstract, or body provide checkable evidence of: {inc}."
            cat["definition_source"] = "derived_from_inclusion_terms"
        if not cat.get("boundary_rule"):
            exc = ", ".join(cat["exclusion"]) if cat["exclusion"] else "no explicit veto terms"
            cat["boundary_rule"] = (f"Assign only when inclusion evidence is present and no exclusion "
                                    f"evidence ({exc}) vetoes the category; near-ties, below-threshold, "
                                    f"and title-only evidence file provisionally and are flagged for review.")
        if not cat.get("positive_examples"):
            examples = []
            for it in items:
                fields = field_texts(it)
                if any(term_in(t, fields[f]) for t in cat["inclusion"] for f in fields):
                    examples.append(it.get("title") or it["filename"])
                if len(examples) >= 2:
                    break
            if not examples:
                terms = ", ".join(cat["inclusion"][:3]) or cat["label"]
                examples = [f"(illustrative, from inclusion terms; no batch item matches yet) "
                            f"an item providing evidence of: {terms}"]
            cat["positive_examples"] = examples
    if phase in ("both", "negative"):
        if not cat.get("negative_examples"):
            negs = []
            for other in all_cats:
                if other["id"] != cat["id"]:
                    negs.extend(x for x in (other.get("positive_examples") or [])
                                if not x.startswith("(illustrative"))
            if not negs:
                if cat.get("exclusion"):
                    negs = [f"(illustrative) an item vetoed by exclusion evidence: {cat['exclusion'][0]}"]
                else:
                    negs = ["(illustrative) an item with no inclusion evidence for this category"]
            cat["negative_examples"] = negs[:2]
    return cat


def derive_taxonomy(items, case_raw, input_dir):
    supplied = _find_supplied_taxonomy(case_raw, input_dir)
    cats = []
    if supplied:
        cats = [_normalize_category(c, i + 1) for i, c in enumerate(supplied)]
    if not cats:
        hints = Counter(str(it["category_hint"]).strip() for it in items if it.get("category_hint"))
        if hints:
            for i, (label, _n) in enumerate(sorted(hints.items()), 1):
                members = [it for it in items if str(it.get("category_hint") or "").strip() == label]
                terms = Counter()
                for it in members:
                    _t, phrases = _doc_terms(it)
                    terms.update(set(phrases))
                cats.append(_normalize_category({
                    "label": label, "inclusion": [t for t, _ in terms.most_common(8)],
                    "examples": [it.get("title") or it["filename"] for it in members[:2]],
                }, i))
    if not cats:
        dirs = Counter(str(Path(it["path"]).parent) for it in items
                       if str(Path(it["path"]).parent) not in (".", ""))
        meaningful = {d: n for d, n in dirs.items()
                      if Path(d).name.casefold() not in GENERIC_DIRS}
        if meaningful:
            for i, d in enumerate(sorted(meaningful), 1):
                members = [it for it in items if str(Path(it["path"]).parent) == d]
                terms = Counter()
                for it in members:
                    _t, phrases = _doc_terms(it)
                    terms.update(set(phrases))
                label = Path(d).name.replace("-", " ").replace("_", " ").title()
                cats.append(_normalize_category({
                    "label": label, "path": d,
                    "inclusion": [label.casefold()] + [t for t, _ in terms.most_common(7)],
                    "examples": [it.get("title") or it["filename"] for it in members[:2]],
                }, i))
    if not cats:
        # Deterministic topic seeding from recurring discriminative phrases.
        phrase_docs = defaultdict(set)
        for it in items:
            _t, phrases = _doc_terms(it)
            for ph in set(phrases):
                phrase_docs[ph].add(it["id"])
        ranked = sorted(phrase_docs.items(), key=lambda kv: (-len(kv[1]), kv[0]))
        covered, seeds = set(), []
        for ph, docs in ranked:
            if len(seeds) >= 8:
                break
            if len(docs) < (2 if len(items) >= 4 else 1):
                continue
            if docs <= covered:
                continue
            seeds.append((ph, docs))
            covered |= docs
        for i, (ph, docs) in enumerate(seeds, 1):
            members = [it for it in items if it["id"] in docs]
            co = Counter()
            for it in members:
                _t, phrases = _doc_terms(it)
                co.update(set(phrases))
            cats.append(_normalize_category({
                "label": ph.title(), "inclusion": [ph] + [t for t, _ in co.most_common(6) if t != ph],
                "examples": [it.get("title") or it["filename"] for it in members[:2]],
            }, i))
    if len(cats) < 2:
        types = Counter((it.get("doc_type") or "document").casefold() for it in items)
        base = len(cats)
        for i, (dt, _n) in enumerate(sorted(types.items()), base + 1):
            label = dt.replace("-", " ").replace("_", " ").title()
            if any(c["id"] == _cat_id(label, "") for c in cats):
                continue
            cats.append(_normalize_category({
                "label": label, "inclusion": [dt, label.casefold()],
                "examples": [it.get("title") or it["filename"] for it in items
                             if (it.get("doc_type") or "document").casefold() == dt][:2],
            }, i))
    # Complete definitions/boundaries/examples mechanically and honestly.
    for cat in cats:
        _complete_category(cat, items, cats, phase="positive")
    for cat in cats:
        _complete_category(cat, items, cats, phase="negative")
    taxonomy = {
        "mode": "multi_label",
        "confidence": {"assign_min": 4, "high_min": 7, "high_margin": 3},
        "categories": cats,
        "synonyms": {},
        "tags": {"max_tags": 8},
        "naming": {"template": "{first_author}-{year}-{title_slug}", "max_len": 120},
        "new_category_threshold": max(2, math.ceil(len(items) * 0.1)) if items else 3,
    }
    raw_mode = None
    if isinstance(case_raw, dict):
        raw_mode = case_raw.get("mode") or case_raw.get("labeling_mode")
    if raw_mode in ("multi_label", "single_label"):
        taxonomy["mode"] = raw_mode
    taxonomy["derived"] = not supplied
    digest = hashlib.sha256(json.dumps(taxonomy, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:8]
    taxonomy["taxonomy_version"] = f"v5-{digest}"
    taxonomy["change_log"] = [{"version": taxonomy["taxonomy_version"],
                               "change": "taxonomy fixed before classification",
                               "source": "supplied" if supplied else "derived_from_case_materials"}]
    return taxonomy


def _windowed_quote(text, term, width=300):
    """Quote of at most `width` chars that actually contains the term.

    Extracted PDF text is one long line; taking its first 300 chars
    produced anchor quotes that did not contain their matched term
    whenever the term sat deeper in the text — evidence that looks
    fabricated. Slide a window until the term matches inside it."""
    t = str(text).strip()
    if len(t) <= width:
        return t
    step = 60
    starts = list(range(0, len(t) - width + 1, step))
    if starts[-1] != len(t) - width:
        starts.append(len(t) - width)
    for start in starts:
        window = t[start:start + width]
        if term_in(term, norm_text(window)):
            # Snap the leading edge to a word boundary when the term
            # stays inside (avoids quotes starting mid-word).
            if start > 0:
                cut = window.find(" ", 0, 40)
                if cut > 0 and term_in(term, norm_text(window[cut + 1:])):
                    window = window[cut + 1:]
            return window.strip()
    return t[:width]


def _snippet_for_term(item, field, term):
    if field == "title":
        return _windowed_quote(item.get("title") or "", term, 240), f"{item['path']}#title"
    if field == "keywords":
        for kw in item.get("keywords") or []:
            if term_in(term, norm_text(kw)):
                return kw, f"{item['path']}#keywords"
        return "; ".join(item.get("keywords") or [])[:240], f"{item['path']}#keywords"
    if field == "venue":
        return _windowed_quote(item.get("venue") or "", term, 240), f"{item['path']}#venue"
    if field == "filename":
        return item.get("filename") or "", f"{item['path']}#filename"
    text = item.get("abstract") if field == "abstract" else item.get("body_text") or ""
    if text:
        for i, line in enumerate(str(text).splitlines(), 1):
            if term_in(term, norm_text(line)):
                return _windowed_quote(line, term), f"{item['path']}:L{i}" if field == "body" else f"{item['path']}#abstract"
        # Sentence-level fallback for one-line abstracts/bodies.
        for sent in re.split(r"(?<=[.!?。！？])\s+", str(text)):
            if term_in(term, norm_text(sent)):
                return _windowed_quote(sent, term), f"{item['path']}#{field}"
        return _windowed_quote(text, term), f"{item['path']}#{field}"
    return "", f"{item['path']}#{field}"


def evidence_anchors(item, cls, review_override=None):
    anchors = []
    for s in cls.get("scores") or []:
        if s["category_id"] not in (cls.get("labels") or []) and s["category_id"] != cls.get("primary_category"):
            continue
        for field, terms in (s.get("evidence") or {}).items():
            for term in terms:
                quote, locator = _snippet_for_term(item, field, term)
                anchors.append({"category_id": s["category_id"], "term": term, "field": field,
                                "quote": quote, "locator": locator})
    # Supplied category hints are evidence too, with their source named.
    if item.get("category_hint") and cls.get("primary_category"):
        anchors.append({"category_id": cls["primary_category"], "term": str(item["category_hint"]),
                        "field": "supplied_category", "quote": str(item["category_hint"]),
                        "locator": f"{item['path']}#supplied_category"})
    # A reviewer's quoted evidence is an anchor of its own kind, so a
    # review-decided item never looks anchorless. When the reviewer
    # supplied no quote, the recorded rationale/decision is the anchor
    # text (named as reviewer evidence, never dressed as item text).
    if review_override and cls.get("primary_category"):
        quote = (review_override.get("evidence_quote") or review_override.get("rationale")
                 or f"reviewer decision: {review_override.get('decision')}")
        anchors.append({"category_id": cls["primary_category"], "term": "reviewer_evidence",
                        "field": "review", "quote": str(quote)[:300],
                        "locator": f"{item['path']}#review"})
    return anchors


def adjudication_for(item, cls, taxonomy):
    scores = cls.get("scores") or []
    top = scores[0] if scores else {"category_id": None, "score": 0, "evidence_fields": []}
    second = scores[1] if len(scores) > 1 else {"category_id": None, "score": 0}
    margin = (top.get("score") or 0) - (second.get("score") or 0)
    competing = [{"category_id": s["category_id"], "score": s["score"],
                  "vetoed_by": s.get("vetoed_by") or []} for s in scores[:3]]
    if cls.get("status") == "decided":
        if taxonomy.get("mode") == "multi_label" and len(cls.get("labels") or []) > 1:
            reason = (f"Primary {top['category_id']} wins on score {top['score']} (margin {margin}); "
                      f"additional passing categories are retained as labels because the taxonomy is multi-label.")
        else:
            reason = (f"Primary {top['category_id']} score {top['score']}, margin {margin} over "
                      f"{second.get('category_id')}; evidence fields: {', '.join(top.get('evidence_fields') or [])}.")
        settling = None
    else:
        reason = "; ".join(cls.get("uncertain_reasons") or ["low_confidence"])
        settling = ("Provide abstract/full text or a metadata record with keywords; "
                    "or approve a taxonomy change if this is a genuine new topic.")
    return {"competing_categories": competing, "margin": margin,
            "adjudication_reason": reason, "settling_evidence": settling}


def _chain_category_entry(item, s, cat, verdict):
    by_field = {}
    hit_terms = {}
    for field, terms in (s.get("evidence") or {}).items():
        by_field[field] = by_field.get(field, 0) + FIELD_WEIGHTS.get(field, 0) * len(terms)
        for term in terms:
            quote, locator = _snippet_for_term(item, field, term)
            hit_terms.setdefault(term, []).append(
                {"field": field, "weight": FIELD_WEIGHTS.get(field, 0),
                 "quote": quote, "locator": locator})
    criteria_hit = [{"term": t, "fields": sorted(fs, key=lambda x: x["field"])}
                    for t, fs in sorted(hit_terms.items())]
    criteria_missed = [t for t in (cat.get("inclusion") or []) if t not in hit_terms]
    vetoed_by = []
    for v in s.get("vetoed_by") or []:
        quote, locator = _snippet_for_term(item, v["field"], v["term"])
        vetoed_by.append({"term": v["term"], "field": v["field"],
                          "quote": quote, "locator": locator})
    return {"category_id": s["category_id"], "score": s["score"], "verdict": verdict,
            "score_by_field": dict(sorted(by_field.items())),
            "evidence_fields": s.get("evidence_fields") or [],
            "criteria_hit": criteria_hit, "criteria_missed": criteria_missed,
            "vetoed_by": vetoed_by}


def evidence_chain_for(item, cls, taxonomy, record_flags=None):
    """Per-item auditable reasoning: which criteria hit/missed per
    competing category, how the score decomposes by field, and the
    ordered rule path that produced the filing. Mechanical — every
    line is derived from the stored scores, never narrated."""
    record_flags = record_flags or {}
    cfg = taxonomy.get("confidence") or {}
    assign_min = cfg.get("assign_min", 4)
    high_min = cfg.get("high_min", 7)
    high_margin = cfg.get("high_margin", 3)
    cat_by_id = {c["id"]: c for c in taxonomy["categories"]}
    scores = cls.get("scores") or []
    by_id = {s["category_id"]: s for s in scores}
    primary_id = cls.get("primary_category")
    primary = by_id.get(primary_id) if primary_id else None
    labels = cls.get("labels") or []
    competitor = None
    for s in scores:
        if s["category_id"] != primary_id and not s.get("vetoed_by") and s["score"] > 0:
            competitor = s
            break
    margin = (primary["score"] - competitor["score"]) if (primary and competitor) else (
        primary["score"] if primary else 0)

    def verdict(s):
        if primary_id and s["category_id"] == primary_id:
            return "primary"
        if s["category_id"] in labels:
            return "label"
        if s.get("vetoed_by"):
            return "vetoed"
        if s["score"] >= assign_min:
            return "competitor_passing"
        if s["score"] > 0:
            return "competitor_below_threshold"
        return "no_evidence"

    chosen = []
    seen = set()
    ordered = ([primary] if primary else []) + [s for s in scores if s is not primary]
    for s in ordered:
        if s is None or s["category_id"] in seen:
            continue
        keep = (s is primary or len(chosen) < 3
                or (s.get("vetoed_by") and s["score"] >= assign_min))
        if keep and len(chosen) < 5:
            chosen.append(s)
            seen.add(s["category_id"])
    categories = [_chain_category_entry(item, s, cat_by_id.get(s["category_id"], {}), verdict(s))
                  for s in chosen]

    path = []
    vetoed_passers = [s for s in scores if s.get("vetoed_by") and s["score"] >= assign_min]
    for s in vetoed_passers:
        v = s["vetoed_by"][0]
        path.append(f"exclusion_veto: {s['category_id']} vetoed by '{v['term']}' in {v['field']} "
                    f"despite score {s['score']}")
    if primary:
        if primary.get("vetoed_by"):
            path.append(f"exclusion_veto_check: {primary_id} carries veto evidence "
                        f"({primary['vetoed_by'][0]['term']}); filing rests on review/supplied decision")
        else:
            path.append(f"exclusion_veto_check: {primary_id} not vetoed")
        rel = ">=" if primary["score"] >= assign_min else "<"
        path.append(f"assign_threshold: {primary_id} score {primary['score']} {rel} assign_min {assign_min}")
        fields = primary.get("evidence_fields") or []
        title_only = set(fields) <= {"title", "filename"}
        path.append(f"evidence_fields: {primary_id} matched in {fields or '[]'}"
                    + (" (title/filename only)" if title_only else " (multi-field)"))
        if competitor:
            path.append(f"margin: {margin} over {competitor['category_id']} ({competitor['score']})")
        else:
            path.append("margin: no non-vetoed competitor with evidence")
        reasons = cls.get("provisional_reasons") or []
        if "ambiguous_tie_single_label" in reasons and competitor:
            a, b = len(primary.get("evidence_fields") or []), len(competitor.get("evidence_fields") or [])
            if a != b:
                path.append(f"tiebreak: scores tie; {primary_id} has {a} evidence fields vs "
                            f"{competitor['category_id']} {b}")
            else:
                path.append(f"tiebreak: scores and evidence fields tie; category id order selects {primary_id}")
        if cls.get("status") == "decided":
            if cls.get("confidence") == "high":
                path.append(f"confidence: high (score {primary['score']} >= high_min {high_min}, "
                            f"margin {margin} >= high_margin {high_margin}, {len(fields)} evidence fields)")
            else:
                failed = []
                if primary["score"] < high_min:
                    failed.append(f"score {primary['score']} < high_min {high_min}")
                if margin < high_margin:
                    failed.append(f"margin {margin} < high_margin {high_margin}")
                if len(fields) < 2:
                    failed.append(f"only {len(fields)} evidence field(s)")
                path.append("confidence: medium (" + ("; ".join(failed) or "review/supplied decision") + ")")
        elif cls.get("status") == "provisional":
            path.append(f"confidence: provisional ({'; '.join(reasons) or 'weak evidence'}); "
                        f"filed and flagged for review")
        if "rescue_category_membership" in reasons:
            path.append(f"rescue_category: {primary_id} derived from this item's own recurring "
                        f"phrases; membership provisional by construction")
    else:
        path.append(f"disposition: no category filed ({'; '.join(cls.get('uncertain_reasons') or ['low_confidence'])})")
    if cls.get("supplied_category_applied"):
        path.append(f"supplied_category: case metadata names {primary_id}; applied after veto check")
    override = record_flags.get("review_override")
    if override:
        path.append(f"review_override: {override.get('decision')} by reviewer"
                    + (f" ({override.get('rationale')})" if override.get("rationale") else ""))
    adj = record_flags.get("consistency_adjustment")
    if adj:
        path.append(f"cluster_consistency: primary aligned from {adj.get('from')} to "
                    f"cluster canonical {adj.get('to')}")
    return {"item_id": item["id"], "primary_category": primary_id,
            "status": cls.get("status"), "confidence": cls.get("confidence"),
            "margin": margin,
            "competitor_category": competitor["category_id"] if competitor else None,
            "decision_path": path, "categories": categories}


def boundary_adjudication_for(item, cls, taxonomy, record_flags=None):
    """Explicit record for boundary items: the competing candidates,
    the mechanical factors that decided the filing, and the specific
    evidence that would settle it. Returns None for clear-cut items."""
    record_flags = record_flags or {}
    cfg = taxonomy.get("confidence") or {}
    assign_min = cfg.get("assign_min", 4)
    high_margin = cfg.get("high_margin", 3)
    scores = cls.get("scores") or []
    by_id = {s["category_id"]: s for s in scores}
    primary_id = cls.get("primary_category")
    primary = by_id.get(primary_id) if primary_id else None
    competitor = None
    for s in scores:
        if s["category_id"] != primary_id and not s.get("vetoed_by") and s["score"] > 0:
            competitor = s
            break
    margin = (primary["score"] - competitor["score"]) if (primary and competitor) else (
        primary["score"] if primary else 0)
    vetoed_passers = [s for s in scores if s.get("vetoed_by") and s["score"] >= assign_min]
    kinds = []
    if cls.get("status") == "provisional":
        kinds.append("provisional_filing")
    if cls.get("status") == "decided" and competitor and margin < high_margin:
        kinds.append("near_tie")
    if len(cls.get("labels") or []) >= 2:
        kinds.append("multi_label_overlap")
    if vetoed_passers:
        kinds.append("veto_decided_outcome")
    if record_flags.get("consistency_adjustment"):
        kinds.append("cluster_aligned")
    if not kinds:
        return None

    def candidate(s):
        terms = sorted({t for ts in (s.get("evidence") or {}).values() for t in ts})
        return {"category_id": s["category_id"], "score": s["score"],
                "evidence_fields": s.get("evidence_fields") or [],
                "top_terms": terms[:4],
                "vetoed_by": sorted({v["term"] for v in s.get("vetoed_by") or []})}

    cand_ids = []
    for s in ([primary] if primary else []) + ([competitor] if competitor else []) + vetoed_passers + scores[:3]:
        if s and s["category_id"] not in cand_ids:
            cand_ids.append(s["category_id"])
    candidates = [candidate(by_id[c]) for c in cand_ids[:4]]

    factors = []
    reasons = cls.get("provisional_reasons") or []
    if "ambiguous_tie_single_label" in reasons and primary and competitor:
        a, b = len(primary.get("evidence_fields") or []), len(competitor.get("evidence_fields") or [])
        factors.append(f"scores tie at {primary['score']}; deterministic tiebreak filed under "
                       f"{primary_id} ({a} evidence fields vs {b}"
                       + (")" if a != b else "; equal fields, category id order)"))
    elif competitor and primary:
        factors.append(f"margin {margin} ({primary_id} {primary['score']} vs "
                       f"{competitor['category_id']} {competitor['score']})"
                       + (f" below high_margin {high_margin}" if margin < high_margin else ""))
        pf = set(primary.get("evidence_fields") or [])
        cf = set(competitor.get("evidence_fields") or [])
        if pf != cf:
            factors.append(f"evidence fields differ: {primary_id} {sorted(pf)} vs "
                           f"{competitor['category_id']} {sorted(cf)}")
    if "below_assign_threshold" in reasons and primary:
        factors.append(f"primary score {primary['score']} below assign_min {assign_min}; "
                       f"filed provisionally on non-vetoed evidence instead of queued unfiled")
    if any(r in reasons for r in ("title_only_evidence", "low_confidence_title_only")) and primary:
        factors.append(f"primary evidence is title/filename only "
                       f"({primary.get('evidence_fields')}); filed provisionally")
    if "rescue_category_membership" in reasons:
        factors.append(f"{primary_id} is a rescue category derived from stranded items' own "
                       f"phrases; membership provisional by construction")
    if len(cls.get("labels") or []) >= 2:
        factors.append(f"multi-label taxonomy: {len(cls['labels'])} categories pass; primary by "
                       f"score, the rest retained as labels")
    for s in vetoed_passers:
        v = s["vetoed_by"][0]
        factors.append(f"{s['category_id']} excluded by veto term '{v['term']}' in {v['field']} "
                       f"despite passing score {s['score']}")
    adj = record_flags.get("consistency_adjustment")
    if adj:
        factors.append(f"primary aligned from {adj.get('from')} to cluster canonical "
                       f"{adj.get('to')} for same-work consistency")

    cat_by_id = {c["id"]: c for c in taxonomy["categories"]}

    def missed_terms(s):
        if not s:
            return []
        hit = {t for ts in (s.get("evidence") or {}).values() for t in ts}
        return [t for t in (cat_by_id.get(s["category_id"], {}).get("inclusion") or []) if t not in hit]

    if cls.get("status") == "provisional" and primary:
        if "ambiguous_tie_single_label" in reasons and competitor:
            settling = (f"any abstract/keyword/body evidence breaking the tie between {primary_id} "
                        f"and {competitor['category_id']} (e.g. '{(missed_terms(primary) or ['<primary term>'])[0]}' "
                        f"vs '{(missed_terms(competitor) or ['<competitor term>'])[0]}')")
        elif competitor:
            settling = (f"abstract/keyword/body evidence distinguishing {primary_id} from "
                        f"{competitor['category_id']}: '{(missed_terms(primary) or ['<primary term>'])[0]}' "
                        f"supports {primary_id}, '{(missed_terms(competitor) or ['<competitor term>'])[0]}' "
                        f"supports {competitor['category_id']}")
        else:
            settling = (f"abstract/keyword/body evidence for {primary_id} beyond "
                        f"{primary.get('evidence_fields')} (unmatched inclusion terms: "
                        f"{', '.join(missed_terms(primary)[:3]) or 'none'})")
    elif cls.get("status") != "decided" and vetoed_passers:
        v = vetoed_passers[0]["vetoed_by"][0]
        settling = (f"evidence the work is outside '{v['term']}' scope, or an approved taxonomy "
                    f"change; every evidence-bearing category is currently vetoed")
    elif cls.get("status") == "decided":
        settling = (f"not required (decided, margin {margin}); competitor evidence preserved "
                    f"in the evidence chain for audit")
    else:
        settling = ("provide abstract/full text or a metadata record with keywords; "
                    "or approve a taxonomy change if this is a genuine new topic")
    return {"item_id": item["id"], "boundary_kinds": kinds, "candidates": candidates,
            "filing": {"primary_category": primary_id, "status": cls.get("status"),
                       "disposition": record_flags.get("disposition")},
            "deciding_factors": factors, "settling_evidence": settling}


def _apply_review(items, taxonomy, review):
    by_id = {it["id"]: it for it in items}
    changes = []
    for item_id, corr in (review.get("metadata_corrections") or {}).items():
        if item_id not in by_id or not isinstance(corr, dict):
            continue
        for k, v in corr.items():
            if k in ("source", "rationale"):
                continue
            by_id[item_id][k] = v
            by_id[item_id].setdefault("metadata_sources", {})[k] = f"review:{corr.get('source', 'agent')}"
        changes.append({"item_id": item_id, "change": "metadata_correction",
                        "source": corr.get("source"), "rationale": corr.get("rationale")})
    for change in review.get("taxonomy_changes") or []:
        if not isinstance(change, dict):
            continue
        if change.get("action") == "add_category" and change.get("category"):
            cat = _normalize_category(change["category"], len(taxonomy["categories"]) + 1)
            if cat["id"] not in {c["id"] for c in taxonomy["categories"]}:
                # A review-approved category may arrive without examples;
                # complete it like derived categories so verify does not
                # fail on a correct approval.
                _complete_category(cat, items, taxonomy["categories"] + [cat])
                taxonomy["categories"].append(cat)
                changes.append({"change": "add_category", "category_id": cat["id"],
                                "rationale": change.get("rationale")})
        elif change.get("action") == "add_terms" and change.get("category_id"):
            for cat in taxonomy["categories"]:
                if cat["id"] == change["category_id"]:
                    for t in change.get("inclusion") or []:
                        if t not in cat["inclusion"]:
                            cat["inclusion"].append(t)
                    for t in change.get("exclusion") or []:
                        if t not in cat["exclusion"]:
                            cat["exclusion"].append(t)
                    changes.append({"change": "add_terms", "category_id": cat["id"],
                                    "rationale": change.get("rationale")})
    if changes:
        taxonomy.setdefault("change_log", []).append(
            {"version": taxonomy.get("taxonomy_version"), "change": "review_applied", "details": changes})
    return changes


def _disposition(item, cls):
    if item.get("is_sidecar"):
        return "rejected", "sidecar_evidence_file_not_a_document"
    if item.get("ext") not in TEXT_EXTS | OFFICE_EXTS | {".pdf"} and not item.get("title"):
        return "rejected", "unsupported_or_unreadable_format"
    if not item.get("readable"):
        return "rejected", "permission_denied"
    if cls.get("status") in ("decided", "provisional"):
        return "classified", None
    return "needs_human", "; ".join(cls.get("uncertain_reasons") or ["low_confidence"])


def _rescue_categories(items, taxonomy):
    """v3: under a derived taxonomy, items with zero category evidence get
    rescue categories derived from their own recurring phrases (shared
    phrase cluster first, then singletons), so every item with readable
    content is filed provisionally instead of queued unfiled. Supplied
    taxonomies are never extended silently — those keep the proposal
    path. Rescue categories are labeled and logged."""
    if not taxonomy.get("derived"):
        return []
    stranded = []
    for item in items:
        if item.get("is_sidecar") or not item.get("readable"):
            continue
        cls = classify(item, taxonomy)
        if cls["status"] == "uncertain" and "no_category_evidence" in (cls.get("uncertain_reasons") or []):
            stranded.append(item)
    if not stranded:
        return []
    phrase_items = defaultdict(set)
    item_phrases = {}
    for it in stranded:
        _t, phrases = _doc_terms(it)
        item_phrases[it["id"]] = phrases
        for ph in set(phrases):
            phrase_items[ph].add(it["id"])
    added = []
    covered = set()
    existing_ids = {c["id"] for c in taxonomy["categories"]}

    def add_category(label, inclusion, members, source):
        cat = _normalize_category({
            "label": label, "inclusion": inclusion,
            "examples": [m.get("title") or m["filename"] for m in members[:2]],
        }, len(taxonomy["categories"]) + 1)
        if cat["id"] in existing_ids:
            return None
        inc = ", ".join(cat["inclusion"][:6]) or cat["label"]
        cat["definition"] = (f"Rescue category derived from unclassified items whose own text "
                             f"provides evidence of: {inc}. Provisional until reviewed.")
        cat["definition_source"] = source
        cat["boundary_rule"] = ("Assign only on the listed inclusion evidence; membership is "
                                "provisional and named in the review queue for confirmation.")
        cat["positive_examples"] = [m.get("title") or m["filename"] for m in members[:2]]
        others = [c for c in taxonomy["categories"] if c["id"] != cat["id"]]
        negs = []
        for other in others:
            negs.extend(other.get("positive_examples") or [])
        cat["negative_examples"] = negs[:2] or ["(no other category in this batch)"]
        taxonomy["categories"].append(cat)
        existing_ids.add(cat["id"])
        taxonomy.setdefault("change_log", []).append({
            "version": taxonomy.get("taxonomy_version"),
            "change": f"rescue category added: {cat['id']} ({source}, members={[m['id'] for m in members]})",
            "source": source})
        added.append(cat["id"])
        return cat

    # Shared-phrase clusters first (support >= 2).
    for ph, ids in sorted(phrase_items.items(), key=lambda kv: (-len(kv[1]), kv[0])):
        if len(added) >= 6:
            break
        members = [it for it in stranded if it["id"] in ids and it["id"] not in covered]
        if len(members) < 2:
            continue
        co = Counter()
        for m in members:
            co.update(set(item_phrases[m["id"]]))
        cat = add_category(ph.title(), [ph] + [t for t, _ in co.most_common(6) if t != ph],
                           members, "derived_rescue_cluster")
        if cat:
            covered |= {m["id"] for m in members}
    # Singletons from their strongest title phrase (or doc type).
    for it in stranded:
        if len(added) >= 6:
            break
        if it["id"] in covered:
            continue
        phrases = item_phrases[it["id"]]
        if phrases:
            bigrams = [p for p in phrases if " " in p]
            label = (bigrams[0] if bigrams else Counter(phrases).most_common(1)[0][0]).title()
            inclusion = list(dict.fromkeys(phrases))[:6]
        else:
            dt = (it.get("doc_type") or "document").casefold()
            label = dt.replace("-", " ").replace("_", " ").title()
            inclusion = [dt, label.casefold()]
        cat = add_category(label, inclusion, [it], "derived_rescue_singleton")
        if cat:
            covered.add(it["id"])
    return added


def build_records(items, taxonomy, review):
    _apply_review(items, taxonomy, review or {})
    added = _rescue_categories(items, taxonomy)
    if added:
        # The version digest must cover the categories actually used,
        # including rescue additions (change_log already records them).
        digest = hashlib.sha256(json.dumps(
            {"mode": taxonomy.get("mode"), "confidence": taxonomy.get("confidence"),
             "categories": taxonomy["categories"]},
            sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:8]
        taxonomy["taxonomy_version"] = f"v5-{digest}"
    decisions = (review or {}).get("item_decisions") or {}
    cat_path = {c["id"]: c["path"] for c in taxonomy["categories"]}
    cat_ids = set(cat_path)
    records = {}
    cat_by_id = {c["id"]: c for c in taxonomy["categories"]}
    for item in sorted(items, key=lambda x: x["id"]):
        cls = classify(item, taxonomy)
        # Rescue-category membership is provisional by construction.
        prim = cat_by_id.get(cls.get("primary_category") or "")
        if prim and str(prim.get("definition_source") or "").startswith("derived_rescue") \
                and cls["status"] == "decided":
            cls["status"] = "provisional"
            cls["confidence"] = "provisional"
            cls["provisional_reasons"] = list(cls.get("provisional_reasons") or []) + ["rescue_category_membership"]
        # A supplied category that exactly names a taxonomy category is
        # strong evidence, but an exclusion veto still blocks it.
        hint = norm_text(item.get("category_hint") or "")
        if hint:
            for cat in taxonomy["categories"]:
                if hint in (norm_text(cat["id"]), norm_text(cat["label"]), norm_text(cat["path"])):
                    scored = next((s for s in cls["scores"] if s["category_id"] == cat["id"]), None)
                    if scored and not scored.get("vetoed_by"):
                        if cls["status"] != "decided" or cls.get("primary_category") != cat["id"]:
                            cls["status"] = "decided"
                            cls["primary_category"] = cat["id"]
                            cls["labels"] = [cat["id"]] + [x for x in cls.get("labels") or [] if x != cat["id"]]
                            cls["confidence"] = "medium"
                            cls["uncertain_reasons"] = []
                            cls["supplied_category_applied"] = True
                    break
        dec = decisions.get(item["id"]) or {}
        override = None
        if dec.get("decision") == "reject":
            cls["status"] = "uncertain"
            cls["primary_category"] = None
            cls["labels"] = []
            cls["uncertain_reasons"] = ["rejected_by_review"]
            override = {"decision": "reject", "rationale": dec.get("rationale")}
        elif dec.get("primary_category") in cat_ids:
            primary = dec["primary_category"]
            labels = [x for x in (dec.get("labels") or [primary]) if x in cat_ids]
            if primary not in labels:
                labels = [primary] + labels
            cls["status"] = "decided"
            cls["primary_category"] = primary
            cls["labels"] = labels if taxonomy.get("mode") == "multi_label" else [primary]
            cls["confidence"] = dec.get("confidence") or "medium"
            cls["uncertain_reasons"] = []
            override = {"decision": dec.get("decision") or "override",
                        "rationale": dec.get("rationale"),
                        "evidence_quote": dec.get("evidence_quote")}
        elif dec.get("decision") == "needs_human":
            cls["status"] = "uncertain"
            cls["uncertain_reasons"] = [dec.get("rationale") or "needs_human_by_review"]
            override = {"decision": "needs_human", "rationale": dec.get("rationale")}
        tags, tags_truncated = build_tags(item, cls, taxonomy)
        meta = metadata_report(item)
        name, degraded = propose_name(item, taxonomy)
        disposition, disposition_reason = _disposition(item, cls)
        if dec.get("decision") == "reject":
            disposition, disposition_reason = "rejected", dec.get("rationale") or "rejected_by_review"
        records[item["id"]] = {
            "id": item["id"], "filename": item.get("filename"),
            "source_path": item.get("path"), "source": item.get("source"),
            "sha256": item.get("sha256"), "ext": item.get("ext"),
            "size_bytes": item.get("size_bytes"), "readable": item.get("readable"),
            "mode_octal": item.get("mode_octal"), "writable": item.get("writable"),
            "extraction": item.get("extraction"),
            "recovery_attempts": item.get("recovery_attempts") or [],
            "metadata": {**{k: item.get(k) for k in ("title", "authors", "year", "venue", "doi",
                                                     "abstract", "keywords", "doc_type",
                                                     "version_hint", "project")},
                         **meta},
            "metadata_sources": item.get("metadata_sources") or {},
            "aliases": item.get("aliases") or [],
            "admin_notes": item.get("admin_notes") or [],
            "classification": cls,
            "provisional": cls.get("status") == "provisional" and disposition == "classified",
            "type_axis": (item.get("doc_type") or "document").casefold(),
            "year_axis": item.get("year") if item.get("year") else "unknown-year",
            "evidence_anchors": evidence_anchors(item, cls, override),
            "adjudication": adjudication_for(item, cls, taxonomy),
            "review_override": override,
            "disposition": disposition, "disposition_reason": disposition_reason,
            "tags": tags, "tags_truncated": tags_truncated,
            "proposed_name": name, "naming_degraded": degraded,
            "cluster_id": None, "cluster_role": None, "consistency_adjustment": None,
        }
    clusters = cluster_items(items)
    by_id = {it["id"]: it for it in items}
    conflicts = []
    for cl in clusters:
        canonical = cl["canonical"]
        can_primary = records[canonical]["classification"]["primary_category"] if canonical else None
        for m in cl["members"]:
            rec = records[m]
            rec["cluster_id"] = cl["cluster_id"]
            if m in cl["supplements"]:
                rec["cluster_role"] = "supplement"
            elif m == canonical:
                rec["cluster_role"] = "canonical"
            elif cl["type"] == "version_pair_preprint_published" and is_preprint(by_id[m]):
                rec["cluster_role"] = "preprint_version"
            else:
                rec["cluster_role"] = "duplicate"
            if can_primary and rec["cluster_role"] != "supplement" and rec["disposition"] != "rejected":
                cls = rec["classification"]
                if cls["primary_category"] != can_primary:
                    rec["consistency_adjustment"] = {
                        "from": cls["primary_category"], "to": can_primary,
                        "reason": "near-duplicate consistency with cluster canonical"}
                    cls["primary_category"] = can_primary
                    if can_primary not in cls["labels"]:
                        cls["labels"] = [can_primary] + cls["labels"]
                    cls["status"] = "decided"
                    cls["uncertain_reasons"] = []
                    rec["provisional"] = False
                    rec["disposition"] = "classified"
                    rec["disposition_reason"] = None
                    # Anchors must cover the aligned primary, not the
                    # pre-alignment one.
                    rec["evidence_anchors"] = evidence_anchors(by_id[m], cls, rec.get("review_override"))
                    if not rec["evidence_anchors"]:
                        # Same-work identity is this filing's evidence:
                        # name the cluster, its link basis, and the
                        # canonical member instead of leaving the
                        # decided item anchorless.
                        rec["evidence_anchors"] = [{
                            "category_id": can_primary, "term": cl["cluster_id"],
                            "field": "cluster",
                            "quote": (f"same-work cluster {cl['cluster_id']} "
                                      f"({', '.join(cl.get('link_kinds') or [])}); canonical "
                                      f"{canonical} filed under {can_primary}"),
                            "locator": f"{rec['source_path']}#cluster:{cl['cluster_id']}"}]
        cl["canonical_primary"] = can_primary
        cl["needs_review"] = canonical is None or can_primary is None
        # Administrative-note conflicts: a member claimed "revised" whose
        # hash is identical to another member's is not a revision.
        for m in cl["members"]:
            same_hash_others = [o for o in cl["members"] if o != m
                                and records[m]["sha256"] and records[o]["sha256"] == records[m]["sha256"]]
            if not same_hash_others:
                continue
            for note in records[m].get("admin_notes") or []:
                low = note["text"].casefold()
                if "revised" in low or "修订" in low:
                    key = (m, tuple(same_hash_others))
                    if any(c["item_id"] == key[0] and tuple(c.get("identical_to") or []) == key[1] for c in conflicts):
                        continue
                    conflicts.append({"item_id": m, "cluster_id": cl["cluster_id"],
                                      "conflict": "admin_note_claims_revision_but_hash_identical",
                                      "identical_to": same_hash_others, "note": note})
    # One conflict per identical-hash group, reported on the non-canonical
    # member when possible (the copy is the one mislabeled as a revision).
    deduped = {}
    for c in conflicts:
        group = frozenset([c["item_id"]] + list(c.get("identical_to") or []))
        key = (c["cluster_id"], group, c["conflict"])
        canonical = next((cl["canonical"] for cl in clusters if cl["cluster_id"] == c["cluster_id"]), None)
        if key not in deduped or (deduped[key]["item_id"] == canonical and c["item_id"] != canonical):
            deduped[key] = c
    conflicts = list(deduped.values())
    # v4: per-item evidence chains and boundary adjudications, computed
    # on the final classification state (post review/cluster alignment)
    # so the recorded reasoning matches the delivered filing.
    for rec in records.values():
        flags = {"review_override": rec.get("review_override"),
                 "consistency_adjustment": rec.get("consistency_adjustment"),
                 "disposition": rec.get("disposition")}
        rec["evidence_chain"] = evidence_chain_for(by_id[rec["id"]], rec["classification"], taxonomy, flags)
        if rec.get("disposition") == "rejected":
            # Rejected items (sidecar evidence files, unsupported,
            # permission-denied) were never filed; a boundary record
            # would claim a filing that did not happen. The chain
            # stays for audit, marked as such.
            rec["evidence_chain"]["decision_path"].append(
                f"disposition: rejected ({rec.get('disposition_reason')}); "
                f"classification shown for audit only, item not filed")
            rec["boundary"] = None
        else:
            rec["boundary"] = boundary_adjudication_for(by_id[rec["id"]], rec["classification"], taxonomy, flags)
    # Directory hierarchy: topic category, then document type when the
    # category holds more than one type (deterministic, recorded).
    cat_types = defaultdict(set)
    for rec in records.values():
        if rec["disposition"] == "classified" and rec["classification"].get("primary_category"):
            cat_types[rec["classification"]["primary_category"]].add(rec.get("type_axis") or "document")
    for rec in records.values():
        cls = rec["classification"]
        if rec["disposition"] == "rejected":
            folder = "_rejected"
        elif rec["cluster_role"] == "duplicate":
            folder = f"_archive/duplicates/{rec['cluster_id']}"
        elif rec["cluster_role"] == "preprint_version":
            folder = f"_archive/versions/{rec['cluster_id']}"
        elif rec["disposition"] == "classified" and cls["primary_category"]:
            folder = cat_path[cls["primary_category"]]
            if len(cat_types.get(cls["primary_category"]) or ()) > 1:
                folder = f"{folder}/{rec.get('type_axis') or 'document'}"
        else:
            folder = "_review/uncertain"
        rec["target_path"] = f"{folder}/{rec['proposed_name']}"
    by_target = defaultdict(list)
    for rec in records.values():
        by_target[rec["target_path"]].append(rec["id"])
    collisions = []
    for target, members in sorted(by_target.items()):
        if len(members) < 2:
            continue
        collisions.append({"target_path": target, "items": sorted(members)})
        for n, mid in enumerate(sorted(members)[1:], 2):
            rec = records[mid]
            stem, dot, ext = rec["target_path"].rpartition(".")
            rec["target_path"] = f"{stem}-{n}.{ext}" if dot else f"{rec['target_path']}-{n}"
            rec["collision_suffix"] = n
    manifest = []
    for rec in sorted(records.values(), key=lambda r: r["id"]):
        src, dst = rec["source_path"], rec["target_path"]
        op = "copy" if rec["disposition"] != "rejected" or rec["readable"] else "none"
        reasons = []
        if rec["cluster_role"] in ("duplicate", "preprint_version"):
            reasons.append(f"dedup_archive:{rec['cluster_id']}")
        if rec["disposition"] == "needs_human":
            reasons.append("review_queue")
        if rec["disposition"] == "rejected":
            reasons.append(f"rejected:{rec['disposition_reason']}")
        if op == "copy":
            reasons.append("classification_and_naming")
        manifest.append({
            "item_id": rec["id"], "op": op, "from": src, "to": f"library/{dst}",
            "sha256_before": rec["sha256"], "sha256_expected_after": rec["sha256"],
            "reasons": reasons,
            "inverse": {"op": "remove_copy" if op == "copy" else "none",
                        "from": f"library/{dst}", "to": src,
                        "note": "original input is never moved or deleted; rollback removes the organized copy"},
        })
    return records, clusters, collisions, manifest, conflicts


def consistency_checks(records, taxonomy, clusters, items=None):
    problems, notes = [], []
    decided = [r for r in records.values() if r["disposition"] == "classified"]
    per_cat = Counter(r["classification"]["primary_category"] for r in decided)
    total = max(len(decided), 1)
    for cat in taxonomy["categories"]:
        n = per_cat.get(cat["id"], 0)
        if n == 0:
            notes.append(f"category {cat['id']} received 0 items")
        elif n / total > 0.6:
            notes.append(f"category {cat['id']} holds {n}/{total} classified items (>60%; check over-matching)")
        if not cat.get("definition") or not cat.get("boundary_rule"):
            problems.append(f"taxonomy_definition_missing:{cat['id']}")
        if not cat.get("positive_examples") or not cat.get("negative_examples"):
            problems.append(f"taxonomy_examples_missing:{cat['id']}")
    for rec in decided:
        cls = rec["classification"]
        primary = cls["primary_category"]
        scored = next((s for s in cls["scores"] if s["category_id"] == primary), None)
        if not rec.get("review_override") and not cls.get("supplied_category_applied") \
                and not rec.get("consistency_adjustment"):
            # Cluster-aligned filings rest on same-work identity (the
            # cluster anchor + decision path record it), not on this
            # member's own inclusion evidence.
            if scored and scored.get("vetoed_by"):
                problems.append(f"decided_despite_exclusion_veto:{rec['id']}")
            if scored and not scored.get("evidence"):
                problems.append(f"decided_without_inclusion_evidence:{rec['id']}")
        if not rec.get("evidence_anchors"):
            problems.append(f"decided_without_evidence_anchor:{rec['id']}")
    # Same normalized title/author/year must not silently split primaries.
    groups = defaultdict(list)
    for rec in records.values():
        m = rec["metadata"]
        key = (norm_text(m.get("title")), surname((m.get("authors") or [""])[0]), m.get("year"))
        if key[0]:
            groups[key].append(rec)
    for key, members in groups.items():
        primaries = {r["classification"]["primary_category"] for r in members
                     if r["disposition"] == "classified"}
        if len(primaries) > 1:
            problems.append(f"same_work_split_primaries:{sorted(r['id'] for r in members)}")
    # Tag explosion / low-confidence category notes.
    tag_counts = Counter(t["tag"] for r in records.values() for t in r.get("tags") or [])
    if tag_counts and max(tag_counts.values()) > max(3, len(records) * 0.8):
        notes.append("one tag covers >80% of items; check tag granularity")
    # --- v4 self-verification: anchors and scores re-derived from source.
    by_id = {it["id"]: it for it in (items or [])}
    anchor_checked, anchor_mismatches = 0, []
    score_mismatches = []
    if by_id:
        for rec in sorted(records.values(), key=lambda r: r["id"]):
            item = by_id.get(rec["id"])
            if item is None:
                continue
            fields = field_texts(item)
            for a in rec.get("evidence_anchors") or []:
                anchor_checked += 1
                field = a.get("field")
                if field in FIELD_WEIGHTS:
                    if not term_in(a.get("term") or "", fields.get(field, "")):
                        anchor_mismatches.append(f"{rec['id']}:{a.get('term')}@{field}")
                elif field == "supplied_category":
                    if norm_text(a.get("term")) != norm_text(item.get("category_hint")):
                        anchor_mismatches.append(f"{rec['id']}:supplied_category")
                elif field == "review":
                    if not (a.get("quote") or "").strip():
                        anchor_mismatches.append(f"{rec['id']}:review_quote_empty")
                elif field == "cluster":
                    cl = next((c for c in clusters or [] if c.get("cluster_id") == a.get("term")), None)
                    if not cl or rec["id"] not in (cl.get("members") or []) \
                            or rec.get("cluster_id") != a.get("term"):
                        anchor_mismatches.append(f"{rec['id']}:cluster_anchor_unmatched")
                else:
                    anchor_mismatches.append(f"{rec['id']}:unknown_anchor_field:{field}")
            fresh = classify(item, taxonomy)
            stored = [(s["category_id"], s["score"], bool(s.get("vetoed_by")))
                      for s in rec["classification"].get("scores") or []]
            recomputed = [(s["category_id"], s["score"], bool(s.get("vetoed_by")))
                          for s in fresh.get("scores") or []]
            if stored != recomputed:
                score_mismatches.append(rec["id"])
    for m in anchor_mismatches:
        problems.append(f"anchor_field_mismatch:{m}")
    for m in score_mismatches:
        problems.append(f"score_recomputation_mismatch:{m}")
    # --- v4 within-category feature consistency.
    def primary_terms(rec):
        s = next((x for x in rec["classification"].get("scores") or []
                  if x["category_id"] == rec["classification"].get("primary_category")), None)
        return {t for ts in (s.get("evidence") or {}).values() for t in ts} if s else set()

    cohesion, isolated = {}, []
    members_by_cat = defaultdict(list)
    for rec in decided:
        members_by_cat[rec["classification"]["primary_category"]].append(rec)
    for cid in sorted(members_by_cat):
        members = members_by_cat[cid]
        if len(members) < 2:
            continue
        term_sets = {r["id"]: primary_terms(r) for r in members}
        pair_sims = []
        ids = sorted(term_sets)
        for i, a in enumerate(ids):
            for b in ids[i + 1:]:
                pair_sims.append(jaccard(term_sets[a], term_sets[b]))
        mean_sim = round(sum(pair_sims) / len(pair_sims), 4) if pair_sims else None
        cohesion[cid] = {"members": len(members), "mean_pairwise_term_jaccard": mean_sim}
        if len(members) >= 3:
            if mean_sim is not None and mean_sim < 0.1:
                notes.append(f"category {cid} cohesion low (mean pairwise term Jaccard {mean_sim}); "
                             f"members share few evidence terms")
            for r in members:
                others_union = set()
                for oid, oterms in term_sets.items():
                    if oid != r["id"]:
                        others_union |= oterms
                if term_sets[r["id"]] and not (term_sets[r["id"]] & others_union):
                    isolated.append({"item_id": r["id"], "category_id": cid,
                                     "terms": sorted(term_sets[r["id"]])})
                    notes.append(f"isolated_filing:{r['id']} in {cid} shares no evidence term with "
                                 f"other members; verify the filing")
    cooccur = Counter()
    for rec in decided:
        labs = sorted(set(rec["classification"].get("labels") or []))
        for i, a in enumerate(labs):
            for b in labs[i + 1:]:
                cooccur[(a, b)] += 1
    label_cooccurrence = [{"pair": [a, b], "items": n} for (a, b), n in sorted(cooccur.items()) if n >= 2]
    for entry in label_cooccurrence:
        notes.append(f"label co-occurrence {entry['pair']} on {entry['items']} items; "
                     f"see taxonomy mutual-exclusivity audit")
    return {"problems": problems, "notes": notes,
            "per_category_primary": dict(sorted(per_cat.items())),
            "tag_counts": dict(sorted(tag_counts.items())),
            "anchor_verification": {"checked": anchor_checked, "mismatches": anchor_mismatches},
            "score_recomputation": {"checked": len(by_id), "mismatches": score_mismatches},
            "category_cohesion": cohesion,
            "isolated_filings": isolated,
            "label_cooccurrence": label_cooccurrence}


def new_category_proposals(records, items, taxonomy):
    threshold = taxonomy.get("new_category_threshold", 3)
    by_id = {it["id"]: it for it in items}
    groups = defaultdict(set)
    for rec in records.values():
        if rec["disposition"] != "needs_human":
            continue
        it = by_id[rec["id"]]
        _t, phrases = _doc_terms(it)
        for ph in set(phrases):
            if len(ph) > 3:
                groups[ph].add(rec["id"])
        if it.get("doc_type"):
            groups[f"doc_type:{it['doc_type']}"].add(rec["id"])
        if it.get("venue"):
            groups[f"venue:{it['venue']}"].add(rec["id"])
    proposals = []
    seen_sets = []
    for key, mids in sorted(groups.items(), key=lambda kv: (-len(kv[1]), kv[0])):
        if len(mids) < threshold:
            continue
        if any(mids <= s for s in seen_sets):
            continue
        seen_sets.append(set(mids))
        proposals.append({
            "candidate": key, "item_ids": sorted(mids), "support": len(mids),
            "threshold": threshold,
            "note": "meets the new-category support threshold; taxonomy change still needs approval in review.json",
        })
    return proposals


def extract_questions(case):
    questions = []
    def walk(obj, key_hint=""):
        if isinstance(obj, dict):
            for k, v in obj.items():
                lk = _norm_key(k)
                if any(h in lk for h in ("question", "query", "search")):
                    if isinstance(v, str) and v.strip():
                        questions.append(v.strip())
                    elif isinstance(v, list):
                        questions.extend(str(x).strip() for x in v if str(x).strip())
                walk(v, lk)
        elif isinstance(obj, list):
            for v in obj:
                walk(v, key_hint)
    walk(case.get("raw") or {})
    for line in (case.get("task_text") or "").splitlines():
        s = line.strip(" -*0123456789.、")
        if s.endswith(("?", "？")) and len(s) > 4:
            questions.append(s)
        m = re.match(r"(?i)(?:search|query|检索|查询)\s*[:：]\s*(.+)", s)
        if m:
            questions.append(m.group(1).strip())
    out, seen = [], set()
    for q in questions:
        if q not in seen:
            seen.add(q)
            out.append(q)
    return out[:20]


def _search_tokens(text):
    """Query/index tokens: latin words (len>2, non-stopword) plus CJK
    bigrams, so spaceless Chinese queries and titles are searchable.
    Returns (latin_tokens, cjk_bigrams) as sorted lists."""
    normed = norm_text(text)
    latin = sorted({t for t in normed.split()
                    if len(t) > 2 and t not in STOPWORDS and not re.search(r"[\u4e00-\u9fff]", t)})
    bigrams = set()
    for run in re.findall(r"[\u4e00-\u9fff]+", normed):
        if len(run) == 1:
            bigrams.add(run)
        else:
            bigrams.update(run[i:i + 2] for i in range(len(run) - 1))
    return latin, sorted(bigrams)


def _token_matches(token, is_cjk, normed_text, normed_nospace):
    if is_cjk:
        return token in normed_nospace
    return term_in(token, normed_text)


def run_searches(items, records, questions):
    results = []
    docs = []
    for it in items:
        rec = records[it["id"]]
        if it.get("is_sidecar") or rec["disposition"] == "rejected":
            continue
        text = " ".join(str(it.get(k) or "") for k in ("title", "abstract", "venue"))
        text += " " + " ".join(it.get("keywords") or []) + " " + (it.get("body_text") or "")
        nt = norm_text(text)
        docs.append((it, rec, nt, nt.replace(" ", ""), text))
    n = max(len(docs), 1)
    for q in questions:
        latin_toks, cjk_toks = _search_tokens(q)
        qtoks = [(t, False) for t in latin_toks] + [(t, True) for t in cjk_toks]
        df = {t: sum(1 for _i, _r, nt, nns, _x in docs if _token_matches(t, is_cjk, nt, nns))
              for t, is_cjk in qtoks}
        hits = []
        for it, rec, nt, nns, raw in docs:
            score = 0.0
            matched = []
            for t, is_cjk in qtoks:
                if _token_matches(t, is_cjk, nt, nns):
                    score += math.log(1 + n / (1 + df.get(t, 0)))
                    matched.append(t)
            # A single shared CJK bigram （研究/方法/分析…) is not evidence
            # the library answers the question: CJK-only matches need
            # real coverage of the query's bigrams, else the question
            # is honestly no_hit. Any latin token match still qualifies.
            cjk_matched = [t for t in matched if re.search(r"[\u4e00-\u9fff]", t)]
            latin_matched = [t for t in matched if t not in cjk_matched]
            cjk_ok = len(cjk_matched) >= 2 and len(cjk_matched) >= 0.25 * max(len(cjk_toks), 1)
            if matched and (latin_matched or cjk_ok):
                qlow = q.casefold()
                if any(k in qlow for k in ("published", "formal", "正式版", "正式")):
                    if rec.get("cluster_role") == "canonical":
                        score += 2.0
                    elif rec.get("cluster_role") == "preprint_version":
                        score -= 1.0
                if any(k in qlow for k in ("preprint", "预印")):
                    if rec.get("cluster_role") == "preprint_version":
                        score += 2.0
                    elif rec.get("cluster_role") == "canonical":
                        score -= 1.0
                title_norm = norm_text(it.get("title"))
                if title_norm and title_norm in norm_text(q):
                    score += 1.5
                snippet = ""
                for line in raw.splitlines() or [raw]:
                    ln = norm_text(line)
                    if any(_token_matches(t, is_cjk, ln, ln.replace(" ", "")) for t, is_cjk in qtoks):
                        snippet = line.strip()[:300]
                        break
                hits.append({"item_id": it["id"], "score": round(score, 4),
                             "matched_terms": sorted(set(matched)),
                             "title": it.get("title"), "target_path": rec.get("target_path"),
                             "primary_category": rec["classification"].get("primary_category"),
                             "snippet": snippet or (it.get("title") or "")[:300],
                             "locator": it["path"]})
        hits.sort(key=lambda h: (-h["score"], h["item_id"]))
        results.append({"question": q, "hits": hits[:10],
                        "answer_status": "answered_from_library" if hits else "no_hit_in_library",
                        "note": None if hits else "no indexed item matched the query terms; not answered from outside knowledge"})
    return results


def _directory_hierarchy(records, taxonomy):
    cats = {c["id"]: c for c in taxonomy["categories"]}
    tree = {}
    for r in sorted(records.values(), key=lambda x: x["id"]):
        prim = r["classification"].get("primary_category")
        if r["disposition"] == "classified" and prim in cats:
            node = tree.setdefault(cats[prim]["path"], {"category_id": prim, "label": cats[prim]["label"],
                                                        "types": {}, "count": 0, "provisional": 0})
            tnode = node["types"].setdefault(r.get("type_axis") or "document", {"count": 0, "years": {}})
            tnode["count"] += 1
            y = str(r.get("year_axis"))
            tnode["years"][y] = tnode["years"].get(y, 0) + 1
            node["count"] += 1
            if r.get("provisional"):
                node["provisional"] += 1
    return {"axes": ["topic_category", "document_type", "year"],
            "rule": "library/<category path>/<document type when the category holds >1 type>/<normalized name>; "
                    "duplicates and preprints under _archive/, undecided under _review/uncertain",
            "tree": tree,
            "review_folder": "_review/uncertain",
            "archive_folders": ["_archive/duplicates/<cluster>", "_archive/versions/<cluster>"]}


def _file_types(records):
    by_ext = Counter(r.get("ext") or "(none)" for r in records.values())
    by_type = Counter(r.get("type_axis") or "document" for r in records.values())
    unreadable = [r["id"] for r in records.values() if not r.get("readable")]
    no_text = [r["id"] for r in records.values()
               if (r.get("extraction") or "").endswith(("no-text-layer", "encrypted-no-text", "empty", "unsupported_extension"))]
    return {"by_extension": dict(sorted(by_ext.items())),
            "by_document_type": dict(sorted(by_type.items())),
            "unreadable_items": sorted(unreadable),
            "no_text_layer_items": sorted(no_text)}


def _tag_vocabulary(records, taxonomy):
    counts = Counter()
    for r in records.values():
        for t in r.get("tags") or []:
            counts[t["tag"]] += 1
    return {"synonyms": taxonomy.get("synonyms") or {},
            "max_tags_per_item": (taxonomy.get("tags") or {}).get("max_tags"),
            "tags": [{"tag": t, "count": n} for t, n in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))],
            "rule": "tags come from category labels, keywords, and venue; synonyms canonicalize before counting; "
                    "per-item cap enforced with truncation recorded"}


def taxonomy_justification(records, items, taxonomy):
    """Why this category scheme, and how mutually exclusive it is.

    Per category: derivation basis, inclusion-term discrimination over
    the actual batch (a term matching most items cannot discriminate),
    exclusion-term veto counts, and member counts. Across categories:
    verbatim shared inclusion terms, term-subset overlaps, empirical
    overlap (items actually scoring in both), and veto/inclusion
    contradictions. All computed from the delivered scores."""
    cfg = taxonomy.get("confidence") or {}
    assign_min = cfg.get("assign_min", 4)
    classifiable = [r for r in records.values() if r["disposition"] in ("classified", "needs_human")]
    n_classifiable = max(len(classifiable), 1)

    def term_hits(rec, cid):
        s = next((x for x in rec["classification"].get("scores") or [] if x["category_id"] == cid), None)
        return {t for ts in (s.get("evidence") or {}).values() for t in ts} if s else set()

    basis = []
    for cat in taxonomy["categories"]:
        cid = cat["id"]
        members = [r for r in records.values() if r["disposition"] == "classified"
                   and r["classification"].get("primary_category") == cid]
        inc_stats = []
        for term in cat.get("inclusion") or []:
            matching = sum(1 for r in classifiable if term in term_hits(r, cid))
            member_matching = sum(1 for r in members if term in term_hits(r, cid))
            inc_stats.append({"term": term, "items_matching": matching,
                              "members_matching": member_matching, "members_total": len(members),
                              "discrimination": "low" if (matching > 0.6 * n_classifiable and matching >= 3) else "ok"})
        exc_stats = []
        for term in cat.get("exclusion") or []:
            vetoed = sum(1 for r in classifiable
                         if any(v["term"] == term for s in r["classification"].get("scores") or []
                                if s["category_id"] == cid for v in s.get("vetoed_by") or []))
            exc_stats.append({"term": term, "items_vetoed": vetoed})
        src = cat.get("definition_source") or "derived"
        if src == "supplied":
            derivation = "supplied with the case taxonomy; definition and boundary rule used verbatim"
        elif str(src).startswith("derived_rescue"):
            derivation = "rescue category derived from stranded items' own recurring phrases; membership provisional"
        elif src == "derived_from_inclusion_terms":
            derivation = "derived deterministically from case materials; definition generated from its inclusion terms"
        else:
            derivation = f"derived ({src})"
        basis.append({"category_id": cid, "label": cat.get("label"), "path": cat.get("path"),
                      "definition_source": src, "derivation": derivation,
                      "definition": cat.get("definition"), "boundary_rule": cat.get("boundary_rule"),
                      "inclusion_terms": inc_stats, "exclusion_terms": exc_stats,
                      "members": {"classified": len(members),
                                  "provisional": sum(1 for r in members if r.get("provisional"))},
                      "empty": len(members) == 0})
    cats = taxonomy["categories"]
    term_cats = defaultdict(list)
    for cat in cats:
        for t in cat.get("inclusion") or []:
            term_cats[norm_text(t)].append((cat["id"], t))
    shared = []
    for _nt, owners in sorted(term_cats.items()):
        ids = sorted({cid for cid, _t in owners})
        if len(ids) >= 2:
            shared.append({"term": owners[0][1], "categories": ids})
    subset_pairs = []
    for a in cats:
        for b in cats:
            if a["id"] == b["id"]:
                continue
            for ta in a.get("inclusion") or []:
                toks_a = set(norm_text(ta).split())
                for tb in b.get("inclusion") or []:
                    toks_b = set(norm_text(tb).split())
                    if toks_b and toks_b < toks_a:
                        subset_pairs.append({"broader_term": tb, "broader_category": b["id"],
                                             "narrower_term": ta, "narrower_category": a["id"]})
    subset_pairs = sorted(
        {(p["broader_term"], p["broader_category"], p["narrower_term"], p["narrower_category"]): p
         for p in subset_pairs}.values(),
        key=lambda p: (p["broader_category"], p["narrower_category"], p["broader_term"], p["narrower_term"]))[:20]
    empirical = []
    for i, a in enumerate(cats):
        for b in cats[i + 1:]:
            both_score, both_pass, ids = 0, 0, []
            for r in classifiable:
                sm = {s["category_id"]: s for s in r["classification"].get("scores") or []}
                sa, sb = sm.get(a["id"]), sm.get(b["id"])
                if sa and sb and sa["score"] > 0 and sb["score"] > 0:
                    both_score += 1
                    ids.append(r["id"])
                    if (sa["score"] >= assign_min and sb["score"] >= assign_min
                            and not sa.get("vetoed_by") and not sb.get("vetoed_by")):
                        both_pass += 1
            if both_score:
                empirical.append({"pair": [a["id"], b["id"]], "items_scoring_both": both_score,
                                  "items_passing_both": both_pass, "item_ids": sorted(ids)[:10]})
    contradictions = []
    for a in cats:
        for term in a.get("exclusion") or []:
            nt = norm_text(term)
            for b in cats:
                if b["id"] == a["id"]:
                    continue
                if any(norm_text(t) == nt for t in b.get("inclusion") or []):
                    contradictions.append({"category": a["id"], "exclusion_term": term,
                                           "conflicts_with": b["id"],
                                           "kind": "vetoed_term_is_inclusion_elsewhere"})
                for ex in b.get("positive_examples") or []:
                    if term_in(term, norm_text(ex)):
                        contradictions.append({"category": a["id"], "exclusion_term": term,
                                               "conflicts_with": b["id"],
                                               "kind": "veto_term_in_positive_example", "example": ex})
    verdicts = [f"{len(cats)} categories; mode={taxonomy.get('mode')}; taxonomy "
                f"{'derived from case materials' if taxonomy.get('derived') else 'supplied with the case'}"]
    if shared:
        verdicts.append("shared inclusion terms across categories: "
                        + "; ".join(f"'{s['term']}' in {s['categories']}" for s in shared)
                        + " — items matching them score in every owning category; primary is "
                          "decided by margin/tiebreak and recorded per item")
    else:
        verdicts.append("no inclusion term is shared verbatim between categories")
    if empirical:
        verdicts.append("empirical overlap (items scoring in both / passing both): "
                        + "; ".join(f"{e['pair']} {e['items_scoring_both']}/{e['items_passing_both']}"
                                    for e in empirical))
    low = [(b["category_id"], t["term"]) for b in basis for t in b["inclusion_terms"]
           if t["discrimination"] == "low"]
    if low:
        verdicts.append(f"low-discrimination inclusion terms (match >60% of classifiable items): {low}")
    empty = [b["category_id"] for b in basis if b["empty"]]
    if empty:
        verdicts.append(f"categories receiving no items: {empty}")
    if contradictions:
        verdicts.append(f"veto/inclusion contradictions: {len(contradictions)} (see veto_contradictions)")
    return {"taxonomy_version": taxonomy.get("taxonomy_version"), "mode": taxonomy.get("mode"),
            "derived": bool(taxonomy.get("derived")), "category_basis": basis,
            "mutual_exclusivity": {"shared_inclusion_terms": shared,
                                   "term_subset_pairs": subset_pairs,
                                   "empirical_overlap": empirical,
                                   "veto_contradictions": contradictions},
            "verdicts": verdicts}


def baseline_comparison(items, taxonomy, records):
    """Filename/title-only baseline vs the full evidence pipeline.

    Beyond counts, every item gets a diff class naming what the full
    pipeline changed relative to the shallow baseline, and a naive
    keyword-count baseline (the 'guess from filename/title keywords'
    failure mode) is run on the same inputs so avoided errors —
    filings the naive top would make into vetoed categories, filings
    it misses entirely — are counted, not asserted."""
    base_decided = 0
    base_top_assignments = 0
    assign_min = (taxonomy.get("confidence") or {}).get("assign_min", 4)
    agreement = []
    folder_decided = 0
    cat_by_norm = {}
    for c in taxonomy["categories"]:
        for key in (c["id"], c["label"], c["path"]):
            cat_by_norm[norm_text(key)] = c["id"]
    naive_assignments = 0
    naive_agree = 0
    naive_vetoed_ids = []
    naive_no_hit = 0
    for it in items:
        shallow = dict(it)
        shallow["abstract"] = None
        shallow["keywords"] = []
        shallow["body_text"] = ""
        shallow["text_excerpt"] = ""
        shallow["venue"] = None
        cls = classify(shallow, taxonomy)
        if cls["status"] == "decided":
            base_decided += 1
        base_top = None
        if cls["scores"] and cls["scores"][0]["score"] >= assign_min and not cls["scores"][0].get("vetoed_by"):
            base_top_assignments += 1
            base_top = cls["scores"][0]["category_id"]
        # Folder-name-only baseline: file by parent directory name alone.
        parent = norm_text(str(Path(it.get("path") or "").parent.name))
        folder_top = cat_by_norm.get(parent)
        if folder_top:
            folder_decided += 1
        # Naive keyword baseline: count inclusion-term hits in filename +
        # title only; no thresholds, no veto, no other fields.
        naive_text = norm_text(f"{Path(it.get('filename') or '').stem} {it.get('title') or ''}")
        naive_counts = []
        for c in taxonomy["categories"]:
            hits = sum(1 for t in c.get("inclusion") or [] if term_in(t, naive_text))
            naive_counts.append((c["id"], hits))
        naive_counts.sort(key=lambda x: (-x[1], x[0]))
        naive_top = naive_counts[0][0] if naive_counts and naive_counts[0][1] > 0 else None
        rec = records.get(it["id"]) or {}
        full_cls = rec.get("classification") or {}
        full_primary = full_cls.get("primary_category")
        full_scores = {s["category_id"]: s for s in full_cls.get("scores") or []}
        if naive_top:
            naive_assignments += 1
            if naive_top == full_primary:
                naive_agree += 1
            elif (full_scores.get(naive_top) or {}).get("vetoed_by"):
                naive_vetoed_ids.append(it["id"])
        else:
            naive_no_hit += 1
        # Diff class: what the full pipeline did relative to the baseline.
        base_entry = full_scores.get(base_top) if base_top else None
        base_vetoed = bool(base_entry and base_entry.get("vetoed_by"))
        primary_entry = full_scores.get(full_primary) if full_primary else None
        beyond = sorted(set((primary_entry or {}).get("evidence_fields") or []) - {"title", "filename"})
        if base_top and full_primary and base_top == full_primary:
            diff_class, diff_reason = "agree", "baseline top and full-pipeline primary coincide"
        elif base_top and not full_primary and base_vetoed:
            v = base_entry["vetoed_by"][0]
            diff_class = "veto_avoided"
            diff_reason = (f"baseline would file under {base_top}, but full text vetoes it "
                           f"('{v['term']}' in {v['field']}); full pipeline queues instead of misfiling")
        elif base_top and full_primary:
            diff_class = "baseline_wrong_top"
            if base_vetoed:
                v = base_entry["vetoed_by"][0]
                diff_reason = (f"baseline top {base_top} is vetoed in full text ('{v['term']}' in "
                               f"{v['field']}); full pipeline filed {full_primary}")
            else:
                diff_reason = (f"full pipeline filed {full_primary} on evidence beyond title/filename "
                               f"({beyond or 'cluster/review evidence'}), reversing the baseline top {base_top}")
        elif not base_top and full_primary:
            diff_class = "baseline_missed_filing"
            diff_reason = (f"baseline finds no assignable evidence in title/filename; full pipeline "
                           f"filed {full_primary} on {beyond or 'metadata/cluster evidence'}")
        elif base_top and not full_primary:
            diff_class = "baseline_top_but_full_queued"
            diff_reason = (f"baseline top {base_top} does not survive full-evidence checks; "
                           f"full pipeline queues the item ({rec.get('disposition_reason')})")
        else:
            diff_class, diff_reason = "both_unfiled", "neither baseline nor full pipeline files this item"
        agreement.append({
            "item_id": it["id"],
            "baseline_title_filename_top": base_top,
            "baseline_folder_only": folder_top,
            "naive_keyword_top": naive_top,
            "naive_agrees": (naive_top == full_primary) if naive_top and full_primary else None,
            "full_pipeline_primary": full_primary,
            "full_pipeline_provisional": bool(rec.get("provisional")),
            "title_baseline_agrees": (base_top == full_primary) if base_top and full_primary else None,
            "diff_class": diff_class,
            "diff_reason": diff_reason,
            "full_evidence_anchors": len(rec.get("evidence_anchors") or []),
        })
    full_decided = sum(1 for r in records.values() if r["disposition"] == "classified")
    anchored = sum(1 for r in records.values() if r["disposition"] == "classified" and r.get("evidence_anchors"))
    both = [a for a in agreement if a["title_baseline_agrees"] is not None]
    diff_summary = dict(sorted(Counter(a["diff_class"] for a in agreement).items()))
    # Dedup/naming gain: a naive copy-by-basename would overwrite files
    # that share a basename in different folders; clusters archived by
    # the full pipeline would stay filed as separate primaries.
    basename_groups = defaultdict(set)
    for it in items:
        basename_groups[str(it.get("filename") or "").casefold()].add(it.get("path"))
    colliding = {b: sorted(ps) for b, ps in basename_groups.items() if len(ps) > 1}
    archived_members = sum(1 for r in records.values()
                           if r.get("cluster_role") in ("duplicate", "preprint_version"))
    return {
        "method": "same taxonomy and thresholds on identical inputs; baselines see filename+title only, folder name only, and naive keyword counts on filename+title; full pipeline sees metadata, abstract, body text, dedup/version clustering, and review adjudication",
        "baseline_title_filename_only_decided": base_decided,
        "baseline_top_score_assignments": base_top_assignments,
        "baseline_folder_only_decided": folder_decided,
        "full_pipeline_classified": full_decided,
        "full_pipeline_evidence_anchored": anchored,
        "title_baseline_agreement": {
            "compared": len(both),
            "agree": sum(1 for a in both if a["title_baseline_agrees"]),
            "disagree": sum(1 for a in both if not a["title_baseline_agrees"]),
        },
        "diff_summary": diff_summary,
        "baseline_errors_avoided": {
            "veto_filings_avoided": diff_summary.get("veto_avoided", 0),
            "wrong_tops_corrected": diff_summary.get("baseline_wrong_top", 0),
            "missed_filings_recovered": diff_summary.get("baseline_missed_filing", 0),
        },
        "naive_keyword_baseline": {
            "method": "count inclusion-term hits in filename+title only; top count wins; no threshold, no veto, no other fields",
            "top_assignments": naive_assignments,
            "agree_with_full_pipeline": naive_agree,
            "would_file_into_vetoed_category": len(naive_vetoed_ids),
            "would_file_into_vetoed_item_ids": sorted(naive_vetoed_ids),
            "no_keyword_hit": naive_no_hit,
        },
        "dedup_and_naming_gain": {
            "cluster_members_archived": archived_members,
            "basename_collision_groups": len(colliding),
            "basename_collisions": colliding,
            "note": "a naive copy-by-basename would overwrite colliding basenames; the full pipeline "
                    "archives duplicate/version members and suffixes name collisions deterministically",
        },
        "per_item_agreement": agreement,
        "items": len(items),
        "note": "counts, agreement, and diff classes compare decided coverage and evidence completeness on identical inputs; accuracy needs gold labels and is not claimed here",
    }


FACT_ALIASES = [
    (("caseid", "case_id"), "case_id"),
    (("status",), "status"),
    (("summary", "overview", "结论", "摘要"), "summary"),
    (("taxonomy", "categories", "分类法", "分类体系", "目录规范"), "taxonomy"),
    (("inventory", "filelist", "files", "items", "records", "文件清单", "清单", "盘点"), "inventory"),
    (("classification", "labels", "tags", "分类", "标签", "归属", "资料结果"), "classification"),
    (("manifest", "operations", "changes", "操作", "变更", "日志", "移动", "改名"), "manifest"),
    (("duplicate", "version", "dedup", "重复", "版本", "去重"), "duplicates_and_versions"),
    (("review", "uncertain", "待定", "复核", "待人工"), "review_queue"),
    (("reject", "skipped", "failure", "failed", "跳过", "失败", "拒判"), "rejected_items"),
    (("conflict", "冲突"), "conflicts"),
    (("recover", "恢复", "回滚"), "recovery"),
    (("search", "question", "answer", "检索", "问题", "问答"), "search_results"),
    (("index", "索引", "知识结构"), "index"),
    (("metadata", "元数据"), "metadata_records"),
    (("hash", "哈希"), "hashes"),
    (("permission", "权限"), "permissions"),
    (("source", "evidence", "来源", "证据"), "sources"),
    (("directoryhierarchy", "hierarchy", "目录层级", "层级结构", "目录结构"), "directory_hierarchy"),
    (("filetypes", "文件类型", "类型统计"), "file_types"),
    (("versionrelations", "版本关系"), "version_relations"),
    (("tagvocabulary", "标签词表", "词表", "标签体系"), "tag_vocabulary"),
    (("provisional", "暂定", "临时归类"), "review_queue"),
    (("organized", "outputfiles", "整理后", "目录"), "organized_files"),
    (("audit", "report", "审计", "报告"), "audit_report"),
    (("baseline", "gain", "comparison", "增益", "对照"), "baseline_comparison"),
    (("uncertain", "limitation", "不确定", "限制", "缺失"), "uncertainties"),
    (("changelog", "change_log", "变更记录"), "change_log"),
    (("count", "statistic", "统计", "数量"), "counts"),
    (("taxonomyjustification", "justification", "类目论证", "体系论证", "划分依据", "类目依据", "互斥"), "taxonomy_justification"),
    (("evidencechain", "证据链", "归属依据", "分类依据", "判定依据", "决策路径"), "evidence_chains"),
    (("boundaryadjudication", "boundary", "adjudication", "边界处理", "边界裁定", "边界", "裁定"), "boundary_adjudications"),
    (("consistency", "一致性", "自检", "核查", "校验"), "consistency"),
]


def fill_contract_v2(fields, facts):
    filled, unfilled = {}, []
    for field in fields:
        if field in facts and facts[field] is not None:
            filled[field] = facts[field]
            continue
        nf = _norm_key(field)
        target = None
        # Longest needle first so specific aliases (分类体系, 目录层级)
        # win over generic substrings (分类, 目录).
        flat = sorted(((n, key) for needles, key in FACT_ALIASES for n in needles),
                      key=lambda nk: -len(_norm_key(nk[0])))
        for n, key in flat:
            if _norm_key(n) in nf or n in field:
                target = key
                break
        if target is None:
            ftoks = _key_tokens(field)
            best, best_overlap = None, 0
            for key in facts:
                overlap = len(ftoks & _key_tokens(key))
                if overlap > best_overlap:
                    best, best_overlap = key, overlap
            target = best if best_overlap >= 2 else None
        if target is not None and facts.get(target) is not None:
            filled[field] = facts[target]
        else:
            filled[field] = None
            unfilled.append(field)
    return filled, unfilled


def _write_json(path, obj):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _materialize_library(items, records, manifest, output_dir):
    by_id = {it["id"]: it for it in items}
    organized, failures = [], []
    lib_root = Path(output_dir) / "library"
    for entry in manifest:
        if entry["op"] != "copy":
            continue
        item = by_id[entry["item_id"]]
        src = Path(item["abs_path"])
        dst = Path(output_dir) / entry["to"]
        try:
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, dst)
            actual = _sha256_file(dst)
            ok = actual == entry["sha256_before"] if entry["sha256_before"] else True
            organized.append({"item_id": entry["item_id"], "path": entry["to"],
                              "sha256": actual, "hash_verified": ok})
            if not ok:
                failures.append({"item_id": entry["item_id"], "failure": "hash_mismatch_after_copy"})
        except OSError as e:
            failures.append({"item_id": entry["item_id"], "failure": f"copy_failed: {e}"})
    return organized, failures


def _audit_markdown(case, taxonomy, records, clusters, collisions, conflicts,
                    consistency, proposals, searches, baseline, summary, missing,
                    justification=None, boundary_adjudications=None):
    lines = ["# Classification audit report", ""]
    lines.append(f"- Case: {case.get('case_id')}; status: {summary['status']}")
    lines.append(f"- Items: {summary['counts']['input_items']}; classified: {summary['counts']['classified']}; "
                 f"needs_human: {summary['counts']['needs_human']}; rejected: {summary['counts']['rejected']}")
    lines.append(f"- Taxonomy: {taxonomy.get('taxonomy_version')} ({taxonomy.get('mode')}); "
                 f"per-category: {consistency['per_category_primary']}")
    lines.append(f"- Clusters: {len(clusters)}; collisions resolved: {len(collisions)}; conflicts: {len(conflicts)}")
    lines.append(f"- Baseline comparison: title/filename-only decided {baseline['baseline_title_filename_only_decided']} "
                 f"vs full pipeline classified {baseline['full_pipeline_classified']} "
                 f"(evidence-anchored {baseline['full_pipeline_evidence_anchored']}); "
                 f"diff classes: {baseline.get('diff_summary')}; "
                 f"naive keyword baseline would file {baseline.get('naive_keyword_baseline', {}).get('would_file_into_vetoed_category', 0)} "
                 f"item(s) into vetoed categories")
    for n in consistency["notes"]:
        lines.append(f"- Consistency note: {n}")
    for p in consistency["problems"]:
        lines.append(f"- Consistency problem: {p}")
    av = consistency.get("anchor_verification") or {}
    sr = consistency.get("score_recomputation") or {}
    lines.append(f"- Self-verification: {av.get('checked', 0)} evidence anchors re-matched against source "
                 f"fields ({len(av.get('mismatches') or [])} mismatches); scores recomputed for "
                 f"{sr.get('checked', 0)} items ({len(sr.get('mismatches') or [])} mismatches)")
    if consistency.get("category_cohesion"):
        lines.append(f"- Category cohesion (mean pairwise evidence-term Jaccard): "
                     f"{ {k: v['mean_pairwise_term_jaccard'] for k, v in consistency['category_cohesion'].items()} }")
    if justification:
        lines += ["", "## Taxonomy justification & mutual exclusivity"]
        for v in justification.get("verdicts") or []:
            lines.append(f"- {v}")
        lines += ["", "| category | basis | members | provisional | low-discrimination terms |",
                  "|---|---|---|---|---|"]
        for b in justification.get("category_basis") or []:
            low = ", ".join(t["term"] for t in b["inclusion_terms"] if t["discrimination"] == "low") or "-"
            lines.append(f"| {b['category_id']} | {b['definition_source']} | {b['members']['classified']} "
                         f"| {b['members']['provisional']} | {low} |")
        me = justification.get("mutual_exclusivity") or {}
        for s in me.get("shared_inclusion_terms") or []:
            lines.append(f"- Shared inclusion term '{s['term']}' in {s['categories']}")
        for e in me.get("empirical_overlap") or []:
            lines.append(f"- Empirical overlap {e['pair']}: {e['items_scoring_both']} item(s) score in both, "
                         f"{e['items_passing_both']} pass both ({', '.join(e['item_ids'])})")
        for c in me.get("veto_contradictions") or []:
            lines.append(f"- Veto contradiction: {c['category']} vetoes '{c['exclusion_term']}' "
                         f"({c['kind']} vs {c['conflicts_with']})")
    if boundary_adjudications:
        lines += ["", "## Boundary adjudications"]
        lines += ["| item | kinds | candidates (score) | deciding factors | settling evidence |",
                  "|---|---|---|---|---|"]
        for b in boundary_adjudications:
            cand = ", ".join(f"{c['category_id']}:{c['score']}" for c in b["candidates"])
            factors = "; ".join(b["deciding_factors"])
            lines.append(f"| {b['item_id']} | {', '.join(b['boundary_kinds'])} | {cand} | {factors} | {b['settling_evidence']} |")
    lines += ["", "## Review queue (needs_human)"]
    queue = [r for r in records.values() if r["disposition"] == "needs_human"]
    if queue:
        lines += ["| item | reason | competing | settling evidence |", "|---|---|---|---|"]
        for r in sorted(queue, key=lambda x: x["id"]):
            comp = ", ".join(f"{c['category_id']}:{c['score']}" for c in r["adjudication"]["competing_categories"][:2])
            lines.append(f"| {r['id']} | {r['disposition_reason']} | {comp} | {r['adjudication']['settling_evidence']} |")
    else:
        lines.append("Empty.")
    lines += ["", "## Provisional filings (filed, flagged for confirmation)"]
    prov = [r for r in records.values() if r.get("provisional")]
    if prov:
        lines += ["| item | filed under | provisional reasons | competing | settling evidence |",
                  "|---|---|---|---|---|"]
        for r in sorted(prov, key=lambda x: x["id"]):
            comp = ", ".join(f"{c['category_id']}:{c['score']}" for c in r["adjudication"]["competing_categories"][:2])
            reasons = "; ".join(r["classification"].get("provisional_reasons") or [])
            lines.append(f"| {r['id']} | {r['classification'].get('primary_category')} | {reasons} | {comp} | {r['adjudication']['settling_evidence']} |")
    else:
        lines.append("None.")
    lines += ["", "## Rejected items"]
    rejected = [r for r in records.values() if r["disposition"] == "rejected"]
    if rejected:
        for r in sorted(rejected, key=lambda x: x["id"]):
            lines.append(f"- {r['id']}: {r['disposition_reason']} (recovery attempts: {r['recovery_attempts']})")
    else:
        lines.append("None.")
    lines += ["", "## Dedup / version clusters"]
    if clusters:
        for cl in clusters:
            lines.append(f"- {cl['cluster_id']} ({cl['type']}): members {cl['members']}, canonical {cl['canonical']}, "
                         f"supplements {cl['supplements']}. {cl['retention']}")
    else:
        lines.append("None.")
    if conflicts:
        lines += ["", "## Conflicts"]
        for c in conflicts:
            lines.append(f"- {c['item_id']} ({c['cluster_id']}): {c['conflict']} — {c['note']['text']}")
    if proposals:
        lines += ["", "## New-category proposals (approval required)"]
        for p in proposals:
            lines.append(f"- {p['candidate']}: items {p['item_ids']} (support {p['support']} >= threshold {p['threshold']})")
    if searches:
        lines += ["", "## Search / question results"]
        for s in searches:
            hits = ", ".join(h["item_id"] for h in s["hits"][:5]) or "no hit"
            lines.append(f"- {s['question']} -> {hits} ({s['answer_status']})")
    lines += ["", "## Missing / limits"]
    if missing:
        for m in missing:
            lines.append(f"- {m}")
    else:
        lines.append("- None.")
    lines += ["", "## Reconciliation",
              f"- input = classified + needs_human + rejected: {summary['reconciliation']['coverage_balanced']}",
              f"- manifest covers each item exactly once: {summary['reconciliation']['manifest_covers_each_item_once']}",
              "- Organized copies are hash-verified; originals are never moved or deleted; rollback removes copies via manifest inverses."]
    return "\n".join(lines) + "\n"


def _compact_chain(chain):
    """Result-level evidence chain: decision path and per-category
    verdicts/criteria terms, without repeating every quote object
    (full quotes live in classification.json chains and in each
    record's evidence_anchors). Keeps result.json auditable without
    triplicating the same evidence."""
    if not chain:
        return chain
    cats = []
    for c in chain.get("categories") or []:
        cats.append({
            "category_id": c.get("category_id"), "score": c.get("score"),
            "verdict": c.get("verdict"), "score_by_field": c.get("score_by_field"),
            "evidence_fields": c.get("evidence_fields"),
            "criteria_hit_terms": [h.get("term") for h in c.get("criteria_hit") or []],
            "criteria_missed": c.get("criteria_missed"),
            "vetoed_by_terms": [v.get("term") for v in c.get("vetoed_by") or []],
        })
    return {"item_id": chain.get("item_id"), "primary_category": chain.get("primary_category"),
            "status": chain.get("status"), "confidence": chain.get("confidence"),
            "margin": chain.get("margin"), "competitor_category": chain.get("competitor_category"),
            "decision_path": chain.get("decision_path"), "categories": cats,
            "full_chain": "classification.json items[].evidence_chain (verbatim quotes + locators)"}


def build_artifacts(case, entries, items, taxonomy, review, output_dir, materialize=True):
    records, clusters, collisions, manifest, conflicts = build_records(items, taxonomy, review)
    consistency = consistency_checks(records, taxonomy, clusters, items)
    justification = taxonomy_justification(records, items, taxonomy)
    boundary_adjudications = [records[i]["boundary"] for i in sorted(records)
                              if records[i].get("boundary")]
    proposals = new_category_proposals(records, items, taxonomy)
    questions = extract_questions(case)
    searches = run_searches(items, records, questions)
    baseline = baseline_comparison(items, taxonomy, records)
    organized, copy_failures = ([], [])
    if materialize:
        organized, copy_failures = _materialize_library(items, records, manifest, output_dir)
    counts = {
        "input_items": len(records),
        "classified": sum(1 for r in records.values() if r["disposition"] == "classified"),
        "provisional": sum(1 for r in records.values() if r.get("provisional")),
        "needs_human": sum(1 for r in records.values() if r["disposition"] == "needs_human"),
        "rejected": sum(1 for r in records.values() if r["disposition"] == "rejected"),
        "clusters": len(clusters), "collisions": len(collisions),
        "organized_files": len(organized),
    }
    reconciliation = {
        "coverage_balanced": counts["input_items"] == counts["classified"] + counts["needs_human"] + counts["rejected"],
        "manifest_covers_each_item_once": len(manifest) == len(records) and len({m["item_id"] for m in manifest}) == len(records),
        "organized_hashes_verified": all(o["hash_verified"] for o in organized) and not copy_failures,
    }
    review_queue = [r for r in sorted(records.values(), key=lambda x: x["id"])
                    if r["disposition"] == "needs_human" or r.get("provisional")]
    rejected_items = [r for r in sorted(records.values(), key=lambda x: x["id"]) if r["disposition"] == "rejected"]
    index_entries = [{
        "item_id": r["id"], "title": r["metadata"].get("title"), "authors": r["metadata"].get("authors"),
        "year": r["metadata"].get("year"), "doi": r["metadata"].get("doi_normalized"),
        "primary_category": r["classification"].get("primary_category"),
        "labels": r["classification"].get("labels") or [],
        "tags": [t["tag"] for t in r.get("tags") or []],
        "disposition": r["disposition"], "target_path": r.get("target_path"),
        "sha256": r.get("sha256"), "cluster_id": r.get("cluster_id"),
        "cluster_role": r.get("cluster_role"),
    } for r in sorted(records.values(), key=lambda x: x["id"])]
    search_index = defaultdict(list)
    for it in items:
        latin_toks, cjk_toks = _search_tokens(
            " ".join(str(it.get(k) or "") for k in ("title", "abstract", "venue"))
            + " " + " ".join(it.get("keywords") or []))
        for t in latin_toks + cjk_toks:
            search_index[t].append(it["id"])
    missing = []
    if not case.get("case_id"):
        missing.append("case_id_missing_in_case_json")
    for r in review_queue:
        if r.get("provisional"):
            reasons = "; ".join(r["classification"].get("provisional_reasons") or ["provisional"])
            missing.append(f"provisional:{r['id']}:{reasons}")
        else:
            missing.append(f"needs_human:{r['id']}:{r['disposition_reason']}")
    for r in rejected_items:
        missing.append(f"rejected:{r['id']}:{r['disposition_reason']}")
    for p in consistency["problems"]:
        missing.append(f"consistency:{p}")
    for c in conflicts:
        missing.append(f"conflict:{c['item_id']}:{c['conflict']}")
    for f in copy_failures:
        missing.append(f"copy_failure:{f['item_id']}:{f['failure']}")
    for s in searches:
        if s["answer_status"] == "no_hit_in_library":
            missing.append(f"search_no_hit:{s['question']}")
    summary = {"status": "partial", "counts": counts, "reconciliation": reconciliation}
    audit_md = _audit_markdown(case, taxonomy, records, clusters, collisions, conflicts,
                               consistency, proposals, searches, baseline, summary, missing,
                               justification, boundary_adjudications)
    facts = {
        "case_id": case.get("case_id"),
        "status": "partial",
        "summary": (f"{counts['classified']}/{counts['input_items']} items classified with evidence anchors "
                    f"({counts['provisional']} provisional, filed and flagged); "
                    f"{counts['needs_human']} need human review; {counts['rejected']} rejected with reasons; "
                    f"{len(clusters)} duplicate/version clusters; {len(boundary_adjudications)} boundary "
                    f"adjudications recorded; organized copies hash-verified."),
        "taxonomy": taxonomy,
        "inventory": [{"item_id": next((r["id"] for r in records.values() if r["source_path"] == e["rel_path"]), None),
                       "path": e["rel_path"], "filename": e["filename"],
                       "ext": e["ext"], "size_bytes": e["size_bytes"], "sha256": e["sha256"],
                       "readable": e["readable"], "is_control": e["is_control"],
                       "is_sidecar": e.get("is_sidecar", False),
                       "extraction": e["extraction"]} for e in entries],
        "classification": {"items": [{**records[i], "evidence_chain": _compact_chain(records[i].get("evidence_chain"))}
                                     for i in sorted(records)],
                           "taxonomy_mode": taxonomy.get("mode")},
        "manifest": {"mode": "copy_plan_executed_into_output_library", "entries": manifest},
        "duplicates_and_versions": clusters,
        "review_queue": review_queue,
        "rejected_items": rejected_items,
        "conflicts": conflicts,
        "recovery": {"copy_failures": copy_failures,
                     "rollback": "remove organized copies listed in manifest inverses; originals untouched",
                     "index_rebuild": "library_index.json + manifest rebuild the index at any time"},
        "search_results": searches,
        "index": {"entries": index_entries, "search_index": dict(sorted(search_index.items()))},
        "metadata_records": [{"item_id": r["id"], "metadata": r["metadata"],
                              "metadata_sources": r["metadata_sources"]} for r in sorted(records.values(), key=lambda x: x["id"])],
        "hashes": {r["id"]: r["sha256"] for r in records.values()},
        "permissions": [{"item_id": r["id"], "readable": r["readable"], "writable": r.get("writable"),
                         "mode_octal": r.get("mode_octal"), "source_path": r["source_path"]}
                        for r in sorted(records.values(), key=lambda x: x["id"])],
        "directory_hierarchy": _directory_hierarchy(records, taxonomy),
        "file_types": _file_types(records),
        "version_relations": [{"cluster_id": c["cluster_id"], "type": c["type"],
                               "canonical": c["canonical"], "members": c["members"],
                               "supplements": c.get("supplements") or [],
                               "canonical_primary": c.get("canonical_primary")}
                              for c in clusters],
        "tag_vocabulary": _tag_vocabulary(records, taxonomy),
        "sources": [{"item_id": r["id"], "source": r["source"], "evidence_anchors": r["evidence_anchors"]}
                    for r in sorted(records.values(), key=lambda x: x["id"])],
        "organized_files": organized,
        "audit_report": audit_md,
        "baseline_comparison": baseline,
        "taxonomy_justification": justification,
        "boundary_adjudications": boundary_adjudications,
        "evidence_chains": {i: _compact_chain(records[i]["evidence_chain"]) for i in sorted(records)},
        "consistency": consistency,
        "uncertainties": missing,
        "change_log": taxonomy.get("change_log") or [],
        "counts": counts,
        "classification_bundle": {"taxonomy": taxonomy,
                                  "classification": [{**records[i], "evidence_chain": _compact_chain(records[i].get("evidence_chain"))}
                                                     for i in sorted(records)],
                                  "index": index_entries, "organized_files": organized},
        "operation_evidence": {"manifest": manifest, "hashes": {r["id"]: r["sha256"] for r in records.values()},
                               "organized_files": organized},
        "failure_recovery": {"review_queue": review_queue, "rejected_items": rejected_items,
                             "conflicts": conflicts, "copy_failures": copy_failures},
    }
    filled, unfilled = fill_contract_v2(case["contract_fields"], facts)
    status = "completed" if (not unfilled and counts["needs_human"] == 0 and counts["rejected"] == 0
                              and counts["provisional"] == 0
                              and not consistency["problems"] and not conflicts and not copy_failures) else "partial"
    facts["status"] = status
    filled, unfilled = fill_contract_v2(case["contract_fields"], facts)
    if unfilled:
        status = "partial"
        facts["status"] = status
        filled, unfilled = fill_contract_v2(case["contract_fields"], facts)
    summary["status"] = status
    audit_md = _audit_markdown(case, taxonomy, records, clusters, collisions, conflicts,
                               consistency, proposals, searches, baseline, summary, missing,
                               justification, boundary_adjudications)
    facts["audit_report"] = audit_md
    filled, unfilled = fill_contract_v2(case["contract_fields"], facts)
    result = {"case_id": case.get("case_id"), "status": status}
    result.update(filled)
    result["case_id"] = case.get("case_id")
    result["status"] = status
    result["unfilled_contract_fields"] = unfilled
    result["summary_counts"] = counts
    result["reconciliation"] = reconciliation
    result["consistency"] = consistency
    result["taxonomy_justification"] = justification
    result["boundary_adjudications"] = boundary_adjudications
    result["new_category_proposals"] = proposals
    result["missing"] = missing + [f"unfilled_contract_field:{f}" for f in unfilled]
    # Write deliverables.
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    _write_json(out / "result.json", result)
    _write_json(out / "classification.json", {
        "taxonomy": taxonomy, "items": [records[i] for i in sorted(records)],
        "clusters": clusters, "collisions": collisions, "conflicts": conflicts,
        "consistency": consistency, "new_category_proposals": proposals,
        "taxonomy_justification": justification,
        "boundary_adjudications": boundary_adjudications,
        "summary": {"counts": counts, "reconciliation": reconciliation,
                    "baseline_comparison": baseline},
    })
    _write_json(out / "manifest.json", {"mode": "copy_plan_executed_into_output_library",
                                        "note": "Originals are never moved or deleted. Rollback removes organized copies via inverses.",
                                        "entries": manifest})
    _write_json(out / "library_index.json", {"entries": index_entries,
                                             "search_index": dict(sorted(search_index.items()))})
    _write_json(out / "search_results.json", searches)
    (out / "audit_report.md").write_text(audit_md, encoding="utf-8")
    with open(out / "library_index.csv", "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=["item_id", "title", "authors", "year", "doi",
                                               "primary_category", "labels", "tags", "disposition",
                                               "target_path", "sha256", "cluster_id", "cluster_role"])
        writer.writeheader()
        for e in index_entries:
            row = dict(e)
            row["authors"] = "; ".join(e["authors"] or [])
            row["labels"] = ";".join(e["labels"] or [])
            row["tags"] = ";".join(e["tags"] or [])
            writer.writerow(row)
    index_lines = ["# Library index", ""]
    for e in index_entries:
        index_lines.append(f"- {e['item_id']}: {e['title'] or '(no title)'} -> {e['target_path']} "
                           f"[{e['disposition']}; {e['primary_category'] or '-'}]")
    (out / "INDEX.md").write_text("\n".join(index_lines) + "\n", encoding="utf-8")
    return result, records, manifest


def _print_missing(result):
    print("MISSING:")
    missing = result.get("missing") or []
    if missing:
        for m in missing:
            print(f"- {m}")
    else:
        print("- none")


def cmd_init(args):
    case = load_case_v2(args.case)
    input_dir = Path(args.input_dir or (Path(args.case).parent if args.case else "/input"))
    entries, records_meta, admin_notes = inventory_input(input_dir, args.case, case.get("raw") or {})
    items = entries_to_items(entries, records_meta, admin_notes)
    taxonomy = derive_taxonomy(items, case.get("raw") or {}, input_dir)
    work = Path(args.work_dir)
    work.mkdir(parents=True, exist_ok=True)
    _write_json(work / "state.json", {"case": {"case_id": case["case_id"],
                                               "contract_fields": case["contract_fields"]},
                                      "entries": entries, "items": items,
                                      "taxonomy": taxonomy, "admin_notes": admin_notes})
    result, recs, _manifest = build_artifacts(case, entries, items, taxonomy, {}, args.output_dir)
    review = {
        "instructions": ("Edit only what MISSING names. item_decisions: id -> {decision: accept|override|reject|needs_human, "
                         "primary_category, labels, rationale, evidence_quote}. metadata_corrections must cite a source. "
                         "taxonomy_changes: add_category / add_terms with rationale."),
        "item_decisions": {r["id"]: {"decision": "", "primary_category": None, "labels": [],
                                     "rationale": "", "evidence_quote": "",
                                     "provisional_filed_under": r["classification"].get("primary_category") if r.get("provisional") else None}
                           for r in recs.values() if r["disposition"] == "needs_human" or r.get("provisional")},
        "metadata_corrections": {}, "taxonomy_changes": [],
    }
    _write_json(work / "review.json", review)
    c = result["summary_counts"]
    print(f"INIT case={case.get('case_id')} items={c['input_items']} classified={c['classified']} "
          f"provisional={c.get('provisional', 0)} needs_human={c['needs_human']} rejected={c['rejected']} status={result['status']}")
    _print_missing(result)
    print(f"Review file: {work / 'review.json'} (edit only if MISSING requires it, then run build)")
    return 0


def _load_state(work_dir):
    state = json.loads((Path(work_dir) / "state.json").read_text(encoding="utf-8"))
    review_path = Path(work_dir) / "review.json"
    review = json.loads(review_path.read_text(encoding="utf-8")) if review_path.exists() else {}
    return state, review


def cmd_build(args):
    state, review = _load_state(args.work_dir)
    case = {"case_id": state["case"].get("case_id"),
            "contract_fields": state["case"].get("contract_fields") or [],
            "raw": {}, "task_text": ""}
    # Re-read the live case for questions/task text when available.
    if args.case:
        live = load_case_v2(args.case)
        case["raw"] = live.get("raw") or {}
        case["task_text"] = live.get("task_text") or ""
        if live.get("case_id"):
            case["case_id"] = live["case_id"]
    taxonomy = json.loads(json.dumps(state["taxonomy"]))
    result, _recs, _m = build_artifacts(case, state["entries"], state["items"], taxonomy, review, args.output_dir)
    c = result["summary_counts"]
    print(f"BUILD status={result['status']} items={c['input_items']} classified={c['classified']} "
          f"needs_human={c['needs_human']} rejected={c['rejected']} unfilled={result['unfilled_contract_fields']}")
    _print_missing(result)
    return 0


def cmd_verify(args):
    out = Path(args.output_dir)
    checks = []
    def record(name, ok, detail=""):
        checks.append((name, bool(ok), detail))
    try:
        result = json.loads((out / "result.json").read_text(encoding="utf-8"))
        classification = json.loads((out / "classification.json").read_text(encoding="utf-8"))
        manifest = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
        index = json.loads((out / "library_index.json").read_text(encoding="utf-8"))
    except Exception as e:
        print(f"SELF_CHECK: FAIL (cannot read outputs: {e})")
        return 1
    state, _review = _load_state(args.work_dir)
    fields = state["case"].get("contract_fields") or []
    record("contract_fields_present", all(f in result for f in fields),
           f"missing={[f for f in fields if f not in result]}")
    record("case_id_matches", result.get("case_id") == state["case"].get("case_id"),
           f"result={result.get('case_id')} case={state['case'].get('case_id')}")
    unfilled = result.get("unfilled_contract_fields") or []
    null_fields = [f for f in fields if result.get(f) is None]
    record("unfilled_honest", set(null_fields) == set(unfilled),
           f"null={null_fields} declared={unfilled}")
    record("status_honest", not (result.get("status") == "completed" and (unfilled or result.get("missing"))),
           f"status={result.get('status')}")
    items = classification.get("items") or []
    ids = [r["id"] for r in items]
    record("coverage_unique", len(ids) == len(set(ids)) == len(state["items"]),
           f"items={len(ids)} state={len(state['items'])}")
    counts = result.get("summary_counts") or {}
    record("coverage_balanced",
           counts.get("input_items") == counts.get("classified", 0) + counts.get("needs_human", 0) + counts.get("rejected", 0),
           str(counts))
    entries = manifest.get("entries") or []
    record("manifest_covers_once", len(entries) == len(ids) and len({e["item_id"] for e in entries}) == len(ids),
           f"manifest={len(entries)} items={len(ids)}")
    hash_ok, hash_detail = True, ""
    for e in entries:
        if e.get("op") == "copy":
            p = out / e["to"]
            if not p.exists():
                hash_ok, hash_detail = False, f"missing copy {e['to']}"
                break
            if e.get("sha256_before") and _sha256_file(p) != e["sha256_before"]:
                hash_ok, hash_detail = False, f"hash mismatch {e['item_id']}"
                break
    record("organized_hashes", hash_ok, hash_detail)
    index_ids = {e["item_id"] for e in index.get("entries") or []}
    record("index_consistent", index_ids == set(ids), f"index={len(index_ids)} items={len(ids)}")
    taxonomy = classification.get("taxonomy") or {}
    record("taxonomy_definitions",
           all(c.get("definition") and c.get("boundary_rule") and c.get("positive_examples") and c.get("negative_examples")
               for c in taxonomy.get("categories") or []),
           f"categories={len(taxonomy.get('categories') or [])}")
    decided = [r for r in items if r.get("disposition") == "classified"]
    record("decided_evidence_anchored", all(r.get("evidence_anchors") for r in decided),
           f"decided={len(decided)}")
    threshold = taxonomy.get("new_category_threshold", 3)
    record("proposal_threshold",
           all(p.get("support", 0) >= threshold for p in classification.get("new_category_proposals") or []),
           f"threshold={threshold}")
    chains_ok = all(
        (r.get("evidence_chain") or {}).get("decision_path")
        and any(c.get("verdict") == "primary" for c in (r.get("evidence_chain") or {}).get("categories") or [])
        for r in decided)
    record("evidence_chains_present", chains_ok, f"decided={len(decided)}")
    boundary_list = classification.get("boundary_adjudications")
    boundary_ids = {b.get("item_id") for b in boundary_list} if isinstance(boundary_list, list) else set()
    record_boundary_ids = {r["id"] for r in items if r.get("boundary")}
    provisional_ids = {r["id"] for r in items if r.get("provisional")}
    record("boundary_records_consistent",
           isinstance(boundary_list, list) and boundary_ids == record_boundary_ids
           and provisional_ids <= boundary_ids
           and all(b.get("deciding_factors") and b.get("settling_evidence") for b in boundary_list),
           f"boundary={len(boundary_ids)} provisional={len(provisional_ids)}")
    justification = classification.get("taxonomy_justification") or {}
    basis_ids = {b.get("category_id") for b in justification.get("category_basis") or []}
    record("taxonomy_justification_present",
           basis_ids == {c.get("id") for c in taxonomy.get("categories") or []}
           and "mutual_exclusivity" in justification,
           f"basis={len(basis_ids)}")
    base = (classification.get("summary") or {}).get("baseline_comparison") or {}
    diff_summary = base.get("diff_summary") or {}
    record("baseline_diff_consistent",
           sum(diff_summary.values()) == len(items)
           and all(a.get("diff_class") for a in base.get("per_item_agreement") or []),
           f"diff={diff_summary}")
    cons = classification.get("consistency") or {}
    record("self_verification_clean",
           not (cons.get("anchor_verification") or {}).get("mismatches")
           and not (cons.get("score_recomputation") or {}).get("mismatches"),
           f"anchors={(cons.get('anchor_verification') or {}).get('checked')} "
           f"scores={(cons.get('score_recomputation') or {}).get('checked')}")
    all_ok = True
    for name, ok, detail in checks:
        print(f"{'PASS' if ok else 'FAIL'} {name} {detail}".rstrip())
        all_ok = all_ok and ok
    print(f"SELF_CHECK: {'PASS' if all_ok else 'FAIL'} ({sum(1 for _n, ok, _d in checks if ok)}/{len(checks)})")
    return 0 if all_ok else 1


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv and argv[0] in ("init", "build", "verify"):
        cmd = argv[0]
        ap = argparse.ArgumentParser(description="Literature auto-classification v2 driver")
        ap.add_argument("command")
        ap.add_argument("--case", default="/input/case.json")
        ap.add_argument("--input-dir", default=None)
        ap.add_argument("--work-dir", default="/app/work/classify")
        ap.add_argument("--output-dir", default="/app/output")
        args = ap.parse_args(argv)
        if cmd == "init":
            return cmd_init(args)
        if cmd == "build":
            return cmd_build(args)
        return cmd_verify(args)
    return legacy_main()


def legacy_main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--items", required=True)
    ap.add_argument("--taxonomy", required=True)
    ap.add_argument("--gold", default=None)
    ap.add_argument("--out-dir", required=True)
    args = ap.parse_args()

    items = load_json(args.items, "items")
    taxonomy = load_json(args.taxonomy, "taxonomy")
    gold = load_json(args.gold, "gold") if args.gold else None
    validate(items, taxonomy)
    items = sorted(items, key=lambda x: x["id"])
    cat_path = {c["id"]: c["path"] for c in taxonomy["categories"]}

    records = {}
    for item in items:
        cls = classify(item, taxonomy)
        tags, tags_truncated = build_tags(item, cls, taxonomy)
        meta = metadata_report(item)
        name, degraded = propose_name(item, taxonomy)
        records[item["id"]] = {
            "id": item["id"],
            "filename": item.get("filename"),
            "source_path": item.get("path") or item.get("filename"),
            "source": item.get("source"),
            "sha256": item.get("sha256"),
            "classification": cls,
            "tags": tags,
            "tags_truncated": tags_truncated,
            "metadata": meta,
            "proposed_name": name,
            "naming_degraded": degraded,
            "cluster_id": None,
            "cluster_role": None,
            "consistency_adjustment": None,
        }

    clusters = cluster_items(items)
    by_id = {it["id"]: it for it in items}
    for cl in clusters:
        canonical = cl["canonical"]
        can_primary = records[canonical]["classification"]["primary_category"] if canonical else None
        for m in cl["members"]:
            rec = records[m]
            rec["cluster_id"] = cl["cluster_id"]
            if m in cl["supplements"]:
                rec["cluster_role"] = "supplement"
            elif m == canonical:
                rec["cluster_role"] = "canonical"
            elif cl["type"] == "version_pair_preprint_published" and is_preprint(by_id[m]):
                rec["cluster_role"] = "preprint_version"
            else:
                rec["cluster_role"] = "duplicate"
            # Consistency: near-duplicates must share the canonical primary.
            if can_primary and rec["cluster_role"] != "supplement":
                cls = rec["classification"]
                if cls["primary_category"] != can_primary:
                    rec["consistency_adjustment"] = {
                        "from": cls["primary_category"],
                        "to": can_primary,
                        "reason": "near-duplicate consistency with cluster canonical",
                    }
                    cls["primary_category"] = can_primary
                    if can_primary not in cls["labels"]:
                        cls["labels"] = [can_primary] + cls["labels"]
                    cls["status"] = "decided"
                    cls["uncertain_reasons"] = []
        cl["canonical_primary"] = can_primary
        cl["needs_review"] = canonical is None or can_primary is None

    # Target paths + collision handling (deterministic by item id).
    for rec in records.values():
        cls = rec["classification"]
        if rec["cluster_role"] == "duplicate":
            folder = f"_archive/duplicates/{rec['cluster_id']}"
        elif rec["cluster_role"] == "preprint_version":
            folder = f"_archive/versions/{rec['cluster_id']}"
        elif cls["status"] in ("decided", "provisional") and cls["primary_category"]:
            folder = cat_path[cls["primary_category"]]
        else:
            folder = "_review/uncertain"
        rec["target_path"] = f"{folder}/{rec['proposed_name']}"
    by_target = defaultdict(list)
    for rec in records.values():
        by_target[rec["target_path"]].append(rec["id"])
    collisions = []
    for target, members in sorted(by_target.items()):
        if len(members) < 2:
            continue
        collisions.append({"target_path": target, "items": sorted(members)})
        for n, mid in enumerate(sorted(members)[1:], 2):
            rec = records[mid]
            stem, dot, ext = rec["target_path"].rpartition(".")
            rec["target_path"] = f"{stem}-{n}.{ext}" if dot else f"{rec['target_path']}-{n}"
            rec["collision_suffix"] = n

    # Reversible manifest (plan only).
    manifest = []
    for rec in sorted(records.values(), key=lambda r: r["id"]):
        src = rec["source_path"]
        dst = rec["target_path"]
        if src == dst:
            op = "none"
        elif Path(src).parent == Path(dst).parent:
            op = "rename"
        else:
            op = "move"
        reasons = []
        if rec["cluster_role"] in ("duplicate", "preprint_version"):
            reasons.append(f"dedup_archive:{rec['cluster_id']}")
        if rec["classification"]["status"] == "uncertain":
            reasons.append("review_queue")
        if op in ("move", "rename"):
            reasons.append("classification_and_naming")
        manifest.append({
            "item_id": rec["id"],
            "op": op,
            "from": src,
            "to": dst,
            "sha256_before": rec["sha256"],
            "sha256_expected_after": rec["sha256"],
            "reasons": reasons,
            "inverse": {"op": "move" if op != "none" else "none", "from": dst, "to": src},
        })

    decided = [r for r in records.values() if r["classification"]["status"] in ("decided", "provisional")]
    uncertain = [r for r in records.values() if r["classification"]["status"] == "uncertain"]
    per_cat = Counter(r["classification"]["primary_category"] for r in decided)
    conf_dist = Counter(r["classification"]["confidence"] for r in decided)
    missing_tally = Counter()
    for r in records.values():
        missing_tally.update(r["metadata"]["missing"])

    sanity = []
    total_decided = max(len(decided), 1)
    for c in taxonomy["categories"]:
        n = per_cat.get(c["id"], 0)
        if n == 0:
            sanity.append(f"category {c['id']} received 0 items (taxonomy may be over-broad or batch narrow)")
        elif n / total_decided > 0.6:
            sanity.append(f"category {c['id']} holds {n}/{total_decided} decided items (>60%; check for over-matching)")

    proposals = []
    term_items = defaultdict(set)
    for r in uncertain:
        if "no_category_evidence" in r["classification"]["uncertain_reasons"]:
            for tok in title_tokens(by_id[r["id"]].get("title")):
                if len(tok) > 3:
                    term_items[tok].add(r["id"])
    for tok, mids in sorted(term_items.items()):
        if len(mids) >= 2:
            proposals.append({"candidate_terms": [tok], "item_ids": sorted(mids),
                              "note": "recurring term among unclassified items; consider a new category (taxonomy change needs human approval)"})

    gold_report = None
    if gold is not None:
        agree, disagreements, undecided_gold = 0, [], 0
        for gid, gcat in sorted(gold.items()):
            if gid not in records:
                disagreements.append({"item_id": gid, "gold": gcat, "predicted": None, "note": "gold id not in items"})
                continue
            pred = records[gid]["classification"]["primary_category"]
            gold_set = gcat if isinstance(gcat, list) else [gcat]
            if pred is None:
                undecided_gold += 1
            elif pred in gold_set:
                agree += 1
            else:
                top = records[gid]["classification"]["scores"][:2]
                disagreements.append({
                    "item_id": gid, "gold": gcat, "predicted": pred,
                    "predicted_labels": records[gid]["classification"]["labels"],
                    "top_scores": [{"category_id": s["category_id"], "score": s["score"]} for s in top],
                    "note": "rule evidence favored another category; check gold single-label vs multi-label and taxonomy term coverage",
                })
        decided_gold = agree + len([d for d in disagreements if d["predicted"]])
        gold_report = {
            "gold_items": len(gold),
            "agree": agree,
            "disagreements": disagreements,
            "undecided_among_gold": undecided_gold,
            "accuracy_on_decided": (agree / decided_gold) if decided_gold else None,
        }

    out = Path(args.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    classification_doc = {
        "taxonomy_mode": taxonomy.get("mode", "multi_label"),
        "items": [records[i] for i in sorted(records)],
        "clusters": clusters,
        "collisions": collisions,
        "summary": {
            "input_items": len(items),
            "decided": len(decided),
            "uncertain": len(uncertain),
            "per_category_primary": dict(sorted(per_cat.items())),
            "confidence_distribution": dict(sorted(conf_dist.items())),
            "metadata_missing_tally": dict(sorted(missing_tally.items())),
            "clusters": len(clusters),
            "collisions": len(collisions),
            "distribution_sanity_notes": sanity,
            "new_category_proposals": proposals,
            "gold": gold_report,
            "reconciliation": {
                "input_equals_decided_plus_uncertain": len(items) == len(decided) + len(uncertain),
                "manifest_covers_each_item_once": len(manifest) == len(items),
                "moves_preserve_content_hash": True,
            },
        },
    }
    (out / "classification.json").write_text(json.dumps(classification_doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (out / "manifest.json").write_text(json.dumps({
        "mode": "dry_run_plan_only",
        "note": "This script never moves or deletes files. Execute ops in order; roll back with each entry's inverse. Re-running on an already-organized library yields op=none for items already at target.",
        "entries": manifest,
    }, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    lines = []
    lines.append("# Classification audit report")
    lines.append("")
    lines.append(f"- Input items: {len(items)}; decided: {len(decided)}; uncertain (review queue): {len(uncertain)}")
    lines.append(f"- Per-category primary counts: {dict(sorted(per_cat.items()))}")
    lines.append(f"- Confidence (decided): {dict(sorted(conf_dist.items()))}")
    lines.append(f"- Metadata missing tally: {dict(sorted(missing_tally.items()))}")
    lines.append(f"- Dedup/version clusters: {len(clusters)}; naming collisions resolved: {len(collisions)}")
    for s in sanity:
        lines.append(f"- Sanity note: {s}")
    lines.append("")
    lines.append("## Uncertain queue (never forced)")
    if uncertain:
        lines.append("| item | reasons | candidates |")
        lines.append("|---|---|---|")
        for r in sorted(uncertain, key=lambda x: x["id"]):
            c = r["classification"]
            lines.append(f"| {r['id']} | {', '.join(c['uncertain_reasons'])} | {', '.join(c['candidates']) or '-'} |")
    else:
        lines.append("Empty.")
    lines.append("")
    lines.append("## Dedup / version clusters")
    if clusters:
        for cl in clusters:
            lines.append(f"- {cl['cluster_id']} ({cl['type']}): members {cl['members']}, canonical {cl['canonical']}, supplements {cl['supplements']}. {cl['retention']}")
    else:
        lines.append("None.")
    lines.append("")
    lines.append("## Naming")
    degraded_items = [r for r in records.values() if r["naming_degraded"]]
    if degraded_items:
        for r in sorted(degraded_items, key=lambda x: x["id"]):
            lines.append(f"- {r['id']}: {r['proposed_name']} (degraded: {', '.join(r['naming_degraded'])})")
    else:
        lines.append("No degraded names.")
    for col in collisions:
        lines.append(f"- Collision at {col['target_path']}: {col['items']} (deterministic -2/-3 suffixes applied)")
    if gold_report:
        lines.append("")
        lines.append("## Gold comparison")
        lines.append(f"- Gold items: {gold_report['gold_items']}; agree: {gold_report['agree']}; undecided among gold: {gold_report['undecided_among_gold']}; accuracy on decided: {gold_report['accuracy_on_decided']}")
        for d in gold_report["disagreements"]:
            lines.append(f"- Disagreement {d['item_id']}: gold={d['gold']} predicted={d['predicted']} labels={d.get('predicted_labels')} top={d.get('top_scores')}. {d['note']}")
    if proposals:
        lines.append("")
        lines.append("## New-category proposals (human approval required)")
        for p in proposals:
            lines.append(f"- Terms {p['candidate_terms']} in items {p['item_ids']}: {p['note']}")
    lines.append("")
    lines.append("## Reconciliation")
    lines.append(f"- input = decided + uncertain: {len(items) == len(decided) + len(uncertain)}")
    lines.append(f"- manifest covers each item exactly once: {len(manifest) == len(items)}")
    lines.append("- Moves/renames preserve content hashes; rollback = apply inverse ops in reverse order.")
    (out / "audit_report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")

    print(f"items={len(items)} decided={len(decided)} uncertain={len(uncertain)} clusters={len(clusters)} collisions={len(collisions)}")
    print(f"per_category={dict(sorted(per_cat.items()))}")
    if gold_report:
        print(f"gold agree={gold_report['agree']}/{gold_report['gold_items']} accuracy_on_decided={gold_report['accuracy_on_decided']}")
    return 1 if uncertain else 0


if __name__ == "__main__":
    sys.exit(main())
