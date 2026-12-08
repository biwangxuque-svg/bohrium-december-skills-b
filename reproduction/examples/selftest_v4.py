#!/usr/bin/env python3
"""v4 self-test: candidate execution + mechanical discriminating checks.

Bundled truth case (examples/v4-case/input, constructed, not a formal
case): a synthetic paper over 60 labelled scores plus three candidate
implementations:
- candidate_a.py thresholds at the paper's stated 0.5  -> reproduces
  accuracy 53/60, sensitivity 25/30, specificity 28/30, AUC 0.9228
- candidate_b.py thresholds at 0.6 (planted implementation difference)
  -> accuracy 47/60, sensitivity 19/30 (specificity/AUC unchanged)
- candidate_c.py imports a nonexistent module -> recorded crash
Paper plants: table accuracy 85.0% inconsistent with prose 88.3%
(reporting error), declared "Python 3.99" (environment difference),
stated n = 60 matching the data (data fingerprint refutes
data_version), external-cohort claim 81.0% (not attemptable).
Assertions cover: no claims mined from code, candidate execution and
conservative binding, candidate comparison agreement classes,
attribution resolution (implementation_difference localized to B;
reporting_error for the table value with implementation refuted via
the cross-source match), parameter restoration (paper 0.5 outranks
code 0.6), lazy path, overrides path, determinism, platform layout.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
PKG = os.path.dirname(HERE)
SCRIPT = os.path.join(PKG, "scripts", "reproduce.py")
CASE_INPUT = os.path.join(HERE, "v4-case", "input")

PASS = []
FAIL = []


def check(name, cond, detail=""):
    (PASS if cond else FAIL).append(name)
    print(("PASS " if cond else "FAIL ") + name +
          (f" — {detail}" if detail else ""))


def run(cmd, cwd=None):
    r = subprocess.run(cmd, capture_output=True, text=True, cwd=cwd)
    return r.returncode, r.stdout + r.stderr


def load(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def three_steps(inp, work, out, script=SCRIPT, cwd=None):
    rc1, log1 = run([sys.executable, script, "init",
                     "--case", os.path.join(inp, "case.json"),
                     "--input-dir", inp, "--work-dir", work,
                     "--out-dir", out], cwd=cwd)
    rc2, log2 = run([sys.executable, script, "build",
                     "--case", os.path.join(inp, "case.json"),
                     "--work-dir", work, "--out-dir", out], cwd=cwd)
    rc3, log3 = run([sys.executable, script, "verify",
                     "--out-dir", out,
                     "--case", os.path.join(inp, "case.json")], cwd=cwd)
    return (rc1, rc2, rc3), (log1, log2, log3)


def find_target(verdicts, name_part, reported=None):
    for r in verdicts["verdicts"]:
        if name_part in r["name"] and (
                reported is None or abs(r["reported"] - reported) < 1e-9):
            return r
    return None


def main():
    root = tempfile.mkdtemp(prefix="repro-v4-")
    inp = os.path.join(root, "input")
    shutil.copytree(CASE_INPUT, inp)
    work = os.path.join(root, "work")
    out = os.path.join(root, "out")
    (rc1, rc2, rc3), logs = three_steps(inp, work, out)
    check("init exit 0", rc1 == 0, logs[0][-300:])
    check("lazy build exit 0", rc2 == 0, logs[1][-300:])
    check("lazy verify PASS", rc3 == 0, logs[2][-300:])

    targets = load(os.path.join(out, "targets.json"))["targets"]
    check("7 claims mined", len(targets) == 7,
          f"got {len(targets)}")
    check("no claims mined from code files",
          all(t["source_locator"].startswith("paper.md")
              for t in targets),
          str([t["source_locator"] for t in targets]))

    runs = load(os.path.join(out, "runs.json"))["runs"]
    cand_runs = [r for r in runs if r["run_id"].startswith("R-CAND-")]
    check("3 candidate run records", len(cand_runs) == 3,
          str([r["run_id"] for r in cand_runs]))
    detail = load(os.path.join(out, "candidate_runs.json"))
    by_stem = {d["stem"]: d for d in detail["candidates"]}
    check("candidate_a exit 0", by_stem["candidate_a"]["exit_status"] == 0)
    check("candidate_b exit 0", by_stem["candidate_b"]["exit_status"] == 0)
    check("candidate_c crash recorded with diagnosis",
          by_stem["candidate_c"]["exit_status"] == 1
          and "ModuleNotFoundError" in (by_stem["candidate_c"]
                                        ["diagnosis"] or ""),
          str(by_stem["candidate_c"].get("diagnosis")))

    verdicts = load(os.path.join(out, "verdicts.json"))
    acc = find_target(verdicts, "accuracy", 0.883)
    sens = find_target(verdicts, "sensitivity", 0.833)
    auc = find_target(verdicts, "auc", 0.923)
    spec = find_target(verdicts, "specificity")
    mean = find_target(verdicts, "mean", 0.491)
    ext = find_target(verdicts, "accuracy", 0.81)
    table = find_target(verdicts, "threshold classifier", 0.85)
    check("prose accuracy variant_dependent",
          acc and acc["verdict"] == "variant_dependent",
          str(acc and acc["verdict"]))
    avals = {v["variant"]: v for v in acc["variants"]}
    check("candidate A accuracy bound 0.883333 match",
          abs(avals["candidate:candidate_a"]["value"] - 53 / 60) < 1e-9
          and avals["candidate:candidate_a"]["verdict"] == "match")
    check("candidate B accuracy bound 0.783333 mismatch",
          abs(avals["candidate:candidate_b"]["value"] - 47 / 60) < 1e-9
          and avals["candidate:candidate_b"]["verdict"] == "mismatch")
    check("sensitivity variant_dependent",
          sens and sens["verdict"] == "variant_dependent")
    check("AUC match (both candidates)",
          auc and auc["verdict"] == "match")
    check("specificity match", spec and spec["verdict"] == "match")
    check("mean match via mechanical recompute",
          mean and mean["verdict"] == "match")
    check("external claim not_attemptable",
          ext and ext["verdict"] == "not_attemptable")
    check("table accuracy mismatch",
          table and table["verdict"] == "mismatch")

    cmp_rows = {r["target_id"]: r for r in
                load(os.path.join(out, "candidate_comparison.json"))
                ["rows"]}
    check("accuracy comparison divergent",
          cmp_rows[acc["id"]]["agreement"] == "divergent")
    check("AUC comparison all_match",
          cmp_rows[auc["id"]]["agreement"] == "all_match")
    check("table comparison all_mismatch_diverge",
          cmp_rows[table["id"]]["agreement"]
          == "all_mismatch_diverge")

    att = {e["target_id"]: e for e in
           load(os.path.join(out, "attribution.json"))["entries"]}
    a_acc = att[acc["id"]]
    check("accuracy attribution resolved implementation_difference",
          a_acc["state"] == "resolved"
          and a_acc["attributed_cause"] == "implementation_difference",
          str(a_acc.get("attributed_cause")))
    causes = {c["label"]: c for c in a_acc["causes"]}
    check("data_version check ran and refuted (n=60 matches)",
          causes["data_version"]["status"] == "ran"
          and causes["data_version"]["supports"] is False)
    check("environment check ran and supported (Python 3.99 declared)",
          causes["environment_difference"]["status"] == "ran"
          and causes["environment_difference"]["supports"] is True)
    check("numeric_variability check present and ran",
          causes.get("numeric_variability", {}).get("status") == "ran")
    a_tab = att[table["id"]]
    tcauses = {c["label"]: c for c in a_tab["causes"]}
    check("table attribution resolved reporting_error",
          a_tab["state"] == "resolved"
          and a_tab["attributed_cause"] == "reporting_error",
          str(a_tab.get("attributed_cause")))
    check("table implementation refuted via cross-source match",
          tcauses["implementation_difference"]["status"] == "ran"
          and tcauses["implementation_difference"]["supports"] is False)

    check("grade not_reproduced (central reporting error)",
          verdicts["overall_verdict"] == "not_reproduced"
          and verdicts["grade_basis"].get("sub_case")
          == "materials_do_not_support_claim",
          verdicts["overall_verdict"])

    params = {p["parameter"]: p for p in
              load(os.path.join(out, "parameters.json"))["parameters"]}
    thr = params.get("threshold") or {}
    check("threshold restored to paper value 0.5",
          thr.get("value_used") == 0.5
          and thr.get("provenance") == "paper", str(thr))
    check("code default 0.6 registered as conflict",
          any("0.6" in c and "code" in c
              for c in thr.get("conflicts") or []),
          str(thr.get("conflicts")))

    vc = load(os.path.join(out, "verification_checks.json"))
    inc = vc["source_verification"]["inconsistencies"]
    check("accuracy cross-source inconsistency registered",
          len(inc) == 1 and inc[0]["values"] == [0.85, 0.883],
          str(inc))
    check("all reported values verbatim-verified",
          all(c["verbatim_found"]
              for c in vc["source_verification"]["claims"]))
    check("data fingerprint ran, refutes data_version",
          vc["data_fingerprint"]["status"] == "ran"
          and vc["data_fingerprint"]["supports"] is False)
    check("environment comparison ran, supports difference",
          vc["environment_comparison"]["status"] == "ran"
          and vc["environment_comparison"]["supports"] is True)

    result = load(os.path.join(out, "result.json"))
    mapping = result["contract_mapping"]
    for field in ("candidate_comparison", "candidate_runs",
                  "environment_comparison", "data_fingerprint",
                  "source_verification", "候选方法对照", "环境核对",
                  "来源核验"):
        check(f"contract field filled: {field}", field in mapping)
    check("sponsor_notes honestly unfilled",
          "sponsor_notes" in result["unfilled_contract_fields"])
    check("status partial (unfilled field)", result["status"]
          == "partial")

    report = open(os.path.join(out, "reproduction_report.md"),
                  encoding="utf-8").read()
    check("report has candidate execution section",
          "Candidate method execution" in report)
    check("report has verification checks section",
          "Verification checks" in report)

    checklist = open(os.path.join(work, "review_checklist.md"),
                     encoding="utf-8").read()
    check("checklist names candidate_c failure as MISSING",
          "candidate_c" in checklist and "MISSING" in checklist)

    # determinism: second init, same bound values + verdict summary
    work2 = os.path.join(root, "work2")
    out2 = os.path.join(root, "out2")
    rc, _log = run([sys.executable, SCRIPT, "init",
                    "--case", os.path.join(inp, "case.json"),
                    "--input-dir", inp, "--work-dir", work2,
                    "--out-dir", out2])
    v2 = load(os.path.join(out2, "verdicts.json"))
    check("determinism: identical verdict summary",
          rc == 0 and v2["summary"] == verdicts["summary"]
          and v2["overall_verdict"] == verdicts["overall_verdict"])

    # overrides path: correct the table value (paper typo) -> grade lifts
    overrides = {"target_overrides": {table["id"]: {
        "reported": 0.883,
        "basis": "table value 85.0% contradicts prose 88.3% (53/60) "
                 "and both candidate executions; treated as a "
                 "reporting typo in the table"}}}
    with open(os.path.join(work, "overrides.json"), "w",
              encoding="utf-8") as f:
        json.dump(overrides, f)
    rc, log = run([sys.executable, SCRIPT, "build",
                   "--case", os.path.join(inp, "case.json"),
                   "--work-dir", work, "--out-dir", out])
    check("overrides build exit 0", rc == 0, log[-300:])
    v3 = load(os.path.join(out, "verdicts.json"))
    check("grade lifts to partially_reproduced after correction",
          v3["overall_verdict"] == "partially_reproduced",
          v3["overall_verdict"])
    r3 = load(os.path.join(out, "result.json"))
    check("change_records recorded",
          len(r3.get("change_records") or []) >= 1)
    rc, log = run([sys.executable, SCRIPT, "verify",
                   "--out-dir", out,
                   "--case", os.path.join(inp, "case.json")])
    check("overrides verify PASS", rc == 0, log[-300:])

    # platform layout: isolated skill copy, foreign cwd, absolute paths
    skill_dir = os.path.join(root, "weekly-skill")
    shutil.copytree(PKG, skill_dir,
                    ignore=shutil.ignore_patterns("__pycache__"))
    work3 = os.path.join(root, "work3")
    out3 = os.path.join(root, "out3")
    script3 = os.path.join(skill_dir, "scripts", "reproduce.py")
    (rc1, rc2, rc3), logs = three_steps(inp, work3, out3,
                                        script=script3, cwd="/")
    check("platform layout 3-step PASS", rc1 == rc2 == rc3 == 0,
          (logs[0] + logs[1] + logs[2])[-400:])

    # ---- case 2: candidate writes an output file; candidate needs argv
    inp2 = os.path.join(root, "input2")
    os.makedirs(inp2)
    with open(os.path.join(inp2, "case.json"), "w") as f:
        json.dump({"case_id": "SELFTEST-V4-002",
                   "output_contract": ["overall_verdict",
                                       "verdict_table",
                                       "candidate_comparison"]}, f)
    with open(os.path.join(inp2, "task.md"), "w") as f:
        f.write("Reproduce the reported accuracy by running the "
                "candidate methods.\n")
    with open(os.path.join(inp2, "paper.md"), "w") as f:
        f.write("# Tiny paper\n\nThe accuracy was 75.0% (3/4) on "
                "4 samples (n = 4).\n")
    with open(os.path.join(inp2, "data.csv"), "w") as f:
        f.write("id,label,score\nA,1,0.9\nB,1,0.8\nC,0,0.2\nD,0,0.7\n")
    with open(os.path.join(inp2, "candidate_d.py"), "w") as f:
        f.write("import json\n"
                "json.dump({'accuracy': 0.75}, open('metrics.json',"
                " 'w'))\nprint('done')\n")
    with open(os.path.join(inp2, "candidate_e.py"), "w") as f:
        f.write("import csv, sys\n"
                "rows = list(csv.DictReader(open(sys.argv[1])))\n"
                "acc = sum(1 for r in rows if int(r['label']) == "
                "(1 if float(r['score']) >= 0.95 else 0)) / len(rows)\n"
                "print(f'accuracy: {acc}')\n")
    work4 = os.path.join(root, "work4")
    out4 = os.path.join(root, "out4")
    (rc1, rc2, rc3), logs = three_steps(inp2, work4, out4)
    check("case2 3-step PASS", rc1 == rc2 == rc3 == 0,
          (logs[0] + logs[1] + logs[2])[-300:])
    v4 = load(os.path.join(out4, "verdicts.json"))
    acc2 = find_target(v4, "accuracy", 0.75)
    vals2 = {v["variant"]: v for v in acc2["variants"]}
    check("case2 file-output candidate bound and matches",
          vals2.get("candidate:candidate_d", {}).get("verdict")
          == "match", str(vals2))
    check("case2 argv candidate bound via retry and mismatches",
          vals2.get("candidate:candidate_e", {}).get("verdict")
          == "mismatch", str(vals2))
    check("case2 verdict variant_dependent",
          acc2["verdict"] == "variant_dependent")

    # ---- case 3: tied column binding must stay provisional
    inp3 = os.path.join(root, "input3")
    os.makedirs(inp3)
    with open(os.path.join(inp3, "case.json"), "w") as f:
        json.dump({"case_id": "SELFTEST-V4-003",
                   "output_contract": ["overall_verdict",
                                       "verdict_table"]}, f)
    with open(os.path.join(inp3, "task.md"), "w") as f:
        f.write("Reproduce the reported mean score.\n")
    with open(os.path.join(inp3, "paper.md"), "w") as f:
        f.write("# Tiny paper\n\nThe mean score was 0.500 in the "
                "full sample of 4 samples (n = 4).\n")
    with open(os.path.join(inp3, "data.csv"), "w") as f:
        f.write("id,score_a,score_b\nA,0.9,0.5\nB,0.9,0.5\n"
                "C,0.9,0.5\nD,0.9,0.5\n")
    work5 = os.path.join(root, "work5")
    out5 = os.path.join(root, "out5")
    (rc1, rc2, rc3), logs = three_steps(inp3, work5, out5)
    check("case3 3-step PASS", rc1 == rc2 == rc3 == 0,
          (logs[0] + logs[1] + logs[2])[-300:])
    rec5 = load(os.path.join(out5, "recomputation.json"))["rows"]
    check("case3 tied binding marked provisional",
          any(r.get("binding_provisional") for r in rec5), str(rec5))
    att5 = {e["target_id"]: e for e in
            load(os.path.join(out5, "attribution.json"))["entries"]}
    impl5 = [c for e in att5.values() for c in e["causes"]
             if c["label"] == "implementation_difference"]
    check("case3 provisional binding cannot refute implementation",
          impl5 and impl5[0]["status"] == "not_run"
          and "provisional" in (impl5[0].get("result") or ""),
          str(impl5))

    print(f"\n{len(PASS)} PASS, {len(FAIL)} FAIL")
    if FAIL:
        print("failed:", FAIL)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
