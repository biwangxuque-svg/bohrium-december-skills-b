# Self-test — search-coverage-omission-analysis

Sample data in `sample/` (constructed for this test, clearly
synthetic): a frozen reference set of 18 raw items for the question
"Does simulation-based training improve clinical skills?", audited
against three sources (PubMed / Embase / Scholar, all 2015–2026,
English-only, title+abstract fields). Planted cases:

- Hits: S01 (all three sources), S02 (PubMed+Embase), S03 (PubMed
  only), S04 (Embase only), S05 (Scholar only), S17
  (PubMed+Scholar); S06 = approximate hit in Embase (preprint DOI,
  title punctuation variant, year +1, same author).
- One planted miss per cause class: S07 date window (2012),
  S08 language (zh), S09 source gap (indexed only in CNKI),
  S10 terminology ("digital twin / virtual patient" absent from
  query blocks), S11 field restriction (terms only in full text),
  S12 controlled vocabulary (MeSH "Digital Twins" not queried),
  S13 identifier anomaly (same-title record by a different author
  in Scholar), S18 query logic (matches the "case report" NOT
  exclusion), S14 no diagnostic metadata at all.
- Denominator traps: S15 retracted (retrieved by PubMed, must not
  count), S16 duplicate export of S01 (resolver-prefixed DOI).
- Non-seed records X1–X7 planted across sources for overlap and
  capture-recapture. Backward citation chasing recovers S10.

## Run

```
$ python3 coverage_analysis.py sample/input.json \
    --out sample/coverage_result.json --md sample/coverage_report.md
{"case_id": "sample-coverage-001", "eligible_denominator": 16, "combined_seed_hits": 7, "combined_seed_recall": 0.4375, "missed_seeds": ["S07", "S08", "S09", "S10", "S11", "S12", "S13", "S14", "S18"], "adjudication_queue": 1}
```

## Checks

1. **Denominator integrity**: 18 raw → 17 after DOI dedup (S16
   merged into S01) → **16 eligible** (S15 retracted excluded but
   listed). S15 is retrieved by PubMed yet correctly contributes
   nothing to recall. ✔
2. **Coverage**: combined recall **7/16 = 0.4375**, omission
   0.5625. Per source: PubMed 4/16 = 0.25, Embase 4/16 = 0.25,
   Scholar 3/16 = 0.1875. Adjudication upper bound (S13
   candidate confirmed): 8/16 = 0.5 — reported as an interval,
   not merged into the headline number. ✔
3. **Tiered matching**: S06 matched Embase record B-006 via
   `approx_title_author_year` (different DOI, title variant,
   year 2022 vs 2021). S13's same-title Scholar record C-013x
   (different author, year 2018 vs 2023) did **not** count as a
   hit; it sits in the adjudication queue with title Jaccard 1.0
   and the failed rule named. ✔
4. **Miss classification**: all nine planted misses classified to
   their planted primary cause — S07 M4, S08 M5, S09 M6, S10 M1,
   S11 M3, S12 M2, S13 M7, S18 M8 (with M1 contributing), S14 M10
   with an evidence-needed list instead of a guessed cause. ✔
5. **Unique contributions / leave-one-out**: PubMed uniquely
   contributes S03, Embase S04+S06, Scholar S05; leave-one-out
   losses 0.0625 / 0.125 / 0.0625 — Embase is the least
   replaceable source on known items despite tying PubMed on
   raw recall. ✔
6. **Overlap**: PubMed×Embase record intersection 4, union 13,
   Jaccard 0.3077, seed intersection 2; Embase×Scholar Jaccard
   0.2308. Total unique records 16 vs 25 raw returned — summing
   raw counts would overstate yield by 56%. ✔
7. **Saturation**: PubMed → recall 0.25; +Embase → 0.375
   (+S04, S06); +Scholar → 0.4375 (+S05). Marginal seed yield is
   still positive at the third source, so the report does not
   claim saturation. ✔
8. **Capture-recapture**: PubMed×Embase all-records Chapman
   estimate 17.0 (95% CI 13–23.8), estimated unseen 4.0;
   Embase×Scholar 19.2 (13–29.1), unseen 6.2 — reported as a
   range with assumptions and the positive-dependence
   downward-bias warning. Seed-hits-only diagnostic estimates
   (7.3 / 5.7 / 9.0 vs true eligible 16) visibly diverge,
   demonstrating on known data why the estimator must not be
   read as a precise total. ✔
9. **Citation chasing**: backward chasing examined 2 candidates,
   recovered missed seed S10; forward recovered none. S10's
   recovery is logged as proof the database query missed a
   retrievable item (terminology cause), not silently added to
   database recall. ✔
10. **Remediation ranking**: nine actions, one per cause, each
    with known-seed yield 1 and the extrapolation warning
    attached. (On this sample all yields tie; ranking order
    then follows cause priority.) ✔
11. **Simple ID-set form**: `{"sources":{"A":["s1","s2","x1"],
    "B":["s2","s3","x2"]},"seeds":["s1".."s4"]}` → recall 0.75,
    missed `["s4"]`, Chapman 7.0. ✔
12. **Split-files mode** (`--sources` + `--seeds`): identical
    coverage/overlap/capture-recapture numbers; query-dependent
    diagnoses (M1/M2/M8) require the combined input's `queries`
    section and degrade to M10 without it — by design, since
    the evidence is absent. ✔
13. **Zero overlap**: capture-recapture returns
    `{"estimable": false, "reason": "zero overlap..."}` instead
    of a fabricated number. ✔
14. **Empty input**: exit 0, denominator 0, recall `null`
    (not 0.0, not a crash). ✔
15. **Determinism**: re-running produces byte-identical JSON and
    Markdown outputs (SHA-256 equal). ✔

## Known limits of the sample

The sample is small and fully synthetic; it validates mechanics
(matching tiers, denominator handling, classification gating,
arithmetic), not performance on real database exports. Cause
classification quality on real cases depends on diagnostic
metadata (indexing, term locations) that real exports often
lack — those items correctly land in M10 with evidence requests.
Approximate matching can false-positive on distinct papers with
near-identical titles by the same author in adjacent years; the
skill's Step 8 audit exists for that reason.
