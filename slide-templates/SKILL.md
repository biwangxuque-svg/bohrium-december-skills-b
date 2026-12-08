---
name: academic-slide-template-adaptation
description: Adapt an academic slide deck (or build one from a paper) to a specified template and format requirements so the adaptation is real and verifiable — template rules are extracted from the provided template/spec with each rule sourced, never assumed; the template's masters, layouts, placeholders, theme fonts and colors are inventoried before any content moves; every slide is mapped onto a template layout with the mapping recorded, text overflow is resolved by re-flowing, splitting, or re-layouting rather than shrinking type below the readable floor, figures are scaled proportionally into their containers without distortion, figure/table numbering and in-text references are kept consistent after migration, and a rule-by-rule compliance checklist plus a render check (exported PDF/PNG vs pptx) verify the whole deck — not just the cover — before delivery. Use when a deck must conform to a venue/institution template, when an existing deck must be re-skinned, or when format compliance must be demonstrated rather than asserted.
---

# Academic Slide Template Adaptation — 套用模板，也保留证据映射

## Why adaptation must be verified, not eyeballed

Template adaptation fails quietly. The cover looks right while
slides 4–20 still carry the old master; text "fits" because the
font was shrunk to 10 pt; a chart was stretched to fill its box
and its slope now lies; the PDF export substituted a missing font
and every line re-wrapped. Each failure survives a visual glance
and dies only under a rule-by-rule check. This skill therefore
treats adaptation as an engineering task with three artifacts
that must agree: the **requirement list** (extracted from the
template/spec, each rule sourced), the **mapping plan** (every
slide → template layout, recorded before content moves), and the
**compliance checklist** (every rule checked against the adapted
deck with pass/fail evidence). The deck is adapted when the
checklist passes on every slide, not when it looks plausible.

Four working principles:

- **真套用 (real inheritance)**: content lives in the template's
  masters/layouts/placeholders, so theme fonts and colors flow
  from the template — not from per-shape overrides that merely
  imitate it. Inheritance is checkable: each slide names its
  layout, each text run resolves to a theme font slot or a
  documented exception.
- **对得上 (content fidelity)**: adaptation changes
  presentation, never facts. Numbers, claims, figure/table
  numbers and their references are identical before and after;
  any content change is a separate, logged edit — never a side
  effect of re-layout.
- **装得下 (fits honestly)**: overflow is resolved by
  re-flowing text, splitting a slide, choosing a roomier layout,
  or shortening with the author's facts intact. Shrinking type
  below the readable floor, and stretching images to fill boxes,
  are defects — the checker flags both.
- **导得出 (export-safe)**: the exported render (PDF/PNG) is
  compared against the deck: font substitution, missing images,
  note misalignment, and aspect-ratio drift are recorded per
  slide. What was not checked is said to be unchecked.

## Runtime contract

- **Inputs**: `/input/case.json` (case id, output contract,
  constraints) and `/input/task.md` (audience, time, slide-count
  and template requirements); materials under `/input/materials/`
  or as case artifacts — the source paper/research materials,
  the template deck or master file and/or written format spec,
  and for adapt tasks the starting deck. Read the actual files;
  never assume template rules from a file name or a venue's
  reputation. Check `environment/resources.yaml` (or the
  runtime's tool list) for the presentation tooling actually
  available (python-pptx, LibreOffice, fonts) before promising
  a format.
- **Workspace**: `/app/work/` for the requirement list, template
  inventory, mapping plan, deck spec, and intermediate renders.
- **Deliverables** under `/app/output/`:
  - `result.json` containing `case_id` (copied from the input),
    every field of the case's `output_contract`, `status`
    (honest: `completed`, or `partial` with the reason),
    `uncertainties`, and `sources`;
  - the adapted editable deck (`deck.pptx` when presentation
    tooling is available; if it is not, deliver the complete
    `deck-spec.json` plus rendered slide previews and state
    plainly that pptx assembly is pending tooling — never claim
    a pptx exists when it does not);
  - rendered previews of every slide (`previews/slide-01.png`,
    … or a single `deck.pdf`) for inspection;
  - `evidence_map.json` / `.md` — per slide: assertion, source
    locations (paper section / figure / table / data), numbers
    used with source values;
  - `template_requirements.md` — every extracted rule with its
    source (template element or spec clause) and how it is
    checked;
  - `compliance_report.json` / `.md` — rule-by-rule pass/fail
    with per-slide evidence, the layout-mapping table, and
    overflow/distortion flags;
  - `speaker_notes.md` — per-slide talk track with timing;
  - `change_log.md` — what adaptation changed slide by slide,
    what could not be adapted and why, residual mismatches, and
    the version record (what this version supersedes, how to
    roll back).
- **Provisional result early**: as soon as a first complete
  mapping plan and adapted spec exist, write `result.json` and
  the artifacts, then improve in place. A timed-out run must
  still leave an honest, inspectable adaptation.
- **Honesty**: never fabricate template requirements, compliance
  results, renders, or content. A rule whose source cannot be
  found is listed as unverified, not enforced by guesswork. If
  a check could not run, say so.

## Step 1 — Extract the requirements (before touching slides)

Read the template deck/spec and write
`/app/work/template_requirements.md`. Every rule carries its
source: the template element it was read from (master, layout,
placeholder, theme) or the spec clause. A rule with no source
does not enter the checklist.

Rule families to extract:

- **Geometry**: slide size and aspect ratio; margins / live area;
  title and body placeholder positions per layout.
- **Typography**: theme font slots (major/minor latin, east-asian,
  complex-script), the type scale (title/body/caption sizes or
  their ratios), minimum readable size if specified, line-spacing
  norms.
- **Color**: theme palette (background, text, accents), required
  contrast expectations, print-safety constraints if stated.
- **Masters & layouts**: the layout inventory (names, intended
  use, placeholders each provides), required layouts for title /
  section / closing slides, footer and slide-number policy,
  logo placement and clear-space rules.
- **Required slides & elements**: title slide fields
  (authors, affiliation, venue, date), acknowledgements,
  references format, conflict/funding statements, appendix
  policy.
- **Figures & tables**: caption format and numbering scheme,
  minimum font size inside figures, vector-vs-raster guidance,
  source-attribution lines.
- **Export**: required export formats, font-embedding
  expectations, file-naming rules.

Ambiguities (e.g., two layouts both plausible for content
slides) are recorded as open decisions with the chosen reading
and its basis — never silently resolved.

## Step 2 — Inventory the template and the source deck

Write `/app/work/inventory.md`:

- **Template inventory**: masters and layouts with their
  placeholder sets (type, position, size), theme fonts/colors,
  default text styles per placeholder level, footer/number
  behavior. This inventory is the vocabulary the mapping plan
  may use — a layout not in the inventory does not exist.
- **Source inventory**: for an existing deck — per slide: role,
  current layout/master, content blocks (title, bullets, figures,
  tables, notes), text volume per block, figure aspect ratios
  and native sizes; for paper-based building — the main line
  (question, approach, findings with exact values and source
  locations, limitations) and the figure/table inventory, as
  in evidence-mapped generation. Anything not inventoried does
  not get adapted or placed.
- **Constraint reconciliation**: task constraints (audience,
  minutes, slide-count limits) against template requirements;
  conflicts (e.g., required slide count vs. content volume)
  recorded with the resolution chosen.

## Step 3 — Build the mapping plan (before moving content)

Write `/app/work/mapping_plan.md`: for every slide, the target
template layout, where each content block goes (placeholder or
documented free element), and the fit strategy. Rules:

- **Placeholder-first**: titles, body text, and captions go into
  the layout's placeholders so theme inheritance is real. Free
  text boxes are used only where the layout provides no
  placeholder, and each use is logged with its reason.
- **Missing-layout fallback**: if the template lacks a layout
  for a needed slide type (e.g., no two-figure layout), choose
  the nearest layout and compose within its live area, or build
  the slide from the blank layout using theme fonts/colors and
  the template's grid — and record the substitution in the
  change log as a residual mismatch, not as compliance.
- **Fit strategy per slide**, decided before assembly:
  - text volume vs. placeholder capacity estimated from
    characters per line at the theme size; if it overflows,
    apply in order: (1) tighten wording without changing facts,
    (2) move detail to speaker notes or an appendix slide,
    (3) split the slide, (4) choose a roomier layout. Reducing
    font size below the template's smallest body level (or the
    readable floor in Configuration) is not an option; the
    checker flags it.
  - figures: scale **proportionally** to fit the container;
    crop only when the crop removes no data (axes, legends,
    annotations intact) and log the crop. Aspect-ratio change
    beyond tolerance is a defect. Multi-figure slides align on
    the template grid with consistent caption placement.
  - tables: rebuild as native tables where possible (editable),
    with theme-consistent header styling; column widths set so
    no cell wraps into illegibility; numbers copied exactly.
- **Numbering continuity**: figure/table numbers and every
  in-text reference are re-checked after mapping; slides added
  or split during adaptation renumber consistently, and the
  evidence map records final numbers against source numbers.

## Step 4 — Assemble the adapted deck

Build from the mapping plan, writing a `deck-spec.json` first
(per slide: layout, placeholder contents, figure placements
with source aspect ratios and container boxes, notes), then
assembling the pptx from the spec when tooling is available.
Assembly rules:

- Start from the template file itself (copy it; add slides on
  its layouts) so masters, theme, and placeholders are inherited
  by construction. Never rebuild a look-alike master from
  scratch when the template file is provided.
- Set text through placeholders; apply emphasis via theme
  colors and the template's text levels, not ad-hoc RGB values
  or direct font names. Direct overrides are logged exceptions.
- Place figures proportionally (lock aspect ratio); captions in
  the caption placeholder or the layout's caption position,
  numbered per the template scheme.
- Footers, slide numbers, and logos come from the master; do
  not paste per-slide copies that drift out of alignment.
- Speaker notes carry the talk track and the evidence anchors
  for the slide's numbers.

If pptx tooling is unavailable in the runtime, deliver the
complete deck spec plus rendered previews (HTML/SVG/PNG renders
of the spec) and mark pptx assembly as pending tooling in
`status` — the mapping and compliance work remains fully
delivered and checkable.

## Step 5 — Run the compliance checklist (whole deck)

Run `scripts/check_adaptation.py` (or the equivalent checks by
hand if the script cannot run) over the template spec and the
adapted deck spec. Every rule from Step 1 gets a verdict with
evidence; "looks fine" is not a verdict. Checks include:

- **Geometry**: slide size/aspect matches the template; every
  element inside the live area.
- **Inheritance**: every slide uses a layout from the template
  inventory; titles/bodies sit in placeholders (exceptions
  logged); text resolves to theme font slots and theme colors
  (direct overrides listed).
- **Type scale**: sizes follow the template scale; no text
  below the readable floor; title/body hierarchy consistent
  across slides.
- **Fit**: per-placeholder overflow risk (estimated lines vs.
  capacity at the resolved size); slides flagged for split or
  re-layout until clean or explicitly accepted with reason.
- **Figures**: aspect-ratio preservation within tolerance;
  effective resolution at placed size adequate; captions
  present and numbered; every figure/table reference in text
  resolves, every numbered item is referenced.
- **Required elements**: required slides present with required
  fields; footer/number policy applied deck-wide (not only on
  early slides); logo rules honored.
- **Content fidelity**: numbers and claims on slides equal the
  source values in the evidence map (adaptation changed
  presentation only); slide count within task limits.

Fix failures by returning to Step 3/4 (re-map, re-flow, split),
not by weakening the checklist. Re-run until the report is
clean or every remaining failure is a documented residual
mismatch with its reason.

## Step 6 — Verify the export render

Export (or render previews) and compare against the deck,
slide by slide:

- page/slide count matches; no blank or duplicated slides;
- fonts rendered are the theme fonts (substitution detected by
  metrics change or render inspection; missing-font fallbacks
  recorded with the affected slides);
- images present, undistorted, uncropped at data-bearing edges;
- text not overflowing its placeholder in the render (the
  render, not the spec estimate, is the final arbiter);
- notes attached to the right slides;
- colors survive export (contrast intact in print-safe terms).

Record the render environment (tool, version, fonts available)
in the change log so the verification is reproducible. If no
renderer is available, deliver spec-based previews and state
that export verification is pending — never claim an export was
checked when it was not.

## Step 7 — Package and report

Write the deliverables (Runtime contract). The change log
states, per slide: source layout → target layout, fit actions
taken (tightened / moved to notes / split / re-layouted),
figure handling (scaled to X%, cropped with reason), and any
residual mismatch. The compliance report is the checklist with
evidence. `result.json` carries the output-contract fields,
honest status, uncertainties (unverified rules, pending
renders), and sources.

## Compliance checklist format

Each rule is one row; the report is complete only when every
row has a verdict:

| field | meaning |
|---|---|
| `rule_id` | stable id from the requirement list (R-01…) |
| `rule` | the requirement in one sentence |
| `source` | template element or spec clause it was read from |
| `check` | how it was verified (script check id or manual) |
| `verdict` | `pass` / `fail` / `residual` (accepted mismatch) / `unverified` |
| `evidence` | slides/elements examined, measured values |
| `action` | fix applied, or reason a residual is accepted |

## Defect taxonomy

- **Fake inheritance**: slides rebuilt on a default master with
  template-like colors pasted on; theme changes would not
  propagate. Detected by layout/placeholder audit.
- **Cover-only adaptation**: first slides conform, later slides
  keep the old template. Detected by deck-wide footer/layout
  checks.
- **Shrink-to-fit**: overflow hidden by sub-floor font sizes.
  Detected by type-scale check.
- **Stretch-to-fill**: figures distorted to fill containers.
  Detected by aspect-ratio check.
- **Numbering drift**: figure/table numbers or references
  desynchronized after slides were split or reordered.
  Detected by reference resolution check.
- **Silent content edit**: numbers or claims altered during
  re-layout. Detected by evidence-map fidelity check.
- **Export collapse**: font substitution, missing images, or
  notes misalignment appearing only in the export. Detected by
  render comparison.
- **Orphan content**: blocks with no placeholder home dropped
  without record. Detected by mapping-plan completeness check
  (every inventoried block has a destination).

## Failure handling

- **Template file unreadable / corrupt**: fall back to the
  written spec if provided; if neither is usable, deliver the
  requirement-extraction attempt and a deck spec on a neutral
  16:9 grid, status `partial`, naming what is missing.
- **Required layout missing**: nearest-layout substitution per
  Step 3, logged as residual mismatch with the reason.
- **Font unavailable in runtime**: keep theme font names in the
  deck (the file stays correct on the author's machine),
  render previews with the closest available metric-compatible
  font, and record the substitution risk per slide.
- **Figure source missing or too low-resolution**: place a
  clearly marked placeholder frame with the figure's caption
  and source reference; never redraw data from imagination.
- **Content cannot fit the slide budget**: split into appendix
  slides within the count rules, or report the conflict with
  the options — do not cram.
- **Export tool fails**: deliver pptx + spec-based previews,
  export verification marked pending with the error recorded.
- **Conflicting requirements** (task vs. template): follow the
  task's explicit instruction, log the conflict and the rule
  overridden.

## Configuration

- `readable_floor_pt`: minimum body font size treated as
  readable (default 14 pt for body, 10 pt for captions/figure
  labels, unless the template specifies its own minima — the
  template's values win).
- `aspect_tolerance`: allowed figure aspect-ratio deviation
  (default 1%).
- `overflow_estimate`: characters-per-line model per
  placeholder width and font size used by the checker
  (conservative: assume the widest glyph mix).
- `contrast_min`: minimum text/background contrast ratio
  flagged by the checker (default 4.5:1 for body text).
- `required_slides`: from the template/spec extraction; never
  hard-coded defaults.

## Resources in this package

- `scripts/check_adaptation.py` — stdlib-only checker: reads a
  template-spec JSON and a deck-spec JSON; emits the layout-
  mapping plan validation, the rule-by-rule compliance report
  (JSON + Markdown), and per-slide overflow/distortion flags.
  Exit 0 = all rules pass, 1 = failures or residuals present,
  2 = input error.
- `templates/template-spec.template.json`,
  `templates/deck-spec.template.json` — input schemas.
- `samples/` — a compliant adaptation and a violating deck
  (wrong aspect ratio, non-theme font, missing required slide,
  shrink-to-fit, stretched figure) with real checker outputs.
- `self-test.md` — recorded validation runs.
