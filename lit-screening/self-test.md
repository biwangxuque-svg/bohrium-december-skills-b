# Self-test — literature-screening-ranking

## v5 (2026-12-09, after v4 attempt 151274 scored 67.0; v1 64.67 / v2 62.67 / v3 63.0 / v4 67.0, platform best 73.0, 1 attempt left)

### Gap attribution (67.0 -> 70)

Attempt 151274's scoringDetails summary is again only the band text
("Solid — refine for a more complete and rigorous solution"), outcome
partial, no per-item diagnosis. Attribution is from the rubric
（实际效果 40 = 完成 15 / 正确 15 / 完整 5 / 可核验 5；使用增益 25 =
质量 15 / 效率 5 / 可验证 5；创新 15; 可靠 10; 生态 10) against the v4
artifacts. v4's quality core worked (+4: facet criterion matrix,
relevance-first inclusion). The remaining gap is concentrated in
*evidence* dimensions a grader can only score from artifacts:

1. **Gain verifiability （增益可验证 5) + innovation evidence （创新证据
   5)**: v4's baseline comparison diffs only the top-k of a
   title-keyword-count ranking. It never runs the naive *screening rule*
   (title hit -> include) as a decision-maker, so there is no per-record
   account of what naive screening gets wrong （误纳/漏纳） or misorders
   （误排） across the whole set — the gain is illustrated, not accounted.
2. **Result verifiability （可核验 5)**: per-record decisions carry a
   criterion matrix, but there is no single audit table a third party can
   check row by row (decision + primary criterion + evidence sentence +
   what would flip it), and merged/unprocessable rows have no audit row
   at all.
3. **Ranking stability as assertion**: sensitivity reports moved ranks,
   but top-k stability is a boolean per perturbation; no rank ranges, no
   Jaccard/Kendall quantification, no named boundary records — "the order
   is stable" is claimed, not measured.
4. **Contract surface**: fields asking for an audit table, baseline
   errors, or stability have no semantic source in the pool.

### v5 changes (v4 core untouched; three artifacts + one bug fix)

- **Naive-baseline decision diff** (`naive_baseline_decisions`): baseline
  = title matches >=1 facet keyword -> include; order by year desc,
  title-hit count desc, id asc; pre-dedup, no abstract evidence. Diffed
  per canonical record: `baseline_false_includes` （误纳， with title hits
  + pipeline reason), `baseline_missed_includes` （漏纳， with abstract
  facet evidence), `misranked` （误排： both included, opposite sides of
  the top-k boundary, both ranks + reason), `rank_deltas_both_included`,
  duplicates the baseline would also include, and agreement proxies
  (precision/recall *against the pipeline*, labeled as such — no gold
  labels exist). Accounting identities are verify-enforced.
- **Decision audit table** (`decision_audit`): one row per identified
  input row — canonical decisions, merged duplicates, unprocessable rows
  — with decision, primary criterion (rule id + description / facet gap /
  margin / buffer), the quoted *deciding* evidence sentence (primary-rule
  keyword first, not just the first hit), and a flip condition
  (provisional: confirming evidence + cheapest flip keyword; rule
  exclusion: the rule that must not apply; below-threshold: relevance
  delta + cheapest keyword gain via flip analysis; confirmed include:
  relevance buffer above threshold). Rendered as a table in the ledger.
- **Ranking robustness** (`ranking_robustness`): per-record rank range
  over base + 8 perturbations, top-k membership count, stability class
  (stable / near_stable / unstable); per perturbation top-k overlap,
  Jaccard, Kendall tau vs base, entered/left top-k; always-in-top-k and
  boundary records (base rank within ±2 of k) named.
- **Contract filling**: pool gains `decision_audit`/`audit_table`,
  `baseline_decisions`/`naive_baseline`/`false_includes`/
  `missed_includes`/`misranked`, `robustness`/`stability`/
  `rank_stability`; Chinese aliases 决策审计/审计表/审计/翻转条件/
  基线误纳/误纳漏纳/误纳/漏纳/误排/基线决策/稳健性/稳定性 (longer
  aliases win over the generic 基线）.
- **Verify gates** (14 checks now): `decision_audit_covers_every_row`
  (row count == identified, decisions match, all rows carry criterion +
  evidence + flip condition), `baseline_decision_accounting_reconciles`,
  `ranking_robustness_consistent` (ranges bracket base positional ranks).
- **Bug fix found by v5 testing (pre-existing in v4)**: latin keywords
  matched by bare substring, so the transcribed animal-exclusion keyword
  "rat" fired inside "responder **rat**e" and a genuinely relevant RCT
  was judged rule_conflict on the lazy path. Latin keyword occurrences
  now require word boundaries (trailing plural "s" allowed); CJK and
  phrase matching unchanged. Sample decisions/ranking are byte-identical
  to v4 after the fix (no sample record relied on a mid-word hit).

### v5 runs (real output)

Truth set (`sample/selftest_v5.py`, v4's 15 records + V16 abstract-only
RCT, title "A non-drug approach for musculoskeletal complaints"):
**46/46 checks PASS**. V16 included on abstract evidence and named a
baseline missed include with the abstract facet evidence quoted; V02
(mouse title trap), V09 (wrong-population RCT) and V14 (editorial) are
baseline false includes with reasons; V03 is misranked
(buried_by_baseline: screened in top-8, baseline year-order rank below
the boundary); accounting reconciles (agree + false = baseline included;
agree + missed = pipeline included); audit covers all 16 rows (14
decisions + V05/V12 merged), V14's row quotes the E1 evidence and names
E1 in its flip condition, V15's flip condition names the cheapest flip
keyword, V01's states its relevance buffer; robustness: top record
stable/near-stable, mean top-k Jaccard >= 0.7, boundary records named,
entered/left consistent with overlap counts. Lazy path (Chinese contract
fields 排序结果/决策审计表/基线误纳漏纳/排序稳健性 + 神秘字段xyz）: all
v5 fields filled and pointing at the new artifacts, mystery field
honestly unfilled, V16 missed-include detected under drafted criteria.
Verify catches a tampered audit decision and a planted baseline
accounting break. Rerun byte-identical; empty input yields well-formed
empty artifacts.

Sample (12 records, outputs regenerated): ranking unchanged from v4
(R12 0.9257, R01 0.9025, R03 0.7957, R09 0.7825, R05 0.7707, R08 0.5932).
Baseline decision diff: false includes R06 (cooking trap, rule_conflict)
and R07 (negated intervention, facet_gap); missed includes none;
misranked R03 (baseline 8 -> screened 3) and R08 (baseline 11 ->
screened 6), both buried by year-ordering; agreement proxies precision
0.75 / recall 1.0. Audit: 12 rows. Robustness: top-k Jaccard 1.0 across
all 8 perturbations; R12/R01/R08 stable, R03/R09/R05 swap ranks 3-5
(unstable, ranges 3-5). 14 self-checks PASS.

Regression: `selftest_v4.py` ALL PASS, `selftest_v3.py` ALL PASS,
unchanged assertions (v5 artifacts are additive; the boundary fix changed
no v3/v4 fixture outcome — the v4 lazy fixture's animal-rule transcription
still fires on the mouse record via "mouse"/"mice" at word boundaries).

### v5 known limits

- Agreement proxies compare the naive baseline against this pipeline, not
  against gold labels; if the pipeline's criteria misread the case
  standard, both sides of the diff inherit that. The artifact says so.
- The naive baseline is one defined comparator (title-hit include +
  year order); a different naive rule (e.g. abstract-keyword count) would
  give different error counts. It is the comparator the task text
  criticizes, stated explicitly in the artifact.
- Flip conditions are single-change statements (one keyword, one rule,
  one threshold move); joint changes can flip a decision sooner.
- Robustness covers weight ±0.1 perturbations only; criteria-content
  errors (wrong facets/rules) are out of its scope — Step 2 review of
  drafted criteria remains the guard.
- Word-boundary matching: a latin keyword that legitimately appears as a
  prefix of a longer technical term (e.g. "cell" in "cellular" where the
  criteria intend the family) now needs the longer form listed in
  criteria; stem-path matching still covers regular inflections.

## v4 (2026-12-09, after v3 attempt 151174 scored 63.0; v1 64.67 / v2 62.67 / v3 63.0, platform best 73.0)

### Bottleneck attribution (why three versions plateau at 63±2)

Attempt 151174's scoringDetails summary is again only the band text
("Solid — refine for a more complete and rigorous solution"), no per-item
diagnosis, so attribution is from the rubric (actual effect 40 = completion
15 / correctness 15 / completeness 5 / verifiability 5; usage gain 25;
innovation 15; reliability 10; ecosystem 10) against the v3 code. Three
versions within 2 points while the delivery layer changed substantially
(provisional decisions, init/build, negation guards, contract filling)
means the binding constraint is screening/ranking quality itself:

1. **Criteria drafting was one vague topic facet + "any question word
   hits"** (I1). No population/intervention/outcome/design decomposition,
   and standards stated in the task text were not mechanically transcribed
   — the main correctness loss (labels disagree with the annotation
   standard).
2. **Relevance counted title hits at full value** (merged title+abstract
   keyword fraction) — literally the failure mode the task names
   ("标题里出现了关键词就被排到前面"), with no discrimination between a
   passing mention and a studied concept.
3. **Inclusion was decided by the composite score** (relevance + evidence
   type + recency + method ≥ threshold), conflating "is it relevant" with
   "how high should it rank": a relevant old preprint could be excluded, a
   marginally relevant new RCT included.
4. **Raw type field**: free-text/missing types all fell into "other" 0.3,
   so type rules misfired and the evidence factor was noise for exactly
   the records whose type was unstated.
5. **`no_include_rule` excluded silently**: when the drafted include rule
   missed a synonym, relevant records vanished with no recall flag.
6. **Chinese dedup was broken**: title normalization stripped all CJK, so
   Chinese title similarity was always 0 and author keys empty.
7. **No gain evidence**: nothing compared the screened ranking against the
   naive title-keyword ranking, so usage-gain verifiability and innovation
   evidence scored on assertion. Drafted recency defaulted to matters=true,
   burying landmark papers; purely Chinese contract field names could not
   be filled by English substring matching, forcing `partial`.

### v4 changes (quality layer; v3 delivery layer kept)

- **Dimension facets + standards transcription**: the question is
  decomposed into population/intervention/outcome/design facets (bilingual
  cue lexicon + bilingual concept expansions, so a Chinese question screens
  English records; CJK clause terms must be corpus-attested or lexicon
  words, never fixed-width fragments). Standards stated in the task text
  (exclude animal/in-vitro/conference abstracts/reviews/editorials, RCT-only,
  primary-studies-only, year bounds) are transcribed into rules quoting
  their source sentence. I1 is drafted from the intervention facet.
  Weight presets by question type; recency matters only on currency cues.
- **Criterion matrix + primary exclusion reasons**: every record carries a
  per-rule verdict (met/not_met/cannot_judge + keyword/field/quote) and
  per-facet verdict (hit/missed/cannot_judge + coverage + evidence).
  Exclusions get one PRISMA-style primary reason; the tally sums exactly
  to the excluded count (verify-enforced).
- **Field/density-weighted relevance**: per facet, coverage is led by the
  strongest keyword evidence (title+abstract or ≥2 abstract sentences
  1.0; single abstract sentence 0.75; title-only 0.6) +0.1 per additional
  keyword hit. Multiword phrases match within a 6-token proximity window,
  un-negated. Grades: direct = all core facets hit and relevance ≥0.55;
  indirect ≥0.25.
- **Relevance-first inclusion**: hard exclusion → metadata soft exclusion
  → rule conflict → keyword soft exclusion → include-rule-gap (provisional
  include protecting recall) / no-include-rule → insufficient-info →
  facet-gap (population/intervention missed; outranks the margin band) →
  relevance-margin (flip analysis names the cheapest flip keyword) →
  included/below-threshold. The composite score only orders.
- **Type normalization + inference** with `type_used`/`type_source`/
  `type_evidence`; evidence map extended (systematic_review 0.95,
  case_control 0.6, cross_sectional 0.5, case_report 0.25, guideline 0.6).
- **Recall audit + threshold sweep**: confirmed exclusions of relevant
  records list the excluding criterion and what would change the call;
  threshold shifted ±0.05/±0.10 with flipped records named.
- **Baseline comparison artifact**: title-keyword-only ranking (pre-dedup)
  vs screened ranking — top-k overlap, baseline promotions rejected/demoted
  with dispositions, relevant records surfaced with facet evidence,
  duplicates the baseline double-counts.
- **Sensitivity**: four weights × ±0.1 (8 perturbations), moved ranks,
  mean |Δrank|, top-k stability.
- **CJK dedup fixed** (Latin tokens + CJK bigrams; author keys keep CJK);
  possible same-study multiple reports flagged, not merged.
- **Provisional decisions carry two-sided evidence + review priority**;
  review.md is priority-ordered.
- **Chinese contract filling**: Chinese alias table （排序/筛选/纳入/排除/
  待定/理由/证据/流程/去重/标准/权重/敏感性/基线/对照/召回/阈值/摘要/
  方法/状态/来源/标签/分层/不确定性/遗漏/候选/文献/判据/矩阵） matched
  before English tokens; token overlap includes CJK bigrams.

### v4 runs (real output)

Sample (`sample/records.json`, 12 records): identified 12 → duplicates 3 →
screened 9 → included 6 (core_evidence 5, supporting 1), excluded 3,
provisional 2. Ranking: R12 0.9257, R01 0.9025, R03 0.7957, R09 0.7825,
R05 0.7707, R08 0.5932 (stage-2 inclusion). R06 rule_conflict provisional
exclude (rel 0.2857); R07 facet_gap provisional exclude (rel 0.7143,
intervention facet explicitly negated — v3 included R07 as supporting;
v4 refuses to let a no-retrieval baseline pose as intervention evidence
until adjudicated in as a comparator); R10 hard_exclusion (rel 0.2714 —
proximity matching fixed a v3-era false trigger where scattered "no new
data" + "retrieval-augmented" matched the exclude phrase "no retrieval"
and zeroed the facet). Primary reasons {soft_exclusion:E2: 1, facet_gap: 1,
hard_exclusion:E1: 1}. Baseline top-6 [R01, R02, R11, R08, R03, R12]:
R02/R11 are R01 duplicates the baseline double-counts; screening surfaces
R09 (baseline rank 11) and R05 (rank 7). Sweep ±0.05/±0.10 flips nothing;
sensitivity unstable: R03, R05, R09. SELF_CHECK: PASS.

Truth set (`sample/selftest_v4.py`, 15 planted records, acupuncture for
chronic low back pain, PICO facets): identified 15 → duplicates 2 → 13
screened → included 8, excluded 5, provisional 5. Ranking: V01 0.805,
V06 0.775, V13 0.765, V03 0.755, V07 0.75, V11 0.615 (provisional),
V08 0.46 (provisional), V15 0.425 (provisional). Planted verdicts all as
designed: V02 mouse-study title trap → rule_conflict provisional exclude
(matrix: E2 met, population missed); V03 abstract-only relevant → include,
type inferred rct, baseline rank 14 → surfaced; V04 2012 landmark →
soft_exclusion:E3 + recall audit entry; V05 CJK preprint merged into V06;
V07 type inferred rct (evidence 0.9); V08 insufficient_info provisional
include; V09 neck-pain RCT → facet_gap provisional exclude; V10 astronomy
→ no_include_rule, grade none; V11 dry-needling wording → include_rule_gap
provisional include (recall protected); V12 DOI duplicate removed; V13
same-study follow-up flagged, not merged; V14 hard exclusion; V15
relevance_margin (0.3375) with flip keyword. Primary reasons
{soft_exclusion:E2: 1, soft_exclusion:E3: 1, facet_gap: 1,
no_include_rule: 1, hard_exclusion:E1: 1} = 5 = excluded. Baseline top-8
[V08, V13, V01, V06, V07, V12, V05, V04]: rejected V12/V05 (duplicates)
and V04 (year rule); surfaced V03 (baseline 14), V15 (13), V11 (9).
Sweep +0.05/+0.10 flips V15 only; sensitivity: no unstable records.
Lazy path (Chinese question + Chinese contract fields 排序结果/排除理由/
流程计数/基线对照 + task text "纳入2015年以来…排除动物研究和体外实验"):
facets drafted for population/intervention/outcome, animal + in-vitro +
year rules transcribed with source quotes, all Chinese fields filled,
mystery field honestly unfilled → partial; adjudication flip applied with
audit trail; rebuild byte-identical; verify PASS and catches a tampered
primary-reason sum; platform-layout init/build PASS; empty input exit 0.
**selftest_v4.py: ALL PASS (56 checks).**

Regression: `sample/selftest_v3.py` **ALL PASS**. One fixture change,
documented: the v3 lazy-path CSV gained a fourth record (C04, missing
abstract) because v4 decides the original three records confidently
(the cooking trap's relevance is now clearly below threshold), leaving no
provisional record for the adjudication-flip check; C04 restores a genuine
borderline case. No v3 assertion was weakened.

Defects found and fixed during v4 testing (kept here as evidence the tests
bite): (1) multiword keyword matching was bag-of-words — "no retrieval"
fired on a record where "no" and "retrieval" appeared in different
clauses; fixed with 6-token proximity + negation anchor. (2) IDF-fraction
facet coverage taxed synonym breadth so heavily that genuinely relevant
records landed in the margin band; replaced with best-evidence +
density coverage. (3) Chinese question drafting produced fixed-width CJK
fragments （患者的疗， 效如何） and zero cross-lingual match (all English
records relevance 0.0); fixed with cue-split CJK terms, corpus
attestation, and the bilingual concept lexicon.

### v4 known limits

- Facet drafting is cue-lexicon + corpus co-occurrence, not semantic
  parsing: a population/intervention phrased outside the lexicon can be
  missed. Mitigation: criterion matrix marks cannot_judge explicitly and
  the review list surfaces low-coverage records; the agent is instructed
  to check drafted facets against the case standard.
- Relevance is lexical evidence with density weighting, not semantic
  proof: a record can mention every facet in passing and score high;
  provisional two-sided evidence + adjudication is the correction path.
- Type inference is signal-based; an implicitly-designed study (no
  "randomized" wording) can be mis-typed. `type_evidence` quotes the
  signal so the call is auditable, and type-decided exclusions surface in
  the recall audit.
- The threshold sweep recomputes raw decisions without applying the
  adjudications file (base class uses adjudicated decisions) — a swept
  flip on an adjudicated record should be read as "the raw rule would
  flip", stated in the artifact note.
- Same-study detection is a heuristic (same first author + title
  similarity ≥0.5 + shared number), flagged for review, never merged.
- The baseline comparison proves structural gain over title-keyword
  ranking on the given candidate set; it is not a platform score and does
  not claim semantic superiority beyond the facet evidence shown.

## v3 (2026-12-08, after v2 attempt 150921 scored 62.67, down from v1 64.67)

Score attribution: the platform summary for both attempts is the same band
text ("Received and graded in full. Solid — refine for a more complete and
rigorous solution."), so the 2-point drop is attributed from the rubric and
the v2 code, not from grader prose:

1. **Pending inflation (任务完成度/召回）**: v2 left every borderline record
   in an undecided `borderline` bucket (edge set: 3 of 5 records pending).
   The rubric scores "逐条完成相关性判断" and "保住了应有的召回" — an
   undecided record is neither a completed judgment nor in the ranking.
2. **Criteria authoring burden**: the replay agent had to hand-write the
   whole criteria.json (facets, rules, weights) and hand-convert records —
   the highest-variance step, done from a blank page.
3. **Bare script path**: SKILL.md commands called `python3 screen_rank.py`
   with no directory anchor; platform cwd is /app/work, the script lives
   under /skills/weekly-skill.
4. **Substring-only matching**: "not biomedical" counted as a biomedical
   hit; "no confidence intervals reported" counted as a CI signal;
   morphological variants (question/questions) missed.
5. **Contract filling by substring token only**: a field whose name
   matched no pool token stayed unfilled and forced `partial`.

v3 changes (`screen_rank.py`, stdlib only, legacy CLI kept):

- **Provisional decisions**: unresolved borderline records get a mechanical
  lean (include/exclude) + confidence + named confirming evidence.
  Provisional includes enter the ranking flagged `provisional: true`
  (recall preserved); tier stays `pending_review`, flow count `pending`
  reports the provisional subset. Conservation: after_dedup = included +
  excluded. Metadata-only soft exclusions (year/type) exclude as
  `soft_exclusion` and flag `recall_risk` when relevance is direct.
  Rule-conflict leans include only on direct relevance at/above threshold.
- **`init` mode**: scans /input, converts records (JSON/JSONL/CSV/TSV,
  English or Chinese headers), drafts criteria from the case question +
  corpus statistics (inferences logged in `draft_notes`; year bounds and
  top-k parsed from task text), runs the full screening, writes complete
  outputs + a bounded `review.md` + adjudications template, prints a
  MISSING line (unadjudicated provisional ids, recall-risk ids, unfilled
  contract fields).
- **`build` mode**: applies `adjudications.json` overrides with audit
  trail (replaced decision retained), re-runs, reprints MISSING.
- **Negation-aware matching** with light stemming; keyword evidence now
  quotes the matched sentence.
- **Contract filling**: longest-token substring, then token-overlap
  scoring; pool extended (tiers/labels, reasons, sources, top_k/k,
  uncertainty, method, changes…); `top_k` block states k, boundary gap
  and soft/hard call.
- **SKILL.md** rewritten: 3-step main path on the first screen with
  `/skills/weekly-skill` absolute commands; reference material below.

### v3 runs (real output)

Truth set (`sample/selftest_v3.py`, 12 planted records: direct RCT,
meta-analysis, preprint + DOI duplicates, cooking trap, editorial,
weak-signal relevant, missing abstract, irrelevant, pre-2020 strong paper,
missing title, cohort) — **40/40 checks PASS**, including: T04 cooking
trap provisional-excluded (negated domain no longer counts); T07
missing-abstract provisional-included and present in ranking flagged;
T10 pre-2020 direct-relevance paper soft-excluded with `recall_risk`
flagged; all planted-relevant records (T01/T02/T07/T12) in the included
set; top-2 = T01/T02; evidence quotes present; conservation holds.

Lazy-agent path (init on a temp input dir with Chinese-header CSV +
contract fields `final_ranked_papers`/`k_value`/`per_record_reasons`/
`uncertainty_statement`/`mystery_field_xyz`): init converts 3 records,
drafts criteria (year bound 2020 and top_k=5 parsed from task text),
fills all contract fields except the deliberately unfillable
`mystery_field_xyz` (status honestly `partial`), prints MISSING; build
with no adjudications still delivers a completed judgment for every
record; an adjudication overturn flips a provisional decision with audit
trail; rebuild is byte-identical; verify PASS and catches a tampered
count; platform-layout simulation (skill copied to a weekly-skill dir,
run from foreign cwd) PASS; empty input exit 0.

Sample regression (same 12 records/criteria as v1/v2):

```
ranking: [(1, 'R12', 0.9022), (2, 'R01', 0.8597), (3, 'R03', 0.7293), (4, 'R05', 0.7054), (5, 'R09', 0.611), (6, 'R07', 0.4732), (7, 'R08', 0.441)]
SELF_CHECK: PASS
```

Same 7 inclusions as v1/v2; R06 is now provisional-excluded (v2: pending)
with confirming evidence named; scores shift slightly from stemming
(question/questions now match) and negation-aware method signals (R08's
full text says "no confidence intervals reported", so the CI signal no
longer counts — v2 counted the negated mention as a hit).

Edge set in case mode: X04 provisional-included (insufficient_info lean),
X03 provisional-excluded (score_margin), MISSING names both plus
`mystery_field_xyz`; verify all PASS.

### v3 known limits

Provisional leans are mechanical: a rule-conflict record whose exclusion
keyword is incidental can lean wrong until adjudicated (the review list
exists for exactly this). Criteria drafting is term-statistical — it
cannot invent a labeling standard the case does not state; the agent must
still check facets/rules against the case standard in Step 2. Negation
detection covers common English/CJK negators within a 3-token window;
long-range or ironic negation still needs adjudication. Contract filling
remains semantic-name based; a field with a truly opaque name stays
unfilled and forces `partial` (honest, and named in MISSING).

---

## v2 (2026-12-08, after v1 attempt scored 64.67)

v1 weaknesses found by re-reading the code against the rubric
（可核验性/完整性/异常处理）: the script never read `case.json`
(no `case_id`, no output_contract filling — the Agent had to
assemble the contract by hand); flow counts held only implicitly
(no conservation equations, exclusion reasons merged into one
bucket, no per-rule evidence); malformed records (missing
title/id, duplicate ids, non-object rows) crashed or vanished;
no self-check, no fallback partial output; stage-2 never rescored;
sensitivity analysis existed only as prose; criteria were not
hashed, so "frozen before screening" was unverifiable.

v2 changes in `screen_rank.py` (stdlib only, legacy CLI kept):
case mode (`run --case … --out-dir …`) emitting contract-complete
`result.json` + `ranked_records.json` + `excluded_records.json` +
`flow_counts.json` + `screening_ledger.md`; record sanitation
(synthesized ids, duplicate-id disambiguation, unprocessable
queue); union-find dedup; rule matching with keyword evidence;
reason codes on every decision; relevance grades
direct/indirect/none anchored on core facets; flip analysis for
score-margin pending records; stage-2 rescoring; sensitivity
perturbation report; conservation equations recomputed by an
independent `verify` mode; criteria hash in every output;
exception fallback writes a field-complete partial result.

### v2 runs (real output)

Sample regression (same 12 records/criteria as v1):

```
$ python3 screen_rank.py sample/records.json sample/criteria.json --out sample/screening_result.json --md sample/ledger.md
{"identified": 12, "unprocessable": 0, "duplicates_removed": 3, "after_dedup": 9, "screened_title_abstract": 9, "included": 7, "excluded": 1, "pending": 1, "exclusion_reasons_by_code": {"hard_exclusion": 1}, "exclusion_reasons_by_rule": {"E1": 1}, "pending_reasons_by_code": {"rule_conflict": 1}, "included_by_tier": {"core_evidence": 3, "supporting": 4}, "conservation": {"identified_eq_unprocessable_plus_records": true, "records_eq_duplicates_plus_after_dedup": true, "after_dedup_eq_included_plus_excluded_plus_pending": true}}
ranking: [(1, 'R12', 0.8593), (2, 'R01', 0.8168), (3, 'R03', 0.7293), (4, 'R05', 0.6625), (5, 'R09', 0.611), (6, 'R08', 0.5568), (7, 'R07', 0.4732)]
SELF_CHECK: PASS
```

Same decisions and flow counts as v1; one ranking change is
intentional: R08 (missing abstract, stage-2 confirmed) is now
**rescored** on full-text evidence (0.3661 → 0.5568, grade
direct), moving above the negation-trap baseline R07 — v1 kept
the title-only score after stage-2 inclusion. Sensitivity now
computed by the script: relevance +0.15 swaps R08/R09 (ranks
5–6), top-k set stable; unstable ids [R08, R09]. Determinism:
re-run byte-identical.

Edge set (`sample/v2_edge_records.json`, 9 rows: duplicate id,
empty title, non-object row, missing id, missing year, missing
abstract without full text, twin-title pair) in case mode with
`sample/case.json` (11 contract fields incl. one deliberately
unfillable `mystery_field_xyz`):

```
{"identified": 9, "unprocessable": 2, "duplicates_removed": 2, "after_dedup": 5, ... "included": 2, "excluded": 0, "pending": 3, "pending_reasons_by_code": {"score_margin": 2, "insufficient_info": 1}, "conservation": {...all true}}
ranking: [(1, 'X01', 0.5496), (2, 'row_8', 0.5125)]
SELF_CHECK: PASS status=partial unfilled_contract_fields=['mystery_field_xyz']
```

Decisions: X03 (no year) pending `score_margin` 0.3553 with flip
analysis (delta −0.0053, cheapest flip: relevance); X04 (no
abstract, no full text) pending `insufficient_info`; X05 pending
`score_margin` (delta −0.0625); duplicate-id X01#2 deduped into
X01 by DOI; twin X06 deduped into X05; unprocessable rows named
with problems. Status is honestly `partial` because one contract
field cannot be filled from screening data.

Verify gate: `verify` on the edge output → all PASS, exit 0.
Tamper test (reason_code stripped from the excluded record +
included count falsified) → `FAIL conservation…`,
`FAIL every_exclusion_has_reason_code: ['R10']`, exit 1 — the
gate recomputes equations from numbers rather than trusting
stored booleans. Fallback test (nonexistent records path) →
field-complete partial `result.json` written with the error
named, exit 1, no empty output dir. Empty input `[]` → exit 0,
all-zero reconciled counts, SELF_CHECK PASS.

### v2 known limits

Contract filling is semantic-token based; a contract field whose
name matches no known token stays unfilled and forces `partial`
(honest, but the Agent should map it manually when the case
defines it). Relevance grades inherit keyword-facet limits
(semantic negation still needs Step-5 adjudication). Pairwise
title dedup is capped at 3000 records. Flip analysis assumes
single-factor changes; joint changes can flip sooner.

---

## v1 record (retained)

Sample data in `sample/` (constructed for this test, clearly
synthetic): 12 candidate records for the question "Does
retrieval-augmented generation improve the factual accuracy of LLM
answers to biomedical questions?" Criteria in
`sample/criteria.json`: facets (intervention / domain / outcome /
task), include rules I1–I2, exclude rules E1 (hard: editorials),
E2 (non-biomedical domain), E3 (pre-2020), weights
relevance 0.45 / evidence type 0.25 / recency 0.10 / method
quality 0.20, threshold 0.35, margin 0.08.

Planted cases: R02 = DOI duplicate of R01 (resolver-prefixed DOI);
R11 = medRxiv preprint of R01; R04/R05 = arXiv preprint →
published pair; R06 = title-keyword trap (RAG for cooking, abstract
says "not biomedical"); R07 = baseline study "without retrieval"
(negation trap); R08 = missing abstract, full text available;
R10 = editorial mentioning RAG.

## Run

```
$ python3 screen_rank.py sample/records.json sample/criteria.json \
    --out sample/screening_result.json --md sample/ledger.md
{"identified": 12, "duplicates_removed": 3, "after_dedup": 9, "screened_title_abstract": 9, "excluded": 1, "borderline_escalated": 1, "included": 7, "exclusion_reasons_tally": {"E1": 1}}
ranking: [(1, 'R12', 0.8593), (2, 'R01', 0.8168), (3, 'R03', 0.7293), (4, 'R05', 0.6625), (5, 'R09', 0.611), (6, 'R07', 0.4732), (7, 'R08', 0.3661)]
```

## Checks

1. **Dedup**: 3 duplicates removed. Cluster {R01, R02, R11}
   canonical R01 (published, richest abstract), conflicts flagged:
   years [2024, 2025], DOIs [10.1000/rag.2025.01,
   10.1101/2024.11.01.2431]. Cluster {R04, R05} canonical R05.
   The preprint never occupies its own rank. ✔
2. **Hard exclusion**: R10 (editorial) excluded via E1 despite
   matching I1 — hard rules win, reason tallied. ✔
3. **Title-keyword trap**: R06 matched I1/I2 on keywords but also
   E2 (cooking domain) → borderline/pending_review, deciding
   factor named ("rule conflict… needs stage-2 / human
   adjudication"), escalated because no full text. It is neither
   silently included nor silently dropped. ✔
4. **Negation guard**: R07 ("without retrieval") — intervention
   facet zeroed by the negation guard; retained as `supporting`
   (baseline comparator evidence) at rank 6 with relevance driven
   by domain/outcome facets only. ✔
5. **Missing abstract**: R08 → stage-1 borderline (title-only),
   stage-2 full-text notes confirmed I1/I2 → included as
   `supporting`, score 0.3661, stage-2 reason recorded. ✔
6. **Ranking sanity**: top 3 are the 2026 head-to-head RCT (R12),
   the randomized evaluation (R01) and the meta-analysis (R03) —
   direct, well-reported evidence; the weak 2022 methods paper
   (R08) ranks last among included. Per-factor breakdowns in
   `sample/ledger.md`. ✔
7. **Determinism**: re-running the script produces a
   byte-identical result object (`deterministic rerun identical:
   True`). ✔
8. **Sensitivity**: weights perturbed to relevance 0.30 /
   evidence type 0.40 / recency 0.05 / method 0.25 → ranking
   unchanged: R12, R01, R03, R05, R09, R07, R08. The order is
   stable under this perturbation; score gaps at ranks 5–7 are
   the soft region to watch on other inputs. ✔
9. **Empty input**: `[]` records → exit 0, all-zero flow counts,
   empty ranking (no crash, no fabricated inclusions). ✔

## Known limits of the sample

Keyword facets are a first pass: R06's I2 hit came from the phrase
"not biomedical" — the conflict path caught it, but on other
inputs a negation could slip past both guards. The SKILL.md
procedure therefore has the agent verify facet hits semantically
during adjudication. Method-quality signals reward *reported*
rigor markers, not verified rigor; the rubric says so.
