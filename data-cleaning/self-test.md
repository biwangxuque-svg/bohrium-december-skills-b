# Self-test — auditable-data-cleaning

A synthetic dirty sample (not a formal case; formal cases are supplied
by the platform at run time). Everything below is real output from
running `scripts/clean_data.py` on `samples/dirty_glucose.csv` with
`samples/rules.glucose.json`. Reproduce with:

```
python3 scripts/clean_data.py profile --in samples/dirty_glucose.csv --out samples/profile.json
python3 scripts/clean_data.py clean --in samples/dirty_glucose.csv \
  --rules samples/rules.glucose.json --out samples/cleaned_glucose.csv \
  --log samples/changes.json --report samples/quality.json
```

## The dirty sample (20 rows, 5 columns)

Defects planted: glucose missing as `-999` (S-006) and blank (S-007);
a below-detection-limit value `<0.1` (S-008); unit embedded in a cell
(`6.1 mmol/L`, S-002); two rows in mg/dL via the `unit_note` column
(S-003 ×2, value 94); one exact duplicate row (S-003 repeated); one
near-duplicate (`s-013 ` with trailing space and lowercase vs `S-013`);
an out-of-range value 48.7 (S-014); a scientific-notation value
`1.05e1` (S-018); a typo'd category `Contrlo` (S-005); an undeclared
category `Unknown` (S-017); three non-ISO date formats
(`2026/12/01`, `12/02/2026`, `2026年12月2日`).

## Profile findings (before any change)

- `glucose`: type `mixed:below_limit+number+number+unit`; missing 2
  (tokens: `-999` ×1, blank ×1); below-detection-limit 1; unit suffix
  `mmol/L` ×1 embedded; numeric range 4.9–94.0, median 6.0, IQR fences
  [3.8, 7.8], IQR-outlier rows (file lines) 4, 7, 14, 17, 21.
- `group`: 4 distinct values — `Treatment` ×10, `Control` ×8,
  `Contrlo` ×1, `Unknown` ×1 (typo and undeclared category visible in
  the inventory, not guessed at).
- `collected_on`: type `date`, 11 distinct values across 4 formats.
- `unit_note`: `mmol/L` ×18, `mg/dL` ×2 — the mg/dL rows explain the
  profile's "outliers" at lines 4 and 14: they are unit artefacts, not
  extreme measurements. This is why profiling precedes rule-writing.
- Duplicates: exact-duplicate groups 1 (1 extra row);
  normalised-duplicate groups 2 (2 extra rows) — the normalised count
  exposes the `s-013 `/`S-013` near-duplicate that exact matching
  misses.

## Cleaning result

```
rows_in 20 → rows_out 18 (2 duplicates dropped on declared key)
cells_changed 18 · change-log entries 20 (incl. 2 dropped-row entries)
```

Before/after defect counts (from `samples/quality.json`):

| Defect class | Before | After | Disposition |
|---|---|---|---|
| missing | 2 | 2 | normalised to marker, reason logged, **not imputed** |
| below_detection_limit | 1 | 1 | censored: marker + `glucose:below_detection_limit<0.1` flag |
| embedded_unit | 1 | 0 | split and converted |
| unit_converted | 2 | 0 | 94 mg/dL → 5.217 mmol/L (×0.0555); `unit_note` updated, original unit in log |
| non_iso_date | 4 | 0 | all dates ISO `YYYY-MM-DD` |
| category_variant | 1 | 0 | `Contrlo` → `Control` via declared map |
| category_not_in_allowed_set | 1 | 1 | `Unknown` retained verbatim + flag (not in map → not guessed) |
| whitespace | 1 | 0 | `s-013 ` trimmed |
| duplicate_key | 2 | 0 | exact dup + near-dup dropped; survivor row IDs logged |
| out_of_valid_range | 1 | 1 | 48.7 retained + flagged (no deletion criterion declared) |
| iqr_outlier | 2 | 2 | 48.7 and 10.5 flagged on cleaned values, retained |

"After" counts are defects **deliberately retained with a flag**, not
failures: after unit conversion the two mg/dL rows are no longer
outliers (5.217 sits inside the fences), while 48.7 and 10.5 remain
flagged for domain judgement. The profile flagged 5 IQR outliers on
raw values; cleaning resolved 3 of them as unit/format artefacts and
kept 2 as genuine flags — the profile→rules→clean sequence is what
separates artefacts from real extremes.

## Report ↔ table reconciliation (Step 6 of the skill)

Recomputed independently from `samples/cleaned_glucose.csv`:

- rows: 18 — matches `rows_out`.
- empty `glucose` cells: 3 = report `missing` 2 + `below_detection_limit` 1
  (censored cells are empty in the table but counted separately in the
  report; the reconciliation states this explicitly).
- rows with non-empty `qc_flag`: 4 (S-008 censored, S-014 range+IQR,
  S-017 unknown category, S-018 IQR) — matches the flagged inventory.
- raw input SHA-256 before and after the run:
  `b4fb65389170e389ff0fa226469e29ea51427f5724134aca8ca5e25d6c28fd8c`
  — unchanged.
- determinism: a second clean run produced byte-identical cleaned CSV
  and change log (`diff` clean).

## Change-log excerpts (real entries)

```json
{"row_id": 4, "column": "glucose", "before": "94", "after": "5.217",
 "rule_id": "glucose:unit",
 "reason": "converted mg/dL -> mmol/L (factor 0.0555)"}
{"row_id": 4, "column": "unit_note", "before": "mg/dL", "after": "mmol/L",
 "rule_id": "glucose:unit",
 "reason": "unit column updated to match converted value; original unit preserved here"}
{"row_id": 9, "column": "glucose", "before": "<0.1", "after": "",
 "rule_id": "glucose:below_limit",
 "reason": "below detection limit; recorded as censored, not as 0 and not imputed"}
```

Row IDs are 1-based file lines including the header, so each entry can
be located in the raw file directly.

## What this self-test does not prove

The sample is small and synthetic; it exercises each defect class once.
It does not test multi-file joins, very large tables, or dictionary
formats other than the JSON config shown. Those paths are covered by
the skill's procedure (inventory → dictionary → profile → rules) but
are unproven by this sample and are stated as such.

---

# v2 self-test (appended; v1 record above retained)

v2 adds: quarantine artifact + conservation accounting, missing-
mechanism matrix, three-test outlier adjudication (range / IQR / z /
MAD), three-tier duplicates (T1 exact / T2 near / T3 conflict),
storage-fault repair, compound-cell splitting, non-data-row and
total-row handling, long-format per-metric rules, and a mechanical
`verify` gate. Two samples were run; everything below is real output.

## Sample A — glucose (wide format, same dirty file as v1)

```
python3 scripts/clean_data.py clean --in samples/dirty_glucose.csv \
  --rules samples/rules.glucose.json --out samples/cleaned_glucose.csv \
  --quarantine samples/quarantine_glucose.csv \
  --log samples/changes.json --report samples/quality.json
```

Conservation: `rows_in 20 == rows_kept 18 + rows_quarantined 2`
(`dup_exact` 1, `dup_near` 1), `equation_holds: true`. The dedupe
key is now `[sample_id, collected_on]` (v1 included `glucose`, which
made T3 conflicts undetectable); the S-003 repeat is T1, the
`s-013 `/`S-013` pair is T2 (key equal after normalisation, glucose
equal after cleaning).

Outlier adjudication on cleaned glucose (n=15, range [1.0, 30.0]):

| Row | Value | Range | IQR | z | MAD | Verdict |
|---|---|---|---|---|---|---|
| 17 (S-014) | 48.7 | fail | flag | flag | flag | `invalid_out_of_range` (range dominates) |
| 21 (S-018) | 10.5 | pass | flag | pass | flag | `outlier_consensus` (IQR+MAD) |

v1 called both "IQR outliers"; v2 separates a dictionary-invalid
value from a distribution consensus outlier and records every test's
verdict and score in the log. Per-step accounting (rows affected):
unit_conversion 3 rows / 5 cells, date_conversion 4, category_mapping
2, missing_normalisation 2, outlier_flagging 2, quarantine 2.

## Sample B — aggregate table (long format, new in v2)

`samples/aggregate_table.csv` (35 rows) mimics a published aggregate
table transcription with injected storage faults: full-width `＜2.0`
and `１２.５`/`ｍｇ／ｄＬ`, U+2212 sentinel `−999`, mojibake unit
`Î¼g/mL`, a `6.1 ± 0.8` compound, `23 (57.5%)` compounds, footnote
marker `12.3*`, a range cell `22.1-24.3`, a repeated header row, a
footnote row, a `合计` total row, a blank-metric row, T1/T2/T3
duplicates, and all five missing mechanisms.

```
python3 scripts/clean_data.py clean --in samples/aggregate_table.csv \
  --rules samples/rules.aggregate.json --out samples/cleaned_aggregate.csv \
  --quarantine samples/quarantine_aggregate.csv \
  --log samples/changes_aggregate.json --report samples/quality_aggregate.json
```

Conservation: `rows_in 35 == rows_kept 30 + rows_quarantined 5`
(`dup_exact` 1, `dup_near` 1, `missing_key_field` 1, `non_data_row`
2), `equation_holds: true`. Quarantine rows (real file):

```
row_id 6  dup_exact        survivor 5   CRP Treatment 12.3* (exact repeat)
row_id 8  dup_near         survivor 7   glucose Control 5.217 mmol/L
row_id 32 non_data_row                  repeated header row
row_id 33 non_data_row                  注：*与对照组比较 P<0.05
row_id 35 missing_key_field             blank metric
```

The T2 case is the cross-representation duplicate: row 7 records
glucose Control as `94 mg/dL`, row 8 as `5.217 mmol/L` — equal only
after unit conversion, invisible to raw-string dedupe. The T3 case
(SBP Treatment 128 vs 131) keeps both rows with `key_conflict` flags
and a log entry naming the differing field and both values.

Storage-repair chain, verified end to end: `＜2.0` → char-map repair
→ `<2.0` → below-limit censoring; `−999` → `-999` → sentinel missing;
`１２.５` + `ｍｇ／ｄＬ` → `12.5 mg/dL` → converted ×10 → `125 mg/L`;
`Î¼g/mL` survives repair with mojibake markers → `encoding_suspect`
+ `unknown_unit`, value retained. Compounds split: `6.1 ± 0.8` →
value 6.1 + `value_sd` 0.8; `23 (57.5%)` → 23 + `value_pct` 57.5;
`12.3*` → 12.3 with the `*` preserved in the log. The `合计` row is
kept with `aggregate_total_row` and excluded from dedupe/outlier
statistics.

Missing-mechanism matrix for `value` (denominator 33 data rows):
`below_limit` 1, `blank` 1, `na_token` 1, `not_measured` 1,
`sentinel` 1 → 15.15%, band `5-20%`, `analysis_ready: true`. No cell
was imputed anywhere in either sample.

Outlier adjudication, WBC group (n=12, range [2, 20], ten values at
6.5): `8.9` → IQR flag, z pass, MAD degenerate (MAD=0 abstains) →
`outlier_single_method`; `30.0` → range fail (IQR and z also flag) →
`invalid_out_of_range`. Small metric groups (n<8) report
`insufficient_n` and adjudicate on range only — e.g. glucose Placebo
5200 → `invalid_out_of_range` with distribution tests explicitly
abstaining rather than fabricating statistics from 3 values.

## Verify gate (mechanical, run on Sample B deliverables)

Assembled a deliverable set (result.json with `case_id` + 4 contract
fields + `artifacts`, cleaned/quarantine/log/report) and ran:

```
python3 scripts/clean_data.py verify --case case.json \
  --result output/result.json --cleaned output/cleaned.csv \
  --quarantine output/quarantine.csv --log output/changes.json \
  --report output/quality.json --out output/verify.json
→ all_pass: true (16/16 checks), exit 0
```

Negative test — deleted the `change_log` contract field from
result.json and blanked one quarantine `reason_code`:

```
all_pass: False
FAIL: contract_fields_present - missing: ['change_log']
FAIL: quarantine_reason_codes_valid - rows with invalid/missing reason_code: ['6']
exit 1
```

Determinism: re-running `clean` on Sample B produced byte-identical
cleaned CSV, quarantine CSV, and change log (`diff` clean). Raw
input hashes unchanged: aggregate `63b3cc1e…`, glucose
`b4fb6538…` (identical to the v1 record above).

## What v2 still does not prove

Samples remain small and synthetic. Unproven by these runs:
multi-file joins and cross-table key alignment beyond a single
declared key; very large tables (the script is in-memory); dictionary
formats other than the JSON config (the agent transcribes dictionary
content into config per Command 5 — that transcription step is
procedural, not script-verified); workorder-checklist completeness
(produced by the agent per Command 3; verify checks referenced
artifacts exist, not that every workorder line was transcribed).
Distribution-test thresholds (IQR 1.5×, |z|>3.0, MAD-z>3.5, n≥8
guard) are conventional defaults declared in the skill, not tuned
per case; the dictionary range always overrides them.
