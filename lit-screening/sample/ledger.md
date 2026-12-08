# Screening ledger

**Question:** Does retrieval-augmented generation improve the factual accuracy of LLM answers to biomedical questions, compared with parametric (non-retrieval) LLMs?

Weights: {'evidence_type': 0.25, 'method_quality': 0.2, 'recency': 0.1, 'relevance': 0.45}  |  Include threshold: 0.35

## Flow counts (PRISMA-style)

- identified: 12
- duplicates_removed: 3
- after_dedup: 9
- screened_title_abstract: 9
- excluded: 1
- borderline_escalated: 1
- included: 7
- exclusion_reasons_tally: {'E1': 1}

## Ranking (included)

| Rank | ID | Score | Title |
|---|---|---|---|
| 1 | R12 | 0.8593 | Long-context models versus retrieval for biomedical question answering: a head-to-head comparison |
| 2 | R01 | 0.8168 | Retrieval-augmented generation improves factual accuracy in biomedical question answering: a randomized evaluation |
| 3 | R03 | 0.7293 | Does retrieval augmentation help large language models answer medical questions? A systematic review and meta-analysis |
| 4 | R05 | 0.6625 | Retrieval-augmented generation for biomedical QA: a benchmark study |
| 5 | R09 | 0.611 | Hybrid retrieval strategies for medical LLM systems: accuracy and latency trade-offs |
| 6 | R07 | 0.4732 | Factual accuracy of large language models in clinical question answering without retrieval |
| 7 | R08 | 0.3661 | Retrieval-augmented generation in biomedical question answering |

## Per-record decisions

### R01 — include / tier core_evidence (score 0.8168)
- Title: Retrieval-augmented generation improves factual accuracy in biomedical question answering: a randomized evaluation
- Deciding factor: score 0.8168 ≥ threshold 0.35, no exclusion matched
- Rules: include ['I1', 'I2'] / exclude []
- Breakdown: {'relevance': 0.3643, 'evidence_type': 0.225, 'recency': 0.0875, 'method_quality': 0.14}
- Merged versions: ['R02', 'R11']

### R05 — include / tier supporting (score 0.6625)
- Title: Retrieval-augmented generation for biomedical QA: a benchmark study
- Deciding factor: score 0.6625 ≥ threshold 0.35, no exclusion matched
- Rules: include ['I1', 'I2'] / exclude []
- Breakdown: {'relevance': 0.3, 'evidence_type': 0.175, 'recency': 0.0875, 'method_quality': 0.1}
- Merged versions: ['R04']

### R03 — include / tier core_evidence (score 0.7293)
- Title: Does retrieval augmentation help large language models answer medical questions? A systematic review and meta-analysis
- Deciding factor: score 0.7293 ≥ threshold 0.35, no exclusion matched
- Rules: include ['I1', 'I2'] / exclude []
- Breakdown: {'relevance': 0.3643, 'evidence_type': 0.25, 'recency': 0.075, 'method_quality': 0.04}

### R06 — borderline / tier pending_review (score 0.309)
- Title: Retrieval-augmented generation: a recipe for better cooking answers
- Deciding factor: rule conflict: include ['I1', 'I2'] and exclude ['E2'] both matched; needs stage-2 / human adjudication
- Stage 2: escalated: no full text available to resolve
- Rules: include ['I1', 'I2'] / exclude ['E2']
- Breakdown: {'relevance': 0.1715, 'evidence_type': 0.05, 'recency': 0.0875, 'method_quality': 0.0}

### R07 — include / tier supporting (score 0.4732)
- Title: Factual accuracy of large language models in clinical question answering without retrieval
- Deciding factor: score 0.4732 ≥ threshold 0.35, no exclusion matched
- Rules: include ['I2'] / exclude []
- Breakdown: {'relevance': 0.2357, 'evidence_type': 0.175, 'recency': 0.0625, 'method_quality': 0.0}

### R08 — include / tier supporting (score 0.3661)
- Title: Retrieval-augmented generation in biomedical question answering
- Deciding factor: inclusion rule matched on title only; abstract missing, stage-2 full-text check required
- Stage 2: stage-2 full text confirmed inclusion ['I1', 'I2']
- Rules: include ['I1', 'I2'] / exclude []
- Breakdown: {'relevance': 0.2036, 'evidence_type': 0.1125, 'recency': 0.05, 'method_quality': 0.0}

### R09 — include / tier supporting (score 0.611)
- Title: Hybrid retrieval strategies for medical LLM systems: accuracy and latency trade-offs
- Deciding factor: score 0.611 ≥ threshold 0.35, no exclusion matched
- Rules: include ['I1', 'I2'] / exclude []
- Breakdown: {'relevance': 0.2786, 'evidence_type': 0.175, 'recency': 0.0875, 'method_quality': 0.07}

### R10 — exclude / tier excluded (score 0.1857)
- Title: Editorial: the promise of AI in medicine
- Deciding factor: hard exclusion rule(s) matched: ['E1']
- Rules: include ['I1'] / exclude ['E1']
- Breakdown: {'relevance': 0.0857, 'evidence_type': 0.0125, 'recency': 0.0875, 'method_quality': 0.0}

### R12 — include / tier core_evidence (score 0.8593)
- Title: Long-context models versus retrieval for biomedical question answering: a head-to-head comparison
- Deciding factor: score 0.8593 ≥ threshold 0.35, no exclusion matched
- Rules: include ['I1', 'I2'] / exclude []
- Breakdown: {'relevance': 0.3643, 'evidence_type': 0.225, 'recency': 0.1, 'method_quality': 0.17}
