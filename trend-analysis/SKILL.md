---
name: research-frontier-trend-analysis
description: Analyze research frontiers and trends from a defined literature corpus with computed, re-checkable evidence — mine the case materials mechanically into analyzable records (JSON/CSV/BibTeX/RIS/Markdown/PDF), compute yearly volume/share/growth and per-term year matrices with slope CIs so discrete fluctuation is separated from real inflection points, track hotspot migration across early/mid/recent windows, detect cooling signals and rename candidates before judging births or deaths, stage topics by quantitative criteria with signal grades, judge frontiers by an explicit three-signal rule (confirmed growth AND novelty or citation signal), trace evolution chains (merge/split/succession candidates) with mechanical driver hypotheses around each changepoint, prove the gain against naive count/citation baselines run on the same corpus, pick per-stage and per-period representative works by combined criteria (never total citations alone), grade forecasts as data-supported extrapolations, bounded qualitative scenarios, or indeterminable — each with invalidation conditions and a hold-out backtest of the interval method — and claim research gaps only with documented exclusion evidence. Every trend statement is registered with its numbers, data anchor, verbatim evidence quotes, and named counter-records. Use when a direction must be judged — where it stands, where it is heading, and where the real openings are.
---

# Research Frontier & Trend Analysis — 研究前沿与趋势分析

## Main path (3 steps — start here)

The skill is installed at `/skills/weekly-skill`. All commands use
absolute paths; never set shell variables (each command may run in
a fresh shell). If `/skills/weekly-skill/trend_analysis.py` does
not exist, locate the directory containing `trend_analysis.py`
once and substitute that absolute path everywhere below.

**Step 1 — Mine and compute (one command).**

```
python3 /skills/weekly-skill/trend_analysis.py init --case /input/case.json --input-dir /input --work-dir /app/work --out-dir /app/output
```

This mines every material under `/input` into analyzable records
(JSON record objects, CSV/TSV exports, BibTeX, RIS, Markdown
tables and reference lists, PDF text layers), mines terms for
records that lack them, extracts protocol lines and
limitation/future-work sentences, then runs the full computation
and writes the complete artifact set to `/app/output`
(`result.json` with every contract field, `trend_tables.json`,
`trend_report.md`, `evidence_matrix.json`, `claims.json`) plus
`/app/work/records.json`, `/app/work/config.json`,
`/app/work/mining.json`, and `/app/work/review_checklist.md`.
From this point `/app/output` is never empty; the init result is
already a complete provisional deliverable.

**Step 2 — Adjudicate the checklist.** Read
`/app/work/review_checklist.md` and work it in order:

1. Corpus repairs: files that yielded no records (each names its
   repair action), rejected records (fix years in
   `/app/work/records.json` only where the materials state them),
   mined terms to verify against their quotes, missing
   `date_type` caliber values.
2. Rename candidates: confirm a merge only with material evidence
   (a paper using both names, a review noting the rename); add
   confirmed merges to `/app/work/config.json` `aliases`.
   Unconfirmed candidates stay unmerged — both readings are
   already in the report.
3. Gap candidates: complete exclusion evidence per candidate in
   `/app/work/overrides.json` under `gap_exclusion` keyed by the
   claim's `gap_key` (search_sources, query, search_date,
   near_misses with why each does not fill the gap,
   claim_boundary). Protocol lines mined from the materials may
   prefill sources/query/date — verify them, do not just accept.
4. Evolution drivers: `driver_candidates` already states, per
   changepoint, the mechanical correlates (venues/authors
   entering, co-terms gained/lost, velocity shift). Confirm or
   refute each from the materials and record the driver in
   `overrides.json` `drivers` (label evidenced with record ids,
   or hypothesized); unconfirmed hypotheses stay labelled
   hypothesized in the output.
5. Protocol deviations: log any deviation from the case protocol
   in `overrides.json` `protocol_deviations` with its effect.
   Bounded-proposal constraints in the case bound all
   recommendations.

**Step 3 — Rebuild and verify (mandatory gate).**

```
python3 /skills/weekly-skill/trend_analysis.py build --case /input/case.json --records /app/work/records.json --config /app/work/config.json --mining /app/work/mining.json --overrides /app/work/overrides.json --out-dir /app/output
python3 /skills/weekly-skill/trend_analysis.py verify --case /input/case.json --out-dir /app/output
```

(Omit `--overrides` if you wrote none.) Finish only when verify
passes, or when remaining FAILs are themselves the honest partial
state (e.g. an unfillable contract field) — then status must be
partial and the limit named in uncertainties. Fix by failure
type: contract/case_id → re-run build with `--case`, never
hand-edit `result.json` field names; conservation/recompute →
records or tables were edited after build, re-run build and
change judgments via records/config/overrides, not outputs;
claim anchors → fix the anchor or drop the claim; gap evidence →
complete the exclusion evidence or leave the candidate a
candidate.

## Principle

A trend claim is a computed statement about a defined corpus over a
stated window, or it is an opinion. This skill exists to keep the two
apart. Five failure modes are treated as defects, not style choices:

1. **Retrieval top-N ≠ frontier.** Frontiers come from time-sliced
   statistics over the whole corpus, not search ranking.
2. **Keyword heat ≠ trend.** Raw counts rise whenever the corpus
   grows. Trend signals are rates/shares over stated windows, with
   confidence intervals; a burst whose CI includes 0 is a weak
   signal, not a finding.
3. **Renamed term ≠ emerging topic.** Rename candidates are
   detected mechanically and reported with both readings; merges
   happen only with material justification, logged in the alias
   table.
4. **Most-cited ≠ representative.** Representatives are picked per
   stage and per period by combined criteria with a stated
   rationale per paper.
5. **Not found ≠ research gap.** A gap claim requires exclusion
   evidence: a documented search that would have found the work if
   it existed. Script output is candidates, never claims.

Never fabricate publication data, years, or citation counts. Where
the materials cannot support a judgment, say so and name what is
missing. Claims are bounded by the corpus actually provided: never
assert global completeness, global novelty, or completed
experiments the materials do not contain. Every trend statement in
your prose must trace to a `claims.json` entry; every number must
recompute from `trend_tables.json`; material facts, reasonable
inferences, and indeterminable points stay distinguished.

## Runtime contract

- Inputs: `/input/case.json` and `task.md`, plus the case materials
  (research question, literature records/exports, source papers,
  screening/search protocols, constraints). Read the actual files;
  never infer record content from labels or filenames.
- Work under `/app/work`. Deliver under `/app/output/`:
  `result.json` (case_id + every output_contract field + honest
  status), `trend_tables.json`, `trend_report.md`,
  `evidence_matrix.json`, `claims.json`.
- Budget: 64 requests / 900 s. Init writes the full provisional
  set first; improve incrementally; a partial result must name
  its limits.
- The driver `trend_analysis.py` (Python 3, standard library only)
  computes everything mechanical and never upgrades a candidate to
  a claim. You adjudicate: alias justification, evolution drivers,
  gap exclusion evidence, protocol deviations.
- Corpus discipline: freeze corpus definition (sources, date
  range, inclusion/exclusion, dedupe rule), date caliber
  (online-first / issue / preprint, recorded per record as
  `date_type`), and windows (`recent_years`, default 3) before
  inspecting outcomes. Name visible biases (database coverage,
  language limits, venue skew, recent-edge indexing lag) — they
  bound every later claim. Missing/bad years are inventoried as
  problems, never silently dropped or re-dated. The driver
  deduplicates (id, then title+year) and accounts for every input
  record exactly once (used / duplicate-merged /
  rejected-with-reason) in the evidence matrix — feed everything
  in and let the accounting show.

## How to read the computation

- **Yearly volume**: counts, shares, YoY, MA3, CAGR, share slope
  with 95% CI. Report absolute and share trends side by side.
- **Term × year matrix** (`term_year_matrix`): per-term counts,
  shares, YoY growth, CAGR, and per-term inflection scans. Every
  topic-stage claim carries this row as its `data_anchor`, plus
  verbatim `evidence_quotes` (a sentence from the record's own
  text mentioning the term when one exists, marked
  `quote_source: record_text_sentence`; otherwise the record's
  stored quote) and named `counter_records`.
- **Inflections**: only `claimed` tier (magnitude gate + ≥2-point
  persistence) may be narrated as turning points. `candidate` tier
  is reported as unresolved fluctuation.
- **Bursts and stages**: recent-window rate − baseline-window rate
  with Newcombe 95% CI. Stage labels come with signal grades
  (strong/moderate/weak). A weak-grade stage is a hypothesis, not
  a finding — narrate it as such. `base_effect_suspect` terms
  (tiny baseline, few recent records) must never be called
  emerging on ratio alone.
- **Hotspot migration**: early/mid/recent rates per term.
  `rose_then_cooling` and `cooling` directions, saturation
  plateaus, slope-CI non-confirmations, and share/absolute
  divergences are collected as `cooling_signals` — report them
  alongside growth stories. A report with only winners is
  incomplete.
- **Method evolution**: method-like terms with first/last
  appearance and migration direction; successor candidates pair a
  fading method with a rising one sharing co-terms. Confirm
  succession by reading whether the rising method replaces the
  fading one on the same task.
- **Stage periods**: the span is periodized by claimed
  inflections (else equal thirds, stated as basis); each period
  lists top terms and representatives (velocity, earliest,
  broadest coverage). Verify "earliest" picks actually introduced
  the method/term before calling them firsts; add by reading any
  method-originating long-tail or negative-result works the
  mechanical picks miss. Stage representatives follow the same
  combined criteria; the declining stage's most-recent pick is
  the latest work of the declining line itself (preferring
  records that carry no rising-stage term), never narrated as a
  frontier marker, and when the materials carry no citation
  counts the velocity criterion is declared non-discriminating
  instead of being claimed.
- **Sensitivity**: if `caliber_sensitivity.stage_flips` is
  non-empty, those stagings are caliber-dependent — say so. If
  caliber sensitivity is not computable, state that recent-edge
  timing is caliber-dependent. Alias sensitivity reports merged
  and unmerged readings side by side; when a merge changes a
  stage judgment, present both.
- **Small-n mode** (`mode: descriptive_small_n`, <30 records):
  stages are descriptive groupings. Lead with the per-record
  timeline (with role flags: earliest/latest/sole carrier), the
  term lifecycle table, and the evidence matrix; do not use
  statistical language ("significant", "proven trend") the
  intervals cannot support.
- **Frontier verdicts** (`frontier_assessment`): frontier =
  growth confirmed (burst CI > 0 or share-slope CI > 0) AND
  (novelty: late birth, ≥70% of the term's records in the recent
  window, or ≥30% recent records carrying a co-term first seen
  recently; OR citation: recent mean velocity ≥1.2× the corpus
  recent median). Growth alone is `established_growth`; novelty
  or citation without confirmed growth is `watch`. Narrate the
  three signals with their numbers; a frontier verdict is
  corpus-bounded, never a global claim.
- **Evolution chains** (`evolution_chains`): rename and
  successor links assembled into chains with change years, plus
  merge candidates (co-term Jaccard convergence AND growing
  direct co-occurrence) and split candidates (co-term turnover
  into ≥2 late clusters). All are candidates — confirm by
  reading whether topics truly fused/fissioned.
- **Driver hypotheses** (`driver_candidates`): around each
  material changepoint, the mechanical before/after correlates
  (venues/authors entering, co-terms gained/lost, velocity
  shift). State them as hypotheses with their evidence records;
  upgrade to a driver claim only with material evidence via
  overrides. "When" is computed; "because of what" starts as a
  labelled hypothesis, never asserted from correlates alone.
- **Baseline comparison** (`baseline_comparison`): naive
  baselines (raw count growth, count ranking, citation totals)
  run on the same corpus; every disagreement with the computed
  judgments is tabulated with reason codes (base effect,
  corpus-growth artifact, CI includes 0, share-vs-count
  divergence). This table is the verifiable-gain evidence —
  cite it when claiming the skill improves on a base agent.
  Zero disagreements is reported as zero, not manufactured.
- **Source composition** (`source_composition`): per-period
  source/venue mix; a source appearing only from a later period
  is a coverage-break candidate — absolute growth across that
  boundary is suspect, prefer share trends.
- **Forecasts are graded**: `data_supported_extrapolation`
  (interval forecast, slope CI excludes 0),
  `qualitative_scenario` (bounded direction statement, no
  invented magnitudes), `indeterminable` (no defensible direction
  at current support). Narrate ranges and scenarios with their
  assumptions, uncertainty sources, and invalidation conditions;
  never point destinies. `forecast_backtest` holds out the last
  two years and scores the same interval models — report its PI
  coverage alongside any forecast you narrate; low coverage
  means read the grades down.
- **Gaps**: three candidate sources — independence-surprise
  intersections, abandoned topics, and open questions mined from
  limitation/future-work sentences (repeatedly raised across
  records is the strongest signal). All stay candidates until
  exclusion evidence is complete. Distinguish true gap /
  abandoned direction (solved? refuted? superseded?) / retrieval
  miss; check whether later corpus records already answer an
  open question before upgrading it.
- **Protocol adherence** is reported criterion by criterion
  (search sources, query, date, inclusion, exclusion, corpus
  accounting) with verbatim mined evidence or an honest
  "not verifiable from the materials".

## Metric definitions (exact)

- **Rate** of a term in a window = records carrying the term /
  records in the window. **Burst** = recent rate − baseline rate,
  with Newcombe 95% CI from Wilson bounds. **Rate ratio** = recent
  rate / baseline rate (undefined at baseline 0: "no baseline
  presence").
- **YoY** = (count_y − count_{y−1}) / count_{y−1}. **MA3** =
  centered 3-year moving average (edges flagged). **CAGR** over
  first→last nonzero years. **Share slope** = OLS slope of yearly
  share on year, t-based 95% CI.
- **Inflection**: MA3 sign change; *claimed* only if 2-step MA3
  movement into and out of the turn clears the Poisson-scale gate
  max(1, 0.5·√MA3) and the new direction persists ≥2 points.
  Applied to the corpus series and to each term's count series.
- **Stage criteria**: emerging = recent ≥ min_recent, burst > 0,
  ratio ≥ 2 or no baseline, no base-effect flag, and (recent ≥ 5
  or burst CI excludes 0); growing = burst > 0.01; declining =
  burst < −0.01; else mature/stable. When the corpus has no
  baseline window at all (every record inside the recent window),
  the stage is `indeterminate_no_baseline` — recent presence is
  reported, direction is not asserted without a comparison
  window. **Signal grade**: strong =
  burst CI excludes 0 + recent ≥ 5 + ≥2 venues/authors; moderate =
  burst CI excludes 0 or slope CI confirms direction; weak =
  otherwise. **Saturation**: tail-4y share slope ≤ 25% of overall
  slope with share near peak. **Changepoint**: best single split
  (≥2 years/side) by weighted rate difference, candidate tier.
- **Hotspot migration**: span split into early/mid (baseline
  halves) and recent (`recent_years`) windows; direction from
  recent−early and recent−mid rate deltas (±0.01 band).
  **Cooling**: mid→recent drop, saturation plateau, positive
  burst with slope CI including 0, or share/absolute divergence.
- **Rename candidate**: complementary lifetimes (early term has
  ≤1 record after the late term's first appearance), combined
  span ≥ 60% of corpus span, ≥2 records each side, and evidence
  from ≥2 independent channels, one of which is co-term overlap
  (Jaccard ≥ 0.25) or distinctive-token text similarity ≥ 0.6
  (tokens carried by >50% of the corpus's terms — generic head
  nouns like "electrolyte" — are excluded before comparing).
  Shared authors/venues alone never suffice: the same community
  working a successor topic is succession, not a rename.
- **Citation velocity** = citations / max(current_year − year + 1, 1).
  **HHI** = Σ share² over categories.
- **Gap surprise** = expected co-occurrence under independence
  (n_i·n_j/N); pairs absent with expectation < 2 are expected
  absence, not candidates.
- **Forecasts**: OLS extrapolation on yearly counts (corpus) and
  yearly share (terms) with 95% prediction intervals; graded as
  above; numeric forecasts withheld when <5 yearly points or in
  small-n mode (bounded scenarios instead where signal permits).
  Each numeric forecast carries invalidation conditions.
- **Frontier rule**: growth = burst CI > 0 or share-slope CI > 0;
  novelty = first year in the later half of the span (spans of
  ≥4 years only), recent concentration (recent/total) ≥ 0.7 with
  a non-empty baseline window, or new-combination share ≥ 0.3
  (recent records carrying a co-term first seen in the recent
  window); citation = recent mean velocity ≥ 1.2 × corpus
  recent median velocity. frontier = growth ∧ (novelty ∨
  citation); established_growth = growth only; watch = novelty
  or citation only; else not_frontier. On a corpus whose recent
  window is the whole span, concentration is 1.0 for every term
  and novelty would be vacuous — hence the gating.
- **Merge candidate**: both terms present early (≥2 records);
  co-term Jaccard late ≥ 0.4 and rises ≥ 0.3 vs early; direct
  co-occurrence late ≥ 2 and > early. **Split candidate**: own
  co-term Jaccard early-vs-late ≤ 0.3, ≥3 records each side, late
  co-terms form ≥2 co-occurrence clusters of size ≥2.
- **Driver candidates**: changepoint delta ≥ 0.02; before/after
  comparison of venues, authors, co-term sets, mean velocity
  (shift ≥ 50% flagged). Tier is always `hypothesized`.
- **Baselines**: raw-growth = annualized recent/baseline count
  ratio ≥ 2 and recent ≥ 3 (no share correction, no CI);
  count ranking = top terms by total; citation totals = top
  records by citations. Disagreement kinds:
  `baseline_false_emerging`, `baseline_missed_emerging`.
- **Backtest**: needs ≥7 yearly points; fit on all but the last
  2 years, score held-out corpus counts and term shares;
  PI coverage = share of predictions whose actual falls inside
  the 95% PI.

## Failure handling

- **Empty/near-empty corpus**: init writes an honest partial set
  naming per-file repair actions; report the inventory and why no
  trend judgment is possible. Never fill with outside knowledge
  presented as corpus findings.
- **Unmined files**: every file that yields no records is named
  in the mining report with an exact repair action (transcribe
  into records.json, or convert format). Mining is pattern-based:
  unconventional layouts may be missed or misread — verify mined
  years/terms against the verbatim quotes. PDF text layers with
  literal or hex-encoded strings are decoded; a PDF paper's year
  is cue-anchored (copyright / published / accepted lines, then
  the title line) rather than the first year-shaped number in
  the text, and the basis is recorded in the mining note.
  Scanned PDFs and object-stream encodings still yield no text —
  the repair action names the manual route.
- **Missing years / bad dates**: problem-listed with conservation
  accounting; trend claims use the dated subset and state the
  exclusion count. Clustered exclusions bias the trend — say how.
- **Severe term ambiguity**: split senses (sense-qualified terms
  in records.json) or report both readings; do not pick silently.
  Watch the reverse rename failure: same name, different meaning.
- **Coverage break** (database added backfiles mid-range): flag
  it; prefer share-based and within-source trends; absolute growth
  across the break is not interpretable.
- **Conflicting evidence**: present both trajectories with
  provenance; adjudicate only where materials permit.
- **Recent-edge indexing lag**: last 1–2 years undercounted;
  recent declines and cooling signals provisional unless lag is
  excluded.
- **Insufficient support**: terms below threshold are listed as
  insufficient-data — a different statement from "no trend".
- **Driver failure**: build writes a field-complete partial set
  and exits 0; read its reason, fix the input, re-run. Exit 2
  means the output directory is unwritable — fix permissions/path.

## Configuration

`config.json` (all optional): `recent_years` (3),
`min_term_support` (5), `min_recent_support` (3), `current_year`
(default: last corpus year), `top_n` (15), `gap_expected_min` (2.0),
`forecast_horizon` (3), `small_n_threshold` (30),
`aliases` ({canonical: [variants]}). The config used is echoed in
every output; any deviation from defaults is recorded with its
effect on stage assignments.

`overrides.json` (agent adjudications, merged deterministically
with change records): `gap_exclusion` ({gap_key: {search_sources,
query, search_date, near_misses, claim_boundary}}), `drivers`
({term: {driver, tier, evidence_records, when}}),
`protocol_deviations` ([{criterion, deviation, effect}]).

## Worked example (synthetic, mechanics only)

Verbatim commands against the bundled sample (run from the package
root; in production replace paths per the main path):

```
mkdir -p /tmp/trend-demo-in /tmp/trend-demo-work /tmp/trend-demo
cp sample/case.json sample/records.json sample/config.json /tmp/trend-demo-in/
python3 trend_analysis.py init --case /tmp/trend-demo-in/case.json --input-dir /tmp/trend-demo-in --work-dir /tmp/trend-demo-work --out-dir /tmp/trend-demo
python3 trend_analysis.py verify --case /tmp/trend-demo-in/case.json --out-dir /tmp/trend-demo
```

Real output: init mines 453 records from 3 files and reports
`records_used=453 terms=14 claims=134 status=partial
unfilled=['journal_submission_id']` — that field is deliberately
unfillable from the materials, so the honest partial is correct;
verify passes 26/26. The review checklist surfaces the planted
rename (`neural architecture search` 2017–2021 → `automl`
2021–2025) as a candidate; confirming it in config aliases and
rebuilding yields the merged reading below. The v4 blocks on the
init (unmerged) reading: frontiers by the three-signal rule are
quantum machine learning (burst +0.1412, recent concentration
0.8438), automl, graph neural networks, and federated learning,
with theory as established_growth; the naive count-ranking
baseline instead puts deep learning and expert systems in its
frontier list, and the raw-growth baseline false-flags privacy
and theory as emerging (share burst CIs include 0) — both
disagreements are tabulated with reasons. The forecast backtest
(fit 2016–2023, holdout 2024–2025) scores 95% PI coverage 0.8
over 30 predictions; merge candidate federated learning ×
privacy, split candidate theory.

Findings on the synthetic corpus (453 records, 2016–2025, merged
config): quantum machine learning emerges (burst +0.1412, 95% CI
[+0.0885, +0.2044], ratio 8.989×, strong signal,
data-supported forecast 2026 share 0.1743 [0.0747, 0.2739]);
expert systems decline (burst −0.1614, CI excludes 0, strong);
the NAS → automl rename reads as one mature/stable line (1.048×)
with the unmerged counterfactual reported alongside (automl
"emerging" 5.66×, NAS "declining" 0.0× — the fabricated
birth/death the merge prevents). Hotspot migration reads expert
systems and case-based reasoning falling, QML/GNN/federated
learning rising; cooling signals flag saturation plateaus for
GNN and federated learning and the deep-learning share/absolute
divergence. Stage periods (equal thirds, no claimed inflection):
2016–2018 (104 records), 2019–2021 (133), 2022–2025 (216), each
with velocity/earliest/coverage representatives. Corpus forecast
2026: 62.3 (95% PI [55.2, 69.5]). Full numbers in
`sample/trend_report.md`; verification in `self-test.md`. The
sample is synthetic and evidences mechanics only, never facts
about a real field.
