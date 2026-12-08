#!/usr/bin/env python3
"""compare_docs.py v2 — multi-document comparison & integration driver.

Standard library only. Builds a common-field comparison matrix from
per-document extraction JSONs, tests comparability (task, metric
definition, units, material, pollutant/dataset, budget) before any
quantitative verdict, classifies field relations （一致/冲突/互补/缺失）,
quantifies conflicts with structured candidate explanations and
evidence grades, reconciles coverage cell by cell, and fills the case
output_contract into result.json.

Modes:
  build (default):
    python3 compare_docs.py <extractions_dir> --out /app/output \
        [--case /input/case.json] [--workorder /input/comparison-workorder.json] \
        [--dictionary field-dictionary.json] [--alignments alignments.json] \
        [--dispositions dispositions.json] [--tolerance 0.05]
  init (provisional artifact set, before extraction):
    python3 compare_docs.py --init --case /input/case.json --out /app/output
  verify (independent re-check from delivered files):
    python3 compare_docs.py --verify --out /app/output [--case /input/case.json]

Exit codes: build/init exit 0 whenever the artifact set was written
(status in result.json carries ok/partial); exit 2 only when the
output directory is unwritable. verify exits 0 on PASS, 1 on FAIL.
Malformed extractions never abort the build: offending items are
quarantined and named; the matrix is built from what remains.
"""

import argparse
import csv
import itertools
import json
import os
import re
import shutil
import sys
from difflib import SequenceMatcher

# Blocking comparability keys (organizer revision v2): a mismatch, or
# a key reported on one side and unreported on the other, blocks any
# quantitative verdict for the pair. Both-sides-absent is not blocking
# (the field does not involve that key). Unit family is also blocking.
BLOCKING_KEYS = ["task", "metric_definition", "material", "pollutant",
                 "dataset", "budget"]

# Convertible unit families: unit -> (family, factor, offset);
# canonical = value * factor + offset.
UNIT_FAMILIES = {
    "%": ("percent", 1.0, 0.0), "percent": ("percent", 1.0, 0.0),
    "fraction": ("percent", 100.0, 0.0), "ratio": ("percent", 100.0, 0.0),
    "ev": ("energy_ev", 1.0, 0.0), "mev": ("energy_ev", 0.001, 0.0),
    "m2/g": ("area_per_mass", 1.0, 0.0), "cm2/g": ("area_per_mass", 0.0001, 0.0),
    "mg/g": ("mass_per_mass", 1.0, 0.0), "g/kg": ("mass_per_mass", 1.0, 0.0),
    "min": ("time_min", 1.0, 0.0), "h": ("time_min", 60.0, 0.0),
    "s": ("time_min", 1.0 / 60.0, 0.0),
    "mg/l": ("mass_conc", 1.0, 0.0), "g/l": ("mass_conc", 1000.0, 0.0),
    "ug/l": ("mass_conc", 0.001, 0.0), "µg/l": ("mass_conc", 0.001, 0.0),
    "mol/l": ("molar_conc", 1.0, 0.0), "mmol/l": ("molar_conc", 0.001, 0.0),
    "k": ("temperature_k", 1.0, 0.0), "°c": ("temperature_k", 1.0, 273.15),
    "degc": ("temperature_k", 1.0, 273.15), "celsius": ("temperature_k", 1.0, 273.15),
    "nm": ("length_nm", 1.0, 0.0), "um": ("length_nm", 1000.0, 0.0),
    "µm": ("length_nm", 1000.0, 0.0),
    "": ("unitless", 1.0, 0.0), "dimensionless": ("unitless", 1.0, 0.0),
}

NOT_REPORTED = {"not reported", "nr", "n/a", "unknown", "not stated", "", None}
KNOWN_NON_EXTRACTION = {"case.json", "field-dictionary.json", "alignments.json",
                        "dispositions.json", "comparison-workorder.json",
                        "workorder.json", "result.json"}

KEY_KIND = {
    "ph": "condition_difference", "temperature_c": "condition_difference",
    "temperature": "condition_difference", "dose": "condition_difference",
    "duration_min": "condition_difference", "duration": "condition_difference",
    "concentration": "condition_difference", "pressure": "condition_difference",
    "sample_size": "sample_difference", "population": "sample_difference",
    "sample": "sample_difference", "n": "sample_difference",
    "method": "method_difference", "baseline": "method_difference",
    "instrument": "method_difference", "protocol": "method_difference",
    "date": "date_difference", "version": "date_difference",
    "year": "date_difference",
    "metric_definition": "definition_difference",
    "definition": "definition_difference",
}


def norm(v):
    if v is None:
        return None
    if isinstance(v, bool):
        return str(v).lower()
    if isinstance(v, (int, float)):
        return float(v)
    s = str(v).strip().lower()
    if s in NOT_REPORTED:
        return None
    try:
        return float(s)
    except ValueError:
        return s


def dump(obj, path):
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(obj, fh, ensure_ascii=False, indent=2, sort_keys=True)
        fh.write("\n")


def load_json(path):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def tokens(s):
    return set(re.findall(r"[a-z0-9]+", str(s).lower()))


# ------------------------------------------------------------------ inputs
def load_case(path):
    if path and os.path.isfile(path):
        try:
            data = load_json(path)
            return data if isinstance(data, dict) else {}
        except Exception:
            return {}
    return {}


def find_default(explicit, candidates):
    if explicit:
        return explicit if os.path.isfile(explicit) else None
    for c in candidates:
        if c and os.path.isfile(c):
            return c
    return None


def load_dictionary(dict_path, workorder_path):
    dictionary = {"version": "derived", "fields": {}}
    source = "derived from extraction items"
    if workorder_path:
        try:
            wo = load_json(workorder_path)
            for f in wo.get("fields", []) or []:
                if isinstance(f, str):
                    dictionary["fields"][f] = {}
                elif isinstance(f, dict) and f.get("field"):
                    dictionary["fields"][f["field"]] = {
                        k: v for k, v in f.items() if k != "field"}
            if dictionary["fields"]:
                source = f"workorder {os.path.basename(workorder_path)}"
        except Exception:
            pass
    if dict_path:
        try:
            data = load_json(dict_path)
            fields = data.get("fields", data) if isinstance(data, dict) else {}
            if isinstance(fields, dict):
                for k, v in fields.items():
                    if isinstance(v, dict):
                        dictionary["fields"][k] = v
                dictionary["version"] = data.get("version", "file")
                source = f"dictionary file {os.path.basename(dict_path)}"
        except Exception:
            pass
    return dictionary, source


def load_alignments(path):
    decisions = []
    if path:
        try:
            data = load_json(path)
            decisions = data.get("decisions", []) if isinstance(data, dict) else []
        except Exception:
            decisions = []
    return [d for d in decisions if isinstance(d, dict) and d.get("fields")]


def load_dispositions(path):
    out = {}
    if path:
        try:
            data = load_json(path)
            for d in (data.get("dispositions", []) if isinstance(data, dict) else []):
                if isinstance(d, dict) and d.get("pair"):
                    out[d["pair"]] = d
        except Exception:
            pass
    return out


def anchor_locator(anchor):
    for key in ("paragraph_id", "locator", "section", "table", "figure", "page"):
        if anchor.get(key):
            return str(anchor[key])
    return None


def load_extractions(path):
    """Tolerant load. Returns (docs, quarantine, issues, change_log)."""
    docs, quarantine, issues, change_log = [], [], [], []
    if os.path.isdir(path):
        files = sorted(f for f in os.listdir(path) if f.endswith(".json"))
        paths = [os.path.join(path, f) for f in files]
    elif os.path.isfile(path):
        paths = [path]
    else:
        return [], [], [f"extractions path not found: {path}"], []
    for p in paths:
        base = os.path.basename(p)
        try:
            data = load_json(p)
        except Exception as e:  # noqa: BLE001
            issues.append(f"{base}: cannot parse JSON ({e}); file quarantined")
            quarantine.append({"file": base, "reason": f"unparseable JSON: {e}"})
            continue
        if not isinstance(data, dict) or not data.get("document_id"):
            if base not in KNOWN_NON_EXTRACTION:
                issues.append(f"{base}: no document_id; skipped as non-extraction")
            continue
        doc_id = str(data["document_id"])
        doc = {"document_id": doc_id, "title": data.get("title"),
               "items": [], "headings": data.get("headings") or [],
               "heading_coverage": data.get("heading_coverage") or {},
               "extraction_gaps": data.get("extraction_gaps") or [],
               "field_gaps": data.get("field_gaps") or {},
               "mechanism_notes": [], "_file": base}
        seen_ids = {}
        for idx, raw in enumerate(data.get("items", []) or []):
            if not isinstance(raw, dict):
                quarantine.append({"file": base, "document": doc_id,
                                   "reason": f"item #{idx} is not an object"})
                continue
            item = dict(raw)
            item_id = item.get("item_id")
            if not item_id:
                item_id = f"{doc_id}-item-{idx + 1}"
                item["item_id"] = item_id
                change_log.append(f"{doc_id}: synthesized missing item_id {item_id}")
            if item_id in seen_ids:
                seen_ids[item_id] += 1
                new_id = f"{item_id}#{seen_ids[item_id]}"
                change_log.append(f"{doc_id}: duplicate item_id {item_id} "
                                  f"disambiguated to {new_id}")
                item["item_id"] = item_id = new_id
            else:
                seen_ids[item_id] = 1
            if not item.get("field"):
                quarantine.append({"file": base, "document": doc_id,
                                   "item_id": item_id, "reason": "missing field"})
                continue
            anchor = item.get("anchor") or {}
            if anchor.get("source_document_id") != doc_id:
                quarantine.append({
                    "file": base, "document": doc_id, "item_id": item_id,
                    "reason": f"anchor source_document_id="
                              f"{anchor.get('source_document_id')} != {doc_id}"})
                continue
            loc = anchor_locator(anchor)
            if not loc:
                quarantine.append({"file": base, "document": doc_id,
                                   "item_id": item_id,
                                   "reason": "anchor has no paragraph_id/locator"})
                continue
            anchor = dict(anchor)
            anchor["paragraph_id"] = loc
            item["anchor"] = anchor
            kind = item.get("kind")
            if kind not in ("numeric", "claim", "categorical"):
                if isinstance(item.get("value"), (int, float)):
                    kind = "numeric"
                elif item.get("direction"):
                    kind = "claim"
                else:
                    kind = "categorical"
                item["kind"] = kind
                change_log.append(f"{doc_id} {item_id}: kind inferred as {kind}")
            if kind == "numeric":
                v = item.get("value")
                if isinstance(v, str):
                    try:
                        item["value"] = float(v)
                        change_log.append(f"{doc_id} {item_id}: value coerced "
                                          f"from string {v!r}")
                    except ValueError:
                        quarantine.append({"file": base, "document": doc_id,
                                           "item_id": item_id,
                                           "reason": f"numeric value not parseable: {v!r}"})
                        continue
                elif not isinstance(v, (int, float)):
                    quarantine.append({"file": base, "document": doc_id,
                                       "item_id": item_id,
                                       "reason": "numeric item without numeric value"})
                    continue
            item["_doc"] = doc_id
            doc["items"].append(item)
        for note in data.get("mechanism_notes", []) or []:
            if not isinstance(note, dict) or not note.get("note_id"):
                issues.append(f"{doc_id}: mechanism note without note_id dropped")
                continue
            na = note.get("anchor") or {}
            if na.get("source_document_id") != doc_id or not anchor_locator(na):
                issues.append(f"{doc_id}: mechanism note {note['note_id']} "
                              "anchor invalid; dropped")
                continue
            doc["mechanism_notes"].append(note)
        docs.append(doc)
    docs.sort(key=lambda d: d["document_id"])
    return docs, quarantine, issues, change_log


# ------------------------------------------------------------------ compare
def canonical_value(item):
    if item.get("kind") != "numeric" or item.get("value") is None:
        return None, None, None
    unit = str(item.get("unit") or "").strip().lower()
    fam = UNIT_FAMILIES.get(unit)
    if fam is None:
        return float(item["value"]), f"unit:{unit}", None
    family, factor, offset = fam
    conv = None
    if factor != 1.0 or offset != 0.0:
        conv = f"{item['value']} {item.get('unit')} -> {float(item['value']) * factor + offset} ({family})"
    return float(item["value"]) * factor + offset, family, conv


def conditions_of(item):
    return item.get("conditions") or {}


def scope_of(item):
    return item.get("condition_scope") or {}


def scopes_disjoint(a, b):
    """Return list of scope keys whose [lo,hi] ranges do not overlap."""
    out = []
    for key, ra in scope_of(a).items():
        rb = scope_of(b).get(key)
        if isinstance(ra, (list, tuple)) and isinstance(rb, (list, tuple)) \
                and len(ra) == 2 and len(rb) == 2:
            try:
                if float(ra[1]) < float(rb[0]) or float(rb[1]) < float(ra[0]):
                    out.append(key)
            except (TypeError, ValueError):
                pass
    return out


def classify_key(key):
    return KEY_KIND.get(str(key).lower(), "condition_difference")


def grade_explanation(key, docs_by_id, item_a, item_b):
    """Evidence grade for a candidate explanation key."""
    key_toks = tokens(key)
    for doc_id in (item_a["_doc"], item_b["_doc"]):
        for note in docs_by_id[doc_id].get("mechanism_notes", []):
            if str(note.get("about_key", "")).lower() == str(key).lower() \
                    or key_toks & tokens(note.get("text", "")):
                return "direct", {"note_id": note["note_id"],
                                  "anchor": note.get("anchor")}
    for doc_id in (item_a["_doc"], item_b["_doc"]):
        for item in docs_by_id[doc_id]["items"]:
            if item.get("kind") == "claim" and \
                    key_toks & tokens(item.get("claim_text", "")):
                return "indirect", {"item_id": item["item_id"],
                                    "anchor": item.get("anchor")}
    return "none", None


def compare_pair(a, b, tolerance, dictionary, docs_by_id):
    ca, cb = conditions_of(a), conditions_of(b)
    blocking_diffs, secondary_diffs = [], []
    unreported_blocking, unreported_secondary = [], []
    for key in sorted(set(ca) | set(cb)):
        va, vb = norm(ca.get(key)), norm(cb.get(key))
        if va is None and vb is None:
            continue
        if va is None or vb is None:
            (unreported_blocking if key in BLOCKING_KEYS
             else unreported_secondary).append(key)
        elif va != vb:
            entry = {"key": key, "a": ca.get(key), "b": cb.get(key)}
            (blocking_diffs if key in BLOCKING_KEYS
             else secondary_diffs).append(entry)
    for key in scopes_disjoint(a, b):
        secondary_diffs.append({"key": f"scope:{key}",
                                "a": scope_of(a).get(key),
                                "b": scope_of(b).get(key)})
    # dictionary-required keys missing on both sides still block pooling
    field_def = (dictionary.get("fields") or {}).get(a["field"]) or {}
    for key in field_def.get("required_condition_keys", []) or []:
        if key in BLOCKING_KEYS and norm(ca.get(key)) is None \
                and norm(cb.get(key)) is None:
            unreported_blocking.append(key)

    va, fa, conv_a = canonical_value(a)
    vb, fb, conv_b = canonical_value(b)
    conversions = [c for c in (conv_a, conv_b) if c]
    if a.get("kind") == "numeric" and b.get("kind") == "numeric" and fa != fb:
        blocking_diffs.append({"key": "unit", "a": a.get("unit"),
                               "b": b.get("unit")})

    if blocking_diffs:
        comparability = "noncomparable"
    elif unreported_blocking:
        comparability = "noncomparable_unreported"
    elif secondary_diffs:
        comparability = "comparable_with_condition_difference"
    else:
        comparability = "comparable"

    def explanations():
        out = []
        for d in secondary_diffs:
            key = d["key"].replace("scope:", "")
            grade, ev = grade_explanation(key, docs_by_id, a, b)
            entry = {"key": d["key"], "a": d["a"], "b": d["b"],
                     "kind": classify_key(key), "evidence_grade": grade}
            if ev:
                entry["evidence"] = ev
            out.append(entry)
        return out

    verdict, detail = None, {}
    if conversions:
        detail["unit_conversions"] = conversions
    if comparability.startswith("noncomparable"):
        verdict = "noncomparable"
        if blocking_diffs:
            detail["blocking_differences"] = blocking_diffs
        if unreported_blocking:
            detail["unreported_blocking_keys"] = sorted(set(unreported_blocking))
            detail["note"] = ("blocking condition unreported on at least one "
                              "side; pair retained side by side, excluded "
                              "from quantitative verdicts")
    elif a.get("proposition_id") and b.get("proposition_id") \
            and a["proposition_id"] != b["proposition_id"]:
        verdict = "complementary"
        detail["note"] = ("items address different sub-propositions "
                          f"({a['proposition_id']} vs {b['proposition_id']}); "
                          "coverage is complementary, not contradictory")
    elif a.get("kind") == "numeric" and b.get("kind") == "numeric" \
            and va is not None and vb is not None:
        tol = field_def.get("tolerance", tolerance)
        denom = max(abs(va), abs(vb))
        rel = 0.0 if denom == 0 else abs(va - vb) / denom
        detail["values_canonical"] = [va, vb]
        detail["absolute_difference"] = round(abs(va - vb), 6)
        detail["relative_difference"] = round(rel, 6)
        detail["ratio"] = round(va / vb, 6) if vb else None
        detail["tolerance"] = tol
        if rel <= tol:
            verdict = "agree"
        elif secondary_diffs:
            verdict = "conflict_explainable_by_conditions"
            detail["candidate_explanations"] = explanations()
            detail["note"] = ("condition difference recorded; explanation is a "
                              "candidate until a document's own evidence "
                              "supports it (see evidence_grade)")
        else:
            verdict = "conflict_open"
            detail["note"] = ("values differ beyond tolerance under matching "
                              "recorded conditions; no explanation in the "
                              "extracted materials")
    else:
        da, db = norm(a.get("direction")), norm(b.get("direction"))
        disjoint = scopes_disjoint(a, b)
        if da and db:
            if {da, db} == {"supports", "opposes"}:
                if secondary_diffs:
                    verdict = "conflict_explainable_by_conditions"
                    detail["candidate_explanations"] = explanations()
                else:
                    verdict = "conflict_open"
            elif da == db:
                if disjoint:
                    verdict = "complementary"
                    detail["note"] = (f"same direction under disjoint scopes "
                                      f"({', '.join(disjoint)}); coverage is "
                                      "complementary")
                else:
                    verdict = "agree"
            else:
                verdict = "partial"
                detail["note"] = "same broad direction, different strength"
        else:
            va_s, vb_s = norm(a.get("value")), norm(b.get("value"))
            if va_s is not None and vb_s is not None and va_s == vb_s:
                verdict = "agree"
            elif va_s is not None and vb_s is not None:
                oppositions = field_def.get("oppositions") or []
                pair = {str(va_s), str(vb_s)}
                if any(set(map(str, o)) == pair for o in oppositions
                       if isinstance(o, (list, tuple))):
                    verdict = "conflict_explainable_by_conditions" \
                        if secondary_diffs else "conflict_open"
                    if secondary_diffs:
                        detail["candidate_explanations"] = explanations()
                elif tokens(va_s) <= tokens(vb_s) or tokens(vb_s) <= tokens(va_s):
                    verdict = "partial"
                    detail["note"] = "one categorical value qualifies the other"
                else:
                    verdict = "partial"
                    detail["note"] = ("categorical values differ; no opposition "
                                      "declared in the field dictionary")
            elif disjoint:
                verdict = "complementary"
                detail["note"] = (f"disjoint scopes ({', '.join(disjoint)}) "
                                  "with no opposed direction")
            else:
                verdict = "partial"
                detail["note"] = "insufficient structured values for a firm verdict"

    return {
        "pair": f"{a['item_id']}|{b['item_id']}",
        "documents": [a["_doc"], b["_doc"]],
        "items": [a["item_id"], b["item_id"]],
        "comparability": comparability,
        "verdict": verdict,
        "secondary_condition_differences": secondary_diffs,
        "unreported_condition_keys": sorted(
            set(unreported_blocking) | set(unreported_secondary)),
        "detail": detail,
    }


# ------------------------------------------------------------------ alignment
def alignment_candidates(by_field, decisions):
    decided = {}
    for d in decisions:
        decided[tuple(sorted(map(str, d["fields"])))] = d
    fields = sorted(by_field)
    defs = {}
    for f in fields:
        defs[f] = {norm(conditions_of(i).get("metric_definition"))
                   for i in by_field[f]}
        defs[f].discard(None)
    out = []
    for f1, f2 in itertools.combinations(fields, 2):
        t1, t2 = tokens(f1), tokens(f2)
        overlap = len(t1 & t2) / max(1, min(len(t1), len(t2)))
        ratio = SequenceMatcher(None, f1, f2).ratio()
        same_def = bool(defs[f1] & defs[f2])
        kinds = {i.get("kind") for i in by_field[f1]} & \
                {i.get("kind") for i in by_field[f2]}
        signals = []
        if overlap >= 0.5:
            signals.append(f"field-name token overlap {overlap:.2f}")
        if ratio >= 0.6:
            signals.append(f"field-name similarity {ratio:.2f}")
        if same_def:
            signals.append("identical metric_definition across documents "
                           "（异名同义 candidate)")
        if signals and kinds:
            d = decided.get((f1, f2))
            out.append({"fields": [f1, f2], "signals": signals,
                        "decided": bool(d),
                        "decision": (d or {}).get("decision"),
                        "basis": (d or {}).get("basis"),
                        "canonical_field": (d or {}).get("canonical_field")})
    return out


def apply_merges(docs, decisions, change_log):
    merges = {}
    for d in decisions:
        if d.get("decision") == "merged" and d.get("canonical_field"):
            for f in d["fields"]:
                if str(f) != str(d["canonical_field"]):
                    merges[str(f)] = str(d["canonical_field"])
    applied = []
    for doc in docs:
        for item in doc["items"]:
            if item["field"] in merges:
                item["original_field"] = item["field"]
                item["field"] = merges[item["field"]]
                applied.append(f"{item['item_id']}: {item['original_field']} "
                               f"-> {item['field']}")
    if applied:
        change_log.append("alignment merges applied: " + "; ".join(applied))
    return merges


# ------------------------------------------------------------------ artifacts
def fmt_cell(item):
    if item is None:
        return "silent (not reported)"
    anchor = item.get("anchor") or {}
    loc = f"[{item.get('item_id')} · {anchor.get('source_document_id')} " \
          f"{anchor.get('paragraph_id')}]"
    if item.get("kind") == "numeric":
        base = f"{item.get('value')} {item.get('unit') or ''}".strip()
    else:
        base = str(item.get("claim_text") or item.get("value") or "")
    conds = conditions_of(item)
    shown = "; ".join(f"{k}={v}" for k, v in sorted(conds.items())
                      if norm(v) is not None)
    return f"{base} ({shown}) {loc}" if shown else f"{base} {loc}"


def build_matrix(docs, dictionary, tolerance, dispositions, flags):
    docs_by_id = {d["document_id"]: d for d in docs}
    doc_ids = [d["document_id"] for d in docs]
    by_field = {}
    for d in docs:
        for item in d["items"]:
            by_field.setdefault(item["field"], []).append(item)
    fields = sorted(by_field)

    matrix = {"tolerance_default": tolerance, "documents": doc_ids,
              "fields": {}, "rules": {
                  "silence": "silent is neither agreement nor disagreement",
                  "majority_vote": "never used; conflicts keep all sides",
                  "pooling": "noncomparable pairs are excluded from "
                             "quantitative verdicts; unlike datasets/dyes "
                             "are never pooled",
                  "blocking_keys": BLOCKING_KEYS + ["unit family"]}}
    counts, intra_conflicts, conversions_all = {}, [], []
    disposition_flags = []
    for field in fields:
        items = sorted(by_field[field], key=lambda i: (i["_doc"], i["item_id"]))
        pairs = []
        for a, b in itertools.combinations(items, 2):
            res = compare_pair(a, b, tolerance, dictionary, docs_by_id)
            if a["_doc"] == b["_doc"]:
                if res["verdict"].startswith("conflict"):
                    intra_conflicts.append({
                        "field": field, "document": a["_doc"],
                        "items": res["items"], "verdict": res["verdict"],
                        "detail": res["detail"],
                        "anchors": [a.get("anchor"), b.get("anchor")]})
                continue
            disp = dispositions.get(res["pair"]) or \
                dispositions.get(f"{res['items'][1]}|{res['items'][0]}")
            if disp and res["verdict"].startswith("conflict"):
                res["disposition"] = validate_disposition(
                    disp, docs_by_id, disposition_flags)
            pairs.append(res)
            counts[res["verdict"]] = counts.get(res["verdict"], 0) + 1
            conversions_all += res["detail"].get("unit_conversions", [])
        present = sorted({i["_doc"] for i in items})
        silent = [d for d in doc_ids if d not in present]
        matrix["fields"][field] = {"present_in": present,
                                   "silent_in": silent, "pairs": pairs}
    matrix["verdict_counts"] = counts
    matrix["intra_document_conflicts"] = intra_conflicts
    flags += disposition_flags
    return matrix, by_field, fields, conversions_all


def validate_disposition(disp, docs_by_id, flags):
    disposition = disp.get("disposition", "candidate_explanations_listed")
    out = {"disposition": disposition, "note": disp.get("note")}
    if disposition == "explained":
        ev = disp.get("evidence_anchor") or {}
        ok = False
        if ev.get("note_id"):
            for doc in docs_by_id.values():
                for note in doc.get("mechanism_notes", []):
                    if note["note_id"] == ev["note_id"]:
                        ok = True
                        out["evidence"] = {"note_id": ev["note_id"],
                                           "anchor": note.get("anchor")}
        elif ev.get("source_document_id") in docs_by_id and anchor_locator(ev):
            ok = True
            out["evidence"] = {"anchor": ev}
        if not ok:
            flags.append(f"disposition for {disp.get('pair')}: 'explained' "
                         "without a resolvable evidence anchor; downgraded "
                         "to candidate_explanations_listed")
            out["disposition"] = "candidate_explanations_listed"
            out["downgraded"] = True
    return out


def field_relations(matrix, by_field):
    relations = {}
    for field, fdata in matrix["fields"].items():
        verdicts = [p["verdict"] for p in fdata["pairs"]]
        present, silent = fdata["present_in"], fdata["silent_in"]
        rel = []
        if any(v == "agree" for v in verdicts):
            rel.append("consensus")
        if any(v.startswith("conflict") for v in verdicts):
            rel.append("conflict")
        if any(v == "complementary" for v in verdicts):
            rel.append("complementary")
        if any(v == "noncomparable" for v in verdicts):
            rel.append("noncomparable")
        if len(present) == 1:
            rel.append("single_source")
        if silent:
            rel.append("silence")
        agree_docs = sorted({d for p in fdata["pairs"] if p["verdict"] == "agree"
                             for d in p["documents"]})
        comparable_pairs = [p for p in fdata["pairs"]
                            if p["verdict"] != "noncomparable"]
        if any(p["verdict"] == "conflict_open" for p in fdata["pairs"]):
            strength = "contested"
        elif len(agree_docs) >= 3 and comparable_pairs and \
                all(p["verdict"] == "agree" for p in comparable_pairs):
            strength = "strong"
        elif len(agree_docs) >= 2:
            strength = "moderate"
        else:
            strength = "weak"
        if "conflict" in rel:
            headline = "conflict"
        elif "complementary" in rel and "consensus" in rel:
            headline = "consensus+complementary"
        elif "complementary" in rel:
            headline = "complementary"
        elif "consensus" in rel:
            headline = "consensus"
        elif "single_source" in rel:
            headline = "single-source"
        else:
            headline = "noncomparable"
        relations[field] = {
            "headline": headline, "relations": rel,
            "present_in": present, "silent_in": silent,
            "consensus": {"supporting_docs": agree_docs,
                          "n_sources": len(agree_docs),
                          "strength": strength,
                          "note": "source counts report coverage, not truth; "
                                  "majority vote is never used"},
            "verdict_counts": {v: verdicts.count(v) for v in sorted(set(verdicts))},
        }
    return relations


def terminology(by_field, candidates):
    table = {}
    for field in sorted(by_field):
        labels, defs = {}, {}
        for item in by_field[field]:
            labels.setdefault(item["_doc"], set()).add(
                str(item.get("label") or item.get("original_field") or field))
            d = norm(conditions_of(item).get("metric_definition"))
            if d is not None:
                defs.setdefault(item["_doc"], set()).add(str(d))
        all_defs = sorted({d for s in defs.values() for d in s})
        table[field] = {
            "labels_by_document": {k: sorted(v) for k, v in sorted(labels.items())},
            "metric_definitions_by_document": {k: sorted(v)
                                               for k, v in sorted(defs.items())},
            "distinct_metric_definitions": all_defs,
            "homonym_risk": len(all_defs) > 1,
            "homonym_note": ("same field name carries >1 metric definition "
                             "（同名异义）; cross-definition pairs are "
                             "noncomparable" if len(all_defs) > 1 else None),
        }
    return {"fields": table, "alignment_candidates": candidates}


def coverage(docs, by_field, fields, quarantine):
    doc_ids = [d["document_id"] for d in docs]
    cells = {}
    totals = {"reported": 0, "silent_not_reported": 0, "silent_unreadable": 0}
    for field in fields:
        cells[field] = {}
        present = {i["_doc"] for i in by_field[field]}
        for doc in docs:
            did = doc["document_id"]
            if did in present:
                status = "reported"
            elif field in (doc.get("field_gaps") or {}):
                status = "silent_unreadable"
            else:
                status = "silent_not_reported"
            cells[field][did] = status
            totals[status] += 1
    headings = {}
    unmapped = []
    for doc in docs:
        hc = doc.get("heading_coverage") or {}
        hs = doc.get("headings") or []
        missing = [h for h in hs if h not in hc]
        headings[doc["document_id"]] = {
            "total": len(hs), "mapped": len(hs) - len(missing),
            "unmapped": missing,
            "by_status": {s: sum(1 for v in hc.values()
                                 if isinstance(v, dict)
                                 and v.get("status") == s)
                          for s in ("extracted", "out_of_scope", "gap")}}
        unmapped += [f"{doc['document_id']}: {h}" for h in missing]
    loaded = sum(len(d["items"]) for d in docs)
    return {"cells": cells,
            "totals": {**totals, "cells_total": len(fields) * len(doc_ids)},
            "items": {"in_matrix": loaded, "quarantined": len(quarantine)},
            "headings": headings, "unmapped_headings": unmapped,
            "reconciled": totals["reported"] + totals["silent_not_reported"]
                          + totals["silent_unreadable"]
                          == len(fields) * len(doc_ids)}


def make_statements(matrix, relations, by_field):
    statements = []
    n = 0

    def add(kind, field, text, item_ids, docs, strength=None):
        nonlocal n
        n += 1
        statements.append({"statement_id": f"S-{n:02d}", "kind": kind,
                           "field": field, "text": text,
                           "item_ids": sorted(set(item_ids)),
                           "documents": sorted(set(docs)),
                           "evidence_strength": strength})

    items_by_id = {i["item_id"]: i for items in by_field.values() for i in items}
    for field in sorted(matrix["fields"]):
        fdata = matrix["fields"][field]
        rel = relations[field]
        items = by_field[field]
        agree_pairs = [p for p in fdata["pairs"] if p["verdict"] == "agree"]
        if agree_pairs:
            cons = rel["consensus"]
            vals = []
            for p in agree_pairs:
                vals += p["detail"].get("values_canonical", [])
            vtxt = (f"canonical values {sorted(set(vals))}" if vals
                    else "same direction/value")
            add("consensus", field,
                f"Field `{field}`: {', '.join(cons['supporting_docs'])} agree "
                f"(n={cons['n_sources']} sources, strength {cons['strength']}); "
                f"{vtxt}.",
                [i for p in agree_pairs for i in p["items"]],
                cons["supporting_docs"], cons["strength"])
        for p in fdata["pairs"]:
            a, b = items_by_id[p["items"][0]], items_by_id[p["items"][1]]
            if p["verdict"].startswith("conflict"):
                det = p["detail"]
                quant = ""
                if "absolute_difference" in det:
                    quant = (f"abs diff {det['absolute_difference']}, "
                             f"rel diff {det['relative_difference']:.1%}, "
                             f"ratio {det['ratio']}; ")
                expl = "; ".join(
                    f"{e['key']}: {e['a']} vs {e['b']} "
                    f"({e['kind']}, evidence {e['evidence_grade']})"
                    for e in det.get("candidate_explanations", []))
                disp = (p.get("disposition") or {}).get(
                    "disposition", "candidate_explanations_listed")
                add("conflict", field,
                    f"Field `{field}`: {a['_doc']} {a['item_id']} "
                    f"({fmt_cell(a)}) vs {b['_doc']} {b['item_id']} "
                    f"({fmt_cell(b)}) — {p['verdict']}; {quant}"
                    f"candidate explanations: {expl or 'none in materials'}; "
                    f"disposition: {disp}.",
                    p["items"], p["documents"])
            elif p["verdict"] == "complementary":
                add("complementary", field,
                    f"Field `{field}`: {a['_doc']} {a['item_id']} and "
                    f"{b['_doc']} {b['item_id']} are complementary "
                    f"({p['detail'].get('note', 'disjoint scopes')}); "
                    "no direct contradiction.",
                    p["items"], p["documents"])
        noncomp = [p for p in fdata["pairs"] if p["verdict"] == "noncomparable"]
        if noncomp:
            reasons = sorted({d["key"] for p in noncomp
                              for d in p["detail"].get("blocking_differences", [])}
                             | {k for p in noncomp
                                for k in p["detail"].get("unreported_blocking_keys", [])})
            add("noncomparable", field,
                f"Field `{field}`: {len(noncomp)} pair(s) noncomparable "
                f"(blocking: {', '.join(reasons) or 'see matrix'}); values "
                "retained side by side, never pooled.",
                [i for p in noncomp for i in p["items"]],
                [d for p in noncomp for d in p["documents"]])
        if len(fdata["present_in"]) == 1:
            doc = fdata["present_in"][0]
            add("single_source", field,
                f"Field `{field}`: reported only by {doc} "
                f"({', '.join(i['item_id'] for i in items)}); "
                f"silent in {', '.join(fdata['silent_in']) or 'none'}.",
                [i["item_id"] for i in items], [doc], "weak")
        elif fdata["silent_in"]:
            add("silence", field,
                f"Field `{field}`: silent in "
                f"{', '.join(fdata['silent_in'])}; silence is neither "
                "agreement nor disagreement.",
                [i["item_id"] for i in items], fdata["present_in"])
    return statements


def write_synthesis(path, statements, matrix, relations, doc_ids, provisional=None):
    L = ["# Integrated synthesis — multi-document comparison", ""]
    if provisional:
        L += [f"> PROVISIONAL: {provisional}", ""]
    L += ["## Scope 范围", "",
          f"Documents: {', '.join(doc_ids) or 'none yet'}. "
          f"Fields compared: {len(matrix.get('fields', {}))}. "
          f"Verdict counts: {json.dumps(matrix.get('verdict_counts', {}), ensure_ascii=False)}. "
          "Every statement below carries its statement ID and item "
          "provenance; numbers appear only with unit and conditions; "
          "noncomparable pairs are retained, never pooled.", ""]
    sections = [("consensus", "## Where the documents agree 一致"),
                ("conflict", "## Where they conflict 冲突"),
                ("complementary", "## Complementary coverage 互补"),
                ("single_source", "## Single-source findings 单源"),
                ("silence", "## Silence 沉默（未报告）"),
                ("noncomparable", "## What cannot be concluded 不可比与不可结论")]
    for kind, title in sections:
        L += [title, ""]
        rows = [s for s in statements if s["kind"] == kind]
        if not rows:
            L += ["- (none)", ""]
        for s in rows:
            L.append(f"- [{s['statement_id']} · items "
                     f"{', '.join(s['item_ids'])}] {s['text']}")
        L.append("")
    L += ["## Comparison table 比较表", "",
          "See `comparison-matrix.md` / `alignment-table.csv` for the "
          "cell-by-cell table; every cell carries conditions and its "
          "anchor. Field relations （一致/冲突/互补/缺失）:", ""]
    for field in sorted(relations):
        r = relations[field]
        L.append(f"- `{field}`: {r['headline']} "
                 f"(relations: {', '.join(r['relations'])}; consensus "
                 f"n={r['consensus']['n_sources']}, "
                 f"strength {r['consensus']['strength']})")
    L.append("")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("\n".join(L))


# ------------------------------------------------------------------ contract
ALIASES = {
    "comparison_matrix": ["comparison_table", "matrix", "comparison"],
    "agreement_conflict_matrix": ["agreement_matrix", "conflict_matrix",
                                  "verdicts", "pair_verdicts"],
    "conflicts": ["conflict_analysis", "conflict_report", "conflict_list"],
    "statements": ["integrated_statements", "synthesis_statements",
                   "integrated_findings"],
    "provenance": ["source_provenance", "provenance_index", "sources"],
    "silence": ["silence_report", "missing_fields", "unreported"],
    "coverage": ["coverage_report", "completeness"],
    "terminology_table": ["terminology", "term_alignment", "alignment_table"],
    "field_relations": ["relations", "field_relation_summary"],
    "consensus": ["agreement_summary", "consensus_summary"],
    "synthesis": ["integrated_report", "synthesis_report", "report"],
    "documents": ["document_list", "papers", "corpus"],
    "counts": ["statistics", "stats", "summary_counts"],
}


def fill_contract(case, canonical):
    contract = []
    if isinstance(case, dict):
        contract = case.get("output_contract") or []
        if isinstance(contract, dict):
            contract = list(contract.keys())
    result = dict(canonical)
    unfilled = []
    for field in contract:
        if not isinstance(field, str):
            continue
        if field in canonical:
            result[field] = canonical[field]
            continue
        placed = False
        for canon_key, aliases in ALIASES.items():
            if field in aliases:
                result[field] = canonical.get(canon_key)
                placed = True
                break
        if placed:
            continue
        toks = [t for t in re.split(r"[_\s]+", field.lower()) if t]
        for canon_key in canonical:
            ctoks = [t for t in re.split(r"[_\s]+", canon_key) if t]
            if any(t in canon_key for t in toks) or \
                    any(t in field.lower() for t in ctoks):
                result[field] = canonical[canon_key]
                placed = True
                break
        if not placed:
            result[field] = None
            unfilled.append(field)
    return result, unfilled


# ------------------------------------------------------------------ self-check
def self_check(out, case, ctx):
    checks = []

    def chk(name, ok, detail=""):
        checks.append({"check": name, "pass": bool(ok), "detail": detail})

    try:
        result = load_json(os.path.join(out, "result.json"))
        chk("result.json parses with case_id", bool(result.get("case_id")))
    except Exception as e:  # noqa: BLE001
        chk("result.json parses with case_id", False, str(e))
        return False, checks
    contract = []
    if isinstance(case, dict):
        contract = case.get("output_contract") or []
        if isinstance(contract, dict):
            contract = list(contract.keys())
    unfilled = set(result.get("unfilled_contract_fields") or [])
    missing = [f for f in contract if f not in result
               or (result[f] is None and f not in unfilled)]
    chk("contract fields present", not missing, f"missing: {missing}")
    try:
        matrix = load_json(os.path.join(out, "agreement-conflict-matrix.json"))
        recomputed = {}
        for fdata in matrix.get("fields", {}).values():
            for p in fdata.get("pairs", []):
                recomputed[p["verdict"]] = recomputed.get(p["verdict"], 0) + 1
        chk("verdict counts recompute",
            recomputed == (matrix.get("verdict_counts") or {}),
            f"{recomputed} vs {matrix.get('verdict_counts')}")
        chk("result counts match matrix",
            (result.get("counts") or {}).get("verdicts") == recomputed)
    except Exception as e:  # noqa: BLE001
        chk("verdict counts recompute", False, str(e))
        matrix = {}
    try:
        with open(os.path.join(out, "alignment-table.csv"),
                  encoding="utf-8") as fh:
            rows = list(csv.reader(fh))
        chk("alignment-table rows == fields",
            len(rows) - 1 == len(matrix.get("fields", {})),
            f"rows={len(rows) - 1} fields={len(matrix.get('fields', {}))}")
    except Exception as e:  # noqa: BLE001
        chk("alignment-table rows == fields", False, str(e))
    known_items = ctx.get("item_ids", set())
    try:
        prov = load_json(os.path.join(out, "provenance-index.json"))
        bad = [e["item_id"] for entries in prov.values() for e in entries
               if e.get("item_id") not in known_items]
        chk("provenance anchors resolve", not bad, f"unknown: {bad}")
    except Exception as e:  # noqa: BLE001
        chk("provenance anchors resolve", False, str(e))
    cov = ctx.get("coverage") or {}
    chk("coverage reconciles", bool(cov.get("reconciled")),
        json.dumps(cov.get("totals", {})))
    try:
        statements = load_json(os.path.join(out, "statements.json"))
        bad = [s["statement_id"] for s in statements
               if not set(s.get("item_ids", [])) <= known_items]
        chk("statement provenance resolves", not bad, f"bad: {bad}")
        with open(os.path.join(out, "synthesis.md"), encoding="utf-8") as fh:
            synth = fh.read()
        absent = [s["statement_id"] for s in statements
                  if s["statement_id"] not in synth]
        chk("synthesis carries all statements", not absent,
            f"absent: {absent}")
    except Exception as e:  # noqa: BLE001
        chk("statement provenance resolves", False, str(e))
    ext_dir = os.path.join(out, "extractions")
    n_ext = len([f for f in os.listdir(ext_dir) if f.endswith(".json")]) \
        if os.path.isdir(ext_dir) else 0
    chk("extraction copies shipped", n_ext == ctx.get("n_docs", -1),
        f"copies={n_ext} docs={ctx.get('n_docs')}")
    return all(c["pass"] for c in checks), checks


# ------------------------------------------------------------------ build
def write_provisional(out, case, cause):
    os.makedirs(out, exist_ok=True)
    case_id = (case or {}).get("case_id") or "unknown"
    canonical = {"case_id": case_id, "status": "partial",
                 "comparison_matrix": {}, "agreement_conflict_matrix": {},
                 "field_relations": {}, "conflicts": [], "consensus": {},
                 "silence": {}, "coverage": {}, "terminology_table": {},
                 "statements": [], "synthesis": "", "provenance": {},
                 "documents": [], "counts": {},
                 "evidence": {"stage": "provisional"},
                 "uncertainties": [f"provisional artifact set: {cause}"],
                 "change_log": []}
    result, unfilled = fill_contract(case, canonical)
    for f in unfilled:
        result[f] = None
    contract = (case or {}).get("output_contract") or []
    if isinstance(contract, dict):
        contract = list(contract.keys())
    result["unfilled_contract_fields"] = sorted(set(unfilled) | set(contract))
    result["uncertainties"] = canonical["uncertainties"] + [
        "all contract fields pending extraction/build"]
    dump(result, os.path.join(out, "result.json"))
    dump({"fields": {}, "verdict_counts": {}, "provisional": True},
         os.path.join(out, "agreement-conflict-matrix.json"))
    dump({}, os.path.join(out, "provenance-index.json"))
    dump([], os.path.join(out, "statements.json"))
    dump({"fields": {}, "alignment_candidates": []},
         os.path.join(out, "terminology-table.json"))
    dump({"version": "provisional", "fields": {}},
         os.path.join(out, "field-dictionary.json"))
    with open(os.path.join(out, "alignment-table.csv"), "w", newline="",
              encoding="utf-8") as fh:
        csv.writer(fh).writerow(["field", "notes"])
    with open(os.path.join(out, "comparison-matrix.md"), "w",
              encoding="utf-8") as fh:
        fh.write(f"# Comparison matrix\n\nPROVISIONAL: {cause}\n")
    with open(os.path.join(out, "silence-report.md"), "w",
              encoding="utf-8") as fh:
        fh.write(f"# Silence report\n\nPROVISIONAL: {cause}\n")
    with open(os.path.join(out, "coverage-report.md"), "w",
              encoding="utf-8") as fh:
        fh.write(f"# Coverage report\n\nPROVISIONAL: {cause}\n")
    with open(os.path.join(out, "terminology-table.md"), "w",
              encoding="utf-8") as fh:
        fh.write(f"# Terminology alignment table\n\nPROVISIONAL: {cause}\n")
    write_synthesis(os.path.join(out, "synthesis.md"), [],
                    {"fields": {}, "verdict_counts": {}}, {}, [],
                    provisional=cause)
    os.makedirs(os.path.join(out, "extractions"), exist_ok=True)
    print(f"PROVISIONAL artifact set written to {out} (cause: {cause})")
    print("SELF_CHECK: SKIPPED (provisional)")
    return 0


def build(args):
    out = args.out
    os.makedirs(out, exist_ok=True)
    ext_dir = args.extractions
    case_path = find_default(args.case, [
        os.path.join(ext_dir, "case.json") if os.path.isdir(ext_dir) else None,
        "/input/case.json"])
    case = load_case(case_path)
    wo_path = find_default(args.workorder, [
        os.path.join(ext_dir, "comparison-workorder.json")
        if os.path.isdir(ext_dir) else None,
        "/input/comparison-workorder.json"])
    dict_path = find_default(args.dictionary, [
        os.path.join(ext_dir, "field-dictionary.json")
        if os.path.isdir(ext_dir) else None])
    align_path = find_default(args.alignments, [
        os.path.join(ext_dir, "alignments.json")
        if os.path.isdir(ext_dir) else None])
    disp_path = find_default(args.dispositions, [
        os.path.join(ext_dir, "dispositions.json")
        if os.path.isdir(ext_dir) else None])
    dictionary, dict_source = load_dictionary(dict_path, wo_path)
    decisions = load_alignments(align_path)
    dispositions = load_dispositions(disp_path)

    docs, quarantine, issues, change_log = load_extractions(ext_dir)
    if not docs:
        return write_provisional(
            out, case, "no usable extraction documents loaded; "
            + ("; ".join(issues) or "extractions empty"))
    doc_ids = [d["document_id"] for d in docs]
    # Alignment candidates are detected on pre-merge fields so that a
    # decided merge still appears in the audit record.
    by_field_pre = {}
    for d in docs:
        for item in d["items"]:
            by_field_pre.setdefault(item["field"], []).append(item)
    candidates = alignment_candidates(by_field_pre, decisions)
    undecided = [c for c in candidates if not c["decided"]]
    merges = apply_merges(docs, decisions, change_log)
    # derive dictionary entries for fields not declared
    for d in docs:
        for item in d["items"]:
            dictionary["fields"].setdefault(item["field"], {})

    flags = list(issues)
    matrix, by_field, fields, conversions = build_matrix(
        docs, dictionary, args.tolerance, dispositions, flags)
    matrix["alignment_candidates"] = candidates
    matrix["alignment_decisions"] = decisions
    relations = field_relations(matrix, by_field)
    term = terminology(by_field, candidates)
    cov = coverage(docs, by_field, fields, quarantine)
    statements = make_statements(matrix, relations, by_field)

    # structured comparison matrix (cells)
    comp_matrix = {}
    for field in fields:
        comp_matrix[field] = {}
        for doc_id in doc_ids:
            items = [i for i in by_field[field] if i["_doc"] == doc_id]
            comp_matrix[field][doc_id] = {
                "status": cov["cells"][field][doc_id],
                "items": [{"item_id": i["item_id"], "kind": i["kind"],
                           "value": i.get("value"), "unit": i.get("unit"),
                           "direction": i.get("direction"),
                           "claim_text": i.get("claim_text"),
                           "conditions": conditions_of(i),
                           "anchor": i.get("anchor")} for i in items]}
    conflicts = []
    for field in fields:
        for p in matrix["fields"][field]["pairs"]:
            if p["verdict"].startswith("conflict"):
                conflicts.append({"field": field, **p})
    consensus = {f: relations[f]["consensus"] for f in fields}
    silence = {f: {"present_in": matrix["fields"][f]["present_in"],
                   "silent_in": matrix["fields"][f]["silent_in"],
                   "cell_status": cov["cells"][f]} for f in fields}
    provenance = {f: [{"document": i["_doc"], "item_id": i["item_id"],
                       "anchor": i.get("anchor"),
                       "claim_text": i.get("claim_text")}
                      for i in sorted(by_field[f],
                                      key=lambda x: (x["_doc"], x["item_id"]))]
                  for f in fields}
    counts = {"documents": len(doc_ids), "fields": len(fields),
              "items_in_matrix": cov["items"]["in_matrix"],
              "items_quarantined": len(quarantine),
              "verdicts": matrix["verdict_counts"],
              "intra_document_conflicts": len(matrix["intra_document_conflicts"]),
              "alignment_candidates": len(candidates),
              "undecided_alignment_candidates": len(undecided),
              "statements": len(statements)}

    missing_quotes = [i["item_id"] for d in docs for i in d["items"]
                      if not (i.get("anchor") or {}).get("quote")]
    uncertainties = []
    for q in quarantine:
        uncertainties.append(f"quarantined: {json.dumps(q, ensure_ascii=False)}")
    for c in undecided:
        uncertainties.append(f"undecided alignment candidate: {c['fields']} "
                             f"({'; '.join(c['signals'])}); not merged")
    for ic in matrix["intra_document_conflicts"]:
        uncertainties.append(f"intra-document conflict in {ic['document']} "
                             f"field {ic['field']}: items {ic['items']}")
    for p in conflicts:
        if p["verdict"] == "conflict_open":
            uncertainties.append(f"open conflict {p['pair']} in field "
                                 f"{p['field']}: no explanation in materials")
    for d in docs:
        for g in d.get("extraction_gaps") or []:
            uncertainties.append(f"{d['document_id']} extraction gap: {g}")
        for f, g in (d.get("field_gaps") or {}).items():
            uncertainties.append(f"{d['document_id']} field {f}: {g}")
    for h in cov["unmapped_headings"]:
        uncertainties.append(f"heading not mapped in coverage: {h}")
    if missing_quotes:
        uncertainties.append(f"items without verbatim quote: {missing_quotes}")
    uncertainties += [f"flag: {f}" for f in flags]
    if len(docs) < 2:
        uncertainties.append("only one document loaded; cross-document "
                             "comparison impossible")

    canonical = {
        "case_id": (case or {}).get("case_id") or "unknown",
        "status": "partial",  # finalized after self-check
        "comparison_matrix": comp_matrix,
        "agreement_conflict_matrix": matrix,
        "field_relations": relations,
        "conflicts": conflicts,
        "consensus": consensus,
        "silence": silence,
        "coverage": cov,
        "terminology_table": term,
        "statements": statements,
        "synthesis": "",  # filled from synthesis.md below
        "provenance": provenance,
        "documents": [{"document_id": d["document_id"], "title": d.get("title"),
                       "n_items": len(d["items"])} for d in docs],
        "counts": counts,
        "evidence": {"script": "compare_docs.py v2",
                     "anchor_scheme": "source_document_id + paragraph_id "
                                      "(or locator) + verbatim quote",
                     "dictionary_source": dict_source,
                     "inputs": {"extractions": [d["_file"] for d in docs],
                                "case": os.path.basename(case_path) if case_path else None,
                                "workorder": os.path.basename(wo_path) if wo_path else None}},
        "uncertainties": uncertainties,
        "change_log": change_log,
        "configuration": {"tolerance_default": args.tolerance,
                          "blocking_keys": BLOCKING_KEYS + ["unit family"],
                          "unit_conversions_applied": sorted(set(conversions)),
                          "pooling": "never pooled; noncomparable pairs "
                                     "excluded from quantitative verdicts",
                          "alignment_merges": merges},
    }

    # ---- write artifacts ----
    ext_out = os.path.join(out, "extractions")
    os.makedirs(ext_out, exist_ok=True)
    for d in docs:
        src = os.path.join(ext_dir, d["_file"]) if os.path.isdir(ext_dir) \
            else ext_dir
        if os.path.isfile(src):
            shutil.copyfile(src, os.path.join(ext_out, d["_file"]))
    dump(dictionary, os.path.join(out, "field-dictionary.json"))
    dump(matrix, os.path.join(out, "agreement-conflict-matrix.json"))
    dump(provenance, os.path.join(out, "provenance-index.json"))
    dump(term, os.path.join(out, "terminology-table.json"))
    dump(statements, os.path.join(out, "statements.json"))
    dump(comp_matrix, os.path.join(out, "comparison-matrix.json"))

    with open(os.path.join(out, "alignment-table.csv"), "w", newline="",
              encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["field", "relation"] + doc_ids + ["notes"])
        for field in fields:
            cells, notes = [], []
            for doc_id in doc_ids:
                items = [i for i in by_field[field] if i["_doc"] == doc_id]
                status = cov["cells"][field][doc_id]
                if not items:
                    cells.append("silent (unreadable)" if status == "silent_unreadable"
                                 else "silent (not reported)")
                elif len(items) == 1:
                    cells.append(fmt_cell(items[0]))
                else:
                    cells.append(" | ".join(fmt_cell(i) for i in items))
                    notes.append(f"{doc_id} reports field {len(items)} times "
                                 "(intra-document multiplicity kept)")
            w.writerow([field, relations[field]["headline"]] + cells
                       + ["; ".join(notes)])

    md = ["# Comparison matrix", "",
          f"Documents: {', '.join(doc_ids)}. Numeric tolerance: "
          f"{args.tolerance:.0%} relative (per-field overrides in "
          "field-dictionary.json). Every cell carries its conditions and "
          "anchor; `silent` is neither agreement nor disagreement; "
          "noncomparable pairs are retained, never pooled.", "",
          "| field | relation | " + " | ".join(doc_ids) + " | pair verdicts |",
          "|---|---|" + "---|" * (len(doc_ids) + 1)]
    for field in fields:
        cells = []
        for doc_id in doc_ids:
            items = [i for i in by_field[field] if i["_doc"] == doc_id]
            status = cov["cells"][field][doc_id]
            cells.append("<br>".join(fmt_cell(i) for i in items) if items
                         else ("silent (unreadable)"
                               if status == "silent_unreadable"
                               else "silent (not reported)"))
        verdicts = "; ".join(
            f"{p['items'][0]}–{p['items'][1]}: {p['verdict']}"
            for p in matrix["fields"][field]["pairs"]) or "single-source"
        md.append(f"| `{field}` | {relations[field]['headline']} | "
                  + " | ".join(cells) + f" | {verdicts} |")
    if candidates:
        md += ["", "## Alignment candidates", ""]
        for c in candidates:
            state = (f"decided: {c['decision']}" if c["decided"]
                     else "UNDECIDED — not merged")
            md.append(f"- `{c['fields'][0]}` vs `{c['fields'][1]}` "
                      f"({'; '.join(c['signals'])}) — {state}"
                      + (f"; basis: {c['basis']}" if c.get("basis") else ""))
    with open(os.path.join(out, "comparison-matrix.md"), "w",
              encoding="utf-8") as fh:
        fh.write("\n".join(md) + "\n")

    sl = ["# Silence report", "",
          "Silence means the document does not report the field "
          "(or the relevant material is unreadable, marked as such). "
          "It is neither agreement nor disagreement.", ""]
    for field in fields:
        sl.append(f"- `{field}`: reported by "
                  f"{', '.join(matrix['fields'][field]['present_in']) or 'none'}; "
                  + "; ".join(f"{d}={cov['cells'][field][d]}"
                              for d in doc_ids))
    with open(os.path.join(out, "silence-report.md"), "w",
              encoding="utf-8") as fh:
        fh.write("\n".join(sl) + "\n")

    cv = ["# Coverage report", "",
          f"Cells: {cov['totals']['cells_total']} "
          f"(reported {cov['totals']['reported']}, "
          f"silent_not_reported {cov['totals']['silent_not_reported']}, "
          f"silent_unreadable {cov['totals']['silent_unreadable']}). "
          f"Items in matrix: {cov['items']['in_matrix']}; "
          f"quarantined: {cov['items']['quarantined']}. "
          f"Reconciled: {cov['reconciled']}.", ""]
    for doc_id in doc_ids:
        h = cov["headings"][doc_id]
        cv.append(f"- {doc_id}: headings {h['mapped']}/{h['total']} mapped "
                  f"(extracted {h['by_status']['extracted']}, "
                  f"out_of_scope {h['by_status']['out_of_scope']}, "
                  f"gap {h['by_status']['gap']})"
                  + (f"; unmapped: {h['unmapped']}" if h["unmapped"] else ""))
    if quarantine:
        cv += ["", "## Quarantined items", ""]
        cv += [f"- {json.dumps(q, ensure_ascii=False)}" for q in quarantine]
    with open(os.path.join(out, "coverage-report.md"), "w",
              encoding="utf-8") as fh:
        fh.write("\n".join(cv) + "\n")

    tl = ["# Terminology alignment table", "",
          "同名异义 = same field name, different metric definitions "
          "(cross-definition pairs are noncomparable). 异名同义 candidates "
          "are merged only with a recorded alignment decision.", ""]
    for field in fields:
        t = term["fields"][field]
        tl.append(f"## `{field}`")
        tl.append(f"- labels: {json.dumps(t['labels_by_document'], ensure_ascii=False)}")
        tl.append(f"- metric definitions: "
                  f"{json.dumps(t['metric_definitions_by_document'], ensure_ascii=False)}")
        if t["homonym_risk"]:
            tl.append(f"- ⚠ homonym risk: {t['homonym_note']}")
        tl.append("")
    if candidates:
        tl += ["## Alignment candidates & decisions", ""]
        for c in candidates:
            tl.append(f"- `{c['fields'][0]}` vs `{c['fields'][1]}`: "
                      f"{c['decision'] if c['decided'] else 'UNDECIDED'}"
                      + (f" — {c['basis']}" if c.get("basis") else ""))
    with open(os.path.join(out, "terminology-table.md"), "w",
              encoding="utf-8") as fh:
        fh.write("\n".join(tl) + "\n")

    write_synthesis(os.path.join(out, "synthesis.md"), statements, matrix,
                    relations, doc_ids)
    with open(os.path.join(out, "synthesis.md"), encoding="utf-8") as fh:
        canonical["synthesis"] = fh.read()

    result, unfilled = fill_contract(case, canonical)
    if unfilled:
        result["unfilled_contract_fields"] = unfilled
        result["uncertainties"] = uncertainties + [
            f"contract fields without honest source, left null: {unfilled}"]
    dump(result, os.path.join(out, "result.json"))

    ctx = {"item_ids": {i["item_id"] for d in docs for i in d["items"]},
           "coverage": cov, "n_docs": len(docs)}
    passed, checks = self_check(out, case, ctx)
    result["evidence"]["self_check"] = {"passed": passed, "checks": checks}
    blockers = []
    if not passed:
        blockers.append("self-check failed")
    if unfilled:
        blockers.append(f"unfilled contract fields {unfilled}")
    if quarantine:
        blockers.append(f"{len(quarantine)} quarantined item(s)")
    if undecided:
        blockers.append(f"{len(undecided)} undecided alignment candidate(s)")
    if any(d.get("field_gaps") or d.get("extraction_gaps") for d in docs):
        blockers.append("declared extraction/field gaps")
    if cov["unmapped_headings"]:
        blockers.append("unmapped headings")
    if len(docs) < 2:
        blockers.append("fewer than 2 documents")
    result["status"] = "ok" if not blockers else "partial"
    if blockers:
        result["uncertainties"] = result["uncertainties"] + [
            f"status partial because: {'; '.join(blockers)}"]
    dump(result, os.path.join(out, "result.json"))

    print(f"documents: {len(doc_ids)} ({', '.join(doc_ids)})")
    print(f"fields: {len(fields)}")
    print(f"verdict counts: {json.dumps(matrix['verdict_counts'], ensure_ascii=False)}")
    print(f"intra-document conflicts: {len(matrix['intra_document_conflicts'])}")
    print(f"alignment candidates: {len(candidates)} "
          f"(undecided: {len(undecided)})")
    print(f"quarantined items: {len(quarantine)}")
    print(f"status: {result['status']}")
    failed = [c["check"] for c in checks if not c["pass"]]
    print(f"SELF_CHECK: {'PASS' if passed else 'FAIL ' + str(failed)}")
    print(f"outputs written to {out}")
    return 0


# ------------------------------------------------------------------ verify
def verify(args):
    out = args.out
    case = load_case(find_default(args.case, ["/input/case.json"]))
    failures = []
    try:
        result = load_json(os.path.join(out, "result.json"))
    except Exception as e:  # noqa: BLE001
        print(f"VERIFY: FAIL (result.json unreadable: {e})")
        return 1
    if not result.get("case_id"):
        failures.append("result.json missing case_id")
    contract = []
    if isinstance(case, dict):
        contract = case.get("output_contract") or []
        if isinstance(contract, dict):
            contract = list(contract.keys())
    unfilled = set(result.get("unfilled_contract_fields") or [])
    for f in contract:
        if f not in result or (result[f] is None and f not in unfilled):
            failures.append(f"contract field missing/null without unfilled "
                            f"record: {f}")
    # reload extraction copies and recompute
    ext_dir = os.path.join(out, "extractions")
    docs, quarantine, _issues, _cl = load_extractions(ext_dir) \
        if os.path.isdir(ext_dir) else ([], [], [], [])
    if not docs:
        failures.append("no extraction copies under extractions/")
        docs = []
    decisions = []
    try:
        matrix = load_json(os.path.join(out, "agreement-conflict-matrix.json"))
        decisions = matrix.get("alignment_decisions", [])
    except Exception as e:  # noqa: BLE001
        failures.append(f"agreement-conflict-matrix.json unreadable: {e}")
        matrix = {"fields": {}, "verdict_counts": {}}
    dictionary = {"fields": {}}
    try:
        dictionary = load_json(os.path.join(out, "field-dictionary.json"))
    except Exception:
        pass
    apply_merges(docs, decisions, [])
    tol = matrix.get("tolerance_default", 0.05)
    recomputed, _bf, _fields, _conv = build_matrix(
        docs, dictionary, tol, {}, [])
    if recomputed["verdict_counts"] != matrix.get("verdict_counts"):
        failures.append(f"verdict counts mismatch: recomputed "
                        f"{recomputed['verdict_counts']} vs delivered "
                        f"{matrix.get('verdict_counts')}")
    if (result.get("counts") or {}).get("verdicts") != matrix.get("verdict_counts"):
        failures.append("result.json counts.verdicts != matrix verdict_counts")
    # CSV cell tamper check: leading numeric token must match an item value
    by_field_doc = {}
    for d in docs:
        for i in d["items"]:
            by_field_doc.setdefault((i["field"], d["document_id"]), []).append(i)
    try:
        with open(os.path.join(out, "alignment-table.csv"),
                  encoding="utf-8") as fh:
            rows = list(csv.reader(fh))
        header = rows[0]
        doc_cols = {name: idx for idx, name in enumerate(header)}
        for row in rows[1:]:
            field = row[0]
            for d in docs:
                did = d["document_id"]
                if did not in doc_cols:
                    continue
                cell = row[doc_cols[did]]
                items = by_field_doc.get((field, did), [])
                numeric_items = [i for i in items if i["kind"] == "numeric"]
                if numeric_items and not cell.startswith("silent"):
                    m = re.match(r"\s*(-?\d+(?:\.\d+)?)", cell)
                    if not m:
                        failures.append(f"CSV cell {field}/{did} has no "
                                        "numeric value")
                    elif float(m.group(1)) not in [float(i["value"])
                                                   for i in numeric_items]:
                        failures.append(
                            f"CSV cell {field}/{did} value {m.group(1)} does "
                            f"not match extraction values "
                            f"{[i['value'] for i in numeric_items]} (tampered?)")
                for i in items:
                    para = (i.get("anchor") or {}).get("paragraph_id")
                    if para and para not in cell:
                        failures.append(f"CSV cell {field}/{did} missing "
                                        f"anchor {para} for {i['item_id']}")
    except Exception as e:  # noqa: BLE001
        failures.append(f"alignment-table.csv check failed: {e}")
    known_items = {i["item_id"] for d in docs for i in d["items"]}
    try:
        statements = load_json(os.path.join(out, "statements.json"))
        for s in statements:
            if not set(s.get("item_ids", [])) <= known_items:
                failures.append(f"statement {s.get('statement_id')} references "
                                "unknown items")
    except Exception as e:  # noqa: BLE001
        failures.append(f"statements.json check failed: {e}")
    if failures:
        print("VERIFY: FAIL")
        for f in failures:
            print(f"  - {f}")
        return 1
    print("VERIFY: PASS")
    return 0


def main():
    ap = argparse.ArgumentParser(description="compare_docs.py v2")
    ap.add_argument("extractions", nargs="?", default=None,
                    help="directory (or file) of extraction JSONs")
    ap.add_argument("--out", required=True, help="output directory")
    ap.add_argument("--case", default=None, help="path to case.json")
    ap.add_argument("--workorder", default=None,
                    help="path to comparison-workorder.json")
    ap.add_argument("--dictionary", default=None, help="field-dictionary.json")
    ap.add_argument("--alignments", default=None, help="alignments.json")
    ap.add_argument("--dispositions", default=None, help="dispositions.json")
    ap.add_argument("--tolerance", type=float, default=0.05,
                    help="relative numeric tolerance (default 0.05)")
    ap.add_argument("--init", action="store_true",
                    help="write provisional artifact set and exit")
    ap.add_argument("--verify", action="store_true",
                    help="verify delivered artifacts in --out")
    args = ap.parse_args()

    try:
        os.makedirs(args.out, exist_ok=True)
    except OSError as e:
        print(f"ERROR: output directory unwritable: {e}", file=sys.stderr)
        return 2

    if args.verify:
        return verify(args)
    case = load_case(find_default(args.case, ["/input/case.json"]))
    if args.init:
        return write_provisional(args.out, case,
                                 "extraction not yet run (--init)")
    if not args.extractions:
        print("ERROR: extractions path required for build mode",
              file=sys.stderr)
        return 2
    try:
        return build(args)
    except Exception as e:  # noqa: BLE001
        try:
            return write_provisional(
                args.out, case, f"build failed, fallback set written: {e}")
        except OSError as e2:
            print(f"ERROR: fallback write failed: {e2}", file=sys.stderr)
            return 2


if __name__ == "__main__":
    sys.exit(main())
