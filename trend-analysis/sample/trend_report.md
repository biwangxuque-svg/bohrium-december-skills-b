# Trend analysis — computed tables

Mode: inferential. Corpus accounting: 453 input records = 453 used + 0 duplicates merged + 0 rejected (see problems). Span 2016-2025. Recent window [2023, 2025], baseline [2016, 2022].

## Yearly volume

| year | count | share | YoY | 3y MA |
|---|---|---|---|---|
| 2016 | 29 | 6.4% | — | 31.5 |
| 2017 | 34 | 7.5% | +17.2% | 34.67 |
| 2018 | 41 | 9.0% | +20.6% | 39.67 |
| 2019 | 44 | 9.7% | +7.3% | 43.0 |
| 2020 | 44 | 9.7% | +0.0% | 44.33 |
| 2021 | 45 | 9.9% | +2.3% | 45.0 |
| 2022 | 46 | 10.2% | +2.2% | 47.67 |
| 2023 | 52 | 11.5% | +13.0% | 51.67 |
| 2024 | 57 | 12.6% | +9.6% | 56.67 |
| 2025 | 61 | 13.5% | +7.0% | 59.0 |

CAGR (first->last nonzero year): 0.0861. Share slope/year: 0.006837 (95% CI [0.005395, 0.008279]).
Claimed inflections (magnitude gate + persistence): none.
Candidate inflections (not claimed): none.

## Terms by burst (recent rate - baseline rate)

| term | total | recent | baseline | burst [95% CI] | ratio | slope/yr | grade | stage |
|---|---|---|---|---|---|---|---|---|
| quantum machine learning | 32 | 27 | 5 | +0.1412 [+0.0885, +0.2044] | 8.989x | 0.020974 | strong | emerging |
| graph neural networks | 120 | 51 | 69 | +0.0562 [-0.0269, +0.1424] | 1.23x | 0.019179 | moderate | growing [plateau] |
| federated learning | 71 | 32 | 39 | +0.0504 [-0.0181, +0.1248] | 1.366x | 0.021804 | moderate | growing [plateau] |
| theory | 36 | 18 | 18 | +0.0423 [-0.0091, +0.1021] | 1.665x | 0.009118 | moderate | growing |
| privacy | 17 | 9 | 8 | +0.0247 [-0.0117, +0.0714] | 1.873x | 0.007262 | weak | growing |
| robustness | 38 | 15 | 23 | +0.0070 [-0.0438, +0.0655] | 1.086x | 0.001087 | weak | mature/stable |
| automl | 44 | 17 | 27 | +0.0046 [-0.0495, +0.0662] | 1.048x | 0.004257 | weak | mature/stable |
| benchmark | 26 | 9 | 17 | -0.0071 [-0.0492, +0.0427] | 0.881x | -0.001504 | weak | mature/stable |
| survey | 33 | 10 | 23 | -0.0224 [-0.0686, +0.0307] | 0.724x | -0.002906 | weak | declining |
| optimization | 25 | 5 | 20 | -0.0413 [-0.0809, +0.0036] | 0.416x | -0.002434 | weak | declining |
| deep learning | 151 | 52 | 99 | -0.0439 [-0.1301, +0.0463] | 0.874x | -0.003009 | weak | declining |
| case-based reasoning | 16 | 0 | 16 | -0.0565 [-0.0899, -0.0257] | 0.0x | -0.018592 | moderate | declining |
| expert systems | 59 | 5 | 54 | -0.1614 [-0.2140, -0.1054] | 0.154x | -0.042546 | strong | declining |

Stage criteria: emerging = recent support >= min_recent and rate ratio >= 2 (or no baseline presence) with positive burst, no base-effect flag, and (recent >= 5 or burst CI excludes 0); growing = burst > 0.01; declining = burst < -0.01; otherwise mature/stable. Rates are per-record shares within each window, so corpus growth alone cannot create a burst. Signal grades combine burst-CI exclusion of 0, recent support, and source diversity. Share-based stages are always paired with absolute counts above.

## Citation-velocity leaders (citations / age in years)

| id | year | citations | velocity |
|---|---|---|---|
| P347 | 2016 | 1121 | 112.1 |
| P170 | 2017 | 934 | 103.778 |
| P356 | 2017 | 889 | 98.778 |
| P009 | 2017 | 872 | 96.889 |
| P342 | 2019 | 676 | 96.571 |
| P290 | 2018 | 764 | 95.5 |
| P344 | 2016 | 952 | 95.2 |
| P329 | 2016 | 947 | 94.7 |
| P308 | 2022 | 372 | 93.0 |
| P061 | 2022 | 365 | 91.25 |

Velocity corrects the raw-citation age bias only partly; very recent papers have unstable velocities. Never rank representativeness by citations alone.

## Concentration — venue (HHI 0.1267)

- NeurIPS: 69 (15.2%)
- JMLR: 64 (14.1%)
- Expert Syst. Appl.: 59 (13.0%)
- AAAI: 56 (12.4%)
- ICML: 53 (11.7%)

## Concentration — authors (HHI 0.0259)

- Author16: 51 (4.6%)
- Author04: 37 (3.3%)
- Author10: 35 (3.1%)
- Author40: 34 (3.0%)
- Author03: 33 (3.0%)

## Stage representatives

### emerging (pool 32 papers; terms: quantum machine learning)
- P126 (2023, 199 cit, velocity 66.333) — highest citation velocity in stage
- P121 (2018, 127 cit, velocity 15.875) — earliest work in stage (originator candidate — verify it introduced the method/term before calling it a first)
- P148 (2025, 3 cit, velocity 3.0) — most recent work in stage (current frontier marker)

### growing (pool 212 papers; terms: federated learning, graph neural networks, privacy, theory)
- P009 (2017, 872 cit, velocity 96.889) — highest citation velocity in stage
- P250 (2022, 77 cit, velocity 19.25) — broadest coverage of stage terms
- P001 (2016, 407 cit, velocity 40.7) — earliest work in stage (originator candidate — verify it introduced the method/term before calling it a first)
- P106 (2025, 1 cit, velocity 1.0) — most recent work in stage (current frontier marker)

### mature/stable (pool 105 papers; terms: automl, benchmark, robustness)
- P356 (2017, 889 cit, velocity 98.778) — highest citation velocity in stage
- P287 (2018, 422 cit, velocity 52.75) — broadest coverage of stage terms
- P155 (2016, 606 cit, velocity 60.6) — earliest work in stage (originator candidate — verify it introduced the method/term before calling it a first)
- P106 (2025, 1 cit, velocity 1.0) — most recent work in stage (current frontier marker)

### declining (pool 258 papers; terms: case-based reasoning, deep learning, expert systems, optimization, survey)
- P347 (2016, 1121 cit, velocity 112.1) — highest citation velocity in stage
- P334 (2017, 515 cit, velocity 57.222) — broadest coverage of stage terms
- P003 (2016, 291 cit, velocity 29.1) — earliest work in stage (originator candidate — verify it introduced the method/term before calling it a first)
- P112 (2025, 2 cit, velocity 2.0) — most recent work in stage (current frontier marker)

## Forecasts (extrapolations, not findings)

Corpus (OLS linear extrapolation on yearly counts, fitted [2016, 2025]):
- 2026: 62.3339 (95% PI [55.1577, 69.5102])
- 2027: 65.4309 (95% PI [57.9072, 72.9546])
- 2028: 68.5279 (95% PI [60.6181, 76.4376])
- quantum machine learning share: 2026: 0.1743 [0.0747, 0.2739]; 2027: 0.1953 [0.0908, 0.2997]; 2028: 0.2162 [0.1064, 0.326]
- graph neural networks share: 2026: 0.3612 [0.2693, 0.453]; 2027: 0.3803 [0.2841, 0.4766]; 2028: 0.3995 [0.2983, 0.5007]
- federated learning share: 2026: 0.264 [0.1184, 0.4096]; 2027: 0.2858 [0.1332, 0.4385]; 2028: 0.3076 [0.1471, 0.4681]
- theory share: 2026: 0.1254 [0.0332, 0.2177]; 2027: 0.1346 [0.0378, 0.2313]; 2028: 0.1437 [0.042, 0.2454]
- privacy share: 2026: 0.0726 [0.0, 0.1525]; 2027: 0.0799 [0.0, 0.1636]; 2028: 0.0871 [0.0, 0.1752]
- robustness share: 2026: 0.0912 [0.0, 0.2578]; 2027: 0.0923 [0.0, 0.267]; 2028: 0.0934 [0.0, 0.2771]
- automl share: 2026: 0.116 [0.0145, 0.2175]; 2027: 0.1203 [0.0139, 0.2266]; 2028: 0.1245 [0.0127, 0.2364]
- benchmark share: 2026: 0.0505 [0.0, 0.1591]; 2027: 0.049 [0.0, 0.1629]; 2028: 0.0475 [0.0, 0.1672]
- survey share: 2026: 0.059 [0.0, 0.2034]; 2027: 0.0561 [0.0, 0.2075]; 2028: 0.0532 [0.0, 0.2123]
- optimization share: 2026: 0.0435 [0.0, 0.1418]; 2027: 0.0411 [0.0, 0.1442]; 2028: 0.0386 [0.0, 0.147]
- deep learning share: 2026: 0.3177 [0.2244, 0.411]; 2027: 0.3147 [0.2168, 0.4125]; 2028: 0.3117 [0.2088, 0.4145]
- case-based reasoning share: 2026: 0.0 [0.0, 0.0331]; 2027: 0.0 [0.0, 0.0189]; 2028: 0.0 [0.0, 0.0052]
- expert systems share: 2026: 0.0 [0.0, 0.0406]; 2027: 0.0 [0.0, 0.0039]; 2028: 0.0 [0.0, 0.0]

Forecasts assume unchanged corpus coverage, inclusion rules, and term definitions; intervals do not cover regime change.

## Counter-evidence

- declining_topic: {"kind": "declining_topic", "term": "survey", "burst": -0.0224, "burst_ci95": [-0.0686, 0.0307], "recent_count": 10, "baseline_count": 23}
- share_absolute_divergence: {"kind": "share_absolute_divergence", "term": "survey", "divergence": "share_declining_absolute_rising", "burst": -0.0224}
- declining_topic: {"kind": "declining_topic", "term": "optimization", "burst": -0.0413, "burst_ci95": [-0.0809, 0.0036], "recent_count": 5, "baseline_count": 20}
- declining_topic: {"kind": "declining_topic", "term": "deep learning", "burst": -0.0439, "burst_ci95": [-0.1301, 0.0463], "recent_count": 52, "baseline_count": 99}
- share_absolute_divergence: {"kind": "share_absolute_divergence", "term": "deep learning", "divergence": "share_declining_absolute_rising", "burst": -0.0439}
- declining_topic: {"kind": "declining_topic", "term": "case-based reasoning", "burst": -0.0565, "burst_ci95": [-0.0899, -0.0257], "recent_count": 0, "baseline_count": 16}
- declining_topic: {"kind": "declining_topic", "term": "expert systems", "burst": -0.1614, "burst_ci95": [-0.214, -0.1054], "recent_count": 5, "baseline_count": 54}
- alias_sensitivity: {"kind": "alias_sensitivity", "canonical": "automl", "stage_merged": "mature/stable", "variants_unmerged": [{"term": "neural architecture search", "stage": "declining", "burst": -0.0777, "rate_ratio": 0.0}], "canonical_unmerged": {"stage": "emerging", "burst": 0.0823, "rate_ratio": 5.66}}

## Gap candidates (not gap claims)

- Unexplored intersection candidate: federated learning x deep learning (0 co-occurrences, expected 23.67 under independence)
- Unexplored intersection candidate: deep learning x expert systems (0 co-occurrences, expected 19.67 under independence)
- Unexplored intersection candidate: graph neural networks x federated learning (0 co-occurrences, expected 18.81 under independence)
- Unexplored intersection candidate: graph neural networks x expert systems (0 co-occurrences, expected 15.63 under independence)
- Unexplored intersection candidate: automl x deep learning (0 co-occurrences, expected 14.67 under independence)
- Unexplored intersection candidate: graph neural networks x automl (0 co-occurrences, expected 11.66 under independence)
- Unexplored intersection candidate: quantum machine learning x deep learning (0 co-occurrences, expected 10.67 under independence)
- Unexplored intersection candidate: federated learning x expert systems (0 co-occurrences, expected 9.25 under independence)
- Unexplored intersection candidate: quantum machine learning x graph neural networks (0 co-occurrences, expected 8.48 under independence)
- Unexplored intersection candidate: federated learning x automl (0 co-occurrences, expected 6.9 under independence)
- Unexplored intersection candidate: automl x expert systems (0 co-occurrences, expected 5.73 under independence)
- Unexplored intersection candidate: privacy x deep learning (0 co-occurrences, expected 5.67 under independence)
- Unexplored intersection candidate: deep learning x case-based reasoning (0 co-occurrences, expected 5.33 under independence)
- Unexplored intersection candidate: quantum machine learning x federated learning (0 co-occurrences, expected 5.02 under independence)
- Unexplored intersection candidate: graph neural networks x privacy (0 co-occurrences, expected 4.5 under independence)
- Unexplored intersection candidate: graph neural networks x case-based reasoning (0 co-occurrences, expected 4.24 under independence)
- Unexplored intersection candidate: quantum machine learning x expert systems (0 co-occurrences, expected 4.17 under independence)
- Unexplored intersection candidate: quantum machine learning x automl (0 co-occurrences, expected 3.11 under independence)
- Unexplored intersection candidate: theory x robustness (0 co-occurrences, expected 3.02 under independence)
- Unexplored intersection candidate: robustness x survey (0 co-occurrences, expected 2.77 under independence)
- Abandoned-topic candidate: case-based reasoning (last seen 2019, 16 papers)
- Pairs absent with low independence expectation (expected absence, not candidates): 13

Candidates only — a candidate becomes a gap claim only with documented exclusion evidence (search that would have found the work, near-misses and why they do not fill the gap, claim boundary). Pairs absent with low independence expectation are expected absence and are not candidates.

## Coverage and uncertainty

Time span [2016, 2025]; zero-record years in span: none; records rejected for bad year: 0.
Subfields/time ranges absent from the provided corpus cannot support trend or gap claims; absence here is a coverage statement, not a finding.
- Date caliber (online vs issue vs preprint) could not be sensitivity-tested from the materials; year assignments may shift topics by ~1 year.
- Method limits: burst/stage thresholds are stated conventions; citation velocity only partly corrects age bias; alias merges require agent justification from the materials; gap candidates are not gap claims without exclusion evidence; database coverage, language limits, and survivorship (indexed venues only) bound every claim to the provided corpus.

## Claims register

Every quantitative statement above is registered in claims.json with numbers, window, record anchors, method, and tier (supported / candidate / extrapolation). Gap entries remain candidates until exclusion evidence is filled in.
