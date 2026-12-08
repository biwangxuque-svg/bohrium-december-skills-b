# Self-Test — Evidence-Mapped Slide Generation

All outputs below are real runs of `scripts/deck_check.py`
(stdlib only; `python3 -c "import pptx"` fails in this build
environment, so no pptx assembly was exercised here — see
Limitations). Sample decks are constructed for this test and are
labelled as samples; they are not formal case results.

## Samples

- `samples/deck-clean.json` — 4-slide deck on a fictional
  photocatalysis paper: assertion titles, evidence anchors with
  source values, a bar chart redrawn from `materials/table2.csv`
  with zero baseline and caption, template font floors respected,
  8-minute budget.
- `samples/deck-defective.json` — same topic with planted defects:
  title-less content slide, a 212-character pasted-paragraph
  bullet, an invented "95%" with no source, 14pt body / 9pt
  caption fonts, pale `#B8C4CE` text on white, a small text box
  that overflows, a bar chart with baseline 20, no caption, a
  "redrawn" figure with no data source, 3 slides against a
  2-slide limit, 9.5 estimated minutes against a 5-minute budget.
- `samples/deck-before.json` / `samples/deck-after.json` — an
  edit pair: before has a topic title ("Results") on s02, no
  closing-limitations slide, and an extra detail slide s05;
  after retitles s02 as an assertion, adds s04, drops s05.

## Real outputs

Clean deck (`samples/report-clean.json`):

```json
{"slides": 4, "estimated_minutes": 5.5, "errors": [], "warnings": [], "verdict": "pass"}
```

Exit code 0.

Defective deck (`samples/report-defective.json`) — all 13 planted
defects caught, exit code 1:

- `s02: missing assertion title (role=content)`
- `s02 bullet 1: 212 chars exceeds ceiling 90`
- `s02: title font 20pt below floor 24pt`, body 14pt < 18pt,
  caption 9pt < 10pt
- `s02: contrast #B8C4CE on #FFFFFF = 1.78:1 below 4.5:1`
- `s02: estimated text height 140pt exceeds box 120pt — overflow risk`
- `s02: number '95' in slide text has no matching evidence-anchor value`
- `s03: figure without caption`
- `s03: bar chart baseline is 20, must be 0`
- `s03: redrawn figure without data_source`
- `deck: 3 slides exceeds task limit 2`
- `deck: estimated talk time 9.5 min exceeds budget 5 min`

Diff (`samples/report-diff.json`): `s04 added`, `s05 removed`,
`s02 modified [title]`, `reordered: true` — matches the planted
edit exactly.

Contrast implementation cross-checked against known values:
black on white computes to 21.0:1 (the WCAG reference maximum);
the clean deck's `#1A1A1A` on white is 17.4:1; the defective
pair is 1.78:1. Missing input file exits 2 with a JSON error,
no partial report.

## Minimal call example

```bash
python3 scripts/deck_check.py validate samples/deck-clean.json
python3 scripts/deck_check.py diff samples/deck-before.json samples/deck-after.json
```

## Limitations (stated, not hidden)

- The validator checks the deck **spec**; it cannot see rendered
  pixels. Overflow estimation uses a glyph-width model
  (0.52em Latin / 1.0em CJK, 1.25 line height) — conservative,
  but real overflow is settled only by the render inspection in
  SKILL.md Step 6.
- Number traceability matches numeric tokens against evidence
  anchor values; it catches invented or mis-copied numbers, but
  a correct number attached to the wrong claim still needs the
  human/agent evidence-map review in Step 3.
- pptx assembly and PDF/PNG rendering depend on runtime tooling
  (`python-pptx`, LibreOffice, …) that is absent in this build
  environment and therefore untested here. SKILL.md Step 4
  requires probing the runtime and, when tooling is absent,
  delivering spec + previews with an honest `partial` status
  instead of claiming a pptx.
- Talk-time estimation is word-count based (130 wpm + 20 s/slide
  overhead by default); dense figure slides may run longer —
  per-slide `minutes` overrides exist for that reason.
