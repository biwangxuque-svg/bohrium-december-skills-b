# Self-test — academic-slide-template-adaptation

All outputs below are real runs of `scripts/check_adaptation.py`
(stdlib only; python-pptx is not installed in the authoring
environment, so the checker operates on specs — see Limits).
Sample decks are constructed examples, labelled as such; they are
not formal case results.

## Inputs

- `samples/template-spec.json` — "Institute Seminar Template 2026":
  13.333×7.5 in, 3 layouts (Title Slide / Title and Content /
  Two Content) with placeholder capacities, theme fonts
  Calibri Light / Calibri, palette with text #1A1A1A on #FFFFFF,
  type scale (body min 14 pt, caption min 10 pt), required slides
  `title` + `conclusions`, slide numbers on all but title.
- `samples/deck-compliant.json` — 4-slide adapted deck.
- `samples/deck-violating.json` — 3-slide unadapted deck with
  planted violations: 4:3 slide size, Comic Sans MS + red title,
  a 10 pt body block with ~16 lines of pasted paragraph text,
  Fig. 1 stretched 1.5 → 1.9 aspect with no caption, slide s03 on
  an "Old Template Layout", no conclusions slide, no slide
  numbers, and a reference to a nonexistent Fig. 3.

## Run 1 — compliant deck

Command:
`python3 scripts/check_adaptation.py samples/template-spec.json samples/deck-compliant.json --out samples/out-compliant`

Result: **exit 0, 13/13 rules pass, 0 slide flags.**
Highlights: geometry matches; all 4 slides mapped to template
layouts; theme fonts/colors throughout; Fig. 2 placed at aspect
1.33 vs source 1.333 (0.2% deviation, within the 1% tolerance);
contrast 17.40:1; Fig. 1/Fig. 2 both referenced and resolved.
Full report: `samples/out-compliant/compliance_report.md`.

## Run 2 — violating deck

Command:
`python3 scripts/check_adaptation.py samples/template-spec.json samples/deck-violating.json --out samples/out-violating`

Result: **exit 1, 11 of 13 rules fail, 7 per-slide flags.**
Every planted violation was caught with evidence:

- R-01 geometry: 10.0×7.5 in vs template 13.333×7.5 in
- R-02 inheritance: s03 layout "Old Template Layout" not in inventory
- R-03 fonts: s01 title in Comic Sans MS
- R-04 colors: s01 title #FF0000 outside palette
- R-05 shrink-to-fit: s02 body at 10 pt (floor 14 pt)
- R-06 overflow: s02 body ~16 lines > capacity 12
- R-07 distortion: Fig. 1 aspect deviation 26.7%
- R-08 caption: Fig. 1 has no caption
- R-09 required slides: conclusions missing
- R-10 footer policy: slide numbers missing on s02, s03
- R-11 numbering: reference to nonexistent Fig. 3 unresolved;
  Fig. 1 never referenced

Full report: `samples/out-violating/compliance_report.md`.

## Run 3 — determinism and input errors

- Re-running Run 1 into a fresh directory produced a
  byte-identical `compliance_report.json` (`diff` clean).
- Nonexistent deck file: exit 2 with
  `input error: [Errno 2] No such file or directory`, no partial
  report written.

## Bugs found and fixed during testing

1. Reference scanning originally split text on whitespace, so
   "(Fig. 1)." was missed and compliant decks failed R-11.
   Replaced with a regex over `Fig./Figure/Table N` and
   kind+number keys (so "Figure 2" resolves "Fig. 2").
2. Captions legitimately mention source-paper figures
   ("paper Fig. 3" as an evidence anchor). Caption-kind
   placeholders are now excluded from cross-reference scanning:
   captions label items and carry source anchors; cross-references
   belong in body text. The compliant sample's s03 caption text
   was also reworded to make the source anchor explicit.
3. The violating sample's pasted paragraph initially fit the
   12-line capacity estimate; lengthened so the overflow check
   exercises its failure path (~16 lines > 12).

## Limits (stated, not hidden)

- The checker validates **specs**, not rendered pixels: overflow
  is a conservative line estimate, and final fit is arbitrated by
  the export render (SKILL.md Step 6). A spec that passes can
  still overflow under a substituted font — which is why the
  render check is mandatory in the procedure.
- Reference detection covers `Fig./Figure/Table N` forms;
  spelled-out references ("the figure above") are not machine-
  checked and are covered by the evidence-map read-through.
- python-pptx was not available in the authoring environment;
  pptx assembly from the deck spec is specified in SKILL.md
  Step 4 for runtimes that have presentation tooling, and the
  spec + previews path is the honest fallback otherwise.
