# Nanopublication validation report — selftest-nanopub

- claims: 5 (clean 2, publishable 2)
- errors: 3, warnings: 4
- Local URIs are placeholders, not minted trusty URIs.

## c001 — clean
> At 10 µM, KX-7 decreased E. coli colony counts by 58% after 24 h (p = 0.004).
- no flags

## c002 — flagged
> KX-7 increased membrane permeability in E. coli cultures (fluorescence 2.3× control, p = 0.01).
- [error] missing_provenance: no evidence anchors: assertion cannot be traced to the source

## c003 — flagged
> KX-7 decreases E. coli colony counts and increases membrane permeability.
- [error] compound_assertion: claim carries 1 extra triple(s); split into one nanopub per assertion
- [warning] possible_compound: assertion text joins multiple predicates ['decreases', 'increases'] with a conjunction; check atomization
- [warning] duplicate_assertion: same subject/predicate/object as c001; merge or differentiate by qualifiers

## c004 — flagged
> KX-7 proves that bacterial growth is caused to stop in all species.
- [warning] ungrounded_term: object 'bacterial growth cessation' is not grounded to source vocabulary or an ontology IRI
- [warning] indirect_evidence_only: only indirect evidence: mark the assertion as inferred, not directly stated
- [error] strength_upgrade: source is hedged but assertion uses strong wording ['proves', 'caused']; restore the hedge

## c005 — clean
> At 1 µM, KX-7 showed no significant change in E. coli colony counts (p = 0.41).
- no flags
