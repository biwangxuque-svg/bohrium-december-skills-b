# Self-test — topic-evaluation

All samples are constructed to exercise the ledger mechanics.
Sources S1–S6 in the samples are fictional placeholders, labelled
as such in `sample/ledger.json`; they are not real literature
evidence and no real novelty claim rests on them.

## Run 1 — main sample (3 candidates, one missing novelty evidence)

Command:

```
python3 evaluate_topics.py sample/ledger.json --out sample/report.json --md sample/comparison.md
```

Real output (exit 0):

```
T1: rank=1 score=4.0 coverage=1.0 provisional=False cannot_assess=[]
T3: rank=1 score=4.0 coverage=0.7 provisional=True cannot_assess=['novelty']
T2: rank=3 score=3.05 coverage=1.0 provisional=False cannot_assess=[]
flips=0 problems=0
```

Hand verification of the weighted means (weights testability .15,
novelty .30, significance .20, feasibility .20,
risk_manageability .15):

- T1: .15·5 + .30·4 + .20·4 + .20·4 + .15·3 = 4.00 ✓
- T3: novelty missing → excluded, renormalized:
  (.15·4 + .20·3 + .20·5 + .15·4) / .70 = 2.80 / .70 = 4.00 ✓
  (Had the missing criterion been zeroed, T3 would score 2.80 —
  the exact distortion the exclusion rule exists to prevent.
  Instead T3 ties T1 **provisionally**, coverage 0.70.)
- T2: .15·4 + .30·2 + .20·4 + .20·3 + .15·3 = 3.05 ✓

Sensitivity (10 single-weight perturbations, ×0.8 / ×1.25): no
pairwise rank flips, but the T1 = T3 base tie breaks under 8 of
10 perturbations in both directions — reported in
`sample/comparison.md` as "the tie is weight-dependent, not a
finding". T2 is rank 3 under every perturbation (rank range
3–3). This is the intended behaviour: the script refuses to
present a weight artefact as a decision.

Evaluation excerpt (from `sample/comparison.md`): T3's
improvement suggestion names the exact evidence that would lift
its provisional status — a closest-prior-work comparison of
graph vs spectral features on the same rigs.

## Run 2 — negative paths

Command:

```
python3 evaluate_topics.py sample/ledger-negative.json --out sample/report-negative.json --md sample/comparison-negative.md
```

Real output (exit 1):

```
V2: rank=1 score=4.5 coverage=1.0 provisional=False cannot_assess=[]
V1: needs_sharpening gaps=['variables', 'baseline', 'falsifiable']
flips=0 problems=1
```

- V1 ("AI for better healthcare", only an object given) is
  flagged `needs_sharpening` with the three missing fields named
  and excluded from the ranking — not scored as-is.
- V2's novelty score of 5 carries an empty evidence list; the
  validator records it as a problem ("score without evidence
  references") and the run exits 1. The score is still shown so
  the defect is visible, but the run is marked invalid — a
  reviewer cannot mistake it for a clean result.

## Determinism

Re-running Run 1 produces byte-identical `report.json` and
`comparison.md` (verified with `diff`).

## Defects found during testing (fixed, then re-verified)

1. Topics with full coverage were flagged `provisional` because
   normalized weights summed to 0.9999999999999999. Fixed with
   an epsilon comparison; T1/T2 now correctly report
   `provisional=False`.
2. Base ties that broke under weight perturbation were not
   reported (the flip test required a strict sign change).
   Added explicit tie-break reporting; the T1 = T3 tie now
   shows all 8 breaking scenarios.

## Known limits (stated, not hidden)

- The script checks ledger mechanics (evidence presence,
  sharpening completeness, arithmetic, sensitivity). It cannot
  judge whether a cited passage really supports a score, or
  whether the closest prior work was actually the closest —
  that is the agent's Step 3 work, and the ledger makes it
  auditable by forcing source+locator on every score.
- Sensitivity perturbs one weight at a time; joint perturbations
  can move ranks further. Rank ranges are therefore a lower
  bound on instability, and the report says so implicitly by
  naming the perturbation scheme.
- Scores are ordinal 0–5 judgements treated as interval values
  for ranking; the anchors in SKILL.md keep the meaning of each
  step explicit, and ties/near-ties should be read with the
  sensitivity output, not the raw decimals.
