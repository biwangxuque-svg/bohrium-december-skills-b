#!/usr/bin/env python3
"""compare_docs.py — build alignment / agreement-conflict / silence /
provenance artifacts from per-document extraction JSONs.

Standard library only. Input: a directory of extraction JSON files,
one per document, each shaped as:

  {"document_id": "doc-A", "title": "...",
   "items": [{"item_id": "A-01", "field": "removal_efficiency",
              "label": "Removal efficiency", "kind": "numeric",
              "value": 92.0, "unit": "%", "direction": null,
              "claim_text": "...",
              "conditions": {"task": "...", "material": "...",
                             "pollutant": "...",
                             "metric_definition": "...", "pH": 7.0,
                             "budget": "not reported"},
              "anchor": {"source_document_id": "doc-A",
                         "paragraph_id": "p-012", "quote": "..."}}]}

Outputs (in --out dir):
  alignment-table.csv            field x document cells + anchors
  agreement-conflict-matrix.json pairwise verdicts + comparability
  silence-report.md              fields a document does not report
  provenance-index.json          field -> items -> anchors
  comparison-matrix.md           readable comparison table

Verdicts: agree / partial / conflict_explainable_by_conditions /
conflict_open / noncomparable / silent. Silence is never agreement
or disagreement. Majority vote is never used. Unlike materials,
pollutants/datasets, metric definitions or tasks are noncomparable
and are never pooled.
"""

import argparse
import csv
import itertools
import json
import os
import re
import sys
from difflib import SequenceMatcher

# Blocking comparability keys: a mismatch (or "not reported" where the
# other side reports a value) makes a pair noncomparable for
# quantitative verdicts. Secondary keys may differ; a difference makes
# the pair comparable_with_condition_difference.
BLOCKING_KEYS = ["task", "metric_definition", "material", "pollutant", "dataset"]
SECONDARY_KEYS = ["pH", "temperature_c", "dose", "duration_min", "sample_size",
                  "budget", "baseline", "date", "concentration"]

# Convertible unit families: unit -> (family, factor to canonical).
UNIT_FAMILIES = {
    "%": ("percent", 1.0),
    "percent": ("percent", 1.0),
    "fraction": ("percent", 100.0),
    "ev": ("energy_ev", 1.0),
    "m2/g": ("area_per_mass", 1.0),
    "mg/g": ("mass_per_mass", 1.0),
    "min": ("time_min", 1.0),
    "h": ("time_min", 60.0),
    "": ("unitless", 1.0),
}

NOT_REPORTED = {"not reported", "nr", "n/a", "unknown", "", None}


def norm(v):
    if v is None:
        return None
    if isinstance(v, (int, float)):
        return v
    s = str(v).strip().lower()
    return None if s in NOT_REPORTED else s


def load_extractions(path):
    docs = []
    errors = []
    if os.path.isdir(path):
        files = sorted(f for f in os.listdir(path) if f.endswith(".json"))
        if not files:
            errors.append(f"no .json extraction files in {path}")
        paths = [os.path.join(path, f) for f in files]
    else:
        paths = [path]
    for p in paths:
        try:
            with open(p, encoding="utf-8") as fh:
                data = json.load(fh)
        except Exception as e:  # noqa: BLE001
            errors.append(f"{p}: cannot parse JSON ({e})")
            continue
        doc_id = data.get("document_id")
        if not doc_id:
            errors.append(f"{p}: missing document_id")
            continue
        for item in data.get("items", []):
            anchor = item.get("anchor") or {}
            if not anchor.get("source_document_id") or not anchor.get("paragraph_id"):
                errors.append(
                    f"{p}: item {item.get('item_id', '?')} missing anchor "
                    "source_document_id/paragraph_id")
            if anchor.get("source_document_id") not in (None, doc_id):
                errors.append(
                    f"{p}: item {item.get('item_id', '?')} anchor "
                    f"source_document_id={anchor.get('source_document_id')} "
                    f"!= document_id={doc_id}")
        docs.append(data)
    return docs, errors


def canonical_value(item):
    """Return (value_in_canonical_unit, family) or (None, None)."""
    if item.get("kind") != "numeric" or item.get("value") is None:
        return None, None
    unit = str(item.get("unit") or "").strip().lower()
    fam = UNIT_FAMILIES.get(unit)
    if fam is None:
        return float(item["value"]), f"unit:{unit}"
    family, factor = fam
    return float(item["value"]) * factor, family


def conditions_of(item):
    return item.get("conditions") or {}


def compare_pair(a, b, tolerance):
    """Return verdict dict for two items of the same field."""
    ca, cb = conditions_of(a), conditions_of(b)
    blocking_diffs, secondary_diffs, unreported = [], [], []
    for key in BLOCKING_KEYS:
        va, vb = norm(ca.get(key)), norm(cb.get(key))
        if va is None and vb is None:
            continue
        if va is None or vb is None:
            unreported.append(key)
        elif va != vb:
            blocking_diffs.append({"key": key, "a": ca.get(key), "b": cb.get(key)})
    for key in SECONDARY_KEYS:
        va, vb = norm(ca.get(key)), norm(cb.get(key))
        if va is None and vb is None:
            continue
        if va is None or vb is None:
            unreported.append(key)
        elif va != vb:
            secondary_diffs.append({"key": key, "a": ca.get(key), "b": cb.get(key)})

    va, fa = canonical_value(a)
    vb, fb = canonical_value(b)
    unit_note = None
    if a.get("kind") == "numeric" and b.get("kind") == "numeric":
        if fa != fb:
            blocking_diffs.append({"key": "unit", "a": a.get("unit"), "b": b.get("unit")})
        elif (a.get("unit") or "") != (b.get("unit") or ""):
            unit_note = f"units converted to canonical {fa}"

    if blocking_diffs:
        comparability = "noncomparable"
    elif secondary_diffs:
        comparability = "comparable_with_condition_difference"
    else:
        comparability = "comparable"

    verdict, detail = None, {}
    if comparability == "noncomparable":
        verdict = "noncomparable"
        detail["blocking_differences"] = blocking_diffs
    elif a.get("kind") == "numeric" and b.get("kind") == "numeric" \
            and va is not None and vb is not None:
        denom = max(abs(va), abs(vb), 1e-12)
        rel = abs(va - vb) / denom
        detail["values_canonical"] = [va, vb]
        detail["relative_difference"] = round(rel, 6)
        detail["tolerance"] = tolerance
        if rel <= tolerance:
            verdict = "agree"
        elif secondary_diffs:
            verdict = "conflict_explainable_by_conditions"
            detail["candidate_explanations"] = [
                f"{d['key']}: {d['a']} vs {d['b']}" for d in secondary_diffs]
            detail["note"] = ("condition difference recorded; explanation is a "
                              "candidate until a document's own evidence "
                              "supports it")
        else:
            verdict = "conflict_open"
            detail["note"] = ("values differ beyond tolerance under matching "
                              "recorded conditions; no explanation in the "
                              "extracted materials")
    else:
        da, db = norm(a.get("direction")), norm(b.get("direction"))
        va_s, vb_s = norm(a.get("value")), norm(b.get("value"))
        if da and db:
            if da == db:
                verdict = "agree"
            elif {da, db} == {"supports", "opposes"}:
                verdict = "conflict_explainable_by_conditions" if secondary_diffs \
                    else "conflict_open"
                if secondary_diffs:
                    detail["candidate_explanations"] = [
                        f"{d['key']}: {d['a']} vs {d['b']}" for d in secondary_diffs]
            else:
                verdict = "partial"
        elif va_s is not None and vb_s is not None:
            verdict = "agree" if va_s == vb_s else "partial"
        else:
            verdict = "partial"
            detail["note"] = "insufficient structured values for a firm verdict"

    return {
        "documents": [a["_doc"], b["_doc"]],
        "items": [a.get("item_id"), b.get("item_id")],
        "comparability": comparability,
        "verdict": verdict,
        "secondary_condition_differences": secondary_diffs,
        "unreported_condition_keys": sorted(set(unreported)),
        "unit_note": unit_note,
        "detail": detail,
    }


def tokens(s):
    return set(re.findall(r"[a-z0-9]+", str(s).lower()))


def near_match_candidates(fields):
    """Field-name pairs that look similar but are not identical."""
    out = []
    for f1, f2 in itertools.combinations(sorted(fields), 2):
        t1, t2 = tokens(f1), tokens(f2)
        overlap = len(t1 & t2) / max(1, min(len(t1), len(t2)))
        ratio = SequenceMatcher(None, f1, f2).ratio()
        if overlap >= 0.5 or ratio >= 0.6:
            out.append({
                "fields": [f1, f2],
                "token_overlap": round(overlap, 3),
                "name_similarity": round(ratio, 3),
                "action": "flagged as near-match candidates; NOT merged — "
                          "confirm definitions before any alignment",
            })
    return out


def fmt_cell(item):
    if item is None:
        return "silent (not reported)"
    anchor = item.get("anchor") or {}
    loc = f"[{anchor.get('source_document_id')} {anchor.get('paragraph_id')}]"
    if item.get("kind") == "numeric":
        base = f"{item.get('value')} {item.get('unit') or ''}".strip()
    else:
        base = str(item.get("claim_text") or item.get("value") or "")
    conds = conditions_of(item)
    shown = "; ".join(f"{k}={v}" for k, v in conds.items()
                      if norm(v) is not None)
    return f"{base} ({shown}) {loc}" if shown else f"{base} {loc}"


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("extractions", help="directory (or file) of extraction JSONs")
    ap.add_argument("--out", required=True, help="output directory")
    ap.add_argument("--tolerance", type=float, default=0.05,
                    help="relative numeric tolerance (default 0.05)")
    args = ap.parse_args()

    docs, errors = load_extractions(args.extractions)
    if errors:
        for e in errors:
            print(f"ERROR: {e}", file=sys.stderr)
        return 2
    if len(docs) < 2:
        print("ERROR: need at least 2 documents for comparison", file=sys.stderr)
        return 2

    os.makedirs(args.out, exist_ok=True)
    doc_ids = [d["document_id"] for d in docs]
    by_field = {}
    for d in docs:
        for item in d.get("items", []):
            item = dict(item)
            item["_doc"] = d["document_id"]
            by_field.setdefault(item["field"], []).append(item)
    fields = sorted(by_field)

    # --- alignment table (CSV) ---
    align_path = os.path.join(args.out, "alignment-table.csv")
    with open(align_path, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["field"] + doc_ids + ["notes"])
        for field in fields:
            cells, notes = [], []
            for doc_id in doc_ids:
                items = [i for i in by_field[field] if i["_doc"] == doc_id]
                if not items:
                    cells.append("silent (not reported)")
                elif len(items) == 1:
                    cells.append(fmt_cell(items[0]))
                else:
                    cells.append(" | ".join(fmt_cell(i) for i in items))
                    notes.append(f"{doc_id} reports field {len(items)} times "
                                 "(intra-document multiplicity kept)")
            w.writerow([field] + cells + ["; ".join(notes)])

    # --- agreement / conflict matrix ---
    matrix = {
        "tolerance": args.tolerance,
        "documents": doc_ids,
        "fields": {},
        "near_match_candidates": near_match_candidates(fields),
        "rules": {
            "silence": "silent is neither agreement nor disagreement",
            "majority_vote": "never used; conflicts keep all sides",
            "pooling": "noncomparable pairs are excluded from quantitative verdicts",
        },
    }
    counts = {}
    for field in fields:
        items = by_field[field]
        pairs = []
        for a, b in itertools.combinations(items, 2):
            if a["_doc"] == b["_doc"]:
                continue
            res = compare_pair(a, b, args.tolerance)
            pairs.append(res)
            counts[res["verdict"]] = counts.get(res["verdict"], 0) + 1
        present = sorted({i["_doc"] for i in items})
        silent = [d for d in doc_ids if d not in present]
        matrix["fields"][field] = {
            "present_in": present,
            "silent_in": silent,
            "pairs": pairs,
        }
    matrix["verdict_counts"] = counts
    with open(os.path.join(args.out, "agreement-conflict-matrix.json"),
              "w", encoding="utf-8") as fh:
        json.dump(matrix, fh, ensure_ascii=False, indent=2)

    # --- silence report ---
    lines = ["# Silence report", "",
             "Silence means the document does not report the field. "
             "It is neither agreement nor disagreement.", ""]
    for field in fields:
        silent = matrix["fields"][field]["silent_in"]
        present = matrix["fields"][field]["present_in"]
        lines.append(f"- `{field}`: reported by {', '.join(present) or 'none'}; "
                     f"silent in {', '.join(silent) if silent else 'none'}")
    with open(os.path.join(args.out, "silence-report.md"), "w",
              encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")

    # --- provenance index ---
    provenance = {}
    for field in fields:
        provenance[field] = [
            {"document": i["_doc"], "item_id": i.get("item_id"),
             "anchor": i.get("anchor"), "claim_text": i.get("claim_text")}
            for i in by_field[field]
        ]
    with open(os.path.join(args.out, "provenance-index.json"), "w",
              encoding="utf-8") as fh:
        json.dump(provenance, fh, ensure_ascii=False, indent=2)

    # --- readable comparison matrix ---
    md = ["# Comparison matrix", "",
          f"Documents: {', '.join(doc_ids)}. "
          f"Numeric tolerance: {args.tolerance:.0%} relative. "
          "Every cell carries its conditions and anchor; "
          "`silent (not reported)` is neither agreement nor disagreement.",
          "",
          "| field | " + " | ".join(doc_ids) + " | pair verdicts |",
          "|---|" + "---|" * (len(doc_ids) + 1)]
    for field in fields:
        cells = []
        for doc_id in doc_ids:
            items = [i for i in by_field[field] if i["_doc"] == doc_id]
            cells.append("<br>".join(fmt_cell(i) for i in items)
                         if items else "silent (not reported)")
        verdicts = "; ".join(
            f"{p['documents'][0]}–{p['documents'][1]}: {p['verdict']}"
            for p in matrix["fields"][field]["pairs"]) or "single-source"
        md.append(f"| `{field}` | " + " | ".join(cells) + f" | {verdicts} |")
    if matrix["near_match_candidates"]:
        md += ["", "## Near-match candidates (flagged, not merged)", ""]
        for nm in matrix["near_match_candidates"]:
            md.append(f"- `{nm['fields'][0]}` vs `{nm['fields'][1]}` "
                      f"(token overlap {nm['token_overlap']}, "
                      f"name similarity {nm['name_similarity']}) — {nm['action']}")
    with open(os.path.join(args.out, "comparison-matrix.md"), "w",
              encoding="utf-8") as fh:
        fh.write("\n".join(md) + "\n")

    print(f"documents: {len(doc_ids)} ({', '.join(doc_ids)})")
    print(f"fields: {len(fields)}")
    print(f"verdict counts: {json.dumps(counts, ensure_ascii=False)}")
    print(f"near-match candidates: {len(matrix['near_match_candidates'])}")
    print(f"outputs written to {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
