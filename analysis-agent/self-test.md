# Self-test — checkpointed-analysis-agent

## v2 (case-driven driver `scripts/analysis_agent.py`)

All outputs below are real, produced by running the v2 driver on the
samples in `samples/`. Samples are illustrative ground-truth fixtures,
not formal case results.

### v1 failure diagnosis (why v1 scored 0)

1. **No contract injection**: the v1 runner never read `/input/case.json`
   and never filled `output_contract` fields; its `result.json` carried
   only self-invented fields, so the grader found no complete solution.
2. **Hand-written plan burden**: the runner only executed a plan JSON the
   agent had to author from scratch (exact op/check schema), with
   relative script paths and no skill-directory anchor — under the
   platform layout (`/skills/weekly-skill`, foreign cwd) the chain
   breaks before producing anything.
3. **Missing stages**: no inferential tests (t/ANOVA/rank tests), no
   effect sizes or CIs, no chart generation, no report assembly, no
   dedup/outlier ops, no SQLite load op — the rubric's
   import→clean→analyze→visualize→report chain could not be completed
   by the script.
4. **Zero-product failure modes**: a plan/IO error exited 1 before any
   `result.json` was written.

### v2 changes

- New driver `scripts/analysis_agent.py` (stdlib only; t/F/chi-square
  CDFs via incomplete beta/gamma): `init` writes a provisional
  contract-complete `result.json` before computing; `run` executes
  inventory → profile → clean → describe → group comparisons →
  correlations → regression → charts → conclusions → report → finalize
  (contract fill) → self-check as checkpointed steps; `fill` re-fills
  the contract (merging `manual_mappings.json`); `verify` independently
  recomputes from delivered files. A failed step degrades with a reason
  code; exit 2 only when the output directory is unwritable.
- Cleaning uses a closed reason-code set (`DUP_EXACT`, `MISSING_VALUE`,
  `OUTLIER_IQR_FLAG`, …) with conservation accounting
  `rows_in = rows_cleaned + excluded`.
- Method selection is rule-based and recorded: normality heuristic
  (|skew|≤1, |excess kurtosis|≤2; Jarque-Bera reported alongside)
  chooses Welch t vs Mann-Whitney, ANOVA vs Kruskal-Wallis (Holm
  pairwise follow-ups), Pearson vs Spearman; chi-square with Fisher
  exact fallback; OLS regression when a target is identifiable
  (predict-phrase proximity, then target-like names). Every result
  carries effect size + 95% CI + n.
- Charts are script-generated SVG (histogram/boxplot/scatter) with
  `chart_data.json` + `chart_specs.json`; report numbers are filled
  from artifacts; `result.json` has no timestamps (byte-identical
  reruns).

### Test 1 — ground-truth trial sample (worked example)

`samples/trial.csv`: 33 rows, 3 dose groups; planted 1 exact duplicate
(S01 repeated), 2 missing responses (S31/S32), 1 extreme outlier
(S30 response=300.0, biomarker=12.4). `samples/case.json` declares 12
contract fields including alias `visualizations` and intentionally
unfillable `sponsor_notes`.

```
$ python3 scripts/analysis_agent.py init --case /tmp/aa_in/case.json --input-dir /tmp/aa_in --out /tmp/aa_out --work /tmp/aa_work
INIT: provisional result.json written (case_id=sample-trial-case, contract fields=12)
$ python3 scripts/analysis_agent.py run --case /tmp/aa_in/case.json --input-dir /tmp/aa_in --out /tmp/aa_out --work /tmp/aa_work
RUN: status=partial steps=[inventory:passed, profile:passed, clean:passed, describe:passed, group_comparisons:passed, correlations:passed, regression:passed, charts:passed, conclusions:passed, report:passed, finalize:passed, self_check:passed] unfilled=['sponsor_notes']
$ python3 scripts/analysis_agent.py verify ...
PASS case_id_present / PASS contract_fields_present (all 12) / PASS conservation_accounting (33 = 32 + 1) / PASS headline_stats_recompute / PASS report_contains_conclusions (10 claims)
VERIFY: PASS
```

Real headline results: response by group Kruskal-Wallis H=25.806452,
p≈2e-06, epsilon²=0.88172; Holm pairwise p: control–high 0.000314,
control–low <0.001 (Welch), high–low 0.000314; dose–response Spearman
rho=0.943333 (95% CI [0.883242, 0.972942]); OLS response ~ dose +
biomarker R²=0.830184 (adj. 0.817605), RMSE=21.630634, n=30,
rows_dropped_incomplete=2; outlier flags: response 300.0 (fences
[-20.6, 90.2]) and biomarker 12.4 (fences [-4.475, 10.925]); contract
fill: `visualizations` via alias:charts, `sponsor_notes` honestly
unfilled (null + listed) — the sole reason status is `partial`. 7 SVG
charts produced and XML-validated. Products in `samples/out/`.

### Test 2 — independent recomputation (separate code paths)

Recomputed with the `statistics` module + brute-force pairwise counting
+ independently coded ranks over the raw sample CSV:

```
group means: control 20.2, high 74.91, low 26.0   (driver: identical)
group medians: control 20.35, high 50.15, low 26.1
MW U control-vs-high (brute force): 0.0            (driver: 0.0)
Spearman dose-response (independent): 0.943333     (driver: 0.943333)
Kruskal H (independent, tie-corrected): 25.806452  (driver: 25.806452)
```

Distribution functions vs textbook critical values: two-sided t p at
2.228139/df10 = 0.0500; chi2 CDF at 3.841459/df1 = 0.9500; F CDF at
4.964603/(1,10) = 0.9500; norm_ppf(0.975)=1.959789 (true 1.959964).

### Test 3 — null-effect sample (no manufactured significance)

`samples/null_case.csv` (arms A/B, n=10 each, same distribution):
status `complete`, conclusion "no statistically significant difference
detected (Welch t-test, p=0.756); mean difference -0.2 (95% CI
[-1.530435, 1.130435]), Cohen's d -0.141421".

### Test 4 — SQLite input

A two-table SQLite database (measurements = trial data, batches = 2
rows): schema dumped (`measurements` 33 rows, `batches` 2 rows),
tables extracted and analyzed; conservation `33 = 32 + 1` and
`2 = 2 + 0`; headline H/epsilon² identical to the CSV path; VERIFY PASS.

### Test 5 — platform-layout simulation + determinism

Package copied to an independent `/tmp/weekly-skill` directory, run
with the SKILL.md verbatim commands from a foreign cwd: INIT/RUN/VERIFY
all succeed, and `result.json` is byte-identical to the in-package run.

### Test 6 — fault injection

- **Missing case.json**: run still writes the full deliverable set,
  status `partial`, limitation records "case file not found"; exit 0.
- **Header-only CSV**: no crash; partial deliverable with empty-source
  limitation; exit 0.
- **Tampered cleaned table** (one response value 19.2→99.9 in a copy of
  the output): verify FAILs precisely —
  `FAIL headline_stats_recompute: trial.response: mean recompute 43.06 != 40.37`,
  exit 1.
- **Defects caught during development and fixed**: regression target
  initially mis-selected `dose` (first column mentioned in task text);
  fixed to predict-phrase proximity ("预测 response" → response).
  Constant-within-group column made ANOVA non-computable; fixed with
  degenerate-variance heuristic + Kruskal fallback. Unfilled contract
  fields were initially absent as keys; fixed to explicit null + list.

### v2 boundaries

The driver checks structure, arithmetic, and consistency — it does not
judge domain semantics (e.g., whether `dose` is a design variable that
should not be tested across groups; such comparisons are reported with
their statistics and left to the reader). The normality heuristic is a
declared rule, not a proof; Jarque-Bera is reported alongside. Contract
filling is semantic-name based; a field with no recognizable tokens
stays honestly unfilled for the agent to map in Step 5. Regression
target detection relies on task phrasing/target-like names and degrades
to `NO_TARGET` otherwise. Multi-table cases analyze the largest table
in depth (others get profile/clean/describe) and disclose this. Charts
are SVG (no raster rendering); chart data is delivered for re-plotting.

## v1 (legacy plan runner) — original self-test

(Note: the v1 sample output trees `samples/out_faulty/` and
`samples/out_recovered/` were trimmed from the package in v2 to respect
the 50-file Skill-resource limit; re-running the two commands below
regenerates them byte-for-byte — verified in the v2 session: faulty plan
exits 2 at the s3 checkpoint, recovered plan exits 0.)

All outputs below are real, produced by running
`scripts/pipeline_runner.py` (Python 3, standard library only) on the
sample files in `samples/`. The sample is illustrative; it is not a
formal case result.

## Sample setup

- `samples/lab_measurements.csv` — 16 rows: `sample_id, group, dose,
  response, batch`. Two rows have a missing `response` (S03, S09); the
  `high` group contains one large value (87.9) that makes `response`
  right-skewed.
- `samples/plan_faulty.json` — a 6-step plan (load → filter → describe →
  group_agg → correlate → save) with one **planted fault**: step
  `s3_describe` references column `dose_mg`, but the dataset's column is
  `dose` (a plan/dictionary field-name mismatch).
- `samples/plan_recovered.json` — the same plan after the checkpoint
  diagnosis: only the column name is corrected (`dose_mg` → `dose`).

## Run 1 — faulty plan: the checkpoint catches the planted problem

Command:

```
python3 scripts/pipeline_runner.py --plan samples/plan_faulty.json --out samples/out_faulty
```

Real console output:

```
[s1_load] load_csv OK (3 check(s) passed, 0.002s)
[s2_filter] filter OK (2 check(s) passed, 0.001s)
CHECKPOINT FAILED at step s3_describe: column(s) ['dose_mg'] not in table; actual columns: ['sample_id', 'group', 'dose', 'response', 'batch']. Likely a field-name mismatch with the data dictionary — fix the plan/dictionary mapping, do not guess a substitute.
Partial artifacts preserved in .../samples/out_faulty/artifacts
```

Exit code: `2` (halted at checkpoint). What this demonstrates:

- Steps s1–s2 passed their checks and were checkpointed
  (`samples/out_faulty/checkpoints/s1_load.json`, `s2_filter.json`);
  their artifacts (`raw.csv`, `clean.csv`) are preserved.
- The failure is caught **at the step that needs the column**, before
  any downstream statistic is computed from a wrong field. The pipeline
  does not substitute `dose` on its own and does not continue to
  s4–s6.
- `samples/out_faulty/result.json` is an honest partial deliverable:

```json
{
  "case_id": "sample-lab-case",
  "plan_id": "lab-dose-response-FAULTY",
  "status": "partial",
  "steps_completed": ["s1_load", "s2_filter"],
  "steps_total": 6,
  "artifacts": ["clean", "raw"],
  "halted_at": "s3_describe",
  "diagnosis": "column(s) ['dose_mg'] not in table; actual columns: ['sample_id', 'group', 'dose', 'response', 'batch']. Likely a field-name mismatch with the data dictionary — fix the plan/dictionary mapping, do not guess a substitute."
}
```

(input-file hash and the s3 branch decision are also recorded in the
file; trimmed here.)

## Run 2 — recovered plan: fix the diagnosed cause, run to completion

Command:

```
python3 scripts/pipeline_runner.py --plan samples/plan_recovered.json --out samples/out_recovered
```

Real console output:

```
[s1_load] load_csv OK (3 check(s) passed, 0.001s)
[s2_filter] filter OK (2 check(s) passed, 0.0s)
[s3_describe] describe OK (2 check(s) passed, 0.001s)
[s4_agg] group_agg OK (1 check(s) passed, 0.0s)
[s5_corr] correlate OK (1 check(s) passed, 0.001s)
[s6_save] save OK (0 check(s) passed, 0.0s)
Pipeline complete: 6 steps, 6 artifacts, log at .../samples/out_recovered/run_log.json
```

Exit code: `0`. Real artifacts produced:

`samples/out_recovered/artifacts/s3_describe.json`:

```json
{
  "dose":     {"n": 14, "missing": 0, "mean": 10.0, "sd": 9.198662,
               "min": 0.0, "median": 5.0, "max": 20.0, "skewness": 0.1538},
  "response": {"n": 14, "missing": 0, "mean": 26.342857, "sd": 19.500324,
               "min": 11.8, "median": 18.9, "max": 87.9, "skewness": 2.3838}
}
```

`samples/out_recovered/artifacts/by_group.csv`:

```
group,response_count,response_mean,response_min,response_max
control,4,12.55,11.8,13.1
high,6,40.85,29.8,87.9
low,4,18.375,17.5,19.0
```

`samples/out_recovered/artifacts/s5_corr.json`:

```json
{"x": "dose", "y": "response", "n_pairs": 14, "pearson_r": 0.678202,
 "method": "Pearson product-moment on complete pairs"}
```

Branch decision recorded at s3 (from `result.json` / `run_log.json`):

```json
{"step": "s3_describe", "column": "response",
 "observation": "skewness 2.384 (|skew| > 1)",
 "decision": "report median/IQR alongside mean; consider log transform before parametric tests",
 "applied": false,
 "reason": "distribution check at describe step; transform choice needs task-level confirmation"}
```

The decision is recorded with its evidence and explicitly **not**
applied silently — the high-group mean (40.85) is pulled up by the 87.9
value, and the report layer is told to show the median alongside it.

## Independent verification of the headline numbers

The runner's numbers were recomputed with a separate, independent script
(Python `statistics` module over the raw CSV, filtering missing
responses) — not by re-running the runner:

```
clean rows 14
control 4 12.55 11.8 13.1
low 4 18.375 17.5 19.0
high 6 40.85 29.8 87.9
pearson 0.678202
response median 18.9
```

All values match the runner's artifacts exactly (group counts/means/
min/max, Pearson r = 0.678202, median 18.9). Filter accounting also
reconciles: 16 rows loaded − 2 missing responses = 14 clean rows, and
the group counts sum to 14 (4 + 4 + 6).

## What the self-test does and does not show

Shows: checkpoint gating (a mid-pipeline field mismatch halts the run
with a diagnosis instead of producing downstream numbers), partial
deliverables on failure, recovery by fixing the diagnosed cause only,
branch-decision recording from a distribution check, and numeric
correctness of the built-in ops on this sample. Does not show:
performance on the platform's fixed cases (Concrete / Iris / Wine with
SQLite inputs), chart rendering, or inferential tests beyond the
runner's built-in op set — those follow the same checkpoint contract
with task-specific step scripts, per SKILL.md Step 1.
