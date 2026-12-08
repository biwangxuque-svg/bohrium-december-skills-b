| ID | Type | Severity | Condition | Replicate | Value | Rule | Evidence |
|---|---|---|---|---|---|---|---|
| A1 | outlier_point | major | dose_2 | r6 | 210.0 | outside IQR fence [145.5, 155.5] (k=1.5) | value 210.0 vs condition median 150.5, IQR 2.5, n=6 |
| A2 | control_failure | critical | control | — | — | |deviation| > tolerance_pct=10.0% | observed mean 78.5 vs expected 100.0: deviation -21.5% exceeds tolerance ±10.0% |
| A3 | trend_break | major | dose_3 | — | — | monotone increasing on condition medians | median falls/rises against declared increasing trend: dose_2 median 150.5 -> dose_3 median 139.5 (delta -11.0, -7.31%) |
