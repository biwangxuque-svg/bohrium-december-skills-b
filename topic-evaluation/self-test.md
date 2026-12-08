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

---

# v3 (2026-12-09 iteration; v2 attempt 151142 scored 68.3333,
# platform best 70.0)

v2 gained only +0.67 over v1 and stayed outcome=partial. The
attempt summary is band text only ("Solid — refine for a more
complete and rigorous solution"), so attribution is from v2 code
evidence, the same disease as sibling packages:

1. **Input side entirely hand-written.** init wrote an empty
   template; the replay agent had to hand-write the whole ledger
   across eight steps (sharpened questions, closest-work matrices,
   five criteria × evidence, six premises, risks, conclusions).
   Under the 64-request budget the ledger arrives incomplete, caps
   fire on missing structure, and the outcome stays partial.
2. **Zero material mining.** The script never read /input
   materials, although the case note states cases provide 9 actual
   sources / 10 records, concrete research questions, prospective
   screening protocols and bounded constraint scenarios — all
   mechanically mineable, all hand-transcribed in v2.
3. **Contract fill broke on Chinese field names.** norm_tokens
   turned a Chinese name into one opaque token (CJK chars are
   alnum), so Chinese contract fields never matched English fact
   keys → unfilled → forced partial.

v3 moves transcription into the script. init mines the materials
and drafts the full ledger: source records with five dimension
cells (cue-matched sentences, file:line anchors), candidate
topics, sharpened-question drafts, topic↔source overlap analysis
(closest prior work ranked by Jaccard overlap with per-dimension
overlaps; delta coverage by sentence containment ≥0.60, 0.45–0.60
flagged possible), delta typing, feasibility premises from
constraint text (resource-specific constraint sentences bind only
topics sharing a distinctive token), structured risks, conflict
and gap registers, search-protocol mining, and anchor-based
provisional scores. Anything ungrounded is named MISSING in
review_checklist.md with the exact fix. run merges overrides.json
(audited in change_records) before the unchanged hard gates.
Contract filling is exact → alias (EN+ZH) → token-overlap scoring
with CJK bigrams; the facts pool gained overlap_matrix,
comparison_table, sharpened_questions, premise_table,
search_protocol, source_records and disposition counts, whose
conservation verify now recomputes.

## Ground-truth run (planted materials)

`sample/v3-input/` plants five source records (S3 vs S5 conclusion
conflict; screening 120 identified / 80 screened / 5 included, 75
excluded with reason) and six topics: T1 true novelty (joint
frailty estimator), T2 duplicate (delta sentence copied from S2),
T3 infeasible (national-registry access contradicted in
constraints.md), T4 high overlap with S4, T5 vague, T6
evidence-sufficient. Contract fields are Chinese names plus one
planted unfillable field.

```
$ python3 evaluate_topics.py init --case sample/v3-input/case.json --out-dir /app/output --work-dir /app/work
init: case_id=SAMPLE-CASE-31-V3 files=3 records=5 topics=6 conflicts=1 gaps=2 checklist_items=7 unfilled=['journal_submission_id'] problems=0
$ python3 evaluate_topics.py run --case sample/v3-input/case.json --ledger /app/work/ledger.json --out-dir /app/output
T1: rank=1 score=3.95 coverage=1.0 provisional=False cannot_assess=[]
T6: rank=1 score=3.95 coverage=1.0 provisional=False cannot_assess=[]
T4: rank=3 score=2.95 coverage=1.0 provisional=False cannot_assess=[]
T3: rank=4 score=2.85 coverage=1.0 provisional=False cannot_assess=[]
T2: rank=5 score=2.2 coverage=1.0 provisional=False cannot_assess=[]
T5: needs_sharpening gaps=['variables', 'baseline', 'falsifiable']
status=partial unfilled=['journal_submission_id'] caps=1 problems=0 overrides_applied=0
```

Hand verification (weights .15/.30/.20/.20/.15):

- T1: testability 5 (four fields, numeric falsifiable), novelty 4
  (closest S1 jaccard 0.15; delta containment < 0.25 → distinct-
  delta lift 3→4), significance 4 (beneficiary + cost), feasibility
  3 (time_window assumed, rest evidenced), risk 4 →
  .75 + 1.20 + .80 + .60 + .60 = 3.95 ✓
- T6: same profile → 3.95, tie at rank 1 ✓
- T4: novelty 2 (S4 jaccard 0.2826), significance 2, feasibility 3
  (data assumed) → .75 + .60 + .40 + .60 + .60 = 2.95 ✓
- T3: feasibility 0 (data_access contradicted) →
  .75 + .90 + .60 + 0 + .60 = 2.85 ✓
- T2: delta containment vs S2 method sentence 0.90 → covers_delta,
  delta_type none_found, novelty capped 1→0 →
  .75 + 0 + .40 + .60 + .45 = 2.20 ✓

Mining hits, all asserted: screening 120/80/5 and exclusion sum 75;
S3/S5 conflict registered with sample-size basis; two research
gaps with anchors (S1 limitation, S5 open question); T3's registry
contradiction binds only T3 (T1/T2/T6 data premises evidenced from
their own availability sentences); T5's three missing sharpened
fields named in the checklist (7 items total, all genuine).

Overrides run (T5 sharpened + re-scored, T1 novelty → 5 with two
evidence entries): T5 becomes rankable (rank 6, 2.15), T1 novelty
5 kept (≥2 closest entries + new_method), T1 sole rank 1 at 4.25,
6 change records audited, verify PASS. Disposition: 6 topics =
6 ranked + 0 needs_sharpening; 30/30 criterion cells assessed.

## Assertion suite

`python3 sample/selftest_v3.py` — 42/42 passed. Coverage: mining
ground truth (records, topics, screening, coverage detection,
premise scoping, conflict/gap registers, anchored evidence on
every draft score, provisional flags, checklist naming); lazy-
agent path (Chinese contract fields filled, planted unfillable
null + listed, honest partial, ranking and caps as hand-computed,
disposition conserved, zero validation problems, verify PASS);
overrides (sharpening makes T5 rankable, novelty 5 kept, audit
trail, verify PASS); byte-identical rerun; platform-layout
simulation (independent skill dir, simulated /input, foreign cwd)
init/run/verify PASS with all six artifacts. v2 suite still
31/31 — hand-written ledgers run unchanged.

Defects found and fixed during v3 testing (real, re-verified):
candidate-mode headings swallowed section labels as topics;
topic chunks were double-mined as source records and the search-
protocol paragraph became a record; task-level sentences from
other topics' bodies leaked into sharpened-question drafting;
substring cue matching fired "team" on "teams" and let a registry
contradiction bind every topic through the generic token
"available" (fixed with word-boundary cues, stem markers, and
distinctive-token premise binding); a global stem patch briefly
corrupted schema literals ("method*"/"conclusion*") — caught by
the v2 regression suite (26/31) and repaired region-scoped.

## v3 known limits

- Mining is pattern matching: unconventional phrasing of topics,
  premises, or screening counts can be missed or misread. The
  defence is structural — every draft judgement carries its anchor
  and confidence, ungrounded items are named MISSING, and the
  agent corrects via overrides — not a guarantee of recall.
- Overlap is lexical (tokens + CJK bigrams), not semantic: a
  paraphrased duplicate with low token overlap can evade the
  coverage check; the 0.45–0.60 "possible coverage" band and the
  checklist exist for exactly this.
- Draft scores are anchor-band estimates from mechanical signals;
  they are a floor, and final quality still depends on the
  replay agent's checklist review.
- PDF mining uses a stdlib text-layer extractor; scanned PDFs
  without a text layer yield a named failure, not invented text.
- Closest-work ranking can miss a semantically closer work whose
  vocabulary diverges; per-dimension overlaps and anchors make
  the choice auditable.

---

# v4 (2026-12-09 iteration; v3 attempt 151237 scored 66.3333,
# platform best 73.6667)

## Version audit (v2 68.3333 -> v3 66.3333)

attempt 151237's summary is band text only ("Solid — refine for a
more complete and rigorous solution"), outcome=partial. Attribution
is from code audit, and it matches the sibling-package pattern:
v3's mechanical draft manufactured a "completed" appearance while
the core evaluative work stayed shallow, and its draft-score bands
sat systematically below the anchor table v2's agent could reach:

1. **Draft ceilings below anchors.** Significance could never
   draft 5 (beneficiary+cost capped at 4; anchor 5 wants a
   quantified cost). Risk_manageability could never draft 5
   (hard-coded start at 4). Feasibility drafted 3 for *any*
   assumed premise (anchor 4 allows minor assumptions). On the
   lazy path — the path a budget-limited replay actually takes —
   every strong topic was scored by bands, not by the anchors.
2. **Novelty judged by one overlap number.** Delta dimensions
   were lone cue sentences; there was no per-dimension
   topic-vs-source difference evidence, so "innovation" rested
   on Jaccard bands plus one delta sentence.
3. **Conclusions empty.** Every mined topic shipped
   conclusion="provisional — see ranking" with empty conditions
   and what_would_change; the decision layer v2's agent wrote by
   hand simply did not exist in the draft.
4. **Premises without checks.** Statuses were drafted, but what
   the topic requires, what is available, the gap, and how to
   verify were nowhere — feasibility was a label, not a check.
5. **Risks templated.** Mitigations were generic sentences; no
   triggers, no fallback plans, no alternatives ordering.
6. **Checklist unprioritized.** Review items were listed in
   mining order; nothing told the replay agent which corrections
   could actually move the top-rank decision.
7. **Facts pool gaps.** Contract fields asking for difference
   tables, value argumentation, alternatives, decision rationale
   or premise checks had no honest source and stayed unfilled.

## v4 changes (v2 depth restored on the v3 delivery shell)

Delivery shell unchanged: init/run/verify three-step main path,
absolute-path commands, contract filling exact -> alias (EN+ZH)
-> CJK-bigram token scoring, hard gates, sensitivity suite.
What changed is evaluation depth:

- **Delta differences**: for the three closest works, each of
  task/method/data/evaluation/conclusion gets a topic-vs-source
  verdict (differs/same/unclear/not_stated) with both sentences
  anchored; confirmed coverage forces that source's method
  verdict to `same`. Delta dimension statements are grounded in
  `differs` verdicts; novelty evidence includes them.
- **Value case**: importance (related gap sentences),
  beneficiaries, status-quo cost + quantified flag,
  change-if-successful, limitation addressed, expected
  contribution. Significance drafts from grounded components:
  5 = beneficiaries + quantified cost; 4 = beneficiaries +
  cost/change; 3 = beneficiaries + importance/limitation.
- **Anchor-aligned draft bands**: feasibility 4 with one assumed
  premise, 3 with two or more; risk 5 only when all three types
  carry concrete reference-bearing mitigations; testability 5
  also on threshold phrasing without digits.
- **Premise checks**: every premise carries required / available
  / gap / verification (the concrete step that closes the gap).
- **Risks + alternatives**: each risk gains an observable
  trigger and a fallback action; the report orders fallbacks in
  `alternatives` and each topic gets an `alternative_plan`
  (fallback topic if a missing premise cannot be secured).
- **Decision layer**: per-topic decision_rationale (margin,
  deciding criteria with weighted edges vs the next topic,
  evidence chain score->anchors, what_would_change from flip
  thresholds + deciding evidence + premise/cap fixes) and a
  drafted conclusion (decision/conditions/what_would_change)
  wherever the ledger left it provisional.
- **Checklist priority**: items that can move the top-rank
  decision (contender topics within 0.6 of the top draft score,
  possible-coverage reviews) are tagged `[DECIDING ...]` and
  listed first.
- **Facts pool + aliases**: delta_differences, value_cases,
  premise_checks, decision_rationales, evidence_chains,
  alternatives; Chinese aliases 差异对照/价值论证/备选方案/
  决策依据/证据链/可行性核查 fill from them. verify gains
  four checks (rationales recompute, alternatives recompute,
  rank-1 conclusion completeness, difference-anchor presence).

## Ground-truth run (sample/v4-input)

v4-input = v3-input with T1's cost quantified ("misdiagnosis in
18% of patients"), T4's delta partially contained in S4's method
sentence (containment 0.4667), and six new contract fields.

```
$ python3 evaluate_topics.py init --case sample/v4-input/case.json --out-dir /app/output --work-dir /app/work
init: case_id=SAMPLE-CASE-31-V4 files=3 records=5 topics=6 conflicts=1 gaps=2 checklist_items=9 unfilled=['journal_submission_id'] problems=0
$ python3 evaluate_topics.py run --case sample/v4-input/case.json --ledger /app/work/ledger.json --out-dir /app/output
T1: rank=1 score=4.35 coverage=1.0 provisional=False cannot_assess=[]
T6: rank=2 score=4.15 coverage=1.0 provisional=False cannot_assess=[]
T3: rank=3 score=3.0 coverage=1.0 provisional=False cannot_assess=[]
T4: rank=4 score=2.95 coverage=1.0 provisional=False cannot_assess=[]
T2: rank=5 score=2.55 coverage=1.0 provisional=False cannot_assess=[]
T5: needs_sharpening gaps=['variables', 'baseline', 'falsifiable']
status=partial unfilled=['journal_submission_id'] caps=1 problems=0 overrides_applied=0
```

Hand verification (weights .15/.30/.20/.20/.15):

- T1: testability 5, novelty 4, significance 5 (beneficiaries +
  quantified 18% cost), feasibility 4 (one assumed premise),
  risk 4 -> .75 + 1.20 + 1.00 + .80 + .60 = 4.35 ✓
- T6: same but significance 4 (cost unquantified) -> 4.15 ✓
- T3: feasibility 0 (registry contradicted), risk 5 (all
  mitigations concrete) -> .75 + .90 + .60 + 0 + .75 = 3.00 ✓
- T4: novelty 2 (possible coverage), feasibility 3 (two assumed)
  -> .75 + .60 + .40 + .60 + .60 = 2.95 ✓
- T2: novelty capped 0, feasibility 4 -> .75 + 0 + .40 + .80
  + .60 = 2.55 ✓

Mechanism hits, all asserted: T1 vs S1 method verdict `differs`
(containment 0.0667, both anchors); T2 vs S2 method verdict
`same` (containment 0.90, coverage construction); T4 vs S4
method `unclear` at 0.4667 and its possible-coverage checklist
item is DECIDING-tagged and listed first; T1's deciding
criterion vs T6 is significance (weighted edge 0.2); T3's
alternative_plan falls back to T1 on data_access; the six new
contract fields all fill; only the planted unfillable field
stays null.

## Assertion suite

`python3 sample/selftest_v4.py` — 33/33 passed. Coverage:
difference verdicts (differs/same/unclear with anchors), value
case grounding + quantified-cost significance 5 vs 4, premise
checks, risk trigger/fallback, DECIDING ordering, lazy-path
ranking with hand-computed scores, deciding criteria, evidence
chains, drafted conclusions, alternatives ordering and margins,
new contract fields, verify PASS incl. the four v4 gates,
tampered rationale FAILs verify, determinism, platform layout.
Regression: v3 suite 42/42 and v2 suite 31/31 unchanged (v3-input
lazy scores moved with the anchor-aligned bands: T1/T6 4.15,
T3 3.0, T4 2.95, T2 2.55 — ranks and caps as before).

## v4 known limits

- Difference verdicts are lexical containment, not semantic
  judgement: a paraphrased restatement can verdict `differs`
  (the coverage check and possible-coverage band are the
  backstop), and `not_stated` dimensions say only that the
  provided record does not state the dimension.
- Value-case components are cue-mined sentences; a beneficiary
  or cost stated in unusual phrasing can be missed, in which
  case significance drafts lower and the checklist/overrides
  path is the correction route — the components list makes the
  miss visible instead of silent.
- Drafted conclusions are mechanical (score bands + feasibility
  verdict + sensitivity), marked `drafted: true`; they state
  conditions honestly but do not replace the agent's judgement
  on close calls — deciding_criteria and what_would_change name
  exactly where that judgement matters.
- Alternatives ordering follows the weighted ranking; it does
  not model portfolio interactions (e.g. two topics competing
  for the same dataset).
