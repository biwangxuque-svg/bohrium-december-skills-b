---
name: research-topic-novelty-evaluation
description: Evaluate research-topic candidates for novelty and worth in a checkable way — sharpen each candidate into a testable question (object, variables, baseline, falsifiable condition) before scoring, assess novelty against the closest prior work with the delta typed (new question / new method / new population / new combination / conclusion revision), judge significance and feasibility from stated evidence and constraints, keep a risk register, rank comparatively with criteria and weights declared before scoring, and report "cannot assess" wherever evidence is missing instead of guessing a score. Use when topics must be compared or a single topic vetted before committing resources.
---

# 科研选题与创新性评估 — Research Topic & Novelty Evaluation

## Principle

A topic evaluation is only useful if a reader can re-derive every
judgement from the evidence cited for it. Three failure modes make
topic evaluations worthless, and this skill exists to block them:
"we found nothing" reported as "nobody has done this"; an old
method in a new setting reported as a methodological innovation;
and a feasibility verdict with no stated premises. Every score
carries its evidence, every novelty claim is checked against the
closest prior work, and missing evidence yields "cannot assess",
never a guessed number.

## Runtime contract

- Inputs: `/input/case.json` and `task.md`, plus the candidate
  topics and materials the case provides (literature sets, search
  records, proposal drafts, constraint scenarios such as available
  data/compute/time). Read the actual files; never infer content
  from labels or filenames. Distinguish organizer-provided source
  records from anything you generate.
- Work under `/app/work`. Deliver under `/app/output/`:
  `result.json` carrying `case_id` and every field of the case
  output_contract, plus evaluation artifacts: `evaluation.md`
  (per-topic assessments), `comparison.md` (ranked table with
  sensitivity), and the scoring ledger (`ledger.json`) so the
  ranking is reproducible.
- Write a provisional `result.json` early (honest partial state:
  topics inventoried, criteria declared), then improve
  incrementally within budget (64 requests / 900 s).
- Honest status always: completed / partial with named limits.
  Never fabricate literature, prior-work findings, scores, or
  feasibility premises. "Not found in the provided materials" is
  reported as exactly that, with the search scope stated — it is
  never rewritten as "does not exist".
- The bundled `evaluate_topics.py` (Python 3, standard library
  only) implements the scoring ledger deterministically: weight
  normalization, missing-evidence exclusion, sharpening checks,
  sensitivity perturbations. Use it for the mechanical pass; the
  judgements (scores, delta typing, risk entries) are yours and
  must each cite evidence.

## Step 1 — Inventory and declare criteria before scoring

1. List every candidate topic exactly as given, with its source
   in the materials. Note what evidence accompanies each
   (literature set, prior-work notes, constraints) and what is
   absent.
2. Declare the evaluation criteria and weights **now**, before
   scoring any topic, and record them in the ledger. Default
   criteria (adjust only with a stated reason tied to the case):

   | Criterion | Weight | What it asks |
   |---|---|---|
   | testability | 0.15 | Is the question stated so it can fail? |
   | novelty | 0.30 | What is the delta over the closest prior work, and of what type? |
   | significance | 0.20 | If it works, who/what changes, per the materials? |
   | feasibility | 0.20 | Can it be done with the stated data, compute, time, and skills? |
   | risk_manageability | 0.15 | Are the main risks identified and mitigable? (higher = more manageable) |

3. State the evidence scope: which sources count as the
   literature basis for novelty judgements (provided records,
   search exports, named databases with dates). Novelty is
   always relative to this scope; say so wherever a novelty
   claim appears.

## Step 2 — Sharpen each topic into a testable question

Restate every candidate as a precise question with four fields:

- **object**: the population/system/material studied, bounded.
- **variables**: what is varied or measured, and the outcome.
- **baseline**: the comparator the claim must beat (existing
  method, current practice, null).
- **falsifiable**: the concrete result that would make the
  central claim fail.

A topic missing any field is flagged `needs_sharpening` with the
missing fields named and a proposed sharpening offered. It is
**not scored as-is** — scoring a vague topic manufactures
precision. If the materials themselves contain the missing
information (e.g. the baseline is in a cited paper), fill the
field from there and cite it; do not invent it.

## Step 3 — Novelty against the closest prior work

1. For each sharpened topic, identify the **closest prior work**
   in the evidence scope: same task first, then same method,
   then same population. Build a small comparison matrix
   (task / method / data / evaluation / conclusion) for the
   topic vs its 2–4 nearest neighbours, marking cells that
   cannot be compared and why.
2. State the **specific delta** in one sentence: what this topic
   would do that the closest work did not. Type the delta:
   `new_question`, `new_method`, `new_population`,
   `new_combination`, `conclusion_revision`, or `none_found`.
   A scenario transfer is `new_population`, not a method
   innovation; a new pairing of known parts is
   `new_combination` and must argue why the combination is
   non-obvious or newly enabling.
3. Check coverage: is the claimed delta already present in a
   neighbour's method, appendix, or ablation? If yes, the
   novelty score reflects that, with the covering location
   cited.
4. Search discipline: record the queries/sources actually
   checked for prior work. An empty result supports only
   "no prior work found within <scope>", and the novelty score
   is then capped by the scope's credibility — a narrow scope
   cannot support a high novelty score. Conflicting evidence
   (a paper that partly covers the delta) is registered, not
   omitted.

## Step 4 — Significance, feasibility, risks

- **Significance** is argued from the materials: who has the
  problem, how it is currently handled, what changes if the
  topic succeeds. Importance asserted without a source is
  labelled as the evaluator's inference, graded lower.
- **Feasibility** is judged premise by premise: data access,
  compute, equipment/conditions, time window, required skills.
  Each premise is marked `evidenced` (cited), `assumed`
  (stated assumption), or `missing`. The feasibility verdict is
  conditional: "feasible if <premises>", never a bare
  "technically feasible".
- **Risk register** per topic, at minimum: scoop risk (active
  area, recent preprints closing the gap), dead-end risk (the
  effect may not exist / access may fail), method risk
  (known instability, measurement limits). Each risk gets a
  mitigation or an explicit "no mitigation identified".

## Step 5 — Score with evidence, then rank

Score each criterion 0–5 with these anchors (adapt wording to
the case, keep the structure):

| Score | Anchor (novelty shown; others analogous) |
|---|---|
| 5 | Delta is a new question or method, closest work clearly separated, coverage checked |
| 4 | Clear delta of a named type, nearest neighbours compared, no coverage found in scope |
| 3 | Real but incremental delta (combination/population) with a stated reason it matters |
| 2 | Delta mostly covered or a routine transfer; residual novelty narrow |
| 1 | Claimed delta contradicted by cited prior work |
| 0 | No delta: the topic restates existing work |
| — | `cannot_assess`: evidence needed for this criterion is missing |

Rules:

- Every score entry carries evidence references (source +
  locator + the claim relied on). A score without evidence is
  invalid; the ledger script rejects it.
- Missing evidence → `cannot_assess` (null in the ledger). The
  weighted mean then renormalizes over assessed criteria and
  the topic's **coverage** (assessed weight / total weight) is
  reported; coverage < 1 ⇒ the ranking position is
  **provisional**. Missing evidence is never scored 0 — zeroing
  punishes an evidence gap as if it were a negative finding.
- Run `evaluate_topics.py` for the ranking. It also perturbs
  each weight (×0.8, ×1.25, renormalized) and reports rank
  ranges, pairwise flips, and base ties that break. A tie or
  order that exists only for one weight setting is reported as
  weight-dependent, not as a finding.
- Ties share a rank. Do not break ties by inventing
  distinctions; if a decision needs one winner, say which
  additional evidence would decide it.

## Step 6 — Improvement suggestions and decision summary

For every topic below the top rank, give at least one concrete
sharpening: narrow the object, change the baseline, add the
missing comparison, reframe a population transfer as a resource
contribution, or supply the missing evidence (named). Close
with a decision summary: recommended topic(s) with the
conditions attached, what would change the recommendation, and
the cannot-assess items that most limit confidence.

## Output (per case, follow output_contract fields)

`result.json`: case_id; criteria and weights as declared;
evidence scope; per-topic sharpened questions (or
needs-sharpening flags with gaps); closest-prior-work matrices;
per-criterion scores with evidence references and delta types;
cannot-assess list; weighted scores with coverage and
provisional flags; ranking with sensitivity (rank ranges,
flips, tie-breaks); risk registers; improvement suggestions;
decision summary; run status and uncertainties. `evaluation.md`
and `comparison.md` carry the same content in readable form;
`ledger.json` is the machine-readable scoring record. Every
candidate topic in the input appears exactly once across
ranked / provisional / needs-sharpening — coverage is checked,
not assumed.

## Failure handling

- **No literature provided for a topic**: novelty is
  `cannot_assess`; rank provisionally on the other criteria
  and name the search that would settle it. Never infer
  novelty from the topic's own wording.
- **Literature provided but not comparable** (different task
  definitions, metrics, populations): mark the matrix cells
  non-comparable with reasons; novelty is judged only on the
  comparable dimensions and the limit is stated.
- **Conflicting evidence** (one source covers the delta,
  another leaves it open): register both, score to the
  stronger (more direct) source, and flag the conflict in the
  uncertainty list.
- **Vague topic that cannot be sharpened from materials**:
  stays `needs_sharpening`; propose the sharpening questions
  instead of scores.
- **Constraint scenario missing** (no data/compute/time
  information): feasibility premises are `missing`, the
  verdict is conditional on named assumptions, and the score
  is capped accordingly — state the cap.
- **All topics cannot-assess on novelty**: deliver the
  testability/feasibility comparison and say plainly that
  novelty ranking awaits a literature basis. Do not manufacture
  a novelty order.
- **Unreadable or partial materials**: report what could not
  be read and which judgements it affects.

## Configuration

All knobs live in the ledger JSON consumed by
`evaluate_topics.py`: criteria (id, label, weight), per-topic
sharpened-question fields, per-criterion score entries
(`score` 0–5 or null, `evidence` list with source/locator/
claim, optional `delta_type`), risks, improvement suggestions.
`templates/ledger.template.json` is the schema;
`sample/ledger.json` is a worked example (3 topics, one with
novelty cannot-assess) and `sample/ledger-negative.json`
exercises the vague-topic and evidence-free-score paths (see
`self-test.md`).

## Hard rules

- No score without evidence references; no novelty claim
  without a closest-prior-work comparison inside a stated
  scope.
- "Not found" is reported with its scope, never as
  "does not exist".
- Criteria and weights are declared before scoring; any
  mid-run change is logged with its effect on the ranking.
- Missing evidence is excluded and renormalized, never zeroed;
  provisional rankings are labelled provisional.
- Delta types are honest: transfers and combinations are not
  relabelled as method innovations.
- Feasibility verdicts name their premises; assumptions are
  labelled assumptions.
