---
name: research-topic-novelty-evaluation
description: Evaluate research-topic candidates for novelty and worth in a checkable way — the driver first mines the actual case materials (source records, candidate topics, constraint scenarios, search protocol) and drafts the full evaluation mechanically, then the agent reviews and corrects the draft. Each topic is sharpened into a testable question (object, variables, baseline, falsifiable condition), novelty is judged against the closest prior work found by overlap analysis with delta coverage checked by sentence containment, feasibility premises are itemized from constraint text, risks are registered structurally, and every score carries file:line evidence anchors or is reported cannot_assess. Use when topics must be compared or a single topic vetted before committing resources.
---

# 科研选题与创新性评估 — Research Topic & Novelty Evaluation

A topic evaluation is only useful if a reader can re-derive every
judgement from the evidence cited for it. Three failure modes make
topic evaluations worthless: "we found nothing" reported as "nobody
has done this"; an old method in a new setting reported as a
methodological innovation; and a feasibility verdict with no stated
premises. This skill blocks them mechanically — and it does the
mechanical work itself: `init` reads the actual case materials and
drafts the complete evaluation (source records, overlap-ranked
closest prior work, delta-coverage check, premises, risks,
provisional scores with anchors). Your job is to review the draft
against the materials and correct what the miner got wrong, not to
transcribe the case by hand.

## Main path (3 steps — do exactly this)

```
python3 /skills/weekly-skill/evaluate_topics.py init --case /input/case.json --out-dir /app/output --work-dir /app/work
```

Step 1 mines `/input` (case.json, task.md, and every material file:
.md/.txt/.csv/.json, PDFs via text extraction — literal and hex
strings, UTF-16BE, TJ kerning gaps, and ToUnicode-CID CJK text —
plus .docx/.html; an unsupported format such as .xlsx is reported
as a problem, never silently skipped) and writes:
`/app/work/ledger.json` (the drafted evaluation), 
`/app/work/review_checklist.md` (every MISSING / low-confidence item
with its exact fix), and a complete artifact set in `/app/output`
already computed from the draft. From this point the output is a
full, honest delivery even if you do nothing else.

Step 2: read `/app/work/review_checklist.md`, check the draft
against the materials, and write corrections to
`/app/work/overrides.json` (schema below). Focus on: sharpened
fields the miner could not ground, delta types typed with low
confidence, possible delta coverage, premise statuses, and any
draft score whose anchored evidence does not support it. **Never
raise a score without evidence references** (source + locator +
claim). If you sharpen a topic via overrides, also re-score its
testability with evidence.

```
python3 /skills/weekly-skill/evaluate_topics.py run --case /input/case.json --ledger /app/work/ledger.json --out-dir /app/output
python3 /skills/weekly-skill/evaluate_topics.py verify --case /input/case.json --out-dir /app/output
```

Step 3 merges overrides (audited in `change_records`), applies the
hard gates, ranks with sensitivity analysis, fills every
output_contract field, and self-verifies. Fix every verify FAIL by
correcting the ledger/overrides and re-running — never hand-edit
`result.json`. Loop Steps 2–3 until the checklist is empty or every
remaining item is an honest cannot_assess / needs_sharpening.

## What init drafts mechanically

- **Source records**: materials are split into records (JSON arrays,
  CSV rows, headed/reference chunks); each record gets
  task / method / data / evaluation / conclusion cells — the best
  cue-matched sentence per dimension, quoted with its file:line
  anchor. A dimension the record does not state stays empty and
  marks the comparison non-comparable on that dimension.
- **Candidate topics**: from case.json topic arrays (list or
  dictionary form) and candidate / proposal sections in the
  materials — including Chinese-numeral headings （选题一：…),
  bold or numbered topic items, and their continuation lines. Each topic's sharpened
  question (object, variables, baseline, falsifiable) is drafted
  from cue-matched sentences; a field with no grounding sentence
  stays empty and is named MISSING in the checklist — the topic is
  then `needs_sharpening`, never scored as-is.
- **Overlap analysis**: topic↔source token overlap (Latin tokens +
  CJK bigrams, stopword-filtered) ranks the closest prior works;
  per-dimension overlaps are recorded. **Delta coverage**: if a
  source sentence contains ≥60% of the delta claim's tokens, the
  delta is provisionally covered (`covers_delta`, coverage locator
  anchored); 45–60% is flagged "possible coverage" for your review.
  A paraphrase signal (stemmed Latin + CJK unigrams/bigrams) also
  flags reworded duplicates as possible coverage — it never
  hard-caps by itself, but it holds novelty at ≤2 pending your
  review and turns that source's method verdict to `unclear`.
  When a record is a full paper and the topic is short, Jaccard
  collapses toward zero, so size-distorted pairs are banded by
  topic-token containment instead of Jaccard.
- **Delta typing**: new_question / new_method / new_population /
  new_combination / conclusion_revision from cue patterns, or
  none_found when coverage is confirmed. A scenario transfer is
  new_population, never a method innovation.
- **Delta differences** (explicit innovation criteria): for the
  three closest works, every dimension (task / method / data /
  evaluation / conclusion) gets a topic-vs-source verdict —
  differs / same / unclear / not_stated — with both sides'
  sentences and file:line anchors. A confirmed coverage forces
  that source's method verdict to `same`. Novelty evidence
  includes each `differs` verdict against the nearest work, and
  the delta's method/data/conclusion dimension statements are
  grounded in those verdicts, not in a lone cue sentence.
- **Feasibility premises**: data_access, compute, equipment,
  time_window, skills, ethics_compliance — each evidenced /
  assumed / missing from constraint text with anchors, and each
  carrying a premise check: what the topic requires, what is
  available, the gap, and the concrete verification step that
  would close it. Resource-specific constraint sentences (data,
  equipment) bind a topic only when they share a distinctive
  token with it or are stated generically; a contradiction about
  one registry does not block topics that never use it. A status
  cue belongs to the premise type named first in its sentence
  ("hospital data are not open; external teams cannot obtain
  them" contradicts data access, not skills). A premise the
  materials never mention is `assumed` — an unverified assumption
  with a verification step — never `missing`; `missing` is
  reserved for premises the materials contradict or state are
  unavailable.
- **Value case**: scientific importance (related gap sentences),
  beneficiaries, status-quo cost (quantified only when the cost
  sentence carries a number with a magnitude unit — a bare year
  does not quantify), change-if-successful, the
  limitation addressed, and the expected contribution (the
  delta) — each an anchored sentence or explicitly absent;
  task-level beneficiary/cost statements ground terse topics,
  with the anchor showing where the sentence came from.
  Significance is scored from these grounded components against
  the anchor table (5 needs beneficiaries + quantified cost).
- **Risks**: scoop (from closest-work overlap), dead_end (from
  missing premises), method (baseline risk), each structured with
  probability / impact / mitigation plus an observable trigger
  and a fallback action. Draft mitigations are provisional —
  confirm or replace them.
- **Provisional scores** (0–5, anchors in the table below):
  testability from sharpened fields present; novelty from overlap
  bands + coverage + distinct-delta lift + per-dimension
  difference evidence; significance from the value case;
  feasibility from premise statuses (one assumed premise drafts
  4, two or more draft 3 — the draft follows the anchors, it
  does not sit below them); risk_manageability from the risk
  table (5 only when all three types carry concrete,
  reference-bearing mitigations). Every score carries anchored
  evidence and a confidence; missing evidence is `null`
  (cannot_assess), excluded and renormalized — never zeroed.
- **Decision layer** (computed at run): every ranked topic gets a
  decision_rationale (margin over the next topic, the criteria
  that decide the order with weighted edges, an evidence chain
  of score → anchors, and what would change the rank — flip
  thresholds, deciding-evidence scores, premise/cap fixes), a
  drafted conclusion (decision + conditions + what would change
  it) whenever the ledger left it provisional — feasibility-aware:
  a top-ranked topic blocked on a missing premise, or scoring
  under 3, is "not recommended as stated", never "recommended",
  and a shared rank 1 is stated as tied — an
  alternative_plan naming the fallback topic if a missing
  premise cannot be secured (or stating plainly that no ranked
  fallback avoids the block), and a report-level `alternatives`
  ordering. Checklist items that can move the top-rank decision
  are tagged `[DECIDING …]` and listed first.
- **Registers**: conflicting evidence (source pairs with opposite
  polarity on shared claims, resolution basis stated), research
  gaps (gap/limitation sentences with anchors), and the search
  protocol (databases, queries, screening counts mined from the
  materials — protocol-context sentences outrank stray numbers
  in abstracts, and counts keep their thousands separators;
  counts are never fabricated — absent counts stay
  absent and the scope statement says novelty is judged only
  against the provided records).

## Hard gates (mechanical, audited in caps_applied)

- A score with no usable evidence (source + locator) is invalid →
  cannot_assess + validation problem.
- Novelty: delta_type none_found → 0. Any closest work with
  covers_delta → ≤ 2. new_population / new_combination scored ≥ 4
  requires a nonobvious_argument, else ≤ 3. Novelty ≥ 3 with no
  closest-prior-work comparison on record → ≤ 2. Novelty 5 requires
  ≥ 2 closest entries and delta_type new_question / new_method /
  conclusion_revision, else ≤ 4.
- Feasibility: any premise missing → ≤ 2; any assumed → ≤ 4;
  premises not itemized → ≤ 3. Verdicts are conditional
  ("feasible if …"), never bare "feasible".
- Risk: high-probability + high-impact with no mitigation → ≤ 2;
  unstructured risk entries → ≤ 3; a missing required type
  (scoop / dead_end / method) → ≤ 4.
- Criteria and weights are declared before scoring (default
  testability .15, novelty .30, significance .20, feasibility .20,
  risk_manageability .15); change weights only via overrides with
  the change audited. Sensitivity (×0.8/×1.25 perturbations, flip
  thresholds, Pareto dominance, deciding-evidence thresholds) is
  computed on every run — read near-ties with margins, not raw
  decimals. Ties share a rank; never break ties by inventing
  distinctions.

Anchors (claim the anchor your evidence supports):

| Score | testability | novelty | significance | feasibility | risk_manageability |
|---|---|---|---|---|---|
| 5 | All four fields specified and checkable | New question/method; closest work separated; coverage checked | Named beneficiaries, quantified status-quo cost | Every premise evidenced | All three risk types assessed with concrete mitigations |
| 4 | Four fields present, one broad | Clear named delta; neighbours compared; no coverage in scope | Clear beneficiary and change-if-successful, sourced | Premises evidenced or minor assumptions | Main risks identified; largest mitigated |
| 3 | Three fields solid; test designable | Real incremental delta with stated reason it matters | Plausible importance, partly inferred | Feasible under named assumptions | Risks listed; mitigations partial |
| 2 | Two fields missing or circular | Delta mostly covered / routine transfer | Importance generic; beneficiary unclear | A premise missing; feasible only if it materializes | High/high risk without mitigation |
| 1 | Slogan; no failure condition | Claimed delta contradicted by prior work | No stated consequence of success | Multiple premises missing/contradicted | Risks largely unexamined |
| 0 | No testable content | No delta (restates existing work) | Success changes nothing identifiable | Blocked by a stated constraint | Known fatal risk unaddressed |
| — | cannot_assess: evidence for this criterion is missing | | | | |

## overrides.json schema

```json
{
  "criteria_weights": {"novelty": 0.35},
  "topics": {
    "T1": {
      "sharpened_question": {"baseline": "…"},
      "delta": {"statement": "…", "dimensions": {"method": "…", "data": "…", "conclusion": "…"}},
      "covers_delta": {"S3": false},
      "premises": {"data_access": {"status": "evidenced",
                    "evidence": {"source": "S1", "locator": "materials.md:12", "claim": "…"}, "note": ""}},
      "risks": [{"type": "scoop", "description": "…", "probability": "medium", "impact": "high", "mitigation": "…"}],
      "scores": {"novelty": {"score": 4, "delta_type": "new_method",
                             "nonobvious_argument": "…",
                             "evidence": [{"source": "S1", "locator": "sources.md:11", "claim": "…", "kind": "fact"}]}},
      "conclusion": {"decision": "…", "conditions": "…", "what_would_change": "…"},
      "improvement_suggestions": ["…"]
    }
  },
  "conflicting_evidence": [{"topic_id": "T1", "source_a": "S3", "source_b": "S5", "conflict": "…", "resolution": "…", "resolution_basis": "…"}],
  "research_gaps": [{"gap": "…", "related_topics": ["T1"], "evidence": [{"source": "S5", "locator": "sources.md:41", "claim": "…", "kind": "fact"}]}]
}
```

Every override is recorded in `change_records` with basis
`agent_override`. Overridden scores still pass through the hard
gates — an override cannot restore a capped score without supplying
the missing structure (comparison, premises, mitigation, evidence).

## Runtime contract

- Inputs: `/input/case.json` and `task.md`, plus the materials the
  case provides. Read the actual files; never infer content from
  labels. Distinguish organizer-provided records from anything you
  generate. "Not found in the provided materials" is reported as
  exactly that, with the scope stated — never as "does not exist".
- Deliver under `/app/output/`: `result.json` (case_id + every
  output_contract field; contract filling is exact → alias
  (English and Chinese) → token-overlap scoring, and a field with
  no honest source stays null, is listed in
  `unfilled_contract_fields`, and forces `status: partial`),
  `evaluation.md`, `comparison.md`, `evidence_matrix.md`,
  `report.json`, `ledger.json`. The facts pool behind contract
  filling includes delta_differences, value_cases, premise_checks,
  decision_rationales, evidence_chains and alternatives, so
  contract fields asking for 差异对照 / 价值论证 / 备选方案 /
  决策依据 / 证据链 / 可行性核查 fill from real artifacts.
  Disposition counts (topics ranked + needs_sharpening = topics
  total; criterion cells assessed + cannot_assess = cells total)
  are conserved and verified; verify also recomputes the
  decision rationales and alternatives and checks that every
  difference verdict carries both anchors.
- Budget: 64 requests / 900 s. init already delivers a complete
  set; spend remaining effort on checklist corrections with the
  highest decision value (deciding-evidence items first). Honest
  status always. Never fabricate literature, prior-work findings,
  scores, or premises.

## Worked example (verbatim, bundled sample)

`sample/v3-input/` plants five source records (S3 vs S5 conclusion
conflict; screening 120/80/5) and six topics: T1 true novelty, T2
duplicate (delta copied from S2), T3 infeasible (registry access
contradicted), T4 high overlap with S4, T5 vague, T6 strong.
Contract fields are Chinese names plus one planted unfillable field.

```
python3 /skills/weekly-skill/evaluate_topics.py init --case /skills/weekly-skill/sample/v3-input/case.json --out-dir /app/output --work-dir /app/work
python3 /skills/weekly-skill/evaluate_topics.py run --case /skills/weekly-skill/sample/v3-input/case.json --ledger /app/work/ledger.json --out-dir /app/output
```

Real output:

```
init: case_id=SAMPLE-CASE-31-V3 files=3 records=5 topics=6 conflicts=1 gaps=2 checklist_items=7 unfilled=['journal_submission_id'] problems=0
T1: rank=1 score=4.15 coverage=1.0 provisional=False cannot_assess=[]
T6: rank=1 score=4.15 coverage=1.0 provisional=False cannot_assess=[]
T3: rank=3 score=3.0 coverage=1.0 provisional=False cannot_assess=[]
T4: rank=4 score=2.95 coverage=1.0 provisional=False cannot_assess=[]
T2: rank=5 score=2.55 coverage=1.0 provisional=False cannot_assess=[]
T5: needs_sharpening gaps=['variables', 'baseline', 'falsifiable']
status=partial unfilled=['journal_submission_id'] caps=1 problems=0 overrides_applied=0
```

Read it as: T2's delta was detected as covered by S2 (containment
0.90), typed none_found, novelty capped 1 → 0, and its
delta_differences method verdict vs S2 is `same` by construction;
T3's data premise is contradicted by the constraint scenario,
feasibility 0, and its alternative_plan falls back to T1; T1 and
T6 tie at rank 1 (novelty 4 via distinct-delta lift, feasibility 4
with one assumed premise — the draft bands follow the anchor
table, they do not sit below it); T5 stays needs_sharpening with
its three missing fields named in the checklist. Every ranked
topic carries a drafted conclusion (decision + conditions + what
would change it), a decision_rationale with deciding criteria and
an evidence chain, and the report orders fallbacks in
`alternatives`. All Chinese contract fields fill; only the
planted unfillable field stays null. `verify` prints 22 PASS
lines and `SELF_CHECK: PASS`. The assertion suites are
`sample/selftest_v3.py` (42 checks), `sample/selftest_v4.py`
(33 checks on `sample/v4-input/`, which plants a quantified
status-quo cost → significance 5 and a possible-coverage delta →
DECIDING checklist item), and `sample/selftest_v5.py` (44 checks
on a simulated real case — Chinese candidate topics, a reference
list, and two runtime-generated PDFs — covering the v5 defect
fixes; see `self-test.md`). The v2
hand-written-ledger sample (`sample/ledger-v2.json`,
`sample/selftest_v2.py`, 31 checks) still runs unchanged — `run`
accepts any ledger in the documented schema.

## Failure handling

- **No source records in materials**: novelty is cannot_assess;
  rank provisionally on the other criteria and name the literature
  basis that would settle it. Never infer novelty from the topic's
  own wording.
- **No candidate topics found**: init writes a partial set naming
  the failure; supply topics via a hand-written ledger
  (`templates/ledger.template.json` is the schema) or overrides
  after adding topic text to the materials is not possible — state
  the limit honestly.
- **Literature not comparable** (different task definitions,
  metrics, populations): matrix cells are marked non-comparable
  with reasons; judge novelty only on comparable dimensions.
- **Conflicting evidence**: both sources are registered; score to
  the stronger, more direct source and state the basis.
- **Vague topic that cannot be sharpened from materials**: stays
  needs_sharpening; the checklist names the sharpening questions
  instead of scores.
- **Constraint scenario missing**: premises are missing/assumed,
  verdicts conditional, caps apply — state it.
- **Unreadable materials / ledger errors**: the driver still
  writes a contract-complete partial set naming the failure. Never
  hand-write `result.json` to paper over a driver failure.

## Configuration

All knobs live in the ledger JSON: criteria (id, label, weight),
`evidence_scope` (sources, search protocol, screening), per-topic
sharpened question, closest-prior-work matrix (with overlap and
coverage fields), delta, per-criterion score entries (`score` 0–5
or null, `evidence` with source/locator/claim/kind, `delta_type`,
`nonobvious_argument`, `provisional`, `confidence`), feasibility
premises, structured risks, conclusion, improvement suggestions,
plus ledger-level `conflicting_evidence` and `research_gaps`.
`templates/ledger.template.json` is the schema;
`templates/overrides.template.json` shows the correction format;
`sample/v3-input/` + `sample/selftest_v3.py` are the v3 worked
example; `sample/ledger-v2.json` is the v2 hand-written example
(the legacy CLI `evaluate_topics.py <ledger.json> --out report.json
--md table.md` still runs the v1 samples).

## Hard rules

- No score without evidence references; no novelty claim without a
  closest-prior-work comparison inside a stated scope.
- "Not found" is reported with its scope, never as "does not
  exist".
- Criteria and weights are declared before scoring; any change is
  audited in change_records with its effect visible in sensitivity.
- Missing evidence is excluded and renormalized, never zeroed;
  provisional rankings are labelled provisional.
- Delta types are honest: transfers and combinations are not
  relabelled as method innovations.
- Feasibility verdicts name their premises; assumptions are
  labelled assumptions.
- Caps are mechanical and audited: supply the missing structure or
  report the capped score — never edit outputs to restore a
  claimed score.
- Drafted judgements are provisional until you confirm them
  against the materials; the checklist is the contract for what
  still needs your eyes.
