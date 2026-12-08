# Canonical field dictionary — 文献数据清洗与标准化

The canonical schema every extraction batch is mapped into (Step 5 of
`SKILL.md`). "Identity role" states how the field participates in
deduplication keys: **paper key** fields identify the source paper,
**record key** fields identify one extracted result inside a paper,
**context** fields travel with the record for traceability, and
**derived** fields are produced by cleaning rules.

| Canonical field | Meaning | Type / allowed values | Identity role |
|---|---|---|---|
| `record_id` | Stable row identity of this extraction record (provided row identity preferred) | string, unique per batch | context (log anchor) |
| `source_paper` | Which paper the record was extracted from (provided label or citation) | string | context |
| `source_location` | Location inside the paper: table / figure / paragraph / page | string | context (evidence anchor) |
| `doi` | Digital Object Identifier, normalised (lowercase, no resolver prefix) | `^10\.\d{4,9}/\S+$` or empty+flag | paper key (primary) |
| `doi_original` | DOI exactly as extracted | string | derived (preserved original) |
| `title` | Paper title, encoding-repaired | string | paper key (fallback, with surname+year) |
| `authors` | Authors in declared convention `Surname I.; …` | string | paper key (first surname, fallback) |
| `authors_original` | Author string exactly as extracted | string | derived (preserved original) |
| `first_author_surname` | Surname of first author, parsed | string | derived (paper-key fallback) |
| `year` | Publication year | 4-digit, within declared `year_range` | paper key (fallback) |
| `journal` | Canonical journal title (variants unified via `journal_map`) | string; unmapped kept + listed | context |
| `substance` | Canonical substance/material the result is about (synonyms unified via table) | string; unmapped kept + listed | **record key** |
| `indicator` | Canonical measured indicator (synonyms unified via table) | string; unmapped kept + listed | **record key** |
| `value` | Standardised value in target unit: point number, interval `a–b`, or empty when censored/missing | number / interval / empty | compared within record key |
| `value_type` | `point` / `interval` / `censored` / `unconverted` / `unparsed` | enum | derived |
| `uncertainty` | Symmetric ± uncertainty, converted with the value | number or empty | derived |
| `censor_bound` / `censor_direction` | Detection-limit bound and direction (`<`, `>`, `≤`, `≥`) for censored values | number / symbol | derived |
| `unit` | Canonical target unit of the value's dimension | from `unit_table` | compared within record key |
| `value_original` / `unit_original` | Value and unit exactly as extracted | string | derived (preserved originals) |
| `condition` | Experimental conditions defining the result (pH, temperature, material variant, …), normalised for keying | string | **record key** |
| `extraction_tool` | Tool/batch that produced this record | string | context (provenance) |
| `qc_flags` | Semicolon-joined flags: `invalid_doi`, `unknown_unit`, `value_conflict`, `censored_value`, `value_unparsed`, `author_unparsed`, `invalid_year`, … | string | derived |

## Key definitions

- **Paper key** = `doi:<normalised DOI>` when the DOI is syntactically
  valid; otherwise `title:<normalised title>|<first surname>|<year>`.
- **Record key** = paper key + canonical `indicator` + canonical
  `substance` + normalised `condition`. Two records are the *same
  extracted result* only when all four agree.
- **Duplicate record**: same record key and equal standardised values
  (relative tolerance from config; intervals/censored compare as
  their own types). Merged; survivor = most complete, ties by
  `record_id`.
- **Duplicate experiment**: same paper/indicator/substance, different
  condition keys. Never merged.
- **Value conflict**: same record key, different values. Never
  merged; queued with both source locations.

## Unit dimensions (sample library)

| Dimension | Target unit | Table entries (to_base → target) |
|---|---|---|
| mass_concentration | mg/L | mg/L 1 · μg/mL 1 · μg/L 0.001 · g/L 1000 · mg/mL 1000 |
| molar_concentration | mmol/L | mmol/L 1 · μmol/L 0.001 · mol/L 1000 |
| ratio | % | % 1 |
| energy | eV | eV 1 |
| specific_area | m²/g | m²/g 1 (aliases `m2/g`, `m^2/g`) |

Conversion is defined only inside a dimension:
`converted = value × (to_base[from] / to_base[target])`, with the
original's decimal precision shifted by the factor's magnitude so
small results (0.1 μg/L → 0.0001 mg/L) are never rounded to zero.
Extend the table per case from organiser-provided unit rules; a unit
absent from the table leaves its value untouched and flagged.
