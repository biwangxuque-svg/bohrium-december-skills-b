#!/usr/bin/env python3
"""v4 truth suite: task-targeted plan, dual-role discrete numerics,
assumption chains, named-test reporting, lazy-agent + platform layout.

Planted ground truth is known by construction; every check asserts the
pipeline recovers it. Run: python3 samples/selftest_v4.py
"""
import json, math, os, random, shutil, sqlite3, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL = os.path.dirname(HERE)
SCRIPT = os.path.join(SKILL, "scripts", "stats_analysis.py")
FAILS = []

def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f" — {detail}" if detail else ""))
    if not cond:
        FAILS.append(name)

def run(cmd, cwd=None):
    r = subprocess.run(cmd, capture_output=True, text=True, cwd=cwd)
    return r

# --------------------------------------------------------------------------
# T1: Concrete-shaped case with REAL age levels (9 distinct values).
# strength = 4 + 0.08*cement - 0.12*water + 11*log1p(age) + noise(4)
# Task (Chinese) asks: descriptives; strength by curing age; regression to
# predict strength; water-cement ratio relation; alpha 0.05.
# --------------------------------------------------------------------------
tmp = tempfile.mkdtemp(prefix="v4t1_")
inp = os.path.join(tmp, "input"); os.makedirs(inp)
rng = random.Random(20261209)
ages = [1, 3, 7, 14, 28, 56, 90, 180, 365]
db = os.path.join(inp, "concrete.db")
con = sqlite3.connect(db)
con.execute("CREATE TABLE concrete (cement REAL, blast_furnace_slag REAL, fly_ash REAL,"
            " water REAL, superplasticizer REAL, coarse_aggregate REAL,"
            " fine_aggregate REAL, age REAL, compressive_strength REAL)")
for i in range(720):
    cement = rng.uniform(100, 550); slag = rng.choice([0, 0, rng.uniform(0, 350)])
    fly = rng.choice([0, 0, rng.uniform(0, 200)]); water = rng.uniform(120, 250)
    sp = rng.choice([0, rng.uniform(0, 30)]); coarse = rng.uniform(800, 1150)
    fine = rng.uniform(600, 1000); age = rng.choice(ages)
    strength = 4 + 0.08*cement - 0.12*water + 11*math.log1p(age) + rng.gauss(0, 4)
    con.execute("INSERT INTO concrete VALUES (?,?,?,?,?,?,?,?,?)",
                (cement, slag, fly, water, sp, coarse, fine, age, strength))
con.commit(); con.close()
task = """# 统计分析任务

数据为混凝土配合比与抗压强度记录，字段见数据字典。

1. 描述各变量的分布与基本情况，给出样本量、均值、标准差与分位数。
2. 比较不同龄期（age）下抗压强度（compressive_strength）的差异是否显著。
3. 建立回归模型预测抗压强度，分析各成分的影响。
4. 分析水灰比与抗压强度的相关关系。
5. 显著性水平 0.05；效应量须给出置信区间。
"""
with open(os.path.join(inp, "task.md"), "w", encoding="utf-8") as f:
    f.write(task)
with open(os.path.join(inp, "dictionary.md"), "w", encoding="utf-8") as f:
    f.write("cement: kg/m3\nwater: kg/m3\nage: days\ncompressive_strength: MPa\n")
case = {"case_id": "v4-concrete", "output_contract": [
    "结论", "效应量与置信区间", "样本量", "假设检验", "图表选择",
    "数据库字段", "清洗规则", "任务问题逐条回答", "journal_submission_id"]}
with open(os.path.join(inp, "case.json"), "w", encoding="utf-8") as f:
    json.dump(case, f, ensure_ascii=False)
work = os.path.join(tmp, "work"); out = os.path.join(tmp, "out")
r = run([sys.executable, SCRIPT, "run-case", "--input-dir", inp, "--work-dir", work, "--out", out])
check("T1 run-case exit 0", r.returncode == 0, r.stderr[-300:] if r.returncode else "")
res = json.load(open(os.path.join(out, "result.json"), encoding="utf-8"))
analyses = {a["name"]: a for a in res["analyses"]}
plan = json.load(open(os.path.join(out, "auto_plan_spec.json"), encoding="utf-8"))
check("T1 age typed numeric_discrete (dual role)",
      plan["column_profile"]["age"]["type"] == "numeric_discrete",
      plan["column_profile"]["age"]["type"])
reg = analyses.get("regression_compressive_strength")
check("T1 regression exists and includes age as predictor",
      reg is not None and "age" in reg["x"], str(reg and reg["x"]))
if reg:
    check("T1 regression R2 > 0.7 (age carries the signal)",
          reg["model"]["r_squared"] > 0.7, f"R2={reg['model']['r_squared']:.3f}")
    age_c = next(c for c in reg["coefficients"] if c["term"] == "age")
    check("T1 age coefficient positive and detectable",
          age_c["estimate"] > 0 and (age_c.get("headline_p", age_c["p"]) or 1) < 0.05,
          f"beta={age_c['estimate']:.4g} p={age_c.get('headline_p', age_c['p']):.3g}")
    cem = next(c for c in reg["coefficients"] if c["term"] == "cement")
    check("T1 cement coefficient CI covers planted 0.08",
          cem["ci95"][0] <= 0.08 <= cem["ci95"][1], f"est={cem['estimate']:.4f} CI={cem['ci95']}")
    check("T1 regression interpretation carries assumption chain",
          "Assumption chain:" in reg["interpretation"] and "Uncertainty sources:" in reg["interpretation"])
check("T1 log-age sensitivity model present",
      "regression_compressive_strength_logage" in analyses)
kg = analyses.get("compressive_strength_by_age")
check("T1 strength-by-age k-group present and significant",
      kg is not None and kg["p_raw"] < 0.05, str(kg and kg["p_raw"]))
if kg:
    order = list(kg["groups"].keys())
    check("T1 age group labels numerically ordered",
          order == sorted(order, key=float), str(order))
    check("T1 k-group interpretation names Holm-surviving pairs",
          "pairwise contrast" in kg["interpretation"])
ratio_name = "water_per_cement_ratio"
check("T1 water-cement ratio derived column present",
      any(d["name"] == ratio_name for d in plan.get("derived_columns", [])),
      str(plan.get("derived_columns")))
rc = analyses.get(f"corr_{ratio_name}_vs_compressive_strength")
check("T1 ratio-strength correlation is core and negative",
      rc is not None and rc.get("tier") == "core" and rc["headline_effect"]["estimate"] < 0,
      str(rc and (rc.get("tier"), rc["headline_effect"]["estimate"])))
cov = json.load(open(os.path.join(out, "task_coverage.json"), encoding="utf-8"))
check("T1 task coverage: >=3 requirements covered, none silently dropped",
      cov["n_covered"] >= 3 and cov["n_requirements"] >= 3,
      f"covered={cov['n_covered']}/{cov['n_requirements']}")
check("T1 result.json carries task_answers with answers",
      bool(res.get("task_answers")) and all(t["answers"] for t in res["task_answers"] if t["coverage"] == "covered"))
check("T1 Chinese contract fields filled; unfillable declared",
      res.get("任务问题逐条回答") is not None and "journal_submission_id" in res["unfilled_contract_fields"]
      and res["status"] == "partial")
md = open(os.path.join(out, "results.md"), encoding="utf-8").read()
check("T1 results.md opens with task answers section",
      "任务问题逐条回答" in md and md.index("任务问题逐条回答") < md.index("Summary table"))
check("T1 no blanket 'all findings exploratory' caveat",
      "all findings are exploratory" not in json.dumps(res, ensure_ascii=False))
check("T1 spec_draft written for agent review", os.path.exists(os.path.join(work, "spec_draft.json")))
v = run([sys.executable, SCRIPT, "verify", "--case", os.path.join(inp, "case.json"), "--out", out])
check("T1 verify PASS", v.returncode == 0, v.stdout.strip().splitlines()[-1] if v.stdout else v.stderr[-200:])

# determinism: rerun into a second out dir
out2 = os.path.join(tmp, "out2")
run([sys.executable, SCRIPT, "run-case", "--input-dir", inp, "--work-dir", work, "--out", out2])
same = open(os.path.join(out, "result.json"), "rb").read() == open(os.path.join(out2, "result.json"), "rb").read()
check("T1 rerun byte-identical result.json", same)

# --------------------------------------------------------------------------
# T2: Wine-shaped case — class grouping, no regression outcome.
# --------------------------------------------------------------------------
tmp2 = tempfile.mkdtemp(prefix="v4t2_")
inp2 = os.path.join(tmp2, "input"); os.makedirs(inp2)
db2 = os.path.join(inp2, "wine.db")
con = sqlite3.connect(db2)
cols = ["class", "alcohol", "malic_acid", "ash", "magnesium", "total_phenols",
        "flavanoids", "color_intensity", "hue", "proline"]
con.execute("CREATE TABLE wine (" + ", ".join(c + " REAL" for c in cols) + ")")
rng2 = random.Random(7)
for i in range(178):
    cls = 1 + (i % 3)
    alc = rng2.gauss(12 + cls * 0.8, 0.7)
    flav = rng2.gauss(1.2 + cls * 0.9, 0.5)
    row = [cls, alc, rng2.gauss(2.3, 1.0), rng2.gauss(2.4, 0.3), rng2.gauss(100, 15),
           rng2.gauss(2.3, 0.6), flav, rng2.gauss(5, 2), rng2.gauss(1.0, 0.2),
           rng2.gauss(750, 300)]
    con.execute("INSERT INTO wine VALUES (" + ",".join("?" * len(cols)) + ")", row)
con.commit(); con.close()
with open(os.path.join(inp2, "task.md"), "w", encoding="utf-8") as f:
    f.write("# 任务\n比较不同类别（class）葡萄酒的化学成分差异，哪些成分能区分类别？\n")
with open(os.path.join(inp2, "case.json"), "w", encoding="utf-8") as f:
    json.dump({"case_id": "v4-wine", "output_contract": ["结论", "效应量"]}, f, ensure_ascii=False)
outw = os.path.join(tmp2, "out")
r = run([sys.executable, SCRIPT, "run-case", "--input-dir", inp2,
         "--work-dir", os.path.join(tmp2, "work"), "--out", outw])
check("T2 run-case exit 0", r.returncode == 0, r.stderr[-300:] if r.returncode else "")
resw = json.load(open(os.path.join(outw, "result.json"), encoding="utf-8"))
aw = {a["name"]: a for a in resw["analyses"]}
check("T2 alcohol-by-class detected significant",
      aw.get("alcohol_by_class", {}).get("p_raw", 1) < 0.05)
check("T2 no spurious regression (no outcome named)",
      not any(a["kind"] == "regression" for a in resw["analyses"]))
check("T2 status complete (all contract fields fillable)", resw["status"] == "complete", resw["status"])

# --------------------------------------------------------------------------
# T3: assumption violations + task-named test (spec path, controlled).
# Group B: lognormal + one extreme outlier; task names Student t-test.
# Gate must route to Mann-Whitney; named test reported alongside.
# --------------------------------------------------------------------------
tmp3 = tempfile.mkdtemp(prefix="v4t3_")
rng3 = random.Random(99)
rows3 = ["arm,score"]
for i in range(24):
    rows3.append(f"A,{rng3.gauss(50, 5):.2f}")
for i in range(23):
    rows3.append(f"B,{rng3.lognormvariate(3.9, 0.35):.2f}")
rows3.append("B,240.0")  # planted extreme outlier
csv3 = os.path.join(tmp3, "data.csv")
open(csv3, "w").write("\n".join(rows3) + "\n")
spec3 = {"research_question": "Does score differ by arm?", "design": {"type": "observational"},
         "alpha": 0.05, "missing_tokens": ["", "NA"],
         "analyses": [{"name": "score_by_arm", "kind": "two_group", "outcome": "score",
                       "group": "arm", "tier": "core", "family": "task_confirmatory",
                       "primary": True, "required_test": "student_t"}]}
spec3_path = os.path.join(tmp3, "spec.json")
json.dump(spec3, open(spec3_path, "w"))
out3 = os.path.join(tmp3, "out")
r = run([sys.executable, SCRIPT, "--data", csv3, "--spec", spec3_path, "--out", out3])
check("T3 spec run exit 0", r.returncode == 0, r.stderr[-300:] if r.returncode else "")
res3 = json.load(open(os.path.join(out3, "results.json"), encoding="utf-8"))
a3 = res3["analyses"][0]
check("T3 gate routes to Mann-Whitney under non-normality",
      "Mann-Whitney" in a3["test"]["test"], a3["test"]["test"])
check("T3 task-named Student t computed and reported",
      (a3.get("required_test") or {}).get("p") is not None
      and a3["required_test"]["coincides_with_headline"] is False,
      str(a3.get("required_test")))
check("T3 interpretation carries named-test check + assumption chain",
      "Task-named test check:" in a3["interpretation"] and "Assumption chain:" in a3["interpretation"])
check("T3 assumption chain reports Brown-Forsythe + sensitivity",
      any("Brown" in s for s in a3.get("assumption_chain", []))
      and any("sensitivity:" in s for s in a3.get("assumption_chain", [])),
      str(a3.get("assumption_chain"))[:200])
check("T3 uncertainty sources enumerated", bool(a3.get("uncertainty_sources")))

# --------------------------------------------------------------------------
# T4: platform layout — SKILL.md blocks verbatim in fresh shells.
# --------------------------------------------------------------------------
skill_md = open(os.path.join(SKILL, "SKILL.md"), encoding="utf-8").read()
check("T4 SKILL.md has no cross-block shell variable dependency",
      "$SKILL_DIR" not in skill_md and "SKILL_DIR=" not in skill_md)
tmp4 = tempfile.mkdtemp(prefix="v4t4_")
ws = os.path.join(tmp4, "weekly-skill")
shutil.copytree(SKILL, ws, ignore=shutil.ignore_patterns("__pycache__"))
def subst(cmd):
    return (cmd.replace("/skills/weekly-skill", ws)
               .replace("/input", inp)
               .replace("/app/work", os.path.join(tmp4, "work"))
               .replace("/app/output", os.path.join(tmp4, "out")))
blocks = []
in_block = False; cur = []
for ln in skill_md.splitlines():
    if ln.strip() == "```bash":
        in_block = True; cur = []
    elif ln.strip() == "```" and in_block:
        blocks.append("\n".join(cur)); in_block = False
    elif in_block:
        cur.append(ln)
main_blocks = [b for b in blocks if "run-case" in b or "verify" in b]
check("T4 SKILL.md exposes run-case + verify blocks", len(main_blocks) >= 2, str(len(main_blocks)))
ok_all = True
for b in main_blocks:
    rr = subprocess.run(["bash", "-c", subst(b)], capture_output=True, text=True, cwd="/",
                        env={"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": tmp4})
    if rr.returncode != 0:
        ok_all = False
        print("  block failed:", b[:120], rr.stderr[-300:])
check("T4 SKILL.md blocks run verbatim in fresh shells (cwd=/)", ok_all)
check("T4 platform-layout result.json written",
      os.path.exists(os.path.join(tmp4, "out", "result.json")))

print()
if FAILS:
    print(f"FAILED: {len(FAILS)} check(s): {FAILS}")
    sys.exit(1)
print("ALL PASS")
