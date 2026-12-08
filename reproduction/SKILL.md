---
name: paper-reproduction-verification
description: Reproduce a paper's reported results and verify them defensibly — inventory every reproduction target with its exact reported value, conditions, and source locator; restore parameters with provenance (stated in paper / inferred from code / set by reproducer); account for provided vs missing materials without silent substitution; declare tolerance bands before running; execute candidate methods with checkpoints; issue per-target match/near/mismatch verdicts; attribute every discrepancy to ranked candidate causes each with a discriminating check; and deliver a graded reproducibility report (reproduced / partially reproduced / not reproduced) that a third party can re-run from the recorded environment snapshot, decision log, and commands. Use for paper-reproduction and method-verification tasks over provided papers, appendices, code, logs, and datasets.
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
- **跑得对 (restored, not improvised).** Environment and parameters are
  restored from the paper's own statements, each with provenance:
  *stated in paper*, *inferred from code*, or *set by reproducer*. Repo
  defaults and local habits are not provenance.
- **对得上 (compared under pre-declared tolerance).** Tolerance bands are
  written down before any run. A deviation inside the band is a match; a
  deviation outside it is a discrepancy to attribute, not a band to widen.
- **讲得清 (attributed and re-runnable).** Every discrepancy gets ranked
  candidate causes, each with a discriminating check that was actually run
  or explicitly named as not runnable. The final verdict is graded —
  reproduced / partially reproduced / not reproduced — and a third party
  can re-run the whole thing from the environment snapshot, decision log,
  and recorded commands.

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
- Work under `/app/work`. Copy inputs there first; originals under `/input`
  are read-only evidence. Record each input file's SHA-256 and size before
  touching it.
- Deliver under `/app/output`:
  - `result.json` — `case_id` plus **all** `output_contract` fields, with
    honest `status` (`complete` / `partial` / `failed`), sources,
    uncertainty notes, and references to the artifacts below.
  - the reproduction artifacts: target inventory, parameter restoration
    table, environment snapshot, decision log, per-target verdict table,
    discrepancy register, and the reproducibility report.
- **Save a provisional `result.json` early** (status `partial`, target
  inventory and tolerance bands already declared), then update it after
  every checkpoint. A run that fails midway must still leave honest
  partial deliverables.
- Never fabricate reproduction outcomes, parameter values, dataset
  contents, or software state. If a target cannot be attempted, the result
  says so and names what is missing. A missing dataset is never replaced
  by a similar one without renaming the target and downgrading the claim.
- Execution budget is finite. Spend it checkpoint-first: inventory and
  tolerance declaration before any expensive run; discriminating checks
  before re-runs; never re-run a passed checkpoint whose inputs have not
  changed.

## The procedure (run it literally)

### Step 0 — Inventory materials; register what is missing

1. List every input file; hash and size each one. Classify each as paper /
   appendix / code / data / log / constraint / other.
2. Build the **materials register**: for each material the paper declares
   (code repository, dataset, pretrained weights, evaluation script,
   license, supplementary tables), record: declared where (page/section/
   table locator), located version (commit, release, file hash) or
   `missing`, and what its absence blocks. A material that cannot be
   located is a register entry with status `missing`, never an omission.
3. Write the provisional `/app/output/result.json` now: `case_id`, all
   `output_contract` fields present (values may be `null` with a `pending`
   note), `status: partial`. Update it at every checkpoint from here on.

### Step 1 — Claim inventory: fix the reproduction targets

Extract every quantitative claim that will serve as a reproduction target.
Each target is a record:

```json
{"id": "T1", "name": "test accuracy",
 "reported": 0.883, "reported_text": "88.3%",
 "conditions": "threshold classifier, raw scores, full 60-sample set",
 "source_locator": "Table 2, row 1",
 "tolerance": {"type": "abs", "value": 0.005},
 "attemptable": true}
```

Rules:

- `reported` is the paper's exact value, transcribed with its printed
  precision preserved (`reported_text`). Rounding in the paper is part of
  the evidence: a value printed as `0.30` carries a rounding unit of
  0.01, and the comparison in Step 5 uses it.
- `conditions` states the dataset, split, preprocessing, and metric
  definition under which the value was reportedly obtained — as the paper
  states them. If the paper does not state a condition, write
  `not stated`; do not fill it in from habit.
- Every target gets a `source_locator` (page, section, table, figure,
  appendix). A target without a locator is not a target; it is a rumor.
- Targets whose required materials are missing are marked
  `attemptable: false` with the missing items named. They stay in the
  inventory and in the final report. Dropping them silently converts
  "could not attempt" into "reproduced everything we tried" — forbidden.

### Step 2 — Parameter restoration with provenance

Build the **parameter table**: every parameter, preprocessing step, and
assumption the method needs, each with:

| field | content |
|---|---|
| parameter | name and role |
| value used | the value this reproduction will use |
| provenance | `paper` (stated, with locator) / `code` (inferred from provided code, with file:line) / `reproducer` (set by us) |
| alternatives | other defensible readings, if any |
| conflicts | where paper text, appendix, and code defaults disagree |

Rules:

- Where the paper's text, its appendix, and the code's defaults conflict,
  the conflict is recorded, not resolved by preference. Each conflicting
  reading becomes a **candidate variant** (Step 4) unless one reading is
  ruled out by explicit text.
- A `reproducer`-provenance parameter is a reproduction decision: it goes
  in the decision log (Step 3 format) with the alternatives considered and
  why this one was chosen first.
- Underspecification is itself a finding. "The paper does not state the
  tie-breaking rule" belongs in the report's findings, with the target(s)
  it affects — it is often the true explanation of a numeric discrepancy.

### Step 3 — Environment snapshot and decision log

1. Run `scripts/env_snapshot.py` (stdlib only) to record: Python version,
   platform, CPU count, installed package versions, relevant environment
   variables (allowlist only), and SHA-256 of every input file. Compare
   against any environment the paper declares; every mismatch is a
   register entry, because environment drift is a candidate cause in
   Step 6.
2. Open the **decision log**. Every reproduction decision is one entry:

```markdown
### D-003 — Tie rule at threshold
- Decision: predict positive when score >= 0.5
- Alternatives: strict > 0.5
- Basis: paper §3 says "at or above the threshold" in prose; Table 2
  footnote is silent
- Affects: T1, T2
- Revisit if: T1/T2 verdict is mismatch
```

Decisions are append-only. Changing a decision adds a new entry that
supersedes the old one and states what evidence prompted the change.
Rewriting history to make the run look inevitable is fabrication.

### Step 4 — Declare tolerances, then execute with checkpoints

1. **Before any run**, finalize each target's tolerance band and write it
   into the target inventory. Tolerance choice must be justified per
   target: exact for counts and deterministic recomputations; absolute or
   relative bands sized to the reported precision and the metric's known
   variability (seed variance, rounding) — stated, not vibes. Bands
   declared after seeing results are not bands; they are curve-fitting.
2. Execute each candidate method/variant as a checkpointed run: named
   inputs, recorded command, output artifact, and a sanity check (row
   counts, value ranges, schema) that must pass before the output may be
   compared. Record wall time, seed, and exit status per run.
3. When the paper or materials support multiple candidate readings
   (conflicting parameters, two candidate implementations), run **each**
   variant and keep results separate per variant. Variant-dependence is
   evidence: if variant A matches and variant B does not, the discrepancy
   is attributed to the underspecified choice, not averaged away.
4. A failed run is a checkpoint result, not an embarrassment to hide:
   record the failure, the diagnosis, and whether recovery (fix the
   diagnosed cause, re-run from the checkpoint) is possible. Never
   substitute a different method silently and keep the target's name.

### Step 5 — Compare: per-target verdicts

Run `scripts/compare_results.py` with the target inventory and the
obtained values. It issues, per target and per variant:

- **match** — obtained value within the pre-declared tolerance.
- **near** — outside tolerance but within the wider of twice the tolerance
  or the rounding unit implied by the reported precision, with the same
  sign/order. `near` means "consistent up to reporting precision or small
  numeric drift" and still requires a one-line explanation.
- **mismatch** — outside the near band. A mismatch is not yet a verdict
  on the paper; it is an entry in the discrepancy register (Step 6).
- **not_attempted** — attemptable but not run (budget, failure); reason
  recorded.
- **not_attemptable** — required materials missing; missing items named.

Verdicts are computed from numbers, never negotiated. If a verdict looks
wrong, the remedy is a discriminating check in Step 6 — not a tolerance
edit. Tolerance edits after results exist require a new decision-log entry
stating the independent justification, and both verdicts (before/after)
are reported.

### Step 6 — Discrepancy attribution

Every `mismatch` (and every `near` whose explanation is not pure
rounding) gets a **discrepancy register** entry:

```markdown
### X-001 — T3 AUC: reported 0.91, obtained 0.884
- Candidate causes (ranked):
  1. Data version: paper may pool train+test scores — check: recompute on
     pooled set. Status: cannot run, train scores not provided.
  2. Metric variant: coarse-grid trapezoidal AUC — check: recompute with
     decile thresholds. Status: ran, 0.879 — does not explain 0.91.
  3. Reporting error in paper — check: none available from materials.
- Attribution: unresolved; cause 1 untestable with provided materials.
- Missing evidence: per-sample scores from the paper's run.
```

Candidate cause taxonomy (use these labels):

- `implementation_difference` — our code computes something different
  from the paper's method (bug or misreading on our side).
- `underspecified_parameter` — the paper omits a choice that changes the
  result (tie rules, seeds, preprocessing order, metric variant).
- `data_version` — different data snapshot, split, or filtering than the
  paper used.
- `environment_difference` — library/hardware/nondeterminism drift.
- `reporting_error` — the paper's printed value is inconsistent with its
  own materials (e.g., table contradicts text, or no defensible reading
  reproduces it).
- `method_error` — the method as specified does not produce the claimed
  result under any defensible reading of the provided materials. This is
  the strongest claim and requires the most evidence: all candidate
  variants run, discriminating checks exhausted.

Rules:

- Each candidate cause carries a **discriminating check**: the concrete
  computation or material inspection that would confirm or refute it, and
  its status (`ran: <result>`, `cannot run: <missing item>`, or
  `not run: <reason>`). A cause without a check is speculation and is
  labelled as such.
- Ranking is by evidence, not by politeness. "Our implementation differs"
  is checked first because it is the cause we can most cheaply refute —
  re-derive the metric by an independent path (e.g., recompute from raw
  counts) before attributing anything to the paper.
- Attribution states one of: `resolved` (a check identified the cause),
  `narrowed` (some causes refuted, remainder named), or `unresolved`
  (checks exhausted or un-runnable; missing evidence named). Unresolved
  is an honest endpoint, not a failure of the reproduction.

### Step 7 — Graded conclusion

Issue the overall verdict from the per-target verdicts, never from
impression:

- **reproduced** — every attemptable target is `match` or `near` with
  rounding-only explanations, and no `not_attemptable` target is central
  to the paper's claims.
- **partially reproduced** — some targets match; mismatches are attributed
  (resolved or narrowed), or non-central targets could not be attempted.
  The report states exactly which claims stand and which do not.
- **not reproduced** — one or more central targets mismatch with
  attribution `method_error` or `reporting_error`, or central targets
  could not be attempted because the paper's declared materials are
  missing. Distinguish the two sub-cases in words: "not reproduced
  because the materials do not support the claim" vs "not reproducible
  from the provided materials".
- **cannot judge** — materials are too incomplete for any target to be
  attempted meaningfully. This is a statement about the materials, with
  the register as evidence.

The conclusion names the targets it rests on. A graded verdict without its
target table is an opinion.

### Step 8 — Assemble the reproducibility report

The report (`reproduction_report.md`) contains, in order:

1. Materials register (located versions + missing items).
2. Target inventory with locators, reported values, conditions, tolerances.
3. Parameter table with provenance and conflicts.
4. Environment snapshot summary and declared-vs-actual mismatches.
5. Run record: commands, seeds, checkpoints, failures and recoveries.
6. Verdict table (per target, per variant).
7. Discrepancy register with attributions and missing evidence.
8. Decision log.
9. Graded conclusion with its basis.
10. Re-run instructions: exact commands a third party needs, in order,
    with expected outputs and where they will differ if the environment
    differs.

Then finalize `result.json`: all `output_contract` fields, honest status,
sources, uncertainty, and references to every artifact. Verify: every
number in the report traces to a run artifact; every verdict traces to
`compare_results.py` output; every parameter traces to its provenance
entry.

## Bundled scripts

- `scripts/compare_results.py` — stdlib only. Reads `targets.json` and
  `obtained.json` (multiple variants per target supported), issues
  match/near/mismatch/not_attempted/not_attemptable verdicts, flags
  variant-dependent targets, and emits `verdicts.json` plus a
  `discrepancy_register.md` skeleton with candidate-cause slots for the
  agent to complete with discriminating-check results. The script computes
  numeric facts; attribution prose is the agent's, grounded in checks it
  actually ran.
- `scripts/env_snapshot.py` — stdlib only. Emits `env_snapshot.json`:
  interpreter, platform, CPU count, package versions, allowlisted
  environment variables, and SHA-256/size of listed input files.
- `scripts/reproduce_example.py` — the worked-example runner (see
  `examples/`): re-derives a synthetic paper's reported statistics from
  raw data under two candidate parameter readings and emits
  `obtained.json` for `compare_results.py`.

Templates: `templates/targets.template.json`,
`templates/decision-log.template.md`,
`templates/reproduction-report.template.md`.

## Failure handling

| Situation | Required handling |
|---|---|
| Declared code/data not provided or unreachable | Materials-register entry `missing`; affected targets `not_attemptable` with items named; conclusion downgraded accordingly. Never substitute similar materials under the same target name. |
| Paper text, appendix, and code defaults conflict | Record the conflict in the parameter table; run each reading as a variant; report variant-dependence as the finding. |
| Metric definition ambiguous (tie rules, averaging, AUC variant) | Declare the chosen reading as a decision with alternatives; on mismatch, the alternative reading is the first discriminating check. |
| Run crashes or environment cannot be built | Checkpoint failure record with diagnosis; attempt recovery by fixing the diagnosed cause; if unrecoverable, targets become `not_attempted` with the blocker named — not silently dropped. |
| Result mismatches under every variant | Exhaust discriminating checks (independent recomputation first); attribute per taxonomy; `method_error` only when variants and checks are exhausted. |
| Reported value internally inconsistent (text vs table) | Two targets or one target with both reported values recorded; verdict per value; `reporting_error` candidate raised with the inconsistency as evidence. |
| Nondeterministic method (seeds, parallel reductions) | Run multiple seeds; verdict on the distribution (median within tolerance, spread reported); a single lucky seed is not a match. |
| Budget exhausted mid-way | Deliver honest partial results: completed checkpoints, verdicts so far, remaining targets `not_attempted` with reason `budget`. |

## Configuration

- Tolerance defaults (override per target with justification): counts and
  deterministic recomputations — exact; rates/proportions reported to
  3 decimals — abs 0.005; metrics with known seed variance — abs band
  sized to the paper's own reported spread, else 2× the rounding unit.
- `near` band: max(2× tolerance, rounding unit of the reported value).
- Multiple seeds for nondeterministic methods: minimum 3, report median
  and range.
- Environment snapshot allowlist: `PATH`, `PYTHONHASHSEED`, `OMP_NUM_THREADS`,
  `CUDA_VISIBLE_DEVICES`, `TZ` — extend only with a decision-log entry.

## Hard rules

- Tolerances are declared before runs. Post-hoc widening without an
  independent, logged justification invalidates the verdict.
- Missing materials are registered, never silently skipped or substituted.
- Every parameter carries provenance: `paper`, `code`, or `reproducer`.
  Repo defaults are not paper statements.
- Every discrepancy gets candidate causes with discriminating checks and
  their run status. Unrun checks are labelled, not implied.
- `method_error` requires exhausted variants and checks. Anything less is
  `underspecified_parameter`, `implementation_difference`, or unresolved.
- The graded conclusion cites its target table. No table, no verdict.
- Synthetic or organizer-provided experiments are reported as what they
  are; they never stand in for the original authors' code, physical
  experiments, or full benchmark runs.
