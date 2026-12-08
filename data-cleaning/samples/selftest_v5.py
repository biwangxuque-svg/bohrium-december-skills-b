#!/usr/bin/env python3
"""v5 gain-evidence self-test for the data-cleaning skill.

v5 adds three additive evidence artifacts on top of the v4 pipeline
(no cleaning decision changes): a naive-baseline comparison
(baseline_comparison.json), threshold sensitivity for the outlier
adjudication matrix (threshold_sensitivity.json), an impact
by-disposition table, and a human-readable cleaning report
(cleaning_report.md), plus four verify checks and contract-pool
entries for them.

Tests:
1. The v4 ground-truth case (imported from selftest_v4) with an
   extended contract: baseline headline numbers asserted against
   the injected faults, sensitivity identities, report contents,
   new contract fields filled, new verify checks pass, phase-2
   completion still works, byte-identical rerun.
2. A wide-format mini-case engineered so one value's verdict flips
   under ±20% threshold perturbation (19.0 sits between the 1.5x
   and 1.8x IQR fences) while a consensus outlier stays stable.
3. Full v4 regression: selftest_v4.py as a subprocess must pass.

Stdlib only. Prints PASS/FAIL per check; exit 1 on any failure.
"""
import csv
import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import selftest_v4 as v4  # noqa: E402  (case materials only)

SCRIPT = os.path.join(HERE, "..", "scripts", "clean_data.py")
FAILURES = []


def check(name, ok, detail=""):
    print(f"{'PASS' if ok else 'FAIL'}  {name}" +
          (f"  [{detail}]" if detail else ""))
    if not ok:
        FAILURES.append(name)


def run(cmd, cwd=None):
    return subprocess.run(cmd, capture_output=True, text=True, cwd=cwd)


def load(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


CONTRACT5 = v4.CONTRACT + ["增益对照", "敏感性分析", "清洗报告",
                           "处置影响"]


def build_case5(root):
    inp = os.path.join(root, "input")
    os.makedirs(inp)
    with open(os.path.join(inp, "case.json"), "w",
              encoding="utf-8") as f:
        json.dump({"case_id": "dc-v5-selftest",
                   "output_contract": {k: "..." for k in CONTRACT5}},
                  f, ensure_ascii=False)
    for name, text in (("task.md", v4.TASK),
                       ("dictionary.md", v4.DICTIONARY),
                       ("workorder.md", v4.WORKORDER)):
        with open(os.path.join(inp, name), "w", encoding="utf-8") as f:
            f.write(text)
    with open(os.path.join(inp, "table.csv"), "w", encoding="utf-8",
              newline="") as f:
        w = csv.writer(f)
        w.writerow(["sample_id", "group", "metric", "value", "unit",
                    "date", "note"])
        w.writerows(v4.ROWS)
    return inp


def main():
    root = tempfile.mkdtemp(prefix="dc-v5-")
    inp = build_case5(root)
    out = os.path.join(root, "output")
    work = os.path.join(root, "work")

    # ---- phase 1: lazy run-case
    r = run([sys.executable, SCRIPT, "run-case", "--input-dir", inp,
             "--outdir", out, "--workdir", work])
    check("phase1 run-case executes", r.returncode == 0,
          r.stdout.strip()[-120:] + r.stderr.strip()[-200:])
    result = load(os.path.join(out, "result.json"))
    quality = load(os.path.join(out, "quality.json"))

    # ---- baseline comparison vs injected-fault ground truth
    bc = load(os.path.join(out, "baseline_comparison.json"))
    hl, brows = bc["headline"], bc["rows"]
    check("baseline row identity 24 = kept + dropped",
          brows["rows_in"] == 24
          and brows["baseline_rows_kept"]
          + brows["baseline_dropped_blank"]
          + brows["baseline_dropped_exact_duplicate"] == 24,
          str(brows))
    check("baseline drops exact dup but misses cross-unit dup_near",
          brows["baseline_dropped_exact_duplicate"] == 1
          and hl["duplicate_rows_missed_by_baseline"] == 1,
          str(hl))
    check("baseline treats -999 sentinel as a measurement",
          hl["sentinel_numbers_baseline_treats_as_measurements"] == 1,
          str(hl))
    check("baseline misses 4 missing-mechanism cells "
          "(sentinel, 2x below-limit, ND)",
          hl["missing_mechanism_cells_baseline_missed"] == 4, str(hl))
    check("baseline misses unit conversions",
          hl["unit_conversions_missed_by_baseline"] >= 1, str(hl))
    check("pipeline repairs cells baseline leaves faulty",
          hl["cells_repaired_by_pipeline_left_by_baseline"] >= 5,
          str(hl))
    check("baseline carries flagged values silently",
          hl["flagged_cells_baseline_carries_silently"] >= 3, str(hl))
    cont = bc["numeric_contamination"].get("value|glucose", {})
    check("glucose contamination: baseline median off (6.1 vs 5.6), "
          "compound cell non-numeric in baseline",
          cont.get("baseline_median") == 6.1
          and cont.get("delivered_median") == 5.6
          and cont.get("baseline_non_numeric_cells") == 1,
          str(cont))
    ident_ok = True
    for cls, e in bc["by_fault_class"].items():
        if cls.startswith("quarantine:"):
            s = e["baseline_kept_row"] + e["baseline_dropped_row"]
        else:
            s = (e["same_value"] + e["left_faulty"]
                 + e["row_removed_by_pipeline"]
                 + e["baseline_dropped_row"])
        if s != e["log_entries"]:
            ident_ok = False
    check("baseline per-class accounting identity holds", ident_ok)

    # ---- impact by disposition + extended per-column fields
    imp = quality["impact"]
    fs = quality["fault_summary"]
    check("impact by_disposition reconciles with fault summary",
          sum(e["cells"] for e in imp["by_disposition"])
          == fs["total_log_entries"]
          and all(e["cells"]
                  == fs["by_fault_class"][e["fault_class"]]
                  ["log_entries"] for e in imp["by_disposition"]))
    gblk = imp["per_column"]["metric:glucose"]
    check("impact glucose: missing rates + flagged count present",
          gblk["missing_rate_before"] is not None
          and gblk["missing_rate_after"] is not None
          and gblk["outlier_or_invalid_flagged_after"] >= 1,
          str({k: gblk.get(k) for k in
               ("missing_rate_before", "missing_rate_after",
                "outlier_or_invalid_flagged_after")}))

    # ---- sensitivity identities on the v4 case
    ts = load(os.path.join(out, "threshold_sensitivity.json"))
    check("sensitivity: 8 scenarios, cells adjudicated > 0",
          len(ts["scenarios"]) == 8
          and ts["summary"]["cells_adjudicated"] > 0, str(ts["summary"]))
    sens_ok = True
    for label, g in ts["by_group"].items():
        if g["base_flagged"] != g["outlier_report_flagged"]:
            sens_ok = False
        for sname, cnt in g["scenario_changed_counts"].items():
            derived = sum(1 for u in g["unstable_cells"]
                          if sname in u["flips_to"])
            if derived != cnt:
                sens_ok = False
    check("sensitivity: base counts + scenario identities hold",
          sens_ok)

    # ---- cleaning report
    rep = open(os.path.join(out, "cleaning_report.md"),
               encoding="utf-8").read()
    check("report: conservation + field list + gain sections",
          "守恒对账" in rep and "字段级问题清单" in rep
          and "增益对照" in rep and "阈值" in rep
          and str(hl["cells_repaired_by_pipeline_left_by_baseline"])
          in rep)
    check("report: disposition table carries fault classes",
          "unit_conversion" in rep and "missing_value" in rep)

    # ---- contract fill for the new fields
    check("contract 增益对照 filled with headline",
          isinstance(result.get("增益对照"), dict)
          and result["增益对照"].get("headline") == hl)
    check("contract 敏感性分析 filled",
          isinstance(result.get("敏感性分析"), dict)
          and result["敏感性分析"].get("summary")
          == ts["summary"])
    check("contract 数据质量报告 filled with report markdown",
          isinstance(result.get("数据质量报告"), dict)
          and "字段级问题清单"
          in str(result["数据质量报告"].get("markdown", "")))
    check("contract 清洗报告 + 处置影响 filled",
          isinstance(result.get("清洗报告"), dict)
          and isinstance(result.get("处置影响"), dict)
          and "by_disposition" in result["处置影响"])
    filled = [k for k in CONTRACT5
              if result.get(k) not in (None, "", [], {})]
    check("all extended contract fields filled",
          len(filled) == len(CONTRACT5),
          f"{len(filled)}/{len(CONTRACT5)} "
          f"unfilled={result.get('unfilled_contract_fields')}")

    # ---- verify: new checks present and passing
    verify1 = load(os.path.join(out, "verify.json"))
    by_name = {c["check"]: c for c in verify1["checks"]}
    for name in ("impact_by_disposition_reconciles",
                 "baseline_comparison_reconciles",
                 "sensitivity_consistent",
                 "cleaning_report_consistent"):
        check(f"verify check {name} passes",
              name in by_name and by_name[name]["pass"],
              by_name.get(name, {}).get("detail", "absent"))

    # ---- determinism of the new artifacts
    out_b = os.path.join(root, "output_b")
    r = run([sys.executable, SCRIPT, "run-case", "--input-dir", inp,
             "--outdir", out_b, "--workdir",
             os.path.join(root, "work_b")])
    same = r.returncode == 0
    for fn in ("baseline_comparison.json",
               "threshold_sensitivity.json", "cleaning_report.md",
               "cleaned.csv", "quality.json"):
        with open(os.path.join(out, fn), "rb") as f:
            a = f.read()
        with open(os.path.join(out_b, fn), "rb") as f:
            b = f.read()
        same = same and a == b
    check("rerun byte-identical (new artifacts included)", same)

    # ---- phase 2: named fix -> complete, verify all pass
    rules = load(os.path.join(work, "table.rules.json"))
    rules["metrics"]["glucose"]["unit_map"]["mg/L"] = 0.00555
    rules["metrics"]["creatinine"]["unit_map"]["mg/L"] = 8.84
    rules["_scaffold"]["confirmed"] = True
    rules["_scaffold"]["needs_confirmation"] = []
    fixed = os.path.join(work, "fixed.rules.json")
    with open(fixed, "w", encoding="utf-8") as f:
        json.dump(rules, f, ensure_ascii=False)
    out2 = os.path.join(root, "output2")
    r = run([sys.executable, SCRIPT, "run-case", "--input-dir", inp,
             "--outdir", out2, "--workdir", work, "--rules", fixed])
    result2 = load(os.path.join(out2, "result.json"))
    verify2 = load(os.path.join(out2, "verify.json"))
    check("phase2 status complete, verify all_pass",
          result2["status"] == "complete" and verify2["all_pass"],
          f"status={result2['status']} failed="
          f"{[c['check'] for c in verify2['checks'] if not c['pass']]}")
    check("phase2 verify check count grew beyond v4's 25",
          len(verify2["checks"]) >= 29, str(len(verify2["checks"])))

    # ---- wide mini-case: engineered sensitivity flip
    wroot = os.path.join(root, "wide")
    os.makedirs(wroot)
    xs = [9, 10, 10, 10, 11, 11, 11, 12, 12, 12, 13, 13, 13, 14, 14,
          14, 15, 15, 19, 40]
    wcsv = os.path.join(wroot, "wide.csv")
    with open(wcsv, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["id", "x"])
        for i, x in enumerate(xs, 1):
            w.writerow([f"R{i:02d}", x])
    wrules = {"rules_version": "v5-wide-test", "missing_marker": "",
              "dedupe": {"key": ["id"], "keep": "most_complete"},
              "columns": {"id": {"type": "category"},
                          "x": {"type": "number",
                                "valid_range": [0, 100]}}}
    wrules_p = os.path.join(wroot, "rules.json")
    with open(wrules_p, "w", encoding="utf-8") as f:
        json.dump(wrules, f)
    wcase = os.path.join(wroot, "case.json")
    with open(wcase, "w", encoding="utf-8") as f:
        json.dump({"case_id": "dc-v5-wide",
                   "output_contract": {"清洗后数据": "...",
                                       "敏感性分析": "..."}},
                  f, ensure_ascii=False)
    wout = os.path.join(wroot, "out")
    r = run([sys.executable, SCRIPT, "auto", "--in", wcsv,
             "--rules", wrules_p, "--case", wcase, "--outdir", wout])
    check("wide auto executes", r.returncode == 0,
          r.stdout.strip()[-100:] + r.stderr.strip()[-200:])
    wts = load(os.path.join(wout, "threshold_sensitivity.json"))
    grp = wts["by_group"].get("x|_column", {})
    unstable = {u["row_id"]: u for u in grp.get("unstable_cells", [])}
    check("wide: 19.0 (row 20) flips single_method -> no_flag "
          "at iqr_x1.2",
          unstable.get(20, {}).get("base_code")
          == "outlier_single_method"
          and unstable.get(20, {}).get("flips_to", {})
          .get("iqr_x1.2") == "no_flag",
          str(unstable))
    check("wide: 19.0 flips to consensus at all_x0.8 "
          "(MAD threshold 2.8 < mad_z 2.92)",
          unstable.get(20, {}).get("flips_to", {})
          .get("all_x0.8") == "outlier_consensus", str(unstable))
    check("wide: 40.0 (row 21) consensus stable in all scenarios",
          21 not in unstable
          and grp.get("base_flagged") == 2
          and grp.get("scenario_changed_counts", {})
          .get("iqr_x1.2") == 1,
          str(grp.get("scenario_changed_counts")))
    wresult = load(os.path.join(wout, "result.json"))
    check("wide: contract 敏感性分析 filled with unstable cell",
          isinstance(wresult.get("敏感性分析"), dict)
          and any(u["row_id"] == 20 for u in
                  wresult["敏感性分析"].get("unstable_cells", [])))

    # ---- full v4 regression as subprocess
    r = run([sys.executable, os.path.join(HERE, "selftest_v4.py")])
    check("v4 regression battery passes (subprocess)",
          r.returncode == 0, r.stdout.strip()[-200:])

    print(f"\n{len(FAILURES)} failure(s)" if FAILURES
          else "\nALL CHECKS PASS")
    return 1 if FAILURES else 0


if __name__ == "__main__":
    sys.exit(main())
