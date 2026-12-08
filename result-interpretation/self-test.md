# Self-test — result-interpretation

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
