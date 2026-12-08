---
name: result-interpretation
description: Interpret a finished experiment's results into five checkable conclusions — result trend, anomaly points, possible causes, recheck steps, and next-experiment recommendations. A driver script computes the per-condition inventory with confidence intervals and effect sizes, flags anomalies under stated thresholds with graded severity (outliers by IQR fence + z + MAD modified z, noise-gated trend breaks, control failures checked on mean AND median, batch effects with systematic-shift detection, suspected unit factors, temporal drift, saturation, patterned missingness, summary-recompute mismatches), injects every output_contract field into result.json, and enforces a four-layer cause framework (data / experiment / statistics / mechanism) with supporting and excluding evidence plus executable discrimination tests. Conclusions are calibrated — "the result contradicts the hypothesis" is separated from "the experiment failed to test the hypothesis" by stated preconditions. Anomalies are never silently dropped; every exclusion carries a reason and a computed sensitivity. Use whenever a task asks to interpret experiment results, analyze anomalies/outliers, explain deviations from expected values, or decide what to recheck or rerun （实验结果解释/异常分析/结果判读）.
---

# Result Interpretation — 实验结果解释与异常分析 (v2)

## Why this skill exists

After a run, the researcher holds readings, curves, spectra and
device logs, but must answer four questions: what trend do the
data show, which points are truly anomalous and by how much,
what could have caused them and on what evidence, and what to
recheck or rerun next. Base agents fail this in predictable
ways: the trend paragraph restates the readings; normal scatter
is called an anomaly (or a real anomaly is averaged away);
anomalous points are attributed to the wrong sample or batch;
one mechanism is guessed with no exclusion process; and the
recheck plan reads "检查数据质量" — an instruction nobody can
execute. A fluent interpretation that cannot be traced back to
data rows, stated thresholds and a recomputable procedure is
not an experimental conclusion.

v2 moves every mechanical step into a driver script so the
deliverables cannot silently lose fields, numbers or anomalies:
the script writes a provisional artifact set first, computes
the inventory/effect sizes/anomaly register under stated
thresholds, injects the case's `output_contract` into
`result.json`, computes exclusion sensitivities, and verifies
the final set by recomputation. The agent's judgment is spent
where it belongs: extracting the design's criteria, filling
the four-layer cause worksheet with evidence, and calibrating
conclusions. A `verify` gate fails the run if any anomaly
lacks cause candidates, any major/critical anomaly lacks an
exclusion decision, or any number does not recompute.

## Runtime contract

- Inputs: `/input/case.json` (carries `case_id` and
  `output_contract`), `task.md`, plus the case materials —
  results workbooks (possibly multi-sheet), raw traces, device
  logs, the original paper or design document, and for
  computational experiments the split/estimator/seed records.
  Read the actual files; material is the only factual basis.
  Source units, method descriptions and threshold ambiguities
  are retained verbatim and flagged, never silently resolved.
- Work under `/app/work`. Deliverables go to `/app/output`,
  all six written by the driver script:
  1. `result.json` — `case_id` plus every `output_contract`
     field (filled by exact → alias → substring mapping;
     fields with no honest source are listed in
     `unfilled_contract_fields` and force `status: partial`),
     honest `status`, `self_check`, `change_log`, sources,
     uncertainties.
  2. `anomaly-register.json` — machine-readable register:
     per-condition summaries with 95% CIs, effect sizes vs
     control (Welch CI, Bonferroni interval, Hedges g),
     expectation checks (mean AND median, expected-in-CI),
     noise-gated trend analysis, every anomaly with rule,
     threshold, severity and source anchor, the stored rows
     (so any number recomputes), and the exclusions ledger
     with computed sensitivities.
  3. `anomaly-register.md` — the same register as a table.
  4. `inventory.csv` — per-condition summaries + effect sizes.
  5. `cause-worksheet.json` — per-anomaly cause candidates
     under the four-layer framework, discrimination tests,
     recheck steps and next-experiment recommendations.
  6. `interpretation-report.md` — the five required sections
     （结果趋势 / 异常点 / 可能原因 / 复核步骤 / 后续实验建议）
     plus inventory, expectation comparison, exclusions
     ledger and conclusion-calibration block, with computed
     numbers filled in by the script.
- The script never exits with zero products in case mode:
  unreadable inputs produce a field-complete `partial` set
  with the failure recorded in `self_check.problems`.
- Honest status always: what the data show, what is inferred,
  what is undetermined. Never fabricate readings, replicates,
  mechanisms, thresholds or literature values. A cause with no
  evidence in the materials is a hypothesis to test, labeled
  as such — never a finding.
- Budget: 64 model requests, 900 seconds. Spend them on the
  inventory, the cause worksheet and the discrimination
  tests, not on prose polish.

## Evidence tiers and claim strength

Every statement in the deliverables carries one of four tiers,
and **claim strength never exceeds its tier**:

1. **Direct record** — a source row, log entry or design fact
   (cite file + sheet/field/row or page).
2. **Computed statistic** — recomputable from the register
   (cite the anomaly/summary ID).
3. **Inference** — pattern-consistent reading of records and
   statistics (name the live alternatives).
4. **Speculation** — plausibility without evidence in the
   materials (label it speculation; it ranks last).

Observation vs inference is kept explicit: inventory numbers
and anomaly flags are observations under stated rules; trend
claims, causes and recommendations are inferences and must
name their evidence tier.

## The procedure (execute in order)

### Step 0 — Locate the skill and write the provisional set

```bash
SKILL_DIR=$(dirname "$(find /skills -maxdepth 3 -name analyze_results.py -path '*scripts*' | head -1)")/..
mkdir -p /app/work /app/output
python3 "$SKILL_DIR/scripts/analyze_results.py" init --case /input/case.json --out-dir /app/output
```

The provisional set (all six artifacts, honest `partial`)
now exists; every later step only improves it.

### Step 1 — Inventory the case and its evidence

Read `case.json`, `task.md` and every material file. Record,
each with its source location (file, sheet, column/field, page):

- The research question and hypothesis, and the design's
  pre-registered readout criteria (success thresholds,
  expected values, tolerances, trend expectations) **if the
  materials state them**. If none exist, say so; expectations
  formed after seeing the data are post-hoc and carry less
  weight in Step 7.
- The six design elements every conclusion must trace back
  to: 假设与变量 (hypothesis & variables), 对照组 (controls),
  设备材料 (equipment & materials, incl. batches), 时间成本
  (time/cost), 参数范围 (parameter ranges), 风险和异常
  (risks & anomaly rules fixed in the design).
- The data assets: each results file/sheet/trace set — what
  was measured, unit as stated in the source, sampling
  structure (conditions × replicates × batches × channels ×
  time points), and what is missing. For computational
  experiments, "conditions" are the declared
  splits/estimators/configurations and "replicates" the
  declared runs/seeds — never invent replicates.
- Any workbook summary numbers the materials report (means,
  medians, n per condition) — these go into the expectations
  file as `reported_summaries` so the script can recompute
  them against the raw rows.
- The `output_contract` fields, verbatim.

Ambiguities (unit conflicts, two threshold statements, a
method described two ways) are logged with both readings
preserved; interpretation proceeds under each reading where
it matters, or states which was used and why.

### Step 2 — Build the tabular results file and expectations file

Under `/app/work`, write:

- `results.csv` with header
  `condition,replicate,value,batch,channel,order,source_ref`
  (batch/channel/order/source_ref optional but include every
  dimension the materials carry). `source_ref` anchors each
  row to its source (e.g. `workbook.xlsx:Results!B12`).
  Keep values exactly as recorded — do not convert units,
  do not drop rows; missing values stay as empty cells.
  For curves/traces, extract the features the design defines
  (peak, slope, plateau, endpoint) with the extraction rule
  stated in the report, and record how many traces were
  unreadable or truncated.
- `expectations.json` from `templates/expectations.template.json`:
  metric, unit (verbatim), per-condition `expected` +
  `tolerance_pct` + `role` + `_source` for every criterion
  the design states, the declared trend order/direction,
  `saturation_value` if the instrument ceiling is stated,
  `reported_summaries` from Step 1, and thresholds. Fields
  the design does not state stay absent — absent means "no
  criterion", never zero tolerance.

Choose thresholds **before** running: defaults are
`iqr_k=1.5`, `z=3.0`, `modified_z=3.5`,
`batch_tolerance_pct=15`, `min_replicates_for_outliers=4`.
Change one only with a stated reason recorded in the report;
changing a threshold after seeing which points it flags
requires the reason plus a re-run.

### Step 3 — Run the driver

```bash
python3 "$SKILL_DIR/scripts/analyze_results.py" run \
  --case /input/case.json \
  --results /app/work/results.csv \
  --expectations /app/work/expectations.json \
  --out-dir /app/output
```

Read stderr: it lists every open problem (anomalies without
cause candidates, undecided exclusions). The register now
contains, computed under the stated thresholds:

- Per-condition summaries (n, mean, median, SD, IQR, MAD,
  CV%, mean 95% CI) and effect sizes vs the control
  condition: Welch difference with 95% CI, Bonferroni
  interval across the comparisons made, Hedges g, relative
  effect %, median difference. Effect claims cite the CI,
  never significance alone.
- Expectation checks on **mean and median both**, with
  absolute and relative deviation and whether the expected
  value lies inside the observed mean's 95% CI. A mean-only
  failure with a passing median points at outlier/batch
  contamination, not a condition-level miss — the register
  says which.
- Noise-gated trend analysis: a reversal is a `trend_break`
  only if it exceeds replicate scatter (non-overlapping IQRs
  or |delta| > 2×SE of the step difference); smaller
  reversals are recorded as `reversals_within_scatter`, and
  flat steps as plateaus. No trend claim beyond the measured
  range; extrapolation is labeled and excluded.
- Anomalies under the taxonomy below, each with ID, type,
  severity, location (condition/replicate/batch/channel/
  source anchor), magnitude, the rule and threshold that
  fired, and candidate cause layers.

### Anomaly taxonomy and severity bands

1. `outlier_point` — outside the IQR fence, |z| > 3.0, or
   |MAD modified z| > 3.5 (all three reported; the modified
   z resists the masking that hides outliers from classical
   z). Severity bands (written, fixed): **critical** if
   |modified z| > 7 or > 3 IQR beyond the fence; **major**
   if > 5 or > 1 IQR; **minor** otherwise.
2. `suspected_unit_factor` — value/median ratio within 2% of
   10/100/1000 (or reciprocal); the implied corrected value
   is reported, never silently applied.
3. `trend_break` — reversal beyond the noise gate (above).
4. `control_failure` — control outside its tolerance
   (critical: it undermines every comparison using it).
5. `expectation_deviation` — treatment condition outside
   its stated tolerance.
6. `batch_effect` — batch **median** deviating from the
   condition median beyond tolerance (median, so one bad
   point cannot manufacture a batch effect; the batch mean
   is still reported).
7. `systematic_batch_shift` — the same batch deviating in
   the same direction beyond tolerance in ≥ 2 conditions:
   favors a batch-level cause over condition-specific ones.
8. `temporal_drift` — |Spearman rho| ≥ 0.7 between run
   order/time and value within a condition (n ≥ 5).
9. `instrument_saturation` — reading at/above the stated
   ceiling; censored (≥ value), not exact.
10. `missing_condition` / `patterned_missingness` — a
    declared condition absent, or ≥ 60% of missing values
    concentrated in one condition/batch (patterned
    missingness is evidence, not a nuisance).
11. `insufficient_replicates` — n below the configured
    minimum; range only, claim strength capped.
12. `internal_inconsistency` — a reported summary that does
    not recompute from raw rows (> 0.5% relative mismatch).
13. `duplicate_row` / `replicate_id_conflict` — exact
    duplicate rows; one replicate id carrying two values.

An anomaly is a candidate for explanation, not yet an
exclusion. Exclusions are decided in Step 6.

### Step 4 — Fill the cause worksheet （可能原因）

Edit `/app/output/cause-worksheet.json` (the script wrote
the scaffold). For **every** anomaly, add candidates under
the four-layer framework; the scaffold's `candidate_layers`
hints which layers are plausible for that type:

- **data 数据层** — transcription, unit, range, duplication.
  Discriminated by recomputing from source rows, the
  unit-factor check, raw-export comparison.
- **experiment 实验层** — batch, instrument, operator,
  timing. Discriminated by batch×condition cross-tabs,
  device-log timestamps, control behavior.
- **statistics 统计层** — outlier masking, small-n, multiple
  comparisons, distribution shape. Discriminated by
  robust-vs-classical statistics and leave-one-out
  sensitivity.
- **mechanism 机制层** — genuine effect, non-monotone
  response. Discriminated by pattern consistency across
  doses/conditions and a rerun under one changed parameter.

Each candidate MUST carry: `layer`, `candidate` (one
sentence, tied to the six design elements),
`supporting_evidence` (specific rows/records/statistics),
`excluding_evidence` (what argues against it, or
"none in materials"), `evidence_strength` (direct record /
consistent pattern / computed statistic / plausibility
only). Rank candidates by evidence strength; plausibility
alone ranks last and is labeled speculation. Flag
correlation-vs-causation explicitly where the link is only
associational. A single-cause answer with no exclusion
process is a defect. If the materials contain no evidence
bearing on causes, set `no_evidence_in_materials: true` —
the honest output is then ranked untested hypotheses plus
discrimination tests, not a chosen cause.

### Step 5 — Discrimination tests, rechecks, next experiments

In the same worksheet, per anomaly:

- `discrimination_tests`: for the top candidates, tests a
  second person can execute. Each test MUST carry `action`
  (exact: recompute field X from sheet Y rows a–b; compare
  batch Z log timestamps against the run window; re-read
  trace files …), `expected_if_candidate_1`,
  `expected_if_candidate_2` (stated in advance), and
  `cost_time` where the materials support an estimate
  (else omit). A test that cannot distinguish any two
  candidates is rewritten or dropped. "Check data quality"
  and similar unexecutable phrases are forbidden.
- `recheck_steps`: executable verification actions not tied
  to a candidate pair (recomputation, log audit,
  re-extraction with a stated rule).
- `next_experiment_recommendations`: each tied to the
  anomaly ID and the evidence gap it closes — added or
  strengthened control, denser sampling around a turning
  point, narrowed/shifted parameter range, more replicates
  in the weak condition, batch randomization, warm-up reads
  — with what each change would discriminate. Stop/redirect
  advice where warranted (e.g. fix the control failure
  before any dose–response claim). Recommendations needing
  safety, ethics, equipment or expert confirmation go to
  the confirmation items, never written as settled facts.

### Step 6 — Exclusion decisions

Write `/app/work/exclusions.json`: one decision per
major/critical anomaly (minor/info optional but welcome):

```json
[{"anomaly_id": "A7", "action": "exclude", "reason": "…"},
 {"anomaly_id": "A13", "action": "keep", "reason": "…"}]
```

`exclude` removes the point from mean-based summaries;
`keep` retains it with the reason stated (batch effects and
missingness patterns are usually kept — excluding them
would hide the finding). The script computes the
sensitivity of every exclusion (condition mean/median/n
with and without the point). A conclusion that flips on a
single exclusion is reported as fragile.

### Step 7 — Rebuild and calibrate conclusions

```bash
python3 "$SKILL_DIR/scripts/analyze_results.py" run \
  --case /input/case.json \
  --results /app/work/results.csv \
  --expectations /app/work/expectations.json \
  --out-dir /app/output \
  --causes /app/output/cause-worksheet.json \
  --exclusions /app/work/exclusions.json
```

Then state the calibration verdict in the report's
conclusion block (edit `interpretation-report.md` only
through a rebuild — if you add prose, keep every number
traceable to the register):

- **Established**: follows from the inventory under the
  stated rules (e.g. "dose_3 median is 3.6% below dose_2,
  within replicate scatter").
- **Suggested**: consistent with the data, live alternatives
  named.
- **Not established**: claims the data cannot carry (no
  control, n too small, post-hoc criterion, saturation
  censoring, effect CI spanning zero) — listed explicitly.

Decisive distinction, preconditions stated in the register's
calibration block:

- **"The result contradicts the hypothesis"** requires:
  controls within tolerance, the comparison the hypothesis
  needs actually present, and the observed effect absent or
  opposite beyond the pre-registered threshold (effect CI
  excluding the threshold value).
- **"The experiment failed to test the hypothesis"** applies
  when a precondition failed: control failure, a missing
  comparison arm, patterned missingness in the decisive
  condition, saturation censoring the decisive readings, or
  an uncontrolled confound. The hypothesis is then neither
  confirmed nor refuted, and the report says so in those
  words.

Deviation-from-expectation statements are always quantified:
absolute difference, relative %, and whether the expected
value lies inside the observed 95% CI. Effect statements
always carry the effect size and its CI.

### Step 8 — Verify gate (mandatory)

```bash
python3 "$SKILL_DIR/scripts/analyze_results.py" verify \
  --out-dir /app/output --case /input/case.json
```

Exit 0 = PASS. On FAIL, fix by the repair table and re-run
Steps 7–8. Do not finish with a failing verify unless the
failure is an honest limit (e.g. an unfillable contract
field) — then `status` must be `partial` with the limit
named in `uncertainties`.

| Verify failure | Repair |
|---|---|
| `contract field … absent` | Re-run Step 7 (script injects fields); if the field has no honest source, it belongs in `unfilled_contract_fields` — check the mapping in `contract_mapping` |
| `no cause candidates` | Fill that anomaly in `cause-worksheet.json` (Step 4), or set `no_evidence_in_materials: true` with discrimination tests |
| `candidate … missing excluding_evidence` | Add the excluding evidence, or write "none in materials" |
| `no discrimination test` | Add a test separating the top two candidates (Step 5) |
| `no exclusion decision recorded` | Add the decision to `exclusions.json` (Step 6) |
| `summary recompute mismatch` | The register was hand-edited or stale — rebuild with Step 7; never hand-edit register numbers |
| `report cites unknown anomaly ids` | Fix the ID in the worksheet/report to an existing register ID |
| `status=complete but … PENDING` | Complete the pending worksheet sections, or downgrade to partial by leaving the problem open |

## Worked example (verbatim, uses the bundled sample)

The sample plants: a true dose effect, a systematic batch-C
shift (+24% in dose_1/dose_2), a unit-factor point (0.147),
a single-well outlier (210), a saturated reading (250), a
trend reversal within scatter (dose_3 median 146.5 vs dose_2
152 — must NOT be called a break), patterned missingness, a
duplicate row, a replicate-id conflict, control-block
temporal drift, and a workbook summary that does not
recompute. `sample/cause-worksheet.filled.json` and
`sample/exclusions.json` show the agent-filled inputs;
`sample/out/` holds the real outputs.

```bash
SKILL_DIR=/skills/weekly-skill   # adjust to where the skill is installed
python3 "$SKILL_DIR/scripts/analyze_results.py" run \
  --case "$SKILL_DIR/sample/case.json" \
  --results "$SKILL_DIR/sample/results.csv" \
  --expectations "$SKILL_DIR/sample/expectations.json" \
  --out-dir /tmp/ri-sample-out \
  --causes "$SKILL_DIR/sample/cause-worksheet.filled.json" \
  --exclusions "$SKILL_DIR/sample/exclusions.json"
python3 "$SKILL_DIR/scripts/analyze_results.py" verify \
  --out-dir /tmp/ri-sample-out --case "$SKILL_DIR/sample/case.json"
```

Expected: `status=partial … problems=0` (partial only
because the sample contract deliberately includes one field
with no honest source, `regulatory_filing_reference`, listed
in `unfilled_contract_fields`) and `VERIFY: PASS`. The
register flags 21 anomalies; the trend block records the
dose_2→dose_3 step as a reversal within scatter, not a
break; dose_3's effect vs control is +42.2% with 95% CI
[−0.6, 85.0] — not established at the mean level, median
difference +46.5, so the dose_3 claim is capped at
"suggested" until the batch-C rerun.

## Failure handling

- Missing control condition: conclusions capped at
  descriptive trend statements; verdict "failed to test"
  for any claim needing that control; the missing arm is
  the first recommendation.
- Unit inconsistency: never convert silently. Report units
  as stated; convert only with a factor given in the
  materials (cite it) and mark every converted number. The
  `suspected_unit_factor` flag proposes, the raw-export
  check disposes.
- Insufficient replicates (n < 4): no outlier statistics;
  range and median only; affected claims downgraded to
  "suggested" at best.
- Saturation/range clipping: readings are censored
  (≥ value); medians may survive censoring, means do not —
  the register's exclusion sensitivity shows both.
- Censored markers in source data (`<50`, `>250`): parsed at
  the bound value with a `censored:` parse note; treat them
  as censored in interpretation, not exact.
- Workbook summaries that do not recompute: flagged
  `internal_inconsistency`; recomputed values govern.
- Conflicting indicators: report both; if the design
  defines a primary endpoint it decides, otherwise present
  the conflict as unresolved with a discrimination test.
- Computational experiments: check split leakage and seed
  reuse as anomaly classes; an estimator compared on
  different splits is an invalid comparison, flagged like a
  control failure.
- Non-tabular data (traces, spectra): extract design-defined
  features into `results.csv` with the extraction rule
  stated; if features cannot be extracted, build the
  register by hand under the same taxonomy in
  `anomaly-register.json` form and state the rule per
  anomaly. A missing register is a failed deliverable; a
  hand-built one is not.
- Analyzer failure on any input: the partial artifact set
  already exists from Step 0; record the failure in the
  report and proceed by hand under the same taxonomy.

## Configuration

- `scripts/analyze_results.py` — stdlib-only Python 3.8+.
  Case mode: `init|run|verify` as above. Legacy mode
  (`results.csv expectations.json [--out] [--md]`) still
  works and emits the same register.
- CSV parsing tolerates `,`/`;`/tab delimiters, column
  aliases (condition/group/treatment, replicate/sample,
  value/reading, batch/lot, order/timestamp…), thousands
  separators, unit suffixes and censored markers; every
  parse decision is recorded in `data_quality.parse_notes`.
- Thresholds live in the expectations JSON and are echoed
  in the register's `config` so any flag is recomputable.
- No network, no third-party packages, no writes outside
  the paths the runtime contract names.

## Hard rules

- No anomaly silently dropped: every exclusion appears in
  the ledger with its reason and computed sensitivity.
- No threshold chosen or changed after seeing which points
  it flags, without a stated reason and a re-run.
- No cause asserted without supporting and excluding
  evidence; plausibility alone is labeled speculation.
- No trend break called inside replicate scatter; no trend
  claim beyond the measured range.
- No effect claim without effect size and CI; no
  "contradicts the hypothesis" verdict while a control
  failure or missing comparison arm stands.
- No fabricated readings, replicates, mechanisms,
  thresholds or literature values; source ambiguities are
  retained, not resolved by invention.
- No unexecutable recheck steps; every recheck names the
  file/field/action and the outcome expected under each
  candidate cause.
- Claim strength never exceeds its evidence tier.
- Confirmation items (safety, ethics, availability, expert)
  are never written as settled facts.

## Bundled resources

- `scripts/analyze_results.py` — driver (init/run/verify +
  legacy register mode).
- `templates/expectations.template.json` — expectations
  schema (criteria, trend, saturation, reported summaries,
  thresholds).
- `templates/interpretation-report.template.md` — report
  skeleton (the driver generates the filled report; the
  template documents the section structure).
- `sample/` — worked example: `case.json`, `results.csv`,
  `expectations.json`, agent-filled
  `cause-worksheet.filled.json` + `exclusions.json`, and
  real outputs in `sample/out/`.
- `examples/` — v1 illustrative dataset (three planted
  anomalies) with real register output; legacy-mode
  regression fixture.
- `self-test.md` — v2 ground-truth test record (planted
  truths vs detections, complete/partial paths, failure
  fallbacks, determinism, tamper detection) plus the v1
  record.
