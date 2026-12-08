# Self-test — nanopub.py real runs

All runs below were executed on this package's own synthetic
fixtures. The source excerpt (`samples/source-excerpt.md`) is
fictional and labelled as such; it is **not** a formal test
case and none of its "results" are real findings.

## Fixture A — flag-class exercise (`samples/claims.json`)

Five claims hand-built against the synthetic excerpt:

| id | construction | expected |
|---|---|---|
| c001 | well-formed: atomic, direct evidence, conditions + value attached | clean |
| c002 | evidence array deliberately empty | `missing_provenance` error |
| c003 | compound: two findings + an `extra_triples` residue | `compound_assertion` error + `possible_compound` + `duplicate_assertion` warnings |
| c004 | over-stated: "proves … caused … in all species" over a hedged "suggest … may inhibit" fragment; object ungrounded; indirect-only | `strength_upgrade` error + `ungrounded_term` + `indirect_evidence_only` warnings |
| c005 | well-formed negative result, hedge recorded ("not significant ≠ no effect") | clean |

Real run output:

```
$ python3 nanopub.py samples/claims.json --out-dir samples/out
claims=5 clean=2 publishable=2 errors=3 warnings=4
wrote samples/out/nanopubs.trig, nanopubs.json, validation_report.json/.md
(exit 1 — flags present, outputs still written)
```

The full report is preserved at
`samples/out/validation_report.md`. Every planted defect was
caught with the expected code; the two well-formed claims
passed with zero flags (no false positives on a negative
result or on a numeric claim with units/conditions).

## Fixture B — 20-claim reusable sample (`samples/claims-20.json`)

Twenty atomic claims atomized from the same excerpt
(results, method facts, values, explicit unknowns, one
cross-section `supports` link):

```
$ python3 nanopub.py samples/claims-20.json --out-dir samples/out-20
claims=20 clean=19 publishable=20 errors=0 warnings=1
(exit 1)
```

The single warning is by design: c020 is an indirect-evidence
support link and is flagged `indirect_evidence_only` so the
agent labels it inferred. `samples/out-20/nanopubs.trig`
contains 20 `np:Nanopublication` heads. This set is the
reusable 20-assertion sample referenced by the challenge's
ecosystem criteria.

## Determinism and failure paths

- Re-running Fixture A into a fresh directory produced a
  byte-identical `nanopubs.trig` (`diff` clean).
- A clean-only subset (c001 + c005) exits 0 with
  `errors=0 warnings=0`.
- Malformed JSON input exits 2 with `input unreadable: …` on
  stderr and writes no fake outputs.
- A missing input file likewise exits 2.

## Serialization spot-check (Fixture A, c001)

The TriG for c001 contains the four expected graphs: Head
linking assertion/provenance/pubinfo; Assertion with the
`KX-7 —decreases→ E. coli colony counts` triple, labels,
assertion text and qualifiers (conditions, organism, value);
Provenance with `prov:wasDerivedFrom`, locator `p-002`, the
verbatim quote and `direct` type; PublicationInfo with source
title, year, creator and confidence level+basis. Local URIs
are `urn:nanopub:local:…` placeholders and the file header
says they are not minted trusty URIs.

## What this does not prove

- The fixtures are small and synthetic; they exercise the
  validator and serializer, not extraction quality on real
  papers. Extraction discipline lives in SKILL.md Steps 2–6
  and is judged on the platform's fixed cases.
- The compound detector is structural (`extra_triples`) plus
  a conjunction/predicate heuristic; a compound claim written
  as a single smooth sentence with one predicate can evade
  the heuristic — SKILL.md therefore requires the agent-side
  atomicity pass (Step 3) before the checker runs.
- Strength-upgrade detection uses hedge/strong word lists
  (EN + ZH); paraphrased upgrades without those words are
  caught only by the Step 4 re-read, which is why the
  procedure mandates it.
