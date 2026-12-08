---
name: parameter-optimization
description: Given case materials (task description, prior experiment runs in tables or prose, parameter domains, equipment/material/safety constraints, budget), recommend next parameter settings — the script mines the materials itself, builds a parameter-response evidence table with source anchors, per-parameter advice (current value, recommended value and floating interval, evidence, expected effect, risks, validation levels; no-evidence parameters get an explicit exploration design), key-parameter ranking, interaction screen, next-batch recommendations each carrying evidence anchors, an expected-gain basis, risks and a concrete validation design, plus stopping criteria. Use whenever a task asks for 实验参数优化建议 / parameter optimization advice — which parameters to change, to what values, in what order, and when to stop.
---

# Parameter Optimization — 实验参数优化建议

## Do this first — 3 steps (the whole mandatory path)

The script mines the case material itself. Do **not** transcribe
domains or runs by hand before running it.

**Step 1 — mine and produce the full bundle (one command):**

```bash
python3 "$SKILL_DIR/scripts/optimize_params.py" init \
  --input-dir /input --work-dir /app/work --out-dir /app/output
```

This scans `/input` (case.json, task.md, CSV/TSV/JSON/Markdown
tables, prose), discovers parameters, domains, constraints, the
response and prior runs, writes `/app/work/domains.json` +
`/app/work/runs.csv` + `/app/work/review_checklist.md`, runs the
full analysis, and writes the complete bundle to `/app/output`.
The bundle already contains real recommendations. Read the
`MISSING:` lines it prints — they name exactly what needs review.

**Step 2 — review only the flagged items:**

```bash
cat /app/work/review_checklist.md
```

For each `MISSING:` item, do the smallest fix it names, e.g.:

- Low-confidence domain → check the material, correct
  `min`/`max`/`levels` for that parameter in
  `/app/work/domains.json`.
- Unmined binary file (PDF etc.) → if it carries runs or
  domains, extract its table rows into `/app/work/runs.csv`
  (same columns; add a `_source` value naming the file/row).
- Response direction defaulted → set `response.direction` in
  `/app/work/domains.json` from the task goal.
- No-evidence parameter → confirm its allowable range in
  `domains.json`; its exploration levels are already in the plan.

Do not hand-edit anything under `/app/output`.

**Step 3 — rebuild and verify (mandatory gate):**

```bash
python3 "$SKILL_DIR/scripts/optimize_params.py" build \
  --work-dir /app/work --out-dir /app/output --case /input/case.json
python3 "$SKILL_DIR/scripts/optimize_params.py" --verify --out-dir /app/output
```

Delivery requires `VERIFY PASS`. If `build` still prints
`MISSING:` items you can fix from the material, fix them and
rebuild (at most 2 rounds); remaining `MISSING:` items are
honest evidence gaps and stay named in `result.json`. Then read
`/app/output/advice.md` once for sanity: every recommendation
feasible, every per-parameter recommendation inside its feasible
interval, no unconfirmed suggestion stated as fact.

## Runtime contract

- Inputs: `/input/case.json` and `task.md`, plus the case's
  materials (prior experiment results, parameter domains,
  equipment/material/safety constraints, price/booking
  contracts, candidate plans). The miner reads the actual files;
  the material is the only factual basis. Nothing is filled
  from the topic label or memory — mined items carry source
  anchors and confidence, derivations are labeled.
- Work under `/app/work`. Final deliverables go to
  `/app/output`, exactly these files:
  1. `result.json` — `case_id` (from case.json) plus **every
     field named in case.json's `output_contract`, copied
     field-for-field**, plus `status`, the three required
     blocks below, `parameter_advice`, `key_parameters`,
     `missing`, `artifacts`, `uncertainties`, `self_check`.
  2. `evidence_table.json` and `evidence_table.csv` — the
     parameter–response evidence table: one entry per input
     row (run id, source anchor `file:row`, settings,
     response, conditions, feasibility, disposition).
  3. `recommendations.json` — the recommendation list; each
     entry carries settings, basis tag, evidence anchors,
     expected-gain basis, risks, feasibility, and a
     validation design.
  4. `parameter_advice.json` — per-parameter advice: current
     value (+source), recommended value and floating interval,
     evidence (trend bins with run ids, sensitivity rank),
     expected effect with basis, risks, validation levels.
     Parameters with no usable evidence carry
     `evidence_status: "no_evidence"`, the explicit statement
     无证据，建议先做探索实验， and concrete exploration levels.
  5. `validation_plan.md` — validation experiment plan with
     explicit design matrices and decision rules, including
     per-parameter validation levels.
  6. `advice.json` — full machine-checkable analysis.
  7. `advice.md` — the human-readable advice document.
  8. `mining_report.json` — every mined item with source
     anchor and confidence; files not mined and why.
- The three required content blocks, present and separable
  in `result.json` and `advice.md`:
  - **实验方案** (`experiment_plan`): hypothesis/goal,
    variables with recommended values and feasible intervals,
    key parameters, per-parameter advice, optimum region,
    controls, steps, resources, readout criteria.
  - **依据与风险** (`evidence_and_risks`): evidence basis
    per recommendation; trends, interactions, risk register
    and anomaly handling.
  - **确认项** (`confirmation_items`): safety, ethics,
    equipment availability, expert confirmations. Never
    write an unconfirmed suggestion as an executable fact.
- `status` is `complete` only when the script's self-check
  passes, the mode is normal, and every contract field has
  a derivable value; otherwise `partial` with
  `partial_reasons` naming each gap. A partial bundle is
  always written — an empty output directory is a failure.
- Budget: 64 model requests, 900 seconds. The 3-step path
  uses a handful; spend the rest on Step 2 review quality.

## What the miner does (so review is fast)

- **Tables**: CSV/TSV files, Markdown tables, JSON arrays of
  run objects, and tables embedded in case.json strings.
  Columns are classified as parameters / response / cost /
  id / conditions by alias + numeric shape. Rows from all
  tables merge into one runs table; every row keeps its
  original `file:row` anchor (`_source` column).
- **Domains**: explicit prose ranges (`120–220 °C`, `[a, b]`,
  `A ≤ X ≤ B`), stated bounds （不超过/不低于/上限/下限 or
  `X ≤ N` adjacent to the parameter name), steps, and units.
  A stated bound that historical runs violate is kept as a
  hard limit — violating runs are dispositioned
  `excluded_infeasible`, and a bound conflicting with a
  stated range is carried as a constraint so the conflict
  is detected. No prose domain → derived from observed runs
  (range +10%, basis `derived_from_runs`, low confidence,
  flagged in `MISSING:`).
- **Constraints**: linear prose constraints (`T + 10c ≤ 235`)
  with coefficient parsing; safety keywords mark the
  constraint `safety: true`. Single-parameter bounds feed
  domains, not the constraint list.
- **Response**: alias-scored column choice; direction from
  goal keywords （最大化/最小化…), defaulted only when the
  material is silent — and then flagged.
- **Also mined**: budget and per-run cost, current/baseline
  settings, candidate plans (JSON or table rows without a
  response), response method and acceptable fluctuation.
- **Not mined**: binary files (PDF/DOCX/images) are listed
  in `files_not_mined` with the exact fix (extract into
  runs.csv/domains.json). Mining uncertainty never blocks
  the bundle; it is labeled and surfaced as `MISSING:`.

## Analysis rules (what the bundle guarantees)

- **Evidence table first.** Every input row has a
  disposition (`used`, `excluded_infeasible`,
  `excluded_missing_response`, `excluded_unparseable`).
  Nothing is silently dropped.
- **Trends** carry bin means with run ids; a monotone
  verdict requires ≥2 runs per bin and spread above the
  replicate noise. Quote trends only in that anchored form.
- **Surrogate** (quadratic, LOO RMSE reported) is graded
  `usable` or `weak`. Parameters constant across prior runs
  are excluded from the fit (their features are collinear
  and would fabricate sensitivity/interactions); their
  effects are reported as not estimable. Weak (LOO/SD > 0.6,
  or an optimum prediction implausibly beyond the observed
  best) demotes exploitation to the best observed run's
  neighborhood and withholds the optimum's gain claim.
  Predictions outside the observed box are always withheld.
- **Key parameters**: ranked by surrogate sweep range
  (fallback |Pearson r| × response SD / bin spread); the
  key set is the smallest set covering ≥70% of total
  importance. A constant parameter scores 0 here and is
  handled by exploration — never declared unimportant.
- **Interactions**: cross-term swing ranking with quadrant
  run anchors for the top pair (2×2 cell contrast when no
  surrogate). Notable pairs are flagged on both parameters'
  advice: do not tune them one at a time.
- **Optimum region**: per-parameter floating interval where
  the prediction stays within one LOO band of the optimum
  (one-at-a-time slices; the joint region is smaller).
- **Modes:** `normal`; `exploration_design` (too few runs —
  recommendations are a coverage design, no optimum
  claimed); `constraint_conflict` (feasible region empty —
  recommendations are relaxation options with joint amounts,
  explicitly infeasible, for the researcher to decide).

## Review checklist (Step 2 in detail)

For each recommendation in `/app/output/recommendations.json`,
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
6. Per-parameter advice: recommended values inside their
   feasible intervals; `no_evidence` parameters have
   exploration levels, not invented values; mined domains
   flagged low-confidence have been confirmed or corrected.

If any check fails, fix the work-dir inputs (domains/runs)
and rerun `build`. Do not hand-edit `result.json` numbers.

## Worked example (runnable verbatim)

Input files ship in `examples/case_input/` (case.json,
task.md with prose domains + a safety bound, runs.csv with
6 runs including one replicate pair):

```bash
python3 scripts/optimize_params.py init \
  --input-dir examples/case_input \
  --work-dir /tmp/po-we-work --out-dir /tmp/po-we-out
# status: complete, mode: normal, feasible runs: 6/6,
# recommendations: 6, self_check: PASS
# MISSING: parameter 温度: weak evidence ...
# MISSING: parameter 反应时间: weak evidence ...

python3 scripts/optimize_params.py build \
  --work-dir /tmp/po-we-work --out-dir /tmp/po-we-out \
  --case examples/case_input/case.json

python3 scripts/optimize_params.py --verify --out-dir /tmp/po-we-out
# VERIFY PASS: status=complete, artifacts=8, recommendations=6
```

Expected outputs in `/tmp/po-we-out`: the eight artifacts
listed in the Runtime contract; `result.json` carries
`case_id: worked-example-case` and all nine contract fields
filled; per-parameter advice centers on the champion
（温度 180 °C, interval [171, 189]; 反应时间 40 min,
interval [35, 45]) with validation levels [175, 180, 185]
and [35, 40, 45]; the replicate pair (180 °C, 40 min →
78.9 / 77.6) yields pooled noise SD 0.9192. This is an
illustrative example, not a formal case answer. A larger
synthetic case with a known true optimum, planted
interaction and a no-evidence parameter is exercised by
`examples/selftest_v3.py` (see `self-test.md`).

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
- Mined values are labeled with basis and confidence;
  a low-confidence domain is a review item, not a fact.

## Failure handling

- Missing/unreadable material: `init` still writes the
  bundle from whatever could be mined; unmined files and
  gaps are named in `MISSING:` and `review_checklist.md`
  with the exact fix.
- No usable prior runs: space-filling first batch inside
  the feasible domain; every parameter gets exploration
  levels; no optimum claim.
- Constraint conflict: joint relaxation amounts at the
  least-violating point are reported as decision options;
  safety constraints are never relaxed by this skill.
- Budget too small for an informative batch: the cost
  arithmetic says so; trim exploration points first and
  state what information is given up.
- Material internally inconsistent (e.g. a recorded run
  outside the stated domain): the evidence table
  dispositions it; the inconsistency is listed under
  uncertainties for the researcher.
- Work dir not initialized: `build` writes a fallback
  bundle naming the fix (run `init` first).

## Configuration

- `scripts/optimize_params.py` — stdlib-only Python 3.8+,
  no network; `init`/`build` write only under `--work-dir`
  and `--out-dir`.
- Deterministic given `--seed` (default 7): same inputs,
  same bundle, byte-identical `result.json`.
- Legacy direct mode (`--runs/--domains`) remains available
  for pre-encoded inputs; `init`/`build` are the primary
  path on platform cases.
- Exit codes: 0 = bundle written (read `status` inside
  `result.json`); 1 = `--verify` failures; 2 = output
  directory unwritable.

## Hard rules

- Never invent a parameter range, a response value, a
  price, or a safety approval. Unknowns become labeled
  derivations or decision points — never silent facts.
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

- `scripts/optimize_params.py` — input miner, analysis,
  recommendation + per-parameter advice builder, bundle
  writer, and `--verify` gate.
- `templates/domains.template.json` — domain contract
  schema (for hand-encoded legacy inputs);
  `templates/runs.template.csv` — runs table shape;
  `templates/advice-doc.template.md` — advice skeleton.
- `examples/case_input/` — the worked-example case above;
  `examples/` — synthetic case with a known true optimum
  (legacy-mode regression); `examples/minimal/` — minimal
  legacy example; `examples/selftest_v3.py` — v3
  ground-truth test battery (mining, lazy-agent path,
  build-after-fix, prose-only, conflict, platform layout).
- `self-test.md` — ground-truth verification records for
  v1/v2/v3, including noise, conflict, sparse, messy-input,
  mining and fallback paths.
