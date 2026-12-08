# Self-test — systematic-literature-review

All runs below are real executions of the bundled
`systematic_review.py` (Python 3, stdlib only) on constructed
sample data in `sample/`. Sample studies S1–S5 are fictional and
labelled as such in the sample files; they exercise the
mechanics, they are not review evidence.

## Sample design

Miniature review: early sepsis bundle vs usual care.

- Flow: identified 14 → duplicates removed 2 → **screened 12** →
  title/abstract exclusions 4 → sought 8 → not retrieved 1 →
  assessed 7 → full-text exclusions 2 (wrong_population 1,
  no_primary_outcome 1) → **included 5**.
- Extraction: 5 studies; outcome `mortality` in 3 RCTs (RR with
  CIs), outcome `length_of_stay` in 1 cohort + 1 RCT (MD days).
- Risk of bias: RoB-2-shaped domains for all 5 studies.

Planted defects in `sample/sample_review.json`:

1. **Flow imbalance** — `sought_full_text` reported as 9
   (correct: 12 − 4 = 8).
2. **Missing anchor** — S4 extraction row has empty
   `source_anchor`.
3. **RoB overall mismatch** — S2 `overall_stated: low` despite a
   `high` missing_data domain.

`sample/sample_review_corrected.json` fixes exactly those three
(sought 9→8, S4 anchor filled, S2 overall low→high).

## Run 1 — planted defects (`sample/out-imbalanced/`)

```
$ python3 systematic_review.py sample/sample_review.json --out sample/out-imbalanced
Errors: 4  Warnings: 0

| screened = identified - duplicates_removed | 12 | 12 | yes |
| sought_full_text = screened - excluded_title_abstract | 8 | 9 | **NO** |
| assessed_full_text = sought_full_text - not_retrieved | 8 | 7 | **NO** |
| included = assessed_full_text - excluded_full_text | 5 | 5 | yes |

## Errors
- flow imbalance at sought_full_text = screened - excluded_title_abstract: expected 8, reported 9 (delta +1)
- flow imbalance at assessed_full_text = sought_full_text - not_retrieved: expected 8, reported 7 (delta -1)
- S4: required field 'source_anchor' missing/empty
- S2: overall_stated 'low' != domain-derived 'high'

errors=4 warnings=0 verdict=FAIL   (exit 1)
```

The single wrong count (sought=9) breaks the two adjacent
equations with opposite deltas (+1/−1) — that signature
localizes the faulty stage count itself, which is exactly the
diagnostic the reconciliation is for. All three planted defects
caught, no false positives on the clean parts.

## Run 2 — corrected (`sample/out-corrected/`)

```
$ python3 systematic_review.py sample/sample_review_corrected.json --out sample/out-corrected
Errors: 0  Warnings: 0
(all four flow equations balance; included=5 matches the
 5-row extraction table and the 5-study RoB set)

## Synthesis readiness
- length_of_stay: narrative_only (n=2, flags=['mixed_designs', 'high_risk_of_bias_present'])
  - designs differ: ['RCT', 'cohort']
  - high overall RoB: ['S4'] — sensitivity analysis excluding them is required if pooling
- mortality: poolable_candidate (n=3, flags=['high_risk_of_bias_present'])
  - high overall RoB: ['S2'] — sensitivity analysis excluding them is required if pooling
  - comparable design/measure with >=2 CIs; pooling still requires heterogeneity assessment (tau^2/I^2, prediction interval) before any pooled number is reported

errors=0 warnings=0 verdict=PASS   (exit 0)
```

Readiness behaviour verified: the design-mixed outcome is gated
to narrative synthesis; the homogeneous RCT outcome is only a
pooling *candidate* (heterogeneity assessment still required,
high-RoB sensitivity analysis demanded). The checker never
pools and never vote-counts.

RoB matrix from the corrected run (domain-derived overall:
low 1, some_concerns 2, high 2):

| Domain | low | some_concerns | high |
|---|---:|---:|---:|
| randomization | 3 | 1 | 1 |
| deviations | 3 | 2 | 0 |
| missing_data | 2 | 2 | 1 |
| measurement | 5 | 0 | 0 |
| selective_reporting | 3 | 2 | 0 |

## Determinism and failure paths

- Re-run of the corrected sample produces a byte-identical
  `report.json` (`diff` clean).
- Non-JSON input → exit 2 with the parse error named.
- Missing input file → exit 2 with the OS error named.
- No output is fabricated on failure: exit 2 writes no report.

## Honest limits of this self-test

- The sample exercises the mechanical core (flow, extraction
  validation, RoB derivation, readiness flags) end-to-end, but
  eligibility judgement, search construction, and certainty
  grading are agent procedures in SKILL.md — they are specified
  and form-driven, not script-verified here.
- Pooling itself is out of the checker's scope by design;
  readiness gating is what is tested.
- Sample studies are constructed; real-case behaviour (hundreds
  of records, PDF full texts) follows the same ledger/checker
  contract but is not simulated here.
