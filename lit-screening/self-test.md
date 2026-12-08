# Self-test — literature-screening-ranking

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
