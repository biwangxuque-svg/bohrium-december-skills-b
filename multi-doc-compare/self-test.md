# Self-test — multi-document comparison & integration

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
