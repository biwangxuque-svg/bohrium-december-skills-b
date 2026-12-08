# Screening ledger

**Question:** Does retrieval-augmented generation improve the factual accuracy of LLM answers to biomedical questions, compared with parametric (non-retrieval) LLMs?

Criteria hash: `684f43663f40cf02` | Weights: {'evidence_type': 0.25, 'method_quality': 0.2, 'recency': 0.1, 'relevance': 0.45} | Threshold: 0.35 | Margin: 0.08

## Flow counts (PRISMA-style, reconciled)

- identified: 12
- unprocessable: 0
- duplicates_removed: 3
- after_dedup: 9
- screened_title_abstract: 9
- included: 7
- excluded: 1
- pending: 1
- exclusion_reasons_by_code: {'hard_exclusion': 1}
- exclusion_reasons_by_rule: {'E1': 1}
- pending_reasons_by_code: {'rule_conflict': 1}
- conservation: {'identified_eq_unprocessable_plus_records': True, 'records_eq_duplicates_plus_after_dedup': True, 'after_dedup_eq_included_plus_excluded_plus_pending': True}

## Ranking (included)

| Rank | ID | Score | Grade | Tier | Title |
|---|---|---|---|---|---|
| 1 | R12 | 0.8593 | direct | core_evidence | Long-context models versus retrieval for biomedical question answering: a head-to-head comparison |
| 2 | R01 | 0.8168 | direct | core_evidence | Retrieval-augmented generation improves factual accuracy in biomedical question answering: a randomized evaluation |
| 3 | R03 | 0.7293 | direct | core_evidence | Does retrieval augmentation help large language models answer medical questions? A systematic review and meta-analysis |
| 4 | R05 | 0.6625 | direct | supporting | Retrieval-augmented generation for biomedical QA: a benchmark study |
| 5 | R09 | 0.611 | direct | supporting | Hybrid retrieval strategies for medical LLM systems: accuracy and latency trade-offs |
| 6 | R08 | 0.5568 | direct | supporting | Retrieval-augmented generation in biomedical question answering |
| 7 | R07 | 0.4732 | indirect | supporting | Factual accuracy of large language models in clinical question answering without retrieval |

## Sensitivity

Unstable under ±0.15 relevance-weight perturbation: ['R08', 'R09']

## Per-record decisions

### R01 — include (included_score) / tier core_evidence / grade direct (score 0.8168)
- Title: Retrieval-augmented generation improves factual accuracy in biomedical question answering: a randomized evaluation
- Deciding factor: score 0.8168 ≥ threshold 0.35, no exclusion matched
- Rules: include ['I1', 'I2'] / exclude []
- Breakdown (weighted): {'relevance': 0.3643, 'evidence_type': 0.225, 'recency': 0.0875, 'method_quality': 0.14}
- Merged versions: ['R02', 'R11']

### R03 — include (included_score) / tier core_evidence / grade direct (score 0.7293)
- Title: Does retrieval augmentation help large language models answer medical questions? A systematic review and meta-analysis
- Deciding factor: score 0.7293 ≥ threshold 0.35, no exclusion matched
- Rules: include ['I1', 'I2'] / exclude []
- Breakdown (weighted): {'relevance': 0.3643, 'evidence_type': 0.25, 'recency': 0.075, 'method_quality': 0.04}

### R05 — include (included_score) / tier supporting / grade direct (score 0.6625)
- Title: Retrieval-augmented generation for biomedical QA: a benchmark study
- Deciding factor: score 0.6625 ≥ threshold 0.35, no exclusion matched
- Rules: include ['I1', 'I2'] / exclude []
- Breakdown (weighted): {'relevance': 0.3, 'evidence_type': 0.175, 'recency': 0.0875, 'method_quality': 0.1}
- Merged versions: ['R04']

### R06 — borderline (rule_conflict) / tier pending_review / grade indirect (score 0.309)
- Title: Retrieval-augmented generation: a recipe for better cooking answers
- Deciding factor: rule conflict: include ['I1', 'I2'] and exclude ['E2'] both matched; needs stage-2 / human adjudication
- Stage 2: escalated: no full text available to resolve
- Rules: include ['I1', 'I2'] / exclude ['E2']
- Breakdown (weighted): {'relevance': 0.1715, 'evidence_type': 0.05, 'recency': 0.0875, 'method_quality': 0.0}

### R07 — include (included_score) / tier supporting / grade indirect (score 0.4732)
- Title: Factual accuracy of large language models in clinical question answering without retrieval
- Deciding factor: score 0.4732 ≥ threshold 0.35, no exclusion matched
- Rules: include ['I2'] / exclude []
- Breakdown (weighted): {'relevance': 0.2357, 'evidence_type': 0.175, 'recency': 0.0625, 'method_quality': 0.0}

### R08 — include (stage2_inclusion) / tier supporting / grade direct (score 0.5568)
- Title: Retrieval-augmented generation in biomedical question answering
- Deciding factor: inclusion rule matched on title only; abstract missing, stage-2 full-text check required
- Stage 2: stage-2 full text confirmed inclusion ['I1', 'I2']; rescored 0.5568 (stage-1 0.3661)
- Rules: include ['I1', 'I2'] / exclude []
- Breakdown (weighted): {'relevance': 0.3643, 'evidence_type': 0.1125, 'recency': 0.05, 'method_quality': 0.03}

### R09 — include (included_score) / tier supporting / grade direct (score 0.611)
- Title: Hybrid retrieval strategies for medical LLM systems: accuracy and latency trade-offs
- Deciding factor: score 0.611 ≥ threshold 0.35, no exclusion matched
- Rules: include ['I1', 'I2'] / exclude []
- Breakdown (weighted): {'relevance': 0.2786, 'evidence_type': 0.175, 'recency': 0.0875, 'method_quality': 0.07}

### R10 — exclude (hard_exclusion) / tier excluded / grade none (score 0.1857)
- Title: Editorial: the promise of AI in medicine
- Deciding factor: hard exclusion rule(s) matched: ['E1']
- Rules: include ['I1'] / exclude ['E1']
- Breakdown (weighted): {'relevance': 0.0857, 'evidence_type': 0.0125, 'recency': 0.0875, 'method_quality': 0.0}

### R12 — include (included_score) / tier core_evidence / grade direct (score 0.8593)
- Title: Long-context models versus retrieval for biomedical question answering: a head-to-head comparison
- Deciding factor: score 0.8593 ≥ threshold 0.35, no exclusion matched
- Rules: include ['I1', 'I2'] / exclude []
- Breakdown (weighted): {'relevance': 0.3643, 'evidence_type': 0.225, 'recency': 0.1, 'method_quality': 0.17}
