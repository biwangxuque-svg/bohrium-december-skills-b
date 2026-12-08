---
name: paper-reproduction-verification
description: Reproduce a paper's reported results and verify them defensibly — inventory every reproduction target with its exact reported value, conditions, and source locator; restore method elements and parameters with provenance (stated in paper / inferred from code / set by reproducer), grading every missing element fatal / inferable / negligible; account for provided vs missing materials without silent substitution; declare tolerance bands before running; execute candidate variants, seeds, and perturbations with checkpoints; issue per-target match/near/mismatch verdicts under hard gates (tolerance, reported-CI containment, seed-median stability); attribute every discrepancy to ranked candidate causes each with a discriminating check that was actually run; and deliver a graded reproducibility report (reproduced / partially reproduced / not reproduced / cannot judge) derived by hard rules from the verdict table, re-runnable by a third party from the recorded environment snapshot, decision log, commands, and output hashes. Use for paper-reproduction and method-verification tasks over provided papers, appendices, code, logs, and datasets.
---

# Paper Reproduction & Method Verification — 论文复现与方法验证

## Why this skill exists

Most failed reproductions fail twice. The first failure is numeric: the
reproduced metric does not match the paper's. The second failure is
epistemic: nobody can tell *why*. The reproducer quietly used the
repository's default hyperparameters instead of the paper's, substituted a
similar dataset for the missing one, widened the tolerance after seeing the
result, or fixed a discrepancy by tweaking until the numbers agreed — and
then reported "reproduced" or "not reproduced" as if either word meant
something. The paper, meanwhile, may genuinely underspecify a tie-breaking
rule, report a metric computed on data it never released, or contain a plain
reporting error. A reproduction that cannot distinguish **the method is
wrong** from **the method is underspecified** from **our implementation
differs** has produced a number, not knowledge.

This skill runs reproduction as an auditable loop with four obligations:

- **找得齐 (materials located).** Every material the paper declares —
  code, data, parameters, dependencies, license — is located to a concrete
  version or registered as missing. Missing is a finding, never a silent
  skip.
- **跑得对 (restored, not improvised).** Method elements and parameters
  are restored from the paper's own statements, each with provenance:
  *stated in paper*, *inferred from code*, or *set by reproducer*. Repo
  defaults and local habits are not provenance. Every missing element is
  graded **fatal** (blocks a central target), **inferable** (a defensible
  reading exists — run it as variants), or **negligible** (no plausible
  effect, justification recorded).
- **对得上 (compared under pre-declared tolerance).** Tolerance bands are
  written down before any run. A deviation inside the band — or inside the
  paper's own reported confidence interval — is a match; a deviation
  outside is a discrepancy to attribute, not a band to widen.
- **讲得清 (attributed and re-runnable).** Every discrepancy gets ranked
  candidate causes, each with a discriminating check that was actually run
  or explicitly labelled cannot-run / not-run. The final verdict is graded
  — reproduced / partially reproduced / not reproduced / cannot judge —
  derived by hard rules from the per-target verdict table, and a third
  party can re-run the whole thing from the environment snapshot, decision
  log, recorded commands, and output hashes.

## Runtime contract

- Inputs: `/input/case.json` (read `case_id` and **every**
  `output_contract` field — they define the required result shape) and
  `task.md`, plus the case materials they point to: paper text/PDF,
  appendices, supplementary material, code or candidate method
  implementations, datasets, logs, and any stated constraints. Read the
  actual files; never assume a paper's contents from its title or a file
  label. Organizer-provided synthetic experiments are evidence about the
  provided materials only — they are not the original authors' code, a
  physical experiment, or a full benchmark reproduction, and the report
  must not present them as such.
- The skill is installed at `/skills/weekly-skill`. Set
  `SKILL_DIR=/skills/weekly-skill` (or the directory containing this
  SKILL.md) and invoke every script by absolute path
  (`python3 $SKILL_DIR/scripts/reproduce.py ...`). Never invoke a script
  by bare filename — the working directory will not contain it.
- Work under `/app/work`. Copy inputs there first; originals under
  `/input` are read-only evidence.
- Deliver under `/app/output` (all written by `reproduce.py finalize`):
  - `result.json` — `case_id` plus **all** `output_contract` fields,
    honest `status` (`complete` / `partial`), the graded verdict and its
    basis, unfilled fields named, sources, uncertainties, artifact list.
  - `verdicts.json`, `verdict_table.md` — per-target, per-variant
    verdicts with diffs, relative diffs, verdict basis, locators, run
    references.
  - `discrepancy_register.md` — every discrepancy with ranked candidate
    causes, discriminating checks, and attribution state.
  - `materials_register.md`, `method_elements.md`, `parameter_table.md`
    — the located/missing materials, the eight-element method checklist
    with obstacle grades, and the parameter restoration table.
  - `sensitivity.json` — seed-group medians, match stability, and
    perturbation verdict flips.
  - `reproduction_report.md` — the assembled report (materials, method
    elements, targets, parameters, environment, runs, verdicts,
    sensitivity, attribution, graded conclusion, re-run instructions).
  - `rerun_manifest.json` — ordered re-run commands plus SHA-256 of
    every artifact; `self_check.json` — the finalize self-check.
  - Input copies (`targets.json`, `obtained.json`, and any of
    `parameters.json`, `method_elements.json`, `materials.json`,
    `attribution.json`, `runs.json`, `env_snapshot.json`) so `verify`
    and third parties can recompute everything from the output alone.
- **Save a provisional `result.json` first** (Step 0 runs `init`, which
  writes a field-complete partial result immediately), then let
  `finalize` replace it after every checkpoint. A run that fails midway
  must still leave honest partial deliverables; `finalize` never exits
  with zero artifacts.
- Never fabricate reproduction outcomes, parameter values, dataset
  contents, or software state. If a target cannot be attempted, the
  result says so and names what is missing. A missing dataset is never
  replaced by a similar one without renaming the target and downgrading
  the claim.
- Execution budget is finite. Spend it checkpoint-first: inventory,
  method-elements checklist, and tolerance declaration before any
  expensive run; discriminating checks before re-runs; never re-run a
  passed checkpoint whose inputs have not changed.

## Judging and grading hard gates (enforced by reproduce.py)

Per target, per variant (seed groups judged on the median):

- **match** — `|obtained − reported| ≤ tolerance`, OR obtained inside
  the paper's reported CI (`reported_ci`, or `reported ± reported_sd`)
  with basis `within_reported_ci`.
- **near** — inside the reported CI widened by the rounding unit
  (`near_reported_ci`), or `|diff| ≤ rounding unit` implied by the
  printed precision (`rounding_unit`), or `|diff| ≤ 2×tolerance` with
  same sign (`near_band_2tol` — this basis requires attribution).
- **mismatch** — anything else. A mismatch is not yet a verdict on the
  paper; it is an entry in the discrepancy register.
- **variant_dependent** — at least one variant matches and at least one
  does not: an underspecified choice drives the target.
- **not_attempted** / **not_attemptable** — attemptable but not run
  (reason recorded) / required materials missing (items named).

Sensitivity flags (computed, not asserted):

- **low_seed_stability** — a seed group's median verdict is match but
  fewer than half the seeds individually match.
- **perturbation_sensitive** — a perturbed run's verdict differs from
  the base verdict for the same variant.

Overall grade (derived by hard rules from the verdict table):

- **cannot_judge** — no attemptable target was attempted.
- **reproduced** — every attemptable target is match or rounding/CI
  near, nothing is not_attempted, no central target is
  not_attemptable, and no central target carries a sensitivity flag.
- **not_reproduced** — a central target mismatches with attribution
  resolved to `method_error` or `reporting_error` (sub-case: the
  materials do not support the claim), or a central target is
  not_attemptable because declared materials are missing (sub-case:
  not reproducible from the provided materials).
- **partially_reproduced** — anything else with at least one attempted
  target. The basis lists exactly which claims stand.

Attribution gates (machine-checked by `finalize` and `verify`): every
mismatch, variant_dependent target, and `near_band_2tol` near needs an
`attribution.json` entry; every candidate cause carries a discriminating
check and a status (`ran` with result and supports true/false,
`cannot_run`, or `not_run`); a `resolved` attribution needs a supporting
ran check and `implementation_difference` refuted by a ran check (unless
it is itself the attributed cause); `method_error` additionally requires
every variant to mismatch. Unfilled attribution fails the self-check —
prose cannot substitute for checks actually run.

## The procedure (run it literally)

### Step 0 — Locate the skill, stage inputs, write the provisional result

```bash
SKILL_DIR=/skills/weekly-skill
mkdir -p /app/work /app/output
cp /input/case.json /app/work/case.json 2>/dev/null || true
python3 $SKILL_DIR/scripts/reproduce.py init \
  --case /input/case.json --out-dir /app/output
python3 $SKILL_DIR/scripts/env_snapshot.py \
  --out /app/work/env_snapshot.json <every input file...>
```

1. List every input file; classify each as paper / appendix / code /
   data / log / constraint / other. Read the actual files.
2. Confirm `init` wrote `/app/output/result.json` with `case_id` and
   every contract field present (values pending). From here on, a
   field-complete partial result always exists.

### Step 1 — Materials register and method-elements checklist

Write `/app/work/materials.json` (template:
`templates/materials.template.json`) and
`/app/work/method_elements.json` (template:
`templates/method-elements.template.json`).

1. For each material the paper declares (code repository, dataset,
   pretrained weights, evaluation script, license, supplementary
   tables): record declared-where locator, located version (commit,
   release, SHA-256) or `missing`, and what its absence blocks. A
   material that cannot be located is a register entry with status
   `missing`, never an omission.
2. Fill the eight method elements — `data`, `preprocessing`, `model`,
   `hyperparameters`, `random_seed`, `environment_versions`,
   `evaluation_metric`, `split_protocol` — each with: paper statement
   (or "not stated"), locator, restored value, status (`stated` /
   `inferred` / `reproducer_set` / `missing`). For every `missing`
   element assign an obstacle grade:
   - `fatal` — blocks at least one target; list `affected_targets`;
     those targets must be `attemptable: false`.
   - `inferable` — a defensible reading exists; the affected targets
     must be run under at least two variants, or the choice recorded
     with a `decision_ref`.
   - `negligible` — no plausible effect; a written `justification` is
     mandatory.
3. Underspecification is itself a finding. "The paper does not state the
   tie-breaking rule" belongs in the checklist and the report, with the
   targets it affects.

### Step 2 — Claim inventory: fix targets and tolerances before any run

Write `/app/work/targets.json` (template:
`templates/targets.template.json`). Each target:

```json
{"id": "T1", "name": "test accuracy",
 "reported": 0.883, "reported_text": "88.3%",
 "reported_ci": [0.86, 0.90],
 "conditions": "threshold classifier, raw scores, full 60-sample set",
 "source_locator": "Table 2, row 1",
 "tolerance": {"type": "abs", "value": 0.005},
 "attemptable": true, "central": true}
```

Rules:

- `reported` is the paper's exact value with printed precision
  preserved (`reported_text`). Rounding in the paper is part of the
  evidence: `0.30` carries a rounding unit of 0.01, and judging uses it.
- Record `reported_ci` (or `reported_sd`) whenever the paper reports
  uncertainty; containment inside the paper's own CI is a match.
- `conditions` states dataset, split, preprocessing, and metric
  definition as the paper states them. If the paper does not state a
  condition, write `not stated`; do not fill it in from habit.
- Every target gets a `source_locator` (page, section, table, figure,
  appendix). A target without a locator is not a target; it is a rumor.
- Mark `central: false` only for claims peripheral to the paper's main
  conclusions, with a `centrality_basis`. Centrality drives the grade:
  a central not-attemptable target makes the paper not reproduced from
  the provided materials.
- Declare every tolerance **before any run** and justify the policy in
  `tolerance_policy`: exact for counts and deterministic
  recomputations; absolute/relative bands sized to reported precision
  and known variability (seed variance, rounding) — stated, not vibes.
  Bands declared after seeing results are not bands; they are
  curve-fitting.
- Targets whose required materials are missing are
  `attemptable: false` with `missing` items named (each must appear in
  the materials register). They stay in the inventory and the report.

Validate the structure now, before spending run budget:

```bash
python3 $SKILL_DIR/scripts/reproduce.py validate \
  --targets /app/work/targets.json \
  --method-elements /app/work/method_elements.json \
  --materials /app/work/materials.json
```

Fix every FAIL (missing locator, undeclared tolerance, ungraded
obstacle, unregistered missing material) before Step 4.

### Step 3 — Parameter restoration and decision log

Write `/app/work/parameters.json` (template:
`templates/parameters.template.json`): every parameter, preprocessing
step, and assumption the method needs, each with value used, provenance
(`paper` + locator / `code` + file:line / `reproducer` + decision_ref),
alternatives, and conflicts.

- Where paper text, appendix, and code defaults conflict, record the
  conflict; each reading becomes a candidate variant (Step 4) unless
  explicit text rules one out. A conflict with a single variant and no
  decision reference fails validation.
- Open the decision log (template:
  `templates/decision-log.template.md`). Every reproduction decision is
  one append-only entry: decision, alternatives, basis, affected
  targets, revisit condition. Changing a decision adds a superseding
  entry stating what evidence prompted the change. Rewriting history to
  make the run look inevitable is fabrication.
- Compare the environment snapshot against any environment the paper
  declares; every mismatch is a register entry, because environment
  drift is a candidate cause in Step 6.

### Step 4 — Execute variants, seeds, and perturbations with checkpoints

1. Execute each candidate method/variant as a checkpointed run: named
   inputs, recorded command, output artifact, and a sanity check (row
   counts, value ranges, schema) that must pass before the output may
   be compared. Record every run in `/app/work/runs.json` (template:
   `templates/runs.template.json`): run_id, command, seed, exit
   status, sanity check result, output reference.
2. Emit `/app/work/obtained.json`: one entry per (target, variant,
   seed, perturbation) with `id`, `variant`, `value`, `run_ref`, and
   `seed` / `perturbation` when applicable.
3. Nondeterministic methods: run at least 3 seeds per variant; judging
   uses the median and reports match stability. A single lucky seed is
   not a match.
4. Key-parameter sensitivity: for parameters whose restoration is
   `inferable` or high-leverage, add perturbation runs (e.g.
   `lr+10%`) so verdict flips are measured, not speculated about.
5. When the paper or materials support multiple candidate readings,
   run **each** variant and keep results separate. Variant-dependence
   is evidence: if variant A matches and variant B does not, the
   discrepancy is attributed to the underspecified choice, not averaged
   away.
6. A failed run is a checkpoint result, not an embarrassment to hide:
   record the failure, the diagnosis, and whether recovery is
   possible. Never substitute a different method silently and keep the
   target's name.

### Step 5 — Finalize: verdicts, sensitivity, grade, artifacts

```bash
python3 $SKILL_DIR/scripts/reproduce.py finalize \
  --case /input/case.json \
  --targets /app/work/targets.json \
  --obtained /app/work/obtained.json \
  --method-elements /app/work/method_elements.json \
  --materials /app/work/materials.json \
  --parameters /app/work/parameters.json \
  --runs /app/work/runs.json \
  --env-snapshot /app/work/env_snapshot.json \
  --out-dir /app/output
```

Read the self-check output. Expected FAILs at this point:
`attribution_missing:<id>` for every discrepancy — Step 6 fills them.
Any other FAIL (anchors, conservation, obstacle grades, unknown run
references) is a defect in your inputs: fix the input, re-run finalize.
Verdicts are computed from numbers, never negotiated; if a verdict
looks wrong, the remedy is a discriminating check in Step 6 — not a
tolerance edit. Tolerance edits after results exist require a new
decision-log entry with independent justification, and both verdicts
are reported.

### Step 6 — Discrepancy attribution with discriminating checks

Write `/app/work/attribution.json` (template:
`templates/attribution.template.json`). Every mismatch,
variant_dependent target, and `near_band_2tol` near gets an entry:

```json
{"target_id": "T3", "state": "narrowed", "attributed_cause": null,
 "causes": [
  {"label": "implementation_difference", "rank": 1,
   "check": "recompute AUC by an independent path (full-ROC trapezoid)",
   "status": "ran", "result": "both paths 0.9250, abs diff 0.0",
   "supports": false},
  {"label": "data_version", "rank": 2,
   "check": "recompute on pooled train+test scores",
   "status": "cannot_run", "result": "train scores not provided",
   "supports": null}],
 "missing_evidence": "per-sample scores from the paper's own run"}
```

Candidate cause taxonomy (use these labels):
`implementation_difference`, `underspecified_parameter`,
`data_version`, `environment_difference`, `reporting_error`,
`method_error`.

Rules:

- Each candidate cause carries a **discriminating check**: the concrete
  computation or material inspection that would confirm or refute it,
  and its status. A cause without a check is speculation and fails the
  gate.
- Ranking is by evidence, not politeness. Check
  `implementation_difference` first because it is the cause you can
  most cheaply refute — re-derive the metric by an independent path
  (e.g., recompute from raw counts) before attributing anything to the
  paper.
- `resolved` requires a supporting ran check for the attributed cause
  and `implementation_difference` refuted by a ran check (unless it is
  the attributed cause). `method_error` — the strongest claim —
  additionally requires every variant to mismatch. Anything less is
  `narrowed` (some causes refuted, remainder named) or `unresolved`
  (missing evidence named). Unresolved is an honest endpoint, not a
  failure of the reproduction.
- Then re-run finalize with `--attribution /app/work/attribution.json`.

### Step 7 — Verify gate

```bash
python3 $SKILL_DIR/scripts/reproduce.py verify \
  --out-dir /app/output --case /input/case.json
```

`verify` independently recomputes verdicts and grade from the input
copies inside `/app/output` and checks contract completeness,
conservation, anchors, attribution completeness, method-element rules,
and rerun-manifest hashes. Fix every named FAIL and re-run finalize +
verify until PASS:

| FAIL prefix | Fix |
|---|---|
| `attribution_missing` / `attribution_cause_no_check` | complete the attribution entry with real checks (Step 6) |
| `method_error_unearned` | run the implementation-difference check and every variant, or downgrade the attribution |
| `inferable_single_variant` | run a second variant for the affected target, or record a `decision_ref` |
| `fatal_obstacle_but_attemptable` | mark the affected targets `attemptable: false` with missing items named |
| `anchor_missing` / `run_ref_missing` | add the source locator / run reference to the input |
| `contract_field_missing` | re-run finalize (result.json is regenerated); never hand-edit result.json |
| `manifest_hash_mismatch` | an artifact was edited after finalize; re-run finalize |
| `verdict_mismatch` / `grade_mismatch` | stored artifacts disagree with recomputation; re-run finalize |

### Step 8 — Final check

Confirm `/app/output/result.json` carries `case_id`, every contract
field, an honest `status`, and `unfilled_contract_fields` naming any
field without an honest source (status `partial` in that case — never
invent a value to fill it). Confirm the report's graded conclusion
cites its target table and that every number in the report traces to a
run artifact. Deliver.

## Worked example (runs verbatim)

The bundled synthetic example (a threshold-classifier paper with an
unstated tie rule, a conflicting appendix, an irreproducible AUC, and a
withheld external cohort) exercises every verdict class:

```bash
SKILL_DIR=/skills/weekly-skill   # or this package's directory
cd /app/work
cp $SKILL_DIR/examples/{case.json,targets.json,method_elements.json,materials.json,parameters.json,attribution.json,runs.json,raw_data.csv,paper-excerpt.md} .
python3 $SKILL_DIR/scripts/reproduce.py init \
  --case case.json --out-dir /app/output
python3 $SKILL_DIR/scripts/env_snapshot.py \
  --out env_snapshot.json raw_data.csv targets.json paper-excerpt.md
python3 $SKILL_DIR/scripts/reproduce_example.py raw_data.csv \
  --out-dir /app/work
python3 $SKILL_DIR/scripts/reproduce.py finalize \
  --case case.json --targets targets.json --obtained obtained.json \
  --method-elements method_elements.json --materials materials.json \
  --parameters parameters.json --attribution attribution.json \
  --runs runs.json --env-snapshot env_snapshot.json \
  --out-dir /app/output
python3 $SKILL_DIR/scripts/reproduce.py verify \
  --out-dir /app/output --case case.json
```

Expected: T1–T3 `variant_dependent` (the strict `>` tie reading is the
unique variant matching all three Table 2 values; the Appendix A
normalization reading is refuted by T3), T4 `mismatch` with attribution
narrowed (independent recomputation refutes implementation error), T5
`near` by rounding unit, T6 `not_attemptable`; grade
`partially_reproduced`, verify PASS. Real outputs: `self-test.md`;
pre-generated artifacts: `examples/outputs/`.

## Bundled scripts

- `scripts/reproduce.py` — stdlib only. The driver: `init` (provisional
  field-complete result), `validate` (structural input checks),
  `finalize` (hard-gate judging incl. reported-CI containment,
  seed-median stability, perturbation flips, hard-rule grade
  derivation, contract filling, artifact set, rerun manifest,
  self-check), `verify` (independent recomputation gate). Never exits
  with zero artifacts; exit 2 only when the output directory is
  unwritable.
- `scripts/compare_results.py` — stdlib only. The standalone v1
  comparator (targets + obtained → verdicts + register skeleton); its
  verdict semantics are preserved inside `reproduce.py` and it remains
  as a cross-check.
- `scripts/env_snapshot.py` — stdlib only. Emits `env_snapshot.json`:
  interpreter, platform, CPU count, package versions, allowlisted
  environment variables, and SHA-256/size of listed input files.
- `scripts/reproduce_example.py` — the worked-example runner:
  re-derives the synthetic paper's statistics under three candidate
  readings and emits `obtained.json` + `checks.json`.

Templates: `templates/targets.template.json`,
`templates/method-elements.template.json`,
`templates/materials.template.json`,
`templates/parameters.template.json`,
`templates/attribution.template.json`, `templates/runs.template.json`,
`templates/decision-log.template.md`,
(the report itself is generated by `finalize`; see `examples/outputs/reproduction_report.md`).

## Failure handling

| Situation | Required handling |
|---|---|
| Declared code/data not provided or unreachable | Materials-register entry `missing`; method element graded `fatal`; affected targets `not_attemptable` with items named; grade downgraded by rule. Never substitute similar materials under the same target name. |
| Paper text, appendix, and code defaults conflict | Record the conflict in the parameter table; run each reading as a variant; report variant-dependence as the finding. |
| Metric definition ambiguous (tie rules, averaging, AUC variant) | Declare the chosen reading as a decision with alternatives; on mismatch, the alternative reading is the first discriminating check. |
| Run crashes or environment cannot be built | Checkpoint failure record with diagnosis; attempt recovery by fixing the diagnosed cause; if unrecoverable, targets become `not_attempted` with the blocker named — not silently dropped. |
| Result mismatches under every variant | Exhaust discriminating checks (independent recomputation first); attribute per taxonomy; `method_error` only when variants and checks are exhausted — the gate enforces this. |
| Reported value internally inconsistent (text vs table) | Record both reported values (separate targets or a `reporting_error` candidate with the inconsistency as its ran check); verdict per value. |
| Nondeterministic method (seeds, parallel reductions) | Run ≥3 seeds; verdict on the median with match stability reported; low stability caps the grade. A single lucky seed is not a match. |
| Input files malformed or missing | `finalize` still writes a field-complete partial set naming the failure; fix the input and re-run. Never hand-edit result.json. |
| Budget exhausted mid-way | Deliver honest partial results: completed checkpoints, verdicts so far, remaining targets `not_attempted` with reason `budget`. |

## Configuration

- Tolerance defaults (override per target with justification): counts
  and deterministic recomputations — exact; rates/proportions reported
  to 3 decimals — abs 0.005; metrics with known seed variance — abs
  band sized to the paper's own reported spread, else 2× the rounding
  unit. When the paper reports a CI, record it: containment is a match.
- `near` bands: reported CI widened by the rounding unit; the rounding
  unit itself; else 2× tolerance with same sign (attribution required).
- Multiple seeds for nondeterministic methods: minimum 3, judged on the
  median, match stability reported; stability < 0.5 under a matching
  median raises `low_seed_stability` and caps the grade.
- Environment snapshot allowlist: `PATH`, `PYTHONHASHSEED`,
  `OMP_NUM_THREADS`, `CUDA_VISIBLE_DEVICES`, `TZ` — extend only with a
  decision-log entry.

## Hard rules

- Tolerances are declared before runs. Post-hoc widening without an
  independent, logged justification invalidates the verdict.
- Missing materials and missing method elements are registered and
  graded, never silently skipped or substituted.
- Every parameter carries provenance: `paper`, `code`, or `reproducer`.
  Repo defaults are not paper statements.
- Every discrepancy gets candidate causes with discriminating checks
  and their run status. Unrun checks are labelled, not implied.
- `method_error` requires exhausted variants and a refuted
  implementation-difference check. The gate enforces this; anything
  less is `underspecified_parameter`, `implementation_difference`, or
  unresolved.
- The graded conclusion is derived from the verdict table by hard
  rules. No table, no verdict; no hand-edited grades.
- `result.json` is written only by `reproduce.py`. A contract field
  without an honest source stays null and listed in
  `unfilled_contract_fields` with status `partial`.
- Synthetic or organizer-provided experiments are reported as what they
  are; they never stand in for the original authors' code, physical
  experiments, or full benchmark runs.
