#!/usr/bin/env python3
"""v2 truth suite for kb_qa.py. Run: python3 sample/selftest_v2.py

Builds a temp corpus from sample/corpus (+ generated stub scan),
runs init/build/search/conflicts/check/finalize/verify/repair, and
asserts the v2 gates. Prints PASS/FAIL per assertion.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
PKG = os.path.dirname(HERE)
TOOL = os.path.join(PKG, "kb_qa.py")
PASS, FAIL = [], []


def run(*argv, cwd=None):
    r = subprocess.run([sys.executable, TOOL, *argv],
                       capture_output=True, text=True, cwd=cwd)
    return r.returncode, r.stdout, r.stderr


def check(name, cond, detail=""):
    (PASS if cond else FAIL).append(name)
    print(f"{'PASS' if cond else 'FAIL'} {name}" + (f" — {detail}" if detail else ""))


def load(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def main():
    tmp = tempfile.mkdtemp(prefix="kbqa-v2-")
    corpus = os.path.join(tmp, "corpus")
    shutil.copytree(os.path.join(HERE, "corpus"), corpus)
    with open(os.path.join(corpus, "scanned_report.pdf"), "wb") as f:
        f.write(b"%PDF-1.4\n% stub scan, no text layer\n")
    out = os.path.join(tmp, "out")
    index_path = os.path.join(tmp, "index.json")
    case = os.path.join(HERE, "case.json")
    manifest = os.path.join(HERE, "manifest.json")

    # T1 init: provisional contract-complete set
    rc, so, _ = run("init", "--case", case, "--out-dir", out)
    res = load(os.path.join(out, "result.json"))
    check("T1 init rc0", rc == 0)
    check("T1 provisional has all contract keys",
          all(k in res for k in load(case)["output_contract"]))
    check("T1 provisional unfilled lists all fields",
          len(res["unfilled_contract_fields"]) == 7)
    check("T1 provisional artifacts exist",
          all(os.path.exists(os.path.join(out, n)) for n in
              ("answers.md", "qa-log.json", "citation-check.json")))

    # T2 build: aliases, supersession edges, metadata, determinism
    rc, so, _ = run("build", "--corpus", corpus, "--manifest", manifest,
                    "--out", index_path)
    index = load(index_path)
    check("T2 build rc0", rc == 0)
    check("T2 alias map resolves 'current protocol'",
          index["alias_map"].get("current protocol") == "protocol_v2.md")
    check("T2 supersession edge v2->v1 parsed",
          any(e["from"] == "protocol_v2.md" and e["supersedes"] == "protocol_v1.md"
              for e in index["supersession_edges"]))
    v2 = next(d for d in index["documents"] if d["doc_id"] == "protocol_v2.md")
    check("T2 metadata title/author/date extracted",
          "Enzyme Activity" in v2["metadata"]["title"]
          and v2["metadata"]["author"] == "Field Methods Group"
          and v2["metadata"]["date"] == "2026-11-02")
    check("T2 no version conflicts in clean sample",
          index["version_conflicts"] == [])
    index2 = os.path.join(tmp, "index2.json")
    run("build", "--corpus", corpus, "--manifest", manifest, "--out", index2)
    check("T2 rebuild byte-identical",
          open(index_path, "rb").read() == open(index2, "rb").read())

    # T3 search: coverage record, exclusions, alias doc filter, expansion
    log = os.path.join(out, "qa-log.json")
    queries = [
        ("Q1", "What sample size does the current protocol specify"),
        ("Q2", "How many samples were actually processed planned sample size"),
        ("Q3", "p-value site comparison statistical significance"),
        ("Q4", "incubation temperature performed degrees Celsius"),
    ]
    searches = {}
    for qid, q in queries:
        rc, so, _ = run("search", "--index", index_path, "--query", q,
                        "--question-id", qid, "--expand", "--log", log)
        searches[qid] = json.loads(so)
    check("T3 Q1 top hit is v2 design chunk",
          searches["Q1"]["hits"][0]["chunk_id"] == "protocol_v2.md#p002")
    excl = {e["doc_id"]: e["reason"]
            for e in searches["Q1"]["coverage"]["docs_excluded"]}
    check("T3 coverage names exclusions with reasons",
          excl.get("protocol_v1.md") == "superseded_version"
          and excl.get("protocol_v2_copy.md", "").startswith("duplicate_of")
          and excl.get("scanned_report.pdf", "").startswith("not_indexed"))
    check("T3 Q3 reaches the no-p-values passage",
          any(h["chunk_id"] == "results_memo.md#p003"
              for h in searches["Q3"]["hits"]))
    rc, so, _ = run("search", "--index", index_path, "--query", "sample size",
                    "--doc", "current protocol")
    aliased = json.loads(so)
    check("T3 alias doc filter resolves to v2",
          aliased["filters"]["doc"] == "protocol_v2.md"
          and all(h["doc_id"] == "protocol_v2.md" for h in aliased["hits"]))
    qa = load(log)
    check("T3 qa-log recorded 4 searches with coverage",
          len(qa["searches"]) == 4
          and all("coverage" in s for s in qa["searches"]))

    # T4 conflicts: temperature conflict, stage contrast, per-site
    rc, so, _ = run("conflicts", "--index", index_path)
    conf = json.loads(so)
    by_key = {(c["quantity_key"], c["kind"]): c
              for c in conf["conflict_candidates"]}
    temp = by_key.get(("degrees celsius", "conflict"))
    check("T4 temperature conflict 25/28/30 detected",
          temp is not None and temp["distinct_values"] == ["25", "28", "30"])
    check("T4 duplicate copy excluded from conflict facts",
          temp is not None and all(f["doc_id"] != "protocol_v2_copy.md"
                                   for f in temp["facts"]))
    check("T4 planned-vs-processed is stage_contrast, not conflict",
          ("samples", "stage_contrast") in by_key)
    check("T4 per-site counts separated by qualifier",
          by_key.get(("samples per site", "conflict"), {}).get(
              "distinct_values") == ["40", "50"])

    # T5 check: verbatim quotes, computed numbers, unanchored list
    rc, so, _ = run("check", "--index", index_path,
                    "--claims", os.path.join(HERE, "answers.json"))
    chk = json.loads(so)
    check("T5 sample answers all supported",
          chk["summary"] == {"supported": 6, "partially_supported": 0,
                             "unsupported": 0})
    q2c2 = next(r for r in chk["results"] if r["claim_id"] == "Q2.c2")
    check("T5 synthesized computed number 2 accepted via arithmetic",
          q2c2["computed_numbers"] == ["2"] and q2c2["verdict"] == "supported")
    bad = {"claims": [
        {"claim_id": "b1", "text": "Incubation was performed at 30 degrees Celsius.",
         "citations": [{"chunk_id": "results_memo.md#p002",
                        "quote": "Incubation was performed at 30 degrees Celsius"}]},
        {"claim_id": "b2", "text": "The budget is 1200 CNY.",
         "citations": ["budget_notes.txt#p999"]},
        {"claim_id": "b3", "text": "An uncited assertion.", "citations": []}]}
    bad_path = os.path.join(tmp, "bad-claims.json")
    json.dump(bad, open(bad_path, "w"))
    rc, so, _ = run("check", "--index", index_path, "--claims", bad_path)
    bad_out = json.loads(so)
    check("T5 altered quote fails verbatim check",
          rc == 1 and any("verbatim" in p for r in bad_out["results"]
                          if r["claim_id"] == "b1" for p in r["problems"]))
    check("T5 unanchored list names dangling + uncited claims",
          {u["claim_id"] for u in bad_out["unanchored_claims"]} == {"b1", "b2", "b3"})

    # T6 finalize: contract fill, honest unfilled, confidences
    rc, so, _ = run("finalize", "--case", case, "--index", index_path,
                    "--answers", os.path.join(HERE, "answers.json"),
                    "--qa-log", log, "--out-dir", out)
    fin = json.loads(so)
    check("T6 finalize partial only due to unfillable field",
          fin["unfilled"] == ["journal_submission_id"]
          and fin["gate_failures"] == [] and fin["status"] == "部分完成")
    res = load(os.path.join(out, "result.json"))
    confs = {q["question_id"]: q["confidence"] for q in res["answers"]}
    check("T6 confidences computed by rule",
          confs == {"Q1": "medium", "Q2": "high", "Q3": "none", "Q4": "low"},
          str(confs))
    check("T6 result carries coverage + conflicts + gaps",
          "coverage_by_question" in res["retrieval_coverage"]
          and res["conflicts"]["conflict_candidates"]
          and any("scanned_report.pdf" in g for g in res["gaps"]))

    # T7 verify: PASS, then tamper -> FAIL
    rc, so, _ = run("verify", "--case", case, "--out-dir", out)
    check("T7 verify PASS on finalized set",
          rc == 0 and "SELF_CHECK: PASS" in so)
    ans_path = os.path.join(out, "answers.json")
    ans = load(ans_path)
    ans["questions"][0]["claims"][0]["text"] = (
        "The current protocol specifies a planned sample size of 999 samples.")
    json.dump(ans, open(ans_path, "w"))
    rc, so, _ = run("verify", "--case", case, "--out-dir", out)
    check("T7 tampered number caught by verify",
          rc == 1 and "SELF_CHECK: FAIL" in so)

    # T8 lazy agent: init only -> artifacts exist, verify names failures
    lazy = os.path.join(tmp, "lazy-out")
    run("init", "--case", case, "--out-dir", lazy)
    rc, so, _ = run("verify", "--case", case, "--out-dir", lazy)
    check("T8 lazy run never zero-product",
          os.path.exists(os.path.join(lazy, "result.json")) and rc == 1)
    rc, so, _ = run("finalize", "--case", case, "--index", index_path,
                    "--out-dir", lazy)
    check("T8 finalize without answers writes partial set",
          rc == 1 and os.path.exists(os.path.join(lazy, "answers.md"))
          and "answers file missing" in so)

    # T9 repair: recovered text makes the scan searchable, op recorded
    rec_dir = os.path.join(tmp, "recovered")
    os.makedirs(rec_dir)
    with open(os.path.join(rec_dir, "scanned_report.txt"), "w") as f:
        f.write("# Scanned Lab Report (recovered text)\n\n"
                "The repeat assay confirmed activity at 30 degrees Celsius "
                "with 150 samples reprocessed.\n")
    new_index = os.path.join(tmp, "index-repaired.json")
    rec_log = os.path.join(tmp, "recovery-log.json")
    rc, so, _ = run("repair", "--index", index_path,
                    "--recovered-dir", rec_dir, "--out", new_index,
                    "--log", rec_log)
    rep = json.loads(so)
    check("T9 repair records text_recovered operation",
          any(op.get("action") == "text_recovered"
              and op.get("doc_id") == "scanned_report.pdf"
              for op in rep["operations"]))
    rc, so, _ = run("search", "--index", new_index,
                    "--query", "repeat assay confirmed activity")
    check("T9 recovered scan is searchable",
          any(h["doc_id"] == "scanned_report.pdf"
              for h in json.loads(so)["hits"]))

    # T10 platform layout: skill copied elsewhere, run from foreign cwd
    skill_dir = os.path.join(tmp, "skills", "weekly-skill")
    shutil.copytree(PKG, skill_dir,
                    ignore=shutil.ignore_patterns("out", "__pycache__"))
    work = os.path.join(tmp, "app-work")
    os.makedirs(work)
    tool2 = os.path.join(skill_dir, "kb_qa.py")
    r = subprocess.run([sys.executable, tool2, "build", "--corpus", corpus,
                        "--manifest", os.path.join(skill_dir, "sample",
                                                   "manifest.json"),
                        "--out", os.path.join(work, "index.json")],
                       capture_output=True, text=True, cwd=work)
    check("T10 platform-layout build works from foreign cwd",
          r.returncode == 0, r.stderr[:200])

    # T11 v1 regression: original claims file verdicts unchanged
    rc, so, _ = run("check", "--index", index_path,
                    "--claims", os.path.join(HERE, "claims.json"))
    v1 = {r["claim_id"]: r["verdict"] for r in json.loads(so)["results"]}
    check("T11 v1 claims regression",
          v1 == {"c1": "supported", "c2": "supported",
                 "c3": "partially_supported", "c4": "partially_supported",
                 "c5": "unsupported"}, str(v1))

    print(f"\n{len(PASS)}/{len(PASS) + len(FAIL)} passed")
    if FAIL:
        print("FAILED:", FAIL)
    shutil.rmtree(tmp, ignore_errors=True)
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
