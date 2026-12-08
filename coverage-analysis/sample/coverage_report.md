# Coverage & omission report — case sample-coverage-001

## Reference set (denominator)
- Version: sample-v1-frozen · Source: Constructed seed set: 18 raw items with planted hits, misses of each cause class, one retracted item and one DOI duplicate.
- Items raw 18 → deduped 17 → eligible denominator 16
- Duplicates removed: [{'id': 'S16', 'duplicate_of': 'S01', 'key': '10.1000/sim.001'}]
- Excluded from denominator: S15 (retracted)
- Coverage is computed against this frozen reference set only. It is NOT coverage of all relevant literature; the reference set's own completeness is a separate, stated limitation.

## Coverage
- Combined seed recall: **7/16 = 0.4375** · omission vs reference: 0.5625
- If all adjudication candidates confirmed: 0.5

| Source | Records | Seed hits | Seed recall | Unique seeds | Unique records | Leave-one-out loss |
|---|---|---|---|---|---|---|
| PubMed | 9 | 4 | 0.25 | 1 ['S03'] | 3 | 0.0625 |
| Embase | 8 | 4 | 0.25 | 2 ['S04', 'S06'] | 3 | 0.125 |
| Scholar | 8 | 3 | 0.1875 | 1 ['S05'] | 3 | 0.0625 |

## Overlap
- PubMed x Embase: record intersection 4, union 13, Jaccard 0.3077, seed intersection 2
- PubMed x Scholar: record intersection 4, union 13, Jaccard 0.3077, seed intersection 2
- Embase x Scholar: record intersection 3, union 13, Jaccard 0.2308, seed intersection 1

## Saturation (marginal yield by source order)
- + PubMed: +4 seeds ['S01', 'S02', 'S03', 'S17'], +9 records → cumulative recall 0.25
- + Embase: +2 seeds ['S04', 'S06'], +4 records → cumulative recall 0.375
- + Scholar: +1 seeds ['S05'], +3 records → cumulative recall 0.4375

## Missed seeds and diagnoses
- **S07** Early simulation training in medical schools — primary cause `M4_date_window`; causes ['M4_date_window']
  - evidence: seed year 2012 outside date_range of all sources [('PubMed', [2015, 2026]), ('Embase', [2015, 2026]), ('Scholar', [2015, 2026])]
- **S08** Simulation training for rural clinicians in China — primary cause `M5_language_limit`; causes ['M5_language_limit']
  - evidence: seed language 'zh' excluded by all source language limits [('PubMed', ['en']), ('Embase', ['en']), ('Scholar', ['en'])]
- **S09** Simulation-based training in county hospitals — primary cause `M6_source_not_indexed`; causes ['M6_source_not_indexed']
  - evidence: seed indexed_in=['CNKI'], none of searched sources ['PubMed', 'Embase', 'Scholar']
- **S10** Digital twin virtual patients for clinical training — primary cause `M1_terminology_gap`; causes ['M1_terminology_gap']
  - evidence: none of seed keywords ['digital twin', 'virtual patient'] appear in any query concept block
- **S11** Curriculum reform in graduate medical education — primary cause `M3_field_restriction`; causes ['M3_field_restriction']
  - evidence: seed matching terms located only in ['fulltext']; sources searched fields ['abstract', 'emtree', 'mesh', 'title']
- **S12** Computer simulation for clinical skills assessment — primary cause `M2_controlled_vocabulary_gap`; causes ['M2_controlled_vocabulary_gap']
  - evidence: seed controlled terms ['Digital Twins'] absent from query controlled terms
- **S13** Simulation training outcomes in pharmacy education — primary cause `M7_identifier_anomaly`; causes ['M7_identifier_anomaly']
  - evidence: near-match candidate C-013x in Scholar (title Jaccard 1.000, tier candidate_title_only) failed hit rules — check DOI/title/author/year variants
- **S14** Simulation training in midwifery programs — primary cause `M10_unclassified_needs_evidence`; causes ['M10_unclassified_needs_evidence']
  - still needed: seed publication year (to test date-window cause)
  - still needed: seed language (to test language-limit cause)
  - still needed: seed indexed_in / journal coverage (to test source-gap cause)
  - still needed: seed title/abstract keywords (to test terminology cause)
  - still needed: where seed's matching terms occur (title/abstract/keywords/fulltext)
- **S18** Simulation case report: training in a rare procedure — primary cause `M8_query_logic`; causes ['M1_terminology_gap', 'M8_query_logic']
  - evidence: seed keywords absent from query blocks: ['case report'] (partial)
  - evidence: seed keywords match query exclusion terms: ['case report']

## Adjudication queue (not counted as hits)
- seed S13 ↔ record C-013x in Scholar (title Jaccard 1.0): title near-identical but author/year rule failed; manual adjudication required

## Capture-recapture (bounds, not counts)
- PubMed x Embase (all records): n1=9, n2=8, m=4, estimated total 17.0 (95% CI [13, 23.8]), estimated unseen 4.0
- PubMed x Scholar (all records): n1=9, n2=8, m=4, estimated total 17.0 (95% CI [13, 23.8]), estimated unseen 4.0
- Embase x Scholar (all records): n1=8, n2=8, m=3, estimated total 19.2 (95% CI [13, 29.1]), estimated unseen 6.2
- Assumptions: Closed population: the universe of retrievable records does not change between the two captures. Independence: being captured by source A does not change the probability of capture by source B. Bibliographic databases usually violate this (shared journal coverage and indexing create positive dependence), which biases the estimate DOWNWARD (total underestimated). Equal catchability: every record has the same capture probability within a source. Records differ (language, journal prestige, indexing lag), so treat the estimate as a rough bound, not a count. Perfect matching: overlaps are identified without error; identifier variants that fail matching inflate the estimate. The estimate concerns records retrievable by this kind of search, not 'all relevant papers in the world'. For the relevant-population version, both lists must first be relevance-filtered by the same criteria.
- Estimates are rough bounds under violated assumptions (positive dependence between databases biases totals downward). Report the range across pairs, never a single precise total. 'seed_hits_only_diagnostic' checks the independence assumption against the known reference population; it does not estimate unknown relevant papers.

## Query diagnostics
- Q1 (PubMed): 9 records, seed recall 0.25; blocks {'intervention': ['simulation', 'virtual replica'], 'outcome': ['training', 'skills'], 'population': ['clinicians', 'students']}
- Q2 (Embase): 8 records, seed recall 0.25; blocks {'intervention': ['simulation'], 'outcome': ['training'], 'population': ['clinicians']}

## Citation chasing yield
- backward: examined 2, recovered missed seeds ['S10']
- forward: examined 2, recovered missed seeds []

## Remediation plan (ranked by known-seed yield)
1. `M4_date_window` — 1 seeds ['S07']: Widen or remove the date limit; if the window is a protocol constraint, report the excluded seeds as out-of-scope by design, not as search failures.
2. `M5_language_limit` — 1 seeds ['S08']: Drop the language limit or add a language-specific supplementary search; report language-excluded seeds separately.
3. `M6_source_not_indexed` — 1 seeds ['S09']: Add a source that indexes these items (check journal coverage lists), or retrieve via citation chasing / publisher site and log it as supplementary retrieval.
4. `M1_terminology_gap` — 1 seeds ['S10']: Add the missed seeds' own synonyms/abbreviations to the concept block that lost them; re-run and count NEW seed hits only.
5. `M3_field_restriction` — 1 seeds ['S11']: Broaden searched fields (add keywords/full text where the database allows) or add a field-specific supplementary query.
6. `M2_controlled_vocabulary_gap` — 1 seeds ['S12']: Add the controlled-vocabulary terms (MeSH/Emtree etc.) carried by missed seeds; check explosion/narrower terms.
7. `M7_identifier_anomaly` — 1 seeds ['S13']: Adjudicate near-match candidates manually; fix identifier variants (DOI typos, title changes, preprint/published pairs) in the reference set and re-match.
8. `M10_unclassified_needs_evidence` — 1 seeds ['S14']: Collect the listed missing evidence first (year, language, indexing, term locations); do not guess a cause.
9. `M8_query_logic` — 1 seeds ['S18']: Review NOT/AND logic: the exclusion or an over-narrow AND block is removing relevant items; test the block by ablation.

**Stopping guidance:** Stop supplementary searching when a full round (new source + revised query + one citation-chasing round) adds zero new reference items AND the residual misses all carry an explained cause (out-of-scope by protocol, not indexed anywhere searched, or identifier-unresolvable). Zero new hits from re-running the same query with cosmetic synonym swaps is NOT evidence that omission fell.

## Limitations
- Recall is relative to the frozen reference set; items relevant to the question but absent from the reference set are invisible to this measurement.
- Approximate matches (title+author+year) can false-positive on distinct papers with similar titles; adjudication queue items are excluded from recall until confirmed.
- Cause classification is evidence-gated: M10 means the input lacked the metadata to diagnose, not that no cause exists.
- Capture-recapture totals assume independence and equal catchability, both typically violated by bibliographic databases; use as bounds only.
