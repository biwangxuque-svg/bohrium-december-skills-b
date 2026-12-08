---
name: auditable-biblio-cleaning
description: Clean and standardise literature-extraction records auditably — map fields across extraction tools to canonical names, repair encoding damage, normalise and syntax-validate identifiers (DOI/PMID/arXiv) without inventing them, unify journal titles and substance/indicator synonyms through explicit tables only, convert units (compound units, magnitude prefixes, intervals, ± uncertainties, censored bounds) while preserving originals, formulas and precision, and deduplicate by an identity key that includes experimental conditions so duplicate records merge but duplicate experiments never do. Every changed cell traces through a numbered rule to its input row and source location in the original paper; values the tool cannot confirm go to a pending list instead of being guessed. Use for batches of extracted literature data, bibliographic metadata cleaning, and extraction-result standardisation.
---

# 文献数据清洗与标准化 — Auditable Bibliographic & Extraction Cleaning

## Why this skill exists

A batch of literature-extraction results is dirty in ways that are
specific to *papers*, not generic tables. The same paper arrives twice
from two extraction tools, once with `https://doi.org/10.1016/...` and
once with a bare lowercase DOI. The same indicator is called 降解率 in
one extraction and "removal efficiency" in another. One value is
`92 %` at pH 7.0, another is `61 %` at pH 3.0 — same paper, same
indicator, *different experiments* that must never be merged. A third
extraction of the pH 7.0 row says `48 %`, contradicting the table's
`92 %`: that is a scientific conflict to surface, not a number to
average away. Units drift between μg/mL and mg/L, intervals hide in
`0.5–1.0 g/L`, detection limits masquerade as measurements in
`<0.1 μg/L`, and a title carries `Î²` where β used to be.

The typical agent failure is silent, plausible repair: merge anything
that looks similar (deleting real experiments), convert units without
recording the factor or the original, "fix" a malformed DOI by
guessing, average conflicting values, and deliver a clean-looking
table nobody can trace back to a paper, a table, or a rule.

This skill answers the four questions the task poses — 规得齐 (same
indicator, same field, same type, same allowed values), 换得准
(conversions keep originals, formulas and precision; compound units,
prefixes and intervals handled), 合得对 (merges follow an explainable
identity key; different experiments and substances never merge),
追得回 (every changed value traces via rule id to input row and
source location; unconfirmable values are listed, not guessed) — with
three artifacts: a **numbered rule library** (each rule: id, priority,
applicability, action, failure mode), a **cleaned copy** (raw input
never modified, hash stamped everywhere), and a **reversible change
log** plus a **pending list** （待确认清单） for everything the rules
refuse to decide alone.

## Runtime contract

- Inputs: `/input/case.json` (read `case_id` and every
  `output_contract` field — they define the required result shape)
  and `task.md`, plus the case materials they point to: extraction
  records, the original papers or paper excerpts, and any
  organiser-provided unit / number-region rules, field specifications
  and row identities. Read the actual files; the papers and provided
  rules are the factual basis — never fill gaps from a domain label.
- Work under `/app/work`. Copy inputs there first; originals under
  `/input` are read-only evidence.
- Deliver under `/app/output`:
  - `result.json` — `case_id` plus **all** `output_contract` fields,
    with honest `status` (`complete` / `partial` / `failed`), sources
    and evidence locations, uncertainty notes, and change-record
    references;
  - the cleaned, directly analysable table (UTF-8 CSV) with original
    values preserved alongside converted ones;
  - the change log (rule library version + per-cell entries);
  - the quality report (completeness and defect counts before/after,
    merges with reasons, kept-separate evidence);
  - the pending list: conflicts, unknown units, invalid identifiers,
    fuzzy pairs and unmapped names awaiting human confirmation.
- **Save a provisional `result.json` early** (status `partial`, naming
  what is done and what remains), then improve it incrementally.
- Organiser-provided rules (unit tables, number regions, row
  identities, field specs) are authoritative: implement them exactly
  and cite them in the rule library. Do not substitute your own
  thresholds.
- **Different condition/source contexts are never merged.** Condition
  text is part of a record's identity, not decoration.
- **Literal conversion is not scientific adjudication.** Arithmetic
  (unit factors, format normalisation) is the tool's job; deciding
  which of two conflicting values is right is not — conflicts are
  kept, flagged and queued.
- Never fabricate identifiers, values, counts or software state. A
  missing DOI stays missing; a malformed DOI is flagged, not
  repaired into a plausible one.

## The procedure (run it literally)

### Step 1 — Inventory, protect raw data, fix row identity

List every input file; record SHA-256 and byte size. Every record
must carry a stable row identity before anything is cleaned:
`record_id`, `source_paper` (which paper), and `source_location`
(table / figure / paragraph / page inside that paper). If the
materials provide row identities, use them verbatim; if a record
lacks a source location, flag it `missing_source_location` — a value
that cannot be traced to a paper location is weaker evidence and the
report must say so. Open data read-only; all writing happens on
copies under `/app/work`. Decode UTF-8-SIG first, then GB18030 for
Chinese exports; an undecodable file is a finding (record the error,
continue with the rest), never a reason to guess an encoding.

### Step 2 — Read provided rules and papers before the data

Extract from the materials, in this order of authority:

1. organiser unit / number-region rules (target units, allowed
   ranges, interval conventions) and row identities;
2. field specifications (canonical field names, types, allowed value
   sets) and any synonym or journal tables provided;
3. the papers themselves, for the fields the specs leave open (what
   an indicator means, which conditions define an experiment).

Where materials are silent, mark the rule `basis: profile` in Step 4
and narrow the repair to flagging. Silence never licenses invention.

### Step 3 — Profile first; change nothing yet

Run `scripts/biblio_clean.py profile` (or equivalent inspection) and
record: per-field completeness (missing counted by token — blank,
`未报告`, `NA` are different facts), invalid-DOI count, unknown-unit
inventory, mojibake suspects, unparsed values, the full inventory of
journal / substance / indicator strings (this is where variants
surface), and duplicate candidates under both exact DOI and
normalised title. The profile is evidence: every rule in Step 4
points at a provided rule, a paper fact, or a profile observation.

### Step 4 — Write the rule library (the contract for this run)

Rules are numbered, prioritised, and externalised as JSON config
(see Configuration). Each rule states: id, priority, applies-to,
action, basis, and failure mode. Priority order is the conflict
resolution order — earlier rules' output is later rules' input:

| Band | Rules | Why this order |
|---|---|---|
| 10 | R-FLD field mapping | nothing else can run until fields are canonical |
| 20s | R-ENC encoding repair | IDs and names must be readable before matching |
| 30 | R-MS missing tokens | later rules must see true emptiness |
| 40s | R-ID identifiers | paper identity feeds dedup keys |
| 50s | R-AU / R-JN / R-DT authors, journal, year | bibliographic normalisation |
| 60s | R-SY synonyms | substance/indicator identity feeds dedup keys |
| 70s | R-UN units | conversion before value comparison |
| 80s | R-VA value parsing | intervals, ±, censored forms |
| 90s | R-DD dedup | runs last, on fully normalised records |

A rule with no basis does not get written; the defect is flagged and
reported instead. Bump `rules_version` on every change; the version
is stamped into every output so a re-run is attributable.

### Step 5 — Field mapping （字段映射）

Map each source column to a canonical field through the declared
`field_map` (aliases include cross-language and cross-tool variants:
题名/Title → `title`, 指标 → `indicator`, …). Record the mapping
basis per column. Columns with no mapping are **carried through and
listed** in the quality report's `unmapped.fields` — never silently
dropped. If two source columns claim the same canonical field (a
split field, or a version change between extraction batches), stop
that field's branch and report the collision; picking one silently
destroys the other. Fields absent from a batch stay absent
(completeness reports them); a missing column is not a column of
invented values.

### Step 6 — Per-record repairs

Applied in rule-priority order; every change logs rule id, field,
before, after, reason, and the record's source location.

1. **Encoding (R-ENC).** HTML entities unescaped (`&amp;` → `&`);
   LaTeX escapes cleaned through a declared map (`\mu` → μ,
   `\beta` → β); UTF-8 mojibake repaired by round-trip
   (`Î²` → β) **only** when suspicion markers strictly decrease —
   otherwise flagged, not guessed. Each repair step logs its own
   before/after so entries are individually true. GBK-misread text
   that cannot round-trip stays flagged for a human.
2. **Missing (R-MS).** Declared tokens (`未报告`, `NA`, blank, …)
   normalise to the missing marker with the token recorded as the
   reason. Missing is never filled — not from other records, not
   from the paper's other tables — unless a provided rule explicitly
   orders enrichment, in which case the enriched value carries its
   provenance and is labelled enriched, never presented as extracted.
3. **Identifiers (R-ID).** DOI: strip resolver prefixes
   (`https://doi.org/`, `doi:`), lowercase, then syntax-validate
   `^10\.\d{4,9}/\S+$`. Valid → canonical `doi`, original kept in
   `doi_original`. Invalid → kept, flagged `invalid_doi`, queued in
   the pending list; **never** repaired into a plausible DOI. PMID
   (digits) and arXiv ids get the same syntax-only treatment.
   Syntax validity is all the tool claims — registration/existence
   checks require a live source and are out of scope unless the
   materials provide one.
4. **Authors (R-AU).** Parse to the declared convention
   (`Surname I.; …`), handling `Zhang, Wei`, `Wei Zhang` and
   `Zhang W.` forms; original string preserved in
   `authors_original`; first-author surname extracted for identity
   keys. Unparsable author strings stay verbatim + pending.
5. **Journal (R-JN).** Unify variants (`J. Hazard. Mater.` →
   `Journal of Hazardous Materials`) through the explicit
   `journal_map` only — exact or whitespace/case-normalised match.
   A value already equal to a canonical title counts as mapped.
   Unmapped journals are kept and listed; fuzzy journal matching is
   how distinct journals get merged, so it does not happen.
6. **Year (R-DT).** Validate 4-digit year within the declared range;
   malformed years are kept + pending. Online-first vs issue-year
   ambiguity is not resolved by the tool.
7. **Synonyms (R-SY).** Substance and indicator variants （二氧化钛 /
   titanium dioxide → `TiO2`; 降解率 / removal efficiency →
   `degradation efficiency`) unify through explicit tables only.
   Two guards: a variant claimed by two canonicals is a **table
   conflict** — queued, neither applied; near-synonyms with
   different definitions （降解率 vs 矿化率） must not share a table
   entry, and the table owner (provided rules / paper definitions)
   decides. Unmapped variants are kept verbatim and listed in the
   quality report so the table can grow deliberately.

### Step 7 — Value and unit standardisation （换得准）

1. **Unit alias normalisation (R-UN-01).** `ug/mL`, `µg/mL`,
   `mg·l⁻¹`, `m2/g` → declared canonical spellings (`μg/mL`,
   `mg/L`, `m²/g`) via the alias table.
2. **Conversion (R-UN-02).** Convert within a dimension only
   (mass concentration, molar concentration, ratio, energy, …) to
   the dimension's target unit: `value × (to_base[from] /
   to_base[target])`. Compound units and magnitude prefixes live in
   the unit table (`μg/L` = 0.001 mg/L, `g/L` = 1000 mg/L), so a
   prefix error is a table error — visible and fixable — not a
   per-record guess. The log records original value, original unit,
   factor, formula and target unit; the cleaned table keeps
   `value_original` / `unit_original` beside the converted pair.
   Cross-dimension conversion is refused by construction.
3. **Precision.** Converted values keep the original's decimal
   precision shifted by the factor's magnitude: `0.1 μg/L` →
   `0.0001 mg/L`, never rounded to `0`. If formatting would still
   collapse a non-zero value to `0`, fall back to significant-digit
   formatting and let the log show it.
4. **Intervals (R-UN-03).** `0.5–1.0 g/L` converts bound-wise to
   `500–1000 mg/L` and stays an interval (`value_type=interval`) —
   never replaced by a midpoint. Reversed or malformed intervals go
   to the pending list.
5. **Uncertainties (R-VA-02).** `12.3 ± 0.4 mmol/L` splits into
   `value` + `uncertainty`, both converted. Asymmetric errors
   (`+0.3/-0.1`) are not matched by the symmetric rule and are
   queued rather than mangled.
6. **Censored values (R-VA-03).** `<0.1 μg/L` is a detection-limit
   bound, not a measurement: `value` stays empty, the bound is
   converted into `censor_bound` with its direction, and the record
   is flagged. A censored bound never enters statistics as the
   bound value or as zero.
7. **Unknown units (R-UN-04).** A unit absent from the table leaves
   the value **untouched**, flagged `unknown_unit` and queued.
   Guessing a factor is the one unforgivable conversion error.
8. **Numeric formats (R-VA-01).** Thousands separators and
   scientific notation parse deterministically; locale decimal
   commas are not guessed. Unparsable values are flagged
   `value_unparsed` + pending, original preserved.

### Step 8 — Deduplication: records vs experiments vs conflicts （合得对）

Identity is explicit and two-level:

- **Paper key**: normalised valid DOI if present; otherwise
  normalised title + first-author surname + year.
- **Record key**: paper key + canonical indicator + canonical
  substance + **condition key** (normalised condition text:
  pH, temperature, material variant, …). Conditions are identity,
  not metadata.

Three outcomes, never blurred:

1. **Duplicate record** — same record key *and* equal converted
   values (within the declared relative tolerance; intervals and
   censored bounds compare as their own types): the same extraction
   arrived twice. Keep the most complete record (fewest missing
   canonical fields; ties broken by record id), drop the others,
   and log every drop with its survivor and key.
2. **Duplicate experiment** — same paper/indicator/substance but
   different condition keys: genuinely different experiments. Always
   kept separate; the quality report counts these groups as
   kept-separate evidence that the tool did not over-merge.
3. **Value conflict** — same record key, different values: keep
   **all**, flag `value_conflict`, and queue a pending entry citing
   both values and both source locations (e.g. Table 2 vs Fig. 3).
   Choosing between them is scientific adjudication; the tool's job
   is to make the conflict impossible to miss.

Bibliographic near-duplicates across different paper keys (title
similarity ≥ declared threshold, e.g. a DOI-less re-extraction of a
paper already present with a DOI) go to the adjudication queue
(R-DD-03) with the similarity score — never auto-merged, because
same-title different-paper pairs exist.

### Step 9 — Reconcile the report against the table

Independently recompute the headline numbers **from the delivered
cleaned table** and compare with the quality report: row count,
per-field completeness, defect counts, merged/conflict counts.
State the reconciliation where counting conventions differ (e.g.
"missing cells 3 → 4: the +1 is the censored record whose bound
moved to `censor_bound`; its `value` cell is empty by design, and
`censored_values` counts it separately"). Re-run the clean step and
diff — outputs must be byte-identical. Verify the raw input hash is
unchanged. Any mismatch is a defect in the deliverable: fix the
generation, never the numbers by hand.

### Step 10 — Deliverables

`result.json` (all contract fields, honest status), cleaned table,
change log, quality report, pending list. The quality report
contains: input identity (file, hash, rows), rules version,
per-field completeness before/after, defect counts before/after,
merges with keys and survivors, conflicts, kept-separate groups,
unmapped fields/journals/substances/indicators/units, pending
counts by type, and explicit statements of what was **not** done
(no values invented, no conflicts adjudicated, no cross-dimension
conversions) and what needs human judgement. Uncertainty is stated,
not smoothed: "1 value conflict (92 % vs 48 %, Table 2 vs Fig. 3)
retained pending adjudication."

## Defect taxonomy (what to look for)

| Class | Signatures | Default action |
|---|---|---|
| Field alias drift | 题名/Title/文献题名 across batches | field_map → canonical; unmapped listed |
| Split / colliding fields | two columns claim one canonical field | stop field branch, report collision |
| HTML entities | `&amp;`, `&#945;` | unescape, log stepwise |
| LaTeX escapes | `$\mu$g/mL`, `\beta` | declared map only; unknown commands kept |
| Mojibake | `Î²`, `Ã©`, `æµ‹` | round-trip repair if markers decrease; else flag |
| Missing tokens | blank, `未报告`, `NA`, `NR` | → marker + reason; never filled |
| DOI prefix/case drift | `https://doi.org/10.1016/J...` | normalise, original kept |
| Invalid DOI | `10.1016` (no suffix), spaces | keep + flag + pending; never invent |
| Author format drift | `Zhang, Wei` / `Wei Zhang` / `Zhang W.` | parse to convention; original kept |
| Journal variants | `J. Hazard. Mater.` / `J Hazard Mater` | explicit map only; unmapped listed |
| Synonym variants | 二氧化钛 / titanium dioxide / TiO2 | explicit table; conflicts queued |
| Unit alias drift | `ug/mL`, `mg·l⁻¹`, `m2/g` | alias table → canonical spelling |
| Prefix scale differences | μg/L vs mg/L vs g/L | table factor, formula logged |
| Interval values | `0.5–1.0 g/L` | bound-wise conversion, stays interval |
| ± uncertainty | `12.3 ± 0.4` | split value/uncertainty, both converted |
| Censored bounds | `<0.1 μg/L`, `≤LOD` | bound + direction, value empty, flagged |
| Unknown unit | `arb. units`, undeclared `ppm` basis | untouched + flag + pending |
| Duplicate record | same key, equal converted value | merge, survivor + key logged |
| Duplicate experiment | same indicator, different conditions | always kept separate, counted |
| Value conflict | same key, different values | keep all, flag, pending with locations |
| Fuzzy bibliographic pair | DOI-less re-extraction of known paper | adjudication queue with similarity |
| Unparsable value | `approx. 90`, `—` in value column | flag + pending, original preserved |

## Decision rules

- **Provided rules beat profile; profile beats invention.** A rule
  needs a provided-rule citation, a paper fact, or a profile
  observation. No basis → flag and report, don't repair.
- **Explicit table beats fuzzy match.** Journals, synonyms and units
  unify only through declared tables. The single fuzzy mechanism
  (title similarity) produces a queue entry, never a merge.
- **Conditions are identity.** If two records differ in condition
  key, they are different experiments until a human says the
  condition texts mean the same thing.
- **Flag beats merge; keep beats drop.** Dropping requires the
  duplicate-record criterion (same key + equal converted value)
  and leaves a log entry naming the survivor.
- **Arithmetic is the tool's; adjudication is the human's.** Unit
  conversion never decides between conflicting values, and a
  converted value never silently replaces its original.
- **Identifiers are validated, never invented.** Syntax checks
  only; an invalid DOI is evidence about the extraction, and
  "fixing" it destroys that evidence.
- **Missing stays missing.** Enrichment only under an explicit
  provided rule, labelled with provenance.
- **Report numbers are computed, never narrated** — Step 9
  reconciliation gates delivery.

## Failure handling

- **Empty table / header only** → deliver profile + report stating
  zero records; status `partial` with the reason.
- **Undecodable file** → record file, error, encodings tried;
  continue other files; status `partial`.
- **Field collision** (two columns → one canonical field) → stop
  that field, keep both source columns visible, report; never pick
  silently.
- **Synonym table conflict** (one variant, two canonicals) → apply
  neither, queue the variant with both claimants.
- **Unknown unit / unmapped synonym / unmapped journal** → value
  untouched, name listed in the quality report so the tables can be
  extended deliberately and the run repeated.
- **All-missing field** → keep the field (downstream schema may
  require it), report 100% missing by token.
- **No provided rules and no papers** → profile-driven rules only,
  each labelled `basis: profile`; widen flagging, narrow repairing;
  state the limitation prominently in `result.json`.
- **Script failure mid-run** → the provisional `result.json`
  already exists; update it with the failure point and completed
  artifacts. Never overwrite raw input while recovering.

## Configuration

Rules, tables and thresholds are externalised as JSON (see
`samples/rules.biblio.json`):

```json
{
  "rules_version": "biblio-1.0",
  "missing_tokens": ["", "NA", "未报告", "NR"],
  "field_map": {"题名": "title", "Title": "title", "指标": "indicator"},
  "canonical_fields": ["record_id", "source_paper", "source_location",
    "doi", "title", "authors", "year", "journal", "substance",
    "indicator", "value", "unit", "condition", "extraction_tool"],
  "journal_map": {"J. Hazard. Mater.": "Journal of Hazardous Materials"},
  "synonym_map": {
    "substance": {"二氧化钛": "TiO2", "titanium dioxide": "TiO2"},
    "indicator": {"降解率": "degradation efficiency"}},
  "unit_alias": {"ug/mL": "μg/mL", "m2/g": "m²/g"},
  "unit_table": {
    "mg/L":  {"dimension": "mass_concentration", "to_base": 1.0},
    "μg/L":  {"dimension": "mass_concentration", "to_base": 0.001},
    "g/L":   {"dimension": "mass_concentration", "to_base": 1000.0}},
  "target_units": {"mass_concentration": "mg/L"},
  "value_tolerance_rel": 0.001,
  "fuzzy_title_threshold": 0.92,
  "year_range": [1800, 2100],
  "rules": [{"id": "R-UN-02", "priority": 71, "applies_to": "value+unit",
             "action": "convert within dimension; record formula",
             "failure_mode": "cross-dimension refused by construction"}]
}
```

The canonical field dictionary (meaning, type, allowed values,
identity role) is in `templates/field-dictionary.md`. To reuse this
skill on a new batch: replace `field_map`, extend the synonym /
journal / unit tables, keep the rule ids stable, bump
`rules_version`, and re-run — the pipeline and its guarantees do
not change.

## Hard rules

- The raw input is never modified, renamed or overwritten; its hash
  is stamped into every output.
- No silent fixes: every changed cell and dropped record has a log
  entry naming its rule, and every log entry carries the record's
  source paper and location.
- No merging across different condition keys, ever.
- No adjudication of value conflicts by the tool — keep, flag,
  queue.
- No invented identifiers, values or enrichments; missing stays
  missing unless a provided rule orders labelled enrichment.
- No cross-dimension unit conversion; unknown units leave values
  untouched.
- Originals (`value_original`, `unit_original`, `doi_original`,
  `authors_original`) are always preserved beside standardised
  values.
- Deterministic re-runs: identical input + config → byte-identical
  output; report numbers reconcile with the delivered table before
  delivery.

## Bundled resources

- `scripts/biblio_clean.py` — stdlib-only profiler + rule applier
  (`profile` / `clean` modes; see its docstring).
- `samples/records.csv` — synthetic 14-record extraction batch with
  planted defects (cross-tool duplicate, condition-distinct
  experiment, value conflict, mojibake + entity title, invalid DOI,
  interval in g/L, ± uncertainty, unknown unit, synonym/journal
  variants, missing tokens, DOI-less fuzzy re-extraction, censored
  bound, thousands separator).
- `samples/rules.biblio.json` — the rule library + tables for the
  sample (23 numbered rules with priorities and failure modes).
- `samples/profile.json`, `samples/cleaned_records.csv`,
  `samples/changes.json`, `samples/quality.json`,
  `samples/pending.json` — real outputs of running the script on
  the sample (reproducible; see `self-test.md`).
- `templates/field-dictionary.md` — canonical field dictionary:
  meaning, type, allowed values and identity role per field.
- `self-test.md` — the sample run with before/after counts, merge /
  conflict / kept-separate evidence, and the report↔table
  reconciliation.
