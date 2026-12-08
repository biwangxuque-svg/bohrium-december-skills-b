#!/usr/bin/env python3
"""v3 truth-set self-test for screen_rank.py.

Planted cases (question: does RAG improve factual accuracy of LLM answers
to biomedical questions? criteria = sample/criteria.json):
  T01 direct RCT            -> confirmed include, top rank
  T02 meta-analysis         -> confirmed include
  T03 preprint of T01       -> deduped into T01 (never ranked)
  T04 cooking RAG trap      -> provisional exclude (rule_conflict, negated domain)
  T05 editorial             -> hard exclude
  T06 weak-signal relevant  -> provisional decision with confirming evidence
  T07 missing abstract      -> provisional include (insufficient_info), in ranking
  T08 astronomy (irrelevant)-> exclude, no_include_rule
  T09 DOI duplicate of T02  -> deduped
  T10 pre-2020 strong paper -> soft exclude + recall_risk flag
  T11 missing title         -> unprocessable, counted
  T12 cohort 2024           -> confirmed include

Also: lazy-agent path (init -> build with no adjudications) must still
deliver a complete judgment for every record; adjudication flips a
provisional with audit trail; CSV with Chinese headers converts; contract
fields with non-obvious names fill; platform-layout simulation passes;
rerun is byte-identical.
"""
import json, os, shutil, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL = os.path.join(HERE, "..", "screen_rank.py")
CRITERIA = os.path.join(HERE, "criteria.json")

RECORDS = [
    {"id": "T01", "title": "Retrieval-augmented generation improves factual accuracy in biomedical question answering: a randomized trial",
     "authors": ["Chen L"], "year": 2025, "type": "rct", "doi": "10.1000/t01",
     "abstract": "We randomized 400 biomedical questions to a retrieval-augmented system or a parametric baseline. Factual accuracy rose from 52% to 71% (confidence interval reported). Clinical question answering improved across medical specialties.",
     "source": "J Med AI"},
    {"id": "T02", "title": "Retrieval augmentation for medical question answering: a meta-analysis",
     "authors": ["Park S"], "year": 2024, "type": "meta_analysis", "doi": "10.1000/t02",
     "abstract": "Meta-analysis of 18 studies of retrieval-augmented generation for biomedical and clinical question answering. Pooled factual accuracy gain 14 points with confidence interval.",
     "source": "Lancet Digit Health"},
    {"id": "T03", "title": "Retrieval-augmented generation improves factual accuracy in biomedical question answering: a randomized trial",
     "authors": ["Chen L"], "year": 2024, "type": "preprint", "doi": "10.1101/t03",
     "abstract": "Preprint version. Retrieval-augmented generation for biomedical question answering; factual accuracy improved.",
     "source": "medRxiv"},
    {"id": "T04", "title": "Retrieval-augmented generation: a recipe for better cooking answers",
     "authors": ["Rossi M"], "year": 2025, "type": "methods", "doi": "10.1000/t04",
     "abstract": "We apply retrieval-augmented generation to recipe recommendation, grounding cooking answers in a recipe corpus. The domain is culinary, not biomedical.",
     "source": "Food Tech"},
    {"id": "T05", "title": "Why retrieval-augmented generation will transform medicine",
     "authors": ["Editorial Board"], "year": 2025, "type": "editorial", "doi": "10.1000/t05",
     "abstract": "Editorial: retrieval-augmented generation promises better biomedical answers. No primary data.",
     "source": "Med Opinions"},
    {"id": "T06", "title": "Retrieval-augmented answering for clinical questions: a pilot",
     "authors": ["Ng T"], "year": 2023, "type": "methods", "doi": "10.1000/t06",
     "abstract": "Small pilot of retrieval-augmented generation on clinical questions. Accuracy not formally evaluated.",
     "source": "Pilot J"},
    {"id": "T07", "title": "Retrieval-augmented generation for biomedical question answering accuracy",
     "authors": ["Adeyemi K"], "year": 2025, "type": "cohort", "doi": "10.1000/t07",
     "abstract": "", "source": "Biomed QA"},
    {"id": "T08", "title": "Stellar spectra classification with convolutional networks",
     "authors": ["Ivanov P"], "year": 2024, "type": "methods", "doi": "10.1000/t08",
     "abstract": "We classify stellar spectra from telescope surveys. No language model component.",
     "source": "Astro J"},
    {"id": "T09", "title": "Retrieval augmentation for medical question answering: a meta-analysis",
     "authors": ["Park S"], "year": 2024, "type": "meta_analysis", "doi": "https://doi.org/10.1000/t02",
     "abstract": "Duplicate export row of the same meta-analysis.",
     "source": "Lancet Digit Health"},
    {"id": "T10", "title": "Retrieval-augmented generation for biomedical question answering: factual accuracy benchmark",
     "authors": ["Oldman R"], "year": 2019, "type": "cohort", "doi": "10.1000/t10",
     "abstract": "Early benchmark: retrieval-augmented generation improved factual accuracy on biomedical and clinical question answering by 9 points, with confidence interval and held-out evaluation.",
     "source": "Old Biomed"},
    {"id": "T11", "title": "", "authors": ["Nobody"], "year": 2024, "type": "methods",
     "abstract": "Row with an empty title.", "source": "Nowhere"},
    {"id": "T12", "title": "Clinical deployment of retrieval-augmented generation for medical question answering",
     "authors": ["Garcia M"], "year": 2024, "type": "cohort", "doi": "10.1000/t12",
     "abstract": "Cohort deployment study: retrieval-augmented generation in a clinical question answering service; factual accuracy audited monthly against medical records.",
     "source": "Clin AI"},
]

fails = []
def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f" — {detail}" if detail and not cond else ""))
    if not cond:
        fails.append(name)

def run(cmd, cwd=None):
    return subprocess.run(cmd, capture_output=True, text=True, cwd=cwd)

tmp = tempfile.mkdtemp(prefix="ls_v3_")
rec_path = os.path.join(tmp, "records.json")
json.dump(RECORDS, open(rec_path, "w"))
out_path = os.path.join(tmp, "result.json")
r = run([sys.executable, SKILL, rec_path, CRITERIA, "--out", out_path])
check("legacy run exit 0", r.returncode == 0, r.stderr[-400:])
res = json.load(open(out_path))
dec = {d["id"]: d for d in res["decisions"]}
flow = res["flow_counts"]

check("conservation holds", all(flow["conservation"].values()), str(flow["conservation"]))
check("identified=12", flow["identified"] == 12)
check("unprocessable T11 counted", flow["unprocessable"] == 1 and
      any(u.get("id") == "T11" for u in res["unprocessable_records"]))
check("dedup removed T03+T09", flow["duplicates_removed"] == 2 and
      "T03" not in dec and "T09" not in dec)
check("T01 confirmed include", dec["T01"]["decision"] == "include" and not dec["T01"]["provisional"])
check("T02 confirmed include", dec["T02"]["decision"] == "include" and not dec["T02"]["provisional"])
check("T12 confirmed include", dec["T12"]["decision"] == "include" and not dec["T12"]["provisional"])
check("T05 hard exclude", dec["T05"]["decision"] == "exclude" and dec["T05"]["reason_code"] == "hard_exclusion")
check("T08 excluded no_include_rule", dec["T08"]["decision"] == "exclude" and dec["T08"]["reason_code"] == "no_include_rule")
check("T04 provisional exclude (negated domain)", dec["T04"]["decision"] == "exclude"
      and dec["T04"]["provisional"] and bool(dec["T04"]["confirming_evidence_needed"]),
      str(dec["T04"]))
check("T07 provisional include, in ranking flagged",
      dec["T07"]["decision"] == "include" and dec["T07"]["provisional"]
      and any(x["id"] == "T07" and x["provisional"] for x in res["ranking"]))
check("T06 has completed judgment", dec["T06"]["decision"] in ("include", "exclude"))
check("T10 soft exclude + recall_risk", dec["T10"]["decision"] == "exclude"
      and dec["T10"]["recall_risk"] and "T10" in flow["recall_risk_ids"], str(dec["T10"]))
check("every record judged", all(d["decision"] in ("include", "exclude") for d in res["decisions"]))
check("every provisional names confirming evidence",
      all(d["confirming_evidence_needed"] for d in res["decisions"] if d["provisional"]))
planted_relevant = {"T01", "T02", "T07", "T12"}
included_ids = {d["id"] for d in res["decisions"] if d["decision"] == "include"}
check("recall: all planted-relevant included", planted_relevant <= included_ids,
      f"missing {planted_relevant - included_ids}")
top2 = [x["id"] for x in res["ranking"][:2]]
check("top2 are T01/T02", set(top2) == {"T01", "T02"}, str(top2))
check("evidence quotes present", any(fh.get("evidence_quote")
      for fh in dec["T01"]["facet_hits"]))
check("self_check passed", res["self_check"]["passed"])

# --- init/build lazy path with CSV (Chinese headers) + odd contract names ---
inp = os.path.join(tmp, "input"); work = os.path.join(tmp, "work"); outd = os.path.join(tmp, "output")
os.makedirs(inp)
case = {"case_id": "case-v3-test", "question": "Does retrieval-augmented generation improve factual accuracy of biomedical question answering?",
        "output_contract": {"final_ranked_papers": [], "k_value": None,
                            "per_record_reasons": [], "uncertainty_statement": "",
                            "mystery_field_xyz": None}}
json.dump(case, open(os.path.join(inp, "case.json"), "w"))
open(os.path.join(inp, "task.md"), "w").write("# 文献筛选任务\n请筛选候选文献，给出前5名排序。只考虑2020年以来的文献。\n")
csv_text = ("编号,标题,作者,年份,摘要,来源,DOI,类型\n"
            "C01,Retrieval-augmented generation for biomedical question answering,Chen L,2025,"
            "\"Randomized evaluation: retrieval-augmented generation improved factual accuracy on clinical questions.\",J Med,10.1000/c01,rct\n"
            "C02,Retrieval-augmented generation for cooking, Rossi M,2025,"
            "\"Cooking answers with retrieval; culinary domain, not biomedical.\",Food,10.1000/c02,methods\n"
            "C03,Old retrieval study for medical questions,Oldman R,2018,"
            "\"Retrieval-augmented generation factual accuracy biomedical question answering benchmark.\",Old,10.1000/c03,cohort\n"
            "C04,Retrieval-augmented generation improves accuracy for medical question answering,Doe J,2024,,J Med,10.1000/c04,cohort\n")
open(os.path.join(inp, "candidates.csv"), "w", encoding="utf-8").write(csv_text)

r = run([sys.executable, SKILL, "init", "--input-dir", inp, "--work-dir", work, "--out-dir", outd])
check("init exit 0", r.returncode == 0, r.stderr[-400:])
check("init prints MISSING", "MISSING:" in r.stdout)
final = json.load(open(os.path.join(outd, "result.json")))
check("case_id carried", final["case_id"] == "case-v3-test")
check("odd contract names filled", all(k in final for k in
      ("final_ranked_papers", "k_value", "per_record_reasons", "uncertainty_statement")))
check("mystery field honestly unfilled", final["unfilled_contract_fields"] == ["mystery_field_xyz"]
      and final["status"] == "partial")
check("top_k=5 parsed from task", final["top_k"]["k"] == 5)
check("csv records converted", final["flow_counts"]["identified"] == 4)
check("review.md written", os.path.exists(os.path.join(work, "review.md")))
crit = json.load(open(os.path.join(work, "criteria.json")))
check("criteria auto-drafted with notes", crit.get("_auto_drafted") and crit.get("draft_notes"))
check("year bound rule drafted", any(rr["id"] == "E2" for rr in crit["exclude_rules"]))

# lazy build: no adjudications file -> complete judgments still delivered
r = run([sys.executable, SKILL, "build", "--work-dir", work, "--out-dir", outd, "--case", os.path.join(inp, "case.json")])
check("lazy build exit 0", r.returncode == 0, r.stderr[-400:])
final2 = json.load(open(os.path.join(outd, "result.json")))
check("lazy build: every record judged",
      all(d["decision"] in ("include", "exclude") for d in final2["decisions"]))
check("lazy build: ranking non-empty", len(final2["ranking"]) >= 1)

# adjudication flips a provisional with audit trail
prov = [d for d in final2["decisions"] if d["provisional"]]
if prov:
    pid = prov[0]["id"]
    flip_to = "exclude" if prov[0]["decision"] == "include" else "include"
    json.dump({pid: {"decision": flip_to, "reason": "selftest overturn"}},
              open(os.path.join(work, "adjudications.json"), "w"))
    r = run([sys.executable, SKILL, "build", "--work-dir", work, "--out-dir", outd,
             "--case", os.path.join(inp, "case.json")])
    final3 = json.load(open(os.path.join(outd, "result.json")))
    d3 = {d["id"]: d for d in final3["decisions"]}[pid]
    check("adjudication applied with audit trail",
          d3["decision"] == flip_to and not d3["provisional"]
          and d3.get("adjudication", {}).get("reason") == "selftest overturn"
          and any(a.get("applied") for a in final3["adjudications_applied"]))
else:
    check("adjudication applied with audit trail", False, "no provisional record to flip")

# determinism: rebuild byte-identical
b1 = open(os.path.join(outd, "result.json"), "rb").read()
run([sys.executable, SKILL, "build", "--work-dir", work, "--out-dir", outd,
     "--case", os.path.join(inp, "case.json")])
b2 = open(os.path.join(outd, "result.json"), "rb").read()
check("rebuild byte-identical", b1 == b2)

# verify gate + tamper detection
r = run([sys.executable, SKILL, "verify", os.path.join(outd, "result.json")])
check("verify PASS", r.returncode == 0 and "VERIFY: PASS" in r.stdout)
tampered = json.load(open(os.path.join(outd, "result.json")))
tampered["flow_counts"]["included"] += 1
tp = os.path.join(tmp, "tampered.json")
json.dump(tampered, open(tp, "w"))
r = run([sys.executable, SKILL, "verify", tp])
check("verify catches tampered count", r.returncode == 1 and "FAIL" in r.stdout)

# platform-layout simulation: skill under /skills/weekly-skill, foreign cwd
sim = os.path.join(tmp, "skills", "weekly-skill")
os.makedirs(sim)
shutil.copy(SKILL, os.path.join(sim, "screen_rank.py"))
sim_work, sim_out = os.path.join(tmp, "simwork"), os.path.join(tmp, "simout")
r = run([sys.executable, os.path.join(sim, "screen_rank.py"), "init",
         "--input-dir", inp, "--work-dir", sim_work, "--out-dir", sim_out], cwd="/")
check("platform-layout init PASS", r.returncode == 0 and "SELF_CHECK: PASS" in r.stdout,
      r.stdout[-300:] + r.stderr[-300:])
r = run([sys.executable, os.path.join(sim, "screen_rank.py"), "build",
         "--work-dir", sim_work, "--out-dir", sim_out,
         "--case", os.path.join(inp, "case.json")], cwd="/")
check("platform-layout build PASS", r.returncode == 0 and "SELF_CHECK: PASS" in r.stdout,
      r.stdout[-300:] + r.stderr[-300:])

# empty input does not crash
empty = os.path.join(tmp, "empty.json")
json.dump([], open(empty, "w"))
r = run([sys.executable, SKILL, empty, CRITERIA, "--out", os.path.join(tmp, "empty_out.json")])
check("empty input exit 0", r.returncode == 0, r.stderr[-300:])

print(f"\n{len(fails)} failures" if fails else "\nALL PASS")
sys.exit(1 if fails else 0)
