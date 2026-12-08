---
name: defensible-statistical-analysis
description: Answer the case's own statistical questions defensibly — parse task.md into pre-declared core analyses (named comparisons, regression, correlations, ratios, named tests) before outcomes are computed, then run them with data accounting for missing values (by token, with a differential-missingness screen), duplicates, censored values and outliers without silent repair, choose every test by a pre-declared decision tree gated on reported assumption checks (normality, variance, expected counts) with exact small-sample and heteroscedastic fallbacks, headline effect sizes with confidence intervals over exact p-values, control multiplicity within scientifically coherent families, model continuous outcomes by OLS with HC3 robust inference and influence diagnostics, report minimum detectable effects so null results carry a precision statement, attach an assumption chain, sensitivity rows, uncertainty sources and a "what would change this conclusion" line to every core result, calibrate interpretation (statistical vs practical significance, absence of evidence vs evidence of absence, no causal language beyond the design), and deliver task-question-by-question answers, a results table, figures, field dictionary and analysis log from which every reported number is recomputable. Use for descriptive statistics, group comparisons, paired changes, categorical associations, correlations, and OLS regression on research datasets, including chart selection.
---

# Defensible Statistical Analysis — 统计分析与结果解读

## Do this first — 3 steps (the whole mandatory path)

```bash
mkdir -p /app/work /app/output
python3 /skills/weekly-skill/scripts/stats_analysis.py run-case --input-dir /input --work-dir /app/work --out /app/output
```

That one command discovers the dataset (CSV/TSV or SQLite, largest table),
reads `case.json` + `task.md` + any data dictionary, writes a provisional
`result.json` immediately, and runs the full pipeline:

- **Task-targeted core plan, pre-declared from `task.md`**: the task text is
  parsed mechanically — named comparisons, regression/prediction requests,
  named variable pairs, task-named ratios (e.g. water-cement ratio → a
  derived column), task-named tests, stated alpha and meaningful-effect
  thresholds — into core analyses with primary flags, fixed **before any
  outcome is computed**. `task_coverage.json` maps every parsed requirement
  to its analysis (or names it `not_covered` for your review), and
  `results.md` opens with **任务问题逐条回答 (task questions answered)**:
  one direct answer line per requirement (effect, CI, adjusted p, verdict).
  A task-named test is always computed and reported alongside the
  assumption-gated headline — never silently substituted.
- **Column profiling with dual-role discrete numerics**: a few-level numeric
  quantity (e.g. curing age in days, 9 distinct values) is typed
  `numeric_discrete` — it stays a regression predictor **and** can serve as
  a grouping factor. Only class/label-named columns are pure categorical; a
  merely-unique measurement is never mistaken for an id.
- **Data accounting first**: missing values by token (including censored
  values like `<0.1`, counted separately, never coerced to 0), duplicate
  accounting, per-analysis n reconciliation, differential-missingness
  screening across groups, field inventory with declared units.
- **Descriptives for every variable**: numeric (n, mean, SD, median,
  quartiles, range, skewness, IQR outliers), categorical (frequency tables
  with counts, bases and Wilson CIs), dates (range/span).
- **Group comparisons** for the task-named outcomes and every remaining
  numeric variable across the grouping variable, test chosen by the fixed
  decision tree below, effect size with CI as the headline (mean/Hodges–
  Lehmann difference, η²/ε² with bootstrap CIs, pairwise follow-ups
  Holm-adjusted; group labels sort numerically when they are numbers).
- **Regression** when the task asks for prediction/modelling or a continuous
  outcome is detected: OLS with residual-normality gate, heteroscedasticity
  screen (HC3 robust SEs become the headline when it fires), VIF via the
  correlation-matrix inverse, Cook's-distance influence diagnostics and a
  sensitivity refit, partial R² per predictor, log-age and ratio
  sensitivity models when applicable.
- **Full correlation screen**: every numeric pair, Pearson/Spearman by gate,
  quadratic-linearity and leave-one-out influence diagnostics, BH control
  within the correlation family, matrix CSV + heatmap. Screen hits are
  labelled exploratory and summarized compactly — they never dilute the
  task-targeted core answers.
- **Every core result carries its evidence chain**: assumption chain
  (per-group normality gates with statistics, Brown–Forsythe variance,
  expected counts, residual diagnostics, linearity/influence checks),
  sensitivity rows (alternative test, outlier-excluded refit), multiplicity
  family with its rationale, enumerated uncertainty sources, a calibrated
  conclusion-strength label, and a "what would change this conclusion" line.
- **Multiplicity within families**: `task_confirmatory` (the task's own
  questions) and core screens use Holm; the exploratory correlation screen
  uses BH. Both Holm and BH values are always reported with family and size.
- **Deliverables** under `/app/output`: `result.json` (case_id + every
  `output_contract` field filled from the actual analysis, including
  `task_answers`), `results.json`, `results.md` (task answers first),
  `task_coverage.json`, `analysis_log.json`, `field_dictionary.json`,
  `correlation_matrix.csv`, `correlation_screen.csv`, `reproduce.sh`, and
  SVG figures (box+strip per group comparison, histograms, scatterplots for
  the strongest associations, correlation heatmap, residuals-vs-fitted and
  observed-vs-fitted for regression). The command ends with `verify` and
  one deterministic repair pass if verification fails. The exact plan that
  ran is copied to `/app/work/spec_draft.json` for your review.

Then:

1. **Read `/app/output/results.md`** (任务问题逐条回答 section) and
   `/app/output/task_coverage.json`. Check: every task requirement is
   `covered`; the grouping variable and outcome match the task; units match
   the dictionary (or are labelled unstated); no causal verbs beyond the
   design; non-significant results carry their precision statements.
2. **Only if a requirement is `not_covered`/`partially_covered`, or the
   task demands something the plan missed** (a named contrast, a paired
   structure it did not detect, a meaningful-effect threshold), edit
   `/app/work/spec_draft.json` minimally (schema:
   `/skills/weekly-skill/templates/analysis-plan.template.json`) and re-run
   the spec path. Use the dataset path printed in
   `/app/output/run_case_summary.json`:

   ```bash
   python3 /skills/weekly-skill/scripts/stats_analysis.py --db /input/<case>.db --table <table> --spec /app/work/spec_draft.json --case /input/case.json --task /input/task.md --out /app/output
   python3 /skills/weekly-skill/scripts/stats_analysis.py verify --case /input/case.json --out /app/output
   ```

   Required outcome: `VERIFY PASS`. Fix failures by cause (usually a spec
   column/token mistake), never by editing numbers.
3. **Deliver.** Confirm `result.json` status is honest: `complete` requires
   every contract field filled and every core analysis complete;
   exploratory screens that could not run are warnings, not silent gaps.

Do not hand-write statistics, retype numbers, or invent a plan from column
names when a dictionary exists. The script is stdlib-only: no installation,
no network, deterministic re-runs (bootstrap/Monte Carlo paths use fixed
seeds recorded in the log). Every command above uses absolute paths and
runs standalone in a fresh shell.

## Runtime contract

- Inputs: `/input/case.json` (`case_id` + `output_contract` define the
  required result shape), `task.md`, datasets (CSV/TSV/SQLite), and any
  data dictionary. Read the actual files; never infer field meanings or
  units from column names alone when a dictionary exists.
- Work under `/app/work`; deliver under `/app/output` (see file list
  above). Originals under `/input` are read-only evidence.
- When the case materials state an analysis requirement (a named test, a
  required table, a unit), that requirement is authoritative: the pipeline
  encodes it in the pre-declared plan, computes the named test, and where
  it conflicts with an assumption check, reports both — the required
  analysis and the assumption evidence — rather than silently substituting
  its own.
- Never fabricate data, p-values, sample sizes, or software state. An
  analysis that cannot run (too few observations, zero variance, absent
  field) is recorded `not_run` with the reason — keep that record.

## Decision tree (executed and reported by the script)

| Data structure | kind | Test ladder |
|---|---|---|
| describe variables, overall or per group | `descriptive` | n, mean, sample SD, median, Q1/Q3, range, skewness, missing counts, IQR outliers; categorical frequency tables; date ranges |
| continuous outcome × 2 independent groups | `two_group` | normality gate pass → Welch t; fail → Mann–Whitney U (exact when no ties and n₁n₂≤600) |
| continuous outcome × k≥3 groups | `k_group` | normal+homoscedastic → ANOVA (η², ω²); normal+heteroscedastic → Welch ANOVA; non-normal → Kruskal–Wallis (ε²); pairwise follow-ups Holm-adjusted; residual normality reported |
| before/after on the same units | `paired` | differences pass gate → paired t; fail → Wilcoxon signed-rank (exact when no ties, n≤30) |
| categorical × categorical | `categorical` | Pearson χ²; 2×2 with min expected <5 → Fisher exact headline; larger sparse tables → seeded Monte Carlo p; Cramér's V with bootstrap CI; 2×2 risk difference (Newcombe) |
| continuous × continuous association | `correlation` | both marginals pass gate → Pearson; else Spearman; quadratic-linearity + leave-one-out influence diagnostics; scatterplot either way |
| continuous outcome ~ predictors | `regression` | OLS + residual-normality gate + heteroscedasticity screen (HC3 headline when it fires) + VIF + Cook's-distance influence + sensitivity refit |

The normality gate is: D'Agostino–Pearson p ≥ alpha **and** |skewness| ≤ 1
**and** n ≥ 8 (n < 8 → not assessable → nonparametric default). Variance
homogeneity is Brown–Forsythe (median Levene). Borderline gates still
decide the headline by rule; the alternative test appears as a labelled
sensitivity row in the assumption chain. A task-named test is computed and
reported alongside; when it differs from the gated headline, the
interpretation names both and states why the gated test headlines.

## Spec path (reviewing or supplementing the pre-declared plan)

`run-case` writes the exact plan it executed to `/app/work/spec_draft.json`.
Review it against `task.md` before outcomes are re-examined: research
question, design (`causal_claims_allowed: true` only if the materials state
a design that supports causal language), every variable's role/type/unit as
stored (`unit: unstated` when no dictionary states it — never guess μg vs
mg), every missing-value token actually present (inspect the raw file for
`-999`, `NA`, `未检测`, `<0.1`, …), each comparison as one `analyses[]`
entry with `kind` from the table above, `tier: core|exploratory`, `family`,
and `primary: true` only for pre-declared primary comparisons; `alpha`
(default two-sided 0.05, or the task-stated level); `meaningful_effect`
only if the case states one; `id_column` + `dedupe_on_id` (dedupe only
with a stated survivor rule); `derived_columns` for task-named ratios;
`required_test` for task-named tests. Edit minimally — add the missing
analysis, fix the grouping/outcome — and re-run; primary/exploratory labels
are never revised after seeing p-values. The plan is hashed into the
analysis log.

## Review checklist (before delivering)

1. Every task requirement in `task_coverage.json` is `covered`, or the gap
   is named in the deliverable with its reason.
2. The test named is the one the decision tree dictates for the reported
   gate evidence (`test_selection_rule` says which rule fired). A
   task-required test is reported alongside the rule-selected one.
3. The headline is the effect size with its 95% CI and direction; p-values
   are exact (never bare "p < 0.05"); family-adjusted p is present with
   its family, size and rationale.
4. Non-significant results carry the precision statement (CI width +
   minimum detectable effect) and a calibrated `conclusion_strength`;
   "no effect" appears only when the CI excludes the declared meaningful
   effect.
5. Core interpretations carry the assumption chain, sensitivity verdicts,
   uncertainty sources and "what would change this conclusion" — check
   that fragile findings are labelled fragile, not smoothed over.
6. No causal verbs (improves, reduces, causes, proves, 证明有效) unless
   `causal_claims_allowed` is true.
7. Missing-data honesty: per-analysis n and excluded counts visible;
   differential-missingness warnings carried into interpretations;
   censored values counted, never read as 0.
8. Units and field meanings match the dictionary, or are labelled
   unstated. Percentages carry count and base.
9. Every figure states n and what was excluded; chart type matches data
   structure (no bar-of-means for a correlation).
10. Regression: headline inference basis (classical vs HC3) is stated;
    influential observations and the sensitivity refit are reported, not
    silently dropped; few-level numeric predictors (e.g. age) are in the
    model, not dropped as "categorical".

## Failure handling

- **Group n < 3, zero variance, constant column** → descriptive statistics
  only; analysis recorded `not_run` with reason. No test is forced.
- **All-missing or absent field** → dependent analyses `not_run`; the
  field inventory states the fact; core status becomes `partial`.
- **Unit unstated / field meaning ambiguous** → analyse in stored units,
  label "unit as stored (unstated in dictionary)", flag for human
  confirmation. Never guess a conversion factor.
- **Database connection / query failure** → record the failure and the
  exact query attempted; fall back to any provided file snapshot; never
  fabricate the missing table.
- **Design–method mismatch forced by materials** (e.g. task demands a
  t-test on three groups) → run what is asked only if interpretable,
  report the correct omnibus alongside, and name the mismatch.
- **Task requirement the mechanical plan cannot map** → it appears in
  `task_coverage.json` as `not_covered` with the reason; add it via the
  spec path (step 2) instead of dropping it.
- **Clustered / repeated-measures structure** beyond the script's methods
  → do not flatten into independent rows; downgrade to descriptive +
  stated limitation and say what method would be needed.
- **Script failure mid-run** → the provisional `result.json` already
  exists; per-analysis runner errors are captured as `not_run` records.
  Fix the cause and re-run; never deliver an empty output directory.

## Hard rules

- Plan before outcomes; the core plan is derived from the task text and
  column profile only. Primary/exploratory labels are fixed in the plan
  and never revised after seeing p-values. Exploratory screen findings are
  labelled exploratory and summarized compactly; they never headline over
  task-targeted core answers.
- Test choice by pre-declared decision tree from assumption evidence —
  never by which test gives significance. A task-named test is computed
  and reported alongside, with any divergence named and explained.
- Effect size + CI is the headline; exact p second; multiplicity adjusted
  within families (Holm for task-confirmatory and core screens, BH for the
  exploratory correlation screen), both values reported with the family
  rationale.
- Every core result carries its assumption chain (gate statistics,
  variance/expected-count/residual evidence), sensitivity verdicts,
  enumerated uncertainty sources, and what would change the conclusion.
- Every non-significant result carries a precision statement (CI width +
  minimum detectable effect at 80% power) and a conclusion-strength label
  no stronger than the evidence chain.
- Missing values counted by token, excluded per analysis with n
  reconciliation; differential missingness screened and surfaced; no
  silent imputation, no missing-as-zero, no censored-as-zero.
- Outliers and duplicates flagged, counted, retained unless a stated
  criterion says otherwise; sensitivity rows show their influence.
- Few-level numeric quantities (age, dose levels, counts) keep their
  numeric role in regression/correlation and may also group; they are
  never silently dropped from a model for having ≤12 distinct values.
- No causal language beyond what the design as conducted supports; no
  "proven" from a single p-value.
- Units and field meanings come from the dictionary or are labelled
  unstated; conversion factors declared and logged, never guessed.
- Every reported number is recomputable from the delivered log + script +
  hashed inputs; re-runs are deterministic (fixed seeds recorded).
- Honest status: `complete` requires all contract fields filled and all
  core analyses complete; exploratory `not_run` screens are declared
  warnings. Contract fields with no honest source stay `null` and listed
  in `unfilled_contract_fields` — nothing is fabricated to look complete.

## Worked example (bundled sample, verbatim)

```bash
python3 /skills/weekly-skill/scripts/stats_analysis.py --data /skills/weekly-skill/samples/synthetic.csv --spec /skills/weekly-skill/samples/spec.json --out /app/work/sample-out
python3 /skills/weekly-skill/samples/v2_selftest.py
python3 /skills/weekly-skill/samples/v3_selftest.py
python3 /skills/weekly-skill/samples/selftest_v4.py
```

The sample plants known ground truth (effect +6/+3, a true null, a skewed
biomarker, missing tokens, outliers, duplicate ids); `self-test.md`
records the real runs: gates fire as declared, planted effects recovered
with CIs covering the truth, the planted null stays non-significant with a
precision statement, the v2 truth suite passes 39/39, the v3 suite passes
in full, and the v4 suite (real 9-level age kept in the Concrete
regression, task-requirement coverage, named-test reporting, assumption
chains, lazy-agent and fresh-shell platform layout) passes in full.

## Bundled resources

- `scripts/stats_analysis.py` — stdlib-only analysis engine (`run-case`
  one-command platform path with task-text requirement parsing and
  task-coverage reporting; `--spec` / `--auto-plan` modes; `verify`
  subcommand; descriptives incl. categorical/date/censored accounting,
  assumption gates, Welch/Student/paired t, exact-or-approximate
  Mann–Whitney/Wilcoxon, ANOVA / Welch ANOVA / Kruskal–Wallis with
  bootstrap effect CIs, χ² / Fisher / seeded Monte Carlo with Cramér's V
  CI and risk differences, Pearson/Spearman with linearity + influence
  diagnostics, OLS with HC3 robust inference, VIF, Cook's distance and
  partial R², task-named ratio derivations and named-test computation,
  minimum detectable effects, family-wise Holm/BH with rationales, SVG
  figures incl. histograms and a correlation heatmap, case-mode contract
  fill + verify).
- `templates/analysis-plan.template.json` — plan/spec schema with field
  notes.
- `samples/synthetic.csv`, `samples/spec.json` — synthetic dataset with
  known ground truth and its plan; `samples/out/` — real outputs.
- `samples/v2_selftest.py` (39 checks), `samples/v3_selftest.py`,
  `samples/selftest_v4.py` — runnable truth suites.
- `self-test.md` — sample runs, gate decisions, worked interpretations,
  version-comparison audit, and suite results with honest boundaries.
