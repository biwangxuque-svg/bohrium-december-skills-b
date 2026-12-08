# Tracking report — window (2026-12-01, 2026-12-08]

Question: New methods and evaluations for retrieval-augmented generation in biomedical question answering

Run ID: `efa97dcefbfdcf77` · baseline 4 records · window batch 8 records → 7 canonical items (1 duplicates absorbed) · counts reconcile: True

## Change summary

- genuinely_new: 2
- version_update: 1
- retraction_correction: 1
- late_indexed: 1
- previously_seen: 1
- out_of_window: 1

## Items

### [version_update] U1 — Adaptive Retrieval for Clinical Question Answering with Small Language Models
- Why: newer version of baseline B1 (arxiv exact); chain linked, not a new discovery
- Relevance: **high** — matched blocks [method: retrieval-augmented; domain: clinical; evaluation: evaluation, dataset]
- Alert: digest (key `10.1000/clin.2026.88|version_update|2026-12-08`)
- Version chain: [{"id": "U1", "type": "article", "doi": "10.1000/clin.2026.88", "arxiv_id": "2511.01001"}, {"id": "B1", "type": "preprint", "doi": null, "arxiv_id": "2511.01001", "in_baseline": true}]
### [genuinely_new] U2 — Hybrid Sparse-Dense Retrieval-Augmented Generation for Biomedical Question Answering: A Multi-Site Evaluation
- Why: no baseline match by DOI/arXiv/title keys; indexed inside window; absorbed 1 duplicate export(s): U3
- Relevance: **high** — matched blocks [method: retrieval-augmented, dense retrieval; domain: biomedical, medical; evaluation: benchmark, accuracy, evaluation, dataset]
- Alert: immediate (key `10.1000/bioqa.2026.201|genuinely_new|2026-12-08`)
- Version chain: [{"id": "U2", "type": "article", "doi": "10.1000/bioqa.2026.201", "arxiv_id": null}, {"id": "U3", "type": "article", "doi": "10.1000/bioqa.2026.201", "arxiv_id": null}]
### [previously_seen] U4 — Dense Retrieval Baselines for Biomedical Search
- Why: matches baseline B2 (doi exact), same version level
- Alert: suppressed
- Version chain: [{"id": "U4", "type": "article", "doi": "10.1000/bio.2025.114", "arxiv_id": null}, {"id": "B2", "type": "article", "doi": "10.1000/bio.2025.114", "arxiv_id": null, "in_baseline": true}]
### [late_indexed] U5 — Clinical RAG with Citation Verification
- Why: published 2026-11-20 before window but indexed 2026-12-05 inside it — database-lag backfill
- Relevance: **high** — matched blocks [method: retrieval-augmented, rag; domain: clinical; evaluation: accuracy]
- Alert: immediate (key `10.1000/clinrag.2026.55|late_indexed|2026-12-08`)
### [retraction_correction] U6 — Retraction: Graph Retrieval for Drug Interaction Questions
- Why: retraction record touching baseline B4 (doi exact)
- Relevance: **noise** — no facet block matched; missing blocks: method, domain, evaluation
- Alert: immediate (key `10.1000/drug.2026.31|retraction_correction|2026-12-08`)
- Version chain: [{"id": "U6", "type": "retraction", "doi": "10.1000/drug.2026.31", "arxiv_id": null}, {"id": "B4", "type": "article", "doi": "10.1000/drug.2026.31", "arxiv_id": null, "in_baseline": true}]
### [out_of_window] U7 — Retrieval-Augmented Triage Notes Summarization
- Why: indexed 2026-11-15 outside (2026-12-01, 2026-12-08]
- Alert: suppressed
### [genuinely_new] U8 — Perovskite Solar Cell Stability Under Humid Conditions
- Why: no baseline match by DOI/arXiv/title keys; indexed inside window
- Relevance: **noise** — no facet block matched; missing blocks: method, domain, evaluation
- Alert: suppressed

## Watermark decision

Advance: True → 2026-12-08 (all sources in spec succeeded)
