# Self-test — checkpointed-analysis-agent

All outputs below are real, produced by running
`scripts/pipeline_runner.py` (Python 3, standard library only) on the
sample files in `samples/`. The sample is illustrative; it is not a
formal case result.

## Sample setup

- `samples/lab_measurements.csv` — 16 rows: `sample_id, group, dose,
  response, batch`. Two rows have a missing `response` (S03, S09); the
  `high` group contains one large value (87.9) that makes `response`
  right-skewed.
- `samples/plan_faulty.json` — a 6-step plan (load → filter → describe →
  group_agg → correlate → save) with one **planted fault**: step
  `s3_describe` references column `dose_mg`, but the dataset's column is
  `dose` (a plan/dictionary field-name mismatch).
- `samples/plan_recovered.json` — the same plan after the checkpoint
  diagnosis: only the column name is corrected (`dose_mg` → `dose`).

## Run 1 — faulty plan: the checkpoint catches the planted problem

Command:

```
python3 scripts/pipeline_runner.py --plan samples/plan_faulty.json --out samples/out_faulty
```

Real console output:

```
[s1_load] load_csv OK (3 check(s) passed, 0.002s)
[s2_filter] filter OK (2 check(s) passed, 0.001s)
CHECKPOINT FAILED at step s3_describe: column(s) ['dose_mg'] not in table; actual columns: ['sample_id', 'group', 'dose', 'response', 'batch']. Likely a field-name mismatch with the data dictionary — fix the plan/dictionary mapping, do not guess a substitute.
Partial artifacts preserved in .../samples/out_faulty/artifacts
```

Exit code: `2` (halted at checkpoint). What this demonstrates:

- Steps s1–s2 passed their checks and were checkpointed
  (`samples/out_faulty/checkpoints/s1_load.json`, `s2_filter.json`);
  their artifacts (`raw.csv`, `clean.csv`) are preserved.
- The failure is caught **at the step that needs the column**, before
  any downstream statistic is computed from a wrong field. The pipeline
  does not substitute `dose` on its own and does not continue to
  s4–s6.
- `samples/out_faulty/result.json` is an honest partial deliverable:

```json
{
  "case_id": "sample-lab-case",
  "plan_id": "lab-dose-response-FAULTY",
  "status": "partial",
  "steps_completed": ["s1_load", "s2_filter"],
  "steps_total": 6,
  "artifacts": ["clean", "raw"],
  "halted_at": "s3_describe",
  "diagnosis": "column(s) ['dose_mg'] not in table; actual columns: ['sample_id', 'group', 'dose', 'response', 'batch']. Likely a field-name mismatch with the data dictionary — fix the plan/dictionary mapping, do not guess a substitute."
}
```

(input-file hash and the s3 branch decision are also recorded in the
file; trimmed here.)

## Run 2 — recovered plan: fix the diagnosed cause, run to completion

Command:

```
python3 scripts/pipeline_runner.py --plan samples/plan_recovered.json --out samples/out_recovered
```

Real console output:

```
[s1_load] load_csv OK (3 check(s) passed, 0.001s)
[s2_filter] filter OK (2 check(s) passed, 0.0s)
[s3_describe] describe OK (2 check(s) passed, 0.001s)
[s4_agg] group_agg OK (1 check(s) passed, 0.0s)
[s5_corr] correlate OK (1 check(s) passed, 0.001s)
[s6_save] save OK (0 check(s) passed, 0.0s)
Pipeline complete: 6 steps, 6 artifacts, log at .../samples/out_recovered/run_log.json
```

Exit code: `0`. Real artifacts produced:

`samples/out_recovered/artifacts/s3_describe.json`:

```json
{
  "dose":     {"n": 14, "missing": 0, "mean": 10.0, "sd": 9.198662,
               "min": 0.0, "median": 5.0, "max": 20.0, "skewness": 0.1538},
  "response": {"n": 14, "missing": 0, "mean": 26.342857, "sd": 19.500324,
               "min": 11.8, "median": 18.9, "max": 87.9, "skewness": 2.3838}
}
```

`samples/out_recovered/artifacts/by_group.csv`:

```
group,response_count,response_mean,response_min,response_max
control,4,12.55,11.8,13.1
high,6,40.85,29.8,87.9
low,4,18.375,17.5,19.0
```

`samples/out_recovered/artifacts/s5_corr.json`:

```json
{"x": "dose", "y": "response", "n_pairs": 14, "pearson_r": 0.678202,
 "method": "Pearson product-moment on complete pairs"}
```

Branch decision recorded at s3 (from `result.json` / `run_log.json`):

```json
{"step": "s3_describe", "column": "response",
 "observation": "skewness 2.384 (|skew| > 1)",
 "decision": "report median/IQR alongside mean; consider log transform before parametric tests",
 "applied": false,
 "reason": "distribution check at describe step; transform choice needs task-level confirmation"}
```

The decision is recorded with its evidence and explicitly **not**
applied silently — the high-group mean (40.85) is pulled up by the 87.9
value, and the report layer is told to show the median alongside it.

## Independent verification of the headline numbers

The runner's numbers were recomputed with a separate, independent script
(Python `statistics` module over the raw CSV, filtering missing
responses) — not by re-running the runner:

```
clean rows 14
control 4 12.55 11.8 13.1
low 4 18.375 17.5 19.0
high 6 40.85 29.8 87.9
pearson 0.678202
response median 18.9
```

All values match the runner's artifacts exactly (group counts/means/
min/max, Pearson r = 0.678202, median 18.9). Filter accounting also
reconciles: 16 rows loaded − 2 missing responses = 14 clean rows, and
the group counts sum to 14 (4 + 4 + 6).

## What the self-test does and does not show

Shows: checkpoint gating (a mid-pipeline field mismatch halts the run
with a diagnosis instead of producing downstream numbers), partial
deliverables on failure, recovery by fixing the diagnosed cause only,
branch-decision recording from a distribution check, and numeric
correctness of the built-in ops on this sample. Does not show:
performance on the platform's fixed cases (Concrete / Iris / Wine with
SQLite inputs), chart rendering, or inferential tests beyond the
runner's built-in op set — those follow the same checkpoint contract
with task-specific step scripts, per SKILL.md Step 1.
