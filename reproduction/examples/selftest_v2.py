#!/usr/bin/env python3
"""v2 truth-based self-test for reproduce.py.

Generates synthetic reproduction cases with planted ground truth in a
temp directory and asserts the driver's verdicts, grades, flags, and
verify-gate behaviour:

  A  reproduced: reported-CI containment match + exact count match
  B  seed instability: median matches, match stability 2/5 -> flag,
     grade capped at partially_reproduced
  C  paper reporting error, attribution resolved -> not_reproduced;
     C-neg: method_error claimed without refuting implementation
     difference -> verify FAIL (method_error_unearned)
  D  fatal missing method element -> central target not_attemptable ->
     not_reproduced (materials sub-case); D-neg: inferable obstacle
     with a single variant -> validate FAIL until a decision_ref or a
     second variant is supplied
  E  perturbation flips the verdict -> perturbation_sensitive flag,
     grade partially_reproduced
  F  unknown contract field -> honest unfilled + status partial,
     verify PASS; mismatch without attribution -> finalize/verify FAIL
     until attribution is filled
  G  tamper: edited grade in verdicts.json and edited artifact ->
     verify FAIL (grade_mismatch / manifest_hash_mismatch)
  H  missing targets file -> finalize still writes a field-complete
     partial set (never zero artifacts)
  I  determinism: two finalize runs byte-identical
  J  platform layout: package copied to an isolated weekly-skill dir,
     SKILL.md verbatim commands run from another cwd -> verify PASS

Exit 0 iff every assertion passes. Nothing here is a formal case result.
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
PKG = os.path.dirname(HERE)
REPRO = os.path.join(PKG, "scripts", "reproduce.py")

FAILURES = []


def check(name, cond, detail=""):
    status = "PASS" if cond else "FAIL"
    print(f"[{status}] {name}" + (f" — {detail}" if detail else ""))
    if not cond:
        FAILURES.append(name)


def run(cmd, cwd=None):
    r = subprocess.run(cmd, capture_output=True, text=True, cwd=cwd)
    return r.returncode, r.stdout + r.stderr


def write(path, obj):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, indent=2, ensure_ascii=False)


def elements(**overrides):
    base = []
    for key in ["data", "preprocessing", "model", "hyperparameters",
                "random_seed", "environment_versions",
                "evaluation_metric", "split_protocol"]:
        el = {"element": key, "status": "stated",
              "locator": "Section 2", "paper_statement": "stated",
              "restored_value": "as stated"}
        el.update(overrides.get(key, {}))
        base.append(el)
    return {"elements": base}


def case_doc(extra_fields=()):
    fields = ["overall_verdict", "verdict_table", "discrepancies",
              "attribution", "method_elements", "sensitivity",
              "uncertainty", "summary"]
    return {"case_id": "SELFTEST",
            "output_contract": [{"name": f} for f in fields]
            + [{"name": f} for f in extra_fields]}


def target(tid, reported, tol=0.005, **kw):
    t = {"id": tid, "name": tid, "reported": reported,
         "reported_text": str(reported), "source_locator": "Table 1",
         "conditions": "synthetic self-test conditions",
         "tolerance": {"type": "abs", "value": tol},
         "attemptable": True, "central": True}
    t.update(kw)
    return t


def obtained(entries):
    return {"results": entries}


def entry(tid, value, variant="primary", seed=None, pert=None):
    e = {"id": tid, "variant": variant, "value": value, "run_ref": "R1"}
    if seed is not None:
        e["seed"] = seed
    if pert is not None:
        e["perturbation"] = pert
    return e


def build_case(root, name, targets, entries, attribution=None,
               method=None, materials=None, extra_fields=()):
    d = os.path.join(root, name)
    os.makedirs(d)
    write(os.path.join(d, "case.json"), case_doc(extra_fields))
    write(os.path.join(d, "targets.json"),
          {"paper": f"self-test {name}", "targets": targets,
           "tolerance_policy": "declared before runs (self-test)"})
    write(os.path.join(d, "obtained.json"), obtained(entries))
    write(os.path.join(d, "method_elements.json"), method or elements())
    write(os.path.join(d, "materials.json"), materials or {"materials": [
        {"material": "synthetic data", "declared_where": "Section 2",
         "version": "self-test v1", "status": "located", "blocks": []}]})
    write(os.path.join(d, "runs.json"), {"runs": [
        {"run_id": "R1", "command": "python3 selftest-runner.py",
         "seed": None, "exit_status": 0,
         "sanity_check": "pass: row counts and ranges checked",
         "output_ref": "obtained.json"}]})
    if attribution is not None:
        write(os.path.join(d, "attribution.json"), attribution)
    return d


def finalize(d, out, with_attribution=True):
    cmd = [sys.executable, REPRO, "finalize", "--case",
           os.path.join(d, "case.json"), "--targets",
           os.path.join(d, "targets.json"), "--obtained",
           os.path.join(d, "obtained.json"), "--method-elements",
           os.path.join(d, "method_elements.json"), "--materials",
           os.path.join(d, "materials.json"), "--runs",
           os.path.join(d, "runs.json"), "--out-dir", out]
    if with_attribution and os.path.exists(
            os.path.join(d, "attribution.json")):
        cmd += ["--attribution", os.path.join(d, "attribution.json")]
    return run(cmd)


def verify(out):
    return run([sys.executable, REPRO, "verify", "--out-dir", out])


def load(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def main():
    root = tempfile.mkdtemp(prefix="repro-selftest-")
    print(f"self-test workspace: {root}")

    # ---- A: reproduced (CI containment + exact) ----
    d = build_case(root, "A", [
        target("A1", 0.80, reported_ci=[0.76, 0.84]),
        target("A2", 100, tol=0.0, tolerance={"type": "exact", "value": 0}),
    ], [entry("A1", 0.815), entry("A2", 100)])
    out = os.path.join(root, "A-out")
    rc, log = finalize(d, out)
    res = load(os.path.join(out, "result.json"))
    ver = load(os.path.join(out, "verdicts.json"))
    a1 = [v for v in ver["verdicts"] if v["id"] == "A1"][0]
    check("A finalize exit 0", rc == 0, log.strip().splitlines()[-1])
    check("A grade reproduced", res["overall_verdict"] == "reproduced")
    check("A status complete", res["status"] == "complete")
    check("A1 CI-containment match",
          a1["variants"][0]["basis"] == "within_reported_ci")
    rc, log = verify(out)
    check("A verify PASS", rc == 0, log.strip().splitlines()[-1])

    # ---- B: seed instability ----
    seeds = [0.91, 0.93, 0.86, 0.87, 0.915]
    d = build_case(root, "B", [target("B1", 0.90, tol=0.02)],
                   [entry("B1", v, seed=i) for i, v in enumerate(seeds)])
    out = os.path.join(root, "B-out")
    rc, log = finalize(d, out)
    res = load(os.path.join(out, "result.json"))
    ver = load(os.path.join(out, "verdicts.json"))
    b1 = ver["verdicts"][0]
    check("B median verdict match", b1["verdict"] == "match")
    check("B match stability 0.4",
          abs(b1["variants"][0]["match_stability"] - 0.4) < 1e-9)
    check("B low_seed_stability flag",
          any(f["flag"] == "low_seed_stability" for f in b1["flags"]))
    check("B grade capped partially_reproduced",
          res["overall_verdict"] == "partially_reproduced")
    rc, _ = verify(out)
    check("B verify PASS", rc == 0)

    # ---- C: reporting error resolved -> not_reproduced ----
    att_c = {"entries": [{
        "target_id": "C1", "state": "resolved",
        "attributed_cause": "reporting_error",
        "causes": [
            {"label": "implementation_difference", "rank": 1,
             "check": "independent recomputation from raw counts",
             "status": "ran", "result": "recomputation gives 0.85",
             "supports": False},
            {"label": "reporting_error", "rank": 2,
             "check": "compare Section 4 value against Table 3 value",
             "status": "ran",
             "result": "text says 0.91, Table 3 says 0.85; obtained "
                       "0.85 matches the table",
             "supports": True}],
        "missing_evidence": None}]}
    d = build_case(root, "C", [target("C1", 0.91)],
                   [entry("C1", 0.85)], attribution=att_c)
    out = os.path.join(root, "C-out")
    rc, log = finalize(d, out)
    res = load(os.path.join(out, "result.json"))
    check("C grade not_reproduced",
          res["overall_verdict"] == "not_reproduced")
    check("C sub-case materials_do_not_support_claim",
          res["grade_basis"]["sub_case"]
          == "materials_do_not_support_claim")
    rc, _ = verify(out)
    check("C verify PASS", rc == 0)

    # C-neg: method_error without refuting implementation_difference
    att_bad = {"entries": [{
        "target_id": "C1", "state": "resolved",
        "attributed_cause": "method_error",
        "causes": [
            {"label": "implementation_difference", "rank": 1,
             "check": "independent recomputation",
             "status": "not_run", "result": None, "supports": None},
            {"label": "method_error", "rank": 2,
             "check": "all variants mismatch",
             "status": "ran", "result": "single variant mismatches",
             "supports": True}],
        "missing_evidence": None}]}
    d = build_case(root, "Cneg", [target("C1", 0.91)],
                   [entry("C1", 0.85)], attribution=att_bad)
    out = os.path.join(root, "Cneg-out")
    rc, log = finalize(d, out)
    check("C-neg finalize FAILs", rc == 1 and "method_error_unearned" in log)
    rc, log = verify(out)
    check("C-neg verify FAILs", rc == 1 and "method_error_unearned" in log)

    # ---- D: fatal missing element -> not_reproduced (materials) ----
    d = build_case(root, "D", [
        target("D1", 0.90, attemptable=False,
               missing=["training data snapshot v2 (declared, not "
                        "provided)"]),
        target("D2", 0.80),
    ], [entry("D2", 0.802)],
        method=elements(data={
            "status": "missing", "obstacle_grade": "fatal",
            "affected_targets": ["D1"],
            "paper_statement": "training data v2 declared in Section 2; "
                               "not provided",
            "restored_value": None}),
        materials={"materials": [
            {"material": "training data snapshot v2 (declared, not "
                         "provided)",
             "declared_where": "Section 2", "version": None,
             "status": "missing", "blocks": ["D1"]}]})
    out = os.path.join(root, "D-out")
    rc, log = finalize(d, out)
    res = load(os.path.join(out, "result.json"))
    check("D grade not_reproduced",
          res["overall_verdict"] == "not_reproduced")
    check("D sub-case not_reproducible_from_provided_materials",
          res["grade_basis"]["sub_case"]
          == "not_reproducible_from_provided_materials")
    rc, _ = verify(out)
    check("D verify PASS", rc == 0)

    # D-neg: inferable obstacle, single variant, no decision_ref
    d = build_case(root, "Dneg", [target("D2", 0.80)],
                   [entry("D2", 0.802)],
                   method=elements(preprocessing={
                       "status": "missing", "obstacle_grade": "inferable",
                       "affected_targets": ["D2"],
                       "paper_statement": "normalization not stated",
                       "restored_value": "raw scores"}))
    rc, log = run([sys.executable, REPRO, "validate", "--targets",
                   os.path.join(d, "targets.json"), "--obtained",
                   os.path.join(d, "obtained.json"),
                   "--method-elements",
                   os.path.join(d, "method_elements.json")])
    check("D-neg validate FAILs inferable_single_variant",
          rc == 1 and "inferable_single_variant" in log)
    mdoc = load(os.path.join(d, "method_elements.json"))
    for el in mdoc["elements"]:
        if el["element"] == "preprocessing":
            el["decision_ref"] = "D-001"
    write(os.path.join(d, "method_elements.json"), mdoc)
    rc, log = run([sys.executable, REPRO, "validate", "--targets",
                   os.path.join(d, "targets.json"), "--obtained",
                   os.path.join(d, "obtained.json"),
                   "--method-elements",
                   os.path.join(d, "method_elements.json")])
    check("D-neg fixed by decision_ref", rc == 0)

    # ---- E: perturbation flip ----
    d = build_case(root, "E", [target("E1", 0.80, tol=0.01)],
                   [entry("E1", 0.805),
                    entry("E1", 0.77, pert="lr+10%")])
    out = os.path.join(root, "E-out")
    rc, log = finalize(d, out)
    res = load(os.path.join(out, "result.json"))
    ver = load(os.path.join(out, "verdicts.json"))
    e1 = ver["verdicts"][0]
    check("E base verdict match", e1["verdict"] == "match")
    check("E perturbation_sensitive flag",
          any(f["flag"] == "perturbation_sensitive" for f in e1["flags"]))
    check("E grade partially_reproduced",
          res["overall_verdict"] == "partially_reproduced")
    rc, _ = verify(out)
    check("E verify PASS", rc == 0)

    # ---- F: contract honesty + attribution gate ----
    d = build_case(root, "F", [target("F1", 0.80)],
                   [entry("F1", 0.802)], extra_fields=("sponsor_notes",))
    out = os.path.join(root, "F-out")
    rc, log = finalize(d, out)
    res = load(os.path.join(out, "result.json"))
    check("F unknown field unfilled",
          res["unfilled_contract_fields"] == ["sponsor_notes"])
    check("F status partial", res["status"] == "partial")
    rc, _ = verify(out)
    check("F verify PASS (honest partial)", rc == 0)

    d = build_case(root, "F2", [target("F2", 0.91)], [entry("F2", 0.80)])
    out = os.path.join(root, "F2-out")
    rc, log = finalize(d, out)
    check("F2 finalize FAILs attribution_missing",
          rc == 1 and "attribution_missing:F2" in log)
    rc, log = verify(out)
    check("F2 verify FAILs", rc == 1 and "attribution_missing:F2" in log)
    write(os.path.join(d, "attribution.json"), {"entries": [{
        "target_id": "F2", "state": "unresolved",
        "attributed_cause": None,
        "causes": [{"label": "data_version", "rank": 1,
                    "check": "recompute on the paper's data snapshot",
                    "status": "cannot_run",
                    "result": "snapshot not provided", "supports": None}],
        "missing_evidence": "the paper's data snapshot"}]})
    rc, log = finalize(d, out)
    check("F2 fixed finalize exit 0", rc == 0, log.strip().splitlines()[-1])
    rc, _ = verify(out)
    check("F2 fixed verify PASS", rc == 0)

    # ---- G: tamper detection ----
    tampered = os.path.join(root, "A-tampered")
    shutil.copytree(os.path.join(root, "A-out"), tampered)
    vdoc = load(os.path.join(tampered, "verdicts.json"))
    vdoc["overall_verdict"] = "not_reproduced"
    write(os.path.join(tampered, "verdicts.json"), vdoc)
    rc, log = verify(tampered)
    check("G tampered grade detected",
          rc == 1 and "grade_mismatch" in log)
    tampered2 = os.path.join(root, "A-tampered2")
    shutil.copytree(os.path.join(root, "A-out"), tampered2)
    with open(os.path.join(tampered2, "verdict_table.md"), "a") as f:
        f.write("tampered\n")
    rc, log = verify(tampered2)
    check("G tampered artifact detected",
          rc == 1 and "manifest_hash_mismatch" in log)

    # ---- H: missing targets -> partial set, never zero artifacts ----
    out = os.path.join(root, "H-out")
    rc, log = run([sys.executable, REPRO, "finalize", "--case",
                   os.path.join(root, "A", "case.json"), "--targets",
                   os.path.join(root, "does-not-exist.json"),
                   "--obtained", os.path.join(root, "A", "obtained.json"),
                   "--out-dir", out])
    check("H finalize exit 1", rc == 1)
    check("H result.json exists",
          os.path.exists(os.path.join(out, "result.json")))
    res = load(os.path.join(out, "result.json"))
    check("H status partial, grade cannot_judge",
          res["status"] == "partial"
          and res["overall_verdict"] == "cannot_judge")

    # ---- I: determinism ----
    out2 = os.path.join(root, "A-out2")
    finalize(os.path.join(root, "A"), out2)
    same = True
    for name in ["result.json", "verdicts.json",
                 "reproduction_report.md", "rerun_manifest.json"]:
        with open(os.path.join(root, "A-out", name), "rb") as f:
            b1 = f.read()
        with open(os.path.join(out2, name), "rb") as f:
            b2 = f.read()
        same = same and b1 == b2
    check("I byte-identical rerun", same)

    # ---- J: platform layout simulation ----
    skill_dir = os.path.join(root, "weekly-skill")
    shutil.copytree(PKG, skill_dir)
    work = os.path.join(root, "j-work")
    out = os.path.join(root, "j-out")
    os.makedirs(work)
    for name in ["case.json", "targets.json", "method_elements.json",
                 "materials.json", "parameters.json", "attribution.json",
                 "runs.json", "raw_data.csv"]:
        shutil.copy(os.path.join(skill_dir, "examples", name),
                    os.path.join(work, name))
    rc, log = run([sys.executable,
                   os.path.join(skill_dir, "scripts", "reproduce.py"),
                   "init", "--case", os.path.join(work, "case.json"),
                   "--out-dir", out], cwd=root)
    rc2, log2 = run([sys.executable,
                     os.path.join(skill_dir, "scripts",
                                  "reproduce_example.py"),
                     os.path.join(work, "raw_data.csv"),
                     "--out-dir", work], cwd=root)
    rc3, log3 = run([sys.executable,
                     os.path.join(skill_dir, "scripts", "reproduce.py"),
                     "finalize", "--case",
                     os.path.join(work, "case.json"), "--targets",
                     os.path.join(work, "targets.json"), "--obtained",
                     os.path.join(work, "obtained.json"),
                     "--method-elements",
                     os.path.join(work, "method_elements.json"),
                     "--materials", os.path.join(work, "materials.json"),
                     "--parameters", os.path.join(work, "parameters.json"),
                     "--attribution",
                     os.path.join(work, "attribution.json"), "--runs",
                     os.path.join(work, "runs.json"), "--out-dir", out],
                    cwd=root)
    rc4, log4 = run([sys.executable,
                     os.path.join(skill_dir, "scripts", "reproduce.py"),
                     "verify", "--out-dir", out], cwd=root)
    check("J platform-layout init+run+finalize+verify",
          (rc, rc2, rc3, rc4) == (0, 0, 0, 0),
          f"rcs={rc},{rc2},{rc3},{rc4}")
    res = load(os.path.join(out, "result.json"))
    check("J example grade partially_reproduced",
          res["overall_verdict"] == "partially_reproduced")

    print(f"\n{len(FAILURES)} failure(s)")
    return 1 if FAILURES else 0


if __name__ == "__main__":
    sys.exit(main())
