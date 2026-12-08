#!/usr/bin/env python3
"""v3 truth-set self-test for citation-check (stdlib only).

Runs init -> build -> verify on sample/input (fictional planted
defects) and asserts the mechanical verdicts. Also covers the
lazy-agent path (no overrides), an override flip, contract
filling, and run-to-run determinism.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
PKG = os.path.dirname(HERE)
DRIVER = os.path.join(PKG, "verify_citations.py")
INPUT_DIR = os.path.join(HERE, "input")

fails = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f" — {detail}" if detail else ""))
    if not cond:
        fails.append(name)


def run(args):
    r = subprocess.run([sys.executable, DRIVER] + args,
                       capture_output=True, text=True)
    return r


def find_claim(claims, needle):
    for c in claims:
        if needle in c["claim_text"]:
            return c
    return None


def main():
    tmp = tempfile.mkdtemp(prefix="cc-v3-")
    out1, work1 = os.path.join(tmp, "out1"), os.path.join(tmp, "work1")
    r = run(["init", "--input-dir", INPUT_DIR, "--out-dir", out1,
             "--work-dir", work1])
    check("init exit 0", r.returncode == 0, r.stdout.strip()[-200:])
    ledger = json.load(open(os.path.join(work1, "ledger.json")))
    claims = ledger["claims"]
    check("every claim has a verdict",
          all(c.get("verdict") for c in claims),
          f"{len(claims)} claims")
    check("no unchecked claims",
          not [c for c in claims if not c.get("verdict")])
    check("provisional verdicts name confirmation evidence",
          all(c.get("confirmation_evidence") for c in claims
              if c.get("provisional")))

    expect = [
        ("declined by 38 min over the past decade", "supported"),
        ("68% of students use phones in bed (Garcia", "unsupported"),
        ("first study to link", "unsupported"),
        ("slept 60 min less", "contradicted"),
        ("delays melatonin onset by about 30 min in adolescents",
         "partially_supported"),
        ("pooled correlation of r = 0.31", "unsupported"),
        ("68% of students use phones in bed [2]", "contradicted"),
        ("significantly reduced sleep duration (p = 0.08)",
         "contradicted"),
        ("stronger in girls", "unverifiable_from_provided_sources"),
        ("declined among adolescents aged 12-18 between 2010 and 2020",
         "supported"),
        ("improves sleep quality in adolescents", "contradicted"),
        ("68 of 412 students (16.5%) reported using phones in bed",
         "supported"),
        ("students slept 42 min more on school nights", "contradicted"),
        ("fully offsets weekday sleep debt", "unsupported"),
    ]
    for needle, verdict in expect:
        c = find_claim(claims, needle)
        check(f"verdict [{needle[:40]}...] == {verdict}",
              c is not None and c["verdict"] == verdict,
              f"got {c['verdict'] if c else 'CLAIM NOT FOUND'}")
    c = find_claim(claims, "improves sleep quality")
    check("reversed conclusion is S1", c and c["severity"] == "S1")
    c = find_claim(claims, "fully offsets weekday sleep debt")
    check("dangling [7] is S1", c and c["severity"] == "S1")
    c = find_claim(claims, "68% of students use phones in bed [2]")
    nums = (c.get("checks", {}).get("number_match", {})
            .get("numbers") or []) if c else []
    check("count-as-percent recomputed as mismatch",
          any(n.get("recomputed_result") == "mismatch"
              and n.get("count_read_as_percent") for n in nums),
          json.dumps(nums)[:200])
    c = find_claim(claims, "delays melatonin onset by about 30 min")
    check("population excess named",
          c and "population" in (c.get("unsupported_part") or "")
          or (c and "age range" in (c.get("unsupported_part") or "")),
          (c or {}).get("unsupported_part", ""))
    check("findings adjudicated from audit",
          len(ledger["findings"]) >= 4,
          f"{len(ledger['findings'])} findings")
    check("coverage all resolved",
          all(ledger["coverage_checklist"].get(k)
              for k in ("factual_verification", "citation_support",
                        "method_design", "statistical_reporting",
                        "argument_chain", "academic_norms")))

    # lazy-agent build (no overrides)
    r = run(["build", "--case", os.path.join(INPUT_DIR, "case.json"),
             "--ledger", os.path.join(work1, "ledger.json"),
             "--audit", os.path.join(work1, "audit.json"),
             "--claims", os.path.join(work1, "claims_draft.json"),
             "--input-dir", INPUT_DIR, "--out-dir", out1])
    check("lazy build exit 0", r.returncode == 0, r.stdout.strip()[-200:])
    result = json.load(open(os.path.join(out1, "result.json")))
    check("only deliberate field unfilled",
          result["unfilled_contract_fields"] == ["journal_submission_id"],
          str(result["unfilled_contract_fields"]))
    check("issue_list filled and non-empty",
          bool(result.get("issue_list")))
    check("evidence_basis filled",
          bool(result.get("evidence_basis")))
    check("status partial only via unfilled field",
          result["status"] == "partial" and not result["gate_failures"],
          f"status={result['status']} failures={result['gate_failures']}")
    r = run(["verify", "--out-dir", out1, "--case",
             os.path.join(INPUT_DIR, "case.json")])
    check("verify PASS on lazy path", r.returncode == 0,
          r.stdout.strip()[-200:])

    # override flip
    target = find_claim(claims, "students slept 42 min more")
    overrides = {target["claim_id"]: {
        "verdict": "partially_supported",
        "unsupported_part": "direction word 'more' reverses the "
                            "source's 'less'; the 42 min magnitude "
                            "itself matches",
        "correction": "Change 'more' to 'less' to match SRC-02, "
                      "or drop the quotation marks and paraphrase.",
        "severity": "S3"}}
    ov_path = os.path.join(work1, "overrides.json")
    json.dump(overrides, open(ov_path, "w"))
    r = run(["build", "--case", os.path.join(INPUT_DIR, "case.json"),
             "--ledger", os.path.join(work1, "ledger.json"),
             "--overrides", ov_path,
             "--input-dir", INPUT_DIR, "--out-dir", out1])
    check("override build exit 0", r.returncode == 0)
    result = json.load(open(os.path.join(out1, "result.json")))
    flipped = find_claim(result["ledger"],
                         "students slept 42 min more")
    check("override applied with basis agent_override",
          flipped and flipped["verdict"] == "partially_supported"
          and flipped["verdict_basis"] == "agent_override"
          and not flipped["provisional"])
    check("change_records recorded",
          any(rec.get("claim_id") == target["claim_id"]
              for rec in result.get("change_records", [])))
    r = run(["verify", "--out-dir", out1, "--case",
             os.path.join(INPUT_DIR, "case.json")])
    check("verify PASS after override", r.returncode == 0,
          r.stdout.strip()[-200:])

    # determinism
    out2, work2 = os.path.join(tmp, "out2"), os.path.join(tmp, "work2")
    run(["init", "--input-dir", INPUT_DIR, "--out-dir", out2,
         "--work-dir", work2])
    a = open(os.path.join(work1, "ledger.json"), "rb").read()
    b = open(os.path.join(work2, "ledger.json"), "rb").read()
    check("init deterministic (ledger byte-identical)", a == b)

    # platform-layout simulation: fresh shell per command, absolute path
    out3, work3 = os.path.join(tmp, "out3"), os.path.join(tmp, "work3")
    r = subprocess.run(
        f"python3 {DRIVER} init --input-dir {INPUT_DIR} "
        f"--out-dir {out3} --work-dir {work3}",
        shell=True, capture_output=True, text=True, cwd="/")
    check("layout sim init", r.returncode == 0, r.stdout.strip()[-150:])
    r = subprocess.run(
        f"python3 {DRIVER} build --case {INPUT_DIR}/case.json "
        f"--ledger {work3}/ledger.json --input-dir {INPUT_DIR} "
        f"--out-dir {out3}",
        shell=True, capture_output=True, text=True, cwd="/")
    check("layout sim build", r.returncode == 0, r.stdout.strip()[-150:])
    r = subprocess.run(
        f"python3 {DRIVER} verify --out-dir {out3} "
        f"--case {INPUT_DIR}/case.json",
        shell=True, capture_output=True, text=True, cwd="/")
    check("layout sim verify PASS", r.returncode == 0,
          r.stdout.strip()[-150:])

    shutil.rmtree(tmp, ignore_errors=True)
    print(f"\n{'ALL PASS' if not fails else 'FAILURES: ' + str(fails)}")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
