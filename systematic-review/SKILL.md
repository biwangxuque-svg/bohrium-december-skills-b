---
name: systematic-literature-review
description: Conduct a systematic literature review as an auditable chain — freeze a PICO/PECO protocol with checkable eligibility criteria and pre-declared outcomes before screening, document reproducible searches per source, screen in two passes with a named exclusion reason for every record and PRISMA-style flow counts that mechanically reconcile, extract evidence on a defined form with a source anchor for every value, appraise risk of bias per domain with justified judgements, synthesize by outcome (pooling only comparable studies with heterogeneity assessed; significance vote-counting prohibited), grade certainty per outcome, and declare every protocol deviation. Use when a review must be re-runnable by a second reviewer to the same included set and conclusions, not when a narrative summary suffices.
---

# Systematic Literature Review — 系统性文献综述

## Principle

A systematic review is a chain another reviewer can walk again:
question → protocol → search → screening → extraction → bias
appraisal → synthesis → certainty. The review is correct when
(1) every included and excluded record carries a checkable
reason, (2) every claim in the synthesis links back to an
extracted value with a source anchor, and (3) a second reviewer
given the same inputs and records reproduces essentially the
same included set and conclusions. Five failure modes are banned:

1. **Criteria drift** — eligibility quietly loosened mid-screening
   so inconvenient records disappear or desired ones enter.
2. **Orphan exclusions** — a record excluded with no reason, or a
   reason that contradicts the frozen criteria.
3. **Unanchored claims** — synthesis statements whose numbers or
   directions cannot be traced to an extraction row and its
   source location.
4. **Bias theatre** — quality appraisal reduced to "quality was
   generally high" with no per-domain judgements or evidence.
5. **Vote-counting** — "3 of 5 studies were significant" offered
   as synthesis. Direction-and-precision synthesis replaces it.

Bounded conclusions only: material facts, reasoned inferences,
and indeterminable points are reported as three distinct classes.
A conclusion may not outrun the included evidence.

## Runtime contract

- Inputs: `/input/case.json` and `task.md`, plus the case
  materials: review question, candidate records / search exports,
  abstracts and full texts as provided, any pre-existing protocol
  or criteria. Read the actual files; never infer record content,
  hit counts, or study results from labels or filenames.
- Work under `/app/work`. Deliver under `/app/output/`:
  `result.json` carrying `case_id` and every field of the case
  output_contract, plus review artifacts: `protocol.json`
  (frozen protocol + deviations), `screening_ledger.csv` (per-
  record decisions and reasons), `flow.json` (PRISMA counts),
  `extraction_table.csv` (anchored evidence), `rob_table.json`,
  `synthesis.md` (per-outcome synthesis with claim anchors), and
  the checker report (`report.json` / `report.md`).
- Write a provisional `result.json` early (honest partial state:
  protocol frozen, screening not yet run), then improve
  incrementally within budget (64 requests / 900 s).
- Honest status always: completed / partial with named limits.
  **Never fabricate studies, counts, effect estimates, or
  screening decisions.** A number not obtained from provided
  materials or a tool actually run does not exist. Material
  missing, judgement impossible, and run failure are three
  different states and are reported separately.
- The bundled `systematic_review.py` (Python 3, standard library
  only) performs the mechanical core deterministically:
  screening-flow reconciliation, extraction-table validation,
  risk-of-bias matrix with derived-overall checking, and
  per-outcome synthesis-readiness flags. Run it before
  finalizing; fix what it flags at the record level, never by
  editing the report. It never pools effects and never decides
  eligibility — those judgements stay with you, on the record.
  Forms live in `templates/` (protocol, extraction, RoB).

## Step 1 — Freeze the protocol before screening

1. Frame the question: PICO (interventions), PECO (exposures),
   SPIDER (qualitative/mixed), or a named alternative. Every
   facet becomes a search block and an eligibility dimension.
2. Eligibility as **checkable criteria** with IDs (I1…, E1…):
   study designs, population, intervention/exposure, comparator,
   outcomes, date/language limits, full-text availability.
   Each criterion states on what evidence it is judged
   (title/abstract vs full text) and whether it is **hard**
   (no judgement call) or soft. Declare priority and conflict
   handling now: hard exclusions first; an include+exclude
   conflict goes to full-text adjudication, never silent
   inclusion.
3. Declare primary and secondary outcomes **before** seeing
   results. Outcomes added later are deviations (Step 7).
4. Pre-declare: screening passes and disagreement resolution,
   extraction form version, RoB tool per design family,
   synthesis grouping and pooling conditions, sensitivity
   analyses (at minimum: exclude high-RoB studies), certainty
   grading approach.
5. Freeze `protocol.json`. If the case supplies its own
   protocol/criteria, transcribe them verbatim into this form
   and mark any term that cannot be operationalized as a named
   uncertainty, not a silent judgement call.

## Step 2 — Document the search so it can be re-run

Per source record: source name, verbatim query string, fields
searched, limits (date/language/type), run date, hits **as
recorded in the materials**. Build queries from the protocol's
concept blocks: synonyms and controlled vocabulary per block,
Boolean structure stated, each block's intent one line. A query
that degenerates into one keyword string is a defect; so is a
hit count reconstructed from memory. Where the case provides
fixed records instead of live databases, the "search" is the
provided corpus: document its provenance and date bounds
exactly as given, and state that live-database coverage is out
of scope for this run — never claim coverage you did not
execute. Supplementary methods (citation chasing, hand-search)
are logged with their yield separately.

## Step 3 — Two-pass screening with reconciling counts

1. **Deduplicate first** (same DOI; near-identical title + first
   author + year within 1, catching preprint/published pairs).
   One canonical record per cluster; multiple reports of one
   study are one evidence unit with all reports listed.
2. **Pass 1 (title/abstract)** on every deduplicated record:
   apply criteria, record matched criterion IDs. Hard exclusion
   → exclude with that ID. No inclusion criterion met → exclude
   with reason. Conflict or missing abstract → carry to pass 2
   flagged, never silently decided.
3. **Pass 2 (full text)** on carried records: decide on
   full-text evidence, recording the deciding fragment
   (section/sentence). Every full-text exclusion names exactly
   one primary reason code. Full text unobtainable → counted as
   not-retrieved, listed, never treated as excluded-on-merits
   or as included.
4. Maintain PRISMA counts as you go and reconcile with
   `systematic_review.py`: screened = identified − duplicates;
   sought = screened − pass-1 exclusions; assessed = sought −
   not-retrieved; included = assessed − full-text exclusions;
   exclusion reasons sum to the full-text exclusion total.
   A break in any equation localizes the stage where a record
   was lost or double-counted — fix the ledger, not the count.
5. Disagreements (dual screening or rule conflicts) are marked
   as disagreements with the deciding factor named, then
   resolved by the protocol's declared route. The ledger keeps
   both the disagreement and its resolution.

## Step 4 — Extract on the frozen form, anchored

One row per study-outcome on `templates/extraction-form`:
design, population, intervention/exposure, comparator, outcome
(normalized to the protocol list, definition as measured),
effect measure + estimate + CI + p, analyzed N, and a
**source anchor** (page/table/figure/paragraph) for the row's
values. Rules:

- "Not reported" is a recorded value; a blank cell is a defect.
- Conversions (SE→SD, median/IQR→mean/SD, unit changes) record
  formula and inputs and are flagged for sensitivity analysis.
- Multiple reports of one study: extract from the most complete
  report, cross-check others, log discrepancies.
- Extract exactly what the source says; direction of effect is
  normalized to the protocol's convention only with the
  transformation logged.

## Step 5 — Appraise risk of bias per domain, justified

Choose the tool by design family (RoB 2 for randomized trials,
ROBINS-I for non-randomized; name any other tool). Judge every
domain low / some_concerns / high, each with a justification
quoting or locating the evidence (protocol/registration checked
for selective reporting where available). Overall is **derived**
(any high → high; else any some_concerns → some_concerns; else
low); a stated overall disagreeing with the derived one is an
error the checker will flag. Appraisal is per outcome where
the tool requires it (missing data and measurement can differ
by outcome). State now how RoB will enter synthesis: primary
synthesis role + the pre-declared sensitivity analysis.

## Step 6 — Synthesize by outcome, grade certainty

1. Group evidence by protocol outcome. Within each outcome,
   first assess comparability: populations, interventions,
   outcome definitions, designs, effect measures. The checker
   emits readiness flags; your comparability judgement, with
   reasons, is recorded alongside.
2. **Narrative synthesis** is the default: direction and
   magnitude with precision, structured by comparability
   subgroups, conflicts explained (design? population? RoB?
   outcome definition?) or declared unexplained. Conflicting
   evidence gets a conflict matrix, not a shrug.
3. **Quantitative pooling only when** the protocol's pooling
   conditions hold: same effect measure, comparable
   populations/interventions, ≥2 studies with precision data.
   Report heterogeneity (τ²/I² and a prediction interval) with
   any pooled estimate; a pooled number without heterogeneity
   is incomplete. Run the pre-declared sensitivity analyses.
4. **Vote-counting by significance is prohibited** as
   synthesis. Counting studies by direction is descriptive
   only and must be labelled as such.
5. **Certainty per outcome** (GRADE-style): start from design,
   downgrade/upgrade with named reasons (RoB, inconsistency,
   indirectness, imprecision, publication-bias suspicion),
   ending in a graded statement tied to the evidence table.
6. Every synthesis claim carries its anchors: study IDs +
   extraction rows. Claims the evidence cannot support are
   listed under research gaps / indeterminable points, with
   what evidence would settle them.

## Step 7 — Declare deviations, run the checker, deliver

1. Any departure from the frozen protocol (criteria clarified,
   outcome added, pooling conditions relaxed, tool swapped) is
   logged in `protocol.json:deviations` with date, reason, and
   expected effect on results. Undeclared drift discovered
   later invalidates the affected decisions — re-screen them.
2. Run `systematic_review.py` on the assembled review JSON.
   Zero errors required for a "completed" status; warnings are
   either fixed or carried into the report as named limits.
3. Assemble `result.json` (case_id + all output_contract
   fields) with: the synthesis, the evidence matrix (per-study
   inclusion reason, extracted fields, anchors), and the
   uncertainty section (conflicts, bias, gaps, indeterminable
   items). Status honest: completed / partial with the stage
   reached and what is missing.

## Failure handling

| Situation | Handling |
|---|---|
| Search returns nothing / corpus empty | Report zero-yield with the verbatim queries and sources; check concept blocks for over-constraining ANDs; an empty included set with a documented search is a valid result, not a failure to hide |
| Database/interface unavailable or timeout | Record source, time, error; proceed with remaining sources; coverage claim explicitly excludes the failed source |
| Full text unobtainable | Count as not-retrieved, list the records, attempt declared alternatives (other report of same study); never decide eligibility on the abstract alone for pass-2 criteria |
| Terminology ambiguity (one concept, many labels) | Expand the concept block with the variants found, log the expansion as a search amendment with date; re-run affected screening if criteria wording changes |
| Criteria conflict on a record | Apply declared priority; if unresolved, full-text adjudication; record both criteria and the deciding evidence |
| Included evidence contradicts itself | Conflict matrix per outcome; explain by design/population/RoB/definition where evidence permits; otherwise declare unexplained heterogeneity and downgrade certainty |
| Flow counts do not reconcile | Stop and localize via the broken equation's stage; correct the ledger at record level; never adjust a count to force balance |
| Extraction value illegible/absent in source | Record not_reported with the location checked; contact/errata routes only if materials provide them; sensitivity-flag any imputation |
| Budget pressure mid-review | Deliver honest partial: stages completed, ledger as-is, included set provisional and labelled; never present a partial screen as final |

## Configuration

- `protocol.json` — the frozen protocol (template in
  `templates/protocol.template.json`); version it; deviations
  append, never overwrite.
- `templates/extraction-form.template.json` — field definitions,
  ranges, anchor requirement.
- `templates/rob-form.template.json` — domains, judgement scale,
  derived-overall rule.
- Checker input schema is documented in `systematic_review.py`'s
  header; `sample/` contains a worked miniature review
  (12 records screened, 5 included) with a planted flow
  imbalance and its corrected counterpart.

## Limits

This skill systematizes judgement; it does not replace database
access, full-text reading, or statistical pooling software.
Pooling, when conditions hold, is performed and reported by the
agent with heterogeneity statistics — the bundled checker only
gates readiness. Certainty grading follows GRADE logic but is
not a substitute for a guideline panel's evidence-to-decision
process. Reviews whose evidence base is provided as fixed case
materials inherit that corpus's coverage limits, which the
report must state.
