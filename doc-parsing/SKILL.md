---
name: literature-document-parsing
description: Parse a research PDF or extracted document text into faithful structured form — reconstruct multi-column reading order with gutter detection (full-width blocks as separators, column-major order, column switches break paragraphs), strip running headers/footers/page numbers with a logged audit trail, join hyphenated line breaks with each join recorded, detect title/authors/affiliations/abstract/keywords, multi-level section hierarchy, tables with columns/rows/units including cross-page continuations, figure captions linked to in-text references, numbered formulas with their symbols preserved, footnotes and supplementary pointers, and a parsed reference list (authors/year/title/venue/DOI). Every element is anchored to {page, line_start, line_end, block}; garbled lines, missing pages and empty (scanned) pages are flagged as damage and never reconstructed by guessing. Ships a standard-library fallback PDF text extractor for PDFs without a usable text layer and a validation report (required fields, anchor coverage, reference parse rate). Use when a paper must become machine-usable structure whose every piece can be traced back to its page and block — 提得全、排得对、拆得清、核得回.
---

# Literature Document Parsing — 文献文档解析

## Runtime contract (read first)

- Inputs live under `/input/`: `case.json`, `task.md`, and the
  document material itself — for this topic the **actual PDF**
  (no pre-extracted answer layer), or extracted text / HTML /
  structured files as provided. Read the actual files; never
  infer content from file names or labels.
- Work under `/app/work/`. Deliver under `/app/output/`:
  - `result.json` — `case_id` + every field the case's
    `output_contract` requires + `status`, `evidence`,
    `uncertainties`. The structured parse (below) is the main
    result payload.
  - `document.structured.json` — the full parse per
    `templates/document-schema.json` (metadata, sections,
    tables, figures, formulas, footnotes, references,
    stripped-material log, damage list, validation).
  - `document.md` — a human-readable rendering of the parse
    (sections, tables as Markdown, references) for inspection.
  - the intermediate line layer you parsed from
    (`*.layout.json` or paged text), so a reviewer can re-run
    the parser and reproduce every anchor.
- Write a provisional `result.json` early (case_id + contract
  fields + status + what is still missing), then improve it.
  **Never fabricate missing text, page numbers, table cells,
  formula symbols, or reference fields.** Unreadable material
  is reported under `damage[]` with its anchor; a partial
  parse names its limits per page and per element type.
  Save honest partial deliverables early; improve
  incrementally within budget.

## The contract

1. **Faithful first, structured second.** The parse preserves
   the document's own words. Normalization is limited to
   whitespace collapsing and logged hyphenation joins; wording,
   numbers, symbols and reference strings are never "corrected"
   from outside knowledge.
2. **Reading order is reconstructed, not assumed.** For
   layout input, multi-column pages are read column-major:
   the gutter is detected from narrow lines' x-clusters
   (median edges, robust to centered titles/authors), lines
   crossing the gutter (titles, abstracts, full-width blocks)
   act as separators, and a column switch breaks the
   paragraph. Without coordinates (paged text), order is
   taken as-is and the validation report says so.
3. **Nothing is silently deleted.** Running headers, footers
   and page numbers are stripped only when they sit in the
   margin zones (top/bottom 8%) and repeat across pages (or
   match the page-number pattern); every stripped line is
   logged with page, kind and reason.
4. **Every element is anchored.** Sections, paragraphs,
   tables, figures, formulas, footnotes and references carry
   `{page, line_start, line_end, block}` into the ordered
   line layer. An element without an anchor is a defect;
   anchor coverage is computed and reported.
5. **Damage is reported, never repaired by guessing.**
   Garbled lines (replacement/control characters, symbol
   soup), missing pages in the sequence, and empty pages
   (no extractable text — the scanned/image-only signature)
   are flagged with kind, detail and anchor. The garbled
   text itself is preserved verbatim so a human can see
   exactly what failed.
6. **Tables keep their structure.** Caption, column headers,
   row cells and header units are extracted as data, not
   flattened into prose. A "Table N (continued)" caption
   appends its rows to table N with `continued_from` set.
   In-text mentions ("Table 1 shows…") are not captions:
   a caption needs punctuation/double-space after the
   number, or a following row block.
7. **Figures and formulas are structural elements.** Figure
   captions are captured and linked to in-text references
   ("Fig. 1" mentions in paragraphs). Numbered formulas are
   captured verbatim with their equation number and the math
   symbols present; scientific meaning is out of scope.
8. **References are parsed, with parse status.** Each entry
   keeps its verbatim `raw` string plus authors/year/title/
   venue/DOI where extractable, and a `parse_status`
   (`full` / `partial` / `raw_only`). A garbled entry stays
   `raw_only` — fields are never invented to fill the schema.
9. **The result validates itself.** The validation block
   reports required-field presence (title, authors,
   abstract, sections, references), anchor coverage,
   reference parse rate, hyphenation-join count, damage
   count and warnings. A parse that cannot validate a field
   says so instead of emitting a confident-looking empty.

## Output schema

`document.structured.json` follows
`templates/document-schema.json` (schema_version 1.0):

- `source` — input file, page count, extraction mode/tool
- `metadata` — title, authors, affiliations, abstract,
  keywords, DOI (each with anchors where applicable)
- `sections[]` — `{id, level, number, title, anchor,
  paragraphs[{id, text, joins, anchor}]}`; level 0 is
  front matter before the first detected heading
- `tables[]` — `{id, number, caption, columns, rows, units,
  notes, continued_from, anchor}`
- `figures[]` — `{id, number, caption, in_text_refs, anchor}`
- `formulas[]` — `{id, number, text, symbols, anchor}`
- `footnotes[]`, `supplementary[]`, `references[]`
- `stripped[]` — every removed margin line with reason
- `damage[]` — `{page, kind, detail, anchor}`
- `validation` — required fields, anchor coverage,
  reference parse rate, joins, warnings

## Procedure

1. **Obtain a line layer.** If the input is a PDF:
   - Prefer a coordinate-bearing extraction when the
     environment provides one (any tool that yields lines
     with x/y/size); convert it to the layout JSON shape
     `{pages:[{page,width,height,lines:[{x0,y0,x1,y1,size,
     text}]}]}` (top-left origin, y downward).
   - Otherwise run the bundled fallback:
     `python3 scripts/pdf_text_extract.py INPUT.pdf work/doc.layout.json`
     (stdlib only; FlateDecode streams, Tj/TJ operators,
     Tm/Td positioning). It reports failure honestly for
     encrypted or object-stream PDFs.
   - If only extracted text exists, format it with
     `=== PAGE n ===` markers (one per page, in order) —
     text mode. Column reconstruction is then impossible;
     the validation report states this.
   - If pages yield no text at all (scanned PDF), do not
     invent OCR output: parse what exists, let the empty
     pages surface as `empty_page` damage, and state in
     `result.json` that OCR is required for those pages.
     If an OCR tool is available in the environment, run
     it, keep its per-line confidence, and treat
     low-confidence lines as damage candidates.
2. **Parse.** `python3 scripts/parse_document.py INPUT
   /app/output/document.structured.json --md
   /app/output/document.md` where INPUT is the layout JSON
   or paged text from step 1.
3. **Inspect the validation block.** Check required fields,
   anchor coverage (should be 1.0; anything less names the
   unanchored elements), reference parse rate, and the
   damage list. Spot-check the reading order on one
   multi-column page: read the first paragraph of each
   column in the Markdown rendering and confirm no
   cross-column splicing. Spot-check one table cell and
   one reference against the source page.
4. **Repair only with evidence.** If a heading was missed
   because of an unusual format (e.g. all-caps headings,
   Roman numerals), extend the detection in your working
   copy and re-run — record the adaptation in
   `result.json` under `uncertainties`/change notes. Never
   hand-edit parsed text to match expectations.
5. **Assemble `result.json`** from the parse: contract
   fields answered from the structured result, evidence =
   anchors of the elements each answer rests on, status =
   success / partial (with the damage list summarized) /
   unable-to-judge with reason.

## How the parser works (methods)

- **Margin stripping** — lines in the top/bottom 8% zones
  whose digit-normalized text repeats on ≥2 pages are
  headers/footers; margin lines matching the page-number
  pattern are page numbers. Text mode: repeated first line
  across pages + first/last-line page numbers.
- **Reading order (layout)** — gutter from narrow lines
  (< 50% page width): largest x0 gap splits left/right
  clusters; gutter = midpoint of the clusters' median
  edges (centered author lines cannot drag it into a
  column). Gutter-crossing lines are separators; between
  separators, left column top-to-bottom, then right.
  Column tags propagate to paragraph assembly, where a
  column switch breaks the paragraph.
- **Paragraph assembly** — breaks on blank lines, vertical
  gaps > 1.9× line size, font-size changes ≥ 2pt, heading/
  caption/reference-entry line starts, table-row sequences,
  and column switches. A line ending in "-" followed by a
  lowercase continuation is joined without the hyphen and
  the join is logged (`joins[]`).
- **Structure detection** — numbered headings
  (`2.1 Catalyst preparation`) set level by dot count;
  named headings (Introduction/Methods/…/参考文献） are
  level 1. Title = largest-font lines on page 1 (layout)
  or the lines before the first author-like line (text);
  authors must match a name-list heuristic (initials
  pattern or short capitalized list) so body lines are
  never misread as authors; affiliations match institution
  keywords. Abstract/keywords by their labels. Tables:
  caption pattern + following ≥2-cell lines (cells split
  on tabs/pipes/2+ spaces; units read from header
  parentheses). Figures: `Fig. N` captions (full-word
  "Figure N" requires punctuation, so in-text mentions
  stay references, not captions). Formulas: lines ending
  in `(n)` with math content, or ≥2 math symbols.
  Footnotes: marker-led lines (`* † ‡`). References:
  entries split on `[n]`/`n.` markers, fields extracted
  by year/DOI anchors with per-entry parse status.
- **Damage detection** — replacement characters, control
  characters, or >35% symbol density → `garbled_line`;
  gaps in the page-number sequence → `missing_page`;
  pages with no surviving text → `empty_page`.

## Failure handling

| Situation | Behaviour |
|---|---|
| Encrypted PDF | extractor exits 2; report status unable-to-judge with reason, deliver partial result naming the blocker |
| Scanned / image-only pages | `empty_page` damage per page; parse the rest; state OCR requirement; never fabricate OCR text |
| CID fonts without ToUnicode | garbled lines preserved verbatim + `garbled_line` damage; structure still extracted where legible |
| Object-stream (compressed xref) PDF | fallback extractor may miss streams; prefer an environment extractor; report the limitation |
| Single-column document | no gutter found → plain top-to-bottom order (correct behaviour, not an error) |
| Three+ columns | gutter logic handles the dominant two-column split; extra columns merge by midpoint side — flag in uncertainties if detected |
| Table as image | no text rows follow the caption → table emitted with caption and empty rows + damage note; cells never invented |
| Unusual heading style | extend detection with evidence, re-run, record the adaptation |
| Missing reference section | `references: []`, required-field flag false, stated in status |
| Bad input file | exit 2 with the parse error; no partial JSON written |

## Configuration

No configuration files. Behaviour constants live at the top
of `scripts/parse_document.py` (margin zone 8%, wide-line
and gutter thresholds, garble density 0.35, section-word
list EN+中文） and can be adapted per document family;
record any adaptation in the result's change notes.
Scripts are Python 3 standard library only — no install
step. `scripts/make_sample_pdf.py` regenerates the sample
PDF used in the self-test.

## Limits (stated, not hidden)

- The fallback PDF extractor does not OCR, does not handle
  encrypted or object-stream PDFs, and approximates line
  widths (0.5 × font size per character) — enough for
  column detection, not for pixel-exact geometry.
- Table cell splitting assumes whitespace/tab/pipe-aligned
  text or single-line rows; merged cells spanning rows and
  multi-line cells are approximated and should be
  spot-checked (the anchor makes this cheap).
- Formula capture is verbatim text + symbol inventory, not
  LaTeX reconstruction; sub/superscripts flattened by the
  extractor stay flattened and are visible as such.
- Author/affiliation detection is heuristic; the anchors
  let a reviewer verify or correct it in seconds.
