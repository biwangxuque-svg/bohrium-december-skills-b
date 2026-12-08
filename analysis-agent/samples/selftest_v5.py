#!/usr/bin/env python3
"""v5 ground-truth self-test: synthesis layer (plan / interpretation /
chart-conclusion map / uncertainty grading / headline answers).

Reuses the v4 Concrete/Iris/Wine-shaped fixtures and asserts the v5
additions on top: explicit analysis plan with dependencies and
completion criteria, per-conclusion interpretation with declared
magnitude bands, direct/context chart mapping, uncertainty grades
consistent with the declared rules, headline answers quoting real
results, verify gates catching tampering, and byte determinism of the
synthesis artifacts. Synthetic fixtures only.
"""
import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from selftest_v4 import concrete_case, iris_case, wine_case, read_json, CONTRACT

DRIVER = os.path.join(HERE, "..", "scripts", "analysis_agent.py")
FAILURES = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f" — {detail}" if detail else ""))
    if not cond:
        FAILURES.append(name)


def run_driver(args, cwd=None):
    return subprocess.run([sys.executable, DRIVER] + args,
                          capture_output=True, text=True, cwd=cwd)


def bootstrap(case_dir):
    out = os.path.join(case_dir, "out")
    work = os.path.join(case_dir, "work")
    r = run_driver(["bootstrap", "--case", os.path.join(case_dir, "case.json"),
                    "--input-dir", case_dir, "--out", out, "--work", work])
    return r, out, work


def verify(case_dir, out, work):
    return run_driver(["verify", "--case", os.path.join(case_dir, "case.json"),
                       "--input-dir", case_dir, "--out", out, "--work", work])


def v5_assertions(tag, out):
    plan = read_json(os.path.join(out, "artifacts", "analysis_plan.json"))
    steps = plan.get("steps") or []
    ids = [s["step"] for s in steps]
    check(f"{tag} plan covers executed chain incl. synthesis",
          "synthesis" in ids and "inventory" in ids and "self_check" in ids,
          str(ids))
    order = {s: i for i, s in enumerate(ids)}
    deps_ok = all(order[d] < order[s["step"]]
                  for s in steps for d in s.get("depends_on") or [])
    check(f"{tag} plan dependencies point backwards", deps_ok)
    check(f"{tag} plan criteria + stages present",
          all(s.get("completion_criteria") for s in steps)
          and len(plan.get("stages") or []) == 5
          and (plan.get("automation") or {}).get("manual_interventions_required") == 0)
    concl = read_json(os.path.join(out, "artifacts", "conclusions.json"))
    stat = [c for c in concl if c.get("evidence_step") in
            ("group_comparisons", "correlations", "regression",
             "classification", "time_series")]
    check(f"{tag} statistical conclusions interpreted",
          bool(stat) and all((c.get("interpretation") or {}).get("effect_magnitude")
                             and (c.get("interpretation") or {}).get("practical_meaning")
                             and (c.get("interpretation") or {}).get("direct_answer")
                             for c in stat))
    check(f"{tag} conclusions graded with change conditions",
          all(c.get("strength_grade") in ("strong", "moderate", "weak", "not_computable")
              and c.get("what_would_change") for c in concl))
    cmap = read_json(os.path.join(out, "artifacts", "chart_conclusion_map.json"))
    cov = cmap.get("coverage") or {}
    check(f"{tag} chart map has direct support",
          cov.get("charts_supporting", 0) >= 1
          and cov.get("conclusions_with_charts", 0) >= 1, str(cov))
    check(f"{tag} histograms are context, not direct support",
          all(e.get("role") != "supporting"
              for e in cmap.get("charts", []) if e.get("type") == "histogram"))
    unc = read_json(os.path.join(out, "artifacts", "uncertainty_summary.json"))
    check(f"{tag} uncertainty counts reconcile",
          sum((unc.get("counts") or {}).values()) == len(concl), str(unc.get("counts")))
    by_id = {c["id"]: c for c in concl}
    check(f"{tag} uncertainty grades match conclusions",
          all(by_id[ce["id"]]["strength_grade"] == ce["grade"]
              for ce in unc.get("conclusions", [])))
    ha = read_json(os.path.join(out, "artifacts", "headline_answers.json"))
    result = read_json(os.path.join(out, "result.json"))
    check(f"{tag} headline answers mirror coverage",
          len(ha) == len(result.get("task_coverage") or [])
          and all((h.get("answer") or "").strip() for h in ha))
    check(f"{tag} result.json carries synthesis top-level keys",
          bool(result.get("analysis_plan")) and bool(result.get("chart_conclusion_map"))
          and bool(result.get("uncertainty_summary")) and bool(result.get("headline_answers")))
    return concl, unc, cmap, ha


def main():
    root = tempfile.mkdtemp(prefix="aa-v5-")

    # ---------------- Concrete
    d = concrete_case(root)
    r, out, work = bootstrap(d)
    check("concrete bootstrap exits 0", r.returncode == 0,
          r.stdout.strip().splitlines()[-1] if r.stdout else r.stderr[:200])
    concl, unc, cmap, ha = v5_assertions("concrete", out)
    reg_c = [c for c in concl if c.get("evidence_step") == "regression"]
    check("concrete regression interpretation has importance ranking",
          bool(reg_c) and bool((reg_c[0].get("interpretation") or {})
                               .get("predictor_importance_standardized")))
    check("concrete regression direct answer quotes R²",
          bool(reg_c) and "R²=" in (reg_c[0]["interpretation"]["direct_answer"]))
    check("concrete residual chart directly supports regression",
          bool(reg_c) and any("residuals_" in f
                              for f in reg_c[0].get("supporting_charts") or []))
    reg_answer = [h for h in ha if "回归" in (h.get("ask") or "")]
    check("concrete headline regression answer quotes model result",
          bool(reg_answer) and "R²=" in reg_answer[0]["answer"],
          (reg_answer[0]["answer"][:160] if reg_answer else "no regression ask"))
    rv = verify(d, out, work)
    check("concrete verify PASS", "VERIFY: PASS" in rv.stdout, rv.stdout[-400:])
    for gate in ("analysis_plan_complete", "conclusions_interpreted",
                 "chart_conclusion_map_consistent", "uncertainty_summary_consistent",
                 "headline_answers_present"):
        check(f"concrete gate {gate} PASS", f"PASS {gate}" in rv.stdout)

    # determinism: rebuild the identical fixture (fixed seed) in a fresh
    # root so the rerun sees the same inputs, then compare synthesis bytes
    d2 = concrete_case(root + "-rerun")
    r2, out2, work2 = bootstrap(d2)
    check("concrete rerun exits 0", r2.returncode == 0)
    for name in ("analysis_plan.json", "chart_conclusion_map.json",
                 "uncertainty_summary.json", "headline_answers.json",
                 "conclusions.json"):
        b1 = open(os.path.join(out, "artifacts", name), "rb").read()
        b2 = open(os.path.join(out2, "artifacts", name), "rb").read()
        check(f"concrete determinism {name}", b1 == b2)

    # tamper: break a grade in uncertainty_summary -> verify must FAIL
    unc_path = os.path.join(out, "artifacts", "uncertainty_summary.json")
    unc_obj = read_json(unc_path)
    unc_obj["conclusions"][0]["grade"] = "weak" \
        if unc_obj["conclusions"][0]["grade"] != "weak" else "strong"
    with open(unc_path, "w", encoding="utf-8") as f:
        json.dump(unc_obj, f, ensure_ascii=False)
    rv = verify(d, out, work)
    check("tampered uncertainty grade fails verify",
          "FAIL uncertainty_summary_consistent" in rv.stdout
          and "VERIFY: FAIL" in rv.stdout, rv.stdout[-300:])

    # ---------------- Iris
    d = iris_case(root)
    r, out, work = bootstrap(d)
    check("iris bootstrap exits 0", r.returncode == 0)
    concl, unc, cmap, ha = v5_assertions("iris", out)
    cls_c = [c for c in concl if c.get("evidence_step") == "classification"]
    check("iris classification graded strong (bal acc >= 0.9)",
          bool(cls_c) and cls_c[0].get("strength_grade") == "strong",
          str([(c["id"], c.get("strength_grade")) for c in cls_c]))
    petal = [c for c in concl if c.get("evidence_step") == "group_comparisons"
             and (c.get("traceability") or {}).get("value_column") == "petal_length"]
    check("iris petal_length downgraded by independence warning",
          bool(petal) and petal[0].get("strength_grade") == "moderate"
          and any("independence" in f for f in petal[0].get("grade_factors") or []),
          str([(c["id"], c.get("strength_grade"), c.get("grade_factors")) for c in petal]))
    check("iris class scatter directly supports classification",
          bool(cls_c) and any("class_scatter_" in f
                              for f in cls_c[0].get("supporting_charts") or []))
    rv = verify(d, out, work)
    check("iris verify PASS", "VERIFY: PASS" in rv.stdout, rv.stdout[-400:])

    # ---------------- Wine
    d = wine_case(root)
    r, out, work = bootstrap(d)
    check("wine bootstrap exits 0", r.returncode == 0)
    concl, unc, cmap, ha = v5_assertions("wine", out)
    true_pair = [c for c in concl if c.get("evidence_step") == "correlations"
                 and {(c.get("traceability") or {}).get("x"),
                      (c.get("traceability") or {}).get("y")} == {"f0", "f2"}]
    check("wine true pair graded strong/moderate, not weak",
          bool(true_pair) and true_pair[0].get("strength_grade") in ("strong", "moderate"),
          str([(c["id"], c.get("strength_grade")) for c in true_pair]))
    raw_only = [c for c in concl if c.get("evidence_step") == "correlations"
                and c.get("significant_at_0.05") and c.get("significant_adjusted") is False]
    check("wine raw-only correlations graded weak",
          all(c.get("strength_grade") == "weak" for c in raw_only),
          f"{len(raw_only)} raw-only pairs")
    check("wine heatmap directly supports surviving pairs",
          bool(true_pair) and any("correlation_heatmap" in f
                                  for f in true_pair[0].get("supporting_charts") or []))
    rv = verify(d, out, work)
    check("wine verify PASS", "VERIFY: PASS" in rv.stdout, rv.stdout[-400:])

    # ---------------- lazy path: bootstrap only, foreign cwd, fresh shell
    d = iris_case(root + "-lazy")
    out = os.path.join(d, "out")
    work = os.path.join(d, "work")
    r = subprocess.run(
        f'python3 "{DRIVER}" bootstrap --case "{d}/case.json" '
        f'--input-dir "{d}" --out "{out}" --work "{work}"',
        shell=True, capture_output=True, text=True, cwd="/")
    check("lazy path (bootstrap only, cwd=/) exits 0", r.returncode == 0,
          (r.stdout or r.stderr)[:200])
    check("lazy path synthesis artifacts present",
          all(os.path.exists(os.path.join(out, "artifacts", n)) for n in
              ("analysis_plan.json", "chart_conclusion_map.json",
               "uncertainty_summary.json", "headline_answers.json")))
    rv = verify(d, out, work)
    check("lazy path verify PASS", "VERIFY: PASS" in rv.stdout, rv.stdout[-300:])

    # ---------------- decide rebuild: no stale charts; fill preserves keys
    r = run_driver(["decide", "--case", os.path.join(d, "case.json"),
                    "--input-dir", d, "--out", out, "--work", work,
                    "--outlier-policy", "exclude_iqr"])
    check("decide rebuild exits 0", r.returncode == 0, (r.stdout or "")[-200:])
    rv = verify(d, out, work)
    check("verify PASS after decide (no stale charts)",
          "VERIFY: PASS" in rv.stdout, rv.stdout[-400:])
    r = run_driver(["fill", "--case", os.path.join(d, "case.json"),
                    "--input-dir", d, "--out", out, "--work", work])
    check("fill exits 0", r.returncode == 0)
    result = read_json(os.path.join(out, "result.json"))
    check("fill preserves synthesis top-level keys",
          bool((result.get("uncertainty_summary") or {}).get("counts"))
          and bool(result.get("analysis_plan"))
          and len(result.get("headline_answers") or []) >= 1)
    rv = verify(d, out, work)
    check("verify PASS after fill", "VERIFY: PASS" in rv.stdout, rv.stdout[-300:])

    print(f"\n{len(FAILURES)} failure(s)" if FAILURES else "\nALL V5 CHECKS PASS")
    return 1 if FAILURES else 0


if __name__ == "__main__":
    sys.exit(main())
