---
name: evidence-mapped-slide-generation
description: Generate or edit an academic slide deck from provided research materials (paper, results, figures, template deck) with page-level evidence mapping — the paper's main line is extracted before any slide is designed, every slide carries an assertion title and a traceable mapping to the paper section/figure/table/data it comes from, numbers and chart values are copied from sources never rounded from memory, template masters/layouts/fonts are respected rather than overwritten, edits to existing decks are diagnosed slide by slide with a change log and rollback-safe versioning, and the exported deck is render-checked for overflow, font substitution, and cropped images before delivery. Use when turning research materials into a presentation, or revising an existing academic deck, where the main risks are pasted paragraphs, invented or mis-copied numbers, placeholder charts, broken templates, and exports that collapse.
---

# Evidence-Mapped Slide Generation — 组织页面，也保留证据映射

## Why the main line comes before the slides

The expensive failures in academic decks are not aesthetic. They are
a number on slide 7 that the paper never reported, a chart redrawn
from imagination, a methods slide that describes steps the study
did not take, and an export where half the text falls off the page.
All four are created when slide-making starts before the source has
been understood. This skill therefore inverts the order: extract
the paper's main line and build the evidence map first; design
slides second; and verify the rendered export last, slide by slide,
against the sources.

Four working principles, mirroring what reviewers of a deck check:

- **讲得清 (narratable)**: the deck tells one story — question,
  approach, findings, limits — in the order the audience needs it,
  within the time budget.
- **对得上 (traceable)**: every number, chart, caption, and claim
  on every slide maps to a paper section, figure, table, or data
  file. Nothing is rounded from memory; nothing is invented.
- **改得动 (editable)**: the deck is a real editable file built
  on the provided template's masters/layouts, so the author can
  keep editing it without fighting overwritten styles.
- **导得出 (export-safe)**: the exported render (PDF/PNG preview)
  is inspected; overflow, font substitution, and cropped images
  are found and fixed before delivery, not by the audience.

## Runtime contract

- **Inputs**: `/input/case.json` (case id, output contract,
  embedded constraints) and `/input/task.md` (the presentation
  task: audience, time budget, slide-count limits, language,
  template requirements); materials under `/input/materials/` or
  as case artifacts — the paper or research materials, figures
  and data tables, the template deck or master file, and for
  edit/adapt tasks the starting deck. Read the actual files;
  never assume content from file names or labels. Check
  `environment/resources.yaml` (or the runtime's tool list) for
  the presentation tooling actually available before promising
  a format.
- **Workspace**: `/app/work/` for the main-line extraction, the
  deck spec, evidence map drafts, and intermediate renders.
- **Deliverables** under `/app/output/`:
  - `result.json` containing `case_id` (copied from the input),
    every field of the case's `output_contract`, `status`
    (honest: `completed`, or `partial` with the reason),
    `uncertainties`, and `sources`;
  - the editable deck itself (`deck.pptx` when presentation
    tooling is available in the runtime; if it is not, deliver
    the complete `deck-spec.json` plus rendered slide previews
    and state plainly in `status` that pptx assembly is pending
    tooling — never claim a pptx exists when it does not);
  - rendered previews of every slide (`previews/slide-01.png`,
    … or a single `deck.pdf`) so the deck can be inspected
    without opening the editor;
  - `evidence_map.json` / `.md` — per slide: assertion, source
    locations (paper section / figure / table / data file +
    row), numbers used with their source values;
  - `speaker_notes.md` — per-slide talk track with timing;
  - `deck_check_report.json` / `.md` — validator output;
  - `change_log.md` — for generation: design decisions; for
    editing: per-slide before/after changes with reasons, and
    the version record (what this version supersedes, how to
    roll back).
- **Provisional result early**: as soon as a first complete deck
  spec and render exist, write `result.json` and the artifacts,
  then improve in place. A timed-out run must still leave an
  honest, usable deck.
- **Honesty**: never fabricate results, numbers, charts,
  citations, or checks. If a figure's data cannot be recovered,
  the slide cites the original figure; it never shows an
  invented curve. If a verification step could not run, say so.

## Step 1 — Extract the main line (before any slide)

Read every provided material and write `/app/work/mainline.md`:

- **Research question** in one sentence, as the paper states it.
- **Approach**: design/method compressed to what the audience
  needs to judge the findings (not the full protocol).
- **Findings**: each result with its exact value, unit, sample
  size, uncertainty, and source location (section, figure,
  table, data file). Negative/null results included.
- **Limitations**: as the paper states them, plus scope limits
  visible in the materials.
- **Figures and tables inventory**: what each shows, its caption
  as given, whether underlying data is provided (redrawable) or
  only the image exists (cite-only), and its resolution/legibility
  at slide size.
- **Task constraints**: audience, time budget, slide-count
  limits, language, template/master requirements, required
  slides (title, acknowledgements, references…).
- **Gaps and conflicts**: results the task asks to present but
  materials do not contain; numbers that disagree between
  materials (record both, with sources — never silently pick).

Anything not in the main-line extraction does not go on a slide.

## Step 2 — Plan the deck: roles, order, time

Write the deck plan in `/app/work/deck_plan.md` before building:

- **Narrative arc**: question → approach → findings (in the order
  that builds the argument, which is often not paper order) →
  interpretation → limitations → take-home. Each slide gets one
  narrative role; a slide with two roles becomes two slides.
- **Assertion titles**: every content slide's title states its
  point ("Removal reaches 92% at neutral pH"), not its topic
  ("Results"). If a slide's assertion cannot be written, the
  slide is not ready.
- **Figure order**: decide which figures earn a slide, which are
  backup, which are dropped; a figure shown must be readable at
  projection size (recreate simplified charts from data when
  provided; cite-only figures are enlarged/cropped for legibility
  without altering data ink, and the crop is disclosed in notes).
- **Time budget**: allocate minutes per slide summing to the
  task's limit with buffer; slide count follows from the budget
  (≈1 content slide per 1–1.5 minutes), not from how much
  material exists. Material that does not fit goes to backup
  slides after the closing slide, labelled as backup.
- **Audience calibration**: depth of method detail, terminology
  glossing, and language follow the stated audience (advisor,
  reviewers, peers, funders) — the same findings, different
  compression. Terminology and symbols stay identical to the
  paper's.

## Step 3 — Build the deck spec (the checkable source of truth)

Represent the deck as `/app/work/deck-spec.json` (schema:
`templates/deck-spec.template.json`) before touching any
presentation file. The spec is what the validator checks and what
the pptx assembly consumes:

- deck level: title, audience, time budget, template reference
  (master/layout names, theme colors, font families and size
  floors), slide size;
- per slide: `role` (title / agenda / content / figure / table /
  section / backup / closing), assertion `title`, `bullets`
  (each with optional `evidence` refs), `figure` (source id,
  redrawn-from-data or cite-original, caption), `table`,
  `speaker_notes`, `minutes`, `evidence` (list of source
  anchors: `{source, location, values}` — the numbers this
  slide states and where each comes from), `layout` (template
  layout name), declared colors/fonts if they deviate (they
  should not).

Rules the spec enforces:

- **One focal element per slide**: one chart, one table, or one
  short bullet set. Two charts competing on one slide means the
  slide is split.
- **Bullets are assertions, not paragraphs**: ≤6 bullets, each
  ≤ ~90 characters (CJK ≈ ≤45 chars) as a working ceiling; a
  bullet that needs a paragraph becomes speaker notes.
- **Numbers verbatim**: values copied from the main-line
  extraction with units; rounding only to the source's own
  precision, and the evidence map records source value → slide
  value whenever they differ in form.
- **Charts from data**: when data is provided, rebuild the chart
  from the data (honest axes: bar baselines at zero, labelled
  scales, uncertainty shown when the source reports it); when
  only an image exists, embed the original image and caption it
  as the paper's figure — never trace or approximate it into a
  "similar" chart.
- **Template fidelity**: use the template's layouts, theme
  colors, fonts, and footer; do not restyle slides individually.
  If the template lacks a needed layout, use the closest layout
  and record the substitution in the change log.

## Step 4 — Assemble the editable deck

- Probe the runtime tooling first (e.g. `python3 -c "import pptx"`,
  LibreOffice presence, per `environment/resources.yaml`).
- **With pptx tooling**: build `deck.pptx` from the template
  file so masters/layouts/theme are inherited, filling layout
  placeholders rather than drawing free-floating text boxes
  wherever the template provides slots. Speaker notes go into
  the notes placeholders. Charts rebuilt from data are embedded
  as images generated from the data file (keep the generation
  script and data reference in the evidence map) or as native
  charts when the tooling supports them reliably.
- **Without pptx tooling**: deliver `deck-spec.json` plus
  rendered previews (HTML/SVG/PNG per slide) that faithfully
  show layout, text, and figures, and state in `status` that
  pptx assembly awaits tooling. A spec + previews package is an
  honest partial deliverable; a fabricated pptx claim is not.
- **Editing an existing deck**: inventory the starting deck
  first (slide count, layouts used, masters, fonts actually
  embedded/referenced, per-slide content). Diagnose before
  editing (Step 6 taxonomy). Edit surgically: change only the
  slides the task touches; never rebuild the whole deck to fix
  one slide; never modify masters/layouts unless the task asks.
  Preserve the author's wording where it is correct; every
  content change lands in the change log with its reason.
  Keep the original file untouched in `/app/work/` as the
  rollback point.

## Step 5 — Validate the spec

Run `scripts/deck_check.py validate deck-spec.json` and fix every
error before assembly is considered done. The checker verifies:

- every content/figure/table slide has an assertion title;
- bullet count and length ceilings; estimated text overflow
  per slide (character-capacity model from font size and box
  geometry declared in the spec);
- font-size floors (title/body/caption minimums);
- contrast ratios for every declared foreground/background
  color pair (WCAG relative luminance; ≥4.5 body, ≥3.0 large
  text);
- evidence coverage: every content slide has ≥1 evidence
  anchor; every number appearing in titles/bullets matches a
  value in that slide's evidence anchors (numbers with no
  source are errors — this is the anti-invention gate);
- chart honesty declarations: bar charts declare zero baseline,
  axes labelled, uncertainty shown or its absence justified;
- slide count vs the task limit; total estimated talk time vs
  budget (word-count based estimate + per-slide overhead);
- figure captions present and figure source ids resolvable
  against the materials inventory in the spec.

Warnings (near-ceiling bullets, tight timing) are triaged in the
change log: fixed, or accepted with a stated reason.

## Step 6 — Render and inspect the export

Rendering is a verification step, not a formality:

1. Export previews (PDF and/or per-slide PNG) from the assembled
   deck with whatever renderer the runtime provides.
2. Inspect every slide's preview against the spec: text inside
   bounds (no overflow past slide edges or placeholder boxes),
   fonts rendered as intended (no silent substitution changing
   metrics), images uncropped and legible, footers/page numbers
   present, colors as themed.
3. Any defect found goes back to the spec (fix the spec, rebuild,
   re-render) — never patch the export by hand.
4. Record in the change log: renderer used, export settings,
   defects found and fixed, and any slide that could not be
   render-verified (with the reason).

If no renderer is available, deliver the spec-level validation
report and state that render inspection is pending; do not claim
the export was checked.

## Defect taxonomy (diagnose with these names)

| Defect | Symptom | Fix |
|---|---|---|
| Pasted paragraph | bullet > ceiling, slide is a wall of text | compress to assertions; move prose to notes |
| Invented/rounded number | slide value ≠ source value | restore source value; evidence map entry |
| Placeholder chart | generic curve, "illustrative" data | rebuild from data or cite original figure |
| Topic title | "Results", "Method" as slide title | rewrite as the slide's assertion |
| Two focal points | chart + dense table + bullets compete | split the slide |
| Template drift | off-theme colors/fonts, missing footer | re-apply layout/theme; remove local overrides |
| Overflow | text past box/edge in render | shorten text or split slide; never shrink below floor |
| Font substitution | metrics change in export | embed/use template fonts; re-render |
| Cropped figure | axes/labels cut in render | re-place with margins; disclose any intentional crop |
| Orphan claim | assertion with no evidence anchor | add anchor or remove the claim |
| Time overrun | estimated minutes > budget | move slides to backup; tighten notes |
| Silent edit | deck changed with no log entry | log it; restore rollback point if unintended |

## Editing workflow (revise / compress / re-audience / translate)

1. Inventory and diagnose the starting deck against the taxonomy;
   write the diagnosis before changing anything.
2. State the edit plan per slide (keep / revise / split / move to
   backup / delete) with reasons tied to the task instruction.
3. Apply edits to the spec (for generated decks) or surgically to
   the file (for foreign decks), preserving masters and untouched
   slides byte-for-byte where the tooling allows.
4. Re-run validation and render inspection on changed slides.
5. `deck_check.py diff before.json after.json` produces the
   per-slide change report; attach it to the change log. Version
   the output (`deck_v2.pptx` or a version field in the spec)
   and record how to roll back to the previous version.

Compression keeps assertions and evidence, drops supporting
detail to notes/backup. Re-audiencing changes depth and glossing,
never the findings. Translation keeps numbers, symbols, figure
references, and terminology mappings consistent, with a glossary
for translated terms recorded in the change log.

## Failure handling

- **Missing figure data** (image only, values not recoverable):
  cite the original figure, caption it as such; do not digitize
  by eye into new numbers. If digitization is unavoidable for a
  redraw, label values as estimates with the method stated —
  and prefer not to.
- **Illegible figure at slide size**: enlarge, crop to the
  relevant panel (disclosed), or move detail to backup with a
  simplified redraw from data; never present an unreadable chart
  as evidence.
- **Template slot shortage** (no layout fits the content): split
  content across slides or use the closest layout + notes; do
  not break the master to force a fit. Record the substitution.
- **Font unavailable in runtime**: use the template's declared
  fallback chain; if none, pick a metric-compatible substitute,
  record it, and re-check overflow after substitution.
- **Slide-count / time overrun**: backup-slide overflow route
  first; cutting findings is the last resort and is logged.
- **Export failure**: deliver the editable file + spec +
  validation report, state the export failure and the error,
  and keep the last good render if one exists.
- **Conflicting source numbers**: the slide shows the value from
  the paper's results (or the task-designated source) and the
  evidence map records the conflict; if the conflict is material
  to the claim, the slide says so.
- **Materials insufficient for the requested talk**: deliver the
  deck the materials support, with an explicit gap list in
  `result.json` (`uncertainties`) naming what is missing.

## Configuration

Checker thresholds live at the top of `scripts/deck_check.py`
and can be overridden per run (`--max-bullets`, `--max-bullet-chars`,
`--min-body-pt`, `--min-title-pt`, `--wpm`, …). Defaults:
bullets ≤6, bullet ≤90 chars, body ≥18pt, title ≥24pt, caption
≥10pt, contrast ≥4.5 (≥3.0 for ≥24pt text), talk pace 130 wpm
plus 20 s per slide overhead. Template-declared values in the
spec (`template.font_floors`, `template.colors`) override
defaults when present — the template is the authority, the
defaults are the fallback.

## Deliverable checklist

- [ ] Main-line extraction exists; every slide traces to it.
- [ ] Every content slide: assertion title + evidence anchors.
- [ ] Every number on slides matches its evidence anchor value.
- [ ] Charts: rebuilt from data or original figure cited; axes
      honest; captions present.
- [ ] Template masters/layouts/theme respected; substitutions
      logged.
- [ ] Validator: zero errors; warnings triaged in change log.
- [ ] Render inspected slide by slide (or pending stated).
- [ ] Speaker notes with timing; total ≤ budget.
- [ ] `result.json` complete; change log + version record
      present; rollback point preserved for edits.
