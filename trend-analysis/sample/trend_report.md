# Trend analysis — computed tables

Corpus: 453 records used, 0 rejected (see problems). Span 2016–2025. Recent window [2023, 2025], baseline [2016, 2022].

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

CAGR (first→last nonzero year): 0.0861. Candidate inflections (smoothed sign change): none.

## Terms by burst (recent rate − baseline rate)

| term | total | recent | baseline | burst | ratio | first | stage |
|---|---|---|---|---|---|---|---|
| quantum machine learning | 32 | 27 | 5 | +0.1412 | 8.989× | 2018 | emerging |
| graph neural networks | 120 | 51 | 69 | +0.0562 | 1.23× | 2016 | growing |
| federated learning | 71 | 32 | 39 | +0.0504 | 1.366× | 2017 | growing |
| theory | 36 | 18 | 18 | +0.0423 | 1.665× | 2016 | growing |
| privacy | 17 | 9 | 8 | +0.0247 | 1.873× | 2018 | growing |
| robustness | 38 | 15 | 23 | +0.0070 | 1.086× | 2016 | mature/stable |
| automl | 44 | 17 | 27 | +0.0046 | 1.048× | 2017 | mature/stable |
| benchmark | 26 | 9 | 17 | -0.0071 | 0.881× | 2016 | mature/stable |
| survey | 33 | 10 | 23 | -0.0224 | 0.724× | 2016 | declining |
| optimization | 25 | 5 | 20 | -0.0413 | 0.416× | 2016 | declining |
| deep learning | 151 | 52 | 99 | -0.0439 | 0.874× | 2016 | declining |
| case-based reasoning | 16 | 0 | 16 | -0.0565 | 0.0× | 2016 | declining |
| expert systems | 59 | 5 | 54 | -0.1614 | 0.154× | 2016 | declining |

Stage criteria: emerging = recent support ≥ min_recent and rate ratio ≥ 2 (or no baseline presence) with positive burst; growing = burst > 0.01; declining = burst < −0.01; otherwise mature/stable. Rates are per-record shares within each window, so corpus growth alone cannot create a burst.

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
- P121 (2018, 127 cit, velocity 15.875) — earliest work in stage (originator candidate)
- P148 (2025, 3 cit, velocity 3.0) — most recent work in stage (current frontier marker)

### growing (pool 212 papers; terms: federated learning, graph neural networks, privacy, theory)
- P009 (2017, 872 cit, velocity 96.889) — highest citation velocity in stage
- P250 (2022, 77 cit, velocity 19.25) — broadest coverage of stage terms
- P001 (2016, 407 cit, velocity 40.7) — earliest work in stage (originator candidate)
- P106 (2025, 1 cit, velocity 1.0) — most recent work in stage (current frontier marker)

### mature/stable (pool 105 papers; terms: automl, benchmark, robustness)
- P356 (2017, 889 cit, velocity 98.778) — highest citation velocity in stage
- P287 (2018, 422 cit, velocity 52.75) — broadest coverage of stage terms
- P155 (2016, 606 cit, velocity 60.6) — earliest work in stage (originator candidate)
- P106 (2025, 1 cit, velocity 1.0) — most recent work in stage (current frontier marker)

### declining (pool 258 papers; terms: case-based reasoning, deep learning, expert systems, optimization, survey)
- P347 (2016, 1121 cit, velocity 112.1) — highest citation velocity in stage
- P334 (2017, 515 cit, velocity 57.222) — broadest coverage of stage terms
- P003 (2016, 291 cit, velocity 29.1) — earliest work in stage (originator candidate)
- P112 (2025, 2 cit, velocity 2.0) — most recent work in stage (current frontier marker)

## Gap candidates (not gap claims)

- Unexplored intersection candidate: graph neural networks × quantum machine learning (0 co-occurrences)
- Unexplored intersection candidate: federated learning × quantum machine learning (0 co-occurrences)
- Unexplored intersection candidate: privacy × quantum machine learning (0 co-occurrences)
- Unexplored intersection candidate: automl × quantum machine learning (0 co-occurrences)
- Unexplored intersection candidate: optimization × quantum machine learning (0 co-occurrences)
- Unexplored intersection candidate: deep learning × quantum machine learning (0 co-occurrences)
- Unexplored intersection candidate: case-based reasoning × quantum machine learning (0 co-occurrences)
- Unexplored intersection candidate: expert systems × quantum machine learning (0 co-occurrences)
- Unexplored intersection candidate: federated learning × graph neural networks (0 co-occurrences)
- Unexplored intersection candidate: graph neural networks × privacy (0 co-occurrences)
- Unexplored intersection candidate: automl × graph neural networks (0 co-occurrences)
- Unexplored intersection candidate: case-based reasoning × graph neural networks (0 co-occurrences)
- Unexplored intersection candidate: expert systems × graph neural networks (0 co-occurrences)
- Unexplored intersection candidate: automl × federated learning (0 co-occurrences)
- Unexplored intersection candidate: deep learning × federated learning (0 co-occurrences)
- Unexplored intersection candidate: case-based reasoning × federated learning (0 co-occurrences)
- Unexplored intersection candidate: expert systems × federated learning (0 co-occurrences)
- Unexplored intersection candidate: robustness × theory (0 co-occurrences)
- Unexplored intersection candidate: benchmark × theory (0 co-occurrences)
- Unexplored intersection candidate: survey × theory (0 co-occurrences)
- Abandoned-topic candidate: case-based reasoning (last seen 2019, 16 papers)

Candidates only — verify with documented exclusion search before claiming a research gap.
