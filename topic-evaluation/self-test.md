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


---

# v2 (2026-12-08 iteration; v1 attempt 150864 scored 67.6667)

v1 gaps closed in v2: the script never read `/input/case.json` or
wrote `result.json` (contract completeness rested on the replay
agent hand-assembling JSON); bad input exited 2 with zero artifacts;
only novelty had written anchors; feasibility premises, risk
probability/impact/mitigation, closest-prior-work matrices,
conflicting evidence, research gaps and screening counts were
prose-only; sensitivity was single-weight perturbations only; no
verify gate. v2 adds `init`/`run`/`verify` modes with contract
injection (exact -> alias -> token fill; unfilled fields stay null,
are listed, and force `partial`), mechanical caps, structured
ledger fields, flip thresholds, Pareto dominance, deciding-evidence
thresholds, and a verify gate that recomputes everything from the
delivered ledger.

## Ground-truth run (planted topics)

`sample/ledger-v2.json` plants six topics: GT1 true novelty
(new_method, 3 closest works, none covers), GT2 duplicate (agent
claims novelty 4 with delta_type none_found; closest work covers
the delta), GT3 infeasible (data_access premise missing, claims
feasibility 5), GT4 high scoop risk (high/high, no mitigation,
claims risk 4), GT5 vague (no variables/baseline/falsifiable),
GT6 missing novelty evidence (all other scores 5).

```
$ python3 evaluate_topics.py run --case sample/case.json --ledger sample/ledger-v2.json --out-dir sample/out-v2
GT6: rank=1 score=5.0 coverage=0.7 provisional=True cannot_assess=['novelty']
GT1: rank=2 score=4.45 coverage=1.0 provisional=False cannot_assess=[]
GT4: rank=3 score=3.3 coverage=1.0 provisional=False cannot_assess=[]
GT3: rank=4 score=3.15 coverage=1.0 provisional=False cannot_assess=[]
GT2: rank=5 score=2.45 coverage=1.0 provisional=False cannot_assess=[]
GT5: needs_sharpening gaps=['variables', 'baseline', 'falsifiable']
status=partial unfilled=['journal_submission_id'] caps=3 problems=0
```

Hand verification (weights .15/.30/.20/.20/.15):

- GT1: .15·5 + .30·5 + .20·4 + .20·4 + .15·4 = 4.45 ✓
- GT2: novelty capped 4→0 (none_found): .15·4 + 0 + .20·3 +
  .20·4 + .15·3 = 2.45 ✓
- GT3: feasibility capped 5→2 (missing data premise):
  .15·4 + .30·3 + .20·4 + .20·2 + .15·3 = 3.15 ✓
- GT4: risk capped 4→2 (high/high, no mitigation):
  .15·4 + .30·4 + .20·3 + .20·3 + .15·2 = 3.30 ✓
- GT6: novelty excluded, renormalized:
  (.15·5 + .20·5 + .20·5 + .15·5) / .70 = 5.00, coverage 0.70 ✓

Sensitivity findings (real): GT1 Pareto-dominates GT3 and GT4 on
all common criteria; GT4 does not dominate GT3; the GT3/GT4 order
reverses if the significance weight is multiplied by 1.75 (analytic
check: (2.35+0.8m)/(0.8+0.2m) = (2.7+0.6m)/(0.8+0.2m) at m=1.75);
GT6's deciding evidence: a novelty score of 3.1667 would tie GT1
((3.5+0.3x)/1.0 = 4.45), so GT6 stays rank 1 iff its eventual
novelty score is ≥ 3.17. Adjacent margin GT6−GT1 = 0.55.

`verify` on the delivered set: 15 PASS lines, `SELF_CHECK: PASS`.
Tampering one delivered weighted score (4.45 -> 9.99) makes verify
FAIL on score recompute. The deliberately unfillable contract
field `journal_submission_id` stays null, is listed in
`unfilled_contract_fields`, and forces `status: partial` — with
`sample/case-clean.json` (same ledger, no unfillable field) the
status is still partial, solely because GT6's ranking is
provisional; that is the honest state, not a defect.

## Assertion suite

`python3 sample/selftest_v2.py` — 31/31 passed. Coverage: planted
ranking and hand-computed scores; the three caps and no others;
GT1 novelty 5 legitimately kept; GT6 cannot_assess not zeroed;
dominance pairs; flip threshold ≈ ×1.75; deciding-evidence
threshold 3.1667; negative gates (evidence-free score ->
cannot_assess + problem; covers_delta caps 5->2; new_population 5
without nonobvious_argument caps at 3); init writes a
contract-complete provisional set; run fills all but the planted
unfillable field; verify PASS on the honest partial and FAIL on a
tampered score; missing ledger still yields a partial set with
exit 0; byte-identical rerun.

## Platform-layout simulation

Package copied to an independent skill dir, case placed at a
simulated `/input`, commands run verbatim from a different working
directory (init -> run -> verify): all PASS, six artifacts
delivered (`result.json`, `report.json`, `ledger.json`,
`evaluation.md`, `comparison.md`, `evidence_matrix.md`),
`result.json` keys = the 10 contract fields + case_id + status +
unfilled_contract_fields.

## v1 regression under v2 gates (intentional changes)

Legacy CLI still runs the v1 samples. Under v2 hard gates the v1
main sample now yields T3 3.2143 (rank 1, provisional), T1 3.20,
T2 3.05, exit 0, problems=0, with four audited caps: T1 novelty
4->2 (no closest-prior-work list on record), T1 feasibility 4->3
and T3 feasibility 5->3 (premises not itemized), T3
risk_manageability 4->3 (unstructured string risks). These caps
are the rigor upgrade working as designed: v1's prose-only
structures no longer earn full marks. The v1 negative sample now
converts V2's evidence-free novelty 5 to cannot_assess (coverage
0.50, provisional) with problems=1 and exit 1 — stricter than v1,
which displayed the invalid score; V1 still needs_sharpening with
the same three gaps.

## v2 known limits

- Caps enforce structure, not truth: a closest-prior-work list can
  be present yet miss the truly closest work; evidence locators
  make that auditable but the driver cannot judge semantic
  support.
- Contract filling is name-semantic (exact -> alias -> token);
  a contract field whose name shares no token with any computed
  fact stays honestly unfilled.
- Flip thresholds move one weight at a time; joint perturbations
  can flip earlier, so thresholds are an upper bound on stability.
- Scores remain ordinal 0-5 judgements treated as interval values;
  anchors for all five criteria are now written out in SKILL.md,
  and near-ties should be read with margins and flip thresholds.
