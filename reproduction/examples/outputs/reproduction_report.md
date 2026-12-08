# Reproducibility report — Synthetic worked example: A Threshold Classifier for Screening Scores

Case: `EXAMPLE-REPRO-001` · Status: complete · Overall verdict: **partially_reproduced**

## 1. Materials register

| Material | Declared where | Located version | Status | Blocks |
|---|---|---|---|---|
| paper excerpt (synthetic worked example) | examples/paper-excerpt.md (banner-declared synthetic) | as provided in examples/ | located |  |
| per-sample scores and labels (evaluation set) | Section 3 ('released with this excerpt') | examples/raw_data.csv; SHA-256 recorded in env_snapshot.json | located |  |
| external cohort per-sample scores and labels (paper states data available on request; not provided) | Section 4 | None | missing | T6 |

Missing materials are registered, never silently skipped or substituted.

## 2. Method elements checklist

| Element | Status | Paper statement / locator | Restored value | Obstacle grade | Affected targets |
|---|---|---|---|---|---|
| data | stated | Per-sample scores and labels released with the excerpt (60 samples). | examples/raw_data.csv (60 rows; SHA-256 in env_snapshot.json) | None |  |
| preprocessing | stated | Section 3 classifies raw scores at 0.5; Appendix A says scores were z-score normalized with threshold 0. The two statements cannot both describe Table 2. | Both readings run as variants (raw-score primary; normalized_z0 variant) | None |  |
| model | stated | Threshold classifier on screening scores in [0, 1]. | Threshold classifier, threshold 0.5 | None |  |
| hyperparameters | missing | Threshold 0.5 stated; the tie rule at exactly 0.5 is never stated (prose: 'above the threshold'). | Both tie readings run as variants (ge_threshold, gt_threshold) | inferable | T1, T2, T3 |
| random_seed | missing | No seed mentioned; the computation is a deterministic recomputation from released scores. | No stochastic step; seed not applicable | negligible | T1, T2, T3, T4, T5 |
| environment_versions | missing | No software environment declared in the excerpt. | Recorded in env_snapshot.json (stdlib-only scripts) | negligible | T1, T2, T3, T4, T5 |
| evaluation_metric | inferred | Accuracy, sensitivity, specificity, AUC named; the AUC computation variant is not stated. | Rank-based (Mann-Whitney) AUC primary; full-ROC trapezoidal and coarse-grid trapezoidal run as discriminating checks (D-002) | None |  |
| split_protocol | stated | 60-sample evaluation set (30 positive / 30 negative); no train/test split described. | Full 60-sample set as released | None |  |

## 3. Target inventory (tolerances declared before runs)

Tolerance policy: Declared before running reproduce_example.py. Rates from a deterministic recomputation on released per-sample scores: abs 0.005 (half the 0.1% print precision, plus transcription slack). Mean score: abs 0.001 (recomputable from released 3-decimal scores to ~0.0001; band allows transcription slack only).

| ID | Target | Reported (as printed) | Reported CI | Conditions | Locator | Tolerance (abs) | Central |
|---|---|---|---|---|---|---|---|
| T1 | accuracy | 83.3% |  | threshold 0.5, 60-sample evaluation set (30 positive / 30 negative); tie rule at exactly 0.5 not stated; Appendix A normalization reading conflicts with Section 3 raw-score reading | Table 2, row 1 | 0.005 | yes |
| T2 | sensitivity | 80.0% |  | same classifier and evaluation set as T1 | Table 2, row 2 | 0.005 | yes |
| T3 | specificity | 86.7% |  | same classifier and evaluation set as T1 | Table 2, row 3 | 0.005 | yes |
| T4 | AUC | 0.91 |  | evaluation set scores; AUC computation variant not stated | Section 4, paragraph 1 | 0.005 | yes |
| T5 | mean positive score | 0.65 |  | 30 positive samples in evaluation set | Section 4, paragraph 1 | 0.001 | yes |
| T6 | external validation accuracy | 86% |  | external validation cohort; cohort size and composition not stated | Section 4, paragraph 1 | 0.005 | no |

## 4. Parameter restoration

| Parameter | Value used | Provenance | Locator / file | Alternatives | Conflicts |
|---|---|---|---|---|---|
| classification threshold | 0.5 | paper | Section 3; Table 2 caption | None |  |
| tie rule at score exactly 0.5 | both readings run as variants (ge_threshold: >= 0.5; gt_threshold: > 0.5) | reproducer | D-001 | >= 0.5 vs > 0.5 | Section 3 prose says 'above the threshold' but never states the tie rule; Table 2 values discriminate the readings |
| score preprocessing | raw scores (primary variants); z-score normalized with threshold 0 (normalized_z0 variant) | paper | Section 3 (raw scores) vs Appendix A (z-score normalization) | raw vs z-normalized | Appendix A normalization statement conflicts with the Section 3 raw-score classification behind Table 2 |
| AUC computation variant | rank-based Mann-Whitney (primary); full-ROC trapezoidal and coarse-grid trapezoidal as discriminating checks | reproducer | D-002 | rank-based vs trapezoidal variants |  |

## 5. Environment

- Python: 3.12.3 (CPython)
- Platform: Linux 7.0.0-44-generic x86_64
- Packages recorded: 48
- Input files hashed: 3

## 6. Run record

| Run | Command | Seed | Exit | Sanity check | Output |
|---|---|---|---|---|---|
| R1 | python3 scripts/reproduce_example.py examples/raw_data.csv --out-dir examples/outputs | None | 0 | pass: 60 rows (30 positive / 30 negative); confusion counts sum to 60 per variant; rank AUC vs full-ROC trapezoidal abs diff 0.0 (checks.json) | examples/outputs/obtained.json; examples/outputs/checks.json |
| R2 | python3 scripts/env_snapshot.py --out examples/outputs/env_snapshot.json examples/raw_data.csv examples/targets.json examples/paper-excerpt.md | None | 0 | pass: snapshot written with input SHA-256 for all 3 inputs | examples/outputs/env_snapshot.json |
| R3 | python3 scripts/compare_results.py examples/targets.json examples/outputs/obtained.json --out-dir examples/outputs | None | 1 | pass: v1 comparator cross-check; exit 1 expected (one mismatch present); verdicts agree with reproduce.py finalize | examples/outputs/verdicts.json (v1 cross-check) |

## 7. Verdict table

| ID | Reported | Obtained (median) | Diff | Verdict |
|---|---|---|---|---|
| T1 | 0.833 | 0.85 | +0.017 | mismatch (outside_bands) [ge_threshold] |
| T1 | 0.833 | 0.833333 | +0.000333333 | match (within_tolerance) [gt_threshold] |
| T1 | 0.833 | 0.833333 | +0.000333333 | match (within_tolerance) [normalized_z0] |
| T1 | 0.833 | — | — | target verdict: variant_dependent |
| T2 | 0.8 | 0.833333 | +0.0333333 | mismatch (outside_bands) [ge_threshold] |
| T2 | 0.8 | 0.8 | +0 | match (within_tolerance) [gt_threshold] |
| T2 | 0.8 | 0.833333 | +0.0333333 | mismatch (outside_bands) [normalized_z0] |
| T2 | 0.8 | — | — | target verdict: variant_dependent |
| T3 | 0.867 | 0.866667 | -0.000333333 | match (within_tolerance) [ge_threshold] |
| T3 | 0.867 | 0.866667 | -0.000333333 | match (within_tolerance) [gt_threshold] |
| T3 | 0.867 | 0.833333 | -0.0336667 | mismatch (outside_bands) [normalized_z0] |
| T3 | 0.867 | — | — | target verdict: variant_dependent |
| T4 | 0.91 | 0.922778 | +0.0127778 | mismatch (outside_bands) [coarse_grid_auc] |
| T4 | 0.91 | 0.925 | +0.015 | mismatch (outside_bands) [independent_recompute_full_roc] |
| T4 | 0.91 | 0.925 | +0.015 | mismatch (outside_bands) [rank_auc] |
| T4 | 0.91 | — | — | target verdict: mismatch |
| T5 | 0.65 | 0.6527 | +0.0027 | near (rounding_unit) [primary] |
| T6 | 0.86 | — | — | not_attemptable |

## 8. Sensitivity (seeds and perturbations)

No multi-seed or perturbation groups in the obtained values; sensitivity not exercised for this case.

## 9. Discrepancy register and attribution

### T1 — accuracy [variant_dependent]
- Reported: 0.833 — Table 2, row 1
- Variant ge_threshold: obtained 0.85, diff +0.017 -> mismatch (outside_bands)
- Variant gt_threshold: obtained 0.833333, diff +0.000333333 -> match (within_tolerance)
- Variant normalized_z0: obtained 0.833333, diff +0.000333333 -> match (within_tolerance)
- Candidate causes (ranked):
  - underspecified_parameter — check: identify samples at exactly 0.500 and recompute T1 under both tie rules — status: ran — result: one positive sample (P01) sits at 0.500; the strict > reading matches T1 exactly (0.8333 vs 0.833), >= gives 0.8500 — supports: True
  - implementation_difference — check: recompute accuracy from confusion counts by an independent path — status: ran — result: confusion counts in checks.json reproduce every variant's accuracy exactly — supports: False
  - underspecified_parameter — check: recompute all targets under the Appendix A z-score normalization reading — status: ran — result: normalization matches T1 by coincidence (TP=25, FP=5) but fails T2/T3; refuted as the pipeline behind Table 2 (see T3) — supports: False
- Attribution: resolved — underspecified_parameter

### T2 — sensitivity [variant_dependent]
- Reported: 0.8 — Table 2, row 2
- Variant ge_threshold: obtained 0.833333, diff +0.0333333 -> mismatch (outside_bands)
- Variant gt_threshold: obtained 0.8, diff +0 -> match (within_tolerance)
- Variant normalized_z0: obtained 0.833333, diff +0.0333333 -> mismatch (outside_bands)
- Candidate causes (ranked):
  - underspecified_parameter — check: recompute T2 under both tie rules and the normalization reading — status: ran — result: strict > is the unique variant matching T2 (0.8000); >= and normalization both give 0.8333 — supports: True
  - implementation_difference — check: recompute sensitivity from confusion counts by an independent path — status: ran — result: counts in checks.json reproduce every variant's sensitivity exactly — supports: False
- Attribution: resolved — underspecified_parameter

### T3 — specificity [variant_dependent]
- Reported: 0.867 — Table 2, row 3
- Variant ge_threshold: obtained 0.866667, diff -0.000333333 -> match (within_tolerance)
- Variant gt_threshold: obtained 0.866667, diff -0.000333333 -> match (within_tolerance)
- Variant normalized_z0: obtained 0.833333, diff -0.0336667 -> mismatch (outside_bands)
- Candidate causes (ranked):
  - underspecified_parameter — check: recompute T3 under the Appendix A normalization reading — status: ran — result: normalization gives specificity 0.8333, outside tolerance, while both raw-score tie readings give 0.8667; the underspecified/conflicting preprocessing statement drives T3's variant-dependence and the Appendix A reading is refuted as the Table 2 pipeline — supports: True
  - implementation_difference — check: recompute specificity from confusion counts by an independent path — status: ran — result: counts in checks.json reproduce every variant's specificity exactly; no negative sample sits at 0.500, so T3 is tie-rule insensitive — supports: False
- Attribution: resolved — underspecified_parameter

### T4 — AUC [mismatch]
- Reported: 0.91 — Section 4, paragraph 1
- Variant coarse_grid_auc: obtained 0.922778, diff +0.0127778 -> mismatch (outside_bands)
- Variant independent_recompute_full_roc: obtained 0.925, diff +0.015 -> mismatch (outside_bands)
- Variant rank_auc: obtained 0.925, diff +0.015 -> mismatch (outside_bands)
- Candidate causes (ranked):
  - implementation_difference — check: recompute AUC by an independent path (full-ROC trapezoidal vs rank-based) — status: ran — result: both paths give 0.9250, abs diff 0.0 — supports: False
  - underspecified_parameter — check: coarse-grid trapezoidal AUC at decile thresholds (candidate metric variant) — status: ran — result: 0.9228 — closer to 0.91 but still outside the 0.01 near band; does not explain the reported value — supports: False
  - data_version — check: recompute AUC on pooled train+test scores — status: cannot_run — result: no train scores are provided
  - reporting_error — check: find a computation on the released scores that yields 0.91 — status: cannot_run — result: no defensible computation on the released scores yields 0.91; provided materials cannot discriminate reporting error from data version
- Attribution: narrowed
- Missing evidence: per-sample scores from the paper's own run, or the train scores if pooling is the explanation

### T6 — external validation accuracy [not_attemptable]
- Reported: 0.86 — Section 4, paragraph 1
- Missing materials: external cohort per-sample scores and labels (paper states data available on request; not provided)
- Candidate causes: PENDING (attribution.json entry required; self-check fails until filled)
- Attribution: pending

## 10. Graded conclusion

**partially_reproduced**

- Attempted: T1, T2, T3, T4, T5
- Match: none
- Near: T5
- Mismatch: T4
- Variant-dependent: T1, T2, T3
- Not attempted: none
- Not attemptable: T6
- Flagged central targets: none

## 11. Re-run instructions

Third-party re-run, in order (see rerun_manifest.json for input/output SHA-256):

1. `python3 scripts/reproduce_example.py examples/raw_data.csv --out-dir examples/outputs`
2. `python3 scripts/env_snapshot.py --out examples/outputs/env_snapshot.json examples/raw_data.csv examples/targets.json examples/paper-excerpt.md`
3. `python3 scripts/compare_results.py examples/targets.json examples/outputs/obtained.json --out-dir examples/outputs`
4. `python3 $SKILL_DIR/scripts/reproduce.py init --case /input/case.json --out-dir /app/output`
5. `python3 $SKILL_DIR/scripts/env_snapshot.py --out /app/work/env_snapshot.json <input files...>`
6. `python3 $SKILL_DIR/scripts/reproduce.py finalize --case /input/case.json --targets /app/work/targets.json --obtained /app/work/obtained.json --method-elements /app/work/method_elements.json --materials /app/work/materials.json --parameters /app/work/parameters.json --attribution /app/work/attribution.json --runs /app/work/runs.json --env-snapshot /app/work/env_snapshot.json --out-dir /app/output`
7. `python3 $SKILL_DIR/scripts/reproduce.py verify --out-dir /app/output --case /input/case.json`

## 12. Uncertainty and limits

- T6: not attemptable; missing external cohort per-sample scores and labels (paper states data available on request; not provided)
- T6: attribution pending
