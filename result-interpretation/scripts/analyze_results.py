#!/usr/bin/env python3
"""analyze_results.py — per-condition summaries + anomaly register for experiment results.

Stdlib only, Python 3.8+. Reads a results CSV and a design-expectations JSON,
computes per-condition summaries, flags outliers / control deviations / trend
breaks / batch effects / saturation, and emits an anomaly register JSON.

CSV columns (header required):
  condition, replicate, value            (required)
  batch, channel, timestamp, unit        (optional; batch enables batch checks)

Expectations JSON (all keys optional except where noted):
  {
    "metric": "fluorescence intensity",
    "unit": "RFU",
    "saturation_value": 65535,                  // values >= this are flagged
    "conditions": {
      "control": {"role": "control", "expected": 100.0, "tolerance_pct": 10.0},
      "dose_1":  {"expected": 120.0, "tolerance_pct": 15.0}
    },
    "trend": {"order": ["control", "dose_1", "dose_2"], "direction": "increasing"},
    "thresholds": {"iqr_k": 1.5, "z": 3.0, "batch_tolerance_pct": 15.0,
                   "min_replicates_for_outliers": 4}
  }

Usage:
  python3 analyze_results.py results.csv expectations.json [--out register.json] [--md register.md]

Exit codes: 0 = ran (anomalies may exist; see register), 2 = unreadable input.
The script never drops a row silently: missing/non-numeric values are listed
under data_quality, and every flag names the rule and threshold that fired.
"""
import argparse
import csv
import json
import math
import sys
from collections import defaultdict


def percentile(sorted_vals, q):
    """Linear-interpolation percentile, q in [0,1]."""
    if not sorted_vals:
        return None
    if len(sorted_vals) == 1:
        return sorted_vals[0]
    pos = q * (len(sorted_vals) - 1)
    lo = int(math.floor(pos))
    hi = int(math.ceil(pos))
    if lo == hi:
        return sorted_vals[lo]
    return sorted_vals[lo] + (sorted_vals[hi] - sorted_vals[lo]) * (pos - lo)


def summarize(vals):
    s = sorted(vals)
    n = len(s)
    mean = sum(s) / n
    median = percentile(s, 0.5)
    q1, q3 = percentile(s, 0.25), percentile(s, 0.75)
    sd = math.sqrt(sum((v - mean) ** 2 for v in s) / (n - 1)) if n > 1 else 0.0
    return {
        "n": n, "mean": round(mean, 4), "median": round(median, 4),
        "sd": round(sd, 4), "min": s[0], "max": s[-1],
        "q1": round(q1, 4), "q3": round(q3, 4), "iqr": round(q3 - q1, 4),
        "cv_pct": round(100.0 * sd / mean, 2) if mean != 0 else None,
    }


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("results_csv")
    ap.add_argument("expectations_json")
    ap.add_argument("--out", help="write register JSON here (default: stdout)")
    ap.add_argument("--md", help="also write a Markdown anomaly-register table here")
    args = ap.parse_args()

    try:
        with open(args.expectations_json, encoding="utf-8") as f:
            exp = json.load(f)
    except (OSError, json.JSONDecodeError) as e:
        print(f"ERROR: cannot read expectations: {e}", file=sys.stderr)
        return 2

    th = exp.get("thresholds", {})
    iqr_k = float(th.get("iqr_k", 1.5))
    z_thr = float(th.get("z", 3.0))
    batch_tol = float(th.get("batch_tolerance_pct", 15.0))
    min_n_out = int(th.get("min_replicates_for_outliers", 4))
    saturation = exp.get("saturation_value")

    rows_by_cond = defaultdict(list)   # cond -> [(replicate, value, batch, row_no)]
    missing, nonnumeric, units_seen = [], [], set()
    rows_total = 0
    try:
        with open(args.results_csv, newline="", encoding="utf-8-sig") as f:
            reader = csv.DictReader(f)
            fields = {c.strip().lower() for c in (reader.fieldnames or [])}
            for req in ("condition", "replicate", "value"):
                if req not in fields:
                    print(f"ERROR: CSV missing required column '{req}'", file=sys.stderr)
                    return 2
            for i, row in enumerate(reader, start=2):  # row 1 = header
                rows_total += 1
                cond = (row.get("condition") or "").strip()
                rep = (row.get("replicate") or "").strip()
                raw = (row.get("value") or "").strip()
                batch = (row.get("batch") or "").strip() or None
                if row.get("unit"):
                    units_seen.add(row["unit"].strip())
                if not cond or raw == "":
                    missing.append({"row": i, "condition": cond or None, "replicate": rep or None})
                    continue
                try:
                    val = float(raw)
                except ValueError:
                    nonnumeric.append({"row": i, "condition": cond, "replicate": rep, "value_raw": raw})
                    continue
                rows_by_cond[cond].append((rep, val, batch, i))
    except OSError as e:
        print(f"ERROR: cannot read results CSV: {e}", file=sys.stderr)
        return 2

    anomalies = []
    aid = 0

    def add(type_, severity, condition, evidence, rule, replicate=None, value=None, extra=None):
        nonlocal aid
        aid += 1
        a = {"id": f"A{aid}", "type": type_, "severity": severity,
             "condition": condition, "replicate": replicate, "value": value,
             "rule": rule, "evidence": evidence}
        if extra:
            a.update(extra)
        anomalies.append(a)
        return a

    summaries = {}
    cond_exp = exp.get("conditions", {})
    for cond in sorted(rows_by_cond):
        vals = [v for _, v, _, _ in rows_by_cond[cond]]
        s = summarize(vals)
        summaries[cond] = s

        # --- outliers within condition (IQR fence + z) ---
        if s["n"] >= min_n_out:
            lo_f = s["q1"] - iqr_k * s["iqr"]
            hi_f = s["q3"] + iqr_k * s["iqr"]
            for rep, v, batch, row_no in rows_by_cond[cond]:
                rules = []
                if v < lo_f or v > hi_f:
                    rules.append(f"outside IQR fence [{round(lo_f,3)}, {round(hi_f,3)}] (k={iqr_k})")
                z = (v - s["mean"]) / s["sd"] if s["sd"] > 0 else 0.0
                if abs(z) > z_thr:
                    rules.append(f"|z|={abs(round(z,2))} > {z_thr}")
                if rules:
                    add("outlier_point", "major", cond,
                        f"value {v} vs condition median {s['median']}, IQR {s['iqr']}, n={s['n']}",
                        "; ".join(rules), replicate=rep, value=v,
                        extra={"z": round(z, 3), "csv_row": row_no, "batch": batch})
        elif s["n"] >= 2:
            add("insufficient_replicates", "info", cond,
                f"n={s['n']} < {min_n_out}; outlier statistics not applicable, range only",
                f"min_replicates_for_outliers={min_n_out}")

        # --- saturation / instrument ceiling ---
        if saturation is not None:
            for rep, v, batch, row_no in rows_by_cond[cond]:
                if v >= float(saturation):
                    add("instrument_saturation", "major", cond,
                        f"value {v} >= saturation_value {saturation}; true value unknown (>= reading)",
                        "saturation_value from expectations", replicate=rep, value=v,
                        extra={"csv_row": row_no, "batch": batch})

        # --- batch effect: batch mean vs condition median ---
        by_batch = defaultdict(list)
        for rep, v, batch, row_no in rows_by_cond[cond]:
            if batch:
                by_batch[batch].append(v)
        if len(by_batch) >= 2:
            for batch, bvals in sorted(by_batch.items()):
                if len(bvals) < 2 or s["median"] == 0:
                    continue
                bmean = sum(bvals) / len(bvals)
                dev = 100.0 * (bmean - s["median"]) / s["median"]
                if abs(dev) > batch_tol:
                    add("batch_effect", "major", cond,
                        f"batch {batch} mean {round(bmean,3)} deviates {round(dev,2)}% from condition median {s['median']} (batch n={len(bvals)})",
                        f"|batch deviation| > {batch_tol}%",
                        extra={"batch": batch, "batch_mean": round(bmean, 4),
                               "deviation_pct": round(dev, 2)})

    # --- expectation / control checks ---
    control_checks = []
    for cond in sorted(cond_exp):
        spec = cond_exp[cond] or {}
        if "expected" not in spec:
            continue
        expected = float(spec["expected"])
        tol = float(spec.get("tolerance_pct", 10.0))
        role = spec.get("role", "treatment")
        if cond not in summaries:
            control_checks.append({"condition": cond, "role": role, "expected": expected,
                                   "observed_mean": None, "status": "condition_absent_in_data"})
            add("missing_condition", "major", cond,
                "condition declared in expectations but absent from results CSV",
                "expectations coverage check")
            continue
        obs = summaries[cond]["mean"]
        dev = 100.0 * (obs - expected) / expected if expected != 0 else None
        ok = dev is not None and abs(dev) <= tol
        control_checks.append({"condition": cond, "role": role, "expected": expected,
                               "tolerance_pct": tol, "observed_mean": obs,
                               "deviation_pct": round(dev, 2) if dev is not None else None,
                               "status": "pass" if ok else "fail"})
        if not ok:
            add("control_failure" if role == "control" else "expectation_deviation",
                "critical" if role == "control" else "major", cond,
                f"observed mean {obs} vs expected {expected}: deviation {round(dev,2)}% exceeds tolerance ±{tol}%",
                f"|deviation| > tolerance_pct={tol}%",
                extra={"expected": expected, "observed_mean": obs,
                       "deviation_pct": round(dev, 2)})

    # --- trend monotonicity on condition medians ---
    trend = exp.get("trend") or {}
    order = trend.get("order") or []
    direction = trend.get("direction", "increasing")
    trend_report = {"order": order, "direction": direction, "medians": {}, "breaks": []}
    seq = [(c, summaries[c]["median"]) for c in order if c in summaries]
    trend_report["medians"] = {c: m for c, m in seq}
    for (c1, m1), (c2, m2) in zip(seq, seq[1:]):
        delta = m2 - m1
        violated = (direction == "increasing" and delta < 0) or \
                   (direction == "decreasing" and delta > 0)
        if violated:
            rel = round(100.0 * delta / m1, 2) if m1 != 0 else None
            trend_report["breaks"].append(
                {"from": c1, "to": c2, "median_from": m1, "median_to": m2,
                 "delta": round(delta, 4), "delta_pct": rel})
            add("trend_break", "major", c2,
                f"median falls/rises against declared {direction} trend: {c1} median {m1} -> {c2} median {m2} (delta {round(delta,3)}, {rel}%)",
                f"monotone {direction} on condition medians",
                extra={"from_condition": c1, "delta_pct": rel})

    register = {
        "metric": exp.get("metric"), "unit": exp.get("unit"),
        "config": {"iqr_k": iqr_k, "z_threshold": z_thr,
                   "batch_tolerance_pct": batch_tol,
                   "min_replicates_for_outliers": min_n_out,
                   "saturation_value": saturation},
        "data_quality": {
            "rows_total": rows_total,
            "rows_used": sum(len(v) for v in rows_by_cond.values()),
            "missing_values": missing, "non_numeric_values": nonnumeric,
            "units_seen_in_csv": sorted(units_seen),
            "unit_matches_expectations": (not units_seen) or (units_seen == {exp.get("unit")}),
        },
        "condition_summaries": summaries,
        "control_checks": control_checks,
        "trend": trend_report,
        "anomalies": anomalies,
        "exclusions": [],  # filled by the interpreting agent; script excludes nothing
        "notes": [
            "Script flags candidates; it does not decide causes or exclude points.",
            "Every exclusion decision must be recorded in 'exclusions' with a reason.",
        ],
    }

    text = json.dumps(register, ensure_ascii=False, indent=2)
    if args.out:
        with open(args.out, "w", encoding="utf-8") as f:
            f.write(text + "\n")
    else:
        print(text)

    if args.md:
        lines = ["| ID | Type | Severity | Condition | Replicate | Value | Rule | Evidence |",
                 "|---|---|---|---|---|---|---|---|"]
        for a in anomalies:
            lines.append("| {id} | {type} | {severity} | {condition} | {replicate} | {value} | {rule} | {evidence} |".format(
                id=a["id"], type=a["type"], severity=a["severity"], condition=a["condition"],
                replicate=a["replicate"] or "—", value=a["value"] if a["value"] is not None else "—",
                rule=a["rule"], evidence=a["evidence"]))
        if not anomalies:
            lines.append("| — | none | — | — | — | — | — | no anomalies at configured thresholds |")
        with open(args.md, "w", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")

    n_crit = sum(1 for a in anomalies if a["severity"] == "critical")
    print(f"anomalies={len(anomalies)} critical={n_crit} "
          f"conditions={len(summaries)} rows_used={register['data_quality']['rows_used']}/{rows_total}",
          file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
