# Self-test — evidence-grounded-paper-writing

All sample materials are constructed for this self-test (a fictional
photocatalyst study). They are illustrative only and are not case
answers. Outputs below are real runs of
`scripts/check_manuscript.py` (stdlib only, Python 3).

## Sample materials

- `sample/manifest.json` — materials manifest: 5 quantities
  (degradation efficiency 87.3%, 120 independent runs, 180 °C,
  p = 0.003, k = 0.042 per minute), 3 references (chen2021 lacks a
  venue in the "materials", on purpose), 1 glossary term
  (photocatalyst), 8 required sections, Figure 1–2, Table 1.
- `sample/draft-flawed.md` — a draft with planted defects.
- `sample/draft-corrected.md` — the same draft after fixing every
  error-class finding against the manifest.

## Run 1 — flawed draft (planted defects)

```
python3 scripts/check_manuscript.py sample/draft-flawed.md sample/manifest.json \
    --out sample/report-flawed.json --md sample/report-flawed.md
```

Result: **6 errors, 7 warnings, 1 placeholder, exit code 1.**
Every planted defect was caught:

| Planted defect | Checker finding |
|---|---|
| Abstract reports efficiency 83.7% (digits transposed vs source 87.3%) | `numeric_mismatch` [Abstract, line 5] |
| Methods reports 102 independent runs (manifest: 120) | `numeric_mismatch` [Methods, line 13] |
| Citation [wang2022] not in provided references | `unresolved_citation` [Introduction, line 9] |
| Reference-list entry [wang2022] with invented details | `phantom_reference_entry` [References, line 35] |
| Required "Data availability" section absent | `missing_section` |
| Text cites "Table 3", which does not exist | `undeclared_figure_table` [Results, line 17] |
| "37% lower treatment cost" — no material source | `untraceable_number` 37 [Discussion, line 21] |
| park2021 provided but never cited | `uncited_reference` |
| chen2021 venue missing in materials | `reference_field_missing` (flagged, not reconstructed) |
| "photo-catalyst" variant spelling | `term_variant` [Methods, line 13] |
| Figure 2 declared but never mentioned | `unmentioned_figure_table` |
| `[AUTHOR: confirm funding grant number]` | placeholder inventory [Funding, line 29] |

The two mismatched numbers (83.7, 102) are additionally flagged as
untraceable, which is correct: neither value exists in the
materials.

## Run 2 — corrected draft

```
python3 scripts/check_manuscript.py sample/draft-corrected.md sample/manifest.json \
    --out sample/report-corrected.json --md sample/report-corrected.md
```

Result: **0 errors, 1 warning, 1 placeholder, exit code 0.**

The surviving warning is deliberate: chen2021's venue is absent
from the provided materials, so the checker keeps flagging it for
the author instead of letting the draft reconstruct it. The
funding placeholder likewise remains inventoried as author input
still needed. Warnings and placeholders are reported, not hidden —
only errors block delivery.

## Run 3 — bad input and determinism

- Missing draft file → `bad input: ...`, exit code 2.
- Re-running Run 1 produces a byte-identical JSON report
  (`diff` clean).

## Written excerpt (from the corrected sample draft)

The corrected abstract shows the target register — every number
traceable to the manifest, claims at earned strength:

> We report a composite photocatalyst for the visible-light
> degradation of methylene blue. Across 120 independent runs, the
> catalyst achieved a degradation efficiency of 87.3% under the
> tested conditions, with a pseudo-first-order rate constant of
> k = 0.042 per minute. The improvement over the unmodified
> catalyst was statistically significant (p = 0.003). These
> results indicate that the composite is a promising candidate for
> dye wastewater treatment.

## Limits of the checker (stated honestly)

- The checker verifies numbers, citations, terminology, and
  structure mechanically. It cannot verify that a cited work
  actually supports the sentence it sits in — that binding is the
  agent's job in Step 4.2 of SKILL.md, audited via the claim map.
- Numeric matching uses each quantity's regex `pattern` when
  provided, else alias-line scanning; quantities reported in
  unusual phrasings may need a pattern added to the manifest.
- Citation detection covers bracket keys (`[key]`, `[@key]`).
  Author–year citations in prose form ("Chen et al. (2021)") are
  not machine-checked; SKILL.md requires citation keys in the
  working draft so the checker can resolve them, with final
  formatting applied afterwards.
