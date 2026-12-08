---
name: paper-to-academic-slides
description: Convert a research paper into an editable, template-faithful academic slide deck with page-level evidence mapping — extract the paper's contribution and argument arc, allocate a slide budget by argument weight under the fixed audience/time/slide-count constraints, give every content slide an assertion title backed by anchored paper evidence (figure/table/section), generate speaker notes that add transitions and anticipated Q&A instead of repeating slide text, inject slides into the provided master/layout template without overwriting its theme, and verify every number on the slides against the paper before rendering previews. Use when turning a paper or research material into a conference/group-meeting talk deck where the main risks are paragraph dumping, figure-number drift, silently altered values, and template breakage.
---

# Paper to Academic Slides — 把论文变成可讲、可核验、可编辑的汇报

## Why structure before slides

A paper is a continuous argument; a talk is a sequence of claims.
The common failure is not "no slides were produced" but a deck that
looks like slides yet cannot enter a real research workflow:
abstract paragraphs pasted in order, a figure number that points
nowhere, a value quietly changed in transit, notes that repeat the
slide text, a template whose footer and colors were overwritten.
This skill therefore inverts the order: extract the paper's
narrative and fact base first, plan slides against that fact base,
and let a checker verify every slide number and evidence anchor
before anything is rendered.

Four working principles, mirroring what the rubric checks:

- **主线成立 (narrative holds)**: slide order follows the paper's
  contribution and argument arc — problem → gap → method →
  results → significance — not paragraph order.
- **证据可溯 (evidence-mapped)**: every content slide carries
  anchors to the paper's figures, tables, sections, or data;
  figure/table numbers resolve to objects that exist.
- **数字不改 (numbers verbatim)**: values, units, method names,
  and conclusion strength on slides match the paper; a schematic
  is never presented as data, others' results never as this
  paper's.
- **模板不破 (template-faithful, editable)**: slides are injected
  into the provided master/layouts; theme, fonts, footers, and
  placeholders survive; the deck opens, plays, and edits in the
  target software, with rendered previews proving it.

## Runtime contract

- **Inputs**: `/input/case.json` (case id, output contract,
  constraints such as audience, talk length, slide-count limit)
  and `/input/task.md`; the source paper and materials under
  `/input/materials/` or as case artifacts (actual PDF — read the
  real file, never assume content from labels); an editable
  template `.pptx` and/or a starting deck when the task provides
  one. Check `environment/resources.yaml` for preinstalled tools
  (e.g. LibreOffice, python-pptx) before choosing the build path.
- **Workspace**: `/app/work/` for the paper-facts file, the slide
  spec, and intermediate builds.
- **Deliverables** under `/app/output/`:
  - `result.json` containing `case_id` (copied from the input),
    every field of the case's `output_contract`, `status`
    (honest: `completed`, or `partial` with the reason),
    `uncertainties`, and `sources` (the slide→evidence summary);
  - `deck.pptx` — the editable presentation (template-injected
    when a template is provided);
  - `evidence_map.json` / `.csv` — page-level evidence mapping:
    slide → assertion → paper anchor (figure/table/section/page);
  - `outline.md` and `speaker_notes.md` — the talk outline and
    the notes document (also embedded as PPTX notes);
  - `previews/` — rendered PDF/PNG previews when a renderer is
    available, otherwise per-slide SVG previews, with the render
    status recorded in `build_report.json`;
  - `build_report.json` — validation result, template/layout used,
    render record, file hash, and change record (what was adapted
    from the starting deck/template, if any).
- **Provisional result early**: as soon as a first complete spec
  validates, build the deck and write `result.json`, then improve
  in place. A timed-out run must still leave an openable deck.
- **Honesty**: never fabricate paper content, figures, values, or
  a successful render. Missing material is reported as missing;
  a partial deck names its limits.

## Step 1 — Extract the narrative and the fact base

Read the actual paper (PDF text layer or provided text; if the PDF
has no text layer, say so and work from what is extractable —
never reconstruct unreadable content). Write two artifacts:

1. **Narrative card** (`/app/work/narrative.md`):
   - one-sentence contribution, in the paper's own terms;
   - the argument arc: problem, gap, method, key results,
     significance, limitations;
   - main conclusions vs supporting details (details go to
     backup slides or notes, not the main line);
   - what the paper does **not** show (untested conditions,
     single-system limits) — these bound every slide claim.
2. **Paper facts** (`/app/work/paper-facts.json`, schema:
   `templates/paper-facts.template.json`): every quantity the
   deck may state (`id`, `label`, `value`, `unit`, `anchor` —
   section/table/figure/page), the figure and table inventory
   (id, caption as given, anchor), and the claim list. Numbers
   are copied verbatim, including uncertainty and conditions
   (e.g. "87.3% at pH 7.0" keeps its pH). If the paper reports
   the same quantity inconsistently, record both values with
   anchors and flag the conflict — slides must surface it, not
   pick silently.

Anything not in the fact base does not exist for this deck.

## Step 2 — Plan slides by argument weight

Write `/app/work/slide-spec.json` (schema:
`templates/slide-spec.template.json`) under the case constraints
(audience, talk minutes, slide budget):

- Allocate slides by **argument weight**, not paper section
  length: the headline result and its mechanism earn slides;
  routine methods compress to one slide or a note.
- Every content slide gets an **assertion title** — a sentence
  the slide proves ("ZC-3 reaches 87.3% removal with k = 0.0341
  min-1"), never a section label ("Results").
- Per slide: ≤6 bullets, each a speakable phrase (≤110 chars by
  default), one message; evidence anchors for every claim;
  `figure_ref`/`table_ref` only to objects in the fact base;
  minutes allocated so the sum fits the talk length.
- Title slide states the contribution; closing slide states
  significance **and** limitations. Backup material (extra
  conditions, full tables) goes after the closing slide or into
  notes, marked as backup.

## Step 3 — Figures and tables: adapt, don't transplant blindly

For each referenced figure/table decide, and record in the spec:

- **Reuse as-is** when legible at slide size; keep its number,
  units, and caption meaning; rewrite the caption for the slide
  (what to look at), citing the paper figure number.
- **Simplify** (crop to the relevant panel, enlarge labels) only
  when the adaptation does not change what the data show; record
  the adaptation in the evidence map note.
- **Redraw as a table/number callout** when the figure is a dense
  multi-panel or a schematic; label schematics as schematics —
  never let a diagram read as measured data.
- If a figure cannot be extracted (image-only PDF, missing
  asset), the slide states the result numerically from the fact
  base and the evidence map marks the figure as not embedded —
  never substitute a different figure.

## Step 4 — Speaker notes that add, not repeat

Notes are generated separately from slide text. Each content
slide's notes contain: the spoken line (what to say beyond the
bullets), the transition to the next slide, the emphasis point,
and anticipated questions with answers grounded in the paper
(each answer anchored). The checker flags notes that mostly
repeat the bullets. Notes are embedded in the PPTX notes slides
and also delivered as `speaker_notes.md`.

## Step 5 — Build into the template, then verify

```
python3 scripts/build_deck.py inspect TEMPLATE.pptx
python3 scripts/build_deck.py validate slide-spec.json paper-facts.json
python3 scripts/build_deck.py build slide-spec.json paper-facts.json /app/output --template TEMPLATE.pptx
```

- `inspect` inventories the template: slide size, layouts and
  their placeholders, theme fonts/colors, existing slides. Use
  it to choose layouts and to respect placeholder/font/footer
  rules; long titles and dense tables are planned against the
  actual layout, not hoped for.
- `validate` checks, mechanically: assertion titles present and
  non-generic; bullet count/length; evidence anchors resolve to
  the fact base; figure/table refs exist; **every number on
  slides (titles, bullets, Q&A answers) matches a paper
  quantity**; slide budget and time allocation; notes present
  and non-repetitive. Fix error-class findings by returning to
  the paper or the spec — never by editing the checker.
- `build` injects slides into a copy of the template (existing
  template slides removed, master/theme/layouts preserved,
  slides bound to a title+body layout, notes slides attached),
  or writes a minimal 16:9 deck when no template is provided.
  It emits the evidence map, outline, speaker notes, per-slide
  SVG previews, and — when LibreOffice is on PATH — a rendered
  PDF + PNG previews. Inspect the previews: overflowing titles,
  cramped bullets, or broken glyphs send you back to the spec
  (shorten, split, or change layout), then rebuild.
- If `python-pptx` is available in the runtime it may be used
  for richer layout work (native tables, image placement); the
  bundled stdlib builder is the fallback and the validator
  either way. Record which path produced the deck.

## Step 6 — Final fidelity pass

Before delivery, re-read the rendered previews against the
paper: headline numbers, units, method names, figure numbers in
captions, and conclusion strength. Confirm the evidence map
covers every content slide, the closing slide's limitations
match the paper's, and `result.json` reports the render status
truthfully (rendered with which engine, or SVG-only with the
reason).

## Defect taxonomy (what this skill prevents)

| Defect | Signature | Prevention |
|---|---|---|
| Paragraph dumping | Slide text = pasted abstract/body paragraphs | Assertion titles + bullet limits; paragraph-bullet warning |
| Section-label titles | "Results", "Methods" as slide titles | Generic-title error in validator |
| Figure-number drift | Slide cites Fig. 9; paper has no Fig. 9 | Figure/table refs resolved against fact base |
| Altered value | 83.7% on slide, 87.3% in paper | Number-fidelity check on every slide number |
| Schematic as data | Diagram presented as measured result | Figure adaptation rules; schematics labelled |
| Others' results as ours | Baseline literature values claimed as this paper's | Fact base separates paper results from cited work |
| Missing evidence | Claim slide with no paper anchor | Missing-evidence error; evidence map completeness |
| Notes repeat slides | Notes = bullets retyped | Notes-overlap warning; notes generated separately |
| Template breakage | Footer/colors/fonts overwritten; deck won't open | Template injection preserving master/theme; render previews |
| Overflow | Long title/bullets spill or shrink to unreadable | Length limits + preview inspection loop |
| Time/slide overrun | Deck exceeds budget or talk length | Budget error; time-allocation warning |
| Hidden limitations | Closing slide omits paper's stated limits | Narrative card records what the paper does not show |

## Failure handling

- **Template placeholders insufficient** (no title+body layout,
  exotic master): inspect output names what exists; fall back to
  the closest layout, or build minimal and report the template
  limitation in `uncertainties` — never silently restyle the
  template's theme.
- **Figure not extractable** (scanned PDF, missing asset): state
  results numerically from the fact base; mark the figure
  not-embedded in the evidence map.
- **Formula as image**: transcribe only what is legible; if a
  formula cannot be read reliably, present its role in words
  and flag the transcription as uncertain.
- **Encrypted/corrupt PDF or template**: report the failure
  class in `status: partial`, deliver the spec, outline, and
  evidence map from whatever material was readable.
- **Font missing at render**: previews will show substitution;
  record it, prefer theme fonts, and note the target-machine
  font requirement in `build_report.json`.
- **Slide count over limit**: merge supporting slides into
  backup or notes; never shrink fonts to fit — the budget is a
  hard constraint from the case.
- **Starting deck provided (edit/adapt task)**: inventory its
  slides first, keep its structure where it serves the argument,
  and record every change (kept / rewritten / removed / added)
  in `build_report.json`.
- **Paper longer than the talk**: the narrative card decides
  what is main-line; omitted results are listed as omitted in
  `uncertainties`, not silently dropped.

## Configuration

- `max_bullets` (default 6), `max_bullet_chars` (110),
  `max_title_chars` (120): slide density limits; tighten for
  large-audience talks, never loosen to cram.
- Talk constraints (`audience`, `talk_minutes`, `slide_budget`)
  come from the case; the spec carries them and the validator
  enforces them.
- Language: follow the task (deck language = talk language);
  numbers, units, and figure numbers are language-invariant.
- Footer text comes from the template/case (venue, author);
  the builder appends slide numbers.

## Resources in this package

- `scripts/build_deck.py` — stdlib-only template inspector,
  spec validator, PPTX builder (template injection or minimal
  deck), evidence-map/outline/notes generator, SVG + optional
  LibreOffice rendering. Exit 0 = clean, 1 = validation errors,
  2 = bad input.
- `templates/slide-spec.template.json`,
  `templates/paper-facts.template.json` — input schemas.
- `sample/` — a worked sample: a synthetic paper excerpt
  (labelled as such), its fact base, a defective spec (planted
  value change, generic title, missing evidence, phantom
  figure), the validator output on it, and a clean spec with
  built outputs. Samples are illustrative only; they are not
  case answers.
