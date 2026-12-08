#!/usr/bin/env python3
"""v5 self-test: naive-baseline decision diff, decision audit table,
ranking robustness — on the v4 truth set plus one new planted record:

  V16 abstract-only relevant RCT whose title carries NO facet keyword
      ("A non-drug approach for musculoskeletal complaints") -> pipeline
      includes on abstract evidence; the title-hit naive baseline misses
      it (baseline_missed_includes 漏纳）.

Checks: baseline false includes （误纳） name the title traps with reasons;
misranked （误排） records sit on opposite sides of the top-k boundary with
both ranks; agreement accounting reconciles; decision audit covers every
identified row exactly once with primary criterion + evidence sentence +
flip condition (duplicates and unprocessable rows included); robustness
rank ranges bracket base ranks, top-k Jaccard/Kendall tau present, top
record stable; Chinese contract fields for the new artifacts fill on the
lazy path; verify catches a tampered audit row; determinism.
"""
import json, os, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL = os.path.join(HERE, "..", "screen_rank.py")
sys.path.insert(0, HERE)
fails = []

def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + ("" if cond else f" — {detail}"))
    if not cond:
        fails.append(name)

def run(cmd, cwd=None):
    return subprocess.run(cmd, capture_output=True, text=True, cwd=cwd)

tmp = tempfile.mkdtemp(prefix="ls-v5-test-")

# Reuse the v4 criteria/records by importing the v4 suite's data literals
# through exec of its definitions only (stop before its test body).
src = open(os.path.join(HERE, "selftest_v4.py"), encoding="utf-8").read()
head = src.split("rec_p = os.path.join")[0]
g = {"__file__": os.path.join(HERE, "selftest_v4.py")}
exec(head, g)
CRITERIA, RECORDS = g["CRITERIA"], list(g["RECORDS"])

RECORDS.append(
    {"id": "V16", "title": "A non-drug approach for musculoskeletal complaints",
     "authors": ["Osei A"], "year": 2024, "type": "rct", "doi": "10.1000/v16",
     "abstract": "We randomized 160 patients with chronic low back pain to acupuncture or sham. "
                 "Pain intensity and disability improved significantly; pain relief responder "
                 "rate favored acupuncture at 8 weeks."})

rec_p = os.path.join(tmp, "records.json"); crit_p = os.path.join(tmp, "criteria.json")
json.dump(RECORDS, open(rec_p, "w"), ensure_ascii=False)
json.dump(CRITERIA, open(crit_p, "w"), ensure_ascii=False)
out_p = os.path.join(tmp, "out.json")
r = run([sys.executable, SKILL, rec_p, crit_p, "--out", out_p,
         "--md", os.path.join(tmp, "ledger.md")])
check("legacy run exit 0", r.returncode == 0, r.stderr[-400:])
res = json.load(open(out_p))
dec = {d["id"]: d for d in res["decisions"]}
fc = res["flow_counts"]
check("self_check passed (incl. v5 gates)", res["self_check"]["passed"],
      str([c for c in res["self_check"]["checks"] if not c["pass"]]))
gate_names = {c["check"] for c in res["self_check"]["checks"]}
check("v5 gates present", {"decision_audit_covers_every_row",
      "baseline_decision_accounting_reconciles",
      "ranking_robustness_consistent"} <= gate_names, str(gate_names))

# --- naive baseline decision diff ---
nb = res["naive_baseline_decisions"]
false_ids = {x["id"] for x in nb["baseline_false_includes"]}
missed_ids = {x["id"] for x in nb["baseline_missed_includes"]}
check("V16 pipeline-included on abstract evidence",
      dec["V16"]["decision"] == "include", str(dec["V16"]["reason_code"]))
check("V16 is a baseline missed include （漏纳）", "V16" in missed_ids, str(missed_ids))
v16m = next(x for x in nb["baseline_missed_includes"] if x["id"] == "V16")
check("V16 missed-include reason cites abstract facet evidence",
      "abstract" in v16m["reason"], v16m["reason"])
check("V02 mouse title trap is a baseline false include （误纳）",
      "V02" in false_ids, str(false_ids))
check("V09 wrong-population RCT is a baseline false include",
      "V09" in false_ids, str(false_ids))
check("V14 editorial is a baseline false include", "V14" in false_ids, str(false_ids))
check("every false include carries a reason + title hits",
      all(x["reason"] and x["baseline_title_hits"] for x in nb["baseline_false_includes"]))
check("baseline accounting reconciles",
      nb["agree_include"] + len(nb["baseline_false_includes"]) == nb["baseline_included_canonical"]
      and nb["agree_include"] + len(nb["baseline_missed_includes"]) == nb["pipeline_included"] == fc["included"],
      str({k: nb[k] for k in ("agree_include", "baseline_included_canonical", "pipeline_included")}))
check("agreement proxies in (0,1]",
      0 < nb["baseline_precision_proxy"] <= 1 and 0 < nb["baseline_recall_proxy"] <= 1,
      str((nb["baseline_precision_proxy"], nb["baseline_recall_proxy"])))
check("baseline duplicates it would also include named",
      {x["id"] for x in nb["duplicates_baseline_would_also_include"]} >= {"V12"},
      str(nb["duplicates_baseline_would_also_include"]))
mis = {x["id"]: x for x in nb["misranked"]}
check("misranked records straddle the top-k boundary with both ranks",
      bool(mis) and all(
          (x["screened_rank"] <= nb["top_k"] < x["baseline_rank"])
          or (x["baseline_rank"] <= nb["top_k"] < x["screened_rank"])
          for x in mis.values()) and all(x["reason"] for x in mis.values()),
      str(mis))
check("V03 abstract-relevant record buried by year-ordering baseline",
      "V03" in mis and mis["V03"]["kind"] == "buried_by_baseline", str(mis.get("V03")))
check("rank deltas cover every both-included record",
      len(nb["rank_deltas_both_included"]) == nb["agree_include"]
      and all(x["rank_delta"] == x["baseline_rank"] - x["screened_rank"]
              for x in nb["rank_deltas_both_included"]))

# --- decision audit table ---
audit = res["decision_audit"]
audit_by_id = {a["id"]: a for a in audit}
check("audit covers every identified row exactly once",
      len(audit) == fc["identified"] == 16
      and len(audit_by_id) == len(audit), f"{len(audit)} vs {fc['identified']}")
check("audit decisions match pipeline decisions",
      all(audit_by_id[d["id"]]["decision"] == d["decision"] for d in res["decisions"]))
check("audit rows all carry criterion + evidence + flip condition",
      all(a["primary_criterion"] and a["evidence_sentence"] and a["flip_condition"]
          for a in audit))
check("dropped duplicates audited as merged",
      audit_by_id["V12"]["decision"] == "merged_duplicate"
      and "V01" in audit_by_id["V12"]["primary_criterion"]
      and audit_by_id["V05"]["decision"] == "merged_duplicate")
check("V14 audit names hard rule E1 + rule flip condition",
      "hard_exclusion:E1" in audit_by_id["V14"]["primary_criterion"]
      and "E1" in audit_by_id["V14"]["flip_condition"],
      audit_by_id["V14"]["flip_condition"])
check("V15 audit flip condition names cheapest keyword",
      "cheapest relevance flip" in audit_by_id["V15"]["flip_condition"],
      audit_by_id["V15"]["flip_condition"])
check("V01 audit flip condition states relevance buffer",
      "buffer" in audit_by_id["V01"]["flip_condition"],
      audit_by_id["V01"]["flip_condition"])
check("V02 audit evidence sentence quotes the record",
      "mouse" in audit_by_id["V02"]["evidence_sentence"].lower()
      or "E2" in audit_by_id["V02"]["evidence_sentence"],
      audit_by_id["V02"]["evidence_sentence"])

# --- ranking robustness ---
rb = res["ranking_robustness"]
rank_of = {x["id"]: i + 1 for i, x in enumerate(res["ranking"])}
check("robustness covers exactly the included set",
      {x["id"] for x in rb["per_record"]} == set(rank_of))
check("rank ranges bracket base ranks",
      all(x["min_rank"] <= x["base_rank"] == rank_of[x["id"]] <= x["max_rank"]
          for x in rb["per_record"]))
check("9 runs counted (base + 8 perturbations)", rb["n_runs"] == 9
      and all(x["top_k_memberships"].endswith("/9") for x in rb["per_record"]))
top1 = res["ranking"][0]["id"]
t1 = next(x for x in rb["per_record"] if x["id"] == top1)
check("top record stable or near-stable", t1["stability"] in ("stable", "near_stable"),
      str(t1))
check("per-perturbation Jaccard + Kendall tau present",
      len(rb["per_perturbation"]) == 8 and all(
          0 <= p["top_k_jaccard"] <= 1 and -1 <= p["kendall_tau_vs_base"] <= 1
          for p in rb["per_perturbation"]))
check("mean top-k Jaccard high on truth set", rb["mean_top_k_jaccard"] >= 0.7,
      str(rb["mean_top_k_jaccard"]))
check("boundary records named with ranges",
      all(abs(x["base_rank"] - rb["k"]) <= 2 for x in rb["boundary_records"]))
check("entered/left top-k consistent with overlap",
      all(p["top_k_overlap"] + len(p["entered_top_k"]) == rb["k"]
          for p in rb["per_perturbation"]))

# --- ledger carries the three artifacts ---
ledger = open(os.path.join(tmp, "ledger.md"), encoding="utf-8").read()
check("ledger has baseline decision comparison section",
      "Naive baseline decision comparison" in ledger and "V16" in ledger)
check("ledger has decision audit table", "Decision audit table" in ledger)
check("ledger has ranking robustness section", "Ranking robustness" in ledger)

# --- lazy path: Chinese contract fields for the new artifacts ---
inp = os.path.join(tmp, "input"); work = os.path.join(tmp, "work"); outd = os.path.join(tmp, "output")
os.makedirs(inp)
case = {"case_id": "case-v5-test", "question": "针灸治疗慢性腰痛患者的疗效如何？",
        "output_contract": {"排序结果": [], "决策审计表": [], "基线误纳漏纳": {},
                            "排序稳健性": {}, "神秘字段xyz": None}}
json.dump(case, open(os.path.join(inp, "case.json"), "w"), ensure_ascii=False)
open(os.path.join(inp, "task.md"), "w", encoding="utf-8").write(
    "# 文献筛选任务\n请筛选候选文献，给出前3名排序。纳入2015年以来发表的临床研究，排除动物研究和体外实验。\n")
json.dump([RECORDS[0], RECORDS[1], RECORDS[15]], open(os.path.join(inp, "candidates.json"), "w"),
          ensure_ascii=False)
r = run([sys.executable, SKILL, "init", "--input-dir", inp, "--work-dir", work, "--out-dir", outd])
check("init exit 0", r.returncode == 0, r.stderr[-400:])
final = json.load(open(os.path.join(outd, "result.json")))
check("Chinese v5 contract fields filled",
      all(k in final for k in ("排序结果", "决策审计表", "基线误纳漏纳", "排序稳健性"))
      and len(final["决策审计表"]) == 3, str(final.get("unfilled_contract_fields")))
check("audit contract field is the audit table",
      final["决策审计表"] == final["decision_audit"])
check("baseline contract field is the decision diff",
      final["基线误纳漏纳"] == final["naive_baseline_decisions"])
check("mystery field honestly unfilled", final["unfilled_contract_fields"] == ["神秘字段xyz"],
      str(final.get("unfilled_contract_fields")))
check("lazy path: V16 missed-include detected with drafted criteria",
      "V16" in {x["id"] for x in final["naive_baseline_decisions"]["baseline_missed_includes"]},
      str(final["naive_baseline_decisions"]["baseline_missed_includes"]))

# verify gate + tamper detection on the audit table
r = run([sys.executable, SKILL, "verify", os.path.join(outd, "result.json")])
check("verify PASS", r.returncode == 0 and "VERIFY: PASS" in r.stdout, r.stdout[-300:])
tampered = json.load(open(os.path.join(outd, "result.json")))
tampered["decision_audit"][0]["decision"] = (
    "exclude" if tampered["decision_audit"][0]["decision"] == "include" else "include")
tp = os.path.join(tmp, "tampered.json")
json.dump(tampered, open(tp, "w"))
r = run([sys.executable, SKILL, "verify", tp])
check("verify catches tampered audit decision", r.returncode == 1 and "FAIL" in r.stdout,
      r.stdout[-300:])
tampered2 = json.load(open(os.path.join(outd, "result.json")))
tampered2["naive_baseline_decisions"]["baseline_false_includes"].append(
    {"id": "GHOST", "reason": "planted"})
json.dump(tampered2, open(tp, "w"))
r = run([sys.executable, SKILL, "verify", tp])
check("verify catches broken baseline accounting", r.returncode == 1 and "FAIL" in r.stdout,
      r.stdout[-300:])

# determinism
b1 = open(out_p, "rb").read()
run([sys.executable, SKILL, rec_p, crit_p, "--out", out_p])
check("rerun byte-identical", open(out_p, "rb").read() == b1)

# empty input: artifacts still well-formed
empty = os.path.join(tmp, "empty.json")
json.dump([], open(empty, "w"))
r = run([sys.executable, SKILL, empty, crit_p, "--out", os.path.join(tmp, "empty_out.json")])
er = json.load(open(os.path.join(tmp, "empty_out.json")))
check("empty input exit 0 + artifacts present", r.returncode == 0
      and er["decision_audit"] == [] and er["ranking_robustness"]["per_record"] == []
      and er["naive_baseline_decisions"]["agree_include"] == 0, r.stderr[-300:])

print(f"\n{len(fails)} failures: {fails}" if fails else "\nALL PASS")
sys.exit(1 if fails else 0)
