# Self-test — paper-reproduction-verification

## v2 (driver: scripts/reproduce.py)

v2 adds a driver script so the deliverable no longer depends on the
agent hand-assembling `result.json` or deriving the grade in prose:
contract injection from `/input/case.json` (provisional field-complete
result at `init`), hard-gate judging (tolerance + reported-CI
containment), seed-median stability and perturbation-flip flags,
hard-rule grade derivation, machine-checked attribution (every
discrepancy needs ranked causes with discriminating checks;
`method_error` requires exhausted variants and a refuted
implementation-difference check), method-elements obstacle grading
(fatal / inferable / negligible), a rerun manifest with SHA-256, and a
`verify` gate that independently recomputes verdicts and grade from
the input copies inside the output directory. `finalize` never exits
with zero artifacts.

### Worked example through the v2 flow (real run)

Commands are the verbatim block in SKILL.md (init → env snapshot →
reproduce_example → finalize → verify), run from a clean work
directory. Real output:

```
init: provisional result.json written for case EXAMPLE-REPRO-001 (14 contract fields)
snapshot written: env_snapshot.json (48 packages, 3 input files)
ge_threshold: TP=25 FN=5 FP=4 TN=26 acc=0.8500 sens=0.8333 spec=0.8667
gt_threshold: TP=24 FN=6 FP=4 TN=26 acc=0.8333 sens=0.8000 spec=0.8667
normalized_z0: TP=25 FN=5 FP=5 TN=25 acc=0.8333 sens=0.8333 spec=0.8333
AUC rank=0.9250 full_roc=0.9250 coarse=0.9228
mean positive score=0.6527; tie samples: ['P01']
finalize: grade=partially_reproduced status=complete summary={"variant_dependent": 3, "mismatch": 1, "near": 1, "not_attemptable": 1} fails=0 unfilled=0
verify: PASS (0 fail(s)); grade=partially_reproduced
```

The script-derived grade (`partially_reproduced`) matches the v1
hand-derived conclusion, and the v1 comparator cross-check agrees on
every verdict (`compare_results.py` summary identical:
variant_dependent 3, mismatch 1, near 1, not_attemptable 1). Artifacts
in `examples/outputs/` (result.json with all 14 contract fields filled,
verdicts, discrepancy register generated from the machine-checked
attribution, sensitivity, rerun manifest, self-check).

### Truth-based self-test (real run)

`python3 examples/selftest_v2.py` generates synthetic cases with
planted ground truth and asserts driver behaviour — 39/39 PASS:

- **A reproduced**: obtained 0.815 vs reported 0.80 with reported CI
  [0.76, 0.84] judged match by CI containment (outside the 0.005
  tolerance); exact count match; grade `reproduced`, status complete,
  verify PASS.
- **B seed instability**: seeds [0.91, 0.93, 0.86, 0.87, 0.915] vs
  reported 0.90 (tol 0.02): median 0.91 → match, match stability
  exactly 0.4 → `low_seed_stability` flag, grade capped at
  `partially_reproduced`.
- **C reporting error**: mismatch with attribution resolved to
  `reporting_error` (implementation difference refuted by independent
  recomputation; text-vs-table check supports) → `not_reproduced`
  (sub-case materials_do_not_support_claim). Negative: claiming
  `method_error` without refuting implementation difference fails
  finalize and verify with `method_error_unearned`.
- **D fatal obstacle**: missing data element graded fatal → central
  target not_attemptable → `not_reproduced` (sub-case
  not_reproducible_from_provided_materials). Negative: an inferable
  obstacle with a single variant fails validate
  (`inferable_single_variant`) until a `decision_ref` is recorded.
- **E perturbation flip**: base 0.805 match vs `lr+10%` 0.77 mismatch
  → `perturbation_sensitive` flag, grade `partially_reproduced`.
- **F contract honesty**: unknown contract field `sponsor_notes` →
  listed in `unfilled_contract_fields`, status partial, verify PASS;
  a mismatch without attribution fails finalize/verify with
  `attribution_missing` until an unresolved entry with named missing
  evidence is supplied.
- **G tamper**: editing the stored grade → `grade_mismatch`; editing
  an artifact → `manifest_hash_mismatch`; both fail verify.
- **H missing targets file**: finalize exits 1 but still writes a
  field-complete partial set (grade `cannot_judge`) — never zero
  artifacts.
- **I determinism**: two finalize runs byte-identical across
  result.json, verdicts.json, reproduction_report.md, and
  rerun_manifest.json.
- **J platform layout**: package copied to an isolated
  `weekly-skill` directory, SKILL.md verbatim commands run from
  another working directory → init/run/finalize/verify all exit 0,
  grade `partially_reproduced`.

### v2 limits

- The driver checks structure, arithmetic, and gate consistency; it
  does not judge whether an attribution's semantic claim is true —
  that rests on the discriminating checks the agent actually ran,
  whose results are recorded and machine-checked for presence and
  consistency, not for scientific correctness.
- Contract filling maps field names semantically (exact → alias →
  token match); a field with no honest source stays null and listed
  unfilled with status partial, by design.
- Seed stability and perturbation flags use declared thresholds
  (stability < 0.5; any verdict change under perturbation); they cap
  the grade but do not replace domain judgement about whether a
  flagged instability matters.
- The worked example remains a deterministic recomputation; training
  runs and GPU nondeterminism are covered by the same
  checkpoint/seed/decision-log contract but are not demonstrated
  end-to-end here.

## v1 self-test (preserved)

All outputs below are real runs of the bundled scripts on the synthetic
worked example in `examples/`. The example paper is constructed (see the
banner in `examples/paper-excerpt.md`); its reported values were chosen to
exercise every verdict class. Nothing here is a formal case result.

## Setup

```
python3 examples/make_example_data.py        # seed 7 -> examples/raw_data.csv (60 rows)
python3 scripts/env_snapshot.py --out examples/outputs/env_snapshot.json \
    examples/raw_data.csv examples/targets.json examples/paper-excerpt.md
python3 scripts/reproduce_example.py examples/raw_data.csv --out-dir examples/outputs
python3 scripts/compare_results.py examples/targets.json \
    examples/outputs/obtained.json --out-dir examples/outputs
```

Targets and tolerances were declared in `examples/targets.json` before the
reproduction run (policy recorded in that file).

## Run output (real)

```
snapshot written: examples/outputs/env_snapshot.json (48 packages, 3 input files)
ge_threshold: TP=25 FN=5 FP=4 TN=26 acc=0.8500 sens=0.8333 spec=0.8667
gt_threshold: TP=24 FN=6 FP=4 TN=26 acc=0.8333 sens=0.8000 spec=0.8667
normalized_z0: TP=25 FN=5 FP=5 TN=25 acc=0.8333 sens=0.8333 spec=0.8333
AUC rank=0.9250 full_roc=0.9250 coarse=0.9228
mean positive score=0.6527; tie samples: ['P01']
{"variant_dependent": 3, "mismatch": 1, "near": 1, "not_attemptable": 1}
T1: variant_dependent
T2: variant_dependent
T3: variant_dependent
T4: mismatch
T5: near
T6: not_attemptable
compare exit: 1
```

## What the example demonstrates

- **Variant-dependence as evidence (T1–T3).** One positive sample (P01)
  sits at exactly 0.500 and the paper never states the tie rule. The
  strict `>` reading is the unique variant matching all three Table 2
  values; `>=` fails T1/T2. The Appendix A z-score normalization reading
  matches T1 by coincidence (TP=25, FP=5) but is refuted by T3
  specificity — so the appendix/Table 2 conflict is attributed, not
  averaged away. Full attribution: `examples/attribution.json` (rendered in `examples/outputs/discrepancy_register.md`).
- **Mismatch with narrowed attribution (T4).** Reported AUC 0.91 vs
  obtained 0.9250 (rank), 0.9250 (full-ROC trapezoidal — an independent
  recomputation path, abs diff 0.0, refuting implementation error), and
  0.9228 (coarse-grid variant). All outside the near band (0.01). The
  register narrows the cause to data-version vs reporting-error and names
  the missing evidence (the paper's own per-sample scores / train scores)
  instead of guessing.
- **Near = reporting rounding (T5).** Obtained mean 0.6527 vs reported
  0.65: outside the tight 0.001 tolerance, inside the 0.01 rounding unit
  of the two-decimal printed value.
- **Not attemptable stays visible (T6).** The external-cohort claim is
  registered with its missing materials named; it is neither dropped nor
  counted as reproduced.
- **Graded conclusion.** `examples/outputs/reproduction_report.md` concludes
  *partially reproduced* and cites the target rows it rests on.

## Determinism and edge cases (real runs)

- Re-running `reproduce_example.py` + `compare_results.py` into a clean
  directory produced byte-identical `obtained.json` and `verdicts.json`
  (`diff` clean).
- Missing input file → `input error: ...`, exit 2.
- Tolerance types: `exact` (100 vs 100 → match), `rel` 0.02 (50.9 vs 50.0
  → match), and a target with no obtained value → `not_attempted`, exit 1.
- `env_snapshot.py` recorded interpreter, platform, 48 package versions,
  and SHA-256/size for the three example inputs.

## Limits of this self-test

- The example exercises deterministic metric recomputation from released
  per-sample data. It does not exercise training runs, GPU nondeterminism,
  or repository-based reproduction; SKILL.md covers those via the same
  checkpoint/decision-log contract (multi-seed verdicts, environment
  snapshot comparison), but they are not demonstrated end-to-end here.
- `compare_results.py` computes numeric verdicts and emits the register
  skeleton; candidate-cause ranking and discriminating-check execution
  are agent work under SKILL.md Step 6, demonstrated in the filled
  register rather than automated.
