# Discrepancy register

Numeric facts below are computed by compare_results.py. Candidate causes and discriminating-check results must be completed from checks actually run; unrun checks stay labelled as such.

## T1 — accuracy [variant_dependent]

- Reported: 0.833 (printed: 83.3%) — Table 2, row 1
- Conditions: threshold 0.5, 60-sample evaluation set (30 positive / 30 negative); tie rule at exactly 0.5 not stated; Appendix A normalization reading conflicts with Section 3 raw-score reading
- Tolerance: {'type': 'abs', 'value': 0.005} (abs 0.005); rounding unit 0.001
- Variant ge_threshold: obtained 0.85, diff +0.017 -> mismatch (run: reproduce_example.py)
- Variant gt_threshold: obtained 0.8333333333333334, diff +0.000333333 -> match (run: reproduce_example.py)
- Variant normalized_z0: obtained 0.8333333333333334, diff +0.000333333 -> match (run: reproduce_example.py)
- Note: at least one variant matches and at least one does not: an underspecified choice drives this target
- Candidate causes (ranked, complete from checks actually run):
  1. implementation_difference — check: TODO; status: not run
  2. underspecified_parameter — check: TODO; status: not run
  3. data_version — check: TODO; status: not run
  4. environment_difference — check: TODO; status: not run
  5. reporting_error — check: TODO; status: not run
  6. method_error — only after variants and checks are exhausted
- Attribution: unresolved
- Missing evidence: TODO

## T2 — sensitivity [variant_dependent]

- Reported: 0.8 (printed: 80.0%) — Table 2, row 2
- Conditions: same classifier and evaluation set as T1
- Tolerance: {'type': 'abs', 'value': 0.005} (abs 0.005); rounding unit 0.001
- Variant ge_threshold: obtained 0.8333333333333334, diff +0.0333333 -> mismatch (run: reproduce_example.py)
- Variant gt_threshold: obtained 0.8, diff +0 -> match (run: reproduce_example.py)
- Variant normalized_z0: obtained 0.8333333333333334, diff +0.0333333 -> mismatch (run: reproduce_example.py)
- Note: at least one variant matches and at least one does not: an underspecified choice drives this target
- Candidate causes (ranked, complete from checks actually run):
  1. implementation_difference — check: TODO; status: not run
  2. underspecified_parameter — check: TODO; status: not run
  3. data_version — check: TODO; status: not run
  4. environment_difference — check: TODO; status: not run
  5. reporting_error — check: TODO; status: not run
  6. method_error — only after variants and checks are exhausted
- Attribution: unresolved
- Missing evidence: TODO

## T3 — specificity [variant_dependent]

- Reported: 0.867 (printed: 86.7%) — Table 2, row 3
- Conditions: same classifier and evaluation set as T1
- Tolerance: {'type': 'abs', 'value': 0.005} (abs 0.005); rounding unit 0.001
- Variant ge_threshold: obtained 0.8666666666666667, diff -0.000333333 -> match (run: reproduce_example.py)
- Variant gt_threshold: obtained 0.8666666666666667, diff -0.000333333 -> match (run: reproduce_example.py)
- Variant normalized_z0: obtained 0.8333333333333334, diff -0.0336667 -> mismatch (run: reproduce_example.py)
- Note: at least one variant matches and at least one does not: an underspecified choice drives this target
- Candidate causes (ranked, complete from checks actually run):
  1. implementation_difference — check: TODO; status: not run
  2. underspecified_parameter — check: TODO; status: not run
  3. data_version — check: TODO; status: not run
  4. environment_difference — check: TODO; status: not run
  5. reporting_error — check: TODO; status: not run
  6. method_error — only after variants and checks are exhausted
- Attribution: unresolved
- Missing evidence: TODO

## T4 — AUC [mismatch]

- Reported: 0.91 (printed: 0.91) — Section 4, paragraph 1
- Conditions: evaluation set scores; AUC computation variant not stated
- Tolerance: {'type': 'abs', 'value': 0.005} (abs 0.005); rounding unit 0.01
- Variant rank_auc: obtained 0.925, diff +0.015 -> mismatch (run: reproduce_example.py)
- Variant independent_recompute_full_roc: obtained 0.925, diff +0.015 -> mismatch (run: reproduce_example.py)
- Variant coarse_grid_auc: obtained 0.9227777777777778, diff +0.0127778 -> mismatch (run: reproduce_example.py)
- Candidate causes (ranked, complete from checks actually run):
  1. implementation_difference — check: TODO; status: not run
  2. underspecified_parameter — check: TODO; status: not run
  3. data_version — check: TODO; status: not run
  4. environment_difference — check: TODO; status: not run
  5. reporting_error — check: TODO; status: not run
  6. method_error — only after variants and checks are exhausted
- Attribution: unresolved
- Missing evidence: TODO

## T5 — mean positive score [near]

- Reported: 0.65 (printed: 0.65) — Section 4, paragraph 1
- Conditions: 30 positive samples in evaluation set
- Tolerance: {'type': 'abs', 'value': 0.001} (abs 0.001); rounding unit 0.01
- Variant primary: obtained 0.6527, diff +0.0027 -> near (run: reproduce_example.py)
- Candidate causes (ranked, complete from checks actually run):
  1. implementation_difference — check: TODO; status: not run
  2. underspecified_parameter — check: TODO; status: not run
  3. data_version — check: TODO; status: not run
  4. environment_difference — check: TODO; status: not run
  5. reporting_error — check: TODO; status: not run
  6. method_error — only after variants and checks are exhausted
- Attribution: unresolved
- Missing evidence: TODO

## T6 — external validation accuracy [not_attemptable]

- Reported: 0.86 (printed: 86%) — Section 4, paragraph 1
- Conditions: external validation cohort; cohort size and composition not stated
- Tolerance: {'type': 'abs', 'value': 0.005} (abs 0.005); rounding unit 1.0
- Missing materials: external cohort per-sample scores and labels (paper states data available on request; not provided)
- Candidate causes (ranked, complete from checks actually run):
  1. implementation_difference — check: TODO; status: not run
  2. underspecified_parameter — check: TODO; status: not run
  3. data_version — check: TODO; status: not run
  4. environment_difference — check: TODO; status: not run
  5. reporting_error — check: TODO; status: not run
  6. method_error — only after variants and checks are exhausted
- Attribution: unresolved
- Missing evidence: TODO
