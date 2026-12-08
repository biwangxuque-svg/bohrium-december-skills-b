# 实验结果解释与异常分析报告 (case SAMPLE-RI-001)

## 结果清点 (inventory)

| condition | n | mean | median | SD | IQR | CV% | mean 95% CI |
|---|---|---|---|---|---|---|---|
| control | 9 | 100.0 | 100.0 | 2.7386 | 4.0 | 2.74 | [97.8949, 102.1051] |
| dose_1 | 10 | 128.5 | 120.5 | 14.9164 | 24.0 | 11.61 | [117.8302, 139.1698] |
| dose_2 | 9 | 169.3333 | 152.0 | 23.9426 | 38.0 | 14.14 | [150.9294, 187.7372] |
| dose_3 | 10 | 142.2147 | 146.5 | 59.7828 | 9.5 | 42.04 | [99.4517, 184.9777] |

Rows used 38/42; missing 4; non-numeric 0; duplicates 1.

## 预期对照 (expectation comparison)

| condition | role | expected | mean | median | dev% (mean) | dev% (median) | expected in 95% CI | status |
|---|---|---|---|---|---|---|---|---|
| control | control | 100.0 | 100.0 | 100.0 | 0.0 | 0.0 | True | pass |
| dose_2 | treatment | 150.0 | 169.3333 | 152.0 | 12.89 | 1.33 | False | fail |

## 结果趋势 (trend)

Condition medians in declared order: control 100.0 → dose_1 120.5 → dose_2 152.0 → dose_3 146.5 (direction: increasing). Reversal within scatter dose_2→dose_3: delta -5.5 (-3.62%) does not exceed replicate scatter (SE 20.5205); not called a break.

Effect sizes vs control (Welch 95% CI; Bonferroni interval in register):

- dose_1: diff 28.5 (95% CI [17.6322, 39.3678]), Hedges g 2.4716, 28.5% of control mean; median diff 20.5.
- dose_2: diff 69.3333 (95% CI [50.8094, 87.8572]), Hedges g 3.875, 69.33% of control mean; median diff 52.0.
- dose_3: diff 42.2147 (95% CI [-0.5982, 85.0276]), Hedges g 0.9262, 42.21% of control mean; median diff 46.5.

## 异常点 (anomaly points)

| ID | Type | Severity | Condition | Replicate | Value | Rule | Evidence |
|---|---|---|---|---|---|---|---|
| A1 | temporal_drift | major | control | — | — | |Spearman rho| >= 0.7 (n>=5) | Spearman rho=1.0 between run order/time and value over n=9; first-half median 98.0, second-half median 101.0 |
| A2 | outlier_point | critical | dose_1 | r1 | 149.0 | |modified z|=7.69 > 3.5 (MAD-based) | value 149.0 vs condition median 120.5, IQR 24.0, MAD 2.5, n=10; deviation 28.5 (23.65% of median) |
| A3 | outlier_point | critical | dose_1 | r4 | 151.0 | |modified z|=8.23 > 3.5 (MAD-based) | value 151.0 vs condition median 120.5, IQR 24.0, MAD 2.5, n=10; deviation 30.5 (25.31% of median) |
| A4 | outlier_point | critical | dose_1 | r7 | 150.0 | |modified z|=7.96 > 3.5 (MAD-based) | value 150.0 vs condition median 120.5, IQR 24.0, MAD 2.5, n=10; deviation 29.5 (24.48% of median) |
| A5 | outlier_point | major | dose_2 | r1 | 188.0 | |modified z|=6.07 > 3.5 (MAD-based) | value 188.0 vs condition median 152.0, IQR 38.0, MAD 4.0, n=9; deviation 36.0 (23.68% of median) |
| A6 | outlier_point | major | dose_2 | r4 | 186.0 | |modified z|=5.73 > 3.5 (MAD-based) | value 186.0 vs condition median 152.0, IQR 38.0, MAD 4.0, n=9; deviation 34.0 (22.37% of median) |
| A7 | outlier_point | critical | dose_2 | r6 | 210.0 | |modified z|=9.78 > 3.5 (MAD-based) | value 210.0 vs condition median 152.0, IQR 38.0, MAD 4.0, n=9; deviation 58.0 (38.16% of median) |
| A8 | outlier_point | major | dose_2 | r7 | 190.0 | |modified z|=6.41 > 3.5 (MAD-based) | value 190.0 vs condition median 152.0, IQR 38.0, MAD 4.0, n=9; deviation 38.0 (25.0% of median) |
| A9 | outlier_point | critical | dose_3 | r3 | 0.147 | outside IQR fence [127.5, 165.5] (k=1.5); |modified z|=17.95 > 3.5 (MAD-based) | value 0.147 vs condition median 146.5, IQR 9.5, MAD 5.5, n=10; deviation -146.353 (-99.9% of median) |
| A10 | suspected_unit_factor | major | dose_3 | r3 | 0.147 | ratio to condition median within 2% of 10/100/1000 (or reciprocal) | value 0.147 is 0.001x the condition median 146.5, within 2% of factor 0.001; implied corrected value 147.0 |
| A11 | outlier_point | critical | dose_3 | r8 | 250.0 | outside IQR fence [127.5, 165.5] (k=1.5); |modified z|=12.69 > 3.5 (MAD-based) | value 250.0 vs condition median 146.5, IQR 9.5, MAD 5.5, n=10; deviation 103.5 (70.65% of median) |
| A12 | instrument_saturation | major | dose_3 | r8 | 250.0 | saturation_value from expectations | value 250.0 >= saturation_value 250.0; true value unknown (>= reading), censored |
| A13 | batch_effect | major | dose_1 | — | — | |batch median deviation| > 15.0% | batch C median 150.0 deviates 24.48% from condition median 120.5 (batch mean 150.0, batch n=3) |
| A14 | batch_effect | major | dose_2 | — | — | |batch median deviation| > 15.0% | batch C median 188.0 deviates 23.68% from condition median 152.0 (batch mean 188.0, batch n=3) |
| A15 | systematic_batch_shift | major | — | — | — | same-sign |batch deviation| > 15.0% in >=2 conditions | batch C deviates in the same direction beyond 15.0% in 2 conditions: dose_1 24.48%, dose_2 23.68%; a batch-level cause (preparation, calibration, day) is favored over condition-specific causes |
| A16 | duplicate_row | minor | dose_1 | r2 | 118.0 | exact duplicate row | row 20 exactly duplicates row 12 (condition/replicate/value/batch) |
| A17 | replicate_id_conflict | minor | dose_3 | r5 | 147.0 | same condition+replicate id, different values | replicate id 'r5' appears with two values 144.0 (row 35) and 147.0 (row 40) |
| A18 | patterned_missingness | major | dose_3 | — | — | >=60% of missing values in one condition/batch (n_missing>=3) | 3 of 4 missing values concentrate in condition 'dose_3'; patterned missingness is evidence, not a nuisance |
| A19 | patterned_missingness | major | — | — | — | >=60% of missing values in one condition/batch (n_missing>=3) | 3 of 4 missing values concentrate in batch 'C'; patterned missingness is evidence, not a nuisance |
| A20 | expectation_deviation | major | dose_2 | — | — | |deviation| > tolerance_pct=10.0% (mean and median both checked) | observed mean 169.3333 (dev 12.89%) and median 152.0 (dev 1.33%) vs expected 150.0: tolerance ±10.0% exceeded by mean only (outlier-sensitive; check median); expected outside the 95% CI of the mean [150.9294, 187.7372] |
| A21 | internal_inconsistency | major | dose_1 | — | — | reported summary vs recomputed mismatch > 0.5% | reported mean 135.0 does not recompute from raw rows: recomputed 128.5 (rel. diff 5.06%) |


## 可能原因 (possible causes)

### A1 temporal_drift (major)
- [experiment] Instrument warm-up / within-run drift in the control block (evidence strength: consistent pattern). Supporting: Control values rise monotonically with run order 96->104 (Spearman rho=1.0, n=9); batches are interleaved across order (batch means 99/100/101), so the pattern tracks order, not batch Excluding: Dose conditions show no comparable order trend, which a whole-run warm-up would also produce; the drift may be confined to the control block's time window
- [statistics] Chance monotone ordering (evidence strength: excluded). Supporting: None beyond the ordering itself Excluding: A perfectly monotone ordering of 9 points has probability ~2/9! under random permutation; chance is effectively excluded

### A2 outlier_point (critical)
- [experiment] Batch C dose-stock preparation or calibration shift (+~24%) (evidence strength: consistent pattern (direct batch records not in materials)). Supporting: All batch-C points in dose_1 (149/151/150) and dose_2 (188/186/190) sit ~24% above their condition medians; A13/A14 batch_effect and A15 systematic_batch_shift fire on the same batch Excluding: Control batch C is normal (98/101/104), which excludes a whole-instrument shift; a single-well event cannot explain six wells across two conditions
- [data] Unit or scaling error on batch C rows (evidence strength: excluded by ratio check). Supporting: Batch C rows are uniformly elevated Excluding: Ratio to condition median is ~1.24, not within 2% of any 10/100/1000 unit factor; A10's unit-factor rule did not fire on these rows

### A3 outlier_point (critical)
- [experiment] Batch C dose-stock preparation or calibration shift (+~24%) (evidence strength: consistent pattern (direct batch records not in materials)). Supporting: All batch-C points in dose_1 (149/151/150) and dose_2 (188/186/190) sit ~24% above their condition medians; A13/A14 batch_effect and A15 systematic_batch_shift fire on the same batch Excluding: Control batch C is normal (98/101/104), which excludes a whole-instrument shift; a single-well event cannot explain six wells across two conditions
- [data] Unit or scaling error on batch C rows (evidence strength: excluded by ratio check). Supporting: Batch C rows are uniformly elevated Excluding: Ratio to condition median is ~1.24, not within 2% of any 10/100/1000 unit factor; A10's unit-factor rule did not fire on these rows

### A4 outlier_point (critical)
- [experiment] Batch C dose-stock preparation or calibration shift (+~24%) (evidence strength: consistent pattern (direct batch records not in materials)). Supporting: All batch-C points in dose_1 (149/151/150) and dose_2 (188/186/190) sit ~24% above their condition medians; A13/A14 batch_effect and A15 systematic_batch_shift fire on the same batch Excluding: Control batch C is normal (98/101/104), which excludes a whole-instrument shift; a single-well event cannot explain six wells across two conditions
- [data] Unit or scaling error on batch C rows (evidence strength: excluded by ratio check). Supporting: Batch C rows are uniformly elevated Excluding: Ratio to condition median is ~1.24, not within 2% of any 10/100/1000 unit factor; A10's unit-factor rule did not fire on these rows

### A5 outlier_point (major)
- [experiment] Batch C dose-stock preparation or calibration shift (+~24%) (evidence strength: consistent pattern (direct batch records not in materials)). Supporting: All batch-C points in dose_1 (149/151/150) and dose_2 (188/186/190) sit ~24% above their condition medians; A13/A14 batch_effect and A15 systematic_batch_shift fire on the same batch Excluding: Control batch C is normal (98/101/104), which excludes a whole-instrument shift; a single-well event cannot explain six wells across two conditions
- [data] Unit or scaling error on batch C rows (evidence strength: excluded by ratio check). Supporting: Batch C rows are uniformly elevated Excluding: Ratio to condition median is ~1.24, not within 2% of any 10/100/1000 unit factor; A10's unit-factor rule did not fire on these rows

### A6 outlier_point (major)
- [experiment] Batch C dose-stock preparation or calibration shift (+~24%) (evidence strength: consistent pattern (direct batch records not in materials)). Supporting: All batch-C points in dose_1 (149/151/150) and dose_2 (188/186/190) sit ~24% above their condition medians; A13/A14 batch_effect and A15 systematic_batch_shift fire on the same batch Excluding: Control batch C is normal (98/101/104), which excludes a whole-instrument shift; a single-well event cannot explain six wells across two conditions
- [data] Unit or scaling error on batch C rows (evidence strength: excluded by ratio check). Supporting: Batch C rows are uniformly elevated Excluding: Ratio to condition median is ~1.24, not within 2% of any 10/100/1000 unit factor; A10's unit-factor rule did not fire on these rows

### A7 outlier_point (critical)
- [experiment] Single-well event (pipetting, bubble, well position) at dose_2 r6 (evidence strength: consistent pattern). Supporting: Batch B siblings of dose_2 read 150/152 (normal); only r6 is elevated (210, modified z=9.78) Excluding: A batch cause is excluded by the normal batch B siblings; a dose-preparation cause would lift all dose_2 wells
- [data] Transcription error in the workbook (210 for ~150) (evidence strength: plausibility only). Supporting: Value is a round 210 against siblings 148-152 Excluding: 210 is not a digit transposition of any sibling value; the raw export check (test below) decides

### A8 outlier_point (major)
- [experiment] Batch C dose-stock preparation or calibration shift (+~24%) (evidence strength: consistent pattern (direct batch records not in materials)). Supporting: All batch-C points in dose_1 (149/151/150) and dose_2 (188/186/190) sit ~24% above their condition medians; A13/A14 batch_effect and A15 systematic_batch_shift fire on the same batch Excluding: Control batch C is normal (98/101/104), which excludes a whole-instrument shift; a single-well event cannot explain six wells across two conditions
- [data] Unit or scaling error on batch C rows (evidence strength: excluded by ratio check). Supporting: Batch C rows are uniformly elevated Excluding: Ratio to condition median is ~1.24, not within 2% of any 10/100/1000 unit factor; A10's unit-factor rule did not fire on these rows

### A9 outlier_point (critical)
- [data] Unit/decimal recording slip: 0.147 recorded where 147 RFU was measured (kRFU vs RFU) (evidence strength: direct quantitative match). Supporting: Ratio to dose_3 median is 0.001007, within 2% of factor 0.001; implied corrected value 147.0 sits exactly at the condition median (146.5) Excluding: A genuine near-zero reading is excluded by the exact 1000x relation and by all dose_3 siblings reading 138-155

### A10 suspected_unit_factor (major)
- [data] Unit/decimal recording slip: 0.147 recorded where 147 RFU was measured (kRFU vs RFU) (evidence strength: direct quantitative match). Supporting: Ratio to dose_3 median is 0.001007, within 2% of factor 0.001; implied corrected value 147.0 sits exactly at the condition median (146.5) Excluding: A genuine near-zero reading is excluded by the exact 1000x relation and by all dose_3 siblings reading 138-155

### A11 outlier_point (critical)
- [experiment] Detector saturation at the 250 RFU ceiling; true value >= 250 (censored) (evidence strength: direct record (ceiling equality)). Supporting: Reading equals the stated saturation_value 250 exactly; siblings read 138-155, so the well was far brighter than the condition Excluding: A true value of exactly 250.0 is possible in principle but the equality with the ceiling makes censoring the working interpretation

### A12 instrument_saturation (major)
- [experiment] Detector saturation at the 250 RFU ceiling; true value >= 250 (censored) (evidence strength: direct record (ceiling equality)). Supporting: Reading equals the stated saturation_value 250 exactly; siblings read 138-155, so the well was far brighter than the condition Excluding: A true value of exactly 250.0 is possible in principle but the equality with the ceiling makes censoring the working interpretation

### A13 batch_effect (major)
- [experiment] Batch C dose-stock preparation or calibration shift (+~24%) (evidence strength: consistent pattern (direct batch records not in materials)). Supporting: All batch-C points in dose_1 (149/151/150) and dose_2 (188/186/190) sit ~24% above their condition medians; A13/A14 batch_effect and A15 systematic_batch_shift fire on the same batch Excluding: Control batch C is normal (98/101/104), which excludes a whole-instrument shift; a single-well event cannot explain six wells across two conditions
- [data] Unit or scaling error on batch C rows (evidence strength: excluded by ratio check). Supporting: Batch C rows are uniformly elevated Excluding: Ratio to condition median is ~1.24, not within 2% of any 10/100/1000 unit factor; A10's unit-factor rule did not fire on these rows

### A14 batch_effect (major)
- [experiment] Batch C dose-stock preparation or calibration shift (+~24%) (evidence strength: consistent pattern (direct batch records not in materials)). Supporting: All batch-C points in dose_1 (149/151/150) and dose_2 (188/186/190) sit ~24% above their condition medians; A13/A14 batch_effect and A15 systematic_batch_shift fire on the same batch Excluding: Control batch C is normal (98/101/104), which excludes a whole-instrument shift; a single-well event cannot explain six wells across two conditions
- [data] Unit or scaling error on batch C rows (evidence strength: excluded by ratio check). Supporting: Batch C rows are uniformly elevated Excluding: Ratio to condition median is ~1.24, not within 2% of any 10/100/1000 unit factor; A10's unit-factor rule did not fire on these rows

### A15 systematic_batch_shift (major)
- [experiment] Batch C dose-stock preparation or calibration shift (+~24%) (evidence strength: consistent pattern (direct batch records not in materials)). Supporting: All batch-C points in dose_1 (149/151/150) and dose_2 (188/186/190) sit ~24% above their condition medians; A13/A14 batch_effect and A15 systematic_batch_shift fire on the same batch Excluding: Control batch C is normal (98/101/104), which excludes a whole-instrument shift; a single-well event cannot explain six wells across two conditions
- [data] Unit or scaling error on batch C rows (evidence strength: excluded by ratio check). Supporting: Batch C rows are uniformly elevated Excluding: Ratio to condition median is ~1.24, not within 2% of any 10/100/1000 unit factor; A10's unit-factor rule did not fire on these rows

### A16 duplicate_row (minor)
- [data] Export duplication of dose_1 r2 (workbook rows B12 and B20 identical) (evidence strength: direct record). Supporting: Exact duplicate on condition/replicate/value/batch/order Excluding: A genuine second replicate would carry a distinct replicate id and source row

### A17 replicate_id_conflict (minor)
- [data] Replicate-id reuse or transcription conflict: dose_3 r5 appears as 144 (B35) and 147 (B40) (evidence strength: direct record). Supporting: Same condition+replicate id with two values; both near the condition median Excluding: Neither value is anomalous in magnitude, so this is an identity/records issue, not a measurement outlier

### A18 patterned_missingness (major)
- [experiment] Dose_3 batch C wells r10-r12 were not run or failed before readout (evidence strength: consistent pattern). Supporting: 3 of 4 missing values concentrate in dose_3 batch C; the three recorded dose_3 batch C wells read normally Excluding: Random missingness is excluded by the concentration (75% in one condition-batch cell)

### A19 patterned_missingness (major)
- [experiment] Dose_3 batch C wells r10-r12 were not run or failed before readout (evidence strength: consistent pattern). Supporting: 3 of 4 missing values concentrate in dose_3 batch C; the three recorded dose_3 batch C wells read normally Excluding: Random missingness is excluded by the concentration (75% in one condition-batch cell)

### A20 expectation_deviation (major)
- [statistics] Mean-based deviation manufactured by A7 (210) and the batch C shift; the condition itself is on target (evidence strength: computed statistic (recomputable from register)). Supporting: Dose_2 median deviation is +1.33% (pass) while mean deviation is +12.89% (fail); batch-stratified medians (A 149, B 152, C 188) show the elevation is batch-bound Excluding: A genuine whole-condition overshoot is excluded by the passing median and the normal batch A/B medians

### A21 internal_inconsistency (major)
- [data] Workbook summary sheet is stale or miscomputed for dose_1 (reported mean 135 vs recomputed 128.5) (evidence strength: computed statistic). Supporting: Recomputation from the 10 raw dose_1 rows gives 128.5; control's reported mean (100.0) recomputes exactly, so the summary pipeline works elsewhere Excluding: A raw-row error is unlikely to shift the mean by exactly the summary's excess while leaving the control exact

## 复核步骤 (recheck steps)

- [A1] Plot residuals (value - condition median) vs run order for ALL conditions on one axis, and compare with device-log timestamps → if candidate 1: Early-run points low across conditions -> whole-run warm-up; if candidate 2: Only the control block drifts -> block-local cause (e.g. control plate position or a control-only reagent warming)
- [A2] Read the batch C dose-stock preparation record and calibration log for the run window → if candidate 1: A preparation deviation (e.g. stock at ~1.24x nominal) or a batch-C-only calibration entry appears; if candidate 2: Records nominal -> preparation cause weakened; escalate to re-assay of retained batch C aliquots; cost/time: 30 min, records only
- [A2] Re-assay one retained dose_1 batch C aliquot alongside a batch A aliquot → if candidate 1: Batch C aliquot still reads ~24% high -> stock/preparation cause; if candidate 2: Reads at batch A level -> original run's batch C wells were affected at run time (position/timing), not the stock
- [A3] Read the batch C dose-stock preparation record and calibration log for the run window → if candidate 1: A preparation deviation (e.g. stock at ~1.24x nominal) or a batch-C-only calibration entry appears; if candidate 2: Records nominal -> preparation cause weakened; escalate to re-assay of retained batch C aliquots; cost/time: 30 min, records only
- [A3] Re-assay one retained dose_1 batch C aliquot alongside a batch A aliquot → if candidate 1: Batch C aliquot still reads ~24% high -> stock/preparation cause; if candidate 2: Reads at batch A level -> original run's batch C wells were affected at run time (position/timing), not the stock
- [A4] Read the batch C dose-stock preparation record and calibration log for the run window → if candidate 1: A preparation deviation (e.g. stock at ~1.24x nominal) or a batch-C-only calibration entry appears; if candidate 2: Records nominal -> preparation cause weakened; escalate to re-assay of retained batch C aliquots; cost/time: 30 min, records only
- [A4] Re-assay one retained dose_1 batch C aliquot alongside a batch A aliquot → if candidate 1: Batch C aliquot still reads ~24% high -> stock/preparation cause; if candidate 2: Reads at batch A level -> original run's batch C wells were affected at run time (position/timing), not the stock
- [A5] Read the batch C dose-stock preparation record and calibration log for the run window → if candidate 1: A preparation deviation (e.g. stock at ~1.24x nominal) or a batch-C-only calibration entry appears; if candidate 2: Records nominal -> preparation cause weakened; escalate to re-assay of retained batch C aliquots; cost/time: 30 min, records only
- [A5] Re-assay one retained dose_1 batch C aliquot alongside a batch A aliquot → if candidate 1: Batch C aliquot still reads ~24% high -> stock/preparation cause; if candidate 2: Reads at batch A level -> original run's batch C wells were affected at run time (position/timing), not the stock
- [A6] Read the batch C dose-stock preparation record and calibration log for the run window → if candidate 1: A preparation deviation (e.g. stock at ~1.24x nominal) or a batch-C-only calibration entry appears; if candidate 2: Records nominal -> preparation cause weakened; escalate to re-assay of retained batch C aliquots; cost/time: 30 min, records only
- [A6] Re-assay one retained dose_1 batch C aliquot alongside a batch A aliquot → if candidate 1: Batch C aliquot still reads ~24% high -> stock/preparation cause; if candidate 2: Reads at batch A level -> original run's batch C wells were affected at run time (position/timing), not the stock
- [A7] Compare workbook row B27 against the raw instrument export for dose_2 r6, and inspect plate-map neighbors of r6 → if candidate 1: Raw export also 210 with normal neighbors -> single-well event at run time; if candidate 2: Raw export ~150 -> transcription error; correct from raw and recompute
- [A8] Read the batch C dose-stock preparation record and calibration log for the run window → if candidate 1: A preparation deviation (e.g. stock at ~1.24x nominal) or a batch-C-only calibration entry appears; if candidate 2: Records nominal -> preparation cause weakened; escalate to re-assay of retained batch C aliquots; cost/time: 30 min, records only
- [A8] Re-assay one retained dose_1 batch C aliquot alongside a batch A aliquot → if candidate 1: Batch C aliquot still reads ~24% high -> stock/preparation cause; if candidate 2: Reads at batch A level -> original run's batch C wells were affected at run time (position/timing), not the stock
- [A9] Check the raw export's unit column and the instrument method for dose_3 r3 (workbook B33) → if candidate 1: Raw value 147 (or 0.147 kRFU) -> recording slip; correct with the factor cited; if candidate 2: Raw value truly 0.147 RFU -> genuine failed well; keep excluded as a failed replicate
- [A10] Check the raw export's unit column and the instrument method for dose_3 r3 (workbook B33) → if candidate 1: Raw value 147 (or 0.147 kRFU) -> recording slip; correct with the factor cited; if candidate 2: Raw value truly 0.147 RFU -> genuine failed well; keep excluded as a failed replicate
- [A11] Re-read the retained dose_3 r8 sample at lower gain / after dilution → if candidate 1: Reads in the 140-160 range after dilution correction -> saturated bright well, quantify from the diluted read; if candidate 2: Still at ceiling -> genuinely extreme sample; escalate to sample-identity check
- [A12] Re-read the retained dose_3 r8 sample at lower gain / after dilution → if candidate 1: Reads in the 140-160 range after dilution correction -> saturated bright well, quantify from the diluted read; if candidate 2: Still at ceiling -> genuinely extreme sample; escalate to sample-identity check
- [A13] Read the batch C dose-stock preparation record and calibration log for the run window → if candidate 1: A preparation deviation (e.g. stock at ~1.24x nominal) or a batch-C-only calibration entry appears; if candidate 2: Records nominal -> preparation cause weakened; escalate to re-assay of retained batch C aliquots; cost/time: 30 min, records only
- [A13] Re-assay one retained dose_1 batch C aliquot alongside a batch A aliquot → if candidate 1: Batch C aliquot still reads ~24% high -> stock/preparation cause; if candidate 2: Reads at batch A level -> original run's batch C wells were affected at run time (position/timing), not the stock
- [A14] Read the batch C dose-stock preparation record and calibration log for the run window → if candidate 1: A preparation deviation (e.g. stock at ~1.24x nominal) or a batch-C-only calibration entry appears; if candidate 2: Records nominal -> preparation cause weakened; escalate to re-assay of retained batch C aliquots; cost/time: 30 min, records only
- [A14] Re-assay one retained dose_1 batch C aliquot alongside a batch A aliquot → if candidate 1: Batch C aliquot still reads ~24% high -> stock/preparation cause; if candidate 2: Reads at batch A level -> original run's batch C wells were affected at run time (position/timing), not the stock
- [A15] Read the batch C dose-stock preparation record and calibration log for the run window → if candidate 1: A preparation deviation (e.g. stock at ~1.24x nominal) or a batch-C-only calibration entry appears; if candidate 2: Records nominal -> preparation cause weakened; escalate to re-assay of retained batch C aliquots; cost/time: 30 min, records only
- [A15] Re-assay one retained dose_1 batch C aliquot alongside a batch A aliquot → if candidate 1: Batch C aliquot still reads ~24% high -> stock/preparation cause; if candidate 2: Reads at batch A level -> original run's batch C wells were affected at run time (position/timing), not the stock
- [A16] Count wells on the plate map for dose_1 batch A → if candidate 1: 9 wells -> one row is a duplicate export; if candidate 2: 10 wells -> a replicate-id assignment error instead; relabel and keep
- [A17] Check the plate map / raw export for dose_3 batch B well identities → if candidate 1: Two distinct wells -> relabel one id and keep both values; if candidate 2: One well -> one of the rows is a transcription duplicate; keep the raw-export value
- [A18] Check the run log / plate map for dose_3 batch C wells r10-r12 → if candidate 1: Wells absent or flagged failed -> execution gap; dose_3 batch C effectively n=3 recorded wells; if candidate 2: Wells present in raw export -> export loss; recover values from raw
- [A19] Check the run log / plate map for dose_3 batch C wells r10-r12 → if candidate 1: Wells absent or flagged failed -> execution gap; dose_3 batch C effectively n=3 recorded wells; if candidate 2: Wells present in raw export -> export loss; recover values from raw
- [A20] Recompute the dose_2 expectation check on batch A/B rows only and on the median → if candidate 1: Passes -> deviation was an artifact of A7 + batch C, not a condition-level miss; if candidate 2: Still fails -> genuine dose_2 overshoot; revisit the dose preparation
- [A21] Inspect the summary sheet formula range for dose_1 → if candidate 1: Range includes a wrong cell block or a pre-correction value -> summary error; use recomputed 128.5; if candidate 2: Range correct -> a raw row was edited after summarization; find the edited row via file history

## 后续实验建议 (next-experiment recommendations)

- [A1] Add warm-up blank reads and randomize condition order across the run in the next run
- [A2] Rerun dose_1/dose_2 batch C from freshly prepared stock with a passing control before any dose-response claim
- [A2] Randomize batch assignment across run order in the rerun so batch and order are not confounded
- [A3] Rerun dose_1/dose_2 batch C from freshly prepared stock with a passing control before any dose-response claim
- [A3] Randomize batch assignment across run order in the rerun so batch and order are not confounded
- [A4] Rerun dose_1/dose_2 batch C from freshly prepared stock with a passing control before any dose-response claim
- [A4] Randomize batch assignment across run order in the rerun so batch and order are not confounded
- [A5] Rerun dose_1/dose_2 batch C from freshly prepared stock with a passing control before any dose-response claim
- [A5] Randomize batch assignment across run order in the rerun so batch and order are not confounded
- [A6] Rerun dose_1/dose_2 batch C from freshly prepared stock with a passing control before any dose-response claim
- [A6] Randomize batch assignment across run order in the rerun so batch and order are not confounded
- [A7] No rerun needed for this point if the raw-export check resolves it; otherwise repeat dose_2 r6 condition in triplicate
- [A8] Rerun dose_1/dose_2 batch C from freshly prepared stock with a passing control before any dose-response claim
- [A8] Randomize batch assignment across run order in the rerun so batch and order are not confounded
- [A9] Lock the export unit in the acquisition method so mixed-unit rows cannot recur
- [A10] Lock the export unit in the acquisition method so mixed-unit rows cannot recur
- [A11] Set acquisition gain so the brightest expected condition stays below 80% of the ceiling
- [A12] Set acquisition gain so the brightest expected condition stays below 80% of the ceiling
- [A13] Rerun dose_1/dose_2 batch C from freshly prepared stock with a passing control before any dose-response claim
- [A13] Randomize batch assignment across run order in the rerun so batch and order are not confounded
- [A14] Rerun dose_1/dose_2 batch C from freshly prepared stock with a passing control before any dose-response claim
- [A14] Randomize batch assignment across run order in the rerun so batch and order are not confounded
- [A15] Rerun dose_1/dose_2 batch C from freshly prepared stock with a passing control before any dose-response claim
- [A15] Randomize batch assignment across run order in the rerun so batch and order are not confounded
- [A18] Repeat dose_3 batch C to restore n; until then dose_3 claims stay capped at 'suggested'
- [A19] Repeat dose_3 batch C to restore n; until then dose_3 claims stay capped at 'suggested'
- [A20] Judge dose_2 against its criterion only after the batch C rerun (A15)

## 排除账本 (exclusions ledger)

- A1 (temporal_drift): keep — Drift is symmetric around the control mean (96->104, mean 100.0); control verdict unaffected, drift reported as a run-quality finding.
- A2 (outlier_point): keep — Batch C shift is real data; excluding would hide A13/A15. Batch-stratified medians reported.
- A3 (outlier_point): keep — Batch C shift is real data; see A2.
- A4 (outlier_point): keep — Batch C shift is real data; see A2.
- A5 (outlier_point): keep — Batch C shift is real data; see A2.
- A6 (outlier_point): keep — Batch C shift is real data; see A2.
- A7 (outlier_point): exclude — Single-well outlier (modified z=9.78), batch siblings normal; excluded from dose_2 mean-based summaries, sensitivity computed. Sensitivity: mean 169.3333→164.25, median 152.0→151.5 (n 9→8).
- A8 (outlier_point): keep — Batch C shift is real data; see A2.
- A9 (outlier_point): exclude — Unit-factor artifact (0.147 vs implied 147.0); excluded pending raw-export confirmation, sensitivity computed. Sensitivity: mean 142.2147→158.0, median 146.5→147.0 (n 10→9).
- A10 (suspected_unit_factor): exclude — Same physical point as A9; excluded with it. Sensitivity: mean 142.2147→158.0, median 146.5→147.0 (n 10→9).
- A11 (outlier_point): exclude — Saturated/censored reading (>=250); excluded from mean-based summaries, retained in register as censored. Sensitivity: mean 142.2147→130.2386, median 146.5→146.0 (n 10→9).
- A12 (instrument_saturation): exclude — Same physical point as A11; excluded with it. Sensitivity: mean 142.2147→130.2386, median 146.5→146.0 (n 10→9).
- A13 (batch_effect): keep — Batch finding, not a point exclusion; batch-stratified reporting applied.
- A14 (batch_effect): keep — Batch finding; see A13.
- A15 (systematic_batch_shift): keep — Systematic batch finding; drives the batch C rerun recommendation.
- A18 (patterned_missingness): keep — Missingness is itself evidence; dose_3 claims capped until batch C is repeated.
- A19 (patterned_missingness): keep — Same missingness pattern as A18 (batch dimension).
- A20 (expectation_deviation): keep — Deviation is mean-only and explained by A7 + batch C; median verdict (pass) governs, both reported.
- A21 (internal_inconsistency): keep — Recomputed values used throughout; reported summary flagged, not propagated.

## 结论校准 (conclusion calibration)

Hypothesis-test status under stated preconditions: **testable**. Critical anomalies: ['A2', 'A3', 'A4', 'A7', 'A9', 'A11']; control failures: none; missing conditions: none; saturated (censored) readings: ['A12'].
A 'contradicts the hypothesis' verdict requires controls within tolerance and the needed comparison present; otherwise the experiment failed to test the hypothesis. The interpreting agent states the verdict with these preconditions cited.

Evidence tiers used throughout: direct record (source row/log) > computed statistic (recomputable from register) > inference (pattern-consistent) > speculation (plausibility only). Claim strength never exceeds its evidence tier.
