---
name: artwork-export-preflight
description: Export a matplotlib figure to a journal production spec (TIFF/PDF/EPS with exact physical size, dpi, color mode, compression, fonts, line widths) and preflight the exported file by reading it back — every measured value in preflight.json comes from the real file. Use when a figure script plus a requirements JSON must become a submission-ready file with a truthful preflight report.
---

# Artwork Export & Preflight — 规范导出与文件检查

## Inputs

- Requirements JSON: `file_name`, `format` (tiff/pdf/eps), physical
  size (`width_mm`/`height_mm`, or cm/inch), `dpi`, `color_mode`
  (rgb/cmyk/grayscale), `compression` (tiff), `font`, `transparent`,
  `min_linewidth_pt`, `max_file_size_kb`.
- Figure script providing `make_figure()` → matplotlib Figure.
- Runtime call: `export_artwork.py <requirements.json> <figure_script.py> <output_dir>`
  (script bundled with this skill).

## Workflow

1. **Read the requirements first.** Extract every numeric target
   before touching the figure. Missing fields fall back to:
   dpi 300, compression lzw (tiff), color_mode rgb.
2. **Apply requirements to the figure**: set physical size in
   inches (mm ÷ 25.4), set the required font family on all text
   (tick labels, axis labels, title, legend), raise any line or
   spine thinner than `min_linewidth_pt` to that minimum.
3. **Export with format-specific care**:
   - TIFF: save at target dpi with the required PIL compression
     (`tiff_lzw`/`tiff_deflate`/`jpeg`/raw); then enforce the color
     mode on the raster itself — RGBA→RGB flattened on white when
     rgb and not transparent, convert to CMYK or L when required —
     and rewrite with the dpi tag set. Never fake resolution by
     editing the dpi tag or upscaling: pixel dimensions must equal
     physical size × dpi from the actual render.
   - PDF: set `pdf.fonttype = 42` so fonts embed as TrueType
     (subset), keep vector content vector, respect transparency.
   - EPS: export via the PostScript backend; note transparency is
     rendered opaque there — record that limitation if the spec
     asked for transparency.
4. **Preflight by reading the exported file back** (never from
   memory of what was requested):
   - TIFF (PIL): pixel width/height, dpi tag, color mode,
     compression tag (259), readability (full load).
   - PDF: `%PDF` header, MediaBox → physical mm, embedded font
     programs (`/FontFile*` present), page objects present.
   - EPS: `%!PS` header, `%%BoundingBox` → physical mm, font
     embedding markers.
   - All: file size in KB.
5. **Write `preflight.json`**: per check `required`, `measured`,
   `pass`; summary `all_pass`. Tolerances: pixel dimensions ±2 px
   (rounding), dpi ±1, PDF/EPS physical size ±1 mm.
6. **Fix-and-retry loop**: if any check fails, fix the cause in
   the export step (not the report) and re-export + re-measure,
   at most 3 rounds. Typical fixes: RGBA flattening, fonttype 42,
   compression mapping, size rounding. If still failing, deliver
   the file with `all_pass: false` and name the failed checks —
   never edit measured values to pass.
7. **Write `result.json`** per the platform contract: include
   `case_id` from the input, output file name, preflight summary,
   status (completed/partial), and honest notes. Save outputs
   under `/app/output/`.

## Integrity rules

- Measured values must come from the actual exported file. If a
  property cannot be measured with available tools, mark the
  check `measured: null, pass: false` with a note — do not guess.
- Never claim compatibility with external software (Illustrator,
  journal systems) that was not actually run.
- Never present dpi-tag edits or interpolation as restored native
  resolution.
- Edge-clipping guard: keep `bbox_inches` unset (exact physical
  size wins over tight cropping); if labels would clip at the
  required size, adjust subplot params/font sizes within the
  figure and re-export, recording the adjustment.

## Bundled resources

- `export_artwork.py` — the export + preflight script (steps 2–6).
- `self-test.md` — recorded verification on a sample figure for
  TIFF/PDF/EPS, including two real failures found and fixed.
