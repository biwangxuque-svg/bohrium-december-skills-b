#!/usr/bin/env python3
"""v5 truth test for notes_build.py. Constructed material only.

Builds a realistic Chinese research-library case in a temp dir —
a CID-font Chinese PDF (ToUnicode CMap, hex TJ strings, indirect
annotation /Contents, nested-parenthesis comment, the same
sentence highlighted on two pages), a GBK-encoded text paper
(split-line DOI, Chinese author/date lines, short claim
sentences), a BibTeX sidecar, a Zotero-style JSON export with a
UTF-8 BOM, a GBK CSV export with Chinese headers, a TSV export,
a page-marked Markdown annotation export, an HTML clip with a
mark nested in a paragraph, a DOCX with overlapping comments,
an administrative alias note in a file not named "version",
empty/corrupt files, and a broken symlink — then runs
`run-case` and asserts the v5 defect fixes hold end to end.
A long two-version document checks runtime stays bounded.

Usage: python3 sample/selftest_v5.py   (from the package root)
Exit 0 = all assertions pass.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import zipfile
import zlib

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BUILD = os.path.join(ROOT, "notes_build.py")
RESULTS = []


def check(name, cond, detail=""):
    RESULTS.append((name, bool(cond), detail))
    print(f"{'PASS' if cond else 'FAIL'}  {name}  {detail}")


def run(args):
    r = subprocess.run([sys.executable] + args, capture_output=True,
                       text=True)
    return r.returncode, r.stdout.strip(), r.stderr.strip()


def load(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def write_pdf(path):
    lines1 = ["催化剂活性随温度变化的研究",
              "催化剂X的产率从41%提高到63%。",
              "当温度达到220℃时，平均产率达到63.4%。",
              "硫中毒会抑制催化剂活性。",
              "产率随温度升高而增加。"]
    lines2 = ["产率随温度升高而增加。",
              "本研究表明温度是影响产率的关键因素。"]
    chars = sorted(set("".join(lines1 + lines2)))
    code = {c: i + 1 for i, c in enumerate(chars)}

    def hx(s):
        return "".join("%04X" % code[c] for c in s)

    def content(lines):
        out = ""
        for i, ln in enumerate(lines):
            y = 720 - i * 20
            if i == 1:
                half = len(ln) // 2
                out += (f"BT /F1 11 Tf 1 0 0 1 72 {y} Tm "
                        f"[<{hx(ln[:half])}> -30 "
                        f"<{hx(ln[half:])}>] TJ ET\n")
            else:
                out += (f"BT /F1 11 Tf 1 0 0 1 72 {y} Tm "
                        f"<{hx(ln)}> Tj ET\n")
        return out

    bf = "\n".join(f"<{code[c]:04X}> <{ord(c):04X}>" for c in chars)
    cmap = ("/CIDInit /ProcSet findresource begin\n"
            "12 dict begin\nbegincmap\n"
            "/CIDSystemInfo << /Registry (Adobe) /Ordering (UCS) "
            "/Supplement 0 >> def\n/CMapName /Adobe-Identity-UCS def\n"
            "/CMapType 2 def\n1 begincodespacerange\n<0000> <FFFF>\n"
            f"endcodespacerange\n{len(chars)} beginbfchar\n{bf}\n"
            "endbfchar\nendcmap\n"
            "CMapName currentdict /CMap defineresource pop\n"
            "end\nend\n")
    comment = "需要复核温度条件？"
    comment_hex = "FEFF" + "".join("%04X" % ord(c) for c in comment)
    objs = {}

    def stream_obj(num, text):
        raw = zlib.compress(text.encode("latin-1"))
        objs[num] = (b"<< /Length %d /Filter /FlateDecode >>\nstream\n"
                     % len(raw) + raw + b"\nendstream")

    objs[1] = b"<< /Type /Catalog /Pages 2 0 R >>"
    objs[2] = b"<< /Type /Pages /Kids [3 0 R 4 0 R] /Count 2 >>"
    objs[3] = (b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
               b"/Contents 5 0 R /Annots [7 0 R 8 0 R 9 0 R 11 0 R] "
               b"/Resources << /Font << /F1 12 0 R >> >> >>")
    objs[4] = (b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
               b"/Contents 6 0 R /Annots [10 0 R] "
               b"/Resources << /Font << /F1 12 0 R >> >> >>")
    stream_obj(5, content(lines1))
    stream_obj(6, content(lines2))
    objs[7] = (b"<< /Type /Annot /Subtype /Highlight "
               b"/Rect [72 698 540 712] "
               b"/QuadPoints [72 712 540 712 72 698 540 698] /C [1 1 0] >>")
    objs[8] = (b"<< /Type /Annot /Subtype /Text /Rect [540 678 560 695] "
               b"/Contents 20 0 R /C [1 0.75 0.8] >>")
    objs[9] = (b"<< /Type /Annot /Subtype /Highlight "
               b"/Rect [72 638 540 652] "
               b"/QuadPoints [72 652 540 652 72 638 540 638] /C [1 1 0] >>")
    objs[10] = (b"<< /Type /Annot /Subtype /Highlight "
                b"/Rect [72 718 540 732] "
                b"/QuadPoints [72 732 540 732 72 718 540 718] /C [1 1 0] >>")
    objs[11] = (b"<< /Type /Annot /Subtype /FreeText "
                b"/Rect [400 600 560 620] "
                b"/Contents (check (fig 2) value) >>")
    objs[12] = (b"<< /Type /Font /Subtype /Type0 /BaseFont /SimSun "
                b"/Encoding /Identity-H /DescendantFonts [13 0 R] "
                b"/ToUnicode 14 0 R >>")
    objs[13] = (b"<< /Type /Font /Subtype /CIDFontType2 /BaseFont /SimSun "
                b"/CIDSystemInfo << /Registry (Adobe) /Ordering (Identity) "
                b"/Supplement 0 >> /FontDescriptor 15 0 R /DW 1000 >>")
    stream_obj(14, cmap)
    objs[15] = (b"<< /Type /FontDescriptor /FontName /SimSun /Flags 4 "
                b"/FontBBox [0 -200 1000 900] /Ascent 800 /Descent -200 "
                b"/CapHeight 700 /StemV 80 >>")
    objs[20] = ("<%s>" % comment_hex).encode("ascii")
    out = bytearray(b"%PDF-1.4\n")
    offsets = {}
    for num in sorted(objs):
        offsets[num] = len(out)
        out += b"%d 0 obj\n" % num + objs[num] + b"\nendobj\n"
    xref = len(out)
    n = max(objs) + 1
    out += b"xref\n0 %d\n" % n + b"0000000000 65535 f \n"
    for num in range(1, n):
        out += b"%010d 00000 n \n" % offsets.get(num, 0)
    out += (b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n"
            b"%%%%EOF\n" % (n, xref))
    with open(path, "wb") as f:
        f.write(bytes(out))


def make_docx(path):
    W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
    document = f"""<?xml version="1.0" encoding="UTF-8"?>
<w:document xmlns:w="{W}"><w:body>
<w:p><w:pPr><w:pStyle w:val="Heading1"/></w:pPr><w:r><w:t>Flow study</w:t></w:r></w:p>
<w:p><w:commentRangeStart w:id="0"/><w:r><w:t>Alpha segment yield rose. </w:t></w:r><w:commentRangeStart w:id="1"/><w:r><w:t>Beta segment at 71%. </w:t></w:r><w:commentRangeEnd w:id="0"/><w:r><w:t>Gamma segment done.</w:t></w:r><w:commentRangeEnd w:id="1"/></w:p>
</w:body></w:document>"""
    comments = f"""<?xml version="1.0" encoding="UTF-8"?>
<w:comments xmlns:w="{W}">
<w:comment w:id="0" w:author="Reader"><w:p><w:r><w:t>outer comment</w:t></w:r></w:p></w:comment>
<w:comment w:id="1" w:author="Reader"><w:p><w:r><w:t>inner comment</w:t></w:r></w:p></w:comment>
</w:comments>"""
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("word/document.xml", document)
        z.writestr("word/comments.xml", comments)


def build_input(d):
    os.makedirs(d, exist_ok=True)
    write_pdf(os.path.join(d, "paper-zh.pdf"))
    gbk_text = (
        "催化剂活性随温度变化的研究\n"
        "作者：张三，李四\n"
        "收稿日期：2023-11-02\n"
        "DOI: 10.1234/\n"
        "cat.2024.001\n"
        "摘要\n"
        "催化剂X的产率从41%提高到63%。当温度达到220℃时，平均产率达到63.4%。"
        "硫中毒会抑制催化剂活性。产率提高了。\n"
        "方法\n"
        "采用浸渍法制备催化剂X，通过气相色谱测量产率。\n"
        "结论\n"
        "本研究表明温度是影响产率的关键因素。==产率随温度升高而增加==\n")
    with open(os.path.join(d, "paper-gbk.txt"), "wb") as f:
        f.write(gbk_text.encode("gbk"))
    alias_text = (
        "催化剂活性随温度变化的研究\n"
        "摘要\n"
        "催化剂X的产率从41%提高到63%。当温度达到220℃时，平均产率达到58.2%。"
        "硫中毒会抑制催化剂活性。\n")
    with open(os.path.join(d, "alias-paper.txt"), "w",
              encoding="utf-8") as f:
        f.write(alias_text)
    with open(os.path.join(d, "整理说明.md"), "w", encoding="utf-8") as f:
        f.write("# 资料整理说明\n\nalias-paper 是 paper-gbk 的别名，同一文献。\n")
    with open(os.path.join(d, "paper-zh.bib"), "w", encoding="utf-8") as f:
        f.write("@article{zhang2024zh,\n"
                "  title = {催化剂活性随温度变化的研究},\n"
                "  author = {张三 and 李四},\n"
                "  year = {2024},\n"
                "  doi = {10.9999/zh.2024.7},\n"
                "  journal = {催化学报}\n}\n")
    zotero = [{"data": {"annotations": [
        {"annotationText": "催化剂X的产率从41%提高到63%",
         "annotationComment": "关键结论",
         "annotationPageLabel": "1",
         "annotationColor": "#ffd400",
         "annotationType": "highlight"}]}}]
    with open(os.path.join(d, "export-zotero.json"), "wb") as f:
        f.write(b"\xef\xbb\xbf" + json.dumps(
            zotero, ensure_ascii=False).encode("utf-8"))
    csv_text = ("原文,批注,页码,颜色,类型,文件\n"
                "硫中毒会抑制催化剂活性,毒化证据,1,#FF6666,highlight,paper-gbk.txt\n")
    with open(os.path.join(d, "export-cn.csv"), "wb") as f:
        f.write(csv_text.encode("gbk"))
    with open(os.path.join(d, "export.tsv"), "w", encoding="utf-8") as f:
        f.write("quote\tcomment\tpage\tfile\n"
                "温度是影响产率的关键因素\ttsv note\t1\tclip.html\n")
    with open(os.path.join(d, "clip.html"), "w", encoding="utf-8") as f:
        f.write("<html><body><h1>网页剪藏</h1>"
                "<p>研究显示<mark>产率从41%提高到63%</mark>，条件为220℃。</p>"
                "<blockquote>温度是影响产率的关键因素。</blockquote>"
                "</body></html>")
    with open(os.path.join(d, "notes-zotero.md"), "w",
              encoding="utf-8") as f:
        f.write("# paper-gbk 批注导出\n\n"
                "> \"采用浸渍法制备催化剂X\" (p. 2)\n"
                "方法细节，需要复核。\n\n"
                "> \"平均产率达到63.4%\" (p. 1)\n")
    make_docx(os.path.join(d, "flow.docx"))
    open(os.path.join(d, "empty.pdf"), "wb").close()
    open(os.path.join(d, "zero.txt"), "w").close()
    case = {
        "case_id": "sim-v5",
        "output_contract": {
            "knowledge_structure": {}, "annotations": {},
            "结构化笔记": {}, "批注汇总": {}, "元数据完整性": {},
            "版本关系": {}, "检索测试": {}, "锚点校正记录": {},
            "失败与恢复": {}, "mystery_field": {}},
        "questions": [
            "哪些文件是重复或别名？",
            "产率随温度如何变化？",
            "硫中毒有什么影响？",
            "哪些元数据缺失？"]}
    with open(os.path.join(d, "case.json"), "w", encoding="utf-8") as f:
        json.dump(case, f, ensure_ascii=False)


def main():
    base = tempfile.mkdtemp(prefix="rn-v5-")
    try:
        inp = os.path.join(base, "input")
        build_input(inp)
        work, out = os.path.join(base, "work"), os.path.join(base, "out")
        rc, stdout, stderr = run(
            [BUILD, "run-case", "--input-dir", inp, "--work", work,
             "--out-dir", out, "--case",
             os.path.join(inp, "case.json")])
        check("run-case exit 0", rc == 0, stdout[-200:] + stderr[-200:])
        check("verify PASS", "SELF_CHECK: PASS" in stdout)

        anns = load(os.path.join(out, "annotations.json"))["annotations"]
        notes = load(os.path.join(out, "notes.json"))
        result = load(os.path.join(out, "result.json"))
        ext = load(os.path.join(work, "extracted.json"))
        docs = {d["doc_id"]: d for d in notes["documents"]}
        sdocs = {s["doc_id"]: s for s in ext["documents"]}

        zh = sdocs.get("paper-zh", {})
        check("CID PDF text decoded via ToUnicode",
              "催化剂X的产率从41%提高到63%" in zh.get("text", "")
              and "硫中毒会抑制催化剂活性" in zh.get("text", ""),
              zh.get("text", "")[:60])
        check("TJ hex-array line present",
              "产率从41%提高到63%" in zh.get("text", ""))
        hl = [a for a in anns
              if a.get("original_doc_id") == "paper-zh"
              and a.get("kind") == "highlight"
              and "41%" in (a.get("quote") or "")]
        check("highlight covered text mapped (TJ line)",
              bool(hl) and hl[0]["anchor_status"] == "verified",
              str(hl[:1]))
        margin = [a for a in anns
                  if a.get("original_doc_id") == "paper-zh"
                  and a.get("comment") == "需要复核温度条件？"]
        check("indirect /Contents + UTF-16BE comment resolved",
              bool(margin), str([a.get("comment") for a in anns]))
        ft = [a for a in anns
              if a.get("comment") == "check (fig 2) value"]
        check("nested-parenthesis comment intact", bool(ft))
        repeated = [a for a in anns
                    if a.get("original_doc_id") == "paper-zh"
                    and (a.get("quote") or "").strip()
                    == "产率随温度升高而增加。"]
        check("same sentence highlighted on 2 pages stays 2 records",
              len(repeated) == 2
              and {a.get("page") for a in repeated} == {1, 2},
              str([(a.get("page"), a.get("quote")) for a in repeated]))

        gbk = sdocs.get("paper-gbk", {})
        check("GBK text decoded",
              "催化剂X的产率从41%提高到63%" in gbk.get("text", ""))
        check("Chinese sentences split without spaces",
              len(gbk.get("sentences", [])) >= 6,
              f"sents={len(gbk.get('sentences', []))}")
        check("short CJK claim sentence mined",
              any(s["text"] == "产率提高了。"
                  for s in gbk.get("sentences", [])))
        gdoc = docs.get("paper-gbk", {})
        gmd = gdoc.get("metadata") or {}
        check("split-line DOI recovered",
              gmd.get("doi") == "10.1234/cat.2024.001", str(gmd))
        check("Chinese author line recovered",
              "张三" in str(gmd.get("authors") or "")
              and "收稿" not in str(gmd.get("authors") or ""),
              str(gmd))
        check("收稿 year recovered", gmd.get("year") == "2023",
              str(gmd))
        check("title cut from merged front-matter block",
              (gdoc.get("title") or "").startswith(
                  "催化剂活性随温度变化的研究")
              and "作者" not in (gdoc.get("title") or ""),
              str(gdoc.get("title")))

        zdoc = docs.get("paper-zh", {})
        zmd = zdoc.get("metadata") or {}
        check("BibTeX sidecar fills metadata",
              zmd.get("doi") == "10.9999/zh.2024.7"
              and zmd.get("year") == "2024"
              and "张三" in str(zmd.get("authors") or "")
              and zdoc.get("metadata_missing") == [], str(zmd))
        check("exports/bib are not documents",
              not ({"export-zotero", "export-cn", "export",
                    "notes-zotero", "paper-zh-bib"} & set(docs)),
              str(sorted(docs)))

        check("alias statement in 整理说明.md consolidates",
              (docs.get("alias-paper") or {}).get("merged_into")
              == "paper-gbk",
              str((docs.get("alias-paper") or {}).get("merged_into")))
        conflicts = (ext.get("version_conflicts") or []) + \
            (notes.get("numeric_conflicts") or [])
        check("alias-boundary numeric conflict recorded",
              any("58.2" in json.dumps(c, ensure_ascii=False)
                  for c in conflicts))

        zot = [a for a in anns
               if a.get("comment") == "关键结论"
               and "41%" in (a.get("quote") or "")]
        check("BOM + Zotero camelCase JSON export mined",
              bool(zot), str(zot[:1]))
        cn = [a for a in anns if a.get("comment") == "毒化证据"]
        check("GBK CSV with Chinese headers mined",
              bool(cn) and cn[0].get("doc_id") == "paper-gbk",
              str(cn[:1]))
        tsv = [a for a in anns if a.get("comment") == "tsv note"]
        check("TSV export mined",
              bool(tsv) and tsv[0].get("doc_id") == "clip",
              str(tsv[:1]))
        md = [a for a in anns
              if a.get("source_file") == "notes-zotero.md"]
        check("Markdown page-marked export mined",
              len(md) == 2
              and any(a.get("comment") == "方法细节，需要复核。"
                      and a.get("page") == 2 for a in md), str(md))

        clip_ann = [a for a in anns if a.get("doc_id") == "clip"
                    and a.get("kind") == "highlight"
                    and "41%" in (a.get("quote") or "")]
        check("HTML mark nested in <p> becomes annotation",
              bool(clip_ann))
        check("HTML blockquote text kept",
              "温度是影响产率的关键因素"
              in sdocs.get("clip", {}).get("text", ""))
        check("HTML heading becomes document title",
              (docs.get("clip") or {}).get("title") == "网页剪藏",
              str((docs.get("clip") or {}).get("title")))

        outer = [a for a in anns if a.get("comment") == "outer comment"]
        inner = [a for a in anns if a.get("comment") == "inner comment"]
        check("DOCX overlapping comments keep covered text",
              bool(outer) and "Alpha" in outer[0].get("quote", "")
              and "Beta" in outer[0].get("quote", "")
              and bool(inner)
              and "Beta" in inner[0].get("quote", "")
              and "Gamma" in inner[0].get("quote", ""),
              str([a.get("quote") for a in outer + inner]))

        check("contract: only mystery_field unfilled",
              result.get("unfilled_contract_fields")
              == ["mystery_field"],
              str(result.get("unfilled_contract_fields")))
        cq = {q["qid"]: q for q in
              load(os.path.join(out, "case-questions.json"))
              ["questions"]}
        check("alias case question answered from inventory",
              cq["cq001"]["status"] == "answered"
              and "alias-paper" in cq["cq001"]["answer"],
              cq["cq001"]["answer"][:80])
        check("Chinese content questions answered with citations",
              cq["cq002"]["status"] in ("answered", "partial")
              and bool(cq["cq002"].get("citations"))
              and cq["cq003"]["status"] in ("answered", "partial")
              and bool(cq["cq003"].get("citations")),
              f"{cq['cq002']['status']}/{cq['cq003']['status']}")
        check("metadata case question answered",
              cq["cq004"]["status"] == "answered")
        rels = notes.get("concept_relations") or []
        check("Chinese relation triple extracted",
              any("硫中毒" in (r.get("subject") or "")
                  and "催化剂活性" in (r.get("object") or "")
                  for r in rels), str(rels[:3]))
        check("reader doubt graded as question",
              any("温度条件" in (q.get("text") or "")
                  for q in notes.get("questions", [])),
              str([q.get("text") for q in notes.get("questions", [])]))
        check("empty PDF failure recorded",
              any("empty.pdf" in f for f in ext.get("failures", [])))
        check("zero-byte doc skipped with reason",
              any(s.get("doc_id") == "zero"
                  for s in notes.get("document_skips", [])))

        # determinism
        out2 = os.path.join(base, "out2")
        work2 = os.path.join(base, "work2")
        rc2, _o, _e = run([BUILD, "run-case", "--input-dir", inp,
                           "--work", work2, "--out-dir", out2,
                           "--case", os.path.join(inp, "case.json")])
        same = rc2 == 0 and all(
            open(os.path.join(out, f), "rb").read()
            == open(os.path.join(out2, f), "rb").read()
            for f in ("result.json", "annotations.json",
                      "notes.json"))
        check("deterministic rerun byte-identical", same)

        # broken symlink must not crash inventory
        cdir = os.path.join(base, "input-crash")
        os.makedirs(cdir)
        with open(os.path.join(cdir, "a.txt"), "w") as f:
            f.write("hello world test\n")
        os.symlink("/nonexistent/target.pdf",
                   os.path.join(cdir, "broken.pdf"))
        rc3, _o, err3 = run([BUILD, "inventory", "--input-dir", cdir,
                             "--work", os.path.join(base, "work-crash")])
        inv = load(os.path.join(base, "work-crash", "inventory.json")) \
            if rc3 == 0 else {}
        broken = [f for f in inv.get("files", [])
                  if f["path"] == "broken.pdf"]
        check("broken symlink recorded, inventory survives",
              rc3 == 0 and bool(broken)
              and broken[0].get("readable") is False, err3[-200:])

        # long two-version document runtime
        ldir = os.path.join(base, "input-long")
        os.makedirs(ldir)

        def long_text(shift):
            paras = []
            for i in range(300):
                paras.append(
                    f"Paragraph {i} reports that yield increased from "
                    f"{40 + (i % 7)}% to {60 + shift + (i % 5)}% under "
                    f"condition C{i % 9}. The conversion rate reached "
                    f"{70 + (i % 11)}% at 220 degrees. Sulfur poisoning "
                    f"inhibits catalyst activity in run {i}. Temperature "
                    f"remains the key factor for yield in study {i}.")
            return "\n\n".join(paras)

        with open(os.path.join(ldir, "long-a.txt"), "w") as f:
            f.write(long_text(0))
        with open(os.path.join(ldir, "long-a-v2.txt"), "w") as f:
            f.write(long_text(3))
        with open(os.path.join(ldir, "case.json"), "w") as f:
            json.dump({"case_id": "long",
                       "output_contract": {"notes": {}},
                       "questions": ["yield temperature"]}, f)
        t0 = time.time()
        rc4, out4, _e = run(
            [BUILD, "run-case", "--input-dir", ldir,
             "--work", os.path.join(base, "work-long"),
             "--out-dir", os.path.join(base, "out-long"),
             "--case", os.path.join(ldir, "case.json")])
        secs = time.time() - t0
        check("long two-version doc completes in bounded time",
              rc4 == 0 and secs < 30, f"{secs:.1f}s")
        check("long doc drafts up to raised cap",
              "notes_drafted=60" in out4, out4[-160:])
    finally:
        shutil.rmtree(base, ignore_errors=True)
    passed = sum(1 for _n, ok, _d in RESULTS if ok)
    print(f"\n{passed}/{len(RESULTS)} passed")
    return 0 if passed == len(RESULTS) else 1


if __name__ == "__main__":
    sys.exit(main())
