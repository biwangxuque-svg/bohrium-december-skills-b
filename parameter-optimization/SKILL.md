---
name: parameter-optimization
description: Given prior experiment runs, finite parameter domains, and a goal, recommend the next parameter settings — a domain-clipped parameter inventory with basis tags, response analysis tied to actual data points, an explicitly chosen search strategy matched to budget, a next-batch proposal where every point carries its evidence basis and expected information gain, stopping criteria, and risk notes on interactions and confounding. Use whenever a task asks for 实验参数优化建议 / parameter optimization advice: which parameters to change, to what values, in what order, and when to stop.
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

This skill produces advice a researcher can run: every
parameter inside a stated finite domain with a stated basis,
every trend claim tied to actual prior runs, a surrogate only
where the data support one, a next batch split between
exploiting the predicted optimum and exploring untested
regions, real cost arithmetic, and stopping criteria decided
before the next run — not after.

This skill is parameter advice given prior runs and a goal.
It is distinct from full experiment-design generation: it
does not invent a study from scratch; it moves an existing
parameter search forward one defensible batch at a time.

## Runtime contract

- Inputs: `/input/case.json` and `task.md`, plus the case's
  materials — prior experiment results (runs table), equipment
  / material / safety constraints, resource and price/booking
  contracts, finite parameter domains, and any versioned
  candidate plans the case supplies. Read the actual files;
  material is the only factual basis. Never fill a domain, a
  price, or a response value from the topic label or memory.
- Work under `/app/work`. Deliverables go to `/app/output`:
  - `result.json` — `case_id` plus every field named in the
    case's `output_contract`, copied field-for-field.
  - The optimization advice artifact (Markdown): the document
    a researcher can take to the bench.
  - `advice.json` from `scripts/optimize_params.py` — the
    machine-checkable analysis the advice was derived from.
- Save a provisional `result.json` early (honest `status`,
  known fields filled, gaps listed), then improve it. A
  partial result must name its limits.
- Honest status always: confirmed from material / assumption /
  undetermined. Never fabricate response data, parameter
  ranges, prices, or safety approvals. Planning scenarios are
  labeled scenarios, not lab quotes or measured futures.
- Budget: 64 model requests, 900 seconds. Spend them on the
  analysis and its validation, not prose polish.

## The procedure

### Step 1 — Inventory the case

Read `case.json`, `task.md`, and every material file. Extract,
each with its source location:

- Goal: which response(s), maximize or minimize, target or
  threshold if stated, and the decision the advice feeds.
- Parameter domains: every parameter's finite allowed range,
  unit, step/levels, and hard constraints (equipment range,
  material limits, safety thresholds, mutual exclusions).
  Domains come from the material only — a parameter with no
  stated domain gets basis `to-be-determined`, never an
  invented range.
- Prior runs: the actual settings and measured responses,
  with run order/batch if given. Missing responses stay
  missing; they are never imputed silently.
- Resource contracts: budget, time window, machine booking,
  per-run prices. These bound the batch size.
- Candidate plans (versioned drafts) if supplied: variants to
  evaluate in Step 6, not ground truth.
- The `output_contract` fields, verbatim.

### Step 2 — Parameter inventory with basis tags （关键参数与可行域）

Build the inventory table. Every parameter carries:

- name (exactly as in the material), unit, type
  (continuous / discrete step / categorical levels);
- allowed interval or level set, and its basis tag:
  - `provided` — stated in the material (cite location);
  - `derived` — computed from provided values (show the
    arithmetic, e.g. a safety ceiling minus a stated margin);
  - `standard-practice` — conventional, flagged as an
    assumption the researcher must confirm;
  - `to-be-determined` — no basis; becomes a decision point
    naming what would fix it (a manual page, a safety review).
- hard constraints coupling parameters (e.g. T + 10·c ≤ 240),
  each with its source. A recommendation violating one is
  infeasible, not "aggressive".
- controllability: can the researcher actually set it, at
  what precision? A parameter that cannot be set at the
  proposed precision is flagged, not rounded away silently.

### Step 3 — Response definition （响应指标口径）

- For each response: unit, measurement method, acceptable
  fluctuation / repeatability if stated, direction, and how
  multiple responses trade off (primary vs constraint vs
  cost). If the material gives no measurement method, say so
  — advice built on an undefined response is not executable.
- Cost is a response-side quantity, not an afterthought:
  per-run cost model (fixed + per-unit coefficients) from the
  price contract, or `to-be-determined` with the quantity
  table ready to price.

### Step 4 — Analyze prior runs (evidence before advice)

Encode the runs and domains (templates in `templates/`) and
run `scripts/optimize_params.py`. Then read its output
critically:

- Per-parameter summaries: observed range vs domain coverage,
  correlation with response, value at the best run. A trend
  claim is allowed only in the form "in runs #a–#b, response
  rose with X" — tied to data points, never a free-floating
  "X improves Y".
- Best observed run: the current champion, with its settings,
  response, and cost. All improvement claims are relative to
  it.
- Infeasible prior runs (settings outside the domain or
  violating a constraint): excluded from fitting, listed
  explicitly — they signal a recording or domain error the
  researcher must resolve.
- Surrogate (quadratic fit) only when the run count supports
  it; report leave-one-out RMSE as its honesty metric. The
  surrogate predicts inside the observed region only:
  predictions for points outside the observed parameter box
  are withheld, and any recommendation leaning on
  extrapolation is flagged as extrapolation.
- Sparse-data rule: if runs are too few or coverage too thin
  to support a surrogate or a trend, the advice is "collect
  these points first" — a space-filling first batch with its
  design stated — not a dressed-up guess.

### Step 5 — Choose the search strategy explicitly

Pick one strategy and state why, with its trade-off:

- **One-factor-at-a-time (OFAT)**: cheapest to interpret;
  blind to interactions. Choose only when interactions are
  implausible or the budget allows one factor per batch, and
  say that limitation out loud.
- **Factorial / fractional factorial**: estimates main
  effects and interactions; costs more runs up front. Choose
  when interactions are plausible and the budget covers the
  design size.
- **Response-surface (sequential)**: surrogate-guided batches
  (exploit the predicted optimum, explore uncovered regions);
  converges fastest per run but depends on surrogate honesty.
  Choose when prior runs exist and batches can iterate.
- **Grid / space-filling**: no model assumptions; slow to
  converge. Choose for a first batch with no usable history.

Match to budget with arithmetic: runs affordable = remaining
budget ÷ per-run cost (shown, from the contract). If the
chosen strategy's minimum batch exceeds the budget, downsize
the strategy and say what information is given up.

### Step 6 — Next batch and candidate-plan evaluation

- Next batch (script-proposed, human-reviewed): exploitation
  points at/near the surrogate optimum (or around the best
  observed run when no surrogate), exploration points by
  maximin distance inside the feasible domain. Every point
  carries: settings with units, feasibility check result,
  predicted response with its LOO band (or "withheld —
  outside observed region"), expected information gain (what
  this run will distinguish), and the outcome that would
  change the recommendation ("if this run beats the champion,
  the search re-centers here; if it falls below the band, the
  surrogate is wrong in this region").
- Candidate plans from the case: evaluate each on the same
  criteria — feasibility (domain + constraints; a violation
  makes it infeasible, full stop), predicted response with
  band, cost, extrapolation flag. Recommend one, or a
  revision with a change record (what changed from which
  candidate and why).
- Multi-objective honesty: when cost/time trade against the
  response, present the trade-off numerically (response gain
  per unit cost) and let the stated goal decide; never
  collapse to one number without showing the exchange rate.

### Step 7 — Stopping criteria and risks

Stopping criteria, decided now:

- Improvement criterion: best response gain over the last k
  runs below a stated threshold (threshold from the response's
  acceptable fluctuation, or flagged as an assumption).
- Model criterion: surrogate LOO RMSE at/below a stated level
  AND the predicted optimum confirmed by an actual run inside
  its band. A model alone never stops the search.
- Budget/time criterion: remaining budget or booking window
  exhausted — stated as a hard stop, with the best-so-far
  settings as the deliverable.
- Safety criterion: any run breaching a safety constraint
  stops the batch pending review.

Risk register, each risk with early indicator, impact, and
mitigation:

- Parameter interactions: OFAT-shaped history can hide them;
  exploration points are the mitigation, named as such.
- Confounding with uncontrolled factors (batch, operator,
  ambient drift): if run order correlates with a parameter,
  say the effect estimate is confounded and propose
  randomization/blocking for the next batch.
- Boundary optimum: surrogate optimum on a domain edge means
  the true optimum may lie outside — extending the domain
  requires re-checking equipment/material/safety limits, a
  confirmation item, never a silent range change.
- Constraint conflict (e.g. target temperature vs material
  limit): name the two colliding numbers, present feasible
  options with costs, researcher decides.
- Data defects: missing responses, duplicated settings with
  divergent responses (repeatability signal), infeasible
  recorded runs — each dispositioned, none silently dropped.

Confirmation items (safety, equipment availability, expert
review of domain extensions) are listed for the responsible
humans; this skill never writes an unconfirmed suggestion as
an executable fact.

### Step 8 — Validate, then write outputs

1. Run the script; fix the inputs or the advice, never the
   checker. Every proposed point must pass the script's
   feasibility check; every number in the advice must trace
   to `advice.json` or to shown arithmetic.
2. Write the advice artifact (Markdown) from the validated
   analysis: parameter inventory, response definitions,
   evidence summary, strategy choice with trade-offs, next
   batch table, candidate evaluation, cost arithmetic,
   stopping criteria, risk register, confirmation items.
3. Write `/app/output/result.json`: `case_id`, all
   `output_contract` fields, `status`, sources with
   locations, uncertainties, decision points, confirmation
   items. The three content blocks the topic requires must be
   present and separable: 实验方案 (hypothesis/goal, variables,
   controls where the case needs them, steps, parameters with
   recommended values and feasible intervals, resources,
   readout criteria), 依据与风险 (evidence basis per
   recommendation; risk register and anomaly handling),
   确认项 (safety, ethics, equipment availability, expert
   confirmations).

## Decision rules

- No recommendation without an evidence basis tag:
  `observed` (tied to named runs), `surrogate` (with LOO
  band), `constraint` (forced by the domain), or
  `exploration` (deliberately untested region, labeled as
  such). A recommendation with no tag does not ship.
- Extrapolation is flagged, never hidden: a point outside
  the observed box may still be proposed (exploration), but
  it carries no surrogate prediction and says why it is
  worth a run anyway.
- Feasibility outranks predicted performance: an infeasible
  candidate with a great prediction loses to a feasible one,
  and the violated constraint is named.
- When data are too sparse for the requested advice, deliver
  the data-collection design instead, with status `partial`
  and the exact missing evidence named.
- Improvement claims are always relative to the best
  observed run, in response units and in cost units.

## Failure handling

- No prior runs: deliver a first-batch space-filling design
  inside the domain with cost arithmetic; status `partial`
  for any optimization claim.
- All prior runs infeasible or responses missing: report the
  defect list, propose the corrective first batch, do not
  fit anything.
- Constraint conflict with no feasible point: prove it
  (name the colliding constraints), present relaxations as
  researcher decisions with their consequences; never relax
  a safety constraint unilaterally.
- Budget too small for one informative batch: say so with
  the arithmetic, propose the single most informative run
  and what it would decide.
- Script errors on case data: fix the encoding (units,
  column names) against the material; if the material itself
  is inconsistent, list the inconsistency as an uncertainty.

## Configuration

- `scripts/optimize_params.py` — stdlib-only Python 3.8+.
  Usage: `python3 scripts/optimize_params.py --runs runs.csv
  --domains domains.json [--candidates candidates.json]
  [--batch 6] [--seed 7] --out-json advice.json
  [--out-md advice.md]`. Exit 0 = analysis produced with at
  least one feasible run; exit 1 = no feasible runs (advice
  still written, first-batch design only); exit 2 =
  unreadable input.
- Deterministic given `--seed`: same inputs, same proposals.
- No network, no third-party packages, no writes outside the
  paths the runtime contract names.

## Hard rules

- Never invent a parameter range, a response value, a price,
  or a safety approval. Unknowns become decision points.
- Never recommend a point outside the declared domain or
  violating a hard constraint without an explicit
  infeasibility flag and a confirmation item.
- Never report a surrogate prediction outside the observed
  region; extrapolation is labeled, predictions withheld.
- Every trend claim cites the runs it rests on; every total
  (cost, runs affordable) shows its arithmetic.
- Stopping criteria are set before the next batch runs; a
  surrogate alone never declares convergence.
- Confirmation items are never written as settled facts.

## Bundled resources

- `scripts/optimize_params.py` — analysis and batch proposal
  (see Configuration).
- `templates/domains.template.json` — parameter-domain
  contract schema (parameters, response, constraints, cost
  model, budget, stopping).
- `templates/runs.template.csv` — prior-runs table shape.
- `templates/advice-doc.template.md` — advice document
  skeleton mirroring the required output blocks.
- `examples/` — a complete worked synthetic case (domains,
  prior runs, candidates, script outputs) with a known true
  optimum; illustrative, not a formal case answer.
- `self-test.md` — the synthetic case verified against its
  known optimum, plus sparse-data and bad-input paths.
