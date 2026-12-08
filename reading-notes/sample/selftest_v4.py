#!/usr/bin/env python3
"""v4 truth test for notes_build.py. Constructed material only.

Builds a synthetic library-repair library in a temp dir — a main
paper text (definitions, numeric claims, a numeric conflict, a
method paragraph with a condition clause, a limitation, an open
question, a connective paragraph), an exact-duplicate download, an
alias document declared by a Chinese administrative version note, a
metadata sidecar missing year/DOI (both stated in the text), and a
JSON annotation export with one record whose doc hint is a title,
not a stem — then runs `run-case` (the lazy path: no Step-2 agent
edits) and asserts mechanical truths: alias consolidation executed,
metadata recovered with provenance, structured note bodies (no bare
quotes), concept-relation triples with anchors, numeric-conflict
contradiction links, paragraph coverage reconciliation, reader
questions answered from the material, library-fact case questions
computed from inventory facts, contract filling for the new pool
entries, retrieval gain comparison, determinism, platform layout.

Usage: python3 sample/selftest_v4.py   (from the package root)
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


PAPER = """Catalyst X deactivation study

Authors: L. Chen, M. Wang

Published in 2024. DOI: 10.1234/cat.2024.001

Abstract
Catalyst deactivation is defined as the loss of active sites during operation. The yield increased to 63.4% under condition C. Sulfur poisoning inhibits catalyst activity.

Methods
The catalyst was prepared by impregnation, followed by calcination at 500 °C for 4 h. The reaction was measured when the temperature reached 220 °C.

Results
The yield decreased to 58.2% in the flow reactor. Catalyst deactivation reduces the yield under sulfur exposure.

Discussion
However, catalyst deactivation was not quantified in this study. Whether sulfur poisoning can be reversed remains unknown?

The following sections describe the experimental setup in detail.

References
[1] Chen L. Catalyst studies. J Catal 2020.
"""

ALIAS_DOC = """Flow reactor notes

The yield increased to 63.4% under condition C. Flow maldistribution is defined as uneven flow distribution across the reactor bed. Flow maldistribution reduces the yield in wide beds.
"""


def main():
    tmp = tempfile.mkdtemp(prefix="rn-v4-test-")
    try:
        lib = os.path.join(tmp, "lib")
        os.makedirs(lib)
        with open(os.path.join(lib, "catalyst-study.txt"), "w") as f:
            f.write(PAPER)
        with open(os.path.join(lib, "catalyst-study-copy.txt"),
                  "w") as f:
            f.write(PAPER)
        with open(os.path.join(lib, "flow-reactor-notes.txt"),
                  "w") as f:
            f.write(ALIAS_DOC)
        with open(os.path.join(lib, "version-notes.md"), "w") as f:
            f.write("# Administrative version notes "
                    "(constructed sample)\n\n"
                    "- flow-reactor-notes 与 catalyst-study "
                    "为同一文献，合并时以 catalyst-study 为准。\n")
        with open(os.path.join(lib, "metadata-catalyst-study.json"),
                  "w") as f:
            json.dump({"doc_id": "catalyst-study",
                       "title": "Catalyst X deactivation study",
                       "authors": ["L. Chen", "M. Wang"]}, f)
        with open(os.path.join(lib, "annotations-export.json"),
                  "w") as f:
            json.dump({"annotations": [
                {"quote": "The yield increased to 63.4% under "
                          "condition C.",
                 "comment": "What was the yield under condition C?",
                 "doc_id": "catalyst-study", "kind": "highlight",
                 "color": "#FFFF00"},
                {"quote": "Flow maldistribution reduces the yield "
                          "in wide beds.",
                 "doc_id": "Catalyst X deactivation study",
                 "kind": "highlight", "color": "#FFFF00"},
            ]}, f)
        case = {
            "case_id": "v4-sample-001",
            "output_contract": {
                "knowledge_structure": "documents, notes, cards",
                "metadata_completeness": "metadata fields per doc",
                "permissions": "file permissions",
                "directory_hierarchy": "directory tree",
                "recovery_operations": "recovery operations executed",
                "concept_relations": "concept relation triples",
                "paragraph_coverage": "per-paragraph coverage",
                "mystery_field": "deliberately unfillable",
            },
            "questions": [
                "Which files are exact duplicates?",
                "What metadata is missing for catalyst-study?",
                "What does sulfur poisoning do to catalyst "
                "activity?",
                "What is the quantum efficiency of the "
                "photocatalyst?",
            ],
        }
        case_path = os.path.join(tmp, "case.json")
        with open(case_path, "w") as f:
            json.dump(case, f)

        work = os.path.join(tmp, "work")
        out = os.path.join(tmp, "out")
        rc, so, se = run([BUILD, "run-case", "--input-dir", lib,
                          "--work", work, "--out-dir", out,
                          "--case", case_path])
        check("run-case exit 0", rc == 0, so + se[:200])
        check("run-case verify PASS", "verify=PASS" in so, so)

        res = load(os.path.join(out, "result.json"))
        notes = load(os.path.join(out, "notes.json"))
        anns = load(os.path.join(out, "annotations.json"))[
            "annotations"]
        op_log = load(os.path.join(out, "operation-log.json"))
        cq = load(os.path.join(out, "case-questions.json"))[
            "questions"]
        docs = {d["doc_id"]: d for d in notes["documents"]}
        note_list = notes["notes"]

        # ---- library repair truths --------------------------------
        dup_files = [f for d in op_log.get("duplicates", [])
                     for f in d["files"]]
        check("exact duplicate detected",
              "catalyst-study-copy.txt" in dup_files, str(dup_files))
        check("alias consolidated (ZH admin statement)",
              docs.get("flow-reactor-notes", {}).get("merged_into")
              == "catalyst-study",
              str(docs.get("flow-reactor-notes", {}).get(
                  "merged_into")))
        rec_ops = res.get("recovery_operations") or []
        check("recovery operations recorded",
              any(r.get("operation") == "alias_consolidation"
                  for r in rec_ops) and
              any(r.get("operation") == "metadata_recovery"
                  for r in rec_ops), str(rec_ops)[:200])
        md = docs["catalyst-study"].get("metadata") or {}
        check("metadata recovered from text with provenance",
              md.get("doi") == "10.1234/cat.2024.001" and
              str(md.get("year")) == "2024" and
              "doi" in (md.get("_provenance") or {}) and
              docs["catalyst-study"].get("metadata_missing") == [],
              str(md)[:200])

        # ---- structured depth truths ------------------------------
        yield_notes = [n for n in note_list
                       if (n.get("structured") or {}).get("metric")
                       == "yield"]
        y634 = next((n for n in yield_notes
                     if (n.get("structured") or {}).get("value")
                     == "63.4"), None)
        check("structured note body (derived statement + anchor)",
              y634 is not None and "63.4" in y634["body"] and
              "anchored" in y634["body"] and
              (y634.get("structured") or {}).get("reusable_point"),
              str(y634)[:200] if y634 else "no yield note")
        warnings = res["evidence"]["validation"]["warnings"]
        check("no bare-quote warning on the numeric claim note",
              not [w for w in warnings
                   if w["code"] == "note_body_bare_quote" and
                   w["note_id"] == (y634 or {}).get("note_id")])
        check("topics are not locators",
              all(not str(t).startswith("p.") and t != "export"
                  for n in note_list for t in n.get("topics") or []))
        rels = notes.get("concept_relations") or []
        check("concept relation triple with anchor",
              any(r["subject"] == "Sulfur poisoning" and
                  r["relation"] == "inhibits" and
                  "catalyst activity" in r["object"] and
                  r["anchor"]["quote"] for r in rels),
              str(rels)[:240])
        card = next(((n.get("card") or {}) for n in note_list
                     if (n.get("card") or {}).get("term")
                     == "Catalyst deactivation"), {})
        check("concept card: definition clause + evidence + "
              "to_verify",
              "loss of active sites" in card.get("definition", "")
              and bool(card.get("evidence")) and
              any("not quantified" in t
                  for t in card.get("to_verify") or []),
              str(card)[:240])
        check("alias-doc concept card survives consolidation",
              any((n.get("card") or {}).get("term")
                  == "Flow maldistribution" for n in note_list))
        nconf = notes.get("numeric_conflicts") or []
        check("numeric conflict detected (63.4 vs 58.2)",
              any(c.get("metric") == "yield" and
                  set(c.get("values") or []) ==
                  {"63.4%", "58.2%"} for c in nconf),
              str(nconf)[:200])
        contra = [l for n in note_list for l in n.get("links") or []
                  if l.get("relation") == "contradicts" and
                  "63.4" in (l.get("basis") or "")]
        check("contradicts link carries both values as basis",
              bool(contra), str(contra)[:160])
        method = next(((n.get("card") or {}) for n in note_list
                       if n.get("type") == "method"), {})
        check("method card applicability from condition clause",
              "220" in (method.get("applicability") or "") and
              len(method.get("steps") or []) >= 2,
              str(method)[:200])

        # ---- coverage truths --------------------------------------
        cov = res["knowledge_structure"]["coverage"]
        pcov = cov.get("paragraph_coverage") or {}
        totals = pcov.get("_totals") or {}
        skipped = notes.get("paragraph_skips") or []
        check("paragraph coverage reconciled",
              totals.get("paragraphs_total", 0) > 0 and
              totals.get("paragraphs_covered", 0) +
              len(skipped) >= totals.get("paragraphs_total", 0)
              and not [e for e in
                       res["evidence"]["validation"]["errors"]
                       if e["code"] == "paragraph_uncovered"],
              str(totals))
        check("connective paragraph skipped with cue reason",
              any("no claim-bearing cues" in (s.get("reason") or "")
                  for s in skipped), str(skipped)[:200])

        # ---- question truths --------------------------------------
        qs = {q["qid"]: q for q in notes.get("questions", [])}
        answered = [q for q in qs.values()
                    if q.get("status") == "answered"]
        check("reader question answered from material",
              any("63.4" in (q.get("answer") or "") and
                  q.get("grade") == "self_answerable" and
                  q.get("answer_note_refs") for q in answered),
              str(answered)[:240])
        open_qs = [q for q in qs.values()
                   if q.get("status") == "open"]
        check("genuinely open question stays open, graded",
              any("reversed" in (q.get("text") or "") and
                  (q.get("grade") == "open" or
                   (q.get("grade") == "needs_lookup" and
                    (q.get("lookup_path") or "").strip()))
                  for q in open_qs), str(open_qs)[:200])
        fb = next((a for a in anns
                   if "Flow maldistribution reduces" in
                   (a.get("quote") or "")), None)
        check("export record associated by quote fallback",
              fb is not None and fb.get("doc_id")
              == "catalyst-study" and
              bool(fb.get("association_basis")), str(fb)[:200])

        # ---- case question truths ---------------------------------
        by_qid = {q["qid"]: q for q in cq}
        check("cq duplicates computed from inventory",
              by_qid["cq001"]["status"] == "answered" and
              "catalyst-study-copy" in by_qid["cq001"]["answer"]
              and "sha256" in by_qid["cq001"]["answer"],
              by_qid["cq001"]["answer"][:160])
        check("cq metadata computed (recovery named)",
              by_qid["cq002"]["status"] == "answered" and
              "missing none" in by_qid["cq002"]["answer"] and
              "recovered" in by_qid["cq002"]["answer"],
              by_qid["cq002"]["answer"][:160])
        check("cq content answer composed, not quote dump",
              by_qid["cq003"]["status"] == "answered" and
              "inhibits" in by_qid["cq003"]["answer"] and
              bool(by_qid["cq003"]["citations"]),
              by_qid["cq003"]["answer"][:160])
        check("cq absent topic unanswerable with reason",
              by_qid["cq004"]["status"] == "unanswerable" and
              bool(by_qid["cq004"]["reason"]))

        # ---- contract + gain truths -------------------------------
        check("contract: new pool entries filled",
              isinstance(res.get("metadata_completeness"), dict)
              and isinstance(res.get("permissions"), dict)
              and res["permissions"].get("files_total", 0) >= 5
              and isinstance(res.get("directory_hierarchy"), dict)
              and isinstance(res.get("concept_relations"), list)
              and len(res["concept_relations"]) >= 1
              and isinstance(res.get("paragraph_coverage"), dict))
        check("mystery field honestly unfilled",
              res["unfilled_contract_fields"] == ["mystery_field"]
              and res["status"] == "部分完成")
        check("result embeds note bodies",
              all("body" in n for n in
                  res["knowledge_structure"]["notes"]))
        gain = (res.get("evidence") or {}).get("gain_evidence") or {}
        check("gain: retrieval comparison + derived statements",
              len(gain.get("retrieval_comparison") or []) == 4 and
              gain.get("notes_with_derived_statements", 0) > 0,
              str(gain.get("retrieval_comparison"))[:160])

        # ---- determinism + platform layout ------------------------
        out2 = os.path.join(tmp, "out2")
        work2 = os.path.join(tmp, "work2")
        run([BUILD, "run-case", "--input-dir", lib,
             "--work", work2, "--out-dir", out2,
             "--case", case_path])
        same = all(
            open(os.path.join(out, n), "rb").read() ==
            open(os.path.join(out2, n), "rb").read()
            for n in ("result.json", "index.json", "notes.md",
                      "digest.md", "structure.json"))
        check("determinism byte-identical", same)

        skill_dir = os.path.join(tmp, "skills", "weekly-skill")
        os.makedirs(skill_dir)
        for name in os.listdir(ROOT):
            src = os.path.join(ROOT, name)
            if os.path.isfile(src):
                shutil.copy(src, skill_dir)
        rc, so, se = run(
            [os.path.join(skill_dir, "notes_build.py"), "run-case",
             "--input-dir", lib,
             "--work", os.path.join(tmp, "work3"),
             "--out-dir", os.path.join(tmp, "out3"),
             "--case", case_path], cwd="/")
        check("platform layout simulation PASS",
              rc == 0 and "verify=PASS" in so, so + se[:200])
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    passed = sum(1 for _n, ok, _d in RESULTS if ok)
    print(f"\n{passed}/{len(RESULTS)} passed")
    return 0 if passed == len(RESULTS) else 1


if __name__ == "__main__":
    sys.exit(main())
