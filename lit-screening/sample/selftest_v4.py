#!/usr/bin/env python3
"""v4 truth-set self-test for the literature screening skill.

Planted cases (acupuncture for chronic low back pain, PICO facets):
  V01 direct RCT -> confirmed include, direct, top-ranked
  V02 title trap (mouse study, stuffed title) -> rule_conflict provisional
      exclude; criterion matrix shows population missed, E2 met
  V03 abstract-only relevant, type missing -> include, type inferred rct,
      surfaced by screening vs title baseline
  V04 2012 landmark -> metadata soft exclusion + recall_risk + recall audit
  V05/V06 CJK preprint/published pair, identical CJK titles -> dedup merge
  V07 type missing, "randomized trial" in abstract -> type inferred rct
  V08 missing abstract -> insufficient_info provisional include
  V09 neck-pain RCT (wrong population) -> facet_gap provisional exclude
  V10 astronomy -> no_include_rule exclude, grade none
  V11 dry-needling wording (include rule misses synonym) -> include_rule_gap
      provisional include (recall protected)
  V12 DOI duplicate of V01 -> deduped; baseline double-count evidence
  V13 same-study follow-up report -> flagged possible_same_study, not merged
  V14 editorial -> hard exclusion
  V15 weak-evidence narrative review -> relevance_margin provisional with flip
Plus: primary-reason accounting, criterion matrix completeness, baseline
comparison, threshold sweep flip, sensitivity perturbations, lazy init/build
path with Chinese contract fields and task-stated standards transcription,
adjudication audit trail, determinism, verify gate + tamper detection,
platform-layout simulation, empty input.
"""
import json, os, shutil, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL = os.path.join(HERE, "..", "screen_rank.py")
fails = []

def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + ("" if cond else f" — {detail}"))
    if not cond:
        fails.append(name)

def run(cmd, cwd=None):
    return subprocess.run(cmd, capture_output=True, text=True, cwd=cwd)

tmp = tempfile.mkdtemp(prefix="ls-v4-test-")

CRITERIA = {
    "question": "针灸治疗慢性腰痛患者的疗效如何？",
    "top_k": 8,
    "relevance_threshold": 0.30,
    "borderline_margin": 0.08,
    "include_threshold": 0.35,
    "recency": {"matters": False, "reference_year": 2026},
    "weights": {"relevance": 0.4, "evidence_type": 0.3, "method_quality": 0.2, "recency": 0.1},
    "evidence_type_scores": {"meta_analysis": 1.0, "systematic_review": 0.95, "rct": 0.9,
                             "review": 0.8, "cohort": 0.7, "case_control": 0.6,
                             "guideline": 0.6, "cross_sectional": 0.5, "methods": 0.45,
                             "preprint": 0.35, "case_report": 0.25, "other": 0.2,
                             "conference_abstract": 0.2, "editorial": 0.05},
    "method_signals": [
        {"signal": "randomized", "aliases": ["随机"], "points": 0.3},
        {"signal": "preregistered", "aliases": ["预注册"], "points": 0.2},
        {"signal": "blinded", "aliases": ["盲法"], "points": 0.2},
        {"signal": "confidence interval", "aliases": ["置信区间"], "points": 0.15},
        {"signal": "sample size", "aliases": ["样本量"], "points": 0.15},
    ],
    "facets": [
        {"name": "population", "dimension": "population", "core": True, "weight": 1.0,
         "keywords": ["chronic low back pain", "low back pain", "back pain", "慢性腰痛", "腰痛"]},
        {"name": "intervention", "dimension": "intervention", "core": True, "weight": 1.0,
         "keywords": ["acupuncture", "electroacupuncture", "针灸", "电针"],
         "synonyms": ["dry needling"]},
        {"name": "outcome", "dimension": "outcome", "core": True, "weight": 1.0,
         "keywords": ["pain relief", "pain intensity", "disability", "疼痛缓解", "疼痛", "功能障碍"]},
        {"name": "design", "dimension": "design", "core": True, "weight": 1.0,
         "keywords": ["randomized", "randomised", "randomly assigned", "随机对照", "随机"]},
    ],
    "include_rules": [
        {"id": "I1", "description": "Studies acupuncture (incl. electroacupuncture)",
         "conditions": {"keywords_any": ["acupuncture", "electroacupuncture", "针灸", "电针"]}},
    ],
    "exclude_rules": [
        {"id": "E1", "description": "Editorials report no primary evidence", "hard": True,
         "conditions": {"types_in": ["editorial"]}},
        {"id": "E2", "description": "Animal studies",
         "conditions": {"keywords_any": ["mouse", "mice", "rat model", "小鼠", "大鼠", "animal model"]}},
        {"id": "E3", "description": "Published before 2015",
         "conditions": {"year_max": 2014}},
    ],
}

RECORDS = [
    {"id": "V01", "title": "Acupuncture for chronic low back pain: a randomized controlled trial",
     "authors": ["Chen L"], "year": 2024, "type": "rct", "doi": "10.1000/v01",
     "abstract": "We randomized 240 patients with chronic low back pain to acupuncture or sham. Pain intensity fell by 2.1 points (95% confidence interval 1.4 to 2.8); pain relief was sustained at 6 months. Disability scores improved."},
    {"id": "V02", "title": "Acupuncture analgesia: mechanisms of pain relief",
     "authors": ["Rossi M"], "year": 2025, "type": "methods",
     "abstract": "In a mouse model of neuropathic pain, electroacupuncture activated descending inhibitory pathways. We mapped spinal mechanisms of pain relief in mice."},
    {"id": "V03", "title": "A randomized trial of a non-pharmacological therapy for musculoskeletal pain",
     "authors": ["Ng T"], "year": 2023,
     "abstract": "Patients with chronic low back pain were randomly assigned to acupuncture or usual care. Pain intensity and disability improved significantly with acupuncture; pain relief at 8 weeks favored the intervention."},
    {"id": "V04", "title": "Acupuncture for chronic low back pain: a randomized trial",
     "authors": ["Oldman R"], "year": 2012, "type": "rct",
     "abstract": "Randomized trial of acupuncture for chronic low back pain: pain intensity and disability improved versus sham; pain relief sustained."},
    {"id": "V05", "title": "针灸治疗慢性腰痛的随机对照试验",
     "authors": ["张伟"], "year": 2023, "type": "preprint", "source": "medRxiv",
     "abstract": "本研究将慢性腰痛患者随机分配至针灸组或假针灸组，针灸组疼痛缓解更明显，功能障碍改善。"},
    {"id": "V06", "title": "针灸治疗慢性腰痛的随机对照试验",
     "authors": ["张伟"], "year": 2024, "type": "rct", "doi": "10.1000/v06",
     "abstract": "随机对照试验：240例慢性腰痛患者随机分配至针灸组或假针灸组。针灸组疼痛缓解率更高，疼痛强度下降更明显，功能障碍评分改善。"},
    {"id": "V07", "title": "Electroacupuncture versus sham for chronic low back pain",
     "authors": ["Kim S"], "year": 2024,
     "abstract": "In this randomized trial, 180 patients with chronic low back pain were randomly assigned to electroacupuncture or sham needling. Pain intensity decreased more with electroacupuncture; pain relief responder rate was higher."},
    {"id": "V08", "title": "Acupuncture for chronic low back pain: pain relief outcomes",
     "authors": ["Adeyemi K"], "year": 2025, "type": "cohort", "abstract": ""},
    {"id": "V09", "title": "Acupuncture for neck pain: a randomized trial",
     "authors": ["Lee J"], "year": 2024, "type": "rct",
     "abstract": "Patients with chronic neck pain received acupuncture or sham. Pain intensity improved significantly; pain relief was greater with acupuncture. Disability scores also improved."},
    {"id": "V10", "title": "Stellar spectra classification with convolutional networks",
     "authors": ["Star G"], "year": 2024, "type": "methods",
     "abstract": "We classify stellar spectra from telescope surveys using convolutional networks; accuracy improves over template matching."},
    {"id": "V11", "title": "Dry needling for chronic low back pain",
     "authors": ["Park S"], "year": 2024, "type": "rct",
     "abstract": "Dry needling reduced pain intensity in patients with chronic low back pain compared with sham; pain relief was maintained at 3 months. Disability improved."},
    {"id": "V12", "title": "Acupuncture for chronic low back pain: a randomized controlled trial",
     "authors": ["Chen L"], "year": 2024, "type": "rct", "doi": "https://doi.org/10.1000/v01",
     "abstract": "Duplicate export row."},
    {"id": "V13", "title": "Acupuncture for chronic low back pain: 12-month follow-up of a randomized trial",
     "authors": ["Chen L"], "year": 2025, "type": "rct",
     "abstract": "Twelve-month follow-up of 240 patients from our randomized trial of acupuncture for chronic low back pain. Pain relief persisted; disability remained lower than sham."},
    {"id": "V14", "title": "Why acupuncture deserves a place in pain care",
     "authors": ["Ed E"], "year": 2025, "type": "editorial",
     "abstract": "Editorial: acupuncture for chronic low back pain shows promise and clinics should offer it."},
    {"id": "V15", "title": "Acupuncture: a narrative review",
     "authors": ["Doe J"], "year": 2024, "type": "review",
     "abstract": "This narrative review summarizes the use of this therapy in back pain care and discusses implementation barriers in clinics. Evidence quality varies across studies."},
]

rec_p = os.path.join(tmp, "records.json"); crit_p = os.path.join(tmp, "criteria.json")
json.dump(RECORDS, open(rec_p, "w"), ensure_ascii=False)
json.dump(CRITERIA, open(crit_p, "w"), ensure_ascii=False)
out_p = os.path.join(tmp, "out.json")
r = run([sys.executable, SKILL, rec_p, crit_p, "--out", out_p, "--md", os.path.join(tmp, "ledger.md")])
check("legacy run exit 0", r.returncode == 0, r.stderr[-400:])
res = json.load(open(out_p))
dec = {d["id"]: d for d in res["decisions"]}
fc = res["flow_counts"]

check("self_check passed", res["self_check"]["passed"], str(res["self_check"]))
check("conservation all true", all(fc["conservation"].values()), str(fc["conservation"]))
check("primary reasons sum to excluded",
      sum(fc["exclusion_primary_reasons"].values()) == fc["excluded"],
      str(fc["exclusion_primary_reasons"]))

# dedup
check("V12 DOI duplicate removed", "V12" not in dec)
check("V05 CJK preprint merged into V06", "V05" not in dec and "V06" in dec
      and "V05" in dec["V06"].get("versions_merged", []),
      str(dec.get("V06", {}).get("versions_merged")))

# per-record judgments
check("V01 confirmed direct include", dec["V01"]["decision"] == "include"
      and not dec["V01"]["provisional"] and dec["V01"]["relevance_grade"] == "direct",
      str(dec["V01"]))
rank_of = {x["id"]: x["rank"] for x in res["ranking"]}
check("V01 top-3", rank_of.get("V01", 99) <= 3, str(rank_of.get("V01")))
check("V02 rule_conflict provisional exclude", dec["V02"]["decision"] == "exclude"
      and dec["V02"]["provisional"] and dec["V02"]["reason_code"] == "rule_conflict",
      str(dec["V02"]["reason_code"]))
m02 = dec["V02"]["criterion_matrix"]
check("V02 matrix: E2 met", any(x["rule_id"] == "E2" and x["verdict"] == "met" for x in m02["rules"]))
check("V02 matrix: population missed",
      any(x["facet"] == "population" and x["verdict"] == "missed" for x in m02["facets"]))
check("V03 include + type inferred rct", dec["V03"]["decision"] == "include"
      and dec["V03"]["type_used"] == "rct" and dec["V03"]["type_source"] == "inferred",
      f"{dec['V03']['type_used']}/{dec['V03']['type_source']}")
check("V04 soft exclusion + recall risk", dec["V04"]["decision"] == "exclude"
      and dec["V04"]["reason_code"] == "soft_exclusion" and dec["V04"]["recall_risk"],
      str(dec["V04"]["reason_code"]))
check("V04 primary reason E3", dec["V04"]["primary_exclusion_reason"] == "soft_exclusion:E3")
ra = {x["id"]: x for x in res["recall_audit"]}
check("V04 in recall audit with change condition", "V04" in ra
      and ra["V04"]["excluded_by"] == "soft_exclusion:E3" and ra["V04"]["what_would_change_it"])
check("V07 type inferred rct, evidence 0.9", dec["V07"]["type_used"] == "rct"
      and dec["V07"]["score_breakdown"]["evidence_type"] == 0.9,
      str(dec["V07"]["score_breakdown"]))
check("V08 insufficient_info provisional include", dec["V08"]["decision"] == "include"
      and dec["V08"]["provisional"] and dec["V08"]["reason_code"] == "insufficient_info")
check("V09 facet_gap provisional exclude", dec["V09"]["decision"] == "exclude"
      and dec["V09"]["provisional"] and dec["V09"]["reason_code"] == "facet_gap",
      str(dec["V09"]["reason_code"]))
check("V10 no_include_rule, grade none", dec["V10"]["decision"] == "exclude"
      and dec["V10"]["reason_code"] == "no_include_rule" and dec["V10"]["relevance_grade"] == "none")
check("V11 include_rule_gap provisional include", dec["V11"]["decision"] == "include"
      and dec["V11"]["provisional"] and dec["V11"]["reason_code"] == "include_rule_gap",
      str(dec["V11"]["reason_code"]))
check("V13 not merged, same-study flagged", "V13" in dec and any(
      set(p["pair"]) == {"V01", "V13"}
      for p in res["dedup_report"]["possible_same_study"]),
      str(res["dedup_report"]["possible_same_study"]))
check("V14 hard exclusion", dec["V14"]["reason_code"] == "hard_exclusion"
      and dec["V14"]["primary_exclusion_reason"] == "hard_exclusion:E1")
check("V15 relevance_margin provisional + flip", dec["V15"]["provisional"]
      and dec["V15"]["reason_code"] == "relevance_margin"
      and (dec["V15"].get("flip_analysis") or {}).get("cheapest_keyword_flip"),
      str(dec["V15"]["reason_code"]))

# recall of planted relevant set
planted = {"V01", "V03", "V06", "V07", "V11", "V13"}
included = {d["id"] for d in res["decisions"] if d["decision"] == "include"}
check("recall: planted relevant all included", planted <= included, str(planted - included))

# provisional two-sided evidence + review priority
prov = [d for d in res["decisions"] if d["provisional"]]
check("every provisional has two-sided evidence", prov and all(
      d["evidence_for_include"] and d["evidence_for_exclude"] for d in prov),
      str([d["id"] for d in prov]))
check("every provisional has review priority + confirming evidence", all(
      d["review_priority"] in ("high", "medium", "low") and d["confirming_evidence_needed"] for d in prov))
check("V11 review priority high (provisional include in top-k zone)",
      dec["V11"]["review_priority"] == "high", dec["V11"]["review_priority"])

# criterion matrix completeness
check("criterion matrix on every decision", all(
      d["criterion_matrix"]["rules"] and d["criterion_matrix"]["facets"] for d in res["decisions"]))
m01 = dec["V01"]["criterion_matrix"]
check("V01 matrix: I1 met with quote", any(
      x["rule_id"] == "I1" and x["verdict"] == "met" and x["evidence"] for x in m01["rules"]))
check("V01 matrix: all facets hit", all(x["verdict"] == "hit" for x in m01["facets"]))

# ranking breakdown
check("ranking entries carry 4-factor breakdown", res["ranking"] and all(
      set(x["score_breakdown"]) >= {"relevance", "evidence_type", "method_quality", "recency"}
      for x in res["ranking"]))

# baseline comparison
bc = res["baseline_comparison"]
rej = {x["id"] for x in bc["baseline_topk_rejected_by_evidence"]}
sur = {x["id"] for x in bc["surfaced_by_screening"]}
check("baseline rejected contains duplicates + year-excluded",
      {"V12", "V05", "V04"} <= rej, str(rej))
check("baseline surfaced contains abstract-only V03", "V03" in sur, str(sur))
check("baseline double-count evidence present",
      any((x["id"] if isinstance(x, dict) else x) in ("V12", "V05")
          for x in bc["duplicates_baseline_would_double_count"]),
      str(bc["duplicates_baseline_would_double_count"]))

# threshold sweep + sensitivity
sweep = {s["offset"]: s for s in res["threshold_sweep"]["offsets"]}
check("sweep has 4 offsets", set(sweep) == {-0.1, -0.05, 0.05, 0.1}, str(set(sweep)))
check("sweep +0.10 flips V15",
      "V15" in {f["id"] for f in sweep[0.1]["flipped"]}, str(sweep[0.1]))
sens = res["sensitivity"]
check("sensitivity has 8 perturbations", len(sens["perturbations"]) == 8,
      str(len(sens["perturbations"])))
check("sensitivity reports top-k stability", all(
      "top_k_stable" in p for p in sens["perturbations"]))

# --- lazy path: Chinese contract fields + task-stated standards ---
inp = os.path.join(tmp, "input"); work = os.path.join(tmp, "work"); outd = os.path.join(tmp, "output")
os.makedirs(inp)
case = {"case_id": "case-v4-test", "question": "针灸治疗慢性腰痛患者的疗效如何？",
        "output_contract": {"排序结果": [], "排除理由": [], "流程计数": {},
                            "基线对照": {}, "神秘字段xyz": None}}
json.dump(case, open(os.path.join(inp, "case.json"), "w"), ensure_ascii=False)
open(os.path.join(inp, "task.md"), "w", encoding="utf-8").write(
    "# 文献筛选任务\n请筛选候选文献，给出前3名排序。纳入2015年以来发表的临床研究，排除动物研究和体外实验。\n")
json.dump([RECORDS[0], RECORDS[1], RECORDS[9]], open(os.path.join(inp, "candidates.json"), "w"),
          ensure_ascii=False)

r = run([sys.executable, SKILL, "init", "--input-dir", inp, "--work-dir", work, "--out-dir", outd])
check("init exit 0", r.returncode == 0, r.stderr[-400:])
check("init prints MISSING", "MISSING:" in r.stdout)
final = json.load(open(os.path.join(outd, "result.json")))
check("Chinese contract fields filled", all(
      k in final for k in ("排序结果", "排除理由", "流程计数", "基线对照"))
      and len(final["排序结果"]) >= 1, str(final.get("unfilled_contract_fields")))
check("mystery field honestly unfilled", final["unfilled_contract_fields"] == ["神秘字段xyz"]
      and final["status"] == "partial", str(final.get("unfilled_contract_fields")))
check("top_k=3 parsed from task", final["top_k"]["k"] == 3)
crit = json.load(open(os.path.join(work, "criteria.json")))
dims = {f.get("dimension") for f in crit["facets"]}
check("drafted facets cover population/intervention/outcome",
      {"population", "intervention", "outcome"} <= dims, str(dims))
check("task-stated animal exclusion transcribed", any(
      "动物" in rr.get("description", "") or "animal" in rr.get("description", "").lower()
      or "mouse" in json.dumps(rr.get("conditions", {}))
      for rr in crit["exclude_rules"]), json.dumps(crit["exclude_rules"], ensure_ascii=False)[:400])
check("task-stated year bound transcribed", any(
      rr.get("conditions", {}).get("year_max") == 2014
      or rr.get("conditions", {}).get("year_min") == 2015 for rr in crit["exclude_rules"]))
check("draft notes record transcription", any(
      "transcribed" in n for n in crit.get("draft_notes", [])), str(crit.get("draft_notes"))[:300])

r = run([sys.executable, SKILL, "build", "--work-dir", work, "--out-dir", outd,
         "--case", os.path.join(inp, "case.json")])
check("lazy build exit 0", r.returncode == 0, r.stderr[-400:])
final2 = json.load(open(os.path.join(outd, "result.json")))
check("lazy build: every record judged",
      all(d["decision"] in ("include", "exclude") for d in final2["decisions"]))

# adjudication with audit trail
target = next((d for d in final2["decisions"] if d["provisional"]), None) \
    or next(d for d in final2["decisions"] if d["id"] == "V02")
flip_to = "exclude" if target["decision"] == "include" else "include"
json.dump({target["id"]: {"decision": flip_to, "reason": "v4 selftest overturn"}},
          open(os.path.join(work, "adjudications.json"), "w"))
r = run([sys.executable, SKILL, "build", "--work-dir", work, "--out-dir", outd,
         "--case", os.path.join(inp, "case.json")])
final3 = json.load(open(os.path.join(outd, "result.json")))
d3 = {d["id"]: d for d in final3["decisions"]}[target["id"]]
check("adjudication applied with audit trail",
      d3["decision"] == flip_to and not d3["provisional"]
      and d3.get("adjudication", {}).get("reason") == "v4 selftest overturn"
      and any(a.get("applied") for a in final3["adjudications_applied"]))

# determinism
b1 = open(os.path.join(outd, "result.json"), "rb").read()
run([sys.executable, SKILL, "build", "--work-dir", work, "--out-dir", outd,
     "--case", os.path.join(inp, "case.json")])
b2 = open(os.path.join(outd, "result.json"), "rb").read()
check("rebuild byte-identical", b1 == b2)

# verify gate + tamper detection (primary-reason accounting)
r = run([sys.executable, SKILL, "verify", os.path.join(outd, "result.json")])
check("verify PASS", r.returncode == 0 and "VERIFY: PASS" in r.stdout)
tampered = json.load(open(os.path.join(outd, "result.json")))
pr = tampered["flow_counts"]["exclusion_primary_reasons"]
if pr:
    k0 = next(iter(pr)); pr[k0] += 1
else:
    pr["hard_exclusion:E1"] = 1
tp = os.path.join(tmp, "tampered.json")
json.dump(tampered, open(tp, "w"))
r = run([sys.executable, SKILL, "verify", tp])
check("verify catches tampered primary-reason sum", r.returncode == 1 and "FAIL" in r.stdout)

# platform-layout simulation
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
r = run([sys.executable, SKILL, empty, crit_p, "--out", os.path.join(tmp, "empty_out.json")])
check("empty input exit 0", r.returncode == 0, r.stderr[-300:])

print(f"\n{len(fails)} failures: {fails}" if fails else "\nALL PASS")
sys.exit(1 if fails else 0)
