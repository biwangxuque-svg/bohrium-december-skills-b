#!/usr/bin/env python3
"""v4 ground-truth self-test for the data-cleaning skill.

Builds a synthetic platform case (case.json with Chinese contract
fields, task.md, dictionary.md, workorder.md, long-format table with
injected faults whose ground truth is known), then runs ONLY the
lazy-agent path: run-case -> read review_checklist -> fix the named
blocking need in rules.json -> re-run with --rules.

Faults injected (each asserted against ground truth):
exact duplicate, cross-unit duplicate with a rounded recorded value,
declared mean±SD compound, undeclared ± compound, legitimate 999
inside its declared range, declared -999 sentinel, below-limit with
convertible and unconvertible units, same-day different-time pair
(must not merge), unknown-unit scale pollution, mojibake vs
legitimate French text, metric-name variant, decimal comma, category
variant + unknown category, out-of-range value, blank, ND.

Also: v3 conservation regression on the shipped samples, and a
platform-layout run through the absolute skill path from another cwd.
Stdlib only. Prints PASS/FAIL per check; exit 1 on any failure.
"""
import csv
import json
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(HERE, "..", "scripts", "clean_data.py")
FAILURES = []


def check(name, ok, detail=""):
    print(f"{'PASS' if ok else 'FAIL'}  {name}" +
          (f"  [{detail}]" if detail else ""))
    if not ok:
        FAILURES.append(name)


def run(cmd, cwd=None):
    r = subprocess.run(cmd, capture_output=True, text=True, cwd=cwd)
    return r


CONTRACT = ["清洗后数据", "隔离数据", "数据质量报告", "清洗日志",
            "处置前后对照", "人工确认清单", "清洗规则", "工单核对",
            "不确定性", "数据来源"]

DICTIONARY = """# 数据字典

## glucose（葡萄糖）
- 单位：mmol/L
- 换算：1 mg/dL = 0.0555 mmol/L
- 有效范围：2–20 mmol/L
- 复合值格式：均数±标准差（mean ± SD）

## creatinine（肌酐）
- 单位：μmol/L
- 换算：1 mg/dL = 88.4 μmol/L
- 有效范围：20–2000 μmol/L

## platelet（血小板）
- 单位：10^9/L
- 有效范围：50–1200

## 通用
- 主键：sample_id + group + metric
- 分组：control、treatment
- 分组别名：Treat 应为 treatment
- -999 表示缺失
- ND 表示未检出
"""

WORKORDER = """# 清洗工单
1. 将 glucose 统一换算为 mmol/L，换算系数见数据字典
2. 按主键去重，冲突组保留并标记
3. 异常值按数据字典有效范围判定，超范围值保留并标记
4. 缺失值按机制分类，不得填补
5. 用均值填补缺失的 glucose 值
6. 隔离非数据行并保证行数守恒
7. 复合值拆分后保留原始值可追溯
8. 编码乱码修复，无法确认的保留并标记
9. 日期统一为 ISO 格式
10. 输出清洗日志与质量报告
"""

TASK = """# 任务
按数据字典与工单清洗 table.csv，交付清洗后数据、隔离数据、
质量报告与清洗日志。不得填补缺失值。
"""

ROWS = [
    ["S01", "control", "glucose", "5.2", "mmol/L", "2026-01-01", "ok"],
    ["S01", "control", "glucose", "5.2", "mmol/L", "2026-01-01", "ok"],
    ["S02", "control", "glucose", "95", "mg/dL", "2026-01-01", "pair"],
    ["S02", "control", "glucose", "5.273", "mmol/L", "2026-01-01",
     "pair"],
    ["S03", "treatment", "glucose", "6.1±0.4", "mmol/L", "2026-01-03",
     "compound declared"],
    ["S04", "treatment", "creatinine", "88±5", "μmol/L", "2026-01-03",
     "compound undeclared"],
    ["S05", "control", "platelet", "999", "10^9/L", "2026-01-04",
     "legit high count"],
    ["S06", "control", "platelet", "-999", "10^9/L", "2026-01-04",
     "sentinel"],
    ["S07", "treatment", "glucose", "<2.0", "mg/dL", "2026-01-05",
     "below limit convertible"],
    ["S07", "treatment", "creatinine", "<0.1", "mg/L", "2026-01-05",
     "below limit unknown unit"],
    ["S08", "control", "glucose", "5.5", "mmol/L", "2026-01-02 08:30",
     "morning"],
    ["S08", "control", "glucose", "5.6", "mmol/L", "2026-01-02 20:15",
     "evening"],
    ["S09", "treatment", "glucose", "7000", "mg/L", "2026-01-06",
     "unknown unit scale"],
    ["S10", "control", "glucose", "5.0", "mmol/L", "2026-01-06",
     "cafÃ©"],
    ["S11", "control", "glucose", "5.1", "mmol/L", "2026-01-06",
     "très bien"],
    ["S12", "treatment", "Glucose ", "6.0", "mmol/L", "2026-01-07",
     "variant name"],
    ["S13", "control", "glucose", "5,4", "mmol/L", "2026-01-07",
     "decimal comma"],
    ["S14", "Treat", "glucose", "6.2", "mmol/L", "2026-01-08",
     "category variant"],
    ["S15", "placebo", "glucose", "6.3", "mmol/L", "2026-01-08",
     "unknown category"],
    ["S16", "control", "glucose", "25", "mmol/L", "2026-01-09",
     "out of range"],
    ["S17", "treatment", "glucose", "", "mmol/L", "2026-01-09",
     "blank"],
    ["S18", "treatment", "glucose", "ND", "mmol/L", "2026-01-09",
     "not detected"],
    ["S19", "control", "creatinine", "1.0", "mg/dL", "2026-01-10",
     "creatinine conversion"],
    ["S20", "treatment", "glucose", " 6.4 ", "mmol/L", "2026-01-10",
     "whitespace"],
]


def build_case(root):
    inp = os.path.join(root, "input")
    os.makedirs(inp)
    with open(os.path.join(inp, "case.json"), "w",
              encoding="utf-8") as f:
        json.dump({"case_id": "dc-v4-selftest",
                   "output_contract": {k: "..." for k in CONTRACT}},
                  f, ensure_ascii=False)
    for name, text in (("task.md", TASK), ("dictionary.md", DICTIONARY),
                       ("workorder.md", WORKORDER)):
        with open(os.path.join(inp, name), "w", encoding="utf-8") as f:
            f.write(text)
    with open(os.path.join(inp, "table.csv"), "w", encoding="utf-8",
              newline="") as f:
        w = csv.writer(f)
        w.writerow(["sample_id", "group", "metric", "value", "unit",
                    "date", "note"])
        w.writerows(ROWS)
    return inp


def load(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def read_csv(path):
    with open(path, encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def main():
    root = tempfile.mkdtemp(prefix="dc-v4-")
    inp = build_case(root)
    out = os.path.join(root, "output")
    work = os.path.join(root, "work")

    # ---- phase 1: lazy run-case only
    r = run([sys.executable, SCRIPT, "run-case", "--input-dir", inp,
             "--outdir", out, "--workdir", work])
    check("phase1 run-case executes", r.returncode == 0,
          r.stdout.strip()[-120:] + r.stderr.strip()[-200:])
    result = load(os.path.join(out, "result.json"))
    rules = load(os.path.join(work, "table.rules.json"))
    ev = rules.get("_evidence", {})
    check("mining: glucose factor with evidence",
          rules["metrics"]["glucose"]["unit_map"].get("mg/dL") == 0.0555
          and ev.get("metric:glucose:unit_map:mg/dL", {})
          .get("quote", "").find("0.0555") >= 0)
    check("mining: glucose range + compound",
          rules["metrics"]["glucose"].get("valid_range") == [2.0, 20.0]
          and rules["metrics"]["glucose"].get("compound") == "mean_sd")
    check("mining: creatinine factor",
          rules["metrics"]["creatinine"]["unit_map"].get("mg/dL")
          == 88.4)
    check("mining: dedupe key + sentinel + ND",
          rules["dedupe"]["key"] == ["sample_id", "group", "metric"]
          and "-999" in rules.get("sentinel_tokens", [])
          and rules.get("nd_means_censored") is True)
    check("mining: category allowed + map on group column",
          rules["columns"]["group"].get("allowed_values")
          == ["control", "treatment"]
          and rules["columns"]["group"].get("category_map", {})
          .get("Treat") == "treatment")
    needs = rules["_scaffold"]["needs_confirmation"]
    check("phase1 status partial with mg/L blocking need named",
          result["status"] == "partial"
          and any("mg/L" in n for n in needs), str(needs))
    checklist_md = open(os.path.join(out, "review_checklist.md"),
                        encoding="utf-8").read()
    check("review_checklist names the blocking need",
          "MISSING (blocking)" in checklist_md
          and "mg/L" in checklist_md)

    quality = load(os.path.join(out, "quality.json"))
    cleaned = read_csv(os.path.join(out, "cleaned.csv"))
    quar = read_csv(os.path.join(out, "quarantine.csv"))
    changes = load(os.path.join(out, "changes.json"))["changes"]
    by_id = {row["sample_id"]: row for row in cleaned}
    cons = quality["conservation"]
    check("conservation 24 = kept + quarantined",
          cons["rows_in"] == 24 and cons["equation_holds"]
          and len(cleaned) + len(quar) == 24,
          f"{cons['rows_in']}={len(cleaned)}+{len(quar)}")
    reasons = cons["quarantine_by_reason"]
    check("exact dup T1 + rounded cross-unit dup T2 quarantined",
          reasons.get("dup_exact") == 1
          and reasons.get("dup_near") == 1, str(reasons))
    check("legitimate 999 retained as measurement",
          by_id["S05"]["value"] == "999"
          and "sentinel_candidate_retained" in by_id["S05"]["qc_flag"])
    check("declared -999 sentinel -> missing",
          by_id["S06"]["value"] == "")
    check("declared mean±SD split to _sd",
          by_id["S03"]["value"] == "6.1"
          and by_id["S03"].get("value_sd") == "0.4")
    check("undeclared ± split to _dispersion + flagged",
          by_id["S04"]["value"] == "88"
          and by_id["S04"].get("value_dispersion") == "5"
          and "compound_kind_unconfirmed" in by_id["S04"]["qc_flag"])
    s08 = [row for row in cleaned if row["sample_id"] == "S08"]
    check("same-day different-time pair not merged, times preserved",
          len(s08) == 2
          and {r0["date"] for r0 in s08}
          == {"2026-01-02T08:30:00", "2026-01-02T20:15:00"}
          and all("key_conflict" in r0["qc_flag"] for r0 in s08))
    check("mojibake repaired, legitimate French unflagged",
          by_id["S10"]["note"] == "café"
          and by_id["S11"]["note"] == "très bien"
          and "encoding_suspect" not in by_id["S11"]["qc_flag"])
    check("metric name variant canonicalised",
          by_id["S12"]["metric"] == "glucose")
    check("decimal comma parsed", by_id["S13"]["value"] == "5.4")
    check("category variant mapped, unknown category flagged",
          by_id["S14"]["group"] == "treatment"
          and "unknown_category" in by_id["S15"]["qc_flag"])
    check("out-of-range retained + flagged",
          by_id["S16"]["value"] == "25"
          and "invalid_out_of_range" in by_id["S16"]["qc_flag"])
    check("unknown-unit cell excluded from glucose stats",
          quality["outliers"]["value|glucose"]
          ["excluded_unknown_scale"] >= 1
          and "unknown_unit" in by_id["S09"]["qc_flag"])
    lim = [c for c in changes if c["row_id"] == 10
           and c["rule_id"].endswith(":below_limit")]
    check("below-limit converted with dictionary factor",
          bool(lim) and "0.111" in lim[0]["reason"],
          lim[0]["reason"] if lim else "no entry")
    check("creatinine mg/dL converted by mined factor",
          by_id["S19"]["value"] == "88.4")
    mr = load(os.path.join(out, "manual_review.json"))["items"]
    issues = {(i["row_id"], i["issue"]) for i in mr}
    check("manual_review covers judgement items with options",
          (21, "invalid_out_of_range") in issues
          and (7, "compound_kind_unconfirmed") in issues
          and all(i["decision_options"] for i in mr)
          and all(i["original_value"] is not None for i in mr))
    imp = quality["impact"]["per_column"]["metric:glucose"]
    check("impact before/after present for glucose",
          imp["before"]["n"] > 0 and imp["after"]["median"] is not None
          and imp["missing_after"] >= 3)
    wo = load(os.path.join(out, "workorder_checklist.json"))
    check("workorder: imputation line conflicts organizer rule",
          wo[4]["status"] == "conflict_organizer_rule"
          and all(e["status"] == "done" for e in wo[:4] + wo[5:]),
          str([(e["index"], e["status"]) for e in wo]))
    filled = [k for k in CONTRACT
              if result.get(k) not in (None, "", [], {})]
    check("Chinese contract fields filled with real content",
          len(filled) == len(CONTRACT), f"{len(filled)}/{len(CONTRACT)}")
    check("contract embeds impact + manual review content",
          isinstance(result.get("处置前后对照"), dict)
          and result["人工确认清单"].get("count") == len(mr))
    verify1 = load(os.path.join(out, "verify.json"))
    chain = [c for c in verify1["checks"]
             if c["check"] == "change_log_chain_continuous"]
    check("change-log chain continuity verified",
          bool(chain) and chain[0]["pass"],
          chain[0]["detail"] if chain else "check absent")

    # ---- phase 2: fix the named need, re-run with --rules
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
    check("phase2 status complete after named fix",
          result2["status"] == "complete",
          f"status={result2['status']} unfilled="
          f"{result2.get('unfilled_contract_fields')}")
    check("phase2 verify gate all_pass", verify2["all_pass"],
          str([c["check"] for c in verify2["checks"] if not c["pass"]]))
    cleaned2 = {row["sample_id"]: row
                for row in read_csv(os.path.join(out2, "cleaned.csv"))}
    check("phase2 mg/L glucose converted then range-flagged",
          cleaned2["S09"]["value"] == "38.85"
          and "invalid_out_of_range" in cleaned2["S09"]["qc_flag"])

    # ---- v3 conservation regression on shipped samples
    for name, rules_f, expect in (
            ("dirty_glucose", "rules.glucose.json", (20, 18, 2)),
            ("aggregate_table", "rules.aggregate.json", (35, 30, 5))):
        tmp = os.path.join(root, name)
        os.makedirs(tmp)
        r = run([sys.executable, SCRIPT, "clean",
                 "--in", os.path.join(HERE, f"{name}.csv"),
                 "--rules", os.path.join(HERE, rules_f),
                 "--out", os.path.join(tmp, "c.csv"),
                 "--quarantine", os.path.join(tmp, "q.csv"),
                 "--log", os.path.join(tmp, "l.json"),
                 "--report", os.path.join(tmp, "r.json")])
        q = load(os.path.join(tmp, "r.json"))
        got = (q["conservation"]["rows_in"],
               q["conservation"]["rows_kept"],
               q["conservation"]["rows_quarantined"])
        check(f"regression {name} conservation {expect}",
              r.returncode == 0 and got == expect, str(got))

    # ---- platform-layout simulation: absolute path, foreign cwd
    sim = os.path.join(root, "sim", "skills", "weekly-skill",
                       "scripts")
    os.makedirs(sim)
    shutil.copy(SCRIPT, os.path.join(sim, "clean_data.py"))
    out3 = os.path.join(root, "output3")
    r = run([sys.executable, os.path.join(sim, "clean_data.py"),
             "run-case", "--input-dir", inp, "--outdir", out3,
             "--workdir", os.path.join(root, "work3")], cwd="/")
    check("platform-layout absolute-path run from foreign cwd",
          r.returncode == 0
          and os.path.exists(os.path.join(out3, "result.json")),
          r.stdout.strip()[-100:])

    print(f"\n{len(FAILURES)} failure(s)" if FAILURES
          else "\nALL CHECKS PASS")
    return 1 if FAILURES else 0


if __name__ == "__main__":
    sys.exit(main())
