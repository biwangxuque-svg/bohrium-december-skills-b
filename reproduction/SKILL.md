---
name: paper-reproduction-verification
description: Reproduce a paper's reported results and verify them defensibly — mechanically mine every numeric claim from the provided paper and tables with file:line anchors; actually execute every provided candidate implementation in an isolated copy of the inputs and bind its outputs to targets; recompute each recomputable claim from the provided data in code (confusion metrics, dual-path AUC, column statistics, correlations, count-pair and p-value checks, formula substitution) under tolerances declared before verdicts; run the discriminating checks mechanically (candidate-vs-candidate comparison, data fingerprint vs stated sample size, declared-vs-actual environment diff, source verbatim verification); restore method elements and parameters with provenance (paper statements outrank code defaults), grading every missing element fatal / inferable / negligible; attribute every discrepancy to ranked candidate causes each with a discriminating check that was actually run; and deliver a graded reproducibility report (reproduced / partially reproduced / not reproduced / cannot judge) derived by hard rules from the verdict table, re-runnable by a third party from the recorded environment snapshot, decision records, commands, and output hashes. Use for paper-reproduction and method-verification tasks over provided papers, appendices, code, logs, and datasets.
---

# Paper Reproduction & Method Verification — 论文复现与方法验证

## Main path (three steps — run these first, literally)

```bash
python3 /skills/weekly-skill/scripts/reproduce.py init --case /input/case.json --input-dir /input --work-dir /app/work --out-dir /app/output
```

Step 1 mines all inputs, mechanically recomputes what it can,
**executes every provided candidate implementation** in an isolated
copy of the inputs (crashes and timeouts recorded as run evidence with
diagnoses), runs the data-fingerprint / environment / source-verbatim
checks, and writes a complete provisional artifact set to
`/app/output`, the mined working documents to `/app/work`, and
`/app/work/review_checklist.md` naming every provisional item and
every MISSING item (including candidate failures and unbound
numerics).

```bash
python3 /skills/weekly-skill/scripts/reproduce.py build --case /input/case.json --work-dir /app/work --out-dir /app/output
```

Step 2 (after your review): read `/app/work/review_checklist.md`. For
each MISSING item, do the real work — run the method, run the
discriminating checks, read the materials init could not parse — and
record corrections in `/app/work/overrides.json` (template:
`templates/overrides.template.json`). Then run `build`: it merges your
overrides (keeping a `change_records` audit trail), auto-completes
attribution skeletons for new discrepancies, and finalizes.

```bash
python3 /skills/weekly-skill/scripts/reproduce.py verify --out-dir /app/output --case /input/case.json
```

Step 3 independently recomputes verdicts and grade from the output
copies and checks contract completeness, conservation, anchors,
attribution gates, and manifest hashes. Fix every named FAIL (via
overrides or by running the missing work — never by hand-editing
`result.json`) and re-run build + verify until PASS.

Hard rules for the main path:

- Every command uses the absolute path
  `/skills/weekly-skill/scripts/reproduce.py`. Never set or rely on
  shell variables across commands; each command must work in a fresh
  shell.
- `init` owns `/app/work`: it writes `targets.json`, `obtained.json`,
  `parameters.json`, `method_elements.json`, `materials.json`,
  `attribution.json`, `runs.json`, `env_snapshot.json`,
  `recomputation.json`, `candidate_runs.json`,
  `candidate_comparison.json`, `verification_checks.json`,
  `review_checklist.md`, and candidate run outputs under `runs/`
  there. Do not hand-edit those files; express every correction
  through `overrides.json` so it lands in `change_records`. A
  `target_overrides` change to a reported value, tolerance,
  attemptable flag, or centrality invalidates that target's
  attribution entry (it was resolved against the old definition);
  `build` regenerates the skeleton from current evidence.
- A provisional result exists from Step 1 onward. If you run out of
  budget, deliver the provisional set — it is field-complete and
  honest about what is missing.
- Never fabricate reproduction outcomes, parameter values, dataset
  contents, or software state. A target that cannot be attempted says
  so and names what is missing. A missing dataset is never replaced
  by a similar one under the same target name.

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
  skip. `init` registers every provided file with its SHA-256 and
  registers declared-but-absent materials (e.g. an external cohort the
  paper reports on but did not provide) as missing with the targets
  they block.
- **跑得对 (restored, not improvised).** Method elements and parameters
  are restored from the paper's own statements, each with provenance:
  *stated in paper*, *inferred from code*, or *set by reproducer*. Repo
  defaults and local habits are not provenance. Every missing element is
  graded **fatal** (blocks a central target), **inferable** (a defensible
  reading exists — run it as variants), or **negligible** (no plausible
  effect, justification recorded). `init` pre-fills the eight-element
  checklist from textual evidence; elements it cannot find are graded
  inferable provisionally and named in the checklist for you to
  confirm, run variants for, or re-grade with evidence.
- **对得上 (compared under pre-declared tolerance).** Tolerance bands are
  written down before any verdict. `init` declares a mechanical default
  (one rounding unit implied by the printed precision; containment in
  the paper's own reported CI is a match) and records it in
  `tolerance_policy`. A deviation inside the band is a match; a
  deviation outside is a discrepancy to attribute, not a band to widen.
  Tolerance changes go through `overrides.json` with a recorded basis.
- **讲得清 (attributed and re-runnable).** Every discrepancy gets ranked
  candidate causes, each with a discriminating check that was actually run
  or explicitly labelled cannot-run / not-run. `init` runs the
  mechanical checks itself (independent second-path recomputation,
  variant spread, internal-consistency arithmetic) and fills the
  skeleton; the remaining checks are yours. The final verdict is graded
  — reproduced / partially reproduced / not reproduced / cannot judge —
  derived by hard rules from the per-target verdict table, and a third
  party can re-run the whole thing from the environment snapshot,
  change records, recorded commands, and output hashes.

## What init does mechanically (so you know what to trust and what to check)

- **Claim mining.** Numeric claims are extracted from paper text
  (wrapped lines joined) and markdown tables: metric name +
  value with printed precision preserved, reported CI/SD, count pairs
  like `88.3% (53/60)`, sample sizes — each with a `file:line` anchor
  and the full claim sentence as conditions. Claims are mined from
  paper texts only, never from candidate code (code contains metric
  names and numbers that pattern mining would mint into garbage
  targets). Claims about external /
  held-out cohorts whose data was not provided become
  `not_attemptable` with the missing material named; init never tests
  an external claim against internal data. Numbers bound to no mined
  claim are listed in the checklist as unbound numerics so a missed
  claim is visible, not silent.
- **Candidate execution.** Every provided `.py` candidate is run in
  an isolated copy of the inputs (120 s timeout; one argv retry with
  the primary data file when the bare run fails). Labelled numeric
  outputs (stdout JSON / key-value lines / output files) are bound to
  targets conservatively — metric match plus unambiguous binding
  (row-label tokens disambiguate table claims); ambiguous values are
  named in the checklist, never guessed. Each candidate becomes a
  `candidate:<stem>` variant with a real run record, and
  `candidate_comparison.json` classifies per-target agreement
  (all_match / divergent / all_mismatch_agree /
  all_mismatch_diverge / single_candidate). A divergent pair
  localizes an implementation difference to the non-matching
  candidate; two candidates agreeing against the paper refute
  implementation difference.
- **Mechanical discriminating checks.** Data fingerprint: stated
  sample sizes mined from the materials vs actual table rows.
  Environment: versions declared in the materials (`pkg==x.y`,
  `Python 3.x`) diffed against the actual snapshot. Source
  verification: every reported value checked verbatim at its anchor,
  and same-metric cross-source inconsistencies (text vs table)
  registered. When an obtained variant reproduces *another* reported
  value of an inconsistent metric, implementation difference is
  refuted for the odd value's target and reporting error can resolve.
  Column bindings decided by a token-overlap tie are marked
  provisional and cannot refute implementation difference.
- **Recomputation.** Each claim is recomputed from the provided
  materials where mechanically possible: confusion-matrix metrics
  (accuracy/sensitivity/specificity/precision/F1) from label+score or
  label+prediction columns, with threshold variants when tied scores
  make the tie rule matter; AUC by rank method with a trapezoid-ROC
  second path; column mean/median/SD/proportion; Pearson correlation
  with Spearman robustness; RMSE/MAE; p-values recomputed from stated
  t/z/χ² statistics; count-pair proportions; arithmetic formulas
  stated in the text (AST-evaluated, never `eval`); values read from
  provided logs as a weaker `provided_log` variant. Every
  recomputation lands in `recomputation.json` with method, inputs,
  and second-path agreement.
- **Method alignment.** The eight method elements (data,
  preprocessing, model, hyperparameters, random_seed,
  environment_versions, evaluation_metric, split_protocol) are filled
  from textual evidence with locators; parameters are mined only where
  an assignment connector ties name to value (`threshold of 0.5`,
  `learning_rate = 0.01`), with per-parameter plausibility checks.
  Every statement carries provenance (`paper` / `code`); the restored
  value is the paper statement when one exists — code defaults never
  outrank the paper — and conflicting statements (e.g. paper
  threshold 0.5 vs code default 0.6) are registered as conflicts with
  alternatives to run as variants. Parameter extraction deliberately
  refuses noun-phrase numbers ("threshold classifier on 60 samples"
  does not mint `threshold=60`).
- **Attribution skeletons.** Every provisional discrepancy gets ranked
  causes with checks actually run: implementation difference by
  candidate executions and the second-path recomputation;
  underspecified parameter by variant spread and the missing-element
  checklist; data version by the fingerprint check; environment
  difference by the declared-vs-actual diff; reporting error by
  internal-consistency arithmetic and source verification; numeric
  variability by the observed candidate/seed spread (never
  auto-resolved). `method_error` is never claimed mechanically.
  Skeletons resolve only when the hard gates are genuinely met.
- **Honest limits.** Mining is pattern matching: unusual phrasings can
  be missed or misread, which is why every claim carries its anchor
  sentence and the checklist asks you to confirm centrality,
  tolerances, and non-recomputed targets. PDF text extraction falls
  back to embedded-stream parsing when `pdftotext` is unavailable;
  scanned PDFs without a text layer yield no claims and the checklist
  says so.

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
- The skill is installed at `/skills/weekly-skill`. Invoke scripts by
  absolute path only.
- Deliver under `/app/output`:
  - `result.json` — `case_id` plus **all** `output_contract` fields,
    honest `status` (`complete` / `partial`), the graded verdict and
    its basis, unfilled fields named, sources, uncertainties,
    artifact list, `change_records` (after build).
  - `verdicts.json`, `verdict_table.md` — per-target, per-variant
    verdicts with diffs, relative diffs, verdict basis, locators, run
    references.
  - `recomputation.json` — claimed vs mechanically recomputed values
    with methods, input anchors, and second-path checks.
  - `candidate_comparison.json`, `candidate_runs.json` — per-target
    candidate values judged under the pre-declared tolerances with
    agreement classification, and the candidate execution records
    (commands, exit statuses, output hashes, diagnoses).
  - `verification_checks.json` — data fingerprint, declared-vs-actual
    environment comparison, source verbatim verification with
    cross-source inconsistencies, and unbound numerics.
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
    every artifact; `self_check.json` — the finalize self-check;
    `mining.json` — input discovery and mining summary.
  - Input copies (`targets.json`, `obtained.json`, `parameters.json`,
    `method_elements.json`, `materials.json`, `attribution.json`,
    `runs.json`, `env_snapshot.json`) so `verify` and third parties can
    recompute everything from the output alone.
- Execution budget is finite. Spend it on the checklist's MISSING
  items: targets init could not recompute, checks init could not run,
  materials init could not parse. Never re-run a passed checkpoint
  whose inputs have not changed.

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

Attribution gates (machine-checked by `build`/`finalize` and `verify`):
every mismatch, variant_dependent target, and `near_band_2tol` near
needs an attribution entry; every candidate cause carries a
discriminating check and a status (`ran` with result and supports
true/false, `cannot_run`, or `not_run`); a `resolved` attribution needs
a supporting ran check and `implementation_difference` refuted by a ran
check (unless it is itself the attributed cause); `method_error`
additionally requires every variant to mismatch. Unfilled attribution
fails the self-check — prose cannot substitute for checks actually run.

## Your review work (between init and build)

Read `/app/work/review_checklist.md` top to bottom. For each item:

1. **Confirm the claim inventory.** Check each mined target's anchor
   sentence against the paper: is the value transcribed correctly, is
   the metric the one the sentence is about, are conditions complete?
   Add claims init missed via `target_additions` (with locator and
   tolerance); correct misreadings via `target_overrides` with a
   basis. Confirm or override provisional centrality.
2. **Attempt what init could not recompute.** For each
   not-recomputed target: run the method (checkpointed: named inputs,
   recorded command, output artifact, sanity check) and add the value
   via `obtained_additions` with its run record. Nondeterministic
   methods: at least 3 seeds per variant; judging uses the median.
   Where the paper supports multiple readings (conflicting parameter
   statements, ambiguous metric definitions), run **each** reading as
   a variant — variant-dependence is evidence, not noise to average
   away. If a target truly cannot be attempted, confirm
   `not_attemptable` with the missing material named (register it via
   `material_additions` if init missed it). Candidate executions that
   crashed, timed out, or produced ambiguous bindings are named in
   the checklist with their diagnoses: fix the diagnosed cause
   (missing module, wrong interface, ambiguous condition) and add
   the value via `obtained_additions`, or leave the blocker named.
   Confirm every provisional column binding and every unbound
   numeric: a binding tie means the recomputation may be reading the
   wrong column.
3. **Run the remaining discriminating checks.** Attribution skeletons
   mark checks `not_run` / `cannot_run`: data-version fingerprint
   comparison, environment diff, internal-consistency checks beyond
   count pairs, independent recomputation where init had only one
   path. Run what you can; record results via
   `attribution_overrides`. Check `implementation_difference` first —
   it is the cause you can most cheaply refute. `method_error`
   requires exhausted variants and a refuted implementation check;
   the gate enforces this.
4. **Resolve method-element gaps.** For each missing element: find the
   statement init missed (override to `stated` with locator), run
   variants for inferable readings, or re-grade `fatal` /
   `negligible` with evidence. Parameter conflicts: run each reading
   or record an explicit decision.
5. **Build and verify.** Run `build`, read the self-check, fix every
   FAIL by doing the named work, re-run `verify` until PASS:

| FAIL prefix | Fix |
|---|---|
| `attribution_missing` / `attribution_cause_no_check` | complete the attribution entry with real checks (`attribution_overrides`) |
| `method_error_unearned` | run the implementation-difference check and every variant, or downgrade the attribution |
| `inferable_single_variant` | run a second variant for the affected target, or record a `decision_ref` |
| `fatal_obstacle_but_attemptable` | mark the affected targets `attemptable: false` with missing items named |
| `anchor_missing` / `run_ref_missing` | add the source locator / run reference via overrides |
| `contract_field_missing` | re-run build (result.json is regenerated); never hand-edit result.json |
| `manifest_hash_mismatch` | an artifact was edited after build; re-run build |
| `verdict_mismatch` / `grade_mismatch` | stored artifacts disagree with recomputation; re-run build |

## overrides.json reference

```json
{
  "target_overrides": {"T4": {"reported": 72.5, "basis": "scale clarified"}},
  "target_additions": [{"id": "T7", "name": "test F1", "reported": 0.81,
    "reported_text": "0.81", "conditions": "full test set",
    "source_locator": "paper.md:L22", "tolerance": {"type": "abs", "value": 0.005},
    "attemptable": true, "central": true}],
  "obtained_additions": [{"id": "T4", "variant": "agent_rerun",
    "value": 45.3, "run_ref": "R-AGENT-1",
    "command": "python3 run_method.py --seed 7",
    "exit_status": 0, "sanity_check": "60 rows read; value in range",
    "basis": "agent rerun of the stated method"}],
  "attribution_overrides": {"T4": {"state": "narrowed",
    "attributed_cause": null, "causes": ["..."]}},
  "parameter_overrides": {"threshold": {"value_used": 0.6,
    "basis": "appendix states 0.6; text value superseded"}},
  "method_element_overrides": {"random_seed": {"status": "stated",
    "locator": "paper.md:L31", "restored_value": "seed 42",
    "basis": "statement found in appendix"}},
  "material_additions": [{"material": "external cohort data",
    "declared_where": "paper.md:L40", "status": "missing",
    "blocks": ["T6"], "basis": "declared but not provided"}]
}
```

Every override lands in `change_records` with its basis; an override
without a basis is recorded as `UNSPECIFIED — agent to justify`.
Obtained additions must carry a run record (`command`, `exit_status`,
`sanity_check`); build registers the run as agent-reported.

## Worked example (runs verbatim)

`examples/v4-case/input/` is a constructed threshold-classifier case
with three candidate implementations: candidate A thresholds at the
paper's stated 0.5 and reproduces accuracy/sensitivity/specificity/
AUC; candidate B thresholds at 0.6 (planted implementation
difference); candidate C imports a nonexistent module (planted run
failure). The paper plants a table accuracy (85.0%) inconsistent with
its prose (88.3%, 53/60), declares "Python 3.99", states n = 60, and
reports an external-cohort accuracy whose data is absent:

```bash
python3 /skills/weekly-skill/scripts/reproduce.py init --case examples/v4-case/input/case.json --input-dir examples/v4-case/input --work-dir /app/work --out-dir /app/output
python3 /skills/weekly-skill/scripts/reproduce.py build --case examples/v4-case/input/case.json --work-dir /app/work --out-dir /app/output
python3 /skills/weekly-skill/scripts/reproduce.py verify --out-dir /app/output --case examples/v4-case/input/case.json
```

Expected: 7 claims mined (none from code), 3 candidates executed
(C's crash recorded with diagnosis); prose accuracy and sensitivity
`variant_dependent` with attribution resolved to
`implementation_difference` localized to candidate B; table accuracy
`mismatch` resolved to `reporting_error` (candidate A reproduces the
prose value, refuting implementation difference for the table
target); AUC/specificity/mean `match`; external claim
`not_attemptable`; data fingerprint refutes `data_version`,
environment diff supports `environment_difference`; threshold
restored to the paper's 0.5 with the code 0.6 registered as a
conflict; grade `not_reproduced`; verify PASS. Real outputs and the
full assertion suite: `examples/selftest_v4.py`, `self-test.md`.
The v3 worked example (`examples/v3-case/`, `examples/selftest_v3.py`)
remains as a regression suite.

The v2 explicit-input flow remains available for cases where you
author the input documents yourself (`finalize` with
`--targets/--obtained/...`); see `examples/selftest_v2.py`.

## Bundled scripts

- `scripts/reproduce.py` — stdlib only. Modes: `init` (mine +
  recompute + execute provided candidates + mechanical
  discriminating checks + provisional artifact set), `build` (merge
  overrides + finalize), `validate` (structural input checks),
  `finalize` (explicit-input judging: hard-gate verdicts incl.
  reported-CI containment, seed-median stability, perturbation
  flips, hard-rule grade derivation, contract filling, artifact set,
  rerun manifest, self-check), `verify` (independent recomputation
  gate). Never exits with zero artifacts; exit 2 only when the
  output directory is unwritable.
- `scripts/compare_results.py` — stdlib only. The standalone v1
  comparator (targets + obtained → verdicts + register skeleton); its
  verdict semantics are preserved inside `reproduce.py` and it remains
  as a cross-check.
- `scripts/env_snapshot.py` — stdlib only. Emits `env_snapshot.json`:
  interpreter, platform, CPU count, package versions, allowlisted
  environment variables, and SHA-256/size of listed input files
  (invoked by `init` automatically).
- `scripts/reproduce_example.py` — the v2 worked-example runner:
  re-derives the synthetic paper's statistics under three candidate
  readings and emits `obtained.json` + `checks.json`.

Templates: `templates/overrides.template.json`,
`templates/targets.template.json`,
`templates/method-elements.template.json`,
`templates/materials.template.json`,
`templates/parameters.template.json`,
`templates/attribution.template.json`, `templates/runs.template.json`,
`templates/decision-log.template.md`
(the report itself is generated by `build`/`finalize`).

## Failure handling

| Situation | Required handling |
|---|---|
| Declared code/data not provided or unreachable | Materials-register entry `missing`; method element graded `fatal`; affected targets `not_attemptable` with items named; grade downgraded by rule. Never substitute similar materials under the same target name. |
| Paper text, appendix, and code defaults conflict | Record the conflict in the parameter table; run each reading as a variant; report variant-dependence as the finding. |
| Metric definition ambiguous (tie rules, averaging, AUC variant) | Declare the chosen reading as a decision with alternatives; on mismatch, the alternative reading is the first discriminating check. init already emits tie-rule variants when tied scores exist. |
| Run crashes or environment cannot be built | Checkpoint failure record with diagnosis; attempt recovery by fixing the diagnosed cause; if unrecoverable, targets become `not_attempted` with the blocker named — not silently dropped. |
| Provided candidate crashes / times out / needs arguments | init records the run with exit status and stderr diagnosis and retries once with the primary data file as argv; the checklist names the failure. Fix the diagnosed cause and add the value via `obtained_additions`, or leave the blocker named. A crashed candidate is evidence about the provided materials, not a target to delete. |
| Candidate outputs ambiguous for a target | Values are not bound; the checklist lists the distinct values. Disambiguate by condition (row label, split, seed) via `obtained_additions`; never pick the value closest to the paper. |
| Recomputation column binding tied | Binding marked provisional; the verdict stands but implementation difference cannot be refuted on its basis. Confirm the column against the paper's variable definitions. |
| Result mismatches under every variant | Exhaust discriminating checks (independent recomputation first); attribute per taxonomy; `method_error` only when variants and checks are exhausted — the gate enforces this. |
| Reported value internally inconsistent (text vs table) | Record both reported values (separate targets or a `reporting_error` candidate with the inconsistency as its ran check); verdict per value. |
| Nondeterministic method (seeds, parallel reductions) | Run ≥3 seeds; verdict on the median with match stability reported; low stability caps the grade. A single lucky seed is not a match. |
| init mines no claims (e.g. scanned PDF, unusual format) | Checklist says so. Read the materials yourself and add targets via `target_additions` with locators; build proceeds from there. The provisional set still exists and is honest. |
| Input files malformed or missing | `build`/`finalize` still write a field-complete partial set naming the failure; fix the input and re-run. Never hand-edit result.json. |
| Budget exhausted mid-way | Deliver the provisional set from `init`: completed recomputations, verdicts so far, remaining targets `not_attempted` with reasons named. |

## Configuration

- Tolerance defaults (override per target with justification): counts
  and deterministic recomputations — exact; rates/proportions reported
  to 3 decimals — abs 0.005; metrics with known seed variance — abs
  band sized to the paper's own reported spread, else 2× the rounding
  unit. When the paper reports a CI, record it: containment is a match.
  init's mechanical default is one rounding unit; widen only via
  overrides with a basis.
- `near` bands: reported CI widened by the rounding unit; the rounding
  unit itself; else 2× tolerance with same sign (attribution required).
- Multiple seeds for nondeterministic methods: minimum 3, judged on the
  median, match stability reported; stability < 0.5 under a matching
  median raises `low_seed_stability` and caps the grade.
- Environment snapshot allowlist: `PATH`, `PYTHONHASHSEED`,
  `OMP_NUM_THREADS`, `CUDA_VISIBLE_DEVICES`, `TZ` — extend only with a
  decision-log entry.

## Hard rules

- Tolerances are declared before verdicts. Post-hoc widening without
  an independent, logged justification invalidates the verdict.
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
