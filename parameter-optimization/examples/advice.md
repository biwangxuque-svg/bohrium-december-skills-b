# 实验参数优化建议 (script output)

- Response: yield_pct (%), direction: maximize
- Mode: normal; strategy: response-surface sequential: surrogate-guided exploitation of the predicted optimum plus maximin exploration; converges fastest per run but every prediction is band-limited to the observed region and must be confirmed by real runs
- Runs: 18 feasible / 19 total (every input row is in evidence_table.json with a disposition)

## 实验方案 (experiment plan)

### Parameter inventory

- **temperature_C** (°C, continuous, basis provided): [120, 220]
- **time_min** (min, continuous, basis provided): [10, 60]
- **catalyst_g_L** (g/L, continuous, basis provided): [0.5, 4.0]

Feasible region: 0.9488 of sampled points feasible; per-parameter feasible range: {'temperature_C': [120.0, 220.0], 'time_min': [10.0, 60.0], 'catalyst_g_L': [0.5, 4.0]}

Best observed: R07 (prior_runs.csv:row8) {'temperature_C': 150.0, 'time_min': 40.0, 'catalyst_g_L': 1.5} → 73.72

### Recommendations

- **REC-01** [exploit/surrogate] {'temperature_C': 175.0, 'time_min': 40.0, 'catalyst_g_L': 2.5} — cost 380.0, predicted 96.9345 band [95.046, 98.823], gain vs best 23.2145 (above_noise); anchors ['R12', 'R15', 'R11']; risks: surrogate_overfit_suspect: prediction exceeds the best observed response by more than 2x LOO RMSE; do not quote the predicted value without confirmation runs
- **REC-02** [exploit/surrogate] {'temperature_C': 175.0, 'time_min': 45.0, 'catalyst_g_L': 2.5} — cost 392.5, predicted 83.519 band [81.6305, 85.4075], gain vs best 9.799 (above_noise); anchors ['R15', 'R16', 'R12']; risks: surrogate_overfit_suspect: prediction exceeds the best observed response by more than 2x LOO RMSE; do not quote the predicted value without confirmation runs
- **REC-03** [exploit/surrogate] {'temperature_C': 170.0, 'time_min': 40.0, 'catalyst_g_L': 2.5} — cost 380.0, predicted 95.903 band [94.0145, 97.7915], gain vs best 22.183 (above_noise); anchors ['R12', 'R11', 'R15']; risks: surrogate_overfit_suspect: prediction exceeds the best observed response by more than 2x LOO RMSE; do not quote the predicted value without confirmation runs
- **REC-04** [explore/exploration] {'temperature_C': 120.0, 'time_min': 60.0, 'catalyst_g_L': 4.0} — cost 490.0, predicted None band None, gain vs best None (no_gain_claim); anchors ['R16', 'R13', 'R12']; risks: extrapolation: outside observed parameter range; no surrogate prediction claimed; boundary value: temperature_C at domain edge; true optimum may lie outside (domain extension needs confirmation); boundary value: time_min at domain edge; true optimum may lie outside (domain extension needs confirmation); boundary value: catalyst_g_L at domain edge; true optimum may lie outside (domain extension needs confirmation)
- **REC-05** [explore/exploration] {'temperature_C': 220.0, 'time_min': 55.0, 'catalyst_g_L': 0.5} — cost 337.5, predicted None band None, gain vs best None (no_gain_claim); anchors ['R04', 'R15', 'R03']; risks: extrapolation: outside observed parameter range; no surrogate prediction claimed; boundary value: temperature_C at domain edge; true optimum may lie outside (domain extension needs confirmation); boundary value: catalyst_g_L at domain edge; true optimum may lie outside (domain extension needs confirmation)
- **REC-06** [explore/exploration] {'temperature_C': 210.0, 'time_min': 10.0, 'catalyst_g_L': 3.0} — cost 325.0, predicted None band None, gain vs best None (no_gain_claim); anchors ['R18', 'R14', 'R04']; risks: extrapolation: outside observed parameter range; no surrogate prediction claimed; near constraint boundary: 'thermal safety: T + 10*c <= 240' slack 0.0; boundary value: time_min at domain edge; true optimum may lie outside (domain extension needs confirmation)

Cost: spent 5925.0 CNY, batch 2305.0, budget 12000, remaining 3770.0.

## 依据与风险 (evidence & risks)

- **temperature_C**: non-monotone (interior peak/valley possible); bins [{'bin': [130.0, 150.0], 'n': 13, 'mean_response': 7.8177, 'run_ids': ['R01', 'R02', 'R05', 'R06', 'R07', 'R08', 'R09', 'R10', 'R11', 'R12', 'R13', 'R16', 'R17']}, {'bin': [150.0, 170.0], 'n': 3, 'mean_response': 30.98, 'run_ids': ['R03', 'R15', 'R18']}, {'bin': [170.0, 190.0], 'n': 2, 'mean_response': 9.305, 'run_ids': ['R04', 'R14']}]
- **time_min**: insufficient (bins too thin for a trend claim); bins [{'bin': [20.0, 20.0], 'n': 1, 'mean_response': -120.76, 'run_ids': ['R05']}, {'bin': [25.0, 25.0], 'n': 4, 'mean_response': -31.3175, 'run_ids': ['R13', 'R14', 'R17', 'R18']}, {'bin': [30.0, 30.0], 'n': 9, 'mean_response': 26.6444, 'run_ids': ['R01', 'R02', 'R03', 'R04', 'R06', 'R09', 'R10', 'R11', 'R12']}, {'bin': [40.0, 40.0], 'n': 1, 'mean_response': 73.72, 'run_ids': ['R07']}, {'bin': [45.0, 45.0], 'n': 2, 'mean_response': 61.55, 'run_ids': ['R15', 'R16']}, {'bin': [50.0, 50.0], 'n': 1, 'mean_response': 22.59, 'run_ids': ['R08']}]
- **catalyst_g_L**: insufficient (bins too thin for a trend claim); bins [{'bin': [1.0, 1.0], 'n': 1, 'mean_response': 17.03, 'run_ids': ['R09']}, {'bin': [1.5, 1.5], 'n': 12, 'mean_response': 11.2992, 'run_ids': ['R01', 'R02', 'R03', 'R04', 'R05', 'R06', 'R07', 'R08', 'R10', 'R14', 'R15', 'R17']}, {'bin': [2.0, 2.0], 'n': 2, 'mean_response': 42.2, 'run_ids': ['R11', 'R16']}, {'bin': [2.5, 2.5], 'n': 1, 'mean_response': 35.3, 'run_ids': ['R12']}, {'bin': [3.0, 3.0], 'n': 2, 'mean_response': -29.57, 'run_ids': ['R13', 'R18']}]
- Noise: {'replicate_groups': [{'run_ids': ['R02', 'R06', 'R10'], 'responses': [26.39, 27.42, 26.53], 'spread': 1.03}], 'pooled_sd': 0.5587, 'basis': 'identical settings'}
- Surrogate: quadratic (ridge 1e-6) on normalized parameters, LOO RMSE=1.8885, optimum {'temperature_C': 175.0, 'time_min': 40.0, 'catalyst_g_L': 2.5} → 96.9345, boundary []

### Candidate plans

- **plan_A_conservative**: feasible=True, violations=[], predicted=77.9118 band=[76.0233, 79.8003], verdict=evaluate
- **plan_B_aggressive**: feasible=False, violations=["constraint 'thermal safety: T + 10*c <= 240' violated: 245 > 240.0"], predicted=None band=None, verdict=reject_infeasible
- **plan_C_unsafe**: feasible=False, violations=["constraint 'thermal safety: T + 10*c <= 240' violated: 250 > 240.0"], predicted=None band=None, verdict=reject_infeasible

## 确认项 (confirmation items)

- Safety: confirm every recommended point against current equipment/material/safety limits before running
- Equipment availability: confirm booking/availability for the validation batch
- Expert review: any domain extension beyond the declared intervals requires expert confirmation
- Response measurement: confirm the response method and acceptable fluctuation stated in the case material

Validation designs with explicit run matrices: see validation_plan.md.
