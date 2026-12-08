# Parameter optimization advice (script output)

- Response: yield_pct (%), direction: maximize
- Runs: 19 usable / 19 total, 18 feasible
- Infeasible prior runs (excluded from analysis): [18]

## Per-parameter summaries

- **temperature_C** (°C): domain [120, 220]; observed [130.0, 190.0], coverage 0.6, Pearson r=0.17, value at best run 150.0
- **time_min** (min): domain [10, 60]; observed [20.0, 50.0], coverage 0.6, Pearson r=0.697, value at best run 40.0
- **catalyst_g_L** (g/L): domain [0.5, 4.0]; observed [1.0, 3.0], coverage 0.571, Pearson r=-0.165, value at best run 1.5

## Best observed

Run #6: {'temperature_C': 150.0, 'time_min': 40.0, 'catalyst_g_L': 1.5} → yield_pct=73.72 (cost 340.0)

## Surrogate

quadratic (ridge 1e-6) on normalized parameters; n=18, LOO RMSE=1.8885. Predicted optimum {'temperature_C': 175.0, 'time_min': 40.0, 'catalyst_g_L': 2.5} → 96.9345. Boundary parameters: none. Extrapolation: within observed region.

## Candidate plans

- **plan_A_conservative**: feasible=True, cost=347.5, predicted=77.9118 band=[76.0233, 79.8003], extrapolation: within observed region
- **plan_B_aggressive**: feasible=False, violations=["constraint 'thermal safety: T + 10*c <= 240' violated: 245 > 240.0"], cost=445.0, predicted=None band=None, extrapolation: infeasible
- **plan_C_unsafe**: feasible=False, violations=["constraint 'thermal safety: T + 10*c <= 240' violated: 250 > 240.0"], cost=400.0, predicted=None band=None, extrapolation: infeasible

## Next batch

1. [exploit] {'temperature_C': 175.0, 'time_min': 40.0, 'catalyst_g_L': 2.5} — cost 380.0, predicted 96.9345 band [95.046, 98.823], gain vs best observed 23.2145, extrapolation: within observed region. Surrogate optimum: directly tests the predicted best settings; if the measured response falls outside the prediction band, the surrogate is wrong here and the search re-centers on observed data.
2. [exploit] {'temperature_C': 170.0, 'time_min': 40.0, 'catalyst_g_L': 2.5} — cost 380.0, predicted 95.903 band [94.0145, 97.7915], gain vs best observed 22.183, extrapolation: within observed region. Near-optimum probe: brackets the predicted optimum so the next fit can tell a peak from a slope; a better response here shifts the recommendation toward this side.
3. [exploit] {'temperature_C': 180.0, 'time_min': 40.0, 'catalyst_g_L': 2.25} — cost 370.0, predicted 96.7845 band [94.896, 98.673], gain vs best observed 23.0645, extrapolation: within observed region. Near-optimum probe: brackets the predicted optimum so the next fit can tell a peak from a slope; a better response here shifts the recommendation toward this side.
4. [explore] {'temperature_C': 215.0, 'time_min': 60.0, 'catalyst_g_L': 0.75} — cost 360.0, predicted None band None, gain vs best observed None, extrapolation: temperature_C outside observed range; time_min outside observed range; catalyst_g_L outside observed range; nearest prior run distance 0.66 (normalized) — sparse region. Maximin space-filling point (min normalized distance 0.66 to existing/selected runs): covers an untested region so interactions and missed peaks cannot hide there; a strong response here would overturn the current recommendation.
5. [explore] {'temperature_C': 135.0, 'time_min': 60.0, 'catalyst_g_L': 4.0} — cost 490.0, predicted None band None, gain vs best observed None, extrapolation: time_min outside observed range; catalyst_g_L outside observed range; nearest prior run distance 0.65 (normalized) — sparse region. Maximin space-filling point (min normalized distance 0.65 to existing/selected runs): covers an untested region so interactions and missed peaks cannot hide there; a strong response here would overturn the current recommendation.
6. [explore] {'temperature_C': 200.0, 'time_min': 60.0, 'catalyst_g_L': 4.0} — cost 490.0, predicted None band None, gain vs best observed None, extrapolation: temperature_C outside observed range; time_min outside observed range; catalyst_g_L outside observed range; nearest prior run distance 0.86 (normalized) — sparse region. Maximin space-filling point (min normalized distance 0.64 to existing/selected runs): covers an untested region so interactions and missed peaks cannot hide there; a strong response here would overturn the current recommendation.

## Cost arithmetic

Spent on feasible runs: 5925.0 CNY; next batch: 2470.0; budget: 12000; remaining after batch: 3605.0.

## Stopping checks

- improvement over last 5 runs: {'check': 'improvement over last 5 runs', 'gain': -2.59, 'threshold': 1.0, 'met': True}
- surrogate LOO RMSE: {'check': 'surrogate LOO RMSE', 'value': 1.8885, 'threshold': 3.0, 'met': True}
