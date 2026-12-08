#!/usr/bin/env python3
"""analyze_results.py v2 — result inventory, anomaly register, contract-injected
result.json, cause worksheet and verification for experiment-result interpretation.

Stdlib only, Python 3.8+. Two interfaces:

Legacy (v1-compatible):
  python3 analyze_results.py results.csv expectations.json [--out register.json] [--md register.md]

Case mode (v2):
  python3 analyze_results.py init   --case /input/case.json --out-dir /app/output
  python3 analyze_results.py run    --case /input/case.json --results results.csv \
      --expectations expectations.json --out-dir /app/output \
      [--causes cause-worksheet.json] [--exclusions exclusions.json]
  python3 analyze_results.py verify --out-dir /app/output [--case /input/case.json]

Case mode writes the full artifact set and NEVER exits with zero products:
any failure produces a field-complete partial set with the failure recorded.
Exit codes: 0 = artifacts written (anomalies may exist; see register/status),
1 = verify found failures, 2 = output directory unwritable (legacy: unreadable input).

The script flags candidates under stated thresholds and computes effect sizes,
confidence intervals and exclusion sensitivities. It does not decide causes:
cause candidates live in cause-worksheet.json, filled by the interpreting
agent under the four-layer framework, and `verify` enforces their structure.
"""
import argparse
import csv
import io
import json
import math
import os
import re
import sys
from collections import defaultdict

VERSION = "2.0"

# ---------------------------------------------------------------- statistics

T95 = {1: 12.706, 2: 4.303, 3: 3.182, 4: 2.776, 5: 2.571, 6: 2.447, 7: 2.365,
       8: 2.306, 9: 2.262, 10: 2.228, 11: 2.201, 12: 2.179, 13: 2.160, 14: 2.145,
       15: 2.131, 16: 2.120, 17: 2.110, 18: 2.101, 19: 2.093, 20: 2.086,
       21: 2.080, 22: 2.074, 23: 2.069, 24: 2.064, 25: 2.060, 26: 2.056,
       27: 2.052, 28: 2.048, 29: 2.045, 30: 2.042}


def t_crit(df):
    if df <= 0:
        return None
    return T95.get(df, 1.96)


def z_crit(alpha):
    """Two-sided normal critical value via Acklam's inverse-normal approximation."""
    p = 1.0 - alpha / 2.0
    a = [-3.969683028665376e+01, 2.209460984245205e+02, -2.759285984469534e+02,
         1.383577518672690e+02, -3.066479806614716e+01, 2.506628277459239e+00]
    b = [-5.447609879822406e+01, 1.615858368580409e+02, -1.556989798598866e+02,
         6.680131188771972e+01, -1.328068155288572e+01]
    c = [-7.784894002430293e-03, -3.223964580411365e-01, -2.400758277161838e+00,
         -2.549732539343734e+00, 4.374664141464968e+00, 2.938163982698783e+00]
    d = [7.784695709041462e-03, 3.224671290700398e-01, 2.445134137142996e+00,
         3.754408661907416e+00]
    plow, phigh = 0.02425, 1 - 0.02425
    if p < plow:
        q = math.sqrt(-2 * math.log(p))
        return (((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q + c[5]) / \
               ((((d[0] * q + d[1]) * q + d[2]) * q + d[3]) * q + 1)
    if p > phigh:
        q = math.sqrt(-2 * math.log(1 - p))
        return -(((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q + c[5]) / \
                ((((d[0] * q + d[1]) * q + d[2]) * q + d[3]) * q + 1)
    q = p - 0.5
    r = q * q
    return (((((a[0] * r + a[1]) * r + a[2]) * r + a[3]) * r + a[4]) * r + a[5]) * q / \
           (((((b[0] * r + b[1]) * r + b[2]) * r + b[3]) * r + b[4]) * r + 1)


def percentile(sorted_vals, q):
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
    mad = percentile(sorted(abs(v - median) for v in s), 0.5)
    out = {
        "n": n, "mean": round(mean, 4), "median": round(median, 4),
        "sd": round(sd, 4), "min": s[0], "max": s[-1],
        "q1": round(q1, 4), "q3": round(q3, 4), "iqr": round(q3 - q1, 4),
        "mad": round(mad, 4),
        "cv_pct": round(100.0 * sd / mean, 2) if mean != 0 else None,
        "mean_ci95": None,
    }
    if n > 1:
        half = t_crit(n - 1) * sd / math.sqrt(n)
        out["mean_ci95"] = [round(mean - half, 4), round(mean + half, 4)]
    return out


def welch_diff(a_vals, b_vals):
    """Difference b-a: Welch CI, Hedges g. Returns dict or None."""
    na, nb = len(a_vals), len(b_vals)
    if na < 2 or nb < 2:
        return None
    ma, mb = sum(a_vals) / na, sum(b_vals) / nb
    va = sum((v - ma) ** 2 for v in a_vals) / (na - 1)
    vb = sum((v - mb) ** 2 for v in b_vals) / (nb - 1)
    se = math.sqrt(va / na + vb / nb)
    diff = mb - ma
    if se == 0:
        return {"diff": round(diff, 4), "se": 0.0, "ci95": [round(diff, 4)] * 2,
                "hedges_g": None, "df": None}
    df = (va / na + vb / nb) ** 2 / ((va / na) ** 2 / (na - 1) + (vb / nb) ** 2 / (nb - 1))
    tc = t_crit(int(df)) or 1.96
    sp = math.sqrt(((na - 1) * va + (nb - 1) * vb) / (na + nb - 2))
    g = None
    if sp > 0:
        d = diff / sp
        g = round(d * (1 - 3.0 / (4 * (na + nb) - 9)), 4)
    return {"diff": round(diff, 4), "se": round(se, 4),
            "ci95": [round(diff - tc * se, 4), round(diff + tc * se, 4)],
            "hedges_g": g, "df": round(df, 1)}


def spearman(xs, ys):
    n = len(xs)
    if n < 5:
        return None

    def ranks(v):
        order = sorted(range(n), key=lambda i: v[i])
        r = [0.0] * n
        i = 0
        while i < n:
            j = i
            while j + 1 < n and v[order[j + 1]] == v[order[i]]:
                j += 1
            avg = (i + j) / 2.0 + 1
            for k in range(i, j + 1):
                r[order[k]] = avg
            i = j + 1
        return r

    rx, ry = ranks(xs), ranks(ys)
    mx, my = sum(rx) / n, sum(ry) / n
    num = sum((rx[i] - mx) * (ry[i] - my) for i in range(n))
    den = math.sqrt(sum((v - mx) ** 2 for v in rx) * sum((v - my) ** 2 for v in ry))
    return round(num / den, 3) if den > 0 else None


# ------------------------------------------------------------------- parsing

COL_ALIASES = {
    "condition": ("condition", "group", "treatment", "arm", "sample_group", "dose"),
    "replicate": ("replicate", "rep", "sample", "sample_id", "well", "run", "seed"),
    "value": ("value", "reading", "result", "measurement", "response", "y"),
    "batch": ("batch", "lot", "plate", "block", "day"),
    "channel": ("channel", "well_position", "position", "lane"),
    "timestamp": ("timestamp", "time", "order", "run_order", "sequence", "t"),
    "unit": ("unit", "units"),
    "source_ref": ("source_ref", "source", "ref", "location", "anchor"),
}

MISSING_TOKENS = {"", "na", "n/a", "nan", "null", "none", "-", "n.d.", "nd", "missing"}


def parse_value(raw):
    """Returns (value|None, note|None). Handles units suffix, thousands
    separators, censored '<x' / '>x' markers, missing tokens."""
    s = raw.strip()
    if s.lower() in MISSING_TOKENS:
        return None, "missing_token"
    censored = None
    if s.startswith("<") or s.startswith("≤"):
        censored, s = "below_limit", s[1:].strip()
    elif s.startswith(">") or s.startswith("≥"):
        censored, s = "above_limit", s[1:].strip()
    s_nocomma = s.replace(",", "")
    m = re.match(r"^([-+]?\d+(?:\.\d*)?(?:[eE][-+]?\d+)?)\s*([A-Za-zµμ%/][A-Za-z0-9µμ%/^.-]*)?$", s_nocomma)
    if not m:
        return None, "non_numeric"
    val = float(m.group(1))
    notes = []
    if m.group(2):
        notes.append(f"unit_suffix:{m.group(2)}")
    if "," in s:
        notes.append("thousands_separator")
    if censored:
        notes.append(f"censored:{censored}")
    return val, (";".join(notes) if notes else None)


def read_results_csv(path):
    """Returns (rows, data_quality, error). rows: list of dicts with anchors."""
    with open(path, newline="", encoding="utf-8-sig") as f:
        text = f.read()
    sample = text[:4096]
    delim = ","
    try:
        delim = csv.Sniffer().sniff(sample, delimiters=",;\t").delimiter
    except csv.Error:
        pass
    reader = csv.DictReader(io.StringIO(text), delimiter=delim)
    raw_fields = [c.strip() for c in (reader.fieldnames or [])]
    lower_map = {c.strip().lower(): c for c in raw_fields}
    colmap = {}
    for canon, aliases in COL_ALIASES.items():
        for a in aliases:
            if a in lower_map:
                colmap[canon] = lower_map[a]
                break
    for req in ("condition", "replicate", "value"):
        if req not in colmap:
            return None, None, f"CSV missing required column '{req}' (aliases {COL_ALIASES[req]}); found {raw_fields}"

    def get(row, canon):
        c = colmap.get(canon)
        return (row.get(c) or "").strip() if c else ""

    rows, missing, nonnumeric, parse_notes = [], [], [], []
    units_seen = set()
    seen_exact = {}
    duplicates = []
    rows_total = 0
    for i, row in enumerate(reader, start=2):
        rows_total += 1
        cond, rep, raw = get(row, "condition"), get(row, "replicate"), get(row, "value")
        batch = get(row, "batch") or None
        channel = get(row, "channel") or None
        ts_raw = get(row, "timestamp")
        unit = get(row, "unit")
        if unit:
            units_seen.add(unit)
        anchor = get(row, "source_ref") or f"{os.path.basename(path)}:row{i}"
        if not cond or raw == "":
            missing.append({"row": i, "condition": cond or None, "replicate": rep or None,
                            "batch": batch, "anchor": anchor})
            continue
        val, note = parse_value(raw)
        if val is None:
            if note == "missing_token":
                missing.append({"row": i, "condition": cond, "replicate": rep,
                                "batch": batch, "anchor": anchor, "raw": raw})
            else:
                nonnumeric.append({"row": i, "condition": cond, "replicate": rep,
                                   "value_raw": raw, "anchor": anchor})
            continue
        if note:
            parse_notes.append({"row": i, "condition": cond, "replicate": rep, "note": note})
        try:
            ts = float(ts_raw) if ts_raw else None
        except ValueError:
            ts = None
        key = (cond, rep, val, batch)
        if key in seen_exact:
            duplicates.append({"row": i, "duplicate_of_row": seen_exact[key],
                               "condition": cond, "replicate": rep, "value": val})
        else:
            seen_exact[key] = i
        rows.append({"condition": cond, "replicate": rep, "value": val, "batch": batch,
                     "channel": channel, "timestamp": ts, "unit": unit or None,
                     "csv_row": i, "anchor": anchor, "parse_note": note})
    dq = {"rows_total": rows_total, "rows_used": len(rows),
          "missing_values": missing, "non_numeric_values": nonnumeric,
          "parse_notes": parse_notes, "duplicate_rows": duplicates,
          "units_seen_in_csv": sorted(units_seen), "delimiter": delim,
          "columns_mapped": colmap}
    return rows, dq, None


# ------------------------------------------------------------------ analysis

UNIT_FACTORS = (10.0, 100.0, 1000.0, 0.1, 0.01, 0.001)


def outlier_severity(mz, fence_excess_iqr):
    """Written severity bands for outlier_point."""
    if (mz is not None and mz > 7) or (fence_excess_iqr is not None and fence_excess_iqr > 3):
        return "critical"
    if (mz is not None and mz > 5) or (fence_excess_iqr is not None and fence_excess_iqr > 1):
        return "major"
    return "minor"


CAUSE_LAYERS = {
    "data": "数据层 (transcription / unit / range / duplication): discriminated by recomputing from source rows, unit-factor check, raw-export comparison",
    "experiment": "实验层 (batch / instrument / operator / timing): discriminated by batch×condition cross-tab, device-log timestamps, control behavior",
    "statistics": "统计层 (outlier masking / small-n / multiple comparisons / distribution): discriminated by robust-vs-classical statistics and leave-one-out sensitivity",
    "mechanism": "机制层 (genuine effect / non-monotone response): discriminated by pattern consistency across doses/conditions and a rerun under one changed parameter",
}

TYPE_LAYER_HINTS = {
    "outlier_point": ["data", "experiment", "statistics"],
    "suspected_unit_factor": ["data"],
    "instrument_saturation": ["experiment", "data"],
    "control_failure": ["experiment", "data", "mechanism"],
    "expectation_deviation": ["mechanism", "experiment", "data"],
    "trend_break": ["mechanism", "experiment", "statistics"],
    "batch_effect": ["experiment"],
    "systematic_batch_shift": ["experiment"],
    "temporal_drift": ["experiment", "data"],
    "missing_condition": ["experiment", "data"],
    "patterned_missingness": ["experiment", "data"],
    "insufficient_replicates": ["statistics"],
    "internal_inconsistency": ["data", "statistics"],
    "duplicate_row": ["data"],
    "replicate_id_conflict": ["data"],
}


def analyze(rows, dq, exp):
    th = exp.get("thresholds", {}) or {}
    iqr_k = float(th.get("iqr_k", 1.5))
    z_thr = float(th.get("z", 3.0))
    mz_thr = float(th.get("modified_z", 3.5))
    batch_tol = float(th.get("batch_tolerance_pct", 15.0))
    min_n_out = int(th.get("min_replicates_for_outliers", 4))
    saturation = exp.get("saturation_value")
    saturation = float(saturation) if saturation is not None else None

    by_cond = defaultdict(list)
    for r in rows:
        by_cond[r["condition"]].append(r)

    anomalies = []
    aid = [0]

    def add(type_, severity, condition, evidence, rule, replicate=None, value=None,
            anchor=None, extra=None):
        aid[0] += 1
        a = {"id": f"A{aid[0]}", "type": type_, "severity": severity,
             "condition": condition, "replicate": replicate, "value": value,
             "rule": rule, "evidence": evidence, "anchor": anchor,
             "candidate_layers": TYPE_LAYER_HINTS.get(type_, ["data", "experiment", "statistics", "mechanism"])}
        if extra:
            a.update(extra)
        anomalies.append(a)
        return a

    summaries = {}
    for cond in sorted(by_cond):
        vals = [r["value"] for r in by_cond[cond]]
        s = summarize(vals)
        summaries[cond] = s
        med, mad, iqr = s["median"], s["mad"], s["iqr"]
        lo_f, hi_f = s["q1"] - iqr_k * iqr, s["q3"] + iqr_k * iqr

        # --- outliers: IQR fence + classical z + MAD modified z ---
        if s["n"] >= min_n_out:
            for r in by_cond[cond]:
                v = r["value"]
                rules = []
                fence_excess = None
                if v < lo_f or v > hi_f:
                    fence_excess = round(((lo_f - v) if v < lo_f else (v - hi_f)) / iqr, 3) if iqr > 0 else None
                    rules.append(f"outside IQR fence [{round(lo_f,3)}, {round(hi_f,3)}] (k={iqr_k})")
                z = (v - s["mean"]) / s["sd"] if s["sd"] > 0 else 0.0
                if abs(z) > z_thr:
                    rules.append(f"|z|={abs(round(z,2))} > {z_thr}")
                mz = 0.6745 * (v - med) / mad if mad > 0 else None
                if mz is not None and abs(mz) > mz_thr:
                    rules.append(f"|modified z|={abs(round(mz,2))} > {mz_thr} (MAD-based)")
                if rules:
                    add("outlier_point", outlier_severity(abs(mz) if mz is not None else None, fence_excess),
                        cond,
                        f"value {v} vs condition median {med}, IQR {iqr}, MAD {mad}, n={s['n']}; "
                        f"deviation {round(v-med,3)} ({round(100.0*(v-med)/med,2) if med else 'n/a'}% of median)",
                        "; ".join(rules), replicate=r["replicate"], value=v, anchor=r["anchor"],
                        extra={"z": round(z, 3), "modified_z": round(mz, 3) if mz is not None else None,
                               "fence_excess_iqr": fence_excess, "csv_row": r["csv_row"],
                               "batch": r["batch"], "channel": r["channel"]})
                # --- suspected unit factor (only if not already a plain outlier story) ---
                if med not in (0, None) and v != 0:
                    ratio = v / med
                    for f in UNIT_FACTORS:
                        if abs(ratio - f) / f <= 0.02:
                            add("suspected_unit_factor", "major", cond,
                                f"value {v} is {round(ratio,3)}x the condition median {med}, within 2% of factor {f}; "
                                f"implied corrected value {round(v/f,4)}",
                                "ratio to condition median within 2% of 10/100/1000 (or reciprocal)",
                                replicate=r["replicate"], value=v, anchor=r["anchor"],
                                extra={"ratio": round(ratio, 4), "factor": f,
                                       "implied_corrected": round(v / f, 4),
                                       "csv_row": r["csv_row"], "batch": r["batch"]})
                            break
        elif s["n"] >= 2:
            add("insufficient_replicates", "info", cond,
                f"n={s['n']} < {min_n_out}; outlier statistics not applicable, range only",
                f"min_replicates_for_outliers={min_n_out}")

        # --- saturation ---
        if saturation is not None:
            for r in by_cond[cond]:
                if r["value"] >= saturation:
                    add("instrument_saturation", "major", cond,
                        f"value {r['value']} >= saturation_value {saturation}; true value unknown (>= reading), censored",
                        "saturation_value from expectations", replicate=r["replicate"],
                        value=r["value"], anchor=r["anchor"],
                        extra={"csv_row": r["csv_row"], "batch": r["batch"]})

        # --- temporal drift ---
        ts_rows = [r for r in by_cond[cond] if r["timestamp"] is not None]
        if len(ts_rows) >= 5:
            rho = spearman([r["timestamp"] for r in ts_rows], [r["value"] for r in ts_rows])
            if rho is not None and abs(rho) >= 0.7:
                add("temporal_drift", "major" if abs(rho) >= 0.85 else "minor", cond,
                    f"Spearman rho={rho} between run order/time and value over n={len(ts_rows)}; "
                    f"first-half median {percentile(sorted(r['value'] for r in ts_rows[:len(ts_rows)//2]),0.5)}, "
                    f"second-half median {percentile(sorted(r['value'] for r in ts_rows[len(ts_rows)//2:]),0.5)}",
                    "|Spearman rho| >= 0.7 (n>=5)", extra={"spearman_rho": rho, "n": len(ts_rows)})

    # --- batch effects (condition-specific + systematic across conditions) ---
    batch_devs = defaultdict(list)  # batch -> [(cond, dev_pct)]
    for cond in sorted(by_cond):
        s = summaries[cond]
        by_batch = defaultdict(list)
        for r in by_cond[cond]:
            if r["batch"]:
                by_batch[r["batch"]].append(r["value"])
        if len(by_batch) >= 2 and s["median"] != 0:
            for batch, bvals in sorted(by_batch.items()):
                if len(bvals) < 2:
                    continue
                # Batch median (robust): a single-point artifact (unit error,
                # saturation) must not manufacture a batch effect; the batch
                # mean is still reported for transparency.
                bmed = percentile(sorted(bvals), 0.5)
                bmean = sum(bvals) / len(bvals)
                dev = 100.0 * (bmed - s["median"]) / s["median"]
                batch_devs[batch].append((cond, dev))
                if abs(dev) > batch_tol:
                    add("batch_effect", "major", cond,
                        f"batch {batch} median {round(bmed,3)} deviates {round(dev,2)}% from condition median {s['median']} "
                        f"(batch mean {round(bmean,3)}, batch n={len(bvals)})",
                        f"|batch median deviation| > {batch_tol}%",
                        extra={"batch": batch, "batch_median": round(bmed, 4),
                               "batch_mean": round(bmean, 4),
                               "deviation_pct": round(dev, 2)})
    for batch, devs in sorted(batch_devs.items()):
        strong = [(c, d) for c, d in devs if abs(d) > batch_tol]
        if len(strong) >= 2 and len({1 if d > 0 else -1 for _, d in strong}) == 1:
            add("systematic_batch_shift", "major", None,
                f"batch {batch} deviates in the same direction beyond {batch_tol}% in {len(strong)} conditions: "
                + ", ".join(f"{c} {round(d,2)}%" for c, d in strong)
                + "; a batch-level cause (preparation, calibration, day) is favored over condition-specific causes",
                f"same-sign |batch deviation| > {batch_tol}% in >=2 conditions",
                extra={"batch": batch, "conditions": [c for c, _ in strong]})

    # --- duplicates & replicate-id conflicts ---
    for d in dq.get("duplicate_rows", []):
        add("duplicate_row", "minor", d["condition"],
            f"row {d['row']} exactly duplicates row {d['duplicate_of_row']} (condition/replicate/value/batch)",
            "exact duplicate row", replicate=d["replicate"], value=d["value"])
    rep_seen = {}
    for r in rows:
        k = (r["condition"], r["replicate"])
        if k in rep_seen and rep_seen[k]["value"] != r["value"]:
            add("replicate_id_conflict", "minor", r["condition"],
                f"replicate id '{r['replicate']}' appears with two values {rep_seen[k]['value']} (row {rep_seen[k]['csv_row']}) and {r['value']} (row {r['csv_row']})",
                "same condition+replicate id, different values",
                replicate=r["replicate"], value=r["value"], anchor=r["anchor"])
        rep_seen.setdefault(k, r)

    # --- patterned missingness ---
    miss = dq.get("missing_values", [])
    if len(miss) >= 3:
        by_c = defaultdict(int)
        by_b = defaultdict(int)
        for m in miss:
            if m.get("condition"):
                by_c[m["condition"]] += 1
            if m.get("batch"):
                by_b[m["batch"]] += 1
        for label, counter in (("condition", by_c), ("batch", by_b)):
            if counter:
                top, cnt = max(counter.items(), key=lambda kv: kv[1])
                if cnt / len(miss) >= 0.6:
                    add("patterned_missingness", "major", top if label == "condition" else None,
                        f"{cnt} of {len(miss)} missing values concentrate in {label} '{top}'; patterned missingness is evidence, not a nuisance",
                        ">=60% of missing values in one condition/batch (n_missing>=3)",
                        extra={"dimension": label, "group": top, "missing_in_group": cnt,
                               "missing_total": len(miss)})

    # --- expectation / control checks (mean AND median, CI-aware) ---
    cond_exp = exp.get("conditions", {}) or {}
    control_checks = []
    for cond in sorted(cond_exp):
        spec = cond_exp[cond] or {}
        if "expected" not in spec or spec.get("expected") is None:
            continue
        expected = float(spec["expected"])
        tol = float(spec.get("tolerance_pct", 10.0))
        role = spec.get("role", "treatment")
        src = spec.get("_source")
        if cond not in summaries:
            control_checks.append({"condition": cond, "role": role, "expected": expected,
                                   "tolerance_pct": tol, "observed_mean": None,
                                   "status": "condition_absent_in_data", "source": src})
            add("missing_condition", "major", cond,
                "condition declared in expectations but absent from results CSV",
                "expectations coverage check")
            continue
        s = summaries[cond]
        dev_mean = 100.0 * (s["mean"] - expected) / expected if expected != 0 else None
        dev_med = 100.0 * (s["median"] - expected) / expected if expected != 0 else None
        ci = s["mean_ci95"]
        in_ci = (ci is not None and ci[0] <= expected <= ci[1])
        ok_mean = dev_mean is not None and abs(dev_mean) <= tol
        ok_med = dev_med is not None and abs(dev_med) <= tol
        ok = ok_mean and ok_med
        control_checks.append({
            "condition": cond, "role": role, "expected": expected, "tolerance_pct": tol,
            "observed_mean": s["mean"], "observed_median": s["median"],
            "deviation_pct_mean": round(dev_mean, 2) if dev_mean is not None else None,
            "deviation_pct_median": round(dev_med, 2) if dev_med is not None else None,
            "abs_deviation_mean": round(s["mean"] - expected, 4),
            "mean_ci95": ci, "expected_inside_ci95": in_ci,
            "status": "pass" if ok else "fail", "source": src})
        if not ok:
            add("control_failure" if role == "control" else "expectation_deviation",
                "critical" if role == "control" else "major", cond,
                f"observed mean {s['mean']} (dev {round(dev_mean,2)}%) and median {s['median']} (dev {round(dev_med,2)}%) "
                f"vs expected {expected}: tolerance ±{tol}% "
                f"{'exceeded by both' if not ok_mean and not ok_med else 'exceeded by ' + ('mean only (outlier-sensitive; check median)' if not ok_mean else 'median only')}; "
                f"expected {'inside' if in_ci else 'outside'} the 95% CI of the mean {ci}",
                f"|deviation| > tolerance_pct={tol}% (mean and median both checked)",
                extra={"expected": expected, "observed_mean": s["mean"],
                       "observed_median": s["median"],
                       "deviation_pct": round(dev_mean, 2) if dev_mean is not None else None,
                       "expected_inside_ci95": in_ci})

    # --- reported-summary recompute (internal consistency) ---
    reported = exp.get("reported_summaries", {}) or {}
    for cond in sorted(reported):
        rep = reported[cond] or {}
        if cond not in summaries:
            continue
        s = summaries[cond]
        for field in ("mean", "median", "n"):
            if field in rep and rep[field] is not None:
                rv, ov = float(rep[field]), float(s[field])
                rel = abs(rv - ov) / abs(ov) if ov != 0 else (0.0 if rv == 0 else 1.0)
                if rel > 0.005:
                    add("internal_inconsistency", "major", cond,
                        f"reported {field} {rv} does not recompute from raw rows: recomputed {ov} (rel. diff {round(100*rel,2)}%)",
                        "reported summary vs recomputed mismatch > 0.5%",
                        extra={"field": field, "reported": rv, "recomputed": ov,
                               "source": rep.get("_source")})

    # --- effect sizes vs control (with multiplicity note) ---
    control_cond = None
    for cond, spec in cond_exp.items():
        if (spec or {}).get("role") == "control" and cond in summaries:
            control_cond = cond
            break
    if control_cond is None:
        for cand in ("control", "Control", "blank", "vehicle", "untreated"):
            if cand in summaries:
                control_cond = cand
                break
    effects = {}
    if control_cond:
        cvals = [r["value"] for r in by_cond[control_cond]]
        others = [c for c in sorted(summaries) if c != control_cond]
        m = max(len(others), 1)
        zb = z_crit(0.05 / m)
        for cond in others:
            w = welch_diff(cvals, [r["value"] for r in by_cond[cond]])
            if w:
                w["ci95_bonferroni"] = [round(w["diff"] - zb * w["se"], 4),
                                        round(w["diff"] + zb * w["se"], 4)]
                w["relative_to_control_pct"] = round(
                    100.0 * w["diff"] / summaries[control_cond]["mean"], 2) \
                    if summaries[control_cond]["mean"] != 0 else None
                w["median_diff"] = round(summaries[cond]["median"] - summaries[control_cond]["median"], 4)
                effects[cond] = w
        multiplicity = {"comparisons_vs_control": m,
                        "note": f"{m} comparisons vs control; ci95_bonferroni uses alpha=0.05/{m}. "
                                "Unadjusted intervals overstate certainty as m grows."}
    else:
        multiplicity = {"comparisons_vs_control": 0,
                        "note": "no control condition identified; effect sizes vs control unavailable"}

    # --- trend with noise gate + plateau detection ---
    trend = exp.get("trend") or {}
    order = trend.get("order") or []
    direction = trend.get("direction", "increasing")
    seq = [(c, summaries[c]) for c in order if c in summaries]
    trend_report = {"order": order, "direction": direction,
                    "medians": {c: s["median"] for c, s in seq},
                    "breaks": [], "reversals_within_scatter": [], "plateaus": []}
    for (c1, s1), (c2, s2) in zip(seq, seq[1:]):
        delta = s2["median"] - s1["median"]
        se_diff = math.sqrt((s1["sd"] ** 2) / max(s1["n"], 1) + (s2["sd"] ** 2) / max(s2["n"], 1))
        iqr_overlap = not (s1["q3"] < s2["q1"] or s2["q3"] < s1["q1"])
        rel = round(100.0 * delta / s1["median"], 2) if s1["median"] != 0 else None
        violated = (direction == "increasing" and delta < 0) or (direction == "decreasing" and delta > 0)
        beyond_noise = (not iqr_overlap) or (se_diff > 0 and abs(delta) > 2 * se_diff)
        entry = {"from": c1, "to": c2, "median_from": s1["median"], "median_to": s2["median"],
                 "delta": round(delta, 4), "delta_pct": rel,
                 "se_of_diff": round(se_diff, 4), "iqr_overlap": iqr_overlap}
        if violated and beyond_noise:
            trend_report["breaks"].append(entry)
            add("trend_break", "major", c2,
                f"median moves against declared {direction} trend beyond replicate scatter: {c1} {s1['median']} -> {c2} {s2['median']} "
                f"(delta {round(delta,3)}, {rel}%; SE of diff {round(se_diff,3)}; IQRs {'overlap' if iqr_overlap else 'do not overlap'})",
                f"monotone {direction} on medians AND |delta| beyond noise gate (non-overlapping IQRs or >2xSE)",
                extra={"from_condition": c1, "delta_pct": rel, "se_of_diff": round(se_diff, 4)})
        elif violated:
            trend_report["reversals_within_scatter"].append(entry)
        elif se_diff > 0 and abs(delta) <= 2 * se_diff:
            trend_report["plateaus"].append(entry)

    register = {
        "version": VERSION,
        "metric": exp.get("metric"), "unit": exp.get("unit"),
        "config": {"iqr_k": iqr_k, "z_threshold": z_thr, "modified_z_threshold": mz_thr,
                   "batch_tolerance_pct": batch_tol,
                   "min_replicates_for_outliers": min_n_out,
                   "saturation_value": saturation,
                   "outlier_severity_bands": "critical: |modified z|>7 or >3 IQR beyond fence; major: >5 or >1 IQR; minor: otherwise (single rule fired)",
                   "trend_noise_gate": "break requires non-overlapping IQRs or |delta| > 2xSE of the median-step difference"},
        "data_quality": dq,
        "condition_summaries": summaries,
        "control_condition": control_cond,
        "effect_sizes_vs_control": effects,
        "multiplicity": multiplicity,
        "control_checks": control_checks,
        "trend": trend_report,
        "anomalies": anomalies,
        "exclusions": [],
        "rows": rows,
        "notes": [
            "Script flags candidates under stated thresholds; it does not decide causes or exclude points.",
            "Cause candidates are recorded in cause-worksheet.json under the four-layer framework; verify enforces structure.",
            "Every exclusion decision must be recorded with a reason; sensitivity is computed by the script.",
        ],
    }
    register["data_quality"] = dict(dq)
    register["data_quality"]["unit_matches_expectations"] = \
        (not dq["units_seen_in_csv"]) or (dq["units_seen_in_csv"] == [exp.get("unit")])
    return register


# ------------------------------------------------------- contract injection

def load_case(case_path):
    with open(case_path, encoding="utf-8") as f:
        case = json.load(f)
    case_id = case.get("case_id") or case.get("id") or case.get("caseId")
    contract = case.get("output_contract") or case.get("outputContract") or []
    fields = []
    if isinstance(contract, dict):
        fields = list(contract.keys())
    elif isinstance(contract, list):
        for item in contract:
            if isinstance(item, str):
                fields.append(item)
            elif isinstance(item, dict):
                name = item.get("name") or item.get("field") or item.get("key")
                if name:
                    fields.append(name)
    return case, case_id, fields


ALIASES = {
    "trend": ("trend", "result_trend", "trend_summary", "trend_interpretation", "结果趋势", "趋势"),
    "anomalies": ("anomalies", "anomaly_points", "anomaly_register", "anomaly_list", "异常点", "异常"),
    "causes": ("causes", "possible_causes", "cause_candidates", "cause_analysis", "可能原因", "原因"),
    "rechecks": ("rechecks", "recheck_steps", "verification_steps", "recheck_plan", "复核步骤", "复核"),
    "next_steps": ("next_steps", "next_experiment", "next_experiments", "recommendations",
                   "follow_up", "后续实验建议", "后续建议", "建议"),
    "inventory": ("inventory", "result_inventory", "condition_summaries", "summaries", "结果清点"),
    "expectation_comparison": ("expectation_comparison", "expectation_checks", "control_checks", "预期对照"),
    "exclusions": ("exclusions", "exclusions_ledger", "excluded_points", "排除账本"),
    "conclusion": ("conclusion", "conclusions", "calibration", "conclusion_calibration", "结论", "结论校准"),
    "experiment_plan": ("experiment_plan", "design", "experimental_design", "实验方案", "方案"),
    "basis_and_risks": ("basis_and_risks", "basis", "risks", "risk_assessment", "依据与风险", "依据"),
    "confirmation_items": ("confirmation_items", "confirmations", "确认项", "待确认"),
    "uncertainties": ("uncertainties", "uncertainty", "limitations", "不确定性", "限制"),
    "sources": ("sources", "evidence", "evidence_sources", "来源", "证据"),
    "effect_sizes": ("effect_sizes", "effects", "效应量"),
    "data_quality": ("data_quality", "数据质量"),
    "summary": ("summary", "overview", "摘要", "概述"),
    "status": ("status", "状态"),
}


def fill_contract(fields, values):
    """values: canonical-key -> value. Returns (filled_dict, unfilled_list, mapping_log)."""
    filled, unfilled, log = {}, [], {}
    flat = {}
    for canon, val in values.items():
        flat[canon] = val
        for alias in ALIASES.get(canon, ()):
            flat.setdefault(alias, val)
    for field in fields:
        if field in flat:
            filled[field] = flat[field]
            log[field] = "exact_or_alias"
            continue
        fl = field.lower()
        hit = None
        for key, val in flat.items():
            kl = key.lower()
            if kl and (kl in fl or fl in kl):
                hit = (key, val)
                break
        if hit:
            filled[field] = hit[1]
            log[field] = f"substring:{hit[0]}"
        else:
            unfilled.append(field)
    return filled, unfilled, log


# ------------------------------------------------------------ cause worksheet

def build_cause_worksheet(register):
    ws = {"version": VERSION,
          "framework": CAUSE_LAYERS,
          "instructions": "For each anomaly: add >=1 candidate per plausible layer. Each candidate needs "
                          "supporting_evidence (specific rows/records) and excluding_evidence (what argues "
                          "against it, or 'none in materials'). Rank by evidence strength (direct record > "
                          "consistent pattern > plausibility). The top candidate needs a discrimination_test: "
                          "exact action + expected outcome under this candidate vs the runner-up. If the "
                          "materials contain no evidence bearing on causes, set no_evidence_in_materials=true "
                          "and still provide discrimination tests. Plausibility alone = speculation, label it.",
          "anomalies": []}
    for a in register["anomalies"]:
        ws["anomalies"].append({
            "anomaly_id": a["id"], "type": a["type"], "severity": a["severity"],
            "condition": a["condition"], "evidence_summary": a["evidence"],
            "candidate_layers": a["candidate_layers"],
            "candidates": [],
            "no_evidence_in_materials": False,
            "discrimination_tests": [],
            "recheck_steps": [],
            "next_experiment_recommendations": [],
        })
    return ws


def validate_causes(ws, register):
    problems = []
    by_id = {a["id"]: a for a in register["anomalies"]}
    seen = set()
    for entry in ws.get("anomalies", []):
        aid = entry.get("anomaly_id")
        seen.add(aid)
        if aid not in by_id:
            problems.append(f"worksheet cites unknown anomaly {aid}")
            continue
        cands = entry.get("candidates") or []
        if not cands and not entry.get("no_evidence_in_materials"):
            problems.append(f"{aid}: no cause candidates and no_evidence_in_materials not set")
        for i, c in enumerate(cands):
            for req in ("layer", "candidate", "supporting_evidence", "excluding_evidence", "evidence_strength"):
                if not c.get(req):
                    problems.append(f"{aid} candidate {i}: missing {req}")
            if c.get("layer") and c["layer"] not in CAUSE_LAYERS:
                problems.append(f"{aid} candidate {i}: layer '{c['layer']}' not in framework")
        if cands and not entry.get("discrimination_tests"):
            problems.append(f"{aid}: candidates present but no discrimination test")
        for i, t in enumerate(entry.get("discrimination_tests") or []):
            for req in ("action", "expected_if_candidate_1", "expected_if_candidate_2"):
                if not t.get(req):
                    problems.append(f"{aid} test {i}: missing {req}")
    for aid in by_id:
        if aid not in seen:
            problems.append(f"{aid}: absent from cause worksheet")
    return problems


# ------------------------------------------------------------- exclusions

def apply_exclusions(register, decisions):
    """decisions: [{anomaly_id, action: exclude|keep, reason}].
    Computes sensitivity for excluded outlier points. Returns (ledger, problems)."""
    problems = []
    by_id = {a["id"]: a for a in register["anomalies"]}
    decided = {}
    for d in decisions or []:
        aid = d.get("anomaly_id")
        if aid not in by_id:
            problems.append(f"exclusion decision cites unknown anomaly {aid}")
            continue
        if d.get("action") not in ("exclude", "keep"):
            problems.append(f"{aid}: action must be exclude|keep")
            continue
        if not d.get("reason"):
            problems.append(f"{aid}: decision without reason")
            continue
        decided[aid] = d
    for a in register["anomalies"]:
        if a["severity"] in ("major", "critical") and a["id"] not in decided:
            problems.append(f"{a['id']} ({a['type']}, {a['severity']}): no exclusion decision recorded")
    ledger = []
    rows = register["rows"]
    for aid, d in decided.items():
        a = by_id[aid]
        entry = {"anomaly_id": aid, "type": a["type"], "action": d["action"], "reason": d["reason"]}
        if d["action"] == "exclude" and a.get("replicate") is not None and a.get("value") is not None:
            cond = a["condition"]
            vals_all = [r["value"] for r in rows if r["condition"] == cond]
            vals_wo = [r["value"] for r in rows
                       if r["condition"] == cond and not (r["replicate"] == a["replicate"] and r["value"] == a["value"])]
            if vals_wo and len(vals_wo) < len(vals_all):
                sa, sw = summarize(vals_all), summarize(vals_wo)
                entry["sensitivity"] = {
                    "condition": cond,
                    "mean_with": sa["mean"], "mean_without": sw["mean"],
                    "median_with": sa["median"], "median_without": sw["median"],
                    "n_with": sa["n"], "n_without": sw["n"]}
        ledger.append(entry)
    return ledger, problems


# ---------------------------------------------------------------- reporting

def register_md(register):
    lines = ["| ID | Type | Severity | Condition | Replicate | Value | Rule | Evidence |",
             "|---|---|---|---|---|---|---|---|"]
    for a in register["anomalies"]:
        lines.append("| {id} | {type} | {severity} | {condition} | {replicate} | {value} | {rule} | {evidence} |".format(
            id=a["id"], type=a["type"], severity=a["severity"], condition=a["condition"] or "—",
            replicate=a["replicate"] or "—", value=a["value"] if a["value"] is not None else "—",
            rule=a["rule"], evidence=a["evidence"]))
    if not register["anomalies"]:
        lines.append("| — | none | — | — | — | — | — | no anomalies at configured thresholds |")
    return "\n".join(lines) + "\n"


def inventory_csv(register):
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["condition", "n", "mean", "median", "sd", "min", "max", "q1", "q3", "iqr",
                "mad", "cv_pct", "mean_ci95_low", "mean_ci95_high",
                "effect_vs_control_diff", "effect_ci95_low", "effect_ci95_high",
                "hedges_g", "relative_to_control_pct"])
    for cond in sorted(register["condition_summaries"]):
        s = register["condition_summaries"][cond]
        e = register["effect_sizes_vs_control"].get(cond, {})
        ci = s.get("mean_ci95") or [None, None]
        eci = e.get("ci95") or [None, None]
        w.writerow([cond, s["n"], s["mean"], s["median"], s["sd"], s["min"], s["max"],
                    s["q1"], s["q3"], s["iqr"], s["mad"], s["cv_pct"], ci[0], ci[1],
                    e.get("diff"), eci[0], eci[1], e.get("hedges_g"),
                    e.get("relative_to_control_pct")])
    return buf.getvalue()


def trend_block(register):
    t = register["trend"]
    med = t["medians"]
    parts = []
    if med:
        seq = " → ".join(f"{c} {med[c]}" for c in t["order"] if c in med)
        parts.append(f"Condition medians in declared order: {seq} (direction: {t['direction']}).")
    for b in t["breaks"]:
        parts.append(f"Trend break {b['from']}→{b['to']}: delta {b['delta']} ({b['delta_pct']}%), "
                     f"beyond the noise gate (SE {b['se_of_diff']}, IQR overlap: {b['iqr_overlap']}).")
    for r in t["reversals_within_scatter"]:
        parts.append(f"Reversal within scatter {r['from']}→{r['to']}: delta {r['delta']} ({r['delta_pct']}%) "
                     f"does not exceed replicate scatter (SE {r['se_of_diff']}); not called a break.")
    for p in t["plateaus"]:
        parts.append(f"Plateau {p['from']}→{p['to']}: delta {p['delta']} within 2×SE ({p['se_of_diff']}).")
    if not med:
        parts.append("No declared trend order in expectations; trend described from condition summaries only.")
    return {"medians": med, "breaks": t["breaks"],
            "reversals_within_scatter": t["reversals_within_scatter"],
            "plateaus": t["plateaus"], "narrative": " ".join(parts)}


def calibration_block(register):
    crit = [a for a in register["anomalies"] if a["severity"] == "critical"]
    cf = [a for a in register["anomalies"] if a["type"] == "control_failure"]
    missing = [a for a in register["anomalies"] if a["type"] == "missing_condition"]
    sat = [a for a in register["anomalies"] if a["type"] == "instrument_saturation"]
    preconditions_failed = bool(cf or missing)
    return {
        "critical_anomalies": [a["id"] for a in crit],
        "control_failures": [a["id"] for a in cf],
        "missing_conditions": [a["id"] for a in missing],
        "saturated_readings": [a["id"] for a in sat],
        "hypothesis_test_status": ("failed_to_test" if preconditions_failed else "testable"),
        "rule": "A 'contradicts the hypothesis' verdict requires controls within tolerance and the needed "
                "comparison present; otherwise the experiment failed to test the hypothesis. "
                "The interpreting agent states the verdict with these preconditions cited.",
    }


def build_report(register, causes_ws, ledger, case_id):
    tb = trend_block(register)
    cal = calibration_block(register)
    lines = [f"# 实验结果解释与异常分析报告 (case {case_id})", "",
             "## 结果清点 (inventory)", "",
             "| condition | n | mean | median | SD | IQR | CV% | mean 95% CI |",
             "|---|---|---|---|---|---|---|---|"]
    for cond in sorted(register["condition_summaries"]):
        s = register["condition_summaries"][cond]
        ci = s.get("mean_ci95")
        lines.append(f"| {cond} | {s['n']} | {s['mean']} | {s['median']} | {s['sd']} | {s['iqr']} | "
                     f"{s['cv_pct']} | {ci if ci else '—'} |")
    dq = register["data_quality"]
    lines += ["", f"Rows used {dq['rows_used']}/{dq['rows_total']}; missing {len(dq['missing_values'])}; "
              f"non-numeric {len(dq['non_numeric_values'])}; duplicates {len(dq['duplicate_rows'])}.", "",
              "## 预期对照 (expectation comparison)", ""]
    if register["control_checks"]:
        lines += ["| condition | role | expected | mean | median | dev% (mean) | dev% (median) | expected in 95% CI | status |",
                  "|---|---|---|---|---|---|---|---|---|"]
        for c in register["control_checks"]:
            lines.append(f"| {c['condition']} | {c['role']} | {c['expected']} | {c.get('observed_mean')} | "
                         f"{c.get('observed_median')} | {c.get('deviation_pct_mean')} | {c.get('deviation_pct_median')} | "
                         f"{c.get('expected_inside_ci95')} | {c['status']} |")
    else:
        lines.append("No pre-registered expectations in the materials; comparisons are descriptive only.")
    lines += ["", "## 结果趋势 (trend)", "", tb["narrative"], ""]
    if register["effect_sizes_vs_control"]:
        lines += ["Effect sizes vs control (Welch 95% CI; Bonferroni interval in register):", ""]
        for cond, e in register["effect_sizes_vs_control"].items():
            lines.append(f"- {cond}: diff {e['diff']} (95% CI {e['ci95']}), Hedges g {e['hedges_g']}, "
                         f"{e['relative_to_control_pct']}% of control mean; median diff {e['median_diff']}.")
        lines.append("")
    lines += ["## 异常点 (anomaly points)", "", register_md(register), ""]
    lines += ["## 可能原因 (possible causes)", ""]
    ws_by_id = {e["anomaly_id"]: e for e in (causes_ws or {}).get("anomalies", [])}
    for a in register["anomalies"]:
        e = ws_by_id.get(a["id"])
        lines.append(f"### {a['id']} {a['type']} ({a['severity']})")
        if not e or (not e.get("candidates") and not e.get("no_evidence_in_materials")):
            lines.append("PENDING: fill cause candidates in cause-worksheet.json (four-layer framework).")
        elif e.get("no_evidence_in_materials") and not e.get("candidates"):
            lines.append("Materials contain no evidence bearing on causes; hypotheses below are untested.")
        for c in (e or {}).get("candidates", []):
            lines.append(f"- [{c.get('layer')}] {c.get('candidate')} "
                         f"(evidence strength: {c.get('evidence_strength')}). "
                         f"Supporting: {c.get('supporting_evidence')} "
                         f"Excluding: {c.get('excluding_evidence')}")
        lines.append("")
    lines += ["## 复核步骤 (recheck steps)", ""]
    any_test = False
    for e in (causes_ws or {}).get("anomalies", []):
        for t in e.get("discrimination_tests", []):
            any_test = True
            lines.append(f"- [{e['anomaly_id']}] {t.get('action')} → if candidate 1: "
                         f"{t.get('expected_if_candidate_1')}; if candidate 2: {t.get('expected_if_candidate_2')}"
                         + (f"; cost/time: {t.get('cost_time')}" if t.get("cost_time") else ""))
        for r in e.get("recheck_steps", []):
            any_test = True
            lines.append(f"- [{e['anomaly_id']}] {r}")
    if not any_test:
        lines.append("PENDING: add discrimination tests / recheck steps in cause-worksheet.json.")
    lines += ["", "## 后续实验建议 (next-experiment recommendations)", ""]
    any_next = False
    for e in (causes_ws or {}).get("anomalies", []):
        for r in e.get("next_experiment_recommendations", []):
            any_next = True
            lines.append(f"- [{e['anomaly_id']}] {r}")
    if not any_next:
        lines.append("PENDING: add next-experiment recommendations tied to anomaly IDs in cause-worksheet.json.")
    lines += ["", "## 排除账本 (exclusions ledger)", ""]
    if ledger:
        for e in ledger:
            sens = e.get("sensitivity")
            s_txt = (f" Sensitivity: mean {sens['mean_with']}→{sens['mean_without']}, "
                     f"median {sens['median_with']}→{sens['median_without']} (n {sens['n_with']}→{sens['n_without']})."
                     if sens else "")
            lines.append(f"- {e['anomaly_id']} ({e['type']}): {e['action']} — {e['reason']}.{s_txt}")
    else:
        lines.append("No exclusion decisions recorded yet (see exclusions.json).")
    lines += ["", "## 结论校准 (conclusion calibration)", "",
              f"Hypothesis-test status under stated preconditions: **{cal['hypothesis_test_status']}**. "
              f"Critical anomalies: {cal['critical_anomalies'] or 'none'}; control failures: "
              f"{cal['control_failures'] or 'none'}; missing conditions: {cal['missing_conditions'] or 'none'}; "
              f"saturated (censored) readings: {cal['saturated_readings'] or 'none'}.",
              cal["rule"], "",
              "Evidence tiers used throughout: direct record (source row/log) > computed statistic "
              "(recomputable from register) > inference (pattern-consistent) > speculation (plausibility only). "
              "Claim strength never exceeds its evidence tier.", ""]
    return "\n".join(lines)


# ------------------------------------------------------------------ outputs

ARTIFACTS = ("result.json", "anomaly-register.json", "anomaly-register.md",
             "inventory.csv", "cause-worksheet.json", "interpretation-report.md")


def write_json(path, obj):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)
        f.write("\n")


def provisional_set(out_dir, case_id, fields, reason):
    os.makedirs(out_dir, exist_ok=True)
    result = {"case_id": case_id, "status": "partial",
              "status_reason": reason,
              "unfilled_contract_fields": list(fields),
              "uncertainties": [reason],
              "change_log": [{"step": "init", "detail": reason}]}
    for f in fields:
        result.setdefault(f, None)
    write_json(os.path.join(out_dir, "result.json"), result)
    write_json(os.path.join(out_dir, "anomaly-register.json"),
               {"version": VERSION, "status": "pending", "anomalies": [], "exclusions": []})
    with open(os.path.join(out_dir, "anomaly-register.md"), "w", encoding="utf-8") as f:
        f.write("# anomaly register (pending)\n")
    with open(os.path.join(out_dir, "inventory.csv"), "w", encoding="utf-8") as f:
        f.write("condition,n,mean,median\n")
    write_json(os.path.join(out_dir, "cause-worksheet.json"),
               {"version": VERSION, "framework": CAUSE_LAYERS, "anomalies": []})
    with open(os.path.join(out_dir, "interpretation-report.md"), "w", encoding="utf-8") as f:
        f.write(f"# 实验结果解释与异常分析报告 (case {case_id})\n\nPENDING: {reason}\n")


def run_case(case_path, results_path, expectations_path, out_dir,
             causes_path=None, exclusions_path=None):
    case, case_id, fields = load_case(case_path)
    provisional_set(out_dir, case_id, fields, "provisional set written before analysis")
    change_log = [{"step": "init", "detail": "provisional artifact set written"}]
    problems = []

    try:
        with open(expectations_path, encoding="utf-8") as f:
            exp = json.load(f)
    except (OSError, json.JSONDecodeError) as e:
        exp = {}
        problems.append(f"expectations unreadable ({e}); ran with defaults, no pre-registered criteria")
        change_log.append({"step": "expectations", "detail": problems[-1]})

    rows, dq, err = (None, None, None)
    try:
        rows, dq, err = read_results_csv(results_path)
    except OSError as e:
        err = f"cannot read results CSV: {e}"
    if err:
        problems.append(err)
        change_log.append({"step": "read_results", "detail": err})
        rows = []
        dq = {"rows_total": 0, "rows_used": 0, "missing_values": [], "non_numeric_values": [],
              "parse_notes": [], "duplicate_rows": [], "units_seen_in_csv": []}

    register = analyze(rows, dq, exp)
    change_log.append({"step": "analyze",
                       "detail": f"{len(register['anomalies'])} anomalies flagged under config {register['config']}"})

    causes_ws = build_cause_worksheet(register)
    if causes_path and os.path.exists(causes_path):
        try:
            with open(causes_path, encoding="utf-8") as f:
                filled = json.load(f)
            # merge filled entries over scaffold by anomaly_id
            filled_by_id = {e.get("anomaly_id"): e for e in filled.get("anomalies", [])}
            for entry in causes_ws["anomalies"]:
                if entry["anomaly_id"] in filled_by_id:
                    entry.update(filled_by_id[entry["anomaly_id"]])
            change_log.append({"step": "causes", "detail": f"merged filled worksheet from {causes_path}"})
        except (OSError, json.JSONDecodeError) as e:
            problems.append(f"cause worksheet unreadable ({e}); scaffold used")
    cause_problems = validate_causes(causes_ws, register)
    problems.extend(cause_problems)

    decisions = []
    if exclusions_path and os.path.exists(exclusions_path):
        try:
            with open(exclusions_path, encoding="utf-8") as f:
                decisions = json.load(f)
            if isinstance(decisions, dict):
                decisions = decisions.get("decisions", [])
        except (OSError, json.JSONDecodeError) as e:
            problems.append(f"exclusions file unreadable ({e})")
    ledger, excl_problems = apply_exclusions(register, decisions)
    problems.extend(excl_problems)
    register["exclusions"] = ledger

    tb = trend_block(register)
    cal = calibration_block(register)
    causes_summary = []
    rechecks, next_steps = [], []
    for e in causes_ws["anomalies"]:
        for c in e.get("candidates", []):
            causes_summary.append({"anomaly_id": e["anomaly_id"], **c})
        for t in e.get("discrimination_tests", []):
            rechecks.append({"anomaly_id": e["anomaly_id"], **t})
        for r in e.get("recheck_steps", []):
            rechecks.append({"anomaly_id": e["anomaly_id"], "action": r})
        for r in e.get("next_experiment_recommendations", []):
            next_steps.append({"anomaly_id": e["anomaly_id"], "recommendation": r})

    values = {
        "trend": tb,
        "anomalies": register["anomalies"],
        "causes": causes_summary,
        "rechecks": rechecks,
        "next_steps": next_steps,
        "inventory": register["condition_summaries"],
        "expectation_comparison": register["control_checks"],
        "exclusions": ledger,
        "conclusion": cal,
        "experiment_plan": {
            "metric": register["metric"], "unit": register["unit"],
            "control_condition": register["control_condition"],
            "declared_trend": {"order": register["trend"]["order"],
                               "direction": register["trend"]["direction"]},
            "expectations": exp.get("conditions", {}),
            "note": "Design as stated in the materials/expectations file; absent fields mean the design did not state them.",
        },
        "basis_and_risks": {
            "anomaly_register_summary": [{"id": a["id"], "type": a["type"], "severity": a["severity"]}
                                         for a in register["anomalies"]],
            "calibration": cal,
            "thresholds_config": register["config"],
        },
        "confirmation_items": [
            "Any rerun or added-control recommendation requires equipment availability and expert confirmation before execution.",
            "Safety/ethics review for any new experimental condition is out of scope of this interpretation and must be confirmed separately.",
        ],
        "uncertainties": problems or ["none beyond those recorded per anomaly"],
        "sources": [{"file": os.path.basename(results_path), "rows_used": dq["rows_used"],
                     "rows_total": dq["rows_total"]},
                    {"file": os.path.basename(expectations_path),
                     "note": "pre-registered criteria as extracted from the design materials"}],
        "effect_sizes": register["effect_sizes_vs_control"],
        "data_quality": {k: v for k, v in register["data_quality"].items() if k != "columns_mapped"},
        "summary": tb["narrative"],
        "status": "complete" if not problems else "partial",
    }
    filled, unfilled, map_log = fill_contract(fields, values)
    status = "complete" if (not problems and not unfilled) else "partial"

    result = {"case_id": case_id, "status": status}
    result.update(filled)
    for f in unfilled:
        result[f] = None
    result["unfilled_contract_fields"] = unfilled
    result["contract_mapping"] = map_log
    result["self_check"] = {"problems": problems,
                            "anomalies_flagged": len(register["anomalies"]),
                            "contract_fields_filled": len(filled),
                            "contract_fields_total": len(fields)}
    result["change_log"] = change_log + [{"step": "build",
                                          "detail": f"status={status}; {len(problems)} open problems; unfilled={unfilled}"}]

    write_json(os.path.join(out_dir, "anomaly-register.json"), register)
    with open(os.path.join(out_dir, "anomaly-register.md"), "w", encoding="utf-8") as f:
        f.write(register_md(register))
    with open(os.path.join(out_dir, "inventory.csv"), "w", encoding="utf-8") as f:
        f.write(inventory_csv(register))
    write_json(os.path.join(out_dir, "cause-worksheet.json"), causes_ws)
    with open(os.path.join(out_dir, "interpretation-report.md"), "w", encoding="utf-8") as f:
        f.write(build_report(register, causes_ws, ledger, case_id))
    write_json(os.path.join(out_dir, "result.json"), result)

    n_crit = sum(1 for a in register["anomalies"] if a["severity"] == "critical")
    print(f"status={status} anomalies={len(register['anomalies'])} critical={n_crit} "
          f"contract_filled={len(filled)}/{len(fields)} problems={len(problems)}", file=sys.stderr)
    for p in problems:
        print(f"  PROBLEM: {p}", file=sys.stderr)
    return 0


def verify(out_dir, case_path=None):
    failures, notes = [], []

    def load(name):
        p = os.path.join(out_dir, name)
        if not os.path.exists(p):
            failures.append(f"missing artifact {name}")
            return None
        try:
            with open(p, encoding="utf-8") as f:
                return json.load(f)
        except json.JSONDecodeError as e:
            failures.append(f"{name} is not valid JSON: {e}")
            return None

    result = load("result.json")
    register = load("anomaly-register.json")
    causes_ws = load("cause-worksheet.json")
    for name in ("anomaly-register.md", "inventory.csv", "interpretation-report.md"):
        if not os.path.exists(os.path.join(out_dir, name)):
            failures.append(f"missing artifact {name}")
    if result is None or register is None:
        for f in failures:
            print(f"FAIL {f}", file=sys.stderr)
        return 1

    fields = []
    if case_path:
        _, case_id, fields = load_case(case_path)
        if result.get("case_id") != case_id:
            failures.append(f"case_id mismatch: result {result.get('case_id')} vs case {case_id}")
        for f in fields:
            if f not in result:
                failures.append(f"contract field '{f}' absent from result.json")
            elif result[f] is None and f not in result.get("unfilled_contract_fields", []):
                failures.append(f"contract field '{f}' is null but not listed as unfilled")

    # recompute summaries from stored rows
    rows = register.get("rows", [])
    by_cond = defaultdict(list)
    for r in rows:
        by_cond[r["condition"]].append(r["value"])
    for cond, vals in by_cond.items():
        s = summarize(vals)
        stored = register["condition_summaries"].get(cond, {})
        for k in ("n", "mean", "median", "sd", "iqr"):
            if stored.get(k) != s[k]:
                failures.append(f"summary recompute mismatch {cond}.{k}: stored {stored.get(k)} vs recomputed {s[k]}")
    notes.append(f"recomputed summaries for {len(by_cond)} conditions from {len(rows)} stored rows")

    # anomaly id integrity + causes + exclusions
    ids = [a["id"] for a in register.get("anomalies", [])]
    if len(ids) != len(set(ids)):
        failures.append("duplicate anomaly ids in register")
    if causes_ws is not None:
        failures.extend(validate_causes(causes_ws, register))
    ledger, excl_problems = apply_exclusions(
        register, [{"anomaly_id": e["anomaly_id"], "action": e["action"], "reason": e["reason"]}
                   for e in register.get("exclusions", [])])
    failures.extend(excl_problems)

    # report sections
    rp = os.path.join(out_dir, "interpretation-report.md")
    if os.path.exists(rp):
        text = open(rp, encoding="utf-8").read()
        for sec in ("结果趋势", "异常点", "可能原因", "复核步骤", "后续实验建议"):
            if sec not in text:
                failures.append(f"report missing section {sec}")
        if result.get("status") == "complete" and "PENDING" in text:
            failures.append("status=complete but report still contains PENDING markers")
        cited = set(re.findall(r"\bA\d+\b", text))
        unknown = cited - set(ids)
        if unknown:
            failures.append(f"report cites unknown anomaly ids {sorted(unknown)}")

    # status consistency
    open_problems = result.get("self_check", {}).get("problems", [])
    if result.get("status") == "complete" and (open_problems or result.get("unfilled_contract_fields")):
        failures.append("status=complete but self_check problems or unfilled fields remain")

    for n in notes:
        print(f"NOTE {n}", file=sys.stderr)
    if failures:
        for f in failures:
            print(f"FAIL {f}", file=sys.stderr)
        print(f"VERIFY: FAIL ({len(failures)} failures)", file=sys.stderr)
        return 1
    print("VERIFY: PASS", file=sys.stderr)
    return 0


# --------------------------------------------------------------------- main

def legacy_main(argv):
    ap = argparse.ArgumentParser(description="legacy register mode")
    ap.add_argument("results_csv")
    ap.add_argument("expectations_json")
    ap.add_argument("--out")
    ap.add_argument("--md")
    args = ap.parse_args(argv)
    try:
        with open(args.expectations_json, encoding="utf-8") as f:
            exp = json.load(f)
    except (OSError, json.JSONDecodeError) as e:
        print(f"ERROR: cannot read expectations: {e}", file=sys.stderr)
        return 2
    try:
        rows, dq, err = read_results_csv(args.results_csv)
    except OSError as e:
        print(f"ERROR: cannot read results CSV: {e}", file=sys.stderr)
        return 2
    if err:
        print(f"ERROR: {err}", file=sys.stderr)
        return 2
    register = analyze(rows, dq, exp)
    text = json.dumps(register, ensure_ascii=False, indent=2)
    if args.out:
        with open(args.out, "w", encoding="utf-8") as f:
            f.write(text + "\n")
    else:
        print(text)
    if args.md:
        with open(args.md, "w", encoding="utf-8") as f:
            f.write(register_md(register))
    n_crit = sum(1 for a in register["anomalies"] if a["severity"] == "critical")
    print(f"anomalies={len(register['anomalies'])} critical={n_crit} "
          f"conditions={len(register['condition_summaries'])} rows_used={dq['rows_used']}/{dq['rows_total']}",
          file=sys.stderr)
    return 0


def main():
    argv = sys.argv[1:]
    if argv and argv[0] in ("init", "run", "verify"):
        mode = argv[0]
        ap = argparse.ArgumentParser(description=f"case mode: {mode}")
        ap.add_argument("--case")
        ap.add_argument("--results")
        ap.add_argument("--expectations")
        ap.add_argument("--out-dir", required=True)
        ap.add_argument("--causes")
        ap.add_argument("--exclusions")
        args = ap.parse_args(argv[1:])
        try:
            os.makedirs(args.out_dir, exist_ok=True)
            probe = os.path.join(args.out_dir, ".write_probe")
            with open(probe, "w") as f:
                f.write("ok")
            os.remove(probe)
        except OSError as e:
            print(f"ERROR: output directory unwritable: {e}", file=sys.stderr)
            return 2
        if mode == "init":
            _, case_id, fields = load_case(args.case)
            provisional_set(args.out_dir, case_id, fields, "provisional set written at init")
            print(f"init: provisional artifact set written to {args.out_dir}", file=sys.stderr)
            return 0
        if mode == "verify":
            return verify(args.out_dir, args.case)
        return run_case(args.case, args.results, args.expectations, args.out_dir,
                        causes_path=args.causes, exclusions_path=args.exclusions)
    return legacy_main(argv)


if __name__ == "__main__":
    sys.exit(main())
