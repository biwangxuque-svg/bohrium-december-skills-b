#!/usr/bin/env python3
"""Parse an extracted literature document into faithful structured JSON.

Inputs (auto-detected):
  * layout JSON  {"pages":[{"page":1,"width":W,"height":H,
                   "lines":[{"x0","y0","x1","y1","size","text"}]}]}
    (produced by pdf_text_extract.py or any richer extractor;
     coordinates use a top-left origin, y grows downward)
  * paged text   plain text with `=== PAGE n ===` markers
    (reading order is taken as-is; column reconstruction is
     impossible without coordinates and this is reported)

What it does:
  1. strips running headers/footers and page numbers (logged, never
     silently deleted)
  2. reconstructs reading order for multi-column pages (layout mode):
     full-width lines act as separators; between separators the page
     is read column by column
  3. joins hyphenated line breaks (each join logged)
  4. detects title/authors/affiliations/abstract/keywords, section
     hierarchy, tables (incl. continued tables), figure captions and
     in-text references, numbered formulas, footnotes, supplementary
     pointers, and the reference list (parsed to authors/year/title/
     venue/DOI where present)
  5. reports damage honestly: garbled lines, missing pages, empty
     (possibly scanned) pages, unreadable regions are flagged, never
     reconstructed by guessing
  6. anchors every element to {page, line_start, line_end, block}
     and validates the result (required fields, anchor coverage,
     reference parse rate)

Usage: parse_document.py INPUT OUTPUT.json [--md OUTPUT.md]
Exit codes: 0 parsed (possibly partial, see validation), 2 bad input.
"""
import json
import re
import sys

MATH_CHARS = set("∑∫√≤≥±×÷αβγδεζηθλμπρστφχψωΔΩ∞→←∂∇∈≈≠·")
SECTION_WORDS = (
    "introduction|background|methods?|materials and methods|results?|"
    "discussion|conclusions?|references|bibliography|acknowledg\\w*|"
    "abstract|keywords|appendix|experimental|"
    "引言|绪论|方法|实验|结果|讨论|结论|参考文献|摘要|关键词|致谢|附录"
)
RE_SECTION_NUM = re.compile(r"^(\d+(?:\.\d+)*)\.?\s+([A-Z\u4e00-\u9fff].{1,80})$")
RE_SECTION_WORD = re.compile(rf"^(?:{SECTION_WORDS})\b.*$", re.IGNORECASE)
RE_TABLE_CAP = re.compile(
    r"^(?:Table|表)\s*(\d+)\s*(?:[.:：]| {2})\s*(.*)$", re.IGNORECASE)
RE_TABLE_LOOSE = re.compile(r"^(?:Table|表)\s*(\d+)\s+(.*)$", re.IGNORECASE)
RE_FIG_CAP = re.compile(
    r"^(?:Fig\.|图)\s*(\d+)\s+(.*)$|^(?:Figure)\s*(\d+)\s*(?:[.:：]| {2})\s*(.*)$",
    re.IGNORECASE)
RE_EQ_NUM = re.compile(r"\((\d+)\)\s*$")
RE_DOI = re.compile(r"10\.\d{4,9}/[^\s,;]+")
RE_YEAR = re.compile(r"\b(19|20)\d{2}\b")
RE_PAGENUM = re.compile(r"^[-–—\s]*\d{1,4}[-–—\s]*$")
RE_AFFIL = re.compile(
    r"university|institute|department|laborator|college|school of|"
    r"academy|hospital|大学|学院|研究院|研究所|实验室|医院", re.IGNORECASE)


def norm_key(text):
    return re.sub(r"\d+", "#", re.sub(r"\s+", " ", text.strip().lower()))


def _author_like(text):
    """Heuristic: name lists (initials pattern or short capitalized list)."""
    t = text.strip()
    if re.search(r"([A-Z]\.\s*){1,3}[A-Z][a-z]+(\s*,\s*([A-Z]\.\s*){1,3}[A-Z][a-z]+)+", t):
        return True
    words = t.replace(",", " ").split()
    if 1 <= len(words) <= 12 and "," in t:
        caps = sum(1 for w in words if w[:1].isupper() or w in ("and", "&"))
        return caps / len(words) >= 0.7
    return False


# ---------------------------------------------------------------- input

def load_input(path):
    with open(path, encoding="utf-8", errors="replace") as f:
        raw = f.read()
    if path.endswith(".json") or raw.lstrip().startswith("{"):
        data = json.loads(raw)
        pages = []
        for p in data.get("pages", []):
            lines = []
            for ln in p.get("lines", []):
                lines.append({
                    "x0": float(ln.get("x0", 0)), "y0": float(ln.get("y0", 0)),
                    "x1": float(ln.get("x1", 0)), "y1": float(ln.get("y1", 0)),
                    "size": float(ln.get("size", 10)),
                    "text": ln.get("text", "")})
            pages.append({"page": int(p.get("page", len(pages) + 1)),
                          "width": float(p.get("width", 612)),
                          "height": float(p.get("height", 792)),
                          "lines": lines})
        return "layout", pages, data.get("extractor", "layout JSON")
    pages = []
    cur = None
    for line in raw.splitlines():
        m = re.match(r"^===\s*PAGE\s+(\d+)\s*===$", line.strip(), re.IGNORECASE)
        if m:
            cur = {"page": int(m.group(1)), "width": 612.0, "height": 792.0,
                   "lines": []}
            pages.append(cur)
        elif cur is not None:
            cur["lines"].append({"x0": 0.0, "y0": len(cur["lines"]) * 12.0,
                                 "x1": 500.0, "y1": len(cur["lines"]) * 12.0 + 10,
                                 "size": 10.0, "text": line})
    if not pages:
        pages = [{"page": 1, "width": 612.0, "height": 792.0, "lines":
                  [{"x0": 0.0, "y0": i * 12.0, "x1": 500.0, "y1": i * 12.0 + 10,
                    "size": 10.0, "text": t} for i, t in enumerate(raw.splitlines())]}]
    return "text", pages, "paged text (no coordinates)"


# ------------------------------------------------------- headers/footers

def strip_margins(pages, mode):
    stripped = []
    counts = {}
    for p in pages:
        for ln in p["lines"]:
            if mode == "layout":
                top = ln["y0"] < 0.08 * p["height"]
                bottom = ln["y1"] > 0.92 * p["height"]
                zone = "header" if top else ("footer" if bottom else None)
            else:
                zone = None
            if zone:
                counts.setdefault(norm_key(ln["text"]), []).append((p["page"], zone))
    repeated = {k for k, v in counts.items() if len({pg for pg, _ in v}) >= 2}
    for p in pages:
        kept = []
        n = len(p["lines"])
        for i, ln in enumerate(p["lines"]):
            t = ln["text"].strip()
            kind = None
            if mode == "layout":
                if (ln["y0"] < 0.08 * p["height"] or ln["y1"] > 0.92 * p["height"]) \
                        and RE_PAGENUM.match(t):
                    kind = "pagenum"
                elif ln["y0"] < 0.08 * p["height"] and norm_key(t) in repeated:
                    kind = "header"
                elif ln["y1"] > 0.92 * p["height"] and norm_key(t) in repeated:
                    kind = "footer"
            else:
                if i in (0, n - 1) and RE_PAGENUM.match(t) and t:
                    kind = "pagenum"
            if kind:
                stripped.append({"page": p["page"], "kind": kind, "text": t,
                                 "reason": "repeated margin line" if kind != "pagenum"
                                 else "page number in margin zone"})
            else:
                kept.append(ln)
        p["lines"] = kept
    if mode == "text" and len(pages) >= 2:
        firsts = {}
        for p in pages:
            nonempty = [ln for ln in p["lines"] if ln["text"].strip()]
            if nonempty:
                firsts.setdefault(norm_key(nonempty[0]["text"]), []).append(p["page"])
        rep = {k for k, v in firsts.items() if len(v) >= 2}
        for p in pages:
            nonempty = [ln for ln in p["lines"] if ln["text"].strip()]
            if nonempty and norm_key(nonempty[0]["text"]) in rep:
                stripped.append({"page": p["page"], "kind": "header",
                                 "text": nonempty[0]["text"].strip(),
                                 "reason": "repeated first line across pages"})
                p["lines"].remove(nonempty[0])
    return stripped


# -------------------------------------------------------- reading order

def order_lines(page, mode):
    """Column-major reading order via gutter detection (XY-cut style).

    The gutter is found from narrow lines' x0 clusters; lines crossing
    the gutter (titles, abstracts, full-width blocks) act as
    separators that flush the current two-column segment.
    """
    lines = [ln for ln in page["lines"]]
    if mode != "layout":
        return lines
    width = page["width"] or 612.0
    lines.sort(key=lambda l: (round(l["y0"] / 3), l["x0"]))
    narrow = [l for l in lines if (l["x1"] - l["x0"]) < 0.5 * width
              and l["text"].strip()]
    gutter = None
    if len(narrow) >= 4:
        xs = sorted(l["x0"] for l in narrow)
        best_gap, split_x = 30.0, None
        for a, b in zip(xs, xs[1:]):
            if b - a > best_gap:
                best_gap, split_x = b - a, (a + b) / 2
        if split_x is not None:
            left = [l for l in narrow if l["x0"] < split_x]
            right = [l for l in narrow if l["x0"] >= split_x]
            if left and right:
                def median(vals):
                    vals = sorted(vals)
                    n = len(vals)
                    return vals[n // 2] if n % 2 else (vals[n // 2 - 1] + vals[n // 2]) / 2
                left_edge = median([l["x1"] for l in left])
                right_edge = median([l["x0"] for l in right])
                if right_edge > left_edge - 10:
                    gutter = (left_edge + right_edge) / 2
    if gutter is None:
        return lines

    def crosses(l):
        return l["x0"] < gutter - 5 and l["x1"] > gutter + 5

    ordered, seg = [], []

    def flush(seg):
        left = sorted((l for l in seg if (l["x0"] + l["x1"]) / 2 < gutter),
                      key=lambda l: (l["y0"], l["x0"]))
        right = sorted((l for l in seg if (l["x0"] + l["x1"]) / 2 >= gutter),
                       key=lambda l: (l["y0"], l["x0"]))
        for l in left:
            l["col"] = 0
        for l in right:
            l["col"] = 1
        return left + right

    for l in lines:
        if crosses(l) and l["text"].strip():
            ordered.extend(flush(seg)); seg = []
            l["col"] = -1
            ordered.append(l)
        else:
            seg.append(l)
    ordered.extend(flush(seg))
    return ordered


# ------------------------------------------------------------- assembly

def is_garbled(text):
    if "�" in text:
        return True
    if not text.strip():
        return False
    bad = sum(1 for ch in text if ord(ch) < 32 and ch not in "\t")
    sym = sum(1 for ch in text if not ch.isalnum() and ch not in " .,;:()[]%-+/='\"")
    return bad > 0 or sym / max(len(text), 1) > 0.35


def assemble(pages, mode):
    """Return flat ordered line records with anchors, plus damage list."""
    records, damage = [], []
    seen_pages = [p["page"] for p in pages]
    for expected in range(min(seen_pages), max(seen_pages) + 1):
        if expected not in seen_pages:
            damage.append({"page": expected, "kind": "missing_page",
                           "detail": f"page {expected} absent from input",
                           "anchor": None})
    for p in pages:
        ordered = order_lines(p, mode)
        nonempty = [l for l in ordered if l["text"].strip()]
        if not nonempty:
            damage.append({"page": p["page"], "kind": "empty_page",
                           "detail": "no extractable text (possible scanned/"
                                     "image-only page; OCR required)",
                           "anchor": {"page": p["page"], "line_start": None,
                                      "line_end": None, "block": f"p{p['page']}"}})
        for i, l in enumerate(ordered):
            rec = {"page": p["page"], "idx": i, "text": l["text"],
                   "size": l["size"], "y0": l["y0"], "x0": l["x0"],
                   "col": l.get("col"),
                   "anchor": {"page": p["page"], "line_start": i,
                              "line_end": i, "block": f"p{p['page']}b{i}"}}
            if l["text"].strip() and is_garbled(l["text"]):
                damage.append({"page": p["page"], "kind": "garbled_line",
                               "detail": "unreadable/garbled characters preserved "
                                         "verbatim; not reconstructed",
                               "anchor": rec["anchor"]})
            records.append(rec)
    return records, damage


def _starts_block(text):
    """Lines that begin a new structural block (heading/caption/etc.)."""
    t = text.strip()
    if len(t) < 120 and RE_SECTION_NUM.match(t):
        return True
    if len(t) < 80 and RE_SECTION_WORD.match(t):
        return True
    if RE_TABLE_CAP.match(t) or RE_FIG_CAP.match(t):
        return True
    if re.match(r"^(abstract|keywords?|references|bibliography|摘要|关键词|参考文献)\b",
                t, re.IGNORECASE):
        return True
    if re.match(r"^\[\d+\]\s", t):
        return True
    if re.match(r"^[*†‡]\s", t):
        return True
    if len(t) < 160 and RE_EQ_NUM.search(t) and \
            sum(1 for ch in t if ch in MATH_CHARS or ch in "=<>") >= 1:
        return True
    return False


def _is_formula_line(text):
    t = text.strip()
    return len(t) < 160 and bool(RE_EQ_NUM.search(t)) and \
        sum(1 for ch in t if ch in MATH_CHARS or ch in "=<>") >= 1


def _is_heading_line(text):
    t = text.strip()
    if re.match(r"^(abstract|keywords?|摘要|关键词)\s*[:：]", t, re.IGNORECASE):
        return False  # labelled content line, not a bare heading
    if len(t) < 120 and RE_SECTION_NUM.match(t):
        return True
    if len(t) < 80 and RE_SECTION_WORD.match(t):
        return True
    if RE_TABLE_CAP.match(t) or RE_FIG_CAP.match(t):
        return True
    return False


def _is_table_row(text):
    return len(split_cells(text)) >= 2


def join_paragraphs(records):
    paras = []
    cur = None
    for r in records:
        t = r["text"]
        if not t.strip():
            if cur:
                paras.append(cur); cur = None
            continue
        if cur is None:
            cur = {"lines": [r], "joins": []}
            continue
        prev = cur["lines"][-1]
        gap_break = (r["page"] == prev["page"]
                     and (r["y0"] - prev["y0"]) > 1.9 * max(prev["size"], 10)
                     and not prev["text"].rstrip().endswith("-"))
        size_break = abs(r["size"] - prev["size"]) >= 2.0
        block_break = _starts_block(t) or _is_formula_line(prev["text"]) \
            or _is_heading_line(prev["text"]) \
            or (_is_table_row(t) and _is_table_row(prev["text"])) \
            or (_is_table_row(prev["text"]) and not _is_table_row(t)
                and _is_heading_line(cur["lines"][0]["text"]))
        affil_break = bool(RE_AFFIL.search(t)) and len(cur["lines"]) <= 3 \
            and not RE_AFFIL.search(prev["text"])
        col_break = prev.get("col") in (0, 1) and r.get("col") in (0, 1) \
            and prev["col"] != r["col"]
        if gap_break or size_break or block_break or affil_break or col_break:
            paras.append(cur)
            cur = {"lines": [r], "joins": []}
        else:
            if prev["text"].rstrip().endswith("-") and t.strip()[:1].islower():
                cur["joins"].append({"page": prev["page"],
                                     "line": prev["idx"],
                                     "kind": "hyphenation_join"})
            cur["lines"].append(r)
    if cur:
        paras.append(cur)
    out = []
    for i, p in enumerate(paras):
        texts = []
        for j, r in enumerate(p["lines"]):
            t = r["text"].strip()
            if j > 0 and p["lines"][j - 1]["text"].rstrip().endswith("-") \
                    and t[:1].islower():
                texts[-1] = texts[-1][:-1] + t
            else:
                texts.append(t)
        out.append({
            "id": f"P{i + 1}", "text": " ".join(texts),
            "joins": p["joins"],
            "anchor": {"page": p["lines"][0]["page"],
                       "line_start": p["lines"][0]["idx"],
                       "line_end": p["lines"][-1]["idx"],
                       "block": p["lines"][0]["anchor"]["block"]},
            "_lines": p["lines"]})
    return out


# ------------------------------------------------------------- structure

def split_cells(text):
    parts = re.split(r"\s{2,}|\t|\|", text.strip())
    return [p.strip() for p in parts if p.strip() != ""]


def parse_references(paras):
    refs = []
    for p in paras:
        text = p["text"]
        entries = re.split(r"(?=\[\d+\]\s)|(?=^\d+\.\s)", text)
        for e in entries:
            e = e.strip()
            if len(e) < 15:
                continue
            e = re.sub(r"^\[\d+\]\s*", "", e)
            e = re.sub(r"^\d+\.\s*", "", e)
            year_m = RE_YEAR.search(e)
            doi_m = RE_DOI.search(e)
            authors = title = venue = None
            if year_m:
                authors = e[:year_m.start()].strip(" .,")
                rest = e[year_m.end():].strip(" .,")
                tparts = re.split(r"\.\s+", rest, maxsplit=1)
                title = tparts[0].strip() if tparts else None
                venue = tparts[1].strip() if len(tparts) > 1 else None
            status = "full" if (authors and year_m and title) else (
                "partial" if year_m else "raw_only")
            refs.append({
                "id": f"R{len(refs) + 1}", "raw": e,
                "authors": authors, "year": int(year_m.group(0)) if year_m else None,
                "title": title, "venue": venue,
                "doi": doi_m.group(0).rstrip(".") if doi_m else None,
                "parse_status": status, "anchor": p["anchor"]})
    return refs


def build_structure(records, paras, mode):
    doc = {"metadata": {}, "sections": [], "tables": [], "figures": [],
           "formulas": [], "footnotes": [], "references": [],
           "supplementary": []}
    para_texts = [p["text"] for p in paras]

    # --- metadata: title/authors/affiliations/abstract/keywords
    page1 = [r for r in records if r["page"] == min(r["page"] for r in records)
             and r["text"].strip()]
    meta = doc["metadata"]
    consumed = set()          # paragraph indices
    consumed_blocks = set()   # record block ids consumed as metadata
    if mode == "layout" and page1:
        maxsize = max(r["size"] for r in page1)
        title_lines = [r for r in page1 if r["size"] >= maxsize - 0.5]
        title_lines = title_lines[:3]
        meta["title"] = " ".join(r["text"].strip() for r in title_lines)
        meta["title_anchor"] = title_lines[0]["anchor"]
        consumed_blocks.update(r["anchor"]["block"] for r in title_lines)
        after = [r for r in page1
                 if r["anchor"]["block"] not in consumed_blocks]
        authors, affils = [], []
        for r in after[:6]:
            if RE_SECTION_WORD.match(r["text"].strip()) or \
                    r["text"].strip().lower().startswith("abstract"):
                break
            if RE_AFFIL.search(r["text"]):
                affils.append(r["text"].strip())
            elif _author_like(r["text"]):
                authors.append(r["text"].strip())
            else:
                break
            consumed_blocks.add(r["anchor"]["block"])
        meta["authors"] = authors
        meta["affiliations"] = affils
    # abstract / keywords from paragraphs
    for i, p in enumerate(paras):
        t = p["text"]
        if re.match(r"^(abstract|摘要)\b", t, re.IGNORECASE):
            body = re.sub(r"^(abstract|摘要)\s*[:：]?\s*", "", t, flags=re.I)
            meta["abstract"] = body
            meta["abstract_anchor"] = p["anchor"]
            consumed.add(i)
        km = re.match(r"^(keywords?|关键词)\s*[:：]\s*(.+)$", t, re.IGNORECASE)
        if km:
            meta["keywords"] = [k.strip() for k in re.split(r"[;,，；]", km.group(2))]
            consumed.add(i)
        dm = RE_DOI.search(t)
        if dm and "doi" not in meta and i < 6:
            meta["doi"] = dm.group(0).rstrip(".")
    if mode == "text" and page1:
        title_lines, authors, affils = [], [], []
        stage = "title"
        for r in page1[:10]:
            t = r["text"].strip()
            if re.match(r"^(abstract|摘要)\b", t, re.IGNORECASE):
                break
            if stage == "title" and _author_like(t):
                stage = "authors"
            if stage == "title" and RE_AFFIL.search(t):
                stage = "affils"
            if stage == "title":
                title_lines.append(r)
            elif stage == "authors":
                if RE_AFFIL.search(t):
                    stage = "affils"; affils.append(t)
                elif _author_like(t):
                    authors.append(t)
                else:
                    break
            else:
                if RE_AFFIL.search(t):
                    affils.append(t)
                else:
                    break
            consumed_blocks.add(r["anchor"]["block"])
        if title_lines:
            meta["title"] = " ".join(r["text"].strip() for r in title_lines)
            meta["title_anchor"] = title_lines[0]["anchor"]
        if authors:
            meta["authors"] = authors
        if affils:
            meta["affiliations"] = affils

    # --- sections, tables, figures, formulas, footnotes
    current = None
    in_refs = False
    ref_paras = []
    i = 0
    def para_consumed(idx, p):
        if idx in consumed:
            return True
        blocks = {r["anchor"]["block"] for r in p["_lines"]}
        return bool(blocks) and blocks <= consumed_blocks

    while i < len(paras):
        p = paras[i]
        t = p["text"].strip()
        if para_consumed(i, p) and not in_refs:
            i += 1
            continue
        mtab = RE_TABLE_CAP.match(t)
        if not mtab:
            loose = RE_TABLE_LOOSE.match(t)
            if loose and i + 1 < len(paras) and \
                    len(split_cells(paras[i + 1]["text"])) >= 2:
                mtab = loose
        mfig = RE_FIG_CAP.match(t)
        msec = RE_SECTION_NUM.match(t)
        is_ref_head = bool(re.match(r"^(references|bibliography|参考文献)\b",
                                    t, re.IGNORECASE))
        if is_ref_head:
            in_refs = True
            current = None
            i += 1
            continue
        if in_refs:
            ref_paras.append(p)
            i += 1
            continue
        if mtab and len(t) < 300:
            num = int(mtab.group(1))
            continued = "continu" in t.lower() or "续" in t
            rows = []
            j = i + 1
            while j < len(paras):
                pt = paras[j]["text"].strip()
                if RE_TABLE_CAP.match(pt) or RE_FIG_CAP.match(pt) or \
                        RE_SECTION_NUM.match(pt) or \
                        (len(pt) < 80 and RE_SECTION_WORD.match(pt)):
                    break
                cells = split_cells(pt)
                if len(cells) >= 2:
                    rows.append(cells)
                    j += 1
                else:
                    break
            table = {"id": f"T{num}", "number": num, "caption": t,
                     "anchor": p["anchor"], "columns": rows[0] if rows else [],
                     "rows": rows[1:] if len(rows) > 1 else [],
                     "units": {}, "notes": [], "continued_from": None}
            if table["columns"]:
                for c in table["columns"]:
                    um = re.search(r"\(([^)]+)\)\s*$", c)
                    if um:
                        table["units"][c] = um.group(1)
            if continued:
                for prev in doc["tables"]:
                    if prev["number"] == num:
                        prev["rows"].extend(table["rows"])
                        table["continued_from"] = prev["id"]
                        break
            doc["tables"].append(table)
            i = j
            continue
        if mfig and len(t) < 400:
            num = int(mfig.group(1) or mfig.group(3))
            doc["figures"].append({"id": f"F{num}", "number": num,
                                    "caption": t, "anchor": p["anchor"],
                                    "in_text_refs": []})
            i += 1
            continue
        if msec and len(t) < 120:
            level = msec.group(1).count(".") + 1
            current = {"id": f"S{len(doc['sections']) + 1}", "level": level,
                       "number": msec.group(1), "title": msec.group(2).strip(),
                       "anchor": p["anchor"], "paragraphs": []}
            doc["sections"].append(current)
            i += 1
            continue
        if re.match(r"^(supplementary|supporting information|补充材料)\b", t,
                    re.IGNORECASE):
            doc["supplementary"].append({"text": t, "anchor": p["anchor"]})
            i += 1
            continue
        if RE_SECTION_WORD.match(t) and len(t) < 80:
            current = {"id": f"S{len(doc['sections']) + 1}", "level": 1,
                       "number": None, "title": t, "anchor": p["anchor"],
                       "paragraphs": []}
            doc["sections"].append(current)
            i += 1
            continue
        if re.match(r"^[*†‡]\s", t) or re.match(r"^\d+\s+[A-Z]", t) and \
                p["anchor"]["page"] and len(t) < 200 and \
                any(r["size"] < 9 for r in p["_lines"]):
            doc["footnotes"].append({
                "id": f"FN{len(doc['footnotes']) + 1}",
                "marker": t.split()[0], "text": t, "anchor": p["anchor"]})
            i += 1
            continue
        eq = RE_EQ_NUM.search(t)
        if (eq and len(t) < 200) or (sum(1 for ch in t if ch in MATH_CHARS) >= 2
                                     and len(t) < 200):
            doc["formulas"].append({
                "id": f"EQ{len(doc['formulas']) + 1}",
                "number": eq.group(1) if eq else None, "text": t,
                "symbols": sorted({ch for ch in t if ch in MATH_CHARS}),
                "anchor": p["anchor"]})
            i += 1
            continue
        if re.search(r"supplementary|supporting information|补充材料", t, re.I):
            doc["supplementary"].append({"text": t, "anchor": p["anchor"]})
        if current is None:
            current = {"id": "S0", "level": 0, "number": None,
                       "title": "(front matter)", "anchor": p["anchor"],
                       "paragraphs": []}
            doc["sections"].append(current)
        current["paragraphs"].append(
            {"id": p["id"], "text": p["text"], "joins": p["joins"],
             "anchor": p["anchor"]})
        i += 1

    # figure in-text references
    for fig in doc["figures"]:
        pat = re.compile(rf"\bFig(?:ure)?\.?\s*{fig['number']}\b|图\s*{fig['number']}\b")
        for s in doc["sections"]:
            for p in s["paragraphs"]:
                if pat.search(p["text"]):
                    fig["in_text_refs"].append(p["anchor"])
    doc["references"] = parse_references(ref_paras)
    return doc


def validate(doc, records, damage, mode):
    elements = []
    for s in doc["sections"]:
        elements.append(s)
        elements.extend(s["paragraphs"])
    elements += doc["tables"] + doc["figures"] + doc["formulas"] \
        + doc["footnotes"] + doc["references"]
    anchored = sum(1 for e in elements if e.get("anchor"))
    refs = doc["references"]
    parsed = sum(1 for r in refs if r["parse_status"] in ("full", "partial"))
    joins = sum(len(p.get("joins", [])) for s in doc["sections"]
                for p in s["paragraphs"])
    warnings = []
    if mode == "text":
        warnings.append("text mode: no coordinates, column reading order "
                        "taken as-is and not reconstructed")
    if damage:
        warnings.append(f"{len(damage)} damage item(s) flagged; affected "
                        "regions are marked, not reconstructed")
    return {
        "required_fields": {
            "title": bool(doc["metadata"].get("title")),
            "authors": bool(doc["metadata"].get("authors")),
            "abstract": bool(doc["metadata"].get("abstract")),
            "sections": len(doc["sections"]) > 0,
            "references": len(refs) > 0},
        "anchor_coverage": round(anchored / len(elements), 3) if elements else 0,
        "elements_total": len(elements),
        "reference_parse_rate": round(parsed / len(refs), 3) if refs else None,
        "hyphenation_joins": joins,
        "damage_items": len(damage),
        "reading_order_mode": "column-reconstructed" if mode == "layout" else "as-is",
        "warnings": warnings}


def to_markdown(doc, validation):
    m = doc["metadata"]
    out = [f"# {m.get('title', '(no title detected)')}", ""]
    if m.get("authors"):
        out.append("**Authors:** " + "; ".join(m["authors"]))
    if m.get("affiliations"):
        out.append("**Affiliations:** " + "; ".join(m["affiliations"]))
    if m.get("abstract"):
        out += ["", "## Abstract", m["abstract"]]
    if m.get("keywords"):
        out += ["", "**Keywords:** " + ", ".join(m["keywords"])]
    for s in doc["sections"]:
        if s["level"] == 0:
            continue
        heading = f"{s.get('number') or ''} {s['title']}".strip()
        out += ["", "#" * (s["level"] + 1) + " " + heading]
        for p in s["paragraphs"]:
            out += ["", p["text"]]
    for t in doc["tables"]:
        out += ["", f"**{t['caption']}**", ""]
        if t["columns"]:
            out.append("| " + " | ".join(t["columns"]) + " |")
            out.append("|" + "---|" * len(t["columns"]))
            for r in t["rows"]:
                out.append("| " + " | ".join(r) + " |")
    for f in doc["figures"]:
        out += ["", f"**{f['caption']}**"]
    if doc["references"]:
        out += ["", "## References"]
        for r in doc["references"]:
            out.append(f"- [{r['id']}] {r['raw']}")
    out += ["", "---", f"Validation: anchor_coverage={validation['anchor_coverage']}, "
            f"reference_parse_rate={validation['reference_parse_rate']}, "
            f"damage_items={validation['damage_items']}"]
    return "\n".join(out) + "\n"


def main(argv):
    if len(argv) < 3:
        print(__doc__)
        return 2
    src, out_path = argv[1], argv[2]
    md_path = None
    if "--md" in argv:
        md_path = argv[argv.index("--md") + 1]
    try:
        mode, pages, extractor = load_input(src)
    except (OSError, json.JSONDecodeError) as e:
        print(f"bad input: {e}", file=sys.stderr)
        return 2
    stripped = strip_margins(pages, mode)
    records, damage = assemble(pages, mode)
    paras = join_paragraphs(records)
    doc = build_structure(records, paras, mode)
    validation = validate(doc, records, damage, mode)
    result = {
        "schema_version": "1.0",
        "source": {"file": src, "pages_total": len(pages),
                   "extraction": {"mode": mode, "tool": extractor}},
        **doc,
        "stripped": stripped,
        "damage": damage,
        "validation": validation}
    for s in result["sections"]:
        for p in s["paragraphs"]:
            p.pop("_lines", None)
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=1)
    if md_path:
        with open(md_path, "w", encoding="utf-8") as f:
            f.write(to_markdown(doc, validation))
    print(f"mode={mode} pages={len(pages)} sections={len(doc['sections'])} "
          f"tables={len(doc['tables'])} figures={len(doc['figures'])} "
          f"formulas={len(doc['formulas'])} refs={len(doc['references'])} "
          f"anchor_coverage={validation['anchor_coverage']} "
          f"ref_parse_rate={validation['reference_parse_rate']} "
          f"damage={len(damage)} -> {out_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
