#!/usr/bin/env python3
"""Mechanical citation-integrity audit for a manuscript (stdlib only).

Usage:
    python3 citation_audit.py <manuscript.txt|md> [--refs <refs.txt>] [--json <out.json>]

What it checks (mechanical layer only — semantic support is judged
by the reviewer against the provided sources, see SKILL.md):
  1. every in-text citation marker resolves to a bibliography entry
     (dangling markers are errors);
  2. every bibliography entry is cited at least once
     (uncited entries are warnings);
  3. duplicate bibliography keys (errors);
  4. author-year markers whose surname matches an entry but whose
     year does not (possible year mismatch, errors);
  5. an inventory of numbers appearing in sentences that carry a
     citation marker, for manual value/unit/condition matching
     against the cited source.

Citation styles recognized:
  - numeric bracket markers: [1], [1,3], [1-3], [1–3]
  - author-year markers: (Smith, 2020), (Smith & Jones, 2021),
    (Smith et al., 2022), and full-width variants （张三，2020）

If --refs is omitted, the bibliography is taken from the section
after a "References" / "Bibliography" / "参考文献" heading in the
manuscript file. Numbered entries ([1] ... or 1. ...) and
author-year entries are both parsed.

Exit code: 0 when no integrity errors are found, 1 otherwise
(uncited entries alone do not fail the run; they are warnings).

Limits (honest): superscript-number styles without brackets,
footnote citations, and narrative citations ("Smith (2020)
showed...") are not parsed; mixed styles are flagged as a warning
for human review. The number inventory is a finding aid, not a
verdict — matching each number to its source value is manual work.
"""
import argparse
import json
import re
import sys

NUMERIC_MARKER = re.compile(r"\[(\d+(?:\s*[-–—,，]\s*\d+)*)\]")
AUTHOR_YEAR = re.compile(
    r"[(（]\s*"
    r"([A-Z][A-Za-z'’\-]+|[\u4e00-\u9fff]{2,4})"
    r"(?:\s*(?:&|and|和)\s*(?:[A-Z][A-Za-z'’\-]+|[\u4e00-\u9fff]{2,4}))?"
    r"(?:\s+et al\.?|等)?"
    r"\s*[,，]\s*((?:19|20)\d{2})[a-z]?\s*[)）]"
)
REFS_HEADING = re.compile(
    r"^#{0,6}\s*(References|Bibliography|参考文献)\s*$", re.M | re.I
)
NUMBERED_ENTRY = re.compile(r"^\s*\[(\d+)\]\s*(.*)$")
PLAIN_NUMBERED_ENTRY = re.compile(r"^\s*(\d+)[.)]\s+(.*)$")
YEAR = re.compile(r"\b((?:19|20)\d{2})\b")
NUMBER_TOKEN = re.compile(
    r"(?:p\s*[<=>]\s*0?\.\d+|n\s*=\s*\d[\d,]*|"
    r"\d[\d,]*(?:\.\d+)?\s*(?:%|months?|weeks?|days?|years?|min|mm|cm|km|mL|mg|kg|"
    r"h|s|g|L|m|天|周|个月|年|倍)?)"
)
SENTENCE_SPLIT = re.compile(r"(?<=[.!?。！？])\s+")


def expand_numeric(spec):
    keys = []
    for part in re.split(r"[,，]", spec):
        part = part.strip()
        m = re.match(r"^(\d+)\s*[-–—]\s*(\d+)$", part)
        if m:
            lo, hi = int(m.group(1)), int(m.group(2))
            if 0 < hi - lo <= 50:
                keys.extend(str(i) for i in range(lo, hi + 1))
            else:
                keys.append(part)
        elif part:
            keys.append(part)
    return keys


def split_refs(text):
    m = REFS_HEADING.search(text)
    if not m:
        return text, ""
    return text[: m.start()], text[m.end():]


def parse_entries(refs_text):
    entries = []
    current = None
    for raw in refs_text.splitlines():
        line = raw.strip()
        if not line:
            continue
        m = NUMBERED_ENTRY.match(line) or PLAIN_NUMBERED_ENTRY.match(line)
        if m:
            current = {"number": m.group(1), "text": m.group(2).strip()}
            entries.append(current)
        elif current is not None and _looks_like_continuation(line):
            current["text"] += " " + line
        else:
            current = {"number": None, "text": line}
            entries.append(current)
    for e in entries:
        text = e["text"]
        years = YEAR.findall(text)
        e["years"] = years
        e["year"] = years[0] if years else None
        surname = re.match(r"([A-Z][A-Za-z'’\-]+|[\u4e00-\u9fff]{2,4})", text)
        e["surname"] = surname.group(1) if surname else None
        if e["number"] is not None:
            e["key"] = e["number"]
        elif e["surname"] and e["year"]:
            e["key"] = f"{e['surname'].lower()} {e['year']}"
        else:
            e["key"] = text[:40]
    return entries


def _looks_like_continuation(line):
    return line[:1].islower() or line.startswith(("http", "doi", "DOI"))


def find_markers(body):
    numeric = []
    for m in NUMERIC_MARKER.finditer(body):
        numeric.extend(expand_numeric(m.group(1)))
    author_year = [
        {"surname": m.group(1), "year": m.group(2)}
        for m in AUTHOR_YEAR.finditer(body)
    ]
    return numeric, author_year


def number_inventory(body):
    inventory = []
    cleaned = body.replace("\n", " ")
    for sentence in SENTENCE_SPLIT.split(cleaned):
        s = sentence.strip()
        if not s:
            continue
        markers = []
        for m in NUMERIC_MARKER.finditer(s):
            markers.extend("[" + k + "]" for k in expand_numeric(m.group(1)))
        for m in AUTHOR_YEAR.finditer(s):
            markers.append(f"({m.group(1)}, {m.group(2)})")
        if not markers:
            continue
        bare = AUTHOR_YEAR.sub(" ", NUMERIC_MARKER.sub(" ", s))
        numbers = [n.strip().rstrip(",") for n in NUMBER_TOKEN.findall(bare) if n.strip()]
        numbers = [n for n in numbers if not re.fullmatch(r"(?:19|20)\d{2}", n)]
        if numbers:
            inventory.append(
                {
                    "sentence": s[:220],
                    "markers": markers,
                    "numbers": numbers,
                }
            )
    return inventory


def audit(body, refs_text):
    entries = parse_entries(refs_text)
    numeric_markers, ay_markers = find_markers(body)
    errors = []
    warnings = []

    by_number = {}
    by_surname = {}
    seen_keys = {}
    for e in entries:
        if e["key"] in seen_keys:
            errors.append(
                {"type": "duplicate_entry_key", "key": e["key"],
                 "detail": "bibliography contains this key more than once"}
            )
        seen_keys[e["key"]] = e
        if e["number"] is not None:
            by_number[e["number"]] = e
        if e["surname"]:
            by_surname.setdefault(e["surname"].lower(), []).append(e)

    cited_keys = set()
    for n in sorted(set(numeric_markers), key=lambda x: (len(x), x)):
        if n in by_number:
            cited_keys.add(by_number[n]["key"])
        else:
            errors.append(
                {"type": "dangling_marker", "marker": f"[{n}]",
                 "detail": "in-text numeric marker has no bibliography entry"}
            )
    for mk in ay_markers:
        surname = mk["surname"].lower()
        candidates = by_surname.get(surname, [])
        match = [e for e in candidates if mk["year"] in e["years"]]
        if match:
            cited_keys.add(match[0]["key"])
        elif candidates:
            errors.append(
                {"type": "year_mismatch",
                 "marker": f"({mk['surname']}, {mk['year']})",
                 "detail": "surname matches bibliography entry "
                           + ", ".join(
                               f"{e['surname']} {e['year']}" for e in candidates
                           )
                           + " but the year differs"}
            )
            cited_keys.add(candidates[0]["key"])
        else:
            errors.append(
                {"type": "dangling_marker",
                 "marker": f"({mk['surname']}, {mk['year']})",
                 "detail": "in-text author-year marker has no bibliography entry"}
            )

    for e in entries:
        if e["key"] not in cited_keys:
            warnings.append(
                {"type": "uncited_entry", "key": e["key"],
                 "detail": "bibliography entry is never cited in the text"}
            )
    if numeric_markers and ay_markers:
        warnings.append(
            {"type": "mixed_citation_styles",
             "detail": "both numeric and author-year markers appear; "
                       "confirm the journal style allows this"}
        )
    if not entries:
        errors.append(
            {"type": "no_bibliography",
             "detail": "no bibliography entries were found to resolve markers against"}
        )

    marker_counts = {}
    for n in numeric_markers:
        marker_counts[f"[{n}]"] = marker_counts.get(f"[{n}]", 0) + 1
    for mk in ay_markers:
        k = f"({mk['surname']}, {mk['year']})"
        marker_counts[k] = marker_counts.get(k, 0) + 1

    return {
        "entries_parsed": len(entries),
        "markers_found": len(numeric_markers) + len(ay_markers),
        "marker_counts": marker_counts,
        "errors": errors,
        "warnings": warnings,
        "number_inventory": number_inventory(body),
        "pass": not errors,
    }


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("manuscript")
    ap.add_argument("--refs", default=None)
    ap.add_argument("--json", default=None)
    args = ap.parse_args()

    with open(args.manuscript, encoding="utf-8") as f:
        text = f.read()
    if args.refs:
        with open(args.refs, encoding="utf-8") as f:
            refs_text = f.read()
        body = text
    else:
        body, refs_text = split_refs(text)

    report = audit(body, refs_text)
    report["manuscript"] = args.manuscript
    out = json.dumps(report, ensure_ascii=False, indent=2)
    if args.json:
        with open(args.json, "w", encoding="utf-8") as f:
            f.write(out + "\n")
    print(out)
    return 0 if report["pass"] else 1


if __name__ == "__main__":
    sys.exit(main())
