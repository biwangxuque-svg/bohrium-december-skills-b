#!/usr/bin/env python3
"""v2 truth-suite self-test for stats_analysis.py.

Generates synthetic data with known ground truth, runs the analysis
script end-to-end, and asserts method selection and numeric recovery.
Prints one line per check; exit 0 iff all pass. Deterministic (seeded).
Run: python3 samples/v2_selftest.py
"""
import csv, json, math, os, random, sqlite3, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(HERE, "..", "scripts", "stats_analysis.py")
TMP = tempfile.mkdtemp(prefix="sa_v2_test_")
FAILURES = []

def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f" — {detail}" if detail else ""))
    if not cond:
        FAILURES.append(name)

def run_cli(args):
    r = subprocess.run([sys.executable, SCRIPT] + args, capture_output=True, text=True)
    return r

def write_csv(path, header, rows):
    with open(path, "w", newline="") as f:
        w = csv.writer(f); w.writerow(header); w.writerows(rows)

def load_results(outdir):
    with open(os.path.join(outdir, "results.json")) as f:
        return json.load(f)

rng = random.Random(20261208)

# ---------------------------------------------------------------- T1 exact MWU
# n1=n2=5, complete separation, no ties -> exact two-sided p = 2/252 = 0.0079365
rows = [["id", "g", "y"]]
for i, v in enumerate([1, 2, 3, 4, 5]):
    rows.append([f"a{i}", "A", v])
for i, v in enumerate([6, 7, 8, 9, 10]):
    rows.append([f"b{i}", "B", v])
write_csv(f"{TMP}/t1.csv", rows[0], rows[1:])
spec = {"research_question": "exact MWU", "design": {"type": "independent_groups", "causal_claims_allowed": False},
        "id_column": "id", "alpha": 0.05, "missing_tokens": ["", "NA"],
        "analyses": [{"name": "sep", "kind": "two_group", "outcome": "y", "group": "g", "primary": True}]}
json.dump(spec, open(f"{TMP}/t1.json", "w"))
r = run_cli(["--data", f"{TMP}/t1.csv", "--spec", f"{TMP}/t1.json", "--out", f"{TMP}/t1out"])
res = load_results(f"{TMP}/t1out")["analyses"][0]
check("T1 exact MWU selected (n<8 gate -> nonparametric, exact path)",
      res["test"]["test"].startswith("Mann-Whitney U (exact"), res["test"]["test"])
check("T1 exact MWU p == 2/252", abs(res["p_raw"] - 2/252) < 1e-9, f"p={res['p_raw']:.6f}")
check("T1 rank-biserial == -1 (A entirely below B)", abs(res["headline_effect"]["rank_biserial_r"] + 1) < 1e-9)

# ---------------------------------------------------------------- T2 exact Wilcoxon
# diffs all positive, n=6, no ties -> exact two-sided p = 2/64 = 0.03125
rows = [["id", "pre", "post"]]
for i, d in enumerate([1, 2, 3, 4, 5, 6]):
    rows.append([f"s{i}", 10, 10+d])
write_csv(f"{TMP}/t2.csv", rows[0], rows[1:])
spec = {"research_question": "exact wilcoxon", "design": {"type": "paired", "causal_claims_allowed": False},
        "alpha": 0.05, "missing_tokens": ["", "NA"],
        "analyses": [{"name": "pp", "kind": "paired", "before": "pre", "after": "post", "primary": True}]}
json.dump(spec, open(f"{TMP}/t2.json", "w"))
run_cli(["--data", f"{TMP}/t2.csv", "--spec", f"{TMP}/t2.json", "--out", f"{TMP}/t2out"])
res = load_results(f"{TMP}/t2out")["analyses"][0]
# diffs 1..6 are symmetric-ish; gate: n=6<8 -> nonparametric default -> Wilcoxon exact
check("T2 Wilcoxon exact selected", res["test"]["test"].startswith("Wilcoxon signed-rank (exact"), res["test"]["test"])
check("T2 exact Wilcoxon p == 2/64", abs(res["p_raw"] - 2/64) < 1e-9, f"p={res['p_raw']:.6f}")
check("T2 pseudomedian == 3.5", abs(res["headline_effect"]["estimate"] - 3.5) < 1e-9,
      f"est={res['headline_effect']['estimate']}")

# ---------------------------------------------------------------- T3 Welch ANOVA
# 3 normal groups, very unequal variances (sd 1, 1, 6), equal means -> Welch ANOVA, not significant
rows = [["id", "g", "y"]]
for gi, (mu, sd) in enumerate([(10, 1), (10, 1), (10, 6)]):
    for i in range(60):
        rows.append([f"g{gi}_{i}", f"G{gi}", round(rng.gauss(mu, sd), 4)])
write_csv(f"{TMP}/t3.csv", rows[0], rows[1:])
spec = {"research_question": "welch anova", "design": {"type": "independent_groups", "causal_claims_allowed": False},
        "alpha": 0.05, "missing_tokens": ["", "NA"],
        "analyses": [{"name": "k3", "kind": "k_group", "outcome": "y", "group": "g", "primary": True}]}
json.dump(spec, open(f"{TMP}/t3.json", "w"))
run_cli(["--data", f"{TMP}/t3.csv", "--spec", f"{TMP}/t3.json", "--out", f"{TMP}/t3out"])
res = load_results(f"{TMP}/t3out")["analyses"][0]
check("T3 Welch ANOVA chosen under heteroscedasticity", "Welch ANOVA" in res["test"]["test"], res["test"]["test"])
check("T3 equal-means null respected (p>0.05)", res["p_raw"] > 0.05, f"p={res['p_raw']:.4f}")
check("T3 Brown-Forsythe rejects (p<0.05)", res["assumption_checks"]["variance_brown_forsythe"]["p"] < 0.05)

# ---------------------------------------------------------------- T4 OLS recovery
# y = 5 + 2*x1 - 3*x2 + N(0,1), n=200; x3 = x1 + tiny noise (collinear)
rows = [["id", "x1", "x2", "x3", "y"]]
for i in range(200):
    x1 = rng.gauss(0, 2); x2 = rng.gauss(0, 1); x3 = x1 + rng.gauss(0, 0.05)
    y = 5 + 2*x1 - 3*x2 + rng.gauss(0, 1)
    rows.append([f"r{i}", round(x1, 4), round(x2, 4), round(x3, 4), round(y, 4)])
write_csv(f"{TMP}/t4.csv", rows[0], rows[1:])
spec = {"research_question": "ols", "design": {"type": "observational", "causal_claims_allowed": False},
        "alpha": 0.05, "missing_tokens": ["", "NA"],
        "analyses": [{"name": "m1", "kind": "regression", "y": "y", "x": ["x1", "x2"], "primary": True},
                     {"name": "m2_collinear", "kind": "regression", "y": "y", "x": ["x1", "x2", "x3"]}]}
json.dump(spec, open(f"{TMP}/t4.json", "w"))
run_cli(["--data", f"{TMP}/t4.csv", "--spec", f"{TMP}/t4.json", "--out", f"{TMP}/t4out"])
res = load_results(f"{TMP}/t4out")["analyses"]
m1 = {c["term"]: c for c in res[0]["coefficients"]}
check("T4 intercept CI covers 5", m1["(intercept)"]["ci95"][0] <= 5 <= m1["(intercept)"]["ci95"][1],
      f"est={m1['(intercept)']['estimate']:.3f}")
check("T4 beta_x1 CI covers 2", m1["x1"]["ci95"][0] <= 2 <= m1["x1"]["ci95"][1], f"est={m1['x1']['estimate']:.3f}")
check("T4 beta_x2 CI covers -3", m1["x2"]["ci95"][0] <= -3 <= m1["x2"]["ci95"][1], f"est={m1['x2']['estimate']:.3f}")
check("T4 R2 > 0.9", res[0]["model"]["r_squared"] > 0.9, f"R2={res[0]['model']['r_squared']:.4f}")
check("T4 collinear model max VIF > 10 flagged", res[1]["assumption_checks"]["max_vif"] > 10,
      f"maxVIF={res[1]['assumption_checks']['max_vif']:.1f}")

# ---------------------------------------------------------------- T5 differential missingness
# group B loses 40% of outcomes, A loses 2% -> screen must fire
rows = [["id", "g", "y"]]
for i in range(100):
    rows.append([f"a{i}", "A", "NA" if i < 2 else round(rng.gauss(10, 2), 3)])
for i in range(100):
    rows.append([f"b{i}", "B", "NA" if i < 40 else round(rng.gauss(10, 2), 3)])
write_csv(f"{TMP}/t5.csv", rows[0], rows[1:])
spec = {"research_question": "missingness", "design": {"type": "independent_groups", "causal_claims_allowed": False},
        "alpha": 0.05, "missing_tokens": ["", "NA"],
        "analyses": [{"name": "tg", "kind": "two_group", "outcome": "y", "group": "g", "primary": True},
                     {"name": "desc", "kind": "descriptive", "variables": ["y"], "group_by": "g"}]}
json.dump(spec, open(f"{TMP}/t5.json", "w"))
run_cli(["--data", f"{TMP}/t5.csv", "--spec", f"{TMP}/t5.json", "--out", f"{TMP}/t5out"])
res = load_results(f"{TMP}/t5out")["analyses"]
mbg = res[0]["missingness_by_group"]
check("T5 differential missingness detected (p<0.05)", mbg["p"] < 0.05, f"p={mbg['p']:.2g}")
check("T5 missing rates 0.02/0.40 recovered",
      abs(mbg["missing_rate_by_group"]["A"] - 0.02) < 1e-9 and abs(mbg["missing_rate_by_group"]["B"] - 0.40) < 1e-9)
check("T5 n reconciliation balances", res[0]["n_reconciliation"]["balances"] is True)
check("T5 interpretation warns about differential missingness",
      "Missingness differs" in res[0]["interpretation"])
check("T5 descriptive kind reports missing % = 21",
      abs(res[1]["variables"]["y"]["missing_percent"] - 21.0) < 1e-9)

# ---------------------------------------------------------------- T6 MDE sanity
sys.path.insert(0, os.path.join(HERE, "..", "scripts"))
import stats_analysis as sa
m = sa.mde_two_group(64, 64, 10.0, 0.05)
check("T6 MDE d at n=64/group ≈ 0.50", abs(m["cohens_d"] - 0.50) < 0.02, f"d={m['cohens_d']:.3f}")
check("T6 MDE raw = d*SD", abs(m["raw_units"] - m["cohens_d"]*10) < 1e-9)
mc = sa.mde_correlation(100, 0.05)
check("T6 MDE r at n=100 ≈ 0.28", abs(mc["r"] - 0.28) < 0.02, f"r={mc['r']:.3f}")

# ---------------------------------------------------------------- T7 Monte Carlo chi-square
# 3x3 sparse table -> MC headline; strong association planted
rows = [["id", "r", "c"]]
cells = {("r1", "c1"): 8, ("r1", "c2"): 1, ("r1", "c3"): 0,
         ("r2", "c1"): 1, ("r2", "c2"): 7, ("r2", "c3"): 1,
         ("r3", "c1"): 0, ("r3", "c2"): 1, ("r3", "c3"): 6}
k = 0
for (rv, cv), n in cells.items():
    for _ in range(n):
        rows.append([f"x{k}", rv, cv]); k += 1
write_csv(f"{TMP}/t7.csv", rows[0], rows[1:])
spec = {"research_question": "mc chi2", "design": {"type": "observational", "causal_claims_allowed": False},
        "alpha": 0.05, "missing_tokens": ["", "NA"],
        "analyses": [{"name": "cat", "kind": "categorical", "row": "r", "col": "c", "primary": True}]}
json.dump(spec, open(f"{TMP}/t7.json", "w"))
run_cli(["--data", f"{TMP}/t7.csv", "--spec", f"{TMP}/t7.json", "--out", f"{TMP}/t7out"])
res = load_results(f"{TMP}/t7out")["analyses"][0]
check("T7 Monte Carlo headline for sparse 3x3", "Monte Carlo" in res["headline_test"], res["headline_test"])
check("T7 planted association detected (MC p<0.01)", res["p_raw"] < 0.01, f"p={res['p_raw']:.4f}")
check("T7 Cramér's V > 0.6", res["headline_effect"]["estimate"] > 0.6, f"V={res['headline_effect']['estimate']:.3f}")

# ---------------------------------------------------------------- T8 case mode + verify
case = {"case_id": "SELFTEST-CASE-1",
        "output_contract": ["case_id", "status", "analyses", "effect_sizes", "interpretations",
                            "figures", "results_table", "data_quality", "methods",
                            "uncertainties", "reproducibility", "descriptives",
                            "totally_unknown_field_xyz"]}
json.dump(case, open(f"{TMP}/case.json", "w"))
r = run_cli(["--data", f"{HERE}/synthetic.csv", "--spec", f"{HERE}/spec.json",
             "--case", f"{TMP}/case.json", "--out", f"{TMP}/t8out"])
check("T8 case-mode run exit 0", r.returncode == 0, r.stderr[-300:] if r.returncode else "")
result = json.load(open(f"{TMP}/t8out/result.json"))
check("T8 case_id injected", result["case_id"] == "SELFTEST-CASE-1")
check("T8 unknown contract field declared unfilled",
      result["unfilled_contract_fields"] == ["totally_unknown_field_xyz"])
check("T8 status partial (unfilled field)", result["status"] == "partial")
check("T8 all known contract fields present",
      all(f in result for f in case["output_contract"]))
check("T8 figures produced incl. scatter+slope",
      os.path.exists(f"{TMP}/t8out/fig_dose_response_corr.svg") and
      os.path.exists(f"{TMP}/t8out/fig_pre_post_change.svg") and
      os.path.exists(f"{TMP}/t8out/fig_response_by_arm.svg"))
v = run_cli(["verify", "--case", f"{TMP}/case.json", "--out", f"{TMP}/t8out"])
check("T8 verify PASS", v.returncode == 0 and "VERIFY PASS" in v.stdout, v.stdout.strip()[-200:])
# tamper: break n reconciliation -> verify must FAIL
tampered = json.load(open(f"{TMP}/t8out/result.json"))
tampered["analyses"][0]["n_reconciliation"]["balances"] = False
json.dump(tampered, open(f"{TMP}/t8out/result.json", "w"))
v2 = run_cli(["verify", "--case", f"{TMP}/case.json", "--out", f"{TMP}/t8out"])
check("T8 verify FAILs on tampered reconciliation", v2.returncode == 1 and "VERIFY FAIL" in v2.stdout)
# provisional: --init-only leaves honest partial
r = run_cli(["--case", f"{TMP}/case.json", "--init-only", "--out", f"{TMP}/t8init"])
prov = json.load(open(f"{TMP}/t8init/result.json"))
check("T8 provisional result is partial with all fields present",
      prov["status"] == "partial" and all(f in prov for f in case["output_contract"]))

# ---------------------------------------------------------------- T9 auto-plan on Iris-like SQLite
db = f"{TMP}/iris_like.db"
con = sqlite3.connect(db)
con.execute("CREATE TABLE measurements (id INTEGER, sepal_len REAL, petal_len REAL, species TEXT)")
rid = 0
for sp, (sm, pm) in {"setosa": (5.0, 1.5), "versicolor": (6.0, 4.3), "virginica": (6.6, 5.6)}.items():
    for _ in range(50):
        rid += 1
        con.execute("INSERT INTO measurements VALUES (?,?,?,?)",
                    (rid, round(rng.gauss(sm, 0.35), 3), round(rng.gauss(pm, 0.2), 3), sp))
con.commit(); con.close()
r = run_cli(["--db", db, "--auto-plan", "--case", f"{TMP}/case.json", "--out", f"{TMP}/t9out"])
check("T9 auto-plan run exit 0", r.returncode == 0, r.stderr[-300:] if r.returncode else "")
res = load_results(f"{TMP}/t9out")["analyses"]
kinds = {a["name"]: a for a in res}
check("T9 auto-plan built descriptives + k_group + correlation",
      any(a["kind"] == "descriptive" for a in res) and
      any(a["kind"] == "k_group" for a in res) and
      any(a["kind"] == "correlation" for a in res))
petal = kinds.get("petal_len_by_species", {})
check("T9 planted species separation detected (p<1e-10)", petal.get("p_raw", 1) < 1e-10,
      f"p={petal.get('p_raw')}")
v = run_cli(["verify", "--case", f"{TMP}/case.json", "--out", f"{TMP}/t9out"])
check("T9 verify PASS on auto-plan output", v.returncode == 0, v.stdout.strip()[-200:])

# ---------------------------------------------------------------- T10 determinism
run_cli(["--data", f"{HERE}/synthetic.csv", "--spec", f"{HERE}/spec.json", "--out", f"{TMP}/t10a"])
run_cli(["--data", f"{HERE}/synthetic.csv", "--spec", f"{HERE}/spec.json", "--out", f"{TMP}/t10b"])
same = open(f"{TMP}/t10a/results.json", "rb").read() == open(f"{TMP}/t10b/results.json", "rb").read()
check("T10 rerun byte-identical results.json", same)

# ---------------------------------------------------------------- T11 meaningful-effect reading
rows = [["id", "g", "y"]]
for i in range(80):
    rows.append([f"a{i}", "A", round(rng.gauss(10, 2), 3)])
    rows.append([f"b{i}", "B", round(rng.gauss(10.3, 2), 3)])
write_csv(f"{TMP}/t11.csv", rows[0], rows[1:])
spec = {"research_question": "equivalence-style", "design": {"type": "independent_groups", "causal_claims_allowed": False},
        "alpha": 0.05, "meaningful_effect": 2.0, "missing_tokens": ["", "NA"],
        "analyses": [{"name": "tg", "kind": "two_group", "outcome": "y", "group": "g", "primary": True}]}
json.dump(spec, open(f"{TMP}/t11.json", "w"))
run_cli(["--data", f"{TMP}/t11.csv", "--spec", f"{TMP}/t11.json", "--out", f"{TMP}/t11out"])
res = load_results(f"{TMP}/t11out")["analyses"][0]
check("T11 CI inside ±2 -> equivalence-style reading present",
      "compatible only with effects smaller" in res["interpretation"], res["interpretation"][-260:])

print()
print("ALL PASS" if not FAILURES else f"{len(FAILURES)} FAILURE(S): {FAILURES}")
sys.exit(1 if FAILURES else 0)
