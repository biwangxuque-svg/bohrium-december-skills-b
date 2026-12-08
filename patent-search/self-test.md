# Self-test — patent_search.py on the constructed sample

Sample: `sample/patent_records.json` — 13 **synthetic** records
constructed for this test (numbers, names, and statuses are
invented; they are not real register data). The set plants one
case per mechanism:

- **Family A (multi-jurisdiction)**: P01 (CN), P03 (US), P04 (WO),
  P05 (EP) sharing priority `CN202010123456`.
- **Exact duplicate with a status conflict**: P02 repeats P01's
  publication number in spaced form (`CN 113100001 A`) from a
  second source, stating `granted` where P01 states `pending`.
- **Family B (utility model)**: P06 (CN `U`), P07 (JP) sharing
  priority `CN202120654321`.
- **Provisional grouping**: P08 (CN), P09 (US) — same normalized
  title + same first inventor, no family_id, no priority numbers.
- **Guard case**: P10 — identical normalized title to P08/P09 but
  a different first inventor (Zhao Lei vs Chen Min).
- **Technical literature**: T01/T02 papers, T03 standard, tagged
  `source_type` and kept out of family counting.
- **Missing statuses**: P04, P07, P09 carry no `legal_status`.

## Command

```
python3 patent_search.py analyze sample/patent_records.json --out-dir sample/out
```

## Real output (console)

```
records_in=13 patents=10 techlit=3
exact_duplicates_merged=1 patents_after_dedup=9
families=4 multi_member=3 provisional=1 guard_flags=1
outputs: sample/out/families.json, analysis.json, search_report.md
```

## Verified behaviour

| Check | Expected | Observed |
|---|---|---|
| Number normalization | `CN 113100001 A` ≡ `CN113100001A` | merged as exact duplicate, key `CN113100001A` |
| Status conflict | P01 `pending` vs P02 `granted` both retained, flagged | conflict listed; P01 graded `D — conflict, register check required` |
| Family A | 4 members, basis `priority`, jurisdictions CN/EP/US/WO, earliest priority 2020 | exactly as expected |
| Family B | 2 members, basis `priority`, CN/JP, 2021 | exactly as expected |
| Provisional group | P08+P09 grouped, basis `title_inventor`, flagged provisional | exactly as expected |
| Guard | P10 kept separate despite identical title | singleton family; arbitration flag lists P08/P09/P10 |
| Type counting | kind-code aware: 6 published applications, 2 utility models, 1 PCT publication | exactly as expected (grants never pooled with publications) |
| Unknown status | P04/P07/P09 → `unknown`, grade D, never inferred | exactly as expected |
| Timeline | families by earliest priority year {2020:1, 2021:1, 2022:2}; publications {2021:5, 2022:4}; tech lit separate {2019:1, 2020:1, 2021:1} | exactly as expected |
| Determinism | re-run byte-identical | `diff -r` clean across two runs |

Full generated report: `sample/out/search_report.md`
(families table, dedup audit, arbitration queue, counts,
timeline, classification/keyword frequencies, legal-status
table with grades). Machine-readable: `sample/out/families.json`,
`sample/out/analysis.json`.

## Limits of this test

The sample demonstrates mechanics only. It does not validate
real-register behaviour: live number formats beyond the covered
patterns, extended-family transitivity across long priority
chains, and assignee name-variant merging are exercised only at
the level the sample reaches. Legal-status grades in the sample
reflect the synthetic sources named in the records
(`sample-register-extract`, `sample-aggregator`).
