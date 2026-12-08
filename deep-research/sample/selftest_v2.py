#!/usr/bin/env python3
"""v2 truth suite for deep-research-ledger. Run from the package root:
  python3 sample/selftest_v2.py
Prints one line per assertion and a final PASS count. Stdlib only.
"""
import copy
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "research_ledger.py"
sys.path.insert(0, str(ROOT))
import research_ledger as rl  # noqa: E402

passed, failed = 0, 0


def check(name, cond, detail=""):
    global passed, failed
    if cond:
        passed += 1
        print(f"PASS {name}")
    else:
        failed += 1
        print(f"FAIL {name} {detail}")


def load_sample():
    return json.loads((ROOT / "sample" / "ledger.json").read_text(encoding="utf-8"))


def analyse(d, tool=None):
    return rl.analyse(d, tool or [], [])[0]


# T1 main sample: planted states, strengths, gaps, metrics
d = load_sample()
tool, _ = rl.parse_tool_log(ROOT / "sample" / "tool-log.jsonl")
cov = analyse(d, tool)
check("T1 states", cov["summary"]["states"] ==
      {"conflicting": 1, "sufficient": 1, "thin_weak_only": 1}, str(cov["summary"]))
check("T1 C1 multi-source", cov["claims"]["C1"]["strength"] == "multi_source_consistent")
check("T1 C2 conflicting", cov["claims"]["C2"]["strength"] == "conflicting")
check("T1 C3 weak only", cov["claims"]["C3"]["strength"] == "weak_only")
check("T1 no problems", cov["problems"] == [], str(cov["problems"]))
check("T1 backlink rate 1.0", cov["metrics"]["claim_backlink_rate"] == 1.0)
check("T1 anchor rate 1.0", cov["metrics"]["evidence_anchor_rate"] == 1.0)
check("T1 gaps", {(g["sub_question"], g["kind"]) for g in cov["gaps"]} ==
      {("SQ2", "unresolved_conflict"), ("SQ3", "weak_evidence_only")})
check("T1 proposal inherits contested",
      cov["proposals"]["P1"]["inherited_status"] == "contested")

# T2 same-source fragments cannot manufacture sufficiency
d2 = copy.deepcopy(d)
d2["evidence"] = [e for e in d2["evidence"] if e["id"] in ("E1",)]
e1b = copy.deepcopy(d2["evidence"][0]); e1b["id"] = "E1b"; e1b["locator"] = "p-015"
d2["evidence"].append(e1b)
d2["claims"] = [{"id": "C1", "text": "x", "sub_question": "SQ1",
                 "evidence": ["E1", "E1b"], "status": "established",
                 "claim_kind": "direct"}]
d2["conflicts"] = []; d2["assertions"] = []; d2["proposals"] = []
cov2 = analyse(d2)
check("T2 same-source -> thin_single_source",
      cov2["sub_questions"]["SQ1"]["state"] == "thin_single_source",
      cov2["sub_questions"]["SQ1"]["state"])
check("T2 single-source established blocked",
      any("single source" in p for p in cov2["problems"]), str(cov2["problems"]))
d2["claims"][0]["scope_bounded"] = True
cov2b = analyse(d2)
check("T2 scope-bounded high single source allowed",
      not any("single source" in p for p in cov2b["problems"]), str(cov2b["problems"]))

# T3 conflict without adjudication record is a problem
d3 = copy.deepcopy(d); d3["conflicts"] = []
cov3 = analyse(d3)
check("T3 missing adjudication blocked",
      any("no adjudication record" in p for p in cov3["problems"]), str(cov3["problems"]))

# T4 screening reconciliation + exclusion reason
d4 = copy.deepcopy(d)
d4["sub_questions"][0]["search"]["included"] = 9
cov4 = analyse(d4)
check("T4 screening mismatch blocked",
      any("does not reconcile" in p for p in cov4["problems"]), str(cov4["problems"]))
d4b = copy.deepcopy(d)
for r in d4b["records"]:
    if r["id"] == "R7":
        r["reason_code"] = "included"
cov4b = analyse(d4b)
check("T4 exclusion without reason blocked",
      any("without an exclusion reason" in p for p in cov4b["problems"]),
      str(cov4b["problems"]))

# T5 unanchored claim + quote-less evidence
d5 = copy.deepcopy(d)
d5["claims"].append({"id": "C9", "text": "unanchored", "sub_question": "SQ1",
                     "evidence": [], "status": "unknown", "claim_kind": "direct",
                     "needed_evidence": "x"})
d5["evidence"][0]["quote"] = ""
cov5 = analyse(d5)
check("T5 unanchored assertion listed",
      any(u["id"] == "C9" for u in cov5["unanchored_assertions"]))
check("T5 quote-less evidence blocked",
      any("no verbatim quote" in p for p in cov5["problems"]), str(cov5["problems"]))

# T6 vendor-only evidence cannot establish; credibility tiers fixed
d6 = copy.deepcopy(d)
d6["claims"] = [{"id": "C3", "text": "x", "sub_question": "SQ3",
                 "evidence": ["E6"], "status": "established", "claim_kind": "direct"}]
cov6 = analyse(d6)
check("T6 vendor-only established blocked",
      any("weak evidence only" in p for p in cov6["problems"]), str(cov6["problems"]))
check("T6 credibility tiers",
      cov["sources"]["S1"]["credibility_tier"] == "A"
      and cov["sources"]["S3"]["credibility_tier"] == "C"
      and cov["sources"]["S6"]["credibility_tier"] == "D")

# T7 inference gating
d7 = copy.deepcopy(d)
d7["claims"].append({"id": "C8", "text": "inferred", "sub_question": "SQ1",
                     "evidence": ["E1"], "status": "established",
                     "claim_kind": "inference", "premise_claims": ["C2"],
                     "reasoning": "because"})
cov7 = analyse(d7)
check("T7 inference on contested premise blocked",
      any("non-established premise" in p for p in cov7["problems"]), str(cov7["problems"]))

# T8 tool-log duplicate retrieval + failed step note
tool8 = tool + [{"seq": 8, "sub_question": "SQ1", "tool": "search",
                 "params": {"query": "magnetic nanoparticle phosphate adsorption capacity",
                            "source": "provided corpus"},
                 "result": {"hits": 41}, "status": "ok", "note": ""},
                {"seq": 9, "sub_question": "SQ2", "tool": "fetch",
                 "params": {}, "result": {}, "status": "error", "note": ""}]
cov8 = analyse(d, tool8)
check("T8 duplicate retrieval counted",
      cov8["tool_log"]["duplicate_retrieval_steps"] == 1, str(cov8["tool_log"]))
check("T8 failed step without note blocked",
      any("failed without a note" in p for p in cov8["problems"]), str(cov8["problems"]))

# T9 build/verify round trip + tamper detection + malformed fallback
tmp = Path(tempfile.mkdtemp(prefix="dr-v2-"))
out = tmp / "out"
r = subprocess.run([sys.executable, str(SCRIPT), "build", "--case",
                    str(ROOT / "sample" / "case.json"), "--ledger",
                    str(ROOT / "sample" / "ledger.json"), "--tool-log",
                    str(ROOT / "sample" / "tool-log.jsonl"), "--out-dir", str(out)],
                   capture_output=True, text=True)
check("T9 build exit 0", r.returncode == 0, r.stderr)
res = json.loads((out / "result.json").read_text())
check("T9 contract filled except deliberate field",
      res["unfilled_contract_fields"] == ["journal_submission_id"]
      and res["status"] == "partial", str(res.get("unfilled_contract_fields")))
check("T9 case_id", res["case_id"] == "DR-V2-SAMPLE-001")
v = subprocess.run([sys.executable, str(SCRIPT), "verify", "--case",
                    str(ROOT / "sample" / "case.json"), "--out-dir", str(out)],
                   capture_output=True, text=True)
check("T9 verify PASS", v.returncode == 0 and "VERIFY PASS" in v.stdout, v.stdout[-300:])
rep = out / "research-report.md"
rep.write_text(rep.read_text().replace("28.4", "99.9"), encoding="utf-8")
v2 = subprocess.run([sys.executable, str(SCRIPT), "verify", "--case",
                     str(ROOT / "sample" / "case.json"), "--out-dir", str(out)],
                    capture_output=True, text=True)
check("T9 tampered report FAIL", v2.returncode == 1, v2.stdout[-300:])

bad_ledger = tmp / "bad.json"
bad_ledger.write_text("{not json", encoding="utf-8")
out2 = tmp / "out2"
r2 = subprocess.run([sys.executable, str(SCRIPT), "build", "--case",
                     str(ROOT / "sample" / "case.json"), "--ledger", str(bad_ledger),
                     "--tool-log", str(tmp / "missing.jsonl"),
                     "--out-dir", str(out2)], capture_output=True, text=True)
check("T9 malformed ledger still delivers",
      r2.returncode == 0 and (out2 / "result.json").exists()
      and json.loads((out2 / "result.json").read_text())["status"] == "partial",
      r2.stdout + r2.stderr)

# T10 init writes provisional set before any research; platform layout sim
skill_dir = tmp / "skills" / "weekly-skill"
skill_dir.mkdir(parents=True)
for name in ("SKILL.md", "research_ledger.py"):
    shutil.copy(ROOT / name, skill_dir / name)
shutil.copytree(ROOT / "templates", skill_dir / "templates")
work = tmp / "app" / "work"; out3 = tmp / "app" / "output"
case_dir = tmp / "input"; case_dir.mkdir()
shutil.copy(ROOT / "sample" / "case.json", case_dir / "case.json")
r3 = subprocess.run([sys.executable, str(skill_dir / "research_ledger.py"), "init",
                     "--case", str(case_dir / "case.json"), "--work-dir", str(work),
                     "--out-dir", str(out3)], capture_output=True, text=True,
                    cwd=str(tmp))
check("T10 init provisional set",
      r3.returncode == 0 and (out3 / "result.json").exists()
      and json.loads((out3 / "result.json").read_text())["status"] == "partial",
      r3.stdout + r3.stderr)
shutil.copy(ROOT / "sample" / "ledger.json", work / "ledger.json")
shutil.copy(ROOT / "sample" / "tool-log.jsonl", work / "tool-log.jsonl")
r4 = subprocess.run([sys.executable, str(skill_dir / "research_ledger.py"), "build",
                     "--case", str(case_dir / "case.json"), "--ledger",
                     str(work / "ledger.json"), "--tool-log",
                     str(work / "tool-log.jsonl"), "--out-dir", str(out3)],
                    capture_output=True, text=True, cwd=str(tmp))
r5 = subprocess.run([sys.executable, str(skill_dir / "research_ledger.py"), "verify",
                     "--case", str(case_dir / "case.json"), "--out-dir", str(out3)],
                    capture_output=True, text=True, cwd=str(tmp))
check("T10 platform-layout build+verify",
      r4.returncode == 0 and r5.returncode == 0, r4.stdout + r5.stdout)

# T11 determinism
out4 = tmp / "out4"; out5 = tmp / "out5"
for target in (out4, out5):
    subprocess.run([sys.executable, str(SCRIPT), "build", "--case",
                    str(ROOT / "sample" / "case.json"), "--ledger",
                    str(ROOT / "sample" / "ledger.json"), "--tool-log",
                    str(ROOT / "sample" / "tool-log.jsonl"), "--out-dir", str(target)],
                   capture_output=True, text=True)
same = all((out4 / n).read_bytes() == (out5 / n).read_bytes()
           for n in ("coverage.json", "research-report.md", "result.json",
                     "evidence-matrix.csv"))
check("T11 deterministic rebuild", same)

print(f"\n{passed}/{passed + failed} passed")
sys.exit(1 if failed else 0)
