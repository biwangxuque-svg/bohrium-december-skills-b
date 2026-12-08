---
name: research-frontier-trend-analysis
description: Analyze research frontiers and trends from a defined literature corpus with computed, re-checkable evidence — fix the corpus and date caliber first, compute yearly volume/share/growth with smoothing so discrete fluctuation is separated from real inflection points, detect topic emergence/decline by burst scores over stated windows, merge renamed terms before judging births or deaths, stage topics as emerging/growing/mature/declining by quantitative criteria, pick per-stage representative works by combined criteria (never total citations alone), and claim research gaps only with documented exclusion evidence. Every trend, evolution, and gap statement carries its numbers, window, and source anchors. Use when a direction must be judged — where it stands, where it is heading, and where the real openings are.
---

# Research Frontier & Trend Analysis — 研究前沿与趋势分析

## Principle

A trend claim is a computed statement about a defined corpus over a
stated window, or it is an opinion. This skill exists to keep the two
apart. Five failure modes are treated as defects, not style choices:

1. **Retrieval top-N ≠ frontier.** The first screen of search results
   is a ranking artifact, not a frontier. Frontiers come from
   time-sliced statistics over the whole corpus.
2. **Keyword heat ≠ trend.** Raw counts rise whenever the corpus
   grows. Trend signals are rates/shares over stated windows.
3. **Renamed term ≠ emerging topic.** A vocabulary change produces a
   fake birth and a fake death. Terms are merged across renames
   (with a logged alias table) before any emergence judgment.
4. **Most-cited ≠ representative.** Total citations reward age.
   Representatives are picked per stage by combined criteria with a
   stated rationale per paper.
5. **Not found ≠ research gap.** "没检索到" is a search outcome, not
   a gap. A gap claim requires exclusion evidence: a documented
   search that would have found the work if it existed.

Never fabricate publication data, years, or citation counts. Where
the materials cannot support a judgment, say so and name what is
missing.

## Runtime contract

- Inputs: `/input/case.json` and `task.md`, plus the case materials —
  research question, literature records/exports, source papers,
  screening protocols, constraints. Read the actual files; never
  infer record content from labels or filenames.
- Work under `/app/work`. Deliver under `/app/output/`:
  `result.json` carrying `case_id` and every field of the case
  output_contract, plus the trend report artifacts (`trend_report.md`
  and `trend_tables.json` from the bundled script, or equivalents),
  the evidence matrix, and the corpus/alias records needed to
  re-compute every number.
- Write a provisional `result.json` early (corpus fixed, windows
  stated, records inventoried, honest partial state), then improve
  incrementally within budget (64 requests / 900 s).
- Honest status always: completed / partial with named limits.
  Distinguish material facts, reasonable inferences, and
  indeterminable points in every deliverable. Claims are bounded by
  the corpus actually provided: never assert global completeness,
  global novelty, or completed experiments the materials do not
  contain.
- The bundled `trend_analysis.py` (Python 3, standard library only)
  computes yearly volume/growth/inflections, term bursts and
  maturity stages, citation velocity, concentration, stage
  representatives, and gap *candidates* deterministically. Use it
  for the mechanical pass; adjudicate its candidates yourself
  (Steps 5–7). The script never upgrades a candidate to a claim.

## Step 1 — Fix the question, corpus, and date caliber

Before any counting:

1. Restate the research question and decompose it (topic facets,
   population/setting, time scope). State which of the four
   products the case needs: time trend, topic evolution,
   representative works, research gaps.
2. Define the **corpus**: sources, date range, inclusion/exclusion
   rules, deduplication rule. Name the corpus biases you can see
   (database coverage, language limits, venue skew, indexing lag at
   the recent edge) — they bound every later claim.
3. Fix the **date caliber**: online-first, issue date, or preprint
   date. State which one the records carry and how the choice could
   move results (a topic can look one year younger under issue
   dates). Records with missing/bad years are inventoried as
   problems, never silently dropped or re-dated.
4. Freeze corpus + caliber + windows before inspecting outcomes.
   Later changes are logged with their effect on conclusions.

## Step 2 — Build the analyzable record set

Normalize each record to: id, year (per caliber), terms/topics,
citations (with the citation source and as-of date if given),
venue, authors, title, and a source anchor (where in the materials
this record came from). Deduplicate by DOI/id, then title+year;
log merges. Keep rejected records in a problems list with reasons —
the evidence matrix must account for every input record exactly
once (used / duplicate-merged / rejected-with-reason).

## Step 3 — Merge renamed terms before judging emergence

1. Build an **alias table**: canonical term → variants (renames,
   spelling variants, predecessor names). Justify each merge from
   the materials (a paper using both names, a review noting the
   rename, shared defining references). Unjustified merges are not
   made; suspected-but-unproven renames are reported as open
   questions with both trajectories shown.
2. Watch the reverse failure: **same name, different meaning**
   (同名异义). If a term's usage splits into distinct senses over
   time, split it into sense-qualified terms and say why.
3. Apply aliases before burst computation; keep the merge log
   (record, from, to) so the merge is auditable and reversible.
   Report headline results both ways when a merge changes a stage
   judgment.

## Step 4 — Compute the trend signals

Run `trend_analysis.py` (or equivalent computation) and interpret:

1. **Yearly volume**: counts, shares, YoY growth, 3-year moving
   average, CAGR. Report absolute and share trends side by side —
   they answer different questions (field growth vs attention
   shift) and diverge whenever the corpus itself grows.
2. **Inflections**: candidate turning points are sign changes in
   the smoothed series, not single-year wiggles. A candidate
   becomes a claimed inflection only if the new direction persists
   (≥2 subsequent points) and survives the date-caliber check
   (Step 1.3). Discrete fluctuation is reported as fluctuation.
3. **Term bursts**: burst = recent-window rate − baseline-window
   rate, where rates are per-record shares inside each window, so
   corpus growth alone cannot manufacture a burst. Windows are
   stated with every burst number. Minimum support thresholds keep
   2-paper "trends" out; terms below threshold are listed as
   insufficient-data, not as absent.
4. **Citation velocity** (citations / age in years) for influence
   signals; state that it only partly corrects age bias and is
   unstable for very recent papers.
5. **Concentration** (HHI over venues and authors) to detect
   whether a "trend" is a field movement or one venue/group's
   output.

## Step 5 — Stage topics and narrate evolution

Stage each sufficiently-supported topic by the quantitative criteria
(thresholds in Configuration; defaults: emerging = recent support
≥ 3 and rate ratio ≥ 2 or no baseline presence, burst > 0; growing
= burst > 0.01; declining = burst < −0.01; otherwise
mature/stable). Stages are share-based; pair each stage label with
the absolute counts so a share-declining but absolutely-growing
topic is never misreported as shrinking.

For evolution narrative, every stage transition must answer
**when** and **because of what**: the window where the rate changed,
and the candidate driver visible in the materials (a method paper,
a dataset release, a rename, a venue shift). Drivers are labelled
as evidenced (anchored to specific papers) or hypothesized. Topic
merges and splits are described from co-occurrence and alias
evidence, not asserted from label similarity.

## Step 6 — Pick representative works per stage

For each stage, select representatives by combined criteria, each
pick carrying its rationale:

- highest citation velocity in stage (influence, age-corrected);
- broadest coverage of the stage's terms (centrality);
- earliest work in stage (originator candidate — check whether it
  actually introduced the method/term before calling it a first);
- most recent work (current frontier marker);
- plus, by reading: method-originating long-tail papers that
  citation ranking would bury, and negative/failed-direction works
  that bound the stage's claims.

Coverage check: every stage and every major subtopic has at least
one representative, or the absence is stated. A representative list
that is just the global top-cited list is a defect.

## Step 7 — Identify research gaps with exclusion evidence

Gap candidates come from three sources: (a) unexplored
intersections (top terms that never co-occur), (b) abandoned topics
(present early, absent recently), (c) problems the literature itself
repeatedly raises without reliable answers, method failures at
specific objects/scales, and unresolved evidence conflicts found
while reading.

A candidate becomes a **gap claim** only with exclusion evidence:

1. A documented search (sources, query, date) that would have
   retrieved the missing work if it existed in scope;
2. The near-misses actually found, and why each does not fill the
   gap (wrong object, wrong scale, superseded, retracted);
3. The boundary of the claim (within this corpus/date range/
   language scope).

Without (1)–(3), report "candidate — not verified as a gap".
Distinguish three different findings and never merge them: a true
gap (searched, not there), an abandoned direction (was there,
stopped — ask whether it was solved, refuted, or superseded), and
a retrieval miss (there, but our corpus/search did not reach it).

## Step 8 — Forecasts, counter-evidence, and assembly

1. **Forecast discipline**: projections are extrapolations. Label
   them with the model (e.g., CAGR continuation, burst decay), the
   window fitted, and the assumptions. No certainty language beyond
   what the numbers support; give ranges, not point destinies.
2. **Counter-evidence is mandatory**: declining topics, failed
   directions, and evidence conflicts are reported alongside
   growth stories. A report with only winners is incomplete.
3. Assemble `result.json` (case_id + all output_contract fields),
   the trend report (every claim with numbers, window, and source
   anchors), the evidence matrix (per-record disposition and
   comparison fields), and the uncertainty section (conflicts,
   biases, unverified candidates, indeterminable points). Verify:
   every number in the prose re-computes from the tables; every
   representative and gap claim anchors to specific records;
   stage labels match the stated criteria.

## Metric definitions (exact)

- **Rate** of a term in a window = records carrying the term /
  records in the window.
- **Burst** = recent rate − baseline rate. **Rate ratio** = recent
  rate / baseline rate (undefined when baseline rate = 0; reported
  as "no baseline presence").
- **YoY** = (count_y − count_{y−1}) / count_{y−1}; undefined after
  a zero year. **MA3** = centered 3-year moving average.
  **CAGR** over first→last nonzero years.
- **Candidate inflection** = sign change of MA3 differences at year
  y (peak if +→−, trough if −→+). Claimed inflections additionally
  require persistence and caliber robustness (Step 4.2).
- **Citation velocity** = citations / max(current_year − year + 1, 1).
- **HHI** = Σ share² over categories (venues or author assignments).

## Failure handling

- **Empty/near-empty corpus**: report the inventory and why no trend
  judgment is possible; never fill with outside knowledge presented
  as corpus findings.
- **Missing years / bad dates**: problem-listed; trend claims use
  the dated subset and state the exclusion count. If exclusions
  cluster in one period, say the trend is biased and how.
- **Severe term ambiguity**: split senses or report both readings;
  do not pick silently.
- **Corpus explosion / uneven coverage across years** (e.g., a
  database added backfiles mid-range): flag the coverage break;
  prefer share-based and within-source trends; state that absolute
  growth across the break is not interpretable.
- **Conflicting evidence** (two sub-corpora disagree): present both
  trajectories with provenance; adjudicate only where materials
  permit.
- **Recent-edge indexing lag**: the last 1–2 years are
  systematically undercounted in most sources; mark recent-window
  declines as provisional when lag plausibly explains them.
- **Insufficient support**: terms below thresholds are
  "insufficient data", a different statement from "no trend".

## Configuration

`trend_analysis.py` config (JSON, all optional): `recent_years`
(default 3), `min_term_support` (5), `min_recent_support` (3),
`current_year` (default: last corpus year), `top_n` (15),
`aliases` ({canonical: [variants]}). Stage thresholds: emerging
ratio ≥ 2.0; growing burst > 0.01; declining burst < −0.01. Any
deviation from defaults in a run is recorded in the report with its
effect on stage assignments.

## Worked example (synthetic, mechanics only)

`sample/` contains a deterministic synthetic corpus (453 records,
2016–2025) with planted structure. Real run output:
quantum machine learning emerges (burst +0.1412, ratio 8.989×);
expert systems decline (burst −0.1614, ratio 0.154×); the
neural-architecture-search → automl rename, merged via the alias
table (22 merges logged), reads as one mature/stable line
(ratio 1.048×) — while the same data *without* the merge fabricates
an "emerging" automl (5.66×) and a dying NAS (0.0×). Full numbers
in `sample/trend_report.md`; verification in `self-test.md`. The
sample is synthetic and evidences mechanics only, never facts about
a real field.
