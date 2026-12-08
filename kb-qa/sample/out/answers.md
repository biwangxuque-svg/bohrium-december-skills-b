# Knowledge-base answers

Corpus coverage: 5 of 6 files indexed, 14 chunks. Duplicate groups (exact): 1; version chains: 1; version conflicts: 0.

## Q1 — What sample size does the current protocol specify?

- Verdict: **answered**
- Confidence: **medium**
- Uncertainty: none
- Search: `What sample size does the current protocol specify` → evidence_found; searched 3 docs, hits in ['protocol_v2.md', 'results_memo.md']; excluded: protocol_v1.md (superseded_version), protocol_v2_copy.md (duplicate_of:protocol_v2.md), scanned_report.pdf (not_indexed:no_text_layer)
  - Expansion terms: ['samples', 'assay', '150', '30', '48', '50']

- [stated] The current protocol specifies a planned sample size of 150 samples, with 50 samples per site. (check: supported)
  - `protocol_v2.md#p002` v2 — "planned sample size is 150 samples, with 50 samples per site"

## Q2 — How many samples were actually processed, and how does that compare with the planned sample size?

- Verdict: **answered**
- Confidence: **high**
- Uncertainty: none
- Search: `How many samples were actually processed planned sample size` → evidence_found; searched 3 docs, hits in ['protocol_v2.md', 'results_memo.md']; excluded: protocol_v1.md (superseded_version), protocol_v2_copy.md (duplicate_of:protocol_v2.md), scanned_report.pdf (not_indexed:no_text_layer)
  - Expansion terms: ['activity', 'assay', 'collected', 'field', 'site', 'sites']

- [stated] 148 samples were collected and processed; two samples from site B were lost in transit. (check: supported)
  - `results_memo.md#p001` — "148 samples were collected and processed"
- [synthesized] The processed count 148 is 2 below the planned 150 samples in the current protocol. (check: supported)
  - `results_memo.md#p001` — "148 samples were collected and processed"
  - `protocol_v2.md#p002` v2 — "planned sample size is 150 samples"

## Q3 — What was the p-value for the site comparison?

- Verdict: **not_in_kb**
- Confidence: **none**
- Uncertainty: retrieval
- Search: `p-value site comparison statistical significance` → evidence_found; searched 3 docs, hits in ['protocol_v2.md', 'results_memo.md']; excluded: protocol_v1.md (superseded_version), protocol_v2_copy.md (duplicate_of:protocol_v2.md), scanned_report.pdf (not_indexed:no_text_layer)
  - Expansion terms: ['samples', 'activity', '0.05', '1.8', '148', 'across']

- [stated] Final statistical testing is pending the completed dataset, so no p-values are available yet. (check: supported)
  - `results_memo.md#p003` — "no p-values are available yet"
- Gap: No p-value is recorded. The memo states final statistical testing is pending and no p-values are available yet; the completed analysis results would settle it. Coverage note: scanned_report.pdf has no text layer and could not be searched.

## Q4 — At what temperature was incubation performed?

- Verdict: **conflicting_evidence**
- Confidence: **low**
- Uncertainty: conflict
- Search: `incubation temperature performed degrees Celsius` → evidence_found; searched 3 docs, hits in ['protocol_v2.md', 'results_memo.md']; excluded: protocol_v1.md (superseded_version), protocol_v2_copy.md (duplicate_of:protocol_v2.md), scanned_report.pdf (not_indexed:no_text_layer)
  - Expansion terms: ['samples', 'assay', 'sample', 'size', '150', '28']

- [stated] The current protocol specifies incubation at 30 degrees Celsius for 48 hours. (check: supported)
  - `protocol_v2.md#p002` v2 — "incubated at 30 degrees Celsius"
- [stated] Incubation was performed at 28 degrees Celsius because the incubator thermostat faulted during the first run. (check: supported)
  - `results_memo.md#p002` — "Incubation was performed at 28 degrees Celsius"
- Adjudication: Planned 30 degrees Celsius (protocol v2) vs performed 28 degrees Celsius (results memo, thermostat fault, affected batch repeated). Presented as planned-vs-actual; the memo itself supplies the warrant, so the performed value is 28 and the specified value is 30.

## Unanchored claims (must be empty for a complete run)

- none

## Conflict candidates in the corpus

- `degrees celsius`: values ['25', '28', '30'] across ['protocol_v1.md', 'protocol_v2.md', 'results_memo.md']
- `samples`: values ['120', '148', '150'] across ['protocol_v1.md', 'protocol_v2.md', 'results_memo.md']
- `samples per site`: values ['40', '50'] across ['protocol_v1.md', 'protocol_v2.md']
