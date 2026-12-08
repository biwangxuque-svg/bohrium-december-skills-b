---
name: defensible-statistical-analysis
description: Run statistical analyses defensibly — write the analysis plan from the research question and design before touching outcomes, account for missing values/duplicates/outliers without silent repair, gate every test choice on reported assumption checks (normality, variance, independence, expected counts) with fallback tests chosen by pre-declared rule, headline effect sizes with confidence intervals over exact p-values, declare multiple-comparison handling, calibrate interpretation (statistical vs practical significance, absence of evidence vs evidence of absence, no causal language beyond the design), and deliver a results table plus analysis log from which every reported number is recomputable. Use for group comparisons, paired changes, categorical associations, correlations, and descriptive statistics on research datasets (CSV/TSV/SQLite), including chart selection.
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
effect-size-led discipline: an **analysis plan** written from the
question and design before outcomes are examined, a **data-accounting
pass** (missing / duplicates / outliers / field types, all counted,
nothing silently repaired), **assumption checks reported next to the
test they gate** with fallbacks chosen by rule, and a **results table
+ analysis log** pair from which every number in the report can be
recomputed.

## Runtime contract

- Inputs: `/input/case.json` (read `case_id` and every
  `output_contract` field — they define the required result shape) and
  `task.md`, plus the case materials they point to: datasets
  (CSV/TSV/SQLite), data dictionary, and any stated analysis request.
  Read the actual files; never infer field meanings, units, or group
  structure from column names alone when a dictionary exists.
- Work under `/app/work`. Copy inputs there first; originals under
  `/input` are read-only evidence.
- Deliver under `/app/output`:
  - `result.json` — `case_id` plus **all** `output_contract` fields,
    with honest `status` (`complete` / `partial` / `failed`), sources,
    uncertainty notes, and change records.
  - the results table (machine-readable JSON + human-readable
    Markdown/table),
  - the analysis artifacts: figures (with the chart-choice rationale),
    the analysis script actually run, and the analysis log (data hash,
    spec, assumption-check outcomes, test-selection decisions).
- **Save a provisional `result.json` early** (status `partial`, listing
  what is done and what remains), then improve it incrementally. A
  timed-out run must still leave an honest partial deliverable.
- Never fabricate data, p-values, sample sizes, or software state. If
  an analysis cannot be run (too few observations, zero variance, a
  required field absent), record it as not-run with the reason.
- When the case materials state an analysis requirement (a named test,
  a required table, a unit), that requirement is authoritative:
  implement it exactly, and where it conflicts with an assumption
  check, report both — the required analysis and the assumption
  evidence — rather than silently substituting your own.

## The procedure (run it literally)

### Step 1 — Write the analysis plan before touching outcomes

From `task.md`, the dictionary, and the design, record in the spec
(`templates/analysis-plan.template.json`):

- the research question in one sentence, and the design as given
  (independent groups / paired / repeated / observational / …);
- every variable to be used: role (outcome, grouping, predictor,
  pairing id), type, unit **as stored** (from the dictionary; if the
  unit is not stated anywhere, write `unit: unstated` — do not guess
  μg vs mg), and missing-value conventions;
- each planned comparison: outcome, groups or pairing, and whether it
  is **primary** or **exploratory**. Primary means declared here,
  before results exist. Anything added after seeing results is
  exploratory and labelled so;
- alpha (default two-sided 0.05) and the multiplicity family (which
  tests will be adjusted together);
- what effect size would be practically meaningful, if the case states
  one; if not stated, write `meaningful_effect: unstated` and interpret
  against the CI width instead of inventing a threshold.

If the task asks a question the design cannot answer (e.g. a causal
claim from a purely observational comparison), the plan records that
and the interpretation stays associational. The plan is a file, not a
mental note: it is hashed into the analysis log.

### Step 2 — Account for the data before analysing it

Run the accounting pass (`scripts/stats_analysis.py` does this as its
first stage) and record, per dataset:

- source identity: file/table, SHA-256, row/column counts;
- **field inventory**: per column — n missing (by token), n parseable
  as numeric, n distinct. A numeric-looking column stored as text, or
  a column mixing numbers with `<0.1`-style censored strings, is
  reported as stored; censored values are never coerced to 0 or to
  the limit value;
- **duplicates**: on the declared id column (exact and
  case/whitespace-normalised), counted and listed. Deduplication
  happens only if the plan declares it (`dedupe_on_id`), with the
  survivor rule stated; otherwise duplicates are reported and the
  analysis states that rows were used as delivered;
- **missing values**: classified by token (blank, `-999`, `NA`,
  `未检测`, below-limit) — different tokens are different facts.
  Default handling is **complete-case per analysis**: each analysis
  reports its own n and its excluded-missing count. No imputation
  unless the plan declares a method, in which case imputed values are
  labelled imputed everywhere they contribute;
- **outliers**: IQR fences (1.5×IQR) per group, values listed.
  Outliers are **flagged and retained** in the primary analysis; a
  sensitivity row (same test without flagged values) shows whether
  the conclusion depends on them. Deletion requires a stated
  criterion from the case materials, quoted in the log.

Nothing in this step modifies the raw data. Cleaning beyond accounting
(unit conversion, category repair) belongs to a cleaning step with its
own rule table; if this case requires it, do it explicitly and log
every conversion factor — never fold it silently into the analysis.

### Step 3 — Descriptive statistics with stated口径

For every analysed variable × group: n, mean, SD, median, Q1, Q3,
min, max, and the unit. State the口径 in the table notes: SD is the
sample SD (n−1 denominator); quartiles use linear interpolation;
missing values are excluded from denominators and counted separately;
percentages always carry their count and base. Distribution shape is
described (skewness, outlier presence), not just centre — a mean ± SD
for a heavily skewed variable is reported alongside median [Q1, Q3],
never instead of it.

### Step 4 — Assumption checks, reported with the test they gate

Every inferential analysis carries its assumption evidence in the same
record as the test result:

| Assumption | Check (script) | Gate |
|---|---|---|
| Normality (per group; of differences for paired) | D'Agostino–Pearson omnibus + skewness | fail if p < alpha, or \|skew\| > 1, or n < 8 (not assessable → nonparametric default) |
| Variance homogeneity | Brown–Forsythe (median Levene) | reported; does **not** switch the two-group test, because Welch is the default and needs no equal-variance assumption |
| Independence / pairing | design statement + id structure | paired ids present → paired methods; repeated measures must not be flattened into independent rows — if the design is clustered/repeated and no suitable method is available, say so and downgrade to descriptive + stated limitation |
| Expected counts (categorical) | expected table from margins | chi-square needs expected ≥ 5 in (nearly) all cells; 2×2 with min expected < 5 → Fisher exact is the headline |
| Linearity (correlation) | marginal normality screen + scatterplot inspection | Pearson only if both marginals pass **and** the plot is inspected; otherwise Spearman |

A check that cannot be performed (n too small, constant column) is
recorded as not-assessable with the reason, and the conservative
fallback applies. "Assumptions were met" is never asserted without
the check output next to it.

### Step 5 — Test selection by rule, never by significance

The fallback ladder is fixed in the plan and applied mechanically:

- **Two groups**: both pass normality gate → **Welch t** (default;
  Student t only if the case explicitly requires it). Either fails →
  **Mann–Whitney U** (tie-corrected normal approximation; exact
  enumeration for very small samples where feasible).
- **Paired**: differences pass gate → **paired t**; else **Wilcoxon
  signed-rank**.
- **k ≥ 3 groups**: all pass gate → **one-way ANOVA** + pairwise
  Welch follow-ups; else **Kruskal–Wallis** + pairwise Mann–Whitney.
  Follow-ups are Holm-adjusted within the analysis. Never run
  repeated two-sample tests as the omnibus.
- **Categorical**: **Pearson chi-square**; 2×2 with small expected
  counts → **Fisher exact** headline (chi-square still reported).
- **Correlation**: **Pearson** if both marginals pass the gate and
  the scatterplot is compatible with linearity; else **Spearman**.

Running the alternative test "to see" is allowed only as a labelled
sensitivity, never as a replacement headline chosen because it
crossed alpha. The log records, per analysis, which rule fired and
the gate evidence that fired it.

### Step 6 — Effect sizes first, p-values exact and secondary

Every analysis reports, in this order:

1. **Effect size with 95% CI** (the headline):
   mean difference (Welch CI) + Cohen's d / Hedges g with CI;
   Hodges–Lehmann median difference + rank-biserial r;
   paired mean change + Cohen's dz; η² (ANOVA) / ε² (Kruskal–Wallis);
   Cramér's V and, for 2×2, odds ratio with CI; r/ρ with Fisher-z CI.
   Direction is always stated ("A − B"), with group labels.
2. **Test identification**: test name, statistic, df where applicable,
   **exact p** (never bare "p < 0.05"; p < 0.001 may be written as
   such only alongside the exact value in the machine-readable table).
3. **Multiplicity**: raw p plus Holm-adjusted (family-wise) and
   Benjamini–Hochberg-adjusted p across the declared family. Primary
   vs exploratory labels from the plan travel with every row.
4. **n actually used** for that analysis (after missing exclusions),
   per group where applicable.

A CI is an interval for the population parameter under repeated
sampling — it is never described as the range containing 95% of
individuals, and its agreement with the test conclusion is checked
(a 95% CI excluding the null with p ≥ 0.05 from the paired test
signals an inconsistency to resolve, not to publish).

### Step 7 — Charts chosen by data structure, with rationale

- Two/k groups, continuous outcome: **strip + box per group** when n
  allows seeing points (≤ ~200/group); box + histogram otherwise.
  Bar charts of means ± SE alone are not acceptable for group
  comparisons — they hide distribution and n.
- Paired: **slope plot** (one line per pair) + difference histogram.
- Correlation: **scatterplot** with marginal distributions.
- Categorical: **100% stacked bars with counts labelled** (mosaic
  when both margins matter).
- Every figure states n per group, units, and what was excluded.
  The script emits SVG box+strip figures; other chart types are
  produced as artifacts with the same labelling rules. The
  chart-choice rationale is written into the results table
  (`chart` field) so a reviewer can see the choice was structural,
  not decorative.

### Step 8 — Interpretation, calibrated

Write interpretation per analysis from the effect + CI + design,
using these rules:

- **Statistical vs practical**: "statistically detectable" (CI
  excludes null at declared alpha) is stated separately from
  "practically important" (CI vs the meaningful-effect threshold
  from the plan, or vs CI width when no threshold was stated).
  Cohen's 0.2/0.5/0.8 are conventions, not domain thresholds — never
  the sole basis for an importance claim.
- **Absence claims**: a non-significant result is "not detected",
  with the CI showing which effect sizes remain compatible. "No
  effect / no difference" requires the CI to exclude meaningful
  effects (or an equivalence design) — otherwise it is not written.
- **Causal calibration**: causal verbs (improves, reduces, causes,
  proves) only when the design as conducted supports causation
  (randomized allocation etc. as stated in the materials).
  Observational group differences are reported as associations.
  p=0.04 never becomes "证明有效" ("proven effective") under any
  design.
- **Multiplicity honesty**: a finding significant only before
  adjustment, or one of many exploratory tests, is described as such.
- **Remaining uncertainty**: assumption fragility (gate near the
  boundary), outlier sensitivity, missing-data proportion, and any
  unstated unit or field meaning are named in the interpretation,
  with what a human should confirm.

### Step 9 — Reproducibility pack and self-check

Deliver together: `results.json` (every number), `results.md` (the
human table, numbers copied from the JSON — never retyped),
`analysis_log.json` (spec hash, data hash, decision rules, per-
analysis gate outcomes, software versions, seed or "no randomness"),
the script actually run, and figures. Before finalizing:

- re-run the script; outputs must be identical (deterministic path;
  figure jitter is seeded/deterministic);
- verify every number in `results.md` and in `result.json` against
  `results.json` programmatically or by direct copy — a mismatch is
  a defect to fix in generation, not by hand-editing numbers;
- verify n reconciliation: rows in = analysed + excluded-missing +
  duplicates-handled, per analysis;
- verify CI/test coherence per Step 6;
- confirm the raw input hash is unchanged.

## Failure handling

- **Group n < 3, zero variance, constant column** → descriptive
  statistics only; analysis recorded `not_run` with reason. No test
  is forced.
- **All-missing or absent field** → the dependent analyses are
  `not_run`; the field inventory states the fact; status `partial`.
- **Unit unstated / field meaning ambiguous** → analyse in stored
  units, label results "unit as stored (unstated in dictionary)",
  flag for human confirmation. Never guess a conversion factor.
- **Database connection / query failure** → record the failure and
  the exact query attempted; fall back to any provided file snapshot
  if one exists; never fabricate the missing table.
- **Assumption gate borderline** (e.g. normality p = 0.06) → the
  rule still decides the headline; report the alternative as a
  labelled sensitivity so the fragility is visible.
- **Design–method mismatch forced by materials** (e.g. task demands
  a t-test on three groups) → run what is asked only if interpretable,
  report the correct omnibus alongside, and name the mismatch.
- **Script failure mid-run** → the provisional `result.json` already
  exists; update it with the failure point and completed artifacts.

## Configuration

The plan/spec is externalised JSON (see
`templates/analysis-plan.template.json`):

```json
{
  "research_question": "Does treatment B change the primary outcome vs control A?",
  "design": {"type": "independent_groups", "causal_claims_allowed": false},
  "id_column": "subject_id",
  "dedupe_on_id": true,
  "alpha": 0.05,
  "missing_tokens": ["", "NA", "N/A", "-999", "未检测"],
  "analyses": [
    {"name": "primary_outcome_by_arm", "kind": "two_group",
     "outcome": "score", "group": "arm", "primary": true},
    {"name": "response_by_arm", "kind": "categorical", "row": "arm", "col": "response"}
  ]
}
```

Run: `python3 scripts/stats_analysis.py --data data.csv --spec spec.json --out outdir`
or `--db case.db --table measurements`. Stdlib only; no installation,
no network. Bump the spec (and re-hash) whenever the plan changes;
post-hoc additions are new exploratory analyses, not edits to the
primary family.

## Hard rules

- Plan before outcomes; primary/exploratory labels are fixed in the
  plan and never revised after seeing p-values.
- Test choice by pre-declared rule from assumption evidence — never
  by which test gives significance.
- Effect size + CI is the headline; exact p second; adjusted p
  alongside raw p across the declared family.
- Missing values are counted by token and excluded per analysis with
  n reported; no silent imputation, no missing-as-zero, no
  censored-as-zero.
- Outliers and duplicates are flagged, counted, and retained unless
  a stated criterion says otherwise; sensitivity rows show their
  influence.
- No causal language beyond what the design as conducted supports;
  no "no effect" without a precision argument; no "proven" from a
  single p-value.
- Units and field meanings come from the dictionary or are labelled
  unstated; conversion factors are declared and logged, never guessed.
- Every reported number is recomputable from the delivered log +
  script + hashed inputs; re-runs are deterministic.
- Honest status: `not_run` analyses and `partial` deliverables name
  their reasons; nothing is fabricated to look complete.

## Bundled resources

- `scripts/stats_analysis.py` — stdlib-only analysis engine (CSV/TSV
  or SQLite input; descriptives, D'Agostino–Pearson + Brown–Forsythe
  assumption gates, Welch/Student/paired t, Mann–Whitney, Wilcoxon,
  ANOVA, Kruskal–Wallis, chi-square, Fisher exact, Pearson/Spearman,
  effect sizes with CIs, Holm/BH adjustment, SVG box+strip figures,
  results + log emission).
- `templates/analysis-plan.template.json` — plan/spec schema with
  field notes.
- `samples/synthetic.csv`, `samples/spec.json` — synthetic dataset
  with known ground truth (planted effect, planted null, skewed
  outcome, missing tokens, outliers, duplicate ids) and its plan.
- `samples/out/` — real outputs of running the script on the sample
  (results.json/md, analysis_log.json, figures).
- `self-test.md` — the sample run: ground-truth recovery, gate
  decisions, and a worked interpretation excerpt.
