# Self-test — 文献数据清洗与标准化 (biblio-cleaning)

Sample: `samples/records.csv` — a synthetic 14-record extraction
batch (Chinese column headers, two extraction tools) with planted
defects. Config: `samples/rules.biblio.json` (rules_version
`biblio-1.0`, 23 numbered rules). All outputs below are real runs of
`scripts/biblio_clean.py`; re-running reproduces them byte-identically.

## Planted defects

| Record | Planted defect | Expected handling |
|---|---|---|
| R02 | Same extraction as R01 from ToolB: DOI as `https://doi.org/10.1016/J.JHAZMAT...`, substance "titanium dioxide", indicator 降解率， journal full name, authors "Wei Zhang; Na Li" | Normalise all; **duplicate record** → merged into R01 |
| R03 | Same paper/indicator/substance as R01 but condition pH 3.0 (value 61) | **Duplicate experiment** → kept separate |
| R04 | Same identity key as R01 (pH 7.0) but value 48 @ Fig. 3 vs 92 @ Table 2 | **Value conflict** → both kept, flagged, pending |
| R05 | Title with mojibake `Î²` and entity `&amp;`; substance 氧化锌， indicator 去除率， journal abbreviation | Stepwise encoding repair; synonyms + journal unified |
| R06 | DOI `10.1016` (no suffix); substance 二氧化钛， indicator 带隙 | DOI flagged invalid + pending, not invented; synonyms unified |
| R07 | Interval value `0.5–1.0` in g/L | Bound-wise conversion → `500–1000 mg/L`, stays interval |
| R08 | `12.3 ± 0.4` mmol/L | Split into value + uncertainty |
| R09 | Unit `arb. units` (not in table) | Value untouched, flagged, pending |
| R10 | Unit alias `m2/g`; substance "zinc oxide"; indicator 比表面积 | Alias → `m²/g`; synonyms unified |
| R11 | Value and year both `未报告` | Missing marker + reason; never filled |
| R12 | DOI-less re-extraction of Paper B, near-identical title | Fuzzy pair (similarity 0.949) → adjudication queue, not merged |
| R13 | Censored `<0.1` μg/L | Bound converted → `< 0.0001 mg/L`, value empty, flagged |
| R14 | Value `1,250` μg/mL; substance 亚甲基蓝 | Separator parse + conversion → `1250 mg/L`; synonym unified |

## Profile (real output)

```
profile: rows=14 defects={'invalid_doi': 1, 'unknown_unit': 1,
'missing_cells': 3, 'mojibake_suspect': 1, 'unparsed_value': 1,
'censored_values': 1}
```

Completeness before: `doi` 13/14, `value` 13/14, `year` 13/14, all
other canonical fields 14/14 (missing counted by declared tokens, so
R11's two `未报告` cells count as missing, not filled).

## Clean (real output)

```
clean: rows 14->13 changes=48 merged=1 conflicts=1 pending=4
```

48 change-log entries by rule: R-AU-01 ×13, R-JN-01 ×7, R-SY-01 ×6,
R-SY-02 ×5, R-ID-01 ×2, R-MS-01 ×2, and ×1 each R-ENC-01, R-ENC-03,
R-ID-02, R-UN-01, R-UN-02, R-UN-03, R-UN-04, R-VA-01, R-VA-02,
R-VA-03, R-DD-01, R-DD-02, R-DD-03. Every entry carries rule id,
record id, field, before, after, reason, source paper and source
location.

Spot checks against the cleaned table:

- **R02 merged**: `duplicates_merged` = R02 dropped, survivor R01,
  key `[doi:10.1016/j.jhazmat.2023.131234, degradation efficiency,
  tio2, ph 7.0, 25 °c]`. R02's DOI normalisation
  (`https://doi.org/10.1016/J.JHAZMAT.2023.131234` →
  `10.1016/j.jhazmat.2023.131234`) is logged under R-ID-01.
- **R03 kept separate**: `kept_separate_condition_groups = 1` (Paper
  A / degradation efficiency / TiO2 spans pH 7.0 and pH 3.0); R03
  survives with value 61, no flags.
- **R04 conflict**: both R01 (92 %) and R04 (48 %) retained, both
  flagged `value_conflict`; pending entry cites "92 % @ Table 2" vs
  "48 % @ Fig. 3".
- **R05 title**: stepwise logs — R-ENC-01
  `...Î²-naphthol &amp; phenol...` → `...Î²-naphthol & phenol...`,
  then R-ENC-03 → `Degradation of β-naphthol & phenol by ZnO`.
- **R07**: `0.5–1.0 g/L` → `500–1000 mg/L`, `value_type=interval`.
- **R08**: value `12.3`, uncertainty `0.4`, unit `mmol/L`.
- **R09**: value `76` untouched, unit `arb. units`,
  `value_type=unconverted`, flag `unknown_unit`.
- **R13**: `value` empty, `censor_direction=<`,
  `censor_bound=0.0001`, unit `mg/L`; originals `<0.1` / `μg/L`
  preserved.
- **R14**: `1,250 μg/mL` → `1250 mg/L`; authors
  `Liu, Yang; Park, Ji-Woo` → `Liu Y.; Park J.W.`

Pending list (4 entries): `invalid_doi` R06, `unknown_unit` R09,
`value_conflict` R04, `fuzzy_bibliographic_pair` R12 (similarity
0.949 vs R05). Unmapped names reported for table growth: journals
[ACS Applied Materials & Interfaces, Catalysts, Environmental
Science and Pollution Research, RSC Advances], substances [Pb(II),
phenol], indicators [catalyst dosage, initial concentration,
residual concentration], units [arb. units]. Already-canonical
values (TiO2, ZnO, canonical journal titles) are correctly *not*
reported as unmapped.

## Defect counts and reconciliation

| Defect | Before | After | Note |
|---|---|---|---|
| mojibake_suspect | 1 | 0 | R05 repaired |
| unparsed_value | 1 | 0 | R14 separator parse (R07/R08/R13 are interval/±/censored forms) |
| invalid_doi | 1 | 1 | R06 kept + pending by design |
| unknown_unit | 1 | 1 | R09 untouched by design |
| censored_values | 1 | 1 | R13 bound converted, still censored |
| missing_cells | 3 | 4 | see reconciliation below |

Reconciliation (Step 9): missing cells rise 3 → 4 because R13's
censored bound moved out of `value` into `censor_bound`; the empty
`value` cell is counted as missing while `censored_values` counts
the record separately — 4 = 3 true missing (R11 value, R11 year,
R12 DOI) + 1 censored. Value completeness 13/14 → 11/13: the
denominator drops by the merged R02, the numerator by R13's
censored cell. DOI completeness 13/14 → 12/13 (R12 has no DOI;
R06's invalid DOI counts as filled-but-flagged, not missing).

## Determinism and edge cases

- Re-run `clean` into a second directory: all four outputs
  (`cleaned_records.csv`, `changes.json`, `quality.json`,
  `pending.json`) byte-identical (`diff` clean).
- Empty table (header only): exits 0 with `rows 0->0`, zeroed
  reports — no crash, no fabricated rows.
- Raw input SHA-256 is stamped into `profile.json` / `quality.json`
  and the input file is never written.

## Bugs found and fixed during testing

1. **Precision collapse**: `<0.1 μg/L` initially converted to bound
   `0` mg/L (fixed-decimal formatting). Fixed by shifting output
   decimals with the factor's magnitude (0.1 × 0.001 → `0.0001`),
   with a significant-digit fallback — R13 now reads `< 0.0001 mg/L`.
2. **Double-logged encoding repair**: entity and mojibake repairs on
   R05 both logged the same before/after. Fixed to stepwise
   before/after per rule, so each log entry is individually true.
3. **Canonical values reported as unmapped**: TiO2 / canonical
   journal titles initially appeared in the unmapped lists. Fixed:
   a value equal to a table's canonical target counts as mapped.

## Known limits (stated, not hidden)

- DOI validation is syntactic only; a well-formed but unregistered
  DOI passes. Existence checks need a live source.
- Condition keys are normalised text; two condition strings that
  mean the same thing in different words (`pH 7` vs `pH=7.0`) key
  differently until the condition vocabulary is tabled — the safe
  direction (kept separate + visible), but it can under-merge.
- Asymmetric uncertainties (`+0.3/-0.1`) and locale decimal commas
  are queued, not parsed.
- Mojibake repair covers UTF-8-misread-as-cp1252/latin-1; GBK
  misreads are flagged for humans.
