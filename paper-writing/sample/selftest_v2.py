#!/usr/bin/env python3
"""Ground-truth self-test for the v2 paper-writing skill.

Builds planted-defect variants in a temp directory and asserts the
checker/driver catches each one, then runs the full case flow in a
simulated platform layout (skill installed at skills/weekly-skill,
inputs under input/, work under app/work, outputs under app/output)
using the exact commands SKILL.md prescribes.

Run:  python3 sample/selftest_v2.py
Exit: 0 = all pass, 1 = failures (each printed).
Standard library only.
"""

import copy
import json
import os
import shutil
import subprocess
import sys
import tempfile

PKG = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(PKG, "scripts"))
import check_manuscript as cm  # noqa: E402

FAILURES = []
PASSES = 0


def check(name, condition, detail=""):
    global PASSES
    if condition:
        PASSES += 1
        print(f"PASS {name}")
    else:
        FAILURES.append(name)
        print(f"FAIL {name} {detail}")


def types_of(report):
    return {f["type"] for f in report["findings"]}


def load_sample(name):
    with open(os.path.join(PKG, "sample", name), encoding="utf-8") as fh:
        return fh.read()


MANIFEST = json.loads(load_sample("manifest.json"))
CLAIMS = json.loads(load_sample("claims.json"))
CORRECTED = load_sample("draft-corrected.md")
FLAWED = load_sample("draft-flawed.md")


def run(draft, manifest=None, claims=None):
    report, _f, _p = cm.run_checks(
        draft, manifest if manifest is not None else copy.deepcopy(MANIFEST),
        claims,
    )
    return report


# ---------------------------------------------------------------- T0 regression
rep = run(FLAWED, claims=copy.deepcopy(CLAIMS))
t = types_of(rep)
for expected in ("numeric_mismatch", "unresolved_citation",
                 "phantom_reference_entry", "missing_section",
                 "undeclared_figure_table", "caption_number_mismatch",
                 "declaration_missing", "abbreviation_not_defined",
                 "absence_overclaim", "duplicate_sentence",
                 "hedge_stacking", "claim_not_written", "rq_not_stated"):
    check(f"T0 flawed catches {expected}", expected in t)
check("T0 flawed derived mismatch is relative_improvement",
      any("relative_improvement" in f["message"] and "48.2" in f["message"]
          for f in rep["findings"] if f["type"] == "numeric_mismatch"))
check("T0 flawed unanchored lists pH absence claim",
      any("no effect on solution pH" in u["sentence"]
          for u in rep["claim_audit"]["unanchored_sentences"]))
rep = run(CORRECTED, claims=copy.deepcopy(CLAIMS))
check("T0 corrected zero errors", rep["summary"]["errors"] == 0,
      str(rep["summary"]))
check("T0 corrected claims 7/7 written and anchored",
      rep["summary"]["claims_written"] == 7
      and rep["summary"]["claims_anchored"] == 7)
check("T0 corrected zero unanchored", rep["summary"]["unanchored_claims"] == 0)
check("T0 corrected keeps chen2021 venue warning",
      "reference_field_missing" in types_of(rep))
check("T0 quantity sections agree across abstract/results",
      rep["quantity_sections"]["degradation_efficiency"] ==
      {"Abstract": [87.3], "Conclusion": [87.3], "Discussion": [87.3],
       "Results": [87.3]})

# ---------------------------------------------------------------- T1 derived/forms
m = copy.deepcopy(MANIFEST)
m["derived"][0]["value"] = 50.0
rep = run(CORRECTED, manifest=m)
check("T1 wrong declared derived value -> derived_mismatch",
      "derived_mismatch" in types_of(rep))
m = copy.deepcopy(MANIFEST)
for q in m["quantities"]:
    if q["id"] == "degradation_efficiency":
        q["forms"] = ["proportion"]
draft_prop = CORRECTED.replace(
    "achieved a degradation efficiency of 87.3% under the tested conditions",
    "achieved a degradation efficiency of 0.873 under the tested conditions")
rep = run(draft_prop, manifest=m)
check("T1 proportion form accepted when declared",
      not any(f["type"] == "numeric_mismatch"
              and "degradation_efficiency" in f["message"]
              for f in rep["findings"]))
rep = run(draft_prop)  # no forms declared
check("T1 proportion form rejected when undeclared",
      any(f["type"] == "numeric_mismatch"
          and "degradation_efficiency" in f["message"]
          for f in rep["findings"]))

# ---------------------------------------------------------------- T2 language gating
m = copy.deepcopy(MANIFEST)
m["design"]["causal_claims_allowed"] = False
m["design"]["type"] = "observational"
draft_obs = CORRECTED.replace(
    "Whether the composite retains this performance over repeated cycling, as examined for related systems by Park and Kim [park2021], remains to be established for the present material.",
    "The composite reduced dye concentration and improved treatment outcomes. "
    "The intervention had no effect on solution pH. "
    "The improvement was significant (p = 0.21). "
    "The composite may possibly suggest a potentially useful direction. "
    "The composite may possibly suggest a potentially useful direction.")
rep = run(draft_obs, manifest=m, claims=copy.deepcopy(CLAIMS))
t = types_of(rep)
check("T2 causal verbs flagged under observational design",
      "causal_language" in t)
check("T2 absence claim flagged", "absence_overclaim" in t)
check("T2 p=0.21 claimed significant -> error",
      "significance_misreported" in t)
check("T2 hedge stacking flagged", "hedge_stacking" in t)
check("T2 duplicate sentence flagged", "duplicate_sentence" in t)
long_sent = ("The composite photocatalyst " + "with its carefully "
             "engineered heterojunction interface and extended visible "
             "light absorption profile " * 6 + "performed well.")
rep = run(CORRECTED.replace("## Conclusion", long_sent + "\n\n## Conclusion"))
check("T2 over-long sentence flagged", "long_sentence" in types_of(rep))
rep = run(CORRECTED)  # experimental design: causal wording earned
check("T2 causal wording allowed under experimental design",
      "causal_language" not in types_of(rep))

# ---------------------------------------------------------------- T3 citations
draft_ay = CORRECTED.replace(
    "examined by Park and Kim [park2021]",
    "examined by Park and Kim (2021) and extended by Wang et al. (2022)")
rep = run(draft_ay, claims=copy.deepcopy(CLAIMS))
t = types_of(rep)
check("T3 phantom author-year citation caught",
      "unresolved_author_year_citation" in t)
check("T3 narrative author-year resolves (park2021 still cited)",
      not any(f["type"] == "uncited_reference" and "park2021" in f["message"]
              for f in rep["findings"]))
draft_year = CORRECTED.replace(
    "- [chen2021] Chen, L., Wu, H. (2021).",
    "- [chen2021] Chen, L., Wu, H. (2020).")
rep = run(draft_year)
check("T3 reference entry year mismatch caught",
      "reference_detail_mismatch" in types_of(rep))
m = copy.deepcopy(MANIFEST)
m["citation_style"] = "numbered"
draft_num = CORRECTED.replace("[chen2021]", "[1]").replace(
    "[smith2020]", "[2]").replace("[park2021]", "[3]")
draft_num = draft_num.replace("examined by Park and Kim [3]",
                              "examined by Park and Kim [3] and others [4]")
rep = run(draft_num, manifest=m)
check("T3 numbered citation out of range caught",
      "unresolved_author_year_citation" in types_of(rep))

# ---------------------------------------------------------------- T4 conflicts
m = copy.deepcopy(MANIFEST)
for q in m["quantities"]:
    if q["id"] == "degradation_efficiency":
        q["conflicted"] = True
        q["alt_values"] = [85.1]
rep = run(CORRECTED, manifest=m)
check("T4 silent conflict -> conflict_not_surfaced",
      "conflict_not_surfaced" in types_of(rep))
draft_conf = CORRECTED.replace(
    "## Data availability",
    "The two source records disagree on the headline efficiency "
    "(87.3% in the results table, 85.1% in the run log); the value "
    "above follows the results table. [AUTHOR: adjudicate the "
    "degradation_efficiency conflict]\n\n## Data availability")
rep = run(draft_conf, manifest=m)
check("T4 surfaced conflict passes",
      "conflict_not_surfaced" not in types_of(rep))

# ---------------------------------------------------------------- T5 captions
draft_cap = CORRECTED.replace(
    "**Figure 2.** Pseudo-first-order kinetic fit of the concentration decay (k = 0.042 per minute).",
    "**Figure 2.** Kinetic fit; the composite reached a degradation efficiency of 87.3%.")
rep = run(draft_cap)
t = types_of(rep)
check("T5 caption number traceable but unsupported -> warning only",
      "caption_number_not_supported" in t
      and "caption_number_mismatch" not in t)

# ---------------------------------------------------------------- T6 structure
m = copy.deepcopy(MANIFEST)
m["declarations"].append(
    {"field": "Ethics approval", "aliases": ["伦理"], "status": "provided"})
rep = run(CORRECTED, manifest=m)
check("T6 missing declaration field -> declaration_missing",
      "declaration_missing" in types_of(rep))
draft_order = CORRECTED.replace("## Results", "## Discussion", 1)
# swap: move Conclusion before Results by renaming trick is fragile;
# build directly instead:
parts = CORRECTED.split("## Results")
draft_order = parts[0] + "## Conclusion\n\nEarly conclusion.\n\n## Results" + parts[1]
rep = run(draft_order)
check("T6 out-of-order sections flagged",
      "section_out_of_order" in types_of(rep))
draft_noabs = CORRECTED.replace(
    "Across 120 independent runs, the catalyst achieved a degradation efficiency of 87.3% under the tested conditions, with a pseudo-first-order rate constant of k = 0.042 per minute. The improvement over the unmodified catalyst was statistically significant (p = 0.003).",
    "The catalyst performed well under the tested conditions.")
rep = run(draft_noabs)
check("T6 abstract without quantities flagged",
      "abstract_no_quantities" in types_of(rep))
m = copy.deepcopy(MANIFEST)
m["limits"]["section_word_max"] = {"Abstract": 20}
rep = run(CORRECTED, manifest=m)
check("T6 per-section word limit enforced",
      "section_word_limit" in types_of(rep))

# ---------------------------------------------------------------- T7 claims
claims = copy.deepcopy(CLAIMS)
claims["claims"].append({
    "id": "CX", "section": "Introduction",
    "statement": "The rate constant was 0.042 per minute",
    "keywords": ["rate constant", "0.042"],
    "anchors": [{"type": "quantity", "ref": "rate_constant"}],
    "strength": "descriptive"})
rep = run(CORRECTED, claims=claims)
check("T7 claim anchored to quantity absent from its section flagged",
      "claim_anchor_not_in_section" in types_of(rep))
m = copy.deepcopy(MANIFEST)
m["design"]["causal_claims_allowed"] = False
rep = run(CORRECTED, manifest=m, claims=copy.deepcopy(CLAIMS))
check("T7 causal claim under observational design -> error",
      "claim_strength_exceeds_design" in types_of(rep))
draft_noconcl = CORRECTED.replace(
    "The composite photocatalyst degrades methylene blue efficiently under visible light, with a degradation efficiency of 87.3% and well-defined pseudo-first-order kinetics.",
    "The composite photocatalyst shows well-defined pseudo-first-order kinetics.")
rep = run(draft_noconcl, claims=copy.deepcopy(CLAIMS))
check("T7 research question unanswered in conclusion flagged",
      "rq_not_answered" in types_of(rep))
claims = copy.deepcopy(CLAIMS)
claims["claims"].append({
    "id": "CY", "section": "Discussion",
    "statement": "The reaction temperature drove the improvement",
    "keywords": ["temperature"],
    "anchors": [{"type": "quantity", "ref": "temperature"}],
    "strength": "associational"})
draft_disc = CORRECTED.replace(
    "Whether the composite retains this performance",
    "The reaction temperature of 180 °C is consistent with the protocol. "
    "Whether the composite retains this performance")
rep = run(draft_disc, claims=claims)
check("T7 discussion claim without results anchor flagged",
      "discussion_claim_without_results_anchor" in types_of(rep))

# ---------------------------------------------------------------- T8 end-to-end
tmp = tempfile.mkdtemp(prefix="pw-selftest-")
try:
    skill_dir = os.path.join(tmp, "skills", "weekly-skill")
    shutil.copytree(PKG, skill_dir)
    input_dir = os.path.join(tmp, "input")
    work_dir = os.path.join(tmp, "app", "work")
    out_dir = os.path.join(tmp, "app", "output")
    os.makedirs(input_dir)
    os.makedirs(work_dir)
    shutil.copyfile(os.path.join(PKG, "sample", "case.json"),
                    os.path.join(input_dir, "case.json"))
    with open(os.path.join(input_dir, "task.md"), "w") as fh:
        fh.write("Write the manuscript from the provided materials.\n")
    driver = os.path.join(skill_dir, "scripts", "paper_writing.py")

    def sh(*argv):
        return subprocess.run([sys.executable, driver, *argv],
                              capture_output=True, text=True)

    r = sh("init", "--case", os.path.join(input_dir, "case.json"),
           "--out", out_dir, "--work", work_dir)
    check("T8 init exits 0", r.returncode == 0, r.stderr)
    prov = json.load(open(os.path.join(out_dir, "result.json")))
    check("T8 provisional result carries case_id and all contract fields",
          prov["case_id"] == "sample-case-001"
          and prov["status"] == "partial"
          and "manuscript" in prov and "journal_submission_id" in prov)
    check("T8 skeleton manuscript written",
          os.path.exists(os.path.join(out_dir, "manuscript.md")))
    # Agent steps: manifest + claims + draft into work dir.
    shutil.copyfile(os.path.join(PKG, "sample", "manifest.json"),
                    os.path.join(work_dir, "manifest.json"))
    shutil.copyfile(os.path.join(PKG, "sample", "claims.json"),
                    os.path.join(work_dir, "claims.json"))
    shutil.copyfile(os.path.join(PKG, "sample", "draft-corrected.md"),
                    os.path.join(work_dir, "manuscript.md"))
    r = sh("validate-manifest", "--manifest",
           os.path.join(work_dir, "manifest.json"))
    check("T8 validate-manifest passes sample manifest", r.returncode == 0,
          r.stdout + r.stderr)
    r = sh("check", "--draft", os.path.join(work_dir, "manuscript.md"),
           "--manifest", os.path.join(work_dir, "manifest.json"),
           "--claims", os.path.join(work_dir, "claims.json"),
           "--out-dir", out_dir)
    check("T8 check exits 0 on corrected draft", r.returncode == 0,
          r.stdout + r.stderr)
    r = sh("finalize", "--case", os.path.join(input_dir, "case.json"),
           "--draft", os.path.join(work_dir, "manuscript.md"),
           "--manifest", os.path.join(work_dir, "manifest.json"),
           "--claims", os.path.join(work_dir, "claims.json"),
           "--out", out_dir)
    check("T8 finalize exits 0", r.returncode == 0, r.stdout + r.stderr)
    result = json.load(open(os.path.join(out_dir, "result.json")))
    check("T8 result case_id + manuscript text filled",
          result["case_id"] == "sample-case-001"
          and "Visible-Light Photocatalytic" in result["manuscript"])
    check("T8 unfillable field null and listed, status partial",
          result["journal_submission_id"] is None
          and "journal_submission_id" in result["unfilled_contract_fields"]
          and result["status"] == "partial")
    check("T8 fact-source mapping carries derived formula",
          any(q.get("derived") and q.get("formula")
              for q in result["fact_source_mapping"]["quantities"]))
    check("T8 placeholders inventoried in result",
          len(result["placeholders"]) == 1)
    r = sh("verify", "--case", os.path.join(input_dir, "case.json"),
           "--out", out_dir)
    check("T8 verify PASS on finalized set", r.returncode == 0,
          r.stdout + r.stderr)
    # Determinism: finalize again -> byte-identical result.json.
    first = open(os.path.join(out_dir, "result.json"), "rb").read()
    sh("finalize", "--case", os.path.join(input_dir, "case.json"),
       "--draft", os.path.join(work_dir, "manuscript.md"),
       "--manifest", os.path.join(work_dir, "manifest.json"),
       "--claims", os.path.join(work_dir, "claims.json"),
       "--out", out_dir)
    second = open(os.path.join(out_dir, "result.json"), "rb").read()
    check("T8 finalize deterministic (byte-identical)", first == second)
    # Tamper: edit delivered manuscript -> verify must FAIL.
    with open(os.path.join(out_dir, "manuscript.md"), "a") as fh:
        fh.write("\nThe efficiency was 99.9%.\n")
    r = sh("verify", "--case", os.path.join(input_dir, "case.json"),
           "--out", out_dir)
    check("T8 verify FAILs on tampered manuscript", r.returncode == 1,
          r.stdout)
    # Lazy agent: finalize with a missing draft -> partial set exists.
    out2 = os.path.join(tmp, "app", "output2")
    r = sh("finalize", "--case", os.path.join(input_dir, "case.json"),
           "--draft", os.path.join(work_dir, "no-such-draft.md"),
           "--manifest", os.path.join(work_dir, "manifest.json"),
           "--out", out2)
    check("T8 finalize with missing draft still writes partial set",
          r.returncode == 0
          and os.path.exists(os.path.join(out2, "result.json"))
          and os.path.exists(os.path.join(out2, "manuscript.md")),
          r.stdout + r.stderr)
    res2 = json.load(open(os.path.join(out2, "result.json")))
    check("T8 missing-draft result is honestly partial",
          res2["status"] == "partial"
          and any("skeleton" in u for u in res2["uncertainties"]))
    r = sh("verify", "--case", os.path.join(input_dir, "case.json"),
           "--out", out2)
    check("T8 verify PASSes integrity of honest partial set",
          r.returncode == 0, r.stdout + r.stderr)
finally:
    shutil.rmtree(tmp, ignore_errors=True)

# ---------------------------------------------------------------- T9 validate gate
sys.path.insert(0, os.path.join(PKG, "scripts"))
import paper_writing as pw  # noqa: E402

m = copy.deepcopy(MANIFEST)
del m["quantities"][0]["source"]
errors, _w = pw.validate_manifest(m)
check("T9 quantity without source -> validation error",
      any("no source" in e for e in errors))
m = copy.deepcopy(MANIFEST)
m["derived"][0]["formula"] = "(degradation_efficiency - nope) / nope * 100"
errors, _w = pw.validate_manifest(m)
check("T9 derived formula with unknown id -> validation error",
      len(errors) >= 1)

print(f"\n{PASSES} passed, {len(FAILURES)} failed")
if FAILURES:
    print("failures:", ", ".join(FAILURES))
    sys.exit(1)
