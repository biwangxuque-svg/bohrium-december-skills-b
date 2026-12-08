#!/usr/bin/env python3
"""Checkpointed multi-step data-analysis pipeline runner (stdlib only).

Executes a plan JSON step by step. Every step declares its operation and
its acceptance checks; the runner verifies each step's output before the
next step starts. A failed check halts the pipeline at that checkpoint
with a diagnosis — it never silently continues. Partial artifacts from
completed steps are always preserved, and a provisional result file is
updated after every step, so a mid-pipeline failure still leaves an
honest partial deliverable.

Usage:
    python3 pipeline_runner.py --plan plan.json --out out_dir

Plan format:
{
  "plan_id": "lab-dose-response",
  "case_id": "sample-case",
  "steps": [
    {"id": "s1_load", "op": "load_csv", "as": "raw",
     "params": {"path": "lab_measurements.csv"},
     "checks": [{"type": "row_count_min", "value": 1},
                {"type": "columns_present", "columns": ["sample_id", "response"]}]},
    {"id": "s2_filter", "op": "filter", "input": "raw", "as": "clean",
     "params": {"column": "response", "operator": "not_missing"},
     "checks": [{"type": "row_count_min", "value": 1},
                {"type": "no_missing", "column": "response"}]},
    {"id": "s3_describe", "op": "describe", "input": "clean",
     "params": {"columns": ["dose", "response"]},
     "checks": [{"type": "columns_present", "columns": ["dose"]}]},
    {"id": "s4_agg", "op": "group_agg", "input": "clean", "as": "by_group",
     "params": {"group_by": "group",
                "aggregations": {"response": ["count", "mean", "min", "max"]}},
     "checks": [{"type": "row_count_min", "value": 2}]},
    {"id": "s5_corr", "op": "correlate", "input": "clean",
     "params": {"x": "dose", "y": "response"}, "checks": []},
    {"id": "s6_save", "op": "save", "input": "by_group",
     "params": {"path": "by_group.csv", "format": "csv"}, "checks": []}
  ]
}

Built-in operations: load_csv, filter, group_agg, describe, correlate, save.
Check types: row_count_min, row_count_max, row_count_exact, columns_present,
no_missing, value_range, unique_key, nonempty.

Outputs (in --out dir):
  run_log.json        every step: status, checks passed/failed, timings
  checkpoints/        one JSON per completed step (the checkpoint record)
  artifacts/          step outputs (tables as CSV, summaries as JSON)
  lineage.json        each artifact -> producing step + input data version
  result.json         provisional after each step; final status at the end

Exit codes: 0 = pipeline complete; 2 = halted at a checkpoint (diagnosis
in run_log.json and result.json); 1 = plan/IO error before execution.
"""

import argparse
import csv
import hashlib
import json
import math
import os
import sys
import time

MISSING_TOKENS = {"", "na", "n/a", "null", "none", "nan", "-999", "未检测"}


def is_missing(v):
    if v is None:
        return True
    if isinstance(v, float) and math.isnan(v):
        return True
    return str(v).strip().lower() in MISSING_TOKENS


def to_float(v):
    try:
        return float(str(v).strip())
    except (ValueError, TypeError):
        return None


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def table_version(rows):
    """Content hash of a table (canonical JSON) — the data version stamp."""
    canon = json.dumps(rows, ensure_ascii=False, sort_keys=True, default=str)
    return hashlib.sha256(canon.encode("utf-8")).hexdigest()[:16]


def columns_of(rows):
    cols = []
    for r in rows:
        for k in r.keys():
            if k not in cols:
                cols.append(k)
    return cols


# ---------------------------------------------------------------- operations

def op_load_csv(params, state, ctx):
    path = params["path"]
    if not os.path.isabs(path):
        path = os.path.join(ctx["plan_dir"], path)
    rows = []
    with open(path, newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        for row in reader:
            rows.append(dict(row))
    ctx["input_files"].append(
        {"path": path, "sha256": sha256_file(path), "rows": len(rows)}
    )
    return rows, {"source": path, "rows_loaded": len(rows)}


FILTER_OPS = {
    "eq": lambda v, t: str(v) == str(t),
    "ne": lambda v, t: str(v) != str(t),
    "gt": lambda v, t: (to_float(v) is not None and to_float(v) > float(t)),
    "ge": lambda v, t: (to_float(v) is not None and to_float(v) >= float(t)),
    "lt": lambda v, t: (to_float(v) is not None and to_float(v) < float(t)),
    "le": lambda v, t: (to_float(v) is not None and to_float(v) <= float(t)),
    "not_missing": lambda v, t: not is_missing(v),
    "is_missing": lambda v, t: is_missing(v),
    "in": lambda v, t: str(v) in [str(x) for x in t],
}


def op_filter(params, state, ctx):
    rows = state[params["_input"]]
    col, oper = params["column"], params["operator"]
    target = params.get("value")
    if oper not in FILTER_OPS:
        raise ValueError(f"unknown filter operator: {oper}")
    fn = FILTER_OPS[oper]
    kept = [r for r in rows if fn(r.get(col), target)]
    return kept, {
        "rows_in": len(rows),
        "rows_kept": len(kept),
        "rows_dropped": len(rows) - len(kept),
        "rule": f"{col} {oper} {target!r}",
    }


AGG_FUNCS = {
    "count": lambda vals: len(vals),
    "mean": lambda vals: sum(vals) / len(vals) if vals else None,
    "sum": lambda vals: sum(vals),
    "min": lambda vals: min(vals) if vals else None,
    "max": lambda vals: max(vals) if vals else None,
}


def op_group_agg(params, state, ctx):
    rows = state[params["_input"]]
    group_by = params["group_by"]
    aggs = params["aggregations"]
    groups = {}
    for r in rows:
        groups.setdefault(str(r.get(group_by)), []).append(r)
    out = []
    for g in sorted(groups):
        rec = {group_by: g}
        for col, funcs in aggs.items():
            vals = [to_float(r.get(col)) for r in groups[g]]
            vals = [v for v in vals if v is not None and not is_missing(v)]
            for fn_name in funcs:
                if fn_name not in AGG_FUNCS:
                    raise ValueError(f"unknown aggregation: {fn_name}")
                v = AGG_FUNCS[fn_name](vals)
                rec[f"{col}_{fn_name}"] = round(v, 6) if isinstance(v, float) else v
        out.append(rec)
    return out, {"groups": len(out), "group_by": group_by}


def skewness(vals):
    n = len(vals)
    if n < 3:
        return None
    m = sum(vals) / n
    var = sum((v - m) ** 2 for v in vals) / n
    if var == 0:
        return 0.0
    return (sum((v - m) ** 3 for v in vals) / n) / (var ** 1.5)


def op_describe(params, state, ctx):
    rows = state[params["_input"]]
    summary = {}
    for col in params["columns"]:
        vals = [to_float(r.get(col)) for r in rows]
        vals = [v for v in vals if v is not None]
        missing = sum(1 for r in rows if is_missing(r.get(col)))
        if not vals:
            summary[col] = {"n": 0, "missing": missing, "note": "no numeric values"}
            continue
        svals = sorted(vals)
        n = len(svals)
        mean = sum(svals) / n
        var = sum((v - mean) ** 2 for v in svals) / (n - 1) if n > 1 else 0.0
        sk = skewness(svals)
        summary[col] = {
            "n": n,
            "missing": missing,
            "mean": round(mean, 6),
            "sd": round(math.sqrt(var), 6),
            "min": svals[0],
            "median": svals[n // 2] if n % 2 else round((svals[n // 2 - 1] + svals[n // 2]) / 2, 6),
            "max": svals[-1],
            "skewness": round(sk, 4) if sk is not None else None,
        }
        # Branch decision, recorded with its reason (never applied silently).
        if sk is not None and abs(sk) > 1.0:
            ctx["decisions"].append(
                {
                    "step": params["_step_id"],
                    "column": col,
                    "observation": f"skewness {round(sk, 3)} (|skew| > 1)",
                    "decision": "report median/IQR alongside mean; consider log "
                    "transform before parametric tests",
                    "applied": False,
                    "reason": "distribution check at describe step; transform "
                    "choice needs task-level confirmation",
                }
            )
    return summary, {"columns_described": list(summary.keys())}


def op_correlate(params, state, ctx):
    rows = state[params["_input"]]
    xcol, ycol = params["x"], params["y"]
    pairs = []
    for r in rows:
        x, y = to_float(r.get(xcol)), to_float(r.get(ycol))
        if x is not None and y is not None:
            pairs.append((x, y))
    n = len(pairs)
    if n < 3:
        return {"x": xcol, "y": ycol, "n_pairs": n, "pearson_r": None,
                "note": "fewer than 3 complete pairs; correlation not computed"}, {}
    mx = sum(p[0] for p in pairs) / n
    my = sum(p[1] for p in pairs) / n
    sxy = sum((p[0] - mx) * (p[1] - my) for p in pairs)
    sxx = sum((p[0] - mx) ** 2 for p in pairs)
    syy = sum((p[1] - my) ** 2 for p in pairs)
    r = sxy / math.sqrt(sxx * syy) if sxx > 0 and syy > 0 else None
    return {
        "x": xcol, "y": ycol, "n_pairs": n,
        "pearson_r": round(r, 6) if r is not None else None,
        "method": "Pearson product-moment on complete pairs",
    }, {}


def op_save(params, state, ctx):
    rows = state[params["_input"]]
    fmt = params.get("format", "csv")
    dest = os.path.join(ctx["out_dir"], "artifacts", params["path"])
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    if fmt == "csv":
        cols = columns_of(rows)
        with open(dest, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=cols)
            w.writeheader()
            w.writerows(rows)
    elif fmt == "json":
        with open(dest, "w", encoding="utf-8") as f:
            json.dump(rows, f, ensure_ascii=False, indent=2)
    else:
        raise ValueError(f"unknown save format: {fmt}")
    return rows, {"saved_to": dest, "format": fmt, "rows": len(rows)}


OPS = {
    "load_csv": op_load_csv,
    "filter": op_filter,
    "group_agg": op_group_agg,
    "describe": op_describe,
    "correlate": op_correlate,
    "save": op_save,
}

# --------------------------------------------------------------------- checks

def run_check(check, rows):
    """Return (passed, observed, expected, diagnosis)."""
    t = check["type"]
    cols = columns_of(rows)
    if t == "row_count_min":
        return len(rows) >= check["value"], len(rows), f">= {check['value']}", ""
    if t == "row_count_max":
        return len(rows) <= check["value"], len(rows), f"<= {check['value']}", ""
    if t == "row_count_exact":
        return len(rows) == check["value"], len(rows), f"== {check['value']}", ""
    if t == "nonempty":
        return len(rows) > 0, len(rows), "> 0 rows", ""
    if t == "columns_present":
        missing = [c for c in check["columns"] if c not in cols]
        diag = ""
        if missing:
            diag = (f"column(s) {missing} not in table; actual columns: {cols}. "
                    "Likely a field-name mismatch with the data dictionary — "
                    "fix the plan/dictionary mapping, do not guess a substitute.")
        return not missing, cols, f"contains {check['columns']}", diag
    if t == "no_missing":
        col = check["column"]
        n = sum(1 for r in rows if is_missing(r.get(col)))
        return n == 0, n, f"0 missing in {col}", (
            f"{n} missing value(s) remain in {col} after filtering" if n else "")
    if t == "value_range":
        col = check["column"]
        vals = [to_float(r.get(col)) for r in rows]
        vals = [v for v in vals if v is not None]
        bad = [v for v in vals if v < check["min"] or v > check["max"]]
        return not bad, {"min_seen": min(vals) if vals else None,
                         "max_seen": max(vals) if vals else None,
                         "out_of_range": len(bad)}, \
            f"all in [{check['min']}, {check['max']}]", (
                f"{len(bad)} value(s) outside the declared range in {col}" if bad else "")
    if t == "unique_key":
        col = check["column"]
        keys = [str(r.get(col)) for r in rows]
        dup = len(keys) - len(set(keys))
        return dup == 0, {"rows": len(keys), "duplicates": dup}, f"{col} unique", (
            f"{dup} duplicate key value(s) in {col}" if dup else "")
    raise ValueError(f"unknown check type: {t}")


# --------------------------------------------------------------------- runner

def write_json(path, obj):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)


def save_table_artifact(out_dir, name, rows):
    dest = os.path.join(out_dir, "artifacts", f"{name}.csv")
    cols = columns_of(rows)
    with open(dest, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        w.writerows(rows)
    return dest


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--plan", required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    plan_path = os.path.abspath(args.plan)
    out_dir = os.path.abspath(args.out)
    os.makedirs(os.path.join(out_dir, "artifacts"), exist_ok=True)
    os.makedirs(os.path.join(out_dir, "checkpoints"), exist_ok=True)

    try:
        with open(plan_path, encoding="utf-8") as f:
            plan = json.load(f)
    except (OSError, json.JSONDecodeError) as e:
        print(f"PLAN ERROR: {e}", file=sys.stderr)
        return 1

    ctx = {
        "plan_dir": os.path.dirname(plan_path),
        "out_dir": out_dir,
        "input_files": [],
        "decisions": [],
    }
    state = {}          # name -> rows (tables only)
    versions = {}       # name -> data version hash
    lineage = {}        # artifact -> {step, input_versions, version}
    log = {
        "plan_id": plan.get("plan_id"),
        "case_id": plan.get("case_id"),
        "started_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "steps": [],
        "decisions": ctx["decisions"],
        "status": "running",
    }

    def flush(status, extra=None):
        log["status"] = status
        log["finished_at"] = time.strftime("%Y-%m-%dT%H:%M:%S%z")
        write_json(os.path.join(out_dir, "run_log.json"), log)
        write_json(os.path.join(out_dir, "lineage.json"), lineage)
        result = {
            "case_id": plan.get("case_id"),
            "plan_id": plan.get("plan_id"),
            "status": status,
            "steps_completed": [s["id"] for s in log["steps"] if s["status"] == "passed"],
            "steps_total": len(plan.get("steps", [])),
            "artifacts": sorted(lineage.keys()),
            "input_files": ctx["input_files"],
            "decisions": ctx["decisions"],
        }
        if extra:
            result.update(extra)
        write_json(os.path.join(out_dir, "result.json"), result)

    flush("partial")  # provisional result exists from the very start

    for step in plan.get("steps", []):
        sid = step["id"]
        op_name = step["op"]
        params = dict(step.get("params", {}))
        params["_step_id"] = sid
        if "input" in step:
            params["_input"] = step["input"]
        rec = {"id": sid, "op": op_name, "status": "running",
               "checks": [], "started_at": time.strftime("%Y-%m-%dT%H:%M:%S%z")}
        t0 = time.time()
        log["steps"].append(rec)
        flush("partial")

        try:
            if op_name not in OPS:
                raise ValueError(f"unknown op: {op_name}")
            if "input" in step and step["input"] not in state:
                raise ValueError(
                    f"input table '{step['input']}' not in state; "
                    f"available: {sorted(state)} — an earlier step failed or "
                    "the plan references a table that was never produced")
            output, meta = OPS[op_name](params, state, ctx)
        except Exception as e:  # op-level failure: diagnose, halt, keep partials
            rec["status"] = "failed"
            rec["error"] = f"{type(e).__name__}: {e}"
            rec["duration_s"] = round(time.time() - t0, 3)
            flush("partial", {"halted_at": sid, "error": rec["error"]})
            print(f"HALT at step {sid}: {rec['error']}")
            return 2

        rec["meta"] = meta
        is_table = isinstance(output, list)
        out_name = step.get("as")

        # Verification hooks: table outputs are checked directly; summary
        # outputs (describe/correlate) are checked against their input
        # table, so a missing column is caught at the step that needs it.
        checks_passed = True
        check_rows = output if is_table else state.get(step.get("input"), [])
        for check in step.get("checks", []):
            passed, observed, expected, diag = run_check(check, check_rows)
            rec["checks"].append({
                "type": check["type"], "passed": passed,
                "observed": observed, "expected": expected,
                **({"diagnosis": diag} if diag else {}),
            })
            if not passed:
                checks_passed = False
                rec["status"] = "checkpoint_failed"
                rec["diagnosis"] = diag or f"check {check['type']} failed"
                break
        if not is_table and checks_passed:
            rec["checks"].append({"type": "summary_produced", "passed": True,
                                  "observed": "summary object", "expected": "non-empty"})

        rec["duration_s"] = round(time.time() - t0, 3)

        if not checks_passed:
            # Preserve the offending output for inspection, then halt.
            if is_table:
                save_table_artifact(out_dir, f"{sid}_REJECTED", output)
            flush("partial", {"halted_at": sid, "diagnosis": rec["diagnosis"]})
            print(f"CHECKPOINT FAILED at step {sid}: {rec['diagnosis']}")
            print(f"Partial artifacts preserved in {out_dir}/artifacts")
            return 2

        # Checkpoint passed: persist output + checkpoint record, then proceed.
        input_versions = {}
        if "input" in step:
            input_versions[step["input"]] = versions.get(step["input"])
        if is_table and out_name:
            state[out_name] = output
            versions[out_name] = table_version(output)
            art = save_table_artifact(out_dir, out_name, output)
            lineage[out_name] = {
                "artifact": art, "step": sid,
                "input_versions": input_versions,
                "version": versions[out_name], "rows": len(output),
            }
        elif not is_table:
            art = os.path.join(out_dir, "artifacts", f"{sid}.json")
            write_json(art, output)
            lineage[sid] = {"artifact": art, "step": sid,
                            "input_versions": input_versions,
                            "summary": output}
        if op_name == "save":
            lineage[os.path.basename(meta["saved_to"])] = {
                "artifact": meta["saved_to"], "step": sid,
                "input_versions": input_versions,
                "version": versions.get(step.get("input")),
            }

        rec["status"] = "passed"
        write_json(os.path.join(out_dir, "checkpoints", f"{sid}.json"), {
            "step_id": sid, "op": op_name, "status": "passed",
            "input_versions": input_versions,
            "output_version": versions.get(out_name) if out_name else None,
            "checks": rec["checks"], "meta": meta,
            "duration_s": rec["duration_s"],
        })
        flush("partial")
        print(f"[{sid}] {op_name} OK "
              f"({len(rec['checks'])} check(s) passed, {rec['duration_s']}s)")

    flush("complete")
    print(f"Pipeline complete: {len(plan.get('steps', []))} steps, "
          f"{len(lineage)} artifacts, log at {out_dir}/run_log.json")
    return 0


if __name__ == "__main__":
    sys.exit(main())
