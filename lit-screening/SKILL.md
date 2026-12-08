---
name: literature-screening-ranking
description: Screen and rank a candidate literature set against explicit, frozen, checkable criteria — decompose the question into population/intervention/outcome/design facets (bilingual, so a Chinese question can screen English records), transcribe task-stated inclusion/exclusion standards into mechanical rules, judge every record criterion by criterion (met/not-met/cannot-judge with quoted evidence), let relevance — not a composite score — decide inclusion, give borderline records a provisional decision with two-sided evidence and a review priority instead of an undecided bucket, rank by a transparent weighted score with per-factor breakdown, and prove the gain over naive title-keyword screening with a per-record baseline decision diff (false includes, missed includes, misranked records, each with its reason), a decision audit table covering every input row (primary criterion, evidence sentence, flip condition), ranking robustness ranges (top-k Jaccard/Kendall tau under weight perturbations), threshold-sweep reports and PRISMA-style conserved flow counts. Use when a candidate set must be screened and ordered reproducibly rather than by title-keyword impression.
---

# Literature Screening & Ranking — 文献筛选与智能排序

## Do this first — 3 steps (the whole mandatory path)

`SKILL_DIR` is where this skill is installed (`/skills/weekly-skill` on the
platform). Always call the script by that absolute path — your working
directory will not contain it.

**Step 1 — init (one command: inventory, convert, draft criteria, first full run).**

```bash
python3 /skills/weekly-skill/screen_rank.py init --input-dir /input --work-dir /app/work --out-dir /app/output
```

This scans `/input` (case.json, task.md, records in JSON/JSONL/CSV/TSV with
English or Chinese headers), converts records to `/app/work/records.json`,
drafts `/app/work/criteria.json` from the case question + corpus statistics
(every inference logged in `draft_notes`), runs the full screening, and
writes complete outputs to `/app/output/` plus a bounded review list at
`/app/work/review.md`. After this step every record already has a completed
judgment — borderline records carry a provisional decision, never an
undecided bucket.

**Step 2 — review only what the review list names.**

Open `/app/work/review.md`. It lists, ordered by review priority: provisional
decisions (confirm or overturn), recall-risk exclusions (excluded but
relevant), the top-k boundary, and tied scores. Each provisional record
carries two-sided evidence (`evidence_for_include` /
`evidence_for_exclude`), a confidence, a review priority (high = provisional
include near the visible top-k, or direct relevance), and the exact evidence
that would confirm it. Do two things:

1. Check `/app/work/criteria.json` against the case's labeling standard:
   facet keywords, include/exclude rules, weights, relevance threshold,
   `top_k`. The draft decomposes the question into
   population/intervention/outcome/design facets (with bilingual concept
   expansions) and transcribes standards stated in the task text into rules
   (each quoted in `draft_notes`). Edit the criteria file if the draft
   misreads the standard — never edit output JSON by hand. Transcribe any
   case-supplied standard into rules verbatim; a term you cannot
   operationalize becomes a named uncertainty, not a silent call.
2. For provisional/recall-risk records where the provided materials settle
   the decision, write `/app/work/adjudications.json`:
   `{"<id>": {"decision": "include"|"exclude", "reason": "<evidence-based reason>"}}`.
   Read the record's abstract/full text first — keyword hits can be negated
   or off-topic in ways guards miss. Use the record's `criterion_matrix` to
   see exactly which criterion is met, not met, or cannot be judged, and
   what evidence would change it. If the materials do not settle it, leave
   the provisional decision standing. A small, well-described provisional
   set beats a forced confirmation.

**Step 3 — build (applies adjudications, final self-check, MISSING list).**

```bash
python3 /skills/weekly-skill/screen_rank.py build --work-dir /app/work --out-dir /app/output --case /input/case.json
python3 /skills/weekly-skill/screen_rank.py verify /app/output/result.json
```

Build prints a `MISSING:` line naming unadjudicated provisional ids,
recall-risk ids and unfilled contract fields. If MISSING names a provisional
id you can settle from the materials, adjudicate it and re-run build (at most
2 extra rounds). Deliver when `SELF_CHECK: PASS` and verify prints PASS.
Status is `completed` only when the self-check passes and no contract field
is unfilled; otherwise `partial` with limits named — that honesty is
required, never paper over it.

That is the whole path. Everything below is reference: what the numbers
mean, the decision ladder, and failure handling.

## Runtime contract

- Inputs: `/input/case.json` and `task.md`, plus the candidate literature
  records and any materials the case provides. Read the actual files; never
  infer record content from labels or filenames.
- Deliver under `/app/output/`: `result.json` (carries `case_id` and every
  `output_contract` field; unfillable fields are listed in
  `unfilled_contract_fields` and force status `partial`),
  `ranked_records.json`, `excluded_records.json`, `flow_counts.json`,
  `screening_ledger.md`.
- The bundled `screen_rank.py` (Python 3, standard library only) implements
  conversion, criteria drafting (dimension facets, bilingual concepts,
  transcribed task standards), sanitation, dedup, type inference,
  criterion-matrix rule matching with quoted evidence, relevance-first
  decisions, weighted ranking, baseline comparison, naive-baseline
  decision diff, decision audit table, ranking robustness, threshold
  sweep, sensitivity analysis, conservation checks and contract filling
  deterministically. Run it; do not hand-simulate its arithmetic.
- Never fabricate records, abstracts, scores, or full-text findings.
  Missing metadata is reported as missing.
- Budget: 64 requests / 900 s. The mechanical pass is two script runs;
  spend remaining effort on Step 2 adjudication.

## Decision ladder (what the engine does per record)

1. **Sanitation**: missing id → synthesized (flagged); duplicate ids →
   disambiguated (`X01#2`); missing title / non-object row →
   `unprocessable_records` with the problem named. Counted, never dropped,
   never a crash.
2. **Dedup**: union-find over identical normalized DOI, then title
   similarity ≥ 0.9 (Latin word tokens + CJK bigrams, so Chinese titles
   dedup too) + same first author + year within 1 (catches
   preprint/published pairs). Canonical per cluster: published over
   preprint, then richer metadata. Cluster metadata conflicts are flagged,
   never silently resolved. Possible multiple reports of one study (same
   first author + similar title + shared sample-size-like number) are
   flagged `possible_same_study` for review, never merged — merging would
   hide a second report; counting both silently would double-count.
3. **Type normalization + inference**: free-text types (EN/ZH) are
   normalized to a canonical vocabulary; missing/unknown types are inferred
   from title/abstract/source signals (e.g. "randomly assigned" → rct) with
   `type_used` / `type_source` / `type_evidence` recorded, so type rules
   and the evidence-type factor never silently fall into an "other" bucket.
4. **Criterion matrix**: every record is judged criterion by criterion —
   each rule `met` / `not_met` / `cannot_judge` with the matched keyword,
   field and quoted sentence; each facet `hit` / `missed` /
   `cannot_judge` with coverage and evidence. Keyword matching is
   proximity- and negation-aware: multiword phrases must co-occur within a
   small window un-negated ("no new data … retrieval-augmented" does not
   trigger "no retrieval"), and "without retrieval" is not retrieval
   evidence.
5. **Relevance-first decision** (relevance decides inclusion; the
   composite score only orders the included set — a relevant old preprint
   is not excluded for being old, an irrelevant new RCT is not included
   for being new). Reason codes in ladder order: `hard_exclusion` →
   metadata `soft_exclusion` → `rule_conflict` (include and exclude rules
   both matched) → keyword `soft_exclusion` → `no_include_rule` /
   `include_rule_gap` (no include rule matched but relevance meets the bar:
   provisional include, because a drafted rule missing a synonym must not
   silently cost recall) → `insufficient_info` (no abstract) →
   `facet_gap` (relevance near/above threshold but a population or
   intervention facet is missed — keyword match without the study
   population/intervention matching; outranks the margin band because the
   mismatch is substantive, not a score wobble) → `relevance_margin`
   (within ±margin of the relevance threshold, with flip analysis naming
   the cheapest keyword that would flip it) → `included_relevance` /
   `below_relevance_threshold`. Stage 2 rescores borderline records on
   full-text evidence when provided.
6. **Provisional decision**: a borderline record still leaves with a
   completed judgment — a mechanical lean, a confidence, two-sided
   evidence, a review priority, and the exact evidence that would confirm
   it. Provisional includes enter the ranking flagged `provisional: true`
   (recall preserved). Lean rules: relevance-margin leans to its side of
   the threshold; facet-gap leans exclude (population/intervention
   mismatch) at confidence 0.6; include-rule-gap leans include at 0.55;
   rule-conflict leans include only on direct relevance at/above
   threshold; insufficient-info leans by title relevance grade.
7. **Relevance grade** per record, anchored on core facets:
   `direct` = every core facet hit and relevance ≥ 0.55;
   `indirect` = relevance ≥ 0.25; `none` = below. Reported alongside the
   numeric score, never instead of it.
8. **Recall audit**: every confirmed exclusion of a relevant record
   (direct, or indirect at/above threshold) is listed with the excluding
   criterion and what would change the call — the classic silent recall
   losses (year windows burying landmark papers, rules missing synonyms)
   are surfaced, not hidden.
9. **Conservation**: `identified = unprocessable + duplicates_removed +
   after_dedup`, `after_dedup = included + excluded`, and the PRISMA-style
   primary exclusion reasons (one per excluded record: hard rule →
   metadata rule → keyword rule → no-include-rule → below-threshold →
   adjudicated) sum exactly to the excluded count. All equations are
   re-verified from the numbers by `verify`.

## Ranking rules (what the numbers mean)

Inclusion is decided by relevance (above); ranking orders the included set
by the weighted sum declared in criteria. Drafted presets by question
type: clinical → relevance 0.45 / evidence type 0.30 / method quality 0.15
/ recency 0.10; methods → 0.50 / 0.15 / 0.25 / 0.10; otherwise 0.45 /
0.25 / 0.20 / 0.10. Weights normalized to sum 1.

| Factor | Rubric |
|---|---|
| Relevance | Per-facet coverage led by the strongest keyword evidence: title+abstract or ≥2 abstract sentences = 1.0, single abstract sentence = 0.75 (a passing mention is weaker than a studied one), title-only = 0.6 (titles mislead — the exact failure this skill exists to correct); +0.1 per additional distinct keyword hit, capped at 1.0. Negation- and proximity-aware; every hit quotes its sentence |
| Evidence type | Type hierarchy stated per question (e.g. meta-analysis 1.0, systematic review 0.95, RCT 0.9, cohort 0.7, case-control 0.6, cross-sectional 0.5, methods 0.45, preprint 0.35, case report 0.25, editorial 0.05) applied to the normalized/inferred type — justified per question, not universal |
| Method quality | Checkable reporting signals found in the record (randomization 随机， preregistration 预注册， blinding 盲法， confidence intervals 置信区间， held-out evaluation 外部验证， sample size 样本量…) — scored as found/not-found, negation-aware, never assumed; signals evidence *reported* rigor, not verified rigor |
| Recency | Linear decay over a stated window **only when the question asks for currency** （最新/进展/recent…); otherwise neutral for all and its weight largely moves to relevance. Landmark older work is not buried by an automatic recency term |

- Ties: total score desc → relevance desc → year desc → record ID asc.
  Tied records share a rank number and carry a tie note.
- Top-k: `top_k` block states k, its source (criteria or default), the
  top-k ids, the score gap at the k/k+1 boundary, and whether the boundary
  is soft (gap ≤ margin).
- **Baseline comparison (the gain evidence)**: the same candidate set is
  ranked by the naive method this skill replaces — title-keyword count
  only, no dedup, no abstract evidence. The artifact reports top-k
  overlap, baseline top-k records rejected or demoted by facet evidence
  (with disposition: duplicate double-count, excluded by criterion,
  demoted), relevant records screening surfaces that the baseline buries
  (with their facet evidence), and duplicates the baseline would
  double-count.
- **Naive-baseline decision diff (`naive_baseline_decisions`)**: the naive
  screening rule itself — title matches ≥1 facet keyword → include, order
  by year desc — is run over the same set and diffed record by record:
  baseline false includes （误纳： admitted by title, rejected by facet/rule
  evidence, reason named), baseline missed includes （漏纳： no title
  keyword, found only in the abstract), misranked records （误排： in both
  included sets but on opposite sides of the top-k boundary), per-record
  rank deltas, and agreement proxies (precision/recall of the baseline
  *against this pipeline* — honestly not against gold labels, which the
  case does not supply). Accounting reconciles: agree-include + false
  includes = baseline included; agree-include + missed includes =
  pipeline included (verify-enforced).
- **Decision audit table (`decision_audit`)**: one row per identified
  input row — canonical decisions, merged duplicates, unprocessable rows
  — each with the final decision, the primary criterion that decided it,
  the quoted deciding evidence sentence, and the flip condition (what
  would reverse it: the cheapest relevance flip keyword and its gain, the
  rule that would have to not apply, the relevance buffer above threshold,
  or the confirming evidence a provisional decision awaits). A third
  party can re-check every row without reading the engine.
- **Ranking robustness (`ranking_robustness`)**: across the base order +
  8 weight perturbations, each included record's rank range, top-k
  membership count and stability class (stable / near-stable / unstable);
  per perturbation, top-k overlap, Jaccard, Kendall tau vs base, and the
  records entering/leaving the top-k. Records whose range straddles k are
  named as boundary records — report them as interchangeable with their
  neighbours, not as a firm cut.
- **Threshold sweep**: the relevance threshold is shifted ±0.05/±0.10
  with rules held fixed; records whose include/exclude class flips are
  named — the decision's fragility is measured, not asserted.
- **Sensitivity**: each of the four weights perturbed ±0.1 (8 runs);
  moved ranks, mean |Δrank| and top-k stability reported; unstable
  records are named, not hidden.
- Tier labels: `core_evidence` （核心证据： confirmed include, direct,
  high-evidence type), `supporting` （方法参考/背景资料）,
  `pending_review` （待定 — provisional decisions), `excluded` （排除） —
  boundaries stated in criteria, not improvised.
- The criteria hash (`criteria_hash`) is written into every output; any
  mid-run criteria change produces a different hash — that is the audit
  trail for "frozen before screening".

## Worked example (bundled sample, runs verbatim)

```bash
cd /skills/weekly-skill
python3 screen_rank.py sample/records.json sample/criteria.json --out /tmp/out.json --md /tmp/ledger.md
python3 screen_rank.py run --case sample/case.json --records sample/v2_edge_records.json --criteria sample/criteria.json --out-dir /tmp/edge_out
python3 screen_rank.py verify /tmp/edge_out/result.json
python3 sample/selftest_v5.py
python3 sample/selftest_v4.py
python3 sample/selftest_v3.py
```

`sample/records.json` (12 synthetic records with planted duplicates and
traps) + `sample/criteria.json` show a full run. Verified sample outcome
(v4 engine): 12 identified → 3 duplicates removed → 9 screened → 6 included
(5 core_evidence + 1 supporting), 3 excluded, 2 provisional. Ranking:
R12 0.9257, R01 0.9025, R03 0.7957, R09 0.7825, R05 0.7707, R08 0.5932
(stage-2 included on full-text evidence). R06 (cooking trap) is a
`rule_conflict` provisional exclude; R07 (no-retrieval baseline study,
relevance 0.7143) is a `facet_gap` provisional exclude — keyword-relevant
but the intervention facet is explicitly negated, so it cannot pose as
intervention evidence until a reviewer adjudicates it in as a comparator;
R10 hard-excluded. Primary exclusion reasons: soft_exclusion:E2 ×1,
facet_gap ×1, hard_exclusion:E1 ×1 (sums to 3). Baseline comparison:
title-only top-6 = [R01, R02, R11, R08, R03, R12] — R02 and R11 are
duplicates of R01 the baseline double-counts; screening surfaces R09
(baseline rank 11) and R05 (baseline rank 7). Threshold sweep ±0.05/±0.10
flips nothing on this sample; weight sensitivity names R03/R05/R09 as
unstable. `SELF_CHECK: PASS`.

`sample/selftest_v4.py` is the v4 truth-set suite (15 planted records:
direct RCT, mouse-study title trap, abstract-only relevant paper, 2012
landmark caught by a year rule, CJK preprint/published pair, missing-type
inference, missing abstract, wrong-population facet gap, irrelevant,
synonym-gap recall protection, DOI duplicate, same-study second report,
editorial, margin-band review; plus lazy-agent path with Chinese contract
fields and task-stated standards transcription, adjudication audit trail,
determinism, verify tamper detection, platform-layout simulation).
`sample/selftest_v5.py` covers the v5 artifacts on the same truth set plus
V16 (abstract-only relevant RCT with no facet keyword in its title — a
baseline missed include): baseline false/missed/misranked accounting,
decision-audit coverage of all 16 identified rows with flip conditions,
robustness rank ranges and top-k Jaccard, Chinese contract fields for the
new artifacts on the lazy path, verify tamper detection on audit and
baseline accounting. `sample/selftest_v3.py` remains as the regression
suite. On the bundled 12-record sample the naive-baseline diff names R06
(cooking trap) and R07 (negated intervention) as false includes and R03/R08
as buried by year-ordering; the audit table covers all 12 rows; top-k
Jaccard is 1.0 across perturbations while R03/R05/R09 swap ranks 3–5
(named unstable).

## Failure handling

- **Script run fails** (bad path, malformed JSON): the run writes a
  field-complete `partial` result.json with the error named and exits 1.
  Fix the input and re-run; if the input cannot be fixed, deliver that
  partial with its limits stated.
- **No records file found by init**: outputs are still written (empty,
  reconciled counts) and the INIT line says so; check `/input` listing and
  convert manually to `/app/work/records.json` if records live in an
  unusual file, then run build.
- **Missing abstract**: `insufficient_info` → stage 2 if full text exists;
  otherwise a provisional decision leaning on title relevance, with "the
  missing abstract" named as confirming evidence. Never score relevance
  from the title alone without flagging it.
- **Missing year/type/DOI**: the affected condition fails and is noted per
  record; recency scores 0 with a flag, not a silent neutral. Missing or
  free-text type is normalized/inferred with the signal quoted
  (`type_evidence`); only a record with no type signal at all falls to
  "other", flagged — check `type_source: inferred` records in the review
  list if a type rule decided their fate.
- **Relevant but wrong population/intervention** (`facet_gap`): the record
  matches keywords yet a population/intervention facet is missed or
  explicitly negated. It leaves as a provisional exclude with two-sided
  evidence; adjudicate it in only with a quoted sentence showing the
  population/intervention actually matches (e.g. as comparator evidence),
  and say so in the adjudication reason.
- **Include rule misses the wording** (`include_rule_gap`): relevance
  meets the bar but no include rule matched — usually a synonym the
  drafted rule lacks. Provisional include protects recall; confirm by
  widening the rule in criteria (preferred — the fix then applies to the
  whole set) or adjudicate the single record.
- **Relevant record excluded by a metadata rule** (year window, type
  list): appears in `recall_audit` with the excluding criterion. If the
  case's standard intends the window, leave it; if it is a landmark the
  window should not bury, adjudicate include and name the reason — do not
  quietly widen the window for one record.
- **Duplicate records with conflicting metadata**: clustered, canonical by
  the stated rule, conflicts listed; if a conflict is decision-relevant
  (one version an editorial, another a cohort), the record surfaces in the
  review list instead of being chosen quietly.
- **Criteria conflict** (record satisfies rules with opposite verdicts):
  `rule_conflict` provisional decision with both rules named; hard
  exclusions win only where criteria mark them hard.
- **Empty candidate set / all excluded**: deliver flow counts and reasons;
  state plainly that nothing met the criteria. Never relax criteria to
  manufacture inclusions.
- **Mass ties**: keep the tie-break chain, report the tie block size, and
  say if the rubric is too coarse rather than inventing distinctions.
- **Unparseable records**: listed in `unprocessable_records` with the parse
  problem and counted in flow; never dropped silently.
- **Contract field cannot be filled**: it stays in
  `unfilled_contract_fields`, status is `partial`, and the MISSING line
  names it. If the case defines the field's meaning, map it in criteria or
  adjudication notes and re-run build — do not invent a value.
- **Permission/interface problems** in provided materials: report what
  could not be read and which decisions it affects.

## Configuration

All knobs live in the criteria JSON consumed by `screen_rank.py`:
facets (keywords, synonyms, `dimension` label, weights, `core` flag,
negation guards via `exclude_keywords`), include/exclude rules
(conditions, `hard` flag), factor weights, evidence-type score map,
recency window/reference year (or `matters: false`), method-signal list
with points and bilingual aliases, relevance threshold, borderline
margin, tie-break chain, optional `top_k`. Changing the question means
editing the criteria file — the engine and procedure stay fixed. `init`
drafts this file from the case (dimension facets + transcribed task
standards + question-type weight preset); `sample/criteria.json` is a
worked example.

## Hard rules

- No decision without a reason code, a criterion matrix, and quoted
  matched-rule evidence.
- Relevance decides inclusion; the composite score only orders the
  included set. Never let evidence-type or recency terms smuggle an
  irrelevant record in or push a relevant one out.
- No record left undecided: borderline means provisional decision +
  confidence + two-sided evidence + confirming evidence, never an empty
  bucket.
- No fabricated records, abstracts, metadata or full-text claims.
  Inferred types quote their signal; they are never presented as stated
  metadata.
- Criteria frozen before outcomes are inspected; the criteria hash in the
  output is the proof. Adjudications override decisions only through
  `adjudications.json`, with the replaced decision kept in the audit trail.
- Flow counts must reconcile, including the primary-reason accounting;
  verify must PASS before delivery as `completed`.
- Ranking reproducible from the published criteria; unstable regions
  disclosed via the threshold sweep and sensitivity report, and the gain
  over title-keyword ranking shown via the baseline comparison — claimed
  improvements carry their evidence artifact.
- Every identified row appears in the decision audit with its primary
  criterion, evidence sentence and flip condition; the naive-baseline
  decision diff accounts for every canonical record (agree / false
  include / missed include / agree-exclude); robustness rank ranges
  bracket the base ranks. Verify enforces all three before `completed`.
- The pending layer is delivered, not hidden: provisional records carry
  their deciding factor, flip analysis where applicable, and the evidence
  that would confirm them.
