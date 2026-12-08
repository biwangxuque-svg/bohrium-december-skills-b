# Self-test — trend_analysis.py on the synthetic sample

Sample: `sample/make_sample.py` (seed 20261208) generates 453
synthetic bibliometric records, 2016–2025, with planted structure.
**Synthetic data: it verifies mechanics, not facts about any field.**

Planted trajectories:
- `quantum machine learning`: ~absent until 2022, burst 2023–2025
- `expert systems`: strong early, fades after 2020
- `graph neural networks`: steady growth
- `federated learning`: rises 2018–2021, plateaus
- rename: `neural architecture search` (2017–2021) → `automl`
  (2022–2025), same line of work
- `case-based reasoning`: 2016–2019 only

## Run

```
cd sample && python3 make_sample.py
cd .. && python3 trend_analysis.py sample/records.json \
    --config sample/config.json \
    --out-json sample/trend_tables.json --out-md sample/trend_report.md
→ records=453 rejected=0 terms=13
  stages={'emerging': 1, 'growing': 4, 'mature/stable': 3, 'declining': 5}
  inflections=0
```

## Real outputs (from sample/trend_report.md)

Yearly volume rises 29 → 61 (CAGR 0.0861); no candidate inflections
(the planted corpus grows monotonically — correct negative).

Term bursts (recent window 2023–2025, baseline 2016–2022; rates are
per-record shares, so corpus growth alone cannot create a burst):

| term | burst | ratio | stage | planted truth |
|---|---|---|---|---|
| quantum machine learning | +0.1412 | 8.989× | emerging | emerging ✓ |
| graph neural networks | +0.0562 | 1.23× | growing | steady growth ✓ |
| federated learning | +0.0504 | 1.366× | growing | rise+plateau (share still rising into recent window; see note) |
| automl (merged) | +0.0046 | 1.048× | mature/stable | one renamed line ✓ |
| case-based reasoning | −0.0565 | 0.0× | declining | abandoned ✓ (also flagged abandoned-topic candidate, last seen 2019) |
| expert systems | −0.1614 | 0.154× | declining | declining ✓ |

**Rename counterfactual** (same data, empty config, no aliases):
`automl` reads as emerging (burst +0.0823, ratio 5.66×, first 2021)
and `neural architecture search` as declining to zero (ratio 0.0×)
— a fabricated birth and death from one rename. With the alias
table (22 merges logged), the merged line is mature/stable at
1.048×. This is the exact failure mode SKILL.md Step 3 exists to
prevent, demonstrated on demand.

**Share vs absolute divergence** (honest wrinkle): `deep learning`
is staged declining (burst −0.0439) because its *share* of a growing
corpus falls, while its absolute count rises (8→13/yr planted).
The stage label is share-based by design; SKILL.md Step 5 requires
pairing every stage with absolute counts precisely so this is not
misreported as shrinkage. The report prints both.

Concentration: venue HHI 0.1267 (top: NeurIPS 15.2%), author HHI
0.0259 — no single-venue/group artifact in the synthetic corpus.

Representatives: emerging stage picks P126 (2023, velocity 66.3,
highest velocity), P121 (2018, earliest/originator candidate),
P148 (2025, frontier marker) — three different papers by three
different criteria, none chosen by raw citation total alone.

Gap candidates: 20 unexplored-intersection candidates (e.g.
quantum machine learning × expert systems, 0 co-occurrences) and 1
abandoned-topic candidate — all labelled candidates, with the
exclusion-evidence requirement printed in the report.

## Defects found and fixed during testing

1. Co-occurrence lookup used burst-order term pairs while storage
   used alphabetically sorted pairs → false zero-intersections
   (e.g. graph neural networks × deep learning reported 0 despite
   planted co-occurrence). Fixed by normalizing pair order; after
   the fix, genuinely co-occurring pairs disappear from the list.
2. Empty-records input crashed the Markdown renderer (missing
   window keys). Fixed: empty paths return complete zeroed
   structures; renderer completes with an honest zero report.

## Edge cases verified

- Determinism: re-run produces byte-identical JSON and Markdown
  (`diff` clean).
- Bad year (`"unknown"`): record rejected into the problems list
  with id and value; run completes on the remainder.
- Empty records list: zeroed report, exit 0.

## Known limits (stated, not hidden)

- Burst/stage thresholds are conventions, not laws; the config used
  is echoed in every output so judgments can be re-cut.
- Citation velocity only partly corrects age bias; very recent
  papers have unstable velocities (the synthetic leaders skew old
  because planted citations grow with age).
- Gap candidates from co-occurrence absence are weak signals in
  sparse corpora — many pairs never co-occur by chance. They are
  candidates for the Step 7 exclusion procedure, never claims.
- The script does not judge semantic term relations; alias merges
  must be justified by the agent from the materials (Step 3).
