---
name: research-frontier-trend-analysis
description: Analyze research frontiers and trends from a defined literature corpus with computed, re-checkable evidence — fix the corpus and date caliber first, compute yearly volume/share/growth with slope confidence intervals so discrete fluctuation is separated from real inflection points, detect topic emergence/decline by burst scores with rate CIs over stated windows, merge renamed terms before judging births or deaths, stage topics as emerging/growing/mature/declining by quantitative criteria with signal grades, test date-caliber and alias sensitivity, pick per-stage representative works by combined criteria (never total citations alone), forecast only as labelled interval extrapolations, and claim research gaps only with documented exclusion evidence. Every trend, evolution, and gap statement is registered with its numbers, window, and record anchors. Use when a direction must be judged — where it stands, where it is heading, and where the real openings are.
---

# Research Frontier & Trend Analysis — 研究前沿与趋势分析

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
3. **Renamed term ≠ emerging topic.** Terms are merged across renames
   (logged alias table) before any emergence judgment; the unmerged
   reading is reported alongside.
4. **Most-cited ≠ representative.** Representatives are picked per
   stage by combined criteria with a stated rationale per paper.
5. **Not found ≠ research gap.** A gap claim requires exclusion
   evidence: a documented search that would have found the work if
   it existed. Script output is candidates, never claims.

Never fabricate publication data, years, or citation counts. Where
the materials cannot support a judgment, say so and name what is
missing. Claims are bounded by the corpus actually provided: never
assert global completeness, global novelty, or completed
experiments the materials do not contain.

## Runtime contract

- Inputs: `/input/case.json` and `task.md`, plus the case materials
  (research question, literature records/exports, source papers,
  screening/search protocols, constraints). Read the actual files;
  never infer record content from labels or filenames.
- The skill is installed at `/skills/weekly-skill`. Set
  `SKILL_DIR=/skills/weekly-skill` (if that path does not exist,
  locate the directory containing `trend_analysis.py` and use it).
  Never invoke the script by bare relative path.
- Work under `/app/work`. Deliver under `/app/output/`:
  `result.json` (case_id + every output_contract field + honest
  status), `trend_tables.json`, `trend_report.md`,
  `evidence_matrix.json`, `claims.json`.
- Budget: 64 requests / 900 s. Write the provisional result first
  (Step 1), then improve incrementally; a partial result must name
  its limits.
- The driver `trend_analysis.py` (Python 3, standard library only)
  computes everything mechanical and never upgrades a candidate to
  a claim. You adjudicate: alias justification, evolution drivers,
  gap exclusion evidence, protocol deviations.

## Step 0 — Inventory the inputs

1. List `/input/` and read `case.json` and `task.md` in full.
2. Restate the research question; decompose it (topic facets,
   population/setting, time scope). Note which of the four products
   the case needs: time trend, topic evolution, representative
   works, research gaps. Note any prospective screening/search
   protocol or bounded-proposal constraints in the materials —
   you will report adherence and deviations (Step 7).

## Step 1 — Write the provisional result immediately

Run exactly:

```
mkdir -p /app/work /app/output
python3 $SKILL_DIR/trend_analysis.py init --case /input/case.json --out-dir /app/output
```

This writes a contract-complete provisional `result.json` (status
partial, every contract field present) plus artifact skeletons, so
`/app/output` is never empty from this point on.

## Step 2 — Fix corpus, caliber, and protocol before counting

1. Define the **corpus**: sources, date range, inclusion/exclusion
   rules, deduplication rule. Name visible biases (database
   coverage, language limits, venue skew, indexing lag at the
   recent edge) — they bound every later claim.
2. Fix the **date caliber**: online-first, issue date, or preprint
   date. Record which one each record carries (`date_type`) so the
   driver can sensitivity-test it. Missing/bad years are inventoried
   as problems, never silently dropped or re-dated.
3. If the case supplies a screening/search protocol, freeze it as
   the analysis protocol; log any deviation you later make, with
   its effect on conclusions.
4. Freeze corpus + caliber + windows (`recent_years`, default 3)
   before inspecting outcomes.

## Step 3 — Build the analyzable record set

Write `/app/work/records.json` (schema:
`$SKILL_DIR/templates/records.template.json`). One object per
literature record: `id`, `year`, `terms`, `citations`, `venue`,
`authors`, `title`, `date_type`, and a source `anchor` (where in
the materials this record came from — file/section/DOI). Extract
terms from titles/abstracts/keywords as given; do not invent
topics. The driver deduplicates (id, then title+year) and accounts
for every input record exactly once (used / duplicate-merged /
rejected-with-reason) in the evidence matrix — do not pre-delete
duplicates silently; feed everything in and let the accounting show.

## Step 4 — Justify term merges before judging emergence

1. Build the alias table in `/app/work/config.json`:
   `{"aliases": {"canonical": ["variant", ...]}}`. Justify each
   merge from the materials (a paper using both names, a review
   noting the rename, shared defining references). Unjustified
   merges are not made; suspected-but-unproven renames stay
   unmerged and are reported as open questions.
2. Watch the reverse failure: **same name, different meaning**. If
   a term's usage splits into distinct senses, split it into
   sense-qualified terms in records.json and say why.
3. The driver reports merged and unmerged readings side by side;
   when a merge changes a stage judgment, your narrative must
   present both.

## Step 5 — Run the computation

```
python3 $SKILL_DIR/trend_analysis.py build --case /input/case.json --records /app/work/records.json --config /app/work/config.json --out-dir /app/output
```

Read `trend_report.md` and `trend_tables.json`. Interpret with
these rules (the driver enforces the mechanics; you own the
judgment):

- **Yearly volume**: counts, shares, YoY, MA3, CAGR, share slope
  with 95% CI. Report absolute and share trends side by side.
- **Inflections**: only `claimed` tier (magnitude gate + ≥2-point
  persistence) may be narrated as turning points. `candidate` tier
  is reported as unresolved fluctuation.
- **Bursts**: recent-window rate − baseline-window rate with
  Newcombe 95% CI. Stage labels come with signal grades
  (strong/moderate/weak). A weak-grade stage is a hypothesis, not
  a finding — narrate it as such. `base_effect_suspect` terms
  (tiny baseline, few recent records) must never be called
  emerging on ratio alone.
- **Saturation/changepoint**: plateau flags and changepoint splits
  are candidates with numbers attached; confirm against the
  yearly table before narrating.
- **Sensitivity**: if `caliber_sensitivity.stage_flips` is
  non-empty, those stagings are caliber-dependent — say so. If
  caliber sensitivity is not computable, state that recent-edge
  timing is caliber-dependent.
- **Small-n mode** (`mode: descriptive_small_n`, <30 records):
  stages are descriptive groupings. Lead with the per-record
  timeline and evidence matrix; do not use statistical language
  ("significant", "proven trend") the intervals cannot support.
  Quantitative forecasts are withheld by the driver — do not
  invent them; bounded qualitative scenarios are allowed if
  labelled as scenarios with assumptions.

## Step 6 — Narrate evolution and pick representatives

1. Every stage transition must answer **when** and **because of
   what**: the window where the rate changed, and the candidate
   driver visible in the materials (method paper, dataset release,
   rename, venue shift). Label drivers evidenced (anchored to
   specific records) or hypothesized. Topic merges/splits come
   from co-occurrence and alias evidence, not label similarity.
2. Representatives come from the driver's per-stage picks
   (velocity, coverage, earliest, latest — each with rationale).
   Add by reading: method-originating long-tail papers citation
   ranking would bury, and negative/failed-direction works that
   bound the stage's claims. Verify "earliest" picks actually
   introduced the method/term before calling them firsts.
3. Coverage check: every stage and major subtopic has a
   representative, or the absence is stated
   (`representative_coverage_gaps`).

## Step 7 — Gaps, protocol adherence, forecasts, counter-evidence

1. **Gaps**: driver candidates (independence-surprise
   intersections, abandoned topics) become gap *claims* only with
   exclusion evidence. For each candidate you upgrade, fill its
   `exclusion_evidence` in `claims.json`: search sources, query,
   search date, near-misses found and why each does not fill the
   gap, claim boundary (corpus/date/language scope). Distinguish
   true gap / abandoned direction (solved? refuted? superseded?)
   / retrieval miss. Candidates you cannot verify stay candidates.
   Verify (Step 8) rejects supported gap claims without this
   evidence.
2. **Protocol adherence**: if the case supplied a screening/search
   protocol, report adherence criterion by criterion and list
   deviations with effects. Bounded-proposal constraints in the
   case bound your recommendations — proposals outside the stated
   constraints are out of scope and must not be presented as
   case conclusions.
3. **Forecasts**: driver forecasts are interval extrapolations
   with stated models and assumptions. Narrate ranges, never
   point destinies; name the uncertainty sources (coverage
   change, regime change, indexing lag).
4. **Counter-evidence is mandatory**: declining topics, failed
   directions, share/absolute divergences, caliber/alias flips,
   and unclaimed inflections from `counter_evidence` are reported
   alongside growth stories. A report with only winners is
   incomplete.

## Step 8 — Verify gate (mandatory before finishing)

```
python3 $SKILL_DIR/trend_analysis.py verify --case /input/case.json --out-dir /app/output
```

All checks must PASS. Fix by failure type, then re-run build +
verify:

| FAIL | Fix |
|---|---|
| contract_fields_present / case_id_match | Re-run build with `--case /input/case.json`; never hand-edit result.json field names |
| unfilled_honest | A contract field is null but not declared unfilled (or vice versa): fill it from the artifacts if an honest source exists, else leave null and re-run build so it is declared |
| conservation / used_count_match | Records were edited after build: re-run build; never delete rows from evidence_matrix.json |
| yearly/term/stage recompute | Tables were hand-edited: re-run build; change judgments via config/records, not by editing outputs |
| claim_anchors_valid | A claim cites a record id not in the used set: fix the anchor or drop the claim |
| gap_claims_have_exclusion_evidence | Fill the candidate's exclusion_evidence completely, or downgrade its tier back to candidate |
| status_completed_consistent | Status claims completed with unfilled fields: fill honestly or accept partial |

Finish only when verify passes, or when remaining FAILs are
themselves the honest partial state (e.g., an unfillable contract
field) — in that case status must be partial and the limit named
in uncertainties.

## Step 9 — Final read-through

1. Every number in your prose re-computes from `trend_tables.json`.
2. Every trend/evolution/gap statement traces to a `claims.json`
   entry with anchors.
3. Material facts, reasonable inferences, and indeterminable
   points are distinguished; conclusions do not exceed the corpus.
4. `result.json` status is honest: completed only with no
   unfilled fields and verify PASS.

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
- **Stage criteria**: emerging = recent ≥ min_recent, burst > 0,
  ratio ≥ 2 or no baseline, no base-effect flag, and (recent ≥ 5
  or burst CI excludes 0); growing = burst > 0.01; declining =
  burst < −0.01; else mature/stable. **Signal grade**: strong =
  burst CI excludes 0 + recent ≥ 5 + ≥2 venues/authors; moderate =
  burst CI excludes 0 or slope CI confirms direction; weak =
  otherwise. **Saturation**: tail-4y share slope ≤ 25% of overall
  slope with share near peak. **Changepoint**: best single split
  (≥2 years/side) by weighted rate difference, candidate tier.
- **Citation velocity** = citations / max(current_year − year + 1, 1).
  **HHI** = Σ share² over categories.
- **Gap surprise** = expected co-occurrence under independence
  (n_i·n_j/N); pairs absent with expectation < 2 are expected
  absence, not candidates.
- **Forecasts**: OLS extrapolation on yearly counts (corpus) and
  yearly share (terms) with 95% prediction intervals; withheld
  when <5 yearly points or in small-n mode.

## Failure handling

- **Empty/near-empty corpus**: the driver writes an honest partial
  set; report the inventory and why no trend judgment is possible.
  Never fill with outside knowledge presented as corpus findings.
- **Missing years / bad dates**: problem-listed with conservation
  accounting; trend claims use the dated subset and state the
  exclusion count. Clustered exclusions bias the trend — say how.
- **Severe term ambiguity**: split senses or report both readings;
  do not pick silently.
- **Coverage break** (database added backfiles mid-range): flag
  it; prefer share-based and within-source trends; absolute growth
  across the break is not interpretable.
- **Conflicting evidence**: present both trajectories with
  provenance; adjudicate only where materials permit.
- **Recent-edge indexing lag**: last 1–2 years undercounted;
  recent declines provisional unless lag is excluded.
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

## Worked example (synthetic, mechanics only)

Verbatim commands against the bundled sample (run from the package
root; in production replace paths per Steps 1–8):

```
mkdir -p /tmp/trend-demo
python3 trend_analysis.py init --case sample/case.json --out-dir /tmp/trend-demo
python3 trend_analysis.py build --case sample/case.json --records sample/records.json --config sample/config.json --out-dir /tmp/trend-demo
python3 trend_analysis.py verify --case sample/case.json --out-dir /tmp/trend-demo
```

Real output: build reports `status=partial ... unfilled=
['journal_submission_id']` — that field is deliberately unfillable
from the materials, so the honest partial is correct; verify
passes 16/16 including `unfilled_honest`. With
`sample/case-clean.json` the same build reaches
`status=completed`.

Findings on the synthetic corpus (453 records, 2016–2025):
quantum machine learning emerges (burst +0.1412, 95% CI
[+0.0885, +0.2044], ratio 8.989×, strong signal); expert systems
decline (burst −0.1614, CI excludes 0, strong); the
neural-architecture-search → automl rename, merged via the alias
table (22 merges logged), reads as one mature/stable line
(1.048×) — the driver also reports the unmerged counterfactual
(automl "emerging" 5.66×, NAS "declining" 0.0×), the fabricated
birth/death the merge prevents. Deep learning's share decline with
rising absolute counts is flagged as a divergence, not shrinkage.
Full numbers in `sample/trend_report.md`; verification in
`self-test.md`. The sample is synthetic and evidences mechanics
only, never facts about a real field.
