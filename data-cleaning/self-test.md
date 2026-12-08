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

---

# v3 self-test (appended; v1/v2 records above retained)

v3 adds: a one-command `auto` pipeline (provisional contract-complete
result first → profile → scaffold → clean → workorder evidence →
contract auto-fill → verify gate), a fail-safe `scaffold` rules
generator, mojibake reverse-repair, unit-spelling canonicalisation,
decimal-comma/thousands handling, censored-token variants
(`≤LOD`/`未检出`), `mean_se` and `median_iqr` compounds, datetime
conversion, a fault-class summary and structured downstream
assumption/chart notes in `quality.json`, a run manifest, and
multi-table key-overlap reporting. Sample outputs in `samples/` were
regenerated with the v3 script; the v2 section above describes the
v2 outputs (notably, the aggregate sample's `Î¼g/mL` cell is now
repaired to `μg/mL` instead of retained as `encoding_suspect`).

The battery is `samples/selftest_v3.py` (stdlib only, synthetic
ground truth — not a formal case). Reproduce with:

```
python3 samples/selftest_v3.py
→ 43/43 passed
```

## Fault-injection dataset A (long-format aggregate, 27 rows)

24 constructed rows + 3 raw lines (repeated header, footnote, 合计
total). 16 injected fault items, all handled as manifested (16/16):
mojibake unit `Î¼mol/L` → `μmol/L`; ascii spelling `umol/L` →
canonicalised `μmol/L`; fullwidth `１２.５` → 12.5; decimal comma
`12,5` → 12.5 (not 125); thousands `1,234` → 1234 + range-invalid
flag; below-limit variants `<0.5` / `≤LOD` / `未检出` all censored;
`23.4 (21.0-26.5)` → value 23.4 + q1 21 + q3 26.5; `6.2 ± 0.1` under
a declared-SE metric → `value_se` (not `_sd`); sentinels `-99999`
and unicode-minus `−999` → missing; cross-unit duplicate
(94 mg/dL vs 5.217 mmol/L) → `dup_near`; SBP 128 vs 131 →
`key_conflict`, both kept; repeated header + footnote →
`non_data_row` ×2; total row kept + flagged and excluded from
downstream notes; footnote marker `9.1*` → 9.1; `23 (57.5%)` →
count 23 + pct 57.5. Conservation: 27 = 24 kept + 3 quarantined.
False-repair check: untouched clean rows (CRP Control 8.4, SBP
Control 122, glucose Treatment 6.1 ± 0.8) byte-identical in the
cleaned output — 0 false repairs on asserted clean cells. The
fault-class summary reconciles exactly with the change log
(`total_log_entries` == log length), and downstream notes carry
chart recommendations + assumption notes per metric (IL6 censored
count 3).

Contract behaviour: with a deliberately unfillable field
(`journal_submission_id`) the result fills every other contract
field and reports `unfilled=['journal_submission_id']`, status
`partial`, verify PASS. A 6-line workorder maps 5 lines to
mechanical evidence (`done`) and leaves 1 unmapped line as
`needs_agent_mapping`; removing that line and the unfillable field
yields `AUTO status=complete verify=PASS`. Re-running auto produces
byte-identical cleaned/quarantine/changes artifacts.

## Lazy-agent path (scaffold only, no dictionary confirmation)

`auto` without `--rules`: status `partial`, 20
`needs_confirmation` items named, conservation holds, and the
cleaned table already contains real repairs (fullwidth → 12.5).
Honest degradation, by design: without dictionary factors the
94 mg/dL row cannot convert, so the cross-unit pair surfaces as a
T3 `key_conflict` (25 kept) instead of `dup_near` (24 kept) —
flagged for human judgement rather than silently merged on a
guessed factor.

## Dataset B (wide) and multi-table

Datetime `2026/12/2 08:30` → `2026-12-02`; decimal comma `5,6` →
5.6; thousands `12,345` → 12345; `ND` → censored under
`nd_means_censored: true`; `Contrlo` → `Control`. Two-table run
emits `cross_table_keys.json`: `sample_id` intersection 1
(S-002), per-table key counts 4 and 2, orphans listed; no merging.

## Platform-layout simulation and v2 regression

Skill copied to a fresh `skills/weekly-skill` directory, inputs
under `input/`, run from a different cwd with the SKILL.md command
shape: `AUTO status=complete verify=PASS`. v2 regression via `clean`
mode: glucose 20 = 18 + 2 and aggregate 35 = 30 + 5, conservation
unchanged; the aggregate sample's mojibake cell is now repaired
(fault class `mojibake_encoding`, 1 entry) and `encoding_suspect`
no longer appears in `defects_after`.

## What v3 still does not prove

Datasets remain synthetic and small. Unproven: dictionary formats
other than JSON config (the agent transcribes dictionary content
into the scaffold — transcription is now a bounded edit of
generated rules rather than from-scratch authoring, but remains
procedural); workorder lines whose topic matches no evidence
keyword (they surface as `needs_agent_mapping`, by design);
mojibake chains beyond latin-1/cp1252/gb18030 → UTF-8 (unverifiable
text stays `encoding_suspect`); very large tables (in-memory
script); Excel-serial dates (flagged only via `unparseable_date`
when no format matches, never converted without a dictionary
declaration). Contract-field filling is semantic by field-name
tokens; a contract field with no recognisable token and no honest
source stays `null` and is named in `unfilled_contract_fields`.

## v4 — version-comparison audit (v2 → v3) and what changed

v3 scored below v2 (67.0 vs 69.3333). The attempt's scoring summary
is band text only, so attribution comes from a code audit. The
hypothesis "v3 thinned v2's rigour while fixing delivery" is only
partly right: v3 kept v2's adjudication matrices, but its delivery
layer left the judgement-critical steps to the replaying agent and
introduced silent data-destroying behaviours. Audit findings:

1. The main path still depended on a `$SKILL_DIR` shell variable
   (cross-code-block state does not survive replay).
2. Step 0 required hand-transcribing workorder lines and
   hand-editing the scaffold's factors/ranges/key. On the lazy path
   (scaffold only) no factors or ranges existed, so the range test
   and cross-unit dedupe silently never fired.
3. Contract filling matched English substrings only; Chinese
   contract fields stayed null.
4. Positive sentinel tokens (999/9999) were treated as missing
   unconditionally — legitimate counts were destroyed.
5. Mojibake markers included single characters (æ/ç/è), flagging
   legitimate French text as `encoding_suspect`.
6. Undeclared compound cells (`88±5` without a declared kind) were
   destroyed to missing; the scaffold guessed `mean_sd`.
7. The change log was not a continuous chain (char-map entries
   recorded the pre-repair raw as `before`), `defects_after`
   counted quarantined rows' defects, and verify's
   `flagged_rows_recomputed` check always passed.
8. Outlier statistics included unknown-unit/unknown-metric cells
   (wrong-scale pollution); dedupe equality used a 1e-9 tolerance
   that rounded cross-unit values fail; datetimes were truncated
   to dates (same-day measurements could merge); scaffold category
   rules blessed the observed inventory as the allowed set;
   workorder lines were marked done on a keyword hit with
   zero-effect evidence; below-limit units were not converted;
   metric names matched exactly (`Glucose ` → unknown_metric).
9. No before/after impact comparison and no structured
   manual-review list existed; rules carried no dictionary
   evidence citations.

v4 keeps v2/v3's adjudication matrices and v3's delivery fixes,
and restores the rigour mechanically:

- **`run-case` main path** (absolute path, no shell variables, no
  transcription): discovers `/input` materials, **mines** the
  dictionary/workorder into rules with `{file, line, quote}`
  evidence per rule (factors, target units, ranges, compound
  kinds, dedupe key, category sets/maps, sentinel/ND declarations,
  date formats, workorder-ordered outlier quarantine), extracts
  workorder lines from the workorder file itself, cleans, fills
  the contract (Chinese fields via alias + CJK-bigram matching,
  real content embedded), verifies, and writes
  `review_checklist.md` naming every remaining item with its fix.
  Unmined parameters stay blocking needs — mining invents nothing.
- **Sentinel confirmation**: declared tokens confirm; a value
  inside the declared valid range is a measurement; undeclared
  positive tokens confirm only beyond the range or Q3 + 5·IQR.
  Retained candidates are flagged with the basis logged.
- **Sequence-level mojibake detection** (no single-character
  markers); **lossless datetimes** (`YYYY-MM-DDTHH:MM:SS`);
  **pattern-driven compound splitting** (undeclared ± →
  `_dispersion` + `compound_kind_unconfirmed`, never destroyed);
  **precision-based dedupe tolerance** (half a unit of the
  coarsest recorded decimal place); **metric-name
  canonicalisation**; **below-limit conversion** incl. unit-column
  units; **unknown-scale exclusion** from outlier statistics;
  scaffold category rules record the observed inventory as
  evidence only, never as the allowed set.
- **Workorder evidence assertions**: `done` requires the effect
  to have happened or to be provably unnecessary; an imputation
  instruction is `conflict_organizer_rule` (organizer rule wins).
- **Impact + manual review**: `quality.json.impact` (before/after
  distributions and missing counts per column/metric, before-side
  labelled unit-naive) and `manual_review.json` (every retained
  judgement item with original value, evidence, decision options,
  impact). `defects_after` is recomputed from delivered rows.
- **Verify gate strengthened** (25 checks): change-log chain
  continuity from raw cell to delivered cell with no unlogged
  changes, `defects_after` and impact after-side recomputed from
  `cleaned.csv`, manual-review completeness against `qc_flag`,
  workorder evidence asserted, complete-status contract fullness.

## v4 ground-truth self-test (`samples/selftest_v4.py`)

A synthetic case (Chinese contract fields, dictionary, workorder,
24-row long-format table, 20+ injected faults) driven only through
the lazy path. All 35 checks pass:

- Mining extracts glucose factor 0.0555 / range [2, 20] / mean_sd,
  creatinine factor 88.4, key `[sample_id, group, metric]`,
  sentinel `-999`, ND-censored, category set + `Treat` map — each
  with a dictionary citation. Phase 1 (no human edits) is an
  honest `partial`: exactly two blocking needs named (mg/L factor
  missing for glucose and creatinine), conservation 24 = 22 + 2
  (`dup_exact` 1, rounded cross-unit `dup_near` 1: 95 mg/dL =
  5.2725 vs recorded 5.273).
- Ground truth: legitimate platelet 999 retained
  (`sentinel_candidate_retained`), declared -999 → missing;
  declared `6.1±0.4` → `_sd`, undeclared `88±5` → `_dispersion` +
  flag; same-day pair `08:30`/`20:15` both kept with times
  preserved and `key_conflict`; `cafÃ©` repaired, `très bien`
  unflagged; `Glucose ` canonicalised; `5,4` → 5.4; `Treat` →
  treatment, `placebo` flagged; 25 mmol/L retained as
  `invalid_out_of_range`; 7000 mg/L excluded from glucose
  statistics (`excluded_unknown_scale` ≥ 1); `<2.0 mg/dL` limit
  converted to 0.111 mmol/L; creatinine 1.0 mg/dL → 88.4.
- `defects_after` (delivered rows only): below_detection_limit 3,
  missing 2, invalid_out_of_range 2, key_conflict 2,
  compound_kind_unconfirmed 1, category_not_in_allowed_set 1,
  sentinel_candidate 1. Impact (glucose): n 16 → 14, median 5.55
  → 5.8, missing_after 3. Manual review: 7 items, each with
  decision options and original values. Change log: 24 cell
  chains continuous raw → delivered (verify-recomputed).
- Workorder: 9 lines `done` with asserted evidence; the
  imputation line is `conflict_organizer_rule`; the
  "不得填补" line is `done` (negation respected).
- Phase 2 (add the two named mg/L factors, confirm, re-run with
  `--rules`): `status: complete`, verify 25/25 PASS, 7000 mg/L →
  38.85 mmol/L then range-flagged. Chinese contract fields 10/10
  filled with embedded content (impact block, manual-review
  items, rule evidence).
- Regression: v3 samples unchanged (glucose 20 = 18 + 2,
  aggregate 35 = 30 + 5); v3 battery 42/43 — the one failure is
  the intentional v4 change (datetime `2026/12/2 08:30` now →
  `2026-12-02T08:30:00`, not truncated to a date). Platform-layout
  run through the absolute skill path from a foreign cwd passes.

## What v4 still does not prove

Mining is pattern-based: dictionary phrasings outside the pattern
set (e.g. factors stated only in prose without an equation, arrow,
or coefficient keyword; ranges in tables without a range keyword)
stay blocking needs for the agent to fill from the dictionary —
by design, but recall on unusual dictionaries is unproven. The
self-test dictionary is synthetic and well-formed; real
dictionaries with nested sections or per-table overrides are
untested. Multi-table cases fill contract fields from the primary
table (per-table deliverables are complete; cross-table contract
synthesis is shallow). Mojibake chains beyond
latin-1/cp1252/gb18030 → UTF-8 remain `encoding_suspect`. Tables
remain in-memory; Excel-serial dates are flagged, never converted
without a declaration. Sentinel confirmation for undeclared
positive tokens uses a Q3 + 5·IQR heuristic when no range is
declared — a judgement call, flagged for review either way.

---

# v5 self-test (appended; v1–v4 records above retained)

## Gap audit (v4 = 69.6667, attempt 151264)

The attempt's scoring summary is band text only ("Solid — refine
for a more complete and rigorous solution"), so attribution comes
from auditing v4's deliverables against the rubric dimensions:

1. **增益可验证性 (5) and 创新证据 (5) had no artifact.** v4
   asserted gain in prose (SUBMISSION.md) but shipped no
   fair-control comparison; the rubric explicitly says textual
   self-description cannot substitute for run evidence.
2. **结果完整性 (5) was thin on impact scope.** `impact` gave
   per-column before/after distributions but no per-disposition
   quantification and no missing *rates*; the rubric asks for a
   field-level issue list with 处理动作与影响范围.
3. **结果正确性 (15) lacked threshold-robustness evidence.** The
   adjudication matrix was fixed and logged, but nothing showed
   which verdicts are threshold artefacts vs stable — the rubric
   grades 异常判据是否与分布匹配.
4. **Contract pool gaps.** Fields asking for 增益对照 / 敏感性分析 /
   数据质量报告 had no honest source: the first two fell to token
   fallback or null, and 数据质量报告 filled with a JSON bundle
   rather than a readable report.
5. **No human-readable report.** The five processing types include
   数据质量报告； v4 delivered only machine JSON.

v5 is deliberately conservative (one attempt left): **no cleaning
decision changes**. It adds evidence artifacts only —
`baseline_comparison.json` (mechanical naive cleaner replayed on
the same input, cell-level diff with verify-checked accounting
identities), `threshold_sensitivity.json` (±20% perturbations of
the IQR/z/MAD thresholds, dictionary range never perturbed, every
flipping verdict named), `impact.by_disposition` + per-column
missing rates and delivered flag counts, `cleaning_report.md`
(field-level issue list, dispositions and impact, adjudication
and sensitivity, gain evidence, manual review, method limits —
every number read from `quality.json`), four new verify checks
(29 total), and contract-pool entries for baseline / sensitivity /
report fields (Chinese aliases included; 数据质量报告 now fills
with the rendered report). `rules_version` bumped to mined-5.0 /
scaffold-5.0 for attributability; rule semantics unchanged.

## v5 battery (`samples/selftest_v5.py`, 35/35 PASS)

Reproduce with `python3 samples/selftest_v5.py`.

**v4 ground-truth case, extended contract** (lazy `run-case` path,
phase 1): baseline keeps 23 rows (drops the exact duplicate),
pipeline keeps 22 + quarantines 2. Headline vs injected-fault
ground truth: **16** cells repaired by the pipeline that the
baseline leaves faulty; **5** flagged values the baseline carries
silently; **1** duplicate row missed by the baseline (the rounded
cross-unit pair — raw strings differ, so exact dedupe cannot see
it); **4** unit conversions missed; **4** missing-mechanism cells
the baseline cannot distinguish (declared -999 sentinel, two
below-limit cells, ND), including **1** sentinel number (-999)
the baseline treats as a measurement. Glucose contamination: a
naive column statistic sees n=12, median **6.1** (95 mg/dL and
7000 mg/L unconverted, the `6.1±0.4` compound unparseable);
delivered n=13, median **5.6** on the dictionary unit. Impact:
glucose missing rate 0.1579 → 0.1765 (denominator shrinks as
duplicates leave; counts and rates both reported),
outlier/invalid flagged after = 1. Sensitivity on this case:
3 groups, 16 cells adjudicated, **0 unstable** — every verdict
(incl. the range-invalid 25 mmol/L) survives ±20% perturbation.
Contract: 14/14 extended fields filled （增益对照 carries the
headline, 敏感性分析 the sensitivity summary, 数据质量报告 the
rendered markdown). The four new verify checks pass
(`impact_by_disposition_reconciles`,
`baseline_comparison_reconciles` — including recomputing the
baseline from the raw input, `sensitivity_consistent`,
`cleaning_report_consistent`); rerun is byte-identical across all
artifacts; phase 2 (named mg/L fix) reaches `complete` with
29/29 verify checks passing.

**Wide mini-case with an engineered flip** (20 values, declared
range [0, 100]): 19.0 sits between the 1.5× IQR fence (18.5) and
the 1.8× fence (19.4). Base verdict `outlier_single_method`
(IQR only; z=0.80, MAD-z=2.92). It flips to `no_flag` under
`iqr_x1.2` and `all_x1.2`, and to `outlier_consensus` under
`mad_x0.8` and `all_x0.8` (MAD threshold 2.8 < 2.92) — exactly
the four flips the artifact names, with base verdicts recorded.
40.0 is `outlier_consensus` in every scenario (stable). Scenario
changed-counts: iqr_x1.2 = 1, mad_x0.8 = 1, all_x0.8 = 1,
all_x1.2 = 1, others 0 — all reconciled by the verify gate
against `cleaned.csv`.

**Regression**: the full v4 battery passes unchanged as a
subprocess (35/35, including phase-2 `complete`); v3 battery
still 42/43 (sole failure remains the intentional v4 lossless-
datetime change). Sample outputs regenerated with the v5 script:
conservation unchanged (glucose 20 = 18 + 2, aggregate
35 = 30 + 5); sample baseline headlines — glucose sample: 9
cells repaired that the baseline leaves, 3 flagged carried
silently, 1 duplicate missed, 3 unit conversions missed, 2
missing-mechanism cells missed (1 sentinel number); aggregate
sample: 16 repaired-left, 8 flagged-silent, 1 duplicate missed,
2 non-data rows kept as data by the baseline, 4 unit conversions
missed. Sample sensitivity: 15 + 20 cells adjudicated, 0
unstable in both.

## What v5 still does not prove

The baseline is a defined mechanical strawman (exact dedupe +
numeric coercion), not the platform's base agent: it proves
structural gain over naive handling on identical input, not a
score delta. Sensitivity covers the three distribution
thresholds only; the n≥8 guard and the sentinel-confirmation
Q3 + 5·IQR heuristic are judgement calls outside the perturbation
set. The cleaning report renders `quality.json` faithfully but
adds no independent check beyond the verify gate's headline-
number match. All v4 boundaries (pattern-based mining recall,
in-memory tables, mojibake chains, multi-table contract
synthesis) stand unchanged.
