#!/usr/bin/env python3
"""v3 truth test for notes_build.py. Constructed material only.

Builds a synthetic library in a temp dir — a real PDF with a
highlight + margin annotation and a scanned-like page, a DOCX with
a comment, an HTML clip with <mark>, a JSON annotation export with
one drifted quote and one unfindable quote, and a corrupt PDF —
then runs `run-case` and asserts mechanical truths: annotation
extraction (kind/color/page/covered text), anchor correction,
concept/method cards, coverage reconciliation, case-question
drafts, two-level contract filling, determinism, and verify PASS.

Usage: python3 sample/selftest_v3.py   (from the package root)
Exit 0 = all assertions pass.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
import zlib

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


def esc(s):
    return s.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def make_pdf(path):
    lines = [
        (720, "1 Introduction"),
        (700, "Residence-time distribution (RTD) is defined as the "
              "spread of fluid residence times in a reactor."),
        (680, "Tracer pulses were injected at the inlet, followed by "
              "conductivity logging at 1 Hz for 300 s."),
        (660, "The mean residence time increased from 42 s to 57 s "
              "after the baffle change."),
        (640, "However, the sensor drift was not quantified in "
              "these runs."),
    ]
    content1 = ""
    for y, text in lines:
        content1 += (f"BT /F1 11 Tf 1 0 0 1 72 {y} Tm "
                     f"({esc(text)}) Tj ET\n")
    content2 = "0.9 g 100 100 200 200 re f\n"
    objs = {}

    def stream_obj(num, text):
        raw = zlib.compress(text.encode("latin-1"))
        objs[num] = (b"<< /Length %d /Filter /FlateDecode >>\nstream\n"
                     % len(raw) + raw + b"\nendstream")

    objs[1] = b"<< /Type /Catalog /Pages 2 0 R >>"
    objs[2] = b"<< /Type /Pages /Kids [3 0 R 4 0 R] /Count 2 >>"
    objs[3] = (b"<< /Type /Page /Parent 2 0 R /MediaBox "
               b"[0 0 612 792] /Contents 5 0 R "
               b"/Annots [7 0 R 8 0 R] /Resources "
               b"<< /Font << /F1 9 0 R >> >> >>")
    objs[4] = (b"<< /Type /Page /Parent 2 0 R /MediaBox "
               b"[0 0 612 792] /Contents 6 0 R "
               b"/Annots [10 0 R] /Resources "
               b"<< /Font << /F1 9 0 R >> >> >>")
    stream_obj(5, content1)
    stream_obj(6, content2)
    objs[7] = (b"<< /Type /Annot /Subtype /Highlight "
               b"/Rect [72 655 540 672] "
               b"/QuadPoints [72 672 540 672 72 655 540 655] "
               b"/C [1 1 0] >>")
    objs[8] = (b"<< /Type /Annot /Subtype /Text "
               b"/Rect [540 640 560 660] "
               b"/Contents (drift not quantified - check "
               b"calibration?) /C [1 0.75 0.8] >>")
    objs[9] = b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"
    objs[10] = (b"<< /Type /Annot /Subtype /Square "
                b"/Rect [100 100 300 300] /Contents () >>")
    out = bytearray(b"%PDF-1.4\n")
    offsets = {}
    for num in sorted(objs):
        offsets[num] = len(out)
        out += b"%d 0 obj\n" % num + objs[num] + b"\nendobj\n"
    xref = len(out)
    n = max(objs) + 1
    out += b"xref\n0 %d\n" % n
    out += b"0000000000 65535 f \n"
    for num in range(1, n):
        out += b"%010d 00000 n \n" % offsets[num]
    out += (b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n"
            b"%%%%EOF\n" % (n, xref))
    with open(path, "wb") as f:
        f.write(bytes(out))


def make_docx(path):
    W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
    document = f"""<?xml version="1.0" encoding="UTF-8"?>
<w:document xmlns:w="{W}"><w:body>
<w:p><w:pPr><w:pStyle w:val="Heading1"/></w:pPr><w:r><w:t>Flow study notes</w:t></w:r></w:p>
<w:p><w:r><w:t>Flow maldistribution is defined as uneven velocity across the channel cross-section. </w:t></w:r><w:commentRangeStart w:id="0"/><w:r><w:t>With the new distributor, yield rose to 71%</w:t></w:r><w:commentRangeEnd w:id="0"/><w:r><w:t> at 80 degrees.</w:t></w:r></w:p>
</w:body></w:document>"""
    comments = f"""<?xml version="1.0" encoding="UTF-8"?>
<w:comments xmlns:w="{W}">
<w:comment w:id="0" w:author="R. Reader" w:date="2026-12-01T10:00:00Z"><w:p><w:r><w:t>verify against raw data before citing?</w:t></w:r></w:p></w:comment>
</w:comments>"""
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("word/document.xml", document)
        z.writestr("word/comments.xml", comments)


def main():
    tmp = tempfile.mkdtemp(prefix="rn-v3-test-")
    try:
        lib = os.path.join(tmp, "library")
        os.makedirs(lib)
        make_pdf(os.path.join(lib, "rtd-paper.pdf"))
        make_docx(os.path.join(lib, "flow-notes.docx"))
        with open(os.path.join(lib, "clip.html"), "w") as f:
            f.write("<html><body><h1>Membrane clip</h1>"
                    "<p>Membrane fouling is defined as deposit "
                    "buildup that raises transmembrane pressure.</p>"
                    "<p>The <mark>membrane flux declined by 18% "
                    "over 10 h</mark> at constant pressure.</p>"
                    "</body></html>")
        with open(os.path.join(lib, "annotations-export.json"),
                  "w") as f:
            json.dump([
                {"quote": "membrane flux declined by 18 percent "
                          "over 10 h", "page": 1,
                 "comment": "key result", "doc_id": "clip",
                 "kind": "highlight", "color": "#FFFF00"},
                {"quote": "the quantum yield doubled under "
                          "ultraviolet light", "page": 3,
                 "comment": "from another paper?", "doc_id": "clip",
                 "kind": "highlight"},
            ], f)
        with open(os.path.join(lib, "broken.pdf"), "wb") as f:
            f.write(b"%PDF-1.4 garbage with no objects at all")
        case = {
            "case_id": "v3-sample-001",
            "output_contract": {
                "knowledge_structure": "documents, notes, cards",
                "version_and_alias_relations": "version relations",
                "retrieval_recall_test": "retrieval test with recall",
                "批注汇总": "annotation summary",
                "mystery_field": "deliberately unfillable",
            },
            "questions": [
                "What is RTD?",
                "Did the baffle change the mean residence time?",
                "What is the catalyst deactivation rate constant?",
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
        anns = load(os.path.join(out, "annotations.json"))["annotations"]
        structure = load(os.path.join(out, "structure.json"))
        cq = load(os.path.join(out, "case-questions.json"))["questions"]

        # ---- PDF extraction truths -----------------------------------
        pdf_doc = next((d for d in structure["documents"]
                        if d["doc_id"] == "rtd-paper"), {})
        check("pdf pages parsed", pdf_doc.get("pages") == 2,
              str(pdf_doc.get("pages")))
        hl = [a for a in anns if a.get("kind") == "highlight"
              and a.get("doc_id") == "rtd-paper"]
        check("pdf highlight extracted with covered text",
              hl and "mean residence time increased" in hl[0]["quote"]
              and hl[0].get("color") == "#FFFF00"
              and hl[0].get("page") == 1,
              str(hl[:1]))
        margin = [a for a in anns if a.get("kind") == "margin_note"
                  and a.get("doc_id") == "rtd-paper"
                  and "calibration" in (a.get("comment") or "")]
        check("pdf margin note extracted", bool(margin), str(margin[:1]))
        scanned = [a for a in anns if a.get("doc_id") == "rtd-paper"
                   and a.get("page") == 2]
        check("scanned annotation recorded unverified",
              scanned and scanned[0]["anchor_status"] == "unverified",
              str(scanned[:1]))

        # ---- DOCX / HTML truths --------------------------------------
        docx_ann = [a for a in anns if a.get("doc_id") == "flow-notes"]
        check("docx comment covered text extracted",
              docx_ann and "yield rose to 71%" in docx_ann[0]["quote"],
              str(docx_ann[:1]))
        clip_ann = [a for a in anns if a.get("doc_id") == "clip"
                    and a.get("kind") == "highlight"]
        check("html mark + export highlights merged",
              len(clip_ann) >= 2, str(len(clip_ann)))

        # ---- anchor correction ---------------------------------------
        corrected = [a for a in anns
                     if "re-anchored" in (a.get("anchor_correction")
                                          or "")]
        check("drifted quote re-anchored",
              corrected and "18%" in corrected[0]["quote"],
              str(corrected[:1]))
        skips = {s["annotation_id"] for s in notes["annotation_skips"]}
        unfindable = [a for a in anns
                      if "quantum yield" in (a.get("quote") or "")]
        check("unfindable quote skipped with reason",
              unfindable and unfindable[0]["annotation_id"] in skips,
              str(unfindable[:1]))
        check("gain evidence counts corrections",
              res["evidence"]["gain_evidence"]
              ["anchor_corrections_applied"] >= 1)

        # ---- cards ----------------------------------------------------
        concept = [n for n in notes["notes"]
                   if n.get("card_kind") == "concept"]
        terms = {(n["card"].get("term") or "") for n in concept}
        check("concept cards drafted (RTD + fouling/maldistribution)",
              "RTD" in terms and len(terms) >= 2, str(terms))
        method = [n for n in notes["notes"]
                  if n.get("card_kind") == "method"]
        check("method card with >=2 steps",
              method and len(method[0]["card"]["steps"]) >= 2,
              str(method[0]["card"] if method else None))
        graded = [q for q in notes["questions"]
                  if q.get("grade") == "needs_lookup"
                  and q.get("lookup_path")]
        check("reader doubts graded with lookup paths",
              len(graded) >= 2, str(len(graded)))

        # ---- coverage + contract --------------------------------------
        cov = res["knowledge_structure"]["coverage"]
        check("annotation coverage reconciled",
              cov["annotations_covered"] + len(
                  [s for s in notes["annotation_skips"]]) >=
              cov["annotations_total"],
              f"{cov['annotations_covered']}/{cov['annotations_total']}")
        check("section coverage present, no uncovered errors",
              "section_coverage" in cov and
              not [e for e in res["evidence"]["validation"]["errors"]
                   if e["code"] == "section_uncovered"])
        check("two-level contract fill (version/retrieval/批注汇总）",
              isinstance(res.get("version_and_alias_relations"),
                         dict) and
              isinstance(res.get("retrieval_recall_test"), dict) and
              isinstance(res.get("批注汇总"), dict) and
              res["批注汇总"]["total"] == len(anns))
        check("mystery field honestly unfilled",
              res["unfilled_contract_fields"] == ["mystery_field"]
              and res["status"] == "部分完成")
        check("corrupt pdf failure recorded, not fatal",
              any("broken.pdf" in f for f in
                  res["evidence"]["extraction"]["failures"]) and
              os.path.exists(os.path.join(out, "digest.md")))

        # ---- case questions -------------------------------------------
        by_qid = {q["qid"]: q for q in cq}
        check("cq RTD answered with citations",
              by_qid["cq001"]["status"] == "answered" and
              by_qid["cq001"]["citations"], str(by_qid["cq001"]))
        check("cq baffle answered",
              by_qid["cq002"]["status"] in ("answered", "partial")
              and by_qid["cq002"]["citations"],
              str(by_qid["cq002"]["status"]))
        check("cq deactivation unanswerable",
              by_qid["cq003"]["status"] == "unanswerable")

        # ---- determinism ----------------------------------------------
        work2 = os.path.join(tmp, "work2")
        out2 = os.path.join(tmp, "out2")
        run([BUILD, "run-case", "--input-dir", lib, "--work", work2,
             "--out-dir", out2, "--case", case_path])
        same = all(open(os.path.join(out, n), "rb").read() ==
                   open(os.path.join(out2, n), "rb").read()
                   for n in ["result.json", "index.json", "notes.md",
                             "digest.md", "structure.json"])
        check("determinism byte-identical", same)

        # ---- lazy path on the bundled sample ---------------------------
        work3 = os.path.join(tmp, "work3")
        out3 = os.path.join(tmp, "out3")
        rc, so, _ = run([BUILD, "run-case", "--input-dir",
                         os.path.join(ROOT, "sample", "input"),
                         "--work", work3, "--out-dir", out3,
                         "--case", os.path.join(ROOT, "sample",
                                                "case-clean.json")])
        res3 = load(os.path.join(out3, "result.json"))
        check("sample run-case success + verify PASS",
              rc == 0 and res3["status"] == "成功" and
              "verify=PASS" in so, so)
        vc = load(os.path.join(out3, "structure.json"))[
            "version_conflicts"]
        check("sample version conflict detected (63.1 -> 63.4)",
              vc and "63.4%" in vc[0]["quotes"][1], str(vc[:1]))

        failed = [r for r in RESULTS if not r[1]]
        print(f"\n{len(RESULTS) - len(failed)}/{len(RESULTS)} passed")
        return 1 if failed else 0
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
