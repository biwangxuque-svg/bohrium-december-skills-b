#!/usr/bin/env python3
"""v3 truth suite: mechanical mining end-to-end on a synthetic case.

Builds a multi-source case in a temp dir (two consistent A-tier papers,
one A-tier paper contradicting under different conditions, a preprint
on mechanism, a vendor claim, an off-topic record, a duplicate, and an
unreadable PDF), then asserts mining, screening reconciliation,
verbatim anchoring, conflict adjudication, contract filling (incl.
Chinese fields), ablation metrics, repair behaviour, determinism and
platform-layout execution. All sources are synthetic and labelled so.
"""
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
DRIVER = HERE.parent / "research_ledger.py"
FAILURES = []


def check(name, cond, detail=""):
    mark = "PASS" if cond else "FAIL"
    print(f"{mark} {name}" + (f" — {detail}" if detail and not cond else ""))
    if not cond:
        FAILURES.append(name)


def run(cmd, cwd=None):
    r = subprocess.run(cmd, capture_output=True, text=True, cwd=cwd)
    return r.returncode, r.stdout + r.stderr


PAPER_A = """# 磁性纳米颗粒吸附剂去除磷酸盐的受控实验研究 (synthetic sample)
Journal of Environmental Materials, 2025. DOI: 10.1234/jem.2025.001

## 方法
本研究采用随机对照设计，样本量 n=48，设置对照组与三组重复实验，测量磷酸盐去除率。

## 结果
结果表明，磁性纳米颗粒吸附剂在 pH 6.5 条件下对磷酸盐的去除率达到 92%，显著高于对照组。吸附容量为 38.5 mg/L，统计显著性 p < 0.01，置信区间为 [89%, 95%]。
"""

PAPER_B = """# 湖泊水体中磁性吸附剂的磷酸盐去除效果 (synthetic sample)
环境科学学报，2024。DOI: 10.5678/es.2024.042

## 结果
实验测量显示，该吸附剂在湖泊水体中去除率达到 88%，与受控条件结果一致。研究发现吸附过程在 30 min 内达到平衡，重复实验结果稳定，样本 n=24。
"""

PAPER_C = """# 真实污水基质中磁性吸附剂性能衰减研究 (synthetic sample)
水处理技术期刊，2025。DOI: 10.9012/wt.2025.007

## 结果
结果表明，在高离子强度真实污水条件下，去除率从 91% 下降至 54%，吸附性能显著降低。研究观察到共存离子竞争吸附是主要原因，样本量 n=36，设置对照组。
"""

PREPRINT_D = """# 磁性纳米颗粒吸附磷酸盐的表面络合机制 (synthetic sample)
arXiv:2501.00001 [preprint]

## 机制分析
研究发现磷酸盐通过表面络合机制吸附于铁氧化物表面，吸附强度随 pH 变化：pH 低于 7 时表面正电荷增强吸附，pH 高于 9 时吸附显著降低。实验测量了不同 pH 下的吸附等温线，样本 n=18。
"""

VENDOR_E = """# 高效磷去除产品解决方案 (synthetic sample)
某环保科技有限公司产品宣传材料。

本公司产品去除率高达 99.9%，效果行业领先，欢迎咨询采购。
"""

OFFTOPIC_F = """# 钙钛矿太阳能电池效率研究 (synthetic sample)
光伏学报，2025。

结果表明钙钛矿电池转换效率达到 26%，显著高于上一代产品。
"""


def build_case(root):
    inp = root / "input"
    inp.mkdir(parents=True)
    case = {
        "case_id": "DR-V3-TEST-001",
        "research_question":
            "磁性纳米颗粒吸附剂去除水中磷酸盐的实际效果、影响机制与"
            "适用边界是什么？与传统化学沉淀相比如何？",
        "output_contract": {
            "研究问题": "string",
            "问题拆解": "array",
            "检索覆盖": "object",
            "证据矩阵": "string (file)",
            "证据回链": "array",
            "冲突证据": "object",
            "综合结论": "array",
            "研究空白": "array",
            "不确定性": "object",
            "建议方案": "array",
            "指标": "object",
            "journal_submission_id": "string (deliberately unfillable)",
        },
    }
    (inp / "case.json").write_text(
        json.dumps(case, ensure_ascii=False, indent=2), encoding="utf-8")
    (inp / "task.md").write_text(
        "# 深度研究任务 (synthetic)\n\n"
        "研究问题：磁性纳米颗粒吸附剂去除水中磷酸盐的实际效果、影响机制与"
        "适用边界是什么？与传统化学沉淀相比如何？\n\n"
        "有界建议场景：建议在湖泊治理试点中采用磁性吸附剂替代化学沉淀，"
        "前提是结论有证据支持。约束：试点预算上限为 50 万元，"
        "不得超出证据范围承诺去除率。\n",
        encoding="utf-8")
    (inp / "paper-a.md").write_text(PAPER_A, encoding="utf-8")
    (inp / "paper-b.md").write_text(PAPER_B, encoding="utf-8")
    (inp / "paper-c.md").write_text(PAPER_C, encoding="utf-8")
    (inp / "preprint-d.md").write_text(PREPRINT_D, encoding="utf-8")
    (inp / "vendor-e.md").write_text(VENDOR_E, encoding="utf-8")
    (inp / "offtopic-f.md").write_text(OFFTOPIC_F, encoding="utf-8")
    (inp / "dup-g.md").write_text(PAPER_B, encoding="utf-8")
    (inp / "broken-h.pdf").write_bytes(b"%PDF-1.4 not a real pdf at all")
    return inp


def main():
    tmp = Path(tempfile.mkdtemp(prefix="dr-v3-"))
    inp = build_case(tmp)
    work, out = tmp / "work", tmp / "out"
    rc, log = run([sys.executable, str(DRIVER), "run-case",
                   "--case", str(inp / "case.json"),
                   "--input-dir", str(inp),
                   "--work-dir", str(work), "--out-dir", str(out)])
    check("T1 run-case exit 0", rc == 0, log[-400:])
    result = json.loads((out / "result.json").read_text(encoding="utf-8"))
    ledger = json.loads((work / "ledger.json").read_text(encoding="utf-8"))
    coverage = json.loads((out / "coverage.json").read_text(encoding="utf-8"))

    check("T1 only unfillable field unfilled",
          result["unfilled_contract_fields"] == ["journal_submission_id"],
          str(result["unfilled_contract_fields"]))
    for f in ("研究问题", "问题拆解", "检索覆盖", "证据矩阵", "证据回链",
              "冲突证据", "综合结论", "研究空白", "不确定性", "指标"):
        check(f"T1 Chinese contract field filled: {f}",
              result.get(f) not in (None, "", []))
    check("T1 status partial only via unfillable",
          result["status"] == "partial" and
          result["evidence"]["validation_problems"] == [],
          f"status={result['status']} problems="
          f"{result['evidence']['validation_problems']}")

    sqs = ledger["sub_questions"]
    check("T2 decomposition >=4 incl comparison",
          len(sqs) >= 4 and any("对照" in s["question"] or "相比" in s["question"]
                                for s in sqs),
          str([s["question"] for s in sqs]))
    check("T2 dependencies declared",
          any(s["depends_on"] for s in sqs))

    recs = {r["id"]: r for r in ledger["records"]}
    disps = sorted(r["disposition"] for r in recs.values())
    check("T3 screening dispositions cover all kinds",
          disps.count("included") >= 4 and "duplicate" in disps and
          "unreadable" in disps and "excluded" in disps, str(disps))
    recon = all(
        (coverage["sub_questions"][sid]["search"]["screened"] ==
         coverage["sub_questions"][sid]["search"]["included"] +
         coverage["sub_questions"][sid]["search"]["excluded"])
        for sid in coverage["sub_question_order"])
    check("T3 screening reconciles per SQ", recon)

    material_text = {}
    for name in ("paper-a.md", "paper-b.md", "paper-c.md", "preprint-d.md",
                 "vendor-e.md", "offtopic-f.md", "dup-g.md"):
        material_text[name] = (inp / name).read_text(encoding="utf-8")
    src_file = {}
    for s in ledger["sources"]:
        for name in material_text:
            if s["title"] and s["title"][:12] in material_text[name]:
                src_file[s["source_id"]] = name
    verbatim_ok = True
    for e in ledger["evidence"]:
        fname = src_file.get(e["source_id"])
        if fname and e["quote"] not in material_text[fname]:
            verbatim_ok = False
    check("T4 every quote verbatim in its source", verbatim_ok)
    check("T4 evidence anchored (locator+quote)",
          all(e["locator"] and e["quote"] for e in ledger["evidence"]))

    sq1 = coverage["sub_questions"]["SQ1"]
    check("T5 SQ1 conflicting (A/B support vs C contradicts)",
          sq1["state"] == "conflicting", sq1["state"])
    conf = coverage["conflicts"].get("SQ1", {})
    check("T5 adjudication complete with condition difference",
          bool(conf.get("adjudication")) and
          ("离子" in conf.get("condition_differences", "") or
           "污水" in conf.get("condition_differences", "")),
          json.dumps(conf, ensure_ascii=False)[:300])
    c1 = coverage["claims"].get("C1", {})
    check("T5 C1 contested with backlink",
          c1.get("status") == "contested" and bool(c1.get("evidence_ids")))
    pairs = sq1.get("cross_source_pairs", [])
    check("T5 cross-source matrix flags conflict",
          any(p["relation"].startswith("conflicting") for p in pairs),
          str(pairs))

    vendor_src = [s for s in ledger["sources"]
                  if s["source_type"] == "vendor_claim"]
    check("T6 vendor classified tier D source present", bool(vendor_src))
    bad_established = []
    for cid, cl in coverage["claims"].items():
        if cl["status"] == "established":
            usable_srcs = set(cl["distinct_usable_sources"])
            if vendor_src and usable_srcs == {vendor_src[0]["source_id"]}:
                bad_established.append(cid)
    check("T6 no established claim rests on vendor alone",
          not bad_established)

    report = (out / "research-report.md").read_text(encoding="utf-8")
    check("T7 report has backlink chain table",
          "回链总表" in report and "C1" in report)
    check("T7 report has cross-source matrix", "跨源一致性矩阵" in report)
    bc = coverage["metrics"].get("baseline_comparison", {})
    check("T7 ablation present, full detects conflict naive misses",
          bc.get("full_pipeline", {}).get("conflicts_detected", 0) >= 1 and
          bc.get("naive_single_passage", {}).get("conflicts_detected") == 0,
          json.dumps(bc, ensure_ascii=False)[:200])
    check("T7 claim backlink rate 1.0",
          coverage["metrics"]["claim_backlink_rate"] == 1.0,
          str(coverage["metrics"]["claim_backlink_rate"]))

    rc, log = run([sys.executable, str(DRIVER), "verify",
                   "--case", str(inp / "case.json"), "--out-dir", str(out)])
    check("T8 lazy path verify PASS", rc == 0 and "VERIFY PASS" in log,
          log[-300:])

    out2 = tmp / "out2"
    run([sys.executable, str(DRIVER), "run-case",
         "--case", str(inp / "case.json"), "--input-dir", str(inp),
         "--work-dir", str(tmp / "work2"), "--out-dir", str(out2)])
    same = (out / "result.json").read_bytes() == \
        (out2 / "result.json").read_bytes()
    check("T9 deterministic rebuild", same)

    bad = json.loads(json.dumps(ledger))
    bad["claims"][0]["status"] = "established"
    bad["conflicts"] = []
    bad["sub_questions"][0]["search"]["included"] = 99
    bad_path = tmp / "ledger-bad.json"
    bad_path.write_text(json.dumps(bad, ensure_ascii=False), encoding="utf-8")
    out3 = tmp / "out3"
    rc, log = run([sys.executable, str(DRIVER), "build",
                   "--case", str(inp / "case.json"),
                   "--ledger", str(bad_path),
                   "--tool-log", str(work / "tool-log.jsonl"),
                   "--out-dir", str(out3)])
    fixed = json.loads((out3 / "ledger.json").read_text(encoding="utf-8"))
    check("T10 repair downgrades illegal established",
          fixed["claims"][0]["status"] == "contested" and "REPAIR:" in log,
          log[-300:])
    check("T10 repair restores adjudication + counts",
          bool(fixed["conflicts"]) and
          fixed["sub_questions"][0]["search"]["included"] != 99)
    rc, log = run([sys.executable, str(DRIVER), "verify",
                   "--case", str(inp / "case.json"), "--out-dir", str(out3)])
    check("T10 repaired artifacts verify PASS", rc == 0, log[-300:])

    skill_dir = tmp / "weekly-skill"
    skill_dir.mkdir()
    shutil.copy(DRIVER, skill_dir / "research_ledger.py")
    out4 = tmp / "out4"
    rc, log = run([sys.executable,
                   str(skill_dir / "research_ledger.py"), "run-case",
                   "--case", str(inp / "case.json"),
                   "--input-dir", str(inp),
                   "--work-dir", str(tmp / "work4"),
                   "--out-dir", str(out4)], cwd="/")
    check("T11 platform layout (foreign cwd, absolute path)",
          rc == 0 and (out4 / "result.json").exists(), log[-300:])

    checklist = (work / "review_checklist.md").read_text(encoding="utf-8")
    check("T12 review checklist names provisional items",
          "provisional" in checklist and "E1" in checklist)

    print(f"\n{'ALL PASS' if not FAILURES else 'FAILURES: ' + str(FAILURES)}")
    return 1 if FAILURES else 0


if __name__ == "__main__":
    sys.exit(main())
