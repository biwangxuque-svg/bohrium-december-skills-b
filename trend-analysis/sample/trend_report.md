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
| automl | 22 | 17 | 5 | +0.0823 [+0.0391, +0.1376] | 5.66x | 0.01446 | strong | emerging |
| graph neural networks | 120 | 51 | 69 | +0.0562 [-0.0269, +0.1424] | 1.23x | 0.019179 | moderate | growing [plateau] |
| federated learning | 71 | 32 | 39 | +0.0504 [-0.0181, +0.1248] | 1.366x | 0.021804 | moderate | growing [plateau] |
| theory | 36 | 18 | 18 | +0.0423 [-0.0091, +0.1021] | 1.665x | 0.009118 | moderate | growing |
| privacy | 17 | 9 | 8 | +0.0247 [-0.0117, +0.0714] | 1.873x | 0.007262 | weak | growing |
| robustness | 38 | 15 | 23 | +0.0070 [-0.0438, +0.0655] | 1.086x | 0.001087 | weak | mature/stable |
| benchmark | 26 | 9 | 17 | -0.0071 [-0.0492, +0.0427] | 0.881x | -0.001504 | weak | mature/stable |
| survey | 33 | 10 | 23 | -0.0224 [-0.0686, +0.0307] | 0.724x | -0.002906 | weak | declining |
| optimization | 25 | 5 | 20 | -0.0413 [-0.0809, +0.0036] | 0.416x | -0.002434 | weak | declining |
| deep learning | 151 | 52 | 99 | -0.0439 [-0.1301, +0.0463] | 0.874x | -0.003009 | weak | declining |
| case-based reasoning | 16 | 0 | 16 | -0.0565 [-0.0899, -0.0257] | 0.0x | -0.018592 | moderate | declining |
| neural architecture search | 22 | 0 | 22 | -0.0777 [-0.1149, -0.0437] | 0.0x | -0.010203 | moderate | declining |
| expert systems | 59 | 5 | 54 | -0.1614 [-0.2140, -0.1054] | 0.154x | -0.042546 | strong | declining |

Stage criteria: emerging = recent support >= min_recent and rate ratio >= 2 (or no baseline presence) with positive burst, no base-effect flag, and (recent >= 5 or burst CI excludes 0); growing = burst > 0.01; declining = burst < -0.01; otherwise mature/stable; indeterminate_no_baseline when the corpus has no baseline window at all (no direction asserted without a comparison window). Rates are per-record shares within each window, so corpus growth alone cannot create a burst. Signal grades combine burst-CI exclusion of 0, recent support, and source diversity. Share-based stages are always paired with absolute counts above.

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

### emerging (pool 54 papers; terms: automl, quantum machine learning)
- P308 (2022, 372 cit, velocity 93.0) — highest citation velocity in stage
- P121 (2018, 127 cit, velocity 15.875) — earliest work in stage (originator candidate — verify it introduced the method/term before calling it a first)
- P326 (2025, 44 cit, velocity 44.0) — most recent work in stage (current frontier marker)

### growing (pool 212 papers; terms: federated learning, graph neural networks, privacy, theory)
- P009 (2017, 872 cit, velocity 96.889) — highest citation velocity in stage
- P250 (2022, 77 cit, velocity 19.25) — broadest coverage of stage terms
- P001 (2016, 407 cit, velocity 40.7) — earliest work in stage (originator candidate — verify it introduced the method/term before calling it a first)
- P120 (2025, 52 cit, velocity 52.0) — most recent work in stage (current frontier marker)

### mature/stable (pool 64 papers; terms: benchmark, robustness)
- P356 (2017, 889 cit, velocity 98.778) — highest citation velocity in stage
- P155 (2016, 606 cit, velocity 60.6) — earliest work in stage (originator candidate — verify it introduced the method/term before calling it a first)
- P273 (2025, 44 cit, velocity 44.0) — most recent work in stage (current frontier marker)

### declining (pool 278 papers; terms: case-based reasoning, deep learning, expert systems, neural architecture search, optimization, survey)
- P347 (2016, 1121 cit, velocity 112.1) — highest citation velocity in stage
- P297 (2020, 398 cit, velocity 66.333) — broadest coverage of stage terms
- P003 (2016, 291 cit, velocity 29.1) — earliest work in stage (originator candidate — verify it introduced the method/term before calling it a first)
- P449 (2025, 46 cit, velocity 46.0) — most recent work carrying a declining-stage term (latest activity of the declining line)

## Hotspot migration (early / mid / recent rates)

Windows: {'early': [2016, 2018], 'mid': [2019, 2022], 'recent': [2023, 2025]} (totals {'early': 104, 'mid': 179, 'recent': 170}). Rates are per-record shares; direction uses recent-early and recent-mid deltas.

| term | early | mid | recent | Δ recent-early [CI] | Δ recent-mid | direction |
|---|---|---|---|---|---|---|
| expert systems | 0.3173 | 0.1173 | 0.0294 | -0.2879 [-0.3840, -0.1981] | -0.0879 | falling |
| federated learning | 0.0385 | 0.1955 | 0.1882 | +0.1497 [+0.0734, +0.2192] | -0.0073 | rising |
| quantum machine learning | 0.0096 | 0.0223 | 0.1588 | +0.1492 [+0.0854, +0.2121] | +0.1365 | rising |
| graph neural networks | 0.1731 | 0.2849 | 0.3 | +0.1269 [+0.0214, +0.2216] | +0.0151 | rising |
| case-based reasoning | 0.125 | 0.0168 | 0.0 | -0.1250 [-0.2022, -0.0699] | -0.0168 | falling |
| automl | 0.0 | 0.0279 | 0.1 | +0.1000 [+0.0489, +0.1543] | +0.0721 | rising |
| neural architecture search | 0.0769 | 0.0782 | 0.0 | -0.0769 [-0.1445, -0.0335] | -0.0782 | falling |
| theory | 0.0385 | 0.0782 | 0.1059 | +0.0674 [-0.0004, +0.1274] | +0.0277 | rising |
| privacy | 0.0096 | 0.0391 | 0.0529 | +0.0433 [-0.0062, +0.0886] | +0.0138 | rising |
| deep learning | 0.3269 | 0.3631 | 0.3059 | -0.0210 [-0.1357, +0.0891] | -0.0572 | falling |
| optimization | 0.0481 | 0.0838 | 0.0294 | -0.0187 [-0.0806, +0.0278] | -0.0544 | falling |
| robustness | 0.0769 | 0.0838 | 0.0882 | +0.0113 [-0.0643, +0.0756] | +0.0044 | rising |
| benchmark | 0.0481 | 0.067 | 0.0529 | +0.0048 [-0.0597, +0.0572] | -0.0141 | cooling |
| survey | 0.0577 | 0.095 | 0.0588 | +0.0011 [-0.0668, +0.0566] | -0.0362 | cooling |

## Cooling signals (counter-trend watch)

- graph neural networks (growing): saturation plateau: tail share slope decayed to <=25% of overall slope near peak
- federated learning (growing): saturation plateau: tail share slope decayed to <=25% of overall slope near peak
- privacy (growing): positive burst but share-slope CI includes 0: growth not confirmed by slope
- benchmark (mature/stable): recent rate below mid-window rate (delta -0.0141)
- survey (declining): recent rate below mid-window rate (delta -0.0362); share/absolute divergence: share_declining_absolute_rising
- deep learning (declining): share/absolute divergence: share_declining_absolute_rising

## Stage periods (basis: equal thirds of span (no claimed inflection))

### Period 1 (2016-2018, 104 records)
Top terms: deep learning (34, 33%), expert systems (33, 32%), graph neural networks (18, 17%), case-based reasoning (13, 12%), neural architecture search (8, 8%)
- P347 (2016, 1121 cit, velocity 112.1) — highest citation velocity in period
- P001 (2016, 407 cit, velocity 40.7) — earliest record of the period
- P356 (2017, 889 cit, velocity 98.778) — broadest term coverage in period

### Period 2 (2019-2021, 133 records)
Top terms: deep learning (49, 37%), graph neural networks (36, 27%), federated learning (25, 19%), expert systems (18, 14%), neural architecture search (14, 11%)
- P342 (2019, 676 cit, velocity 96.571) — highest citation velocity in period
- P019 (2019, 37 cit, velocity 5.286) — earliest record of the period
- P023 (2019, 383 cit, velocity 54.714) — broadest term coverage in period

### Period 3 (2022-2025, 216 records)
Top terms: deep learning (68, 31%), graph neural networks (66, 31%), federated learning (42, 19%), quantum machine learning (29, 13%), theory (23, 11%)
- P308 (2022, 372 cit, velocity 93.0) — highest citation velocity in period
- P055 (2022, 108 cit, velocity 27.0) — earliest record of the period
- P273 (2025, 44 cit, velocity 44.0) — broadest term coverage in period

## Method evolution

- deep learning: first 2016, last 2025, n=151, declining, direction falling
- graph neural networks: first 2016, last 2025, n=120, growing, direction rising
- optimization: first 2016, last 2025, n=25, declining, direction falling
- federated learning: first 2017, last 2025, n=71, growing, direction rising
- neural architecture search: first 2017, last 2021, n=22, declining, direction falling
- quantum machine learning: first 2018, last 2025, n=32, emerging, direction rising
- Successor candidate: deep learning -> graph neural networks (shared co-terms: benchmark, optimization, robustness, survey, theory)
- Successor candidate: deep learning -> federated learning (shared co-terms: benchmark, optimization, robustness, survey, theory)
- Successor candidate: deep learning -> quantum machine learning (shared co-terms: benchmark, robustness, survey, theory)
- Successor candidate: optimization -> graph neural networks (shared co-terms: deep learning)
- Successor candidate: optimization -> federated learning (shared co-terms: privacy)
- Successor candidate: neural architecture search -> graph neural networks (shared co-terms: robustness, survey, theory)
- Successor candidate: neural architecture search -> federated learning (shared co-terms: robustness, survey, theory)
- Successor candidate: neural architecture search -> quantum machine learning (shared co-terms: robustness, survey, theory)

## Rename candidates (unmerged; confirm first)

- 'case-based reasoning' [2016, 2019] -> 'automl' [2021, 2025]: shared co-terms: ['optimization', 'robustness', 'theory'] (Jaccard 0.75); shared authors: ['Author01', 'Author02', 'Author04']; shared venues: ['AAAI', 'Expert Syst. Appl.', 'ICML']
- 'neural architecture search' [2017, 2021] -> 'automl' [2021, 2025]: shared co-terms: ['robustness', 'survey', 'theory'] (Jaccard 0.75); shared authors: ['Author01', 'Author02', 'Author04']; shared venues: ['AAAI', 'Expert Syst. Appl.', 'ICML']

## Material mining

Mined 453 records from 3 files. Field coverage: {'year': 453, 'title': 453, 'terms': 453, 'authors': 453, 'venue': 453, 'citations': 453, 'date_type': 0, 'quote': 453}.
- No records from `case.json`: 
- No records from `config.json`: 

## Protocol adherence

- search_sources_documented: evidenced_in_materials
- query_documented: not_verifiable_from_materials
- search_date_documented: not_verifiable_from_materials
- inclusion_criteria_documented: not_verifiable_from_materials
- exclusion_criteria_documented: not_verifiable_from_materials
- corpus_accounting_complete: evidenced_in_materials

## Frontier assessment (explicit three-signal rule)

Rule: frontier = growth confirmed (burst CI>0 or share-slope CI>0) AND (novelty: late birth on a >=4-year span, >=70% of the term's records in the recent window with a non-empty baseline window (effective birth), or >=30% recent records with a co-term first seen in the recent window; OR citation: recent mean velocity >=1.2x corpus recent median).

| term | verdict | growth (burst CI) | novelty (first year, new-combo share) | citation (velocity ratio) |
|---|---|---|---|---|
| quantum machine learning | frontier | yes (+0.1412, [0.0885, 0.2044]) | yes (2018, 0.0) | no (1.1573) |
| automl | frontier | yes (+0.0823, [0.0391, 0.1376]) | yes (2021, 0.0) | yes (1.2334) |
| graph neural networks | frontier | yes (+0.0562, [-0.0269, 0.1424]) | no (2016, 0.0) | yes (1.4258) |
| federated learning | frontier | yes (+0.0504, [-0.0181, 0.1248]) | no (2017, 0.0) | yes (1.2946) |
| theory | established_growth | yes (+0.0423, [-0.0091, 0.1021]) | no (2016, 0.0) | no (1.1645) |
| privacy | watch | no (+0.0247, [-0.0117, 0.0714]) | no (2018, 0.0) | yes (1.3862) |
| robustness | watch | no (+0.0070, [-0.0438, 0.0655]) | no (2016, 0.0) | yes (1.2899) |
| benchmark | watch | no (-0.0071, [-0.0492, 0.0427]) | no (2016, 0.0) | yes (1.5141) |
| survey | watch | no (-0.0224, [-0.0686, 0.0307]) | no (2016, 0.0) | yes (1.5913) |
| optimization | watch | no (-0.0413, [-0.0809, 0.0036]) | no (2016, 0.0) | yes (1.2762) |
| deep learning | not_frontier | no (-0.0439, [-0.1301, 0.0463]) | no (2016, 0.0) | no (1.0321) |
| case-based reasoning | not_frontier | no (-0.0565, [-0.0899, -0.0257]) | no (2016, 0.0) | no (None) |
| neural architecture search | not_frontier | no (-0.0777, [-0.1149, -0.0437]) | no (2017, 0.0) | no (None) |
| expert systems | not_frontier | no (-0.1614, [-0.214, -0.1054]) | no (2016, 0.0) | no (1.0063) |

## Evolution chains (merge / split / succession)

- rename_chain: 'case-based reasoning' -> 'automl' around 2021 (shared co-terms: ['optimization', 'robustness', 'theory'] (Jaccard 0.75); shared authors: ['Author01', 'Author02', 'Author04']; shared venues: ['AAAI', 'Expert Syst. Appl.', 'ICML'])
- rename_chain: 'neural architecture search' -> 'automl' around 2021 (shared co-terms: ['robustness', 'survey', 'theory'] (Jaccard 0.75); shared authors: ['Author01', 'Author02', 'Author04']; shared venues: ['AAAI', 'Expert Syst. Appl.', 'ICML'])
- succession_chain: 'deep learning' -> 'graph neural networks' around 2016 (shared co-terms: ['benchmark', 'optimization', 'robustness', 'survey', 'theory'])
- succession_chain: 'deep learning' -> 'federated learning' around 2017 (shared co-terms: ['benchmark', 'optimization', 'robustness', 'survey', 'theory'])
- succession_chain: 'deep learning' -> 'quantum machine learning' around 2018 (shared co-terms: ['benchmark', 'robustness', 'survey', 'theory'])
- succession_chain: 'optimization' -> 'graph neural networks' around 2016 (shared co-terms: ['deep learning'])
- succession_chain: 'optimization' -> 'federated learning' around 2017 (shared co-terms: ['privacy'])
- succession_chain: 'neural architecture search' -> 'graph neural networks' around 2016 (shared co-terms: ['robustness', 'survey', 'theory'])
- succession_chain: 'neural architecture search' -> 'federated learning' around 2017 (shared co-terms: ['robustness', 'survey', 'theory'])
- succession_chain: 'neural architecture search' -> 'quantum machine learning' around 2018 (shared co-terms: ['robustness', 'survey', 'theory'])
- merge candidate ['federated learning', 'privacy']: co-term Jaccard 0.0 -> 0.5714; shared late co-terms ['benchmark', 'optimization', 'robustness', 'theory']
- split candidate 'theory': co-term Jaccard early-vs-late 0.2222; late clusters [['deep learning', 'graph neural networks'], ['federated learning', 'privacy']]

All chains are mechanical candidates; confirm by reading before narrating as fact.

## Evolution driver hypotheses (when + alongside what)

- 'benchmark' changed at 2018 (rate 0.0794 -> 0.0538): venues entering after the change: ['AAAI', 'Expert Syst. Appl.', 'ICML', 'JMLR']; 24 authors first appear on this topic after the change (e.g. ['Author01', 'Author02', 'Author03']); co-terms gained: ['federated learning', 'graph neural networks', 'privacy', 'quantum machine learning'] [hypothesized — upgrade only with material evidence]
- 'case-based reasoning' changed at 2018 (rate 0.1429 -> 0.0179): venues entering after the change: ['KBS', 'arXiv']; 8 authors first appear on this topic after the change (e.g. ['Author02', 'Author22', 'Author26']); co-terms lost: ['optimization', 'robustness', 'theory'] [hypothesized — upgrade only with material evidence]
- 'deep learning' changed at 2023 (rate 0.3498 -> 0.3059): no mechanical correlate observed [hypothesized — upgrade only with material evidence]
- 'expert systems' changed at 2018 (rate 0.3651 -> 0.0923): venues entering after the change: ['Nature Mach. Intell.', 'arXiv']; 9 authors first appear on this topic after the change (e.g. ['Author09', 'Author10', 'Author13']); co-terms gained: ['theory']; co-terms lost: ['optimization'] [hypothesized — upgrade only with material evidence]
- 'graph neural networks' changed at 2018 (rate 0.1587 -> 0.2821): venues entering after the change: ['KBS']; 20 authors first appear on this topic after the change (e.g. ['Author03', 'Author07', 'Author08']); co-terms gained: ['benchmark', 'optimization', 'robustness'] [hypothesized — upgrade only with material evidence]
- 'optimization' changed at 2023 (rate 0.0707 -> 0.0294): 2 authors first appear on this topic after the change (e.g. ['Author14', 'Author22']); co-terms gained: ['automl']; co-terms lost: ['case-based reasoning', 'expert systems', 'federated learning', 'privacy'] [hypothesized — upgrade only with material evidence]
- 'quantum machine learning' changed at 2024 (rate 0.0328 -> 0.178): venues entering after the change: ['Nature Mach. Intell.', 'arXiv']; 17 authors first appear on this topic after the change (e.g. ['Author01', 'Author04', 'Author05']); co-terms gained: ['robustness'] [hypothesized — upgrade only with material evidence]
- 'robustness' changed at 2020 (rate 0.0541 -> 0.0984): venues entering after the change: ['JMLR', 'KBS', 'Nature Mach. Intell.', 'arXiv']; 24 authors first appear on this topic after the change (e.g. ['Author02', 'Author04', 'Author05']); co-terms gained: ['automl', 'federated learning', 'graph neural networks', 'privacy', 'quantum machine learning']; co-terms lost: ['case-based reasoning', 'neural architecture search'] [hypothesized — upgrade only with material evidence]
- 'survey' changed at 2018 (rate 0.0952 -> 0.0692): venues entering after the change: ['Expert Syst. Appl.', 'Nature Mach. Intell.', 'arXiv']; 22 authors first appear on this topic after the change (e.g. ['Author03', 'Author04', 'Author05']); co-terms gained: ['automl', 'federated learning', 'neural architecture search', 'quantum machine learning'] [hypothesized — upgrade only with material evidence]
- 'theory' changed at 2020 (rate 0.0405 -> 0.0984): venues entering after the change: ['AAAI', 'KBS', 'Nature Mach. Intell.', 'NeurIPS']; 22 authors first appear on this topic after the change (e.g. ['Author02', 'Author03', 'Author05']); co-terms gained: ['automl', 'federated learning', 'privacy', 'quantum machine learning']; co-terms lost: ['case-based reasoning', 'expert systems', 'neural architecture search'] [hypothesized — upgrade only with material evidence]

## Baseline comparison (verifiable gain)

Naive frontier by raw count: ['deep learning', 'graph neural networks', 'federated learning', 'expert systems']. Skill frontiers (three-signal rule): ['automl', 'federated learning', 'graph neural networks', 'quantum machine learning']. Naive representatives by total citations: ['P347', 'P344', 'P329', 'P170', 'P356'].

- 'privacy' (baseline_false_emerging): baseline emerging (raw count ratio 2.625x) vs skill growing (burst +0.0247, CI [-0.0117, 0.0714]) — share burst CI includes 0: growth not separable from fluctuation
- 'theory' (baseline_false_emerging): baseline emerging (raw count ratio 2.333x) vs skill growing (burst +0.0423, CI [-0.0091, 0.1021]) — share burst CI includes 0: growth not separable from fluctuation

## Source composition by period (coverage breaks)

- early [2016, 2018]: 104 records; sources {'records.json': 104}; top venues {'JMLR': 17, 'ICML': 15, 'AAAI': 15, 'Expert Syst. Appl.': 15, 'NeurIPS': 14}
- mid [2019, 2021]: 133 records; sources {'records.json': 133}; top venues {'NeurIPS': 25, 'AAAI': 17, 'JMLR': 17, 'Nature Mach. Intell.': 17, 'KBS': 16}
- recent [2022, 2025]: 216 records; sources {'records.json': 216}; top venues {'NeurIPS': 30, 'JMLR': 30, 'Expert Syst. Appl.': 29, 'KBS': 28, 'Nature Mach. Intell.': 27}

## Forecasts (extrapolations, not findings)

Corpus (OLS linear extrapolation on yearly counts, fitted [2016, 2025]):
- 2026: 62.3339 (95% PI [55.1577, 69.5102])
- 2027: 65.4309 (95% PI [57.9072, 72.9546])
- 2028: 68.5279 (95% PI [60.6181, 76.4376])
- quantum machine learning share [data_supported_extrapolation]: 2026: 0.1743 [0.0747, 0.2739]; 2027: 0.1953 [0.0908, 0.2997]; 2028: 0.2162 [0.1064, 0.326]
- automl share [data_supported_extrapolation]: 2026: 0.1198 [0.0568, 0.1829]; 2027: 0.1343 [0.0682, 0.2004]; 2028: 0.1487 [0.0792, 0.2183]
- graph neural networks share [data_supported_extrapolation]: 2026: 0.3612 [0.2693, 0.453]; 2027: 0.3803 [0.2841, 0.4766]; 2028: 0.3995 [0.2983, 0.5007]
- federated learning share [data_supported_extrapolation]: 2026: 0.264 [0.1184, 0.4096]; 2027: 0.2858 [0.1332, 0.4385]; 2028: 0.3076 [0.1471, 0.4681]
- theory share [data_supported_extrapolation]: 2026: 0.1254 [0.0332, 0.2177]; 2027: 0.1346 [0.0378, 0.2313]; 2028: 0.1437 [0.042, 0.2454]
- privacy share [qualitative_scenario]: 2026: 0.0726 [0.0, 0.1525]; 2027: 0.0799 [0.0, 0.1636]; 2028: 0.0871 [0.0, 0.1752]
- robustness share [qualitative_scenario]: 2026: 0.0912 [0.0, 0.2578]; 2027: 0.0923 [0.0, 0.267]; 2028: 0.0934 [0.0, 0.2771]
- benchmark share [qualitative_scenario]: 2026: 0.0505 [0.0, 0.1591]; 2027: 0.049 [0.0, 0.1629]; 2028: 0.0475 [0.0, 0.1672]
- survey share [qualitative_scenario]: 2026: 0.059 [0.0, 0.2034]; 2027: 0.0561 [0.0, 0.2075]; 2028: 0.0532 [0.0, 0.2123]
- optimization share [qualitative_scenario]: 2026: 0.0435 [0.0, 0.1418]; 2027: 0.0411 [0.0, 0.1442]; 2028: 0.0386 [0.0, 0.147]
- deep learning share [qualitative_scenario]: 2026: 0.3177 [0.2244, 0.411]; 2027: 0.3147 [0.2168, 0.4125]; 2028: 0.3117 [0.2088, 0.4145]
- case-based reasoning share [data_supported_extrapolation]: 2026: 0.0 [0.0, 0.0331]; 2027: 0.0 [0.0, 0.0189]; 2028: 0.0 [0.0, 0.0052]
- neural architecture search share [qualitative_scenario]: 2026: 0.0 [0.0, 0.1435]; 2027: 0.0 [0.0, 0.1404]; 2028: 0.0 [0.0, 0.1382]
- expert systems share [data_supported_extrapolation]: 2026: 0.0 [0.0, 0.0406]; 2027: 0.0 [0.0, 0.0039]; 2028: 0.0 [0.0, 0.0]

Forecast grades: data_supported_extrapolation = interval forecast with slope CI excluding 0; qualitative_scenario = bounded direction statement without invented magnitudes; indeterminable = no defensible direction at current support. Forecasts assume unchanged corpus coverage, inclusion rules, and term definitions; intervals do not cover regime change.
Corpus forecast invalidation conditions: a coverage break (new source/backfile) enters the corpus; the next two yearly counts fall outside the 95% prediction interval on the same side; inclusion rules or date caliber change.
Forecast backtest (fit [2016, 2023], holdout [2024, 2025]): 95% PI coverage 0.8 over 30 predictions. PI coverage near 0.95 supports the interval method on this corpus; low coverage means the forecasts' intervals are overconfident and grades should be read down.
- backtest corpus 2024: predicted 54.36 PI [45.9837, 62.7326], actual 57 (inside PI, abs error 2.64)
- backtest corpus 2025: predicted 57.13 PI [48.1586, 66.1053], actual 61 (inside PI, abs error 3.87)

## Counter-evidence

- declining_topic: {"kind": "declining_topic", "term": "survey", "burst": -0.0224, "burst_ci95": [-0.0686, 0.0307], "recent_count": 10, "baseline_count": 23}
- share_absolute_divergence: {"kind": "share_absolute_divergence", "term": "survey", "divergence": "share_declining_absolute_rising", "burst": -0.0224}
- declining_topic: {"kind": "declining_topic", "term": "optimization", "burst": -0.0413, "burst_ci95": [-0.0809, 0.0036], "recent_count": 5, "baseline_count": 20}
- declining_topic: {"kind": "declining_topic", "term": "deep learning", "burst": -0.0439, "burst_ci95": [-0.1301, 0.0463], "recent_count": 52, "baseline_count": 99}
- share_absolute_divergence: {"kind": "share_absolute_divergence", "term": "deep learning", "divergence": "share_declining_absolute_rising", "burst": -0.0439}
- declining_topic: {"kind": "declining_topic", "term": "case-based reasoning", "burst": -0.0565, "burst_ci95": [-0.0899, -0.0257], "recent_count": 0, "baseline_count": 16}
- declining_topic: {"kind": "declining_topic", "term": "neural architecture search", "burst": -0.0777, "burst_ci95": [-0.1149, -0.0437], "recent_count": 0, "baseline_count": 22}
- declining_topic: {"kind": "declining_topic", "term": "expert systems", "burst": -0.1614, "burst_ci95": [-0.214, -0.1054], "recent_count": 5, "baseline_count": 54}
- cooling_signal: {"kind": "cooling_signal", "term": "graph neural networks", "signals": ["saturation plateau: tail share slope decayed to <=25% of overall slope near peak"]}
- cooling_signal: {"kind": "cooling_signal", "term": "federated learning", "signals": ["saturation plateau: tail share slope decayed to <=25% of overall slope near peak"]}
- cooling_signal: {"kind": "cooling_signal", "term": "privacy", "signals": ["positive burst but share-slope CI includes 0: growth not confirmed by slope"]}
- cooling_signal: {"kind": "cooling_signal", "term": "benchmark", "signals": ["recent rate below mid-window rate (delta -0.0141)"]}
- cooling_signal: {"kind": "cooling_signal", "term": "survey", "signals": ["recent rate below mid-window rate (delta -0.0362)", "share/absolute divergence: share_declining_absolute_rising"]}
- cooling_signal: {"kind": "cooling_signal", "term": "deep learning", "signals": ["share/absolute divergence: share_declining_absolute_rising"]}
- counter_records: {"kind": "counter_records", "term": "quantum machine learning", "counter_kind": "baseline_records_predating_the_rise", "record_ids": ["P121", "P122", "P123", "P124", "P125"]}
- counter_records: {"kind": "counter_records", "term": "automl", "counter_kind": "baseline_records_predating_the_rise", "record_ids": ["P305", "P306", "P307", "P308", "P309"]}
- counter_records: {"kind": "counter_records", "term": "graph neural networks", "counter_kind": "baseline_records_predating_the_rise", "record_ids": ["P001", "P002", "P003", "P004", "P005"]}
- counter_records: {"kind": "counter_records", "term": "federated learning", "counter_kind": "baseline_records_predating_the_rise", "record_ids": ["P212", "P213", "P214", "P215", "P216"]}
- counter_records: {"kind": "counter_records", "term": "theory", "counter_kind": "baseline_records_predating_the_rise", "record_ids": ["P001", "P016", "P032", "P035", "P050"]}
- counter_records: {"kind": "counter_records", "term": "privacy", "counter_kind": "baseline_records_predating_the_rise", "record_ids": ["P215", "P218", "P228", "P231", "P243"]}
- counter_records: {"kind": "counter_records", "term": "survey", "counter_kind": "recent_records_against_the_decline", "record_ids": ["P092", "P108", "P131", "P143", "P146"]}
- counter_records: {"kind": "counter_records", "term": "optimization", "counter_kind": "recent_records_against_the_decline", "record_ids": ["P081", "P102", "P120", "P317", "P433"]}
- counter_records: {"kind": "counter_records", "term": "deep learning", "counter_kind": "recent_records_against_the_decline", "record_ids": ["P072", "P082", "P083", "P088", "P090"]}
- counter_records: {"kind": "counter_records", "term": "expert systems", "counter_kind": "recent_records_against_the_decline", "record_ids": ["P207", "P208", "P209", "P210", "P211"]}
- rename_candidate_unmerged: {"kind": "rename_candidate_unmerged", "early_term": "case-based reasoning", "late_term": "automl", "similarity_evidence": ["shared co-terms: ['optimization', 'robustness', 'theory'] (Jaccard 0.75)", "shared authors: ['Author01', 'Author02', 'Author04']", "shared venues: ['AAAI', 'Expert Syst. Appl.', 'ICML']"]}
- rename_candidate_unmerged: {"kind": "rename_candidate_unmerged", "early_term": "neural architecture search", "late_term": "automl", "similarity_evidence": ["shared co-terms: ['robustness', 'survey', 'theory'] (Jaccard 0.75)", "shared authors: ['Author01', 'Author02', 'Author04']", "shared venues: ['AAAI', 'Expert Syst. Appl.', 'ICML']"]}

## Gap candidates (not gap claims)

- Unexplored intersection candidate: federated learning x deep learning (0 co-occurrences, expected 23.67 under independence)
- Unexplored intersection candidate: deep learning x expert systems (0 co-occurrences, expected 19.67 under independence)
- Unexplored intersection candidate: graph neural networks x federated learning (0 co-occurrences, expected 18.81 under independence)
- Unexplored intersection candidate: graph neural networks x expert systems (0 co-occurrences, expected 15.63 under independence)
- Unexplored intersection candidate: quantum machine learning x deep learning (0 co-occurrences, expected 10.67 under independence)
- Unexplored intersection candidate: federated learning x expert systems (0 co-occurrences, expected 9.25 under independence)
- Unexplored intersection candidate: quantum machine learning x graph neural networks (0 co-occurrences, expected 8.48 under independence)
- Unexplored intersection candidate: automl x deep learning (0 co-occurrences, expected 7.33 under independence)
- Unexplored intersection candidate: deep learning x neural architecture search (0 co-occurrences, expected 7.33 under independence)
- Unexplored intersection candidate: automl x graph neural networks (0 co-occurrences, expected 5.83 under independence)
- Unexplored intersection candidate: graph neural networks x neural architecture search (0 co-occurrences, expected 5.83 under independence)
- Unexplored intersection candidate: privacy x deep learning (0 co-occurrences, expected 5.67 under independence)
- Unexplored intersection candidate: deep learning x case-based reasoning (0 co-occurrences, expected 5.33 under independence)
- Unexplored intersection candidate: quantum machine learning x federated learning (0 co-occurrences, expected 5.02 under independence)
- Unexplored intersection candidate: graph neural networks x privacy (0 co-occurrences, expected 4.5 under independence)
- Unexplored intersection candidate: graph neural networks x case-based reasoning (0 co-occurrences, expected 4.24 under independence)
- Unexplored intersection candidate: quantum machine learning x expert systems (0 co-occurrences, expected 4.17 under independence)
- Unexplored intersection candidate: automl x federated learning (0 co-occurrences, expected 3.45 under independence)
- Unexplored intersection candidate: federated learning x neural architecture search (0 co-occurrences, expected 3.45 under independence)
- Unexplored intersection candidate: theory x robustness (0 co-occurrences, expected 3.02 under independence)
- Abandoned-topic candidate: case-based reasoning (last seen 2019, 16 papers)
- Abandoned-topic candidate: neural architecture search (last seen 2021, 22 papers)
- Pairs absent with low independence expectation (expected absence, not candidates): 21

Candidates only — a candidate becomes a gap claim only with documented exclusion evidence (search that would have found the work, near-misses and why they do not fill the gap, claim boundary). Pairs absent with low independence expectation are expected absence and are not candidates.

## Coverage and uncertainty

Time span [2016, 2025]; zero-record years in span: none; records rejected for bad year: 0.
Subfields/time ranges absent from the provided corpus cannot support trend or gap claims; absence here is a coverage statement, not a finding.
- Date caliber (online vs issue vs preprint) could not be sensitivity-tested from the materials; year assignments may shift topics by ~1 year.
- Method limits: burst/stage thresholds are stated conventions; citation velocity only partly corrects age bias; alias merges require agent justification from the materials; gap candidates are not gap claims without exclusion evidence; database coverage, language limits, and survivorship (indexed venues only) bound every claim to the provided corpus.

## Claims register

Every quantitative statement above is registered in claims.json with numbers, window, record anchors, method, and tier (supported / candidate / extrapolation). Gap entries remain candidates until exclusion evidence is filled in.
