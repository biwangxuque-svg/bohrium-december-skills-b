# Self-test — literature-screening-ranking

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
