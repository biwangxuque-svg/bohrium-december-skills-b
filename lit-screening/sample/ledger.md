# Screening ledger

**Question:** Does retrieval-augmented generation improve the factual accuracy of LLM answers to biomedical questions, compared with parametric (non-retrieval) LLMs?

Criteria hash: `a67e3b6e8b1bd5b5` | Weights: {'evidence_type': 0.25, 'method_quality': 0.2, 'recency': 0.1, 'relevance': 0.45} | Relevance threshold: 0.3 | Margin: 0.08

Decisions are relevance-first: rules + relevance decide inclusion; the composite score only orders the included set. Relevance is field-weighted (abstract hit 1.0, title-only 0.6) and IDF-weighted.

## Flow counts (PRISMA-style, reconciled)

- identified: 12
- unprocessable: 0
- duplicates_removed: 3
- after_dedup: 9
- screened_title_abstract: 9
- included: 6
- included_confirmed: 6
- included_provisional: 0
- excluded: 3
- excluded_confirmed: 1
- excluded_provisional: 2
- pending: 2
- exclusion_reasons_by_code: {'rule_conflict': 1, 'facet_gap': 1, 'hard_exclusion': 1}
- exclusion_primary_reasons (one per excluded record, sums to excluded): {'soft_exclusion:E2': 1, 'facet_gap': 1, 'hard_exclusion:E1': 1}
- provisional_reasons_by_code: {'rule_conflict': 1, 'facet_gap': 1}
- recall_risk_ids: []
- conservation: {'identified_eq_unprocessable_plus_records': True, 'records_eq_duplicates_plus_after_dedup': True, 'after_dedup_eq_included_plus_excluded': True, 'pending_eq_provisional_subset': True, 'primary_reasons_sum_to_excluded': True}

## Ranking (included; top-k = 6, fewer included records than k; no boundary)

| Rank | ID | Score | Relevance | Grade | Tier | Provisional | Title |
|---|---|---|---|---|---|---|---|
| 1 | R12 | 0.9257 | 0.9571 | direct | core_evidence |  | Long-context models versus retrieval for biomedical question answering: a head-to-head comparison |
| 2 | R01 | 0.9025 | 1.0 | direct | core_evidence |  | Retrieval-augmented generation improves factual accuracy in biomedical question answering: a randomized evaluation |
| 3 | R03 | 0.7957 | 0.9571 | direct | core_evidence |  | Does retrieval augmentation help large language models answer medical questions? A systematic review and meta-analysis |
| 4 | R09 | 0.7825 | 1.0 | direct | core_evidence |  | Hybrid retrieval strategies for medical LLM systems: accuracy and latency trade-offs |
| 5 | R05 | 0.7707 | 0.9071 | direct | core_evidence |  | Retrieval-augmented generation for biomedical QA: a benchmark study |
| 6 | R08 | 0.5932 | 0.9571 | direct | supporting |  | Retrieval-augmented generation in biomedical question answering |

## Sensitivity (every weight perturbed ±0.1)

Unstable ids: ['R03', 'R05', 'R09']; max mean |rank change|: 0.667
- relevance +0.1: moved 0, mean |Δrank| 0.0, top-k stable: True
- relevance -0.1: moved 2, mean |Δrank| 0.333, top-k stable: True
- evidence_type +0.1: moved 0, mean |Δrank| 0.0, top-k stable: True
- evidence_type -0.1: moved 3, mean |Δrank| 0.667, top-k stable: True
- method_quality +0.1: moved 2, mean |Δrank| 0.667, top-k stable: True
- method_quality -0.1: moved 0, mean |Δrank| 0.0, top-k stable: True
- recency +0.1: moved 2, mean |Δrank| 0.333, top-k stable: True
- recency -0.1: moved 0, mean |Δrank| 0.0, top-k stable: True

## Relevance-threshold sweep (rules held fixed)

- threshold 0.2 (offset -0.10): included 6, flipped []
- threshold 0.25 (offset -0.05): included 6, flipped []
- threshold 0.35 (offset +0.05): included 6, flipped []
- threshold 0.4 (offset +0.10): included 6, flipped []

## Baseline comparison (title-keyword-only ranking vs screened ranking)

Baseline method: rank all candidate records (pre-dedup) by count of distinct facet keywords matched in the TITLE only; ties by year desc, id asc. No screening, no dedup, no abstract evidence.
- top-6 overlap: ['R01', 'R03', 'R08']
- duplicates the baseline would double-count: ['R02', 'R11']

### Baseline top-k records rejected/demoted by facet evidence
- R02 (baseline rank 2): duplicate/version of R01 — baseline double-counts one study
- R11 (baseline rank 3): duplicate/version of R01 — baseline double-counts one study
- R07 (baseline rank 6): excluded: facet_gap (grade indirect, relevance 0.7143)

### Records surfaced by screening that the title baseline buried
- R12 (screened rank 1, baseline rank 7): core facets evidenced in abstract/title: ['intervention: retrieval augmentation', 'domain: biomedical', 'outcome: factual accuracy']; grade direct, relevance 0.9571
- R09 (screened rank 4, baseline rank 11): core facets evidenced in abstract/title: ['intervention: retrieval augmentation', 'domain: biomedical', 'outcome: factual accuracy']; grade direct, relevance 1.0
- R05 (screened rank 5, baseline rank 8): core facets evidenced in abstract/title: ['intervention: retrieval augmentation', 'domain: biomedical', 'outcome: factual accuracy']; grade direct, relevance 0.9071

## Naive baseline decision comparison (title-hit include + year order vs screened pipeline)

Baseline method: include a record iff its TITLE matches >=1 facet keyword (keywords+synonyms, negation/proximity-aware); order included records by year desc, then title-hit count desc, then id asc. No dedup, no abstract evidence, no rules.
- baseline included (canonical): 8; pipeline included: 6; agree-include: 6; agree-exclude: 1
- baseline precision proxy (agreement): 0.75; baseline recall proxy (agreement): 1.0

### Baseline false includes （误纳： baseline includes, evidence rejects)
- R06 (baseline rank 5, title hits ['retrieval-augmented', 'retrieval augmentation', 'retrieval']): include and exclude rules both match (['E2']); title hit alone cannot settle the conflict (provisional exclude)
- R07 (baseline rank 10, title hits ['clinical', 'factual accuracy', 'accuracy', 'question answering', 'questions']): title keyword trap: core facet(s) ['intervention: retrieval augmentation'] not evidenced in the record — keyword match without the study population/intervention matching (provisional exclude pending adjudication)

### Baseline missed includes （漏纳： only abstract evidence finds them)
- none

### Misranked across the top-k boundary （误排）
- R03 [buried_by_baseline] baseline rank 8 vs screened rank 3: screened into top-6 on relevance 0.9571 (grade direct, evidence type 1.0); baseline year-ordering with 6 title hit(s) buries it at 8
- R08 [buried_by_baseline] baseline rank 11 vs screened rank 6: screened into top-6 on relevance 0.9571 (grade direct, evidence type 0.45); baseline year-ordering with 6 title hit(s) buries it at 11

## Decision audit table (every identified row: decision, primary criterion, evidence, flip condition)

| ID | Decision | Rank | Primary criterion | Evidence sentence | Flip condition |
|---|---|---|---|---|---|
| R01 | include | 2 | included_relevance: relevance 1.0 >= 0.3, core facets hit ['intervention: retrieval augmentation', 'domain: biomedical', | I1 keyword 'retrieval-augmented' [abstract]: "We randomized 1,240 biomedical questions to a retrieval-augmented generation (RAG) system versus a parametric LLM  | confirmed include with relevance buffer +0.7 above threshold 0.3; flips only if the threshold rises above 1.0, a hard exclusion is added to the criteria, or an adjudication excludes it with a stated r |
| R03 | include | 3 | included_relevance: relevance 0.9571 >= 0.3, core facets hit ['intervention: retrieval augmentation', 'domain: biomedica | I1 keyword 'retrieval-augmented' [abstract]: "We systematically reviewed 38 studies of retrieval-augmented generation for medical question answering." | confirmed include with relevance buffer +0.6571 above threshold 0.3; flips only if the threshold rises above 0.9571, a hard exclusion is added to the criteria, or an adjudication excludes it with a st |
| R05 | include | 5 | included_relevance: relevance 0.9071 >= 0.3, core facets hit ['intervention: retrieval augmentation', 'domain: biomedica | I1 keyword 'retrieval-augmented' [abstract]: "We benchmark retrieval-augmented generation on three biomedical question answering datasets with a held-out test s | confirmed include with relevance buffer +0.6071 above threshold 0.3; flips only if the threshold rises above 0.9071, a hard exclusion is added to the criteria, or an adjudication excludes it with a st |
| R06 | exclude (provisional) | None | soft_exclusion:E2 — Non-biomedical application domain | E2 keyword 'recipe' [abstract]: "We apply retrieval-augmented generation to recipe recommendation, grounding cooking answers in a recipe corpus." | read the abstract/full text to settle whether the exclusion keyword reflects the actual study population/design or an incidental mention |
| R07 | exclude (provisional) | None | facet_gap | facet intervention: retrieval augmentation explicitly negated: ['without retrieval', 'no retrieval'] | re-read the abstract/full text: does the study population or intervention actually match under a synonym the facet keywords missed? If yes, adjudicate include with the quote |
| R08 | include | 6 | stage2_inclusion: stage-2 full text raised relevance to 0.9571 (stage-1 0.5); rescored composite 0.5932 | I1 keyword 'retrieval-augmented' [title]: "Retrieval-augmented generation in biomedical question answering" | confirmed include with relevance buffer +0.6571 above threshold 0.3; flips only if the threshold rises above 0.9571, a hard exclusion is added to the criteria, or an adjudication excludes it with a st |
| R09 | include | 4 | included_relevance: relevance 1.0 >= 0.3, core facets hit ['intervention: retrieval augmentation', 'domain: biomedical', | I1 keyword 'hybrid retrieval' [abstract]: "We compared dense, sparse and hybrid retrieval for medical question answering with large language models." | confirmed include with relevance buffer +0.7 above threshold 0.3; flips only if the threshold rises above 1.0, a hard exclusion is added to the criteria, or an adjudication excludes it with a stated r |
| R10 | exclude | None | hard_exclusion:E1 — Editorials/opinion pieces report no primary evidence | E1 matched (metadata condition; see criterion matrix) | exclusion rule E1 would have to not apply (criteria change) or an adjudication include with a stated reason; relevance 0.2714 alone does not override a matched rule |
| R12 | include | 1 | included_relevance: relevance 0.9571 >= 0.3, core facets hit ['intervention: retrieval augmentation', 'domain: biomedica | I1 keyword 'retrieval-augmented' [abstract]: "In a randomized head-to-head comparison on 1,500 biomedical questions, retrieval-augmented generation achieved 76% | confirmed include with relevance buffer +0.6571 above threshold 0.3; flips only if the threshold rises above 0.9571, a hard exclusion is added to the criteria, or an adjudication excludes it with a st |
| R02 | merged_duplicate | None | duplicate/version of R01 (dedup cluster) | see dedup_report cluster for the merge evidence | counts as its own record only if the dedup cluster is shown wrong (distinct DOI/title evidence); otherwise the canonical record carries the judgment |
| R04 | merged_duplicate | None | duplicate/version of R05 (dedup cluster) | see dedup_report cluster for the merge evidence | counts as its own record only if the dedup cluster is shown wrong (distinct DOI/title evidence); otherwise the canonical record carries the judgment |
| R11 | merged_duplicate | None | duplicate/version of R01 (dedup cluster) | see dedup_report cluster for the merge evidence | counts as its own record only if the dedup cluster is shown wrong (distinct DOI/title evidence); otherwise the canonical record carries the judgment |

## Ranking robustness (8 weight perturbations ±0.1)

Mean top-6 Jaccard: 1.0; min: 1.0; always in top-k: ['R12', 'R01', 'R03', 'R09', 'R05', 'R08']; unstable: ['R03', 'R09', 'R05']

| ID | Base rank | Rank range | Top-k memberships | Stability |
|---|---|---|---|---|
| R12 | 1 | 1–1 | 9/9 | stable |
| R01 | 2 | 2–2 | 9/9 | stable |
| R03 | 3 | 3–5 | 9/9 | unstable |
| R09 | 4 | 3–5 | 9/9 | unstable |
| R05 | 5 | 3–5 | 9/9 | unstable |
| R08 | 6 | 6–6 | 9/9 | stable |
- relevance +0.1: top-k overlap 6 (Jaccard 1.0), Kendall tau 1.0, entered [], left []
- relevance -0.1: top-k overlap 6 (Jaccard 1.0), Kendall tau 0.8667, entered [], left []
- evidence_type +0.1: top-k overlap 6 (Jaccard 1.0), Kendall tau 1.0, entered [], left []
- evidence_type -0.1: top-k overlap 6 (Jaccard 1.0), Kendall tau 0.7333, entered [], left []
- method_quality +0.1: top-k overlap 6 (Jaccard 1.0), Kendall tau 0.6, entered [], left []
- method_quality -0.1: top-k overlap 6 (Jaccard 1.0), Kendall tau 1.0, entered [], left []
- recency +0.1: top-k overlap 6 (Jaccard 1.0), Kendall tau 0.8667, entered [], left []
- recency -0.1: top-k overlap 6 (Jaccard 1.0), Kendall tau 1.0, entered [], left []

## Recall audit (excluded but relevant)

- none: no confirmed exclusion carries direct/indirect relevance at threshold

## Possible same-study report pairs (flagged, not merged)

- none detected

## Per-record decisions

### R01 — include (included_relevance) / tier core_evidence / grade direct (relevance 1.0, composite 0.9025)
- Title: Retrieval-augmented generation improves factual accuracy in biomedical question answering: a randomized evaluation
- Type: rct (provided, evidence: rct)
- Deciding factor: relevance 1.0 ≥ threshold 0.3 (grade direct), no exclusion matched
- Criterion I1 (include): met — retrieval-augmented [abstract] "We randomized 1,240 biomedical questions to a retrieval-augmented generation (RAG) system versus a parametric LLM baseline."
- Criterion I2 (include): met — biomedical [abstract] "We randomized 1,240 biomedical questions to a retrieval-augmented generation (RAG) system versus a parametric LLM baseline."
- Criterion E1 (exclude): not_met — type 'rct' not in ['editorial']
- Criterion E2 (exclude): not_met — keywords_any none of ['recipe', 'cooking', 'culinary'] present
- Criterion E3 (exclude): not_met — year 2025 > year_max 2019
- Facet intervention: retrieval augmentation: hit (coverage 1.0) — retrieval-augmented [title+abstract] "We randomized 1,240 biomedical questions to a retrieval-augmented generation (RAG) system versus a parametric LLM baseline."
- Facet domain: biomedical: hit (coverage 1.0) — biomedical [title+abstract] "We randomized 1,240 biomedical questions to a retrieval-augmented generation (RAG) system versus a parametric LLM baseline."
- Facet outcome: factual accuracy: hit (coverage 1.0) — factual accuracy [title+abstract] "Factual accuracy improved from 61% to 78% (95% CI 14-20)."
- Facet task: question answering: hit (coverage 1.0) — question answering [title] "Retrieval-augmented generation improves factual accuracy in biomedical question answering: a randomized evaluation"
- Breakdown (weighted): {'relevance': 0.45, 'evidence_type': 0.225, 'recency': 0.0875, 'method_quality': 0.14}
- Merged versions: ['R02', 'R11']

### R03 — include (included_relevance) / tier core_evidence / grade direct (relevance 0.9571, composite 0.7957)
- Title: Does retrieval augmentation help large language models answer medical questions? A systematic review and meta-analysis
- Type: meta_analysis (provided, evidence: meta_analysis)
- Deciding factor: relevance 0.9571 ≥ threshold 0.3 (grade direct), no exclusion matched
- Criterion I1 (include): met — retrieval-augmented [abstract] "We systematically reviewed 38 studies of retrieval-augmented generation for medical question answering."
- Criterion I2 (include): met — medical [abstract] "We systematically reviewed 38 studies of retrieval-augmented generation for medical question answering."
- Criterion E1 (exclude): not_met — type 'meta_analysis' not in ['editorial']
- Criterion E2 (exclude): not_met — keywords_any none of ['recipe', 'cooking', 'culinary'] present
- Criterion E3 (exclude): not_met — year 2024 > year_max 2019
- Facet intervention: retrieval augmentation: hit (coverage 1.0) — retrieval-augmented [title+abstract] "We systematically reviewed 38 studies of retrieval-augmented generation for medical question answering."
- Facet domain: biomedical: hit (coverage 1.0) — medical [title+abstract] "We systematically reviewed 38 studies of retrieval-augmented generation for medical question answering."
- Facet outcome: factual accuracy: hit (coverage 0.85) — factual accuracy [abstract] "Pooled factual accuracy gain was 11 percentage points (95% CI 7-15)."
- Facet task: question answering: hit (coverage 1.0) — question answering [title+abstract] "We systematically reviewed 38 studies of retrieval-augmented generation for medical question answering."
- Breakdown (weighted): {'relevance': 0.4307, 'evidence_type': 0.25, 'recency': 0.075, 'method_quality': 0.04}

### R05 — include (included_relevance) / tier core_evidence / grade direct (relevance 0.9071, composite 0.7707)
- Title: Retrieval-augmented generation for biomedical QA: a benchmark study
- Type: cohort (provided, evidence: cohort)
- Deciding factor: relevance 0.9071 ≥ threshold 0.3 (grade direct), no exclusion matched
- Criterion I1 (include): met — retrieval-augmented [abstract] "We benchmark retrieval-augmented generation on three biomedical question answering datasets with a held-out test set of 2,000 questions."
- Criterion I2 (include): met — biomedical [abstract] "We benchmark retrieval-augmented generation on three biomedical question answering datasets with a held-out test set of 2,000 questions."
- Criterion E1 (exclude): not_met — type 'cohort' not in ['editorial']
- Criterion E2 (exclude): not_met — keywords_any none of ['recipe', 'cooking', 'culinary'] present
- Criterion E3 (exclude): not_met — year 2025 > year_max 2019
- Facet intervention: retrieval augmentation: hit (coverage 1.0) — retrieval-augmented [title+abstract] "We benchmark retrieval-augmented generation on three biomedical question answering datasets with a held-out test set of 2,000 questions."
- Facet domain: biomedical: hit (coverage 1.0) — biomedical [title+abstract] "We benchmark retrieval-augmented generation on three biomedical question answering datasets with a held-out test set of 2,000 questions."
- Facet outcome: factual accuracy: hit (coverage 0.75) — accuracy [abstract] "Accuracy gains over the base model ranged from 5 to 10 points."
- Facet task: question answering: hit (coverage 0.85) — question answering [abstract] "We benchmark retrieval-augmented generation on three biomedical question answering datasets with a held-out test set of 2,000 questions."
- Breakdown (weighted): {'relevance': 0.4082, 'evidence_type': 0.175, 'recency': 0.0875, 'method_quality': 0.1}
- Merged versions: ['R04']

### R06 — exclude PROVISIONAL (rule_conflict) / tier pending_review / grade indirect (relevance 0.2857, composite 0.2661)
- Title: Retrieval-augmented generation: a recipe for better cooking answers
- Type: other (provided, evidence: other)
- Deciding factor: PROVISIONAL exclude (confidence 0.55): rule conflict: include ['I1'] and exclude ['E2'] both matched; needs stage-2 / human adjudication Confirming evidence needed: read the abstract/full text to settle whether the exclusion keyword reflects the actual study population/design or an incidental mention.
- Primary exclusion reason: soft_exclusion:E2
- Stage 2: no full text available; provisional decision issued
- Criterion I1 (include): met — retrieval-augmented [abstract] "We apply retrieval-augmented generation to recipe recommendation, grounding cooking answers in a recipe corpus."
- Criterion I2 (include): not_met — keywords_any none of ['biomedical', 'medical', 'clinical'] present
- Criterion E1 (exclude): not_met — type 'other' not in ['editorial']
- Criterion E2 (exclude): met — recipe [abstract] "We apply retrieval-augmented generation to recipe recommendation, grounding cooking answers in a recipe corpus."
- Criterion E3 (exclude): not_met — year 2025 > year_max 2019
- Facet intervention: retrieval augmentation: hit (coverage 1.0) — retrieval-augmented [title+abstract] "We apply retrieval-augmented generation to recipe recommendation, grounding cooking answers in a recipe corpus."
- Facet domain: biomedical: missed (coverage 0.0) — no evidence
- Facet outcome: factual accuracy: missed (coverage 0.0) — no evidence
- Facet task: question answering: missed (coverage 0.0) — no evidence
- Breakdown (weighted): {'relevance': 0.1286, 'evidence_type': 0.05, 'recency': 0.0875, 'method_quality': 0.0}
- Review priority: medium
- Evidence for include: [{'rule': 'I1', 'evidence': {'keyword': 'retrieval-augmented', 'field': 'abstract', 'quote': 'We apply retrieval-augmented generation to recipe recommendation, grounding cooking answers in a recipe corpus.'}}, {'facet': 'intervention: retrieval augmentation', 'evidence': {'keyword': 'retrieval-augmented', 'field': 'title+abstract', 'value': 1.0, 'quote': 'We apply retrieval-augmented generation to recipe recommendation, grounding cooking answers in a recipe corpus.'}}]
- Evidence for exclude: [{'rule': 'E2', 'evidence': {'keyword': 'recipe', 'field': 'abstract', 'quote': 'We apply retrieval-augmented generation to recipe recommendation, grounding cooking answers in a recipe corpus.'}}, {'facet': 'domain: biomedical', 'evidence': 'core facet not evidenced in title/abstract'}, {'facet': 'outcome: factual accuracy', 'evidence': 'core facet not evidenced in title/abstract'}]

### R07 — exclude PROVISIONAL (facet_gap) / tier pending_review / grade indirect (relevance 0.7143, composite 0.5589)
- Title: Factual accuracy of large language models in clinical question answering without retrieval
- Type: cohort (provided, evidence: cohort)
- Deciding factor: PROVISIONAL exclude (confidence 0.6): relevance 0.7143 near/above threshold 0.3 but core facet(s) missed: ['intervention: retrieval augmentation'] — keyword match without the study population/intervention matching Confirming evidence needed: re-read the abstract/full text: does the study population or intervention actually match under a synonym the facet keywords missed? If yes, adjudicate include with the quote.
- Primary exclusion reason: facet_gap
- Stage 2: no full text available; provisional decision issued
- Criterion I1 (include): not_met — keywords_any none of ['retrieval-augmented', 'retrieval augmentation', 'hybrid retrieval'] present
- Criterion I2 (include): met — clinical [abstract] "We measured factual accuracy of parametric large language models on clinical questions."
- Criterion E1 (exclude): not_met — type 'cohort' not in ['editorial']
- Criterion E2 (exclude): not_met — keywords_any none of ['recipe', 'cooking', 'culinary'] present
- Criterion E3 (exclude): not_met — year 2023 > year_max 2019
- Facet intervention: retrieval augmentation: missed (coverage 0.0) — no evidence
- Facet domain: biomedical: hit (coverage 1.0) — clinical [title+abstract] "We measured factual accuracy of parametric large language models on clinical questions."
- Facet outcome: factual accuracy: hit (coverage 1.0) — factual accuracy [title+abstract] "We measured factual accuracy of parametric large language models on clinical questions."
- Facet task: question answering: hit (coverage 1.0) — question answering [title] "Factual accuracy of large language models in clinical question answering without retrieval"
- Breakdown (weighted): {'relevance': 0.3214, 'evidence_type': 0.175, 'recency': 0.0625, 'method_quality': 0.0}
- Review priority: low
- Evidence for include: [{'rule': 'I2', 'evidence': {'keyword': 'clinical', 'field': 'abstract', 'quote': 'We measured factual accuracy of parametric large language models on clinical questions.'}}, {'facet': 'domain: biomedical', 'evidence': {'keyword': 'clinical', 'field': 'title+abstract', 'value': 1.0, 'quote': 'We measured factual accuracy of parametric large language models on clinical questions.'}}, {'facet': 'outcome: factual accuracy', 'evidence': {'keyword': 'factual accuracy', 'field': 'title+abstract', 'value': 1.0, 'quote': 'We measured factual accuracy of parametric large language models on clinical questions.'}}, {'facet': 'task: question answering', 'evidence': {'keyword': 'question answering', 'field': 'title', 'value': 0.6, 'quote': 'Factual accuracy of large language models in clinical question answering without retrieval'}}]
- Evidence for exclude: [{'facet': 'intervention: retrieval augmentation', 'evidence': "core facet explicitly negated in text: ['without retrieval', 'no retrieval']"}]

### R08 — include (stage2_inclusion) / tier supporting / grade direct (relevance 0.9571, composite 0.5932)
- Title: Retrieval-augmented generation in biomedical question answering
- Type: methods (provided, evidence: methods)
- Deciding factor: inclusion rule matched on title only; abstract missing, stage-2 full-text check required
- Stage 2: stage-2 full text raised relevance to 0.9571 (stage-1 0.5); rescored composite 0.5932
- Criterion I1 (include): met — retrieval-augmented [title] "Retrieval-augmented generation in biomedical question answering"
- Criterion I2 (include): met — biomedical [title] "Retrieval-augmented generation in biomedical question answering"
- Criterion E1 (exclude): not_met — type 'methods' not in ['editorial']
- Criterion E2 (exclude): not_met — keywords_any none of ['recipe', 'cooking', 'culinary'] present
- Criterion E3 (exclude): not_met — year 2022 > year_max 2019
- Facet intervention: retrieval augmentation: hit (coverage 1.0) — retrieval-augmented [title+abstract] "Full text describes a retrieval-augmented generation pipeline evaluated on biomedical question answering with 300 questions; factual accuracy rose from 49% to 63%."
- Facet domain: biomedical: hit (coverage 1.0) — biomedical [title+abstract] "Full text describes a retrieval-augmented generation pipeline evaluated on biomedical question answering with 300 questions; factual accuracy rose from 49% to 63%."
- Facet outcome: factual accuracy: hit (coverage 0.85) — factual accuracy [abstract] "Full text describes a retrieval-augmented generation pipeline evaluated on biomedical question answering with 300 questions; factual accuracy rose from 49% to 63%."
- Facet task: question answering: hit (coverage 1.0) — question answering [title+abstract] "Full text describes a retrieval-augmented generation pipeline evaluated on biomedical question answering with 300 questions; factual accuracy rose from 49% to 63%."
- Breakdown (weighted): {'relevance': 0.4307, 'evidence_type': 0.1125, 'recency': 0.05, 'method_quality': 0.0}

### R09 — include (included_relevance) / tier core_evidence / grade direct (relevance 1.0, composite 0.7825)
- Title: Hybrid retrieval strategies for medical LLM systems: accuracy and latency trade-offs
- Type: cohort (provided, evidence: cohort)
- Deciding factor: relevance 1.0 ≥ threshold 0.3 (grade direct), no exclusion matched
- Criterion I1 (include): met — hybrid retrieval [abstract] "We compared dense, sparse and hybrid retrieval for medical question answering with large language models."
- Criterion I2 (include): met — medical [abstract] "We compared dense, sparse and hybrid retrieval for medical question answering with large language models."
- Criterion E1 (exclude): not_met — type 'cohort' not in ['editorial']
- Criterion E2 (exclude): not_met — keywords_any none of ['recipe', 'cooking', 'culinary'] present
- Criterion E3 (exclude): not_met — year 2025 > year_max 2019
- Facet intervention: retrieval augmentation: hit (coverage 1.0) — retrieval [title+abstract] "We compared dense, sparse and hybrid retrieval for medical question answering with large language models."
- Facet domain: biomedical: hit (coverage 1.0) — medical [title+abstract] "We compared dense, sparse and hybrid retrieval for medical question answering with large language models."
- Facet outcome: factual accuracy: hit (coverage 1.0) — factual accuracy [abstract] "Hybrid retrieval gave the best factual accuracy (74%) at moderate latency."
- Facet task: question answering: hit (coverage 1.0) — question answering [abstract] "We compared dense, sparse and hybrid retrieval for medical question answering with large language models."
- Breakdown (weighted): {'relevance': 0.45, 'evidence_type': 0.175, 'recency': 0.0875, 'method_quality': 0.07}

### R10 — exclude (hard_exclusion) / tier excluded / grade indirect (relevance 0.2714, composite 0.2221)
- Title: Editorial: the promise of AI in medicine
- Type: editorial (provided, evidence: editorial)
- Deciding factor: hard exclusion rule(s) matched: ['E1']
- Primary exclusion reason: hard_exclusion:E1
- Criterion I1 (include): met — retrieval-augmented [abstract] "This editorial discusses the promise of artificial intelligence in medicine, including retrieval-augmented generation, and calls for rigorous evaluation."
- Criterion I2 (include): not_met — keywords_any none of ['biomedical', 'medical', 'clinical'] present
- Criterion E1 (exclude): met — None
- Criterion E2 (exclude): not_met — keywords_any none of ['recipe', 'cooking', 'culinary'] present
- Criterion E3 (exclude): not_met — year 2025 > year_max 2019
- Facet intervention: retrieval augmentation: hit (coverage 0.95) — retrieval-augmented [abstract] "This editorial discusses the promise of artificial intelligence in medicine, including retrieval-augmented generation, and calls for rigorous evaluation."
- Facet domain: biomedical: missed (coverage 0.0) — no evidence
- Facet outcome: factual accuracy: missed (coverage 0.0) — no evidence
- Facet task: question answering: missed (coverage 0.0) — no evidence
- Breakdown (weighted): {'relevance': 0.1221, 'evidence_type': 0.0125, 'recency': 0.0875, 'method_quality': 0.0}

### R12 — include (included_relevance) / tier core_evidence / grade direct (relevance 0.9571, composite 0.9257)
- Title: Long-context models versus retrieval for biomedical question answering: a head-to-head comparison
- Type: rct (provided, evidence: rct)
- Deciding factor: relevance 0.9571 ≥ threshold 0.3 (grade direct), no exclusion matched
- Criterion I1 (include): met — retrieval-augmented [abstract] "In a randomized head-to-head comparison on 1,500 biomedical questions, retrieval-augmented generation achieved 76% factual accuracy versus 70% for a long-context model given the same corpus."
- Criterion I2 (include): met — biomedical [abstract] "In a randomized head-to-head comparison on 1,500 biomedical questions, retrieval-augmented generation achieved 76% factual accuracy versus 70% for a long-context model given the same corpus."
- Criterion E1 (exclude): not_met — type 'rct' not in ['editorial']
- Criterion E2 (exclude): not_met — keywords_any none of ['recipe', 'cooking', 'culinary'] present
- Criterion E3 (exclude): not_met — year 2026 > year_max 2019
- Facet intervention: retrieval augmentation: hit (coverage 1.0) — retrieval-augmented [abstract] "In a randomized head-to-head comparison on 1,500 biomedical questions, retrieval-augmented generation achieved 76% factual accuracy versus 70% for a long-context model given the same corpus."
- Facet domain: biomedical: hit (coverage 1.0) — biomedical [title+abstract] "In a randomized head-to-head comparison on 1,500 biomedical questions, retrieval-augmented generation achieved 76% factual accuracy versus 70% for a long-context model given the same corpus."
- Facet outcome: factual accuracy: hit (coverage 0.85) — factual accuracy [abstract] "In a randomized head-to-head comparison on 1,500 biomedical questions, retrieval-augmented generation achieved 76% factual accuracy versus 70% for a long-context model given the same corpus."
- Facet task: question answering: hit (coverage 1.0) — question answering [title] "Long-context models versus retrieval for biomedical question answering: a head-to-head comparison"
- Breakdown (weighted): {'relevance': 0.4307, 'evidence_type': 0.225, 'recency': 0.1, 'method_quality': 0.17}
