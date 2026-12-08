# Self-test — paper-to-slides

All runs below are real executions of `scripts/build_deck.py` in
this workspace (Python 3.12, LibreOffice present on PATH,
python-pptx NOT installed — the stdlib builder path was used).
The sample paper is synthetic and labelled as such in
`sample/paper-excerpt.md`; it is not a case answer.

## Inputs

- `sample/paper-excerpt.md` — synthetic photocatalysis excerpt
  (headline 87.3% removal, rate constants, pH series, trapping,
  stated limitations).
- `sample/paper-facts.json` — fact base extracted from it:
  14 quantities, 3 figures, 1 table, 3 claims, all anchored.
- `sample/spec-defective.json` — 3-slide spec with planted
  defects (see below).
- `sample/spec-clean.json` — 6-slide spec for a 10-minute talk,
  budget 8.

## Validator on the defective spec (exit 1)

```
python3 scripts/build_deck.py validate sample/spec-defective.json sample/paper-facts.json
```

Errors (4): `number_not_in_paper` — slide S1 states **83.7%**
where the paper says 87.3% (planted transposition);
`generic_title` — S2 titled "Results"; `missing_evidence` — S2
has no evidence anchor; `unresolved_ref` — S3 references
"Fig. 9", which does not exist in the paper. Warning (1):
`notes_repeat_slide` — S2 notes retype its bullets. Full JSON in
`sample/outputs/defective-validation.json`.

## Validator on the clean spec (exit 0)

0 errors, 0 warnings; 6 slides, 10.0 allocated minutes. Two
validator defects were found and fixed during this test and are
worth recording: (1) the number scanner initially matched digits
inside chemical names (C3N4, ZC-3) and section anchors (§3.2) —
fixed with a boundary rule so name-internal digits and
§-anchored numbers are not treated as quantities; (2) the
notes-overlap threshold was lowered from 0.85 to 0.7 after the
planted repeat scored 0.8. The clean spec also exercises a real
ambiguity from the excerpt: 61.0% appears both as pure g-C3N4 at
pH 7.0 and as ZC-3 at pH 3.0 — the spec keeps the conditions
attached and pre-answers the coincidence question in S5's Q&A.

## Build, minimal deck (no template)

```
python3 scripts/build_deck.py build sample/spec-clean.json sample/paper-facts.json sample/outputs/clean
```

Produced `deck.pptx` (6 slides, 6 notes slides), `outline.md`,
`speaker_notes.md`, `evidence_map.json/.csv` (14 rows),
per-slide SVG previews, and — LibreOffice being present — a
rendered `previews/deck.pdf` plus 6 PNG previews. Slide 3's PNG
was visually inspected: assertion title wraps cleanly, bullets
legible, footer "ZnO–g-C3N4 MB degradation | 3/6" present.

## Build, template injection

```
python3 scripts/build_deck.py inspect sample/outputs/clean/deck.pptx
python3 scripts/build_deck.py build sample/spec-clean.json sample/paper-facts.json sample/outputs/templated --template sample/outputs/clean/deck.pptx
```

`inspect` reported slide size 12192000×6858000 EMU, one layout
"Title and Content" with title (idx 0) and body (idx 1)
placeholders, theme font Calibri. The templated build removed
the template's 6 slides, injected 6 new slides bound to that
layout's placeholders (verified in slide XML: `type="title"`
placeholder present), attached notes slides containing evidence
lines and Q&A, and rendered again via LibreOffice (PDF + 6
PNGs, visually checked). Using the minimal deck as its own
template is a self-consistency test of the injection path; a
real venue template exercises the same code path with its own
master/theme, which `inspect` inventories first.

## Determinism and failure paths

Rebuilding produces identical slide XML (zip timestamps aside).
Bad inputs (missing file, malformed JSON, non-pptx template)
exit 2 with a named error and no partial deck.

## Honest limits

- The builder writes text slides (title/bullets/footer/notes).
  Embedding extracted figure images and native tables is done by
  the agent at runtime when the runtime provides the assets and
  tools (e.g. python-pptx); the spec's `figure_ref`/`table_ref`
  and the evidence map already carry the placement contract, and
  the validator enforces that referenced objects exist.
- Number fidelity is value+unit matching against the fact base;
  it cannot catch a correctly-copied number attached to the
  wrong claim — Step 6's preview-vs-paper read-through covers
  that layer.
- SVG previews are layout approximations; the LibreOffice
  PDF/PNG render is the fidelity evidence when available, and
  its absence is recorded, never papered over.
- Binary sample outputs (pptx/pdf/png) were removed from the
  sample tree to keep the submission package text-only; they
  regenerate with the commands above, and `build_report.json`
  retains the deck hash from the recorded run.
