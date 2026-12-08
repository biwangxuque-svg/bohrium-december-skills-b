#!/usr/bin/env python3
"""v3 truth-suite self-test for stats_analysis.py.

Covers the v3 changes: one-command run-case discovery, task-aware auto-plan
(regression detection, conservative ID detection, full correlation screen),
effect-size CIs for omnibus/categorical effects, HC3 robust regression
inference + influence sensitivity, family-wise multiplicity, core/optional
status semantics, Chinese contract-field mapping, and descriptive
categorical/date/censored accounting. Deterministic (seeded).
Run: python3 samples/v3_selftest.py
"""
import csv, json, math, os, random, sqlite3, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(HERE, "..", "scripts", "stats_analysis.py")
TMP = tempfile.mkdtemp(prefix="sa_v3_test_")
FAILURES = []

def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f" — {detail}" if detail else ""))
    if not cond:
        FAILURES.append(name)

def run_cli(args):
    return subprocess.run([sys.executable, SCRIPT] + args, capture_output=True, text=True)

def write_csv(path, header, rows):
    with open(path, "w", newline="") as f:
        w = csv.writer(f); w.writerow(header); w.writerows(rows)

def load_results(outdir):
    with open(os.path.join(outdir, "results.json")) as f:
        return json.load(f)

rng = random.Random(20261209)

# ---------------------------------------------------------------- V1 Concrete-like regression via run-case
# strength = 10 + 0.08*cement - 0.12*water + 0.15*age + noise; heteroscedastic noise
inp = os.path.join(TMP, "concrete_input"); os.makedirs(inp)
db = os.path.join(inp, "concrete.db")
con = sqlite3.connect(db)
con.execute("CREATE TABLE concrete (cement REAL, water REAL, age REAL, strength REAL)")
for _ in range(400):
    cement = rng.uniform(100, 500); water = rng.uniform(120, 250); age = rng.choice([3, 7, 28, 56, 90])
    noise_sd = 1.0 + cement/100.0  # heteroscedastic
    strength = 10 + 0.08*cement - 0.12*water + 0.15*age + rng.gauss(0, noise_sd)
    con.execute("INSERT INTO concrete VALUES (?,?,?,?)", (cement, water, age, round(strength, 3)))
con.commit(); con.close()
case = {"case_id": "V3-CONCRETE",
        "output_contract": ["case_id", "status", "analyses", "effect_sizes", "interpretations",
                            "figures", "results_table", "data_quality", "methods", "uncertainties",
                            "reproducibility", "descriptives", "结论", "样本量", "假设检验", "图表选择"]}
json.dump(case, open(os.path.join(inp, "case.json"), "w"))
open(os.path.join(inp, "task.md"), "w").write(
    "# Task\nAnalyse the concrete dataset: describe the variables, model compressive "
    "strength (strength, MPa) from the mixture ingredients, and report effect sizes with intervals.\n")
open(os.path.join(inp, "dictionary.md"), "w").write(
    "cement: kg/m3\nwater: kg/m3\nage: days\nstrength: MPa\n")
out = os.path.join(TMP, "concrete_out")
r = run_cli(["run-case", "--input-dir", inp, "--work-dir", os.path.join(TMP, "w1"), "--out", out])
check("V1 run-case exit 0", r.returncode == 0, (r.stdout + r.stderr)[-400:])
res = load_results(out)["analyses"]
reg = next((a for a in res if a["kind"] == "regression" and a["name"] == "regression_strength"), None)
check("V1 auto-plan detected strength regression", reg is not None,
      str([a["name"] for a in res]))
if reg:
    coefs = {c["term"]: c for c in reg["coefficients"]}
    check("V1 cement coef recovered (CI covers 0.08)",
          coefs["cement"]["headline_ci95"][0] <= 0.08 <= coefs["cement"]["headline_ci95"][1],
          f"est={coefs['cement']['estimate']:.4f}")
    check("V1 water coef recovered (CI covers -0.12)",
          coefs["water"]["headline_ci95"][0] <= -0.12 <= coefs["water"]["headline_ci95"][1],
          f"est={coefs['water']['estimate']:.4f}")
    check("V1 HC3 inference reported", all("se_hc3" in c for c in reg["coefficients"]))
    check("V1 partial R2 reported", "partial_r_squared" in coefs["cement"])
    check("V1 influence diagnostics present", reg.get("influence", {}).get("max_cooks_d") is not None)
result = json.load(open(os.path.join(out, "result.json")))
check("V1 Chinese contract fields filled (结论/样本量/假设检验/图表选择)",
      all(result.get(f) for f in ["结论", "样本量", "假设检验", "图表选择"]),
      str(result.get("unfilled_contract_fields")))
check("V1 status complete (core done, contract filled)", result["status"] == "complete",
      f"status={result['status']} unfilled={result['unfilled_contract_fields']}")
fd = json.load(open(os.path.join(out, "field_dictionary.json")))
check("V1 units parsed from dictionary", fd.get("declared_units", {}).get("strength") == "MPa",
      str(fd.get("declared_units")))
check("V1 reproduce.sh + correlation artifacts exist",
      os.path.exists(os.path.join(out, "reproduce.sh")) and
      os.path.exists(os.path.join(out, "correlation_matrix.csv")))
v = run_cli(["verify", "--case", os.path.join(inp, "case.json"), "--out", out])
check("V1 verify PASS", v.returncode == 0, v.stdout.strip()[-200:])

# ---------------------------------------------------------------- V2 Iris-like k-group effect CI + pairwise
rows = [["id", "sepal", "petal", "species"]]
rid = 0
for sp, (sm, pm) in {"setosa": (5.0, 1.5), "versicolor": (6.0, 4.3), "virginica": (6.6, 5.6)}.items():
    for _ in range(50):
        rid += 1
        rows.append([rid, round(rng.gauss(sm, 0.35), 3), round(rng.gauss(pm, 0.2), 3), sp])
write_csv(f"{TMP}/iris.csv", rows[0], rows[1:])
spec = {"research_question": "iris", "design": {"type": "observational", "causal_claims_allowed": False},
        "alpha": 0.05, "missing_tokens": ["", "NA"],
        "analyses": [{"name": "petal_by_species", "kind": "k_group", "outcome": "petal",
                      "group": "species", "primary": True, "tier": "core", "family": "group_comparisons"}]}
json.dump(spec, open(f"{TMP}/iris.json", "w"))
run_cli(["--data", f"{TMP}/iris.csv", "--spec", f"{TMP}/iris.json", "--out", f"{TMP}/irisout"])
res = load_results(f"{TMP}/irisout")["analyses"][0]
eff = res["headline_effect"]
check("V2 omnibus effect has bootstrap CI", eff.get("ci95") is not None and eff["ci95"][0] > 0.5,
      f"est={eff.get('estimate')} ci={eff.get('ci95')}")
check("V2 pairwise follow-ups all Holm-significant",
      all(p["p_holm"] < 0.05 for p in res["pairwise_followups_holm"]))
check("V2 interpretation names surviving pairs", "survive Holm" in res["interpretation"])
check("V2 residual normality reported", "residual_normality" in res["assumption_checks"])
check("V2 conclusion strength present", "conclusion_strength" in res)

# ---------------------------------------------------------------- V3 unique continuous column is NOT an id; full correlation screen
rows = [["proline", "alcohol", "hue", "class"]]
for i in range(120):
    proline = 400 + i*3.7 + rng.gauss(0, 5)   # all-distinct continuous
    alcohol = 11 + (proline-600)/400 + rng.gauss(0, 0.3)
    hue = rng.gauss(1.0, 0.2)
    rows.append([round(proline, 2), round(alcohol, 3), round(hue, 3), 1 + (i % 3)])
write_csv(f"{TMP}/wine.csv", rows[0], rows[1:])
r = run_cli(["--data", f"{TMP}/wine.csv", "--auto-plan", "--out", f"{TMP}/wineout"])
res = load_results(f"{TMP}/wineout")["analyses"]
names = [a["name"] for a in res]
check("V3 proline not misclassified as id (group comparison exists)",
      "proline_by_class" in names, str(names[:6]))
corrs = [a for a in res if a["kind"] == "correlation"]
check("V3 all 3 correlation pairs screened", len(corrs) == 3, f"n={len(corrs)}")
check("V3 correlations carry family-adjusted p",
      all("p_adj_family" in a for a in corrs))
check("V3 planted proline-alcohol association detected after BH",
      any(a["name"] == "corr_proline_vs_alcohol" and a["p_adj_family"] < 0.05 for a in corrs))
check("V3 correlation heatmap produced",
      os.path.exists(f"{TMP}/wineout/fig_correlation_heatmap.svg"))
check("V3 correlation screen CSV produced",
      os.path.exists(f"{TMP}/wineout/correlation_screen.csv"))

# ---------------------------------------------------------------- V4 categorical effect CI + risk difference
rows = [["id", "arm", "resp"]]
for i in range(100):
    rows.append([f"a{i}", "A", "yes" if i < 30 else "no"])
    rows.append([f"b{i}", "B", "yes" if i < 55 else "no"])
write_csv(f"{TMP}/cat.csv", rows[0], rows[1:])
spec = {"research_question": "cat", "design": {"type": "independent_groups", "causal_claims_allowed": False},
        "alpha": 0.05, "missing_tokens": ["", "NA"],
        "analyses": [{"name": "resp_by_arm", "kind": "categorical", "row": "arm", "col": "resp", "primary": True}]}
json.dump(spec, open(f"{TMP}/cat.json", "w"))
run_cli(["--data", f"{TMP}/cat.csv", "--spec", f"{TMP}/cat.json", "--out", f"{TMP}/catout"])
res = load_results(f"{TMP}/catout")["analyses"][0]
eff = res["headline_effect"]
check("V4 Cramér's V has bootstrap CI", eff.get("ci95") is not None and eff["ci95"][0] > 0,
      f"V={eff.get('estimate'):.3f} ci={eff.get('ci95')}")
rd = eff.get("risk_difference", {})
check("V4 risk difference CI excludes 0 (planted 0.30 vs 0.55)",
      rd.get("ci95") and rd["ci95"][1] < 0, str(rd))
check("V4 row proportions carry Wilson CIs",
      res["row_proportions"]["A"]["yes"]["wilson_ci95"] is not None)

# ---------------------------------------------------------------- V5 descriptive categorical/date/censored accounting
rows = [["id", "ward", "admit_date", "lab"]]
for i in range(40):
    rows.append([i, ["north", "south", "east"][i % 3],
                 f"2026-01-{(i % 28)+1:02d}",
                 "<0.1" if i < 4 else ("" if i < 7 else round(rng.gauss(5, 1), 2))])
write_csv(f"{TMP}/desc.csv", rows[0], rows[1:])
spec = {"research_question": "desc", "design": {"type": "observational", "causal_claims_allowed": False},
        "alpha": 0.05, "missing_tokens": ["", "NA"],
        "analyses": [{"name": "desc", "kind": "descriptive",
                      "variables": ["ward", "admit_date", "lab"]}]}
json.dump(spec, open(f"{TMP}/desc.json", "w"))
run_cli(["--data", f"{TMP}/desc.csv", "--spec", f"{TMP}/desc.json", "--out", f"{TMP}/descout"])
res = load_results(f"{TMP}/descout")["analyses"][0]
check("V5 categorical frequency table built",
      res["variables"]["ward"].get("frequency_table") is not None)
check("V5 date summary built", res["variables"]["admit_date"].get("date_summary") is not None)
check("V5 censored values counted separately (4)",
      res["variables"]["lab"]["n_censored"] == 4)
check("V5 per-variable reconciliation balances",
      all(e["n_reconciliation"]["balances"] for e in res["variables"].values()))
check("V5 histograms produced", os.path.exists(f"{TMP}/descout/fig_hist_lab.svg"))

# ---------------------------------------------------------------- V6 correlation linearity + influence diagnostics
rows = [["id", "x", "y"]]
for i in range(60):
    x = rng.uniform(-3, 3)
    rows.append([i, round(x, 3), round(x*x + rng.gauss(0, 0.3), 3)])  # pure quadratic
write_csv(f"{TMP}/quad.csv", rows[0], rows[1:])
spec = {"research_question": "quad", "design": {"type": "observational", "causal_claims_allowed": False},
        "alpha": 0.05, "missing_tokens": ["", "NA"],
        "analyses": [{"name": "xy", "kind": "correlation", "x": "x", "y": "y", "primary": True}]}
json.dump(spec, open(f"{TMP}/quad.json", "w"))
run_cli(["--data", f"{TMP}/quad.csv", "--spec", f"{TMP}/quad.json", "--out", f"{TMP}/quadout"])
res = load_results(f"{TMP}/quadout")["analyses"][0]
check("V6 quadratic curvature detected (quadratic term p<0.05)",
      (res.get("linearity_check") or {}).get("quadratic_term_p", 1) < 0.05,
      str(res.get("linearity_check")))
check("V6 leave-one-out influence reported",
      (res.get("influence_check") or {}).get("leave_one_out_max_abs_delta_r") is not None)

# ---------------------------------------------------------------- V7 core/optional status semantics
rows = [["id", "g", "y", "z"]]
for i in range(30):
    rows.append([f"a{i}", "A", round(rng.gauss(10, 2), 3), round(rng.gauss(0, 1), 3)])
    rows.append([f"b{i}", "B", round(rng.gauss(12, 2), 3), round(rng.gauss(0, 1), 3)])
write_csv(f"{TMP}/status.csv", rows[0], rows[1:])
spec = {"research_question": "status", "design": {"type": "independent_groups", "causal_claims_allowed": False},
        "alpha": 0.05, "missing_tokens": ["", "NA"],
        "analyses": [{"name": "core_tg", "kind": "two_group", "outcome": "y", "group": "g",
                      "primary": True, "tier": "core", "family": "group_comparisons"},
                     {"name": "opt_bad", "kind": "two_group", "outcome": "z", "group": "y",
                      "tier": "exploratory", "family": "correlations"}]}
json.dump(spec, open(f"{TMP}/status.json", "w"))
case = {"case_id": "V3-STATUS", "output_contract": ["case_id", "status", "analyses"]}
json.dump(case, open(f"{TMP}/status_case.json", "w"))
run_cli(["--data", f"{TMP}/status.csv", "--spec", f"{TMP}/status.json",
         "--case", f"{TMP}/status_case.json", "--out", f"{TMP}/statusout"])
result = json.load(open(f"{TMP}/statusout/result.json"))
check("V7 optional not_run does not force partial", result["status"] == "complete",
      f"status={result['status']}")
v = run_cli(["verify", "--case", f"{TMP}/status_case.json", "--out", f"{TMP}/statusout"])
check("V7 verify PASS with optional warning", v.returncode == 0 and "WARN" in v.stdout,
      v.stdout.strip()[-200:])

# ---------------------------------------------------------------- V8 determinism with bootstrap paths
run_cli(["--data", f"{TMP}/iris.csv", "--spec", f"{TMP}/iris.json", "--out", f"{TMP}/det_a"])
run_cli(["--data", f"{TMP}/iris.csv", "--spec", f"{TMP}/iris.json", "--out", f"{TMP}/det_b"])
same = open(f"{TMP}/det_a/results.json", "rb").read() == open(f"{TMP}/det_b/results.json", "rb").read()
check("V8 rerun byte-identical (bootstrap seeded)", same)

print()
print("ALL PASS" if not FAILURES else f"{len(FAILURES)} FAILURE(S): {FAILURES}")
sys.exit(1 if FAILURES else 0)
