---
name: checkpointed-analysis-agent
description: Run a multi-step research data analysis end to end as a checkpointed, contract-driven pipeline — inventory the actual inputs (CSV/TSV/SQLite/JSON), profile fields, clean with closed reason codes and conservation accounting, run assumption-checked statistics (Welch t / Mann-Whitney / ANOVA / Kruskal-Wallis / chi-square / Fisher / Pearson / Spearman / OLS) with effect sizes and confidence intervals, generate data-matched SVG charts, and assemble a report whose every number traces to a step artifact. The bundled driver reads /input/case.json, fills every output_contract field into result.json, writes a provisional result before computing anything, degrades failed steps with reason codes instead of aborting, and self-verifies by recomputing headline numbers from the delivered files. Use for multi-step analysis tasks over tabular or SQLite research data: import, field alignment, cleaning, statistics, visualization, and report generation in one chain.
---

# Checkpointed Analysis Agent — 多步骤数据分析 Agent

## Runtime contract

- Inputs: `/input/case.json` (read `case_id` and **every** `output_contract`
  field), `/input/task.md`, and the case materials under `/input`
  (CSV/TSV, SQLite databases, JSON tables, data dictionaries). Read the
  actual files; never infer field meanings from column names alone when a
  dictionary exists.
- Work under `/app/work`; deliver under `/app/output`:
  - `result.json` — `case_id` plus **every** `output_contract` field as a
    key (filled from computed artifacts; a field with no honest source is
    `null` and named in `unfilled_contract_fields` — never fabricated),
    honest `status` (`complete` / `partial`), step statuses, limitations.
  - `report.md` — the analysis report; every number in it is written by
    the driver from artifact files, never from memory.
  - `step_ledger.json` (plan, per-step input/method/output/checks,
    branch decisions), `run_log.json`, `lineage.json` (artifact → step →
    inputs), `self_check.json`.
  - `artifacts/` — `profile.json`, `cleaned_<table>.csv`,
    `anomalies.json` (reason-coded exclusions/flags + conservation
    accounting), `describe.json`, `group_comparisons.json`,
    `correlations.json`, `regression.json`, `conclusions.json`,
    `charts/*.svg` + `chart_data.json` + `chart_specs.json`, and
    `sqlite_schemas.json` when SQLite inputs exist.
- A provisional `result.json` is written **before** any computation
  (Step 1). A run that fails midway still leaves honest partial
  deliverables; a failed step degrades with a reason code and the chain
  continues. Exit code 2 occurs only when the output directory is not
  writable.
- Never fabricate intermediate results, counts, or software state. A
  statistic that cannot be computed is reported with its reason code
  (`INSUFFICIENT_N`, `ZERO_VARIANCE`, `NO_TARGET`, …), not replaced by a
  plausible number.

## Procedure (run it literally)

### Step 0 — Locate the skill directory

```bash
SKILL_DIR=/skills/weekly-skill
[ -f "$SKILL_DIR/scripts/analysis_agent.py" ] || SKILL_DIR=$(dirname "$(find /skills -name analysis_agent.py 2>/dev/null | head -1)")/..
ls "$SKILL_DIR/scripts"
```

### Step 1 — Write the provisional contract-complete result FIRST

```bash
python3 "$SKILL_DIR/scripts/analysis_agent.py" init --case /input/case.json --input-dir /input --out /app/output --work /app/work
```

This writes `/app/output/result.json` with `case_id` and every contract
field present. Do not skip this step even if you expect the run to
succeed.

### Step 2 — Read the task and inventory the materials yourself

Read `/input/task.md` and `/input/case.json`. List the questions the task
actually asks (group differences? correlations? a prediction target?
specific tables/columns?). Note any data dictionary and its declared
field meanings, units, valid ranges, and missing-value conventions.
The driver inventories files automatically, but you must know what the
task demands so Step 5 can check coverage.

### Step 3 — Run the full checkpointed pipeline

```bash
python3 "$SKILL_DIR/scripts/analysis_agent.py" run --case /input/case.json --input-dir /input --out /app/output --work /app/work
```

The driver executes, in order, each as a checkpointed step recorded in
`step_ledger.json`: inventory (hashes, SQLite schema dump + table
extraction) → profile (types, missingness, ranges) → clean (exact-dup
removal, 1.5×IQR outlier flags kept-not-deleted, closed reason codes,
conservation `rows_in = rows_cleaned + excluded`) → describe (mean/SD/SE/
95% CI/quantiles/skew/kurtosis/Jarque-Bera) → group comparisons → correlations
→ regression → charts (SVG histogram/boxplot/scatter with chart data and
specs) → conclusions → report → finalize (contract fill) → self-check.

Method selection is rule-based and recorded per comparison:

| Situation | Rule |
|---|---|
| 2 groups, both pass normality heuristic (\|skew\|≤1, \|excess kurtosis\|≤2) | Welch t-test; report mean diff + 95% CI, Cohen's d, Hedges g |
| 2 groups, heuristic failed or zero variance | Mann-Whitney U (tie-corrected); Hodges-Lehmann diff + CI, rank-biserial r |
| ≥3 groups, all pass heuristic | One-way ANOVA (eta²); Kruskal-Wallis fallback if not computable |
| ≥3 groups, heuristic failed | Kruskal-Wallis (epsilon²); pairwise follow-ups only if omnibus p<0.05, Holm-adjusted |
| Categorical × categorical | Chi-square (Cramér's V); Fisher exact for 2×2 with any expected count <5 |
| Numeric pair, both approx. normal | Pearson headline (Fisher-z 95% CI) |
| Numeric pair, heuristic failed | Spearman headline |
| Regression | OLS on complete cases when a target is identifiable (task phrase "predict/预测 <column>" or target-like name); coefficients with SE/t/p/95% CI, R²/adj-R²/RMSE, residual diagnostics |

Every conclusion in `conclusions.json` carries its claim, evidence step,
artifact, statistic, effect size/CI, n, and caveat. Non-significant
results are reported as "no statistically significant difference
detected" with the effect size and CI — never as proof of no effect.

### Step 4 — Verify (mandatory gate)

```bash
python3 "$SKILL_DIR/scripts/analysis_agent.py" verify --case /input/case.json --input-dir /input --out /app/output --work /app/work
```

Verify independently recomputes from the delivered files: contract
completeness, conservation accounting against the delivered cleaned
tables, headline means/n recomputed from `cleaned_*.csv`, and every
conclusion claim present in `report.md`. It must print `VERIFY: PASS`.
If it FAILs, fix the named cause (Step 6 table) and re-run Step 3, then
Step 4 again. At most 2 repair rounds; after that, deliver the honest
partial result with the failing check disclosed in `limitations`.

### Step 5 — Check task coverage and fill honest gaps

1. Read `/app/output/result.json`: check `status`,
   `unfilled_contract_fields`, and `limitations`.
2. Read `/app/output/report.md` and `artifacts/conclusions.json`. For
   each question you listed in Step 2, confirm a conclusion or artifact
   answers it.
3. If a contract field is unfilled but an artifact honestly answers it,
   write `/app/work/manual_mappings.json` mapping that field to the
   artifact-derived value (quote numbers from the artifact files, cite
   the artifact path), then re-fill and re-verify:

```bash
python3 "$SKILL_DIR/scripts/analysis_agent.py" fill --case /input/case.json --input-dir /input --out /app/output --work /app/work
python3 "$SKILL_DIR/scripts/analysis_agent.py" verify --case /input/case.json --input-dir /input --out /app/output --work /app/work
```

4. If the task asks for something the driver does not compute (a named
   domain model, a specific chart type, a join the driver did not
   perform), compute it yourself as a supplementary step: write the
   artifact under `/app/output/artifacts/`, add its numbers to
   `manual_mappings.json` for the relevant contract field, and append a
   short section to `report.md` citing the artifact. Keep the same
   discipline: named inputs, declared checks, reason-coded exclusions.
   Never overwrite driver artifacts with hand-edited numbers.

### Step 6 — Failure handling and repair table

| Situation | Required behavior |
|---|---|
| `verify` FAIL `contract_fields_present` | A contract field key is missing — re-run Step 3 (finalize fills all keys); if still missing, the case contract shape is unusual: inspect `case.json`, add the field via `manual_mappings.json`, re-fill |
| `verify` FAIL `conservation_accounting` | A cleaned table was edited after the run — re-run Step 3; never hand-edit cleaned tables |
| `verify` FAIL `headline_stats_recompute` | Artifacts are stale/inconsistent — re-run Step 3 |
| `verify` FAIL `report_contains_conclusions` | Report was edited — restore by re-running Step 3, then re-append supplementary sections |
| Step degraded `STEP_EXCEPTION` in ledger | Read the recorded error; if it is a data-shape issue (column absent, empty table), the partial result already discloses it — check whether a supplementary step (Step 5.4) can honestly cover the gap |
| `NO_TARGET` for regression | The task names no target and no target-like column exists; if the task text does name one in words the driver missed, run the regression yourself per Step 5.4 with the same reporting (coef/SE/p/CI/R²/residuals) |
| Column in task not in table | Report the actual column list from `profile.json` in limitations; do not substitute a similar column |
| Empty table / zero rows | Deliver the partial result; the empty-source finding is the result |
| Budget running low | Stop after Step 4 passes on the current deliverable; the provisional result from Step 1 already guarantees an honest partial |

### Step 7 — Final self-check before delivering

1. `result.json` contains `case_id` and every `output_contract` field;
   `status` matches what actually ran (`complete` only when no step
   degraded, no unfilled fields, and conclusions exist).
2. `verify` prints PASS on the final output directory.
3. Every Step 2 question is answered by a conclusion/artifact or
   explicitly disclosed as not computable with a reason code.
4. Exclusion counts in the report equal `anomalies.json`; n values equal
   post-cleaning counts; chart data in `chart_data.json` matches the
   statistics artifacts.
5. Nothing was transformed, substituted, or dropped without a record in
   `step_ledger.json` / `anomalies.json`.

## Configuration

- Driver: `scripts/analysis_agent.py` (Python 3, standard library only;
  t/F/chi-square CDFs implemented via incomplete beta/gamma and verified
  against textbook critical values). Subcommands: `init`, `run`, `fill`,
  `verify`. Exit codes: 0 = deliverable written (complete or honest
  partial), 1 = verify FAIL, 2 = output directory not writable.
- Legacy reference runner `scripts/pipeline_runner.py` (v1) executes
  hand-written plan JSON with checkpoint gating; v2's driver supersedes
  it for case work (auto-plan + contract fill + inferential statistics +
  charts + report). It is retained for plan-based reuse.
- Missing-value tokens: blank, `NA`, `N/A`, `null`, `none`, `NaN`,
  `-999`, `未检测`. If the case dictionary declares different sentinels,
  note the discrepancy in limitations and treat dictionary conventions as
  authoritative for any supplementary step.
- Thresholds are declared rules, not silent actions: normality heuristic
  |skew|≤1 and |excess kurtosis|≤2 (Jarque-Bera reported alongside);
  outlier fences 1.5×IQR (flagged, kept); significance 0.05 with
  Holm adjustment for pairwise follow-ups; group comparisons capped at
  12 and correlations reported top-10 by |rho| (total pairs computed is
  recorded).
- SQLite inputs: schema is dumped to `artifacts/sqlite_schemas.json`,
  each table extracted to CSV under `/app/work/extracted` and analyzed
  like any table; row counts are checked against `SELECT COUNT(*)`.
- Determinism: `result.json` contains no wall-clock timestamps; re-running
  the same inputs reproduces byte-identical `result.json`.

## Worked example (bundled sample)

`samples/` contains a dose-response trial (`trial.csv`, 33 rows with a
planted exact duplicate, 2 missing responses, and a 300.0 outlier), its
`case.json` (12 contract fields, including an alias field
`visualizations` and an intentionally unfillable `sponsor_notes`), and
`task.md`. Run it exactly as Steps 1–4 with `--input-dir samples` paths
adjusted; `samples/out/` holds the real products: conservation
`33 = 32 + 1`, Kruskal-Wallis H=25.806452 (p≈2e-06) for response by
group, Spearman rho=0.943333 for dose–response, OLS of response on
dose+biomarker R²=0.830184, 7 SVG charts, `VERIFY: PASS`, status
`partial` solely because `sponsor_notes` has no honest source. A second
sample `samples/null_case.csv` (two arms, no true difference) yields
Welch p=0.756 and a "no significant difference detected" conclusion with
CI — the pipeline does not manufacture significance.
