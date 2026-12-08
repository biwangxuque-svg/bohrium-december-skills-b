---
name: research-topic-novelty-evaluation
description: Evaluate research-topic candidates for novelty and worth in a checkable way — sharpen each candidate into a testable question (object, variables, baseline, falsifiable condition) before scoring, assess novelty against the closest prior work with the delta typed (new question / new method / new population / new combination / conclusion revision), judge significance and feasibility from stated evidence and constraints, keep a risk register, rank comparatively with criteria and weights declared before scoring, and report "cannot assess" wherever evidence is missing instead of guessing a score. Use when topics must be compared or a single topic vetted before committing resources.
---

# 科研选题与创新性评估 — Research Topic & Novelty Evaluation

A topic evaluation is only useful if a reader can re-derive every
judgement from the evidence cited for it. Three failure modes make
topic evaluations worthless, and this skill blocks them mechanically:
"we found nothing" reported as "nobody has done this"; an old method
in a new setting reported as a methodological innovation; and a
feasibility verdict with no stated premises. The bundled driver
(`evaluate_topics.py`, Python 3 stdlib only) enforces the gates:
scores without evidence are invalid, novelty is capped by coverage
and delta type, feasibility is capped by unitemized/missing
premises, unmitigated high risks cap the risk score, and missing
evidence is excluded-and-renormalized, never zeroed.

## Runtime contract

- Inputs: `/input/case.json` and `task.md`, plus the candidate
  topics and materials the case provides (literature sets, search
  records, proposal drafts, constraint scenarios). Read the actual
  files; never infer content from labels or filenames. Distinguish
  organizer-provided source records from anything you generate.
- Skill dir: `SKILL_DIR=/skills/weekly-skill`. Work under
  `/app/work`. Deliver under `/app/output/`: `result.json`
  (case_id + every output_contract field), `evaluation.md`,
  `comparison.md`, `evidence_matrix.md`, `report.json`,
  `ledger.json`.
- Budget: 64 requests / 900 s. Write the provisional artifact set
  first (Step 0), then improve incrementally. Honest status always:
  `completed`, or `partial` with named limits. Never fabricate
  literature, prior-work findings, scores, or feasibility premises.
  "Not found in the provided materials" is reported as exactly
  that, with the search scope stated — never as "does not exist".

## Step 0 — Write the provisional artifact set (do this first)

Run exactly:

```
python3 /skills/weekly-skill/evaluate_topics.py init --case /input/case.json --out-dir /app/output --work-dir /app/work
```

This reads the case, writes a contract-complete provisional
`result.json` (every output_contract field present; unfilled fields
listed in `unfilled_contract_fields`), stub markdown artifacts, and
drops `ledger.template.json` into `/app/work`. From this point the
output dir is never empty, whatever happens later.

## Step 1 — Inventory topics and declare criteria before scoring

1. Read `/input/case.json`, `task.md`, and every material file.
   List every candidate topic exactly as given, with its source in
   the materials. Note what evidence accompanies each (literature
   set, prior-work notes, constraints) and what is absent.
2. Copy the template to the working ledger:
   `cp /app/work/ledger.template.json /app/work/ledger.json`
3. Declare criteria and weights in the ledger **before** scoring
   any topic. Default: testability 0.15, novelty 0.30,
   significance 0.20, feasibility 0.20, risk_manageability 0.15.
   Adjust only with a stated reason tied to the case; log any
   mid-run change with its effect on the ranking.
4. Fill `evidence_scope`: the sources that count as the literature
   basis (ids, descriptions, date ranges) and the search protocol
   actually used (databases, queries, screening counts:
   identified / screened / included / excluded_with_reasons —
   exclusion counts must sum to screened − included). Novelty is
   always relative to this scope; say so wherever a novelty claim
   appears.

## Step 2 — Sharpen each topic into a testable question

For every candidate, fill `sharpened_question` with four fields:

- **object**: the population/system/material studied, bounded.
- **variables**: what is varied or measured, and the outcome.
- **baseline**: the comparator the claim must beat (existing
  method, current practice, null).
- **falsifiable**: the concrete result that would make the
  central claim fail.

A topic missing any field is flagged `needs_sharpening` by the
driver and excluded from ranking — never score it as-is. If the
materials contain the missing information, fill the field from
there and cite it; do not invent it. Offer the sharpening as an
improvement suggestion instead.

## Step 3 — Novelty against the closest prior work

For each sharpened topic:

1. Identify the 2–4 **closest prior works** in the evidence scope
   (same task first, then same method, then same population).
   Record each in `closest_prior_work` with task / method / data /
   evaluation / conclusion cells, `comparable` (false + reason
   when a cell cannot be compared), and `covers_delta` (true +
   `coverage_locator` when the work already contains the claimed
   delta — check method, appendix, and ablations, not just the
   abstract).
2. State the **delta** in one sentence plus its method / data /
   conclusion dimensions. Type it: `new_question`, `new_method`,
   `new_population`, `new_combination`, `conclusion_revision`, or
   `none_found`. A scenario transfer is `new_population`, never a
   method innovation. A `new_population`/`new_combination` delta
   scored ≥ 4 requires a `nonobvious_argument` (why the transfer
   or pairing is non-obvious or newly enabling), or the driver
   caps novelty at 3.
3. Register conflicting evidence in `conflicting_evidence`
   (both sources, the conflict, the resolution, and its basis —
   score to the stronger, more direct source). Register research
   gaps in `research_gaps`, each with evidence references.
4. Search discipline: an empty result supports only "no prior
   work found within <scope>". Novelty ≥ 3 with no
   closest-prior-work entry on record is capped at 2 by the
   driver; novelty 5 requires ≥ 2 closest entries and delta type
   new_question / new_method / conclusion_revision.

## Step 4 — Significance, feasibility premises, risk register

- **Significance**: argue from the materials — who has the
  problem, how it is currently handled, what changes if the topic
  succeeds. Importance asserted without a source is labelled
  `kind: "inference"` in its evidence entry and graded lower.
- **Feasibility**: fill `feasibility_premises` for all six
  premise types (data_access, compute, equipment, time_window,
  skills, ethics_compliance). Each is `evidenced` (with source +
  locator + claim), `assumed` (stated assumption), or `missing`.
  The driver caps the feasibility score: any `missing` → ≤ 2,
  any `assumed` → ≤ 4, premises not itemized → ≤ 3. The verdict
  is conditional ("feasible if …"), never a bare "feasible".
- **Risks**: fill structured risk entries (`type`, `description`,
  `probability`, `impact`, `mitigation`). The types `scoop`,
  `dead_end`, and `method` are mandatory. A high-probability,
  high-impact risk with no mitigation caps risk_manageability
  at 2; write "none identified" only when true, and expect the
  cap. Unstructured string risks cap the score at 3.

## Step 5 — Score with evidence (anchors are mandatory)

Score each criterion 0–5, or `null` = cannot assess. Every score
entry carries ≥ 1 evidence reference (`source`, `locator`,
`claim`, `kind`: fact / inference / unknown). A score with no
usable evidence is invalid — the driver converts it to
cannot_assess and records a validation problem. Missing evidence
is excluded and weights renormalize; coverage < 1 makes the rank
provisional. Never score missing evidence as 0.

Anchors (claim the anchor your evidence supports; the driver
records the anchor text for the effective score):

| Score | testability | novelty | significance | feasibility | risk_manageability |
|---|---|---|---|---|---|
| 5 | All four fields specified and checkable | New question/method; closest work separated; coverage checked | Named beneficiaries, quantified status-quo cost | Every premise evidenced | All three risk types assessed with concrete mitigations |
| 4 | Four fields present, one broad | Clear named delta; neighbours compared; no coverage in scope | Clear beneficiary and change-if-successful, sourced | Premises evidenced or minor assumptions | Main risks identified; largest mitigated |
| 3 | Three fields solid; test designable | Real incremental delta with stated reason it matters | Plausible importance, partly inferred | Feasible under named assumptions | Risks listed; mitigations partial |
| 2 | Two fields missing or circular | Delta mostly covered / routine transfer | Importance generic; beneficiary unclear | A premise missing; feasible only if it materializes | High/high risk without mitigation |
| 1 | Slogan; no failure condition | Claimed delta contradicted by prior work | No stated consequence of success | Multiple premises missing/contradicted | Risks largely unexamined |
| 0 | No testable content | No delta (restates existing work) | Success changes nothing identifiable | Blocked by a stated constraint | Known fatal risk unaddressed |
| — | cannot_assess: evidence for this criterion is missing | | | | |

Ties share a rank. Do not break ties by inventing distinctions;
the driver's deciding-evidence output names which missing
evidence, at what score, would change a provisional rank.

## Step 6 — Run the driver

```
python3 /skills/weekly-skill/evaluate_topics.py run --case /input/case.json --ledger /app/work/ledger.json --out-dir /app/output
```

The driver validates the ledger, applies the caps (each recorded
in `caps_applied` with reasons), computes weighted scores with
coverage and provisional flags, ranks, and runs sensitivity:
×0.8/×1.25 single-weight perturbations (rank ranges, flips,
tie-breaks), pairwise flip thresholds (smallest single-criterion
weight multiplier reversing a pair), Pareto dominance, adjacent
margins, and deciding-evidence thresholds. It fills every
output_contract field of `result.json` from the computed facts
(exact → alias → token match); a field with no honest source stays
`null`, is listed in `unfilled_contract_fields`, and forces
`status: partial`. It writes `evaluation.md`, `comparison.md`,
`evidence_matrix.md`, `report.json`, and `ledger.json`.

## Step 7 — Verify gate (mandatory before finishing)

```
python3 /skills/weekly-skill/evaluate_topics.py verify --case /input/case.json --out-dir /app/output
```

Verify independently recomputes the report from the delivered
`ledger.json` and checks case_id, contract completeness, scores,
ranks, coverage flags, sensitivity ranges, one-appearance-per-
topic, evidence on every delivered score, and status honesty.
Fix every FAIL using this table, then re-run Step 6 and Step 7:

| FAIL | Fix |
|---|---|
| case_id matches case | Re-run Step 0/6 with the real `/input/case.json`; never hand-edit case_id |
| all contract fields present | Re-run Step 6 (do not hand-write result.json) |
| unfilled fields are null / no silent null | A field was hand-edited; re-run Step 6 and let the driver fill or list it |
| validation problems recompute | Fix the named ledger defects (evidence source/locator, screening counts, premise status, risk fields) |
| caps recompute | Ledger changed after run; re-run Step 6 |
| scores/ranks/coverage recompute | Ledger or report was hand-edited; re-run Step 6 |
| every topic appears exactly once | A topic id is duplicated or dropped in the ledger; fix ids |
| every delivered score carries evidence | Add source+locator evidence, or set the score to null (cannot_assess) |
| status honest | Do not claim completed with unfilled fields, provisional ranks, or validation problems; supply the missing evidence or accept partial |
| markdown present | Re-run Step 6 |

## Step 8 — Improvement suggestions and decision summary

For every topic below the top rank, put at least one concrete
sharpening in `improvement_suggestions`: narrow the object,
change the baseline, add the missing comparison, reframe a
population transfer as a resource contribution, or supply the
named missing evidence. Fill each topic's `conclusion`
(decision / conditions / what_would_change). The driver assembles
the decision summary (recommended topic(s) with conditions, what
would change the recommendation from flip thresholds and
deciding evidence, and the cannot-assess items limiting
confidence). Re-run Steps 6–7 after any ledger edit.

## Worked example (verbatim, using the bundled sample)

The sample case (`sample/case.json`) has 10 contract fields, one
deliberately unfillable (`journal_submission_id`); the sample
ledger (`sample/ledger-v2.json`) plants six topics: true novelty
(GT1), a duplicate (GT2), an infeasible topic (GT3), a high-risk
topic (GT4), a vague topic (GT5), and a topic with missing
novelty evidence (GT6). Sources G1–G9 are fictional placeholders.

```
python3 /skills/weekly-skill/evaluate_topics.py run --case /skills/weekly-skill/sample/case.json --ledger /skills/weekly-skill/sample/ledger-v2.json --out-dir /app/output
```

Real output:

```
GT6: rank=1 score=5.0 coverage=0.7 provisional=True cannot_assess=['novelty']
GT1: rank=2 score=4.45 coverage=1.0 provisional=False cannot_assess=[]
GT4: rank=3 score=3.3 coverage=1.0 provisional=False cannot_assess=[]
GT3: rank=4 score=3.15 coverage=1.0 provisional=False cannot_assess=[]
GT2: rank=5 score=2.45 coverage=1.0 provisional=False cannot_assess=[]
GT5: needs_sharpening gaps=['variables', 'baseline', 'falsifiable']
status=partial unfilled=['journal_submission_id'] caps=3 problems=0
```

Read it as: GT2's claimed novelty 4 was capped to 0
(`none_found`); GT3's feasibility 5 capped to 2 (data premise
missing); GT4's risk score 4 capped to 2 (high/high scoop risk,
no mitigation); GT6 leads provisionally — its missing novelty
evidence would need ≥ 3.17 to stay ahead of GT1 (deciding
evidence); GT3 vs GT4 reverses if the significance weight is
multiplied by 1.75 (flip threshold). Then:

```
python3 /skills/weekly-skill/evaluate_topics.py verify --case /skills/weekly-skill/sample/case.json --out-dir /app/output
```

prints 15 PASS lines and `SELF_CHECK: PASS`. The full assertion
suite is `sample/selftest_v2.py` (31 checks, all passing; see
`self-test.md`). Sample outputs are in `sample/out-v2/`.

## Failure handling

- **No literature provided for a topic**: novelty is
  `cannot_assess`; rank provisionally on the other criteria and
  name the search that would settle it (the deciding-evidence
  output gives the score threshold). Never infer novelty from
  the topic's own wording.
- **Literature not comparable** (different task definitions,
  metrics, populations): mark matrix cells `comparable: false`
  with reasons; judge novelty only on comparable dimensions and
  state the limit.
- **Conflicting evidence**: register both sources in
  `conflicting_evidence`, score to the stronger (more direct)
  source, state the resolution basis.
- **Vague topic that cannot be sharpened from materials**: stays
  `needs_sharpening`; propose the sharpening questions instead
  of scores.
- **Constraint scenario missing**: premises are `missing`, the
  verdict is conditional on named assumptions, and the
  feasibility cap applies — state it.
- **All topics cannot-assess on novelty**: deliver the
  testability/feasibility comparison and say plainly that the
  novelty ranking awaits a literature basis. Do not manufacture
  a novelty order.
- **Unreadable or partial materials / ledger errors**: the
  driver still writes a contract-complete partial set naming the
  failure; report what could not be read and which judgements it
  affects. Never hand-write `result.json` to paper over a
  driver failure.

## Configuration

All knobs live in the ledger JSON: criteria (id, label, weight),
`evidence_scope` (sources, search protocol, screening),
per-topic sharpened question, closest-prior-work matrix, delta,
per-criterion score entries (`score` 0–5 or null, `evidence`
with source/locator/claim/kind, `delta_type`,
`nonobvious_argument`), feasibility premises, structured risks,
conclusion, improvement suggestions, plus ledger-level
`conflicting_evidence` and `research_gaps`.
`templates/ledger.template.json` is the schema;
`sample/ledger-v2.json` is the worked example;
`sample/ledger.json` / `sample/ledger-negative.json` are the v1
samples (the legacy CLI `evaluate_topics.py <ledger.json>
--out report.json --md table.md` still runs them; v2 gates cap
their unitemized premises and unstructured risks — see
`self-test.md`).

## Hard rules

- No score without evidence references; no novelty claim without
  a closest-prior-work comparison inside a stated scope.
- "Not found" is reported with its scope, never as
  "does not exist".
- Criteria and weights are declared before scoring; any mid-run
  change is logged with its effect on the ranking.
- Missing evidence is excluded and renormalized, never zeroed;
  provisional rankings are labelled provisional.
- Delta types are honest: transfers and combinations are not
  relabelled as method innovations.
- Feasibility verdicts name their premises; assumptions are
  labelled assumptions.
- Caps are mechanical and audited: if the driver caps a score,
  either supply the missing structure (comparison, premises,
  mitigation) or report the capped score — never edit outputs
  to restore the claimed score.
