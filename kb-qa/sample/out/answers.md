# Knowledge-base answers

Corpus coverage: 5 of 6 files indexed, 14 chunks. Duplicate groups (exact): 1; version chains: 1; version conflicts: 0.

## Q1 — What sample size does the current protocol specify?

- Verdict: **answered**
- Confidence: **medium**
- Uncertainty: none
- Search: `What sample size does the current protocol specify?` → evidence_found; searched 3 docs, hits in ['corpus_protocol_v2.md', 'corpus_results_memo.md']; excluded: corpus_protocol_v1.md (superseded_version), corpus_protocol_v2_copy.md (duplicate_of:corpus_protocol_v2.md), corpus_scanned_report.pdf (not_indexed:no_text_layer)

- [stated] The planned sample size is 150 samples, with 50 samples per site. (check: supported)
  - `corpus_protocol_v2.md#p002` v2 — "The planned sample size is 150 samples, with 50 samples per site."

## Q2 — How many samples were actually processed, and how does that compare with the planned sample size?

- Verdict: **answered**
- Confidence: **high**
- Uncertainty: none
- Search: `How many samples were actually processed, and how does that compare with the planned sample size?` → evidence_found; searched 3 docs, hits in ['corpus_protocol_v2.md', 'corpus_results_memo.md']; excluded: corpus_protocol_v1.md (superseded_version), corpus_protocol_v2_copy.md (duplicate_of:corpus_protocol_v2.md), corpus_scanned_report.pdf (not_indexed:no_text_layer)

- [stated] Of the planned samples, 148 samples were collected and processed; two samples from site B were lost in transit and could not be replaced. (check: supported)
  - `corpus_results_memo.md#p001` — "Of the planned samples, 148 samples were collected and processed; two samples from site B were lost in transit and could not be replaced."
- [stated] The planned sample size is 150 samples, with 50 samples per site. (check: supported)
  - `corpus_protocol_v2.md#p002` v2 — "The planned sample size is 150 samples, with 50 samples per site."
- [synthesized] 148 samples (planned) and 150 samples (planned) differ by 2 samples. (check: supported)
  - `corpus_results_memo.md#p001` — "Of the planned samples, 148 samples were collected and processed; two samples from site B were lost in transit and could not be replaced."
  - `corpus_protocol_v2.md#p002` v2 — "The planned sample size is 150 samples, with 50 samples per site."

## Q3 — What was the p-value for the site comparison?

- Verdict: **not_in_kb**
- Confidence: **none**
- Uncertainty: retrieval
- Search: `What was the p-value for the site comparison?` → evidence_found; searched 3 docs, hits in ['corpus_protocol_v2.md', 'corpus_results_memo.md']; excluded: corpus_protocol_v1.md (superseded_version), corpus_protocol_v2_copy.md (duplicate_of:corpus_protocol_v2.md), corpus_scanned_report.pdf (not_indexed:no_text_layer)

- [stated] Final statistical testing is pending the completed dataset, so no p-values are available yet. (check: supported)
  - `corpus_results_memo.md#p003` — "Final statistical testing is pending the completed dataset, so no p-values are available yet."
- [stated] Of the planned samples, 148 samples were collected and processed; two samples from site B were lost in transit and could not be replaced. (check: supported)
  - `corpus_results_memo.md#p001` — "Of the planned samples, 148 samples were collected and processed; two samples from site B were lost in transit and could not be replaced."
- Gap: The knowledge base records that this is not yet available (see cited passage). Missing: comparison; the completed analysis or a document reporting it would settle the question. Coverage note: unreadable files could not be searched: corpus_scanned_report.pdf.
- Nearest evidence (does not settle the question):
  - `corpus_protocol_v2.md#p003` (coverage 1.0): "Enzyme activity will be compared across sites using one-way ANOVA at a significance level of 0.05."
  - `corpus_protocol_v2.md#p001` (coverage 0.667): "This study measures enzyme activity in soil samples collected from three field sites, to compare activity levels across sites with different land-use histories."

## Q4 — At what temperature was incubation performed?

- Verdict: **conflicting_evidence**
- Confidence: **low**
- Uncertainty: conflict
- Search: `At what temperature was incubation performed?` → evidence_found; searched 3 docs, hits in ['corpus_protocol_v2.md', 'corpus_results_memo.md']; excluded: corpus_protocol_v1.md (superseded_version), corpus_protocol_v2_copy.md (duplicate_of:corpus_protocol_v2.md), corpus_scanned_report.pdf (not_indexed:no_text_layer)

- [stated] Incubation was performed at 28 degrees Celsius because the incubator thermostat faulted during the first run. (check: supported)
  - `corpus_results_memo.md#p002` — "Incubation was performed at 28 degrees Celsius because the incubator thermostat faulted during the first run."
- [stated] Samples are incubated at 30 degrees Celsius for 48 hours before assay. (check: supported)
  - `corpus_protocol_v2.md#p002` v2 — "Samples are incubated at 30 degrees Celsius for 48 hours before assay."
- Adjudication: Sources disagree: corpus_results_memo.md states 28 degrees celsius (actual stage); corpus_protocol_v2.md states 30 degrees celsius. Both sides are cited; confirm in review whether the corpus itself settles which value governs (e.g. a correction or supersession note).
- Gap: Quantity 'degrees celsius' carries conflicting values ['28', '30'] across sources. Superseded versions state 25 (history, not a live side). Coverage note: unreadable files could not be searched: corpus_scanned_report.pdf.

## Question coverage reconciliation

Questions total: 4; by verdict: {'answered': 2, 'not_in_kb': 1, 'conflicting_evidence': 1}. Every question below has exactly one disposition; counts conserve.

- Q1: answered (confidence medium, 1 claim(s))
- Q2: answered (confidence high, 3 claim(s))
- Q3: not_in_kb (confidence none, 2 claim(s))
- Q4: conflicting_evidence (confidence low, 2 claim(s))

## Unanchored claims (must be empty for a complete run)

- none

## Conflict candidates in the corpus

- `degrees celsius`: values ['25', '28', '30'] across ['corpus_protocol_v1.md', 'corpus_protocol_v2.md', 'corpus_results_memo.md']
- `samples`: values ['120', '148', '150'] across ['corpus_protocol_v1.md', 'corpus_protocol_v2.md', 'corpus_results_memo.md']
- `samples per site`: values ['40', '50'] across ['corpus_protocol_v1.md', 'corpus_protocol_v2.md']
