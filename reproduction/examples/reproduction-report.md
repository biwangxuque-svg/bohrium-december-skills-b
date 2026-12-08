# Reproducibility report — worked example (synthetic paper)

Paper: *A Threshold Classifier for Screening Scores* (synthetic excerpt in
`paper-excerpt.md`; constructed example, not a real publication).

## 1. Materials register

| Material (as declared by the paper) | Declared where | Located version | Status |
|---|---|---|---|
| Per-sample evaluation scores + labels | §3 | `raw_data.csv` (SHA-256 in `outputs/env_snapshot.json`) | located |
| External validation cohort data | §4 ("available on request") | — | missing |
| Classifier code | not declared | — | missing (method fully specified in §3 except tie rule) |
| Train scores | not declared | — | missing |

Missing items and what each blocks: external cohort data blocks T6; train
scores block the pooled-AUC discriminating check for T4.

## 2. Target inventory

See `targets.json`. Six targets (T1–T6); tolerances declared before any
run, with the policy recorded in the same file.

## 3. Parameter table

| Parameter | Value used | Provenance | Alternatives | Conflicts |
|---|---|---|---|---|
| Threshold | 0.5 | paper (§3, Table 2) | — | — |
| Tie rule at 0.500 | both readings run | reproducer (paper silent; prose "above the threshold" hints `>`) | `>=` vs `>` | §3 prose vs Table 2 silence |
| Score normalization | both readings run | paper (Appendix A) vs paper (§3 raw scores) | raw vs z-score | Appendix A conflicts with §3/Table 2 |
| AUC variant | rank-based primary | reproducer (paper silent) | full-ROC trapezoid; coarse-grid trapezoid | — |

## 4. Environment

Snapshot: `outputs/env_snapshot.json` (interpreter, platform, package
versions, input hashes). The paper declares no environment; all
computations are deterministic arithmetic on released scores, so
environment drift cannot explain any discrepancy here.

## 5. Run record

| Run | Command | Checkpoint result |
|---|---|---|
| R1 | `python3 scripts/reproduce_example.py examples/raw_data.csv --out-dir examples/outputs` | 60 rows loaded; tie sample P01 identified; confusion counts per variant recorded |
| R2 | `python3 scripts/compare_results.py examples/targets.json examples/outputs/obtained.json --out-dir examples/outputs` | verdicts issued; exit 1 (mismatch present) |
| R3 | re-run of R1+R2 into a clean directory | outputs byte-identical (deterministic) |

## 6. Verdict table

| ID | Reported | Obtained (per variant) | Verdict |
|---|---|---|---|
| T1 accuracy | 0.833 | ge 0.8500 / gt 0.8333 / normalized 0.8333 | variant_dependent |
| T2 sensitivity | 0.800 | ge 0.8333 / gt 0.8000 / normalized 0.8333 | variant_dependent |
| T3 specificity | 0.867 | ge 0.8667 / gt 0.8667 / normalized 0.8333 | variant_dependent |
| T4 AUC | 0.91 | rank 0.9250 / full-ROC 0.9250 / coarse 0.9228 | mismatch |
| T5 mean positive score | 0.65 | 0.6527 | near (rounding) |
| T6 external accuracy | 0.86 | — | not_attemptable |

## 7. Discrepancy register

See `discrepancy-register-filled.md`. Summary: T1–T3 resolved to the
unstated tie rule (strict `>` is the unique reading consistent with all
three Table 2 values; the Appendix A normalization reading is refuted by
T3). T4 narrowed: implementation error and metric-variant explanations
refuted by checks actually run; data-version vs reporting-error cannot be
discriminated with the provided materials. T5 is reporting rounding. T6
could not be attempted.

## 8. Decision log (excerpt)

- D-001 — Tolerance policy: abs 0.005 for rates, abs 0.001 for the mean
  score; declared in `targets.json` before running. Basis: deterministic
  recomputation from released 3-decimal scores.
- D-002 — Tie rule: run both `>=` and `>` readings as variants. Basis:
  paper never states the rule; one positive sample sits at 0.500.
  Revisit if: verdicts are variant-independent (they were not).
- D-003 — Normalization: run the Appendix A z-score reading as a variant.
  Basis: appendix conflicts with §3; conflict recorded, not resolved by
  preference.

## 9. Graded conclusion

**Partially reproduced.**

Basis: Table 2 (T1–T3) reproduces exactly under the strict-`>` tie rule
on raw scores — a reading the paper's prose supports but never states, so
the table stands and the underspecification is the finding. T5 matches up
to the paper's two-decimal rounding. T4 (AUC 0.91) does not reproduce
under any defensible computation on the released scores (all variants
0.923–0.925); the discrepancy is narrowed to data-version vs
reporting-error, which the provided materials cannot discriminate. T6
(external validation) could not be attempted: the cohort data the paper
declares "available on request" was not provided, so that claim is
neither confirmed nor refuted. The Appendix A normalization description
is inconsistent with Table 2 and should be corrected or clarified by the
authors.

## 10. Re-run instructions

1. `cd reproduction && python3 examples/make_example_data.py` (regenerates
   `examples/raw_data.csv`, seed 7 — or use the committed CSV; hashes in
   `outputs/env_snapshot.json`).
2. `python3 scripts/reproduce_example.py examples/raw_data.csv --out-dir examples/outputs`
3. `python3 scripts/compare_results.py examples/targets.json examples/outputs/obtained.json --out-dir examples/outputs`
4. Expected: verdict summary `{"variant_dependent": 3, "mismatch": 1,
   "near": 1, "not_attemptable": 1}`, exit code 1. All computations are
   deterministic; no environment-sensitive points.
