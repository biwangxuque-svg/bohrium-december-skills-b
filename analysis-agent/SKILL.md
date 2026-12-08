---
name: checkpointed-analysis-agent
description: Run a multi-step research data analysis as a checkpointed pipeline — decompose the task into an explicit step plan (each step: input, operation, output, acceptance check), execute step by step with state carried in files, verify every step's output before proceeding (row counts, schema, sanity ranges), record branch decisions with reasons, recover from failures by diagnosis instead of silent continuation, and synthesize a final report in which every headline number traces to its producing step and data version. Use for multi-step analysis tasks over tabular/SQLite research data: import, field alignment, cleaning, statistics, visualization, and report generation in one chain.
---

# Checkpointed Analysis Agent — 多步骤数据分析 Agent

## Why this skill exists

A researcher's request is rarely one computation. It is a chain: read the
raw table, align the fields, clean, compute, plot, write it up. Each step
consumes the previous step's product, so an error in step 2 does not stay
in step 2 — it silently reappears as a wrong number in the report, a
misleading chart, and a conclusion nobody can reproduce. The typical
agent failure in this chain is not a crash; it is *silent continuation*:
a column name that does not match the dictionary gets "helpfully"
substituted, a filter drops 40% of rows without anyone noticing, a
distribution check is skipped and a mean is reported for data whose
median tells a different story. The run finishes, the report looks
complete, and none of it can be checked.

This skill replaces silent continuation with **checkpoints**. The task is
first decomposed into an explicit plan. Each step declares what it
consumes, what it does, what it produces, and how its output will be
verified. A step's output must pass its checks before the next step may
consume it. When a check fails, the pipeline halts at that checkpoint
with a written diagnosis; recovery means fixing the diagnosed cause and
re-running from the checkpoint, never papering over the failure. State
lives in files (step artifacts + a run log), not in the agent's memory,
so any number in the final report can be traced back to the exact step
and data version that produced it.

## Runtime contract

- Inputs: `/input/case.json` (read `case_id` and **every**
  `output_contract` field — they define the required result shape) and
  `task.md`, plus the case materials they point to: datasets (CSV/TSV
  and/or SQLite databases), data dictionary, and task constraints. Read
  the actual files; never infer field meanings from column names alone
  when a dictionary exists.
- Work under `/app/work`. Copy inputs there first; originals under
  `/input` are read-only evidence. Record each input file's SHA-256 and
  size before touching it.
- Deliver under `/app/output`:
  - `result.json` — `case_id` plus **all** `output_contract` fields,
    with honest `status` (`complete` / `partial` / `failed`), sources,
    uncertainty notes, and references to the run log and artifacts.
  - the analysis artifacts the task asks for (cleaned/derived tables,
    statistics tables, charts with rendered previews, report),
  - the execution log (`run_log.json` or equivalent) and lineage record
    mapping every delivered number/artifact to its producing step.
- **Save a provisional `result.json` early** (status `partial`, listing
  completed steps and what remains), then update it after every
  checkpoint. A run that fails midway must still leave honest partial
  deliverables — completed steps' artifacts are never discarded because
  a later step failed.
- Never fabricate intermediate results, counts, or software state. If a
  step cannot be performed, the result says so, with the reason.
- Execution budget is finite (model requests, wall time, tokens per
  response). Spend it checkpoint-first: cheap structural checks before
  expensive computation, and never re-run a passed step whose inputs
  have not changed.

## The procedure (run it literally)

### Step 0 — Inventory, dictionary, and provisional result

1. List every input file; hash and size each one. For SQLite databases,
   dump the schema first (`sqlite_master` + `PRAGMA table_info` per
   table) and record table row counts — the schema dump is the field
   inventory for database inputs.
2. Read the data dictionary / task constraints before the data. Extract
   per field: meaning, expected type, unit, valid range or allowed
   values, missing-value conventions, and the primary key if declared.
   Where the dictionary is silent, mark the field `dictionary: silent` —
   silence means "profile and flag", not "invent a rule".
3. Write the provisional `/app/output/result.json` now: `case_id`, all
   `output_contract` fields present (values may be `null` with a
   `pending` note), `status: partial`, and the step plan skeleton from
   Step 1. Update it at every checkpoint from here on.

### Step 1 — Write the step plan before executing anything

Decompose the task into steps. Each step is a record:

```json
{"id": "s2_filter", "op": "filter", "input": "raw", "as": "clean",
 "params": {"column": "response", "operator": "not_missing"},
 "checks": [{"type": "row_count_min", "value": 1},
            {"type": "no_missing", "column": "response"}]}
```

Every step declares four things: **input** (which prior artifact it
consumes — by name, never "the data so far"), **operation** (what it
does, with parameters), **output** (the artifact it produces), and
**acceptance checks** (how the output will be verified). A step with no
check is not allowed; at minimum it checks that its output exists and is
non-empty.

Plan the five stages as one chain — import → clean → analyze →
visualize → report — and make the dependencies explicit: the chart step
consumes the statistics artifact, the report step consumes both, and no
stage re-reads the raw file behind another stage's back. Order checks
cheap-first within each step (schema/row-count checks before value
checks, value checks before anything expensive).

The bundled runner (`scripts/pipeline_runner.py`, stdlib only) executes
plans in exactly this format with built-in ops `load_csv`, `filter`,
`group_agg`, `describe`, `correlate`, `save` and check types
`row_count_min/max/exact`, `columns_present`, `no_missing`,
`value_range`, `unique_key`, `nonempty`. Use it directly when the task
fits its op set; when it does not (SQLite extraction, a specific test, a
chart), write the step as your own script but keep the same contract:
named inputs, named output artifact, declared checks, checkpoint record
written before the next step starts. The discipline is the skill; the
runner is its reference implementation.

### Step 2 — Execute one step, verify, checkpoint, then proceed

For each step, in order:

1. Confirm the step's input artifact exists and its recorded data
   version matches what the plan expects. If an input is missing, that
   is a plan error — halt and diagnose; do not substitute another table.
2. Run the operation. Write the output to a named artifact file under
   `/app/work/artifacts/` (tables as CSV, summaries as JSON). State is
   carried in these files; the next step reads the file, not your
   memory of it.
3. Run the step's acceptance checks against the output:
   - **row counts** — in vs out, and against the plan's expectation
     (a filter that drops 0 rows or 90% of rows is a finding either way);
   - **schema** — expected columns present with expected names; report
     the actual column list on mismatch;
   - **sanity ranges** — numeric outputs inside dictionary-declared
     ranges; counts non-negative; proportions in [0, 1];
   - **key integrity** — primary keys unique where the dictionary
     declares them; join keys match across tables (unmatched keys are
     counted and reported, never silently inner-joined away).
4. If all checks pass, write the checkpoint record (schema below) and
   update the provisional `result.json`. Only then start the next step.
5. If any check fails, go to Step 4 (failure handling). **Never
   silently continue past a failed check** — not with a guessed column
   substitution, not with "close enough" numbers, not by dropping the
   check.

### Step 3 — Record branch decisions with their evidence

Analysis involves choices: mean vs median, transform or not, which test,
which chart. Each choice is a **branch decision** and is recorded at the
step where the evidence appeared:

```json
{"step": "s3_describe", "column": "response",
 "observation": "skewness 2.384 (|skew| > 1)",
 "decision": "report median/IQR alongside mean; consider log transform before parametric tests",
 "applied": false,
 "reason": "distribution check at describe step; transform choice needs task-level confirmation"}
```

Rules: the observation must be a computed fact (a skewness value, a
group size, a missingness rate), not an impression; `applied` states
whether the decision changed the pipeline or is a disclosed
recommendation; a decision that changes numbers (a transform, an
exclusion rule, a test choice) must name the alternative it rejected and
why. Chart-type choices follow the same rule: the chart step records
data shape (continuous/categorical, n per group), the intent (compare /
distribute / relate), the chosen chart, and the aggregation level — and
verifies that axis ranges and error bars match the statistics artifact
they visualize.

### Step 4 — Failure handling: diagnose, fix the cause, resume

When a check fails or a step errors:

1. **Halt at the checkpoint.** Preserve everything produced so far,
   including the rejected output (saved as `<step>_REJECTED` for
   inspection). Update `result.json` to `partial` with `halted_at` and
   the diagnosis.
2. **Diagnose from evidence.** The diagnosis states what was expected,
   what was observed, and the most likely cause class: field-name
   mismatch with the dictionary, empty/degenerate input, type or
   encoding fault, violated assumption (zero variance, n < 3), missing
   file/permission, or plan error. "It failed" is not a diagnosis.
3. **Recover by fixing the diagnosed cause:**
   - *Correctable parameter/plan error* (wrong column name, wrong
     filter value): fix the plan, record the fix in the log as a
     recovery entry (old value, new value, diagnosis that justified
     it), and re-run from the failed step. Passed upstream steps are
     not re-run — their artifacts and versions are unchanged.
   - *Data fault that cannot be corrected from the given materials*
     (a required column genuinely absent, a table empty): do not
     invent a substitute. Either fall back to a simpler method that
     the remaining data honestly supports — with the fallback and its
     effect on conclusions disclosed in the report — or stop and
     deliver the partial result with the limitation stated.
   - *Assumption violation* (e.g., correlation requested on < 3 complete
     pairs, zero-variance column): report the quantity as not
     computable with the reason; a disclosed non-result is a correct
     result, a fabricated number is not.
4. **Bound the retries.** The same step may be re-attempted after a
   diagnosed fix; if a second, different failure appears, diagnose
   again. If the step cannot pass after its cause is addressed, deliver
   the honest partial result rather than burning the budget on
   speculative retries.

### Step 5 — Synthesis: every headline number traces to a step

The final report is assembled from artifacts, never from memory:

1. Build the lineage table: each delivered artifact and headline number
   → producing step id → input artifact versions → source file hash.
   The runner writes this as `lineage.json`; equivalent hand-written
   steps must produce the same mapping.
2. Write the report by reading numbers out of the artifacts (statistics
   JSON, aggregation CSV), so report text, tables, and charts are
   same-source by construction. After writing, re-read the report and
   verify each number against its artifact; a mismatch is a failed
   check on the report step.
3. State, per result: the method and its justification (Step 3
   decisions), n actually used (after exclusions, with exclusion counts
   from the filter steps), uncertainty where the method provides it,
   and limitations — missing data handling, assumption violations,
   fallbacks taken. Unexplainable results are labeled as such, not
   smoothed over.
4. Finalize `result.json`: `status: complete` only if every planned
   step passed its checkpoint; otherwise `partial` with `halted_at`,
   the diagnosis, and what the partial deliverables do and do not
   support.

## Checkpoint schema

One JSON record per passed step, written before the next step starts:

```json
{"step_id": "s2_filter", "op": "filter", "status": "passed",
 "input_versions": {"raw": "9f2c…(content hash)"},
 "output_version": "41ab…",
 "checks": [{"type": "no_missing", "passed": true,
             "observed": 0, "expected": "0 missing in response"}],
 "meta": {"rows_in": 16, "rows_kept": 14, "rows_dropped": 2,
          "rule": "response not_missing"},
 "duration_s": 0.001}
```

The run log (`run_log.json`) aggregates all step records, the branch
decisions, input file hashes, and the final status. Together,
checkpoints + run log + lineage are the reproduction evidence: another
agent with the same inputs and plan must be able to re-run the pipeline
and land on the same artifacts, and a reviewer must be able to see
exactly where any number came from.

## Configuration

- **Runner**: `python3 scripts/pipeline_runner.py --plan plan.json
  --out out_dir`. Exit codes: `0` complete, `2` halted at a checkpoint
  (diagnosis in `run_log.json` / `result.json`, partial artifacts
  preserved), `1` plan/IO error before execution.
- **Plan**: JSON with `plan_id`, `case_id`, and `steps` as in Step 1.
  Relative data paths resolve against the plan file's directory.
- **Missing-value tokens** recognized by the runner: blank, `NA`, `N/A`,
  `null`, `none`, `NaN`, `-999`, `未检测`. If the case dictionary
  declares different sentinels, extend the token set in the plan's
  cleaning step and record the change — dictionary conventions override
  defaults.
- **Thresholds** (skewness flag at |skew| > 1, correlation minimum 3
  pairs) are defaults for *flagging decisions*, not silent actions:
  crossing a threshold records a branch decision; it never transforms
  data by itself.
- **SQLite inputs**: extract each needed table to CSV under `/app/work`
  as the load step, with a `row_count_exact` check against the
  `SELECT COUNT(*)` recorded at inventory, and keep the schema dump as
  an artifact. From there the pipeline is identical to CSV inputs.

## Failure handling summary

| Situation | Required behavior |
|---|---|
| Column in plan not in table | Halt; diagnosis lists actual columns; fix plan/dictionary mapping — never guess a substitute column |
| Filter drops unexpected share of rows | Row-count check catches it; report in/out counts; confirm the rule against the dictionary before proceeding |
| Empty table / zero rows after load | Halt at load checkpoint; deliver partial with the empty-source finding |
| Type/encoding fault | Record the decode error; try the dictionary-declared encoding; do not guess silently |
| Zero variance / n too small for a statistic | Report as not computable with reason; continue other branches |
| Division by zero in a derived metric | Guard explicitly; affected cells marked not-computable, counted in the log |
| Database file unreadable / table missing | Schema dump shows what exists; halt that branch, continue independent branches, disclose |
| Budget running low | Stop at the next checkpoint boundary; finalize the honest partial result — never rush an unverified final step |

## Self-check before delivering

1. `result.json` contains `case_id` and every `output_contract` field,
   and its `status` matches what actually ran.
2. Every planned step has a checkpoint record, or the log shows exactly
   where and why it halted.
3. Every number in the report matches its source artifact (re-read and
   compare), and every chart's data matches the statistics artifact.
4. Exclusion counts in the report equal the filter steps' recorded
   `rows_dropped`; n values equal post-filter counts.
5. Branch decisions and fallbacks are listed with their evidence;
   nothing was transformed, substituted, or dropped without a record.
6. Re-running the plan from the recorded inputs reproduces the
   artifacts (spot-check at least the headline statistic independently).
