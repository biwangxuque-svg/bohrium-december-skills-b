---
name: search-coverage-omission-analysis
description: Measure how complete a literature search really is against a frozen, auditable reference set — build and freeze the known-item denominator, match every reference item against every source's results with tiered identifier rules, classify each miss to a specific query/field/source cause with evidence, quantify per-source unique yield and overlap, bound the unknown with capture-recapture under stated assumptions, test saturation, and run targeted supplementary searches whose gain is proven by new reference hits, not asserted. Use when a search must demonstrate coverage and explain its omissions rather than merely return many records.
---

# Search Coverage & Omission Analysis — 检索覆盖率与遗漏分析

## Principle

A search that returns many records has proven nothing about what it
missed. Coverage is only meaningful against a denominator that was
fixed independently of the search results: a frozen reference set of
known-relevant items. Every coverage number in this skill is
"reference items found / reference items that exist", every miss is
attributed to a specific query, field, limit, or source with the
evidence for that attribution, and every supplementary search must
prove its value with new reference hits. Four failure modes are
explicitly banned:

1. **Defining the denominator from the results** (recall computed
   against what the search itself returned — coverage is then
   ~100% by construction).
2. **Treating "not found" as "not relevant"** (unmatched reference
   items silently dropped instead of counted as misses).
3. **Generic attribution** ("database coverage" / "keywords could
   be better") that never names the query block, field, date
   window, or source responsible.
4. **Empty supplementary searching** (re-running the same query
   with cosmetic synonym swaps, gaining zero new items, and
   reporting that omission "decreased").

Bounded claims only: "misses found by method X" is a fact;
"total misses in the world" is an estimate that must carry its
assumptions (Step 6). This skill does not replace database access,
full-text reading, or a systematic review's formal screening
protocol; it audits a search's completeness and drives its repair.

## Runtime contract

- Inputs: `/input/case.json` and `task.md`, plus whatever the case
  provides: search logs / query definitions, per-source result
  sets, reference lists (seed papers, guideline bibliographies,
  prior-review included studies), citation graphs, abstracts/PDFs.
  Read the actual files; never infer record content, hit counts,
  or indexing from labels or filenames.
- Work under `/app/work`. Deliver under `/app/output/`:
  `result.json` carrying `case_id` and every field of the case
  output_contract, plus coverage artifacts:
  `coverage_report.md` (human-readable report),
  `seed_status.csv` or the JSON seed table (per-reference-item hit
  status), and `remediation_log.md` (supplementary searches run
  and their measured gain).
- Write a provisional `result.json` early (honest partial state:
  reference set inventoried, matching not yet run), then improve
  incrementally within budget (64 requests / 900 s).
- Honest status always: completed / partial with named limits.
  **Never fabricate hit counts, database contents, indexing
  claims, or citation counts.** A count you did not obtain from
  provided materials or a tool you actually ran does not exist.
  Missing metadata is reported as missing and routed to the
  evidence-needed list, never filled by guesswork.
- The bundled `coverage_analysis.py` (Python 3, standard library
  only) performs the mechanical core deterministically: tiered
  matching, per-source and combined recall, unique contributions,
  overlap matrix, evidence-gated miss classification, saturation
  curve, capture-recapture bounds, and a remediation plan ranked
  by known-seed yield. Use it for every computation it covers;
  reserve your own judgment for reference-set construction,
  adjudication of near matches, cause confirmation, and
  supplementary-search design. Its input schema is documented in
  the script header and in `templates/`.

## Step 1 — Fix the question and the search under audit

1. Restate the research question in one sentence, decomposed into
   concept blocks (population/setting, intervention/exposure,
   comparator, outcome, context). Concept blocks are the unit of
   later query diagnostics — a miss is blamed on a block, not on
   "the query".
2. Inventory the search being audited exactly as run: per source,
   the verbatim query string(s), fields searched, date/language/
   type limits, run date, and result count **as recorded in the
   provided materials**. If a query or count is not in the
   materials, write "not provided" — do not reconstruct it from
   memory of similar searches.
3. Freeze this inventory before measuring coverage. Any later
   change to queries or limits is a supplementary search
   (Step 7), logged as such, never edited into the baseline.

## Step 2 — Build and freeze the reference set (the denominator)

The reference set is built **independently of the audited search's
results**. Acceptable sources: included studies of a prior
systematic review on the question, guideline/reference-list
bibliographies, expert-nominated known items, the case-provided
seed list. Items discovered by the audited search itself may be
added only if their relevance is established independently
(e.g. they appear in a guideline bibliography) — and the
provenance must say so.

For each reference item record: stable ID, DOI (normalized),
title, first author, year, language, document type, inclusion
reason (why this item is known-relevant), provenance (which list
it came from), and status flags:

- `eligible` — counts in the denominator;
- `retracted` / `withdrawn` — reported, excluded from the
  eligible denominator (a search retrieving it is not rewarded;
  a search missing it is not penalized);
- `unavailable` (no full text obtainable) — **stays in the
  denominator for retrieval coverage**: a search can find the
  bibliographic record even when the full text is paywalled.
  Flag it, because it matters downstream, but do not use it to
  shrink the denominator;
- duplicates (same DOI, or same paper exported twice) — merged,
  counted once, merge logged.

Also capture, where the materials allow, the diagnostic fields
that later make miss classification evidence-based rather than
speculative: `indexed_in` (sources known to index the item or its
journal), `keywords` (title/abstract terms), `controlled_terms`
(MeSH/Emtree/etc. assigned), `term_locations` (where the matching
terms occur: title / abstract / keywords / full text only).

**Freeze the set**: assign a version (`v1-frozen`, date, item
count, hash or item list). Coverage is always reported against a
named version. If supplementary searching later justifies adding
items, that creates `v2` with a change log — baseline coverage
against `v1` is still reported, so the denominator can never be
quietly edited to flatter the result. State the reference set's
own limitation plainly: it is a sample of relevant literature
assembled by stated means; relevant items absent from it are
invisible to this measurement (Step 6 bounds that invisibility,
it does not remove it).

## Step 3 — Match every reference item against every source

Matching is tiered, and the tier is part of the result:

| Tier | Rule | Counts as hit? |
|---|---|---|
| `exact_id` | record ID equals reference ID | yes |
| `exact_doi` | normalized DOIs equal (strip resolver prefixes, lowercase) | yes |
| `approx_title_author_year` | normalized-title token Jaccard ≥ 0.90 **and** same first-author surname **and** year within ±1 | yes, flagged approximate |
| `candidate_title_only` | title Jaccard ≥ 0.97 but author/year rule failed | **no** — adjudication queue |

Rules:

- The approximate tier exists for real-world mess: preprint vs
  published versions, punctuation/title variants, online-first
  vs issue year. It is deliberately conjunctive (title **and**
  author **and** year) so that a same-title different paper
  cannot pass.
- Every `candidate_title_only` pair goes to an adjudication
  queue with the deciding evidence named (check DOI, author
  list, journal, abstract). Adjudicate only from provided
  materials; unresolved candidates stay uncounted, and coverage
  is reported as an interval: confirmed recall, and recall if
  all candidates were confirmed. Never split the difference.
- Cross-source record identity (for overlap analysis) uses the
  same normalization: DOI first, else normalized title, else ID.
  Report total unique records after cross-source deduplication
  alongside raw per-source counts — summing raw counts across
  sources double-counts and inflates apparent yield.
- Output of this step is the per-item status table: every
  reference item exactly once, with `hit` + matched source(s) +
  tier, or `missed`. An item with no row is a bug, not a
  rounding choice.

## Step 4 — Compute coverage, overlap, and marginal yield

From the status table (script does this deterministically):

- **Per-source seed recall** and **combined recall** =
  eligible reference items hit / eligible denominator; omission
  rate = 1 − combined recall. Always with numerator and
  denominator shown (`7/16 = 0.4375`), never a bare percentage.
- **Unique contributions**: reference items only that source
  found, and records only that source returned. A source with
  zero unique seed contributions may still be worth keeping
  (unknown items), but the report must say its measured unique
  yield on known items is zero.
- **Leave-one-out loss**: combined recall minus recall without
  that source — the source's irreplaceable contribution.
- **Overlap matrix**: pairwise record intersection/union/Jaccard
  and seed intersection. High record overlap with low seed
  overlap (or vice versa) is a diagnostic signal, not trivia:
  it separates "sources return the same records" from "sources
  find the same relevant items".
- **Saturation curve**: cumulative seed recall and cumulative
  unique records as sources are added in a stated order
  (protocol order, or largest-first — state which). Saturation
  *with respect to the reference set* is reached when an added
  source contributes zero new reference items; whether that
  implies saturation for unknown items is a Step 6 question and
  must not be conflated.

## Step 5 — Classify every miss (diagnostic taxonomy)

Every missed eligible item gets a primary cause plus any
contributing causes, each with its evidence. A cause is assigned
only when the input carries the evidence for it; otherwise the
item is `M10` with the exact missing evidence listed. Guessing a
cause is worse than admitting M10, because a guessed cause
produces a confident, wrong repair.

| Code | Cause | Evidence required | Typical repair |
|---|---|---|---|
| M1 | Terminology gap — seed's own synonyms/abbreviations absent from query concept blocks | seed keywords vs block terms comparison | add the missed items' terms to the losing block |
| M2 | Controlled-vocabulary gap — seed's MeSH/Emtree terms not in query | seed controlled terms vs query controlled terms | add terms; check explosion |
| M3 | Field restriction — matching terms occur only in fields not searched (keywords/full text) | seed term_locations vs fields_searched | broaden fields or add field-specific query |
| M4 | Date-window exclusion — seed year outside every source's date range | seed year vs date_range | widen window, or reclassify as out-of-scope by protocol |
| M5 | Language-limit exclusion | seed language vs language limits | drop limit or add language-specific search |
| M6 | Source gap — item/journal not indexed in any searched source | seed indexed_in vs searched sources | add an indexing source; log coverage-list check |
| M7 | Identifier anomaly — near match exists but failed hit rules (DOI typo, title change, preprint pair) | candidate pair with similarity scores | adjudicate; fix identifiers; re-match |
| M8 | Query-logic exclusion — NOT term or over-narrow AND block removes the item | seed terms ∩ exclusion terms, or ablation result | relax logic; prove by ablation |
| M9 | Record gap — source claims indexing but the record is absent from the export | indexing evidence + absent record | re-export / query the source directly by DOI/title; log discrepancy |
| M10 | Unclassified — evidence insufficient | (absence is the point) | collect listed evidence first |

Primary-cause priority: structural exclusions that fully explain
the miss (M4, M5, M6) outrank query-side causes (M8, M3, M1,
M2), which outrank identifier anomaly (M7). Contributing causes
are still listed — an item can be both outside the date window
and terminologically invisible, and fixing only the window would
not retrieve it.

**Query-term diagnostics** (which block loses items): for each
query, report its own seed recall. To blame a block, run an
ablation: remove or relax one block at a time and measure seed
recall change. A block whose removal recovers reference items is
over-narrow; a block whose removal recovers nothing is not the
problem, whatever it looks like. Where re-running queries is
impossible (static case materials), use the term-level evidence
(M1/M2/M8 comparisons) and label block attribution as
term-evidence-based, not ablation-proven.

**Known-item spot checks**: for a sample of misses, verify by
direct lookup in the provided materials (search the source's
result set / citation graph for the item's DOI or exact title).
This distinguishes "the query didn't retrieve it" from "the
record isn't in this source at all" (M9 vs M1) — the single
most consequential distinction for repair, and the one generic
attribution always skips.

## Step 6 — Bound the unknown (capture-recapture, honestly)

Reference-set recall measures misses among known items. For
unknown items, two-source capture-recapture gives a rough bound:
with list sizes n1, n2 and overlap m, the Chapman estimator
N = ((n1+1)(n2+1)/(m+1)) − 1 estimates the total retrievable
population; unseen ≈ N − observed union. Report it **only**
with its assumptions attached:

- closed population; independence of the two captures; equal
  catchability; perfect matching.
- Bibliographic databases violate independence (shared journal
  coverage → positive dependence → N biased **down**) and equal
  catchability (language, prestige, indexing lag). The estimate
  is therefore a soft lower-bound-flavored number, reported as
  a range across source pairs with confidence intervals, never
  as "the true total is N".
- The all-records version estimates the universe of records this
  kind of search retrieves, **not** the number of relevant
  papers. A relevant-population estimate requires both lists to
  be relevance-filtered by identical criteria first.
- The seed-hits-only version is a diagnostic: applied to known
  items it should roughly recover the reference population;
  wild divergence signals dependence/matching problems. It does
  not estimate unknown relevant papers.
- Zero overlap → not estimable. Say so; do not substitute a
  guess.

Language discipline: "Method X found k additional relevant
items" is a reportable fact. "Approximately N relevant items
exist, of which we found p%" is an estimate and must carry the
assumptions and interval every time it appears, including in
summaries.

## Step 7 — Supplementary searching with proven gain

Design repairs from the classified misses, ranked by expected
yield = number of missed reference items attributed to the cause
(known-seed yield). State plainly that yield on unknown items is
an extrapolation until measured.

Repair menu, matched to causes: add synonyms/abbreviations from
the missed items themselves (M1); add controlled terms (M2);
broaden fields (M3); widen date window (M4); drop/add language
search (M5); add a source that indexes the missed items —
verified against the source's journal coverage, not assumed
(M6); adjudicate identifier variants (M7); relax NOT/AND logic
proven by ablation (M8); re-export or direct-lookup (M9).

**Citation chasing** is a first-class supplementary method, run
and measured separately: backward (references of included items
and of missed seeds) and forward (items citing them). Report
candidates examined, new relevant items found, and missed seeds
recovered, per direction. A seed recovered by chasing is proof
the database search missed a retrievable item — log it as
supplementary retrieval with provenance, and feed its
terminology/indexing back into Step 5 (why didn't the query get
it?).

Every supplementary round is logged: what changed (verbatim new
query / new source / chasing set), records returned, **new
reference items gained**, new relevant items gained, and recall
before → after. A round with zero new reference items is
reported as zero gain — it is evidence about saturation only if
the round was genuinely different (new source, materially
revised query, chasing), not a cosmetic re-run.

**Stopping rule**: stop when one full round (new or revised
source coverage + materially revised query + one chasing round)
adds zero new reference items **and** every residual miss
carries an explained cause (out-of-scope by protocol limits,
not indexed in any searched source, or identifier-unresolvable
after adjudication). Report residual omission as: count, causes,
and the Step 6 bound on what may remain unseen.

## Step 8 — Closed-loop verification

1. **Recompute from scratch**: re-run the script on the final
   inputs; confirm the status table covers every reference item
   exactly once and all counts reconcile (hits + misses =
   eligible denominator; per-source unions match the overlap
   matrix).
2. **Adjudication audit**: re-check a sample of approximate hits
   and all confirmed candidates against the underlying records;
   report how many approximate hits were verified and whether
   any were overturned (overturned hits reduce recall — apply
   the correction, don't footnote it away).
3. **Cause audit**: for each cause class, verify at least one
   exemplar miss end-to-end (the evidence chain from seed
   metadata → cause → repair → measured gain or explained
   residual). Classes with no verified exemplar are labeled
   unverified.
4. **Before/after statement**: baseline recall (frozen reference
   version) → post-repair recall, with the supplementary rounds
   that produced the change. If no supplementary searching was
   possible in the case materials, deliver the diagnosis and
   ranked repair plan as the result, with status partial and
   the reason stated — a proven diagnosis with an unexecuted
   repair plan is a valid result; a claimed improvement without
   new hits is not.

## Output (per case, follow output_contract fields)

`result.json`: case_id; question and concept blocks; audited
search inventory (per-source queries, fields, limits, counts as
provided); reference-set description (version, provenance,
raw/deduped/eligible counts, exclusions with reasons);
coverage (per-source and combined recall with numerators and
denominators, adjudication interval); per-item seed status
table; missed items with causes and evidence; overlap matrix;
unique contributions and leave-one-out losses; saturation
curve; capture-recapture bounds with assumptions; query
diagnostics; citation-chasing yield; supplementary rounds with
measured gains; residual omission statement; run status,
uncertainties, and reproducibility info (input hash, script
version, thresholds). `coverage_report.md`: the same in
human-readable form. `remediation_log.md`: each supplementary
round's change and measured gain. Every number in the report
must be traceable to the status table or a logged round.

## Failure handling

- **No reference set provided and none constructible** from the
  materials: coverage cannot be computed. Deliver the search
  inventory, per-source overlap/yield analysis, and a
  reference-set construction plan; status partial, reason
  stated. Do not manufacture seeds from the search's own top
  results (that is failure mode 1).
- **Reference items with unusable identifiers** (no DOI, garbled
  title): keep them in the denominator, mark matching as
  manual-only, route to adjudication; excluding them silently
  shrinks the denominator.
- **Retracted/withdrawn items**: excluded from the eligible
  denominator, listed with status; if the audited search
  retrieved one, note it (retrieval worked; eligibility is a
  screening matter).
- **Duplicate reference items / duplicate records**: merged by
  stated rules, merges logged; conflicting metadata inside a
  merge (different years/DOIs) is flagged, and if the conflict
  affects hit status the item goes to adjudication.
- **Source timeout / missing export / permission failure**:
  the source is reported as not searched (not as zero-yield);
  coverage is computed over sources actually searched, with
  the gap named. Never impute a missing source's results.
- **Empty result set from a source**: a real zero — recall
  contribution 0, overlap 0, capture-recapture pairs involving
  it not estimable. Report it as a finding (query or source
  failure), not an error to hide.
- **Reference set smaller than ~10 items**: recall percentages
  swing wildly per item; report counts first, percentages
  second, and widen all interval language accordingly.
- **Conflicting evidence about indexing** (coverage list says
  indexed, export lacks the record): classify M9, log both
  pieces of evidence, recommend direct lookup; do not resolve
  by preference.
- **Case materials insufficient for supplementary searching**:
  deliver diagnosis + ranked repair plan, status partial
  (Step 8.4). Do not simulate supplementary results.

## Configuration

Knobs live in the input JSON consumed by `coverage_analysis.py`
(schema in the script header; templates in `templates/`):
reference-set items with diagnostic fields, per-source metadata
(date_range, languages, fields_searched), queries with concept
blocks / controlled terms / exclusions / hit lists, citation-
chasing candidate lists, and source order for the saturation
curve. Matching thresholds are fixed constants in the script
(title Jaccard 0.90 for approximate hits, 0.97 for adjudication
candidates) and are echoed in every output's reproducibility
block; changing them means changing the script version and
re-reporting. Cause priority and remediation text are likewise
in the script, so two runs on the same input produce identical
diagnoses. `sample/input.json` is a worked example with planted
misses of every cause class; `sample/coverage_report.md` shows
the full output (see `self-test.md`).

## Hard rules

- No denominator derived from the search's own results.
- No reference item dropped from the table: hit, missed, or
  adjudication-pending — exactly one state each, always counted.
- No cause assigned without its evidence in the input; M10 with
  an evidence-needed list beats a confident guess.
- No supplementary gain claimed without new reference hits
  (or new relevant items with provenance) in a logged round.
- No capture-recapture number without assumptions, interval,
  and the downward-bias warning.
- No fabricated hit counts, indexing claims, or citation data.
- Reference-set versions are frozen; denominator edits create a
  new version with a change log, baseline coverage still shown.
