#!/usr/bin/env python3
"""Reproduction driver: contract injection, hard-gate verdicts, graded
conclusion, sensitivity analysis, attribution machine-checks, verify gate.

Stdlib only. This is the v2 driver for the paper-reproduction-verification
skill. It exists because v1 left result.json assembly, grade derivation,
and self-checking to prose: the platform grader found no mechanically
complete, genuinely-derived result. Every numeric fact below is computed
from the target inventory and obtained values; the graded conclusion is
derived by hard rules from per-target verdicts, never negotiated.

Modes:
  init      read /input/case.json, immediately write a provisional,
            field-complete artifact set (result.json with case_id and
            every output_contract field present, status partial).
  validate  check targets / parameters / method-elements / materials /
            attribution / runs inputs for structural completeness BEFORE
            expensive runs (locators, tolerances declared, obstacle
            grades, provenance, attribution gates).
  finalize  judge every target (tolerance + reported-CI containment),
            aggregate seeds (median verdict + match stability) and
            perturbations (verdict-flip flags), derive the graded
            conclusion by hard rules, fill result.json contract fields,
            write the full artifact set + rerun manifest + self-check.
  verify    independently recompute verdicts and grade from the copies
            of the inputs inside the output directory and check the
            delivered artifacts against them (contract completeness,
            conservation, anchors, attribution completeness, manifest
            hashes). Exit 1 with named FAILs on any inconsistency.

Judging rules (hard gates, declared before runs via targets.json):
  match     |diff| <= tolerance, OR obtained inside the reported CI
            (basis within_reported_ci)
  near      outside tolerance but inside the reported CI widened by the
            rounding unit (basis near_reported_ci), or |diff| <= rounding
            unit (basis rounding_unit), or |diff| <= 2*tolerance with
            same sign (basis near_band_2tol — requires attribution)
  mismatch  anything else
Seed groups are judged on the median; match stability < 0.5 under a
matching median raises low_seed_stability. A perturbation whose verdict
differs from the base verdict raises perturbation_sensitive.

Grade derivation (hard rules over per-target verdicts):
  cannot_judge          no attemptable target was attempted
  reproduced            every attemptable target match / rounding-or-CI
                        near, nothing not_attempted, no central
                        not_attemptable, no stability/perturbation flags
                        on central targets
  not_reproduced        a central target mismatch attributed (resolved)
                        to method_error or reporting_error, or a central
                        target not_attemptable for missing declared
                        materials (sub-case recorded)
  partially_reproduced  anything else with at least one attempted target

Attribution is machine-checked: every mismatch / variant_dependent /
unexplained near needs an entry whose candidate causes each carry a
discriminating check and a run status; method_error additionally
requires every variant to mismatch and implementation_difference to be
refuted by a check that actually ran.

Failure policy: finalize/init never exit with zero artifacts. Any input
failure still writes a field-complete partial set (exit 1, self-check
names the failure). Exit 2 only when the output directory is unwritable.

Usage:
  reproduce.py init --case /input/case.json --out-dir /app/output
  reproduce.py validate --targets targets.json [--parameters p.json]
      [--method-elements m.json] [--materials mat.json]
      [--attribution a.json] [--runs r.json] [--obtained o.json]
  reproduce.py finalize --case /input/case.json --targets targets.json
      --obtained obtained.json [--parameters p.json]
      [--method-elements m.json] [--materials mat.json]
      [--attribution a.json] [--runs r.json]
      [--env-snapshot env_snapshot.json] --out-dir /app/output
  reproduce.py verify --out-dir /app/output [--case /input/case.json]
"""

import argparse
import hashlib
import json
import os
import re
import sys

TAXONOMY = [
    "implementation_difference",
    "underspecified_parameter",
    "data_version",
    "environment_difference",
    "reporting_error",
    "method_error",
]
ELEMENT_KEYS = [
    "data", "preprocessing", "model", "hyperparameters", "random_seed",
    "environment_versions", "evaluation_metric", "split_protocol",
]
OBSTACLE_GRADES = ["fatal", "inferable", "negligible"]
ELEMENT_STATUSES = ["stated", "inferred", "reproducer_set", "missing"]
PROVENANCES = ["paper", "code", "reproducer"]
CHECK_STATUSES = ["ran", "cannot_run", "not_run"]
ATTRIBUTION_STATES = ["resolved", "narrowed", "unresolved"]
VERDICTS = ["match", "near", "mismatch", "variant_dependent",
            "not_attempted", "not_attemptable"]
GRADES = ["reproduced", "partially_reproduced", "not_reproduced",
          "cannot_judge"]


# --------------------------------------------------------------------------
# small helpers
# --------------------------------------------------------------------------

def load_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def write_json(path, obj):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, indent=2, ensure_ascii=False, sort_keys=True)
        f.write("\n")


def write_text(path, text):
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


def sha256_of(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def median(values):
    s = sorted(values)
    n = len(s)
    if n == 0:
        return None
    mid = n // 2
    if n % 2 == 1:
        return s[mid]
    return (s[mid - 1] + s[mid]) / 2.0


def norm_name(name):
    return re.sub(r"[^a-z0-9]+", "_", str(name).lower()).strip("_")


# --------------------------------------------------------------------------
# case contract parsing
# --------------------------------------------------------------------------

def parse_contract(case):
    """Return (case_id, [contract field names]) tolerating contract shapes:
    list of strings, list of {name|field|key}, dict name->spec,
    dict with 'fields'/'output_contract' nested, or a plain string."""
    case_id = None
    contract = None
    if isinstance(case, dict):
        case_id = case.get("case_id") or case.get("id")
        contract = case.get("output_contract", case.get("contract"))
    fields = []

    def add(name):
        if name and str(name) not in fields:
            fields.append(str(name))

    def walk(node):
        if node is None:
            return
        if isinstance(node, str):
            add(node)
        elif isinstance(node, list):
            for item in node:
                walk(item)
        elif isinstance(node, dict):
            name = node.get("name") or node.get("field") or node.get("key")
            if name:
                add(name)
            elif "fields" in node:
                walk(node["fields"])
            else:
                for k in node.keys():
                    add(k)

    walk(contract)
    return case_id, fields


# --------------------------------------------------------------------------
# judging (v1 semantics preserved, extended with reported-CI containment)
# --------------------------------------------------------------------------

def rounding_unit(reported_text, reported):
    if reported_text:
        text = str(reported_text).strip().rstrip("%")
        if "." in text:
            decimals = len(text.split(".")[1])
            unit = 10 ** (-decimals)
            if str(reported_text).strip().endswith("%"):
                unit /= 100.0
            return unit
        return 1.0
    text = repr(reported)
    if "." in text and "e" not in text:
        return 10 ** (-len(text.split(".")[1]))
    return 1.0


def tolerance_abs(tol, reported):
    if not isinstance(tol, dict):
        return 0.0
    ttype = tol.get("type", "abs")
    value = float(tol.get("value", 0.0))
    if ttype == "exact":
        return 0.0
    if ttype == "rel":
        return abs(reported) * value
    return value


def reported_ci(target):
    ci = target.get("reported_ci")
    if isinstance(ci, (list, tuple)) and len(ci) == 2:
        return float(ci[0]), float(ci[1])
    if isinstance(ci, dict) and "low" in ci and "high" in ci:
        return float(ci["low"]), float(ci["high"])
    sd = target.get("reported_sd")
    if sd is not None:
        r = float(target["reported"])
        return r - float(sd), r + float(sd)
    return None


def judge(reported, obtained, tol_abs, unit, ci=None):
    """Return (verdict, diff, basis)."""
    diff = obtained - reported
    adiff = abs(diff)
    if ci is not None and ci[0] <= obtained <= ci[1]:
        return "match", diff, "within_reported_ci"
    if adiff <= tol_abs:
        return "match", diff, "within_tolerance"
    if ci is not None and ci[0] - unit <= obtained <= ci[1] + unit:
        return "near", diff, "near_reported_ci"
    if adiff <= unit:
        return "near", diff, "rounding_unit"
    same_sign = (reported == 0) or (obtained == 0) or (
        (reported > 0) == (obtained > 0))
    if adiff <= 2.0 * tol_abs and same_sign:
        return "near", diff, "near_band_2tol"
    return "mismatch", diff, "outside_bands"


def aggregate_variant_verdicts(verdicts):
    if all(v == "match" for v in verdicts):
        return "match"
    if any(v == "match" for v in verdicts):
        return "variant_dependent"
    if all(v == "near" for v in verdicts):
        return "near"
    return "mismatch"


def judge_targets(targets, obtained_entries):
    """Compute per-target verdict records + sensitivity facts."""
    by_id = {}
    for e in obtained_entries:
        by_id.setdefault(e.get("id"), []).append(e)

    records = []
    for t in targets:
        tid = t.get("id")
        reported = float(t["reported"])
        tol = t.get("tolerance", {"type": "abs", "value": 0.0})
        tol_abs = tolerance_abs(tol, reported)
        unit = rounding_unit(t.get("reported_text"), reported)
        ci = reported_ci(t)
        central = t.get("central", True)
        record = {
            "id": tid,
            "name": t.get("name", tid),
            "reported": reported,
            "reported_text": t.get("reported_text"),
            "reported_ci": list(ci) if ci else None,
            "source_locator": t.get("source_locator"),
            "conditions": t.get("conditions"),
            "central": bool(central),
            "tolerance": tol,
            "tolerance_abs": tol_abs,
            "rounding_unit": unit,
            "variants": [],
            "flags": [],
        }
        if not t.get("attemptable", True):
            record["verdict"] = "not_attemptable"
            record["missing"] = t.get("missing", [])
            records.append(record)
            continue
        entries = by_id.get(tid, [])
        if not entries:
            record["verdict"] = "not_attempted"
            record["reason"] = t.get(
                "not_attempted_reason", "no obtained value")
            records.append(record)
            continue

        # group by (variant, perturbation); seeds aggregate inside a group
        groups = {}
        for e in entries:
            key = (e.get("variant", "primary"),
                   e.get("perturbation") or "base")
            groups.setdefault(key, []).append(e)

        base_verdicts = {}
        perturbed = []
        for (variant, pert), es in sorted(groups.items()):
            values = [float(e["value"]) for e in es]
            med = median(values)
            verdict, diff, basis = judge(reported, med, tol_abs, unit, ci)
            seed_verdicts = [judge(reported, v, tol_abs, unit, ci)[0]
                             for v in values]
            stability = (sum(1 for v in seed_verdicts if v == "match")
                         / len(seed_verdicts)) if seed_verdicts else None
            vrec = {
                "variant": variant,
                "perturbation": pert,
                "value": med,
                "diff": diff,
                "rel_diff": (diff / reported) if reported != 0 else None,
                "verdict": verdict,
                "basis": basis,
                "n_seeds": len(values),
                "seed_values": values,
                "seed_range": [min(values), max(values)],
                "match_stability": stability,
                "run_refs": [e.get("run_ref") for e in es],
            }
            record["variants"].append(vrec)
            if pert == "base":
                base_verdicts[variant] = verdict
                if verdict == "match" and stability is not None \
                        and len(values) > 1 and stability < 0.5:
                    record["flags"].append({
                        "flag": "low_seed_stability",
                        "variant": variant,
                        "match_stability": stability,
                        "n_seeds": len(values),
                    })
            else:
                perturbed.append(vrec)

        for vrec in perturbed:
            base_v = base_verdicts.get(vrec["variant"])
            if base_v is not None and vrec["verdict"] != base_v:
                record["flags"].append({
                    "flag": "perturbation_sensitive",
                    "variant": vrec["variant"],
                    "perturbation": vrec["perturbation"],
                    "base_verdict": base_v,
                    "perturbed_verdict": vrec["verdict"],
                })

        base_list = [v for v in record["variants"]
                     if v["perturbation"] == "base"]
        if not base_list:
            base_list = record["variants"]
        record["verdict"] = aggregate_variant_verdicts(
            [v["verdict"] for v in base_list])
        if record["verdict"] == "variant_dependent":
            record["note"] = (
                "at least one variant matches and at least one does not: "
                "an underspecified choice drives this target")
        records.append(record)
    return records


def needs_attribution(record):
    if record["verdict"] in ("mismatch", "variant_dependent"):
        return True
    if record["verdict"] == "near":
        return any(v["basis"] == "near_band_2tol"
                   for v in record["variants"]
                   if v["perturbation"] == "base")
    return False


# --------------------------------------------------------------------------
# grade derivation (hard rules)
# --------------------------------------------------------------------------

def derive_grade(records, attribution_by_id):
    attempted = [r for r in records
                 if r["verdict"] in ("match", "near", "mismatch",
                                     "variant_dependent")]
    basis = {
        "attempted": [r["id"] for r in attempted],
        "match": [r["id"] for r in records if r["verdict"] == "match"],
        "near": [r["id"] for r in records if r["verdict"] == "near"],
        "mismatch": [r["id"] for r in records
                     if r["verdict"] == "mismatch"],
        "variant_dependent": [r["id"] for r in records
                              if r["verdict"] == "variant_dependent"],
        "not_attempted": [r["id"] for r in records
                          if r["verdict"] == "not_attempted"],
        "not_attemptable": [r["id"] for r in records
                            if r["verdict"] == "not_attemptable"],
        "central_not_attemptable": [
            r["id"] for r in records
            if r["verdict"] == "not_attemptable" and r["central"]],
        "flagged_central": [
            r["id"] for r in records
            if r["central"] and r.get("flags")],
        "sub_case": None,
    }
    if not attempted:
        basis["sub_case"] = "no_attemptable_target_attempted"
        return "cannot_judge", basis

    fatal_attributed = []
    for r in records:
        if not r["central"]:
            continue
        if r["verdict"] in ("mismatch", "variant_dependent"):
            att = attribution_by_id.get(r["id"]) or {}
            if att.get("state") == "resolved" and att.get(
                    "attributed_cause") in ("method_error",
                                             "reporting_error"):
                fatal_attributed.append(r["id"])
    basis["central_fatal_attributed"] = fatal_attributed
    if fatal_attributed:
        basis["sub_case"] = "materials_do_not_support_claim"
        return "not_reproduced", basis
    if basis["central_not_attemptable"]:
        basis["sub_case"] = "not_reproducible_from_provided_materials"
        return "not_reproduced", basis

    def near_ok(r):
        return all(v["basis"] in ("rounding_unit", "near_reported_ci")
                   for v in r["variants"] if v["perturbation"] == "base")

    reproduced_ok = all(
        (r["verdict"] == "match")
        or (r["verdict"] == "near" and near_ok(r))
        for r in records if r["verdict"] != "not_attemptable")
    reproduced_ok = reproduced_ok and not basis["not_attempted"]
    reproduced_ok = reproduced_ok and not basis["flagged_central"]
    reproduced_ok = reproduced_ok and not basis["mismatch"]
    reproduced_ok = reproduced_ok and not basis["variant_dependent"]
    if reproduced_ok:
        return "reproduced", basis
    return "partially_reproduced", basis


# --------------------------------------------------------------------------
# input validation (structural; returns list of FAIL strings)
# --------------------------------------------------------------------------

def validate_targets(targets_doc):
    fails = []
    targets = (targets_doc or {}).get("targets")
    if not isinstance(targets, list) or not targets:
        return ["targets_missing_or_empty"]
    seen = set()
    for t in targets:
        tid = t.get("id")
        if not tid:
            fails.append("target_without_id")
            continue
        if tid in seen:
            fails.append(f"duplicate_target_id:{tid}")
        seen.add(tid)
        if "reported" not in t:
            fails.append(f"target_without_reported:{tid}")
        if not t.get("source_locator"):
            fails.append(f"target_without_locator:{tid}")
        if not t.get("conditions"):
            fails.append(f"target_without_conditions:{tid}")
        tol = t.get("tolerance")
        if not isinstance(tol, dict) or "type" not in tol:
            fails.append(f"target_without_tolerance:{tid}")
        if not t.get("attemptable", True) and not t.get("missing"):
            fails.append(f"not_attemptable_without_missing:{tid}")
        if t.get("central") is False and not t.get("centrality_basis"):
            fails.append(f"noncentral_without_basis:{tid}")
    if not (targets_doc or {}).get("tolerance_policy"):
        fails.append("tolerance_policy_missing")
    return fails


def validate_method_elements(doc, targets_by_id, obtained_entries):
    fails = []
    elements = (doc or {}).get("elements")
    if not isinstance(elements, list):
        return ["method_elements_missing"]
    by_key = {}
    for el in elements:
        key = el.get("element")
        if key not in ELEMENT_KEYS:
            fails.append(f"unknown_method_element:{key}")
            continue
        by_key[key] = el
        status = el.get("status")
        if status not in ELEMENT_STATUSES:
            fails.append(f"element_bad_status:{key}")
            continue
        if status == "stated" and not el.get("locator"):
            fails.append(f"element_stated_without_locator:{key}")
        if status == "missing":
            grade = el.get("obstacle_grade")
            if grade not in OBSTACLE_GRADES:
                fails.append(f"element_missing_without_grade:{key}")
                continue
            affected = el.get("affected_targets") or []
            if not affected:
                fails.append(f"element_missing_without_affected:{key}")
            if grade == "fatal":
                for tid in affected:
                    t = targets_by_id.get(tid)
                    if t is not None and t.get("attemptable", True):
                        fails.append(
                            f"fatal_obstacle_but_attemptable:{key}:{tid}")
            if grade == "inferable":
                for tid in affected:
                    variants = {e.get("variant", "primary")
                                for e in obtained_entries
                                if e.get("id") == tid}
                    if len(variants) < 2 and not el.get("decision_ref"):
                        fails.append(
                            f"inferable_single_variant:{key}:{tid}")
            if grade == "negligible" and not el.get("justification"):
                fails.append(f"negligible_without_justification:{key}")
    for key in ELEMENT_KEYS:
        if key not in by_key:
            fails.append(f"method_element_absent:{key}")
    return fails


def validate_parameters(doc, obtained_entries):
    fails = []
    params = (doc or {}).get("parameters")
    if params is None:
        return fails
    for p in params:
        name = p.get("parameter") or p.get("name") or "?"
        prov = p.get("provenance")
        if prov not in PROVENANCES:
            fails.append(f"parameter_bad_provenance:{name}")
            continue
        if prov == "paper" and not p.get("locator"):
            fails.append(f"parameter_paper_without_locator:{name}")
        if prov == "code" and not p.get("file_ref"):
            fails.append(f"parameter_code_without_file_ref:{name}")
        if prov == "reproducer" and not p.get("decision_ref"):
            fails.append(f"parameter_reproducer_without_decision:{name}")
        if p.get("conflicts"):
            variants = {e.get("variant", "primary")
                        for e in obtained_entries}
            if len(variants) < 2 and not p.get("decision_ref"):
                fails.append(f"parameter_conflict_single_variant:{name}")
    return fails


def validate_materials(doc, targets):
    fails = []
    materials = (doc or {}).get("materials")
    if materials is None:
        return fails
    names = set()
    for m in materials:
        name = m.get("material") or m.get("name") or "?"
        names.add(name)
        status = m.get("status")
        if status == "located" and not m.get("version"):
            fails.append(f"material_located_without_version:{name}")
        if status == "missing" and not m.get("blocks"):
            fails.append(f"material_missing_without_blocks:{name}")
        if status not in ("located", "missing"):
            fails.append(f"material_bad_status:{name}")
    for t in targets or []:
        for miss in t.get("missing", []) or []:
            if miss not in names:
                fails.append(
                    f"missing_not_registered:{t.get('id')}:{miss}")
    return fails


def validate_attribution(doc, records):
    fails = []
    entries = {}
    if isinstance(doc, dict):
        for e in doc.get("entries", []) or []:
            entries[e.get("target_id")] = e
    rec_by_id = {r["id"]: r for r in records}
    for r in records:
        if not needs_attribution(r):
            continue
        tid = r["id"]
        att = entries.get(tid)
        if att is None:
            fails.append(f"attribution_missing:{tid}")
            continue
        state = att.get("state")
        if state not in ATTRIBUTION_STATES:
            fails.append(f"attribution_bad_state:{tid}")
        causes = att.get("causes") or []
        if not causes:
            fails.append(f"attribution_without_causes:{tid}")
            continue
        impl = None
        supported = []
        refuted = []
        for c in causes:
            label = c.get("label")
            if label not in TAXONOMY:
                fails.append(f"attribution_bad_label:{tid}:{label}")
                continue
            if label == "implementation_difference":
                impl = c
            if not c.get("check"):
                fails.append(f"attribution_cause_no_check:{tid}:{label}")
            status = c.get("status")
            if status not in CHECK_STATUSES:
                fails.append(f"attribution_cause_bad_status:{tid}:{label}")
                continue
            if status == "ran":
                if not c.get("result"):
                    fails.append(
                        f"attribution_ran_without_result:{tid}:{label}")
                if c.get("supports") is True:
                    supported.append(label)
                elif c.get("supports") is False:
                    refuted.append(label)
                else:
                    fails.append(
                        f"attribution_ran_without_supports:{tid}:{label}")
        if state == "resolved":
            cause = att.get("attributed_cause")
            if cause not in TAXONOMY:
                fails.append(f"attribution_resolved_without_cause:{tid}")
            elif cause not in supported:
                fails.append(f"attribution_cause_unsupported:{tid}:{cause}")
            if cause != "implementation_difference":
                if impl is None or impl.get("status") != "ran" \
                        or impl.get("supports") is not False:
                    fails.append(
                        f"attribution_impl_not_refuted:{tid}")
            if cause == "method_error":
                base = [v for v in r["variants"]
                        if v["perturbation"] == "base"]
                if not base or any(v["verdict"] != "mismatch"
                                   for v in base):
                    fails.append(f"method_error_unearned:{tid}")
                if impl is None or impl.get("status") != "ran" \
                        or impl.get("supports") is not False:
                    fails.append(f"method_error_unearned:{tid}")
        elif state == "narrowed":
            if not refuted:
                fails.append(f"attribution_narrowed_without_refuted:{tid}")
        elif state == "unresolved":
            if not att.get("missing_evidence"):
                fails.append(
                    f"attribution_unresolved_without_missing_evidence:{tid}")
    return fails, entries


def validate_runs(doc, obtained_entries):
    fails = []
    runs = (doc or {}).get("runs")
    if runs is None:
        return fails
    run_ids = set()
    for run in runs:
        rid = run.get("run_id") or run.get("id")
        if not rid:
            fails.append("run_without_id")
            continue
        run_ids.add(rid)
        if not run.get("command"):
            fails.append(f"run_without_command:{rid}")
        if "exit_status" not in run:
            fails.append(f"run_without_exit_status:{rid}")
        if not run.get("sanity_check"):
            fails.append(f"run_without_sanity_check:{rid}")
    for e in obtained_entries:
        ref = e.get("run_ref")
        if ref and ref not in run_ids:
            fails.append(f"unknown_run_ref:{e.get('id')}:{ref}")
        if not ref:
            fails.append(f"obtained_without_run_ref:{e.get('id')}")
    return fails


# --------------------------------------------------------------------------
# contract filling
# --------------------------------------------------------------------------

ALIASES = {
    "verdict": "overall_verdict",
    "conclusion": "overall_verdict",
    "grade": "overall_verdict",
    "reproducibility_verdict": "overall_verdict",
    "reproduction_verdict": "overall_verdict",
    "final_verdict": "overall_verdict",
    "results": "verdict_table",
    "comparison": "verdict_table",
    "comparison_table": "verdict_table",
    "verdicts": "verdict_table",
    "targets": "target_inventory",
    "target_table": "target_inventory",
    "discrepancy_register": "discrepancies",
    "discrepancy": "discrepancies",
    "attributions": "attribution",
    "root_cause": "attribution",
    "materials": "materials_register",
    "missing": "missing_materials",
    "environment_snapshot": "environment",
    "env_snapshot": "environment",
    "parameter_table": "parameters",
    "params": "parameters",
    "evidence": "sources",
    "citations": "sources",
    "uncertainties": "uncertainty",
    "limitations": "uncertainty",
    "rerun": "rerun_instructions",
    "reproduction_instructions": "rerun_instructions",
    "report": "reproduction_report",
    "sensitivity_analysis": "sensitivity",
    "method_checklist": "method_elements",
    "elements": "method_elements",
}


def fill_contract(fields, values):
    """Map each contract field to a canonical value key.
    Tiers: exact -> alias -> token-subset (best overlap, deterministic)."""
    filled = {}
    mapping = {}
    unfilled = []
    canon_keys = sorted(values.keys())
    for field in fields:
        nf = norm_name(field)
        key = None
        if nf in values:
            key = nf
        elif nf in ALIASES and ALIASES[nf] in values:
            key = ALIASES[nf]
        else:
            ftoks = set(nf.split("_")) - {""}
            best = None
            best_score = 0
            for ck in canon_keys:
                ctoks = set(ck.split("_"))
                overlap = len(ftoks & ctoks)
                if overlap == 0:
                    continue
                if ctoks <= ftoks or ftoks <= ctoks:
                    score = overlap * 10 - abs(len(ftoks) - len(ctoks))
                    if score > best_score:
                        best, best_score = ck, score
            key = best
        if key is None:
            filled[field] = None
            unfilled.append(field)
        else:
            filled[field] = values[key]
            mapping[field] = key
    return filled, mapping, unfilled


# --------------------------------------------------------------------------
# artifact generation
# --------------------------------------------------------------------------

def verdict_table_rows(records):
    rows = []
    for r in records:
        base = [v for v in r["variants"] if v["perturbation"] == "base"]
        rows.append({
            "id": r["id"],
            "name": r["name"],
            "central": r["central"],
            "reported": r["reported"],
            "reported_text": r.get("reported_text"),
            "reported_ci": r.get("reported_ci"),
            "source_locator": r.get("source_locator"),
            "tolerance_abs": r["tolerance_abs"],
            "obtained": [
                {"variant": v["variant"], "value": v["value"],
                 "diff": v["diff"], "rel_diff": v["rel_diff"],
                 "verdict": v["verdict"], "basis": v["basis"],
                 "n_seeds": v["n_seeds"],
                 "match_stability": v["match_stability"],
                 "run_refs": v["run_refs"]}
                for v in base],
            "verdict": r["verdict"],
            "flags": r.get("flags", []),
        })
    return rows


def sensitivity_summary(records):
    out = {}
    for r in records:
        seeds = []
        perts = []
        for v in r["variants"]:
            if v["n_seeds"] > 1:
                seeds.append({
                    "variant": v["variant"],
                    "perturbation": v["perturbation"],
                    "n_seeds": v["n_seeds"],
                    "seed_values": v["seed_values"],
                    "median": v["value"],
                    "range": v["seed_range"],
                    "match_stability": v["match_stability"],
                    "median_verdict": v["verdict"],
                })
            if v["perturbation"] != "base":
                perts.append({
                    "variant": v["variant"],
                    "perturbation": v["perturbation"],
                    "value": v["value"],
                    "verdict": v["verdict"],
                })
        if seeds or perts or r.get("flags"):
            out[r["id"]] = {
                "seed_groups": seeds,
                "perturbations": perts,
                "flags": r.get("flags", []),
            }
    return out


def discrepancies_list(records, attribution_by_id):
    out = []
    for r in records:
        if not needs_attribution(r) and r["verdict"] not in (
                "not_attempted", "not_attemptable"):
            continue
        att = attribution_by_id.get(r["id"]) or {}
        out.append({
            "target_id": r["id"],
            "name": r["name"],
            "verdict": r["verdict"],
            "reported": r["reported"],
            "source_locator": r.get("source_locator"),
            "obtained": [
                {"variant": v["variant"], "value": v["value"],
                 "diff": v["diff"], "verdict": v["verdict"],
                 "basis": v["basis"]}
                for v in r["variants"] if v["perturbation"] == "base"],
            "missing": r.get("missing"),
            "reason": r.get("reason"),
            "attribution_state": att.get("state", "pending"),
            "attributed_cause": att.get("attributed_cause"),
            "causes": att.get("causes", []),
            "missing_evidence": att.get("missing_evidence"),
        })
    return out


def md_table(headers, rows):
    lines = ["| " + " | ".join(headers) + " |",
             "|" + "---|" * len(headers)]
    for row in rows:
        cells = [str(c).replace("|", "\\|").replace("\n", " ")
                 for c in row]
        lines.append("| " + " | ".join(cells) + " |")
    return "\n".join(lines)


def fmt(x):
    if x is None:
        return ""
    if isinstance(x, float):
        return f"{x:.6g}"
    return str(x)


def build_report(ctx):
    """Assemble reproduction_report.md from computed artifacts only."""
    L = []
    L.append(f"# Reproducibility report — {ctx.get('paper') or ctx['case_id']}")
    L.append("")
    L.append(f"Case: `{ctx['case_id']}` · Status: {ctx['status']} · "
             f"Overall verdict: **{ctx['grade']}**")
    L.append("")
    L.append("## 1. Materials register")
    L.append("")
    mats = ctx.get("materials") or []
    if mats:
        L.append(md_table(
            ["Material", "Declared where", "Located version", "Status",
             "Blocks"],
            [[m.get("material") or m.get("name"), m.get("declared_where"),
              m.get("version"), m.get("status"),
              ", ".join(m.get("blocks") or [])] for m in mats]))
    else:
        L.append("No materials register supplied (materials.json absent).")
    L.append("")
    L.append("Missing materials are registered, never silently skipped "
             "or substituted.")
    L.append("")
    L.append("## 2. Method elements checklist")
    L.append("")
    els = ctx.get("method_elements") or []
    if els:
        L.append(md_table(
            ["Element", "Status", "Paper statement / locator",
             "Restored value", "Obstacle grade", "Affected targets"],
            [[e.get("element"), e.get("status"),
              e.get("paper_statement") or e.get("locator"),
              e.get("restored_value"), e.get("obstacle_grade"),
              ", ".join(e.get("affected_targets") or [])] for e in els]))
    else:
        L.append("No method-elements checklist supplied.")
    L.append("")
    L.append("## 3. Target inventory (tolerances declared before runs)")
    L.append("")
    L.append(f"Tolerance policy: {ctx.get('tolerance_policy') or '(missing)'}")
    L.append("")
    L.append(md_table(
        ["ID", "Target", "Reported (as printed)", "Reported CI",
         "Conditions", "Locator", "Tolerance (abs)", "Central"],
        [[r["id"], r["name"],
          r.get("reported_text") or fmt(r["reported"]),
          fmt(r.get("reported_ci")), r.get("conditions"),
          r.get("source_locator"), fmt(r["tolerance_abs"]),
          "yes" if r["central"] else "no"] for r in ctx["records"]]))
    L.append("")
    L.append("## 4. Parameter restoration")
    L.append("")
    params = ctx.get("parameters") or []
    if params:
        L.append(md_table(
            ["Parameter", "Value used", "Provenance", "Locator / file",
             "Alternatives", "Conflicts"],
            [[p.get("parameter") or p.get("name"), p.get("value_used"),
              p.get("provenance"),
              p.get("locator") or p.get("file_ref") or p.get("decision_ref"),
              p.get("alternatives"),
              "; ".join(p.get("conflicts") or [])] for p in params]))
    else:
        L.append("No parameter table supplied (parameters.json absent).")
    L.append("")
    L.append("## 5. Environment")
    L.append("")
    env = ctx.get("environment_summary")
    if env:
        L.append(f"- Python: {env.get('python_version')} "
                 f"({env.get('implementation')})")
        L.append(f"- Platform: {env.get('platform')}")
        L.append(f"- Packages recorded: {env.get('packages_count')}")
        L.append(f"- Input files hashed: {env.get('input_files_count')}")
        for mm in env.get("declared_mismatches") or []:
            L.append(f"- Declared-vs-actual mismatch: {mm}")
    else:
        L.append("No environment snapshot supplied (env_snapshot.json "
                 "absent); run scripts/env_snapshot.py.")
    L.append("")
    L.append("## 6. Run record")
    L.append("")
    runs = ctx.get("runs") or []
    if runs:
        L.append(md_table(
            ["Run", "Command", "Seed", "Exit", "Sanity check",
             "Output"],
            [[r.get("run_id") or r.get("id"), r.get("command"),
              r.get("seed"), r.get("exit_status"),
              r.get("sanity_check"), r.get("output_ref")] for r in runs]))
    else:
        L.append("No run record supplied (runs.json absent).")
    L.append("")
    L.append("## 7. Verdict table")
    L.append("")
    rows = []
    for r in ctx["records"]:
        base = [v for v in r["variants"] if v["perturbation"] == "base"]
        if r["verdict"] in ("not_attempted", "not_attemptable"):
            rows.append([r["id"], fmt(r["reported"]), "—", "—",
                         r["verdict"]])
        else:
            for v in base:
                rows.append([r["id"], fmt(r["reported"]), fmt(v["value"]),
                             f"{v['diff']:+.6g}",
                             f"{v['verdict']} ({v['basis']})"
                             f" [{v['variant']}]"])
            if len(base) > 1:
                rows.append([r["id"], fmt(r["reported"]), "—", "—",
                             f"target verdict: {r['verdict']}"])
    L.append(md_table(["ID", "Reported", "Obtained (median)", "Diff",
                       "Verdict"], rows))
    L.append("")
    L.append("## 8. Sensitivity (seeds and perturbations)")
    L.append("")
    sens = ctx["sensitivity"]
    if sens:
        for tid, s in sorted(sens.items()):
            L.append(f"### {tid}")
            for g in s["seed_groups"]:
                L.append(f"- variant {g['variant']} "
                         f"({g['perturbation']}): {g['n_seeds']} seeds, "
                         f"median {fmt(g['median'])}, range "
                         f"[{fmt(g['range'][0])}, {fmt(g['range'][1])}], "
                         f"match stability {fmt(g['match_stability'])}, "
                         f"median verdict {g['median_verdict']}")
            for p in s["perturbations"]:
                L.append(f"- perturbation {p['perturbation']} "
                         f"(variant {p['variant']}): {fmt(p['value'])} "
                         f"-> {p['verdict']}")
            for f in s["flags"]:
                L.append(f"- FLAG {f['flag']}: {json.dumps(f, ensure_ascii=False)}")
            L.append("")
    else:
        L.append("No multi-seed or perturbation groups in the obtained "
                 "values; sensitivity not exercised for this case.")
        L.append("")
    L.append("## 9. Discrepancy register and attribution")
    L.append("")
    for d in ctx["discrepancies"]:
        L.append(f"### {d['target_id']} — {d['name']} [{d['verdict']}]")
        L.append(f"- Reported: {fmt(d['reported'])}"
                 + (f" — {d['source_locator']}" if d.get("source_locator")
                    else ""))
        for o in d["obtained"]:
            L.append(f"- Variant {o['variant']}: obtained "
                     f"{fmt(o['value'])}, diff {o['diff']:+.6g} -> "
                     f"{o['verdict']} ({o['basis']})")
        if d.get("missing"):
            L.append(f"- Missing materials: {', '.join(d['missing'])}")
        if d.get("reason"):
            L.append(f"- Not attempted: {d['reason']}")
        if d["causes"]:
            L.append("- Candidate causes (ranked):")
            for c in d["causes"]:
                L.append(f"  - {c.get('label')} — check: {c.get('check')} "
                         f"— status: {c.get('status')}"
                         + (f" — result: {c.get('result')}"
                            if c.get("result") else "")
                         + (f" — supports: {c.get('supports')}"
                            if c.get("supports") is not None else ""))
        else:
            L.append("- Candidate causes: PENDING (attribution.json entry "
                     "required; self-check fails until filled)")
        L.append(f"- Attribution: {d['attribution_state']}"
                 + (f" — {d['attributed_cause']}"
                    if d.get("attributed_cause") else ""))
        if d.get("missing_evidence"):
            L.append(f"- Missing evidence: {d['missing_evidence']}")
        L.append("")
    if not ctx["discrepancies"]:
        L.append("No discrepancies: every attempted target matched.")
        L.append("")
    L.append("## 10. Graded conclusion")
    L.append("")
    L.append(f"**{ctx['grade']}**"
             + (f" ({ctx['grade_basis'].get('sub_case')})"
                if ctx["grade_basis"].get("sub_case") else ""))
    L.append("")
    gb = ctx["grade_basis"]
    L.append(f"- Attempted: {', '.join(gb['attempted']) or 'none'}")
    L.append(f"- Match: {', '.join(gb['match']) or 'none'}")
    L.append(f"- Near: {', '.join(gb['near']) or 'none'}")
    L.append(f"- Mismatch: {', '.join(gb['mismatch']) or 'none'}")
    L.append(f"- Variant-dependent: "
             f"{', '.join(gb['variant_dependent']) or 'none'}")
    L.append(f"- Not attempted: {', '.join(gb['not_attempted']) or 'none'}")
    L.append(f"- Not attemptable: "
             f"{', '.join(gb['not_attemptable']) or 'none'}")
    L.append(f"- Flagged central targets: "
             f"{', '.join(gb['flagged_central']) or 'none'}")
    L.append("")
    L.append("## 11. Re-run instructions")
    L.append("")
    L.append("Third-party re-run, in order (see rerun_manifest.json for "
             "input/output SHA-256):")
    L.append("")
    for i, cmd in enumerate(ctx["rerun_commands"], 1):
        L.append(f"{i}. `{cmd}`")
    L.append("")
    L.append("## 12. Uncertainty and limits")
    L.append("")
    for u in ctx["uncertainties"]:
        L.append(f"- {u}")
    if not ctx["uncertainties"]:
        L.append("- None recorded.")
    L.append("")
    return "\n".join(L)


def env_summary(snapshot):
    if not snapshot:
        return None
    py = snapshot.get("python") or {}
    plat = snapshot.get("platform") or {}
    return {
        "python_version": py.get("version"),
        "implementation": py.get("implementation"),
        "platform": f"{plat.get('system')} {plat.get('release')} "
                    f"{plat.get('machine')}",
        "packages_count": len(snapshot.get("packages") or {}),
        "input_files_count": len(snapshot.get("input_files") or []),
        "input_files": snapshot.get("input_files") or [],
        "declared_mismatches": snapshot.get("declared_mismatches") or [],
    }


# --------------------------------------------------------------------------
# modes
# --------------------------------------------------------------------------

def load_optional(path):
    if not path:
        return None, None
    try:
        return load_json(path), None
    except (OSError, json.JSONDecodeError) as e:
        return None, str(e)


def ensure_out_dir(out_dir):
    try:
        os.makedirs(out_dir, exist_ok=True)
        probe = os.path.join(out_dir, ".write_probe")
        with open(probe, "w", encoding="utf-8") as f:
            f.write("ok")
        os.remove(probe)
        return True
    except OSError:
        return False


def provisional_result(case_id, fields, note):
    values = {"case_id": case_id, "status": "partial"}
    filled, mapping, unfilled = fill_contract(fields, values)
    result = {
        "case_id": case_id,
        "status": "partial",
        "provisional": True,
        "note": note,
        "unfilled_contract_fields": unfilled,
        "contract_mapping": mapping,
        "artifacts": ["result.json", "case_contract.json",
                      "self_check.json"],
        "uncertainties": [
            "Provisional result written by init before any reproduction "
            "run; all contract values pending."],
    }
    result.update({k: v for k, v in filled.items()
                   if k not in ("case_id", "status")})
    return result


def mode_init(args):
    if not ensure_out_dir(args.out_dir):
        print(f"output directory unwritable: {args.out_dir}",
              file=sys.stderr)
        return 2
    case, err = load_optional(args.case)
    case_id, fields = (None, [])
    if case is not None:
        case_id, fields = parse_contract(case)
    if not case_id:
        case_id = "unknown"
    write_json(os.path.join(args.out_dir, "case_contract.json"), {
        "case_id": case_id,
        "output_contract_fields": fields,
        "case_read_error": err,
    })
    result = provisional_result(
        case_id, fields,
        "init: provisional field-complete result; finalize replaces it.")
    write_json(os.path.join(args.out_dir, "result.json"), result)
    write_json(os.path.join(args.out_dir, "self_check.json"), {
        "stage": "init",
        "checks": [{"check": "provisional_result_written",
                    "status": "PASS"}],
        "fails": [] if err is None else [f"case_unreadable:{err}"],
    })
    print(f"init: provisional result.json written for case {case_id} "
          f"({len(fields)} contract fields)")
    return 0


def collect_inputs(args):
    """Load all optional inputs; return dict + list of load fails."""
    data = {}
    fails = []
    for key, path in [("case", args.case), ("targets", args.targets),
                      ("obtained", args.obtained),
                      ("parameters", args.parameters),
                      ("method_elements", args.method_elements),
                      ("materials", args.materials),
                      ("attribution", args.attribution),
                      ("runs", args.runs),
                      ("env_snapshot", args.env_snapshot)]:
        if path is None:
            data[key] = None
            continue
        doc, err = load_optional(path)
        data[key] = doc
        if err is not None:
            fails.append(f"{key}_unreadable:{err}")
    return data, fails


def run_validations(data):
    fails = []
    targets_doc = data.get("targets") or {}
    targets = targets_doc.get("targets") or []
    targets_by_id = {t.get("id"): t for t in targets}
    obtained_entries = ((data.get("obtained") or {}).get("results")
                        or [])
    if data.get("targets") is not None:
        fails += validate_targets(targets_doc)
    if data.get("method_elements") is not None:
        fails += validate_method_elements(
            data["method_elements"], targets_by_id, obtained_entries)
    if data.get("parameters") is not None:
        fails += validate_parameters(data["parameters"], obtained_entries)
    if data.get("materials") is not None:
        fails += validate_materials(data["materials"], targets)
    if data.get("runs") is not None:
        fails += validate_runs(data["runs"], obtained_entries)
    return fails


def mode_validate(args):
    data, load_fails = collect_inputs(args)
    fails = load_fails + run_validations(data)
    records = []
    if data.get("targets") and data.get("obtained") is not None:
        records = judge_targets(data["targets"].get("targets") or [],
                                (data["obtained"] or {}).get("results")
                                or [])
    if data.get("attribution") is not None and records:
        afails, _ = validate_attribution(data["attribution"], records)
        fails += afails
    for f in fails:
        print(f"FAIL {f}")
    print(f"validate: {len(fails)} fail(s)")
    return 1 if fails else 0


def mode_finalize(args):
    if not ensure_out_dir(args.out_dir):
        print(f"output directory unwritable: {args.out_dir}",
              file=sys.stderr)
        return 2
    data, load_fails = collect_inputs(args)
    fails = list(load_fails)
    checks = []

    case_id, fields = (None, [])
    if data.get("case") is not None:
        case_id, fields = parse_contract(data["case"])
    if not case_id:
        case_id = "unknown"
        fails.append("case_id_missing")

    targets_doc = data.get("targets") or {}
    targets = targets_doc.get("targets") or []
    obtained_entries = ((data.get("obtained") or {}).get("results")
                        or [])
    if data.get("targets") is None:
        fails.append("targets_unavailable")
    if data.get("obtained") is None:
        fails.append("obtained_unavailable")

    fails += run_validations(data)

    records = judge_targets(targets, obtained_entries) if targets else []
    summary = {}
    for r in records:
        summary[r["verdict"]] = summary.get(r["verdict"], 0) + 1

    attribution_by_id = {}
    if records:
        afails, attribution_by_id = validate_attribution(
            data.get("attribution") or {}, records)
        fails += afails

    grade, grade_basis = derive_grade(records, attribution_by_id)
    sens = sensitivity_summary(records)
    discrepancies = discrepancies_list(records, attribution_by_id)

    # conservation check
    total = len(records)
    counted = sum(summary.values())
    checks.append({
        "check": "conservation_targets",
        "status": "PASS" if total == counted else "FAIL",
        "detail": f"{counted} verdicts for {total} targets"})
    if total != counted:
        fails.append("conservation_targets")

    # anchors check
    anchor_fails = [f"anchor_missing:{r['id']}" for r in records
                    if not r.get("source_locator")]
    anchor_fails += [f"run_ref_missing:{e.get('id')}"
                     for e in obtained_entries if not e.get("run_ref")]
    checks.append({
        "check": "anchors_present",
        "status": "PASS" if not anchor_fails else "FAIL",
        "detail": "; ".join(anchor_fails) or "all anchors present"})
    fails += anchor_fails

    uncertainties = []
    for r in records:
        if r["verdict"] == "not_attemptable":
            uncertainties.append(
                f"{r['id']}: not attemptable; missing "
                f"{', '.join(r.get('missing') or [])}")
        if r["verdict"] == "not_attempted":
            uncertainties.append(
                f"{r['id']}: not attempted ({r.get('reason')})")
        for fl in r.get("flags", []):
            uncertainties.append(f"{r['id']}: flag {fl['flag']}")
    for d in discrepancies:
        if d["attribution_state"] in ("pending", "unresolved"):
            uncertainties.append(
                f"{d['target_id']}: attribution {d['attribution_state']}"
                + (f"; missing evidence: {d['missing_evidence']}"
                   if d.get("missing_evidence") else ""))
    if data.get("env_snapshot") is None:
        uncertainties.append("environment snapshot not supplied")
    if data.get("method_elements") is None:
        uncertainties.append("method-elements checklist not supplied")

    rerun_commands = [
        "python3 $SKILL_DIR/scripts/reproduce.py init "
        "--case /input/case.json --out-dir /app/output",
        "python3 $SKILL_DIR/scripts/env_snapshot.py "
        "--out /app/work/env_snapshot.json <input files...>",
        "python3 $SKILL_DIR/scripts/reproduce.py finalize "
        "--case /input/case.json --targets /app/work/targets.json "
        "--obtained /app/work/obtained.json "
        "--method-elements /app/work/method_elements.json "
        "--materials /app/work/materials.json "
        "--parameters /app/work/parameters.json "
        "--attribution /app/work/attribution.json "
        "--runs /app/work/runs.json "
        "--env-snapshot /app/work/env_snapshot.json "
        "--out-dir /app/output",
        "python3 $SKILL_DIR/scripts/reproduce.py verify "
        "--out-dir /app/output --case /input/case.json",
    ]
    run_commands = [r.get("command") for r in
                    ((data.get("runs") or {}).get("runs") or [])
                    if r.get("command")]
    rerun_commands = run_commands + rerun_commands

    ctx = {
        "case_id": case_id,
        "paper": targets_doc.get("paper"),
        "status": "partial",
        "grade": grade,
        "grade_basis": grade_basis,
        "records": records,
        "tolerance_policy": targets_doc.get("tolerance_policy"),
        "materials": (data.get("materials") or {}).get("materials"),
        "method_elements": (data.get("method_elements") or {}).get(
            "elements"),
        "parameters": (data.get("parameters") or {}).get("parameters"),
        "environment_summary": env_summary(data.get("env_snapshot")),
        "runs": (data.get("runs") or {}).get("runs"),
        "sensitivity": sens,
        "discrepancies": discrepancies,
        "rerun_commands": rerun_commands,
        "uncertainties": uncertainties,
    }

    artifact_names = [
        "result.json", "case_contract.json", "verdicts.json",
        "verdict_table.md", "discrepancy_register.md",
        "materials_register.md", "method_elements.md",
        "parameter_table.md", "sensitivity.json",
        "reproduction_report.md", "rerun_manifest.json",
        "self_check.json", "targets.json", "obtained.json",
    ]
    for key, fname in [("parameters", "parameters.json"),
                       ("method_elements", "method_elements.json"),
                       ("materials", "materials.json"),
                       ("attribution", "attribution.json"),
                       ("runs", "runs.json"),
                       ("env_snapshot", "env_snapshot.json")]:
        if data.get(key) is not None:
            artifact_names.append(fname)

    values = {
        "case_id": case_id,
        "status": "partial",
        "overall_verdict": grade,
        "grade_basis": grade_basis,
        "verdict_summary": summary,
        "verdict_table": verdict_table_rows(records),
        "target_inventory": targets,
        "discrepancies": discrepancies,
        "attribution": [attribution_by_id[k]
                        for k in sorted(attribution_by_id)],
        "materials_register": ctx["materials"] or [],
        "missing_materials": sorted({
            m for r in records for m in (r.get("missing") or [])}),
        "method_elements": ctx["method_elements"] or [],
        "parameters": ctx["parameters"] or [],
        "environment": ctx["environment_summary"] or {},
        "sensitivity": sens,
        "uncertainty": uncertainties,
        "sources": sorted({r["source_locator"] for r in records
                           if r.get("source_locator")}),
        "artifacts": artifact_names,
        "rerun_instructions": rerun_commands,
        "reproduction_report": "reproduction_report.md",
        "summary": (
            f"Graded verdict {grade} over {total} targets "
            f"({summary}); basis in grade_basis."),
    }
    filled, mapping, unfilled = fill_contract(fields, values)
    if unfilled:
        uncertainties.append(
            "contract fields without an honest source: "
            + ", ".join(unfilled))

    status = "complete" if (not fails and not unfilled) else "partial"
    ctx["status"] = status
    values["status"] = status
    filled, mapping, unfilled = fill_contract(fields, values)

    # ---- write artifacts (inputs copied for independent verify) ----
    out = args.out_dir
    write_json(os.path.join(out, "case_contract.json"), {
        "case_id": case_id, "output_contract_fields": fields})
    write_json(os.path.join(out, "targets.json"), targets_doc)
    write_json(os.path.join(out, "obtained.json"),
               data.get("obtained") or {"results": []})
    for key, fname in [("parameters", "parameters.json"),
                       ("method_elements", "method_elements.json"),
                       ("materials", "materials.json"),
                       ("attribution", "attribution.json"),
                       ("runs", "runs.json"),
                       ("env_snapshot", "env_snapshot.json")]:
        if data.get(key) is not None:
            write_json(os.path.join(out, fname), data[key])

    write_json(os.path.join(out, "verdicts.json"), {
        "case_id": case_id,
        "summary": summary,
        "overall_verdict": grade,
        "grade_basis": grade_basis,
        "verdicts": records,
    })
    write_json(os.path.join(out, "sensitivity.json"), sens)

    vt = ["# Verdict table", ""]
    vt.append(md_table(
        ["ID", "Reported", "Obtained (median)", "Diff", "Rel diff",
         "Verdict", "Basis", "Locator"],
        [[row["id"], fmt(row["reported"]),
          fmt(row["obtained"][0]["value"]) if row["obtained"] else "—",
          f"{row['obtained'][0]['diff']:+.6g}" if row["obtained"] else "—",
          fmt(row["obtained"][0]["rel_diff"]) if row["obtained"] else "—",
          row["verdict"],
          row["obtained"][0]["basis"] if row["obtained"] else "—",
          row["source_locator"]]
         for row in verdict_table_rows(records)]))
    write_text(os.path.join(out, "verdict_table.md"), "\n".join(vt) + "\n")

    reg = ["# Discrepancy register", "",
           "Numeric facts computed by reproduce.py; candidate causes and "
           "check results come from attribution.json (machine-checked). "
           "PENDING entries fail the self-check until filled.", ""]
    for d in discrepancies:
        reg.append(f"## {d['target_id']} — {d['name']} [{d['verdict']}]")
        reg.append(f"- Reported: {fmt(d['reported'])}"
                   + (f" — {d['source_locator']}"
                      if d.get("source_locator") else ""))
        for o in d["obtained"]:
            reg.append(f"- Variant {o['variant']}: obtained "
                       f"{fmt(o['value'])}, diff {o['diff']:+.6g} -> "
                       f"{o['verdict']} ({o['basis']})")
        if d.get("missing"):
            reg.append(f"- Missing materials: {', '.join(d['missing'])}")
        if d.get("reason"):
            reg.append(f"- Not attempted: {d['reason']}")
        if d["causes"]:
            reg.append("- Candidate causes (ranked):")
            for c in d["causes"]:
                reg.append(f"  - {c.get('label')} — check: "
                           f"{c.get('check')} — status: {c.get('status')}"
                           + (f" — result: {c.get('result')}"
                              if c.get("result") else ""))
        else:
            reg.append("- Candidate causes: PENDING")
        reg.append(f"- Attribution: {d['attribution_state']}"
                   + (f" — {d['attributed_cause']}"
                      if d.get("attributed_cause") else ""))
        if d.get("missing_evidence"):
            reg.append(f"- Missing evidence: {d['missing_evidence']}")
        reg.append("")
    if not discrepancies:
        reg.append("No discrepancies: every attempted target matched.")
    write_text(os.path.join(out, "discrepancy_register.md"),
               "\n".join(reg) + "\n")

    def simple_md(title, headers, rows, empty_note):
        lines = [f"# {title}", ""]
        if rows:
            lines.append(md_table(headers, rows))
        else:
            lines.append(empty_note)
        return "\n".join(lines) + "\n"

    write_text(os.path.join(out, "materials_register.md"), simple_md(
        "Materials register",
        ["Material", "Declared where", "Located version", "Status",
         "Blocks"],
        [[m.get("material") or m.get("name"), m.get("declared_where"),
          m.get("version"), m.get("status"),
          ", ".join(m.get("blocks") or [])]
         for m in (ctx["materials"] or [])],
        "No materials register supplied."))
    write_text(os.path.join(out, "method_elements.md"), simple_md(
        "Method elements checklist",
        ["Element", "Status", "Paper statement / locator",
         "Restored value", "Obstacle grade", "Affected targets",
         "Justification"],
        [[e.get("element"), e.get("status"),
          e.get("paper_statement") or e.get("locator"),
          e.get("restored_value"), e.get("obstacle_grade"),
          ", ".join(e.get("affected_targets") or []),
          e.get("justification")]
         for e in (ctx["method_elements"] or [])],
        "No method-elements checklist supplied."))
    write_text(os.path.join(out, "parameter_table.md"), simple_md(
        "Parameter restoration table",
        ["Parameter", "Value used", "Provenance", "Locator / file",
         "Alternatives", "Conflicts"],
        [[p.get("parameter") or p.get("name"), p.get("value_used"),
          p.get("provenance"),
          p.get("locator") or p.get("file_ref") or p.get("decision_ref"),
          p.get("alternatives"), "; ".join(p.get("conflicts") or [])]
         for p in (ctx["parameters"] or [])],
        "No parameter table supplied."))

    write_text(os.path.join(out, "reproduction_report.md"),
               build_report(ctx))

    result = {
        "case_id": case_id,
        "status": status,
        "overall_verdict": grade,
        "grade_basis": grade_basis,
        "verdict_summary": summary,
        "unfilled_contract_fields": unfilled,
        "contract_mapping": mapping,
        "artifacts": artifact_names,
        "uncertainties": uncertainties,
        "sources": values["sources"],
    }
    for k, v in filled.items():
        if k not in result:
            result[k] = v
    write_json(os.path.join(out, "result.json"), result)

    # rerun manifest (hashes over artifacts except manifest/self-check)
    hashed = {}
    for name in artifact_names:
        if name in ("rerun_manifest.json", "self_check.json"):
            continue
        p = os.path.join(out, name)
        if os.path.exists(p):
            hashed[name] = sha256_of(p)
    write_json(os.path.join(out, "rerun_manifest.json"), {
        "case_id": case_id,
        "commands": rerun_commands,
        "artifact_sha256": hashed,
        "note": "Re-run commands in order; verify recomputes these "
                "hashes. Environment differences may change "
                "env_snapshot.json only.",
    })

    checks.append({
        "check": "contract_fields_present",
        "status": "PASS",
        "detail": f"{len(fields)} contract fields in result.json; "
                  f"unfilled: {unfilled or 'none'}"})
    checks.append({
        "check": "grade_derivation",
        "status": "PASS",
        "detail": f"{grade} from basis {grade_basis}"})
    write_json(os.path.join(out, "self_check.json"), {
        "stage": "finalize",
        "checks": checks,
        "fails": fails,
        "status": status,
        "overall_verdict": grade,
    })
    for f in fails:
        print(f"FAIL {f}")
    print(f"finalize: grade={grade} status={status} "
          f"summary={json.dumps(summary, ensure_ascii=False)} "
          f"fails={len(fails)} unfilled={len(unfilled)}")
    return 1 if fails else 0


def mode_verify(args):
    out = args.out_dir
    fails = []

    def need(name):
        p = os.path.join(out, name)
        if not os.path.exists(p):
            fails.append(f"artifact_missing:{name}")
            return None
        return p

    case_id, fields = (None, [])
    if args.case:
        case, err = load_optional(args.case)
        if case is not None:
            case_id, fields = parse_contract(case)
    cc_path = need("case_contract.json")
    if cc_path and not fields:
        cc = load_json(cc_path)
        case_id = cc.get("case_id")
        fields = cc.get("output_contract_fields") or []

    targets_doc = load_json(need("targets.json")) if need("targets.json") \
        else {}
    obtained_doc = load_json(need("obtained.json")) \
        if need("obtained.json") else {}
    verdicts_doc = load_json(need("verdicts.json")) \
        if need("verdicts.json") else {}
    result = load_json(need("result.json")) if need("result.json") else {}

    targets = targets_doc.get("targets") or []
    obtained_entries = obtained_doc.get("results") or []
    records = judge_targets(targets, obtained_entries)

    attribution_doc, _ = load_optional(
        os.path.join(out, "attribution.json"))
    afails, attribution_by_id = validate_attribution(
        attribution_doc or {}, records)
    fails += afails

    grade, grade_basis = derive_grade(records, attribution_by_id)
    if verdicts_doc.get("overall_verdict") != grade:
        fails.append(
            f"grade_mismatch:stored={verdicts_doc.get('overall_verdict')}"
            f" recomputed={grade}")
    stored = {v["id"]: v for v in verdicts_doc.get("verdicts") or []}
    for r in records:
        s = stored.get(r["id"])
        if s is None:
            fails.append(f"verdict_missing:{r['id']}")
            continue
        if s.get("verdict") != r["verdict"]:
            fails.append(
                f"verdict_mismatch:{r['id']}:stored={s.get('verdict')} "
                f"recomputed={r['verdict']}")
        svars = {(v["variant"], v["perturbation"]): v
                 for v in s.get("variants") or []}
        for v in r["variants"]:
            sv = svars.get((v["variant"], v["perturbation"]))
            if sv is None or abs((sv.get("value") or 0) - v["value"]) > 1e-9:
                fails.append(
                    f"variant_value_mismatch:{r['id']}:{v['variant']}")

    # conservation
    summary = {}
    for r in records:
        summary[r["verdict"]] = summary.get(r["verdict"], 0) + 1
    if verdicts_doc.get("summary") != summary:
        fails.append("summary_mismatch")

    # contract completeness
    if result.get("case_id") != case_id:
        fails.append("result_case_id_mismatch")
    for f in fields:
        if f not in result:
            fails.append(f"contract_field_missing:{f}")
    unfilled = result.get("unfilled_contract_fields") or []
    for f in unfilled:
        if result.get(f) is not None:
            fails.append(f"unfilled_but_filled:{f}")
    if result.get("overall_verdict") != grade:
        fails.append("result_grade_mismatch")
    if result.get("status") == "complete" and unfilled:
        fails.append("complete_with_unfilled")

    # anchors + structural validations from output copies
    for r in records:
        if not r.get("source_locator"):
            fails.append(f"anchor_missing:{r['id']}")
    for e in obtained_entries:
        if not e.get("run_ref"):
            fails.append(f"run_ref_missing:{e.get('id')}")
    targets_by_id = {t.get("id"): t for t in targets}
    me_doc, _ = load_optional(os.path.join(out, "method_elements.json"))
    if me_doc is not None:
        fails += validate_method_elements(me_doc, targets_by_id,
                                          obtained_entries)
    p_doc, _ = load_optional(os.path.join(out, "parameters.json"))
    if p_doc is not None:
        fails += validate_parameters(p_doc, obtained_entries)
    mat_doc, _ = load_optional(os.path.join(out, "materials.json"))
    if mat_doc is not None:
        fails += validate_materials(mat_doc, targets)
    runs_doc, _ = load_optional(os.path.join(out, "runs.json"))
    if runs_doc is not None:
        fails += validate_runs(runs_doc, obtained_entries)
    fails += validate_targets(targets_doc)

    # manifest hashes
    man_path = need("rerun_manifest.json")
    if man_path:
        manifest = load_json(man_path)
        for name, expected in (manifest.get("artifact_sha256")
                               or {}).items():
            p = os.path.join(out, name)
            if not os.path.exists(p):
                fails.append(f"manifest_artifact_missing:{name}")
            elif sha256_of(p) != expected:
                fails.append(f"manifest_hash_mismatch:{name}")

    for f in fails:
        print(f"FAIL {f}")
    print(f"verify: {'PASS' if not fails else 'FAIL'} "
          f"({len(fails)} fail(s)); grade={grade}")
    return 1 if fails else 0


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="mode", required=True)

    p = sub.add_parser("init")
    p.add_argument("--case", required=True)
    p.add_argument("--out-dir", default="/app/output")

    p = sub.add_parser("validate")
    p.add_argument("--case")
    p.add_argument("--targets")
    p.add_argument("--obtained")
    p.add_argument("--parameters")
    p.add_argument("--method-elements")
    p.add_argument("--materials")
    p.add_argument("--attribution")
    p.add_argument("--runs")
    p.add_argument("--env-snapshot")

    p = sub.add_parser("finalize")
    p.add_argument("--case", required=True)
    p.add_argument("--targets")
    p.add_argument("--obtained")
    p.add_argument("--parameters")
    p.add_argument("--method-elements")
    p.add_argument("--materials")
    p.add_argument("--attribution")
    p.add_argument("--runs")
    p.add_argument("--env-snapshot")
    p.add_argument("--out-dir", default="/app/output")

    p = sub.add_parser("verify")
    p.add_argument("--case")
    p.add_argument("--out-dir", default="/app/output")

    args = ap.parse_args()
    if args.mode == "init":
        return mode_init(args)
    if args.mode == "validate":
        return mode_validate(args)
    if args.mode == "finalize":
        return mode_finalize(args)
    if args.mode == "verify":
        return mode_verify(args)
    return 2


if __name__ == "__main__":
    sys.exit(main())
