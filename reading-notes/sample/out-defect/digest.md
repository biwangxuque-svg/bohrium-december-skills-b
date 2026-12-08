# Notes digest

- Documents: 3 · Notes: 10 · Links: 4
- Annotation coverage: 3/4 (0.75)
- Validation: 12 errors, 7 warnings

## Coverage by document

- batch-study: annotations 0/0, notes 0
- paper-a: annotations 2/2, notes 6
- paper-b: annotations 1/2, notes 3
  - skipped a004: (no reason — defect)

## Open questions by grade

- q001 [needs_lookup]: How many reuse cycles does catalyst X survive before fouling reduces yield?
  - lookup: run reuse-cycle experiment or find cycling data in follow-up literature
- q002 [None]: After residence-time correction, do batch and flow yields agree?

## Case questions

- cq001 [answered]: Does catalyst X raise yield in batch reactors, and under what conditions?
  - answer: Yes: under condition C (80 degrees, pH 7) yield rises from 41% to 63% versus the uncatalyzed baseline (five replicates 63.1% sd 1.8 vs 41.2% sd 2.4); the effect disappears above pH 9.
  - citations: n001
- cq002 [partial]: Do batch and flow results agree after residence-time correction?
  - answer: Not yet determinable: flow yield is lower (38% vs 44%) and the flow paper attributes this to residence-time distribution, but no corrected comparison is reported.
  - citations: n002, n008
  - reason: residence-time correction framed by n008 but not computed in either source
- cq003 [unanswerable]: What is the catalyst deactivation rate constant?
  - reason: neither source reports deactivation kinetics; fouling is noted but not quantified

## Contradiction candidates

- n001 × n002 (shared: catalysis, catalyst X, yield) — linked
- n002 × n007 (shared: catalysis, catalyst X) — UNLINKED

## Unverified / disputed notes

- n003: unverified — Possible fouling after 30 min, not quantified
- n004: unverified — Scale-up recommendation (PLANTED DEFECT: no anchor)

## Test searches

- [case_question] 'Does catalyst X raise yield in batch reactors, and under what conditions?': 6 hits
  - n001 (score 0.8571)
  - n008 (score 0.8571)
  - n007 (score 0.7143)
  - n010 (score 0.7143)
  - n002 (score 0.5714)
  - false-positive suspects: 4
- [case_question] 'Do batch and flow results agree after residence-time correction?': 7 hits
  - n008 (score 0.8571)
  - n007 (score 0.7143)
  - n002 (score 0.5714)
  - n009 (score 0.2857)
  - n001 (score 0.1429)
- [case_question] 'What is the catalyst deactivation rate constant?': 0 hits
  - miss: query terms absent from index vocabulary; nearest: catalysis, catalyst, catalyst x
  - false-positive suspects: 10
- [all_method_notes] 'method procedure protocol': 0 hits
  - miss: query terms absent from index vocabulary; nearest: 
- [contradictions] 'contradicts opposite decrease': 2 hits
  - n002 (score 0.3333)
  - n007 (score 0.3333)
- [open_questions] 'question unknown verify': 1 hits
  - n003 (score 0.3333)
- [concept_lookup] 'Concept: residence-time distribution': 4 hits
  - n009 (score 1.0)
  - n002 (score 0.6667)
  - n007 (score 0.6667)
  - n008 (score 0.6667)
- [entity_lookup] 'catalyst X': 10 hits
  - n001 (score 1.0)
  - n002 (score 1.0)
  - n003 (score 1.0)
  - n004 (score 1.0)
  - n005 (score 1.0)
- [entity_lookup] 'residence-time distribution': 4 hits
  - n002 (score 1.0)
  - n007 (score 1.0)
  - n008 (score 1.0)
  - n009 (score 1.0)

## Same-input gain evidence

- naive_keyword_link_pairs: 37
- basis_gated_links: 4
- over_connection_avoided: 33
- anchor_quotes_checked: 10
- quotes_failing_verification: 1
- quotes_machine_verified: 9
- duplicate_files_merged: 0
- annotations_total: 4
- anchor_corrections_applied: 0
- notes_machine_drafted: 0
- notes_with_derived_statements: 0
- notes_total: 10
- concept_relations_extracted: 0
- numeric_conflicts_found: 0
- retrieval_comparison: [{'qid': 'cq001', 'baseline_documents_matching': 1, 'skill_note_hits': 6, 'skill_false_positive_suspects': 4, 'skill_hits_carry_anchors': True}, {'qid': 'cq002', 'baseline_documents_matching': 1, 'skill_note_hits': 7, 'skill_false_positive_suspects': 0, 'skill_hits_carry_anchors': True}, {'qid': 'cq003', 'baseline_documents_matching': 0, 'skill_note_hits': 0, 'skill_false_positive_suspects': 10, 'skill_hits_carry_anchors': True}]
- note: same-input baseline: keyword-overlap linking and unverified quote copying computed on this run's own notes; gated linking and quote verification are the skill's mechanisms; retrieval_comparison contrasts raw full-text token grep with the anchored note index on the same questions

## Errors

- [alias_unreconciled] paper-a: documents ['batch-study', 'paper-a'] share a normalized title; declare aliases/version_group or merge
- [alias_unreconciled] batch-study: documents ['batch-study', 'paper-a'] share a normalized title; declare aliases/version_group or merge
- [missing_field] n004: required field 'anchors' missing/empty
- [unanchored] n004: note has no anchor
- [method_without_card] n005: method note must carry a method card (steps/applicability/limitations)
- [dangling_link] n005: link target 'n999' does not exist
- [quote_not_found] n006: quote not found in source text of paper-a: 'catalyst X doubles the yield to 82%'
- [unknown_tag] n007: tag 'kinetics' not in tag_registry
- [concept_card_incomplete] n009: concept card applications missing/empty
- [synthesis_single_source] n010: synthesis note needs anchors from >=2 documents
- [question_ungraded] q002: question must declare grade (self_answerable/needs_lookup/open)
- [uncovered_annotation] a004: annotation has no note and no skip reason

## Warnings

- [metadata_incomplete] paper-b: metadata fields missing: year, doi
- [metadata_incomplete] batch-study: metadata fields missing: authors, year, doi
- [atomicity_length] n007: body is 826 chars (> 600)
- [atomicity_multi_claim] n007: body has 7 sentences
- [duplicate_anchor] n009: same quote+document as n008
- [document_without_notes] batch-study: document has no notes and no skip reason
- [contradiction_candidate] n002: possible contradiction with n007 (shared: catalysis, catalyst X)
