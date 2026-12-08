#!/usr/bin/env python3
"""Ground-truth self-test for evaluate_topics.py v2 (stdlib only).

Planted topics in sample/ledger-v2.json:
  GT1 true novelty (new_method, 3 closest, none covers)  -> 4.45, rank 2
  GT2 duplicate (agent claims novelty 4, delta none_found)-> capped to 0, 2.45
  GT3 infeasible (data premise missing, claims feas 5)    -> capped to 2, 3.15
  GT4 high scoop risk (high/high, no mitigation, claims 4)-> capped to 2, 3.30
  GT5 vague topic                                         -> needs_sharpening
  GT6 novelty evidence missing                            -> 5.00 provisional, rank 1

Run: python3 sample/selftest_v2.py   (from the package root)
"""
import json
import os
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import evaluate_topics as et  # noqa: E402

PASS = []


def check(name, cond, detail=""):
    PASS.append(cond)
    print(f"{'PASS' if cond else 'FAIL'} {name}" + (f" — {detail}" if not cond else ""))


ledger = et.load_json(os.path.join(ROOT, "sample", "ledger-v2.json"))
report = et.build_report(ledger)
rows = {r["id"]: r for r in report["ranking"]}

# --- ranking & scores (hand-computed) ---
check("GT6 rank 1 provisional 5.00",
      rows["GT6"]["rank"] == 1 and rows["GT6"]["weighted_score"] == 5.0
      and rows["GT6"]["provisional"] and rows["GT6"]["coverage"] == 0.7,
      str(rows["GT6"]))
check("GT1 rank 2 score 4.45",
      rows["GT1"]["rank"] == 2 and rows["GT1"]["weighted_score"] == 4.45,
      str(rows["GT1"]["weighted_score"]))
check("GT4 rank 3 score 3.30",
      rows["GT4"]["rank"] == 3 and rows["GT4"]["weighted_score"] == 3.30,
      str(rows["GT4"]["weighted_score"]))
check("GT3 rank 4 score 3.15",
      rows["GT3"]["rank"] == 4 and rows["GT3"]["weighted_score"] == 3.15,
      str(rows["GT3"]["weighted_score"]))
check("GT2 rank 5 score 2.45",
      rows["GT2"]["rank"] == 5 and rows["GT2"]["weighted_score"] == 2.45,
      str(rows["GT2"]["weighted_score"]))
check("GT5 needs_sharpening with baseline+falsifiable+variables gaps",
      len(report["needs_sharpening"]) == 1
      and set(report["needs_sharpening"][0]["gaps"])
      == {"variables", "baseline", "falsifiable"},
      str(report["needs_sharpening"]))

# --- caps ---
caps = {(c["topic"], c["criterion"]): c for c in report["caps_applied"]}
check("GT2 novelty capped 4->0 (none_found)",
      caps.get(("GT2", "novelty"), {}).get("effective") == 0, str(caps))
check("GT3 feasibility capped 5->2 (missing data premise)",
      caps.get(("GT3", "feasibility"), {}).get("effective") == 2, str(caps))
check("GT4 risk capped 4->2 (high/high no mitigation)",
      caps.get(("GT4", "risk_manageability"), {}).get("effective") == 2,
      str(caps))
check("no other caps", len(caps) == 3, str(list(caps)))
check("GT1 novelty 5 kept (3 closest, new_method)",
      rows["GT1"]["per_criterion"]["novelty"]["score"] == 5)
check("GT6 novelty cannot_assess, not zeroed",
      rows["GT6"]["per_criterion"]["novelty"] == "cannot_assess"
      and rows["GT6"]["cannot_assess"] == ["novelty"])
check("no validation problems on clean v2 ledger",
      report["validation_problems"] == [], str(report["validation_problems"]))

# --- sensitivity ---
sens = report["sensitivity"]
dom = {(d["dominates"], d["dominated"]) for d in sens["dominance"]}
check("GT1 dominates GT4 and GT3",
      ("GT1", "GT4") in dom and ("GT1", "GT3") in dom, str(dom))
check("GT4 does not dominate GT3", ("GT4", "GT3") not in dom)
ft = {(f["pair"][0], f["pair"][1], f["criterion"]): f["multiplier"]
      for f in sens["flip_thresholds"]}
m = ft.get(("GT3", "GT4", "significance")) or ft.get(("GT4", "GT3", "significance"))
check("GT3/GT4 flip threshold on significance ~= x1.75",
      m is not None and abs(m - 1.75) < 0.05, str(ft))
dec = [d for d in sens["deciding_evidence"] if d["topic"] == "GT6"]
check("GT6 deciding evidence: novelty tie-below GT1 needs 3.1667",
      len(dec) == 1 and dec[0]["tie_below"]["neighbour"] == "GT1"
      and abs(dec[0]["tie_below"]["score_needed"] - 3.1667) < 0.01
      and dec[0]["tie_below"]["reachable"], str(dec))
check("adjacent margin GT6-GT1 = 0.55",
      sens["adjacent_margins"][0]["score_gap"] == 0.55,
      str(sens["adjacent_margins"]))

# --- negative gates ---
neg = json.loads(json.dumps(ledger))
neg["topics"][0]["scores"]["novelty"]["evidence"] = []
rep_neg = et.build_report(neg)
r0 = {r["id"]: r for r in rep_neg["ranking"]}["GT1"]
check("evidence-free score -> cannot_assess + problem",
      r0["per_criterion"]["novelty"] == "cannot_assess"
      and any("without evidence" in p for p in rep_neg["validation_problems"]),
      str(rep_neg["validation_problems"]))

neg2 = json.loads(json.dumps(ledger))
neg2["topics"][0]["closest_prior_work"][0]["covers_delta"] = True
neg2["topics"][0]["closest_prior_work"][0]["coverage_locator"] = "Table 3"
rep2 = et.build_report(neg2)
caps2 = {(c["topic"], c["criterion"]): c for c in rep2["caps_applied"]}
check("covers_delta caps novelty 5->2",
      caps2.get(("GT1", "novelty"), {}).get("effective") == 2, str(caps2))

neg3 = json.loads(json.dumps(ledger))
neg3["topics"][0]["scores"]["novelty"]["delta_type"] = "new_population"
neg3["topics"][0]["scores"]["novelty"].pop("nonobvious_argument", None)
rep3 = et.build_report(neg3)
caps3 = {(c["topic"], c["criterion"]): c for c in rep3["caps_applied"]}
check("new_population 5 without argument capped at 3",
      caps3.get(("GT1", "novelty"), {}).get("effective") == 3, str(caps3))

# --- contract filling + verify via CLI in temp dirs ---
tmp = tempfile.mkdtemp(prefix="topic-eval-selftest-")
out = os.path.join(tmp, "out")
work = os.path.join(tmp, "work")
case = os.path.join(ROOT, "sample", "case.json")
r = subprocess.run([sys.executable, os.path.join(ROOT, "evaluate_topics.py"),
                    "init", "--case", case, "--out-dir", out,
                    "--work-dir", work], capture_output=True, text=True)
check("init exits 0 and writes artifacts", r.returncode == 0
      and os.path.isfile(os.path.join(out, "result.json")), r.stderr)
res = et.load_json(os.path.join(out, "result.json"))
check("init result has case_id + all contract fields + partial",
      res["case_id"] == "SAMPLE-CASE-31" and res["status"] == "partial"
      and "journal_submission_id" in res["unfilled_contract_fields"]
      and res["journal_submission_id"] is None, str(res)[:300])
r = subprocess.run([sys.executable, os.path.join(ROOT, "evaluate_topics.py"),
                    "run", "--case", case,
                    "--ledger", os.path.join(ROOT, "sample", "ledger-v2.json"),
                    "--out-dir", out], capture_output=True, text=True)
check("run exits 0", r.returncode == 0, r.stderr)
res = et.load_json(os.path.join(out, "result.json"))
check("run: only journal_submission_id unfilled, status partial",
      res["unfilled_contract_fields"] == ["journal_submission_id"]
      and res["status"] == "partial", str(res["unfilled_contract_fields"]))
check("run: ranking field filled with GT6 first",
      res["ranking"][0]["id"] == "GT6")
r = subprocess.run([sys.executable, os.path.join(ROOT, "evaluate_topics.py"),
                    "verify", "--case", case, "--out-dir", out],
                   capture_output=True, text=True)
check("verify PASS on honest partial", r.returncode == 0
      and "SELF_CHECK: PASS" in r.stdout, r.stdout + r.stderr)
# tamper: change a delivered score -> verify must FAIL
rep = et.load_json(os.path.join(out, "report.json"))
rep["ranking"][1]["weighted_score"] = 9.99
et.dump_json(rep, os.path.join(out, "report.json"))
r = subprocess.run([sys.executable, os.path.join(ROOT, "evaluate_topics.py"),
                    "verify", "--case", case, "--out-dir", out],
                   capture_output=True, text=True)
check("verify FAILs on tampered score", r.returncode == 1
      and "SELF_CHECK: FAIL" in r.stdout, r.stdout)
# clean case -> completed
out2 = os.path.join(tmp, "out2")
r = subprocess.run([sys.executable, os.path.join(ROOT, "evaluate_topics.py"),
                    "run", "--case",
                    os.path.join(ROOT, "sample", "case-clean.json"),
                    "--ledger", os.path.join(ROOT, "sample", "ledger-v2.json"),
                    "--out-dir", out2], capture_output=True, text=True)
res2 = et.load_json(os.path.join(out2, "result.json"))
check("clean case: status partial only because GT6 provisional",
      res2["unfilled_contract_fields"] == [] and res2["status"] == "partial",
      str(res2["status"]))
# missing ledger -> partial artifacts, exit 0
out3 = os.path.join(tmp, "out3")
r = subprocess.run([sys.executable, os.path.join(ROOT, "evaluate_topics.py"),
                    "run", "--case", case,
                    "--ledger", os.path.join(tmp, "nope.json"),
                    "--out-dir", out3], capture_output=True, text=True)
check("missing ledger still writes partial set, exit 0",
      r.returncode == 0 and os.path.isfile(os.path.join(out3, "result.json")),
      r.stderr)
# determinism
out4 = os.path.join(tmp, "out4")
subprocess.run([sys.executable, os.path.join(ROOT, "evaluate_topics.py"),
                "run", "--case", case,
                "--ledger", os.path.join(ROOT, "sample", "ledger-v2.json"),
                "--out-dir", out4], capture_output=True, text=True)
same = open(os.path.join(out, "comparison.md"), encoding="utf-8").read() == \
    open(os.path.join(out4, "comparison.md"), encoding="utf-8").read()
check("deterministic rerun (comparison.md byte-identical)", same)

print(f"\n{sum(PASS)}/{len(PASS)} passed")
sys.exit(0 if all(PASS) else 1)
