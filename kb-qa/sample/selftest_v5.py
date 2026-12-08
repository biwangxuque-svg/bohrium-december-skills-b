#!/usr/bin/env python3
"""v5 truth suite for kb_qa.py. Run: python3 sample/selftest_v5.py

Regression suite for the v5 defect fixes, each planted with a
known truth: PDF content-stream variants (multi-element TJ
arrays, word-split TJ, odd-length hex strings, ToUnicode CMap
array-form bfrange, ASCII85+Flate streams), short CJK sentences,
>=3-char CJK concept forms, polarity scoping (无菌 / 未达到 /
was-not / no-contamination), status word order (not available /
unavailable / incomplete), bare-number false settles (year and
table numbers), multi-value direct answers, 分别 aspect splitting,
heading-context values, XLSX header labelling, storage-vs-
incubation conflict separation, searchable-latest fallback when
the newest version is unreadable, camelCase/Chinese contract
fields, version filename forms, and thousands separators.

PDF fixtures are generated in a temp directory at runtime; the
package itself ships no PDF files.
"""
import base64
import json
import os
import subprocess
import sys
import tempfile
import zipfile
import zlib

HERE = os.path.dirname(os.path.abspath(__file__))
PKG = os.path.dirname(HERE)
TOOL = os.path.join(PKG, "kb_qa.py")
sys.path.insert(0, PKG)
import kb_qa as K  # noqa: E402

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


# ---------------------------------------------------------- unit: PDF

def unit_pdf():
    text = K._extract_pdf_content_text(
        b"BT [(Sam) -20 (ple) -20 ( size) -20 ( is) -20 ( 150) "
        b"-20 ( samples)] TJ ET", {})
    check("U1 TJ multi-element keeps early literals",
          text == "Sample size is 150 samples", repr(text))
    text = K._extract_pdf_content_text(
        b"BT [(Hel) 20 (lo) 20 ( world)] TJ ET", {})
    check("U2 TJ word split rejoins", text == "Hello world",
          repr(text))
    text = K._extract_pdf_content_text(b"BT <48656C6C6F2> Tj ET", {})
    check("U3 odd-length hex string padded, not dropped",
          text.startswith("Hello"), repr(text))
    cmap_stream = (
        b"1 begincmap\n2 beginbfrange\n"
        b"<0001> <0003> [<0041> <0042> <0043>]\n"
        b"<0010> <0011> <4E2D>\nendbfrange\n"
        b"1 beginbfchar\n<0005> <005A>\nendbfchar\nendcmap")
    comp = zlib.compress(cmap_stream)
    pdf = (b"%PDF-1.4\n5 0 obj\n<< /Length " + str(len(comp)).encode()
           + b" /Filter /FlateDecode >>\nstream\n" + comp
           + b"\nendstream\nendobj\n%%EOF")
    cmap = K._parse_pdf_cmaps(pdf)
    check("U4 CMap array-form bfrange parsed",
          cmap.get(b"\x00\x01") == "A" and cmap.get(b"\x00\x02") == "B"
          and cmap.get(b"\x00\x03") == "C", repr(cmap))
    check("U5 CMap bfchar not cross-matched with range lines",
          cmap.get(b"\x00\x05") == "Z"
          and cmap.get(b"\x00\x10") == "中", repr(cmap))
    inner = zlib.compress(b"BT (Sample size is 150 samples) Tj ET")
    a85 = base64.a85encode(inner, adobe=True)
    pdf = (b"%PDF-1.4\n3 0 obj\n<< /Length " + str(len(a85)).encode()
           + b" /Filter [/ASCII85Decode /FlateDecode] >>\nstream\n"
           + a85 + b"\nendstream\nendobj\n%%EOF")
    segs = K.extract_pdf_segments(pdf)
    check("U6 ASCII85+Flate stream decoded",
          bool(segs) and "150" in segs[0]["text"], repr(segs))


# ------------------------------------------- unit: retrieval semantics

def _score(sent, aspect_text, slot):
    aspect = {"aspect_id": "A1", "aspect": aspect_text, "slot": slot}
    plan = K.plan_question(aspect_text + "？")
    return K.score_sentence_for_aspect(sent, aspect, plan, {})


def unit_retrieval():
    sents = K.split_sentences("产率提高了。温度为30°C。样本量为150例。")
    check("U7 short CJK sentences kept",
          "产率提高了。" in sents and "温度为30°C。" in sents,
          repr(sents))
    scored = _score("两组差异具有统计显著性。", "统计显著性如何",
                    "general_fact")
    check("U8 >=3-char CJK concept form matches by substring",
          "统计显著" in scored["matched_concepts"],
          f"{scored['matched_concepts']}")
    scored = _score("样本在无菌条件下孵育，孵育温度为30°C。",
                    "孵育温度是多少", "numeric_value")
    check("U9 无菌 does not negate the temperature value",
          scored["settling"] and scored["polarity"] == "affirmed",
          f"{scored['polarity']} {scored['why_not_settle']}")
    scored = _score("孵育温度未达到30°C。", "孵育温度是多少",
                    "numeric_value")
    check("U10 未达到 negates the value (no false settle)",
          not scored["settling"] and scored["polarity"] == "negated",
          f"{scored['polarity']}")
    scored = _score("The temperature was not 30 degrees Celsius.",
                    "孵育温度是多少", "numeric_value")
    check("U11 'was not 30' negates the value",
          not scored["settling"] and scored["polarity"] == "negated",
          f"{scored['polarity']}")
    scored = _score(
        "Incubation at 30 degrees Celsius showed no contamination.",
        "孵育温度是多少", "numeric_value")
    check("U12 'no contamination' does not negate 30 degrees",
          scored["settling"] and scored["polarity"] == "affirmed",
          f"{scored['polarity']} {scored['why_not_settle']}")
    scored = _score("孵育温度为30°C，未见污染。", "孵育温度是多少",
                    "numeric_value")
    check("U13 negation in another segment does not block",
          scored["settling"], f"{scored['polarity']}")
    for sent, want in (
            ("The dataset is not available for reuse.", "unavailable"),
            ("The dataset is unavailable.", "unavailable"),
            ("The record is incomplete.", "incomplete")):
        vals = K.extract_answer_values(sent, "boolean_status")
        check(f"U14 status '{want}' read correctly",
              bool(vals) and vals[0]["value"] == want, repr(vals))
    scored = _score("2026年样本量统计见表3。", "样本量是多少",
                    "numeric_value")
    check("U15 year/table numbers do not settle a numeric slot",
          not scored["settling"] and not scored["answer_values"],
          f"{scored['answer_values']}")
    scored = _score("样本量为150例，孵育温度为30°C。", "孵育温度是多少",
                    "numeric_value")
    check("U16 direct answer takes the asked quantity (30, not 150)",
          scored["settling"] and scored["answer_values"]
          and scored["answer_values"][0]["value"] == "30",
          f"{scored['answer_values']}")
    text = "样本量为150例。孵育温度为30°C，实际测得28°C。"
    snip = K.sentence_around(text, text.find("150"), text.find("150") + 3)
    check("U17 fact snippet stops at the CJK full stop",
          "30" not in snip and "150" in snip, repr(snip))
    facts = [(m.group("num"), m.group("unit"))
             for m in K.FACT_RE.finditer("共纳入1,500例样本，孵育30 min，观察3 months。")]
    check("U18 thousands separator and minute/month units",
          ("1,500", "例") in facts and ("30", "min") in facts
          and ("3", "months") in facts, repr(facts))
    check("U19 claim_numbers normalizes thousands separators",
          K.claim_numbers("1500 samples")
          == K.claim_numbers("1,500 samples") == {"1500"})
    check("U20 detect_slot word boundaries",
          K.detect_slot("Which candidate was selected?") != "date_time"
          and K.detect_slot("What sometimes happens to samples?")
          != "date_time",
          f"{K.detect_slot('Which candidate was selected?')}/"
          f"{K.detect_slot('What sometimes happens to samples?')}")
    aspects = K.split_aspects("样本量和孵育温度分别是多少？")
    check("U21 分别 question splits into two aspects",
          len(aspects) == 2, repr(aspects))
    aspects = K.split_aspects("根据现行协议，样本量是多少？")
    check("U22 context fragment merges into its aspect",
          len(aspects) == 1 and "样本量" in aspects[0], repr(aspects))
    for stem, want in (("协议v2", (2,)), ("协议第2版", (2,)),
                       ("protocol_v2_final", (2,)),
                       ("protocol_v2", (2,))):
        _base, ver, _cp = K.parse_version(stem)
        check(f"U23 version filename '{stem}'", ver == want,
              f"ver={ver}")
    vals = K.extract_answer_values("离心机站点名称为北京站。",
                                   "entity_name", context="站点名称")
    check("U24 CJK entity name captured",
          bool(vals) and vals[0]["value"] == "北京站", repr(vals))


def unit_xlsx_and_conflicts(tmp):
    buf_path = os.path.join(tmp, "params.xlsx")
    wb = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
          '<workbook xmlns="http://schemas.openxmlformats.org/'
          'spreadsheetml/2006/main"><sheets>'
          '<sheet name="S" sheetId="1"/></sheets></workbook>')
    sheet = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
             '<worksheet xmlns="http://schemas.openxmlformats.org/'
             'spreadsheetml/2006/main"><sheetData>'
             '<row r="1"><c r="A1" t="inlineStr"><is><t>样本量</t></is></c>'
             '<c r="B1" t="inlineStr"><is><t>孵育温度</t></is></c></row>'
             '<row r="2"><c r="A2"><v>150</v></c><c r="B2"><v>30</v></c></row>'
             '</sheetData></worksheet>')
    with zipfile.ZipFile(buf_path, "w") as z:
        z.writestr("xl/workbook.xml", wb)
        z.writestr("xl/worksheets/sheet1.xml", sheet)
    with open(buf_path, "rb") as f:
        segs, _ = K.extract_xlsx_segments(f.read())
    scored = _score(segs[1]["text"], "样本量是多少", "numeric_value") \
        if len(segs) > 1 else {"settling": False}
    check("U25 XLSX data row labelled with headers and settles",
          len(segs) > 1 and "样本量=150" in segs[1]["text"]
          and scored["settling"], repr(segs))
    corpus = os.path.join(tmp, "conflict_corpus")
    write(os.path.join(corpus, "storage.txt"),
          "Storage note. Samples are stored at 4 degrees Celsius. "
          "The storage temperature is 4 degrees Celsius.\n")
    write(os.path.join(corpus, "protocol_v1.txt"),
          "Protocol. Incubation at 25 degrees Celsius.\n")
    write(os.path.join(corpus, "protocol_v2.txt"),
          "Protocol. Samples are incubated at 30 degrees Celsius.\n")
    index = K.build_index(corpus, {})
    conf = K.find_conflicts(index)
    temp = [c for c in conf["conflict_candidates"]
            if "celsius" in c["quantity_key"]]
    check("U26 storage 4 not merged into incubation conflict",
          any(set(c["distinct_values"]) == {"25", "30"} for c in temp)
          and not any("4" in c["distinct_values"] for c in temp),
          repr([(c["quantity_key"], c["distinct_values"])
                for c in temp]))


# --------------------------------------------------- run-case truth set

TASK = """# Knowledge-base QA task

Answer each question from the corpus with citations.

## Questions

1. 孵育温度是多少？
2. 样本量是多少？
3. 样本量和孵育温度分别是多少？
4. What is the dataset status?
5. What is the assay status?
6. 离心机站点名称是什么？
7. 储存温度是多少？
8. 两组差异是否具有统计显著性？
"""

CASE = {
    "case_id": "SAMPLE-KBQA-V5",
    "task": "Answer the questions from the knowledge base.",
    "output_contract": {
        "result_fields": [
            "directAnswers", "哈希", "权限", "置信度", "召回策略",
            "证据定位", "文件类型", "知识结构", "无权限记录",
            "journal_submission_id",
        ],
    },
}


def build_input(tmp):
    inp = os.path.join(tmp, "input")
    write(os.path.join(inp, "case.json"),
          json.dumps(CASE, ensure_ascii=False))
    write(os.path.join(inp, "task.md"), TASK)
    corpus = os.path.join(inp, "corpus")
    # v1 readable, v2 an unreadable scan stub: retrieval must fall
    # back to v1 and name v2 as a coverage limitation.
    write(os.path.join(corpus, "协议v1.txt"),
          "孵育协议。样本在无菌条件下孵育，孵育温度为25°C。"
          "孵育时长为24小时。\n")
    write(os.path.join(corpus, "协议v2.pdf"),
          "%PDF-1.4\n% stub scan, no text layer\n")
    write(os.path.join(corpus, "params.md"),
          "# 实验参数\n\n## 样本量\n\n150例。\n\n## 储存温度\n\n4°C。\n\n"
          "## 备注\n\n产率提高了。\n")
    write(os.path.join(corpus, "results.txt"),
          "Results. 共纳入150例样本。两组差异具有统计显著性。"
          "离心机站点名称为北京站。The dataset status is not "
          "available. The assay status is incomplete.\n")
    return inp


def main():
    unit_pdf()
    unit_retrieval()
    tmp = tempfile.mkdtemp(prefix="kbqa-v5-")
    unit_xlsx_and_conflicts(tmp)
    inp = build_input(tmp)
    work = os.path.join(tmp, "work")
    out = os.path.join(tmp, "out")
    rc, so, se = run("run-case", "--case", os.path.join(inp, "case.json"),
                     "--task", os.path.join(inp, "task.md"),
                     "--input-dir", inp, "--out-dir", out,
                     "--work-dir", work)
    check("T1 run-case rc0 (verify PASS)", rc == 0,
          se[-500:] or so[-500:])
    check("T1 SELF_CHECK PASS printed", "SELF_CHECK: PASS" in so)
    answers = load(os.path.join(work, "answers.json"))
    by_id = {q["question_id"]: q for q in answers["questions"]}
    check("T1 questions discovered = 8", len(by_id) == 8,
          f"{len(by_id)}")
    expected = {
        "Q1": "partially_answered",  # v1 fallback, v2 unreadable
        "Q2": "answered",            # heading-context 150例
        "Q3": "partially_answered",  # both aspects settled, v2 gap
        "Q4": "answered",            # not available -> unavailable
        "Q5": "answered",            # incomplete
        "Q6": "answered",            # 北京站
        "Q7": "answered",            # heading-context 4°C
        "Q8": "not_in_kb",           # assertion without a slot value
    }
    verdicts = {qid: by_id[qid]["verdict"] for qid in expected}
    check("T1 draft verdicts match truth set", verdicts == expected,
          f"{verdicts}")
    q1 = by_id["Q1"]
    check("T2 Q1 falls back to readable v1 (25) and names v2 gap",
          "25" in q1.get("direct_answer", "")
          and "v2.pdf" in q1.get("gap", ""),
          f"{q1.get('direct_answer')} | {q1.get('gap')}")
    q2 = by_id["Q2"]
    check("T3 Q2 heading-context value settles (150)",
          "150" in q2.get("direct_answer", ""),
          q2.get("direct_answer", ""))
    q3 = by_id["Q3"]
    check("T4 Q3 分别 question carries two settled aspects",
          len(q3.get("aspect_results", [])) == 2
          and all(a["status"] == "settled"
                  for a in q3["aspect_results"]),
          repr([(a["aspect"], a["status"])
                for a in q3.get("aspect_results", [])]))
    check("T5 Q4/Q5 status values read correctly",
          "unavailable" in by_id["Q4"].get("direct_answer", "")
          and "incomplete" in by_id["Q5"].get("direct_answer", ""),
          f"{by_id['Q4'].get('direct_answer')} | "
          f"{by_id['Q5'].get('direct_answer')}")
    check("T6 Q6 CJK entity answer",
          "北京站" in by_id["Q6"].get("direct_answer", ""),
          by_id["Q6"].get("direct_answer", ""))
    q8 = by_id["Q8"]
    ev_sents = q8.get("retrieval", {}).get("evidence_sentences", [])
    check("T7 Q8 not_in_kb but 统计显著 concept now matches",
          q8["verdict"] == "not_in_kb" and any(
              "统计显著" in es.get("matched_concepts", [])
              for es in ev_sents),
          repr([es.get("matched_concepts") for es in ev_sents]))
    result = load(os.path.join(out, "result.json"))
    check("T8 contract: only journal_submission_id unfilled",
          result.get("unfilled_contract_fields")
          == ["journal_submission_id"],
          repr(result.get("unfilled_contract_fields")))
    check("T9 camelCase + Chinese contract fields carry content",
          bool(result.get("directAnswers"))
          and bool(result.get("置信度"))
          and bool(result.get("知识结构"))
          and bool(result.get("证据定位")),
          "")
    # Determinism: rerun into a second output dir.
    out2 = os.path.join(tmp, "out2")
    work2 = os.path.join(tmp, "work2")
    rc2, _so2, _se2 = run(
        "run-case", "--case", os.path.join(inp, "case.json"),
        "--task", os.path.join(inp, "task.md"),
        "--input-dir", inp, "--out-dir", out2, "--work-dir", work2)
    with open(os.path.join(work, "answers.json"), "rb") as f:
        a1 = f.read()
    with open(os.path.join(work2, "answers.json"), "rb") as f:
        a2 = f.read()
    check("T10 rerun deterministic (answers byte-identical)",
          rc2 == 0 and a1 == a2)
    print(f"\n{len(PASS)}/{len(PASS) + len(FAIL)} passed")
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
