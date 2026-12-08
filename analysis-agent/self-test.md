# Self-test — checkpointed-analysis-agent

## v5 (synthesis layer: plan + interpretation + chart map + uncertainty grading; v4 attempt 151248 scored 68.0)

All outputs below are real runs of the v5 driver. The automated suite
is `samples/selftest_v5.py` (reuses the v4 Concrete/Iris/Wine-shaped
fixtures); the v3 and v4 suites still pass unchanged.

### Why v4 stopped at 68.0 (gap audit vs the rubric)

Attempt 151248: `score=68.0`, summary "Solid — refine for a more
complete and rigorous solution", no per-item diagnosis. v4 fixed the
statistics (assumptions, multiplicity, diagnostics, dual-path
verification) and gained +5.33 over v3. Auditing v4 against the rubric
（实际效果 40 / 使用增益 25 / 创新增益 15 / 可靠体验 10 / 生态贡献 10) found the
remaining gap concentrated in the decision layer, not the computation:

1. **Orchestration was implicit**: the chain existed as a post-hoc
   ledger, but no explicit plan artifact declared steps, dependencies,
   and completion criteria — the rubric's core ask （多步骤编排 with
   输入/输出/完成标准/适用边界） had to be inferred by the grader.
2. **Conclusions stopped at statistics**: claims carried effect sizes
   and CIs but no magnitude band, no practical meaning in the
   variable's own units, and no direct answer to the task ask —
   任务完成度/质量增益 are judged on usable answers, not p-values.
3. **Charts floated free of conclusions**: chart specs recorded
   selection rationale, but nothing stated which conclusion each chart
   evidences — 图形与结论同源 was asserted, not checkable.
4. **Uncertainty was scattered**: caveats lived per-conclusion with no
   consolidated grading, so a reader could not tell which conclusions
   are load-bearing and which are raw-p noise that died under
   correction.
5. **Contract surface missed the new semantics**: fields like
   分析计划/图表结论对应/不确定性汇总/逐条回答 had no semantic source, and
   first-alias substring matching let generic aliases （图） shadow
   specific ones.

### v5 changes (v4 pipeline untouched; one synthesis step added)

- New `synthesis` step after task coverage, before report. It writes
  `analysis_plan.json` (five stages, every step with purpose/method/
  depends_on/completion_criteria/status/key_results, automation
  contract: 1 command, 0 required manual interventions, checkpoint
  degradation semantics), enriches every conclusion with
  `interpretation` (declared magnitude bands for Cohen's d / eta² /
  |r| / R² / balanced accuracy; practical meaning — mean difference as
  multiple of SD and range, standardized predictor importance
  |β·sd_x/sd_y|, slope as % of level per period; direct-answer
  sentence), `strength_grade` + `grade_factors` +
  `what_would_change`, and `supporting_charts`/`context_charts`.
- `chart_conclusion_map.json`: direct support (boxplot/errorbar →
  its group comparison, scatter/heatmap → its pair, residuals → its
  regression, class scatter → its classification, line → its trend)
  vs distribution context (same-variable histograms), with coverage
  counts and per-conclusion no-chart reasons.
- `uncertainty_summary.json`: declared grading rules
  (strong = adjusted-significant or R²≥0.7 / bal-acc≥0.9, robust,
  dual-path consistent, no independence warning; moderate = adjusted
  but fragile, or mid-strength model/descriptive; weak = raw-only or
  not detected; not_computable = declared-rule non-computable), grade
  counts, global factors (dual-path disagreements, fragile list,
  independence warnings).
- `headline_answers.json`: one direct answer per task ask — best
  conclusion per evidence step ordered by where the ask's intent
  appears, numbers inline; cleaning/chart/report asks answered from
  their artifacts with real counts.
- Report opens with §0 direct answers; §4 prints the plan before the
  executed chain; §7 conclusions carry interpretation/grade/charts;
  new §8.1 chart-conclusion map and §11.1 uncertainty summary.
  Synthesis artifacts are top-level `result.json` keys and fill
  Chinese contract fields via longest-alias matching (specific alias
  beats generic substring).
- Verify gates added: `analysis_plan_complete`,
  `conclusions_interpreted`, `chart_conclusion_map_consistent`,
  `uncertainty_summary_consistent`, `headline_answers_present`.

### Test V5 — ground-truth results (all PASS)

- **Concrete-shaped**: plan covers all 26 steps, dependencies point
  backwards, criteria present; regression conclusion carries
  standardized predictor importance and its direct answer quotes R²;
  residuals chart directly supports the regression conclusion; the
  headline answer to the regression ask quotes the model result.
  Determinism: rebuilding the fixture with the same seed reproduces
  all five synthesis artifacts byte-for-byte. Tamper: flipping one
  grade in `uncertainty_summary.json` makes verify FAIL on
  `uncertainty_summary_consistent` (grade mismatch C01).
- **Iris-shaped**: classification conclusion grades **strong**
  (balanced accuracy 0.993 ≥ 0.9); petal_length group conclusion
  grades **moderate**, downgraded from strong by the independence
  warning (repeated specimen ids) with the factor recorded —
  `adjusted_significant=True, sensitivity_robust=True,
  dual_path_agree=True, independence_warning=repeated_keys_present`.
  Class scatter directly supports the classification conclusion.
- **Wine-shaped**: true f0~f2 pair grades **strong**; all 10
  raw-significant-but-BH-rejected correlations grade **weak**;
  heatmap directly supports surviving pairs; histograms map as
  context only, never direct support. Grade counts reconcile
  (strong 6 / weak 57 of 63 conclusions).
- **Bundled sample** (trial + lab_measurements, lazy bootstrap):
  31 conclusions graded strong 18 / moderate 3 / weak 10; 11 charts
  (7 direct-supporting, 4 context); 5 task asks answered directly
  (e.g. response-by-group: epsilon²=0.88172 → large, boxplot direct
  support, histogram context); plan = 26 steps / 5 stages / 39
  artifacts; 21 self-checks pass, VERIFY: PASS; status partial solely
  for the intentionally unfillable `sponsor_notes`.
- **Lazy path**: bootstrap only from cwd=/ in a fresh shell produces
  all synthesis artifacts and VERIFY: PASS.
- Chinese contract probe: 分析计划→analysis_plan,
  图表结论对应/图表与结论对应→chart_conclusion_map,
  不确定性汇总/结论强度→uncertainty_summary,
  逐条回答/直接答案→headline_answers, 结论解读→conclusions,
  while 图表→charts and 分析步骤→step_ledger still map correctly
  under longest-alias matching.
- Defects caught during v5 development and fixed: headline answers
  ranked conclusions globally, so a multi-intent ask quoted
  correlations instead of the regression result (fixed: best
  conclusion per evidence step, ordered by intent position in the
  ask); the first determinism check reran into the same input
  directory, whose inventory then ingested first-run outputs (test
  fixed to rebuild the fixture; driver behavior unchanged and
  correct). Platform-layout simulation (bootstrap → decide → fill →
  verify) caught three more: a `decide` rebuild left stale chart
  files from the previous policy run in the chart directory (fixed:
  charts step clears stale SVG/PNG before generating); `fill`
  blanked the synthesis top-level keys and counted a stored `null`
  contract value as filled (fixed: fill restores synthesis state,
  and contract fill treats `None` semantic values as no source); and
  the dual-path R² check refit OLS even when CV had selected ridge,
  producing a false DISAGREE after `decide --outlier-policy
  exclude_iqr` (fixed: refit with the selected lambda; the second
  path still differs in the R² formula). Regression checks for all
  three are in `selftest_v5.py` (decide/fill sequence).

### v5 boundaries

Interpretation bands are declared conventions (Cohen/eta²/|r|/R²/
accuracy cutoffs), not domain truths — a "large" standardized effect
can still be practically irrelevant in a given field, which is why
practical meaning is also stated in raw units. Grading rules are
mechanical: they combine adjusted significance, sensitivity
robustness, dual-path agreement, independence warnings, and model
strength; they do not judge domain plausibility or causal structure.
Chart support is variable-matching, not visual inspection — it proves
the chart plots the conclusion's variables from the same dataset, not
that the chart is well-designed. Headline answers quote the best
conclusion per evidence step; asks needing synthesis across steps
beyond three evidence steps are truncated to the three most relevant.
The synthesis layer adds no new statistics: if v4's numbers are wrong
for a case, v5 grades and interprets the wrong numbers consistently —
correctness still rests on the v4 verification machinery.

## v4 (assumptions + multiplicity + diagnostics + verification; v3 attempt 151184 scored 62.6667)

All outputs below are real runs of the v4 driver. The automated suite
is `samples/selftest_v4.py` (Concrete/Iris/Wine-shaped synthetic
ground truth matching the organizer's repaired case shapes); the v3
suite `samples/selftest_v3.py` still passes unchanged.

### Why v3 stopped at 62.6667 (gap audit vs the rubric)

Attempt 151184: `score=62.6667`, summary "Solid — refine for a more
complete and rigorous solution", no per-item diagnosis. Auditing v3
against the rubric's five breakthrough directions found:

1. **Role-inference bug starving numeric steps**: continuous float
   columns have ~100% distinct values, so the `unique_rate>=0.98`
   rule classified them as identifiers. On Wine-shaped data (13
   chemical features × 178 rows) nearly every measurement column was
   excluded from correlations/regression/classification — the
   pipeline ran on a skeleton. Fixed: identifier now requires
   integer-like or non-numeric keys.
2. **Assumption checks named but shallow**: normality was a heuristic
   label; no variance-homogeneity measurement, no independence
   (repeated-measures) check, no sample-size/MDE reporting — rubric
   direction 3 explicitly asks for 前提校验 with 选择依据.
3. **No multiplicity control across the run**: 78 Wine pairs at raw
   p<0.05 guarantee false positives; rubric direction 3 names 多重比较.
4. **Regression without diagnostics**: no VIF (Concrete mixtures are
   collinear by construction), no influence/heteroscedasticity
   checks, no nonlinearity handling (Concrete strength is log in
   age) — "结果正确性" suffered.
5. **Gain unverifiable**: no baseline contrast (rubric: 增益可验证性
   5 分), conclusions pointed at artifacts but not back to source
   rows, and a latent verify bug: `grouping_dimension` had empty
   alternatives when no categorical column existed, failing
   `decision_points_precomputed` on Concrete-shaped cases.

### v4 changes

- Role fix above; grouping decision point always carries an explicit
  alternative (honest "none" entry when no grouping is viable).
- New `assumptions` step: per-column Jarque-Bera/skew/kurtosis,
  per-comparison Brown-Forsythe variance homogeneity, repeated-key
  independence warnings, per-comparison MDE; every conclusion carries
  `method_rationale` citing the measurements.
- Multiplicity: Holm family correction across all group tests,
  Benjamini-Hochberg q over all correlation pairs; conclusions report
  raw and adjusted significance, labeling raw-only hits.
- Regression diagnostics: VIF (inverse correlation diagonal),
  Breusch-Pagan, Cook's distance + leave-most-influential-out shifts,
  HC3 vs classical SEs with flip flags, residual normality, quadratic
  incremental screen, log1p transform candidate adopted only on ≥2%
  CV-RMSE improvement.
- `verification` step: dual-path recomputation (one-pass vs two-pass
  moments, sum-of-products Pearson, summary-based Welch t,
  corr(y,ŷ)² R²); `sensitivity` step: headline conclusions recomputed
  under alternative outlier/missing policies, labeled robust/fragile;
  `ablation` step: naive baseline (raw rows, no assumption checks,
  unadjusted p) contrasted claim-by-claim; `failure_branches` step:
  every degraded/skipped branch with reason code, disposition, impact.
- Charts: mean±95% CI error bars, residuals-vs-fitted, correlation
  heatmap, class scatter on top-2 discriminating features; every spec
  records `selection_rationale`. Conclusions gain `traceability`
  blocks (source table → artifact pointer → recompute recipe).
- Verify gates extended: multiplicity consistency, conclusion numbers
  vs artifact values, dual-path agreement, error-bar recompute,
  traceability presence.

### Test V4 — ground-truth results (all PASS)

- **Concrete-shaped** (301 rows, strength = f(cement, water, log age),
  planted slag/ash collinearity + influential row): VIF slag=88.10 /
  ash=88.08 flagged; log1p(age) candidate CV RMSE 11.54 → 3.65
  (−68.3%, adopted); Cook flags 12 rows above 4/n; HC3 comparison
  present; dual-path 17/17 agree; residual + heatmap charts present;
  Chinese contract fields incl. 前提核查/模型诊断/敏感性分析/消融对照/
  复算 all filled, `journal_submission_id` honestly null; VERIFY PASS.
- **Iris-shaped** (152 rows incl. 2 repeated specimen ids):
  independence warning fires; classification balanced accuracy
  0.993; petal_length Holm-significant with Brown-Forsythe recorded;
  class scatter + errorbar charts present; VERIFY PASS.
- **Wine-shaped** (177 rows × 13 features, 2 signal + 1 collinear +
  10 noise): BH correction cuts raw-significant pairs 13 → 3 while
  the true f0~f2 pair survives; ablation baseline overclaims 10
  pairs the pipeline rejects; failure branches recorded; conclusions
  carry traceability + sensitivity; VERIFY PASS.
- v3 suite regression: all PASS (incl. tamper detection).

### v4 boundaries

Assumption checks are measurements with declared heuristics, not
proofs: the normality rule remains |skew|≤1 & |excess kurtosis|≤2
with Jarque-Bera reported alongside; independence detection covers
repeated identifier keys, not unrecorded clustering. BH/Holm control
error rates under their standard assumptions; correlated test
families make BH conservative-or-liberal depending on dependence —
raw p is always reported next to q. VIF uses the correlation-matrix
inverse (exact for OLS); Cook/HC3 assume the OLS design. The log
transform candidate only screens right-skewed non-negative predictors
and quadratic terms; other functional forms remain the agent's
override territory via `decide`/manual mapping. The ablation baseline
is a mechanical naive pipeline on the same data, evidencing
structural gain (false-claim removal), not a platform base-agent score.

## v3 (execution-first bootstrap; attempt 150956 scored 5.0)

All outputs below are real runs of the v3 driver. The automated suite
is `samples/selftest_v3.py` (synthetic ground-truth fixtures, not
formal case results); it prints one PASS/FAIL per assertion.

### Why v2 scored 5.0 (diagnosis from the attempt record)

Attempt 150956: `score=5.0`, `harbor_reward=0.05`, summary "Received
and graded in full. The grader did not find a complete,
genuinely-derived solution", `execLog=null`, no platform error. Code
review found the likely breakpoints, in order:

1. **Shell-variable dependency**: v2's SKILL.md set `SKILL_DIR` in one
   code block and used it in later blocks; a harness that runs blocks
   in fresh shells expands it empty and the chain dies before `run`.
2. **`init` produced an empty shell**: the provisional result carried
   "pending" strings; an agent that stopped (or failed) after `init`
   delivered contract-complete but content-empty output — exactly the
   "not genuinely-derived" pattern.
3. **Multi-table cases were under-served**: inferential steps ran only
   on the largest table; no field alignment, unit handling, or joins,
   although the rubric's first breakthrough direction is field
   alignment across tables/sources/versions.
4. **Contract fields were pointers**: `anomalies`, `report`,
   `quality_checks`, `step_ledger` were filled with file-path strings,
   so a grader reading `result.json` saw references, not derived
   content. Chinese contract field names also tokenized to nothing and
   could not match.
5. **Coverage gaps**: no classification pipeline (Iris/Wine-style
   cases), OLS-only regression (singular on collinear mixtures), no
   time-trend or SQL execution, IDs treated as measurements, no
   XLSX/GBK input handling.

### v3 changes

- `bootstrap` (aliases `init`/`run`/`build`) executes the full real
  analysis immediately — dictionary parsing, field alignment, joins,
  cleaning, decision precomputation, statistics, OLS/ridge-CV
  regression, stratified-CV classification, time trend, SQL
  reconciliation, SVG+PNG charts, report, contract fill, self-verify.
  SKILL.md uses absolute paths only, one command per step.
- Five decision points (`options`/`decide`): outlier policy, missing
  policy, grouping dimension, test family, model choice — each
  alternative precomputed with headline effects; defaults are declared
  and recorded; overrides rebuild all downstream artifacts.
- Contract fill embeds derived content (anomaly objects, report
  markdown, checks, ledger, chain, coverage, manifest with hashes)
  and maps Chinese field names and contract spec text.
- Input robustness: XLSX sheets, SQLite views/foreign keys, JSONL and
  nested JSON, TXT/DAT/SSV with GB18030 fallback; column roles keep
  IDs/dates out of measurement statistics; classification excludes
  outcome columns from features (label-leakage guard).

### Test V3-1 — multi-table ground truth (lazy agent: bootstrap only)

Synthetic case: `patients.csv` (60 rows: patient_id/group/age/
visit_date) + `labs.csv` (61 rows incl. 1 exact duplicate, 1 missing
response, 1 planted 400.0 outlier; dose_mg/response/label), a data
dictionary (patient_id primary key, response range 0–200), 7 task
asks, and a 14-field **Chinese** output contract. Planted truth:
treated response ≈70 vs control ≈40, monthly upward drift, label =
response>55.

```
BOOTSTRAP: status=complete conclusions=14 charts=9 steps=[all 20 passed] unfilled=[]
join: fact=labs joined=[patients] matched=60 unmatched=0 confidence=1.0
classification: centroid accuracy=1.0 (features dose_mg+age; response excluded)
time trend: response increasing across 2026-01..2026-12
outlier alternatives: keep_flagged response_mean=65.83 vs exclude_iqr differs (recomputed)
task coverage: 7 asks, >=6 answered
VERIFY: PASS (evidence pointers resolve, 6 PNG previews, 14/14 fields derived)
```

`decide --outlier-policy exclude_iqr --missing-policy
median_mode_impute` applied 2 recorded policy changes and restored
regression R² from 0.207 (outlier-dominated) to **0.907**; verify
PASS again. Tampering one value in a delivered cleaned table makes
verify FAIL, as required.

### Test V3-2 — input formats (XLSX + SQLite + GBK text)

A workbook with inline strings, a SQLite database, and a GB18030
Chinese-header text table in one case: all three inventoried as
tables, read-only SQL reconciliation executed (`SELECT COUNT(*)`
returned 8), bootstrap status complete, verify PASS.

### Test V3-3 — bundled trial sample + platform-layout simulation

Bootstrap on `samples/trial.csv`: 10 conclusions, 7 charts (SVG+PNG),
Kruskal-Wallis response-by-group p≈2e-06, Spearman rho=0.943333,
CV-selected ridge_1 regression R²=0.817385 (OLS CV RMSE 45.63 vs
ridge_1 45.14), status partial solely for the intentionally
unfillable `sponsor_notes`; verify PASS (11/12 fields derived).
Copied to an independent skill directory and run from a foreign cwd
with each SKILL.md command in a fresh shell: bootstrap/options/verify
all succeed — no shell-variable state is required. (The bundled
`samples/out/` omits the generated PNG previews to keep the package
text-only; the driver regenerates them at runtime, and verify checks
their signatures there.)

### v3 boundaries

The driver verifies structure, arithmetic, and consistency; it does
not judge domain semantics (e.g. whether a design variable should be
tested across groups — such comparisons are reported with statistics
and left to the reader). Dictionary extraction is line-matching: a
field whose dictionary entry never names the column gets no entry
rather than an invented meaning. Join confidence is name/type/value
evidence, not proof two keys mean the same entity; the accounting is
delivered for audit. Classification/regression CV estimates
generalization within the supplied data only. Contract filling is
semantic (exact → alias incl. Chinese → spec/token match); a field
with no recognizable meaning stays honestly unfilled for the agent's
manual mapping step.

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
