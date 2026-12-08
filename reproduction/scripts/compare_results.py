#!/usr/bin/env python3
"""Compare reproduction targets against obtained values and issue verdicts.

Stdlib only. Reads a targets JSON (reported values + pre-declared tolerances)
and an obtained-values JSON (one or more candidate variants per target),
then emits:

  verdicts.json           per-target, per-variant verdicts with numeric facts
  discrepancy_register.md skeleton register for every mismatch / unexplained
                          near, with candidate-cause slots to complete

Verdicts:
  match            |obtained - reported| within the pre-declared tolerance
  near             outside tolerance but within max(2*tolerance, rounding
                   unit implied by the reported precision), same sign
  mismatch         outside the near band
  not_attempted    attemptable target with no obtained value
  not_attemptable  target whose required materials are missing (named)

A target is flagged variant_dependent when at least one variant matches and
at least one does not — evidence that an underspecified choice drives the
result. This script computes numeric facts only; discrepancy attribution
(candidate causes + discriminating checks) is completed by the agent in the
register, grounded in checks actually run.

Usage:
  compare_results.py targets.json obtained.json [--out-dir DIR]
Exit codes: 0 = all targets match/near; 1 = at least one mismatch or
not_attempted; 2 = input error.
"""

import argparse
import json
import math
import os
import sys


def rounding_unit(reported_text, reported):
    """Rounding unit implied by the printed precision of a reported value."""
    if reported_text:
        text = reported_text.strip().rstrip("%")
        if "." in text:
            decimals = len(text.split(".")[1])
            unit = 10 ** (-decimals)
            if reported_text.strip().endswith("%"):
                unit /= 100.0
            return unit
        return 1.0
    # Fall back: infer decimals from the float's shortest repr.
    text = repr(reported)
    if "." in text and "e" not in text:
        return 10 ** (-len(text.split(".")[1]))
    return 1.0


def tolerance_abs(tol, reported):
    ttype = tol.get("type", "abs")
    value = float(tol.get("value", 0.0))
    if ttype == "exact":
        return 0.0
    if ttype == "rel":
        return abs(reported) * value
    return value  # abs


def judge(reported, obtained, tol_abs, unit):
    diff = obtained - reported
    adiff = abs(diff)
    if adiff <= tol_abs:
        return "match", diff
    near_band = max(2.0 * tol_abs, unit)
    same_sign = (reported == 0) or (obtained == 0) or (
        (reported > 0) == (obtained > 0)
    )
    if adiff <= near_band and same_sign:
        return "near", diff
    return "mismatch", diff


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("targets")
    ap.add_argument("obtained")
    ap.add_argument("--out-dir", default=".")
    args = ap.parse_args()

    try:
        with open(args.targets, encoding="utf-8") as f:
            targets_doc = json.load(f)
        with open(args.obtained, encoding="utf-8") as f:
            obtained_doc = json.load(f)
    except (OSError, json.JSONDecodeError) as e:
        print(f"input error: {e}", file=sys.stderr)
        return 2

    targets = targets_doc.get("targets", [])
    obtained_by_id = {}
    for entry in obtained_doc.get("results", []):
        obtained_by_id.setdefault(entry["id"], []).append(entry)

    verdicts = []
    register_entries = []
    any_bad = False

    for t in targets:
        tid = t["id"]
        reported = float(t["reported"])
        tol = t.get("tolerance", {"type": "abs", "value": 0.0})
        tol_abs = tolerance_abs(tol, reported)
        unit = rounding_unit(t.get("reported_text"), reported)
        record = {
            "id": tid,
            "name": t.get("name", tid),
            "reported": reported,
            "reported_text": t.get("reported_text"),
            "source_locator": t.get("source_locator"),
            "conditions": t.get("conditions"),
            "tolerance": tol,
            "tolerance_abs": tol_abs,
            "rounding_unit": unit,
            "variants": [],
        }

        if not t.get("attemptable", True):
            record["verdict"] = "not_attemptable"
            record["missing"] = t.get("missing", [])
            verdicts.append(record)
            register_entries.append((record, "not_attemptable"))
            continue

        entries = obtained_by_id.get(tid, [])
        if not entries:
            record["verdict"] = "not_attempted"
            record["reason"] = t.get("not_attempted_reason", "no obtained value")
            verdicts.append(record)
            register_entries.append((record, "not_attempted"))
            any_bad = True
            continue

        variant_verdicts = []
        for e in entries:
            value = float(e["value"])
            verdict, diff = judge(reported, value, tol_abs, unit)
            variant_verdicts.append(verdict)
            record["variants"].append(
                {
                    "variant": e.get("variant", "primary"),
                    "value": value,
                    "diff": diff,
                    "rel_diff": (diff / reported) if reported != 0 else None,
                    "verdict": verdict,
                    "run_ref": e.get("run_ref"),
                    "params_ref": e.get("params_ref"),
                }
            )

        if all(v == "match" for v in variant_verdicts):
            record["verdict"] = "match"
        elif any(v == "match" for v in variant_verdicts):
            record["verdict"] = "variant_dependent"
            record["note"] = (
                "at least one variant matches and at least one does not: "
                "an underspecified choice drives this target"
            )
        elif all(v == "near" for v in variant_verdicts):
            record["verdict"] = "near"
        else:
            record["verdict"] = "mismatch"

        if record["verdict"] in ("mismatch", "variant_dependent", "near"):
            register_entries.append((record, record["verdict"]))
        if record["verdict"] == "mismatch":
            any_bad = True
        verdicts.append(record)

    summary = {}
    for v in verdicts:
        summary[v["verdict"]] = summary.get(v["verdict"], 0) + 1

    os.makedirs(args.out_dir, exist_ok=True)
    out = {
        "targets_file": os.path.basename(args.targets),
        "obtained_file": os.path.basename(args.obtained),
        "summary": summary,
        "verdicts": verdicts,
    }
    with open(os.path.join(args.out_dir, "verdicts.json"), "w", encoding="utf-8") as f:
        json.dump(out, f, indent=2, ensure_ascii=False)
        f.write("\n")

    lines = ["# Discrepancy register", ""]
    lines.append(
        "Numeric facts below are computed by compare_results.py. Candidate "
        "causes and discriminating-check results must be completed from "
        "checks actually run; unrun checks stay labelled as such."
    )
    lines.append("")
    if not register_entries:
        lines.append("No discrepancies: every attempted target matched.")
    for record, kind in register_entries:
        lines.append(f"## {record['id']} — {record['name']} [{kind}]")
        lines.append("")
        lines.append(
            f"- Reported: {record['reported']}"
            + (f" (printed: {record['reported_text']})" if record.get("reported_text") else "")
            + (f" — {record['source_locator']}" if record.get("source_locator") else "")
        )
        if record.get("conditions"):
            lines.append(f"- Conditions: {record['conditions']}")
        lines.append(
            f"- Tolerance: {record['tolerance']} (abs {record['tolerance_abs']}); "
            f"rounding unit {record['rounding_unit']}"
        )
        if kind == "not_attemptable":
            lines.append(f"- Missing materials: {', '.join(record.get('missing', [])) or 'unnamed — name them'}")
        elif kind == "not_attempted":
            lines.append(f"- Not attempted: {record.get('reason')}")
        else:
            for v in record["variants"]:
                lines.append(
                    f"- Variant {v['variant']}: obtained {v['value']}, "
                    f"diff {v['diff']:+.6g} -> {v['verdict']}"
                    + (f" (run: {v['run_ref']})" if v.get("run_ref") else "")
                )
            if record.get("note"):
                lines.append(f"- Note: {record['note']}")
        lines.append("- Candidate causes (ranked, complete from checks actually run):")
        lines.append("  1. implementation_difference — check: TODO; status: not run")
        lines.append("  2. underspecified_parameter — check: TODO; status: not run")
        lines.append("  3. data_version — check: TODO; status: not run")
        lines.append("  4. environment_difference — check: TODO; status: not run")
        lines.append("  5. reporting_error — check: TODO; status: not run")
        lines.append("  6. method_error — only after variants and checks are exhausted")
        lines.append("- Attribution: unresolved")
        lines.append("- Missing evidence: TODO")
        lines.append("")
    with open(os.path.join(args.out_dir, "discrepancy_register.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(lines))

    print(json.dumps(summary, ensure_ascii=False))
    for v in verdicts:
        print(f"{v['id']}: {v['verdict']}")
    return 1 if any_bad else 0


if __name__ == "__main__":
    sys.exit(main())
