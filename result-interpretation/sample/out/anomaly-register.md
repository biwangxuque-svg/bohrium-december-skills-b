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
