#!/usr/bin/env python3
"""v5 ground-truth suite: citation contradiction, decorative-citation
traps, same-sentence claim anchors, sourceless assertions, ordered
section repair, numeric/caption repair integrity, contract alias
coverage, negative-result retention, declaration strong patterns,
language repairs. All materials are synthetic with planted truth.
Run from the package root: python3 sample/selftest_v5.py
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import check_manuscript as cm  # noqa: E402
import mine  # noqa: E402
import paper_writing as pw  # noqa: E402

PW = os.path.join(ROOT, "scripts", "paper_writing.py")

passed = failed = 0
failures = []


def check(name, cond, detail=""):
    global passed, failed
    if cond:
        passed += 1
        print(f"PASS {name}")
    else:
        failed += 1
        failures.append(name)
        print(f"FAIL {name}: {detail[:600]}")


def run(cmd, cwd=None):
    return subprocess.run(cmd, capture_output=True, text=True, cwd=cwd)


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def read(path):
    with open(path, encoding="utf-8") as fh:
        return fh.read()


def load_json(path):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def manifest_f():
    return {
        "design": {"type": "observational", "causal_claims_allowed": False,
                   "research_questions": [
                       {"id": "RQ1", "text": "Does the composite improve degradation efficiency?",
                        "keywords": ["degradation", "efficiency"]}]},
        "quantities": [
            {"id": "eff", "label": "degradation efficiency", "value": 87.3,
             "value_text": "87.3", "unit": "%", "form": "percent",
             "source": "results.csv",
             "pattern": r"degradation efficiency[^0-9]{0,40}(\d+(?:\.\d+)?)"},
            {"id": "runs", "label": "independent runs", "value": 120,
             "value_text": "120", "unit": "", "form": "count",
             "source": "results.csv", "pattern": r"(\d+)\s+independent runs"},
            {"id": "temp", "label": "reaction temperature", "value": 180,
             "value_text": "180", "unit": "°C", "form": "value",
             "source": "results.csv", "pattern": r"(\d+)\s*°C"},
            {"id": "p_eff", "label": "p value for degradation efficiency",
             "value": 0.003, "value_text": "0.003", "unit": "",
             "form": "pvalue", "source": "results.csv",
             "pattern": r"p\s*=\s*(\d*\.\d+)"},
        ],
        "derived": [],
        "references": [
            {"key": "chen2021", "authors": "Chen, Wei; Li, Na", "year": 2021,
             "title": "Composite photocatalysts for methylene blue degradation",
             "venue": "J Catal", "doi": "10.1000/chen.2021"},
            {"key": "park2021", "authors": "Park, Jihoon", "year": 2021,
             "title": "Quantum dot synthesis routes",
             "venue": "Nano Lett", "doi": "10.1000/park.2021"},
            {"key": "wang2020", "authors": "Wang, Fang", "year": 2020,
             "title": "No significant improvement of catalyst stability under cycling",
             "venue": "Catal Today", "doi": "10.1000/wang.2020"},
            {"key": "chen2021zh", "authors": "陈伟，李娜", "year": 2021,
             "title": "复合光催化剂研究", "venue": "催化学报", "doi": ""},
        ],
        "citation_style": "bracket_key",
        "citation_bindings": {
            "wang2020": ["Wang et al. found no significant difference in "
                         "catalyst stability under cycling (p = 0.42)."]},
        "glossary": [], "abbreviations": [],
        "figures": [{"id": "Figure 1", "supports": ["eff"],
                     "caption_text": "", "caption_source": "fig.md"}],
        "tables": [],
        "required_sections": [
            {"name": n, "aliases": a} for n, a in (
                ("Abstract", ["摘要"]), ("Introduction", ["引言"]),
                ("Methods", ["方法"]), ("Results", ["结果"]),
                ("Discussion", ["讨论"]), ("Conclusion", ["结论"]),
                ("References", ["参考文献"]))],
        "declarations": [], "limits": {},
    }


REF_LIST = (
    "## References\n\n"
    "[chen2021] Chen, Wei; Li, Na (2021). Composite photocatalysts for methylene blue degradation. J Catal. 10.1000/chen.2021\n\n"
    "[park2021] Park, Jihoon (2021). Quantum dot synthesis routes. Nano Lett. 10.1000/park.2021\n\n"
    "[wang2020] Wang, Fang (2020). No significant improvement of catalyst stability under cycling. Catal Today. 10.1000/wang.2020\n\n"
    "[chen2021zh] 陈伟，李娜 (2021). 复合光催化剂研究. 催化学报.\n")


def draft_f(sections):
    lines = ["# Test paper", ""]
    for name in ["Abstract", "Introduction", "Methods", "Results",
                 "Discussion", "Conclusion"]:
        if name in sections:
            lines.append(f"## {name}")
            lines.append("")
            lines.append(sections[name])
            lines.append("")
    lines.append(REF_LIST)
    return "\n".join(lines) + "\n"


def main():
    m = manifest_f()
    evidence = [{
        "text": "Wang et al. found no significant difference in catalyst "
                "stability under cycling (p = 0.42).",
        "refs": ["wang2020"], "source": "lit.md", "line": 3,
        "section_guess": "background", "qids": [], "changes": []}]

    # ---------- F1: contradicted citation ----------
    d = draft_f({
        "Abstract": "This observational study included 120 independent runs. "
                    "The degradation efficiency was 87.3% (p = 0.003). "
                    "The results indicate the composite is relevant to the outcome.",
        "Introduction": "Photocatalytic degradation of methylene blue by "
                        "composite photocatalysts is established [chen2021]. "
                        "This study addresses the following question: Does the "
                        "composite improve degradation efficiency?",
        "Methods": "本研究于（2023）年启动，样本收集于（2022）年完成。"
                   "研究表明陈等（2021）发现复合光催化剂具有降解活性。"
                   "The study used an observational design with 120 independent runs.",
        "Results": "The degradation efficiency was 87.3% (p = 0.003), as shown "
                   "in Figure 1.\n\nFigure 1: Degradation at 180 °C reached "
                   "83.7% efficiency.",
        "Discussion": "Catalyst stability improved significantly under cycling "
                      "[wang2020], consistent with prior reports. "
                      "该复合催化剂具有优异的长期运行稳定性，适合大规模工业应用。"
                      "The degradation efficiency was 87.3% (p = 0.003).",
        "Conclusion": "In answer to the research question, the degradation "
                      "efficiency was 87.3%. The conclusions rest only on the "
                      "provided materials.",
    })
    claims = {"claims": [{
        "id": "C1", "section": "Results",
        "statement": "The composite achieved high degradation efficiency.",
        "keywords": ["composite", "degradation", "efficiency"],
        "anchors": [{"type": "quantity", "ref": "eff"}],
        "strength": "descriptive"}]}
    # claim sentence carries keywords, anchor value sits in next sentence
    d = d.replace(
        "The degradation efficiency was 87.3% (p = 0.003), as shown in Figure 1.",
        "The composite achieved high degradation efficiency in this study. "
        "Separately, the measured degradation efficiency was 87.3% (p = 0.003), "
        "as shown in Figure 1.")
    rep, findings, _ = cm.run_checks(d, m, claims)
    types = {f.type for f in findings}
    check("F1 contradicted citation flagged",
          "citation_support_contradicted" in types, str(types))
    check("F1 ZH year prose is not a phantom citation",
          "unresolved_author_year_citation" not in types, str(types))
    cited, _u = cm.extract_citations(
        [(ln, tx, s) for s, sl in cm.split_sections(d.splitlines())
         for ln, tx in sl], m)
    check("F1 ZH author-year resolves to chen2021zh",
          "chen2021zh" in cited, str(sorted(cited)))
    audit = mine.build_citation_audit(d, m, evidence)
    check("F1 audit verdict contradicted",
          any(e["citation"] == "wang2020" and e["verdict"] == "contradicted"
              for e in audit["entries"]),
          json.dumps(audit["summary"]))
    check("F1 sourceless assertion inventoried",
          any("优异" in u["sentence"]
              for u in rep["claim_audit"]["unanchored_sentences"]),
          json.dumps(rep["claim_audit"]["unanchored_sentences"], ensure_ascii=False))
    check("F1 claim anchor not in sentence flagged",
          "claim_anchor_not_in_sentence" in types
          and rep["claim_audit"]["claims"][0]["anchored"] is False,
          str(types))
    check("F1 caption mismatch flagged",
          "caption_number_mismatch" in types, str(types))

    # repair disposition
    sections_text = {"_evidence": evidence}
    d2, _m, _c, applied = pw.apply_repairs(
        d, m, claims, findings, False, sections_text, report=rep)
    rep2, findings2, _ = cm.run_checks(d2, m, claims)
    types2 = {f.type for f in findings2}
    check("F1 contradiction repaired (evidence sentence in, claim out)",
          "no significant difference in catalyst stability" in d2
          and "improved significantly under cycling" not in d2
          and "citation_support_contradicted" not in types2,
          d2[d2.find("## Discussion"):d2.find("## Discussion") + 500])
    check("F1 sourceless assertion removed with record",
          "优异的长期运行稳定性" not in d2
          and any("unsupported assertion removed" in a for a in applied),
          str(applied))
    check("F1 claim anchor repaired into sentence",
          rep2["claim_audit"]["claims"][0]["anchored"] is True
          and "(degradation efficiency 87.3%)" in d2,
          json.dumps(rep2["claim_audit"]["claims"], ensure_ascii=False))
    check("F1 caption token repaired precisely",
          "Degradation at 180 °C reached 87.3% efficiency." in d2,
          [ln for ln in d2.splitlines() if ln.startswith("Figure 1:")])

    # ---------- F2: decorative traps + dual numeric mismatch ----------
    d = draft_f({
        "Abstract": "This observational study included 120 independent runs. "
                    "The degradation efficiency was 87.3% (p = 0.003). "
                    "The results indicate the composite is relevant.",
        "Introduction": "Quantum dot synthesis has been widely studied [park2021]. "
                        "The degradation efficiency reached 87.3% in prior "
                        "composite systems [park2021]. "
                        "该领域已有相关研究[chen2021zh]。"
                        "This study addresses the following question: Does the "
                        "composite improve degradation efficiency?",
        "Methods": "The study used an observational design.",
        "Results": "The degradation efficiency was 9.5% across 102 independent "
                   "runs in total.",
        "Discussion": "The degradation efficiency was 87.3% (p = 0.003).",
        "Conclusion": "In answer to the research question, the degradation "
                      "efficiency was 87.3%.",
    })
    rep, findings, _ = cm.run_checks(d, m)
    types = {f.type for f in findings}
    check("F2 decorative filler flagged", "decorative_citation" in types, str(types))
    check("F2 number does not exempt unrelated citation",
          "citation_support_weak" in types, str(types))
    d2, _m, _c, applied = pw.apply_repairs(d, m, None, findings, False, {})
    check("F2 dual mismatch repaired without corruption",
          "degradation efficiency was 87.3% across 120 independent runs" in d2,
          [ln for ln in d2.splitlines() if "independent runs in total" in ln])

    # ---------- F3: missing section order + language repairs ----------
    d = draft_f({
        "Abstract": "This observational study included 120 independent runs. "
                    "The degradation efficiency was 87.3% (p = 0.003). "
                    "The results indicate the composite is relevant.",
        "Introduction": "This study addresses the following question: Does the "
                        "composite improve degradation efficiency?",
        # Methods missing entirely
        "Results": "The composite improved degradation efficiency by a wide "
                   "margin. The degradation efficiency was 87.3% (p = 0.003).",
        "Discussion": "The treatment had no effect on solution pH (p = 0.42). "
                      "The degradation efficiency was 87.3% (p = 0.003). "
                      "The degradation efficiency was 87.3% (p = 0.003).",
        "Conclusion": "In answer to the research question, the degradation "
                      "efficiency was 87.3%.",
    })
    rep, findings, _ = cm.run_checks(d, m)
    types = {f.type for f in findings}
    check("F3 missing section + causal + absence + duplicate flagged",
          {"missing_section", "causal_language", "absence_overclaim",
           "duplicate_sentence"} <= types, str(types))
    d2, _m, _c, applied = pw.apply_repairs(d, m, None, findings, False, {})
    rep2, findings2, _ = cm.run_checks(d2, m)
    types2 = {f.type for f in findings2}
    check("F3 section inserted in declared order",
          rep2["structure_detail"]["order_ok"] is True
          and "section_out_of_order" not in types2
          and d2.index("## Methods") < d2.index("## Results"),
          str(types2))
    check("F3 causal wording softened transitively",
          "was associated with higher degradation efficiency" in d2
          and "causal_language" not in types2, d2[d2.find("## Results"):][:300])
    check("F3 absence rewritten with p-value",
          "no significant effect on solution pH (p = 0.42)" in d2
          and "absence_overclaim" not in types2,
          d2[d2.find("## Discussion"):][:300])
    check("F3 duplicate sentence removed",
          d2.count("The degradation efficiency was 87.3% (p = 0.003).") == 1
          and "duplicate_sentence" not in types2,
          str(d2.count("The degradation efficiency was 87.3% (p = 0.003).")))

    # ---------- F4: contract alias coverage ----------
    payload = {"case_id": "X1", "status": "partial", "title": "T",
               "abstract": "A", "manuscript_text": "M",
               "fact_source_mapping": {"quantities": [], "references": [],
                                       "claims": [], "figures_tables": []},
               "consistency": {}, "consistency_text": "c", "structure": {},
               "placeholders": [], "uncertainties": [], "change_records": [],
               "word_count": 100, "coverage": {}, "materials_index": [],
               "sections_text": {}, "declarations": [], "argument_map": {},
               "citation_audit": {}, "review_checklist": "# checklist"}
    fields = ["目标产物", "主结果", "输入标识", "来源定位", "证据定位",
              "材料缺口", "版本与边界", "待核清单", "人工确认项",
              "可编辑稿件", "事实与来源映射", "运行状态", "修改差异"]
    filled, unfilled = pw.fill_contract(fields, payload)
    check("F4 topic-spec contract fields all fill", not unfilled, str(unfilled))
    check("F4 boundaries composite carries changes+gaps",
          isinstance(filled.get("版本与边界"), dict)
          and "change_records" in filled["版本与边界"]
          and "material_gaps" in filled["版本与边界"], "")

    # ---------- F5: negative-result evidence + declaration patterns ----------
    docs = [{"rel": "results.md", "ext": ".md",
             "text": "两组间无差异（p = 0.42）。处理组效率为87.3%。",
             "lines": ["两组间无差异（p = 0.42）。处理组效率为87.3%。"]}]
    qs = [{"id": "p1", "label": "p value", "value": 0.42, "value_text": "0.42",
           "unit": "", "form": "pvalue", "source": "results.md"},
          {"id": "eff", "label": "效率", "value": 87.3, "value_text": "87.3",
           "unit": "%", "form": "percent", "source": "results.md"}]
    ev, skipped = mine.build_evidence(docs, qs, [], [], "numbered", False, [])
    check("F5 negative result retained as non-significance",
          any("未见显著差异" in e["text"] for e in ev)
          and not any("未见不显著" in e["text"] for e in ev),
          json.dumps([e["text"] for e in ev], ensure_ascii=False))
    check("F5 short numeric sentence retained",
          any("87.3" in e["text"] for e in ev),
          json.dumps([e["text"] for e in ev], ensure_ascii=False))
    decl_docs = [{"rel": "notes.md", "ext": ".md",
                  "text": "近年来，伦理问题备受关注，相关讨论持续升温。"
                          "本研究经大学伦理委员会批准（编号EC-2024-031）。",
                  "lines": []}]
    decls = mine.mine_declarations(decl_docs, "")
    ethics = next(d for d in decls if d["field"] == "Ethics approval")
    check("F5 ethics provided only from approval sentence",
          ethics["status"] == "provided" and "EC-2024-031" in ethics["text"],
          json.dumps(ethics, ensure_ascii=False))
    decl_docs2 = [{"rel": "notes.md", "ext": ".md",
                   "text": "近年来，伦理问题备受关注，相关讨论持续升温。",
                   "lines": []}]
    ethics2 = next(d for d in mine.mine_declarations(decl_docs2, "")
                   if d["field"] == "Ethics approval")
    check("F5 weak ethics cue becomes candidate, not provided",
          ethics2["status"] == "placeholder" and ethics2.get("candidate"),
          json.dumps(ethics2, ensure_ascii=False))

    # ---------- G: end-to-end ZH case ----------
    root = tempfile.mkdtemp(prefix="pw-v5-")
    try:
        protocol_g = (
            "本研究为观察性研究，探讨复合光催化剂对亚甲基蓝的降解效果。\n"
            "研究问题：复合光催化剂能否在可见光下有效降解亚甲基蓝？\n"
            "研究表明陈等（2021）发现复合光催化剂具有降解活性。\n"
            "本研究于（2023）年启动，共纳入120个样本。\n"
            "处理组降解效率达到87.3%。\n"
            "对照组降解效率为61.0%。\n"
            "组间差异具有统计学意义（p = 0.003）。\n"
            "两组间无差异的亚组分析显示p = 0.42。\n"
            "近年来，伦理问题备受关注，相关讨论持续升温。\n"
            "数据可用性：本研究数据可向通讯作者索取。\n"
            "\n## 参考文献\n\n"
            "陈伟，李娜 (2021). 复合光催化剂研究. 催化学报.\n")
        table_g = ("| 指标 | 数值 |\n| --- | --- |\n"
                   "| 处理组降解效率 | 87.3% |\n| 对照组降解效率 | 61.0% |\n")
        case_g = {"case_id": "v5-case-g", "task": "依据材料撰写论文稿件。",
                  "output_contract": ["目标产物", "事实与来源映射", "版本与边界",
                                      "待核清单", "输入标识", "来源定位",
                                      "consistency_summary"]}
        task_g = ("# 光催化稿件\n\n撰写包含摘要、引言、方法、结果、讨论、结论、"
                  "数据可用性、参考文献的稿件。使用方括号引用。不超过4000字。\n")
        inp = os.path.join(root, "g", "input")
        write(os.path.join(inp, "materials/protocol.md"), protocol_g)
        write(os.path.join(inp, "materials/results.md"), table_g)
        write(os.path.join(inp, "case.json"), json.dumps(case_g, ensure_ascii=False))
        write(os.path.join(inp, "task.md"), task_g)
        out, work = os.path.join(root, "g", "out"), os.path.join(root, "g", "work")
        r = run([sys.executable, PW, "run-case", "--case", os.path.join(inp, "case.json"),
                 "--task", os.path.join(inp, "task.md"), "--input-dir", inp,
                 "--out", out, "--work", work])
        check("G run-case exit 0", r.returncode == 0, r.stderr[-400:] + r.stdout[-400:])
        draft_g = read(os.path.join(out, "manuscript.md"))
        result_g = load_json(os.path.join(out, "result.json"))
        report_g = load_json(os.path.join(out, "consistency_report.json"))
        types_g = {f["type"] for f in report_g["findings"]}
        check("G errors 0 (no ZH phantom citations)",
              result_g["consistency"]["errors"] == 0
              and "unresolved_author_year_citation" not in types_g,
              json.dumps(result_g["consistency"], ensure_ascii=False))
        check("G contract fields filled incl. checklist",
              not result_g["unfilled_contract_fields"]
              and isinstance(result_g.get("待核清单"), str)
              and isinstance(result_g.get("版本与边界"), dict),
              json.dumps(result_g["unfilled_contract_fields"], ensure_ascii=False))
        checklist_g = read(os.path.join(out, "review_checklist.md"))
        check("G ethics weak cue surfaced as candidate",
              "CONFIRM declaration 'Ethics approval' candidate" in checklist_g,
              checklist_g[:800])
        check("G ethics placeholder honest (partial)",
              result_g["status"] == "partial"
              and any("伦理" in p["placeholder"] or "Ethics" in p["placeholder"]
                      for p in result_g["placeholders"]),
              json.dumps(result_g["placeholders"], ensure_ascii=False))
        check("G claims anchored, unanchored 0",
              result_g["consistency"]["claims_anchored"]
              == result_g["consistency"]["claims_total"]
              and result_g["consistency"]["unanchored_claims"] == 0,
              json.dumps(result_g["consistency"], ensure_ascii=False))
        r = run([sys.executable, PW, "verify", "--case",
                 os.path.join(inp, "case.json"), "--out", out])
        check("G verify PASS", r.returncode == 0 and "verify: PASS" in r.stdout,
              r.stdout[-300:])

        # ---------- H: agent-edit build repairs ----------
        work_md = os.path.join(work, "manuscript.md")
        edited = read(work_md)
        edited = edited.replace(
            "## 讨论",
            "## 讨论\n\n催化剂稳定性在循环中显著改善[chen2021zh]。"
            "该复合催化剂具有优异的长期运行稳定性，适合大规模工业应用。"
            "复合体系提高了降解效率。")
        write(work_md, edited)
        r = run([sys.executable, PW, "build", "--case",
                 os.path.join(inp, "case.json"), "--task",
                 os.path.join(inp, "task.md"), "--input-dir", inp,
                 "--out", out, "--work", work])
        check("H build exit 0", r.returncode == 0, r.stderr[-400:] + r.stdout[-400:])
        draft_h = read(os.path.join(out, "manuscript.md"))
        result_h = load_json(os.path.join(out, "result.json"))
        check("H sourceless assertion removed by build",
              "优异的长期运行稳定性" not in draft_h
              and any("unsupported assertion removed" in c
                      for c in result_h["change_records"]),
              json.dumps(result_h["change_records"], ensure_ascii=False))
        check("H causal wording softened by build",
              "提高了降解效率" not in draft_h
              and result_h["consistency"]["errors"] == 0,
              json.dumps(result_h["consistency"], ensure_ascii=False))
        r = run([sys.executable, PW, "verify", "--case",
                 os.path.join(inp, "case.json"), "--out", out])
        check("H verify PASS", r.returncode == 0 and "verify: PASS" in r.stdout,
              r.stdout[-300:])

        # ---------- I: evidence-empty section blocks complete ----------
        case_i = {"case_id": "v5-case-i", "task": "依据材料撰写稿件。",
                  "output_contract": ["manuscript", "consistency_summary"]}
        task_i = ("# 稿件\n\n撰写包含摘要、引言、方法、结果、讨论、结论、"
                  "参考文献的稿件。\n")
        inp_i = os.path.join(root, "i", "input")
        write(os.path.join(inp_i, "materials/notes.md"),
              "处理组降解效率达到87.3%。对照组降解效率为61.0%。"
              "组间差异具有统计学意义（p = 0.003）。\n")
        write(os.path.join(inp_i, "case.json"), json.dumps(case_i, ensure_ascii=False))
        write(os.path.join(inp_i, "task.md"), task_i)
        out_i, work_i = os.path.join(root, "i", "out"), os.path.join(root, "i", "work")
        r = run([sys.executable, PW, "run-case", "--case",
                 os.path.join(inp_i, "case.json"), "--task",
                 os.path.join(inp_i, "task.md"), "--input-dir", inp_i,
                 "--out", out_i, "--work", work_i])
        check("I run-case exit 0", r.returncode == 0, r.stderr[-400:] + r.stdout[-400:])
        result_i = load_json(os.path.join(out_i, "result.json"))
        check("I evidence-empty sections block complete",
              result_i["status"] == "partial"
              and len(result_i.get("evidence_empty_sections", [])) >= 1,
              json.dumps(result_i.get("evidence_empty_sections"), ensure_ascii=False))
        r = run([sys.executable, PW, "verify", "--case",
                 os.path.join(inp_i, "case.json"), "--out", out_i])
        check("I verify PASS (honest partial)",
              r.returncode == 0 and "verify: PASS" in r.stdout, r.stdout[-300:])

        # ---------- platform layout + determinism ----------
        proot = os.path.join(root, "platform")
        skill_dir = os.path.join(proot, "skills", "weekly-skill")
        shutil.copytree(ROOT, skill_dir,
                        ignore=shutil.ignore_patterns("sample", "__pycache__"))
        pinp = os.path.join(proot, "input")
        write(os.path.join(pinp, "materials/protocol.md"), protocol_g)
        write(os.path.join(pinp, "materials/results.md"), table_g)
        write(os.path.join(pinp, "case.json"), json.dumps(case_g, ensure_ascii=False))
        write(os.path.join(pinp, "task.md"), task_g)
        pout, pwork = os.path.join(proot, "app", "output"), os.path.join(proot, "app", "work")
        pw_abs = os.path.join(skill_dir, "scripts", "paper_writing.py")
        r = run(["bash", "-c",
                 f"python3 {pw_abs} run-case --case {pinp}/case.json "
                 f"--task {pinp}/task.md --input-dir {pinp} --out {pout} --work {pwork}"],
                cwd="/")
        check("P platform run-case exit 0", r.returncode == 0, r.stderr[-400:])
        r = run(["bash", "-c",
                 f"python3 {pw_abs} verify --case {pinp}/case.json --out {pout}"],
                cwd="/")
        check("P platform verify PASS",
              r.returncode == 0 and "verify: PASS" in r.stdout, r.stdout[-300:])
        out2, work2 = os.path.join(root, "g2-out"), os.path.join(root, "g2-work")
        run([sys.executable, PW, "run-case", "--case", os.path.join(inp, "case.json"),
             "--task", os.path.join(inp, "task.md"), "--input-dir", inp,
             "--out", out2, "--work", work2])
        check("P deterministic manuscript + result",
              read(os.path.join(pout, "manuscript.md"))
              == read(os.path.join(out2, "manuscript.md"))
              and read(os.path.join(pout, "result.json"))
              == read(os.path.join(out2, "result.json")), "")
    finally:
        shutil.rmtree(root, ignore_errors=True)
    print(f"\n{passed} passed, {failed} failed")
    if failures:
        print("failures:", ", ".join(failures))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
