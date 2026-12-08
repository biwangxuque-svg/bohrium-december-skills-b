# Self-test — result-interpretation

## v2 (current): driver script, contract injection, ground-truth test

All outputs below are real runs of `scripts/analyze_results.py` v2
(stdlib only). The sample dataset is illustrative, not a formal case
answer; every planted truth is disclosed so detections can be checked
against it.

### V2-1. Ground-truth sample: planted truths vs detections

`sample/results.csv`: 4 conditions (control, dose_1–3) × batches
A/B/C, run-order column, source anchors per row.
`sample/expectations.json`: control 100±10%, dose_2 150±10%,
monotone increasing trend, saturation 250, reported summaries
(control mean 100.0 — correct; dose_1 mean 135.0 — planted wrong).

Planted truths and what the driver reported (21 anomalies, 6 critical):

| Planted truth | Detection |
|---|---|
| True dose effect (dose_1 ≈ +20% median) | effect vs control: diff 28.5, 95% CI [17.6, 39.4], Hedges g 2.47, median diff 20.5 |
| Batch C +24% shift in dose_1 and dose_2 only | A13/A14 `batch_effect`, A15 `systematic_batch_shift` (same-sign in 2 conditions); the six batch-C points also flag as outliers (A2–A6, A8) and are attributed to the batch in the cause worksheet |
| Single-well outlier dose_2 r6 = 210 | A7 `outlier_point` critical (modified z 9.78) |
| Unit-factor point dose_3 r3 = 0.147 | A9 `outlier_point` critical + A10 `suspected_unit_factor` (ratio 0.001007, implied corrected 147.0) |
| Saturated reading dose_3 r8 = 250 | A11 `outlier_point` critical + A12 `instrument_saturation` (censored) |
| Trend reversal dose_2→dose_3 inside scatter (medians 152→146.5, IQRs overlap) | recorded as `reversals_within_scatter` (delta −5.5, SE 20.5) — **not** called a break |
| Control-block temporal drift 96→104 over run order | A1 `temporal_drift` (Spearman rho = 1.0); control still passes its criterion (mean 100.0) |
| Patterned missingness (3 of 4 missing in dose_3 batch C) | A18/A19 `patterned_missingness` (condition and batch dimensions) |
| Exact duplicate row (dose_1 r2 twice) | A16 `duplicate_row` |
| Replicate-id conflict (dose_3 r5 = 144 and 147) | A17 `replicate_id_conflict` |
| Workbook summary wrong (dose_1 reported 135 vs recomputed 128.5) | A21 `internal_inconsistency`; control's correct 100.0 does not flag |
| Dose_2 mean inflated by A7 + batch C | A20 `expectation_deviation`: mean dev +12.89% (fail) vs median dev +1.33% (pass), expected value outside the mean's 95% CI — flagged as mean-only |

No planted truth was missed; no clean condition was flagged
(control: only the planted drift A1). One honest nuance: batch-C
points carry both outlier and batch flags — the register reports
both, and the cause worksheet attributes them to the batch
(excluding evidence: control batch C normal, ratio 1.24 is not a
unit factor). Dose_3's effect vs control is +42.2% with 95% CI
[−0.6, 85.0]: the mean-level effect is **not established** (CI
spans zero), median difference +46.5 — the calibration block caps
the dose_3 claim at "suggested" until the batch-C rerun. That is
the intended behavior, not a miss.

### V2-2. Full chain: init → run → fill → rebuild → verify

```
python3 scripts/analyze_results.py run --case sample/case.json \
  --results sample/results.csv --expectations sample/expectations.json \
  --out-dir sample/out \
  --causes sample/cause-worksheet.filled.json \
  --exclusions sample/exclusions.json
# stderr: status=partial anomalies=21 critical=6 contract_filled=14/15 problems=0
python3 scripts/analyze_results.py verify --out-dir sample/out --case sample/case.json
# VERIFY: PASS
```

`status=partial` for exactly one honest reason: the sample contract
deliberately includes `regulatory_filing_reference`, a field with no
honest source in the materials; it is listed in
`unfilled_contract_fields`, never fabricated. With that field
removed from the contract, the same run yields `status=complete`,
`contract_filled=14/14`, `VERIFY: PASS`, and zero PENDING markers
in the report. Exclusion sensitivities are computed by the script,
e.g. A7: dose_2 mean 169.33→164.25, median 152.0→151.5 (n 9→8);
A9: dose_3 mean 142.21→158.0, median 146.5→147.0.

Before the worksheet is filled, the same run reports 40 open
problems (21 anomalies without candidates + 19 undecided
major/critical exclusions) and `verify` fails with each problem
named — the gate cannot be passed by prose alone.

### V2-3. Platform-layout simulation

The package was copied to an independent skill directory and the
worked-example commands from SKILL.md were run verbatim against
it: `problems=0`, `VERIFY: PASS`. (The only byte difference vs
the bundled `sample/out/` is the worksheet path recorded in
`change_log`.)

### V2-4. Legacy regression, clean data, parser tolerance

- v1 synthetic (`examples/`): still exactly 3 anomalies —
  A1 outlier (now severity **critical** under the written bands:
  modified z 26.8), A2 control_failure critical, A3 trend_break
  (IQRs do not overlap, so the noise gate passes it). Effect
  sizes now reported (dose_2 diff 81.5, 95% CI [55.7, 107.3]).
- Clean monotone data: `anomalies=0`, no breaks, no plateaus —
  the noise gate does not manufacture findings.
- Messy CSV (semicolon delimiter, `group/sample/reading/lot`
  aliases, `1,020 RFU`, `1.01e3`, `<50`, `n.d.`): all rows parsed
  with notes recorded (`unit_suffix:RFU;thousands_separator`,
  `censored:below_limit`); `n.d.` listed as missing with its row
  anchor; the censored 50 flags as an outlier and drives a
  mean-only control failure (median 995 passes) — visible, not
  silently absorbed.

### V2-5. Failure fallbacks, determinism, tamper detection

- Missing results CSV → exit 0, full six-artifact set written,
  `status=partial`, problem recorded ("cannot read results CSV");
  declared conditions flag `missing_condition`.
- Garbage CSV + missing expectations file → exit 0, full set,
  both failures recorded with the exact column/alias diagnostic.
- Determinism: identical re-run produces byte-identical
  `result.json` and `anomaly-register.json`.
- Tamper: editing one stored summary (dose_2 mean → 999) makes
  `verify` fail with `summary recompute mismatch dose_2.mean:
  stored 999.0 vs recomputed 169.3333`, exit 1.

### V2-6. Honest boundaries

- The driver verifies structure, arithmetic and consistency; it
  cannot judge whether a cause candidate is semantically right —
  that remains the interpreting agent's work, constrained by the
  worksheet's required supporting/excluding evidence fields.
- Effect CIs are Welch/t-based on condition means; with heavy
  skew or n < 4 they are optimistic — the register also reports
  median differences, and claim strength is capped accordingly.
- Trend noise gate uses IQR overlap or 2×SE; borderline steps
  near the gate are reported with both statistics so a reviewer
  can disagree with the gate, not with hidden arithmetic.
- Temporal drift uses Spearman rho on the order column as given;
  if run order is confounded with condition by design, the flag
  is a confounding warning, not proof of drift.
- Contract filling maps by field-name semantics
  (exact → alias → substring); a field whose name shares no token
  with any computed block is honestly left unfilled (partial).
- Batch-effect detection uses batch medians; a batch with n=2
  and one bad point can still mislead — batch n is reported in
  every flag.

## v1 record (superseded by v2 above)

All outputs below are real runs of `scripts/analyze_results.py`
(stdlib only). The synthetic dataset is illustrative: it is not a
formal case answer, and its planted anomalies are disclosed here so
the reader can verify the analyzer catches exactly what was planted —
no more, no less.

## 1. Synthetic dataset with three planted anomalies

`examples/synthetic-results.csv`: 4 conditions × 6 replicates
(fluorescence, RFU), batches A (r1–r3) and B (r4–r6).
`examples/synthetic-expectations.json`: control expected 100 RFU
±10%, declared monotone increasing trend
control → dose_1 → dose_2 → dose_3, thresholds iqr_k=1.5, z=3.0.

Planted anomalies:

1. **Outlier point** — dose_2 r6 = 210 (condition otherwise 148–152).
2. **Failed control** — control values 76–81 (mean 78.5 vs expected 100).
3. **Trend break** — dose_3 sits at 137–142, below dose_2's ~150.

Command:

```
python3 scripts/analyze_results.py examples/synthetic-results.csv \
  examples/synthetic-expectations.json \
  --out examples/synthetic-register.json --md examples/synthetic-register.md
```

Real output (stderr summary + register excerpts):

```
anomalies=3 critical=1 conditions=4 rows_used=24/24
```

```json
"control_checks": [
  {"condition": "control", "role": "control", "expected": 100.0,
   "tolerance_pct": 10.0, "observed_mean": 78.5,
   "deviation_pct": -21.5, "status": "fail"}
],
"trend": {
  "medians": {"control": 78.5, "dose_1": 119.5, "dose_2": 150.5, "dose_3": 139.5},
  "breaks": [{"from": "dose_2", "to": "dose_3", "median_from": 150.5,
              "median_to": 139.5, "delta": -11.0, "delta_pct": -7.31}]
},
"anomalies": [
  {"id": "A1", "type": "outlier_point", "severity": "major",
   "condition": "dose_2", "replicate": "r6", "value": 210.0,
   "rule": "outside IQR fence [145.5, 155.5] (k=1.5)",
   "evidence": "value 210.0 vs condition median 150.5, IQR 2.5, n=6",
   "z": 2.038, "csv_row": 19, "batch": "B"},
  {"id": "A2", "type": "control_failure", "severity": "critical",
   "condition": "control",
   "rule": "|deviation| > tolerance_pct=10.0%",
   "evidence": "observed mean 78.5 vs expected 100.0: deviation -21.5% exceeds tolerance ±10.0%"},
  {"id": "A3", "type": "trend_break", "severity": "major",
   "condition": "dose_3",
   "rule": "monotone increasing on condition medians",
   "evidence": "median falls/rises against declared increasing trend: dose_2 median 150.5 -> dose_3 median 139.5 (delta -11.0, -7.31%)"}
]
```

All three planted anomalies are caught, each bound to its location
(condition / replicate / CSV row / batch) with the rule and threshold
that fired. Note A1's `z = 2.038`: the outlier inflates its own
condition SD (24.54 vs ~1.87 elsewhere), so the z-rule alone would
miss it — the IQR fence catches it. The register reports both
statistics so the masking is visible instead of hidden.

## 2. Worked interpretation of the synthetic run (excerpts)

**结果清点.** control n=6, mean 78.5, SD 1.87, CV 2.38%;
dose_1 median 119.5; dose_2 median 150.5 (mean 160.0, inflated by
A1); dose_3 median 139.5, CV 1.34%. 24/24 rows used; no missing or
non-numeric values; no batch effect at the 15% threshold.

**结果趋势.** Condition medians rise control 78.5 → dose_1 119.5 →
dose_2 150.5, then reverse to dose_3 139.5 (−7.31%). The rise is
established as a description of these readings; the reversal is
anomaly A3, not a plateau: dose_3's replicates are tight
(137–142), so the drop is not replicate scatter.

**可能原因（ranked by evidence).**

- A2 (control failure): all six control replicates are uniformly
  low with small scatter (CV 2.38%), and batch A (mean 78.67) and
  batch B (mean 78.33) are equally affected. Rank 1: a global
  cause shared by both batches (calibration standard, shared
  reagent lot, instrument drift) — supported by the uniformity.
  Rank 2: single-batch preparation error — **excluded** by the
  A/B equality. Rank 3: random scatter — excluded by CV 2.38%
  over n=6 sitting 21.5% below target.
- A1 (outlier 210): the other batch-B replicates of dose_2 are
  normal (152, 150), excluding a batch cause; a single-well event
  (pipetting, bubble, well position) ranks first, pending the
  plate-map check.
- A3 (trend break): dose_3 is uniformly below dose_2, so scatter
  is excluded. Candidates: genuine non-monotone response
  (high-dose inhibition/saturation) vs dose_3 dilution error.
  A global downward shift (A2's cause) cannot by itself explain
  the reversal, because it would move dose_2 and dose_3 together;
  the break survives any common shift.

**复核步骤 (discrimination tests).**

1. Recompute control means by batch from the raw export (rows
   2–7): if a single batch were low, batch error; both low
   (78.67 / 78.33) → global cause. *(Already decisive on the
   register's numbers; the recheck confirms against source rows.)*
2. Check the calibration-standard record and instrument log for
   the run window: a standard prepared at ~0.79× nominal predicts
   exactly a uniform −21% shift in every condition.
3. Inspect the plate map around dose_2 r6 (CSV row 19): elevated
   neighbors would suggest optical cross-talk; isolated elevation
   supports a single-well event.
4. Rerun dose_2 and dose_3 from a fresh dilution series with a
   passing control, adding one intermediate dose: if dose_3 still
   sits below dose_2, non-monotone response; if the order
   restores, preparation error in the original dose_3.

**结论校准.** A2 is a control failure, so the run **failed to test
the hypothesis** at its pre-registered criterion: the dose–response
claim is neither confirmed nor refuted, and no "contradicts the
hypothesis" verdict is available. Established: the median ordering
and the −7.31% reversal as descriptions of these readings.
Suggested only: a rising response from control to dose_2.
Exclusions ledger: A1 (dose_2 r6, 210) excluded from dose_2's mean
under the IQR-fence rule; sensitivity — dose_2 median moves
150.5 → 150.0 and mean 160.0 → 150.0 without it, and A3's verdict
is unchanged, so the trend conclusion does not hinge on the
exclusion. Next step: fix the control failure (test 2) before any
dose–response rerun; then test 4.

## 3. Clean-data check (analyzer must not over-flag)

A monotone dataset with the control on target (mean 100.0) was run
through the same expectations:

```
anomalies=0 critical=0 conditions=4 rows_used=24/24
anomalies: []
control_checks: [{'condition': 'control', ..., 'deviation_pct': 0.0, 'status': 'pass'}]
trend breaks: []
```

Zero flags on clean data: the analyzer does not manufacture
anomalies to fill the register.

## 4. Edge-case check (missing, saturated, small-n)

A 6-row input with one missing value, one reading at the 65535
saturation ceiling, and conditions of n=2–3:

```
anomalies=3 critical=0 conditions=2 rows_used=5/6
A1 insufficient_replicates (control, n=2 < 4; range only)
A2 insufficient_replicates (dose_1, n=3 < 4; range only)
A3 instrument_saturation (dose_1 r3, 65535 >= saturation_value; true value unknown)
missing: [{'row': 5, 'condition': 'dose_1', 'replicate': 'r2'}]
```

The missing row is listed with its location, not dropped silently;
the saturated reading is flagged as censored (≥ value), not treated
as an exact measurement; small-n conditions get an explicit
"statistics not applicable" flag instead of spurious outlier calls.

## 5. What the self-test proves

- Planted outlier, control failure and trend break are each caught
  with location, magnitude, rule and threshold (Section 1).
- Cause ranking uses excluding evidence, not plausibility alone
  (batch A/B equality excludes the single-batch cause, Section 2).
- The calibration rule fires correctly: control failure →
  "failed to test the hypothesis", with the outlier exclusion's
  sensitivity computed (Section 2).
- Clean data yields an empty register; missing/saturated/small-n
  inputs are itemized, never silently absorbed (Sections 3–4).
