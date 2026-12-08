---
name: series-figure-style-unification
description: Unify assets and visual style across a series of scientific figures — extract style tokens (palette, fonts, stroke, icon shapes) from reference figures into a reusable style configuration, map each recurring object to one canonical asset, regenerate or restyle every figure from that configuration while preserving scientific content (labels, node counts, layout orientation), and verify consistency programmatically. Use when a set of related figures must look like one series and new/replaced figures must keep following the same rules.
---

# Series Figure Style Unification — 系列图素材复用与风格统一

## Inputs

Case input (`/input/case.json`, `task.md`): a set of existing or
to-be-added figures, object descriptions, available assets,
reference figures or explicit style requirements. Scientific
meanings, required assets and reference visuals are given by the
input — never invent scientific content.

## Core idea

Consistency is a configuration problem, not a per-figure drawing
problem. Freeze the style once into a machine-readable
configuration, map every recurring object to exactly one canonical
asset, generate every figure from that configuration, and verify
the outputs against it. New or replaced figures re-run the same
pipeline with the same configuration — that is what makes the
rules reusable.

## Workflow

1. **Inventory.** List every figure, every object/stage it
   contains, its labels (verbatim), node/element counts, and
   layout orientation. This inventory is the preservation
   contract: content, counts and orientation must survive
   restyling unchanged.
2. **Extract style tokens** from the reference figure(s) or the
   stated style requirements into `style_config.json`:
   - palette: named colors with exact hex values per role
     (primary, secondary, accent, background, text, muted);
   - typography: font family stack, sizes per role (title, label,
     annotation), weights;
   - geometry: stroke widths, corner radius, icon canvas size,
     spacing unit;
   - object rendering: one canonical drawing per recurring
     object (shape primitives + colors), stored as reusable SVG
     symbols (`<symbol>`/`<defs>`), never redrawn freehand per
     figure.
   Where references disagree, the designated reference figure
   wins; record the decision in the config notes.
3. **Build the asset mapping** (`asset_mapping.json`): object →
   canonical asset ID → figures/stages where it appears. Every
   occurrence of the same object in every figure must resolve to
   the same asset ID. Assets supplied by the case are used as-is
   (referenced, not re-drawn); missing assets are created once as
   canonical symbols and added to the mapping.
4. **Generate figures** as editable SVG from the configuration:
   - instantiate canonical symbols via `<use>` with the mapped
     asset IDs; apply palette/typography tokens by role, never
     ad-hoc hex values;
   - place labels verbatim from the inventory (no rewording, no
     translation drift, no dropped annotations);
   - keep each figure's layout orientation and node counts from
     the inventory;
   - export a PNG preview per figure when the case requires it
     (render from the same SVG so preview and editable source
     cannot diverge).
   If the case explicitly requires image-model generation, use
   the canonical asset renders as reference images with the style
   tokens written into the prompt, then still run step 5; SVG
   regeneration is preferred whenever the content is diagrammatic
   because it guarantees token compliance.
5. **Verify programmatically** (bundled `verify_series.py`):
   - every figure's SVG uses only palette hex values from the
     config (plus black/white/none);
   - font-family attributes match the config stack;
   - every mapped object occurrence references its canonical
     asset ID;
   - label texts match the inventory verbatim; node counts and
     orientation match;
   - output files exist and parse.
   Fix violations in generation, not in the report; re-verify
   until clean or report the remaining violations honestly.
6. **Deliver**: unified figure files (SVG + PNG previews where
   required), `style_config.json`, `asset_mapping.json`, and
   `result.json` with `case_id` and every output_contract field,
   including honest status and limitations. Save under
   `/app/output/`; write an honest partial result early, then
   improve within budget (64 requests / 900 s).

## Hard rules

- Scientific content is preserved, never improved: no relabeling,
  no added/removed nodes, no reorientation, no "fixing" data.
- One object, one canonical asset, everywhere. If two references
  draw the same object differently, pick the reference figure's
  version and note the choice.
- No ad-hoc colors or fonts outside the config; a needed new
  token is added to the config first, then used.
- Deliver generated files, not suggestions. A style guide without
  regenerated figures does not satisfy the case.
- Do not claim image-model outputs were verified beyond what
  step 5 actually checked.

## Bundled resources

- `style_config.template.json` — token schema to fill per case.
- `verify_series.py` — palette/font/asset/label/count verifier.
- `self-test.md` — recorded verification on a two-figure sample
  series, including violations the verifier caught.
