#!/usr/bin/env python3
"""v4 truth suite for kb_qa.py. Run: python3 sample/selftest_v4.py

Plants a synthetic knowledge base with known answers and traps:
an explicit correction adjudicating a numeric conflict, a
non-numeric status conflict, a topical-but-valueless trap passage
(centrifuge budget), an alias question, a recovered scan supplied
as an input, an absence statement for a p-value, a
completeness-sensitive list question with an unreadable file, and
DOCX-table / XLSX evidence with locators. Asserts slot-aware
settling, adjudication, auto-applied operations, baseline
comparison, grounded follow-ups, contract filling, determinism.
"""
import json
import os
import subprocess
import sys
import tempfile
import zipfile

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
    print(f"{'PASS' if cond else 'FAIL'} {name}"
          + (f" — {detail}" if detail else ""))


def load(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


def make_docx(path):
    doc = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/'
        'wordprocessingml/2006/main"><w:body>'
        '<w:p><w:r><w:t>Storage parameters.</w:t></w:r></w:p>'
        '<w:tbl><w:tr>'
        '<w:tc><w:p><w:r><w:t>Storage duration</w:t></w:r></w:p></w:tc>'
        '<w:tc><w:p><w:r><w:t>14 days</w:t></w:r></w:p></w:tc>'
        '</w:tr></w:tbl>'
        '</w:body></w:document>')
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("word/document.xml", doc)


def make_xlsx(path):
    wb = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<workbook xmlns="http://schemas.openxmlformats.org/'
        'spreadsheetml/2006/main"><sheets>'
        '<sheet name="Volumes" sheetId="1" r:id="rId1" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/'
        '2006/relationships"/></sheets></workbook>')
    sheet = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/'
        'spreadsheetml/2006/main"><sheetData>'
        '<row r="1"><c r="A1" t="inlineStr"><is><t>Parameter</t></is></c>'
        '<c r="B1" t="inlineStr"><is><t>Value</t></is></c></row>'
        '<row r="2"><c r="A2" t="inlineStr"><is><t>Sample volume</t></is></c>'
        '<c r="B2" t="inlineStr"><is><t>200 microlitres</t></is></c></row>'
        '</sheetData></worksheet>')
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("xl/workbook.xml", wb)
        z.writestr("xl/worksheets/sheet1.xml", sheet)


TASK = """# Knowledge-base QA task

Answer each question from the corpus with citations.

## Questions

1. What incubation temperature was actually performed?
2. What is the assay status?
3. Which centrifuge model was used, and what was the rotor speed?
4. What temperature does the current protocol specify?
5. What is the storage temperature?
6. What was the p-value for the site comparison?
7. List all incubation temperatures reported in the knowledge base.
8. What is the storage duration?
9. What is the sample volume?

## Operations

Recover the scanned report text and rebuild the index.
"""

CASE = {
    "case_id": "SAMPLE-KBQA-V4",
    "task": "Answer the questions from the knowledge base.",
    "output_contract": {
        "result_fields": [
            "直接答案", "追问建议", "基线对比", "来源清单", "变更记录",
            "方面覆盖", "journal_submission_id",
        ],
    },
}

MANIFEST = {
    "documents": {
        "protocol_v1.txt": {
            "provenance": "lab shared drive",
            "version_note": "superseded by v2",
            "date": "2026-10-15",
        },
        "protocol_v2.txt": {
            "provenance": "lab shared drive",
            "version_note": "current version; supersedes v1",
            "aliases": ["current protocol"],
            "date": "2026-11-02",
        },
        "results_memo.txt": {"provenance": "field team memo"},
        "scanned_report.pdf": {
            "provenance": "scanned lab report; paper original in cabinet 3",
        },
        "broken_scan.pdf": {
            "provenance": "scanned appendix; paper original lost",
        },
    }
}


def build_input(tmp):
    inp = os.path.join(tmp, "input")
    write(os.path.join(inp, "case.json"),
          json.dumps(CASE, ensure_ascii=False))
    write(os.path.join(inp, "task.md"), TASK)
    write(os.path.join(inp, "manifest.json"),
          json.dumps(MANIFEST, ensure_ascii=False))
    corpus = os.path.join(inp, "corpus")
    write(os.path.join(corpus, "protocol_v1.txt"),
          "Incubation protocol. Samples are incubated at 25 degrees "
          "Celsius for 24 hours. The planned sample size is 100 "
          "samples.\n")
    write(os.path.join(corpus, "protocol_v2.txt"),
          "Incubation protocol. Samples are incubated at 30 degrees "
          "Celsius for 24 hours. The planned sample size is 120 "
          "samples. Revision note: protocol v2 supersedes v1.\n")
    write(os.path.join(corpus, "results_memo.txt"),
          "Results memo. The incubation was performed at 28 degrees "
          "Celsius. A total of 118 samples were processed. No "
          "p-values are available yet; statistical testing is "
          "pending. The assay status is completed.\n")
    write(os.path.join(corpus, "correction_notice.txt"),
          "Correction notice. The incubation temperature in the "
          "results memo was misstated; the corrected incubation "
          "temperature is 30 degrees Celsius.\n")
    write(os.path.join(corpus, "lab_note.txt"),
          "Lab note. The assay status is pending review.\n")
    write(os.path.join(corpus, "budget_note.txt"),
          "Budget note. Centrifuge maintenance is budgeted at 4000 "
          "USD. The centrifuge rotor speed was discussed in the "
          "meeting.\n")
    write(os.path.join(corpus, "scanned_report.pdf"),
          "%PDF-1.4\n% stub scan, no text layer\n")
    write(os.path.join(corpus, "broken_scan.pdf"),
          "%PDF-1.4\n% stub scan, no text layer\n")
    make_docx(os.path.join(corpus, "storage_table.docx"))
    make_xlsx(os.path.join(corpus, "volumes.xlsx"))
    write(os.path.join(inp, "recovered", "scanned_report.txt"),
          "Recovered scan text. The storage temperature is 4 "
          "degrees Celsius.\n")
    return inp


def main():
    tmp = tempfile.mkdtemp(prefix="kbqa-v4-")
    inp = build_input(tmp)
    work = os.path.join(tmp, "work")
    out = os.path.join(tmp, "out")
    rc, so, se = run("run-case", "--case", os.path.join(inp, "case.json"),
                     "--task", os.path.join(inp, "task.md"),
                     "--input-dir", inp, "--out-dir", out,
                     "--work-dir", work)
    check("T1 run-case rc0 (verify PASS)", rc == 0, se[-500:] or so[-500:])
    check("T1 SELF_CHECK PASS printed", "SELF_CHECK: PASS" in so)
    answers = load(os.path.join(work, "answers.json"))
    by_id = {q["question_id"]: q for q in answers["questions"]}
    check("T1 questions discovered = 9", len(by_id) == 9,
          f"{len(by_id)}")
    expected = {
        "Q1": "answered",            # correction adjudicates 28 -> 30
        "Q2": "conflicting_evidence",  # completed vs pending review
        "Q3": "not_in_kb",           # topical trap, no model/speed
        "Q4": "answered",            # alias -> protocol v2, 30
        "Q5": "answered",            # recovered scan, 4 degrees
        "Q6": "not_in_kb",           # absence statement
        "Q7": "partially_answered",  # list + unreadable downgrade
        "Q8": "answered",            # DOCX table, 14 days
        "Q9": "answered",            # XLSX, 200 microlitres
    }
    verdicts = {qid: by_id[qid]["verdict"] for qid in expected}
    check("T1 draft verdicts match truth set", verdicts == expected,
          f"{verdicts}")
    q1 = by_id["Q1"]
    governing = [c for c in q1["claims"] if c.get("governing")]
    check("T2 Q1 correction adjudicated, governing value 30",
          governing and governing[0].get("answer_value") == "30"
          and "correction" in q1.get("adjudication", "").lower(),
          f"{[c.get('answer_value') for c in governing]} "
          f"{q1.get('adjudication', '')[:120]}")
    check("T2 Q1 direct answer carries 30 with claim mapping",
          "30" in q1.get("direct_answer", "")
          and bool(q1.get("answer_sentences"))
          and all(s.get("claim_ids") for s in q1["answer_sentences"]))
    q2 = by_id["Q2"]
    sides = {c.get("conflict_side") for c in q2["claims"]
             if c.get("conflict_side") is not None}
    check("T3 Q2 status conflict presents both sides",
          len(sides) >= 2
          and q2.get("aspect_results", [{}])[0].get("status")
          == "conflicting",
          f"sides={sides}")
    q3 = by_id["Q3"]
    check("T4 Q3 topical trap not settled (no value in budget note)",
          q3["verdict"] == "not_in_kb"
          and all(a["status"] != "settled"
                  for a in q3["aspect_results"])
          and bool(q3["retrieval"].get("nearest_evidence")),
          f"{[a['status'] for a in q3['aspect_results']]}")
    q4 = by_id["Q4"]
    check("T5 Q4 alias resolves to protocol v2 value 30",
          any(c.get("answer_value") == "30" for c in q4["claims"])
          and not any(c.get("answer_value") == "25"
                      and c.get("governing") for c in q4["claims"]))
    index = load(os.path.join(work, "index.json"))
    ops = index.get("recovery_operations", [])
    check("T6 recovered scan auto-applied with operation record",
          any(o.get("action") == "text_recovered"
              and "scanned_report" in o.get("doc_id", "") for o in ops)
          and any(o.get("action") == "index_rebuilt" for o in ops),
          f"{[o.get('action') for o in ops]}")
    q5 = by_id["Q5"]
    check("T6 Q5 answered from recovered text (4 degrees)",
          any(c.get("answer_value") == "4" for c in q5["claims"]))
    q6 = by_id["Q6"]
    check("T7 Q6 absence statement -> not_in_kb, no 0.05-style settle",
          q6["verdict"] == "not_in_kb"
          and q6["aspect_results"][0]["status"] == "absent")
    q7 = by_id["Q7"]
    check("T8 Q7 list downgraded by unreadable broken_scan",
          q7["verdict"] == "partially_answered"
          and "broken_scan" in q7.get("gap", ""),
          q7.get("gap", "")[:160])
    q8 = by_id["Q8"]
    loc8 = [cite.get("locator") or {} for c in q8["claims"]
            for cite in c.get("citations", [])]
    check("T9 Q8 DOCX table citation carries table/row locator",
          any("table" in loc for loc in loc8), f"{loc8}")
    q9 = by_id["Q9"]
    loc9 = [cite.get("locator") or {} for c in q9["claims"]
            for cite in c.get("citations", [])]
    check("T9 Q9 XLSX citation carries sheet/row locator",
          any("sheet" in loc for loc in loc9), f"{loc9}")
    check("T10 every claim citation carries a locator",
          all(cite.get("locator") for q in by_id.values()
              for c in q["claims"] for cite in c.get("citations", [])))
    follow = [f for q in by_id.values()
              for f in q.get("follow_up_suggestions", [])]
    check("T11 follow-ups grounded (evidence + expected document)",
          bool(follow) and all(f.get("evidence") and
                               f.get("expected_settling_document")
                               for f in follow),
          f"{len(follow)} follow-ups")
    result = load(os.path.join(out, "result.json"))
    fields = result
    check("T12 contract fields filled incl. Chinese names",
          all(fields.get(k) is not None for k in (
              "直接答案", "追问建议", "基线对比", "来源清单", "变更记录",
              "方面覆盖")),
          f"{list(fields)}")
    check("T12 only journal_submission_id unfilled",
          result.get("unfilled_contract_fields")
          == ["journal_submission_id"]
          and result.get("status") in ("partial", "部分完成"))
    base = load(os.path.join(out, "baseline-comparison.json"))
    agg = base.get("aggregate", {})
    check("T13 baseline worse than full (false-answered / errors)",
          agg.get("baseline_false_answered", 0) >= 1
          and agg.get("full_version_errors", 1) == 0
          and agg.get("full_absence_handled", 0) >= 2,
          f"{agg}")
    # Determinism: rerun into a second output dir.
    out2 = os.path.join(tmp, "out2")
    work2 = os.path.join(tmp, "work2")
    rc2, so2, se2 = run("run-case", "--case",
                        os.path.join(inp, "case.json"),
                        "--task", os.path.join(inp, "task.md"),
                        "--input-dir", inp, "--out-dir", out2,
                        "--work-dir", work2)
    same = rc2 == 0 and open(os.path.join(work, "answers.json"),
                             "rb").read() == open(
                                 os.path.join(work2, "answers.json"),
                                 "rb").read()
    check("T14 rerun deterministic (answers byte-identical)", same,
          se2[-300:])
    # Platform layout: run from a foreign cwd with relative paths.
    out3 = os.path.join(tmp, "out3")
    work3 = os.path.join(tmp, "work3")
    rc3, so3, se3 = run("run-case", "--case", "input/case.json",
                        "--task", "input/task.md",
                        "--input-dir", "input", "--out-dir", out3,
                        "--work-dir", work3, cwd=tmp)
    check("T15 platform-layout run-case PASS from foreign cwd",
          rc3 == 0 and "SELF_CHECK: PASS" in so3, se3[-300:])
    print(f"\n{len(PASS)}/{len(PASS) + len(FAIL)} passed")
    if FAIL:
        print("FAILED:", FAIL)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
