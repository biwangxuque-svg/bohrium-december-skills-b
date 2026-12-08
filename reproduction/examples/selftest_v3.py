#!/usr/bin/env python3
"""v3 self-test: mining + mechanical recomputation + build.

Synthetic truth case (constructed here, not a formal case):
- paper.md states 6 claims over a 60-row dataset with label/score columns:
  T-acc   accuracy 88.3% (53/60)          -> count-pair + confusion match
  T-auc   AUC 0.925                        -> dual-path AUC match
  T-sens  sensitivity 83.3%                -> confusion match (25/30)
  T-mean  mean score 72.5 (data mean differs) -> mismatch + skeleton
  T-bad   "45.0% (30/60)" internal inconsistency -> reporting_error
  T-ext   external cohort accuracy 81.0%   -> not_attemptable
- threshold stated (0.5), random seed NOT stated -> missing element.
Assertions cover: mining anchors, recompute verdicts, lazy path
(init -> build with no overrides) completeness, overrides path with
change_records, determinism, platform layout, Chinese contract fields.
"""
import csv
import json
import math
import os
import random
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
PKG = os.path.dirname(HERE)
SCRIPT = os.path.join(PKG, "scripts", "reproduce.py")

PASS = []
FAIL = []


def check(name, cond, detail=""):
    (PASS if cond else FAIL).append(name)
    print(("PASS " if cond else "FAIL ") + name +
          (f" — {detail}" if detail else ""))


def run(cmd, cwd=None):
    r = subprocess.run(cmd, capture_output=True, text=True, cwd=cwd)
    return r.returncode, r.stdout + r.stderr


def make_case(root):
    inp = os.path.join(root, "input")
    os.makedirs(inp)
    # data: 30 pos / 30 neg; scores engineered: at thr 0.5 ->
    # TP=25 FN=5 FP=2 TN=28 -> acc 53/60=0.8833, sens 25/30=0.8333
    rng = random.Random(11)
    rows = []
    pos_scores = [0.55 + 0.04 * (i % 10) for i in range(25)] + \
                 [0.30, 0.35, 0.40, 0.45, 0.48]
    neg_scores = [0.05 + 0.04 * (i % 10) for i in range(28)] + [0.62, 0.71]
    for i, s in enumerate(pos_scores):
        rows.append((f"P{i+1:02d}", 1, round(s, 2)))
    for i, s in enumerate(neg_scores):
        rows.append((f"N{i+1:02d}", 0, round(s, 2)))
    rng.shuffle(rows)
    with open(os.path.join(inp, "scores.csv"), "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["id", "label", "score"])
        w.writerows(rows)
    # true AUC by rank
    pairs = sorted((s, y) for _, y, s in rows)
    npos = sum(y for _, y, _ in rows)
    nneg = len(rows) - npos
    rank_sum, i = 0.0, 0
    while i < len(pairs):
        j = i
        while j + 1 < len(pairs) and pairs[j + 1][0] == pairs[i][0]:
            j += 1
        rank_sum += (i + 1 + j + 1) / 2 * sum(
            1 for k in range(i, j + 1) if pairs[k][1] == 1)
        i = j + 1
    auc = (rank_sum - npos * (npos + 1) / 2) / (npos * nneg)
    mean_score = sum(s for _, _, s in rows) / len(rows)
    paper = f"""# Synthetic threshold-classifier paper (constructed for self-test)

## Abstract
We evaluated a threshold classifier on 60 samples (n = 60). The test
accuracy was 88.3% (53/60). The AUC was {auc:.3f}. Sensitivity was 83.3%.

## Methods
Scores were thresholded at a threshold of 0.5. The dataset contains
60 labelled samples. We report accuracy, sensitivity and AUC as
evaluation metrics.

## Results
The mean score was 72.5 in the full sample. In a subgroup analysis,
the response proportion was 45.0% (30/60). On an external validation
cohort, accuracy was 81.0%.
"""
    with open(os.path.join(inp, "paper.md"), "w") as f:
        f.write(paper)
    case = {
        "case_id": "SELFTEST-V3-001",
        "output_contract": [
            "overall_verdict", "verdict_table", "recomputation",
            "target_inventory", "discrepancies", "attribution",
            "materials_register", "method_elements", "parameters",
            "environment", "uncertainty", "sources",
            "rerun_instructions", "reproduction_report",
            "复现结论", "对照表", "归因", "缺失材料", "复算表",
            "sponsor_notes",
        ],
    }
    with open(os.path.join(inp, "case.json"), "w") as f:
        json.dump(case, f)
    with open(os.path.join(inp, "task.md"), "w") as f:
        f.write("Reproduce the paper's reported results.\n")
    return inp, auc, mean_score


def load(path):
    with open(path) as f:
        return json.load(f)


def extra_paths():
    """p-value, correlation, formula, and markdown-table mining paths."""
    root = tempfile.mkdtemp(prefix="repro-v3x-")
    inp = os.path.join(root, "input")
    os.makedirs(inp)
    # x/y columns with known correlation; compute truth here
    xs = [float(i) for i in range(1, 21)]
    ys = [2.0 * x + (1.0 if i % 3 == 0 else -1.0)
          for i, x in enumerate(xs)]
    mx = sum(xs) / len(xs)
    my = sum(ys) / len(ys)
    num = sum((a - mx) * (b - my) for a, b in zip(xs, ys))
    den = math.sqrt(sum((a - mx) ** 2 for a in xs) *
                    sum((b - my) ** 2 for b in ys))
    r_true = num / den
    with open(os.path.join(inp, "xy.csv"), "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["dose", "response"])
        w.writerows(zip(xs, ys))
    # t(18)=2.10 -> two-sided p ~= 0.0498
    paper = f"""# Extra-paths paper (constructed)

## Results
The correlation between dose and response was r = {r_true:.3f}.
Groups differed significantly, t(18) = 2.10, p = 0.050.
The overall accuracy was 0.85 = 51/60 in the pilot.

| Model | Accuracy | AUC |
|---|---|---|
| base | 0.800 | 0.870 |
"""
    with open(os.path.join(inp, "paper.md"), "w") as f:
        f.write(paper)
    case = {"case_id": "SELFTEST-V3X",
            "output_contract": ["overall_verdict", "verdict_table",
                                "recomputation"]}
    with open(os.path.join(inp, "case.json"), "w") as f:
        json.dump(case, f)
    with open(os.path.join(inp, "task.md"), "w") as f:
        f.write("Reproduce." + chr(10))
    work = os.path.join(root, "work")
    out = os.path.join(root, "output")
    rc, log = run([sys.executable, SCRIPT, "init",
                   "--case", os.path.join(inp, "case.json"),
                   "--input-dir", inp, "--work-dir", work,
                   "--out-dir", out])
    check("extra: init exit 0", rc == 0, log[-200:])
    targets = load(os.path.join(work, "targets.json"))["targets"]
    verdicts = {v["id"]: v for v in load(
        os.path.join(out, "verdicts.json"))["verdicts"]}
    by_metric = {}
    for t in targets:
        by_metric.setdefault(t["metric_key"], []).append(t)
    corr = by_metric.get("correlation", [])
    check("extra: correlation mined+match",
          bool(corr) and verdicts[corr[0]["id"]]["verdict"] == "match",
          f"r_true={r_true:.4f} "
          f"{verdicts[corr[0]['id']]['verdict'] if corr else 'missing'}")
    pv = by_metric.get("p_value", [])
    check("extra: p-value recomputed from t",
          bool(pv) and verdicts[pv[0]["id"]]["verdict"] in ("match", "near"),
          verdicts[pv[0]["id"]]["verdict"] if pv else "missing")
    rows = load(os.path.join(work, "recomputation.json"))["rows"]
    formula_rows = [r for r in rows
                    if r["method"] and "formula" in r["method"]]
    check("extra: formula substitution recomputed",
          bool(formula_rows) and
          abs(formula_rows[0]["recomputed"] - 0.85) < 1e-9,
          str(formula_rows[:1]))
    table_claims = [t for t in targets
                    if "table row" in (t.get("conditions") or "")]
    check("extra: markdown table claims mined", len(table_claims) >= 2,
          f"{len(table_claims)} table claims")


def main():
    root = tempfile.mkdtemp(prefix="repro-v3-")
    inp, auc, mean_score = make_case(root)
    work = os.path.join(root, "work")
    out = os.path.join(root, "output")

    # ---- init (mining + recompute) ----
    rc, log = run([sys.executable, SCRIPT, "init",
                   "--case", os.path.join(inp, "case.json"),
                   "--input-dir", inp, "--work-dir", work,
                   "--out-dir", out])
    check("init exit 0", rc == 0, log[-300:])
    targets = load(os.path.join(work, "targets.json"))["targets"]
    check("mined >=5 targets", len(targets) >= 5,
          f"{len(targets)} targets")
    check("all targets anchored",
          all(t.get("source_locator") for t in targets))
    by_metric = {}
    for t in targets:
        by_metric.setdefault(t["metric_key"], []).append(t)
    check("accuracy claim mined", "accuracy" in by_metric)
    check("auc claim mined", "auc" in by_metric)
    check("mean claim mined", "mean" in by_metric)
    result = load(os.path.join(out, "result.json"))
    check("provisional result complete fields",
          "overall_verdict" in result and result.get("provisional"))
    verdicts = {v["id"]: v for v in load(
        os.path.join(out, "verdicts.json"))["verdicts"]}
    acc_t = next(t for t in targets
                 if t["metric_key"] == "accuracy" and t["attemptable"])
    check("accuracy match", verdicts[acc_t["id"]]["verdict"] == "match",
          verdicts[acc_t["id"]]["verdict"])
    auc_t = by_metric["auc"][0]
    check("auc match", verdicts[auc_t["id"]]["verdict"] == "match",
          f"{verdicts[auc_t['id']]['verdict']} true={auc:.4f}")
    sens_t = by_metric["sensitivity"][0]
    check("sensitivity match",
          verdicts[sens_t["id"]]["verdict"] == "match",
          verdicts[sens_t["id"]]["verdict"])
    mean_t = by_metric["mean"][0]
    check("mean mismatch (planted)",
          verdicts[mean_t["id"]]["verdict"] == "mismatch",
          f"{verdicts[mean_t['id']]['verdict']} data mean={mean_score:.4f}")
    prop_t = by_metric["proportion"][0]
    check("inconsistent proportion mismatch",
          verdicts[prop_t["id"]]["verdict"] == "mismatch",
          verdicts[prop_t["id"]]["verdict"])
    ext = [t for t in targets if not t["attemptable"]]
    check("external claim not_attemptable", len(ext) >= 1 and
          verdicts[ext[0]["id"]]["verdict"] == "not_attemptable")
    att = {e["target_id"]: e for e in load(
        os.path.join(work, "attribution.json"))["entries"]}
    check("attribution skeleton for mean mismatch",
          mean_t["id"] in att and
          att[mean_t["id"]]["causes"][0]["label"] ==
          "implementation_difference")
    check("reporting_error resolved for inconsistent proportion",
          att.get(prop_t["id"], {}).get("state") == "resolved" and
          att[prop_t["id"]]["attributed_cause"] == "reporting_error",
          str(att.get(prop_t["id"], {}).get("state")))
    elements = {e["element"]: e for e in load(
        os.path.join(work, "method_elements.json"))["elements"]}
    check("random_seed missing+inferable",
          elements["random_seed"]["status"] == "missing" and
          elements["random_seed"]["obstacle_grade"] == "inferable")
    check("threshold parameter mined",
          any(p["parameter"] == "threshold" for p in load(
              os.path.join(work, "parameters.json"))["parameters"]))
    check("checklist written",
          os.path.exists(os.path.join(work, "review_checklist.md")))
    # Chinese contract fields filled, sponsor_notes honestly unfilled
    check("chinese fields filled",
          result.get("复现结论") is not None and
          result.get("对照表") is not None and
          result.get("归因") is not None and
          result.get("复算表") is not None,
          str(result.get("contract_mapping")))
    check("unknown field unfilled+partial",
          "sponsor_notes" in result["unfilled_contract_fields"] and
          result["status"] == "partial")
    every = all(v.get("verdict") for v in verdicts.values())
    check("every target has verdict (conservation)", every and
          len(verdicts) == len(targets))

    # ---- lazy build (no overrides) ----
    rc, log = run([sys.executable, SCRIPT, "build",
                   "--case", os.path.join(inp, "case.json"),
                   "--work-dir", work, "--out-dir", out])
    check("lazy build exit 0", rc == 0, log[-300:])
    rc, log = run([sys.executable, SCRIPT, "verify",
                   "--out-dir", out,
                   "--case", os.path.join(inp, "case.json")])
    check("lazy verify PASS", rc == 0, log[-400:])

    # ---- overrides path: agent reruns mean correctly at scale x100 ----
    overrides = {
        "obtained_additions": [{
            "id": mean_t["id"], "variant": "agent_rerun",
            "value": round(mean_score * 100, 2), "run_ref": "R-AGENT-1",
            "command": "python3 -c recompute mean score x100",
            "exit_status": 0,
            "sanity_check": "n=60 rows read; mean matches init recompute",
            "basis": "paper reports mean on 0-100 scale; init recomputed "
                     "on 0-1 scale; agent rerun confirms scale reading",
        }],
        "target_overrides": {
            mean_t["id"]: {
                "reported": 72.5,
                "conditions": "mean score on 0-100 scale, full sample",
                "basis": "scale clarified from paper units",
            }
        },
    }
    with open(os.path.join(work, "overrides.json"), "w") as f:
        json.dump(overrides, f)
    rc, log = run([sys.executable, SCRIPT, "build",
                   "--case", os.path.join(inp, "case.json"),
                   "--work-dir", work, "--out-dir", out])
    check("overrides build exit 0", rc == 0, log[-300:])
    result2 = load(os.path.join(out, "result.json"))
    check("change_records recorded",
          len(result2.get("change_records") or []) >= 2,
          str(result2.get("change_records"))[:200])
    rc, log = run([sys.executable, SCRIPT, "verify",
                   "--out-dir", out,
                   "--case", os.path.join(inp, "case.json")])
    check("overrides verify PASS", rc == 0, log[-400:])

    # ---- determinism: second init byte-identical work docs ----
    work2 = os.path.join(root, "work2")
    out2 = os.path.join(root, "output2")
    run([sys.executable, SCRIPT, "init",
         "--case", os.path.join(inp, "case.json"),
         "--input-dir", inp, "--work-dir", work2, "--out-dir", out2])
    same = True
    for name in ("targets.json", "obtained.json", "attribution.json",
                 "method_elements.json"):
        a = open(os.path.join(work, name), "rb").read()
        b = open(os.path.join(work2, name), "rb").read()
        if a != b:
            same = False
    check("init determinism (work docs byte-identical)", same)

    # ---- platform layout: isolated skill dir, other cwd ----
    skill_dir = os.path.join(root, "skills", "weekly-skill")
    shutil.copytree(PKG, skill_dir,
                    ignore=shutil.ignore_patterns("__pycache__",
                                                  "outputs"))
    work3 = os.path.join(root, "work3")
    out3 = os.path.join(root, "output3")
    s3 = os.path.join(skill_dir, "scripts", "reproduce.py")
    rc1, _ = run([sys.executable, s3, "init",
                  "--case", os.path.join(inp, "case.json"),
                  "--input-dir", inp, "--work-dir", work3,
                  "--out-dir", out3], cwd=root)
    rc2, _ = run([sys.executable, s3, "build",
                  "--case", os.path.join(inp, "case.json"),
                  "--work-dir", work3, "--out-dir", out3], cwd=root)
    rc3, log3 = run([sys.executable, s3, "verify", "--out-dir", out3,
                     "--case", os.path.join(inp, "case.json")], cwd=root)
    check("platform layout 3-step PASS", rc1 == rc2 == rc3 == 0,
          log3[-200:])

    extra_paths()
    print(f"\n{len(PASS)} PASS, {len(FAIL)} FAIL")
    if FAIL:
        print("failed:", FAIL)
        return 1
    print("grade:", result2["overall_verdict"],
          "summary:", result2["verdict_summary"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
