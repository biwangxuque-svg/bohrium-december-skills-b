---
name: checkpointed-analysis-agent
description: "Run a multi-step research data analysis end to end with one execution-first command — inventory CSV/TSV/TXT/XLSX/SQLite/JSON inputs, read the data dictionary, align fields and units across tables, join on evidenced keys, clean with conservation accounting, precompute decision alternatives (outliers, missing data, grouping, test family, model), check statistical assumptions (normality, variance homogeneity, independence, sample size/MDE), run assumption-checked statistics with Holm/BH multiplicity correction, regression with OLS/ridge cross-validation plus full diagnostics (VIF, Breusch-Pagan, Cook influence, HC3 robust SEs, nonlinearity/log-transform screen), classification with stratified CV, time-trend and read-only SQL checks, generate SVG+PNG charts with recorded selection rationale (histograms, boxplots, mean±CI error bars, residual diagnostics, correlation heatmap, class scatter), verify headline statistics by independent dual-path recomputation, test conclusion robustness under alternative policies, contrast against a naive ablation baseline, and synthesize decision-ready evidence: an explicit analysis plan (steps, dependencies, completion criteria), per-conclusion interpretation (effect magnitude band, practical meaning, direct answer to the task ask), a chart-to-conclusion map (direct support vs distribution context), an uncertainty summary grading every conclusion strong/moderate/weak/not_computable with the evidence that would change the grade, and headline answers that answer each task ask directly with numbers. Deliver a report whose every conclusion links to a recomputable artifact and its source rows. The first command already produces the complete baseline analysis; agent decisions only override defaults. Use for multi-step tabular/SQLite research-data tasks: import, field alignment, cleaning, statistics, modeling, visualization, and report generation in one chain."
---

# Checkpointed Analysis Agent — 多步骤数据分析 Agent

## Do this first — one command produces the real baseline

Run exactly this (absolute paths; do not rely on shell variables):

```bash
python3 /skills/weekly-skill/scripts/analysis_agent.py bootstrap --case /input/case.json --input-dir /input --out /app/output --work /app/work
```

If that path does not exist, run this equivalent one-liner instead:

```bash
python3 "$(find /skills -name analysis_agent.py 2>/dev/null | head -1)" bootstrap --case /input/case.json --input-dir /input --out /app/output --work /app/work
```

`bootstrap` is not a shell: it inventories every input file, parses the
data dictionary, aligns fields/units, joins compatible tables, cleans,
describes, precomputes decision alternatives, checks statistical
assumptions (normality, variance homogeneity, independence, MDE), runs
group comparisons and correlations with Holm/BH multiplicity
correction, regression (OLS/ridge CV + VIF/Breusch-Pagan/Cook/HC3/
nonlinearity diagnostics), classification (stratified CV) and
time-trend/SQL steps when the data supports them, writes SVG+PNG
charts with selection rationale, synthesizes the decision layer
(explicit analysis plan with dependencies and completion criteria,
per-conclusion interpretation with effect-magnitude bands and direct
answers, chart-to-conclusion map, uncertainty grading), a full report
that opens with direct answers to each task ask, task-coverage
mapping, dual-path verification, conclusion sensitivity, an ablation
baseline contrast, failure-branch records, and a contract-complete
`result.json`, then self-verifies. **If you run nothing else, the
deliverable is already a genuine analysis.** Never stop after writing
an empty provisional result.

## Then review the decisions (2 minutes, optional overrides)

```bash
python3 /skills/weekly-skill/scripts/analysis_agent.py options --case /input/case.json --input-dir /input --out /app/output --work /app/work
```

This prints five precomputed decision points with the measured effect
of each alternative (headline mean/median, group p-value, Spearman rho,
rows changed):

1. `outlier_policy`: `keep_flagged` (default) / `exclude_iqr` / `winsorize_iqr`
2. `missing_policy`: `complete_case` (default) / `median_mode_impute`
3. `grouping_dimension`: a categorical column (default: task-named first)
4. `test_family`: `rule_selected` (default) / `parametric` / `nonparametric`
5. `model_choice`: `cv_selected` (default) / `ols_only` / `ridge_only`

Read `/input/task.md` and the printed effects. Override only when the
task text or the data dictionary demands it (e.g. the task says
"exclude outliers", or a dictionary range makes flagged values
impossible). To apply overrides, run one command, e.g.:

```bash
python3 /skills/weekly-skill/scripts/analysis_agent.py decide --case /input/case.json --input-dir /input --out /app/output --work /app/work --outlier-policy exclude_iqr --missing-policy median_mode_impute
```

`decide` records the choices in `/app/work/decisions.json` and rebuilds
every downstream artifact under them. Default choices are declared
rules, recorded in `result.json` either way.

## Verify (mandatory gate)

```bash
python3 /skills/weekly-skill/scripts/analysis_agent.py verify --case /input/case.json --input-dir /input --out /app/output --work /app/work
```

Verify independently recomputes from the delivered files: contract
completeness and derived content, conservation accounting, headline
means/n from the cleaned tables, conclusion evidence pointers, PNG
signatures, task coverage, report consistency, multiplicity
consistency (adjusted p ≥ raw p, flags match), conclusion numbers vs
artifact values, dual-path agreement, error-bar chart recomputation,
and traceability presence. It must print `VERIFY: PASS`. If it FAILs,
fix the named cause:

| Failure | Fix |
|---|---|
| `contract_fields_present` / `contract_fields_derived` | Re-run `bootstrap`; if a field is still unfilled, inspect `case.json` and add an honest mapping via `/app/work/manual_mappings.json`, then run `fill` and `verify` again |
| `conservation_accounting` / `headline_stats_recompute` | A delivered table was edited after the run — re-run `bootstrap` (or `decide`); never hand-edit cleaned tables |
| `evidence_pointers_resolve` | Artifacts are stale — re-run `bootstrap` |
| `report_contains_conclusions` | Report was edited — re-run `bootstrap`, then re-append any supplementary section |
| `chart_png_previews` | Re-run `bootstrap` to regenerate charts |
| `multiplicity_consistency` / `conclusion_numbers_match` | Artifacts are stale or hand-edited — re-run `bootstrap` |
| `dual_path_agreement` | A headline statistic disagrees with its second-path recomputation — inspect `verification.json`, treat the named statistic as suspect, re-run `bootstrap` |
| `errorbar_chart_recompute` | Chart data diverged from the analysis dataset — re-run `bootstrap` |
| `traceability_present` | Conclusions were edited — re-run `bootstrap` |
| `analysis_plan_complete` | Plan artifact missing/stale — re-run `bootstrap` |
| `conclusions_interpreted` | A statistical conclusion lacks interpretation/grade — re-run `bootstrap` |
| `chart_conclusion_map_consistent` | Chart map diverged from charts/conclusions — re-run `bootstrap` |
| `uncertainty_summary_consistent` | Grades diverged between summary and conclusions — re-run `bootstrap` |
| `headline_answers_present` | Direct answers missing for a task ask — re-run `bootstrap` |

At most 2 repair rounds; after that deliver the honest partial result
with the failing check disclosed in `limitations`.

## Check task coverage

Read `/app/output/artifacts/task_coverage.json` (also embedded in
`result.json`). Every extracted task ask is `answered`, `partial`, or
`not_computable` with evidence links. For a `partial` ask the driver
genuinely cannot compute (a named domain model, a specific join it did
not perform, a column the task names in words it missed):

1. Compute it yourself from the delivered artifacts (same discipline:
   named inputs, declared checks, reason-coded exclusions).
2. Write the artifact under `/app/output/artifacts/`.
3. Map it into the contract via `/app/work/manual_mappings.json`
   (quote numbers from the artifact, cite its path), then:

```bash
python3 /skills/weekly-skill/scripts/analysis_agent.py fill --case /input/case.json --input-dir /input --out /app/output --work /app/work
python3 /skills/weekly-skill/scripts/analysis_agent.py verify --case /input/case.json --input-dir /input --out /app/output --work /app/work
```

Never overwrite driver artifacts with hand-edited numbers. If the task
names a column that is not in the table, report the actual column list
from `profile.json` in limitations — do not substitute a similar
column.

## What the pipeline does (and the rules it declares)

- **Inventory**: recursive; CSV/TSV/TXT/DAT/SSV (delimiter sniffing,
  UTF-8/GB18030 fallback), XLSX (all sheets), SQLite tables+views
  (schema, foreign keys, row counts), JSON/JSONL (nested records
  flattened). Every file gets a SHA-256 in the lineage.
- **Dictionary & roles**: dictionary-like files are matched line-by-line
  to columns (unit, valid range, key flag, with source line kept).
  Columns get roles — identifier / datetime / group / measurement /
  outcome / classification target / text — so IDs never enter
  correlations or regression predictors, and low-cardinality class
  labels are treated as classification targets.
- **Field alignment & joins**: cross-table mappings score name
  (exact/canonical-synonym/token), type, unit dimension, and value
  containment. Joins at confidence ≥0.55 left-join dimension tables
  onto the largest fact table with matched/unmatched/duplicate-key
  accounting (`join_info.json`); duplicate dimension keys are
  disclosed, never silently multiplied.
- **Cleaning**: exact duplicates removed (`DUP_EXACT`); IQR outliers
  flagged and kept by default; dictionary range violations and
  key-duplicate groups flagged; conservation
  `rows_in = rows_cleaned + excluded` always holds and is re-verified.
- **Statistics**: normality heuristic (|skew|≤1, |excess kurtosis|≤2,
  Jarque-Bera alongside) selects Welch t vs Mann-Whitney, ANOVA vs
  Kruskal-Wallis (Holm pairwise), Pearson vs Spearman (both reported);
  chi-square with Fisher fallback. Every result carries effect size,
  95% CI, and n. Non-significant results say "no statistically
  significant difference detected" with the CI — never "no effect".
  **Assumptions are measured, not assumed**: `assumptions.json` records
  per-column Jarque-Bera/skew/kurtosis, per-comparison Brown-Forsythe
  variance homogeneity, repeated-identifier independence warnings, and
  per-comparison MDE (Cohen's d at 80% power); each conclusion carries
  a `method_rationale` citing those measurements. **Multiplicity**:
  group tests get Holm family correction across the run, correlations
  get Benjamini-Hochberg q-values over all computed pairs; conclusions
  report raw and adjusted significance side by side, and a raw-significant
  result that dies under correction is labeled as such.
- **Models**: regression compares OLS and ridge (λ=1/10/100) by
  deterministic 5-fold CV, so collinear designs degrade to ridge
  instead of failing; classification compares centroid/kNN-3/kNN-5/
  GaussianNB by stratified 5-fold CV (accuracy, balanced accuracy,
  macro-F1, confusion matrix, ANOVA-F feature ranking), with
  outcome/response columns excluded from features to prevent label
  leakage. Time series aggregate by period with an OLS trend; SQLite
  inputs get read-only SELECT reconciliation queries (`queries.sql`).
  **Regression diagnostics** (`regression.json#/diagnostics`): VIF from
  the inverse correlation matrix, Breusch-Pagan heteroscedasticity,
  Cook's-distance influence points with leave-most-influential-out
  coefficient shifts, HC3 robust SEs vs classical (significance flips
  flagged), residual normality, and a nonlinearity screen (per-predictor
  quadratic F test; log1p transform candidate for right-skewed
  predictors adopted as sensitivity headline only when CV RMSE improves
  ≥2% — e.g. log(age) on Concrete-shaped data).
- **Verification & robustness**: headline statistics are recomputed by
  an independent second path (one-pass vs two-pass moments,
  sum-of-products Pearson, summary-based Welch t, corr(y,ŷ)² R²) in
  `verification.json`; headline conclusions are recomputed under
  alternative outlier/missing policies and labeled robust/fragile in
  `sensitivity.json`; a naive ablation baseline (raw rows, no
  assumption checks, unadjusted p) is run on the same data and its
  unsupported claims are listed in `ablation.json` as the gain evidence.
  Every statistical conclusion carries a `traceability` block
  (source table → intermediate artifact → recompute recipe), and every
  degraded/skipped branch is recorded with reason code, disposition,
  and impact in `failure_branches.json`.
- **Synthesis (plan → interpret → grade)**: `analysis_plan.json` makes
  the orchestration explicit — five stages （导入与字段对齐 / 清洗与异常处理 /
  统计分析与假设校验 / 可视化与图表选型 / 报告生成与数字回填）, every step with
  purpose, method, dependencies, a completion criterion, status, and
  measured key results, plus the automation contract (one command, zero
  required manual interventions). Every conclusion gains an
  `interpretation`: effect magnitude with a declared band (Cohen's d /
  eta² / |r| / R² / balanced-accuracy bands), practical meaning in the
  variable's own units (difference as a multiple of SD and range,
  standardized predictor importance |β·sd_x/sd_y|, slope as % of level
  per period), and a direct answer sentence. `chart_conclusion_map.json`
  links each chart to the conclusions it directly evidences (boxplot/
  errorbar for its group comparison, scatter/heatmap for its pair,
  residuals for its regression, class scatter for its classification)
  and marks same-variable histograms as distribution context, so
  graphic-to-conclusion consistency is checkable instead of asserted.
  `uncertainty_summary.json` grades every conclusion
  strong/moderate/weak/not_computable under declared rules (adjusted
  significance, sensitivity robustness, dual-path agreement,
  independence warnings, model strength) and states what evidence would
  change each grade. `headline_answers.json` answers each task ask
  directly — best conclusion per evidence step, ordered by where the
  ask's intent appears — with the numbers inline. All five synthesis
  artifacts are also top-level keys in `result.json` and fill Chinese
  contract fields （分析计划/图表结论对应/不确定性汇总/逐条回答/结论解读） via
  longest-alias matching.
- **Deliverables** under `/app/output`: `result.json` (`case_id` +
  every `output_contract` field filled with derived content — Chinese
  and English field names both map; a field with no honest source is
  `null` and named in `unfilled_contract_fields`), `report.md`
  (opens with direct answers to each task ask, then data/caliber,
  cleaning ledger, descriptives, the analysis plan and executed chain
  with per-step purpose/method/key results/effect on the next step,
  task coverage, decision points, conclusions with interpretation,
  strength grade and supporting charts, chart-conclusion map, method
  rationale, assumption and diagnostics sections, uncertainty summary,
  failure branches, limitations, reproduction notes), `step_ledger.json`,
  `lineage.json`, `run_log.json`, `self_check.json`, and `artifacts/`
  (profile, dictionary, field alignment, cleaned tables, analysis
  dataset, anomalies, describe, assumptions, group comparisons,
  correlations, regression + diagnostics, classification, time series,
  SQL queries, conclusions with traceability + interpretation + grade,
  analysis plan, chart-conclusion map, uncertainty summary, headline
  answers, sensitivity, ablation, verification, failure branches,
  charts SVG+PNG with `chart_data.json`/`chart_specs.json` — every
  chart spec records its selection rationale: histograms for
  distribution shape, boxplots for group distributions, mean±95% CI
  error bars for effect precision, residuals-vs-fitted for regression
  diagnostics, correlation heatmap for collinearity blocks, class
  scatter for separability).
- **Failure behavior**: a failed step degrades with a reason code and
  the chain continues; exit 2 only when the output directory is not
  writable. Missing case file, empty tables, and unparseable inputs
  still produce an honest partial deliverable that names the problem.

## Worked example (bundled sample)

`samples/` holds a dose-response trial (`trial.csv`, 33 rows with a
planted exact duplicate, 2 missing responses, one 300.0 outlier), its
`case.json` (12 contract fields incl. alias `visualizations` and an
intentionally unfillable `sponsor_notes`), and `task.md`. Running the
bootstrap command with `--input-dir samples` paths produces
`samples/out/`: conservation `33 = 32 + 1`, Kruskal-Wallis H=25.806452
(p≈2e-06) for response by group, Spearman rho=0.943333, CV-selected
regression, 7 SVG + PNG charts, `VERIFY: PASS`, status `partial`
solely because `sponsor_notes` has no honest source.
`samples/selftest_v3.py` additionally verifies, on synthetic
ground-truth cases: multi-table join accounting (60/60 matched),
planted group-effect detection, classification accuracy 1.0 on
separable labels, increasing time trend, outlier-policy sensitivity
(excluding the planted outlier restores regression R² to 0.91),
XLSX/SQLite/GBK inputs, Chinese contract fields fully filled, and
verify FAILing on a tampered cleaned table.
`samples/selftest_v4.py` verifies the v4 additions on
Concrete/Iris/Wine-shaped ground truth: VIF flags the planted
collinear pair (slag/ash ≈ 88), the log(age) transform candidate cuts
CV RMSE 11.54 → 3.65 (−68%), Cook's distance flags planted influence,
dual-path recomputation agrees on all checks, the repeated-specimen
independence warning fires, BH correction cuts 13 raw-significant
Wine pairs to 3 while the true pair survives, and the ablation
baseline overclaims 10 pairs the pipeline rejects. (The bundled
`samples/out/` is trimmed to key artifacts to keep the package within
file limits; charts/PNGs regenerate at runtime.)
`samples/selftest_v5.py` verifies the synthesis layer on the same
fixtures: the plan covers all 26 steps with backward dependencies and
completion criteria; every statistical conclusion carries an
interpretation and a grade; the Iris petal_length conclusion is
downgraded strong→moderate by the independence warning while the
classification conclusion grades strong; Wine raw-only correlations
grade weak while the true f0~f2 pair grades strong; histograms map as
context, never direct support; headline answers quote the regression
R²; synthesis artifacts are byte-identical across reruns; and
tampering with an uncertainty grade makes verify FAIL.
