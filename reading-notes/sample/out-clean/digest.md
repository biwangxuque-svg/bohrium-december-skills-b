# Notes digest

- Documents: 2 · Notes: 9 · Links: 2
- Annotation coverage: 4/4 (1.0)
- Validation: 0 errors, 2 warnings

## Coverage by document

- paper-a: annotations 2/2, notes 6
- paper-b: annotations 2/2, notes 4

## Section coverage

- paper-a: 2 covered, 1 skipped with reason of 3 sections
- paper-b: 1 covered, 0 skipped with reason of 1 sections

## Paragraph coverage

- paper-a: 2 covered, 1 skipped with reason of 3 paragraphs
- paper-b: 1 covered, 1 skipped with reason of 2 paragraphs

## Concept relations

- catalyst X —promotes→ yield [paper-a §Abstract ¶2] "Under condition C (80 degrees, pH 7), catalyst X increases the yield from 41% to 63% relative to the uncatalyzed baseline."
- catalyst X —inhibits→ yield relative to the empty reactor [paper-b §(front matter) ¶2] "At pH 7 and 80 degrees in flow, catalyst X decreases the yield relative to the empty reactor (38% versus 44%)."

## Numeric conflicts

- catalyst X / yield: ['63%', '38%'] (notes n001, n006)
- mean yield / mean yield: ['63.4%', '41.2%'] (notes n004, n005)

## Open questions by grade

- q001 [needs_lookup]: fouling not quantified - ask about reuse cycles
  - lookup: re-check paper-a Results, last paragraph and the data it cites

## Case questions

- cq001 [answered]: Does catalyst X raise yield in batch reactors, and under what conditions?
  - answer: mean yield is 63.4% (conditions: condition C) [n004, paper-a §Results ¶3]; yield decreases to 38% (conditions: pH 7) [n006, paper-b Results]; catalyst X: sources disagree on yield: 63% vs 38% [n009, paper-a Abstract]
  - citations: n004, n006, n009
- cq002 [answered]: Do batch and flow results agree after residence-time correction?
  - answer: Batch and flow results are therefore not directly comparable without a residence-time correction [n008, paper-b §(front matter) ¶2]; fouling not quantified - ask about reuse cycles [n002, paper-a Results, last paragraph]; mean yield is 63.4% (conditions: condition C) [n004, paper-a §Results ¶3]
  - citations: n008, n002, n004
- cq003 [unanswerable]: What is the catalyst deactivation rate constant?
  - reason: no consolidated note matches this question; the provided material does not contain the answer

## Contradiction candidates

- n001 × n006 (shared: catalyst X) — linked

## Unverified / disputed notes

- (none)

## Test searches

- [case_question] 'Does catalyst X raise yield in batch reactors, and under what conditions?': 4 hits
  - n004 (score 0.7143)
  - n006 (score 0.5714)
  - n009 (score 0.4286)
  - n008 (score 0.1429)
  - false-positive suspects: 4
- [case_question] 'Do batch and flow results agree after residence-time correction?': 5 hits
  - n008 (score 0.8571)
  - n002 (score 0.2857)
  - n004 (score 0.2857)
  - n005 (score 0.1429)
  - n006 (score 0.1429)
- [case_question] 'What is the catalyst deactivation rate constant?': 0 hits
  - miss: query terms absent from index vocabulary; nearest: catalyst, catalyst x
  - false-positive suspects: 7
- [all_method_notes] 'method procedure protocol': 1 hits
  - n003 (score 1.0)
- [contradictions] 'contradicts opposite decrease': 0 hits
  - miss: query terms absent from index vocabulary; nearest: decreases
- [open_questions] 'question unknown verify': 1 hits
  - n002 (score 0.3333)
- [entity_lookup] 'catalyst X': 7 hits
  - n001 (score 1.0)
  - n003 (score 1.0)
  - n004 (score 1.0)
  - n005 (score 1.0)
  - n006 (score 1.0)
- [entity_lookup] 'mean yield': 5 hits
  - n004 (score 1.0)
  - n005 (score 1.0)
  - n001 (score 0.5)
  - n006 (score 0.5)
  - n009 (score 0.5)
- [entity_lookup] 'condition C': 3 hits
  - n004 (score 1.0)
  - n006 (score 1.0)
  - n009 (score 1.0)

## Same-input gain evidence

- naive_keyword_link_pairs: 13
- basis_gated_links: 2
- over_connection_avoided: 11
- anchor_quotes_checked: 11
- quotes_failing_verification: 0
- quotes_machine_verified: 11
- duplicate_files_merged: 1
- annotations_total: 4
- anchor_corrections_applied: 0
- notes_machine_drafted: 9
- notes_with_derived_statements: 7
- notes_total: 9
- concept_relations_extracted: 2
- numeric_conflicts_found: 2
- retrieval_comparison: [{'qid': 'cq001', 'baseline_documents_matching': 1, 'skill_note_hits': 4, 'skill_false_positive_suspects': 4, 'skill_hits_carry_anchors': True}, {'qid': 'cq002', 'baseline_documents_matching': 1, 'skill_note_hits': 5, 'skill_false_positive_suspects': 0, 'skill_hits_carry_anchors': True}, {'qid': 'cq003', 'baseline_documents_matching': 0, 'skill_note_hits': 0, 'skill_false_positive_suspects': 7, 'skill_hits_carry_anchors': True}]
- note: same-input baseline: keyword-overlap linking and unverified quote copying computed on this run's own notes; gated linking and quote verification are the skill's mechanisms; retrieval_comparison contrasts raw full-text token grep with the anchored note index on the same questions

## Warnings

- [metadata_incomplete] paper-b: metadata fields missing: year, doi
- [note_body_bare_quote] n007: body restates the anchor quote without a derived statement; add structured slots or a reusable point
