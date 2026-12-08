# Discrepancy register — worked example (completed)

Numeric facts computed by `compare_results.py` (see `outputs/verdicts.json`).
Attributions below are completed from discriminating checks actually run by
`reproduce_example.py` (evidence in `outputs/checks.json`).

## T1 — accuracy [variant_dependent]

- Reported: 0.833 (printed: 83.3%) — Table 2, row 1. Tolerance abs 0.005.
- `ge_threshold`: obtained 0.8500, diff +0.0170 → mismatch.
- `gt_threshold`: obtained 0.8333, diff +0.0003 → match.
- `normalized_z0`: obtained 0.8333, diff +0.0003 → match.
- Candidate causes:
  1. underspecified_parameter (tie rule at 0.500) — check: identify samples
     at exactly 0.500 and recompute under both rules. Ran: one positive
     sample (P01) sits at 0.500; `>` reading matches T1 exactly. Supported.
  2. underspecified_parameter (Appendix A normalization reading) — check:
     recompute all targets under z-score normalization. Ran: matches T1 but
     see T3. Refuted as the paper's actual pipeline (see T3).
  3. implementation_difference — check: recompute accuracy from confusion
     counts by an independent path. Ran: counts in checks.json reproduce
     every variant's accuracy. Refuted.
- Attribution: resolved — `underspecified_parameter` (tie rule). The
  paper's prose ("above the threshold") is consistent with the strict `>`
  rule that reproduces T1; the tie rule is never stated explicitly, which
  is recorded as a paper underspecification finding.
- Missing evidence: none for T1.

## T2 — sensitivity [variant_dependent]

- Reported: 0.800 (printed: 80.0%) — Table 2, row 2. Tolerance abs 0.005.
- `ge_threshold`: 0.8333 → mismatch. `gt_threshold`: 0.8000 → match.
  `normalized_z0`: 0.8333 → mismatch.
- Candidate causes: as T1. The `>` reading is the unique variant matching
  both T1 and T2; normalization matches T1 by coincidence (TP=25, FP=5)
  but fails T2 and T3.
- Attribution: resolved — same tie-rule underspecification as T1.

## T3 — specificity [variant_dependent]

- Reported: 0.867 (printed: 86.7%) — Table 2, row 3. Tolerance abs 0.005.
- `ge_threshold`: 0.8667 → match. `gt_threshold`: 0.8667 → match.
  `normalized_z0`: 0.8333 → mismatch.
- Candidate causes:
  1. underspecified_parameter (normalization reading) — check: T3 under
     normalization. Ran: 0.8333, outside tolerance. This refutes the
     Appendix A reading as the pipeline behind Table 2: the appendix and
     Table 2 cannot both describe the same computation.
- Attribution: resolved — specificity is insensitive to the tie rule (no
  negative sample at 0.500) and refutes the normalization reading. The
  Appendix A / Table 2 conflict is recorded as a paper-internal
  inconsistency finding.

## T4 — AUC [mismatch]

- Reported: 0.91 — Section 4. Tolerance abs 0.005; near band 0.01.
- `rank_auc`: 0.9250, diff +0.0150 → mismatch.
- `independent_recompute_full_roc`: 0.9250, diff +0.0150 → mismatch.
- `coarse_grid_auc`: 0.9228, diff +0.0128 → mismatch.
- Candidate causes (ranked):
  1. implementation_difference — check: recompute AUC by an independent
     path (full-ROC trapezoidal vs rank-based). Ran: both 0.9250, abs diff
     0.0. Refuted.
  2. underspecified_parameter (metric variant) — check: coarse-grid
     trapezoidal AUC at decile thresholds. Ran: 0.9228 — closer to 0.91
     but still outside the near band. Does not explain the reported value.
  3. data_version (paper pooled train+test scores, or computed AUC on a
     different snapshot) — check: recompute on pooled scores. Cannot run:
     no train scores are provided.
  4. reporting_error — check: none available from provided materials; the
     value 0.91 is inconsistent with every defensible computation on the
     released scores.
- Attribution: narrowed — causes 1 and 2 refuted by checks actually run;
  causes 3 and 4 remain, and the materials provided cannot discriminate
  between them.
- Missing evidence: per-sample scores from the paper's own run, or the
  train scores if pooling is the explanation.

## T5 — mean positive score [near]

- Reported: 0.65 (printed to 2 decimals) — Section 4. Tolerance abs 0.001;
  rounding unit 0.01.
- Obtained: 0.6527, diff +0.0027 → near.
- Attribution: resolved — consistent with the paper rounding to two
  decimals (0.6527 rounds to 0.65). No discrepancy beyond reporting
  precision.

## T6 — external validation accuracy [not_attemptable]

- Reported: 0.86 (printed: 86%) — Section 4.
- Missing materials: external cohort per-sample scores and labels (paper
  states data available on request; not provided). Cohort size and
  composition are also not stated, so no substitute computation is
  meaningful.
- Attribution: not attempted; the claim is neither confirmed nor refuted
  by the provided materials.
