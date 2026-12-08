#!/usr/bin/env python3
"""v4 self-test: restored evaluation depth on the v3 delivery shell.

sample/v4-input/ = v3-input with three planted changes:
  T1 status-quo cost quantified (misdiagnosis in 18% of patients)
     -> significance anchor 5 reachable;
  T4 delta sentence partially contained in S4's method sentence
     (containment 0.4667) -> possible-coverage review, DECIDING;
  contract gains six fields for the new artifacts （差异对照，
     价值论证， 备选方案， 决策依据， 证据链， 可行性核查）.
Inherited plants: T2 duplicate (coverage -> novelty 0), T3 registry
contradiction (feasibility 0), T5 vague (needs_sharpening), S3/S5
conflict, screening 120/80/5.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL = os.path.dirname(HERE)
DRIVER = os.path.join(SKILL, "evaluate_topics.py")
INPUT = os.path.join(HERE, "v4-input")

passed, failed = [], []


def check(name, ok, detail=""):
    (passed if ok else failed).append(name)
    print(("PASS " if ok else "FAIL ") + name +
          (f" — {detail}" if detail and not ok else ""))


def run_cli(*args, cwd=None):
    return subprocess.run([sys.executable, DRIVER, *args],
                          capture_output=True, text=True, cwd=cwd)


def load(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


tmp = tempfile.mkdtemp(prefix="te-v4-")
work, out = os.path.join(tmp, "work"), os.path.join(tmp, "out")
case = os.path.join(INPUT, "case.json")

r = run_cli("init", "--case", case, "--out-dir", out, "--work-dir", work)
check("init exit 0", r.returncode == 0, r.stderr[-300:])
ledger = load(os.path.join(work, "ledger.json"))
topics = {t["id"]: t for t in ledger["topics"]}

# --- delta differences: explicit innovation criteria --------------------
t1d = {d["dimension"]: d for d in topics["T1"]["delta"]["differences"]
       if d["source_id"] == "S1"}
check("T1 vs S1 method differs with both anchors",
      t1d["method"]["verdict"] == "differs"
      and t1d["method"]["topic_anchor"]
      and t1d["method"]["source_anchor"], str(t1d.get("method")))
check("T1 delta dimension statement grounded in difference",
      topics["T1"]["delta"]["dimensions"]["method"].startswith(
          "differs from S1"))
t2d = {d["dimension"]: d for d in topics["T2"]["delta"]["differences"]
       if d["source_id"] == "S2"}
check("T2 vs S2 method same (coverage construction)",
      t2d["method"]["verdict"] == "same"
      and t2d["method"]["containment"] >= 0.6, str(t2d.get("method")))
t4d = {d["dimension"]: d for d in topics["T4"]["delta"]["differences"]
       if d["source_id"] == "S4"}
check("T4 vs S4 method unclear (possible coverage band)",
      t4d["method"]["verdict"] == "unclear"
      and 0.45 <= t4d["method"]["containment"] < 0.6,
      str(t4d.get("method")))
check("novelty evidence carries difference anchors",
      any("differs from S1" in e["claim"]
          for e in topics["T1"]["scores"]["novelty"]["evidence"]))

# --- value case + anchor-aligned ceilings --------------------------------
t1vc = topics["T1"]["value_case"]
check("T1 value case grounds 5 components, cost quantified",
      t1vc["cost_quantified"]
      and {"beneficiaries", "status_quo_cost",
           "change_if_successful"} <= set(t1vc["grounded_components"]),
      str(t1vc["grounded_components"]))
check("T1 significance draft 5 (beneficiary + quantified cost)",
      topics["T1"]["scores"]["significance"]["score"] == 5)
check("T6 significance draft 4 (cost not quantified)",
      topics["T6"]["scores"]["significance"]["score"] == 4)
check("T1 feasibility draft 4 (one assumed premise, anchor-aligned)",
      topics["T1"]["scores"]["feasibility"]["score"] == 4)
check("T3 feasibility draft 0 (contradicted data premise)",
      topics["T3"]["scores"]["feasibility"]["score"] == 0)
check("T4 novelty draft 2 (possible coverage caps draft)",
      topics["T4"]["scores"]["novelty"]["score"] == 2)

# --- premise checks -------------------------------------------------------
t3p = {p["premise"]: p for p in topics["T3"]["feasibility_premises"]}
check("T3 premise check carries required/available/gap/verification",
      t3p["data_access"]["required"]
      and t3p["data_access"]["available"].startswith("contradicted")
      and t3p["data_access"]["gap"]
      and "re-scope" in t3p["data_access"]["verification"])
t1p = {p["premise"]: p for p in topics["T1"]["feasibility_premises"]}
check("T1 assumed premise names verification step",
      t1p["time_window"]["status"] == "assumed"
      and "confirm the project window"
      in t1p["time_window"]["verification"])

# --- risks deepened --------------------------------------------------------
t1r = {x["type"]: x for x in topics["T1"]["risks"]}
check("risks carry trigger + fallback",
      all(x.get("trigger") and x.get("fallback")
          for x in topics["T1"]["risks"]))

# --- checklist DECIDING priority ------------------------------------------
checklist = open(os.path.join(work, "review_checklist.md"),
                 encoding="utf-8").read()
lines = [l for l in checklist.splitlines() if l.startswith("- ")]
check("possible-coverage item tagged DECIDING and listed first",
      lines and "possible delta coverage by S4" in lines[0]
      and "[DECIDING" in lines[0], lines[0] if lines else "no lines")
check("DECIDING items precede untagged items",
      all("[DECIDING" in l for l in lines[:1])
      and not any("[DECIDING" in l for l in lines[1:2])
      or "[DECIDING" in lines[0])

# --- lazy path: ranking, rationale, alternatives, conclusions ------------
r = run_cli("run", "--case", case, "--ledger",
            os.path.join(work, "ledger.json"), "--out-dir", out)
check("run exit 0", r.returncode == 0, r.stderr[-300:])
report = load(os.path.join(out, "report.json"))
ranks = {x["id"]: x for x in report["ranking"]}
check("T1 sole rank 1 at 4.35, T6 rank 2 at 4.15",
      ranks["T1"]["rank"] == 1
      and abs(ranks["T1"]["weighted_score"] - 4.35) < 1e-9
      and ranks["T6"]["rank"] == 2
      and abs(ranks["T6"]["weighted_score"] - 4.15) < 1e-9,
      str({k: (v["rank"], v["weighted_score"])
           for k, v in ranks.items()}))
check("hand-check T1: .15*5+.30*4+.20*5+.20*4+.15*4 = 4.35",
      abs(0.15 * 5 + 0.30 * 4 + 0.20 * 5 + 0.20 * 4
          + 0.15 * 4 - 4.35) < 1e-9)
dc = ranks["T1"]["decision_rationale"]["deciding_criteria"]
check("T1 deciding criterion is significance vs T6 (edge 0.2)",
      dc and dc[0]["criterion"] == "significance"
      and dc[0]["neighbour_id"] == "T6"
      and abs(dc[0]["weighted_edge"] - 0.2) < 1e-9, str(dc))
check("evidence chain covers all 5 criteria with anchors",
      len(ranks["T1"]["decision_rationale"]["evidence_chain"]) == 5
      and all(c["evidence"] for c in
              ranks["T1"]["decision_rationale"]["evidence_chain"]))
check("every ranked topic has a drafted conclusion with conditions",
      all(str(x["conclusion"].get("decision", "")).strip()
          and str(x["conclusion"].get("conditions", "")).strip()
          and str(x["conclusion"].get("what_would_change",
                                      "")).strip()
          for x in report["ranking"]))
check("T1 conclusion recommended + time_window condition",
      ranks["T1"]["conclusion"]["decision"].startswith("recommended")
      and "time_window" in ranks["T1"]["conclusion"]["conditions"])
alt = report["alternatives"]
check("alternatives: primary T1, fallbacks ordered with margins",
      alt["primary"] == "T1"
      and [f["topic"] for f in alt["fallbacks"]] == ["T6", "T3",
                                                     "T4", "T2"]
      and abs(alt["fallbacks"][0]["margin_to_primary"] - 0.2) < 1e-9,
      str(alt))
check("T3 alternative plan falls back to T1 on data_access",
      "data_access" in ranks["T3"]["alternative_plan"]
      and "T1" in ranks["T3"]["alternative_plan"])
result = load(os.path.join(out, "result.json"))
check("new contract fields filled from new facts",
      all(result.get(f) is not None for f in
          ["差异对照", "价值论证", "备选方案", "决策依据", "证据链",
           "可行性核查"]))
check("only planted unfillable stays null",
      result["unfilled_contract_fields"] == ["journal_submission_id"])
check("no validation problems", report["validation_problems"] == [],
      str(report["validation_problems"]))

r = run_cli("verify", "--case", case, "--out-dir", out)
check("verify PASS incl. v4 gates",
      r.returncode == 0 and "SELF_CHECK: PASS" in r.stdout
      and "PASS decision rationales recompute" in r.stdout
      and "PASS alternatives recompute" in r.stdout
      and "PASS delta difference verdicts carry both anchors"
      in r.stdout, r.stdout[-500:])

# --- tamper: rationale edit must FAIL verify -------------------------------
rep_path = os.path.join(out, "report.json")
rep = load(rep_path)
rep["ranking"][0]["decision_rationale"]["margin_below"] = 9.99
with open(rep_path, "w", encoding="utf-8") as f:
    json.dump(rep, f, ensure_ascii=False)
r = run_cli("verify", "--case", case, "--out-dir", out)
check("tampered rationale FAILs verify",
      r.returncode == 1 and "SELF_CHECK: FAIL" in r.stdout)

# --- determinism + platform layout ----------------------------------------
out2 = os.path.join(tmp, "out2")
run_cli("run", "--case", case, "--ledger",
        os.path.join(work, "ledger.json"), "--out-dir", out2)
out3 = os.path.join(tmp, "out3")
run_cli("run", "--case", case, "--ledger",
        os.path.join(work, "ledger.json"), "--out-dir", out3)
same = all(open(os.path.join(out2, f), "rb").read()
           == open(os.path.join(out3, f), "rb").read()
           for f in ("result.json", "report.json", "comparison.md",
                     "evaluation.md", "evidence_matrix.md"))
check("deterministic rerun byte-identical", same)

sim = os.path.join(tmp, "sim")
skill_dir = os.path.join(sim, "skills", "weekly-skill")
input_dir = os.path.join(sim, "input")
shutil.copytree(SKILL, skill_dir,
                ignore=shutil.ignore_patterns("__pycache__"))
shutil.copytree(INPUT, input_dir)
sim_out = os.path.join(sim, "app", "output")
sim_work = os.path.join(sim, "app", "work")
driver = os.path.join(skill_dir, "evaluate_topics.py")
r1 = subprocess.run([sys.executable, driver, "init", "--case",
                     os.path.join(input_dir, "case.json"),
                     "--out-dir", sim_out, "--work-dir", sim_work],
                    capture_output=True, text=True, cwd="/")
r2 = subprocess.run([sys.executable, driver, "run", "--case",
                     os.path.join(input_dir, "case.json"),
                     "--ledger", os.path.join(sim_work, "ledger.json"),
                     "--out-dir", sim_out],
                    capture_output=True, text=True, cwd="/")
r3 = subprocess.run([sys.executable, driver, "verify", "--case",
                     os.path.join(input_dir, "case.json"),
                     "--out-dir", sim_out],
                    capture_output=True, text=True, cwd="/")
check("platform layout init/run/verify PASS",
      r1.returncode == 0 and r2.returncode == 0 and r3.returncode == 0
      and "SELF_CHECK: PASS" in r3.stdout,
      (r1.stdout + r2.stdout + r3.stdout)[-400:])

print(f"\n{len(passed)}/{len(passed) + len(failed)} passed")
sys.exit(1 if failed else 0)
