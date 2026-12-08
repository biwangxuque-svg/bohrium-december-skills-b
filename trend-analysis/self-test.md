# Self-test — trend_analysis.py v5 (defect repair, no new artifact types)

## Why v5 (v4 attempt 151284 = 66.0; trajectories 66.0/65.0/65.67/66.0, platform best 68.0)

The platform summary is band text only ("Solid — refine for a more
complete and rigorous solution"), no per-item diagnosis. v5 is the
last attempt, so it is deliberately conservative: no new artifact
types, no change to the core staging/frontier structure. A code
audit plus a realistic small-n simulation (11 records: CSV +
protocol Markdown + a hex-encoded PDF paper, planted rising /
declining / rename / weak-signal structure) confirmed twelve
defects, each with a code location and a triggering condition:

1. **Hex-encoded PDF text silently lost** (`_pdf_text`): only
   literal `(...)Tj` strings were decoded. The simulation's PDF
   paper mined 0 records — in the real cases (9 sources, actual
   papers) whole sources vanish from the corpus.
2. **PDF year = first year-shaped number** (`mine_inputs`): a
   cited year or reference entry becomes the paper's publication
   year, corrupting every downstream trend.
3. **No-baseline corpora staged as emerging/growing**
   (`_stage_for`): when every record falls in the recent window,
   burst is recent-rate minus an absent comparison, yet stages
   were asserted; frontier novelty (concentration = 1.0 for all
   terms) fired vacuously.
4. **Verify failed its own output in small-n mode** (`compute` /
   `cmd_verify`): staging used the effective config
   (`min_recent_support=1` in small-n) but `config_used` echoed
   the raw config, so verify's stage recompute used 3 and could
   FAIL a correct staging — burning replay budget on a phantom
   defect.
5. **Sensitivity recomputed at the wrong support rule**
   (`caliber_sensitivity`, `alias_sensitivity`): alt stagings
   used min_support=5, so small-n terms vanished instead of
   flipping and caliber dependence was under-reported.
6. **Representative "latest" tie-break reversed**
   (`stage_representatives`): `max(key=(year, -velocity))` picks
   the LOWEST-velocity record of the latest year. On the sample,
   v4's emerging "frontier marker" P148 had velocity 3.0 — the
   lowest of twelve 2025 QML records.
7. **Declining stage's "frontier marker" was a rising-topic
   paper**: the stage pool is any record carrying a stage term,
   so the latest declining pick could be a frontier paper that
   merely also carries a declining term, narrated as a frontier
   marker.
8. **Velocity rationale claimed when citations are absent**:
   with all citation counts 0, the velocity pick degenerates to
   id order while the rationale still says "highest citation
   velocity".
9. **Rename candidates fired on any single weak channel**
   (`rename_candidates`): shared authors/venues alone, or raw
   edit similarity inflated by a generic head noun ("garnet
   electrolyte" vs "sulfide electrolyte" = 0.63 from the shared
   word "electrolyte"), produced four false rename chains in
   the simulation (every declining→rising pair) while the
   planted garnet→LLZO rename was missed.
10. **Abandoned-topic detection unreachable in small-n**
    (`gap_candidates`): required total ≥5 while term staging
    uses ≥2 in small-n mode, so ~10-record cases could never
    surface an abandoned direction.
11. **Open-question clusters merged on boilerplate**
    (`_mine_open_questions`): clustering tokens included cue and
    function words, so two different questions sharing only
    "a/that/under" merged into a falsely "repeatedly raised"
    cluster — inflating the strongest gap signal.
12. **Evidence quotes were titles, not evidence**
    (`build_claims.quotes_for`): mined records' stored quote is
    "Title (year)", so trend claims quoted titles instead of
    verbatim sentences about the topic. Related: mining dropped
    a supplied `text` field entirely (`_FIELD_ALIASES` had no
    "text" alias), starving quotes and open-question mining on
    the init path. Also fixed: share/absolute divergence and
    the raw-growth baseline divided baseline counts by
    years-present instead of window span years, asymmetric with
    the recent denominator.

## v5 changes (all inside existing artifacts)

- **PDF mining**: hex string operands (`<...>Tj`, hex inside TJ
  arrays) decoded with UTF-16 BOM/NUL-pattern handling; literal
  unescaping completed (octal + standard escapes); paper year
  cue-anchored (copyright → published/accepted → title line →
  first year, basis recorded in the mining note); title skips
  banner/header lines; numbered references headings
  ("7. References") recognized; the paper record's text stops
  at the references heading so cited titles do not leak into
  its mined terms/quotes. `text`/`full_text`/`body` mapped to
  the abstract field in mining.
- **Staging honesty**: no baseline window →
  `indeterminate_no_baseline` stage + `no_baseline_window` flag;
  the topic-stage claim states it cannot be staged. Frontier
  novelty gated: concentration novelty requires a non-empty
  baseline window, late-birth requires a ≥4-year span.
- **Verify consistency**: `config_used` echoes the effective
  config actually used for staging; verify's stage recompute
  passes the delivered windows' baseline record count;
  caliber/alias sensitivity recompute at the same small-n
  support rule as the base staging.
- **Representatives**: latest-year tie-break picks the
  highest-velocity record; the declining stage's most-recent
  pick prefers records carrying no emerging/growing term and is
  narrated as the declining line's latest activity; when no
  citation counts exist, the velocity criterion is declared
  non-discriminating and coverage carries the pick (stage and
  period representatives alike).
- **Rename evidence**: ≥2 independent channels required, one of
  which is co-term overlap (Jaccard ≥ 0.25) or distinctive-token
  similarity ≥ 0.6 (tokens in >50% of corpus terms excluded
  before comparing); evidence strings carry the Jaccard and
  distinctive similarity values.
- **Gaps**: abandoned-topic threshold follows the small-n
  support rule; open-question clustering uses content tokens
  only (cue/function words stripped, ≥2 shared content tokens).
- **Evidence anchoring**: trend/frontier/driver/rename claims
  quote a verbatim sentence from the record's text mentioning
  the term (`quote_source: record_text_sentence`), falling back
  to the stored quote.
- **Contract coverage**: `frontier(s)` now fills
  frontier_assessment (verdicts with evidence) instead of the
  bare emerging list; aliases added for growth_rate(s),
  key/main findings, representative (singular), gap (singular),
  decline, and Chinese 前沿主题/新兴方向/增长率/增速/主要发现/
  核心发现/关键发现.

## v5 truth suite (`sample/selftest_v5.py`, real run)

34/34 assertions passed; v4 22/22, v3 35/35, v2 30/30 regressions
unchanged. Main corpus (280 records, corpus doubles in 2023):
rising topic staged growing/emerging with data-anchor counts
summing to its total and a sentence-level evidence quote;
declining topic declining; weak-signal topic (2 recent records)
neither emerging nor frontier; pseudo trend (counts track
corpus growth, share flat) staged mature/stable with a
baseline_false_emerging disagreement tabulated; rising forecast
graded with invalidation conditions; two init runs
byte-identical. Defect regressions: hex PDF mined with
copyright year 2023 beating the cited 2015 and the numbered
references heading mined; no-baseline corpus stages all
indeterminate with novelty gated and verify PASS; small-n
emerging staging verifies (the v4 phantom FAIL); the four
simulation rename false positives blocked while the planted
old→new method rename surfaces; abandoned topic detected at
small-n support; distinct open questions stay separate while
the repeated moisture-sensitivity question clusters; declining
representative is the pure declining work (D3), latest-year
tie-break picks the higher-velocity record (G4), citations-
absent rationale honest; caliber flip reported at small-n
support; new aliases fill; platform-layout init+verify PASS.

Sample corpus (453 records) under v5: headline numbers
unchanged (QML burst +0.1412 CI [+0.0885, +0.2044], frontiers
QML/automl/GNN/federated learning, backtest PI coverage 0.8
over 30, verify 26/26). Representative picks changed by the
fixes: emerging most-recent P148 (velocity 3.0, v4's reversed
tie-break) → P326 (velocity 44.0); declining most-recent P112
→ P449 under the pure-declining preference, narrated as latest
activity of the declining line. `sample/trend_report.md`
regenerated from the v5 init run.

## v5 honest boundaries

- PDF extraction still covers only FlateDecode streams with
  Tj/TJ text operators (literal or hex). Object streams,
  non-Flate filters, Type3/CID fonts without ToUnicode, and
  scanned PDFs still yield no text; the mining report names
  the repair action. Cue-anchored years can still misread when
  front matter carries a conference year or a "published"
  mention of other work — the basis is recorded for the
  checklist verification pass.
- `indeterminate_no_baseline` refuses direction only when the
  baseline window is entirely empty; a one-record baseline
  still stages (with wide CIs and weak grades doing the
  honesty work).
- Rename gating trades recall for precision: a true rename
  whose only evidence is one channel (e.g. a single-record new
  name, or co-term Jaccard < 0.25 with no author/venue overlap)
  stays unsurfaced; such pairs remain visible via the timeline
  and insufficient-data list for the agent's reading.
- Sentence-level quotes are the first body line/sentence
  mentioning the term, not a semantic relevance judgment; a
  term mentioned only in passing quotes that passing mention.
- Open-question clustering remains token-overlap based;
  paraphrased repetitions with disjoint vocabulary stay
  separate clusters (under-claiming repetition, the safe
  direction).

---

# Self-test — trend_analysis.py v4 (judgment quality + verifiable gain)

## Why v4 (v3 attempt 151235 = 65.6667, outcome partial)

The platform summary is band text only ("Solid — refine for a more
complete and rigorous solution"), no per-item diagnosis. The gap
audit against the topic rubric (实际效果 40 + 使用增益 25 + 创新
15 + 可靠 10 + 生态 10; platform best on this topic is 68.0)
found the delivery layer fixed but four judgment gaps:

1. **No explicit frontier rule**: v3 staged topics but never
   synthesized a frontier verdict from stated criteria — "frontier"
   was a stage label, not a judged claim with growth/novelty/
   citation evidence.
2. **Evolution drivers empty on the lazy path**: "when" was
   computed (changepoints/inflections) but "because of what"
   required agent overrides; a lazy replay produced no driver
   evidence at all.
3. **Gain not verifiable**: no same-corpus baseline comparison —
   the rubric's 增益可验证性 (5 pts) had no artifact to grade.
4. **Forecasts unvalidated**: graded intervals but no hold-out
   backtest and no invalidation conditions, so interval quality
   was asserted, not evidenced. Source/coverage-break composition
   was also not reported per period.

## v4 changes

- **Frontier three-signal rule**: frontier = growth confirmed
  (burst CI > 0 or share-slope CI > 0) AND (novelty: late birth,
  recent concentration ≥ 0.7 = effective birth, or ≥30% recent
  records with a co-term first seen in the recent window; OR
  citation: recent mean velocity ≥ 1.2× corpus recent median).
  Verdicts frontier / established_growth / watch / not_frontier,
  each with per-signal numbers and anchors; registered as
  `frontier_verdict` claims.
- **Evolution chains**: rename/successor links assembled with
  change years; merge candidates require co-term Jaccard
  convergence (late ≥ 0.4, rise ≥ 0.3) AND growing direct
  co-occurrence; split candidates require own co-term Jaccard
  ≤ 0.3 with ≥2 late co-term clusters.
- **Driver candidates**: for changepoints with delta ≥ 0.02,
  mechanical before/after comparison (venues/authors entering,
  co-terms gained/lost, velocity shift ≥ 50%) stated as
  hypothesized drivers with evidence records.
- **Baseline comparison**: raw-growth / count-ranking /
  citation-total baselines run on the same corpus; disagreements
  tabulated with reason codes (base effect, corpus-growth
  artifact, CI includes 0, share-vs-count divergence); zero
  disagreements reported as zero.
- **Forecast invalidation + backtest**: numeric forecasts carry
  invalidation conditions; hold-out backtest (fit all but last
  2 years, ≥7 yearly points) scores PI coverage for corpus
  counts and term shares.
- **Source composition**: per-period source/venue mix with
  coverage-break candidates (source first appearing after the
  early period).
- Facts/aliases extended (frontier_assessment, evolution_chains,
  driver_candidates, baseline_comparison, forecast_backtest,
  source_composition + Chinese aliases 前沿判定/演化链/基线对照/
  预测回测/演化动因/来源构成); verify 21 → 26 checks (v4 blocks,
  frontier verdict recompute, baseline summary recompute,
  backtest coverage recompute, invalidation conditions present).

## v4 truth suite (`sample/selftest_v4.py`, real run)

22/22 assertions passed; v3 suite 35/35 and v2 suite 30/30
regressions unchanged. Corpus A (2016–2025, corpus grows
30/yr → 60/yr in 2023; two source files, the second contributing
only 2024–2025 filler):

- 'frontier topic' (born 2022, 18/19 records recent, citations
  60) → frontier; 'steady grower' (old, slope-confirmed growth,
  citations 2) → established_growth; 'watch topic' (share flat/
  falling, citations 80) → watch.
- 'count mirage' (3/yr → 6/yr exactly with the corpus, share
  flat 10%) → baseline_false_emerging with CI/corpus-growth
  reasons; skill stages it non-emerging.
- Merge pair alpha/beta method (separate co-terms 2016–2020,
  co-occurring with shared co-terms 2021–2025) → merge
  candidate with co-occurrence 0 → 10; 'umbrella topic'
  (co-terms {u1,u2} → clusters {v1,v2}/{w1,w2}) → split
  candidate.
- 'shifting topic' (1/yr OldVenue → 5/yr NewVenue at 2022) →
  driver candidate at 2022 naming NewVenue entering.
- Backtest computable (fit 2016–2023, holdout 2024–2025),
  coverage recomputes; late source file flagged as
  coverage-break candidate; Chinese v4 contract fields all
  filled; unfillable field honest null; verify PASS; two init
  runs byte-identical.

Corpus B (shrinking corpus 40/yr → 16/yr): 'quiet riser' (flat
2/yr, share 5% → 12.5%) → skill stages emerging, naive
raw-growth baseline misses it → baseline_missed_emerging.

Sample corpus (453 records): frontiers = quantum machine
learning (burst +0.1412, recent concentration 0.8438), automl,
graph neural networks, federated learning; theory =
established_growth; naive count-ranking frontier list instead
includes deep learning and expert systems; raw-growth baseline
false-flags privacy and theory (burst CIs include 0); backtest
PI coverage 0.8 over 30 predictions; claims 99 → 134.

Defects found and fixed during v4 testing: (1) QML's stray 2018
records hid its effective birth — novelty now also fires on
recent concentration ≥ 0.7; (2) merge candidates paired late-born
terms with everything (empty early co-term set fakes
convergence) and fired on generic shared context terms — now
require early presence for both terms and growing direct
co-occurrence (sample merges dropped from 10 spurious pairs to
the one planted-plausible federated learning × privacy);
(3) driver candidates fired on trivial changepoints — now gated
at delta ≥ 0.02.

## v4 honest boundaries

- Frontier signals are corpus-relative conventions (0.7
  concentration, 1.2× velocity, 30% new combinations); the
  verdict is bounded by the provided corpus and window, and the
  per-signal numbers are reported so the judgment can be re-cut.
- Novelty's new-combination signal needs co-term first-seen
  years from the corpus itself; a topic novel to the field but
  old in a truncated corpus reads as established.
- Merge/split candidates are co-term-structure signals, not
  semantic proof of fusion/fission; driver correlates are
  mechanical observations around a changepoint, not causal
  evidence — both stay candidate/hypothesized tier until reading
  or material evidence upgrades them.
- Baselines are stated naive conventions; the disagreement
  table proves structural gain over those baselines on this
  corpus, not a platform score delta.
- Backtest covers 2 holdout years; PI coverage on few
  predictions is itself noisy, and no backtest covers regime
  change. Source composition keys on material-source anchors;
  venue-level coverage breaks inside one source file are only
  visible via the venue mix.

---

# Self-test — trend_analysis.py v3 (mining + evidence blocks)

## Why v3 (v2 attempt 151144 = 65.0, outcome partial)

The platform summary is band text only ("Solid — refine for a more
complete and rigorous solution"), no per-item diagnosis. The gap
audit against the topic rubric found the delivery layer at fault,
not the statistics engine:

1. **Hand-transcription delivery layer (main cause)**: v2's SKILL.md
   required the replay agent to hand-write `records.json` (8 fields
   × every record) across nine steps before any computation could
   run; `init` wrote only an empty skeleton. Under the 64-request
   budget the transcription is easily incomplete or malformed, and
   the attempt outcome was `partial`.
2. **Cross-code-block shell variable**: v2 commands used
   `$SKILL_DIR` set in Step 0; each block may run in a fresh shell.
3. **Chinese contract fields could not fill**: v2 tokenization
   treated a whole CJK string as one token and the alias table had
   no Chinese entries, so fields like 时间趋势/研究空白 fell to
   unfilled → partial.
4. **Evidence depth**: no term×year matrix artifact, no per-term
   growth/inflection scan, no early-vs-recent migration对照, no
   per-period representatives, forecasts ungraded, gap exclusion
   evidence entirely manual, and the real cases are small
   (~10 records) where v2's small-n mode only lowered thresholds.

## v3 changes

- **Mechanical mining in `init`**: JSON record objects, CSV/TSV
  (EN+CN headers), BibTeX (brace-balanced scan), RIS, Markdown
  tables and reference lists (unmarked prose lines need
  author-year or DOI evidence), PDF text layers (FlateDecode
  Tj/TJ; the PDF itself becomes a paper record with full text,
  reference entries mined only after a references heading).
  Every record carries a verbatim quote + file locator; every
  unmined file names a repair action; case/config files are
  recognized as non-record sources. Terms mined for records
  lacking them (EN n-grams + CJK sequences, document-frequency
  gated, `term_source` marked). Protocol lines and
  limitation/future-work sentences mined with quotes.
- **Three-step main path**: init (mine + full compute + review
  checklist) → adjudicate checklist (corpus repairs, rename
  confirmations, gap exclusion evidence, drivers, deviations) →
  build + verify. Absolute paths, zero shell variables.
- **New evidence blocks**: term×year matrix (counts/shares/YoY/
  CAGR/per-term inflections), three-window hotspot migration,
  cooling signals, method evolution with successor candidates,
  stage periods with per-period representatives, term lifecycle,
  per-record timeline with role flags, counter-records per term,
  rename candidates (complementary lifetimes + similarity
  evidence; early term must die as the late one is born),
  protocol adherence criterion-by-criterion.
- **Claims bind evidence**: topic-stage claims carry
  `data_anchor` (matrix row), verbatim `evidence_quotes`, and
  named `counter_records`; gap claims carry a protocol scaffold
  prefilled verbatim from the materials; forecasts are graded
  (data_supported_extrapolation / qualitative_scenario /
  indeterminable) with uncertainty sources.
- **Overrides merge**: `overrides.json` completes gap exclusion
  evidence (upgrade only when complete), attaches evolution
  drivers, logs protocol deviations — deterministically, with
  change records. Verify exempts gap claims from record-anchor
  requirements (their evidence is the documented search) and adds
  checks: data anchors present, forecast grades present, mining
  files accounted, v3 blocks present, matrix recompute, small-n
  timeline completeness (21 checks on the init path).
- **Contract filling**: CJK bigram tokenization, Chinese alias
  table, longest-alias-first tier, expanded fact pool (timeline,
  hotspot_migration, method_evolution, stage_periods,
  term_year_matrix, mining_report, protocol_adherence,
  open_questions, cooling_signals, term_lifecycle).

## v3 truth suite (`sample/selftest_v3.py`, real run)

35/35 assertions passed; v2 suite still 30/30. Planted truth:
'rising topic' share 2%→~30% over 2018–2025, 'fading topic'
declining with recent stragglers, 'cooling topic' peaking 2022,
rename pair 'old method name' (2018–2021) → 'new method name'
(2022–2025) sharing a co-term; materials mixed across CSV,
BibTeX, Markdown (protocol + references), a text-layer PDF with
a limitation sentence, and an unminable .docx placeholder.

- **T1 mining**: init mines all four record sources (145 records
  incl. 132 CSV + 12 BibTeX + 2 Markdown references + 1 PDF paper
  record); .docx reported unmined with a repair action; protocol
  scaffold found.
- **T2 trend truth**: rising staged growing/emerging with a data
  anchor whose counts sum to the term total and verbatim evidence
  quotes; fading staged declining with named counter-records.
- **T3 cooling**: migration reads rose_then_cooling; a cooling
  claim is registered.
- **T4 rename**: candidate surfaced with similarity evidence;
  after config-alias merge the line stages growing (no fabricated
  birth/death) and alias sensitivity reports both readings.
- **T5 small-n (10 records)**: descriptive mode, timeline
  complete with role flags, lifecycle positions present,
  forecasts graded scenario/indeterminable with no numeric
  predictions, repeated open question detected, verify PASS.
- **T6 gaps**: open question mined from the PDF limitation
  sentence; completing exclusion evidence via overrides upgrades
  the gap candidate to supported (protocol scaffold prefilled
  sources/query/date verbatim; agent supplied near-misses +
  boundary); evolution driver attached; verify PASS.
- **T7 lazy agent**: init alone produces the full artifact set,
  verify PASS, review checklist written.
- **T8 determinism**: two init runs byte-identical (after fixing
  Counter tie-order nondeterminism in period top-terms,
  concentration, and term candidates).
- **T9 platform layout**: package copied to an isolated
  weekly-skill directory, init+verify run from cwd=/ — PASS.
- **T10 Chinese contract**: 时间趋势/主题演化/代表性工作/研究空白/
  证据矩阵/不确定性/热点迁移/阶段划分/方法演进/预测/反例/时间线
  all filled; deliberately unfillable field stays null +
  declared, status partial.
- **T11 v2 regression**: sample stages unchanged (QML emerging
  burst +0.1412, expert systems declining, automl merged
  mature/stable); claims 66 → 94 with the new evidence claims.

Defects found and fixed during v3 testing: BibTeX single-line
entries missed by a newline-anchored regex (now brace-balanced);
protocol lines matching only one field kind (a databases+date
line lost its date); PDF reference mining creating records from
body lines while starving the paper record of its text (now:
paper record always carries full text, references mined only
after a references heading); unmarked prose lines becoming fake
records (now require author-year or DOI evidence); rename
candidates pairing coexisting topics (now the early term must
die as the late one is born); supported gap claims failing the
record-anchor check (gap evidence is the documented search).

## v3 honest boundaries

- Mining is pattern-based: unconventional layouts, scanned PDFs
  without a text layer, and non-FlateDecode PDF encodings may be
  missed or misread. Every record carries a verbatim quote +
  locator and every unmined file a repair action, but mined
  years/terms still need the checklist verification pass.
- Term mining from titles/abstracts is frequency-based phrase
  extraction, not semantic topic modelling; mined terms are
  marked `term_source=mined_title_text` for review.
- Rename candidates and method-successor candidates are
  mechanical candidates with stated evidence, not semantic
  proofs; merging/succession requires reading.
- Open-question mining is cue-based (limitation/future-work
  phrasing, EN+CN); paraphrased limitations can be missed, and a
  raised question may be answered by a later record — the
  checklist requires checking before any gap claim.
- Stage/signal thresholds, window splits, and periodization
  bases remain stated conventions echoed in every output;
  forecasts assume unchanged coverage/composition and do not
  cover regime change; qualitative scenarios bound direction
  only, never magnitude.
- Gap surprise assumes record-level independence as the null;
  exclusion evidence remains the agent's documented-search job.

---

# Self-test — trend_analysis.py v2 (driver) + v1 regression

## v2 truth suite (`sample/selftest_v2.py`, real run)

30/30 assertions passed. Scenarios and real outcomes:

- **T0 regression (453-record sample)**: quantum machine learning
  emerging/strong (burst +0.1412, 95% CI [+0.0885, +0.2044], ratio
  8.989×); expert systems declining/strong (−0.1614, CI excludes 0);
  automl merged mature/stable (1.048×) with both-ways alias report
  (unmerged: automl emerging 5.66×, NAS declining 0.0×); verify
  16/16 PASS; re-run byte-identical.
- **T1 true growth** (share 2%→22% over 10y): staged
  emerging/growing, share-slope 95% CI entirely > 0.
- **T2 base-effect pseudo-growth** (baseline 3 records, recent 3,
  ratio 2.307×, burst CI [−0.0096, +0.048]): NOT emerging —
  emerging now requires recent ≥ 5 or a burst CI excluding 0.
  First run failed this (staged emerging); the criterion was
  tightened, not the test.
- **T3 inflection**: planted peak (counts 160→200→160) claimed at
  2020 (2-step MA3 movement 13.33 vs gate 6.95, persistence ok);
  noise-only series (±2 wiggle) yields zero claimed inflections.
  First run missed the peak: the single-year MA3-diff gate (3.33 <
  6.95) understated a real 10/yr turn by ~3×; magnitude now uses
  2-step MA3 movement.
- **T4 saturation**: logistic-style counts (2→50 plateau) flagged
  `saturation_plateau` (tail-4y slope ≤ 25% of overall slope, share
  near peak). Steady-growth GNN in T0 is not flagged.
- **T5 caliber sensitivity**: 8 online-dated 2022 records shift
  into the recent window under the +1y issue-date proxy;
  `computable: true, records_shifted: 8`. With no date_type in the
  sample corpus the driver honestly reports not-computable.
- **T6 gap surprise**: alpha×beta (30+30 records, 0 co-occurrences,
  expected 12.86 under independence) listed as candidate;
  gamma×delta (5+5, expected 0.36) excluded as expected absence
  and counted in `expected_absent_pairs_excluded`.
- **T7 small-n (10 records)**: mode `descriptive_small_n`,
  forecasts withheld as `insufficient_data`, all five artifacts
  written, verify PASS.
- **T8 contract**: case with deliberately unfillable
  `journal_submission_id` → field present, declared unfilled,
  status partial, verify PASS (16/16 incl. `unfilled_honest`);
  tampering a stage label in trend_tables.json → verify FAIL
  (`stage_criteria_recompute`); clean case → status completed.
- **T9 fallback**: missing records file and malformed JSON both
  produce a field-complete partial set with exit 0; messy input
  (duplicate id, bad year, non-object row, string year "2024-05",
  non-numeric citations) conserves exactly: 5 input = 2 used +
  1 duplicate-merged + 2 rejected.
- **T10 platform-layout simulation**: package copied to an isolated
  `weekly-skill` directory, SKILL.md verbatim commands run from a
  different cwd (init → build → verify) — all PASS.

Worked-example numbers (sample corpus, v2): corpus forecast 2026
62.3 (95% PI [55.2, 69.5]); deep learning share/absolute divergence
flagged; gap candidates ranked by independence surprise (top:
federated learning × deep learning, expected 23.67) with 13
expected-absent pairs excluded; 66 claims registered.

## v2 honest boundaries

- Stage/signal thresholds remain stated conventions; signal grades
  now require CI or slope confirmation, so many point-estimate
  stages on moderate corpora honestly grade weak.
- Saturation and changepoint outputs are candidates with numbers;
  the driver does not prove a plateau is structural.
- Forecasts are OLS extrapolations with prediction intervals; they
  assume unchanged coverage/composition and do not cover regime
  change. Withheld entirely in small-n mode.
- Gap surprise assumes record-level independence as the null;
  topical relatedness makes some absences unsurprising for domain
  reasons the driver cannot see — exclusion evidence (SKILL.md
  Step 7) remains the agent's job.
- Contract filling is semantic (exact → alias → token overlap →
  substring); a contract field with no honest source stays null
  and declared unfilled rather than fabricated.
- The driver does not judge semantic term relations or evolution
  drivers; alias justification and driver attribution are the
  agent's, anchored to records.

---

# Self-test — trend_analysis.py on the synthetic sample (v1)

Sample: `sample/make_sample.py` (seed 20261208) generates 453
synthetic bibliometric records, 2016–2025, with planted structure.
**Synthetic data: it verifies mechanics, not facts about any field.**

Planted trajectories:
- `quantum machine learning`: ~absent until 2022, burst 2023–2025
- `expert systems`: strong early, fades after 2020
- `graph neural networks`: steady growth
- `federated learning`: rises 2018–2021, plateaus
- rename: `neural architecture search` (2017–2021) → `automl`
  (2022–2025), same line of work
- `case-based reasoning`: 2016–2019 only

## Run

```
cd sample && python3 make_sample.py
cd .. && python3 trend_analysis.py sample/records.json \
    --config sample/config.json \
    --out-json sample/trend_tables.json --out-md sample/trend_report.md
→ records=453 rejected=0 terms=13
  stages={'emerging': 1, 'growing': 4, 'mature/stable': 3, 'declining': 5}
  inflections=0
```

## Real outputs (from sample/trend_report.md)

Yearly volume rises 29 → 61 (CAGR 0.0861); no candidate inflections
(the planted corpus grows monotonically — correct negative).

Term bursts (recent window 2023–2025, baseline 2016–2022; rates are
per-record shares, so corpus growth alone cannot create a burst):

| term | burst | ratio | stage | planted truth |
|---|---|---|---|---|
| quantum machine learning | +0.1412 | 8.989× | emerging | emerging ✓ |
| graph neural networks | +0.0562 | 1.23× | growing | steady growth ✓ |
| federated learning | +0.0504 | 1.366× | growing | rise+plateau (share still rising into recent window; see note) |
| automl (merged) | +0.0046 | 1.048× | mature/stable | one renamed line ✓ |
| case-based reasoning | −0.0565 | 0.0× | declining | abandoned ✓ (also flagged abandoned-topic candidate, last seen 2019) |
| expert systems | −0.1614 | 0.154× | declining | declining ✓ |

**Rename counterfactual** (same data, empty config, no aliases):
`automl` reads as emerging (burst +0.0823, ratio 5.66×, first 2021)
and `neural architecture search` as declining to zero (ratio 0.0×)
— a fabricated birth and death from one rename. With the alias
table (22 merges logged), the merged line is mature/stable at
1.048×. This is the exact failure mode SKILL.md Step 3 exists to
prevent, demonstrated on demand.

**Share vs absolute divergence** (honest wrinkle): `deep learning`
is staged declining (burst −0.0439) because its *share* of a growing
corpus falls, while its absolute count rises (8→13/yr planted).
The stage label is share-based by design; SKILL.md Step 5 requires
pairing every stage with absolute counts precisely so this is not
misreported as shrinkage. The report prints both.

Concentration: venue HHI 0.1267 (top: NeurIPS 15.2%), author HHI
0.0259 — no single-venue/group artifact in the synthetic corpus.

Representatives: emerging stage picks P126 (2023, velocity 66.3,
highest velocity), P121 (2018, earliest/originator candidate),
P148 (2025, frontier marker) — three different papers by three
different criteria, none chosen by raw citation total alone.

Gap candidates: 20 unexplored-intersection candidates (e.g.
quantum machine learning × expert systems, 0 co-occurrences) and 1
abandoned-topic candidate — all labelled candidates, with the
exclusion-evidence requirement printed in the report.

## Defects found and fixed during testing

1. Co-occurrence lookup used burst-order term pairs while storage
   used alphabetically sorted pairs → false zero-intersections
   (e.g. graph neural networks × deep learning reported 0 despite
   planted co-occurrence). Fixed by normalizing pair order; after
   the fix, genuinely co-occurring pairs disappear from the list.
2. Empty-records input crashed the Markdown renderer (missing
   window keys). Fixed: empty paths return complete zeroed
   structures; renderer completes with an honest zero report.

## Edge cases verified

- Determinism: re-run produces byte-identical JSON and Markdown
  (`diff` clean).
- Bad year (`"unknown"`): record rejected into the problems list
  with id and value; run completes on the remainder.
- Empty records list: zeroed report, exit 0.

## Known limits (stated, not hidden)

- Burst/stage thresholds are conventions, not laws; the config used
  is echoed in every output so judgments can be re-cut.
- Citation velocity only partly corrects age bias; very recent
  papers have unstable velocities (the synthetic leaders skew old
  because planted citations grow with age).
- Gap candidates from co-occurrence absence are weak signals in
  sparse corpora — many pairs never co-occur by chance. They are
  candidates for the Step 7 exclusion procedure, never claims.
- The script does not judge semantic term relations; alias merges
  must be justified by the agent from the materials (Step 3).
