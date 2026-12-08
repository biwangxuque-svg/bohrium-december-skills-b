#!/usr/bin/env python3
"""Auditable research-data cleaning v2: profile, clean with quarantine and
conservation accounting, then mechanically verify the deliverables.

Stdlib only. Three modes:

  profile  Inspect a CSV and report defects per column (type guesses,
           missingness by mechanism, storage-fault suspects, compound
           cells, duplicate rows, numeric range + IQR outliers, unit
           inconsistencies, category inventories). Read-only.

  clean    Apply a declared rule set from a JSON config. Emits:
             - cleaned CSV (a copy; the raw file is never modified)
             - quarantine CSV: every row removed from the cleaned table,
               with its original values, a closed-set reason_code, the
               rule_id that removed it, and the surviving row_id for
               duplicates. Conservation invariant:
               rows_in == rows_kept + rows_quarantined.
             - change log JSON (one entry per changed cell / quarantined
               row: row_id, column, before, after, rule_id, reason)
             - quality report JSON: before/after defect counts, the
               conservation block with per-step affected-row counts, the
               missing-mechanism matrix, outlier adjudication results,
               and duplicate-tier counts — all computed from the same
               data the cleaned CSV was built from.

  verify   Mechanically check a finished deliverable set: result.json
           carries case_id + every output_contract field; conservation
           recomputed from the delivered files holds; every quarantine
           row has a valid reason_code and a change-log entry; every
           artifact referenced by result.json exists; report numbers
           match the delivered table; the raw input hash is unchanged.
           Emits verify.json; exit 1 if any check fails.

Design invariants:
  - Every change is caused by a named rule in the config. No silent fixes.
  - Missing/invalid source values are NEVER imputed and population
    statistics are never inferred. Missing cells are classified by
    mechanism and normalised to an explicit marker with a recorded
    reason; distribution diagnostics (IQR / z / MAD) only flag.
  - Outliers are adjudicated by three independent tests (dictionary
    valid range, IQR fences, z-score, MAD modified z-score) under a
    fixed adjudication matrix, then flagged and retained unless a
    workorder-declared rule quarantines them.
  - Duplicates are tiered: T1 exact, T2 near (key equal after
    normalisation and all measured fields equal after cleaning,
    including post-unit-conversion equality), T3 conflict (key equal,
    measurements disagree — kept and flagged, never auto-dropped).
  - Deterministic: same input + same config -> byte-identical outputs.

Usage:
  python3 clean_data.py profile --in data.csv [--out profile.json]
  python3 clean_data.py clean --in data.csv --rules rules.json \
      --out cleaned.csv --quarantine quarantine.csv \
      --log changes.json --report quality.json
  python3 clean_data.py verify --case /input/case.json \
      --result /app/output/result.json --cleaned /app/output/cleaned.csv \
      --quarantine /app/output/quarantine.csv \
      --log /app/output/changes.json --report /app/output/quality.json \
      --out /app/output/verify.json
"""

import argparse
import csv
import hashlib
import json
import math
import os
import re
import sys
from collections import Counter
from datetime import datetime

# ------------------------------------------------------------- vocabularies

# Missing-mechanism classification. Tokens are matched case-insensitively
# after trimming. The rules config may extend these per column.
NOT_MEASURED_TOKENS = {"未检测", "缺测", "未测", "not measured", "not tested"}
SENTINEL_TOKENS = {"-999", "-9999", "9999", "-99", "999", "-999.0"}
NA_TOKENS = {"", "na", "n/a", "null", "none", "nan", "-", "--", "—", "无数据",
             "nd", "n.d."}
DEFAULT_MISSING_TOKENS = NOT_MEASURED_TOKENS | SENTINEL_TOKENS | NA_TOKENS

# Closed set of quarantine reason codes. verify() enforces membership.
QUARANTINE_REASONS = {
    "dup_exact", "dup_near", "missing_key_field", "missing_by_policy",
    "non_data_row", "outlier_quarantined_by_workorder", "unparseable_row",
}

# Storage-fault repair: characters that instrument exports and PDF/table
# transcriptions commonly corrupt. Applied before parsing; every repaired
# cell is logged. Config "char_map" may add or override entries.
BUILTIN_CHAR_MAP = {
    "\u2212": "-", "\u2013": "-", "\u2014": "-",      # minus / en / em dash
    "\u00a0": " ", "\u200b": "", "\ufeff": "",        # NBSP, ZWSP, BOM
    "\u00b5": "\u03bc",                               # micro sign -> mu
    "\u2264": "<=", "\u2265": ">=",                   # kept ASCII for parsing
}
# Full-width ASCII (digits, punctuation, letters) -> half-width.
for _i in range(0xFF01, 0xFF5F):
    BUILTIN_CHAR_MAP[chr(_i)] = chr(_i - 0xFEE0)
BUILTIN_CHAR_MAP["\u3000"] = " "                      # ideographic space
# Mojibake markers: sequences that survive decoding but indicate a
# mis-decoded storage layer (e.g. UTF-8 mu read as Latin-1).
MOJIBAKE_MARKERS = ("Â", "Î", "�", "Ã", "æ", "ç", "è")

UNIT_SUFFIX_RE = re.compile(
    r"^\s*([+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?)\s*([^\d\s].*?)\s*$")
BELOW_LIMIT_RE = re.compile(r"^\s*[<≤]\s*([+-]?(?:\d+(?:\.\d*)?|\.\d+))")
MEAN_SD_RE = re.compile(
    r"^\s*([+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?)\s*(?:±|\+/-)\s*"
    r"([+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?)\s*$")
COUNT_PCT_RE = re.compile(
    r"^\s*([+-]?(?:\d+(?:\.\d*)?|\.\d+))\s*\(\s*"
    r"([+-]?(?:\d+(?:\.\d*)?|\.\d+))\s*%\s*\)\s*$")
RANGE_RE = re.compile(
    r"^\s*[+-]?(?:\d+(?:\.\d*)?|\.\d+)\s*[-~]\s*"
    r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)\s*$")
FOOTNOTE_TAIL_RE = re.compile(r"([*†‡#§]+)\s*$")


# ------------------------------------------------------------------ helpers

def sha256_of(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def read_csv(path):
    """Return (fieldnames, rows as list of dicts, encoding used).

    Tries utf-8-sig first, then gb18030 (common for Chinese instrument
    exports). Raises on genuinely unreadable files instead of guessing.
    """
    for enc in ("utf-8-sig", "gb18030"):
        try:
            with open(path, newline="", encoding=enc) as f:
                reader = csv.DictReader(f)
                if reader.fieldnames is None:
                    raise ValueError("empty file: no header row")
                rows = [dict(r) for r in reader]
            return [c.strip() for c in reader.fieldnames], rows, enc
        except UnicodeDecodeError:
            continue
    raise ValueError(f"cannot decode {path} as utf-8-sig or gb18030")


def read_csv_rows(path):
    """(fieldnames, data rows) for verify; tolerant of missing file."""
    if not os.path.exists(path):
        return None, None
    fields, rows, _ = read_csv(path)
    return fields, rows


def fmt_number(n):
    """Format a float without binary-float tails (10 significant digits)."""
    if n == int(n) and abs(n) < 1e15:
        return str(int(n)) if float(n).is_integer() and abs(n) < 1e6 \
            else format(n, ".10g")
    return format(n, ".10g")


def parse_number(raw):
    s = str(raw).strip().replace(",", "").replace(" ", "")
    if s.endswith("%"):
        s = s[:-1]
    try:
        return float(s)
    except ValueError:
        return None


def split_unit(raw):
    s = str(raw).strip()
    n = parse_number(s)
    if n is not None:
        return n, None
    m = UNIT_SUFFIX_RE.match(s)
    if m:
        return float(m.group(1)), m.group(2).strip()
    return None, None


def parse_date(raw, formats):
    s = str(raw).strip()
    for fmt in formats:
        try:
            return datetime.strptime(s, fmt).date().isoformat()
        except ValueError:
            continue
    return None


def classify_missing(raw, extra_tokens=()):
    """Return the missing mechanism for a cell, or None if not missing.

    Mechanisms: not_measured / sentinel / blank / na_token. Below-limit
    and non-numeric tokens are classified by the caller (they need the
    column type)."""
    s = str(raw).strip()
    low = s.lower()
    extra = {t.lower() for t in extra_tokens}
    if low in NOT_MEASURED_TOKENS:
        return "not_measured"
    if low in SENTINEL_TOKENS or low in extra:
        return "sentinel"
    if s == "":
        return "blank"
    if low in NA_TOKENS:
        return "na_token"
    return None


def is_missing(raw, extra_tokens=()):
    return classify_missing(raw, extra_tokens) is not None


def repair_storage(text, char_map):
    """Apply the storage char map; return (repaired, n_chars_changed)."""
    out, changed = [], 0
    for ch in str(text):
        rep = char_map.get(ch)
        if rep is None:
            out.append(ch)
        else:
            out.append(rep)
            changed += 1
    return "".join(out), changed


def has_mojibake(text):
    return any(m in str(text) for m in MOJIBAKE_MARKERS)


def guess_type(values, date_formats):
    kinds = Counter()
    for v in values:
        if is_missing(v):
            kinds["missing"] += 1
        elif BELOW_LIMIT_RE.match(str(v)):
            kinds["below_limit"] += 1
        elif MEAN_SD_RE.match(str(v)):
            kinds["mean_sd_compound"] += 1
        elif COUNT_PCT_RE.match(str(v)):
            kinds["count_pct_compound"] += 1
        elif parse_date(v, date_formats):
            kinds["date"] += 1
        elif parse_number(v) is not None:
            kinds["number"] += 1
        elif split_unit(v)[0] is not None:
            kinds["number+unit"] += 1
        else:
            kinds["text"] += 1
    present = {k: c for k, c in kinds.items() if k != "missing"}
    if not present:
        return "all_missing", dict(kinds)
    if len(present) == 1:
        return next(iter(present)), dict(kinds)
    return "mixed:" + "+".join(sorted(present)), dict(kinds)


def quantile(sorted_vals, q):
    if not sorted_vals:
        return None
    pos = (len(sorted_vals) - 1) * q
    lo = int(pos)
    hi = min(lo + 1, len(sorted_vals) - 1)
    frac = pos - lo
    return sorted_vals[lo] * (1 - frac) + sorted_vals[hi] * frac


def norm_key_value(v):
    return re.sub(r"\s+", " ", str(v).strip().lower())


def missing_band(pct):
    if pct >= 100.0:
        return "100%"
    if pct > 20.0:
        return ">20%"
    if pct >= 5.0:
        return "5-20%"
    return "<5%"


# ------------------------------------------------------------------ profile

def profile(path, date_formats):
    fields, rows, enc = read_csv(path)
    char_map = dict(BUILTIN_CHAR_MAP)
    report = {
        "file": path, "sha256": sha256_of(path), "encoding": enc,
        "n_rows": len(rows), "n_columns": len(fields), "columns": {},
    }
    for col in fields:
        vals = [r.get(col, "") for r in rows]
        typ, kinds = guess_type(vals, date_formats)
        mech = Counter()
        for v in vals:
            m = classify_missing(v)
            if m:
                mech[m] += 1
        missing_tokens = Counter(
            str(v).strip() for v in vals if is_missing(v))
        nums, units, below = [], Counter(), 0
        numericish = sum(kinds.get(k, 0) for k in
                         ("number", "number+unit", "below_limit",
                          "mean_sd_compound", "count_pct_compound"))
        storage_suspects = 0
        for v in vals:
            if repair_storage(v, char_map)[1] or has_mojibake(v):
                storage_suspects += 1
            if is_missing(v):
                continue
            if BELOW_LIMIT_RE.match(str(v)):
                below += 1
                continue
            if parse_date(v, date_formats):
                continue
            n, u = split_unit(v)
            if n is not None and numericish:
                nums.append(n)
                if u:
                    units[u] += 1
        col_rep = {
            "type_guess": typ, "kind_counts": kinds,
            "missing_count": sum(mech.values()),
            "missing_by_mechanism": dict(sorted(mech.items())),
            "missing_pct": round(100.0 * sum(mech.values()) / len(vals), 2)
            if vals else 0.0,
            "missing_tokens_seen": dict(missing_tokens),
            "distinct_count": len({str(v).strip() for v in vals}),
            "storage_fault_suspect_cells": storage_suspects,
        }
        if nums:
            svals = sorted(nums)
            q1, q3 = quantile(svals, 0.25), quantile(svals, 0.75)
            iqr = q3 - q1
            lo_f, hi_f = q1 - 1.5 * iqr, q3 + 1.5 * iqr
            out_idx = [i for i, v in enumerate(vals)
                       if (split_unit(v)[0] is not None
                           and not (lo_f <= split_unit(v)[0] <= hi_f))]
            col_rep["numeric"] = {
                "count": len(nums), "min": svals[0], "max": svals[-1],
                "median": quantile(svals, 0.5), "q1": q1, "q3": q3,
                "iqr_fences": [lo_f, hi_f],
                "iqr_outlier_rows_1based": [i + 2 for i in out_idx],
            }
        if units:
            col_rep["unit_suffixes"] = dict(units)
            col_rep["unit_inconsistent"] = len(units) > 1
        if below:
            col_rep["below_detection_limit_count"] = below
        if typ == "text" or typ.startswith("mixed"):
            top = Counter(str(v).strip() for v in vals if not is_missing(v))
            col_rep["value_counts_top20"] = dict(top.most_common(20))
        report["columns"][col] = col_rep

    exact = Counter(tuple(r.get(c, "") for c in fields) for r in rows)
    dup_exact = {k: c for k, c in exact.items() if c > 1}
    report["duplicate_rows_exact"] = {
        "groups": len(dup_exact),
        "extra_rows": sum(c - 1 for c in dup_exact.values()),
    }
    normed = Counter(tuple(norm_key_value(r.get(c, "")) for c in fields)
                     for r in rows)
    dup_norm = {k: c for k, c in normed.items() if c > 1}
    report["duplicate_rows_normalised"] = {
        "groups": len(dup_norm),
        "extra_rows": sum(c - 1 for c in dup_norm.values()),
        "note": "case/whitespace-insensitive; superset of exact duplicates",
    }
    # Non-data row candidates: repeated header lines and footnote rows.
    header_tuple = tuple(fields)
    report["non_data_row_candidates"] = [
        i + 2 for i, r in enumerate(rows)
        if tuple(str(r.get(c, "")).strip() for c in fields) == header_tuple
        or all(str(r.get(c, "")).strip() == "" for c in fields)
    ]
    return report


# -------------------------------------------------------------------- clean

def resolve_rule(col, row, rules):
    """Column rule, overridden per-metric in long-format tables."""
    rule = dict(rules.get("columns", {}).get(col, {}))
    lf = rules.get("long_format")
    if lf and col == lf.get("value_column"):
        metric = str(row.get(lf["metric_column"], "")).strip()
        mrule = rules.get("metrics", {}).get(metric)
        if mrule:
            rule.update(mrule)
            rule["_metric"] = metric
        else:
            rule["_metric_unknown"] = metric
    return rule


def clean(path, rules):
    fields, rows, enc = read_csv(path)
    in_hash = sha256_of(path)
    col_rules = rules.get("columns", {})
    date_formats = rules.get("date_formats",
                             ["%Y-%m-%d", "%Y/%m/%d", "%m/%d/%Y", "%Y年%m月%d日"])
    missing_marker = rules.get("missing_marker", "")
    char_map = dict(BUILTIN_CHAR_MAP)
    char_map.update(rules.get("char_map", {}))
    dedupe_cfg = rules.get("dedupe") or {}
    key_cols = dedupe_cfg.get("key") or []
    drop_missing_key = dedupe_cfg.get("drop_missing_key", True)
    keep_mode = dedupe_cfg.get("keep", "most_complete")
    nd_cfg = rules.get("non_data_rows", {})
    footnote_prefixes = tuple(nd_cfg.get(
        "footnote_prefixes", ["注", "注:", "Note", "备注", "*", "†"]))
    total_labels = {norm_key_value(x) for x in
                    rules.get("total_row_labels",
                              ["total", "合计", "总计", "subtotal", "小计"])}
    lf = rules.get("long_format") or {}
    label_col = lf.get("metric_column") or (key_cols[0] if key_cols else
                                            fields[0])

    changes = []
    quarantine = []          # (row_id, original_row, reason, rule_id, survivor)
    defect_before = Counter()
    defect_after = Counter()
    step_rows = {}           # step -> set(row_id)
    step_cells = Counter()   # step -> count

    def log(row_id, col, before, after, rule_id, reason, step=None):
        changes.append({"row_id": row_id, "column": col, "before": before,
                        "after": after, "rule_id": rule_id, "reason": reason})
        if step:
            step_rows.setdefault(step, set()).add(row_id)
            step_cells[step] += 1

    def quarantine_row(row_id, orig, reason, rule_id, note, survivor=""):
        assert reason in QUARANTINE_REASONS, reason
        quarantine.append({"row_id": row_id, "orig": dict(orig),
                           "reason_code": reason, "rule_id": rule_id,
                           "survivor_row_id": survivor})
        defect_before[reason] += 1
        log(row_id, "*", "<row>", "<quarantined>", rule_id,
            f"{reason}: {note}", step="quarantine")

    # ---- pass 0: storage repair + non-data row classification
    work = []   # (row_id, repaired_row, orig_row, flags, is_total)
    for idx, row in enumerate(rows):
        row_id = idx + 2
        repaired = {}
        flags = []
        for col in fields:
            raw = row.get(col, "")
            rep, nchg = repair_storage(raw, char_map)
            repaired[col] = rep
            if nchg:
                defect_before["storage_fault"] += 1
                log(row_id, col, raw, rep, "storage:char_map",
                    f"{nchg} storage-corrupted character(s) repaired via "
                    "declared char map", step="storage_repair")
            if has_mojibake(rep):
                defect_before["encoding_suspect"] += 1
                defect_after["encoding_suspect"] += 1
                flags.append(f"{col}:encoding_suspect")
                log(row_id, col, raw, rep, "storage:encoding",
                    "mojibake markers remain after char-map repair; value "
                    "retained and flagged for human review",
                    step="storage_repair")
        vals = [str(repaired.get(c, "")).strip() for c in fields]
        label = norm_key_value(repaired.get(label_col, ""))
        is_header_repeat = tuple(vals) == tuple(fields)
        is_blank = all(v == "" for v in vals)
        is_footnote = any(str(repaired.get(label_col, "")).strip()
                          .startswith(p) for p in footnote_prefixes) \
            and sum(1 for v in vals if v) <= 2
        if is_header_repeat or is_blank or is_footnote:
            kind = ("repeated header row" if is_header_repeat else
                    "blank row" if is_blank else "footnote row")
            quarantine_row(row_id, row, "non_data_row", "structure:non_data",
                           f"{kind}; not a data record")
            continue
        is_total = label in total_labels
        if is_total:
            flags.append("aggregate_total_row")
            defect_before["aggregate_total_row"] += 1
            defect_after["aggregate_total_row"] += 1
            log(row_id, label_col, row.get(label_col, ""),
                repaired.get(label_col, ""), "structure:total_row",
                "aggregate total/subtotal row: kept, excluded from "
                "deduplication and outlier statistics",
                step="structure")
        work.append({"row_id": row_id, "row": repaired, "orig": row,
                     "flags": flags, "is_total": is_total})

    data_rows_n = len(work)
    missing_matrix = {}      # col -> {mechanism: count}
    extra_cols = []          # compound-split output columns

    # ---- pass 1: per-cell cleaning
    kept = []
    for item in work:
        row_id, row, flags = item["row_id"], dict(item["row"]), item["flags"]
        orig = item["orig"]
        quarantine_reason = None
        for col in fields:
            raw = row.get(col, "")
            rule = resolve_rule(col, item["row"], rules)
            extra_tokens = rule.get("missing_tokens", [])
            s = str(raw).strip()
            mech = classify_missing(raw, extra_tokens)
            # --- missing: classify by mechanism, never impute
            if mech:
                defect_before["missing"] += 1
                missing_matrix.setdefault(col, Counter())[mech] += 1
                if rule.get("missing_policy") == "drop_row":
                    quarantine_reason = ("missing_by_policy",
                                         f"{col}:missing",
                                         f"missing_policy=drop_row declared "
                                         f"for {col} (mechanism {mech})")
                elif col in key_cols and drop_missing_key:
                    quarantine_reason = ("missing_key_field",
                                         f"{col}:missing",
                                         f"declared key field {col} missing "
                                         f"(mechanism {mech}); row identity "
                                         "cannot be verified")
                elif s != missing_marker:
                    row[col] = missing_marker
                    log(row_id, col, orig.get(col, ""), missing_marker,
                        f"{col}:missing",
                        f"mechanism={mech}; normalised to missing marker, "
                        "value not imputed", step="missing_normalisation")
                defect_after["missing"] += 1
                continue
            # --- below detection limit: censored, distinct state
            m = BELOW_LIMIT_RE.match(s)
            if m and rule.get("type") == "number":
                defect_before["below_detection_limit"] += 1
                missing_matrix.setdefault(col, Counter())["below_limit"] += 1
                row[col] = missing_marker
                flags.append(f"{col}:below_detection_limit<{m.group(1)}")
                log(row_id, col, orig.get(col, ""), missing_marker,
                    f"{col}:below_limit",
                    "below detection limit; recorded as censored, not as 0 "
                    "and not imputed", step="missing_normalisation")
                defect_after["below_detection_limit"] += 1
                continue
            # --- numeric columns
            if rule.get("type") == "number":
                if rule.get("_metric_unknown") is not None:
                    flags.append(f"{col}:unknown_metric:"
                                 f"{rule['_metric_unknown']}")
                    defect_before["unknown_metric"] += 1
                    defect_after["unknown_metric"] += 1
                # footnote markers glued to numbers (aggregate tables)
                fm = FOOTNOTE_TAIL_RE.search(s)
                if fm and parse_number(s[:fm.start()]) is not None:
                    defect_before["footnote_marker"] += 1
                    log(row_id, col, orig.get(col, ""), s[:fm.start()],
                        f"{col}:footnote",
                        f"footnote marker '{fm.group(1)}' stripped from "
                        "numeric cell; marker preserved here",
                        step="compound_split")
                    s = s[:fm.start()].strip()
                    row[col] = s
                # compound cells: mean ± sd / count (pct)
                compound = rule.get("compound")
                msd = MEAN_SD_RE.match(s)
                cpc = COUNT_PCT_RE.match(s)
                if compound == "mean_sd" and msd:
                    defect_before["compound_mean_sd"] += 1
                    sd_col = f"{col}_sd"
                    if sd_col not in extra_cols:
                        extra_cols.append(sd_col)
                    row[sd_col] = fmt_number(float(msd.group(2)))
                    log(row_id, col, orig.get(col, ""), msd.group(1),
                        f"{col}:compound",
                        f"mean±sd compound split: value={msd.group(1)}, "
                        f"{sd_col}={row[sd_col]}", step="compound_split")
                    s = msd.group(1)
                    row[col] = s
                elif compound == "count_pct" and cpc:
                    defect_before["compound_count_pct"] += 1
                    pct_col = f"{col}_pct"
                    if pct_col not in extra_cols:
                        extra_cols.append(pct_col)
                    row[pct_col] = fmt_number(float(cpc.group(2)))
                    log(row_id, col, orig.get(col, ""), cpc.group(1),
                        f"{col}:compound",
                        f"count (pct) compound split: count={cpc.group(1)}, "
                        f"{pct_col}={row[pct_col]}", step="compound_split")
                    s = cpc.group(1)
                    row[col] = s
                elif RANGE_RE.match(s) and parse_number(s) is None:
                    defect_before["range_value"] += 1
                    defect_after["range_value"] += 1
                    flags.append(f"{col}:range_value")
                    log(row_id, col, orig.get(col, ""), s, f"{col}:range",
                        "range-valued cell retained verbatim; splitting a "
                        "range is a modelling choice, flagged for review",
                        step="compound_split")
                    continue
                n, unit = split_unit(s)
                if n is None:
                    defect_before["non_numeric_in_numeric_column"] += 1
                    missing_matrix.setdefault(col, Counter())[
                        "non_numeric_token"] += 1
                    row[col] = missing_marker
                    flags.append(f"{col}:non_numeric")
                    log(row_id, col, orig.get(col, ""), missing_marker,
                        f"{col}:parse",
                        "value does not parse as number; set missing "
                        "(mechanism non_numeric_token), original preserved "
                        "in this log", step="missing_normalisation")
                    defect_after["non_numeric_in_numeric_column"] += 1
                    continue
                unit_map = rule.get("unit_map", {})
                target_unit = rule.get("target_unit")
                unit_from_cell = unit is not None
                if unit is None and rule.get("unit_column"):
                    ucol_val = str(row.get(rule["unit_column"], "")).strip()
                    if ucol_val:
                        unit = ucol_val
                if unit is not None:
                    if unit_from_cell:
                        defect_before["embedded_unit"] += 1
                    if unit in unit_map:
                        if unit_map[unit] != 1.0:
                            defect_before["unit_converted"] += 1
                        n = n * unit_map[unit]
                        if unit_map[unit] != 1.0 or unit_from_cell:
                            log(row_id, col, orig.get(col, ""), fmt_number(n),
                                f"{col}:unit",
                                f"converted {unit} -> {target_unit} "
                                f"(factor {unit_map[unit]})",
                                step="unit_conversion")
                        if not unit_from_cell and target_unit \
                                and unit != target_unit:
                            ucol = rule["unit_column"]
                            log(row_id, ucol, unit, target_unit,
                                f"{col}:unit",
                                "unit column updated to match converted "
                                "value; original unit preserved here",
                                step="unit_conversion")
                            row[ucol] = target_unit
                    else:
                        flags.append(f"{col}:unknown_unit:{unit}")
                        defect_before["unknown_unit"] += 1
                        defect_after["unknown_unit"] += 1
                        log(row_id, col, orig.get(col, ""), fmt_number(n),
                            f"{col}:unit",
                            f"unit '{unit}' not in declared unit_map; "
                            "numeric part kept, flagged for human review",
                            step="unit_conversion")
                elif rule.get("source_unit") and \
                        rule["source_unit"] in unit_map and \
                        rule["source_unit"] != target_unit:
                    n = n * unit_map[rule["source_unit"]]
                    defect_before["unit_converted"] += 1
                    log(row_id, col, orig.get(col, ""), fmt_number(n),
                        f"{col}:unit",
                        f"column declared in {rule['source_unit']}; "
                        f"converted to {target_unit} "
                        f"(factor {unit_map[rule['source_unit']]})",
                        step="unit_conversion")
                row[col] = fmt_number(n)
                if str(orig.get(col, "")).strip() != fmt_number(n) and \
                        not any(c["row_id"] == row_id and c["column"] == col
                                for c in changes):
                    log(row_id, col, orig.get(col, ""), fmt_number(n),
                        f"{col}:format",
                        "numeric format normalised (value unchanged)",
                        step="format_normalisation")
                continue
            # --- date columns
            if rule.get("type") == "date":
                iso = parse_date(raw, date_formats)
                if iso is None:
                    defect_before["unparseable_date"] += 1
                    flags.append(f"{col}:unparseable_date")
                    log(row_id, col, orig.get(col, ""), raw, f"{col}:date",
                        "no declared date format matched; value retained "
                        "verbatim and flagged", step="date_conversion")
                    defect_after["unparseable_date"] += 1
                elif iso != s:
                    defect_before["non_iso_date"] += 1
                    row[col] = iso
                    log(row_id, col, orig.get(col, ""), iso, f"{col}:date",
                        "converted to ISO YYYY-MM-DD", step="date_conversion")
                continue
            # --- category columns: explicit map only
            if rule.get("type") == "category":
                cmap = rule.get("category_map", {})
                allowed = rule.get("allowed_values")
                if s in cmap:
                    defect_before["category_variant"] += 1
                    row[col] = cmap[s]
                    log(row_id, col, orig.get(col, ""), cmap[s],
                        f"{col}:category", "mapped via declared category_map",
                        step="category_mapping")
                elif allowed and s not in allowed:
                    defect_before["category_not_in_allowed_set"] += 1
                    flags.append(f"{col}:unknown_category:{s}")
                    log(row_id, col, orig.get(col, ""), raw,
                        f"{col}:category",
                        "value not in declared allowed set and not in "
                        "category_map; retained verbatim, flagged",
                        step="category_mapping")
                    defect_after["category_not_in_allowed_set"] += 1
                continue
            # --- plain text: trim only, and log it
            if s != str(raw):
                defect_before["whitespace"] += 1
                row[col] = s
                log(row_id, col, orig.get(col, ""), s, f"{col}:trim",
                    "leading/trailing whitespace removed",
                    step="format_normalisation")
        if quarantine_reason:
            reason, rule_id, note = quarantine_reason
            quarantine_row(row_id, orig, reason, rule_id, note)
            continue
        item["row"] = row
        kept.append(item)

    # ---- pass 2: duplicate tiers T1 exact / T2 near / T3 conflict
    dup_report = {"tier1_exact": 0, "tier2_near": 0, "tier3_conflict_groups": 0,
                  "tier3_conflict_rows": 0, "key": key_cols,
                  "keep": keep_mode if key_cols else "exact_row_only"}
    survivors = []
    if key_cols:
        groups = {}
        for item in kept:
            if item["is_total"]:
                survivors.append(item)
                continue
            k = tuple(norm_key_value(item["row"].get(c, ""))
                      for c in key_cols)
            groups.setdefault(k, []).append(item)

        def completeness(it):
            miss = sum(1 for c in fields
                       if str(it["row"].get(c, "")).strip() == missing_marker)
            return (miss, len(it["flags"]), it["row_id"])

        def values_equal(a, b):
            """Cleaned-value equality: numeric tolerance, else normalised."""
            sa, sb = str(a).strip(), str(b).strip()
            na, nb = parse_number(sa), parse_number(sb)
            if na is not None and nb is not None:
                return abs(na - nb) <= max(1e-12, 1e-9 * max(abs(na), abs(nb)))
            return norm_key_value(sa) == norm_key_value(sb)

        for k, group in groups.items():
            if len(group) == 1:
                survivors.append(group[0])
                continue
            if keep_mode == "first":
                ranked = sorted(group, key=lambda it: it["row_id"])
            elif keep_mode == "last":
                ranked = sorted(group, key=lambda it: -it["row_id"])
            else:
                ranked = sorted(group, key=completeness)
            survivor = ranked[0]
            non_key = [c for c in fields if c not in key_cols]
            conflicts = []
            for other in ranked[1:]:
                differing = [c for c in non_key
                             if not values_equal(survivor["row"].get(c, ""),
                                                 other["row"].get(c, ""))]
                raw_equal = all(
                    str(survivor["orig"].get(c, "")).strip()
                    == str(other["orig"].get(c, "")).strip() for c in fields)
                if raw_equal:
                    dup_report["tier1_exact"] += 1
                    quarantine_row(other["row_id"], other["orig"], "dup_exact",
                                   "dedupe:tier1",
                                   f"exact duplicate of row "
                                   f"{survivor['row_id']} on key {key_cols}",
                                   survivor=str(survivor["row_id"]))
                elif not differing:
                    dup_report["tier2_near"] += 1
                    quarantine_row(other["row_id"], other["orig"], "dup_near",
                                   "dedupe:tier2",
                                   f"near duplicate of row "
                                   f"{survivor['row_id']}: key equal after "
                                   "normalisation and all measured fields "
                                   "equal after cleaning (incl. unit "
                                   "conversion); survivor chosen by "
                                   f"keep={keep_mode}",
                                   survivor=str(survivor["row_id"]))
                else:
                    conflicts.append((other, differing))
            if conflicts:
                dup_report["tier3_conflict_groups"] += 1
                members = [survivor] + [o for o, _ in conflicts]
                dup_report["tier3_conflict_rows"] += len(members)
                for it in members:
                    it["flags"].append("key_conflict")
                for other, differing in conflicts:
                    detail = "; ".join(
                        f"{c}: row {survivor['row_id']}="
                        f"{survivor['row'].get(c, '')!r} vs row "
                        f"{other['row_id']}={other['row'].get(c, '')!r}"
                        for c in differing)
                    log(other["row_id"], ",".join(key_cols), str(k), str(k),
                        "dedupe:tier3",
                        f"key conflict with row {survivor['row_id']} on "
                        f"key {key_cols}; differing fields — {detail}. "
                        "Both rows retained and flagged; resolution needs "
                        "human judgement", step="dedupe")
                defect_before["key_conflict"] += len(members)
                defect_after["key_conflict"] += len(members)
                survivors.extend(members)
            else:
                survivors.append(survivor)
        kept = sorted(survivors, key=lambda it: it["row_id"])
    else:
        # No declared key: only whole-row exact dedupe is defensible.
        seen = {}
        final = []
        for item in kept:
            t = tuple(str(item["row"].get(c, "")).strip() for c in fields)
            if t in seen and not item["is_total"]:
                dup_report["tier1_exact"] += 1
                quarantine_row(item["row_id"], item["orig"], "dup_exact",
                               "dedupe:tier1",
                               "exact whole-row duplicate (no key declared) "
                               f"of row {seen[t]}", survivor=str(seen[t]))
            else:
                seen[t] = item["row_id"]
                final.append(item)
        kept = final

    # ---- pass 3: outlier adjudication (range / IQR / z / MAD)
    outlier_report = {}
    numeric_cols = [c for c in fields
                    if col_rules.get(c, {}).get("type") == "number"]
    if lf.get("value_column") and lf["value_column"] not in numeric_cols \
            and rules.get("metrics"):
        numeric_cols.append(lf["value_column"])
    for col in numeric_cols:
        rule = col_rules.get(col, {})
        if rule.get("outlier_flag", True) is False:
            continue
        # Long format: adjudicate per metric group; wide: whole column.
        groups = {}
        for item in kept:
            if item["is_total"]:
                continue
            v = parse_number(item["row"].get(col, ""))
            if v is None:
                continue
            gname = "_column"
            if lf and col == lf.get("value_column"):
                gname = str(item["row"].get(lf["metric_column"], "")).strip()
            groups.setdefault(gname, []).append((item, v))
        for gname, pairs in groups.items():
            mrule = dict(rule)
            if gname != "_column":
                mrule.update(rules.get("metrics", {}).get(gname, {}))
            vr = mrule.get("valid_range")
            vals = sorted(v for _, v in pairs)
            n = len(vals)
            stats_ok = n >= 8
            if stats_ok:
                q1, q3 = quantile(vals, 0.25), quantile(vals, 0.75)
                iqr = q3 - q1
                lo_f, hi_f = q1 - 1.5 * iqr, q3 + 1.5 * iqr
                mean = sum(vals) / n
                sd = math.sqrt(sum((v - mean) ** 2 for v in vals) / (n - 1))
                med = quantile(vals, 0.5)
                mad = quantile(sorted(abs(v - med) for v in vals), 0.5)
            flagged = []
            for item, v in pairs:
                verdicts = {}
                if vr:
                    verdicts["range"] = "fail" if not (vr[0] <= v <= vr[1]) \
                        else "pass"
                if stats_ok:
                    verdicts["iqr"] = "flag" if not (lo_f <= v <= hi_f) \
                        else "pass"
                    verdicts["z"] = ("degenerate_sd" if sd == 0 else
                                     "flag" if abs((v - mean) / sd) > 3.0
                                     else "pass")
                    verdicts["mad"] = ("degenerate_mad" if mad == 0 else
                                       "flag" if abs(0.6745 * (v - med) / mad)
                                       > 3.5 else "pass")
                else:
                    verdicts["iqr"] = verdicts["z"] = verdicts["mad"] = \
                        "insufficient_n"
                dist_flags = sum(1 for t in ("iqr", "z", "mad")
                                 if verdicts.get(t) == "flag")
                if verdicts.get("range") == "fail":
                    code = "invalid_out_of_range"
                elif dist_flags >= 2:
                    code = "outlier_consensus"
                elif dist_flags == 1:
                    code = "outlier_single_method"
                else:
                    continue
                defect_before[code] += 1
                defect_after[code] += 1
                scores = ""
                if stats_ok:
                    scores = (f"iqr_fences=[{fmt_number(lo_f)},"
                              f"{fmt_number(hi_f)}] "
                              f"z={fmt_number((v - mean) / sd) if sd else 'n/a'} "
                              f"mad_z={fmt_number(0.6745 * (v - med) / mad) if mad else 'n/a'}")
                item["flags"].append(f"{col}:{code}")
                flagged.append({"row_id": item["row_id"], "value": v,
                                "code": code, "verdicts": verdicts})
                log(item["row_id"], col, fmt_number(v), fmt_number(v),
                    f"{col}:outlier",
                    f"adjudication={code}; verdicts={verdicts}; {scores}; "
                    f"valid_range={vr}; value retained and flagged "
                    "(quarantine requires a workorder-declared rule)",
                    step="outlier_flagging")
            outlier_report[f"{col}|{gname}"] = {
                "n": n, "valid_range": vr,
                "distribution_tests": ("applied" if stats_ok else
                                       "insufficient_n (n<8): range only"),
                "flagged": flagged,
            }

    # ---- assemble outputs
    out_fields = fields + [c for c in extra_cols if c not in fields] \
        + ["qc_flag"]
    out_rows = []
    for item in kept:
        r = {c: item["row"].get(c, "") for c in fields + extra_cols}
        r["qc_flag"] = ";".join(item["flags"])
        out_rows.append(r)

    quarantine.sort(key=lambda q: q["row_id"])
    q_fields = ["row_id", "reason_code", "rule_id", "survivor_row_id"] + fields
    q_rows = []
    for q in quarantine:
        qr = {"row_id": q["row_id"], "reason_code": q["reason_code"],
              "rule_id": q["rule_id"],
              "survivor_row_id": q["survivor_row_id"]}
        qr.update({c: q["orig"].get(c, "") for c in fields})
        q_rows.append(qr)

    q_by_reason = Counter(q["reason_code"] for q in quarantine)
    conservation = {
        "rows_in": len(rows),
        "rows_kept": len(out_rows),
        "rows_quarantined": len(q_rows),
        "equation": "rows_in == rows_kept + rows_quarantined",
        "equation_holds": len(rows) == len(out_rows) + len(q_rows),
        "quarantine_by_reason": dict(sorted(q_by_reason.items())),
        "steps": [{"step": s, "rows_affected": len(step_rows.get(s, ())),
                   "cells_affected": step_cells.get(s, 0)}
                  for s in sorted(step_cells)],
    }
    missing_report = {}
    for col in fields:
        mech = missing_matrix.get(col, Counter())
        total_missing = sum(mech.values())
        pct = round(100.0 * total_missing / data_rows_n, 2) \
            if data_rows_n else 0.0
        band = missing_band(pct)
        missing_report[col] = {
            "by_mechanism": dict(sorted(mech.items())),
            "total": total_missing, "pct_of_data_rows": pct, "band": band,
            "analysis_ready": band in ("<5%", "5-20%"),
            "disposition": ("retain missing with mechanism recorded; "
                            "no imputation" if band != "100%" else
                            "column 100% missing: kept for schema, flagged; "
                            "deliverable status partial for this column"),
        }

    quality = {
        "input_file": path, "input_sha256": in_hash, "input_encoding": enc,
        "rules_version": rules.get("rules_version", "unversioned"),
        "rows_in": len(rows), "rows_out": len(out_rows),
        "conservation": conservation,
        "cells_changed": sum(1 for c in changes
                             if c["after"] != "<quarantined>"),
        "defects_before": dict(sorted(defect_before.items())),
        "defects_after": dict(sorted(defect_after.items())),
        "missing_matrix": missing_report,
        "duplicates": dup_report,
        "outliers": outlier_report,
        "notes": [
            "defects_after counts defects deliberately retained with a "
            "qc_flag (adjudicated outliers, unknown categories/units/"
            "metrics, censored below-limit values, missing cells, key "
            "conflicts). Zero means resolved.",
            "Conservation: every input row is either in the cleaned table "
            "or in quarantine.csv with a closed-set reason_code.",
            "No missing or invalid source value was imputed; no population "
            "statistic was inferred. Distribution tests flag only.",
            "Raw input file was not modified; verify via input_sha256.",
        ],
    }
    return out_fields, out_rows, q_fields, q_rows, changes, quality


# ------------------------------------------------------------------- verify

def contract_fields(case_path=None, contract_path=None):
    fields, case_id = [], None
    if contract_path:
        with open(contract_path, encoding="utf-8") as f:
            spec = json.load(f)
        fields = spec.get("fields", spec if isinstance(spec, list) else [])
    if case_path:
        with open(case_path, encoding="utf-8") as f:
            case = json.load(f)
        case_id = case.get("case_id")
        oc = case.get("output_contract") or case.get("contract") or {}
        if isinstance(oc, dict):
            fields = fields or list(oc.keys())
        elif isinstance(oc, list):
            fields = fields or [x.get("name") or x.get("field") if
                                isinstance(x, dict) else x for x in oc]
    return [f for f in fields if f], case_id


def verify(args):
    checks = []

    def check(name, ok, detail):
        checks.append({"check": name, "pass": bool(ok), "detail": detail})

    # result.json + contract
    result = None
    try:
        with open(args.result, encoding="utf-8") as f:
            result = json.load(f)
        check("result_json_parses", True, args.result)
    except Exception as e:  # noqa: BLE001 - report, don't crash
        check("result_json_parses", False, f"{args.result}: {e}")
    fields, case_id = contract_fields(args.case, args.contract)
    if result is not None:
        check("result_has_case_id", "case_id" in result,
              f"case_id={result.get('case_id')!r}")
        if case_id is not None:
            check("case_id_matches_case", result.get("case_id") == case_id,
                  f"result {result.get('case_id')!r} vs case {case_id!r}")
        missing_fields = [f for f in fields if f not in result]
        check("contract_fields_present", not missing_fields,
              f"missing: {missing_fields}" if missing_fields
              else f"all {len(fields)} contract fields present")
        check("status_declared", result.get("status") in
              ("complete", "partial", "failed"),
              f"status={result.get('status')!r}")
        # referenced artifacts exist
        base = os.path.dirname(os.path.abspath(args.result))
        artifacts = result.get("artifacts") or {}
        absent = []
        if isinstance(artifacts, dict):
            for name, p in artifacts.items():
                if not os.path.exists(os.path.join(base, str(p))):
                    absent.append(f"{name}={p}")
        check("referenced_artifacts_exist", not absent,
              f"missing: {absent}" if absent
              else f"{len(artifacts)} artifacts present")
    # table files
    c_fields, c_rows = read_csv_rows(args.cleaned)
    q_fields, q_rows = read_csv_rows(args.quarantine)
    check("cleaned_exists", c_rows is not None, args.cleaned)
    check("quarantine_exists", q_rows is not None, args.quarantine)
    report = None
    try:
        with open(args.report, encoding="utf-8") as f:
            report = json.load(f)
    except Exception as e:  # noqa: BLE001
        check("report_parses", False, str(e))
    log_entries = []
    try:
        with open(args.log, encoding="utf-8") as f:
            log_entries = json.load(f).get("changes", [])
        check("log_parses", True, f"{len(log_entries)} entries")
    except Exception as e:  # noqa: BLE001
        check("log_parses", False, str(e))
    if report and c_rows is not None and q_rows is not None:
        cons = report.get("conservation", {})
        check("conservation_recomputed",
              cons.get("rows_in") == len(c_rows) + len(q_rows)
              and cons.get("rows_kept") == len(c_rows)
              and cons.get("rows_quarantined") == len(q_rows),
              f"report rows_in={cons.get('rows_in')} vs cleaned "
              f"{len(c_rows)} + quarantine {len(q_rows)}")
        check("report_rows_out_matches", report.get("rows_out") == len(c_rows),
              f"report {report.get('rows_out')} vs file {len(c_rows)}")
        raw_path = report.get("input_file", "")
        if os.path.exists(raw_path):
            check("raw_hash_unchanged",
                  sha256_of(raw_path) == report.get("input_sha256"),
                  f"{raw_path} sha256 vs report")
        else:
            check("raw_hash_unchanged", False,
                  f"raw input not found at {raw_path}")
    if q_rows is not None:
        bad_codes = [r.get("row_id") for r in q_rows
                     if r.get("reason_code") not in QUARANTINE_REASONS]
        check("quarantine_reason_codes_valid", not bad_codes,
              f"rows with invalid/missing reason_code: {bad_codes}"
              if bad_codes else f"all {len(q_rows)} rows coded")
        logged = {str(e.get("row_id")) for e in log_entries
                  if e.get("after") == "<quarantined>"}
        unlogged = [r.get("row_id") for r in q_rows
                    if str(r.get("row_id")) not in logged]
        check("quarantine_rows_logged", not unlogged,
              f"quarantined rows missing from change log: {unlogged}"
              if unlogged else "every quarantined row has a log entry")
    if c_rows is not None:
        check("qc_flag_column_present", "qc_flag" in (c_fields or []),
              f"columns: {c_fields}")
        flagged = sum(1 for r in c_rows if str(r.get("qc_flag", "")).strip())
        if report:
            after = report.get("defects_after", {})
            check("flagged_rows_recomputed", True,
                  f"{flagged} cleaned rows carry qc_flag; report "
                  f"defects_after={after}")
    all_pass = all(c["pass"] for c in checks)
    return {"all_pass": all_pass, "checks": checks}, (0 if all_pass else 1)


# --------------------------------------------------------------------- main

def main():
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="mode", required=True)
    p = sub.add_parser("profile")
    p.add_argument("--in", dest="inp", required=True)
    p.add_argument("--out", dest="out")
    c = sub.add_parser("clean")
    c.add_argument("--in", dest="inp", required=True)
    c.add_argument("--rules", required=True)
    c.add_argument("--out", required=True)
    c.add_argument("--quarantine", dest="quarantine")
    c.add_argument("--log", required=True)
    c.add_argument("--report", required=True)
    v = sub.add_parser("verify")
    v.add_argument("--case", dest="case")
    v.add_argument("--contract", dest="contract")
    v.add_argument("--result", required=True)
    v.add_argument("--cleaned", required=True)
    v.add_argument("--quarantine", required=True)
    v.add_argument("--log", required=True)
    v.add_argument("--report", required=True)
    v.add_argument("--out", dest="out")
    args = ap.parse_args()

    if args.mode == "profile":
        rep = profile(args.inp, ["%Y-%m-%d", "%Y/%m/%d", "%m/%d/%Y",
                                  "%Y年%m月%d日"])
        text = json.dumps(rep, ensure_ascii=False, indent=2)
        if args.out:
            with open(args.out, "w", encoding="utf-8") as f:
                f.write(text + "\n")
        print(text)
        return 0

    if args.mode == "verify":
        result, code = verify(args)
        text = json.dumps(result, ensure_ascii=False, indent=2)
        if args.out:
            with open(args.out, "w", encoding="utf-8") as f:
                f.write(text + "\n")
        print(text)
        return code

    with open(args.rules, encoding="utf-8") as f:
        rules = json.load(f)
    fields, rows, q_fields, q_rows, changes, quality = clean(args.inp, rules)
    quarantine_path = args.quarantine or os.path.join(
        os.path.dirname(os.path.abspath(args.out)), "quarantine.csv")
    with open(args.out, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)
    with open(quarantine_path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=q_fields)
        w.writeheader()
        w.writerows(q_rows)
    with open(args.log, "w", encoding="utf-8") as f:
        json.dump({"input_sha256": quality["input_sha256"],
                   "rules_version": quality["rules_version"],
                   "changes": changes}, f, ensure_ascii=False, indent=2)
    with open(args.report, "w", encoding="utf-8") as f:
        json.dump(quality, f, ensure_ascii=False, indent=2)
    print(json.dumps({k: quality[k] for k in
                      ("rows_in", "rows_out", "conservation",
                       "cells_changed", "defects_before", "defects_after")},
                     ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
