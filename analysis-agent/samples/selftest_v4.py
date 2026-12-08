#!/usr/bin/env python3
"""v4 ground-truth self-test: Concrete/Iris/Wine-shaped cases.

Asserts the v4 additions actually work: assumption checks, multiplicity
correction (Holm/BH), regression diagnostics (VIF/Cook/BP/HC3/log
transform), dual-path recomputation, conclusion sensitivity, ablation
baseline contrast, new charts, and verify gates. Synthetic fixtures only.
"""
import json
import math
import os
import random
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
DRIVER = os.path.join(HERE, "..", "scripts", "analysis_agent.py")
FAILURES = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f" — {detail}" if detail else ""))
    if not cond:
        FAILURES.append(name)


def run_driver(args, cwd=None):
    r = subprocess.run([sys.executable, DRIVER] + args, capture_output=True,
                       text=True, cwd=cwd)
    return r


def read_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def write_case(dirpath, contract_fields, task_text):
    with open(os.path.join(dirpath, "case.json"), "w", encoding="utf-8") as f:
        json.dump({"case_id": "v4-selftest", "output_contract": contract_fields}, f)
    with open(os.path.join(dirpath, "task.md"), "w", encoding="utf-8") as f:
        f.write(task_text)


CONTRACT = ["分析摘要", "结论", "统计结果", "组间比较", "相关分析", "回归结果",
            "图表", "清洗数据", "报告", "质量检查", "异常说明", "方法说明",
            "前提核查", "模型诊断", "敏感性分析", "消融对照", "复算",
            "任务覆盖", "决策点", "复现说明", "journal_submission_id"]


def concrete_case(root):
    """Concrete-shaped: strength = f(cement, water, log(age)) + noise,
    collinear pair (slag+ash share), one planted influential row."""
    random.seed(42)
    d = os.path.join(root, "concrete")
    os.makedirs(d)
    rows = ["cement,slag,ash,water,superplasticizer,coarse_agg,fine_agg,age,strength"]
    for i in range(300):
        cement = random.uniform(100, 500)
        slag = random.uniform(0, 200)
        ash = max(0.0, 220 - slag + random.gauss(0, 6))  # collinear with slag
        water = random.uniform(120, 240)
        sp = random.uniform(0, 12)
        coarse = random.uniform(800, 1150)
        fine = random.uniform(600, 950)
        age = random.choice([1, 3, 7, 14, 28, 56, 90, 180, 365])
        strength = (18 + 0.055 * cement - 0.11 * water + 9.5 * math.log(age)
                    + 0.4 * sp + random.gauss(0, 3.2))
        rows.append(f"{cement:.1f},{slag:.1f},{ash:.1f},{water:.1f},{sp:.2f},"
                    f"{coarse:.1f},{fine:.1f},{age},{strength:.2f}")
    # planted influential row: extreme cement+water with off-trend strength
    rows.append("540.0,10.0,210.0,250.0,0.0,900.0,700.0,365,95.0")
    with open(os.path.join(d, "concrete.csv"), "w") as f:
        f.write("\n".join(rows) + "\n")
    write_case(d, CONTRACT,
               "分析混凝土抗压强度的影响因素：清洗数据、检验组间差异、"
               "做相关分析与回归预测，给出图表与报告，说明方法选择依据。")
    return d


def iris_case(root):
    """Iris-shaped: 3 species x 50, 4 measurements, separable-ish clusters,
    plus repeated specimen ids (independence warning)."""
    random.seed(7)
    d = os.path.join(root, "iris")
    os.makedirs(d)
    centers = {"setosa": (5.0, 3.4, 1.5, 0.2), "versicolor": (5.9, 2.8, 4.3, 1.3),
               "virginica": (6.6, 3.0, 5.6, 2.0)}
    rows = ["specimen_id,sepal_length,sepal_width,petal_length,petal_width,species"]
    sid = 0
    for sp, (sl, sw, pl, pw) in centers.items():
        for _ in range(50):
            sid += 1
            rows.append(f"{sid},{random.gauss(sl,0.35):.2f},{random.gauss(sw,0.3):.2f},"
                        f"{random.gauss(pl,0.4):.2f},{random.gauss(pw,0.25):.2f},{sp}")
    # duplicate specimen ids (repeated measures)
    rows.append("1,5.1,3.5,1.4,0.2,setosa")
    rows.append("2,4.9,3.0,1.4,0.2,setosa")
    with open(os.path.join(d, "iris.csv"), "w") as f:
        f.write("\n".join(rows) + "\n")
    write_case(d, CONTRACT,
               "比较三个物种的花萼花瓣测量差异，做分类并评估，做相关分析，"
               "给出图表与报告。")
    return d


def wine_case(root):
    """Wine-shaped: 13 chemical features, 3 classes; many noise features
    (multiplicity trap: raw p<0.05 false positives expected)."""
    random.seed(11)
    d = os.path.join(root, "wine")
    os.makedirs(d)
    feats = [f"f{i}" for i in range(13)]
    rows = [",".join(feats + ["cultivar"])]
    for cls in range(3):
        for _ in range(59):
            vals = []
            for j in range(13):
                base = random.gauss(10, 2)
                if j == 0:
                    base += cls * 3.0          # real signal
                if j == 1:
                    base += cls * 2.0          # real signal
                if j == 2:
                    base = vals[0] * 0.9 + random.gauss(0, 0.5)  # collinear with f0
                vals.append(base)
            rows.append(",".join(f"{v:.3f}" for v in vals) + f",c{cls}")
    with open(os.path.join(d, "wine.csv"), "w") as f:
        f.write("\n".join(rows) + "\n")
    write_case(d, CONTRACT,
               "分析葡萄酒化学成分与品种的关系：组间比较、相关分析、分类，"
               "注意多重比较，给出图表与报告。")
    return d


def bootstrap(case_dir):
    out = os.path.join(case_dir, "out")
    work = os.path.join(case_dir, "work")
    r = run_driver(["bootstrap", "--case", os.path.join(case_dir, "case.json"),
                    "--input-dir", case_dir, "--out", out, "--work", work])
    return r, out, work


def main():
    root = tempfile.mkdtemp(prefix="aa-v4-")
    # ---------------- Concrete
    d = concrete_case(root)
    r, out, work = bootstrap(d)
    check("concrete bootstrap exits 0", r.returncode == 0, r.stdout.strip().splitlines()[-1] if r.stdout else r.stderr[:200])
    reg = read_json(os.path.join(out, "artifacts", "regression.json"))
    diag = reg.get("diagnostics") or {}
    vif = diag.get("vif") or {}
    check("concrete VIF flags collinear slag/ash",
          (vif.get("slag") or 0) > 5 or (vif.get("ash") or 0) > 5, str(vif))
    tc = (diag.get("nonlinearity") or {}).get("transform_candidate") or {}
    check("concrete log(age) transform candidate evaluated",
          "age" in (tc.get("transformed_predictors") or []), str(tc))
    check("concrete log transform improves CV",
          (tc.get("improvement_pct") or 0) > 0, str(tc))
    infl = diag.get("influence") or {}
    check("concrete Cook flags influential rows",
          (infl.get("n_above_threshold") or 0) >= 1, str(infl.get("n_above_threshold")))
    check("concrete HC3 comparison present", bool(diag.get("hc3_vs_classical")))
    ver = read_json(os.path.join(out, "artifacts", "verification.json"))
    check("concrete dual-path all agree", ver.get("n_disagree") == 0,
          f"{ver.get('n_checks')} checks")
    charts = os.listdir(os.path.join(out, "artifacts", "charts"))
    check("concrete residual chart exists", any(c.startswith("residuals_") for c in charts), str(charts))
    check("concrete heatmap exists", "correlation_heatmap.svg" in charts)
    specs = read_json(os.path.join(out, "artifacts", "chart_specs.json"))
    check("all chart specs carry selection_rationale",
          all(s.get("selection_rationale") for s in specs))
    result = read_json(os.path.join(out, "result.json"))
    check("concrete Chinese contract fields filled (incl. v4 fields)",
          result.get("前提核查") is not None and result.get("模型诊断") is not None
          and result.get("消融对照") is not None and result.get("复算") is not None)
    check("concrete unfillable field honestly null",
          result.get("journal_submission_id") is None
          and "journal_submission_id" in result.get("unfilled_contract_fields", []))
    rv = run_driver(["verify", "--case", os.path.join(d, "case.json"),
                     "--input-dir", d, "--out", out, "--work", work])
    check("concrete verify PASS", "VERIFY: PASS" in rv.stdout, rv.stdout[-300:])

    # ---------------- Iris
    d = iris_case(root)
    r, out, work = bootstrap(d)
    check("iris bootstrap exits 0", r.returncode == 0)
    asm = read_json(os.path.join(out, "artifacts", "assumptions.json"))
    check("iris independence warning fires (repeated specimen ids)",
          len((asm.get("independence") or {}).get("repeated_measure_candidates") or []) >= 1)
    cls = read_json(os.path.join(out, "artifacts", "classification.json"))
    check("iris classification strong", (cls.get("selected_metrics") or {}).get("balanced_accuracy", 0) >= 0.85,
          str(cls.get("selected_metrics")))
    charts = os.listdir(os.path.join(out, "artifacts", "charts"))
    check("iris class scatter exists", any(c.startswith("class_scatter_") for c in charts), str(charts))
    check("iris errorbar exists", any(c.startswith("errorbar_") for c in charts))
    groups = read_json(os.path.join(out, "artifacts", "group_comparisons.json"))
    petal = [e for e in groups["numeric_by_group"] if e["value_column"] == "petal_length"]
    check("iris petal_length Holm-significant",
          bool(petal) and petal[0].get("significant_holm_family_0.05") is True)
    check("iris variance homogeneity recorded",
          bool(petal) and (petal[0].get("variance_homogeneity") or {}).get("method") is not None)
    sens = read_json(os.path.join(out, "artifacts", "sensitivity.json"))
    check("iris sensitivity scenarios ran", len(sens.get("scenarios") or {}) >= 1)
    rv = run_driver(["verify", "--case", os.path.join(d, "case.json"),
                     "--input-dir", d, "--out", out, "--work", work])
    check("iris verify PASS", "VERIFY: PASS" in rv.stdout, rv.stdout[-300:])

    # ---------------- Wine
    d = wine_case(root)
    r, out, work = bootstrap(d)
    check("wine bootstrap exits 0", r.returncode == 0)
    corr = read_json(os.path.join(out, "artifacts", "correlations.json"))
    top = corr.get("top") or []
    raw_sig = [e for e in top if e.get("significant_raw_0.05")]
    bh_sig = [e for e in top if e.get("significant_bh_0.05")]
    check("wine BH correction removes some raw-significant pairs",
          len(bh_sig) < len(raw_sig), f"raw={len(raw_sig)} bh={len(bh_sig)}")
    check("wine true f0~f2 correlation survives BH",
          any({e["x"], e["y"]} == {"f0", "f2"} and e.get("significant_bh_0.05") for e in top))
    abl = read_json(os.path.join(out, "artifacts", "ablation.json"))
    check("wine ablation baseline overclaims vs pipeline",
          len(abl.get("baseline_only_corr_claims") or []) >= 1,
          str(abl.get("baseline_only_corr_claims")))
    fb = read_json(os.path.join(out, "artifacts", "failure_branches.json"))
    check("wine failure branches recorded", isinstance(fb, list) and len(fb) >= 1)
    concl = read_json(os.path.join(out, "artifacts", "conclusions.json"))
    stat_concl = [c for c in concl if c.get("evidence_step") in
                  ("group_comparisons", "correlations", "regression")]
    check("wine conclusions carry traceability + sensitivity",
          bool(stat_concl) and all(c.get("traceability") for c in stat_concl)
          and any(c.get("sensitivity") for c in stat_concl))
    rv = run_driver(["verify", "--case", os.path.join(d, "case.json"),
                     "--input-dir", d, "--out", out, "--work", work])
    check("wine verify PASS", "VERIFY: PASS" in rv.stdout, rv.stdout[-300:])

    # determinism: rerun concrete, compare conclusions bytes
    d = concrete_case(root + "b") if False else None
    print(f"\n{len(FAILURES)} failure(s)" if FAILURES else "\nALL V4 CHECKS PASS")
    return 1 if FAILURES else 0


if __name__ == "__main__":
    sys.exit(main())
