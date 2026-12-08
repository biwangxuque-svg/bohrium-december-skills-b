#!/usr/bin/env python3
"""v3 ground-truth self-test for the analysis-agent driver.

Builds synthetic cases with known truth (multi-table join with unit
aliases, planted group effect, classification labels, time trend,
collinear regression, XLSX input, GBK text input, Chinese contract
fields) and asserts the bootstrap/decide/verify behavior. Prints one
PASS/FAIL line per assertion and exits non-zero on any failure.
"""
import csv
import json
import math
import os
import random
import sqlite3
import subprocess
import sys
import tempfile
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DRIVER = os.path.join(ROOT, "scripts", "analysis_agent.py")
FAILURES = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f" — {detail}" if detail else ""))
    if not cond:
        FAILURES.append(name)


def run_driver(cmd, case_dir, out_dir, work_dir, extra=None):
    args = [sys.executable, DRIVER, cmd,
            "--case", os.path.join(case_dir, "case.json"),
            "--input-dir", case_dir, "--out", out_dir, "--work", work_dir]
    if extra:
        args += extra
    r = subprocess.run(args, capture_output=True, text=True)
    return r


def load(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def write_csv(path, cols, rows, encoding="utf-8"):
    with open(path, "w", newline="", encoding=encoding) as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        w.writerows(rows)


def make_multitable_case(base):
    random.seed(42)
    os.makedirs(base, exist_ok=True)
    patients, labs = [], []
    for i in range(1, 61):
        group = "treated" if i % 2 else "control"
        dose_g = 0.5 if group == "treated" else 0.0
        patients.append({"patient_id": f"P{i:03d}", "group": group,
                         "age": 30 + (i % 25), "visit_date": f"2026-{(i % 12) + 1:02d}-15"})
        base_resp = 70 if group == "treated" else 40
        resp = base_resp + random.uniform(-4, 4) + (i % 12)
        if i == 7:
            resp = 400.0  # planted outlier
        labs.append({"patient_id": f"P{i:03d}", "dose_mg": dose_g * 1000,
                     "response": round(resp, 2),
                     "label": "responder" if resp > 55 else "nonresponder"})
    labs.append(dict(labs[0]))  # exact duplicate
    labs[3]["response"] = ""    # missing
    write_csv(os.path.join(base, "patients.csv"),
              ["patient_id", "group", "age", "visit_date"], patients)
    write_csv(os.path.join(base, "labs.csv"),
              ["patient_id", "dose_mg", "response", "label"], labs)
    with open(os.path.join(base, "dictionary.md"), "w", encoding="utf-8") as f:
        f.write("# 数据字典\n"
                "- patient_id: primary key 主键\n"
                "- dose_mg: dose in mg, valid range 0-1000\n"
                "- response: outcome, valid range 0-200\n")
    with open(os.path.join(base, "task.md"), "w", encoding="utf-8") as f:
        f.write("# 任务\n"
                "1. 合并 patients 与 labs 两张表，清洗缺失、重复与异常。\n"
                "2. 比较 treated 与 control 两组 response 是否有差异。\n"
                "3. 分析 dose_mg 与 response 的相关关系。\n"
                "4. 预测 response 并报告模型质量。\n"
                "5. 按 label 做分类并报告准确率。\n"
                "6. 分析 response 随 visit_date 的趋势。\n"
                "7. 出图并写报告。\n")
    case = {"case_id": "v3-multitable",
            "output_contract": ["分析摘要", "清洗数据", "统计结果", "组间比较",
                                "图表", "报告", "质量检查", "异常说明", "方法",
                                "结论", "限制", "字段映射", "分析链", "任务覆盖"]}
    with open(os.path.join(base, "case.json"), "w", encoding="utf-8") as f:
        json.dump(case, f, ensure_ascii=False)


def make_xlsx(path):
    # Minimal XLSX with inline strings, built with zipfile only.
    sheet_rows = []
    data = [["sample_id", "group", "value"],
             ["S1", "a", 10], ["S2", "a", 11], ["S3", "a", 12], ["S4", "a", 13],
             ["S5", "b", 20], ["S6", "b", 21], ["S7", "b", 22], ["S8", "b", 23]]
    for r_i, row in enumerate(data, 1):
        cells = []
        for c_i, v in enumerate(row):
            ref = f"{chr(65 + c_i)}{r_i}"
            if isinstance(v, str):
                cells.append(f'<c r="{ref}" t="inlineStr"><is><t>{v}</t></is></c>')
            else:
                cells.append(f'<c r="{ref}"><v>{v}</v></c>')
        sheet_rows.append(f'<row r="{r_i}">' + "".join(cells) + "</row>")
    sheet = ('<?xml version="1.0" encoding="UTF-8"?>'
             '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
             "<sheetData>" + "".join(sheet_rows) + "</sheetData></worksheet>")
    workbook = ('<?xml version="1.0" encoding="UTF-8"?>'
                '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
                'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
                '<sheets><sheet name="data" sheetId="1" r:id="rId1"/></sheets></workbook>')
    rels = ('<?xml version="1.0" encoding="UTF-8"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/></Relationships>')
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("xl/workbook.xml", workbook)
        z.writestr("xl/_rels/workbook.xml.rels", rels)
        z.writestr("xl/worksheets/sheet1.xml", sheet)


def main():
    tmp = tempfile.mkdtemp(prefix="aa_v3_")
    # ---- Case 1: multi-table ground truth, lazy agent (bootstrap only)
    case1 = os.path.join(tmp, "case1")
    make_multitable_case(case1)
    out1, work1 = os.path.join(tmp, "out1"), os.path.join(tmp, "work1")
    r = run_driver("bootstrap", case1, out1, work1)
    check("bootstrap exits 0", r.returncode == 0, r.stdout.strip()[:200])
    result = load(os.path.join(out1, "result.json"))
    check("chinese contract fields all present",
          all(f in result for f in ["分析摘要", "清洗数据", "统计结果", "组间比较", "图表", "报告", "质量检查", "异常说明", "方法", "结论", "限制", "字段映射", "分析链", "任务覆盖"]))
    check("no chinese field left null",
          all(result[f] is not None for f in ["分析摘要", "清洗数据", "统计结果", "图表", "报告", "结论", "分析链"]),
          str(result.get("unfilled_contract_fields")))
    join_info = load(os.path.join(out1, "artifacts", "join_info.json"))
    check("join performed", join_info.get("performed") is True, json.dumps(join_info)[:200])
    check("join matched 60 fact rows",
          join_info["accounting"]["labs"]["matched"] == 60 if "labs" in join_info.get("accounting", {})
          else join_info["accounting"]["patients"]["matched"] == 60,
          json.dumps(join_info.get("accounting"))[:200])
    conclusions = load(os.path.join(out1, "artifacts", "conclusions.json"))
    check("conclusions non-empty on bootstrap alone", len(conclusions) >= 5,
          f"{len(conclusions)} conclusions")
    group_claims = [c for c in conclusions if c.get("evidence_step") == "group_comparisons"]
    check("planted group effect detected significant",
          any(c.get("significant_at_0.05") for c in group_claims),
          group_claims[0]["claim"][:120] if group_claims else "none")
    cls = load(os.path.join(out1, "artifacts", "classification.json"))
    check("classification accuracy high on separable labels",
          cls["selected_metrics"]["accuracy"] >= 0.85,
          f"acc={cls['selected_metrics']['accuracy']} model={cls['selected_model']}")
    ts = load(os.path.join(out1, "artifacts", "time_series.json"))
    check("time trend increasing", ts["series"]["response"]["direction"] == "increasing",
          json.dumps(ts["series"]["response"])[:160])
    reg = load(os.path.join(out1, "artifacts", "regression.json"))
    check("regression CV comparison present with positive dose effect",
          "cv_comparison" in reg
          and reg.get("standardized_coefficients", {}).get("dose_mg", 0) > 0,
          f"R2={reg.get('r_squared')} model={reg.get('selected_model')} "
          f"dose_coef={reg.get('standardized_coefficients', {}).get('dose_mg')}")
    dps = load(os.path.join(out1, "artifacts", "decision_points.json"))
    outlier = next(d for d in dps if d["id"] == "outlier_policy")
    eff = {a["id"]: a["effect"] for a in outlier["alternatives"]}
    check("outlier alternatives precomputed with different means",
          eff["keep_flagged"]["response_mean"] != eff["exclude_iqr"]["response_mean"],
          json.dumps(eff)[:200])
    coverage = load(os.path.join(out1, "artifacts", "task_coverage.json"))
    check("task coverage maps all 7 asks", len(coverage) == 7
          and sum(1 for c in coverage if c["status"] == "answered") >= 6,
          json.dumps(coverage)[:200])
    pngs = [f for f in os.listdir(os.path.join(out1, "artifacts", "charts")) if f.endswith(".png")]
    check("PNG previews exist", len(pngs) >= 3, str(pngs))
    with open(os.path.join(out1, "artifacts", "charts", pngs[0]), "rb") as f:
        check("PNG signature valid", f.read(8) == b"\x89PNG\r\n\x1a\n")
    v = run_driver("verify", case1, out1, work1)
    check("verify PASS on bootstrap output", v.returncode == 0, v.stdout.strip()[-200:])

    # ---- decide: exclude outliers + impute, effects must change
    out1b, work1b = os.path.join(tmp, "out1b"), os.path.join(tmp, "work1b")
    r = run_driver("decide", case1, out1b, work1b,
                   ["--outlier-policy", "exclude_iqr", "--missing-policy", "median_mode_impute"])
    check("decide exits 0", r.returncode == 0, r.stdout.strip()[:160])
    result_b = load(os.path.join(out1b, "result.json"))
    check("decide records selected policies",
          result_b["selected_decisions"]["outlier_policy"] == "exclude_iqr")
    changes = load(os.path.join(out1b, "artifacts", "policy_changes.json"))
    check("decide applied outlier exclusion + imputation",
          any(c["code"] == "OUTLIER_EXCLUDED" for c in changes)
          and any(c["code"] == "VALUE_IMPUTED" for c in changes),
          f"{len(changes)} changes")
    reg_b = load(os.path.join(out1b, "artifacts", "regression.json"))
    check("excluding the planted outlier restores regression fit",
          reg_b["r_squared"] > 0.5, f"R2={reg_b['r_squared']}")
    v = run_driver("verify", case1, out1b, work1b)
    check("verify PASS after decide", v.returncode == 0)

    # ---- Case 2: XLSX + SQLite + GBK text inputs
    case2 = os.path.join(tmp, "case2")
    os.makedirs(case2)
    make_xlsx(os.path.join(case2, "book.xlsx"))
    con = sqlite3.connect(os.path.join(case2, "data.db"))
    con.execute("CREATE TABLE measurements (sample_id TEXT, group_name TEXT, value REAL)")
    con.executemany("INSERT INTO measurements VALUES (?,?,?)",
                    [(f"S{i}", "a" if i <= 4 else "b", 10 + i) for i in range(1, 9)])
    con.commit()
    con.close()
    write_csv(os.path.join(case2, "gbk.txt"), ["编号", "组别", "数值"],
              [{"编号": f"G{i}", "组别": "甲" if i <= 4 else "乙", "数值": 5 + i}
               for i in range(1, 9)], encoding="gb18030")
    with open(os.path.join(case2, "task.md"), "w", encoding="utf-8") as f:
        f.write("比较各组数值差异，查询数据库行数，出图写报告。\n")
    with open(os.path.join(case2, "case.json"), "w", encoding="utf-8") as f:
        json.dump({"case_id": "v3-formats",
                   "output_contract": ["analysis_summary", "statistics", "charts",
                                       "report", "sql_queries", "conclusions"]}, f)
    out2, work2 = os.path.join(tmp, "out2"), os.path.join(tmp, "work2")
    r = run_driver("bootstrap", case2, out2, work2)
    check("formats bootstrap exits 0", r.returncode == 0, r.stdout.strip()[:200])
    result2 = load(os.path.join(out2, "result.json"))
    tables = result2["analysis_summary"]["tables"]
    check("xlsx+sqlite+gbk tables all inventoried", len(tables) >= 3, str(tables))
    sqlq = load(os.path.join(out2, "artifacts", "sql_queries.json"))
    check("SQL reconciliation executed", any(q.get("rows") for q in sqlq), json.dumps(sqlq)[:160])
    v = run_driver("verify", case2, out2, work2)
    check("verify PASS on formats case", v.returncode == 0, v.stdout.strip()[-200:])

    # ---- Tamper detection
    cleaned = os.path.join(out1, "artifacts", "cleaned_patients.csv")
    text = open(cleaned, encoding="utf-8").read().replace("31", "99", 1)
    open(cleaned, "w", encoding="utf-8").write(text)
    v = run_driver("verify", case1, out1, work1)
    check("verify FAILs on tampered cleaned table", v.returncode == 1,
          v.stdout.strip()[-200:])

    print(f"\n{len(FAILURES)} failure(s)" if FAILURES else "\nALL PASS")
    return 1 if FAILURES else 0


if __name__ == "__main__":
    sys.exit(main())
