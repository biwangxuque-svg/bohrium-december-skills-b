#!/usr/bin/env python3
"""v2 truth test for notes_build.py. Constructed sample only.

Runs the full flow in a temp dir and asserts mechanical truths:
inventory duplicate/version/alias detection, defect-sample error
codes, clean-sample success, verify PASS/FAIL, executed searches
with a recorded miss, same-input gain evidence, determinism,
lazy-agent partial delivery, repair actions, and a platform
layout simulation (package copied to an independent skill dir,
SKILL.md commands run verbatim).

Usage: python3 sample/selftest_v2.py   (from the package root)
Exit 0 = all assertions pass.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BUILD = os.path.join(ROOT, "notes_build.py")
RESULTS = []


def check(name, cond, detail=""):
    RESULTS.append((name, bool(cond), detail))
    print(f"{'PASS' if cond else 'FAIL'}  {name}  {detail}")


def run(args, cwd=None):
    r = subprocess.run([sys.executable] + args, capture_output=True,
                       text=True, cwd=cwd)
    return r.returncode, r.stdout.strip(), r.stderr.strip()


def load(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def main():
    tmp = tempfile.mkdtemp(prefix="rn-v2-test-")
    sample = os.path.join(ROOT, "sample")
    try:
        # ---- inventory -------------------------------------------------
        work = os.path.join(tmp, "work")
        out = os.path.join(tmp, "out")
        rc, so, _ = run([BUILD, "init", "--case",
                         os.path.join(sample, "case.json"),
                         "--out-dir", out, "--work", work])
        check("init exit 0", rc == 0, so)
        res = load(os.path.join(out, "result.json"))
        check("init provisional contract-complete",
              res["case_id"] == "sample-case-001" and
              "mystery_field" in res and
              set(res["unfilled_contract_fields"]) ==
              {"knowledge_structure", "operation_evidence",
               "failures_and_recovery", "case_questions",
               "mystery_field"})
        check("init writes all artifacts",
              all(os.path.exists(os.path.join(out, n)) for n in
                  ["result.json", "annotations.json", "notes.json",
                   "notes.md", "index.json", "digest.md",
                   "operation-log.json", "case-questions.json"]))

        rc, so, _ = run([BUILD, "inventory", "--input-dir",
                         os.path.join(sample, "input"),
                         "--work", work])
        check("inventory exit 0", rc == 0, so)
        inv = load(os.path.join(work, "inventory.json"))
        dup_files = {tuple(d["files"]) for d in inv["duplicates"]}
        check("inventory duplicate detected",
              ("paper-a-copy.txt", "paper-a.txt") in dup_files,
              str(dup_files))
        vg = {tuple(g["files"]) for g in inv["version_groups"]}
        check("inventory version group detected",
              any("paper-a-v2.txt" in g and "paper-a.txt" in g
                  for g in vg), str(vg))
        check("inventory alias candidate detected",
              any(set(a["stems"]) == {"batch-study", "paper-a"}
                  for a in inv["alias_candidates"]),
              str(inv["alias_candidates"]))
        check("inventory version notes parsed",
              len(inv["version_notes"]) >= 1,
              str(inv["version_notes"][:1]))
        docs = {d["doc_id"]: d for d in inv["documents"]}
        check("inventory metadata attached",
              docs.get("paper-a", {}).get("metadata", {}).get("doi")
              == "10.0000/sample-a")
        check("inventory metadata gaps named",
              set(docs.get("paper-b", {}).get("metadata_missing", []))
              == {"year", "doi"},
              str(docs.get("paper-b", {}).get("metadata_missing")))
        check("sidecars are not documents",
              "metadata-a" not in docs and "batch-study" not in docs,
              str(sorted(docs)))

        # ---- defect build ---------------------------------------------
        shutil.copy(os.path.join(sample, "notes.json"),
                    os.path.join(work, "notes.json"))
        shutil.copy(os.path.join(sample, "annotations.json"),
                    os.path.join(work, "annotations.json"))
        cq = load(os.path.join(sample, "case-questions.json"))
        cq["questions"][2]["status"] = "unanswered"
        cq["questions"][2]["reason"] = ""
        with open(os.path.join(work, "case-questions.json"), "w") as f:
            json.dump(cq, f)
        rc, so, _ = run([BUILD, "build", "--work", work,
                         "--out-dir", out, "--case",
                         os.path.join(sample, "case.json"),
                         "--sources", os.path.join(sample, "sources")])
        check("defect build exit 0 (partial set, no crash)", rc == 0, so)
        res = load(os.path.join(out, "result.json"))
        codes = {e["code"] for e in
                 res["evidence"]["validation"]["errors"]}
        expected = {"unanchored", "dangling_link", "quote_not_found",
                    "method_without_card", "concept_card_incomplete",
                    "synthesis_single_source", "question_ungraded",
                    "uncovered_annotation", "unknown_tag",
                    "alias_unreconciled", "case_question_unresolved"}
        check("defect errors all caught", expected <= codes,
              f"missing={sorted(expected - codes)}")
        check("defect status partial", res["status"] == "部分完成")
        check("mystery field honestly unfilled",
              res["unfilled_contract_fields"] == ["mystery_field"] and
              res["mystery_field"] is None)
        check("contract fields filled from artifacts",
              isinstance(res["knowledge_structure"], dict) and
              res["knowledge_structure"]["coverage"]
              ["annotations_total"] == 4)
        idx = load(os.path.join(out, "index.json"))
        cq1 = [s for s in idx["test_searches"]
               if s.get("qid") == "cq001"]
        check("case-question search executed with hit",
              cq1 and any(h["note_id"] == "n001"
                          for h in cq1[0]["hits"]),
              str(cq1[0]["hits"][:1]) if cq1 else "no search")
        cq3 = [s for s in idx["test_searches"]
               if s.get("qid") == "cq003"]
        check("search miss recorded with cause",
              cq3 and "miss" in cq3[0], str(cq3[:1]))
        gain = res["evidence"]["gain_evidence"]
        check("gain evidence: over-connection avoided > 0",
              gain["over_connection_avoided"] > 0, str(gain))
        check("gain evidence: failing quote counted",
              gain["quotes_failing_verification"] == 1, str(gain))
        rc, so, _ = run([BUILD, "verify", "--out-dir", out,
                         "--case", os.path.join(sample, "case.json"),
                         "--sources", os.path.join(sample, "sources")])
        check("verify defect FAIL exit 1",
              rc == 1 and "SELF_CHECK: FAIL" in so, so.splitlines()[0])

        # ---- repair ----------------------------------------------------
        rc, so, _ = run([BUILD, "repair", "--work", work])
        plan = load(os.path.join(work, "repair-plan.json"))
        check("repair drops dangling link",
              any(a["action"] == "drop_dangling_link" and
                  a["to"] == "n999" for a in plan["actions"]),
              str(plan["actions"]))

        # ---- clean build ----------------------------------------------
        work2 = os.path.join(tmp, "work-clean")
        out2 = os.path.join(tmp, "out-clean")
        run([BUILD, "init", "--case",
             os.path.join(sample, "case-clean.json"),
             "--out-dir", out2, "--work", work2])
        shutil.copy(os.path.join(sample, "notes-clean.json"),
                    os.path.join(work2, "notes.json"))
        shutil.copy(os.path.join(sample, "annotations.json"),
                    os.path.join(work2, "annotations.json"))
        shutil.copy(os.path.join(sample, "case-questions.json"),
                    os.path.join(work2, "case-questions.json"))
        rc, so, _ = run([BUILD, "build", "--work", work2,
                         "--out-dir", out2, "--case",
                         os.path.join(sample, "case-clean.json"),
                         "--sources", os.path.join(sample, "sources")])
        res2 = load(os.path.join(out2, "result.json"))
        check("clean build success",
              rc == 0 and res2["status"] == "成功" and
              res2["unfilled_contract_fields"] == [] and
              res2["evidence"]["validation"]["errors"] == [], so)
        check("clean coverage complete",
              res2["knowledge_structure"]["coverage"]
              ["annotation_coverage"] == 1.0)
        rc, so, _ = run([BUILD, "verify", "--out-dir", out2,
                         "--case",
                         os.path.join(sample, "case-clean.json"),
                         "--sources", os.path.join(sample, "sources")])
        check("verify clean PASS", rc == 0 and
              "SELF_CHECK: PASS" in so, so)

        # determinism
        out3 = os.path.join(tmp, "out-clean-2")
        run([BUILD, "build", "--work", work2, "--out-dir", out3,
             "--case", os.path.join(sample, "case-clean.json"),
             "--sources", os.path.join(sample, "sources")])
        same = all(open(os.path.join(out2, n), "rb").read() ==
                   open(os.path.join(out3, n), "rb").read()
                   for n in ["result.json", "index.json", "notes.md",
                             "digest.md"])
        check("determinism byte-identical", same)

        # ---- lazy agent: init only, then build ------------------------
        work4 = os.path.join(tmp, "work-lazy")
        out4 = os.path.join(tmp, "out-lazy")
        run([BUILD, "init", "--case",
             os.path.join(sample, "case.json"),
             "--out-dir", out4, "--work", work4])
        rc, so, _ = run([BUILD, "build", "--work", work4,
                         "--out-dir", out4, "--case",
                         os.path.join(sample, "case.json")])
        res4 = load(os.path.join(out4, "result.json"))
        check("lazy build never zero-artifact",
              rc == 0 and res4["status"] in ("无法判断", "部分完成") and
              os.path.exists(os.path.join(out4, "digest.md")), so)

        # ---- platform layout simulation --------------------------------
        sim = os.path.join(tmp, "weekly-skill")
        shutil.copytree(ROOT, sim,
                        ignore=shutil.ignore_patterns(
                            "out-*", "__pycache__"))
        sim_work = os.path.join(tmp, "sim-work")
        sim_out = os.path.join(tmp, "sim-out")
        sim_build = os.path.join(sim, "notes_build.py")
        run([sim_build, "init", "--case",
             os.path.join(sim, "sample", "case-clean.json"),
             "--out-dir", sim_out, "--work", sim_work], cwd="/")
        shutil.copy(os.path.join(sim, "sample", "notes-clean.json"),
                    os.path.join(sim_work, "notes.json"))
        shutil.copy(os.path.join(sim, "sample", "annotations.json"),
                    os.path.join(sim_work, "annotations.json"))
        shutil.copy(os.path.join(sim, "sample", "case-questions.json"),
                    os.path.join(sim_work, "case-questions.json"))
        rc, so, _ = run([sim_build, "build", "--work", sim_work,
                         "--out-dir", sim_out, "--case",
                         os.path.join(sim, "sample", "case-clean.json"),
                         "--sources",
                         os.path.join(sim, "sample", "sources")],
                        cwd="/")
        rc2, so2, _ = run([sim_build, "verify", "--out-dir", sim_out,
                           "--case",
                           os.path.join(sim, "sample",
                                        "case-clean.json"),
                           "--sources",
                           os.path.join(sim, "sample", "sources")],
                          cwd="/")
        check("platform layout simulation PASS",
              rc == 0 and rc2 == 0 and "SELF_CHECK: PASS" in so2,
              f"{so} / {so2}")

        failed = [r for r in RESULTS if not r[1]]
        print(f"\n{len(RESULTS) - len(failed)}/{len(RESULTS)} passed")
        return 1 if failed else 0
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
