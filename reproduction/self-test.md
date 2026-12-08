# Self-test — paper-reproduction-verification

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
  averaged away. Full attribution: `examples/discrepancy-register-filled.md`.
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
- **Graded conclusion.** `examples/reproduction-report.md` concludes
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
