#!/usr/bin/env python3
"""v3 ground-truth suite: materials mining + three-step main path.

Builds a synthetic Chinese case (observational design, numbered
citations, a conflicted quantity, PDF + DOCX materials, missing
funding declaration) and asserts the lazy-agent path
(run-case -> build -> verify) produces a checker-clean,
contract-complete deliverable set. Also covers overrides,
agent-edited manuscript repair, determinism, and a platform-layout
simulation with fresh shells.
"""

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
import zlib

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL = os.path.dirname(HERE)
PW = os.path.join(SKILL, "scripts", "paper_writing.py")

PASSED = []
FAILED = []


def check(name, cond, detail=""):
    if cond:
        PASSED.append(name)
    else:
        FAILED.append(f"{name}: {detail}")
        print(f"FAIL {name}: {detail}")


def run(cmd, cwd=None):
    return subprocess.run(cmd, capture_output=True, text=True, cwd=cwd)


def make_pdf(text):
    stream = f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET".encode("latin-1")
    comp = zlib.compress(stream)
    objs = []
    objs.append(b"<< /Type /Catalog /Pages 2 0 R >>")
    objs.append(b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>")
    objs.append(b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
                b"/Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>")
    objs.append(b"<< /Length " + str(len(comp)).encode() +
                b" /Filter /FlateDecode >>\nstream\n" + comp + b"\nendstream")
    objs.append(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for i, body in enumerate(objs, start=1):
        offsets.append(len(out))
        out += f"{i} 0 obj\n".encode() + body + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objs) + 1}\n".encode()
    out += b"0000000000 65535 f \n"
    for off in offsets:
        out += f"{off:010d} 00000 n \n".encode()
    out += (f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\n"
            f"startxref\n{xref}\n%%EOF\n").encode()
    return bytes(out)


def make_docx(path, sentences):
    paras = "".join(
        f"<w:p><w:r><w:t>{s}</w:t></w:r></w:p>" for s in sentences)
    xml = ('<?xml version="1.0" encoding="UTF-8"?>'
           '<w:document xmlns:w="http://schemas.openxmlformats.org/'
           'wordprocessingml/2006/main"><w:body>' + paras +
           "</w:body></w:document>")
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("word/document.xml", xml)
        zf.writestr("[Content_Types].xml", "<Types/>")


def build_case(root):
    inp = os.path.join(root, "input")
    mat = os.path.join(inp, "materials")
    os.makedirs(mat)
    case = {
        "case_id": "v3-case-001",
        "task": "依据所给材料撰写学术论文稿件，保留事实与来源映射。",
        "output_contract": ["稿件", "摘要", "事实来源映射", "章节结构",
                            "覆盖对账", "修改记录", "journal_submission_id"],
    }
    with open(os.path.join(inp, "case.json"), "w", encoding="utf-8") as fh:
        json.dump(case, fh, ensure_ascii=False)
    with open(os.path.join(inp, "task.md"), "w", encoding="utf-8") as fh:
        fh.write(
            "# 光照条件与降解效率的关联研究\n\n"
            "请依据 materials 中的材料撰写论文稿件。要求章节：摘要、引言、方法、"
            "结果、讨论、结论、数据可用性、参考文献。采用编号引用。"
            "全文不超过3000字，摘要不超过300字。\n")
    with open(os.path.join(mat, "results.csv"), "w", encoding="utf-8") as fh:
        fh.write("指标,数值,单位\n"
                 "实验组降解效率,87.3,%\n"
                 "对照组降解效率,61.0,%\n"
                 "反应温度,180,℃\n"
                 "速率常数,0.042,/min\n")
    with open(os.path.join(mat, "protocol.md"), "w", encoding="utf-8") as fh:
        fh.write(
            "# 研究记录\n\n"
            "本研究为观察性研究，收集处理厂运行记录进行分析。\n"
            "本研究旨在回答：光照条件与降解效率之间存在何种关联？\n"
            "共纳入120个样本，样本来自同一地区的处理厂。\n"
            "采用亚甲基蓝（MB）作为目标污染物进行测定。\n"
            "实验组降解效率为85.1%。\n"
            "两组差异具有统计学意义（p = 0.003）。\n"
            "温度与效率的关联不显著（p = 0.21）。\n"
            "光照强度提高显著改善了降解效率。\n"
            "已有研究报道了类似结果[1]。\n"
            "本研究局限在于样本来自单一地区，外推需谨慎。\n"
            "数据可用性：本研究数据可从通讯作者处合理获取。\n"
            "The photocatalyst samples were compared with photo-catalyst controls.\n")
    with open(os.path.join(mat, "references.bib"), "w", encoding="utf-8") as fh:
        fh.write(
            "@article{chen2021,\n"
            "  author = {Chen, L. and Wu, H.},\n"
            "  year = {2021},\n"
            "  title = {Visible-light photocatalysis for dye removal},\n"
            "  doi = {10.0000/example.chen2021}\n"
            "}\n"
            "@article{smith2020,\n"
            "  author = {Smith, J. and Doe, A.},\n"
            "  year = {2020},\n"
            "  title = {Kinetic modelling of heterogeneous photocatalysts},\n"
            "  journal = {Journal of Sample Catalysis},\n"
            "  doi = {10.0000/example.smith2020}\n"
            "}\n"
            "@article{park2021,\n"
            "  author = {Park, J. and Kim, S.},\n"
            "  year = {2021},\n"
            "  title = {Stability of composite photocatalysts under cycling},\n"
            "  journal = {Sample Materials Letters},\n"
            "  doi = {10.0000/example.park2021}\n"
            "}\n")
    with open(os.path.join(mat, "fig1_caption.txt"), "w", encoding="utf-8") as fh:
        fh.write("图1：实验组降解效率（87.3%）随光照时间的变化。\n")
    with open(os.path.join(mat, "notes.pdf"), "wb") as fh:
        fh.write(make_pdf("The catalyst loading was 2.5 g/L."))
    make_docx(os.path.join(mat, "extra.docx"), ["处理时间为45分钟。"])
    with open(os.path.join(mat, "scan.png"), "wb") as fh:
        fh.write(b"\x89PNG\r\n\x1a\nfake")
    return inp


def main():
    root = tempfile.mkdtemp(prefix="pw-v3-")
    inp = build_case(root)
    work = os.path.join(root, "work")
    out = os.path.join(root, "out")
    case = os.path.join(inp, "case.json")
    task = os.path.join(inp, "task.md")

    r = run([sys.executable, PW, "run-case", "--case", case, "--task", task,
             "--input-dir", inp, "--out", out, "--work", work])
    check("run-case exit 0", r.returncode == 0, r.stderr[-500:] + r.stdout[-500:])

    result = json.load(open(os.path.join(out, "result.json"), encoding="utf-8"))
    manifest = json.load(open(os.path.join(out, "manifest.json"), encoding="utf-8"))
    draft = open(os.path.join(out, "manuscript.md"), encoding="utf-8").read()

    check("status partial (funding placeholder honest)",
          result["status"] == "partial", result["status"])
    check("checker errors 0", result["consistency"]["errors"] == 0,
          json.dumps(result["consistency"], ensure_ascii=False))
    check("claims all written",
          result["consistency"]["claims_written"] == result["consistency"]["claims_total"]
          and result["consistency"]["claims_total"] > 0,
          json.dumps(result["consistency"], ensure_ascii=False))
    check("claims all anchored",
          result["consistency"]["claims_anchored"] == result["consistency"]["claims_total"],
          json.dumps(result["consistency"], ensure_ascii=False))
    check("unanchored 0", result["consistency"]["unanchored_claims"] == 0,
          json.dumps(result["consistency"], ensure_ascii=False))

    for field in ("稿件", "摘要", "事实来源映射", "章节结构", "覆盖对账", "修改记录"):
        check(f"contract field filled: {field}",
              result.get(field) not in (None, "", []), str(result.get(field))[:80])
    check("journal_submission_id honestly unfilled",
          "journal_submission_id" in result["unfilled_contract_fields"]
          and result.get("journal_submission_id") is None,
          str(result["unfilled_contract_fields"]))

    qs = {q["id"]: q for q in manifest["quantities"]}
    by_label = {q["label"]: q for q in manifest["quantities"]}
    eff = by_label.get("实验组降解效率")
    check("table quantity mined", eff is not None and eff["value"] == 87.3,
          str(list(by_label)))
    check("conflict detected", bool(eff and eff.get("conflicted")
          and 85.1 in eff.get("alt_values", [])), str(eff))
    check("conflict surfaced in draft",
          "不一致" in draft and "85.1" in draft and "87.3" in draft, "")
    derived = manifest.get("derived", [])
    check("derived relative improvement recomputed",
          len(derived) == 1 and abs(derived[0]["value"] - 43.11) < 0.05,
          str(derived))
    pvals = sorted(q["value"] for q in manifest["quantities"]
                   if q.get("form") == "pvalue")
    check("p-values mined", pvals == [0.003, 0.21], str(pvals))
    check("nonsignificant wording honest", "不显著" in draft, "")
    counts = [q for q in manifest["quantities"] if q.get("form") == "count"]
    check("count quantity mined (120 样本)",
          any(q["value"] == 120 for q in counts), str(counts))
    check("PDF quantity mined",
          any(q["label"] == "catalyst loading" and q["value"] == 2.5
              for q in manifest["quantities"]), str(list(by_label)))
    check("DOCX quantity mined",
          any(q["label"] == "处理时间" and q["value"] == 45
              for q in manifest["quantities"]), str(list(by_label)))
    check("causal wording softened (observational)",
          "改善" not in draft and "导致" not in draft, "")
    check("design observational, causal off",
          manifest["design"]["type"] == "observational"
          and manifest["design"]["causal_claims_allowed"] is False,
          str(manifest["design"]))
    check("references mined 3", len(manifest["references"]) == 3,
          str(manifest["references"]))
    check("numbered entries in draft",
          "1. Chen" in draft and "10.0000/example.chen2021" in draft, "")
    check("figure caption present", "Figure 1:" in draft, "")
    check("figure mentioned", "图 1" in draft, "")
    for sec in ("摘要", "引言", "方法", "结果", "讨论", "结论", "数据可用性", "参考文献"):
        check(f"section present: {sec}", f"## {sec}" in draft, "")
    cov = result["coverage"]
    check("coverage quantities all reported",
          cov["quantities_reported"] == cov["quantities_mined"]
          and cov["quantities_mined"] > 0, json.dumps(cov, ensure_ascii=False))
    check("materials index includes image",
          any("scan.png" in m["file"] for m in result["materials_index"]),
          str(result["materials_index"]))
    checklist = open(os.path.join(out, "review_checklist.md"), encoding="utf-8").read()
    check("checklist names funding MISSING", "Funding" in checklist, checklist[:300])
    check("checklist names conflict adjudication", "adjudicate" in checklist, "")

    r = run([sys.executable, PW, "verify", "--case", case, "--out", out])
    check("verify PASS", r.returncode == 0 and "verify: PASS" in r.stdout,
          r.stdout[-400:])

    # determinism
    out2 = os.path.join(root, "out2")
    work2 = os.path.join(root, "work2")
    r = run([sys.executable, PW, "run-case", "--case", case, "--task", task,
             "--input-dir", inp, "--out", out2, "--work", work2])
    h1 = hashlib.sha256(open(os.path.join(out, "result.json"), "rb").read()).hexdigest()
    h2 = hashlib.sha256(open(os.path.join(out2, "result.json"), "rb").read()).hexdigest()
    check("deterministic result.json", h1 == h2, f"{h1} vs {h2}")

    # overrides path
    overrides = {
        "manifest_patch": {"quantities": [{
            "id": "new_metric", "label": "新指标", "value": 12.5,
            "value_text": "12.5", "unit": "%",
            "source": "materials/protocol.md (author-supplied correction)",
        }]},
        "draft_edits": {"sections": {"Results": "新指标为12.5%。"}},
    }
    with open(os.path.join(work, "overrides.json"), "w", encoding="utf-8") as fh:
        json.dump(overrides, fh, ensure_ascii=False)
    r = run([sys.executable, PW, "build", "--case", case, "--task", task,
             "--input-dir", inp, "--out", out, "--work", work])
    check("build with overrides exit 0", r.returncode == 0, r.stderr[-400:])
    draft = open(os.path.join(out, "manuscript.md"), encoding="utf-8").read()
    result = json.load(open(os.path.join(out, "result.json"), encoding="utf-8"))
    check("override quantity in draft", "新指标为12.5%" in draft, "")
    check("override keeps errors 0", result["consistency"]["errors"] == 0,
          json.dumps(result["consistency"], ensure_ascii=False))
    check("override in change records",
          any("Override" in c for c in result["change_records"]),
          str(result["change_records"]))

    # agent-edited manuscript repair
    os.remove(os.path.join(work, "overrides.json"))
    mpath = os.path.join(work, "manuscript.md")
    text = open(mpath, encoding="utf-8").read().replace("87.3", "83.7")
    with open(mpath, "w", encoding="utf-8") as fh:
        fh.write(text)
    r = run([sys.executable, PW, "build", "--case", case, "--task", task,
             "--input-dir", inp, "--out", out, "--work", work])
    draft = open(os.path.join(out, "manuscript.md"), encoding="utf-8").read()
    result = json.load(open(os.path.join(out, "result.json"), encoding="utf-8"))
    check("agent typo repaired", "83.7" not in draft and "87.3" in draft, "")
    check("repair keeps errors 0", result["consistency"]["errors"] == 0,
          json.dumps(result["consistency"], ensure_ascii=False))
    check("repair logged",
          any("repair" in c.lower() for c in result["change_records"]),
          str(result["change_records"]))
    r = run([sys.executable, PW, "verify", "--case", case, "--out", out])
    check("verify PASS after build", r.returncode == 0, r.stdout[-300:])

    # platform layout: fresh shells, cwd=/, skill at skills/weekly-skill
    proot = os.path.join(root, "platform")
    skill_dir = os.path.join(proot, "skills", "weekly-skill")
    shutil.copytree(SKILL, skill_dir,
                    ignore=shutil.ignore_patterns("__pycache__"))
    pin = os.path.join(proot, "input")
    shutil.copytree(inp, pin)
    pwork = os.path.join(proot, "app", "work")
    pout = os.path.join(proot, "app", "output")
    ppw = os.path.join(skill_dir, "scripts", "paper_writing.py")
    r = run([sys.executable, ppw, "run-case",
             "--case", os.path.join(pin, "case.json"),
             "--task", os.path.join(pin, "task.md"),
             "--input-dir", pin, "--out", pout, "--work", pwork], cwd="/")
    check("platform run-case exit 0", r.returncode == 0, r.stderr[-400:])
    r = run([sys.executable, ppw, "build",
             "--case", os.path.join(pin, "case.json"),
             "--task", os.path.join(pin, "task.md"),
             "--input-dir", pin, "--out", pout, "--work", pwork], cwd="/")
    check("platform build exit 0", r.returncode == 0, r.stderr[-400:])
    r = run([sys.executable, ppw, "verify",
             "--case", os.path.join(pin, "case.json"),
             "--out", pout], cwd="/")
    check("platform verify PASS", r.returncode == 0 and "verify: PASS" in r.stdout,
          r.stdout[-300:])

    # ---- EN case: experimental design, author-year, complete status
    eroot = os.path.join(root, "en")
    einp = os.path.join(eroot, "input")
    emat = os.path.join(einp, "materials")
    os.makedirs(emat)
    ecase = {"case_id": "v3-case-en",
             "task": "Write a manuscript draft from the provided materials.",
             "output_contract": ["manuscript", "abstract", "fact_source_mapping",
                                 "consistency_summary", "coverage"]}
    with open(os.path.join(einp, "case.json"), "w", encoding="utf-8") as fh:
        json.dump(ecase, fh)
    with open(os.path.join(einp, "task.md"), "w", encoding="utf-8") as fh:
        fh.write("# Photocatalyst manuscript\n\nWrite a manuscript with sections "
                 "Abstract, Introduction, Methods, Results, Discussion, Conclusion, "
                 "Data availability, References. Use author-year citations. "
                 "Maximum 4000 words.\n")
    with open(os.path.join(emat, "results.md"), "w", encoding="utf-8") as fh:
        fh.write("| Measure | Value |\n| --- | --- |\n"
                 "| treatment efficiency | 87.3% |\n"
                 "| baseline efficiency | 61.0% |\n"
                 "| reaction temperature | 180 °C |\n")
    with open(os.path.join(emat, "protocol.md"), "w", encoding="utf-8") as fh:
        fh.write(
            "This randomized controlled experimental study evaluated a composite photocatalyst.\n"
            "Does the composite photocatalyst degrade methylene blue under visible light?\n"
            "Prior work reported similar degradation rates (Chen et al., 2021).\n"
            "A total of 120 independent runs were performed under identical conditions.\n"
            "The treatment efficiency reached 87.3% in the experimental group.\n"
            "The group difference was significant (p = 0.003).\n"
            "The composite improved degradation efficiency relative to the baseline.\n"
            "The study is limited to a single dye and one light source.\n"
            "Data availability: The datasets generated in this study are available from the corresponding author.\n"
            "Funding: This work was supported by the Sample Research Council (grant SRC-2024-118).\n"
            "Ethics approval was obtained from the institutional review board.\n"
            "The authors declare no conflicts of interest.\n"
            "\n## References\n\n"
            "Chen, L., Wu, H. (2021). Visible-light photocatalysis for dye removal. "
            "Journal of Sample Catalysis. DOI: 10.0000/example.chen2021\n")
    with open(os.path.join(emat, "fig1_caption.txt"), "w", encoding="utf-8") as fh:
        fh.write("Figure 1: Treatment efficiency (87.3%) over irradiation time.\n")
    ework, eout = os.path.join(eroot, "work"), os.path.join(eroot, "out")
    r = run([sys.executable, PW, "run-case",
             "--case", os.path.join(einp, "case.json"),
             "--task", os.path.join(einp, "task.md"),
             "--input-dir", einp, "--out", eout, "--work", ework])
    check("EN run-case exit 0", r.returncode == 0, r.stderr[-400:] + r.stdout[-400:])
    eresult = json.load(open(os.path.join(eout, "result.json"), encoding="utf-8"))
    edraft = open(os.path.join(eout, "manuscript.md"), encoding="utf-8").read()
    check("EN status complete", eresult["status"] == "complete",
          f"{eresult['status']} unfilled={eresult['unfilled_contract_fields']} "
          f"errors={eresult['consistency']['errors']} placeholders={eresult['placeholders']}")
    check("EN errors 0", eresult["consistency"]["errors"] == 0,
          json.dumps(eresult["consistency"], ensure_ascii=False))
    check("EN claims written+anchored",
          eresult["consistency"]["claims_written"] == eresult["consistency"]["claims_total"]
          and eresult["consistency"]["claims_anchored"] == eresult["consistency"]["claims_total"],
          json.dumps(eresult["consistency"], ensure_ascii=False))
    check("EN unanchored 0", eresult["consistency"]["unanchored_claims"] == 0,
          json.dumps(eresult["consistency"], ensure_ascii=False))
    check("EN author-year citation", "(Chen et al., 2021)" in edraft, "")
    check("EN derived present", "relative change" in edraft, "")
    r = run([sys.executable, PW, "verify",
             "--case", os.path.join(einp, "case.json"), "--out", eout])
    check("EN verify PASS", r.returncode == 0 and "verify: PASS" in r.stdout,
          r.stdout[-300:])

    print(f"\n{len(PASSED)} passed, {len(FAILED)} failed")
    if FAILED:
        for f in FAILED:
            print(" -", f)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
