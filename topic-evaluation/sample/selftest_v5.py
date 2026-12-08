#!/usr/bin/env python3
"""v5 self-test: realistic-case defect regressions.

Builds three simulated real-case layouts in a temp dir (Chinese
candidate topics, reference-list records, two PDFs generated at
runtime — hex/UTF-16BE/TJ-kerning and ToUnicode-CID variants),
runs init/run/verify end to end, and asserts each v5 defect fix.
All fixtures are constructed and fictional; PDFs are generated at
runtime so the package stays text-only.
"""

import json
import os
import subprocess
import sys
import tempfile
import zlib

HERE = os.path.dirname(os.path.abspath(__file__))
PKG = os.path.dirname(HERE)
sys.path.insert(0, PKG)
import evaluate_topics as et  # noqa: E402

SCRIPT = os.path.join(PKG, "evaluate_topics.py")
PASS, FAIL = [], []


def check(name, cond, detail=""):
    if cond:
        PASS.append(name)
        print(f"PASS {name} {detail}")
    else:
        FAIL.append(name)
        print(f"FAIL {name} {detail}")


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def make_pdf(path, objects):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    out = bytearray(b"%PDF-1.4\n")
    offsets = {}
    for num, body in objects:
        offsets[num] = len(out)
        out += f"{num} 0 obj\n".encode() + body + b"\nendobj\n"
    xref = len(out)
    maxn = max(n for n, _ in objects)
    out += f"xref\n0 {maxn+1}\n".encode()
    out += b"0000000000 65535 f \n"
    for i in range(1, maxn + 1):
        out += f"{offsets.get(i, 0):010d} 00000 n \n".encode()
    out += (f"trailer\n<< /Size {maxn+1} /Root 1 0 R >>\n"
            f"startxref\n{xref}\n%%EOF\n").encode()
    with open(path, "wb") as fh:
        fh.write(bytes(out))


def stream_obj(data_bytes, extra=b""):
    comp = zlib.compress(data_bytes)
    return (b"<< /Length " + str(len(comp)).encode() +
            b" /Filter /FlateDecode " + extra +
            b" >>\nstream\n" + comp + b"\nendstream")


def hexs(text):
    return "<" + text.encode("utf-8").hex().upper() + ">"


def utf16hex(text):
    return "<FEFF" + text.encode("utf-16-be").hex().upper() + ">"


def build_case1(base):
    title1 = "基于图神经网络的药物相互作用预测研究"
    lines1 = [
        "The task is drug-drug interaction prediction from molecular "
        "graphs.",
        "The model improves prediction accuracy by learning molecular "
        "representations with graph convolution.",
        "Data come from the DrugBank dataset with 1200 drug pairs.",
        "Evaluation uses AUC and accuracy on a held-out test set.",
        "Results show the graph model significantly improves accuracy "
        "over fingerprint baselines.",
    ]
    content = "BT /F1 14 Tf 72 720 Td " + utf16hex(title1) + " Tj ET\n"
    y = 690
    for ln in lines1:
        words = ln.split(" ")
        tj = "[(" + words[0] + ")"
        for w in words[1:]:
            tj += " -120 (" + w + ")"
        tj += "] TJ"
        content += f"BT /F1 11 Tf 72 {y} Td {tj} ET\n"
        y -= 18
    content += ("BT /F1 11 Tf 72 %d Td %s Tj ET\n" % (
        y, hexs("A limitation is that rare interaction types remain "
                "unexplored.")))
    make_pdf(os.path.join(base, "paper1.pdf"), [
        (1, b"<< /Type /Catalog /Pages 2 0 R >>"),
        (2, b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>"),
        (3, b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            b"/Contents 4 0 R /Resources << /Font << /F1 5 0 R >> "
            b">> >>"),
        (4, stream_obj(content.encode("latin-1"))),
        (5, b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"),
    ])
    text2 = [
        "注意力机制药物相互作用预测",
        "本研究提出基于注意力机制的药物相互作用预测方法。",
        "模型在DrugBank数据集上进行评价，准确率显著提高。",
        "结果表明注意力机制有助于识别关键相互作用。",
    ]
    chars = []
    for ln in text2:
        for ch in ln:
            if ch not in chars:
                chars.append(ch)
    code = {ch: i + 1 for i, ch in enumerate(chars)}
    bf = [f"<{c:04X}> <{ord(ch):04X}>" for ch, c in code.items()]
    cmap = ("/CIDInit /ProcSet findresource begin\n12 dict begin\n"
            "begincmap\n/CIDSystemInfo << /Registry (Adobe) "
            "/Ordering (UCS) /Supplement 0 >> def\n"
            "/CMapName /Adobe-Identity-UCS def\n/CMapType 2 def\n"
            "1 begincodespacerange\n<0000> <FFFF>\n"
            "endcodespacerange\n"
            f"{len(bf)} beginbfchar\n" + "\n".join(bf) +
            "\nendbfchar\nendcmap\n"
            "CMapName currentdict /CMap defineresource pop\nend\nend\n")
    content2 = ""
    y = 720
    for ln in text2:
        hexcode = "".join(f"{code[ch]:04X}" for ch in ln)
        content2 += f"BT /F1 12 Tf 72 {y} Td <{hexcode}> Tj ET\n"
        y -= 20
    make_pdf(os.path.join(base, "paper2.pdf"), [
        (1, b"<< /Type /Catalog /Pages 2 0 R >>"),
        (2, b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>"),
        (3, b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            b"/Contents 4 0 R /Resources << /Font << /F1 5 0 R >> "
            b">> >>"),
        (4, stream_obj(content2.encode("latin-1"))),
        (5, b"<< /Type /Font /Subtype /Type0 /BaseFont /SimSun "
            b"/Encoding /Identity-H /DescendantFonts [6 0 R] "
            b"/ToUnicode 7 0 R >>"),
        (6, b"<< /Type /Font /Subtype /CIDFontType2 /BaseFont /SimSun "
            b"/CIDSystemInfo << /Registry (Adobe) /Ordering "
            b"(Identity) /Supplement 0 >> /FontDescriptor 8 0 R >>"),
        (7, stream_obj(cmap.encode("latin-1"))),
        (8, b"<< /Type /FontDescriptor /FontName /SimSun /Flags 4 "
            b"/FontBBox [0 0 1000 1000] >>"),
    ])
    case = {
        "case_id": "SIM-31-1",
        "output_contract": {"fields": [
            "研究问题拆解", "已有工作比较", "创新点判定", "可行性结论",
            "证据表", "冲突证据", "研究空白", "检索协议", "不确定性",
            "推荐结论", "status", "sources", "change_records"]},
    }
    write(os.path.join(base, "case.json"),
          json.dumps(case, ensure_ascii=False))
    write(os.path.join(base, "task.md"), """# 任务：评估候选科研选题

围绕药物相互作用预测这一研究问题，评估以下候选选题的新颖性与可行性。
本研究面向临床药师与处方审核人员，旨在减少处方审核中的漏检。

检索协议：在 PubMed 与知网检索，共检索到 1,234 篇文献，去重后筛选 210 篇，
最终纳入 9 篇。排除 201 篇，原因包括无评价数据与重复发表。

## 候选选题

### 选题一：利用图卷积网络预测药物相互作用

研究对象为 DrugBank 中的药物对样本。
主要结局指标为预测准确率，变量为模型结构。
与指纹基线方法相比进行对照评价。
若准确率未较基线提高至少 3%，则假设不成立。
利用图卷积网络基于分子结构图学习药物表示，预测药物相互作用。
DrugBank 公开数据集可下载使用。
误检会增加临床药师的复核负担。

### 选题二：基于因果推断的药物相互作用机制解释

研究对象为已确认相互作用的药物对。
变量为因果效应估计，主要结局为机制解释的一致性。
与相关性分析基线相比进行对照。
若因果效应估计与已知机制不一致的比例高于 20%，则结论不成立。
本研究首次将因果推断框架用于药物相互作用的机制解释，不同于已有相关性预测方法。
公开数据集可获得。
机制解释可帮助临床药师理解相互作用成因。

### 选题三：医院处方数据驱动的相互作用挖掘

研究对象为本院住院患者的处方记录。
主要结局为新发现相互作用的数量。
与现有规则库相比进行对照评价。
若新发现数量为零，则假设不成立。
本研究提出从真实处方数据中挖掘未知相互作用的方法。
该方法有望改善处方审核质量。

### 选题四：多模态药物表征学习

研究对象为药物分子与文本描述。
结果以均值和标准差报告。
我们假设多模态表征优于单模态表征。
本研究提出融合分子图与文本的多模态表征学习方法。
公开数据集可用。

### 选题五：处方审核风险提示优化

研究对象为门诊处方审核记录。
主要结局为漏检率，变量为提示策略。
与现行审核规则相比进行对照。
若漏检率未降低，则假设不成立。
本研究提出基于风险分层的提示优化方法。
2023年以来误检负担持续加重，临床药师复核压力大。
公开数据集可下载。
""")
    write(os.path.join(base, "sources.md"), """# 文献记录

[1] Wang et al. (2023) Graph neural networks for drug-drug interaction prediction. The task is drug-drug interaction prediction from molecular structure graphs. The method is a graph convolutional network that learns drug representations from molecular structure graphs to predict interactions. Data come from the DrugBank dataset with 1200 drug pairs and 86 interaction types. Evaluation uses AUC and accuracy on a held-out test set with five-fold cross-validation. Results show the graph convolutional network significantly improves accuracy over fingerprint baselines. We screened 120 patients for the clinical validation substudy. A limitation is that rare interaction types remain unexplored and future work should address cold-start drugs. The model improves prediction accuracy by learning molecular representations. Additional experiments confirm robustness across datasets. Ablation shows graph convolution contributes most of the gain. The approach generalizes to new drugs with known structures.

[2] 李某等 (2022) 图神经网络药物相互作用预测。本研究采用图神经网络从分子结构图中学习药物表征并预测药物相互作用。模型在DrugBank数据集上进行评价。结果表明准确率显著提高。局限在于冷启动药物效果较差，未来工作需要解决。

[3] Chen et al. (2021) Fingerprint baselines for interaction prediction. The method uses extended-connectivity fingerprints with a random forest classifier. Results show moderate accuracy on benchmark datasets.

[4] Zhao et al. (2024) External validation of graph models for interaction prediction. The task is external validation of graph neural network models. The method is external validation on an independent hospital dataset. Data are from an independent cohort with 900 drug pairs. Evaluation reports AUC and calibration. The graph model showed no significant improvement in AUC over fingerprint baselines in external validation. Whether graph representations transfer across hospitals remains an open question.

[5] Smith et al. (2020) Protein structure prediction with deep learning. The task is protein folding prediction. The method is a deep residual network. Data are PDB structures. Evaluation uses TM-score. Results show improved folding accuracy.
""")
    write(os.path.join(base, "constraints.md"), """# 约束场景

- 数据：DrugBank 公开数据集可下载使用；医院处方数据不对外开放，外部团队无法获得。
- 周期：项目周期为 6 个月。
""")


def build_case2(base):
    case = {"case_id": "SIM-31-2",
            "output_contract": {"fields": ["选题评估", "排名", "决策结论",
                                           "status"]}}
    write(os.path.join(base, "case.json"),
          json.dumps(case, ensure_ascii=False))
    write(os.path.join(base, "task.md"), """# Task: evaluate one candidate topic

## Candidate topics

### T1 Hospital registry linkage for rare outcomes

The object is patients in the hospital registry.
The outcome is 10-year mortality.
We compare against published reports as baseline.
The claim fails if the linkage rate is below 80%.
We propose the first linkage of the hospital registry with genomic data.
""")
    write(os.path.join(base, "sources.md"), """# Source records

## S1 Registry reports for rare outcomes (2019)

The task is mortality estimation for rare diseases.
The method is registry report aggregation.
Data are published registry reports with n=3000 patients.
Evaluation uses mortality rates per year.
Results show stable mortality over time.
""")
    write(os.path.join(base, "constraints.md"), """# Constraint scenario

- Data: the hospital registry data are not available to external teams; no access is permitted.
- Time: the project window is 12 months.
""")


def build_case3(base):
    case = {"case_id": "SIM-31-3",
            "output_contract": {"fields": ["选题评估", "排名", "status"]}}
    write(os.path.join(base, "case.json"),
          json.dumps(case, ensure_ascii=False))
    parts = ["# Task: evaluate candidate topics\n\n## Candidate topics\n"]
    for i in range(1, 13):
        parts.append(f"""
### T{i} Topic number {i} on censored outcomes

The object is survival cohorts of adults.
The outcome is bias of the risk estimate, and the variable is estimator choice.
We compare against Kaplan-Meier as baseline.
The claim fails if bias is not reduced by at least 10% versus baseline.
We propose a novel estimator variant {i} for censored outcomes, unlike existing estimators.
Public cohorts dataset is available for download.
Biased estimates burden clinicians with rework.
""")
    write(os.path.join(base, "task.md"), "\n".join(parts))
    write(os.path.join(base, "sources.md"), """# Source records

## S1 Kaplan-Meier estimation (2019)

The task is estimating survival risk under right censoring.
The method is Kaplan-Meier estimation with censoring weights.
Data come from three survival cohorts with n=1200 patients.
Evaluation uses bias and coverage of the risk estimate.
Results show weighting reduces bias but assumes non-informative censoring.
""")
    write(os.path.join(base, "constraints.md"), """# Constraint scenario

- Compute: the GPU cluster is available to all teams.
- Ethics: IRB approval is in place.
- Equipment: standard laboratory equipment is available.
- Time: the project window is 12 months.
- Team: a biostatistician is on the team.
""")


def run_case(base):
    case = os.path.join(base, "case.json")
    out = os.path.join(base, "out")
    work = os.path.join(base, "work")
    r1 = subprocess.run([sys.executable, SCRIPT, "init", "--case", case,
                         "--out-dir", out, "--work-dir", work],
                        capture_output=True, text=True)
    r2 = subprocess.run([sys.executable, SCRIPT, "run", "--case", case,
                         "--ledger", os.path.join(work, "ledger.json"),
                         "--out-dir", out],
                        capture_output=True, text=True)
    r3 = subprocess.run([sys.executable, SCRIPT, "verify",
                         "--case", case, "--out-dir", out],
                        capture_output=True, text=True)
    return r1, r2, r3


def main():
    tmp = tempfile.mkdtemp(prefix="te-v5-")
    c1, c2, c3 = (os.path.join(tmp, n) for n in ("case1", "case2",
                                                 "case3"))
    build_case1(c1)
    build_case2(c2)
    build_case3(c3)

    # --- PDF extraction units ---
    p1 = et._pdf_text(os.path.join(c1, "paper1.pdf"))
    check("PDF UTF-16BE hex title decoded",
          "基于图神经网络的药物相互作用预测研究" in p1)
    check("PDF TJ kerning text with word spaces",
          "The task is drug-drug interaction prediction" in p1)
    check("PDF hex-string line decoded",
          "rare interaction types remain unexplored" in p1)
    p2 = et._pdf_text(os.path.join(c1, "paper2.pdf"))
    check("PDF ToUnicode CID line decoded exactly",
          "模型在DrugBank数据集上进行评价，准确率显著提高。" in p2)
    check("PDF ToUnicode CID no fabricated ASCII run",
          "结果表明注意力机制有助于识别关键相互作用。" in p2)

    # --- sentence splitting units ---
    sents = et._split_sentences("第一句。第二句；第三句。", "x.md")
    check("CJK sentence split on 。and ；without spaces",
          len(sents) == 3 and sents[2]["text"] == "第三句。" and
          sents[1]["text"].startswith("第二句"),
          str([s["text"] for s in sents]))

    # --- overlap band unit (size distortion) ---
    band, prob = et._overlap_band(
        {"jaccard": 0.05, "containment": 0.90, "record_tokens": 1000,
         "topic_tokens": 100})
    check("long-record containment band overrides Jaccard collapse",
          band == 1 and prob == "high", f"band={band}")
    band2, prob2 = et._overlap_band(
        {"jaccard": 0.05, "containment": 0.90, "record_tokens": 120,
         "topic_tokens": 100})
    check("comparable-size pair keeps Jaccard band",
          band2 == 4 and prob2 == "low")

    # --- paraphrase possible-coverage unit ---
    def sent(text, line=1):
        return {"file": "t.md", "line": line, "text": text,
                "heading": False, "level": 0}
    topic = {"title": "GCN for DDI",
             "sentences": [sent(
                 "We predict drug interactions using graph "
                 "convolution over molecular structure graphs.")],
             "tokens": et._tokens(
                 "We predict drug interactions using graph "
                 "convolution over molecular structure graphs.")}
    rec = {"id": "S1", "cells": {},
           "sentences": [sent(
               "Interaction prediction between drugs uses "
               "convolutional graph networks on structural "
               "molecular representations.")],
           "tokens": et._tokens(
               "Interaction prediction between drugs uses "
               "convolutional graph networks on structural "
               "molecular representations.")}
    delta_sent = topic["sentences"][0]
    closest, coverage, possible, _ = et._overlap_analysis(
        topic, [rec], delta_sent)
    check("paraphrased duplicate flagged possible, not hard-covered",
          possible is not None and coverage is None and
          not closest[0]["covers_delta"],
          str(possible))

    # --- contract token units ---
    check("norm_tokens splits camelCase and plural",
          et.norm_tokens("ResearchQuestions") ==
          {"research", "question"})
    check("contract alias research_questions resolves",
          et.ALIASES.get("research_questions") == "sharpened_questions")
    check("contract alias 创新点判定 resolves",
          et.ALIASES.get("创新点判定") == "novelty_assessment")

    # --- unsupported format is reported, not silently skipped ---
    with open(os.path.join(c1, "notes.xlsx"), "wb") as fh:
        fh.write(b"PK\x03\x04 dummy")
    _, _, _, probs = et._discover_inputs(
        c1, exclude_dirs=[os.path.join(c1, "out"),
                          os.path.join(c1, "work")])
    check("unsupported format reported as problem",
          any("unsupported material format" in p for p in probs),
          str(probs))
    os.remove(os.path.join(c1, "notes.xlsx"))

    # --- case1 end to end ---
    r1, r2, r3 = run_case(c1)
    check("case1 init/run/verify exit 0 and PASS",
          r1.returncode == 0 and r2.returncode == 0 and
          "SELF_CHECK: PASS" in r3.stdout)
    led = json.load(open(os.path.join(c1, "work", "ledger.json")))
    rep = json.load(open(os.path.join(c1, "out", "report.json")))
    res = json.load(open(os.path.join(c1, "out", "result.json")))
    topics = {t["id"]: t for t in led["topics"]}
    check("Chinese 选题一..五 headings mined as 5 topics",
          len(led["topics"]) == 5, str(len(led["topics"])))
    srcs = led["evidence_scope"]["sources"]
    check("7 records: 5 reference-list + 2 PDF",
          len(srcs) == 7, str(len(srcs)))
    check("no topic chunk masquerades as a record",
          all(not s["description"].startswith("选题") for s in srcs))
    check("reference [1] survives its screened-patients sentence",
          any(s["description"].startswith("[1]") for s in srcs))
    proto = led["evidence_scope"]["search_protocol"]["screening"]
    check("screening counts 1234/210/9 with comma and protocol "
          "context priority",
          (proto["identified"], proto["screened"], proto["included"])
          == (1234, 210, 9), str(proto))
    check("excluded count 201 with reason",
          proto["excluded_with_reasons"] and
          proto["excluded_with_reasons"][0]["count"] == 201)
    check("planted conflict mined (significantly improves vs no "
          "significant improvement)",
          len(led["conflicting_evidence"]) >= 1)
    check("planted research gaps mined",
          len(led["research_gaps"]) >= 1)
    t1 = topics["T1"]
    check("delta without novelty vocabulary still anchored",
          t1["delta"]["statement"].startswith("利用图卷积网络"))
    check("paraphrase duplicate novelty <= 2",
          t1["scores"]["novelty"]["score"] <= 2,
          str(t1["scores"]["novelty"]["score"]))
    md = [d for d in t1["delta"]["differences"]
          if d["dimension"] == "method"]
    check("duplicate method verdict same/unclear, never differs",
          md and md[0]["verdict"] in ("same", "unclear"),
          str([(d["verdict"], d["containment"]) for d in md]))
    t2 = topics["T2"]
    rank = {r["id"]: r for r in rep["ranking"]}
    check("true-novel topic ranks 1 and is recommended",
          rank["T2"]["rank"] == 1 and
          rank["T2"]["conclusion"]["decision"].startswith("recommended"))
    t3 = topics["T3"]
    prem3 = {p["premise"]: p["status"]
             for p in t3["feasibility_premises"]}
    check("hospital-data topic feasibility 0, data contradicted",
          t3["scores"]["feasibility"]["score"] == 0 and
          prem3["data_access"] == "missing")
    check("blocked topic conclusion not recommended",
          rank["T3"]["conclusion"]["decision"].startswith(
              "not recommended"))
    prem1 = {p["premise"]: p["status"]
             for p in t1["feasibility_premises"]}
    check("hospital-data contradiction does not block DrugBank topic",
          prem1["data_access"] == "evidenced")
    check("team-mention clause does not contradict skills",
          prem1["skills"] != "missing")
    comp = [p for p in t1["feasibility_premises"]
            if p["premise"] == "compute"][0]
    check("unmentioned premise is assumed, flagged unverified",
          comp["status"] == "assumed" and
          "not mentioned" in comp["note"])
    t4 = topics["T4"]
    check("standard-deviation sentence not taken as baseline",
          t4["sharpened_question"]["baseline"] == "")
    check("restated falsifiable caps testability at 4",
          t4["scores"]["testability"]["score"] <= 4)
    t5 = topics["T5"]
    check("year 2023 does not quantify status-quo cost",
          t5["value_case"]["cost_quantified"] is False)
    check("beneficiaries grounded from task-level statement",
          "beneficiaries" in t5["value_case"]["grounded_components"])
    check("significance 4 (grounded, not inflated to 5)",
          t5["scores"]["significance"]["score"] == 4)
    check("all Chinese contract fields filled",
          res["unfilled_contract_fields"] == [] and
          all(k in res for k in
              ("研究问题拆解", "创新点判定", "可行性结论", "推荐结论")))
    check("case1 status completed, no validation problems",
          res["status"] == "completed" and
          rep["validation_problems"] == [])

    # --- rerun init must not mine its own outputs ---
    r1b, _, _ = run_case(c1)
    led2 = json.load(open(os.path.join(c1, "work", "ledger.json")))
    check("re-running init does not mine own artifacts",
          len(led2["topics"]) == 5 and
          len(led2["evidence_scope"]["sources"]) == 7)

    # --- determinism ---
    before = open(os.path.join(c1, "out", "report.json"), "rb").read()
    subprocess.run([sys.executable, SCRIPT, "run",
                    "--case", os.path.join(c1, "case.json"),
                    "--ledger", os.path.join(c1, "work", "ledger.json"),
                    "--out-dir", os.path.join(c1, "out")],
                   capture_output=True)
    after = open(os.path.join(c1, "out", "report.json"), "rb").read()
    check("run is byte-deterministic", before == after)

    # --- case2: single infeasible topic ---
    run_case(c2)
    rep2 = json.load(open(os.path.join(c2, "out", "report.json")))
    r = rep2["ranking"][0]
    check("single blocked topic not recommended despite rank 1",
          r["conclusion"]["decision"].startswith("not recommended"))
    check("alternative plan states the block honestly",
          "block" in (r.get("alternative_plan") or ""))

    # --- case3: 12-way tie stated explicitly ---
    run_case(c3)
    rep3 = json.load(open(os.path.join(c3, "out", "report.json")))
    check("12 topics all rank 1",
          len(rep3["ranking"]) == 12 and
          all(x["rank"] == 1 for x in rep3["ranking"]))
    check("tie stated in conclusion",
          "tied" in rep3["ranking"][0]["conclusion"]["decision"])

    print(f"\n{len(PASS)}/{len(PASS) + len(FAIL)} passed")
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
