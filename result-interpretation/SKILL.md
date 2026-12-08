---
name: result-interpretation
description: Interpret a finished experiment's results into five checkable conclusions — result trend, anomaly points, possible causes, recheck steps, and next-experiment recommendations. Builds a per-condition result inventory from the actual data, compares it against the design's pre-registered criteria with quantified deviations, flags anomalies under stated thresholds (outlier points, trend breaks, control failures, batch effects, instrument saturation) bound to sample/batch/channel/time, ranks candidate causes by evidence with supporting and excluding evidence, writes cause-discrimination tests a second person can execute, and calibrates conclusions — distinguishing "the result contradicts the hypothesis" from "the experiment failed to test the hypothesis". Anomalies are never silently dropped; every excluded point is listed with its reason. Use whenever a task asks to interpret experiment results, analyze anomalies/outliers, explain deviations from expected values, or decide what to recheck or rerun （实验结果解释/异常分析/结果判读）.
---

# Result Interpretation — 实验结果解释与异常分析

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

This skill forces the interpretation to be built the way a
reviewer checks it: inventory first (what was actually measured,
per condition, with numbers), expectations compared against
criteria fixed before the run, anomalies flagged under stated
rules and bound to sample/batch/channel/time, causes ranked by
evidence with the excluding evidence shown, discrimination
tests that would actually separate the causes, and conclusions
calibrated to what the data do and do not establish.

## Runtime contract

- Inputs: `/input/case.json` and `task.md`, plus the case
  materials — results workbooks (possibly multi-sheet), raw
  traces, device logs, the original paper or design document,
  and for computational experiments the split/estimator/seed
  records. Read the actual files; material is the only factual
  basis. Source units, method descriptions and threshold
  ambiguities are retained verbatim and flagged, never
  silently resolved.
- Work under `/app/work`. Deliverables go to `/app/output`:
  - `result.json` — `case_id` plus every field named in the
    case's `output_contract`, copied field-for-field, with
    honest `status`, sources with locations, uncertainties and
    change records.
  - The interpretation report artifact (Markdown): the five
    required sections — 结果趋势 / 异常点 / 可能原因 /
    复核步骤 / 后续实验建议 — plus the result inventory, the
    expectation-comparison table, the exclusions ledger and
    the conclusion-calibration block.
  - The anomaly register (`anomaly-register.json`): the
    machine-readable output of `scripts/analyze_results.py`
    (or an equivalent hand-built register when the data are
    not tabular), with the `exclusions` array filled in.
- Save a provisional `result.json` early (honest `status`,
  inventory filled, interpretation marked pending), then
  improve it. A partial result must name its limits.
- Honest status always: what the data show, what is inferred,
  what is undetermined. Never fabricate readings, replicates,
  mechanisms, thresholds or literature values. A cause with no
  evidence in the materials is a hypothesis to test, labeled
  as such — never a finding.
- Budget: 64 model requests, 900 seconds. Spend them on the
  inventory, the anomaly work and the discrimination tests,
  not on prose polish.

## The procedure

### Step 1 — Inventory the case and its evidence

Read `case.json`, `task.md` and every material file. Record,
each with its source location (file, sheet, column/field, page):

- The research question and hypothesis the experiment was
  meant to test, and the design's pre-registered readout
  criteria (success thresholds, expected values, tolerances,
  trend expectations) **if the materials state them**. If no
  pre-registered criteria exist, say so explicitly; any
  expectation formed after seeing the data is labeled
  post-hoc and carries less weight in Step 8.
- The six design elements the conclusions must trace back to:
  假设与变量 (hypothesis & variables), 对照组 (controls),
  设备材料 (equipment & materials, incl. batches), 时间成本
  (time/cost constraints), 参数范围 (parameter ranges),
  风险和异常 (risks & anomaly rules fixed in the design).
- The data assets: each results file/sheet/trace set — what
  was measured, in what unit as stated in the source, at what
  sampling structure (conditions × replicates × batches ×
  channels × time points), and what is missing. For
  computational experiments, "conditions" are the declared
  splits/estimators/configurations and "replicates" are the
  declared runs/seeds — never invent replicates the materials
  do not contain.
- The `output_contract` fields, verbatim.

Ambiguities (unit conflicts between sheets, two different
threshold statements, a method described two ways) are logged
as ambiguities with both readings preserved. Interpretation
proceeds under each reading where it matters, or states which
reading was used and why.

### Step 2 — Result inventory: what was actually measured

Before any interpretation, build the inventory table:

- Per condition (and per batch/channel/time point where the
  structure exists): n, mean, median, SD, min–max, IQR, CV% —
  computed from the data, not copied from a summary sheet
  unless the raw data are absent (then say the summary is
  unverifiable against raw rows).
- For curves/traces: the extracted features the design
  defines (peak, slope, plateau, endpoint) with the extraction
  rule stated; the number of traces per condition and how
  many were unreadable or truncated.
- Data-quality ledger: missing values (located by row/sheet),
  non-numeric entries, readings at or above instrument
  saturation, unit inconsistencies, duplicated rows,
  conditions declared in the design but absent from the data.
  Nothing is dropped at this stage; everything is listed.

The inventory is the factual floor of the whole report: every
later number must be recomputable from it.

### Step 3 — Expectation comparison

Compare the inventory against the design's criteria, one row
per criterion:

- criterion (source location) → observed value → deviation
  quantified in absolute and relative terms → verdict
  (within tolerance / outside tolerance / criterion not
  applicable because its precondition failed).
- Control checks are separated from treatment expectations:
  a control outside its tolerance is a validity problem for
  the whole run, not one more deviation.
- Where the design gave a directional or monotone expectation
  (dose–response, time course), state the expected shape and
  compare condition medians (medians, not means, when outliers
  are in play) against it.

### Step 4 — Trend interpretation （结果趋势）

State the trend as a checkable claim, not a restatement:

- Direction, turning points, plateau regions and deviation
  amplitudes, each tied to the interval and the reference
  (which control, which baseline) it was computed against.
- The fitting or smoothing method, if any, with its
  parameters; if no fit is justified (too few points,
  non-monotone noise), say the trend is described by condition
  medians only.
- Amplitude in the source unit and relative to control;
  uncertainty from replicate scatter (SD or IQR), never from
  an invented error model.
- No trend claim beyond the measured range: extrapolation is
  labeled extrapolation and excluded from conclusions.

### Step 5 — Anomaly detection and taxonomy （异常点）

Run `scripts/analyze_results.py` on the tabular form of the
results (build the CSV from the materials under `/app/work`,
keeping a mapping back to source rows). For non-tabular data
(traces, spectra), apply the same taxonomy by the stated
rules and record the rule per anomaly. Thresholds are chosen
and written down **before** looking at which points they flag;
changing a threshold after seeing the flags requires a stated
reason and re-running.

Taxonomy — every anomaly gets: ID, type, location (sample /
batch / channel / well / time point / trace), magnitude,
the rule and threshold that flagged it, and severity:

1. `outlier_point` — a replicate outside its condition's IQR
   fence (default k=1.5) or beyond the z threshold (default
   3.0). Report both statistics; note masking (an extreme
   point inflates SD and can hide under z while the IQR fence
   still catches it).
2. `trend_break` — a reversal against the declared monotone
   trend on condition medians, with the delta quantified.
3. `control_failure` — a control condition outside its
   pre-registered tolerance. Severity critical: it undermines
   every comparison that uses that control.
4. `expectation_deviation` — a treatment condition outside
   its stated expectation tolerance.
5. `batch_effect` — a batch/channel mean deviating from its
   condition median beyond the configured tolerance.
6. `instrument_saturation` — readings at/above the stated
   saturation or range limit; the true value is unknown
   (≥ reading), so the point is censored, not exact.
7. `missing_condition` / patterned missingness — a declared
   condition absent, or missing values concentrated in one
   batch/channel/time window (patterned missingness is itself
   evidence, not a nuisance).
8. `insufficient_replicates` — n below the configured minimum
   for outlier statistics; report range only and cap the
   strength of any claim about that condition.
9. `internal_inconsistency` — two indicators that should move
   together (per the design or the paper) moving apart, or a
   workbook summary that does not recompute from its raw rows.

An anomaly is a candidate for explanation, not yet an
exclusion. Exclusion decisions happen in Step 8 and are
recorded in the exclusions ledger with reasons.

### Step 6 — Candidate causes, ranked by evidence （可能原因）

For each anomaly (or anomaly cluster sharing a location
pattern), build a candidate-cause list. Each candidate gets:

- the mechanism or failure mode in one sentence, tied to the
  six design elements (variable setting, control setup,
  equipment/material batch, timing, parameter range, known
  risk);
- supporting evidence: the specific data rows, log entries,
  batch records or design facts that point to it;
- excluding evidence: what in the materials argues against
  it, or what it fails to explain;
- a correlation-vs-causation flag where the link is
  associational only;
- rank by evidence strength (direct record > consistent
  pattern > plausibility alone). Plausibility without
  evidence ranks last and is labeled speculation.

A single-cause answer with no exclusion process is a defect.
If the materials contain no evidence bearing on causes, the
honest output is a ranked list of untested hypotheses plus
the discrimination tests of Step 7 — not a chosen cause.

### Step 7 — Cause-discrimination tests and recheck steps （复核步骤）

For the top candidate causes, write tests that would actually
separate them. Each test is executable by a second person:

- the exact action (recompute field X from sheet Y rows a–b;
  compare batch Z's log timestamps against the run window;
  re-read trace files …; add a parallel replicate under
  condition C);
- the expected outcome under each candidate cause, stated
  in advance (if cause 1, the check shows …; if cause 2, …);
- cost/time where the materials support an estimate, else
  `to-be-determined`;
- which anomaly IDs the test resolves.

"Check data quality", "verify the experiment" and similar
unexecutable phrases are forbidden. A recheck that cannot
distinguish any two causes is rewritten or dropped.

### Step 8 — Conclusion calibration

Separate three grades of statement:

- **Established**: follows from the inventory under the
  stated rules (e.g., "dose_3 median is 7.3% below dose_2").
- **Suggested**: consistent with the data but with live
  alternatives (name them).
- **Not established**: claims the data cannot carry (no
  control, n too small, criterion post-hoc, saturation
  censoring) — listed explicitly so nobody upgrades them
  later.

Apply the decisive distinction:

- **"The result contradicts the hypothesis"** requires:
  controls within tolerance, the comparison the hypothesis
  needs actually present, and the observed effect absent or
  opposite beyond the pre-registered threshold.
- **"The experiment failed to test the hypothesis"** applies
  when a precondition failed: control failure, a missing
  comparison arm, patterned missingness in the decisive
  condition, saturation censoring the decisive readings, or
  an uncontrolled confound the design was meant to exclude.
  In this case the hypothesis is neither confirmed nor
  refuted, and the report says so in those words.

Exclusions ledger: every point excluded from any summary or
conclusion is listed with ID, reason, the rule applied, and
the sensitivity of the affected conclusion (does the verdict
change with the point included?). Conclusions that flip on a
single exclusion are reported as fragile.

### Step 9 — Next-experiment recommendations （后续实验建议）

Each recommendation is tied to anomaly IDs and to the
evidence gap it closes:

- rechecks that need no new run (recomputation, log audit,
  re-extraction with a stated rule);
- reruns with one named change each: added/strengthened
  control, denser sampling around a turning point, narrowed
  or shifted parameter range, more replicates in the weak
  condition, batch randomization — with what each change
  would discriminate;
- stop/redirect advice where the evidence warrants it (e.g.,
  fix the control failure before any dose–response claim).

Recommendations requiring safety, ethics, equipment or expert
confirmation are listed as confirmation items, never written
as settled executable facts.

### Step 10 — Validate, then write outputs

1. Recompute every number in the report from the register and
   inventory; a number that does not recompute is corrected
   or removed.
2. Check the five sections are present and separable （结果
   趋势 / 异常点 / 可能原因 / 复核步骤 / 后续实验建议）,
   every anomaly ID cited in causes/rechecks/next steps
   exists in the register, every exclusion has a reason, and
   the calibration block states the contradicts-vs-failed-to-
   test verdict with its preconditions.
3. Write the report artifact from
   `templates/interpretation-report.template.md`.
4. Write `/app/output/result.json`: `case_id`, all
   `output_contract` fields, `status`, sources with
   locations, uncertainties, the exclusions ledger and the
   change record. The three content blocks the topic requires
   must be present and separable: 实验方案 (the design as
   executed: hypothesis, variables, controls, parameters and
   readout criteria the interpretation relied on), 依据与风险
   (basis for each judgment; anomaly register summary and
   risk/validity assessment), 确认项 (safety, ethics,
   equipment availability and expert confirmations the
   recommendations depend on).

## Templates

- `templates/expectations.template.json` — the expectations
  file the analyzer consumes: metric/unit, per-condition
  expected values with tolerances and roles, declared trend,
  saturation value, thresholds. Fill it from the design's
  pre-registered criteria; fields the design does not state
  stay absent (absent ≠ zero tolerance).
- `templates/interpretation-report.template.md` — the report
  skeleton: inventory, expectation comparison, the five
  sections, exclusions ledger, calibration block,
  confirmation items.
- `examples/synthetic-results.csv` +
  `examples/synthetic-expectations.json` — a runnable
  illustrative dataset with three planted anomalies (one
  outlier, one failed control, one trend break);
  `examples/synthetic-register.json` is the real analyzer
  output on it. Illustrative only — not a formal case answer.

## Failure handling

- Missing control condition: conclusions are capped at
  descriptive trend statements; the contradicts-vs-failed
  verdict is "failed to test" for any claim needing that
  control, and the missing arm becomes the first
  recommendation.
- Unit inconsistency: do not convert silently. Report both
  units as stated, convert only with a factor given in the
  materials (cite it), and mark every converted number.
- Insufficient replicates (n < 4 by default): no outlier
  statistics; report range and median, flag
  `insufficient_replicates`, and downgrade affected claims
  to "suggested" at best.
- Saturation/range clipping: treat readings as censored
  (≥ value); medians may survive censoring, means do not —
  say which summaries are invalid.
- Workbook summaries that do not recompute from raw rows:
  flag `internal_inconsistency`, use the recomputed values,
  and list the discrepancy with locations.
- Conflicting indicators: report both, check whether the
  design defines a primary endpoint (it decides), otherwise
  present the conflict as unresolved with a discrimination
  test.
- Computational experiments: check split leakage and seed
  reuse as anomaly classes; an estimator compared on
  different splits is an invalid comparison, flagged like a
  control failure.
- Analyzer cannot run (non-tabular data): build the register
  by hand under the same taxonomy and schema, stating the
  rule applied per anomaly. A missing register is a failed
  deliverable; a hand-built one is not.

## Configuration

- `scripts/analyze_results.py` — stdlib-only Python 3.8+.
  Usage: `python3 scripts/analyze_results.py <results.csv>
  <expectations.json> [--out register.json] [--md register.md]`.
  Exit 0 = ran (anomalies may exist); exit 2 = unreadable
  input. Prints a one-line summary to stderr. CSV requires
  `condition,replicate,value`; optional `batch` enables batch
  checks, optional `unit` enables the unit-match check.
- Thresholds live in the expectations JSON (`iqr_k` default
  1.5, `z` default 3.0, `batch_tolerance_pct` default 15,
  `min_replicates_for_outliers` default 4) and are echoed in
  the register's `config` so any flag is recomputable.
- No network, no third-party packages, no writes outside the
  paths the runtime contract names.

## Hard rules

- No anomaly silently dropped: every excluded point appears
  in the exclusions ledger with its reason and the
  sensitivity of the affected conclusion.
- No threshold chosen or changed after seeing which points
  it flags, without a stated reason and a re-run.
- No cause asserted without supporting and excluding
  evidence; plausibility alone is labeled speculation.
- No "contradicts the hypothesis" verdict while a control
  failure or missing comparison arm stands — that is
  "failed to test the hypothesis".
- No fabricated readings, replicates, mechanisms, thresholds
  or literature values; source ambiguities are retained, not
  resolved by invention.
- No unexecutable recheck steps; every recheck names the
  file/field/action and the outcome expected under each
  candidate cause.
- Confirmation items (safety, ethics, availability, expert)
  are never written as settled facts.

## Bundled resources

- `scripts/analyze_results.py` — anomaly-register analyzer
  (see Configuration).
- `templates/expectations.template.json` — expectations
  schema for the analyzer.
- `templates/interpretation-report.template.md` — report
  skeleton with the five sections and calibration block.
- `examples/synthetic-results.csv`,
  `examples/synthetic-expectations.json`,
  `examples/synthetic-register.json`,
  `examples/synthetic-register.md` — illustrative runnable
  example with planted anomalies and real analyzer output.
- `self-test.md` — worked interpretation of the synthetic
  example with real outputs, plus clean-data and edge-case
  checks proving the analyzer neither over-flags nor
  silently drops rows.
