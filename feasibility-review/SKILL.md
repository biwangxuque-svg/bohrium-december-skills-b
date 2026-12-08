---
name: feasibility-review
description: Review whether an existing experiment design can actually be executed as written — seven-category checklist （假设与变量 / 对照组 / 设备材料 / 时间成本 / 参数范围 / 风险与异常 / 伦理与安全）, per-dimension verdicts anchored to the design text and constraint sources, all budget/time/material/sample arithmetic independently recomputed by a bundled checker, and every blocking issue paired with the minimal change that unblocks it. Use whenever a task asks to assess, review, or check the feasibility of an experiment plan （实验方案可行性评估/方案审查）, including versioned candidate plans.
---

# Feasibility Review — 实验方案可行性评估

## Why this skill exists

Experiment plans pass on paper: the route reads clearly, the
indicators look reasonable, the method cites literature. What
decides whether the plan can start is a different set of
constraints — equipment in place or not, booking queues,
material lead times, sample source and quantity, person-hours
per step, parameter tolerances with a basis, failure handling,
and ethics/safety approvals. Those constraints live scattered
across the plan document, equipment lists, procurement records,
SOPs, and approval forms.

Base agents fail this review in predictable ways: they judge
only "technically reasonable" and never check "resources in
place"; content the plan does not state is treated as already
satisfied; time and cost are one felt number with no estimate
basis; conclusions stop at "建议进一步确认" so the team must
hire a second review; and no source locations or plan versions
are recorded, so nobody can later tell whether the plan changed
or the review erred.

This skill forces the review a PI would sign: every check item
landed on a specific section, parameter, or list row of the
design; every number recomputed, not trusted; every verdict
executable — "feasible with changes" names the changes; and
the same plan re-reviewed from the record yields a comparable
conclusion.

## Runtime contract

- Inputs: `/input/case.json` and `task.md`, plus the design
  under review and its constraint materials (equipment lists,
  price/booking contracts, SOPs, sample records, approval
  forms) as the case provides them. Read the actual files; the
  provided material is the only factual basis.
- Work under `/app/work`. Deliverables go to `/app/output`:
  - `result.json` — `case_id` plus every field named in the
    case's `output_contract`, copied field-for-field.
  - The feasibility report artifact (Markdown): the review a
    team can act on without a second review.
  - The review-input JSON the checker ran on, plus the
    checker's raw output, so the arithmetic is re-runnable.
- Save a provisional `result.json` early (honest `status`,
  verdicts known so far, gaps listed), then improve it. A
  partial result must name its limits.
- Honest status always. Never invent prices, equipment specs,
  lead times, timelines, sample availability, or approvals.
  Planning scenarios in the case material are organizer
  contracts for this review, not vendor quotes or safety
  approvals, and must be labeled as scenarios.
- Budget: 64 model requests, 900 seconds. Spend them on the
  checklist and the recomputation, not on prose polish.

## The one rule that governs everything

**"Not written" is not "satisfied."** If the design or the
constraint material does not state a fact a check needs, the
verdict for that item is `cannot-judge-from-materials` and the
missing input is named. Defaulting silence to compliance is
the exact failure this skill exists to prevent.

## Verdicts and severity

### Per-dimension verdicts

Each of the six review dimensions (Step 3) receives exactly
one verdict:

- `feasible` — every check in the dimension passes on stated
  material, with recomputed arithmetic where numbers exist.
- `feasible-with-changes` — blocked as written, but each
  blocking issue has a minimal change (Step 6) that unblocks
  it inside the stated constraints.
- `infeasible` — at least one blocking issue has **no fix
  within stated constraints** (the constraint itself must
  change: more budget, longer window, different equipment,
  different question).
- `cannot-judge-from-materials` — the material lacks a fact
  the dimension needs; the missing input is named. This is a
  finding about the plan's completeness, not a pass.

The overall verdict is the worst dimension verdict, with
precedence: `infeasible` > `feasible-with-changes` >
`cannot-judge-from-materials` > `feasible` — except that a
`cannot-judge-from-materials` on a dimension the case makes
load-bearing (e.g. ethics for animal work) caps the overall
verdict at `cannot-judge-from-materials` until the input
arrives; say so explicitly rather than averaging.

### Severity grading for individual issues

- `S1 blocker` — as written, the plan cannot start, cannot
  finish, or cannot answer its question (missing control,
  parameter outside its domain, budget over cap, critical
  path over window, required equipment unavailable, ethics
  approval path absent where one is required).
- `S2 major` — the plan can run but the result would be
  uninterpretable, unreproducible, or unsafe to rely on
  (confounder uncontrolled and unmeasured, readout criterion
  undefined, claimed totals that do not recompute, sample
  arithmetic wrong).
- `S3 minor` — completeness or clarity defects that cost
  rework but not validity (missing units, unstated storage
  condition, version not recorded).
- `S0 info` — verified-consistent facts worth recording
  (recomputed totals that match, headroom figures).

## The procedure

### Step 1 — Inventory the case and pin versions

Read `case.json`, `task.md`, the design under review, and
every constraint file. Record, each with its source location:

- The design's identity: title, version (v1/v2/…), date if
  stated. **Versioned candidate plans are reviewed one by
  one** — never merge facts across versions. If a plan has no
  version marker, say so (S3) and review the text as given.
- The research question/hypothesis as the design states it.
- The constraint set: budget cap and price/booking contract,
  time window, equipment list with status, material inventory
  and lead times, sample source and availability, finite
  parameter domains, SOPs, ethics/safety approval state.
- The `output_contract` fields, verbatim.

### Step 2 — Build the checklist from the seven categories

Every review covers all seven categories; an empty category
is itself a finding ("the design does not address X"):

1. **假设与变量 (hypothesis & variables)** — is the question
   testable as stated; does every variable have an operational
   definition (how set/measured, unit, instrument, range);
   are confounders named and handled (controlled / measured /
   accepted limitation)?
2. **对照组 (controls)** — does each comparison the hypothesis
   needs have a control; does each control name the confound
   or artifact it excludes; does the control differ from
   treatment only in the independent variable (secondary
   differences named as limitations); randomization/blocking/
   blinding stated or marked not-applicable with a reason?
3. **设备材料 (equipment & materials)** — for every equipment
   item and consumable the steps require: model/range or
   required capability stated; availability status one of
   `available` （已具备） / `outsourcable` （可外协） /
   `needs_purchase` （需采购） / `unavailable` （不具备） /
   `unknown`; quantity sufficiency recomputed (Step 5);
   substitutability declared with what a substitute must
   preserve.
4. **时间成本 (time & cost)** — per-step durations decomposed
   into equipment occupancy, manual work, waiting, and
   turnaround, each with an estimate basis; critical path vs
   window; budget lines vs cap; sample count arithmetic;
   ethics-approval and procurement lead times inside the
   window or flagged.
5. **参数范围 (parameter ranges)** — every parameter value
   inside its finite domain; domain basis identified (SOP /
   manual / case contract / literature in the material);
   tolerance and out-of-range handling predefined.
6. **风险与异常 (risk & anomaly)** — failure modes named
   （污染、无信号、重复性差、样本不足、设备排期冲突、批次差异、
   参数越界…), each with early indicator, impact on
   interpretability, mitigation or degradation path, and a
   stop point （止损点） with the alternative route; anomaly
   rules (outliers, missing data, failed controls) predefined.
7. **伦理与安全 (ethics & safety)** — does the design involve
   animals, human samples/data, hazardous reagents, or
   personal data; if so, which approval level and materials
   the material requires, the stated approval state
   (approved / submitted / not started / unstated), and
   whether the approval timeline fits the window. This skill
   flags the compliance path; it never grants or substitutes
   for approval, and never writes an unconfirmed item as an
   executable fact.

### Step 3 — Judge six dimensions, anchored

Map the seven categories onto six verdict dimensions. Every
judgment cites two anchors: the design text (section /
parameter / list row) and the constraint source (contract
clause / inventory row / SOP item) it was checked against.

1. **Scientific soundness** （假设与变量 + 对照组 + readout):
   can this design, executed perfectly, answer its question?
   A missing control, an undefined readout criterion, or a
   readout that does not measure the dependent variable is
   S1 regardless of resources.
2. **Resource feasibility** （设备材料 + samples): statuses
   resolved, quantities recomputed, sample source and count
   matched against availability and storage conditions.
3. **Time feasibility** （时间成本， time half): critical path
   recomputed from step durations and dependencies; lead
   times (procurement, booking, approval) placed on the same
   timeline; the binding constraint named.
4. **Cost feasibility** （时间成本， cost half): budget
   recomputed line by line against the cap; unpriced lines
   are cannot-judge, never priced by invention.
5. **Risk & safety** （风险与异常）: register completeness,
   stop points observable, degradation paths real (a fallback
   that needs the same unavailable equipment is not a
   fallback).
6. **Compliance & ethics** （伦理与安全）: approval path
   identified where the material raises it; state and
   timeline checked; unstated state = cannot-judge, not
   compliant.

### Step 4 — Encode and recompute (never trust stated totals)

Transcribe the design's quantitative skeleton into the
review-input JSON (`templates/review-input.template.json`):
budget lines with contract prices, steps with durations and
dependencies, materials with per-run quantities and
availability, sample structure, parameters with domains,
equipment with status and lead times. Then run:

```
python3 scripts/check_feasibility.py <review-input.json>
```

The checker independently recomputes: line totals and grand
total vs cap and vs claimed totals; dependency cycles;
critical-path duration vs window and vs claimed duration;
material required = per-run × runs × (1 + wastage) vs
available; sample total = groups × replicates × repeats vs
available; parameter values vs domains; equipment lead time
vs earliest first-use step. Fix the transcription, never the
checker; a checker BLOCKER is an S1 issue in the report, a
checker MAJOR is at least S2.

Time estimates the checker cannot recompute (a duration with
no stated basis) are flagged in prose: an estimate without a
basis is `cannot-judge`, and the report states what evidence
would ground it (SOP timing, booking record, pilot run).

### Step 5 — Issue register

One row per issue, no prose-only findings:

| field | content |
|---|---|
| id | F-01, F-02, … |
| dimension / category | one of the six / seven |
| severity | S1 / S2 / S3 / S0 |
| design anchor | section / parameter / list row, quoted or located |
| constraint anchor | contract / inventory / SOP location checked against |
| finding | what is wrong, with recomputed numbers where applicable |
| minimal change | Step 6 output, or "no fix within stated constraints" |
| owner of the fix | plan author / lab ops / ethics office / expert confirm |

### Step 6 — Minimal changes, honestly bounded

Every S1/S2 issue is paired with the **smallest change that
unblocks it**: reduce replicates (with the new recomputed
totals), move a parameter inside its domain (naming the
value), add the missing control (naming the confound it
excludes), resequence steps off the critical path, substitute
equipment (naming what must be preserved), split the run into
phases. Each minimal change is itself re-checked: if it
breaks another dimension (cheaper but underpowered, faster
but over the material limit), say so and iterate once. If no
change inside the stated constraints unblocks the issue,
write exactly that — "no fix within stated constraints" —
and name the constraint that would have to move, with the
quantitative gap (e.g. "needs +2,000 over cap" or "+72 h
over window"). Never silently relax a hard constraint to
make a plan pass.

### Step 7 — Versioned plans: compare, do not blend

When the case provides multiple candidate plan versions,
review each version through Steps 2–6 independently, then
add a comparison table: per-dimension verdicts side by side,
issues fixed / introduced / carried over between versions,
and which version is closest to feasible with its remaining
minimal changes. A later version is not assumed better; a
regression (a fix that breaks another dimension) is reported
as one.

### Step 8 — Write outputs

1. `result.json`: `case_id`, all `output_contract` fields,
   `status`, and the three content blocks the topic requires,
   separable: **实验方案** (the design as reviewed: hypothesis,
   variables, controls, steps, parameters, resources, readout
   criteria — restated from the design, with gaps marked),
   **依据与风险** (per-dimension verdicts with anchors, the
   issue register, recomputed arithmetic, risk/stop-point
   assessment), **确认项** (safety, ethics, equipment
   availability, and expert confirmations still outstanding —
   never written as settled facts). Include sources with
   locations, uncertainties, the plan version reviewed, and
   the checker output reference.
2. The feasibility report (Markdown, skeleton in
   `templates/feasibility-report.template.md`): verdict
   summary table first, then per-dimension sections, the
   issue register, minimal changes, and confirmation items.
   An executive reader must reach the verdict in the first
   screen; an auditor must reach every anchor.
3. The review-input JSON and checker output under
   `/app/output`, so a third party can re-run the arithmetic.

## Templates

- `templates/review-input.template.json` — the quantitative
  skeleton the checker recomputes (budget, schedule DAG,
  materials, samples, parameters, equipment).
- `templates/feasibility-report.template.md` — the report
  skeleton: verdict table, six dimension sections, issue
  register, minimal changes, confirmations, re-run record.

## Failure handling

- **Design missing pages/sections, parameters unstated,
  equipment unspecified**: review what exists; each missing
  input becomes a `cannot-judge-from-materials` item naming
  exactly what is needed. Never reconstruct the missing
  content from similar studies.
- **Design internally contradictory** (two different values
  for one parameter, totals that disagree): report both
  anchors, judge against the stricter reading, and mark the
  contradiction S2 (S1 if it changes a verdict). Do not pick
  the convenient reading silently.
- **Constraint material absent** (no price contract, no
  equipment list): the affected dimension is cannot-judge;
  still recompute everything that can be recomputed (sums,
  critical path, quantities) and present the ready-to-price /
  ready-to-check tables.
- **Overlong design**: inventory by section first, review
  category by category; if budget runs short, deliver the
  provisional report with unreviewed sections listed by name
  rather than thinning every section.
- **Checker input unusable** (exit 2): fix the transcription;
  if the design's numbers cannot be encoded because they are
  absent, that absence is the finding.
- **Ethics/safety state unstated**: cannot-judge with the
  approval path the material implies; the review never
  certifies compliance.

## Configuration

- `scripts/check_feasibility.py` — stdlib-only Python 3.8+.
  Usage: `python3 scripts/check_feasibility.py
  <review-input.json> [--json]`. Exit 0 = no BLOCKER
  findings; exit 1 = at least one BLOCKER; exit 2 = input
  unreadable. Prints `BLOCKER|MAJOR|MINOR|INFO <path>:
  <message>` lines, per-dimension arithmetic verdicts, and a
  summary. The checker's verdicts cover arithmetic only; the
  scientific-soundness, risk, and compliance verdicts are the
  reviewer's, argued from anchors.
- No network, no third-party packages, no writes outside the
  paths the runtime contract names.

## Hard rules

- "Not written" is never "satisfied"; silence yields
  `cannot-judge-from-materials` with the missing input named.
- Every verdict and every issue carries a design anchor and a
  constraint anchor; unanchored judgments are not findings.
- Every number is recomputed; claimed totals are evidence to
  check, not facts to repeat.
- Every S1/S2 issue pairs with a minimal change or an
  explicit "no fix within stated constraints" plus the
  quantitative gap.
- No invented prices, specs, lead times, timelines, sample
  availability, or approvals. Unknowns become named missing
  inputs, not numbers.
- Versioned plans are reviewed separately; facts never leak
  across versions.
- Confirmation items (safety, ethics, availability, expert)
  are never written as settled facts, and this review never
  substitutes for ethics or safety review.

## Bundled resources

- `scripts/check_feasibility.py` — arithmetic recomputation
  checker (see Configuration).
- `templates/review-input.template.json` — checker input
  schema.
- `templates/feasibility-report.template.md` — report
  skeleton.
- `examples/feasible.example.json` /
  `examples/infeasible.example.json` — worked checker inputs
  (illustrative values, not formal case answers).
- `self-test.md` — real checker output on the feasible and
  infeasible examples, plus a dependency-cycle case.
