---
name: auditable-data-cleaning
description: Clean research datasets auditably — profile before touching anything, derive a field-level (or per-metric) rule table from the data dictionary and workorder, apply only declared rules (missing-value classification by mechanism without imputation, multi-test outlier adjudication, three-tier duplicate handling, reversible unit/format conversion, storage-fault repair), quarantine every removed row with a closed-set reason code under a conservation invariant (rows_in = rows_kept + rows_quarantined), and gate delivery on a mechanical verify pass. Use for CSV/TSV/table cleaning, published aggregate-table transcription repair, encoding or unit repair, duplicate removal, and data-quality reporting tasks.
---

# Auditable Data Cleaning — 科研数据清洗与处理

## Why this skill exists

Research data arrives dirty in specific, checkable ways: missing values
written as blanks, `-999`, or "未检测"; the same sample appearing three
times with different case and spacing; one column in mg/L and the next in
μg/mL; a value that is either a real high reading or a pipetting error.
The typical agent failure is not slowness — it is silent, unauditable
repair: fill missing cells with the column mean (conflating "not
measured" with "measured zero"), delete only byte-identical duplicates,
convert units without recording the factor, and write a quality report
whose numbers do not match the delivered table. Once the raw file is
overwritten, none of it can be checked or undone.

This skill makes cleaning a four-artifact discipline: a **rule table**
(every field's treatment decided from the dictionary before any data is
touched), a **cleaned copy** (the raw file is never modified), a
**quarantine file** (every removed row, with a closed-set reason code),
and a **change log** (every changed cell: row, column, before, after,
rule, reason). Two invariants bind them together: **conservation**
(`rows_in == rows_kept + rows_quarantined`, with per-step affected-row
counts) and a **mechanical verify gate** that recomputes the report's
numbers from the delivered files before the result may be called
complete.

## Runtime contract

- Inputs: `/input/case.json` (read `case_id` and every
  `output_contract` field — they define the required result shape) and
  `task.md`, plus the case materials they point to: data files, data
  dictionary, and any cleaning workorder. Read the actual files; never
  infer field meanings from column names alone when a dictionary exists.
- Work under `/app/work`. Copy inputs there first; originals under
  `/input` are read-only evidence.
- Deliver under `/app/output`, exactly these artifact kinds:
  - `result.json` — `case_id` plus **all** `output_contract` fields,
    honest `status` (`complete` / `partial` / `failed`), sources,
    uncertainty notes, and an `artifacts` object mapping artifact
    names to the file names below (verify checks every referenced
    file exists).
  - `cleaned.csv` — the cleaned table (UTF-8, with `qc_flag` column).
  - `quarantine.csv` — every row removed from the cleaned table:
    original values plus `row_id`, `reason_code` (closed set below),
    `rule_id`, `survivor_row_id` for duplicates.
  - `changes.json` — the per-cell change log.
  - `quality.json` — the data-quality report (conservation block,
    missing matrix, duplicate tiers, outlier adjudication).
  - `verify.json` — output of the verify gate (Command 9).
  - the rule table / rules config actually used, and, when a workorder
    exists, `workorder_checklist.json` (Command 3).
- **Save a provisional `result.json` early** (status `partial`, listing
  what is done and what remains), then improve it incrementally. A
  timed-out run must still leave an honest partial deliverable.
- Never fabricate values, counts, or software state. If a step cannot
  be performed, say so in `result.json` and in the report.
- When a workorder or dictionary gives per-metric units, valid ranges,
  or QC rules, those are authoritative: implement them exactly and cite
  them in the rule table. Do not substitute your own thresholds.
- **Do not impute missing or invalid source values, and do not infer
  population statistics from the table.** A missing cell stays missing
  (with a recorded mechanism). Distribution diagnostics (IQR, z-score,
  MAD) are flagging tests on the delivered values only; they never
  manufacture replacement values and never justify deletion by
  themselves.
- `status: complete` is permitted only after the verify gate passes
  (Command 9), or after every verify failure is named in `result.json`
  uncertainty notes with `status: partial`.

## Procedure — run these commands literally, in order

### Command 1 — Inventory and protect the raw data

1. List every input file. Record each file's SHA-256 and byte size;
   these go into the quality report.
2. Copy inputs to `/app/work`. Open originals read-only; write only
   under `/app/work` and `/app/output`.
3. Decode each data file as UTF-8-SIG; on failure retry GB18030
   (Chinese instrument exports). If both fail, record the file, the
   error, and the encodings tried; continue with the remaining files
   and mark the run `partial`. Never guess an encoding silently.
4. Write the provisional `result.json` now (status `partial`).

### Command 2 — Read the dictionary and workorder before the data

Extract, per field (or per metric in a long-format table): semantic
meaning, expected type, unit, valid range or allowed value set,
missing-value conventions, compound-cell conventions (mean ± SD,
count (%), ranges), and the primary key (sample ID, subject ID,
metric + group, timestamp) if one is declared. Extract every explicit
instruction from the workorder. Where the dictionary is silent on a
field, mark it `dictionary: silent` in the rule table — silence means
"profile and flag", not "invent a rule".

### Command 3 — Build the workorder checklist

Write `/app/output/workorder_checklist.json`: one entry per workorder
instruction — `{"instruction": "...", "rule_id": "...", "status":
"done|not_done|not_applicable", "evidence": "..."}`. Every instruction
must map to at least one rule in Command 5 or be marked `not_done`
with the reason. Update statuses as you execute; the checklist is
finalised in Command 10. If there is no workorder, record that fact
in `result.json` and skip this artifact.

### Command 4 — Profile; change nothing yet

Run:

```
python3 scripts/clean_data.py profile --in /app/work/<table>.csv \
  --out /app/work/profile.json
```

Record per column: type guess and kind mix (number / number+unit /
date / text / below-limit strings / mean±sd and count(%) compounds);
missing count **by mechanism** (not-measured / sentinel / blank /
NA-token are different facts); storage-fault suspect cells (full-width
characters, mojibake markers, unicode minus signs); distinct count
and, for categorical columns, the full value inventory; numeric
range, quartiles, IQR-fence outlier rows; unit suffixes and whether
more than one unit is in play; exact and normalised duplicate counts;
non-data-row candidates (repeated headers, blank rows). The profile
is evidence: every rule in Command 5 must point at a dictionary entry,
a workorder line, or a profile observation. A rule with no observed
defect and no dictionary basis does not get written.

### Command 5 — Write the rule table and encode it as JSON config

One row per field × defect class (per metric × defect class in
long-format tables — see "Long-format tables" below). Each rule
states: field, defect, detection criterion, action, basis. Apply the
five defect classes with the fixed decision matrices in this skill:

**5a. Missing values — classify by mechanism, then apply the matrix.**
Mechanisms: `not_measured` （未检测/缺测 — the assay was not run),
`below_limit` (`<0.1` — a censored measurement, not missing, not
zero), `sentinel` (`-999` and friends — a storage convention, never a
measurement), `blank`, `na_token` (`NA`/`N/A`/null), and
`non_numeric_token` (text such as `pending` in a numeric column).
A measured `0` is a true zero: keep it as 0. Disposition matrix
(mechanism × column missing proportion; proportion denominator =
data rows after non-data rows are removed):

| Mechanism | Any proportion | Proportion 5–20% | Proportion >20% | Proportion 100% |
|---|---|---|---|---|
| not_measured | → marker, mechanism logged | same + report assay-coverage note | same + column `analysis_ready: false` | keep column, flag; status partial for this column |
| below_limit | → marker + `below_detection_limit<limit>` flag (censored) | same | same + `analysis_ready: false` (censored share stated) | same |
| sentinel / blank / na_token | → marker, mechanism logged | same | same + `analysis_ready: false` | keep column, flag; status partial |
| non_numeric_token | → marker + `non_numeric` flag, original in log | same | same + `analysis_ready: false` | keep column, flag; status partial |

Row-level exceptions, only when declared: a missing value in a
declared key field quarantines the row (`missing_key_field`); a
column rule `missing_policy: drop_row` quarantines the row
(`missing_by_policy`). **No cell is ever filled with an estimated
value.** `analysis_ready: false` columns must be named in the quality
report and in the statistical-assumption notes (Command 10).

**5b. Outliers / invalid values — three tests, one adjudication
matrix.** Run all applicable tests on the cleaned numeric values:

- **Range test**: dictionary/workorder valid range. Fail = the value
  is invalid regardless of distribution.
- **IQR test**: outside `[Q1 − 1.5·IQR, Q3 + 1.5·IQR]`.
- **z test**: `|z| > 3.0` (sample mean/SD of the cleaned values).
- **MAD test**: modified z `|0.6745·(x − median)/MAD| > 3.5`.

Guards: with fewer than 8 numeric values, distribution tests report
`insufficient_n` and only the range test adjudicates. `SD = 0` or
`MAD = 0` makes that test `degenerate` — it abstains, it does not
vote. Adjudication (fixed; do not improvise):

| Range | Distribution flags (IQR/z/MAD) | Verdict code | Disposition |
|---|---|---|---|
| fail | any | `invalid_out_of_range` | flag + retain; quarantine only if a workorder rule orders it (`outlier_quarantined_by_workorder`) |
| pass / no range declared | ≥ 2 flag | `outlier_consensus` | flag + retain |
| pass / no range declared | exactly 1 flags | `outlier_single_method` | flag + retain; log names the flagging test |
| pass / no range declared | 0 flag | — | no flag |

Every flagged cell's log entry records all four verdicts and the
scores (fences, z, MAD-z), so a reviewer can see *why* the tests
agreed or disagreed. Deletion, capping, or winsorising requires a
stated criterion in the workorder or dictionary, quoted in the rule.

**5c. Duplicate records — three tiers on the declared key.**
Normalise key values for comparison (trim, collapse whitespace,
case-fold) so `s-013 ` and `S-013` collide. Compare non-key fields
on **cleaned** values (numeric tolerance: relative difference
≤ 1e-9; text case/whitespace-insensitive; dates as ISO), so a value
recorded once as `94 mg/dL` and once as `5.217 mmol/L` is recognised
as the same measurement.

| Tier | Criterion | Disposition |
|---|---|---|
| T1 `dup_exact` | key equal and all raw fields equal | quarantine extras; survivor per keep rule |
| T2 `dup_near` | key equal after normalisation; all measured fields equal after cleaning (incl. unit conversion) | quarantine extras; survivor = most complete (fewest missing cells, then fewest flags, then earliest row); rationale logged |
| T3 `key_conflict` | key equal; ≥1 measured field differs | **keep all rows**, flag `key_conflict`, report lists differing fields with both values; never auto-drop |

If no key is declared, only whole-row exact dedupe (T1) is permitted;
T2/T3 are reported as not assessed. Aggregate total/subtotal rows
（合计/Total) are excluded from dedupe and from outlier statistics,
kept in place, and flagged `aggregate_total_row`.

**5d. Format, unit, and storage-fault conversion.** Execute in this
order:

1. **Storage repair first.** Apply the declared character map
   (built-ins: full-width → half-width, U+2212/en/em-dash → `-`,
   NBSP/ZWSP/BOM removal, µ → μ; config `char_map` may extend).
   Log every repaired cell (`storage:char_map`). Cells still
   containing mojibake markers (`Â`, `Î`, `�`, …) after repair are
   flagged `encoding_suspect`, retained, and reported — a repair you
   cannot verify against the dictionary's vocabulary is not accepted
   silently.
2. **Non-data rows.** Repeated header rows, blank rows, and footnote
   rows (label starts with 注/Note/* and ≤2 non-empty cells) go to
   quarantine as `non_data_row`. They are never silently deleted and
   never counted as data.
3. **Compound cells** (aggregate tables): `mean ± sd` splits into
   value + `<col>_sd`; `count (pct%)` splits into count +
   `<col>_pct`; footnote markers glued to numbers (`12.3*`) are
   stripped with the marker preserved in the log. Range cells
   (`22.1-24.3`) are retained verbatim and flagged `range_value` —
   splitting a range is a modelling choice, not a repair. Splitting
   happens only where the config declares the compound kind.
4. **Units.** Convert via a declared factor map to the dictionary's
   target unit; handle all three storage patterns — unit embedded in
   the cell (`6.1 mmol/L`), unit in a sibling column, whole-column
   unit declared in the dictionary. Update a sibling unit column
   when its value is converted, logging the original unit. Unknown
   units: keep the numeric part, flag `unknown_unit`, never guess a
   factor. Conversions are exact multiplications recorded with their
   factor; numbers are written at 10 significant digits so binary
   float tails never appear in the deliverable.
5. **Dates** → ISO `YYYY-MM-DD` using only declared input formats; a
   date matching no declared format is retained verbatim and flagged
   `unparseable_date`, never guessed.
6. **Categories and text.** Map variants only through an explicit
   `category_map` justified by the dictionary's allowed set
   (`Contrlo` → `Control`). A value outside the allowed set and
   absent from the map is retained verbatim and flagged
   `unknown_category`. Trim whitespace and log it; do not otherwise
   rewrite text.

**5e. Statistical-assumption notes.** Record for downstream users:
which columns are analysis-ready; which carry censoring flags
(below-limit values must not enter means as 0 or as the limit);
which rows carry adjudicated outlier or key-conflict flags; any
chart-relevant facts (e.g. a column's distribution is bimodal because
two units were merged — state it, don't smooth it over). Cleaning
does not perform modelling or hypothesis tests; it documents what
downstream analysis may assume.

### Command 6 — Apply the rules mechanically

Encode the rule table as JSON config (see Configuration) and run:

```
python3 scripts/clean_data.py clean --in /app/work/<table>.csv \
  --rules /app/work/rules.json \
  --out /app/output/cleaned.csv \
  --quarantine /app/output/quarantine.csv \
  --log /app/output/changes.json \
  --report /app/output/quality.json
```

Requirements on any implementation: deterministic (same input + same
config → byte-identical outputs; no randomness, no timestamps inside
data); raw input opened read-only with its SHA-256 recorded in every
output; row IDs are 1-based file lines including the header, so a
reviewer can open the raw file and land on the exact row; every
removed row lands in `quarantine.csv` with a reason code from the
closed set:

`dup_exact` · `dup_near` · `missing_key_field` · `missing_by_policy`
· `non_data_row` · `outlier_quarantined_by_workorder` ·
`unparseable_row`

### Command 7 — Check conservation before anything else

Read the `conservation` block of `quality.json` and confirm
`equation_holds: true` (`rows_in == rows_kept + rows_quarantined`),
`quarantine_by_reason` sums to `rows_quarantined`, and the per-step
`steps` table accounts for every pipeline stage (storage repair,
missing normalisation, compound split, unit conversion, date
conversion, category mapping, dedupe, outlier flagging, quarantine)
with rows-affected and cells-affected counts. If the equation does
not hold, the run has a bug: fix the pipeline, never adjust the
numbers by hand.

### Command 8 — Reconcile the report against the table

Independently recompute the headline numbers **from the delivered
files** and compare with `quality.json`: cleaned row count,
quarantine row count, missing cells per column (remembering censored
below-limit cells are empty in the table but counted separately in
the report — state the reconciliation), flagged rows, distinct
categories. Any mismatch is a defect in the deliverable: fix the
generation, not the numbers. Then re-run Command 6 and diff —
outputs must be byte-identical — and confirm the raw input hash is
unchanged.

### Command 9 — Run the verify gate

```
python3 scripts/clean_data.py verify --case /input/case.json \
  --result /app/output/result.json \
  --cleaned /app/output/cleaned.csv \
  --quarantine /app/output/quarantine.csv \
  --log /app/output/changes.json \
  --report /app/output/quality.json \
  --out /app/output/verify.json
```

The gate checks, mechanically: `result.json` parses, carries
`case_id` matching the case and **every** `output_contract` field;
`status` is declared; every artifact referenced in `result.json`
exists; conservation recomputed from the delivered files holds;
every quarantine row carries a valid reason code and a change-log
entry; `qc_flag` column present; raw input hash unchanged. Exit
code 1 means at least one check failed: fix the deliverable and
re-run. Only a passing gate (or failures explicitly named with
`status: partial`) permits delivery.

### Command 10 — Finalise the deliverables

Write the final `result.json` (all contract fields; `artifacts`
naming `cleaned.csv`, `quarantine.csv`, `changes.json`,
`quality.json`, `verify.json`, the rules config, and
`workorder_checklist.json` when present). Finalise the workorder
checklist statuses. The quality report must contain: input identity
(file, hash, encoding, rows/columns), the conservation block,
per-field defect counts before/after, the missing-mechanism matrix
with proportion bands and `analysis_ready` verdicts, duplicate-tier
counts, outlier adjudication results with per-cell verdicts, actions
taken with rule IDs, impact scope (rows quarantined by reason,
cells changed), the retained-with-flag inventory, statistical-
assumption notes, and explicit statements of what was **not** done
(no imputation, no outlier deletion) and what needs human judgement.
Uncertainty is stated, not smoothed: e.g. "2 values flagged
`outlier_consensus` (IQR+MAD); retained pending domain review."

## Long-format tables (per-metric rules)

Published aggregate tables are often long-format: a metric column, a
group column, a value column, a unit column. Declare
`long_format: {metric_column, value_column, unit_column}` and a
`metrics` map giving each metric its own `target_unit`, `unit_map`,
`valid_range`, and `compound` kind. Rules then resolve per row by
metric name; outlier adjudication runs per metric group. A metric
absent from the map is flagged `unknown_metric`, its value retained
verbatim — never borrow another metric's range or factor. The
declared key is typically `[metric_column, group_column]`.

## Defect taxonomy (what to look for)

| Class | Signatures | Default action |
|---|---|---|
| Storage fault | full-width digits `１２.５`, U+2212 minus, NBSP, mojibake `Î¼g/mL` | char-map repair + log; unverifiable → `encoding_suspect` flag |
| Sentinel missing | `-999`, `-9999`, `9999` | → marker, mechanism `sentinel` |
| NA-token missing | `NA`, `N/A`, null, blank | → marker, mechanism `na_token`/`blank` |
| Not measured | `未检测`, `缺测` | → marker, mechanism `not_measured` |
| Censored value | `<0.1`, `≤LOD`, `未检出` | → marker + `below_detection_limit` flag with limit |
| Compound cell | `6.1 ± 0.8`, `23 (57.5%)`, `12.3*` | split per declared kind; marker stripped + logged |
| Range value | `22.1-24.3` | retain verbatim + `range_value` flag |
| Embedded unit | `6.1 mmol/L`, `12.3mg/L` | split, convert via factor map, log |
| Mixed units | same column mg/L + μg/mL; unit column disagrees | convert to target unit, log factor |
| Unknown unit / metric | unit or metric not in declared maps | keep number, flag, human review |
| Invalid value | beyond dictionary valid range | `invalid_out_of_range` flag + retain |
| Distribution outlier | IQR / z / MAD flags per adjudication matrix | `outlier_consensus` or `outlier_single_method` flag + retain |
| Exact duplicate | whole row repeats | T1 quarantine `dup_exact` |
| Near duplicate | `s-013 ` vs `S-013`; 94 mg/dL vs 5.217 mmol/L | T2 quarantine `dup_near`, survivor logged |
| Key conflict | same key, different measurements | T3 keep all + `key_conflict` flag + report |
| Non-data row | repeated header, footnote row, blank row | quarantine `non_data_row` |
| Total row | 合计 / Total / subtotal | keep + `aggregate_total_row` flag; excluded from dedupe/stats |
| Category typo | `Contrlo`, full-width variants | explicit map only; else `unknown_category` flag |
| Date format drift | `12/02/2026`, `2026年12月2日` | ISO via declared formats; else `unparseable_date` flag |
| Non-numeric in numeric column | `pending`, `—` in a measurement column | → marker + `non_numeric` flag, original in log |
| Scientific notation / separators | `1.05e1`, `1,234.5` | parse, normalise format, log as format-only |

## Decision rules

- **Dictionary/workorder beats profile.** If the dictionary declares a
  valid range, it governs even when the data's IQR disagrees.
- **Flag beats delete; quarantine beats silent delete.** Removal
  requires a quoted criterion and a closed-set reason code.
- **Explicit map beats fuzzy match.** Category, unit, and character
  repairs happen only through declared mappings.
- **Classify missing before touching it.** The six mechanisms are
  never collapsed into one treatment, and none of them is ever
  imputed.
- **Adjudication is fixed.** Outlier verdicts come from the matrix in
  5b, with all test verdicts recorded — including when tests
  disagree.
- **A rule needs evidence.** Every rule cites a dictionary entry, a
  workorder line, or a profile observation. No evidence → no rule;
  flag and report instead.
- **Conservation is non-negotiable.** Every input row is in the
  cleaned table or in quarantine with a reason code; the equation
  is checked before delivery (Commands 7 and 9).
- **Report numbers are computed, never narrated.** If a number
  appears in the report, it was counted from the delivered files.
- **Partial honesty beats complete theatre.** An undecodable file, an
  all-missing column, or an unresolvable key conflict produces a
  `partial` status with the gap named — not a fabricated completion.

## Failure handling

- **Empty table / header only** → deliver profile + report stating
  zero data rows; status `partial` with the reason.
- **All-missing column** → keep the column (downstream schema may
  require it), report 100% missing by mechanism, `analysis_ready:
  false`; do not drop the column silently.
- **Undecodable file** → record file, error, encodings tried;
  continue other files; status `partial`.
- **Mojibake that decodes** → repair only via the declared char map;
  cells still suspect after repair stay flagged `encoding_suspect`.
- **Unit not in map / metric not in map / unit column missing** →
  numeric part retained, `unknown_unit` / `unknown_metric` flag;
  values excluded from "analysis-ready" claims.
- **Key conflict** (same key, different values) → retain all, flag,
  list in report under "needs human judgement".
- **Missing key field** → quarantine `missing_key_field` (config may
  downgrade to flag-only; the choice is recorded in the rule table).
- **No dictionary and no workorder** → profile-driven rules only,
  each labelled `basis: profile`; widen flagging, narrow repairing;
  state the limitation prominently.
- **Verify gate failure** → fix the deliverable and re-run; never
  edit `verify.json` or the report numbers by hand.
- **Script failure mid-run** → the provisional `result.json` from
  Command 1 already exists; update it with the failure point and
  whatever artifacts were completed. Never overwrite the raw input
  while recovering.

## Configuration

Rules are externalised as JSON. Wide-format example
(`samples/rules.glucose.json`):

```json
{
  "rules_version": "case-2.0",
  "missing_marker": "",
  "date_formats": ["%Y-%m-%d", "%Y/%m/%d", "%m/%d/%Y"],
  "dedupe": {"key": ["sample_id", "collected_on"],
             "keep": "most_complete", "drop_missing_key": true},
  "columns": {
    "glucose": {
      "type": "number", "target_unit": "mmol/L",
      "unit_map": {"mg/dL": 0.0555, "mmol/L": 1.0},
      "unit_column": "unit_note",
      "valid_range": [1.0, 30.0],
      "missing_tokens": ["", "-999", "NA", "未检测"],
      "missing_policy": "flag"
    },
    "group": {"type": "category",
              "allowed_values": ["Control", "Treatment"],
              "category_map": {"Contrlo": "Control"}},
    "collected_on": {"type": "date"}
  }
}
```

Long-format example (`samples/rules.aggregate.json`): add
`"long_format": {"metric_column": "metric", "value_column": "value",
"unit_column": "unit"}` and a `"metrics"` map with per-metric
`target_unit` / `unit_map` / `valid_range` / `compound`
(`"mean_sd"` or `"count_pct"`). Optional keys: `char_map` (extra
storage repairs), `non_data_rows.footnote_prefixes`,
`total_row_labels`, per-column `outlier_flag: false` (e.g. an `n`
column), per-column `source_unit` (whole-column declared unit).
Bump `rules_version` on every rule change; the version is stamped
into the change log and quality report so a re-run is attributable.

## Hard rules

- The raw input file is never modified, renamed, or overwritten.
- No silent fixes: every changed cell and quarantined row has a log
  entry naming its rule; every quarantined row carries a closed-set
  reason code.
- No imputation of missing/invalid source values; no population
  statistics inferred from the table. Distribution tests flag only.
- No outlier deletion without a stated, quoted criterion; outlier
  verdicts follow the fixed adjudication matrix with all test
  verdicts recorded.
- No fuzzy category, unit, or character guessing; declared maps only.
- Below-detection-limit is not zero and not ordinary missing.
- Key conflicts are never auto-resolved by dropping a row.
- Conservation (`rows_in == rows_kept + rows_quarantined`) and the
  verify gate must pass before `status: complete`.
- Deterministic re-runs: identical input + config → identical output.

## Bundled resources

- `scripts/clean_data.py` — stdlib-only profiler + rule applier +
  verifier (`profile`, `clean`, `verify` modes; see its docstring).
- `samples/dirty_glucose.csv` + `samples/rules.glucose.json` —
  synthetic wide-format dirty sample (missing sentinels, below-limit
  value, mixed units, T1/T2 duplicates, adjudicated outliers, a
  typo'd category, mixed date formats).
- `samples/aggregate_table.csv` + `samples/rules.aggregate.json` —
  synthetic long-format published-aggregate-table sample (storage
  faults, compound cells, per-metric rules, T1/T2/T3 duplicates,
  non-data rows, a total row, all missing mechanisms).
- `samples/profile.json`, `samples/cleaned_*.csv`,
  `samples/quarantine_*.csv`, `samples/changes*.json`,
  `samples/quality*.json` — real outputs of running the script on
  the samples (reproducible; see `self-test.md`).
- `self-test.md` — sample runs with conservation equations,
  adjudication outcomes, and verify-gate results (v1 record retained,
  v2 appended).
