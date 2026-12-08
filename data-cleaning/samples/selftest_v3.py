#!/usr/bin/env python3
"""v3 fault-injection self-test for auditable-data-cleaning.

Builds ground-truth tables, injects known storage/format faults with a
manifest, runs the auto pipeline (scaffold -> confirm -> auto), and
asserts per-fault repair/flag outcomes, zero false repairs on clean
cells, conservation, contract filling, the lazy-agent path, platform
layout simulation, determinism, multi-table key overlap, and v2
regression. Prints real assertion results; exit 1 on any failure.
"""
import csv
import json
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL = os.path.dirname(HERE)
SCRIPT = os.path.join(SKILL, "scripts", "clean_data.py")
PASS, FAIL = [], []


def check(name, ok, detail=""):
    (PASS if ok else FAIL).append(name)
    print(f"{'PASS' if ok else 'FAIL'}: {name}" + (f" — {detail}" if detail else ""))


def run(cmd, cwd=None):
    r = subprocess.run(cmd, capture_output=True, text=True, cwd=cwd)
    return r.returncode, r.stdout + r.stderr


def write_csv(path, fields, rows):
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)


def read_csv(path):
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


# ---------------------------------------------------------------- dataset A
# Long-format aggregate transcription. Manifest: (metric, group) ->
# expected cleaned value / flag substring.
A_FIELDS = ["metric", "group", "value", "unit", "n"]
A_ROWS = [
    # clean rows (must survive byte-identical values)
    {"metric": "glucose", "group": "Treatment", "value": "6.1 ± 0.8", "unit": "mmol/L", "n": "121"},
    {"metric": "CRP", "group": "Control", "value": "8.4", "unit": "mg/L", "n": "118"},
    {"metric": "SBP", "group": "Control", "value": "122", "unit": "mmHg", "n": "118"},
    # A10 T2 cross-unit duplicate pair
    {"metric": "glucose", "group": "Control", "value": "94", "unit": "mg/dL", "n": "118"},
    {"metric": "glucose", "group": "Control", "value": "5.217", "unit": "mmol/L", "n": "118"},
    # A1 mojibake unit (mu mis-decoded as latin-1)
    {"metric": "uric_acid", "group": "Control", "value": "320", "unit": "Î¼mol/L", "n": "118"},
    # A2 ascii unit spelling
    {"metric": "uric_acid", "group": "Treatment", "value": "305", "unit": "umol/L", "n": "121"},
    # A3 fullwidth number
    {"metric": "CRP", "group": "Treatment", "value": "１２.５", "unit": "mg/L", "n": "121"},
    # A4 decimal comma
    {"metric": "CRP", "group": "Placebo", "value": "12,5", "unit": "mg/L", "n": "60"},
    # A5 thousands separator -> 1234, out of CRP range -> invalid flag
    {"metric": "CRP", "group": "HighDose", "value": "1,234", "unit": "mg/L", "n": "55"},
    # A6 below-limit variants
    {"metric": "IL6", "group": "Control", "value": "<0.5", "unit": "pg/mL", "n": "118"},
    {"metric": "IL6", "group": "Treatment", "value": "≤LOD", "unit": "pg/mL", "n": "121"},
    {"metric": "IL6", "group": "Placebo", "value": "未检出", "unit": "pg/mL", "n": "60"},
    # A7 median (IQR) compound
    {"metric": "BMI", "group": "Control", "value": "23.4 (21.0-26.5)", "unit": "kg/m2", "n": "118"},
    {"metric": "BMI", "group": "Treatment", "value": "24.1 (22.0-27.0)", "unit": "kg/m2", "n": "121"},
    # A8 mean ± SE compound (dictionary declares SE)
    {"metric": "HbA1c", "group": "Control", "value": "6.2 ± 0.1", "unit": "%", "n": "118"},
    {"metric": "HbA1c", "group": "Treatment", "value": "5.9 ± 0.1", "unit": "%", "n": "121"},
    # A9 sentinel variants + unicode minus sentinel
    {"metric": "SBP", "group": "Placebo", "value": "-99999", "unit": "mmHg", "n": "60"},
    {"metric": "SBP", "group": "HighDose", "value": "−999", "unit": "mmHg", "n": "55"},
    # A11 T3 key conflict
    {"metric": "SBP", "group": "Treatment", "value": "128", "unit": "mmHg", "n": "121"},
    {"metric": "SBP", "group": "Treatment", "value": "131", "unit": "mmHg", "n": "121"},
    # A15 footnote marker + count_pct compound
    {"metric": "male_sex", "group": "Control", "value": "23 (57.5%)", "unit": "", "n": "40"},
    {"metric": "CRP", "group": "LowDose", "value": "9.1*", "unit": "mg/L", "n": "58"},
    # not measured
    {"metric": "IL6", "group": "HighDose", "value": "未检测", "unit": "pg/mL", "n": "55"},
]
A_EXTRA_RAW = [  # appended raw lines: repeated header, footnote, total
    "metric,group,value,unit,n",
    "注：*与对照组比较 P<0.05,,,,",
    "合计,all,999,,700",
]

# ---------------------------------------------------------------- dataset B
B_FIELDS = ["sample_id", "collected_on", "glucose", "reads", "group"]
B_ROWS = [
    {"sample_id": "S-001", "collected_on": "2026/12/2 08:30", "glucose": "5,6", "reads": "12,345", "group": "Control"},
    {"sample_id": "S-002", "collected_on": "2026-12-03", "glucose": "ND", "reads": "9,800", "group": "Treatment"},
    {"sample_id": "S-003", "collected_on": "2026-12-03", "glucose": "6.1", "reads": "11,000", "group": "Contrlo"},
    {"sample_id": "S-004", "collected_on": "2026-12-04", "glucose": "5.9", "reads": "10,500", "group": "Control"},
]

CONTRACT = ["cleaned_table", "quality_report", "change_log", "rules",
            "summary", "statistics", "chart_recommendations",
            "uncertainty", "journal_submission_id"]


def main():
    tmp = tempfile.mkdtemp(prefix="dc-v3-")
    inp = os.path.join(tmp, "input")
    work = os.path.join(tmp, "work")
    os.makedirs(inp)
    os.makedirs(work)
    a_path = os.path.join(work, "aggregate.csv")
    write_csv(a_path, A_FIELDS, A_ROWS)
    with open(a_path, "a", encoding="utf-8") as f:
        f.write("\n".join(A_EXTRA_RAW) + "\n")
    b_path = os.path.join(work, "wide.csv")
    write_csv(b_path, B_FIELDS, B_ROWS)
    case = {"case_id": "v3-selftest-A",
            "output_contract": {f: "..." for f in CONTRACT}}
    case_path = os.path.join(inp, "case.json")
    json.dump(case, open(case_path, "w"))
    case_clean = {"case_id": "v3-selftest-A",
                  "output_contract": {f: "..." for f in CONTRACT
                                      if f != "journal_submission_id"}}
    case_clean_path = os.path.join(inp, "case-clean.json")
    json.dump(case_clean, open(case_clean_path, "w"))

    # ---- scaffold
    rules_path = os.path.join(work, "rules.json")
    code, out = run([sys.executable, SCRIPT, "scaffold", "--in", a_path,
                     "--out", rules_path])
    check("scaffold runs", code == 0, out.strip().splitlines()[0] if out else "")
    rules = json.load(open(rules_path))
    check("scaffold detects long format",
          rules.get("long_format", {}).get("metric_column") == "metric")
    check("scaffold lists needs_confirmation",
          len(rules["_scaffold"]["needs_confirmation"]) >= 5,
          f"{len(rules['_scaffold']['needs_confirmation'])} items")
    check("scaffold invents no factors",
          all(set(m.get("unit_map", {}).values()) <= {1.0}
              for m in rules["metrics"].values()))

    # ---- simulate agent dictionary confirmation
    m = rules["metrics"]
    m["glucose"].update({"target_unit": "mmol/L",
                         "unit_map": {"mmol/L": 1.0, "mg/dL": 0.0555},
                         "valid_range": [1.0, 30.0], "compound": "mean_sd"})
    m["CRP"].update({"target_unit": "mg/L",
                     "unit_map": {"mg/L": 1.0, "mg/dL": 10.0},
                     "valid_range": [0, 300]})
    m["uric_acid"].update({"target_unit": "μmol/L",
                           "unit_map": {"μmol/L": 1.0},
                           "valid_range": [100, 800]})
    m["IL6"].update({"target_unit": "pg/mL", "unit_map": {"pg/mL": 1.0},
                     "valid_range": [0, 500]})
    m["SBP"].update({"target_unit": "mmHg", "unit_map": {"mmHg": 1.0},
                     "valid_range": [60, 260]})
    m["BMI"].update({"target_unit": "kg/m2", "unit_map": {"kg/m2": 1.0},
                     "valid_range": [10, 60], "compound": "median_iqr"})
    m["HbA1c"].update({"target_unit": "%", "unit_map": {"%": 1.0},
                       "valid_range": [3, 15], "compound": "mean_se"})
    m["male_sex"].update({"compound": "count_pct"})
    rules["_scaffold"]["confirmed"] = True
    rules["rules_version"] = "v3-selftest-confirmed"
    json.dump(rules, open(rules_path, "w"), ensure_ascii=False, indent=2)

    wo_path = os.path.join(work, "workorder_lines.txt")
    with open(wo_path, "w", encoding="utf-8") as f:
        f.write("按 metric+group 主键去重，重复记录进隔离区\n"
                "单位统一换算到字典目标单位并记录因子\n"
                "缺失值按机制分类，不许填补\n"
                "异常值结合有效范围与分布诊断标记保留\n"
                "隔离行与保留行守恒对账\n"
                "把结果发给 PI 确认后再定稿\n")

    # ---- auto with workorder (one unmapped line -> partial)
    out1 = os.path.join(tmp, "out1")
    code, out = run([sys.executable, SCRIPT, "auto", "--case", case_path,
                     "--in", a_path, "--outdir", out1, "--rules", rules_path,
                     "--workorder-lines", wo_path])
    check("auto runs (workorder)", code == 0, out.strip()[:160])
    check("auto summary line", "AUTO status=partial" in out
          and "verify=PASS" in out, out.strip()[:160])
    result = json.load(open(os.path.join(out1, "result.json")))
    check("contract filled except unfillable",
          result["unfilled_contract_fields"] == ["journal_submission_id"],
          str(result["unfilled_contract_fields"]))
    check("result has case_id+status+sources+uncertainty",
          result["case_id"] == "v3-selftest-A"
          and result["status"] == "partial" and result["sources"]
          and result["uncertainty"])
    wo = json.load(open(os.path.join(out1, "workorder_checklist.json")))
    check("workorder 5 done + 1 needs mapping",
          sum(1 for e in wo if e["status"] == "done") == 5
          and sum(1 for e in wo
                  if e["status"] == "needs_agent_mapping") == 1,
          str([(e["index"], e["status"]) for e in wo]))

    cleaned = read_csv(os.path.join(out1, "cleaned.csv"))
    quar = read_csv(os.path.join(out1, "quarantine.csv"))
    quality = json.load(open(os.path.join(out1, "quality.json")))
    changes = json.load(open(os.path.join(out1, "changes.json")))["changes"]
    by_key = {}
    for r in cleaned:
        by_key.setdefault((r["metric"], r["group"]), []).append(r)

    def val(metric, group):
        rows = by_key.get((metric, group), [])
        return rows[0] if rows else {}

    cons = quality["conservation"]
    check("conservation holds", cons["equation_holds"]
          and cons["rows_in"] == len(A_ROWS) + 3
          and cons["rows_kept"] + cons["rows_quarantined"] == cons["rows_in"],
          str(cons))
    check("A1 mojibake unit repaired",
          val("uric_acid", "Control").get("unit") == "μmol/L"
          and val("uric_acid", "Control").get("value") == "320")
    check("A2 ascii unit canonicalised",
          val("uric_acid", "Treatment").get("unit") == "μmol/L")
    check("A3 fullwidth number repaired",
          val("CRP", "Treatment").get("value") == "12.5")
    check("A4 decimal comma parsed as 12.5 (not 125)",
          val("CRP", "Placebo").get("value") == "12.5")
    hd = val("CRP", "HighDose")
    check("A5 thousands parsed 1234 + invalid flag",
          hd.get("value") == "1234"
          and "invalid_out_of_range" in hd.get("qc_flag", ""))
    check("A6 below-limit variants censored",
          all(val("IL6", g).get("value") == ""
              and "below_detection_limit" in val("IL6", g).get("qc_flag", "")
              for g in ("Control", "Treatment", "Placebo")))
    bmi = val("BMI", "Control")
    check("A7 median_iqr split",
          bmi.get("value") == "23.4" and bmi.get("value_q1") == "21"
          and bmi.get("value_q3") == "26.5", str(bmi))
    hb = val("HbA1c", "Control")
    check("A8 mean_se split into _se (not _sd)",
          hb.get("value") == "6.2" and hb.get("value_se") == "0.1"
          and not hb.get("value_sd"), str(hb))
    check("A9 sentinel variants missing",
          val("SBP", "Placebo").get("value") == ""
          and val("SBP", "HighDose").get("value") == "")
    check("A10 cross-unit dup_near quarantined",
          any(q["reason_code"] == "dup_near" for q in quar)
          and len(by_key[("glucose", "Control")]) == 1
          and by_key[("glucose", "Control")][0]["value"] == "5.217")
    sbp_t = by_key.get(("SBP", "Treatment"), [])
    check("A11 key conflict kept both + flagged",
          len(sbp_t) == 2
          and all("key_conflict" in r["qc_flag"] for r in sbp_t))
    check("A12 non-data rows quarantined x2",
          sum(1 for q in quar if q["reason_code"] == "non_data_row") == 2)
    total = [r for r in cleaned if "aggregate_total_row" in r["qc_flag"]]
    check("A13 total row kept+flagged, excluded from downstream",
          len(total) == 1
          and "metric:合计" not in quality["downstream_notes"])
    check("A15 footnote stripped + count_pct split",
          val("CRP", "LowDose").get("value") == "9.1"
          and val("male_sex", "Control").get("value") == "23"
          and val("male_sex", "Control").get("value_pct") == "57.5")
    check("clean rows untouched (no false repair)",
          val("CRP", "Control").get("value") == "8.4"
          and val("SBP", "Control").get("value") == "122"
          and val("glucose", "Treatment").get("value") == "6.1"
          and val("glucose", "Treatment").get("value_sd") == "0.8")
    fs = quality["fault_summary"]["by_fault_class"]
    check("fault summary covers injected classes",
          all(k in fs for k in ("mojibake_encoding", "storage_characters",
                                "below_detection_limit", "compound_cell",
                                "quarantine:dup_near", "key_conflict")),
          str(sorted(fs)))
    check("fault summary reconciles with log",
          quality["fault_summary"]["total_log_entries"] == len(changes))
    dn = quality["downstream_notes"]
    check("downstream notes: chart + assumptions present",
          "metric:glucose" in dn
          and dn["metric:glucose"].get("chart_recommendation")
          and dn["metric:IL6"].get("censored_below_limit") == 3)
    verify = json.load(open(os.path.join(out1, "verify.json")))
    check("verify gate PASS", verify["all_pass"],
          str([c["check"] for c in verify["checks"] if not c["pass"]]))

    # ---- complete path: drop unmapped WO line + clean contract
    with open(wo_path, "w", encoding="utf-8") as f:
        f.write("按 metric+group 主键去重，重复记录进隔离区\n"
                "单位统一换算到字典目标单位并记录因子\n"
                "缺失值按机制分类，不许填补\n"
                "异常值结合有效范围与分布诊断标记保留\n"
                "隔离行与保留行守恒对账\n")
    out2 = os.path.join(tmp, "out2")
    code, out = run([sys.executable, SCRIPT, "auto",
                     "--case", case_clean_path, "--in", a_path,
                     "--outdir", out2, "--rules", rules_path,
                     "--workorder-lines", wo_path])
    check("complete path status=complete",
          "AUTO status=complete" in out and "verify=PASS" in out,
          out.strip()[:160])

    # ---- determinism
    out2b = os.path.join(tmp, "out2b")
    run([sys.executable, SCRIPT, "auto", "--case", case_clean_path,
         "--in", a_path, "--outdir", out2b, "--rules", rules_path,
         "--workorder-lines", wo_path])
    same = all(open(os.path.join(out2, fn), "rb").read()
               == open(os.path.join(out2b, fn), "rb").read()
               for fn in ("cleaned.csv", "quarantine.csv", "changes.json"))
    check("deterministic rerun byte-identical", same)

    # ---- lazy agent: scaffold only, no confirmation
    out3 = os.path.join(tmp, "out3")
    code, out = run([sys.executable, SCRIPT, "auto",
                     "--case", case_clean_path, "--in", a_path,
                     "--outdir", out3])
    r3 = json.load(open(os.path.join(out3, "result.json")))
    q3 = json.load(open(os.path.join(out3, "quality.json")))
    c3 = read_csv(os.path.join(out3, "cleaned.csv"))
    check("lazy path: honest partial + real content",
          r3["status"] == "partial" and len(c3) > 0
          and q3["conservation"]["equation_holds"]
          and any("scaffold" in u for u in r3["uncertainty"]),
          out.strip()[:160])
    check("lazy path: fullwidth still repaired by scaffold run",
          any(r["value"] == "12.5" for r in c3))

    # ---- dataset B (wide): datetime, decimal comma, thousands, ND censored
    b_rules = {
        "rules_version": "v3-selftest-B", "missing_marker": "",
        "nd_means_censored": True,
        "date_formats": ["%Y-%m-%d", "%Y/%m/%d", "%m/%d/%Y"],
        "dedupe": {"key": ["sample_id"], "keep": "most_complete",
                   "drop_missing_key": True},
        "columns": {
            "sample_id": {"type": "text"},
            "collected_on": {"type": "date"},
            "glucose": {"type": "number", "valid_range": [1.0, 30.0]},
            "reads": {"type": "number", "outlier_flag": False},
            "group": {"type": "category",
                      "allowed_values": ["Control", "Treatment"],
                      "category_map": {"Contrlo": "Control"}}}}
    b_rules_path = os.path.join(work, "rules_b.json")
    json.dump(b_rules, open(b_rules_path, "w"))
    outb = os.path.join(tmp, "outb")
    code, out = run([sys.executable, SCRIPT, "auto",
                     "--case", case_clean_path, "--in", b_path,
                     "--outdir", outb, "--rules", b_rules_path])
    cb = {r["sample_id"]: r
          for r in read_csv(os.path.join(outb, "cleaned.csv"))}
    check("B datetime -> ISO date",
          cb["S-001"]["collected_on"] == "2026-12-02")
    check("B decimal comma 5,6 -> 5.6", cb["S-001"]["glucose"] == "5.6")
    check("B thousands 12,345 -> 12345", cb["S-001"]["reads"] == "12345")
    check("B ND censored when dictionary declares it",
          cb["S-002"]["glucose"] == ""
          and "below_detection_limit" in cb["S-002"]["qc_flag"])
    check("B category typo mapped", cb["S-003"]["group"] == "Control")

    # ---- multi-table key overlap
    b2_path = os.path.join(work, "wide2.csv")
    write_csv(b2_path, B_FIELDS, [
        {"sample_id": "S-002", "collected_on": "2026-12-05",
         "glucose": "6.4", "reads": "9000", "group": "Treatment"},
        {"sample_id": "S-009", "collected_on": "2026-12-05",
         "glucose": "6.0", "reads": "9100", "group": "Control"}])
    outm = os.path.join(tmp, "outm")
    code, out = run([sys.executable, SCRIPT, "auto",
                     "--case", case_clean_path, "--in", b_path,
                     "--in", b2_path, "--outdir", outm,
                     "--rules", b_rules_path])
    xt_path = os.path.join(outm, "cross_table_keys.json")
    xt = json.load(open(xt_path)) if os.path.exists(xt_path) else {}
    sid = xt.get("shared_key_columns", {}).get("sample_id", {})
    check("multi-table key overlap reported",
          sid.get("intersection") == 1
          and sid.get("per_table_key_counts", {}).get("wide.csv") == 4,
          json.dumps(sid, ensure_ascii=False)[:200])

    # ---- platform layout simulation
    sim = os.path.join(tmp, "sim")
    sim_skill = os.path.join(sim, "skills", "weekly-skill")
    shutil.copytree(SKILL, sim_skill,
                    ignore=shutil.ignore_patterns("__pycache__"))
    sim_in = os.path.join(sim, "input")
    sim_work = os.path.join(sim, "work")
    sim_out = os.path.join(sim, "output")
    os.makedirs(sim_in)
    os.makedirs(sim_work)
    shutil.copy(case_clean_path, os.path.join(sim_in, "case.json"))
    shutil.copy(a_path, os.path.join(sim_work, "aggregate.csv"))
    shutil.copy(rules_path, os.path.join(sim_work, "rules.json"))
    code, out = run([sys.executable,
                     os.path.join(sim_skill, "scripts", "clean_data.py"),
                     "auto", "--case", os.path.join(sim_in, "case.json"),
                     "--in", os.path.join(sim_work, "aggregate.csv"),
                     "--outdir", sim_out,
                     "--rules", os.path.join(sim_work, "rules.json")],
                    cwd=sim_work)
    check("platform layout simulation PASS",
          "verify=PASS" in out
          and os.path.exists(os.path.join(sim_out, "result.json")),
          out.strip()[:160])

    # ---- v2 regression (clean mode)
    for sample, rules_f, expect in (
            ("dirty_glucose.csv", "rules.glucose.json", (20, 18, 2)),
            ("aggregate_table.csv", "rules.aggregate.json", (35, 30, 5))):
        o = os.path.join(tmp, f"reg-{sample}")
        code, out = run([sys.executable, SCRIPT, "clean",
                         "--in", os.path.join(HERE, sample),
                         "--rules", os.path.join(HERE, rules_f),
                         "--out", o, "--quarantine", o + ".q",
                         "--log", o + ".log", "--report", o + ".rep"])
        rep = json.load(open(o + ".rep"))
        cons = rep["conservation"]
        check(f"v2 regression {sample}",
              (cons["rows_in"], cons["rows_kept"],
               cons["rows_quarantined"]) == expect
              and cons["equation_holds"], str(cons))
    rep_a = json.load(open(os.path.join(
        tmp, "reg-aggregate_table.csv.rep")))
    check("v2 aggregate mojibake now repaired (v3 improvement)",
          "mojibake_encoding" in
          rep_a["fault_summary"]["by_fault_class"])

    print(f"\n{len(PASS)}/{len(PASS) + len(FAIL)} passed")
    if FAIL:
        print("FAILED:", FAIL)
    shutil.rmtree(tmp, ignore_errors=True)
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
