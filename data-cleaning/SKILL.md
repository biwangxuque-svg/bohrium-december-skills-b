---
name: auditable-data-cleaning
description: "Clean research datasets auditably in one command — run-case discovers the case materials under /input, mines the data dictionary and cleaning workorder into evidence-backed per-field/per-metric rules (target units, conversion factors, valid ranges, compound kinds, dedupe key, category sets, sentinel declarations, each with a file:line citation), then cleans mechanically: storage/encoding repair with sequence-level mojibake detection, missing-mechanism classification without imputation, sentinel confirmation (a legitimate 999 inside its declared range stays a measurement), compound-cell splitting that never destroys an undeclared ± value, precision-tolerant three-tier dedupe, range/IQR/z/MAD outlier adjudication on correctly-scaled values only, closed-set quarantine under a conservation invariant, a before/after impact comparison with a per-disposition impact table, a manual-review list naming every retained judgement item with decision options, gain evidence from a mechanical naive-baseline comparison on the same input, threshold-sensitivity analysis naming every adjudication verdict that flips under ±20% threshold perturbation, a human-readable cleaning report rendered from the verified numbers, and a verify gate that recomputes the report from the delivered files (including change-log chain continuity). Use for CSV/TSV/table cleaning, published aggregate-table transcription repair, encoding or unit repair, duplicate removal, and data-quality reporting tasks."
---

# Auditable Data Cleaning — 科研数据清洗与处理

## Main path — 3 steps, one command first

The platform installs this skill at `/skills/weekly-skill`. Every
command below uses that absolute path; never a shell variable and
never a bare relative path (your working directory is `/app/work`).

### Step 1 — Run the whole case (one command)

```
python3 /skills/weekly-skill/scripts/clean_data.py run-case --input-dir /input --outdir /app/output --workdir /app/work
```

This discovers the case materials under `/input` (`case.json`,
`task.md`, data tables, data dictionary, cleaning workorder), mines
the dictionary and workorder into evidence-backed rules (each mined
factor/range/key carries a `{file, line, quote}` citation in
`rules.json._evidence`), cleans every table, computes the
naive-baseline gain comparison and the adjudication threshold
sensitivity, renders `cleaning_report.md` from the verified
numbers, fills every `output_contract` field it honestly can
(Chinese field names included), runs the verify gate, and writes
`/app/output/review_checklist.md` naming every remaining item. Read
the printed summary line and the checklist. **Do not hand-transcribe
dictionary values or workorder lines** — mining reads the files
directly; transcription is where rules get lost.

### Step 2 — Resolve what the checklist names

Open `/app/output/review_checklist.md`. Each `MISSING (blocking)`
item names its exact fix, typically: add one dictionary value the
miner could not extract to the rules file under `/app/work` (the
path is printed in the checklist), set `_scaffold.confirmed` to
`true`, and re-run Step 1 with `--rules /app/work/<table>.rules.json`.
`ADVISORY` items (e.g. no valid range declared anywhere) do not block
completion but should be checked against the dictionary once.
`MANUAL REVIEW` items are retained data needing human judgement —
they are listed with decision options in `manual_review.json`; do
not delete them to make the report look clean.

Workorder lines the checklist cannot map stay
`needs_agent_mapping` in `workorder_checklist.json`: map each to the
rule and artifact that satisfy it, or mark it `not_done` with the
reason. A workorder line ordering imputation is marked
`conflict_organizer_rule` automatically — the organizer forbids
imputing missing/invalid source values, and that rule wins.

### Step 3 — Confirm completion

`status: complete` in `/app/output/result.json` requires: verify
gate PASS, no unfilled contract fields, no blocking rule needs, no
unmapped workorder lines. Anything else is an honest `partial` with
the gaps named in the checklist — deliver that rather than an empty
shell or a fabricated completion. Never edit `verify.json` or report
numbers by hand; fix the rules and re-run.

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
  dictionary, and any cleaning workorder.
- Work under `/app/work`. Copy inputs there first; originals under
  `/input` are read-only evidence.
- Deliver under `/app/output`, exactly these artifact kinds (the auto
  pipeline writes all of them):
  - `result.json` — `case_id` plus **all** `output_contract` fields,
    honest `status` (`complete` / `partial` / `failed`), sources,
    uncertainty notes, `unfilled_contract_fields`, and an `artifacts`
    object mapping artifact names to the file names below (verify
    checks every referenced file exists).
  - `cleaned.csv` — the cleaned table (UTF-8, with `qc_flag` column).
  - `quarantine.csv` — every row removed from the cleaned table:
    original values plus `row_id`, `reason_code` (closed set below),
    `rule_id`, `survivor_row_id` for duplicates.
  - `changes.json` — the per-cell change log.
  - `quality.json` — the data-quality report (conservation block,
    fault-class summary, missing matrix, duplicate tiers, outlier
    adjudication, before/after `impact` comparison including a
    per-disposition impact table and per-column missing rates,
    downstream assumption/chart notes, plus the
    `baseline_comparison` and `threshold_sensitivity` evidence
    blocks). `defects_after` is recomputed from the delivered rows
    only, so it describes the table you ship.
  - `cleaning_report.md` — the human-readable data-quality report
    rendered from `quality.json` (field-level issue list,
    disposition actions and impact, adjudication thresholds and
    their sensitivity, baseline gain evidence, manual-review
    summary, method and limits). Every number in it is read from
    the verified artifacts; it adds no number of its own.
  - `baseline_comparison.json` — fair-control gain evidence: a
    mechanical naive cleaner (drop blank rows, drop exact whole-row
    duplicates, coerce plain numbers, blank/NA → empty, everything
    else verbatim; no dictionary access) replayed on the same
    input file under the same row identity, diffed cell by cell
    against the pipeline (faults repaired vs left, flagged values
    carried silently, duplicates and non-data rows missed,
    sentinel numbers treated as measurements, per-group numeric
    contamination of naive column statistics).
  - `threshold_sensitivity.json` — the adjudication matrix re-run
    under ±20% perturbations of the three distribution thresholds
    (IQR multiplier, z, MAD-z; the dictionary range is a declared
    bound and is never perturbed), naming every cell whose verdict
    flips, with the threshold rationale stated.
  - `manual_review.json` — every retained cell/row needing human
    judgement (key conflicts, unknown units/metrics, encoding
    suspects, out-of-range and outlier flags, undeclared compound
    kinds, retained sentinel candidates, …), each with the original
    value, the evidence, concrete decision options, and the impact
    of each option.
  - `review_checklist.md` — remaining blocking/advisory/manual
    items with their exact fixes (written by `run-case`).
  - `verify.json` — output of the verify gate.
  - `rules.json` — the rule table actually used; `profile.json` — the
    pre-cleaning profile; `run_manifest.json` — reproducibility record
    (script/input hashes, rules version); `workorder_checklist.json`
    when a workorder exists; `cross_table_keys.json` for multi-table
    cases (key-overlap report; cleaning never merges tables).
- **Do not impute missing or invalid source values, and do not infer
  population statistics from the table.** A missing cell stays missing
  (with a recorded mechanism). Distribution diagnostics (IQR, z-score,
  MAD) are flagging tests on the delivered values only; they never
  manufacture replacement values and never justify deletion by
  themselves. Descriptive summaries in `downstream_notes` describe the
  delivered table only and carry no inferential claim.
- When a workorder or dictionary gives per-metric units, valid ranges,
  or QC rules, those are authoritative: implement them exactly and cite
  them in the rule table.

## Reference — decision matrices (the auto pipeline applies these)

### Missing values — classify by mechanism, then apply the matrix

Mechanisms: `not_measured` （未检测/缺测 — the assay was not run),
`below_limit` (`<0.1`, `≤LOD`, `未检出` — a censored measurement, not
missing, not zero), `sentinel` (`-999`, `-99999` and friends — a
storage convention, never a measurement), `blank`, `na_token`
(`NA`/`N/A`/null), and `non_numeric_token` (text such as `pending` in
a numeric column). `ND` counts as censored only when the dictionary
declares it (`"nd_means_censored": true`); otherwise it is an NA token.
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
value.** `analysis_ready: false` columns are named in the quality
report and in the downstream assumption notes.

### Outliers / invalid values — tests and adjudication matrix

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

Every flagged cell's log entry records all verdicts and the scores
(fences, z, MAD-z), so a reviewer can see *why* the tests agreed or
disagreed. Deletion, capping, or winsorising requires a stated
criterion in the workorder or dictionary, quoted in the rule.

Threshold rationale: IQR 1.5× (Tukey), |z| > 3.0, and MAD modified
z > 3.5 (Iglewicz–Hoaglin) are the conventional defaults, declared
here rather than tuned per case; the dictionary range is a declared
physical bound and overrides them. Because any fixed threshold is
partly conventional, the pipeline also reports how many verdicts
are threshold artefacts: `threshold_sensitivity.json` re-runs the
matrix at ±20% on each distribution threshold and names every cell
whose verdict flips (e.g. `outlier_single_method` → no flag, or →
`outlier_consensus`). Unstable cells are judgement-sensitive by
construction and are cross-referenced in `manual_review.json`;
stable verdicts (including every range verdict, which is never
perturbed) need no threshold defence.

### Duplicate records — three tiers on the declared key

Normalise key values for comparison (trim, collapse whitespace,
case-fold) so `s-013 ` and `S-013` collide. Compare non-key fields on
**cleaned** values with a **precision-based numeric tolerance**:
half a unit of the coarsest recorded decimal place (plus a 1e-9
relative guard), so a value recorded once as `95 mg/dL` (= 5.2725
mmol/L) and once as the rounded `5.273 mmol/L` is recognised as the
same measurement, while genuinely different values still conflict.
Text compares case/whitespace-insensitively; dates compare as ISO
(including time-of-day — see below).

| Tier | Criterion | Disposition |
|---|---|---|
| T1 `dup_exact` | key equal and all raw fields equal | quarantine extras; survivor per keep rule |
| T2 `dup_near` | key equal after normalisation; all measured fields equal after cleaning (incl. unit conversion) | quarantine extras; survivor = most complete (fewest missing cells, then fewest flags, then earliest row); rationale logged |
| T3 `key_conflict` | key equal; ≥1 measured field differs | **keep all rows**, flag `key_conflict`, report lists differing fields with both values; never auto-drop |

If no key is declared, only whole-row exact dedupe (T1) is permitted;
T2/T3 are reported as not assessed. Aggregate total/subtotal rows
（合计/Total) are excluded from dedupe and from outlier statistics,
kept in place, and flagged `aggregate_total_row`. Across tables, key
overlap is reported (`cross_table_keys.json`) but tables are never
merged and cross-table conflicts are never auto-resolved.

### Format, unit, and storage-fault conversion (execution order)

1. **Encoding/storage repair first.** (a) Mojibake reverse-repair:
   try deterministic re-encode/decode chains (latin-1/cp1252/gb18030
   → UTF-8); accept a repair only when it decodes cleanly, eliminates
   every mojibake marker, and introduces no replacement characters
   (`Î¼g/mL` → `μg/mL`). (b) Declared character map (built-ins:
   full-width → half-width, U+2212/en/em-dash → `-`, NBSP/ZWSP/BOM
   removal, µ → μ; config `char_map` may extend). Every repaired cell
   is logged. Cells still containing mojibake markers after repair
   are flagged `encoding_suspect`, retained, and reported — a repair
   that cannot be verified is not accepted silently.
2. **Non-data rows.** Repeated header rows, blank rows, and footnote
   rows (label starts with 注/Note/* and ≤2 non-empty cells) go to
   quarantine as `non_data_row`. They are never silently deleted and
   never counted as data.
3. **Numeric storage formats.** Decimal comma (`12,5` → 12.5; a comma
   followed by exactly 3 digits is a thousands separator, `1,234` →
   1234), thousands/underscore/space separators, and scientific
   notation are normalised with the format quirk named in the log;
   the value never changes.
4. **Compound cells** (aggregate tables) are split by pattern, and
   a compound value is never destroyed to missing: `mean ± x` splits
   into value + `<col>_sd` / `<col>_se` when the dictionary declares
   the kind; when the kind is undeclared it splits into value +
   `<col>_dispersion` flagged `compound_kind_unconfirmed` (SD vs SE
   is a human decision, named in `manual_review.json`).
   `count (pct%)` and `median (Q1-Q3)` patterns are self-identifying
   and split into value + `<col>_pct` / `<col>_q1` + `<col>_q3`
   (the log notes when the kind was inferred from the pattern rather
   than declared). Footnote markers glued to numbers (`12.3*`) are
   stripped with the marker preserved in the log. Range cells
   (`22.1-24.3`) are retained verbatim and flagged `range_value` —
   splitting a range is a modelling choice, not a repair.
5. **Units.** Unit spellings are canonicalised deterministically
   before lookup (µ/ug/mcg/umol → μ-forms, `g·L⁻¹` → `g/L`, known
   numerator/denominator case) and every canonicalisation is logged;
   conversion then uses the declared factor map to the dictionary's
   target unit across all three storage patterns — unit embedded in
   the cell (`6.1 mmol/L`), unit in a sibling column, whole-column
   unit declared in the dictionary. A sibling unit column is updated
   when its value is converted, logging the original unit. Unknown
   units: keep the numeric part, flag `unknown_unit`, never guess a
   factor. Conversions are exact multiplications recorded with their
   factor; numbers are written at 10 significant digits so binary
   float tails never appear in the deliverable.
6. **Dates** → ISO using only declared input formats. Datetime
   strings keep their time-of-day losslessly
   (`2026/12/2 08:30` → `2026-12-02T08:30:00`); truncating to a
   date would merge distinct same-day measurements in dedupe.
   Date-only values at midnight stay `YYYY-MM-DD`. A date matching
   no declared format is retained verbatim and flagged
   `unparseable_date`, never guessed.
7. **Categories and text.** Map variants only through an explicit
   `category_map` justified by the dictionary's allowed set
   (`Contrlo` → `Control`). A value outside the allowed set and
   absent from the map is retained verbatim and flagged
   `unknown_category`. Trim whitespace and log it; do not otherwise
   rewrite text.

Quarantine reason codes are a closed set:
`dup_exact` · `dup_near` · `missing_key_field` · `missing_by_policy`
· `non_data_row` · `outlier_quarantined_by_workorder` ·
`unparseable_row`. Row IDs are 1-based file lines including the
header, so a reviewer can open the raw file and land on the exact row.

### Downstream assumption and chart notes

`quality.json` carries structured `downstream_notes` per column (or
per metric group): delivered-value descriptives (n, mean, median, SD,
quartiles, skew/bimodality hints — descriptive only), censored and
flagged counts, `analysis_ready` verdicts, a chart recommendation
with rationale (histogram/box for continuous, censoring-aware strip
plots when below-limit values exist, point-interval plots for
aggregate means with SD/SE, bars for categories, lines for dates),
and statistical-assumption notes (normality not verified by cleaning;
censored values must not enter means as 0 or as the limit; retained
outliers need sensitivity reporting; key conflicts need a domain
resolution before analysis). Cleaning does not perform modelling or
hypothesis tests; it documents what downstream analysis may assume.

### Before/after impact and the manual-review list

`quality.json.impact` compares the input table with the delivered
table per column (or per metric): distribution summaries (n,
median, quartiles, min/max) before and after, and missing counts
before and after. The before-side is computed after storage repair
but before unit conversion and is labelled unit-naive; the
after-side is the delivered table. It is a descriptive comparison
of what cleaning changed — never a population inference.

`manual_review.json` (mirrored in `quality.json.manual_review`)
lists every retained item that cleaning cannot decide alone: row,
column, delivered value, original value, issue, the change-log
evidence, decision options (e.g. supply the missing factor and
re-run; retain flagged and exclude from analysis; quarantine the
row), and the impact of quarantining. The verify gate checks the
list is complete against the delivered `qc_flag` column — a flagged
cell missing from the list fails the gate.

`quality.json.impact.by_disposition` quantifies each disposition
class's footprint (fault class → cells changed, rows affected,
example row_ids), and each `impact.per_column` entry carries
missing counts **and rates** before/after plus the delivered
outlier/invalid flag count, so the effect of every disposition
type is a number, not an adjective.

### Gain evidence and the cleaning report

Gain claims need a fair control, not prose. `baseline_comparison`
replays a mechanical naive cleaner on the **same input file**
(same SHA-256, same 1-based row identity): drop blank rows, drop
exact whole-row duplicates, coerce plain numbers (thousands
separators removed), blank/NA tokens → empty, everything else
verbatim — no dictionary, no unit conversion, no sentinel,
compound, date, or category handling, no outlier adjudication.
The diff is reported per fault class with a verify-checked
accounting identity (every log entry is accounted as same-value,
left-faulty, row-removed-by-pipeline, or baseline-dropped), plus
headline counts (cells repaired that the baseline leaves faulty,
flagged values the baseline carries silently, duplicates and
non-data rows the baseline misses, sentinel numbers it treats as
measurements, missing-mechanism cells it cannot distinguish) and
per-group numeric contamination (the median a naive column
statistic would report vs the delivered median, with the count of
cells the baseline cannot even parse as numbers). The comparison
is structural evidence on identical input; it does not claim any
external agent's score.

`cleaning_report.md` renders the same verified numbers as a
readable report — field-level issue list (missing by mechanism,
flag counts, before/after n and median), disposition actions and
impact, adjudication thresholds with their sensitivity results,
the baseline gain evidence, the manual-review summary, and method
limits. It is generated from `quality.json` after cleaning and
before the verify gate, and the gate checks that its headline
numbers match the artifacts.

## Long-format tables (per-metric rules)

Published aggregate tables are often long-format: a metric column, a
group column, a value column, a unit column. Declare
`long_format: {metric_column, value_column, unit_column}` and a
`metrics` map giving each metric its own `target_unit`, `unit_map`,
`valid_range`, and `compound` kind. Rules then resolve per row by
metric name; outlier adjudication runs per metric group. A metric
absent from the map is flagged `unknown_metric`, its value retained
verbatim — never borrow another metric's range or factor. The
declared key is typically `[metric_column, group_column]`. The
scaffold detects this shape automatically and pre-fills the metrics
map with observed units/compounds for dictionary confirmation.

## Defect taxonomy (what to look for)

| Class | Signatures | Default action |
|---|---|---|
| Mojibake (reversible) | `Î¼g/mL`, `Âµ`, UTF-8 read as Latin-1/GBK | reverse-repair if clean decode + markers gone; log chain |
| Storage fault | full-width digits `１２.５`, U+2212 minus, NBSP, mojibake residue | char-map repair + log; unverifiable → `encoding_suspect` flag |
| Sentinel missing | `-999`, `-9999`, `-99999`, `9999` | confirm first (below), then → marker, mechanism `sentinel` |
| Sentinel candidate (legitimate) | `999` platelet count inside its declared range | retained as a measurement + `sentinel_candidate_retained` flag; basis logged |

**Sentinel confirmation.** Positive 999-style tokens are legitimate
measurements in some columns (counts, platelets, sample sizes), so a
sentinel-looking token is confirmed before it is treated as missing:
dictionary-declared tokens confirm; a value inside the declared
valid range is a measurement; negative tokens confirm unless the
range includes them; an undeclared positive token confirms only when
it lies beyond the declared range or beyond Q3 + 5·IQR. A retained
candidate is flagged `sentinel_candidate_retained` with the basis
in the log, and named in `manual_review.json`.
| NA-token missing | `NA`, `N/A`, null, blank | → marker, mechanism `na_token`/`blank` |
| Not measured | `未检测`, `缺测` | → marker, mechanism `not_measured` |
| Censored value | `<0.1`, `≤LOD`, `未检出` | → marker + `below_detection_limit` flag with limit |
| Compound cell | `6.1 ± 0.8`, `23 (57.5%)`, `23.4 (21.0-26.5)`, `12.3*` | split per declared kind; marker stripped + logged |
| Range value | `22.1-24.3` | retain verbatim + `range_value` flag |
| Embedded unit | `6.1 mmol/L`, `12.3mg/L` | split, canonicalise, convert via factor map, log |
| Unit spelling variant | `ug/mL`, `umol/L`, `g·L⁻¹`, `MG/L` | canonicalise spelling, log; then convert |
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
| Date format drift | `12/02/2026`, `2026年12月2日`, `2026/12/2 08:30` | ISO via declared formats; else `unparseable_date` flag |
| Non-numeric in numeric column | `pending`, `—` in a measurement column | → marker + `non_numeric` flag, original in log |
| Numeric storage format | `1.05e1`, `1,234.5`, `12,5`, `1_234` | parse, normalise format, log quirk name |

## Decision rules

- **Dictionary/workorder beats profile.** If the dictionary declares a
  valid range, it governs even when the data's IQR disagrees. The
  scaffold never invents factors or ranges; unconfirmed scaffold
  output stays `partial`.
- **Flag beats delete; quarantine beats silent delete.** Removal
  requires a quoted criterion and a closed-set reason code.
- **Explicit map beats fuzzy match.** Category, unit, and character
  repairs happen only through declared mappings — except reversible
  encoding repair, which is accepted only on a clean decode with all
  mojibake markers eliminated.
- **Classify missing before touching it.** The six mechanisms are
  never collapsed into one treatment, and none of them is ever
  imputed.
- **Adjudication is fixed.** Outlier verdicts come from the matrix
  above, with all test verdicts recorded — including when tests
  disagree.
- **A rule needs evidence.** Every rule cites a dictionary entry, a
  workorder line, or a profile observation (`rules.json._evidence`
  carries the file:line citation for mined rules). No evidence → no
  rule; flag and report instead.
- **Workorder "done" needs an asserted effect.** A checklist line is
  `done` only when its effect happened or the input provably needed
  none; a keyword match alone never marks it done.
- **Conservation is non-negotiable.** Every input row is in the
  cleaned table or in quarantine with a reason code; the equation
  is checked before delivery by the verify gate.
- **Report numbers are computed, never narrated.** If a number
  appears in the report, it was counted from the delivered files.
- **Gain is measured against a fair control.** The naive-baseline
  comparison runs on the identical input under identical row
  identity; its accounting identities are verify-checked. A gain
  claim without the comparison artifact is not made.
- **Partial honesty beats complete theatre.** An undecodable file, an
  all-missing column, or an unresolvable key conflict produces a
  `partial` status with the gap named — not a fabricated completion.

## Failure handling

- **Empty table / header only** → deliver profile + report stating
  zero data rows; status `partial` with the reason.
- **All-missing column** → keep the column (downstream schema may
  require it), report 100% missing by mechanism, `analysis_ready:
  false`; do not drop the column silently.
- **Undecodable file** → record file, error, encodings tried
  (UTF-8-SIG, then GB18030); continue other files; status `partial`.
- **Mojibake that decodes** → reverse-repair only on a clean decode;
  cells still suspect after repair stay flagged `encoding_suspect`.
- **Unit not in map / metric not in map / unit column missing** →
  numeric part retained, `unknown_unit` / `unknown_metric` flag;
  values excluded from "analysis-ready" claims.
- **Key conflict** (same key, different values) → retain all, flag,
  list in report under "needs human judgement".
- **Missing key field** → quarantine `missing_key_field` (config may
  downgrade to flag-only; the choice is recorded in the rule table).
- **No dictionary and no workorder** → profile-driven scaffold rules
  only, each labelled scaffold basis; widen flagging, narrow
  repairing; state the limitation prominently; status stays
  `partial` until confirmed.
- **Verify gate failure** → fix the deliverable and re-run; never
  edit `verify.json` or the report numbers by hand.
- **Pipeline failure mid-run** → the provisional `result.json` was
  written first; `auto` converts failures into a `partial` result
  naming the failure point. Never overwrite the raw input while
  recovering.

## Configuration

Rules are externalised as JSON. Wide-format example
(`samples/rules.glucose.json`):

```json
{
  "rules_version": "case-3.0",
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
(`"mean_sd"`, `"mean_se"`, `"count_pct"`, or `"median_iqr"`).
Optional keys: `char_map` (extra storage repairs),
`nd_means_censored` (dictionary declares ND = not detected),
`datetime_formats`, `non_data_rows.footnote_prefixes`,
`total_row_labels`, per-column `outlier_flag: false` (e.g. an `n`
column), per-column `source_unit` (whole-column declared unit).
Scaffold-generated files carry `_scaffold.needs_confirmation`;
`run-case` instead mines the dictionary/workorder and writes
`rules_version: mined-5.0` with `_evidence` (file:line citations
per rule), `_scaffold.needs_confirmation` holding only *blocking*
needs (dictionary values the miner could not extract, e.g. a
conversion factor for an observed unit) and `_scaffold.advisory`
for non-blocking gaps. Mining never invents a factor or a range:
unmined parameters stay named needs. Optional mined keys include
`sentinel_tokens` (dictionary-declared sentinel tokens) and
`outlier_quarantine_codes` (only when a workorder/dictionary line
orders out-of-range/outlier removal, with its citation). Set
`_scaffold.confirmed: true` after resolving blocking needs. Bump
`rules_version` on every rule change; the version is stamped into
the change log and quality report so a re-run is attributable.

Stepwise modes remain available for inspection: `profile`
(read-only defect profile), `scaffold` (profile-only rules),
`clean` (apply rules to explicit output paths), `auto` (the
pipeline `run-case` drives per table), `verify` (re-run the gate
on a finished deliverable set). The verify gate recomputes, from
the delivered files: conservation, quarantine reason codes and log
coverage, fault-summary reconciliation, `defects_after` (missing
cells and flag counts), the impact after-side distributions and
the by-disposition impact table, change-log chain continuity
(first `before` = raw cell, sequential `before`/`after`, final
`after` = delivered cell, no unlogged changes), manual-review
completeness, the baseline comparison's accounting identities
(and, when the raw input is locatable, the baseline itself),
sensitivity base verdicts against the outlier report and
`cleaned.csv`, cleaning-report headline numbers, workorder
evidence, and complete-status contract fullness (29 checks on a
full deliverable set). Prefer `run-case`.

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
- No fuzzy category, unit, or character guessing; declared maps only
  (reversible encoding repair excepted, under its acceptance rule).
- Below-detection-limit is not zero and not ordinary missing.
- Key conflicts are never auto-resolved by dropping a row.
- Conservation (`rows_in == rows_kept + rows_quarantined`) and the
  verify gate must pass before `status: complete`.
- Deterministic re-runs: identical input + config → identical output.

## Bundled resources

- `scripts/clean_data.py` — stdlib-only pipeline (`auto`, `scaffold`,
  `profile`, `clean`, `verify` modes; see its docstring).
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
- `samples/selftest_v5.py` — gain-evidence battery: the v4
  ground-truth case with an extended contract (baseline headline
  numbers asserted against the injected faults, sensitivity
  identities, report contents, new contract fields, new verify
  checks, byte-identical rerun), a wide-format mini-case with an
  engineered threshold flip (19.0 between the 1.5× and 1.8× IQR
  fences), and the full v4 battery as a subprocess regression.
- `samples/selftest_v4.py` — ground-truth case simulation: a full
  synthetic case (Chinese contract fields, dictionary, workorder,
  long-format table with 20+ injected faults incl. a legitimate 999,
  legitimate French text, an undeclared ± compound, a same-day
  different-time pair, a rounded cross-unit duplicate) driven only
  through the lazy `run-case` path, plus v3 conservation regression
  and a platform-layout run. `samples/selftest_v3.py` is retained.
- `self-test.md` — sample runs with conservation equations,
  adjudication outcomes, and verify-gate results (v1–v4 records
  retained, v5 appended with the gain-evidence audit).
