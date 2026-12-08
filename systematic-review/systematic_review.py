#!/usr/bin/env python3
"""Systematic-review mechanical checker (stdlib only).

Checks the parts of a systematic review that must balance mechanically:
  1. PRISMA-style screening-flow reconciliation (every stage count must
     follow from the previous stage; discrepancies are flagged with
     expected vs actual, never silently adjusted).
  2. Extraction-table validation (required fields, value ranges,
     source anchors).
  3. Risk-of-bias summary matrix (per-domain counts; stated overall
     judgement checked against the domain-derived overall).
  4. Synthesis-readiness per outcome (comparability flags; pooling is
     only ever a *candidate* verdict — this script never pools, and
     vote-counting by significance is reported as prohibited).

Usage:
    python3 systematic_review.py <review.json> [--out DIR]

Input JSON schema (see templates/):
    {
      "flow": {
        "identified": int, "duplicates_removed": int, "screened": int,
        "excluded_title_abstract": int, "sought_full_text": int,
        "not_retrieved": int, "assessed_full_text": int,
        "excluded_full_text": {"reason": count, ...} or int,
        "included": int
      },
      "extraction": [
        {"study_id": str, "design": str, "year": int,
         "population": str, "intervention": str, "comparator": str,
         "outcome": str, "effect_measure": str,
         "effect_estimate": float|null, "ci_lower": float|null,
         "ci_upper": float|null, "p_value": float|null,
         "n_total": int, "source_anchor": str}
      ],
      "risk_of_bias": [
        {"study_id": str,
         "domains": {"randomization": "low|some_concerns|high",
                     "deviations": ..., "missing_data": ...,
                     "measurement": ..., "selective_reporting": ...},
         "overall_stated": "low|some_concerns|high"}
      ],
      "outcome_comparability": {
        "<outcome>": {"populations_comparable": bool,
                      "interventions_comparable": bool,
                      "notes": str}
      }
    }

Exit codes: 0 = no errors (warnings allowed), 1 = errors found,
2 = input unreadable / schema broken.
Outputs: report.json + report.md in --out dir (default: stdout JSON only
when --out omitted; report.md still printed to stdout in that case).
"""
import argparse
import json
import os
import sys

ROB_DOMAINS = ["randomization", "deviations", "missing_data",
               "measurement", "selective_reporting"]
ROB_LEVELS = {"low": 0, "some_concerns": 1, "high": 2}
REQUIRED_EXTRACTION = ["study_id", "design", "year", "population",
                       "intervention", "comparator", "outcome",
                       "n_total", "source_anchor"]


def derive_overall(domains):
    vals = [ROB_LEVELS.get(v) for v in domains.values()]
    if any(v is None for v in vals):
        return None
    worst = max(vals) if vals else 0
    return {0: "low", 1: "some_concerns", 2: "high"}[worst]


def check_flow(flow, extraction, rob):
    errors, warnings, checks = [], [], []

    def eq(name, expected, actual):
        ok = expected == actual
        checks.append({"check": name, "expected": expected,
                       "actual": actual, "ok": ok,
                       "delta": (actual - expected)
                       if isinstance(actual, int) and isinstance(expected, int)
                       else None})
        if not ok:
            errors.append(
                f"flow imbalance at {name}: expected {expected}, "
                f"reported {actual} (delta {actual - expected:+d})")

    def need(key):
        v = flow.get(key)
        if not isinstance(v, int) or v < 0:
            errors.append(f"flow.{key} missing or not a non-negative int: {v!r}")
            return None
        return v

    identified = need("identified")
    dup = need("duplicates_removed")
    screened = need("screened")
    ex_ta = need("excluded_title_abstract")
    sought = need("sought_full_text")
    not_ret = need("not_retrieved")
    assessed = need("assessed_full_text")
    included = need("included")

    ex_ft_raw = flow.get("excluded_full_text")
    if isinstance(ex_ft_raw, dict):
        bad = {k: v for k, v in ex_ft_raw.items()
               if not isinstance(v, int) or v < 0}
        if bad:
            errors.append(f"flow.excluded_full_text has invalid counts: {bad}")
        ex_ft = sum(v for v in ex_ft_raw.values() if isinstance(v, int))
        reasons = dict(ex_ft_raw)
    elif isinstance(ex_ft_raw, int):
        ex_ft = ex_ft_raw
        reasons = {}
        warnings.append("excluded_full_text given as a bare total; "
                        "per-reason breakdown required for auditability")
    else:
        errors.append("flow.excluded_full_text missing (dict of reasons or int)")
        ex_ft, reasons = None, {}

    if None not in (identified, dup, screened):
        eq("screened = identified - duplicates_removed",
           identified - dup, screened)
    if None not in (screened, ex_ta, sought):
        eq("sought_full_text = screened - excluded_title_abstract",
           screened - ex_ta, sought)
    if None not in (sought, not_ret, assessed):
        eq("assessed_full_text = sought_full_text - not_retrieved",
           sought - not_ret, assessed)
    if None not in (assessed, ex_ft, included):
        eq("included = assessed_full_text - excluded_full_text",
           assessed - ex_ft, included)

    if included is not None:
        ext_ids = {r.get("study_id") for r in extraction}
        if len(extraction) != included:
            errors.append(
                f"included={included} but extraction table has "
                f"{len(extraction)} rows ({len(ext_ids)} distinct study_ids)")
        rob_ids = {r.get("study_id") for r in rob}
        if rob and rob_ids != ext_ids:
            errors.append(
                f"risk-of-bias study set {sorted(rob_ids)} != extraction "
                f"study set {sorted(ext_ids)}")
    return checks, reasons, errors, warnings


def check_extraction(rows):
    errors, warnings = [], []
    seen = set()
    for i, r in enumerate(rows):
        sid = r.get("study_id", f"row{i}")
        if sid in seen:
            errors.append(f"{sid}: duplicate study_id in extraction table")
        seen.add(sid)
        for f in REQUIRED_EXTRACTION:
            if r.get(f) in (None, ""):
                errors.append(f"{sid}: required field '{f}' missing/empty")
        y = r.get("year")
        if isinstance(y, int) and not (1900 <= y <= 2100):
            errors.append(f"{sid}: year {y} outside 1900-2100")
        n = r.get("n_total")
        if isinstance(n, int) and n <= 0:
            errors.append(f"{sid}: n_total must be > 0, got {n}")
        p = r.get("p_value")
        if p is not None and not (0.0 <= p <= 1.0):
            errors.append(f"{sid}: p_value {p} outside [0,1]")
        lo, hi, est = r.get("ci_lower"), r.get("ci_upper"), r.get("effect_estimate")
        if lo is not None and hi is not None and lo > hi:
            errors.append(f"{sid}: ci_lower {lo} > ci_upper {hi}")
        if est is not None and lo is not None and hi is not None \
                and not (lo <= est <= hi):
            warnings.append(f"{sid}: effect_estimate {est} outside its "
                            f"CI [{lo}, {hi}] — verify extraction")
        if est is not None and not r.get("effect_measure"):
            warnings.append(f"{sid}: effect_estimate present but "
                            f"effect_measure not named")
        if est is None:
            warnings.append(f"{sid}: no effect_estimate extracted "
                            f"(narrative-only for its outcome)")
    return errors, warnings


def check_rob(rows):
    errors, warnings = [], []
    matrix = {d: {"low": 0, "some_concerns": 0, "high": 0} for d in ROB_DOMAINS}
    overall_counts = {"low": 0, "some_concerns": 0, "high": 0}
    per_study = []
    for r in rows:
        sid = r.get("study_id", "?")
        domains = r.get("domains", {})
        for d in ROB_DOMAINS:
            v = domains.get(d)
            if v not in ROB_LEVELS:
                errors.append(f"{sid}: RoB domain '{d}' judgement "
                              f"missing/invalid: {v!r}")
            else:
                matrix[d][v] += 1
        derived = derive_overall({d: domains.get(d) for d in ROB_DOMAINS
                                  if domains.get(d) in ROB_LEVELS})
        stated = r.get("overall_stated")
        if derived is not None:
            overall_counts[derived] += 1
        if stated not in ROB_LEVELS:
            errors.append(f"{sid}: overall_stated missing/invalid: {stated!r}")
        elif derived is not None and stated != derived:
            errors.append(f"{sid}: overall_stated '{stated}' != "
                            f"domain-derived '{derived}'")
        per_study.append({"study_id": sid, "overall_derived": derived,
                          "overall_stated": stated})
    return matrix, overall_counts, per_study, errors, warnings


def synthesis_readiness(extraction, rob_by_id, comparability):
    outcomes = {}
    for r in extraction:
        outcomes.setdefault(r.get("outcome", "?"), []).append(r)
    report = {}
    for outcome, rows in sorted(outcomes.items()):
        designs = sorted({r.get("design") for r in rows})
        measures = sorted({r.get("effect_measure") for r in rows
                           if r.get("effect_measure")})
        with_effect = [r for r in rows if r.get("effect_estimate") is not None]
        with_ci = [r for r in rows if r.get("ci_lower") is not None
                   and r.get("ci_upper") is not None]
        high_rob = [r["study_id"] for r in rows
                    if rob_by_id.get(r["study_id"]) == "high"]
        comp = comparability.get(outcome, {})
        flags, reasons = [], []
        if len(rows) < 2:
            flags.append("single_study")
            reasons.append("only one study reports this outcome")
        if len(designs) > 1:
            flags.append("mixed_designs")
            reasons.append(f"designs differ: {designs}")
        if len(measures) > 1:
            flags.append("mixed_effect_measures")
            reasons.append(f"effect measures differ: {measures}")
        if len(with_effect) < len(rows):
            flags.append("missing_effect_estimates")
            reasons.append(f"{len(rows) - len(with_effect)} of {len(rows)} "
                           f"studies lack an effect estimate")
        if len(with_ci) < 2:
            flags.append("insufficient_precision_data")
            reasons.append("fewer than 2 studies report a CI; "
                           "heterogeneity cannot be assessed")
        if comp.get("populations_comparable") is False:
            flags.append("populations_not_comparable")
            reasons.append("protocol comparability assessment: "
                           "populations not comparable")
        if comp.get("interventions_comparable") is False:
            flags.append("interventions_not_comparable")
            reasons.append("protocol comparability assessment: "
                           "interventions not comparable")
        if high_rob:
            flags.append("high_risk_of_bias_present")
            reasons.append(f"high overall RoB: {high_rob} — sensitivity "
                           f"analysis excluding them is required if pooling")
        blocking = {"single_study", "mixed_designs", "mixed_effect_measures",
                    "populations_not_comparable",
                    "interventions_not_comparable",
                    "insufficient_precision_data"}
        if flags and blocking.intersection(flags):
            verdict = "narrative_only"
        elif len(rows) >= 2 and len(with_ci) >= 2:
            verdict = "poolable_candidate"
            reasons.append("comparable design/measure with >=2 CIs; pooling "
                           "still requires heterogeneity assessment "
                           "(tau^2/I^2, prediction interval) before any "
                           "pooled number is reported")
        else:
            verdict = "insufficient"
        report[outcome] = {
            "n_studies": len(rows), "designs": designs,
            "effect_measures": measures,
            "studies_with_effect": len(with_effect),
            "studies_with_ci": len(with_ci),
            "high_rob_studies": high_rob,
            "flags": flags, "verdict": verdict, "reasons": reasons,
            "vote_counting": "prohibited — significance vote-counts must "
                             "not be reported as synthesis",
        }
    return report


def render_md(rep):
    lines = ["# Systematic review mechanical check", ""]
    lines.append(f"Errors: {len(rep['errors'])}  Warnings: {len(rep['warnings'])}")
    lines += ["", "## Screening flow reconciliation", "",
              "| Check | Expected | Actual | OK |", "|---|---:|---:|---|"]
    for c in rep["flow_checks"]:
        lines.append(f"| {c['check']} | {c['expected']} | {c['actual']} | "
                     f"{'yes' if c['ok'] else '**NO**'} |")
    if rep["exclusion_reasons"]:
        lines += ["", "Full-text exclusion reasons:"]
        for k, v in sorted(rep["exclusion_reasons"].items()):
            lines.append(f"- {k}: {v}")
    lines += ["", "## Risk-of-bias matrix", "",
              "| Domain | low | some_concerns | high |", "|---|---:|---:|---:|"]
    for d, counts in rep["rob_matrix"].items():
        lines.append(f"| {d} | {counts['low']} | {counts['some_concerns']} "
                     f"| {counts['high']} |")
    lines.append(f"\nOverall (domain-derived): {rep['rob_overall_counts']}")
    lines += ["", "## Synthesis readiness", ""]
    for outcome, r in rep["synthesis_readiness"].items():
        lines.append(f"- **{outcome}**: {r['verdict']} "
                     f"(n={r['n_studies']}, flags={r['flags'] or 'none'})")
        for reason in r["reasons"]:
            lines.append(f"  - {reason}")
    if rep["errors"]:
        lines += ["", "## Errors"] + [f"- {e}" for e in rep["errors"]]
    if rep["warnings"]:
        lines += ["", "## Warnings"] + [f"- {w}" for w in rep["warnings"]]
    return "\n".join(lines) + "\n"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("input")
    ap.add_argument("--out", default=None)
    args = ap.parse_args()
    try:
        with open(args.input, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, json.JSONDecodeError) as exc:
        print(f"input unreadable: {exc}", file=sys.stderr)
        return 2
    if not isinstance(data, dict) or "flow" not in data:
        print("input schema broken: top-level object with 'flow' required",
              file=sys.stderr)
        return 2

    flow = data.get("flow", {})
    extraction = data.get("extraction", [])
    rob = data.get("risk_of_bias", [])
    comparability = data.get("outcome_comparability", {})

    flow_checks, reasons, e1, w1 = check_flow(flow, extraction, rob)
    e2, w2 = check_extraction(extraction)
    matrix, overall_counts, per_study, e3, w3 = check_rob(rob)
    rob_by_id = {p["study_id"]: p["overall_derived"] for p in per_study}
    readiness = synthesis_readiness(extraction, rob_by_id, comparability)

    errors = e1 + e2 + e3
    warnings = w1 + w2 + w3
    rep = {
        "flow_checks": flow_checks,
        "exclusion_reasons": reasons,
        "rob_matrix": matrix,
        "rob_overall_counts": overall_counts,
        "rob_per_study": per_study,
        "synthesis_readiness": readiness,
        "errors": errors,
        "warnings": warnings,
        "verdict": "FAIL" if errors else "PASS",
    }
    md = render_md(rep)
    if args.out:
        os.makedirs(args.out, exist_ok=True)
        with open(os.path.join(args.out, "report.json"), "w",
                  encoding="utf-8") as fh:
            json.dump(rep, fh, ensure_ascii=False, indent=2)
        with open(os.path.join(args.out, "report.md"), "w",
                  encoding="utf-8") as fh:
            fh.write(md)
    print(md)
    print(f"errors={len(errors)} warnings={len(warnings)} "
          f"verdict={rep['verdict']}")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
