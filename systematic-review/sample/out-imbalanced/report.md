# Systematic review mechanical check

Errors: 4  Warnings: 0

## Screening flow reconciliation

| Check | Expected | Actual | OK |
|---|---:|---:|---|
| screened = identified - duplicates_removed | 12 | 12 | yes |
| sought_full_text = screened - excluded_title_abstract | 8 | 9 | **NO** |
| assessed_full_text = sought_full_text - not_retrieved | 8 | 7 | **NO** |
| included = assessed_full_text - excluded_full_text | 5 | 5 | yes |

Full-text exclusion reasons:
- no_primary_outcome: 1
- wrong_population: 1

## Risk-of-bias matrix

| Domain | low | some_concerns | high |
|---|---:|---:|---:|
| randomization | 3 | 1 | 1 |
| deviations | 3 | 2 | 0 |
| missing_data | 2 | 2 | 1 |
| measurement | 5 | 0 | 0 |
| selective_reporting | 3 | 2 | 0 |

Overall (domain-derived): {'low': 1, 'some_concerns': 2, 'high': 2}

## Synthesis readiness

- **length_of_stay**: narrative_only (n=2, flags=['mixed_designs', 'high_risk_of_bias_present'])
  - designs differ: ['RCT', 'cohort']
  - high overall RoB: ['S4'] — sensitivity analysis excluding them is required if pooling
- **mortality**: poolable_candidate (n=3, flags=['high_risk_of_bias_present'])
  - high overall RoB: ['S2'] — sensitivity analysis excluding them is required if pooling
  - comparable design/measure with >=2 CIs; pooling still requires heterogeneity assessment (tau^2/I^2, prediction interval) before any pooled number is reported

## Errors
- flow imbalance at sought_full_text = screened - excluded_title_abstract: expected 8, reported 9 (delta +1)
- flow imbalance at assessed_full_text = sought_full_text - not_retrieved: expected 8, reported 7 (delta -1)
- S4: required field 'source_anchor' missing/empty
- S2: overall_stated 'low' != domain-derived 'high'
