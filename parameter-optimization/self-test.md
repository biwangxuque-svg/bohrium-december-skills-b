# Self-test — parameter-optimization

Synthetic case with a known ground truth, so every claim the
script makes can be checked. Files in `examples/`:
`domains.json`, `prior_runs.csv`, `candidates.json`,
`advice.json`, `advice.md` (script outputs).

## Ground truth (withheld from the script)

True response surface (yield %):

```
y = 100 − 0.02·(T−180)² − 0.5·(t−40)² − 8·(c−2.5)² + 0.01·(T−180)·(t−40)
```

True optimum: T=180 °C, t=40 min, c=2.5 g/L → y=100.
Domain: T∈[120,220] step 5, t∈[10,60] step 5, c∈[0.5,4.0]
step 0.25. Hard constraint: T + 10·c ≤ 240 (thermal safety).
Cost model: 180 + 2.5·t + 40·c CNY/run; budget 12000.

Prior runs: 19 rows — OFAT sweeps around baseline
(150, 30, 1.5), 6 scattered points, Gaussian noise σ=0.8,
plus one deliberately infeasible record (T=230, outside the
domain) to test exclusion.

## Command

```
python3 scripts/optimize_params.py \
  --runs examples/prior_runs.csv --domains examples/domains.json \
  --candidates examples/candidates.json --batch 6 \
  --out-json examples/advice.json --out-md examples/advice.md
# usable runs: 19, feasible: 18, proposals: 6   (exit 0)
```

## Verified results

| Check | Script output | Ground truth | Verdict |
|---|---|---|---|
| Infeasible run handling | run #18 (T=230) excluded, listed | T=230 outside [120,220] | correct |
| Best observed | run #6 (150, 40, 1.5) → 73.72 | true y there = 74.0 | correct |
| Surrogate honesty | quadratic fit, LOO RMSE = 1.8885 | noise σ=0.8, OFAT-biased design | plausible, reported not hidden |
| Predicted optimum | (175, 40, 2.5) → 96.93 | true optimum (180, 40, 2.5); true y at predicted point = 99.5; normalized distance to true optimum = 0.05 | brackets the optimum |
| Prediction band | [95.05, 98.82] at optimum point | true y = 99.5 | band slightly narrow (LOO underestimates at the peak) — reported as a band, and the exploit points test it directly |
| Batch bracketing | exploit points at T=170/175/180, c=2.25/2.5; batch T range 135–215 straddles 180 | optimum T=180 | brackets |
| Best true yield in proposed batch | — | 99.5 vs best observed true 74.0 | one batch moves 74 → 99.5 of a possible 100 |
| Candidate plan_A (160,35,2.0) | feasible, predicted 77.91, band [76.02, 79.80] | true y = 78.5, inside band | correct |
| Candidate plan_B (210,50,3.5) | infeasible: T+10c=245 > 240 | 245 > 240 | correctly rejected |
| Candidate plan_C (220,40,3.0) | infeasible: T+10c=250 > 240 | 250 > 240 | correctly rejected |
| Exploration predictions | withheld (`predicted_response: null` + note) for all 3 explore points outside the observed box | quadratic extrapolation there is meaningless (raw fit gives −148) | correct refusal |
| Cost arithmetic | spent 5925 + batch 2470 = 8395 ≤ 12000, remaining 3605 | recomputed from cost model | matches |

Full script output: `examples/advice.md`.

## Sparse-data path

First 4 runs only (`head -5 prior_runs.csv`):

```
usable runs: 4, feasible: 4, proposals: 4   (exit 0)
note: "Too few feasible runs (4) for a quadratic surrogate in
3 parameters; recommendations rely on observed summaries and
space-filling design only."
all 4 proposals: kind=explore, predicted_response=null
```

No surrogate is fit and no prediction is invented; the advice
degrades to a space-filling data-collection batch, as the
skill's sparse-data rule requires.

## Bad-input path

```
python3 scripts/optimize_params.py --runs /nonexistent.csv ...
ERROR: unreadable input: [Errno 2] No such file or directory
exit=2
```

## Known limits shown by this test

- The LOO band at the predicted optimum ([95.05, 98.82]) did
  not cover the true value (99.5): LOO error is an average,
  and error near a peak with OFAT-biased data is larger. The
  skill therefore treats the band as a test target — the
  first exploit run confirms or refutes it — never as a
  guarantee.
- Pearson r for temperature (0.17) looks weak despite a
  strong true effect, because OFAT data straddle the peak;
  the skill forbids trend claims from correlation alone and
  requires the surrogate/coverage view alongside.
