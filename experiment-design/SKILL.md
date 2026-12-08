---
name: experiment-design
description: Turn a research goal plus constraints into an executable, reviewable experiment design — testable question and operationally defined variables, controls that each exclude a named confound, parameters clipped to finite domains with a basis tag on every value, real budget/time/sample arithmetic, pre-registered readout criteria, a risk register with stop points, and an explicit-criteria comparison of candidate plan variants. Use whenever a task asks to generate, compare, optimize, or revise an experiment plan （实验方案生成/优化/修订）.
---

# Experiment Design — 实验方案生成与优化

## Why this skill exists

Base agents produce textbook-shaped plans: the goal restated,
steps named "prepare samples — set controls — analyze", variables
with names but no operational definitions, a blank control and
nothing else, parameters without ranges or units, equipment
without models or ranges, no time or budget arithmetic, and risk
handling reduced to "注意安全". Such a plan cannot be scheduled,
quoted, or reviewed: nobody can tell which step failing means
what to change.

This skill forces the plan to be built the way a reviewer
checks it: every variable measurable, every control justified
by the confound it excludes, every parameter inside a stated
domain with a stated basis, every total computed from line
items, every readout criterion decided before the run, and
every unknown turned into an explicit decision point instead
of being papered over with an invented number.

## Runtime contract

- Inputs: `/input/case.json` and `task.md` (plus any material
  files the case provides). Read the actual files; source
  material is the only factual basis — never fill gaps from
  the topic label or from memory of similar studies.
- Work under `/app/work`. Deliverables go to `/app/output`:
  - `result.json` — `case_id` plus every field named in the
    case's `output_contract`, copied field-for-field.
  - The design document artifact (Markdown): the full plan a
    researcher can schedule from.
  - The design JSON (`design.json`) the validator ran on, so
    the plan is machine-checkable, not only prose.
- Save a provisional `result.json` early (honest `status`,
  known fields filled, gaps listed), then improve it. A
  partial result must name its limits.
- Honest status always: what is confirmed from material, what
  is an assumption, what is undetermined. Never fabricate
  parameters, equipment specs, prices, literature values, or
  safety approvals. Planning scenarios are not lab quotes and
  must be labeled as scenarios.
- Budget: 64 model requests, 900 seconds. Spend them on the
  design and its validation, not on prose polish.

## The procedure

### Step 1 — Inventory the case

Read `case.json`, `task.md`, and every material file. Extract
into working notes, each with its source location:

- Research goal and any stated hypothesis.
- Constraints: budget, time window, sample availability,
  equipment/booking contracts, price lists, parameter domains
  (finite allowed ranges), required comparisons.
- Provided facts: prior data, equipment specs, reagent info,
  literature values — with provenance. Anything not in the
  material does not exist yet; it becomes a decision point.
- The `output_contract` fields, verbatim.

If the case supplies candidate plans (versioned drafts), treat
each as a variant to evaluate in Step 7, not as ground truth.

### Step 2 — Testable question and variables （假设与变量）

- Restate the goal as one testable question and a falsifiable
  hypothesis (direction and observable consequence stated).
- Variables table. Each variable gets: role (independent /
  dependent / controlled / confounder-to-monitor), an
  operational definition (exactly how it is set or measured),
  unit, measurement method and instrument, and allowed range.
  A variable without an operational definition is not yet a
  variable — flag it, do not proceed on its name alone.
- Confounders: list the plausible ones for this design and
  state for each whether it is controlled by design, measured
  and adjusted, or accepted as a limitation.

### Step 3 — Controls and comparisons （对照组）

- Enumerate the comparisons the hypothesis needs. For each
  comparison, specify the control(s): blank, negative,
  positive, vehicle/sham, dose gradient, or reference
  condition — and state which confound or artifact each
  control excludes. A control with no named job is decoration;
  a comparison with no control is uninterpretable.
- Check control–goal match: the control must differ from the
  treatment in the independent variable and as little else as
  possible. Name any unavoidable secondary difference as a
  limitation.
- Randomization/blocking/blinding where applicable, stated
  concretely (how assignments are generated, who is blinded),
  or explicitly marked not applicable with a reason.

### Step 4 — Parameters with domains and basis tags （参数范围）

Every parameter value in the plan carries:

- value, unit, and allowed interval (the finite domain from
  the material; if the case gives a domain, the chosen value
  must lie inside it — clip or flag, never silently exceed);
- a basis tag, one of:
  - `provided` — stated in the case material (cite location);
  - `standard-practice` — conventional choice, flagged as an
    assumption the researcher must confirm;
  - `derived` — computed from provided values (show the
    arithmetic);
  - `to-be-determined` — no basis available; becomes a
    decision point with the options and what would decide it.
- out-of-range handling: what happens if the run leaves the
  interval (repeat, exclude, stop), decided now, not later.

No invented precision: a parameter with basis `provided`
keeps the material's precision; a `derived` value shows its
inputs. Never present a literature value you did not read in
the provided material.

### Step 5 — Steps bound to resources （设备材料 + 时间成本）

- Ordered steps; each step names its inputs, outputs,
  equipment (model/range from material, or `to-be-determined`
  with required capability), consumables with specs, duration,
  and which variables/parameters it touches.
- Substitutability: mark each equipment/reagent item
  substitutable or not, and what a substitute must preserve
  (range, precision, chemistry). An undeclared dependency is
  a plan defect.
- Real arithmetic, shown: total time = sum of step durations
  with parallel branches identified (critical path stated);
  sample count = groups × replicates × repeats, computed;
  budget = Σ line items (unit price × quantity) from the
  case's price/booking contract, each line traceable. If
  prices are absent, budget is `to-be-determined` with the
  quantity table ready to price — never invent prices.
- Replication reasoning at the level the material supports:
  state replicate structure (technical vs biological/independent),
  and sample-size basis honestly — if no effect size/variance
  is provided, say the design uses the material's stated n or
  flags n as a decision point with what a pilot must measure.
  Do not invent power numbers.

### Step 6 — Readout criteria, risks, anomalies （判读标准 + 风险和异常）

- Readout criteria decided before running: primary endpoint,
  success/failure thresholds, analysis method matched to the
  variable types, and the decision each outcome triggers
  (proceed / revise parameter / stop). Criteria written after
  seeing data are not criteria.
- Risk register: each risk gets failure mode （污染、无信号、
  重复性差、样本不足、设备排期冲突…), early indicator,
  impact on interpretability, mitigation, and a stop point
  （止损点） — the observable condition at which the run is
  halted or rerouted, plus the alternative path.
- Anomaly handling: predefine how outliers, missing data,
  failed controls, and out-of-range parameters are treated
  (exclude with rule, repeat, sensitivity check), so anomalies
  cannot be negotiated after the fact.
- Safety/ethics/availability confirmation items are listed
  as confirmations for the responsible humans — this skill
  never writes an unconfirmed suggestion as an executable
  fact, and never substitutes for safety or ethics review.

### Step 7 — Compare variants and optimize （优化）

When the case gives candidate plans, or when you generate
variants:

- Score every variant on the same explicit criteria:
  information gain (does it answer the question, how
  decisively), cost (computed budget), time (critical path),
  risk (register exposure), and feasibility under the stated
  contracts/domains. Show the criterion table; no vibes.
- A variant that violates a hard constraint (domain, budget
  cap, booking window, missing control) is infeasible, not
  "lower scoring" — say so and name the violated constraint.
- The recommended plan is either one variant or a revision
  that states, change by change, what was altered from which
  variant and why (change record). Version every plan
  (v1, v2…) and keep superseded versions identifiable.
- Sensitivity note: which single assumption, if wrong, most
  changes the recommendation — that assumption becomes the
  first decision point.

### Step 8 — Validate, then write outputs

1. Encode the recommended plan as `design.json` (schema in
   `templates/design.template.json`).
2. Run `scripts/validate_design.py design.json`. It checks:
   every variable has role + operational definition + unit;
   every parameter has a basis tag and lies inside its
   declared domain; every comparison has at least one control
   with a named confound; readout criteria non-empty; risks
   listed with stop points; no orphan steps (every step's
   equipment/materials are declared); arithmetic totals match
   line items (budget, sample count, critical-path time);
   variant table present when variants exist. Fix the plan,
   not the checker. Warnings may remain only if each is
   converted into a decision point in the output.
3. Write the design document (Markdown) from the validated
   JSON — prose follows the checked structure, never the
   other way round.
4. Write `/app/output/result.json`: `case_id`, all
   `output_contract` fields, `status`, sources with locations,
   uncertainties, decision points, confirmation items, and
   the change record. The three content blocks the topic
   requires must be present and separable: 实验方案 (hypothesis,
   variables, controls, steps, parameters, resources, readout
   criteria), 依据与风险 (basis for each choice; risk register
   and anomaly handling), 确认项 (safety, ethics, equipment
   availability, expert confirmations).

## Templates

- `templates/design.template.json` — the machine-checkable
  design schema: question, variables, comparisons/controls,
  parameters (with domains + basis tags), resources, steps,
  schedule arithmetic, budget lines, readout criteria, risks,
  anomalies, variants, decision points, confirmations.
- `templates/design-doc.template.md` — the human design
  document skeleton mirroring the JSON, with the six required
  elements as sections （假设与变量 / 对照组 / 设备材料 /
  时间成本 / 参数范围 / 风险和异常） plus variant comparison
  and confirmation items.

## Failure handling

- Missing equipment specs or budget: produce the plan with
  those items as `to-be-determined` decision points (required
  capability stated), quantities table ready to price, status
  `partial` — never fill with invented models or prices.
- Constraint conflict (time window vs sample count, domain
  vs required level): name the conflict quantitatively (the
  two numbers that collide), present the feasible options
  (reduce replicates, extend window, narrow domain use) with
  their costs, and let the researcher decide. Do not silently
  relax a hard constraint.
- Candidate plan violates a domain/contract: mark infeasible
  with the violated clause; a revision may fix it, recorded
  as a change.
- Material insufficient to define a variable operationally:
  state what measurement information is missing and design
  around the gap explicitly (pilot step to obtain it), rather
  than assuming a method.
- Validator errors that cannot be fixed from the material:
  keep them visible in `result.json` under uncertainties with
  the exact missing input named. A plan that hides its gaps
  fails review; a plan that itemizes them is usable.

## Configuration

- `scripts/validate_design.py` — stdlib-only Python 3.8+.
  Usage: `python3 scripts/validate_design.py <design.json>
  [--strict]`. Exit 0 = no errors (warnings allowed unless
  `--strict`); exit 1 = errors found; exit 2 = unreadable
  input. Prints one line per finding: `ERROR|WARN <path>:
  <message>`, then a summary line.
- No network, no third-party packages, no writes outside the
  paths the runtime contract names.

## Hard rules

- No parameter without a basis tag; no value outside its
  declared domain without an explicit infeasibility flag.
- No comparison without a control that names the confound it
  excludes.
- No readout criterion invented after the fact; thresholds
  are set in the plan.
- No invented prices, specs, literature values, power
  numbers, or safety approvals. Unknowns become decision
  points, not numbers.
- Every total is computed from line items and the arithmetic
  is shown; the validator recomputes it.
- Variants are compared on stated criteria; hard-constraint
  violations make a variant infeasible, not merely worse.
- Confirmation items (safety, ethics, availability, expert)
  are never written as settled facts.

## Bundled resources

- `scripts/validate_design.py` — design validator (see
  Configuration).
- `templates/design.template.json` — design schema.
- `templates/design-doc.template.md` — design document
  skeleton.
- `templates/mini-design.example.json` — a complete worked
  mini-design that passes the validator (illustrative values,
  not a formal case answer).
- `self-test.md` — a worked mini-design with real validator
  output on a sound plan and on a deliberately broken one.
