# Notes digest

- Documents: 3 · Notes: 10 · Links: 5
- Annotation coverage: 4/4 (1.0)
- Validation: 0 errors, 0 warnings

## Coverage by document

- batch-study: annotations 0/0, notes 0
  - document skip: alias copy of paper-a; its annotations are merged under paper-a
- paper-a: annotations 2/2, notes 7
- paper-b: annotations 2/2, notes 4

## Open questions by grade

- q001 [needs_lookup]: How many reuse cycles does catalyst X survive before fouling reduces yield?
  - lookup: run reuse-cycle experiment or find cycling data in follow-up literature
- q002 [needs_lookup]: After residence-time correction, do batch and flow yields agree?
  - lookup: compute the residence-time correction (n008) and compare corrected yields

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

## Unverified / disputed notes

- n003: unverified — Possible fouling after 30 min, not quantified
- n004: unverified — Scale-up needs reuse-cycle data first

## Test searches

- [case_question] 'Does catalyst X raise yield in batch reactors, and under what conditions?': 6 hits
  - n001 (score 0.8571)
  - n008 (score 0.8571)
  - n010 (score 0.7143)
  - n002 (score 0.5714)
  - n006 (score 0.5714)
  - false-positive suspects: 4
- [case_question] 'Do batch and flow results agree after residence-time correction?': 7 hits
  - n008 (score 0.8571)
  - n002 (score 0.5714)
  - n009 (score 0.5714)
  - n010 (score 0.5714)
  - n001 (score 0.1429)
- [case_question] 'What is the catalyst deactivation rate constant?': 0 hits
  - miss: query terms absent from index vocabulary; nearest: catalysis, catalyst, catalyst x
  - false-positive suspects: 10
- [all_method_notes] 'method procedure protocol': 0 hits
  - miss: query terms absent from index vocabulary; nearest: 
- [contradictions] 'contradicts opposite decrease': 2 hits
  - n002 (score 0.3333)
  - n010 (score 0.3333)
- [open_questions] 'question unknown verify': 1 hits
  - n003 (score 0.3333)
- [concept_lookup] 'Concept: residence-time distribution': 4 hits
  - n009 (score 1.0)
  - n002 (score 0.6667)
  - n008 (score 0.6667)
  - n010 (score 0.3333)
- [entity_lookup] 'catalyst X': 10 hits
  - n001 (score 1.0)
  - n002 (score 1.0)
  - n003 (score 1.0)
  - n004 (score 1.0)
  - n005 (score 1.0)
- [entity_lookup] 'residence-time distribution': 4 hits
  - n002 (score 1.0)
  - n008 (score 1.0)
  - n009 (score 1.0)
  - n010 (score 0.5)

## Same-input gain evidence

- naive_keyword_link_pairs: 37
- basis_gated_links: 5
- over_connection_avoided: 32
- anchor_quotes_checked: 11
- quotes_failing_verification: 0
- quotes_machine_verified: 11
- duplicate_files_merged: 0
- annotations_total: 4
- anchor_corrections_applied: 0
- notes_machine_drafted: 0
- note: same-input baseline: keyword-overlap linking and unverified quote copying computed on this run's own notes; gated linking and quote verification are the skill's mechanisms
