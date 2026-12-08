#!/usr/bin/env python3
"""v3 ground-truth self-test for parameter-optimization.

Builds synthetic case inputs with a known true surface and runs the
script's init/build/verify commands exactly as SKILL.md prescribes.

True surface (yield %):
  y = 95 - 0.025(T-185)^2 - 0.05(t-42)^2 - 6(c-2.6)^2
      + 0.012(T-185)(t-42)
True optimum (185, 42, 2.6) -> 95. Temperature is the dominant
parameter; T x t interaction is planted (normalized cross swing 60).
Agitation has no effect and is constant (400 rpm) in all runs ->
must come out as no_evidence with an exploration design.
Hard constraint: T + 10c <= 235. Noise sigma=0.7 (seeded).

Materials are deliberately messy: prose domains + linear constraint
in task.md, 14 runs in a unit-header CSV, 10 more in a Markdown
table, candidates in JSON, one binary .pdf placeholder.
"""
import csv
import json
import math
import os
import random
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(HERE, "..", "scripts", "optimize_params.py")
ROOT = "/tmp/po-v3-test"


def true_y(T, t, c):
    return 95 - 0.025 * (T - 185) ** 2 - 0.05 * (t - 42) ** 2 - 6 * (c - 2.6) ** 2 \
        + 0.012 * (T - 185) * (t - 42)


def run_cmd(args, cwd=None):
    r = subprocess.run([sys.executable, SCRIPT] + args, capture_output=True,
                       text=True, cwd=cwd)
    return r


def make_runs():
    rng = random.Random(42)
    pts = []
    for T in (130, 150, 170, 190, 210):
        pts.append((T, 30, 1.5))
    for t in (15, 30, 45, 55):
        pts.append((150, t, 1.5))
    for c in (0.75, 1.5, 2.25, 3.0, 3.5):
        pts.append((150, 30, c))
    pts += [(170, 45, 2.0), (190, 35, 2.75), (160, 50, 3.25),
            (200, 48, 2.25), (140, 25, 2.0)]
    pts += [(175, 38, 2.25)] * 3  # replicates
    rows = []
    for (T, t, c) in pts:
        y = round(true_y(T, t, c) + rng.gauss(0, 0.7), 2)
        rows.append((T, t, c, 400, y))
    rows.append((230, 40, 2.0, 400, round(true_y(220, 40, 2.0), 2)))  # infeasible T
    rows.append((175, 38, 2.2, 400, None))  # missing response
    return rows  # 24 rows


TASK_MD = """# 实验参数优化任务

目标：最大化产率。产率用 GC 内标法测定，可接受波动 1.5 个百分点。

## 设备与材料约束

- 温度 120–220 °C，步进 5 °C（反应釜量程）。
- 反应时间 10–60 min。
- 催化剂浓度 0.5–4.0 g/L。
- 搅拌转速 200–800 rpm。
- 热安全约束：T + 10c ≤ 235（温度与催化剂量的热安全不等式）。

## 预算

总预算 15000 元，每次实验成本约 200 元。

## 当前参数

当前参数：温度=150，反应时间=30，催化剂浓度=1.5，搅拌转速=400。

历史实验记录见 history.csv 与 extra_runs.md；候选方案见 candidates.json。
"""

CASE = {
    "case_id": "v3-synthetic-case",
    "output_contract": ["experiment_plan", "evidence_and_risks", "confirmation_items",
                        "recommended_parameters", "key_parameters", "parameter_advice",
                        "search_strategy", "stopping_criteria", "cost_estimate"],
}


def write_input(base, task_md=TASK_MD, with_runs=True, with_candidates=True):
    inp = os.path.join(base, "input")
    os.makedirs(inp, exist_ok=True)
    with open(os.path.join(inp, "case.json"), "w", encoding="utf-8") as f:
        json.dump(CASE, f, ensure_ascii=False, indent=2)
    with open(os.path.join(inp, "task.md"), "w", encoding="utf-8") as f:
        f.write(task_md)
    if with_runs:
        rows = make_runs()
        with open(os.path.join(inp, "history.csv"), "w", encoding="utf-8", newline="") as f:
            w = csv.writer(f)
            w.writerow(["温度（°C）", "反应时间（min）", "催化剂浓度（g/L）", "搅拌转速（rpm）", "产率（%）"])
            for r in rows[:14]:
                w.writerow([r[0], r[1], r[2], r[3], "" if r[4] is None else r[4]])
        with open(os.path.join(inp, "extra_runs.md"), "w", encoding="utf-8") as f:
            f.write("# 补充实验记录\n\n| 温度（°C） | 反应时间（min） | 催化剂浓度（g/L） | 搅拌转速（rpm） | 产率（%） |\n")
            f.write("|---|---|---|---|---|\n")
            for r in rows[14:]:
                f.write(f"| {r[0]} | {r[1]} | {r[2]} | {r[3]} | {'' if r[4] is None else r[4]} |\n")
    if with_candidates:
        cands = [{"name": "plan_X", "settings": {"温度": 190, "反应时间": 45, "催化剂浓度": 3.0, "搅拌转速": 400}},
                 {"name": "plan_Y", "settings": {"温度": 215, "反应时间": 40, "催化剂浓度": 3.5, "搅拌转速": 400}}]
        with open(os.path.join(inp, "candidates.json"), "w", encoding="utf-8") as f:
            json.dump(cands, f, ensure_ascii=False, indent=2)
    with open(os.path.join(inp, "equipment_manual.pdf"), "wb") as f:
        f.write(b"%PDF-1.4 fake binary placeholder\n")
    return inp


def load(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


FAILURES = []


def check(name, cond, detail=""):
    print(f"{'PASS' if cond else 'FAIL'}: {name} {detail}")
    if not cond:
        FAILURES.append(name)


def main():
    if os.path.exists(ROOT):
        shutil.rmtree(ROOT)
    os.makedirs(ROOT)

    # ---------- T1/T2: mining + lazy-agent path
    base = os.path.join(ROOT, "main")
    inp = write_input(base)
    work, out = os.path.join(base, "work"), os.path.join(base, "out")
    r = run_cmd(["init", "--input-dir", inp, "--work-dir", work, "--out-dir", out])
    print(r.stdout)
    check("T1 init exit 0", r.returncode == 0, r.stderr[-300:])
    report = load(os.path.join(out, "mining_report.json"))
    result = load(os.path.join(out, "result.json"))
    pnames = [p["name"] for p in report["parameters"]]
    check("T1 parameters mined", pnames == ["温度", "反应时间", "催化剂浓度", "搅拌转速"], str(pnames))
    tp = next(p for p in report["parameters"] if p["name"] == "温度")
    check("T1 temperature domain from prose", tp["domain"] == [120.0, 220.0] and tp["basis"] == "provided"
          and tp["confidence"] == "high", str(tp))
    cons = report["constraints"]
    check("T1 linear constraint mined", len(cons) == 1 and cons[0]["coeffs"] == {"温度": 1.0, "催化剂浓度": 10.0}
          and cons[0]["rhs"] == 235.0, str(cons))
    check("T1 response direction", report["response"]["name"] == "产率"
          and report["response"]["direction"] == "maximize"
          and not report["response"]["direction_defaulted"], str(report["response"]))
    check("T1 runs merged 24", report["runs_merged"] == 24, str(report["runs_merged"]))
    ev = load(os.path.join(out, "evidence_table.json"))
    anchors = " ".join(e["source_anchor"] for e in ev)
    check("T1 anchors from both files", "history.csv" in anchors and "extra_runs.md" in anchors)
    disps = [e["disposition"] for e in ev]
    check("T1 dispositions", disps.count("excluded_infeasible") == 1
          and disps.count("excluded_missing_response") == 1, str(disps))
    check("T1 baseline mined", (report["baseline"] or {}).get("settings", {}).get("温度") == 150.0,
          str(report["baseline"]))
    check("T1 pdf listed unmined", any("equipment_manual.pdf" in f["file"] for f in report["files_not_mined"]))

    recs = result["recommendations"]
    check("T2 lazy bundle has recommendations", len(recs) >= 4, f"{len(recs)}")
    check("T2 all recommendations feasible", all(not x["feasibility"]["violations"] for x in recs))
    best_true = max(true_y(x["settings"]["温度"], x["settings"]["反应时间"], x["settings"]["催化剂浓度"])
                    for x in recs)
    check("T2 best recommendation true yield >= 90", best_true >= 90, f"{best_true:.2f}")
    pa = {x["name"]: x for x in result["parameter_advice"]}
    check("T2 parameter advice covers 4", len(pa) == 4)
    agit = pa["搅拌转速"]
    check("T2 agitation no_evidence + levels", agit["evidence_status"] == "no_evidence"
          and len(agit["validation"]["levels"]) >= 4, str(agit["validation"]))
    check("T2 temperature is key #1", result["key_parameters"]["ranking"][0]["parameter"] == "温度",
          str(result["key_parameters"]["ranking"]))
    notable = [x for x in result["evidence_and_risks"]["interactions"] if x.get("notable")]
    check("T2 T x t interaction notable", any(set(x["parameters"]) == {"温度", "反应时间"} for x in notable),
          str(notable))
    cand = {c["name"]: c for c in result["experiment_plan"]["candidate_evaluation"]}
    check("T2 plan_Y rejected infeasible", cand["plan_Y"]["feasible"] is False, str(cand.get("plan_Y")))
    check("T2 plan_X feasible", cand["plan_X"]["feasible"] is True)
    check("T2 missing names agitation", any("搅拌转速" in m for m in result["missing"]))
    check("T2 contract fields filled", result["unfilled_contract_fields"] == [],
          str(result["unfilled_contract_fields"]))
    r = run_cmd(["--verify", "--out-dir", out])
    check("T2 verify PASS", r.returncode == 0 and "VERIFY PASS" in r.stdout, r.stdout.strip())

    # ---------- T3: build after agent fix (variant: no T range in prose)
    base2 = os.path.join(ROOT, "fix")
    task2 = TASK_MD.replace("- 温度 120–220 °C，步进 5 °C（反应釜量程）。", "- 温度（反应釜量程见设备手册）。")
    inp2 = write_input(base2, task_md=task2)
    work2, out2 = os.path.join(base2, "work"), os.path.join(base2, "out")
    r = run_cmd(["init", "--input-dir", inp2, "--work-dir", work2, "--out-dir", out2])
    res2 = load(os.path.join(out2, "result.json"))
    check("T3 derived T domain flagged", any("温度" in m and "domain" in m for m in res2["missing"]),
          str(res2["missing"]))
    dom = load(os.path.join(work2, "domains.json"))
    for p in dom["parameters"]:
        if p["name"] == "温度":
            p["min"], p["max"], p["basis"] = 120, 220, "provided"
    with open(os.path.join(work2, "domains.json"), "w", encoding="utf-8") as f:
        json.dump(dom, f, ensure_ascii=False, indent=2)
    r = run_cmd(["build", "--work-dir", work2, "--out-dir", out2,
                 "--case", os.path.join(inp2, "case.json")])
    res2b = load(os.path.join(out2, "result.json"))
    check("T3 build drops reviewed item", not any("温度" in m and "domain" in m for m in res2b["missing"]),
          str(res2b["missing"]))
    check("T3 build recommendations feasible", all(not x["feasibility"]["violations"]
                                                   for x in res2b["recommendations"]))
    r = run_cmd(["--verify", "--out-dir", out2])
    check("T3 verify PASS", r.returncode == 0, r.stdout.strip())

    # ---------- T4: legacy regression on v2 ground truth
    out4 = os.path.join(ROOT, "legacy")
    r = run_cmd(["--runs", os.path.join(HERE, "prior_runs.csv"),
                 "--domains", os.path.join(HERE, "domains.json"),
                 "--candidates", os.path.join(HERE, "candidates.json"),
                 "--batch", "6", "--out-dir", out4])
    res4 = load(os.path.join(out4, "result.json"))
    opt = res4["evidence_and_risks"]["surrogate"]["predicted_optimum"]
    y_true = 100 - 0.02 * (opt["temperature_C"] - 180) ** 2 - 0.5 * (opt["time_min"] - 40) ** 2 \
        - 8 * (opt["catalyst_g_L"] - 2.5) ** 2 + 0.01 * (opt["temperature_C"] - 180) * (opt["time_min"] - 40)
    check("T4 legacy optimum true yield >= 99", y_true >= 99, f"{y_true:.2f} at {opt}")
    r = run_cmd(["--verify", "--out-dir", out4])
    check("T4 legacy verify PASS", r.returncode == 0, r.stdout.strip())

    # ---------- T5: determinism
    out5 = os.path.join(ROOT, "main2", "out")
    work5 = os.path.join(ROOT, "main2", "work")
    run_cmd(["init", "--input-dir", inp, "--work-dir", work5, "--out-dir", out5])
    a = open(os.path.join(out, "result.json"), "rb").read()
    b = open(os.path.join(out5, "result.json"), "rb").read()
    check("T5 determinism byte-identical result.json", a == b)

    # ---------- T6: prose-only input
    base6 = os.path.join(ROOT, "prose")
    inp6 = write_input(base6, with_runs=False, with_candidates=False)
    work6, out6 = os.path.join(base6, "work"), os.path.join(base6, "out")
    r = run_cmd(["init", "--input-dir", inp6, "--work-dir", work6, "--out-dir", out6])
    res6 = load(os.path.join(out6, "result.json"))
    check("T6 prose-only recommendations exist", len(res6["recommendations"]) >= 4,
          f"{len(res6['recommendations'])}")
    check("T6 all params no_evidence with levels",
          all(x["evidence_status"] == "no_evidence" and len(x["validation"]["levels"]) >= 2
              for x in res6["parameter_advice"]), str([x["name"] for x in res6["parameter_advice"]]))
    check("T6 missing names absent runs", any("no prior runs" in m for m in res6["missing"]))
    r = run_cmd(["--verify", "--out-dir", out6])
    check("T6 verify PASS", r.returncode == 0, r.stdout.strip())

    # ---------- T7: constraint conflict from prose
    base7 = os.path.join(ROOT, "conflict")
    task7 = TASK_MD.replace("热安全约束：T + 10c ≤ 235（温度与催化剂量的热安全不等式）。",
                            "热安全约束：T + 10c ≤ 150。工艺要求温度不低于 200 °C。")
    inp7 = write_input(base7, task_md=task7)
    work7, out7 = os.path.join(base7, "work"), os.path.join(base7, "out")
    r = run_cmd(["init", "--input-dir", inp7, "--work-dir", work7, "--out-dir", out7])
    res7 = load(os.path.join(out7, "result.json"))
    check("T7 conflict mode", res7["experiment_plan"]["mode"] == "constraint_conflict",
          res7["experiment_plan"]["mode"])
    check("T7 relaxation options flagged", any(x["kind"] == "relaxation_option"
                                               for x in res7["recommendations"]))
    r = run_cmd(["--verify", "--out-dir", out7])
    check("T7 verify PASS", r.returncode == 0, r.stdout.strip())

    # ---------- T8: platform layout simulation (verbatim SKILL.md commands)
    sim = os.path.join(ROOT, "sim")
    skill_dir = os.path.join(sim, "weekly-skill")
    shutil.copytree(os.path.join(HERE, ".."), skill_dir)
    sim_inp = write_input(sim)
    sim_work, sim_out = os.path.join(sim, "work"), os.path.join(sim, "out")
    script = os.path.join(skill_dir, "scripts", "optimize_params.py")
    r = subprocess.run([sys.executable, script, "init", "--input-dir", sim_inp,
                        "--work-dir", sim_work, "--out-dir", sim_out],
                       capture_output=True, text=True, cwd="/tmp")
    check("T8 sim init", r.returncode == 0, r.stderr[-200:])
    r = subprocess.run([sys.executable, script, "build", "--work-dir", sim_work,
                        "--out-dir", sim_out, "--case", os.path.join(sim_inp, "case.json")],
                       capture_output=True, text=True, cwd="/tmp")
    check("T8 sim build", r.returncode == 0, r.stderr[-200:])
    r = subprocess.run([sys.executable, script, "--verify", "--out-dir", sim_out],
                       capture_output=True, text=True, cwd="/tmp")
    check("T8 sim verify PASS", r.returncode == 0 and "VERIFY PASS" in r.stdout, r.stdout.strip())

    print(f"\n{'ALL PASS' if not FAILURES else 'FAILURES: ' + ', '.join(FAILURES)}")
    return 1 if FAILURES else 0


if __name__ == "__main__":
    sys.exit(main())
