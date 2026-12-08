#!/usr/bin/env python3
"""v4 truth suite: quality-depth upgrades end to end.

Unit tests: object-aware direction judging (target-substance decrease
supports, negation flips, condition-dependent statements read mixed,
cue-free sentences stay descriptive), adjudication resolutions
(numeric condition-disjoint / quality-leaning / unresolved), value
synthesis (cross-source range/median/agreement, from->to outcome
representative).

Case A (facet decomposition): pH-disjoint conflict -> condition-scoped
sub-claims with correct scopes and values; Chinese contract fields
for the new pool (evidence strength / main answer / adjudication /
value synthesis / gap actions / retrieval plan) all filled.

Case B: every sub-question established -> main-answer inference C0
established.

Case C (explicit sub-questions): a sufficient sub-question whose
named condition （真实水体） is absent from its evidence -> a
condition_not_covered gap with next actions.

All sources are synthetic and labelled so.
"""
import importlib.util
import json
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


spec = importlib.util.spec_from_file_location("rl", DRIVER)
rl = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rl)

# --- unit: direction judging -------------------------------------------
d, _ = rl.judge_direction("处理后磷酸盐浓度降低 82%，水质明显改善。",
                          "处理后磷酸盐浓度降低 82%。")
check("U1 target-substance decrease supports", d == "supports", d)
d, _ = rl.judge_direction("未观察到显著降低，去除率与对照组无显著差异。",
                          "未观察到显著降低。")
check("U2 negation reads contradicts", d == "contradicts", d)
d, _ = rl.judge_direction("去除率从 91% 下降至 54%，性能衰减。",
                          "去除率从 91% 下降至 54%。")
check("U3 efficacy-metric decrease contradicts", d == "contradicts", d)
d, _ = rl.judge_direction(
    "pH 低于 7 时表面正电荷增强吸附，pH 高于 9 时吸附显著降低。",
    "pH 低于 7 时增强吸附，pH 高于 9 时吸附显著降低。")
check("U4 condition-dependent statement reads mixed", d == "mixed", d)
d, _ = rl.judge_direction("共存离子竞争吸附是主要原因，样本量 n=36。",
                          "去除率从 91% 下降至 54%。共存离子竞争吸附是主要原因。")
check("U5 cue-free sentence stays descriptive", d == "descriptive", d)

# --- unit: value synthesis ----------------------------------------------
SRC = {f"S{i}": {"source_type": "peer_reviewed_primary"} for i in (1, 2, 3)}
evs = [{"id": f"E{i}", "source_id": f"S{i}", "direction": "supports",
        "quality": "high", "quote": q, "finding": "", "conditions": ""}
       for i, q in enumerate(
           ["去除率达到 80%。", "去除率达到 84%。", "去除率达到 88%。"], 1)]
synth = rl.synthesize_values(evs, SRC)
check("U6 synthesis range/median/agreement",
      synth and synth[0]["min"] == 80.0 and synth[0]["max"] == 88.0 and
      synth[0]["median"] == 84.0 and synth[0]["agreement"] == "consistent",
      json.dumps(synth, ensure_ascii=False))
evs2 = [{"id": "E1", "source_id": "S1", "direction": "contradicts",
         "quality": "high", "quote": "去除率从 91% 下降至 54%。",
         "finding": "", "conditions": ""}]
synth2 = rl.synthesize_values(evs2, SRC)
check("U7 from->to representative is the outcome value",
      synth2 and synth2[0]["median"] == 54.0,
      json.dumps(synth2, ensure_ascii=False))

# --- unit: adjudication resolutions --------------------------------------
def mk_ev(eid, sid, direction, quality, quote, conditions=""):
    return {"id": eid, "source_id": sid, "direction": direction,
            "quality": quality, "quote": quote, "finding": quote,
            "conditions": conditions}


SRC2 = {"S1": {"source_type": "peer_reviewed_primary"},
        "S2": {"source_type": "peer_reviewed_primary"},
        "S3": {"source_type": "preprint"}}
adj = rl.build_adjudication("SQ1", [
    mk_ev("E1", "S1", "supports", "high", "在 pH 5 条件下，去除率达到 90%。"),
    mk_ev("E2", "S2", "contradicts", "high", "在 pH 9 条件下，去除率仅 40%。"),
], SRC2)
check("U8 numeric disjoint -> condition_scoped",
      adj["resolution"] == "condition_scoped" and
      adj["condition_params"]["disjoint"] == ["pH"] and
      "中间条件" in adj["settling_evidence"],
      json.dumps(adj, ensure_ascii=False)[:300])
adj = rl.build_adjudication("SQ1", [
    mk_ev("E1", "S1", "supports", "high", "在 pH 7 条件下，去除率达到 90%。"),
    mk_ev("E2", "S2", "supports", "high", "在 pH 7 条件下，去除率达到 88%。"),
    mk_ev("E3", "S3", "contradicts", "moderate", "在 pH 7 条件下，去除率仅 45%。"),
], SRC2)
check("U9 same conditions, asymmetric strength -> quality_leaning",
      adj["resolution"] == "quality_leaning" and
      adj["leaning"] == "supporting",
      json.dumps(adj, ensure_ascii=False)[:300])
adj = rl.build_adjudication("SQ1", [
    mk_ev("E1", "S1", "supports", "high", "在 pH 7 条件下，去除率达到 90%。"),
    mk_ev("E2", "S2", "contradicts", "high", "在 pH 7 条件下，去除率仅 45%。"),
], SRC2)
check("U10 same conditions, even strength -> unresolved",
      adj["resolution"] == "unresolved",
      json.dumps(adj, ensure_ascii=False)[:300])

# --- Case A: pH-disjoint conflict ----------------------------------------
P1 = """# 酸性条件下磁性吸附剂去除磷酸盐研究 (synthetic sample)
环境材料期刊，2025。DOI: 10.1111/a.2025.001

## 方法
采用随机对照设计，样本量 n=40，设置对照组与重复实验。

## 结果
结果表明，在 pH 5 条件下，去除率达到 90%，显著高于对照组，置信区间为 [87%, 93%]。
"""
P2 = """# 弱酸性水体中吸附剂磷酸盐去除效果 (synthetic sample)
水处理学报，2024。DOI: 10.2222/b.2024.002

## 结果
实验测量显示，在 pH 5.5 条件下，去除率达到 86%，与酸性条件结果一致，样本 n=30，重复实验稳定。
"""
P3 = """# 碱性条件下吸附剂性能衰减 (synthetic sample)
环境科学期刊，2025。DOI: 10.3333/c.2025.003

## 结果
结果表明，在 pH 9 条件下，去除率从 88% 下降至 40%，吸附性能显著降低，样本量 n=35，设置对照组。
"""
P4 = """# 中性水体吸附剂去除效果评估 (synthetic sample)
水质研究期刊，2024。DOI: 10.4444/d.2024.004

## 结果
研究发现，在 pH 7 条件下，去除率达到 85%，效果显著，样本 n=28，重复实验结果稳定。
"""
P5 = """# 强碱性废水吸附处理预印本 (synthetic sample)
arXiv:2502.00002 [preprint]

## 结果
实验测量显示，在 pH 9.5 条件下，去除率仅 45%，吸附显著降低，样本 n=12。
"""
M1 = """# 磷酸盐表面络合机制与竞争吸附 (synthetic sample)
界面化学期刊，2025。DOI: 10.5555/e.2025.005

## 方法
随机对照设计，样本量 n=44，设置对照组。

## 机制分析
研究发现磷酸盐通过表面络合机制吸附于铁氧化物表面；共存离子竞争吸附是碱性条件下性能衰减的主要原因，吸附强度随 pH 升高而降低，置信区间为 [0.71, 0.89]。
"""


def build_case_a(root):
    inp = root / "input-a"
    inp.mkdir(parents=True)
    case = {
        "case_id": "DR-V4-A",
        "research_question":
            "磁性纳米颗粒吸附剂去除水中磷酸盐的实际效果、影响机制与适用边界是什么？",
        "output_contract": {
            "研究问题": "string", "问题拆解": "array", "检索规划": "object",
            "证据强度": "array", "数值综合": "object", "冲突裁定": "object",
            "综合结论": "array", "主要结论": "object", "研究空白": "array",
            "后续检索": "array", "证据回链": "array",
            "journal_submission_id": "string (deliberately unfillable)",
        },
    }
    (inp / "case.json").write_text(
        json.dumps(case, ensure_ascii=False, indent=2), encoding="utf-8")
    (inp / "task.md").write_text(
        "# 深度研究任务 (synthetic)\n\n研究问题：磁性纳米颗粒吸附剂去除水中"
        "磷酸盐的实际效果、影响机制与适用边界是什么？\n", encoding="utf-8")
    for name, text in (("p1.md", P1), ("p2.md", P2), ("p3.md", P3),
                       ("p4.md", P4), ("p5.md", P5), ("m1.md", M1)):
        (inp / name).write_text(text, encoding="utf-8")
    return inp


def build_case_b(root):
    inp = root / "input-b"
    inp.mkdir(parents=True)
    case = {
        "case_id": "DR-V4-B",
        "research_question":
            "磁性纳米颗粒吸附剂去除水中磷酸盐的实际效果、影响机制与适用边界是什么？",
        "output_contract": {"综合结论": "array", "主要结论": "object"},
    }
    (inp / "case.json").write_text(
        json.dumps(case, ensure_ascii=False, indent=2), encoding="utf-8")
    (inp / "task.md").write_text(
        "# 深度研究任务 (synthetic)\n\n研究问题：磁性纳米颗粒吸附剂去除水中"
        "磷酸盐的实际效果、影响机制与适用边界是什么？\n", encoding="utf-8")
    b2 = P2.replace("pH 5.5", "pH 6")
    m1_b = M1.replace("共存离子竞争吸附是碱性条件下性能衰减的主要原因，"
                      "吸附强度随 pH 升高而降低",
                      "共存离子竞争吸附是性能变化的主要原因，"
                      "吸附强度随 pH 变化")
    b6 = """# 弱酸性至中性范围吸附稳定性 (synthetic sample)
水处理学报，2025。DOI: 10.6666/f.2025.006

## 结果
实验测量显示，在 pH 5 条件下，去除率达到 89%，在 pH 6 条件下保持稳定，样本 n=26，重复实验结果一致。
"""
    for name, text in (("p1.md", P1), ("p2.md", b2), ("p6.md", b6),
                       ("m1.md", m1_b)):
        (inp / name).write_text(text, encoding="utf-8")
    return inp


def build_case_c(root):
    inp = root / "input-c"
    inp.mkdir(parents=True)
    case = {
        "case_id": "DR-V4-C",
        "research_question": "磁性吸附剂去除磷酸盐的效果如何？",
        "output_contract": {"综合结论": "array", "研究空白": "array"},
    }
    (inp / "case.json").write_text(
        json.dumps(case, ensure_ascii=False, indent=2), encoding="utf-8")
    (inp / "task.md").write_text(
        "# 深度研究任务 (synthetic)\n\n"
        "- 磁性吸附剂去除磷酸盐的总体效果如何？\n"
        "- 在真实水体中去除效果是否保持？\n", encoding="utf-8")
    lake = """# 湖泊水体吸附去除效果 (synthetic sample)
湖泊科学期刊，2024。DOI: 10.7777/g.2024.007

## 结果
实验测量显示，该吸附剂在湖泊水体中去除率达到 88%，效果显著，样本 n=24，重复实验稳定。
"""
    river = """# 河流水体吸附去除效果 (synthetic sample)
河流环境期刊，2025。DOI: 10.8888/h.2025.008

## 结果
结果表明，在河流水体中去除率达到 85%，显著高于对照组，样本量 n=31，设置对照组。
"""
    (inp / "lake.md").write_text(lake, encoding="utf-8")
    (inp / "river.md").write_text(river, encoding="utf-8")
    return inp


def main():
    tmp = Path(tempfile.mkdtemp(prefix="dr-v4-"))
    inp = build_case_a(tmp)
    work, out = tmp / "work-a", tmp / "out-a"
    rc, log = run([sys.executable, str(DRIVER), "run-case",
                   "--case", str(inp / "case.json"), "--input-dir", str(inp),
                   "--work-dir", str(work), "--out-dir", str(out)])
    check("A1 run-case exit 0", rc == 0, log[-400:])
    result = json.loads((out / "result.json").read_text(encoding="utf-8"))
    cov = json.loads((out / "coverage.json").read_text(encoding="utf-8"))
    for f in ("证据强度", "数值综合", "冲突裁定", "主要结论", "后续检索",
              "检索规划"):
        check(f"A2 new contract field filled: {f}",
              result.get(f) not in (None, "", []))
    check("A2 only unfillable field unfilled",
          result["unfilled_contract_fields"] == ["journal_submission_id"],
          str(result["unfilled_contract_fields"]))
    sq1 = cov["sub_questions"]["SQ1"]
    check("A3 SQ1 conflicting", sq1["state"] == "conflicting", sq1["state"])
    adj = cov["conflicts"].get("SQ1", {})
    check("A3 adjudication numeric-disjoint condition_scoped",
          adj.get("resolution") == "condition_scoped" and
          "pH" in (adj.get("condition_params") or {}).get("disjoint", []),
          json.dumps(adj, ensure_ascii=False)[:300])
    check("A3 effect comparison carries both sides' values",
          "90" in adj.get("effect_comparison", "") or
          "86" in adj.get("effect_comparison", ""),
          adj.get("effect_comparison", ""))
    c1a = cov["claims"].get("C1a", {})
    c1b = cov["claims"].get("C1b", {})
    check("A4 support sub-claim established with pH scope",
          c1a.get("status") == "established" and "pH" in c1a.get("scope", ""),
          json.dumps(c1a, ensure_ascii=False)[:300])
    check("A4 contradict sub-claim scoped to alkaline side",
          c1b.get("status") in ("established", "unknown") and
          ("pH 9" in c1b.get("scope", "") or "9.5" in c1b.get("scope", "")),
          json.dumps(c1b, ensure_ascii=False)[:300])
    check("A4 sub-claim values are outcomes (40 not 64)",
          "40" in c1b.get("text", "") and "64" not in c1b.get("text", ""),
          c1b.get("text", ""))
    c0 = cov["claims"].get("C0", {})
    check("A5 main answer contested with premises",
          c0.get("status") == "contested" and
          len(c0.get("premise_claims") or []) >= 3,
          json.dumps(c0, ensure_ascii=False)[:300])
    check("A5 claim backlink rate 1.0",
          cov["metrics"]["claim_backlink_rate"] == 1.0)
    check("A5 no validation problems", cov["problems"] == [],
          str(cov["problems"]))
    rc, log = run([sys.executable, str(DRIVER), "verify",
                   "--case", str(inp / "case.json"), "--out-dir", str(out)])
    check("A6 lazy path verify PASS", rc == 0 and "VERIFY PASS" in log,
          log[-300:])
    out2 = tmp / "out-a2"
    run([sys.executable, str(DRIVER), "run-case",
         "--case", str(inp / "case.json"), "--input-dir", str(inp),
         "--work-dir", str(tmp / "work-a2"), "--out-dir", str(out2)])
    check("A7 deterministic rebuild",
          (out / "result.json").read_bytes() ==
          (out2 / "result.json").read_bytes())

    inp_b = build_case_b(tmp)
    out_b = tmp / "out-b"
    rc, log = run([sys.executable, str(DRIVER), "run-case",
                   "--case", str(inp_b / "case.json"),
                   "--input-dir", str(inp_b),
                   "--work-dir", str(tmp / "work-b"), "--out-dir", str(out_b)])
    cov_b = json.loads((out_b / "coverage.json").read_text(encoding="utf-8"))
    c0b = cov_b["claims"].get("C0", {})
    check("B1 main answer established when all premises established",
          c0b.get("status") == "established",
          json.dumps({k: v["status"] for k, v in cov_b["claims"].items()},
                     ensure_ascii=False))
    check("B1 no validation problems", cov_b["problems"] == [],
          str(cov_b["problems"]))

    inp_c = build_case_c(tmp)
    out_c = tmp / "out-c"
    rc, log = run([sys.executable, str(DRIVER), "run-case",
                   "--case", str(inp_c / "case.json"),
                   "--input-dir", str(inp_c),
                   "--work-dir", str(tmp / "work-c"), "--out-dir", str(out_c)])
    cov_c = json.loads((out_c / "coverage.json").read_text(encoding="utf-8"))
    cond_gaps = [g for g in cov_c["gaps"]
                 if g["kind"] == "condition_not_covered"]
    check("C1 condition_not_covered gap for 真实水体",
          bool(cond_gaps) and
          any("真实水体" in g["basis"] for g in cond_gaps),
          json.dumps(cov_c["gaps"], ensure_ascii=False)[:400])
    check("C1 gap carries next actions",
          all(g.get("next_actions") for g in cov_c["gaps"]))
    check("C1 no validation problems", cov_c["problems"] == [],
          str(cov_c["problems"]))

    print(f"\n{'ALL PASS' if not FAILURES else 'FAILURES: ' + str(FAILURES)}")
    return 1 if FAILURES else 0


if __name__ == "__main__":
    sys.exit(main())
