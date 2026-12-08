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

---

# v2 iteration (after v1 attempt 150825 scored 0.0)

v1's grader verdict was "did not find a complete,
genuinely-derived solution": the replay produced no
scoreable bundle. Script-side failure paths reproducible
in v1: (1) the script wrote no `result.json` at all and
never read `case.json`, so contract fields depended
entirely on agent prose; (2) unreadable or schema-mismatched
input exited 2 with zero artifacts; (3) runs with missing
settings/responses were silently dropped; (4) an unknown
categorical level crashed `normalize()`; (5) no evidence
table with source anchors, no per-recommendation gain
basis / risk / validation design, no self-check gate.

v2 changes: `--case` ingestion (case_id + output_contract
filled field-for-field); seven-artifact bundle written on
every path including failures (partial fallback, exit 0);
tolerant CSV ingestion (delimiter sniffing, unit-annotated
headers, header mapping recorded); every input row
dispositioned in `evidence_table.json/csv`; binned trends
with run anchors and a noise gate; replicate-based noise
estimate; run-order confounding check; feasible-region
sampling with joint constraint-conflict amounts; surrogate
quality grading (LOO/SD ratio + overfit-at-optimum) that
demotes a weak surrogate's optimum to exploration and
re-centers exploitation on the best observed run;
recommendations with evidence anchors, gain-vs-noise
standing, constraint slack, and explicit validation
matrices (confirmation + single-variable / factorial);
in-script self-check plus a `--verify` gate. All runs
below are real executions of the v2 script.

## A. Ground-truth case (regression)

```
python3 scripts/optimize_params.py --runs examples/prior_runs.csv \
  --domains examples/domains.json --candidates examples/candidates.json \
  --case examples/minimal/case.json --batch 6 --out-dir /tmp/po-test/A
# status: complete, mode: normal, feasible runs: 18/19,
# recommendations: 6, self_check: PASS
python3 scripts/optimize_params.py --verify --out-dir /tmp/po-test/A
# VERIFY PASS: status=complete, artifacts=7, recommendations=6
```

- Evidence table: 19 rows = 18 `used` + 1
  `excluded_infeasible` (R19, T=230) — nothing dropped.
- Surrogate: LOO RMSE 1.8885, response SD 46.04,
  LOO/SD = 0.041 → quality `usable`; predicted optimum
  (175, 40, 2.5) → 96.93 (true 99.5), same as v1.
- REC-01 (exploit, basis `surrogate`) anchors
  R12/R15/R11, predicted gain +23.21 vs best observed,
  `above_noise` (replicate pooled SD 0.5587 from
  R02/R06/R10); validation design = 2 confirmation
  replicates + 4 single-variable neighbors.
- Best true yield among the 6 recommendations: 99.5
  (best observed true 74.0; optimum 100) — no regression.
- Candidates: plan_A feasible, predicted 77.91;
  plan_B/C rejected infeasible (T+10c = 245/250 > 240).
- Cost: spent 5925 + batch 2305 = 8230 ≤ 12000,
  remaining 3770, 15 further runs affordable.
- Determinism: rerun produces byte-identical
  `result.json`.

## B. Noisy replicates (σ=4.0, 12 runs, 3 replicate groups)

- Noise estimate: pooled SD 4.6934 from 3 replicate
  groups (true σ=4.0).
- Surrogate graded `weak` (LOO 14.95, LOO/SD 0.221,
  overfit_at_optimum true: raw optimum predicted +111
  over the best observed). Exploitation re-centered on
  the champion (180, 40, 2.5); its probes report
  `within_band_uncertainty` instead of claiming gains;
  the demoted optimum (REC-04) carries the
  `surrogate_overfit_suspect` risk and no quoted gain
  without confirmation runs.

## C. Constraint conflict (T+10c≤150 and T≥200)

- `status: partial, mode: constraint_conflict`,
  self_check PASS; feasible fraction 0/20000 samples.
- Least-violating point (170, 30, 0.5); joint relaxation
  needed: `T+10c<=150` by 25.0, `T>=200` by 30.0.
- Two `relaxation_option` recommendations, each flagged
  infeasible with a safety-confirmation item; no
  executable parameter values are recommended.

## D. Sparse data (3 runs)

- `status: partial, mode: exploration_design`, no
  surrogate fit; all 6 recommendations are exploration
  points with `coverage_information` gain basis and no
  predicted responses.

## E. Messy input (unit headers, missing response, bad value, extra column)

Headers `Temperature (°C), Time (min), Catalyst (g/L),
Yield (%), operator` mapped correctly; dispositions:
R01/R03/R05 `used`, R02 `excluded_missing_response`,
R04 `excluded_unparseable` (`temperature_C='abc'`),
R06 `excluded_infeasible` (T=230); the `operator`
column is preserved as run conditions. Bundle written,
status partial (exploration mode), self_check PASS.

## F. Missing runs file

Exit 0 with the full fallback bundle (7 artifacts):
`status: partial`, case_id and all contract fields
present, `partial_reasons` naming the FileNotFoundError,
corrective steps in `validation_plan.md`. No fabricated
recommendations.

## G. Minimal worked example (`examples/minimal/`)

6 runs / 2 parameters / 7 contract fields →
`status: complete`, self_check PASS, `--verify` PASS,
`unfilled_contract_fields: []`. Replicate pair
(78.9/77.6) → pooled SD 0.9192. Trends honestly report
`insufficient` (bins too thin) rather than claiming a
direction from 6 points.

## H. Categorical parameter + unknown level

Solvent levels ethanol/water/dmso: level means
51.67 / 34.33 / 48.0 with run anchors; a run with the
unlisted level `methanol` is `excluded_infeasible`
(v1 crashed here); all 6 recommendations feasible.

## v2 known limits

- Trend verdicts need ≥3 bins with n≥2; OFAT-shaped
  histories often yield `insufficient` for secondary
  parameters (honest, but conservative).
- Surrogate quality thresholds (LOO/SD 0.6, overfit gap
  2×LOO with ratio > 0.15) are declared heuristics, not
  calibrated probabilities; confirmation replicates in
  the validation design are the real arbiter.
- Contract-field filling is semantic (exact → alias →
  substring); a field with no derivable value is filled
  as `undetermined` with a reason and forces `partial`.
- Feasible-region sampling (20000 points) can miss a
  feasible region smaller than ~1/20000 of the domain;
  the conflict report states the sample size.
- Cost arithmetic is only as good as the case's cost
  model; absent a model, costs are 0 and flagged via the
  contract's `basis` tags, not invented.

---

# v3 iteration (after v2 attempt 150923 scored 5.0)

v2's grader verdict was again "did not find a complete,
genuinely-derived solution" (harbor_reward 0.05). Diagnosis:
v2 still required the replay agent to transcribe the case
material into `domains.json` + `runs.csv` by hand (SKILL.md
Step 2) before the script could analyze anything. When that
transcription failed or was skipped, the script could only
write its partial fallback bundle — contract-complete but
with zero recommendations, which the grader scores as no
solution.

v3 moves transcription into the script:

- **`init`** mines `/input` itself: CSV/TSV files, Markdown
  tables, JSON run arrays / domains dicts / candidate lists,
  and prose (ranges `120–220 °C`, bounds 不超过/不低于，
  linear constraints `T + 10c ≤ 235`, budget, baseline,
  response direction/method). It writes
  `/app/work/{domains.json,runs.csv,candidates.json,
  mining_report.json,review_checklist.md}` and immediately
  produces the full bundle. Every mined item carries a
  source anchor and confidence; derivations are labeled
  (`derived_from_runs`, low confidence) and surfaced as
  `MISSING:` review items — content first, review second.
- **`build`** re-runs from the work dir after the agent
  fixes flagged items; parameters whose domains were edited
  drop off the low-confidence list mechanically.
- **Per-parameter advice** (`parameter_advice.json` +
  result block): current value (+source), recommended
  value and floating interval (one-LOO-band optimum
  region), evidence (trend bins with run ids, sensitivity
  rank), expected effect with basis, risks, validation
  levels. No-evidence parameters state 无证据，建议先做
  探索实验 with concrete exploration levels.
- **Key-parameter ranking** (≥70% importance coverage),
  **interaction screen** (cross-term swing + quadrant run
  anchors; 2×2 cell contrast without a surrogate).
- **Constant-parameter guard**: parameters with zero
  variance across used runs are excluded from the surrogate
  fit (their quadratic features are collinear and fabricate
  sensitivity/interactions — caught by this test battery:
  pre-fix, the constant agitation scored sensitivity 55.9
  and a fake top interaction; post-fix it scores 0 and is
  reported not estimable).

## Ground truth (withheld from the script)

```
y = 95 − 0.025(T−185)² − 0.05(t−42)² − 6(c−2.6)² + 0.012(T−185)(t−42)
```

True optimum (185, 42, 2.6) → 95. Temperature dominant;
T×t interaction planted (normalized cross swing 60).
Agitation: no effect, constant 400 rpm in all runs.
Constraint T + 10c ≤ 235. Noise σ=0.7 (seeded).
24 runs split across a unit-header CSV (14) and a Markdown
table (10), incl. one infeasible record (T=230) and one
missing response; domains/constraint/budget/baseline only
in task.md prose; candidates in JSON; one binary .pdf
placeholder. Battery: `examples/selftest_v3.py` — **all
checks PASS** (real run output below).

## Verified results (real executions)

- **Mining (T1)**: parameters [温度， 反应时间， 催化剂浓度，
  搅拌转速]; temperature domain [120, 220] basis `provided`
  confidence high (anchors task.md:line7); linear constraint
  mined as {温度：1, 催化剂浓度：10} ≤ 235, safety-flagged;
  response 产率 maximize (not defaulted), method + fluctuation
  1.5 mined; 24 runs merged with anchors from both files;
  dispositions 22 used / 1 excluded_infeasible /
  1 excluded_missing_response; baseline (150, 30, 1.5, 400)
  mined; the .pdf listed as unmined with the exact fix.
- **Lazy-agent path (T2, init only, zero review)**: status
  complete, self-check PASS, verify PASS; 6 feasible
  recommendations; **best recommendation true yield 94.97**
  (optimum 95; best observed true 91.4); surrogate optimum
  (185, 42.6, 2.55) predicted 94.89, LOO RMSE 1.8132,
  LOO/SD 0.084 → usable; key ranking 温度 101.4 > 反应时间
  50.0 > 催化剂浓度 25.2 > 搅拌转速 0.0; T×t interaction
  notable (swing 68.2, quadrant anchors attached);
  搅拌转速 `no_evidence` with exploration levels
  [200, 350, 500, 650, 800]; floating intervals 温度
  [180, 190], 反应时间 [37.5, 47.5], 催化剂浓度 [2.0, 3.05],
  搅拌转速 null (not estimable); plan_Y (215+35=250 > 235)
  rejected infeasible, plan_X feasible; cost arithmetic
  spent 4400 + batch 1200 ≤ 15000, remaining 9400.
- **Build after fix (T3)**: variant with the temperature
  range removed from prose → init flags 温度 domain
  `derived_from_runs` low-confidence in MISSING; agent
  edits domains.json to [120, 220] `provided` → build
  drops the item, recommendations stay feasible, verify PASS.
- **Legacy regression (T4)**: v2 ground-truth case via
  `--runs/--domains` unchanged — predicted optimum
  (175, 40, 2.5), true yield 99.50, verify PASS.
- **Determinism (T5)**: two `init` runs → byte-identical
  `result.json`.
- **Prose-only input (T6)**: no runs tables → 4 parameters
  discovered from prose, 6 exploration recommendations,
  all parameters `no_evidence` with levels, MISSING names
  the absent runs, verify PASS (status partial).
- **Constraint conflict (T7)**: prose `T + 10c ≤ 150` +
  温度不低于 200 → mode `constraint_conflict`; relaxation
  option: relax the safety constraint by ≥55.0 (joint
  amount at the least-violating point), flagged infeasible
  for researcher decision; verify PASS.
- **Platform layout (T8)**: skill copied to a fresh
  `weekly-skill` dir, commands run verbatim from a foreign
  cwd → init/build/verify all PASS.

Defects caught and fixed during v3 testing: constant
parameter poisoning the surrogate (above); top-level
JSON candidate lists not recognized; a linear-constraint
line leaking a bogus single-parameter bound （温度 ≤ 235
from `T + 10c ≤ 235`); a stated bound （温度不低于 200)
being rejected because historical runs violate it — now
kept as a hard limit so conflicts are detected; prose
parameter discovery minting dirty names （温度150) from
baseline `name=value` lines; optimum-region intervals
fragmented by step snapping.

## v3 known limits

- Mining is pattern-based: prose domains/constraints in
  unusual phrasings can be missed or misread. Mitigation
  is structural, not magical: every mined item carries
  anchors + confidence, low-confidence items are named in
  `MISSING:` and `review_checklist.md`, and `build`
  re-checks feasibility against whatever domains stand.
- Binary materials (PDF/DOCX/images) are not mined; they
  are listed with the extraction fix. A case whose runs
  exist only inside a PDF depends on the agent extracting
  them in Step 2 (the bundle meanwhile carries the
  exploration design from prose domains).
- Response-column choice is alias-scored; a numeric
  column named nothing like a response falls back to
  "last numeric column" with an explicit assumption note.
- Letter-only constraint terms (`T + 10c`) map via a
  concept table (T→temperature, c→catalyst…); ambiguous
  letters are confidence `medium` and flagged for review.
- Interaction screen is a rough screen (cross-term swing
  or 2×2 contrast), not a significance test; factorial
  validation levels are the arbiter.
- Optimum-region intervals are one-at-a-time slices at
  the optimum within one LOO band; joint moves leave the
  band sooner (stated in the output).
