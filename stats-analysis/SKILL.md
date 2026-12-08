---
name: defensible-statistical-analysis
description: Run statistical analyses defensibly — write the analysis plan from the research question and design before touching outcomes, account for missing values/duplicates/outliers without silent repair (including a differential-missingness screen), choose every test by a pre-declared decision tree gated on reported assumption checks (normality, variance, independence, expected counts) with exact small-sample and heteroscedastic fallbacks, headline effect sizes with confidence intervals over exact p-values, declare multiple-comparison handling, report minimum detectable effects so null results carry a precision statement, calibrate interpretation (statistical vs practical significance, absence of evidence vs evidence of absence, no causal language beyond the design), and deliver a results table plus analysis log from which every reported number is recomputable. Use for descriptive statistics, group comparisons, paired changes, categorical associations, correlations, and OLS regression on research datasets (CSV/TSV/SQLite), including chart selection.
---

# Defensible Statistical Analysis — 统计分析与结果解读

## Why this skill exists

An agent can produce a page of numbers in minutes. The failures are
almost never arithmetic; they are everything around the arithmetic:
missing values silently treated as 0 or whole rows deleted without a
count; duplicate records inflating n; three groups squeezed into a
two-sample t-test; normality and variance never checked, so a skewed
small sample gets a parametric test; a report with p-values but no
effect size and no interval, where p=0.04 becomes "proven effective";
five methods tried until one is significant; a database field whose
unit (μg vs mg) and storage type (text vs number) nobody ever stated;
code that ran on the author's machine and nowhere else. The numbers
cannot enter a research workflow because nobody can tell what they
assume, what they excluded, or whether they would survive a re-run.

This skill makes analysis a plan-first, assumption-gated,
effect-size-led discipline executed by one stdlib-only script:
an **analysis plan** written from the question and design before
outcomes are examined, a **data-accounting pass** (missing by token
with a differential-missingness screen / duplicates / outliers /
field types, all counted, nothing silently repaired), **assumption
checks reported next to the test they gate** with fallbacks chosen
by a fixed decision tree, **effect size + CI as the headline** with
a minimum-detectable-effect precision statement, and a
**results table + analysis log + result.json** set from which every
number can be recomputed. In case mode the script writes a
provisional `result.json` first and fills every `output_contract`
field from the actual analysis at the end.

## Runtime contract

- Inputs: `/input/case.json` (read `case_id` and every
  `output_contract` field — they define the required result shape)
  and `task.md`, plus the case materials they point to: datasets
  (CSV/TSV/SQLite), data dictionary, and any stated analysis
  request. Read the actual files; never infer field meanings, units,
  or group structure from column names alone when a dictionary
  exists.
- Work under `/app/work`. Copy inputs there first; originals under
  `/input` are read-only evidence.
- Deliver under `/app/output`, all produced by the script:
  - `result.json` — `case_id` plus **all** `output_contract` fields
    filled from the analysis (fields with no honest source are
    present as `null`, listed in `unfilled_contract_fields`, and
    force `status: partial`), honest `status`
    (`complete` / `partial`), `sources`, `uncertainties`,
    `change_records`, `analyses`, `results_table`, `effect_sizes`,
    `interpretations`, `figures`, `descriptives`, `data_quality`,
    `methods`, `reproducibility`.
  - `results.json` — every number (per-analysis descriptives,
    assumption checks, test, effect + CI, exact p, Holm/BH adjusted
    p, minimum detectable effect, sensitivity rows, n
    reconciliation, interpretation).
  - `results.md` — the human table; numbers copied from
    `results.json` by the script, never retyped.
  - `analysis_log.json` — spec hash, data hash, decision rules,
    per-analysis gate outcomes, seed, software versions.
  - `fig_*.svg` — one figure per completed analysis, chosen by data
    structure (strip+box for group comparisons, slope plot for
    paired, scatterplot for correlation, 100% stacked bars for
    categorical, residuals-vs-fitted for regression).
- Never fabricate data, p-values, sample sizes, or software state.
  If an analysis cannot be run (too few observations, zero variance,
  a required field absent), the script records it `not_run` with the
  reason — keep that record; do not delete it.
- When the case materials state an analysis requirement (a named
  test, a required table, a unit), that requirement is
  authoritative: encode it in the plan exactly, and where it
  conflicts with an assumption check, report both — the required
  analysis and the assumption evidence — rather than silently
  substituting your own.

## Procedure — run these steps literally

### Step 0 — Locate the skill, read the case, inventory the inputs

```bash
SKILL_DIR=/skills/weekly-skill
ls "$SKILL_DIR"
cat /input/case.json
cat /input/task.md   # or the task file the case points to
ls -R /input
mkdir -p /app/work /app/output
cp -r /input/* /app/work/ 2>/dev/null || true
```

Read `case_id` and every `output_contract` field name from
`case.json`. Identify: the dataset file(s) (CSV/TSV or `.db`/`.sqlite`
plus table name — run `python3 -c "import sqlite3;print([r[0] for r in sqlite3.connect('file:/app/work/<db>?mode=ro',uri=True).execute(\"SELECT name FROM sqlite_master WHERE type='table'\")])"`
if unsure), the data dictionary if present, and the exact questions
the task asks. Do not start analysing before Step 2.

### Step 1 — Write the provisional result immediately

```bash
python3 "$SKILL_DIR/scripts/stats_analysis.py" --case /input/case.json --init-only --out /app/output
```

This writes `/app/output/result.json` with `status: partial`, every
contract field present, and the note that analysis is in progress.
A timed-out run must still leave this honest partial deliverable.
(The full run in Step 3 also writes it first, so skipping Step 1
does not lose the guarantee — but run it anyway; it costs seconds.)

### Step 2 — Write the analysis plan before touching outcomes

Write `/app/work/spec.json` from `task.md`, the dictionary, and the
design (schema: `templates/analysis-plan.template.json`). Record:

- the research question in one sentence, and the design as given
  (independent groups / paired / repeated / observational / …);
  set `design.causal_claims_allowed: true` **only** if the materials
  state a design that supports causal language (e.g. randomized
  allocation); otherwise `false`.
- every variable to be used: role (outcome, grouping, predictor,
  pairing id), type, unit **as stored** (from the dictionary; if
  the unit is not stated anywhere, write `unit: unstated` in the
  plan note — do not guess μg vs mg), and missing-value tokens
  actually present (inspect the raw file for tokens like `-999`,
  `NA`, `未检测`, `<0.1`; list every one in `missing_tokens`).
- each planned comparison as one `analyses[]` entry with the kind
  chosen by this decision tree — by data structure, never by which
  result you hope for:

  | Data structure | kind | Test ladder (script applies it mechanically) |
  |---|---|---|
  | describe variables, overall or per group | `descriptive` | n, mean, sample SD, median, Q1/Q3, range, skewness, missing counts, IQR outliers |
  | continuous outcome × 2 independent groups | `two_group` | normality gate pass → Welch t; fail → Mann–Whitney U (exact when no ties and n₁n₂≤600) |
  | continuous outcome × k≥3 groups | `k_group` | normal+homoscedastic → ANOVA; normal+heteroscedastic → Welch ANOVA; non-normal → Kruskal–Wallis; pairwise follow-ups Holm-adjusted |
  | before/after on the same units | `paired` | differences pass gate → paired t; fail → Wilcoxon signed-rank (exact when no ties, n≤30) |
  | categorical × categorical | `categorical` | Pearson χ²; 2×2 with min expected <5 → Fisher exact headline; larger sparse tables → seeded Monte Carlo permutation p |
  | continuous × continuous association | `correlation` | both marginals pass gate → Pearson; else Spearman (scatterplot either way) |
  | continuous outcome ~ predictors | `regression` | OLS + residual-normality gate + heteroscedasticity screen + VIF report |

  The normality gate is: D'Agostino–Pearson p ≥ alpha **and**
  |skewness| ≤ 1 **and** n ≥ 8 (n < 8 → not assessable →
  nonparametric default). Variance homogeneity is Brown–Forsythe
  (median Levene). These gates are executed and reported by the
  script; your job is to pick the kind, not the test.
- `primary: true` on the pre-declared primary comparison(s) only.
  Primary means declared here, before results exist. Anything added
  after seeing results is exploratory and labelled so.
- `alpha` (default two-sided 0.05).
- `meaningful_effect`: the smallest effect that would matter
  practically, in raw outcome units, **if the case states one**;
  otherwise `null` (interpretation then uses CI width and the
  minimum detectable effect instead of an invented threshold).
- `id_column` (enables duplicate accounting) and `dedupe_on_id`
  (true only if the plan declares keep-first deduplication with the
  survivor rule stated; otherwise duplicates are reported and rows
  are used as delivered).

If the task asks a question the design cannot answer (e.g. a causal
claim from a purely observational comparison), record that in the
plan note and keep the interpretation associational. The plan is a
file, not a mental note: it is hashed into the analysis log.

**Fallback:** if the task is generic ("analyse this dataset") and
states no specific comparisons, you may start from
`--auto-plan` (Step 3 variant C) — it builds descriptives for all
numeric variables, group comparisons against the detected grouping
column, categorical associations, and pairwise correlations, all
labelled exploratory. Prefer a task-written plan whenever the task
names questions; auto-plan is the floor, not the ceiling.

### Step 3 — Run the analysis (exact commands)

CSV/TSV input:

```bash
python3 "$SKILL_DIR/scripts/stats_analysis.py" --data /app/work/<data>.csv --spec /app/work/spec.json --case /input/case.json --out /app/output
```

SQLite input:

```bash
python3 "$SKILL_DIR/scripts/stats_analysis.py" --db /app/work/<case>.db --table <table> --spec /app/work/spec.json --case /input/case.json --out /app/output
```

Auto-plan fallback (only when Step 2's fallback applies):

```bash
python3 "$SKILL_DIR/scripts/stats_analysis.py" --db /app/work/<case>.db --auto-plan --case /input/case.json --out /app/output
```

The script is stdlib-only: no installation, no network. It accounts
for the data first (field inventory with missing counts by token,
duplicate accounting, per-analysis n reconciliation, differential-
missingness screen across groups), then runs each declared analysis
through the decision tree, adjusts p-values across the family
(Holm + BH), computes minimum detectable effects, writes
`results.json`, `results.md`, `analysis_log.json`, `fig_*.svg`, and
finally fills `result.json`'s contract fields. A runner error on
one analysis is recorded as `not_run` with the reason and the run
continues — the deliverable set is never empty.

### Step 4 — Verify gate (mandatory before finishing)

```bash
python3 "$SKILL_DIR/scripts/stats_analysis.py" verify --case /input/case.json --out /app/output
```

Required outcome: `VERIFY PASS`. It re-checks: `case_id` match;
every contract field present (null only when declared in
`unfilled_contract_fields`); status honesty; per-analysis n
reconciliation balances; 95% CI vs p-value coherence (warnings for
approximation-driven mismatches); `results.md` covers every
completed analysis. Fix failures by cause, never by editing numbers:

| Verify failure | Fix |
|---|---|
| contract field missing / null undeclared | the field name has no semantic mapping — check `unfilled_contract_fields`; if the analysis genuinely produced that content under another key, add the content by re-running with the right analysis kind, not by hand-writing values |
| n reconciliation does not balance | a spec error (wrong column name / missing token not listed) — fix `spec.json` (add the token, correct the column) and re-run Step 3 |
| CI/p coherence warning | read the pair: exact-vs-approximate method differences are legitimate; confirm the headline test and CI belong to the same method in `results.json` |
| analysis `not_run` you did not expect | read its `reason` (n<3, zero variance, wrong group count, singular design) — if the cause is a spec mistake, fix and re-run; if the cause is real, keep the honest `not_run` |

### Step 5 — Read the outputs like a reviewer before delivering

Open `/app/output/results.md` and check, per analysis:

1. The test named is the one the decision tree dictates for the
   reported gate evidence (the `test_selection_rule` line says which
   rule fired). If the task required a specific test, confirm it is
   reported alongside the rule-selected one.
2. The headline is the effect size with its 95% CI and direction
   ("A − B" with group labels); the p-value is exact (never bare
   "p < 0.05"); Holm-adjusted p is present when the family has
   more than one test.
3. Non-significant results carry the precision statement (CI width
   and minimum detectable effect) and do **not** say "no effect /
   no difference" unless the CI excludes the declared meaningful
   effect.
4. No causal verbs (improves, reduces, causes, proves, 证明有效)
   anywhere unless `causal_claims_allowed` is true. Observational
   differences are associations.
5. Missing-data honesty: per-analysis n and excluded counts are
   visible; any differential-missingness warning is carried into
   the interpretation, not buried.
6. Units and field meanings match the dictionary, or are labelled
   unstated. Percentages carry count and base.
7. Every figure states n per group and what was excluded; the
   chart type matches the data structure (no bar-of-means for a
   correlation, no mean±SE-only bars hiding distributions).

If the task asked for an analysis the plan missed, add it to
`spec.json` as a new exploratory analysis (never edit the primary
family after seeing results), re-run Steps 3–4, and note the
addition in `change_records` terms via the plan hash change.

### Step 6 — Finalize

Confirm `/app/output/result.json` exists with the final status,
`results.json`, `results.md`, `analysis_log.json`, and `fig_*.svg`
are present, and the raw input hash in `analysis_log.json` matches
the untouched `/input` original. Deliver. Do not hand-edit any
number in any output file — if a number is wrong, fix the plan or
the data understanding and re-run.

## Worked example (bundled sample, verbatim)

```bash
cd "$SKILL_DIR"
python3 scripts/stats_analysis.py --data samples/synthetic.csv --spec samples/spec.json --out samples/out
python3 samples/v2_selftest.py
```

The sample plants known ground truth (effect +6/+3, a true null,
a skewed biomarker, missing tokens, outliers, duplicate ids) and
`self-test.md` records the real run: gates fire as declared,
planted effects are recovered with CIs covering the truth, the
planted null stays non-significant with a precision statement, and
the v2 truth suite (exact small-sample tests, Welch ANOVA, OLS
recovery, differential missingness, Monte Carlo χ², case-mode
contract + verify, auto-plan on an Iris-like SQLite) passes 39/39.

## Failure handling

- **Group n < 3, zero variance, constant column** → descriptive
  statistics only; analysis recorded `not_run` with reason. No test
  is forced.
- **All-missing or absent field** → dependent analyses `not_run`;
  the field inventory states the fact; status `partial`.
- **Unit unstated / field meaning ambiguous** → analyse in stored
  units, label results "unit as stored (unstated in dictionary)",
  flag for human confirmation. Never guess a conversion factor.
  Censored values (`<0.1`) are never coerced to 0 or to the limit.
- **Database connection / query failure** → record the failure and
  the exact query attempted; fall back to any provided file
  snapshot if one exists; never fabricate the missing table.
- **Assumption gate borderline** (e.g. normality p = 0.06) → the
  rule still decides the headline; the script reports the
  alternative test as a labelled sensitivity so the fragility is
  visible.
- **Design–method mismatch forced by materials** (e.g. task demands
  a t-test on three groups) → run what is asked only if
  interpretable, report the correct omnibus alongside, and name the
  mismatch.
- **Clustered / repeated-measures structure** beyond the script's
  methods → do not flatten into independent rows; downgrade to
  descriptive + stated limitation and say what method would be
  needed.
- **Script failure mid-run** → the provisional `result.json`
  already exists; per-analysis runner errors are captured as
  `not_run` records. Fix the cause (usually spec/data mismatch)
  and re-run; never deliver an empty output directory.

## Hard rules

- Plan before outcomes; primary/exploratory labels are fixed in the
  plan and never revised after seeing p-values.
- Test choice by pre-declared decision tree from assumption
  evidence — never by which test gives significance. The alternative
  test may appear only as a labelled sensitivity.
- Effect size + CI is the headline; exact p second; Holm and BH
  adjusted p alongside raw p across the declared family.
- Every non-significant result carries a precision statement (CI
  width + minimum detectable effect at 80% power). "No effect"
  requires the CI to exclude meaningful effects.
- Missing values are counted by token and excluded per analysis
  with n reconciliation reported; differential missingness across
  groups is screened and surfaced; no silent imputation, no
  missing-as-zero, no censored-as-zero.
- Outliers and duplicates are flagged, counted, and retained
  unless a stated criterion says otherwise; sensitivity rows show
  their influence.
- No causal language beyond what the design as conducted supports;
  no "proven" from a single p-value.
- Units and field meanings come from the dictionary or are labelled
  unstated; conversion factors are declared and logged, never
  guessed.
- Every reported number is recomputable from the delivered log +
  script + hashed inputs; re-runs are deterministic (the one
  Monte Carlo path uses a fixed seed, recorded in the log).
- Honest status: `not_run` analyses and `partial` deliverables
  name their reasons; contract fields with no honest source stay
  `null` and declared — nothing is fabricated to look complete.

## Bundled resources

- `scripts/stats_analysis.py` — stdlib-only analysis engine (CSV/TSV
  or SQLite input; descriptives, D'Agostino–Pearson + Jarque–Bera +
  Brown–Forsythe assumption gates, Welch/Student/paired t,
  Mann–Whitney and Wilcoxon with exact small-sample paths, ANOVA /
  Welch ANOVA / Kruskal–Wallis, chi-square / Fisher exact / seeded
  Monte Carlo, Pearson/Spearman, OLS regression with diagnostics,
  effect sizes with CIs, minimum detectable effects, Holm/BH
  adjustment, SVG figures, case-mode contract fill + verify).
- `templates/analysis-plan.template.json` — plan/spec schema with
  field notes.
- `samples/synthetic.csv`, `samples/spec.json` — synthetic dataset
  with known ground truth (planted effect, planted null, skewed
  outcome, missing tokens, outliers, duplicate ids) and its plan.
- `samples/out/` — real outputs of running the script on the sample
  (results.json/md, analysis_log.json, figures).
- `samples/v2_selftest.py` — runnable truth suite (39 checks):
  exact-test known values, Welch ANOVA selection, OLS recovery and
  collinearity flagging, differential missingness, MDE sanity,
  Monte Carlo χ², case-mode contract + verify (including a tamper
  test), auto-plan on an Iris-like SQLite, determinism.
- `self-test.md` — the sample runs: ground-truth recovery, gate
  decisions, worked interpretation excerpts, and the v2 suite
  results.
