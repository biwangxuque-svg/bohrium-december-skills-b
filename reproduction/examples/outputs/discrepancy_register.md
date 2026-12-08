# Discrepancy register

Numeric facts computed by reproduce.py; candidate causes and check results come from attribution.json (machine-checked). PENDING entries fail the self-check until filled.

## T1 — accuracy [variant_dependent]
- Reported: 0.833 — Table 2, row 1
- Variant ge_threshold: obtained 0.85, diff +0.017 -> mismatch (outside_bands)
- Variant gt_threshold: obtained 0.833333, diff +0.000333333 -> match (within_tolerance)
- Variant normalized_z0: obtained 0.833333, diff +0.000333333 -> match (within_tolerance)
- Candidate causes (ranked):
  - underspecified_parameter — check: identify samples at exactly 0.500 and recompute T1 under both tie rules — status: ran — result: one positive sample (P01) sits at 0.500; the strict > reading matches T1 exactly (0.8333 vs 0.833), >= gives 0.8500
  - implementation_difference — check: recompute accuracy from confusion counts by an independent path — status: ran — result: confusion counts in checks.json reproduce every variant's accuracy exactly
  - underspecified_parameter — check: recompute all targets under the Appendix A z-score normalization reading — status: ran — result: normalization matches T1 by coincidence (TP=25, FP=5) but fails T2/T3; refuted as the pipeline behind Table 2 (see T3)
- Attribution: resolved — underspecified_parameter

## T2 — sensitivity [variant_dependent]
- Reported: 0.8 — Table 2, row 2
- Variant ge_threshold: obtained 0.833333, diff +0.0333333 -> mismatch (outside_bands)
- Variant gt_threshold: obtained 0.8, diff +0 -> match (within_tolerance)
- Variant normalized_z0: obtained 0.833333, diff +0.0333333 -> mismatch (outside_bands)
- Candidate causes (ranked):
  - underspecified_parameter — check: recompute T2 under both tie rules and the normalization reading — status: ran — result: strict > is the unique variant matching T2 (0.8000); >= and normalization both give 0.8333
  - implementation_difference — check: recompute sensitivity from confusion counts by an independent path — status: ran — result: counts in checks.json reproduce every variant's sensitivity exactly
- Attribution: resolved — underspecified_parameter

## T3 — specificity [variant_dependent]
- Reported: 0.867 — Table 2, row 3
- Variant ge_threshold: obtained 0.866667, diff -0.000333333 -> match (within_tolerance)
- Variant gt_threshold: obtained 0.866667, diff -0.000333333 -> match (within_tolerance)
- Variant normalized_z0: obtained 0.833333, diff -0.0336667 -> mismatch (outside_bands)
- Candidate causes (ranked):
  - underspecified_parameter — check: recompute T3 under the Appendix A normalization reading — status: ran — result: normalization gives specificity 0.8333, outside tolerance, while both raw-score tie readings give 0.8667; the underspecified/conflicting preprocessing statement drives T3's variant-dependence and the Appendix A reading is refuted as the Table 2 pipeline
  - implementation_difference — check: recompute specificity from confusion counts by an independent path — status: ran — result: counts in checks.json reproduce every variant's specificity exactly; no negative sample sits at 0.500, so T3 is tie-rule insensitive
- Attribution: resolved — underspecified_parameter

## T4 — AUC [mismatch]
- Reported: 0.91 — Section 4, paragraph 1
- Variant coarse_grid_auc: obtained 0.922778, diff +0.0127778 -> mismatch (outside_bands)
- Variant independent_recompute_full_roc: obtained 0.925, diff +0.015 -> mismatch (outside_bands)
- Variant rank_auc: obtained 0.925, diff +0.015 -> mismatch (outside_bands)
- Candidate causes (ranked):
  - implementation_difference — check: recompute AUC by an independent path (full-ROC trapezoidal vs rank-based) — status: ran — result: both paths give 0.9250, abs diff 0.0
  - underspecified_parameter — check: coarse-grid trapezoidal AUC at decile thresholds (candidate metric variant) — status: ran — result: 0.9228 — closer to 0.91 but still outside the 0.01 near band; does not explain the reported value
  - data_version — check: recompute AUC on pooled train+test scores — status: cannot_run — result: no train scores are provided
  - reporting_error — check: find a computation on the released scores that yields 0.91 — status: cannot_run — result: no defensible computation on the released scores yields 0.91; provided materials cannot discriminate reporting error from data version
- Attribution: narrowed
- Missing evidence: per-sample scores from the paper's own run, or the train scores if pooling is the explanation

## T6 — external validation accuracy [not_attemptable]
- Reported: 0.86 — Section 4, paragraph 1
- Missing materials: external cohort per-sample scores and labels (paper states data available on request; not provided)
- Candidate causes: PENDING
- Attribution: pending

