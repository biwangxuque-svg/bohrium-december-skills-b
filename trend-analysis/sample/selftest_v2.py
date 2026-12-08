#!/usr/bin/env python3
"""v2 truth suite for trend_analysis.py.

Builds synthetic inputs with planted truth in temp dirs and asserts
the driver's judgments. Synthetic data verifies mechanics only.

Run: python3 sample/selftest_v2.py   (from the package root)
Exit 0 iff every assertion passes.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(ROOT, "trend_analysis.py")
RESULTS = []


def check(name, cond, detail=""):
    RESULTS.append((name, bool(cond), detail))
    print(f"{'PASS' if cond else 'FAIL'} {name}"
          + (f" — {detail}" if detail and not cond else ""))


def run_cli(args, cwd=None):
    r = subprocess.run([sys.executable, SCRIPT] + args,
                       capture_output=True, text=True, cwd=cwd)
    return r


def build(records, config=None, case=None, tmp=None):
    tmp = tmp or tempfile.mkdtemp()
    rp = os.path.join(tmp, "records.json")
    with open(rp, "w") as f:
        json.dump(records, f)
    args = ["build", "--records", rp, "--out-dir",
            os.path.join(tmp, "out")]
    if config is not None:
        cp = os.path.join(tmp, "config.json")
        with open(cp, "w") as f:
            json.dump(config, f)
        args += ["--config", cp]
    if case is not None:
        kp = os.path.join(tmp, "case.json")
        with open(kp, "w") as f:
            json.dump(case, f)
        args += ["--case", kp]
    r = run_cli(args)
    out = os.path.join(tmp, "out")
    tables = None
    tp = os.path.join(out, "trend_tables.json")
    if os.path.exists(tp):
        tables = json.load(open(tp))
    result = None
    rp2 = os.path.join(out, "result.json")
    if os.path.exists(rp2):
        result = json.load(open(rp2))
    return r, tables, result, out, tmp


def term_row(tables, term):
    for t in tables["terms"]:
        if t["term"] == term:
            return t
    return None


def filler_records(years, per_year, start=0):
    recs, n = [], start
    for y in years:
        for _ in range(per_year):
            n += 1
            recs.append({"id": f"F{n:04d}", "year": y,
                         "terms": ["filler"], "citations": 5,
                         "venue": "V1", "authors": ["A1"],
                         "title": f"filler {n}"})
    return recs, n


YEARS = list(range(2016, 2026))

# ---------------------------------------------------------- T0 regression
sample_records = json.load(open(os.path.join(ROOT, "sample",
                                             "records.json")))
sample_cfg = json.load(open(os.path.join(ROOT, "sample", "config.json")))
r, tables, result, out, tmp = build(sample_records, sample_cfg)
qml = term_row(tables, "quantum machine learning")
check("T0 qml emerging strong",
      qml and qml["stage"] == "emerging"
      and qml["signal_grade"] == "strong", str(qml))
es = term_row(tables, "expert systems")
check("T0 expert systems declining strong",
      es and es["stage"] == "declining"
      and es["signal_grade"] == "strong", str(es))
aml = term_row(tables, "automl")
check("T0 automl merged mature/stable",
      aml and aml["stage"] == "mature/stable", str(aml))
check("T0 rename both-ways reported",
      tables["alias_sensitivity"]["both_ways"]
      and tables["alias_sensitivity"]["both_ways"][0]
      ["canonical_unmerged"]["stage"] == "emerging")
check("T0 conservation", tables["evidence_matrix"]["conservation_ok"])
r2 = run_cli(["verify", "--out-dir", out])
check("T0 verify PASS", r2.returncode == 0, r2.stdout[-300:])
# determinism
r3, tables3, _, out3, _ = build(sample_records, sample_cfg)
check("T0 determinism",
      open(os.path.join(out, "trend_tables.json")).read()
      == open(os.path.join(out3, "trend_tables.json")).read())
# no-alias counterfactual
r4, tables4, _, _, _ = build(sample_records, {"recent_years": 3})
aml4 = term_row(tables4, "automl")
nas4 = term_row(tables4, "neural architecture search")
check("T0 counterfactual fake birth/death",
      aml4 and aml4["stage"] == "emerging"
      and nas4 and nas4["stage"] == "declining",
      f"{aml4 and aml4['stage']} / {nas4 and nas4['stage']}")

# ---------------------------------------------------------- T1 true growth
recs, n = filler_records(YEARS, 100)
growth = [2, 3, 4, 6, 8, 10, 13, 16, 19, 22]
for yi, y in enumerate(YEARS):
    for _ in range(growth[yi]):
        n += 1
        recs.append({"id": f"G{n:04d}", "year": y, "terms": ["growth"],
                     "citations": 10, "venue": "V2", "authors": ["A2"],
                     "title": f"growth {n}"})
_, tables, _, _, _ = build(recs, {"recent_years": 3})
g = term_row(tables, "growth")
check("T1 true growth staged emerging/growing with slope CI>0",
      g and g["stage"] in ("emerging", "growing")
      and g["share_slope"]["ci95"][0] > 0, str(g))

# ------------------------------------------------- T2 base-effect pseudo
recs, n = filler_records(YEARS, 50)
# baseline: 1 record in 2016; recent: 3 records in 2025 -> ratio huge
recs.append({"id": "B0001", "year": 2016, "terms": ["pseudo"],
             "citations": 1, "venue": "V1", "authors": ["A1"],
             "title": "pseudo early"})
for i in range(3):
    recs.append({"id": f"B000{i+2}", "year": 2025, "terms": ["pseudo"],
                 "citations": 1, "venue": "V1", "authors": ["A1"],
                 "title": f"pseudo late {i}"})
# pad pseudo support to reach min_term_support via mid years =0 -> total 4 <5
# add 2 more baseline records so total=6 but baseline stays tiny (3)
for i in range(2):
    recs.append({"id": f"B001{i}", "year": 2017, "terms": ["pseudo"],
                 "citations": 1, "venue": "V1", "authors": ["A1"],
                 "title": f"pseudo mid {i}"})
_, tables, _, _, _ = build(recs, {"recent_years": 3})
p = term_row(tables, "pseudo")
check("T2 base-effect not emerging",
      p is not None and p["stage"] != "emerging", str(p))

# ---------------------------------------------------------- T3 inflection
recs, n = filler_records(YEARS, 150)
peak = [10, 20, 30, 40, 50, 40, 30, 20, 15, 10]
for yi, y in enumerate(YEARS):
    for _ in range(peak[yi]):
        n += 1
        recs.append({"id": f"P{n:04d}", "year": y, "terms": ["peakterm"],
                     "citations": 5, "venue": "V1", "authors": ["A1"],
                     "title": f"peak {n}"})
_, tables, _, _, _ = build(recs, {"recent_years": 3})
claimed = tables["yearly_summary"]["claimed_inflections"]
# corpus total also peaks (filler constant + peakterm) -> corpus inflection
check("T3 planted peak claimed near 2020",
      any(abs(c["year"] - 2020) <= 1 and c["kind"] == "peak"
          for c in claimed), str(claimed))
# noise-only corpus: no claimed inflection
recs2, n2 = [], 0
noise = [20, 22, 19, 21, 20, 22, 19, 21, 20, 22]
for yi, y in enumerate(YEARS):
    for _ in range(noise[yi]):
        n2 += 1
        recs2.append({"id": f"N{n2:04d}", "year": y, "terms": ["noise"],
                      "citations": 5, "venue": "V1", "authors": ["A1"],
                      "title": f"noise {n2}"})
_, tables2, _, _, _ = build(recs2, {"recent_years": 3})
check("T3 noise yields no claimed inflection",
      tables2["yearly_summary"]["claimed_inflections"] == [],
      str(tables2["yearly_summary"]["claimed_inflections"]))

# ---------------------------------------------------------- T4 saturation
recs, n = filler_records(YEARS, 150)
sat = [2, 5, 10, 20, 35, 45, 48, 49, 50, 50]
for yi, y in enumerate(YEARS):
    for _ in range(sat[yi]):
        n += 1
        recs.append({"id": f"S{n:04d}", "year": y, "terms": ["satterm"],
                     "citations": 5, "venue": "V1", "authors": ["A1"],
                     "title": f"sat {n}"})
_, tables, _, _, _ = build(recs, {"recent_years": 3})
s = term_row(tables, "satterm")
check("T4 saturation plateau flagged",
      s and s["saturation_plateau"] is True, str(s))

# --------------------------------------------------- T5 caliber sensitivity
recs, n = filler_records(YEARS, 40)
# term exists only as online records in 2022 (baseline side of recent
# window 2023-2025); +1 shift moves them into the recent window
for i in range(8):
    recs.append({"id": f"C{i:04d}", "year": 2022, "terms": ["calthing"],
                 "citations": 5, "venue": "V1", "authors": ["A1"],
                 "title": f"cal {i}", "date_type": "online"})
for i in range(8, 14):
    recs.append({"id": f"C{i:04d}", "year": 2024, "terms": ["calthing"],
                 "citations": 5, "venue": "V1", "authors": ["A1"],
                 "title": f"cal {i}", "date_type": "issue"})
_, tables, _, _, _ = build(recs, {"recent_years": 3})
cs = tables["caliber_sensitivity"]
check("T5 caliber sensitivity computable",
      cs["computable"] is True and cs["records_shifted"] == 8, str(cs))

# ------------------------------------------------------- T6 gap surprise
recs, n = [], 0
# alpha and beta each frequent (30 records) but never together
for i in range(30):
    n += 1
    recs.append({"id": f"A{n:04d}", "year": 2020 + (i % 5),
                 "terms": ["alpha"], "citations": 5, "venue": "V1",
                 "authors": ["A1"], "title": f"alpha {n}"})
for i in range(30):
    n += 1
    recs.append({"id": f"A{n:04d}", "year": 2020 + (i % 5),
                 "terms": ["beta"], "citations": 5, "venue": "V1",
                 "authors": ["A1"], "title": f"beta {n}"})
# gamma/delta rare (5 each), never together -> expected absence
for i in range(5):
    n += 1
    recs.append({"id": f"A{n:04d}", "year": 2021, "terms": ["gamma"],
                 "citations": 5, "venue": "V1", "authors": ["A1"],
                 "title": f"gamma {n}"})
for i in range(5):
    n += 1
    recs.append({"id": f"A{n:04d}", "year": 2021, "terms": ["delta"],
                 "citations": 5, "venue": "V1", "authors": ["A1"],
                 "title": f"delta {n}"})
_, tables, _, _, _ = build(recs, {"recent_years": 2})
pairs = [tuple(g["pair"])
         for g in tables["gap_candidates"]["unexplored_intersections"]]
check("T6 surprising absence is candidate",
      ("alpha", "beta") in pairs or ("beta", "alpha") in pairs,
      str(pairs))
check("T6 expected absence excluded",
      ("delta", "gamma") not in pairs and ("gamma", "delta") not in pairs
      and tables["gap_candidates"]["expected_absent_pairs_excluded"] >= 1,
      str(pairs))

# ------------------------------------------------------------- T7 small-n
small = []
for i in range(10):
    small.append({"id": f"SM{i}", "year": 2019 + (i % 6),
                  "terms": [["alpha", "beta", "gamma"][i % 3]],
                  "citations": i * 3, "venue": "V1", "authors": ["A1"],
                  "title": f"small {i}", "anchor": f"src p.{i+1}"})
r, tables, result, out, tmp = build(small, {"recent_years": 3})
check("T7 small-n descriptive mode",
      tables["mode"] == "descriptive_small_n", tables["mode"])
check("T7 small-n forecasts withheld",
      tables["forecasts"]["corpus"].get("forecast_status")
      == "insufficient_data")
check("T7 small-n artifacts complete",
      all(os.path.exists(os.path.join(out, f)) for f in
          ("result.json", "trend_tables.json", "trend_report.md",
           "evidence_matrix.json", "claims.json")))
r = run_cli(["verify", "--out-dir", out])
check("T7 small-n verify PASS", r.returncode == 0, r.stdout[-300:])

# ------------------------------------------------------------ T8 contract
case = {"case_id": "T8-001",
        "output_contract": ["trend_analysis", "representative_works",
                            "research_gaps", "evidence_matrix",
                            "uncertainty", "journal_submission_id"],
        "research_question": "demo"}
r, tables, result, out, tmp = build(sample_records, sample_cfg, case=case)
check("T8 contract fields present",
      all(f in result for f in case["output_contract"]))
check("T8 unfillable declared unfilled + partial",
      result["unfilled_contract_fields"] == ["journal_submission_id"]
      and result["status"] == "partial",
      f"{result['unfilled_contract_fields']} {result['status']}")
check("T8 case_id carried", result["case_id"] == "T8-001")
r = run_cli(["verify", "--case", os.path.join(tmp, "case.json"),
             "--out-dir", out])
check("T8 verify PASS on honest partial", r.returncode == 0,
      r.stdout[-300:])
# tamper: flip a stage in tables -> verify must FAIL
tp = os.path.join(out, "trend_tables.json")
tampered = json.load(open(tp))
tampered["terms"][0]["stage"] = "declining" \
    if tampered["terms"][0]["stage"] != "declining" else "emerging"
json.dump(tampered, open(tp, "w"))
r = run_cli(["verify", "--case", os.path.join(tmp, "case.json"),
             "--out-dir", out])
check("T8 verify FAIL on tampered stage", r.returncode == 1,
      r.stdout[-300:])
# clean case reaches completed
case_clean = {"case_id": "T8-002",
              "output_contract": ["trend_analysis", "evidence_matrix",
                                  "uncertainty"]}
r, tables, result, out, tmp = build(sample_records, sample_cfg,
                                    case=case_clean)
check("T8 clean case completed", result["status"] == "completed",
      str(result["status"]))

# ------------------------------------------------------------ T9 fallback
tmp = tempfile.mkdtemp()
r = run_cli(["build", "--records", os.path.join(tmp, "nope.json"),
             "--out-dir", os.path.join(tmp, "out")])
check("T9 missing records -> partial exit 0",
      r.returncode == 0
      and json.load(open(os.path.join(tmp, "out", "result.json")))
      ["status"] == "partial", r.stdout + r.stderr[-200:])
bad = os.path.join(tmp, "bad.json")
open(bad, "w").write("{not json")
r = run_cli(["build", "--records", bad,
             "--out-dir", os.path.join(tmp, "out2")])
check("T9 bad JSON -> partial exit 0",
      r.returncode == 0
      and os.path.exists(os.path.join(tmp, "out2", "result.json")))
messy = [{"id": "M1", "year": 2023, "terms": ["x"], "citations": "12",
          "venue": "V", "authors": "A", "title": "m1"},
         {"id": "M1", "year": 2023, "terms": ["x"], "citations": 3,
          "venue": "V", "authors": ["A"], "title": "m1 dup"},
         {"id": "M2", "year": "unknown", "terms": ["x"]},
         "not-a-dict",
         {"id": "M3", "year": "2024-05", "terms": "x, y",
          "citations": "n/a", "title": "m3"}]
r, tables, result, out, tmp = build(messy, {})
em = tables["evidence_matrix"]
check("T9 messy conservation (5 = used+dup+rejected)",
      em["conservation_ok"] and em["input_records"] == 5
      and em["counts"].get("used") == 2
      and em["counts"].get("duplicate_merged") == 1
      and em["counts"].get("rejected") == 2, str(em["counts"]))

# ------------------------------------------------- T10 platform layout sim
sim = tempfile.mkdtemp()
skill_dir = os.path.join(sim, "weekly-skill")
shutil.copytree(ROOT, skill_dir)
inp = os.path.join(sim, "input")
os.makedirs(inp)
json.dump(case_clean, open(os.path.join(inp, "case.json"), "w"))
json.dump(sample_records, open(os.path.join(inp, "records.json"), "w"))
json.dump(sample_cfg, open(os.path.join(inp, "config.json"), "w"))
work = os.path.join(sim, "work")
outd = os.path.join(sim, "output")
os.makedirs(work)
script = os.path.join(skill_dir, "trend_analysis.py")
r1 = subprocess.run([sys.executable, script, "init", "--case",
                     os.path.join(inp, "case.json"), "--out-dir", outd],
                    capture_output=True, text=True, cwd=work)
r2 = subprocess.run([sys.executable, script, "build", "--case",
                     os.path.join(inp, "case.json"), "--records",
                     os.path.join(inp, "records.json"), "--config",
                     os.path.join(inp, "config.json"), "--out-dir", outd],
                    capture_output=True, text=True, cwd=work)
r3 = subprocess.run([sys.executable, script, "verify", "--case",
                     os.path.join(inp, "case.json"), "--out-dir", outd],
                    capture_output=True, text=True, cwd=work)
check("T10 platform-layout init/build/verify",
      r1.returncode == 0 and r2.returncode == 0 and r3.returncode == 0,
      (r1.stdout + r2.stdout + r3.stdout)[-400:])

# ------------------------------------------------------------- summary
passed = sum(1 for _, ok, _ in RESULTS if ok)
print(f"\n{passed}/{len(RESULTS)} passed")
sys.exit(0 if passed == len(RESULTS) else 1)
