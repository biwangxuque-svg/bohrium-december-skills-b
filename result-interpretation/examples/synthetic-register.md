| ID | Type | Severity | Condition | Replicate | Value | Rule | Evidence |
|---|---|---|---|---|---|---|---|
| A1 | outlier_point | critical | dose_2 | r6 | 210.0 | outside IQR fence [145.5, 155.5] (k=1.5); |modified z|=26.76 > 3.5 (MAD-based) | value 210.0 vs condition median 150.5, IQR 2.5, MAD 1.5, n=6; deviation 59.5 (39.53% of median) |
| A2 | control_failure | critical | control | — | — | |deviation| > tolerance_pct=10.0% (mean and median both checked) | observed mean 78.5 (dev -21.5%) and median 78.5 (dev -21.5%) vs expected 100.0: tolerance ±10.0% exceeded by both; expected outside the 95% CI of the mean [76.5364, 80.4636] |
| A3 | trend_break | major | dose_3 | — | — | monotone increasing on medians AND |delta| beyond noise gate (non-overlapping IQRs or >2xSE) | median moves against declared increasing trend beyond replicate scatter: dose_2 150.5 -> dose_3 139.5 (delta -11.0, -7.31%; SE of diff 10.046; IQRs do not overlap) |
