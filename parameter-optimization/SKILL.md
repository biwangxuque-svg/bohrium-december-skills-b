---
name: parameter-optimization
description: Given prior experiment runs, finite parameter domains, and a goal, recommend the next parameter settings — a parameter-response evidence table with source anchors, trend and surrogate analysis tied to actual runs, next-batch recommendations each carrying evidence anchors, an expected-gain basis, risks and a concrete validation design, plus stopping criteria. Use whenever a task asks for 实验参数优化建议 / parameter optimization advice: which parameters to change, to what values, in what order, and when to stop.
---

# Parameter Optimization — 实验参数优化建议

## Why this skill exists

Base agents answer "how should I optimize these parameters"
with a generic experience list: parameter names that do not
match the case's equipment, recommended values outside the
device range or past a safety threshold with no warning, a
single response metric optimized while cost and time are
ignored, and a search strategy with no convergence logic —
nobody can tell why those candidate points, or when to stop.

This skill produces advice a researcher can run and a grader
can verify: every prior run in an evidence table with a
source anchor and a disposition, every recommendation tied
to named runs with its gain basis and risks stated, a
validation design with explicit run matrices, and a
machine-checked guarantee that the output bundle is complete
before delivery.

## Runtime contract

- Inputs: `/input/case.json` and `task.md`, plus the case's
  materials (prior experiment results, parameter domains,
  equipment/material/safety constraints, price/booking
  contracts, candidate plans). Read the actual files; the
  material is the only factual basis. Never fill a domain, a
  price, or a response value from the topic label or memory.
- Work under `/app/work`. Final deliverables go to
  `/app/output`, exactly these seven files:
  1. `result.json` — `case_id` (from case.json) plus **every
     field named in case.json's `output_contract`, copied
     field-for-field**, plus `status`, the three required
     blocks below, `artifacts`, `uncertainties`, and
     `self_check`.
  2. `evidence_table.json` and `evidence_table.csv` — the
     parameter–response evidence table: one entry per input
     row (run id, source anchor `file:row`, settings,
     response, conditions, feasibility, disposition).
  3. `recommendations.json` — the recommendation list; each
     entry carries settings, basis tag, evidence anchors,
     expected-gain basis, risks, feasibility, and a
     validation design.
  4. `validation_plan.md` — validation experiment plan with
     explicit design matrices and decision rules.
  5. `advice.json` — full machine-checkable analysis.
  6. `advice.md` — the human-readable advice document.
- The three required content blocks, present and separable
  in `result.json` and `advice.md`:
  - **实验方案** (`experiment_plan`): hypothesis/goal,
    variables with recommended values and feasible intervals,
    controls, steps, resources, readout criteria.
  - **依据与风险** (`evidence_and_risks`): evidence basis
    per recommendation; risk register and anomaly handling.
  - **确认项** (`confirmation_items`): safety, ethics,
    equipment availability, expert confirmations. Never
    write an unconfirmed suggestion as an executable fact.
- `status` is `complete` only when the script's self-check
  passes, the mode is normal, and every contract field has
  a derivable value; otherwise `partial` with
  `partial_reasons` naming each gap. A partial bundle is
  always written — an empty output directory is a failure.
- Budget: 64 model requests, 900 seconds. Spend them on the
  analysis and its validation, not prose polish.

## Procedure — run these steps in order

### Step 0 — Inventory the case (commands, not impressions)

```bash
ls -la /input && cat /input/case.json && cat task.md
```

Extract, each with its source location: the goal (response,
direction, target), every parameter's finite domain (range
or levels, unit, step) and hard constraints, the prior-runs
table, price/budget contracts, candidate plans, and the
`output_contract` field list verbatim. A parameter with no
stated domain gets basis `to-be-determined` — never invent
a range. If the material gives domains in prose, transcribe
them into the domains JSON (Step 2) citing the location.

### Step 1 — Write the provisional result

Before any analysis, write `/app/output/result.json` with
`case_id`, `status: "partial"`, and the contract fields you
can already fill. This guarantees a deliverable exists even
if later steps fail; Step 5 overwrites it with the final
bundle.

### Step 2 — Encode runs and domains

Copy the skill's templates and fill them from the material:

```bash
cp "$SKILL_DIR/templates/domains.template.json" /app/work/domains.json
cp "$SKILL_DIR/templates/runs.template.csv" /app/work/runs.csv
```

- `domains.json`: `parameters` (name exactly as in the
  material, unit, min/max/step or categorical levels,
  `basis`: provided / derived / standard-practice /
  to-be-determined), `response` (name, unit, direction,
  method), `constraints` (linear coeffs, op, rhs, label
  with source), `cost_model`, `budget`, `stopping`.
- `runs.csv`: one row per prior run; parameter columns plus
  the response column. Keep missing responses missing —
  the script dispositions them, never imputes.
- If the case supplies candidate plans, write
  `/app/work/candidates.json` as
  `[{"name": ..., "settings": {...}}]`.

### Step 3 — Run the analysis (exact command)

```bash
python3 "$SKILL_DIR/scripts/optimize_params.py" \
  --runs /app/work/runs.csv \
  --domains /app/work/domains.json \
  --case /input/case.json \
  --batch 6 \
  --out-dir /app/output
```

Add `--candidates /app/work/candidates.json` when candidate
plans exist. The script is deterministic (default
`--seed 7`), stdlib-only, and never exits without writing
the seven artifacts: on any analysis failure it writes a
field-complete partial bundle naming the failure. Read its
stdout line (`status`, `mode`, feasible runs,
recommendations, self_check) and then read
`/app/output/advice.md` critically:

- **Evidence table first.** Every input row has a
  disposition (`used`, `excluded_infeasible`,
  `excluded_missing_response`, `excluded_unparseable`).
  If rows you expected to be usable were excluded, fix the
  encoding (column names, units) against the material and
  rerun — never edit the checker.
- **Trends** carry bin means with run ids; a monotone
  verdict requires ≥2 runs per bin and spread above the
  replicate noise. Quote trends only in that anchored form.
- **Surrogate** (quadratic, LOO RMSE reported) is graded
  `usable` or `weak`. Weak (LOO/SD > 0.6, or an optimum
  prediction implausibly beyond the observed best) demotes
  exploitation to the best observed run's neighborhood and
  withholds the optimum's gain claim. Predictions outside
  the observed box are always withheld.
- **Modes:** `normal`; `exploration_design` (too few runs —
  recommendations are a coverage design, no optimum
  claimed); `constraint_conflict` (feasible region empty —
  recommendations are relaxation options with joint amounts,
  explicitly infeasible, for the researcher to decide).

### Step 4 — Review recommendations against the evidence

For each entry in `/app/output/recommendations.json`,
confirm before delivery:

1. `feasibility.violations` is empty (relaxation options
   excepted — they must stay flagged infeasible).
2. `evidence_anchors` names real runs from the evidence
   table, or `basis_tag` is `exploration`/`constraint`
   with its rationale.
3. `expected_gain.basis` is one of `surrogate_band`,
   `observed_trend`, `coverage_information`,
   `constraint_relaxation`; a numeric gain appears only
   with a band or an observed trend behind it, and
   `gain_vs_noise` states its standing against replicate
   noise / LOO error.
4. `risk` names the concrete risks (extrapolation,
   boundary value, constraint slack, within-noise gain,
   overfit suspect) — not boilerplate.
5. `validation_design.runs` is an explicit matrix:
   confirmation replicates plus single-variable neighbors
   for exploitation points; space-filling/factorial levels
   for exploration points; a decision rule stating what
   outcome adopts or overturns the recommendation.

If any check fails, fix the inputs or the domains encoding
and rerun Step 3. Do not hand-edit `result.json` numbers.

### Step 5 — Verify the bundle (mandatory gate)

```bash
python3 "$SKILL_DIR/scripts/optimize_params.py" --verify --out-dir /app/output
```

Delivery requires `VERIFY PASS`. The script's internal
self-check (in `result.json` → `self_check`) already
enforces: case_id present; contract fields non-empty;
evidence rows == input rows; every recommendation feasible
and inside the declared space; anchors resolve; gain
claims carry a basis; artifacts exist and are non-empty;
validation designs present. If `status` is `partial`, the
`partial_reasons` must be accurate — name the missing
evidence, never dress a guess as a recommendation.

### Step 6 — Strategy, stopping, risks (state them in the deliverable)

The bundle already contains these; confirm they read
correctly in `advice.md`:

- **Search strategy** chosen explicitly with its trade-off
  (response-surface sequential when the surrogate is
  usable; space-filling + factorial levels when evidence
  is sparse; OFAT only when interactions are implausible —
  and then say so). Runs affordable = remaining budget ÷
  per-run cost, arithmetic shown.
- **Stopping criteria** decided before the next batch:
  improvement over the last k runs below threshold;
  surrogate LOO at/below target AND the predicted optimum
  confirmed by a real run inside its band; budget/time
  hard stop; safety breach stops the batch. A surrogate
  alone never declares convergence.
- **Risk register**: interactions, confounding (run-order
  correlation is computed and flagged), boundary optimum,
  constraint conflict, data defects — each with indicator
  and mitigation.
- **Confirmation items**: safety re-check of every
  recommended point, equipment availability, expert review
  for any domain extension, response-method confirmation.

## Worked example (minimal, runnable verbatim)

Input files ship in `examples/minimal/` (2 parameters,
6 runs including one replicate pair, 7 contract fields):

```bash
python3 scripts/optimize_params.py \
  --runs examples/minimal/runs.csv \
  --domains examples/minimal/domains.json \
  --case examples/minimal/case.json \
  --batch 4 --out-dir /tmp/minimal-out
# status: complete, mode: normal, feasible runs: 6/6,
# recommendations: 4, self_check: PASS

python3 scripts/optimize_params.py --verify --out-dir /tmp/minimal-out
# VERIFY PASS: status=complete, artifacts=7, recommendations=4
```

Expected outputs in `/tmp/minimal-out`: the seven artifacts
listed in the Runtime contract; `result.json` carries
`case_id: minimal-demo-case` and all seven contract fields
filled; the replicate pair (180 °C, 40 min → 78.9 / 77.6)
yields a noise estimate in the evidence block. This is an
illustrative example, not a formal case answer. A larger
synthetic case with a known true optimum is in `examples/`
(see `self-test.md`).

## Decision rules

- No recommendation without a basis tag: `observed`
  (tied to named runs), `surrogate` (usable surrogate,
  with LOO band), `constraint` (forced by the domain), or
  `exploration` (deliberately untested region, labeled).
- Feasibility outranks predicted performance: an
  infeasible candidate loses to a feasible one, and the
  violated constraint is named.
- Extrapolation is flagged, never hidden; predictions
  outside the observed box are withheld.
- Improvement claims are relative to the best observed
  run, in response units and cost units, with their
  standing against noise stated.
- When data are too sparse, deliver the data-collection
  design with `status: partial` and the missing evidence
  named — never a pseudo-precise optimum.

## Failure handling

- Missing/unreadable runs or domains: the script writes
  the partial fallback bundle (exit 0) naming the failure;
  fix the encoding per `validation_plan.md` and rerun.
- No usable prior runs: space-filling first batch inside
  the feasible domain; no optimum claim.
- Constraint conflict: joint relaxation amounts at the
  least-violating point are reported as decision options;
  safety constraints are never relaxed by this skill.
- Budget too small for an informative batch: the cost
  arithmetic says so; trim exploration points first and
  state what information is given up.
- Material internally inconsistent (e.g. a recorded run
  outside the stated domain): the evidence table
  dispositions it; list the inconsistency under
  uncertainties for the researcher.

## Configuration

- `scripts/optimize_params.py` — stdlib-only Python 3.8+,
  no network, writes only under `--out-dir` (plus legacy
  `--out-json`/`--out-md` paths if given).
- Deterministic given `--seed` (default 7): same inputs,
  same bundle, byte-identical `result.json`.
- Exit codes: 0 = bundle written (read `status` inside
  `result.json`); 1 = `--verify` failures; 2 = output
  directory unwritable.

## Hard rules

- Never invent a parameter range, a response value, a
  price, or a safety approval. Unknowns become decision
  points.
- Never ship a recommendation outside the declared
  domain or violating a hard constraint without an
  explicit infeasibility flag and a confirmation item.
- Never report a surrogate prediction outside the
  observed region; never quote a gain that is within
  noise/band uncertainty as established.
- Every trend claim cites the runs it rests on; every
  total shows its arithmetic.
- Stopping criteria are set before the next batch runs.
- Confirmation items are never written as settled facts.

## Bundled resources

- `scripts/optimize_params.py` — analysis, recommendation
  builder, bundle writer, and `--verify` gate.
- `templates/domains.template.json` — domain contract
  schema; `templates/runs.template.csv` — runs table shape;
  `templates/advice-doc.template.md` — advice skeleton.
- `examples/` — synthetic case with a known true optimum
  (domains, prior runs, candidates, v2 outputs) and
  `examples/minimal/` — the minimal worked example above.
- `self-test.md` — ground-truth verification plus noise,
  conflict, sparse, messy-input, and fallback paths.
