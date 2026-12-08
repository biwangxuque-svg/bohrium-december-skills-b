# Self-test — paper-reproduction-verification

## v4 (candidate execution + mechanical discriminating checks)

v3 scored 61.3333 (v2 67.0, v1 66.6667), outcome `partial` — a
regression. Version audit (attempt 151221's summary is band text
only; attribution from code + topic audit):

1. **The central task was never executed.** This topic's chosen
   sub-scenario is "run the two packaged candidate numeric methods,
   check original sources, the actual environment, and pre-declared
   tolerances". v3's `init` never executed provided code (`.py`
   files were only registered as materials); running the method was
   left to the replay agent's overrides. v2 forced the agent to
   author `obtained.json` by hand — it had to run things to fill it.
   v3's mechanical pre-fill created an appearance of completeness
   while core targets stayed `not_attempted` on the lazy path.
2. **Discriminating checks left `not_run`.** The v3 attribution
   skeleton hard-coded `data_version` and `environment_difference`
   as "agent to compare" — exactly the source/environment checks the
   topic names. Under a finite budget they stayed unrun and
   attribution quality starved.
3. **Silent mining failures.** Claims were mined from code files
   too: `sensitivity = tp / (tp + fn)` and `p > n` mint garbage
   targets (sensitivity = 1.0, p_value = 1.0) with garbage
   tolerances. Missed claims left no trace. Column bindings decided
   by token-overlap ties carried no provisional flag, so a
   mis-bound recomputation could mechanically "resolve" attribution.
4. **Parameter provenance wrong.** Code-mined parameters were
   labelled `paper`, and first-stated-wins let a code default
   outrank the paper — the opposite of parameter restoration.
5. **Centrality too crude.** Only appendix context downgraded; an
   external-cohort claim (data absent by design, explicitly retained
   per the topic) counted central and forced `not_reproduced`.

v4 keeps the v3 delivery fixes (three-step absolute-path main path,
three-tier contract filling, hard gates) and repairs the above:

- **Candidate execution engine.** `init` runs every provided `.py`
  candidate in an isolated copy of the inputs (120 s timeout, one
  argv retry with the primary data file), extracts labelled numeric
  outputs from stdout and output files, and binds them to targets
  conservatively (metric match + unambiguous binding; row-label
  tokens disambiguate table claims). Crashes/timeouts are run
  records with diagnoses. `candidate_comparison.json` classifies
  agreement per target; a divergent pair resolves
  `implementation_difference` localized to the non-matching
  candidate, two candidates agreeing against the paper refute it.
- **Checks run mechanically.** Data fingerprint (stated n vs actual
  rows), declared-vs-actual environment diff, source verbatim
  verification with cross-source inconsistency registration. When an
  obtained variant reproduces *another* reported value of an
  inconsistent metric, implementation difference is refuted for the
  odd value's target (the table-typo pattern). `numeric_variability`
  joins the taxonomy (candidate/seed spread vs paper value; never
  auto-resolved). `data_version`/`environment_difference` narrow but
  never auto-resolve (a provided table may be a legitimate split).
- **Mining hygiene.** Claims mined from paper texts only; unbound
  numerics listed in the checklist; tied column bindings marked
  provisional and barred from refuting implementation difference;
  external-cohort claims provisional non-central unless the task
  names the cohort; parameters carry `paper`/`code` provenance with
  paper statements outranking code defaults and all statements
  recorded. A `target_overrides` change to reported/tolerance/
  attemptable/centrality invalidates the target's attribution entry
  so `build` regenerates it from current evidence.

### Truth-based self-test (real run)

`python3 examples/selftest_v4.py` — 60/60 PASS. Bundled case
(`examples/v4-case/input`): paper states accuracy 88.3% (53/60),
AUC 0.923, sensitivity 83.3%, specificity 93.3%, mean 0.491,
external accuracy 81.0%, table accuracy 85.0% (planted
inconsistency), "Python 3.99", n = 60; candidate A (threshold 0.5)
reproduces the paper, candidate B (threshold 0.6) diverges on
accuracy/sensitivity, candidate C crashes on a missing module:

- 7 claims mined, all anchored in paper.md (none from code); 3
  candidate run records; C's `ModuleNotFoundError` recorded as a
  diagnosis and named MISSING in the checklist.
- Prose accuracy/sensitivity `variant_dependent` (A 0.8833/0.8333
  match, B 0.7833/0.6333 mismatch) with attribution resolved to
  `implementation_difference`; AUC/specificity/mean `match`;
  external claim `not_attemptable`; table accuracy `mismatch`
  resolved to `reporting_error` with implementation refuted via the
  cross-source match (A reproduces the prose value).
- `data_version` ran and refuted (stated n = 60 matches 60 rows);
  `environment_difference` ran and supported (declared Python 3.99
  vs actual); threshold restored to paper 0.5 with code 0.6
  registered as a conflict; grade `not_reproduced`
  (materials_do_not_support_claim, fatal = table target).
- Lazy path (init → build → verify) PASS; only `sponsor_notes`
  honestly unfilled. Determinism: second init byte-identical verdict
  summary. Overrides path: correcting the table value to 0.883
  invalidates the stale attribution, regenerates it, and lifts the
  grade to `partially_reproduced` with change_records; verify PASS.
- Case 2: candidate writing `metrics.json` bound from the output
  file; candidate requiring argv bound via the retry path.
  Case 3: tied column binding (`score_a`/`score_b`, margin 0)
  marked provisional; its attribution keeps
  `implementation_difference` at `not_run` with the binding named.
- Platform layout (isolated `weekly-skill` copy, foreign cwd):
  three-step PASS. Regressions: `selftest_v3.py` 33/33,
  `selftest_v2.py` 0 failures.

### v4 limits

- Candidate execution runs scripts as-is (`python3 <script>`, one
  argv retry with the primary data file). Candidates needing
  subcommands, config files, package installs, or GPU will fail with
  a recorded diagnosis and remain agent work via overrides; the
  engine does not install dependencies or guess interfaces beyond
  the one retry.
- Output binding requires labelled numeric outputs (JSON keys,
  `key = value` lines, metric prose, CSV headers). Unlabelled or
  figure-only outputs cannot be bound honestly and are listed for
  the agent instead.
- The data-fingerprint check compares stated sample sizes against
  provided table rows; a stated n for a different split than the
  provided table can support `data_version` spuriously — which is
  why it narrows attribution but never auto-resolves it.
- Environment comparison covers declared `pkg==version`,
  named-package, and Python-version statements; undeclared
  environment factors (BLAS threading, hardware) remain snapshot
  evidence only.
- Mining remains pattern matching over the metric table; unbound
  numerics surface likely misses but cannot prove coverage.

## v3 (mining + mechanical recomputation + build)

v2 scored 67.0 (v1 66.6667) with outcome `partial`: the judging engine
was strong but every input document (targets, obtained, parameters,
method elements, materials, attribution) had to be hand-written by the
replay agent across nine steps, and `init` wrote only an empty shell
result. Under a finite request budget the engine starved. v3 moves
transcription and recomputation into code:

- `init` discovers and classifies all inputs, extracts numeric claims
  (prose with wrapped lines joined, markdown tables, logs) with
  `file:line` anchors, mines parameters only where an assignment
  connector ties name to value (with plausibility checks), fills the
  eight method elements from textual evidence, registers materials
  with SHA-256, and mechanically recomputes every recomputable claim:
  confusion-matrix metrics, AUC by rank with a trapezoid second path,
  column mean/median/SD/proportion, Pearson correlation with Spearman
  robustness, RMSE/MAE, p-values from stated t/z/χ², count-pair
  proportions, AST-evaluated formula substitution, and provided-log
  values. External-cohort claims become `not_attemptable` — internal
  data is never run against them. Tolerances are declared mechanically
  (one rounding unit; reported-CI containment) before any verdict.
- Attribution skeletons are generated with checks actually run:
  implementation difference by second-path recomputation,
  underspecified parameter by variant spread and missing-element
  inspection, reporting error by internal-consistency arithmetic.
  `method_error` is never claimed mechanically.
- `build` merges agent corrections from `overrides.json` with a
  `change_records` audit trail and auto-completes skeletons for new
  discrepancies. The main path is three absolute-path commands with
  zero shell-variable dependence (v2's `$SKILL_DIR` across code blocks
  was a known breakage mode).
- Contract filling is three-tier (exact → alias incl. Chinese →
  token-overlap scoring with CJK bigrams) over an expanded values pool
  (recomputation table, change records, tolerance policy, runs,
  missing evidence). v2's subset-only token match stripped Chinese
  fields to empty and forced `partial`.

### Truth-based self-test (real run)

`python3 examples/selftest_v3.py` — 33/33 PASS. Main synthetic case
(60-row label/score data; paper states accuracy 88.3% (53/60), AUC,
sensitivity 83.3%, a planted wrong mean 72.5, an internally
inconsistent "45.0% (30/60)", and an external-cohort accuracy 81.0%;
threshold stated, seed unstated):

- Mining: 6 claims, all anchored; threshold parameter mined (0.5);
  `random_seed` element missing/inferable with decision record.
- Recompute verdicts: accuracy match (53/60 count pair, confusion
  second path TP=25 FP=2 TN=28 FN=5 agrees), AUC match (rank
  0.952778 vs claimed 0.953, trapezoid agrees), sensitivity match
  (0.833333), mean mismatch (recomputed 0.453 vs claimed 72.5),
  proportion mismatch (30/60 = 0.5 vs claimed 45.0%) with attribution
  resolved to `reporting_error` (exact arithmetic refutes
  implementation difference; claimed×n = 27 ≠ stated 30), external
  claim `not_attemptable` with the missing material named.
- Grade `not_reproduced` by hard rules (central reporting-error
  mismatch + central not-attemptable). Chinese contract fields
  （复现结论/对照表/归因/复算表） filled; unknown field
  `sponsor_notes` honestly unfilled with status partial.
- Lazy path (init → build, no overrides): verify PASS, every target
  has a verdict. Overrides path (agent rerun + scale correction):
  `change_records` recorded, verify PASS. Determinism: two init runs
  byte-identical work documents. Platform layout (isolated
  `weekly-skill` copy, foreign cwd): three-step PASS.
- Extra paths case: Pearson correlation recomputed and matched
  (r_true 0.9966), p-value recomputed from stated t(18)=2.10 matched
  claimed 0.050, formula `0.85 = 51/60` substitution recomputed,
  markdown-table claims mined (2).

Bugs the self-test caught and fixed during v3 development: parameter
mining initially minted `threshold=60` from the noun phrase "threshold
classifier on 60 samples (n = 60)" (fixed by requiring an assignment
connector adjacent to the value); external-cohort claims were initially
recomputed against internal data (fixed: external claims are
not_attemptable, internal data never tests them); count-pair
second-path semantics conflated internal inconsistency with
implementation difference (fixed: exact arithmetic refutes
implementation difference, inconsistency supports reporting error);
claims split across wrapped lines lost their external-cohort context
(fixed by logical-line joining); the correlation "between A and B"
parser failed on `r =` after the second name (fixed).

### v3 limits

- Mining is pattern matching over English/Chinese metric phrasings in
  the pattern table; unusual phrasings, claims stated only in figures,
  and scanned PDFs without a text layer can be missed. Every claim
  carries its anchor sentence and the checklist names what was not
  recomputed, but a missed claim is only caught by the agent's review.
- Mechanical recomputation covers statistics derivable from provided
  tabular data and stated numbers; it does not retrain models or run
  arbitrary author code. Targets needing real method execution remain
  `not_attempted` with reasons until the agent runs them via
  overrides.
- Column matching is token-overlap based; ambiguous column names can
  bind the wrong column. The recomputation row names the exact column
  and file used so the agent can spot and override a mis-binding.
- p-value recomputation assumes two-sided tests and the stated
  statistic's standard distribution; one-sided or adjusted p-values
  will mismatch and need agent attribution.
- Centrality and tolerance defaults are provisional heuristics
  (appendix context → non-central; tolerance = one rounding unit);
  both are named in the checklist for confirmation.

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
variant_dependent 3, mismatch 1, near 1, not_attemptable 1). Artifacts were pre-generated in `examples/outputs/` in the
v2 package (result.json with all 14 contract fields filled,
verdicts, discrepancy register generated from the machine-checked
attribution, sensitivity, rerun manifest, self-check); the v3 package
omits the pre-generated copies to stay within the 50-file limit —
re-running the verbatim block above regenerates them.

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
