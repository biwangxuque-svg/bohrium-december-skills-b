#!/usr/bin/env python3
"""v4 ground-truth suite: argument structure, citation support,
revision mode, bilingual abstract + length targeting, primary
outcome selection. All materials are synthetic with planted truth.
Run from the package root: python3 sample/selftest_v4.py
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PW = os.path.join(ROOT, "scripts", "paper_writing.py")
CM = os.path.join(ROOT, "scripts", "check_manuscript.py")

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


def run_case(root, case, task_md, materials):
    inp = os.path.join(root, "input")
    for rel, text in materials.items():
        write(os.path.join(inp, rel), text)
    write(os.path.join(inp, "case.json"), json.dumps(case, ensure_ascii=False))
    write(os.path.join(inp, "task.md"), task_md)
    out, work = os.path.join(root, "out"), os.path.join(root, "work")
    r = run([sys.executable, PW, "run-case", "--case", os.path.join(inp, "case.json"),
             "--task", os.path.join(inp, "task.md"), "--input-dir", inp,
             "--out", out, "--work", work])
    return r, inp, out, work


def load_json(path):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def read(path):
    with open(path, encoding="utf-8") as fh:
        return fh.read()


ZH_PROTOCOL = (
    "本研究为观察性研究，探讨复合光催化剂对亚甲基蓝的降解效果。\n"
    "研究问题：复合光催化剂能否在可见光下有效降解亚甲基蓝？\n"
    "既往研究报道了相似的降解速率[chen2021]。\n"
    "已有研究表明光催化降解是去除有机染料的常用路径[chen2021]。\n"
    "然而，复合体系在重复使用中的稳定性尚不明确。\n"
    "本研究共纳入120个样本，在相同条件下完成独立运行。\n"
    "处理组降解效率达到87.3%。\n"
    "对照组降解效率为61.0%。\n"
    "组间差异具有统计学意义（p = 0.003）。\n"
    "反应温度为180°C。\n"
    "本研究的局限在于仅使用一种染料和一种光源。\n"
    "数据可用性：本研究数据可向通讯作者索取。\n"
    "\n## 参考文献\n\n"
    "[chen2021] Chen, L., Wu, H. (2021). Visible-light photocatalysis for dye removal. "
    "Journal of Sample Catalysis. DOI: 10.0000/example.chen2021\n"
    "[park2021] Park, J., Kim, S. (2021). Stability of composite photocatalysts under cycling. "
    "Sample Materials Letters. DOI: 10.0000/example.park2021\n"
)

ZH_TABLE = (
    "| 指标 | 数值 |\n| --- | --- |\n"
    "| 处理组降解效率 | 87.3% |\n"
    "| 对照组降解效率 | 61.0% |\n"
    "| 反应温度 | 180 °C |\n"
)


def main():
    root = tempfile.mkdtemp(prefix="pw-v4-")
    try:
        # ---------- Case A: argument structure + citation support ----------
        case_a = {"case_id": "v4-case-a",
                  "task": "依据材料撰写论文稿件。",
                  "output_contract": ["manuscript", "abstract", "fact_source_mapping",
                                      "consistency_summary", "argument_map",
                                      "citation_audit", "coverage"]}
        task_a = ("# 光催化稿件\n\n撰写包含摘要、引言、方法、结果、讨论、结论、"
                  "数据可用性、参考文献的稿件。使用方括号引用。不超过4000字。\n")
        r, inp, out, work = run_case(
            os.path.join(root, "a"), case_a, task_a,
            {"materials/protocol.md": ZH_PROTOCOL, "materials/results.md": ZH_TABLE,
             "materials/fig1.txt": "Figure 1: 处理组降解效率（87.3%）随辐照时间变化。\n"})
        check("A run-case exit 0", r.returncode == 0, r.stderr[-400:] + r.stdout[-400:])
        draft = read(os.path.join(out, "manuscript.md"))
        result = load_json(os.path.join(out, "result.json"))
        report = load_json(os.path.join(out, "consistency_report.json"))
        types = {f["type"] for f in report["findings"]}
        check("A errors 0", result["consistency"]["errors"] == 0,
              json.dumps(result["consistency"], ensure_ascii=False))
        check("A comparison narrative in Results",
              "结果显示" in draft and "87.3" in draft and "43.11" in draft,
              draft[:800])
        check("A no decorative citation findings",
              "decorative_citation" not in types, str(types))
        check("A no weak-support findings (evidence-bound)",
              "citation_support_weak" not in types, str(types))
        check("A abstract elements complete",
              "abstract_missing_element" not in types, str(types))
        check("A discussion interpretation present",
              "discussion_no_interpretation" not in types, str(types))
        check("A results comparison gate passes",
              "results_no_comparison" not in types, str(types))
        check("A chen2021 cited with content",
              "[chen2021]" in draft, draft[:800])
        check("A park2021 not decoratively cited",
              "相关研究为本课题提供了背景依据" not in draft, draft[:800])
        amap = load_json(os.path.join(out, "argument_map.json"))
        roles = {x["role"] for x in amap["results"]}
        check("A argument map has primary+comparator+derived",
              {"primary outcome", "comparator", "derived change"} <= roles,
              json.dumps(amap["results"], ensure_ascii=False))
        check("A argument map in contract result",
              isinstance(result.get("argument_map"), dict), "")
        audit = load_json(os.path.join(out, "citation_audit.json"))
        check("A citation audit supported >= 1",
              audit["summary"]["supported"] >= 1, json.dumps(audit["summary"]))
        check("A citation audit unverified == 0",
              audit["summary"]["unverified"] == 0, json.dumps(audit["summary"]))
        check("A section briefs written",
              os.path.exists(os.path.join(work, "section_briefs.md"))
              and "Must-include claims" in read(os.path.join(work, "section_briefs.md")), "")
        check("A observational limitation is fact-based",
              "观察性设计" in draft and "残余混杂" in draft, draft[-1200:])
        r = run([sys.executable, PW, "verify", "--case",
                 os.path.join(inp, "case.json"), "--out", out])
        check("A verify PASS", r.returncode == 0 and "verify: PASS" in r.stdout,
              r.stdout[-300:])
        # determinism
        out2, work2 = os.path.join(root, "a2-out"), os.path.join(root, "a2-work")
        run([sys.executable, PW, "run-case", "--case", os.path.join(inp, "case.json"),
             "--task", os.path.join(inp, "task.md"), "--input-dir", inp,
             "--out", out2, "--work", work2])
        check("A deterministic manuscript",
              read(os.path.join(out, "manuscript.md")) ==
              read(os.path.join(out2, "manuscript.md")), "")

        # ---------- Case B: revision mode keeps the author's draft ----------
        prior = (
            "# 复合光催化剂降解亚甲基蓝的研究\n\n"
            "## 摘要\n\n本研究采用观察性设计，共纳入120个样本。处理组降解效率为83.7%，"
            "组间差异具有统计学意义（p = 0.003）。结果提示该复合光催化剂具有应用前景。\n\n"
            "## 引言\n\n既往研究报道了相似的降解速率[chen2021]。本研究旨在回答以下问题："
            "复合光催化剂能否在可见光下有效降解亚甲基蓝？\n\n"
            "## 方法\n\n本研究共纳入120个样本，在相同条件下完成独立运行，反应温度为180°C。\n\n"
            "## 结果\n\n处理组降解效率达到83.7%，对照组降解效率为61.0%。"
            "组间差异具有统计学意义（p = 0.003）。相关工作见[wang2022]。\n\n"
            "## 讨论\n\n处理组降解效率为83.7%，这一结果与研究问题直接相关。"
            "与既往研究一致的是，本研究同样观察到较高的降解效率。本研究为观察性设计，结论限于关联层面。\n\n"
            "## 结论\n\n针对研究问题，处理组降解效率为83.7%。结论仅基于所提供的材料。\n\n"
            "## 数据可用性\n\n数据可用性：本研究数据可向通讯作者索取。\n\n"
            "## 参考文献\n\n"
            "[chen2021] Chen, L., Wu, H. (2021). Visible-light photocatalysis for dye removal. "
            "Journal of Sample Catalysis. DOI: 10.0000/example.chen2021\n")
        case_b = {"case_id": "v4-case-b",
                  "task": "修改稿件：依据材料校对并修正给定稿件，保留改动记录。",
                  "output_contract": ["manuscript", "fact_source_mapping",
                                      "consistency_summary", "change_records"]}
        task_b = ("# 改稿任务\n\n请修改材料中的稿件：核对数值与引用，修正错误，"
                  "保留章节结构并记录改动。\n")
        r, inp_b, out_b, work_b = run_case(
            os.path.join(root, "b"), case_b, task_b,
            {"materials/protocol.md": ZH_PROTOCOL, "materials/results.md": ZH_TABLE,
             "materials/draft.md": prior})
        check("B run-case exit 0", r.returncode == 0, r.stderr[-400:] + r.stdout[-400:])
        draft_b = read(os.path.join(out_b, "manuscript.md"))
        result_b = load_json(os.path.join(out_b, "result.json"))
        check("B prior draft used as base (author sentence kept)",
              "具有应用前景" in draft_b, draft_b[:600])
        check("B wrong number repaired to manifest value",
              "83.7" not in draft_b and "87.3" in draft_b, draft_b[:800])
        check("B phantom citation removed", "[wang2022]" not in draft_b, "")
        check("B errors 0 after repair",
              result_b["consistency"]["errors"] == 0,
              json.dumps(result_b["consistency"], ensure_ascii=False))
        check("B revision mode in change records",
              any("Revision mode" in c for c in result_b["change_records"]),
              json.dumps(result_b["change_records"], ensure_ascii=False))
        claims_b = load_json(os.path.join(out_b, "claims.json"))["claims"]
        check("B ledger built from draft sentences (original 83.7 claim kept)",
              any("83.7" in c["statement"] for c in claims_b),
              json.dumps([c["statement"][:40] for c in claims_b], ensure_ascii=False))
        check("B prior draft excluded from evidence mining (no 83.7 conflict)",
              not any(q.get("conflicted") and 83.7 in [q["value"]] + list(q.get("alt_values", []))
                      for q in load_json(os.path.join(out_b, "manifest.json"))["quantities"]),
              "")

        # ---------- Case C: bilingual abstract + length targeting ----------
        filler = []
        topics = ["降解速率", "催化活性", "循环稳定性", "光吸收范围", "载流子分离效率",
                  "表面积", "孔径分布", "晶体结构", "元素组成", "热稳定性"]
        for i, t in enumerate(topics):
            filler.append(f"既往研究表明，复合光催化剂的{t}与可见光响应密切相关，"
                          f"相关工作为本研究提供了方法学参考[chen2021]。")
            filler.append(f"本研究在第{i + 1}组实验中记录了{t}的变化趋势，"
                          f"处理组降解效率达到87.3%，对照组为61.0%。")
            filler.append(f"讨论{t}时需要考虑光源强度与染料浓度的影响，"
                          f"本研究在相同条件下完成独立运行以控制变量。")
        protocol_c = ZH_PROTOCOL + "\n" + "\n".join(filler) + "\n"
        case_c = {"case_id": "v4-case-c",
                  "task": "撰写稿件并提供双语摘要。",
                  "output_contract": ["manuscript", "abstract", "consistency_summary"]}
        task_c = ("# 双语摘要稿件\n\n撰写包含摘要、引言、方法、结果、讨论、结论、"
                  "数据可用性、参考文献的稿件，摘要需提供双语摘要（中文摘要与英文摘要）。"
                  "全文不超过1200字。\n")
        r, _inp_c, out_c, _work_c = run_case(
            os.path.join(root, "c"), case_c, task_c,
            {"materials/protocol.md": protocol_c, "materials/results.md": ZH_TABLE})
        check("C run-case exit 0", r.returncode == 0, r.stderr[-400:] + r.stdout[-400:])
        draft_c = read(os.path.join(out_c, "manuscript.md"))
        result_c = load_json(os.path.join(out_c, "result.json"))
        check("C bilingual abstract present",
              "**Abstract (English)**" in draft_c, draft_c[:900])
        check("C both abstracts carry the primary number",
              draft_c.count("87.3") >= 3, draft_c[:900])
        wc = result_c["structure"]["word_count_excl_references"]
        check("C length targeting reaches >=60% of limit", wc >= 720,
              f"word_count={wc}")
        check("C length within limit", wc <= 1200, f"word_count={wc}")
        check("C errors 0", result_c["consistency"]["errors"] == 0,
              json.dumps(result_c["consistency"], ensure_ascii=False))

        # ---------- Case D: checker gates on planted defects ----------
        manifest_d = {
            "design": {"type": "observational", "causal_claims_allowed": False,
                       "research_questions": [{"id": "RQ1",
                                                "text": "复合光催化剂能否降解亚甲基蓝？",
                                                "keywords": ["降解", "亚甲基蓝"]}]},
            "quantities": [
                {"id": "eff", "label": "处理组降解效率", "value": 87.3, "unit": "%",
                 "form": "percent", "source": "materials/results.md",
                 "pattern": "处理组降解效率[^0-9]*([0-9.]+)"},
                {"id": "base", "label": "对照组降解效率", "value": 61.0, "unit": "%",
                 "form": "percent", "source": "materials/results.md",
                 "pattern": "对照组降解效率[^0-9]*([0-9.]+)"},
                {"id": "temp", "label": "反应温度", "value": 180, "unit": "°C",
                 "form": "value", "source": "materials/results.md",
                 "pattern": "反应温度[^0-9]*([0-9.]+)"}],
            "derived": [{"id": "rel", "label": "相对变化", "value": 43.11,
                         "formula": "(eff - base) / base * 100", "unit": "%",
                         "tolerance": 0.05,
                         "pattern": "相对变化[^0-9]*([0-9.]+)",
                         "source": "computed"}],
            "references": [
                {"key": "chen2021", "authors": "Chen, L., Wu, H", "year": 2021,
                 "title": "Visible-light photocatalysis for dye removal",
                 "venue": "Journal of Sample Catalysis", "source": "materials"},
                {"key": "smith2020", "authors": "Smith, J., Doe, A", "year": 2020,
                 "title": "Kinetic modelling of heterogeneous photocatalysts",
                 "venue": "Journal of Sample Catalysis", "source": "materials"}],
            "citation_style": "bracket_key",
            "required_sections": [
                {"name": n, "aliases": a} for n, a in (
                    ("Abstract", ["摘要"]), ("Introduction", ["引言"]),
                    ("Methods", ["方法"]), ("Results", ["结果"]),
                    ("Discussion", ["讨论"]), ("Conclusion", ["结论"]),
                    ("References", ["参考文献"]))],
            "declarations": [], "figures": [], "tables": [],
            "glossary": [], "abbreviations": [], "limits": {},
        }
        flawed = (
            "# 标题\n\n## 摘要\n\n处理组降解效率为87.3%。\n\n"
            "## 引言\n\n相关研究为本课题提供了背景依据[chen2021]。"
            "The reaction temperature control matters for the experiment [smith2020]."
            "本研究旨在回答以下问题：复合光催化剂能否降解亚甲基蓝？\n\n"
            "## 方法\n\n本研究共纳入样本并完成运行。\n\n"
            "## 结果\n\n处理组降解效率为87.3%。变化幅度为43.11%。\n\n"
            "## 讨论\n\n处理组降解效率为87.3%。\n\n"
            "## 结论\n\n针对研究问题，处理组降解效率为87.3%。\n\n"
            "## 参考文献\n\n"
            "[chen2021] Chen, L., Wu, H. (2021). Visible-light photocatalysis for dye removal. Journal of Sample Catalysis.\n"
            "[smith2020] Smith, J., Doe, A. (2020). Kinetic modelling of heterogeneous photocatalysts. Journal of Sample Catalysis.\n")
        ddir = os.path.join(root, "d")
        write(os.path.join(ddir, "manifest.json"), json.dumps(manifest_d, ensure_ascii=False))
        write(os.path.join(ddir, "flawed.md"), flawed)
        r = run([sys.executable, CM, os.path.join(ddir, "flawed.md"),
                 os.path.join(ddir, "manifest.json"),
                 "--out", os.path.join(ddir, "rep.json")])
        rep = load_json(os.path.join(ddir, "rep.json"))
        ftypes = {f["type"] for f in rep["findings"]}
        check("D decorative citation flagged", "decorative_citation" in ftypes, str(ftypes))
        check("D weak support flagged (temperature sentence, kinetics ref)",
              "citation_support_weak" in ftypes, str(ftypes))
        check("D abstract element flagged", "abstract_missing_element" in ftypes, str(ftypes))
        check("D discussion interpretation flagged",
              "discussion_no_interpretation" in ftypes, str(ftypes))
        check("D results comparison flagged", "results_no_comparison" in ftypes, str(ftypes))

        fixed = (
            "# 标题\n\n## 摘要\n\n本研究采用观察性设计，共纳入样本并完成运行。"
            "处理组降解效率为87.3%，高于对照组降解效率的61.0%，相对变化为43.11%。"
            "结果提示该复合光催化剂与亚甲基蓝降解相关。\n\n"
            "## 引言\n\n既往研究表明光催化降解是去除有机染料的常用路径[chen2021]。"
            "异相光催化剂的动力学建模为本研究提供了比较框架[smith2020]。"
            "本研究旨在回答以下问题：复合光催化剂能否降解亚甲基蓝？\n\n"
            "## 方法\n\n本研究采用观察性设计，共纳入样本，在相同条件下完成运行并测定降解效率。\n\n"
            "## 结果\n\n结果显示，处理组降解效率为87.3%，高于对照组降解效率的61.0%，相对变化为43.11%。\n\n"
            "## 讨论\n\n主要发现提示处理组降解效率达到87.3%。与既往研究一致的是，光催化降解路径在本研究中同样有效[chen2021]。"
            "本研究为观察性设计，残余混杂限制了因果解释。\n\n"
            "## 结论\n\n针对研究问题，处理组降解效率为87.3%，相对变化为43.11%。结论仅基于所提供的材料。\n\n"
            "## 参考文献\n\n"
            "[chen2021] Chen, L., Wu, H. (2021). Visible-light photocatalysis for dye removal. Journal of Sample Catalysis.\n"
            "[smith2020] Smith, J., Doe, A. (2020). Kinetic modelling of heterogeneous photocatalysts. Journal of Sample Catalysis.\n")
        write(os.path.join(ddir, "fixed.md"), fixed)
        r = run([sys.executable, CM, os.path.join(ddir, "fixed.md"),
                 os.path.join(ddir, "manifest.json"),
                 "--out", os.path.join(ddir, "rep2.json")])
        rep2 = load_json(os.path.join(ddir, "rep2.json"))
        ftypes2 = {f["type"] for f in rep2["findings"]}
        check("D fixed draft clears v4 gates",
              not ({"decorative_citation", "citation_support_weak",
                    "abstract_missing_element", "discussion_no_interpretation",
                    "results_no_comparison"} & ftypes2), str(ftypes2))
        check("D fixed draft zero errors", rep2["summary"]["errors"] == 0,
              json.dumps(rep2["summary"]))

        # ---------- Case E: primary outcome selection beats alphabetical ----------
        case_e = {"case_id": "v4-case-e",
                  "task": "依据材料撰写稿件。",
                  "output_contract": ["manuscript", "abstract", "consistency_summary"]}
        protocol_e = (
            "本研究为实验研究，探讨复合光催化剂对亚甲基蓝的降解效果。\n"
            "研究问题：复合光催化剂能否提高亚甲基蓝降解效率？\n"
            "吸光度为0.42。\n"
            "处理组降解效率达到87.3%。\n"
            "对照组降解效率为61.0%。\n"
            "组间差异具有统计学意义（p = 0.003）。\n"
            "数据可用性：本研究数据可向通讯作者索取。\n")
        r, _inp_e, out_e, _work_e = run_case(
            os.path.join(root, "e"), case_e, task_a,
            {"materials/protocol.md": protocol_e, "materials/results.md": ZH_TABLE})
        check("E run-case exit 0", r.returncode == 0, r.stderr[-400:] + r.stdout[-400:])
        amap_e = load_json(os.path.join(out_e, "argument_map.json"))
        primary = next((x for x in amap_e["results"] if x["role"] == "primary outcome"), {})
        check("E primary outcome is degradation efficiency, not absorbance",
              "降解效率" in primary.get("label", ""), json.dumps(primary, ensure_ascii=False))
        draft_e = read(os.path.join(out_e, "manuscript.md"))
        abstract_e = draft_e.split("## 引言")[0]
        check("E abstract headlines primary with derived change",
              "87.3" in abstract_e and "43.11" in abstract_e, abstract_e[:600])

        # ---------- platform layout: fresh shells, cwd=/ ----------
        proot = os.path.join(root, "platform")
        skill_dir = os.path.join(proot, "skills", "weekly-skill")
        shutil.copytree(ROOT, skill_dir,
                        ignore=shutil.ignore_patterns("sample", "__pycache__"))
        pinp = os.path.join(proot, "input")
        for rel, text in {"materials/protocol.md": ZH_PROTOCOL,
                          "materials/results.md": ZH_TABLE}.items():
            write(os.path.join(pinp, rel), text)
        write(os.path.join(pinp, "case.json"), json.dumps(case_a, ensure_ascii=False))
        write(os.path.join(pinp, "task.md"), task_a)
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
    finally:
        shutil.rmtree(root, ignore_errors=True)
    print(f"\n{passed} passed, {failed} failed")
    if failures:
        print("failures:", ", ".join(failures))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
