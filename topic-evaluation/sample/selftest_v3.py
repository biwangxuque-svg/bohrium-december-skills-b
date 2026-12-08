#!/usr/bin/env python3
"""v3 self-test: material mining ground truth + overrides + layout.

Planted ground truth in sample/v3-input/:
  sources S1..S5 (S3 vs S5 planted conclusion conflict; S1/S5 gap
  sentences; screening protocol 120/80/5 with 75 excluded);
  topics T1 true novelty (joint frailty, not covered), T2 duplicate
  (delta sentence copied from S2 -> covers_delta -> novelty 0),
  T3 infeasible (national registry access contradicted in
  constraints -> feasibility 0), T4 high overlap with S4 (novelty 2),
  T5 vague (needs_sharpening), T6 evidence-sufficient strong topic.
Contract fields are Chinese names plus one planted unfillable field.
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
INPUT = os.path.join(HERE, "v3-input")

passed, failed = [], []


def check(name, ok, detail=""):
    (passed if ok else failed).append(name)
    print(("PASS " if ok else "FAIL ") + name +
          (f" — {detail}" if detail and not ok else ""))


def run_cli(*args, cwd=None):
    r = subprocess.run([sys.executable, DRIVER, *args],
                       capture_output=True, text=True, cwd=cwd)
    return r


def load(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


tmp = tempfile.mkdtemp(prefix="te-v3-")
work, out = os.path.join(tmp, "work"), os.path.join(tmp, "out")
case = os.path.join(INPUT, "case.json")

# --- init: mining ground truth -------------------------------------------
r = run_cli("init", "--case", case, "--out-dir", out, "--work-dir", work)
check("init exit 0", r.returncode == 0, r.stderr[-300:])
check("init mines 5 records / 6 topics",
      "records=5" in r.stdout and "topics=6" in r.stdout, r.stdout)
ledger = load(os.path.join(work, "ledger.json"))
topics = {t["id"]: t for t in ledger["topics"]}
check("topic ids T1..T6", sorted(topics) == [f"T{i}" for i in range(1, 7)])
src_ids = [s["id"] for s in ledger["evidence_scope"]["sources"]]
check("source ids S1..S5", src_ids == [f"S{i}" for i in range(1, 6)],
      str(src_ids))
proto = ledger["evidence_scope"]["search_protocol"]
check("screening mined 120/80/5",
      proto["screening"].get("identified") == 120
      and proto["screening"].get("screened") == 80
      and proto["screening"].get("included") == 5, str(proto))
check("databases mined", set(proto["databases"]) >= {"pubmed", "scopus"})
check("query mined", any("censored survival" in q
                          for q in proto["queries"]))

t2 = topics["T2"]
cov = [c for c in t2["closest_prior_work"] if c["covers_delta"]]
check("T2 delta coverage detected (S2)",
      len(cov) == 1 and cov[0]["source_id"] == "S2"
      and bool(cov[0]["coverage_locator"]), str(cov))
check("T2 delta_type none_found",
      t2["scores"]["novelty"]["delta_type"] == "none_found")
t1 = topics["T1"]
check("T1 not covered, closest is S1",
      not any(c["covers_delta"] for c in t1["closest_prior_work"])
      and t1["closest_prior_work"][0]["source_id"] == "S1")
check("T1 delta_type new_method",
      t1["scores"]["novelty"]["delta_type"] == "new_method")
check("T1 novelty draft 4 (distinct-delta lift)",
      t1["scores"]["novelty"]["score"] == 4,
      str(t1["scores"]["novelty"]["score"]))
t4 = topics["T4"]
check("T4 closest is S4 with high overlap",
      t4["closest_prior_work"][0]["source_id"] == "S4"
      and t4["closest_prior_work"][0]["overlap"]["jaccard"] >= 0.25,
      str(t4["closest_prior_work"][0]["overlap"]))
check("T4 novelty draft 2", t4["scores"]["novelty"]["score"] == 2)
t3p = {p["premise"]: p for p in topics["T3"]["feasibility_premises"]}
check("T3 data_access contradicted -> missing",
      t3p["data_access"]["status"] == "missing"
      and t3p["data_access"]["note"].startswith("contradicted"))
check("T3 feasibility draft 0",
      topics["T3"]["scores"]["feasibility"]["score"] == 0)
t1p = {p["premise"]: p["status"]
       for p in t1["feasibility_premises"]}
check("T1 premises: data/compute/skills/ethics evidenced, time assumed",
      t1p["data_access"] == "evidenced" and t1p["compute"] == "evidenced"
      and t1p["skills"] == "evidenced"
      and t1p["ethics_compliance"] == "evidenced"
      and t1p["time_window"] == "assumed", str(t1p))
t5q = topics["T5"]["sharpened_question"]
check("T5 sharpened gaps named",
      not t5q["variables"] and not t5q["baseline"]
      and not t5q["falsifiable"])
check("conflict S3/S5 mined",
      len(ledger["conflicting_evidence"]) == 1
      and {ledger["conflicting_evidence"][0]["source_a"],
           ledger["conflicting_evidence"][0]["source_b"]} == {"S3", "S5"},
      str(ledger["conflicting_evidence"]))
check("research gaps mined with evidence",
      len(ledger["research_gaps"]) >= 2
      and all(g["evidence"] for g in ledger["research_gaps"]))
check("every draft score carries anchored evidence or is null",
      all((e.get("score") is None) or
          (e.get("evidence") and all(
              ev.get("source") and ev.get("locator")
              for ev in e["evidence"]))
          for t in ledger["topics"] for e in t["scores"].values()))
check("draft judgements flagged provisional",
      all(t.get("provisional") for t in ledger["topics"]))
checklist = open(os.path.join(work, "review_checklist.md"),
                 encoding="utf-8").read()
check("checklist names T5 MISSING fields and T3 premise",
      "MISSING T5 sharpened_question.variables" in checklist
      and "MISSING T3 premise data_access" in checklist)

# --- lazy-agent path: init artifacts already complete ---------------------
result = load(os.path.join(out, "result.json"))
check("Chinese contract fields filled",
      all(result.get(f) is not None for f in
          ["选题评估", "排名", "新颖性评估", "可行性评估", "风险登记",
           "决策结论", "研究空白", "冲突证据", "证据矩阵", "比较矩阵",
           "问题拆解", "检索范围", "不确定性"]))
check("planted unfillable stays null + listed",
      result["journal_submission_id"] is None
      and result["unfilled_contract_fields"] == ["journal_submission_id"])
check("status partial (honest: unfillable field)",
      result["status"] == "partial")
check("change_records + sources present",
      isinstance(result.get("change_records"), list)
      and len(result.get("sources") or []) == 5)
report = load(os.path.join(out, "report.json"))
ranks = {r["id"]: r for r in report["ranking"]}
check("lazy ranking: T1/T6 top tie, T2 last, T5 needs_sharpening",
      ranks["T1"]["rank"] == 1 and ranks["T6"]["rank"] == 1
      and ranks["T2"]["rank"] == 5
      and [n["id"] for n in report["needs_sharpening"]] == ["T5"],
      str({k: v["rank"] for k, v in ranks.items()}))
check("T2 effective novelty 0 (cap audited)",
      ranks["T2"]["per_criterion"]["novelty"]["score"] == 0.0
      and any(c["topic"] == "T2" and c["criterion"] == "novelty"
              for c in report["caps_applied"]))
check("T3 effective feasibility 0",
      ranks["T3"]["per_criterion"]["feasibility"]["score"] == 0.0)
check("disposition conserved",
      report["disposition"]["conserved"]
      and report["disposition"]["topics_total"] == 6
      and report["disposition"]["ranked"] == 5
      and report["disposition"]["needs_sharpening"] == 1)
check("no validation problems on mined draft",
      report["validation_problems"] == [],
      str(report["validation_problems"]))

r = run_cli("verify", "--case", case, "--out-dir", out)
check("verify PASS on lazy path",
      r.returncode == 0 and "SELF_CHECK: PASS" in r.stdout, r.stdout[-400:])

# --- overrides path -------------------------------------------------------
ov = {"topics": {
    "T5": {"sharpened_question": {
        "object": "Hospital triage decisions for adult emergency patients",
        "variables": "Outcome is triage accuracy within 30 minutes",
        "baseline": "Compared with nurse-led triage as baseline",
        "falsifiable": "The claim fails if triage accuracy does not "
                       "improve by 5% versus baseline"},
        "scores": {
            "testability": {"score": 4, "evidence": [
                {"source": "task.md", "locator": "task.md:1",
                 "claim": "Sharpened by agent from task framing",
                 "kind": "inference"}]},
            "novelty": {"score": 2, "delta_type": "new_population",
                        "evidence": [
                            {"source": "S3", "locator": "sources.md:19",
                             "claim": "Closest work is EHR risk "
                                      "prediction, not triage",
                             "kind": "fact"}]}}},
    "T1": {"scores": {"novelty": {"score": 5,
                                  "delta_type": "new_method",
                                  "evidence": [
                                      {"source": "S1",
                                       "locator": "sources.md:11",
                                       "claim": "IPCW assumes "
                                                "non-informative "
                                                "censoring",
                                       "kind": "fact"},
                                      {"source": "S5",
                                       "locator": "sources.md:41",
                                       "claim": "Frailty under "
                                                "informative censoring "
                                                "is an open question",
                                       "kind": "fact"}]}}}}}
with open(os.path.join(work, "overrides.json"), "w", encoding="utf-8") as f:
    json.dump(ov, f, ensure_ascii=False)
r = run_cli("run", "--case", case, "--ledger",
            os.path.join(work, "ledger.json"), "--out-dir", out)
check("run with overrides exit 0", r.returncode == 0, r.stderr[-300:])
report2 = load(os.path.join(out, "report.json"))
ranks2 = {r["id"]: r for r in report2["ranking"]}
check("T5 rankable after sharpening override",
      "T5" in ranks2 and report2["needs_sharpening"] == [])
check("T1 novelty 5 kept after override",
      ranks2["T1"]["per_criterion"]["novelty"]["score"] == 5.0)
check("T1 sole rank 1 after override", ranks2["T1"]["rank"] == 1
      and ranks2["T6"]["rank"] == 2)
result2 = load(os.path.join(out, "result.json"))
check("override change records audited",
      any("agent_override" == c.get("basis")
          for c in result2["change_records"]))
r = run_cli("verify", "--case", case, "--out-dir", out)
check("verify PASS after overrides",
      r.returncode == 0 and "SELF_CHECK: PASS" in r.stdout, r.stdout[-400:])

# --- determinism ----------------------------------------------------------
out2 = os.path.join(tmp, "out2")
run_cli("run", "--case", case, "--ledger",
        os.path.join(work, "ledger.json"), "--out-dir", out2)
same = all(open(os.path.join(out, f), "rb").read()
           == open(os.path.join(out2, f), "rb").read()
           for f in ("result.json", "report.json", "comparison.md",
                     "evaluation.md", "evidence_matrix.md"))
check("deterministic rerun byte-identical", same)

# --- platform-layout simulation ------------------------------------------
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
check("platform layout artifacts complete",
      all(os.path.isfile(os.path.join(sim_out, f)) for f in
          ("result.json", "report.json", "ledger.json", "evaluation.md",
           "comparison.md", "evidence_matrix.md")))

print(f"\n{len(passed)}/{len(passed) + len(failed)} passed")
sys.exit(1 if failed else 0)
