# Self-test v2 — multi-document comparison & integration

Synthetic samples only (not formal case material). v2 keeps the
three v1 documents (TiO2 P25 photocatalytic dye removal) and adds
doc-D plus case/dictionary/alignment/disposition inputs, planting
additional truths:

- **异名同义 merge + unit conversion**: doc-D reports
  `degradation_efficiency` 0.92 (fraction) with a metric
  definition identical to `removal_efficiency`; the alignment
  decision merges it, the driver converts fraction → 92.0 %, and
  the pair with doc-A (92 %) verdicts `agree`.
- **同名异义口径冲突**: doc-D also reports `removal_efficiency`
  40 % on a TOC/mineralization basis — same field name, different
  metric definition → terminology table flags homonym risk and
  every cross-definition pair is `noncomparable`.
- **Budget blocking** (organizer revision v2): catalyst cost
  0.42 USD/g at laboratory scale (doc-C) vs 0.38 USD/g at pilot
  scale (doc-D) → `noncomparable` on `budget`, never pooled.
- **Complementary coverage （互补）**: reusability claims scoped
  to cycles [1,5] (doc-A/B) vs [6,10] (doc-D), same direction →
  `complementary`, not conflict.
- **Intra-document inconsistency**: doc-D band gap 3.2 eV
  (abstract p-001) vs 2.9 eV (Table 2 p-006) → flagged as an
  intra-document conflict; cross-document pairs against 2.9 eV
  verdict `conflict_open`.
- **Evidence-graded explanations**: doc-B carries mechanism note
  MN-B1 (p-004, pH mechanism). The pH candidate explanations
  grade `direct`; disposition `explained` is accepted only for
  A-01|B-01 with the note anchor, while B-01|C-01 and B-01|D-02
  stay candidates. A-01|C-01 (92 % vs 48 %, matching conditions)
  is dispositioned `unresolvable_from_materials`.
- **Silence, two kinds**: doc-D `specific_surface_area` is
  `silent_unreadable` (declared field gap); other silences are
  `silent_not_reported`. Coverage reconciles 24 cells =
  15 reported + 8 silent_not_reported + 1 silent_unreadable.
- **Near-match rejected**: `specific_surface_area` (BET) vs
  `surface_area` (method not stated) — alignment decision
  `rejected` with basis; rows stay separate.

## Worked example (real run)

```bash
python3 compare_docs.py --init --case samples/case.json --out sample-output/
python3 compare_docs.py samples/ --out sample-output/
python3 compare_docs.py --verify --case samples/case.json --out sample-output/
```

Real build stdout:

```
documents: 4 (doc-A, doc-B, doc-C, doc-D)
fields: 6
verdict counts: {"agree": 8, "conflict_open": 5, "noncomparable": 8, "conflict_explainable_by_conditions": 3, "complementary": 2}
intra-document conflicts: 1
alignment candidates: 2 (undecided: 0)
quarantined items: 0
status: partial
SELF_CHECK: PASS
outputs written to sample-output/
```

`VERIFY: PASS`. `status: partial` is the honest result: doc-D
declares an unreadable appendix (`field_gaps`), which blocks
`ok` while all 10 self-checks pass (contract fields present,
verdict counts recompute, CSV rows == fields, provenance
resolves, coverage reconciles, statement provenance resolves,
synthesis carries all statements, extraction copies shipped).

Pair-level truths (from `sample-output/agreement-conflict-matrix.json`):

- `removal_efficiency`: A-01|B-01 explainable (rel 0.337, pH
  candidate evidence `direct`, disposition `explained` via
  MN-B1); A-01|C-01 `conflict_open` (rel 0.478, disposition
  `unresolvable_from_materials`); A-01|D-02 `agree` (rel 0.0,
  conversion `0.92 fraction -> 92.0 (percent)` recorded);
  C-01|D-02 `conflict_open` (rel 0.478); all 7 pairs involving
  B-02 (rhodamine B) or D-01 (TOC basis) `noncomparable`
  (blocking: pollutant / metric_definition).
- `band_gap`: 6 agree pairs among {A-02, B-03, C-02, D-03};
  3 `conflict_open` pairs against D-04 (2.9 eV); intra-document
  conflict D-03|D-04 flagged. Field relation: consensus +
  conflict, strength `contested` (n=4 sources) — counts report
  coverage, not truth.
- `reusability_stability`: A-04|B-04 `agree`; A-04|D-05 and
  B-04|D-05 `complementary` (disjoint cycle scopes). Relation:
  consensus+complementary, strength moderate.
- `catalyst_cost`: C-04|D-06 `noncomparable`
  (blocking_differences: budget laboratory scale vs pilot scale).
- `specific_surface_area` / `surface_area`: single-source each;
  alignment candidate decided `rejected`.
- Terminology: `removal_efficiency` homonym_risk = true with 2
  distinct metric definitions listed per document.
- Statements: 19 generated (consensus 3, conflict 8,
  complementary 2, noncomparable 2, silence 2, single-source 2),
  each with item provenance; `synthesis.md` carries all 19 IDs.

## Scenario tests (real runs)

- **T1 platform-layout simulation**: package copied to a
  `skills/weekly-skill` directory, inputs under a simulated
  `/input`, extractions under `work/extractions`; `--init` →
  build → `--verify` using the SKILL.md verbatim commands:
  identical verdict counts, `SELF_CHECK: PASS`,
  `VERIFY: PASS`.
- **T2 broken inputs**: doc-A item anchor stripped of
  paragraph_id, doc-B item anchor pointing at doc-Z, plus an
  unparseable `doc-E.json` → 3 items/files quarantined and
  named in `uncertainties`, build continues with 16 items,
  exit 0, `SELF_CHECK: PASS`, status partial. (v1 exited 2
  with zero artifacts on the first bad anchor.)
- **T3 unknown contract field**: case contract extended with
  `quantum_entanglement_index` → listed in
  `unfilled_contract_fields`, left null, status partial; all
  real fields still filled (exact/alias/substring).
- **T4 no alignment decisions**: `alignments.json` removed →
  7 fields (degradation stays separate), 2 undecided
  candidates, status partial, agree count drops 8 → 7 (the
  A-01|D-02 agree honestly disappears without a merge decision).
- **T5 disposition abuse**: `explained` for A-01|C-01 without
  an evidence anchor → downgraded to
  `candidate_explanations_listed` with a named flag.
- **T6 verify gate**: clean output `VERIFY: PASS`; after
  hand-editing one CSV cell (92.0 → 55.0) →
  `VERIFY: FAIL - CSV cell removal_efficiency/doc-A value 55.0
  does not match extraction values [92.0] (tampered?)`, exit 1.
- **T7 determinism**: rebuild into a second directory;
  `diff -r` against `sample-output/` is empty (byte-identical).
- **T8 init provisional**: `--init` writes the full 14-entry
  artifact set with status partial, case_id filled, all 16
  contract fields present and listed unfilled.
- **T9 v1 regression**: build on doc-A/B/C only reproduces the
  v1 verdict counts exactly — agree 4,
  conflict_explainable_by_conditions 2, noncomparable 2,
  conflict_open 1.
- **T10 missing extractions directory**: fallback provisional
  set written with the cause named, exit 0, status partial.
- **T11 status-ok path**: doc-A/B/C + the ssa alignment
  decision → `status: ok`, `SELF_CHECK: PASS`,
  `VERIFY: PASS`; the open conflict A-01|C-01 remains listed
  as an uncertainty — a finding, not a defect.

## What the v2 self-test does and does not show

It shows the mechanical layer: contract injection, comparability
blocking (including budget and unreported blocking keys),
unit conversion, alignment decisions, relation classification
（一致/冲突/互补/缺失）, conflict quantification with
evidence-graded explanations, disposition validation,
intra-document conflict detection, coverage reconciliation,
quarantine-instead-of-abort, self-check and tamper-evident
verify. It does not by itself show extraction quality on real
papers — that is exercised by the Skill procedure (per-document
extraction, definition checks, conflict analysis against the
documents' own evidence) on the platform's fixed cases.
Complementary detection is mechanical only where scope or
proposition metadata exists; semantic complementarity without
such metadata remains the executing agent's judgement, recorded
through extractions. Contract filling maps by field-name
semantics (exact → alias → substring); a contract field with no
honest source is left null and named, never fabricated.

---

# Self-test v1 (superseded by v2 above; kept as record)

Synthetic samples only (not formal case material). Three short
documents about TiO2 P25 photocatalytic dye removal, written for
this test with paragraph IDs, plus their per-document extraction
JSONs. The sample set deliberately contains:

- one numeric conflict explainable by conditions (pH 7.0 vs 3.0),
- one true conflict under matching conditions (92% vs 48% at pH 7.0),
- one noncomparable pair (methylene blue vs rhodamine B — unlike
  dyes must not be pooled),
- one near-match pair (`specific_surface_area` by BET vs
  `surface_area` with method not stated — flagged, not merged),
- silence (doc-C does not assess reusability; only doc-C reports
  catalyst cost),
- agreement (band gap 3.2 / 3.2 / 3.18 eV; reusability claim).

## Inputs

- `samples/doc-A.md` + `samples/doc-A.json` (4 items)
- `samples/doc-B.md` + `samples/doc-B.json` (4 items, incl. the
  rhodamine B item B-02 and a pH mechanism note at p-004)
- `samples/doc-C.md` + `samples/doc-C.json` (4 items)

Example extraction item (A-01):

```json
{"item_id": "A-01", "field": "removal_efficiency", "kind": "numeric",
 "value": 92.0, "unit": "%",
 "conditions": {"task": "photocatalytic dye removal",
   "material": "TiO2 P25", "pollutant": "methylene blue",
   "metric_definition": "absorbance at 664 nm relative to initial concentration",
   "pH": 7.0, "duration_min": 60, "budget": "not reported"},
 "anchor": {"source_document_id": "doc-A", "paragraph_id": "p-003",
   "quote": "At pH 7.0 and 60 min irradiation, 92% of the methylene blue was removed."}}
```

## Command (real run)

```bash
python3 compare_docs.py samples/ --out sample-output/
```

Real stdout:

```
documents: 3 (doc-A, doc-B, doc-C)
fields: 6
verdict counts: {"agree": 4, "conflict_explainable_by_conditions": 2, "noncomparable": 2, "conflict_open": 1}
near-match candidates: 1
outputs written to sample-output/
```

Exit code 0.

## Real outputs

### Pair verdicts (from `sample-output/agreement-conflict-matrix.json`)

- `band_gap`: A–B agree (3.2 vs 3.2 eV, rel. diff 0.0);
  A–C agree (3.2 vs 3.18, rel. diff 0.00625 ≤ 5% tolerance);
  B–C agree.
- `removal_efficiency`:
  - A-01 vs B-01 (92% pH 7.0 vs 61% pH 3.0):
    `conflict_explainable_by_conditions`, candidate explanation
    `pH: 7.0 vs 3.0`. In a real run the agent upgrades this to
    "explained" only by citing doc-B p-004, which states the
    mechanism (acidic pH reduces adsorption of the cationic dye);
    the script alone keeps it a candidate.
  - A-01 vs B-02 (methylene blue vs rhodamine B):
    `noncomparable`, blocking difference `pollutant`. The 88%
    rhodamine B value is retained in the matrix but excluded from
    every quantitative verdict — unlike dyes are not pooled.
  - A-01 vs C-01 (92% vs 48%, both pH 7.0, same material,
    pollutant, metric definition, duration): `conflict_open`,
    relative difference 0.478. This is the true conflict: the
    extracted materials contain no explanation, so both values
    stay, anchored, and the synthesis must present it as open.
  - B-01 vs C-01 (61% pH 3.0 vs 48% pH 7.0):
    `conflict_explainable_by_conditions` (candidate: pH).
  - B-02 vs C-01: `noncomparable` (pollutant).
- `reusability_stability`: A–B agree (both "stable over five
  cycles, <5% loss"); doc-C silent — recorded as silence, not
  as disagreement (doc-C p-004 explicitly says reusability was
  not assessed).

### Comparison matrix (`sample-output/comparison-matrix.md`, verbatim)

| field | doc-A | doc-B | doc-C | pair verdicts |
|---|---|---|---|---|
| `band_gap` | 3.2 eV (material=TiO2 P25; task=photocatalytic dye removal) [doc-A p-002] | 3.2 eV (material=TiO2 P25; task=photocatalytic dye removal) [doc-B p-002] | 3.18 eV (material=TiO2 P25; task=photocatalytic dye removal) [doc-C p-002] | doc-A–doc-B: agree; doc-A–doc-C: agree; doc-B–doc-C: agree |
| `catalyst_cost` | silent (not reported) | silent (not reported) | 0.42 USD/g (budget=laboratory scale; material=TiO2 P25; task=photocatalytic dye removal) [doc-C p-004] | single-source |
| `removal_efficiency` | 92.0 % (… pH=7.0; pollutant=methylene blue …) [doc-A p-003] | 61.0 % (… pH=3.0; pollutant=methylene blue …) [doc-B p-003]<br>88.0 % (… pollutant=rhodamine B …) [doc-B p-003] | 48.0 % (… pH=7.0; pollutant=methylene blue …) [doc-C p-003] | doc-A–doc-B: conflict_explainable_by_conditions; doc-A–doc-B: noncomparable; doc-A–doc-C: conflict_open; doc-B–doc-C: conflict_explainable_by_conditions; doc-B–doc-C: noncomparable |
| `reusability_stability` | stable over five reuse cycles, less than 5% loss … [doc-A p-004] | stable over five reuse cycles, less than 5% loss … [doc-B p-005] | silent (not reported) | doc-A–doc-B: agree |
| `specific_surface_area` | 48.0 m2/g (… metric_definition=BET specific surface area …) [doc-A p-002] | silent (not reported) | silent (not reported) | single-source |
| `surface_area` | silent (not reported) | silent (not reported) | 52.0 m2/g (material=TiO2 P25; task=photocatalytic dye removal) [doc-C p-002] | single-source |

(Full unabbreviated table in `sample-output/comparison-matrix.md`.)

### Near-match handling

`specific_surface_area` vs `surface_area` flagged as near-match
candidates (token overlap 1.0, name similarity 0.727) and **not
merged**: doc-A's 48 m2/g is BET-measured, doc-C's 52 m2/g has no
stated method, so the two stay in separate rows until a definition
match is established.

### Silence report (verbatim)

```
- `band_gap`: reported by doc-A, doc-B, doc-C; silent in none
- `catalyst_cost`: reported by doc-C; silent in doc-A, doc-B
- `removal_efficiency`: reported by doc-A, doc-B, doc-C; silent in none
- `reusability_stability`: reported by doc-A, doc-B; silent in doc-C
- `specific_surface_area`: reported by doc-A; silent in doc-B, doc-C
- `surface_area`: reported by doc-C; silent in doc-A, doc-B
```

### Provenance index (excerpt, `removal_efficiency`)

Each entry carries document, item ID and the full anchor
(`source_document_id`, `paragraph_id`, verbatim `quote`) — e.g.
A-01 → doc-A p-003 "At pH 7.0 and 60 min irradiation, 92% of the
methylene blue was removed."; B-02 → doc-B p-003 (rhodamine B).
The full index is in `sample-output/provenance-index.json`.

## Negative test (real run)

Removing the anchor from item A-01 and re-running:

```
ERROR: /tmp/mdc-broken/doc-A.json: item A-01 missing anchor source_document_id/paragraph_id
```

Exit code 2; no matrix is produced from unanchored extractions.

## What the self-test does and does not show

It shows the mechanical layer works: alignment, comparability
blocking (pollutant), tolerance checks, condition-difference
candidates, silence and provenance generation, near-match
flagging, and anchor validation. It does not by itself show
extraction quality on real papers — that is exercised by the
Skill procedure (per-document extraction, definition checks,
conflict analysis against the documents' own evidence) on the
platform's fixed cases. Note the deliberate division of labour:
the script labels the pH conflict a *candidate* explanation; only
the agent, citing doc-B p-004, may call it explained.
