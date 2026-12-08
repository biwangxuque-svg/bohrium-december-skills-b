# Self-test — 文献文档解析 (literature-document-parsing)

All samples are synthetic, built for this package. They are
interface demonstrations, not formal-case results. Commands
were run from the package root; outputs below are real.

## Sample 1 — paged text (structure, tables, damage)

Input: `sample/sample-paper.txt` — a 3-page synthetic paper
(pages 1, 2, 4; page 3 deliberately absent) with running
headers, hyphenated line breaks, a numbered formula, a
table, a figure caption, a footnote, a supplementary
pointer, and 4 references (one deliberately garbled).

```
$ python3 scripts/parse_document.py sample/sample-paper.txt \
    sample/sample-paper.structured.json --md sample/sample-paper.md
mode=text pages=3 sections=7 tables=1 figures=1 formulas=1 refs=4
anchor_coverage=1.0 ref_parse_rate=0.75 damage=2
```

Verified in `sample/sample-paper.structured.json`:

- Metadata: title, authors (`A. Example, B. Sample, C. Demo`)
  and affiliations separated correctly; abstract complete
  with `photo-`/`catalytic` joined to `photocatalytic`;
  keywords split into 3 items.
- Sections: `1 Introduction`, `2 Methods`, `2.1 Catalyst
  preparation`, `2.2 Kinetic model`, `3 Results`,
  `4 Discussion`, `5 Conclusions` — hierarchy levels 1/2
  by dot count.
- Table 1: columns `[Catalyst, Removal (%), k (min-1),
  Band gap (eV)]`, 3 data rows, units `{Removal (%): %,
  k (min-1): min-1, Band gap (eV): eV}`.
- Figure 1: caption captured; the in-text sentence
  "Figure 1 shows the degradation curves" is recorded as
  an in-text reference (1), not mistaken for a second
  caption.
- Formula: `ln(C0/C) = k t (1)` captured with number `1`.
- Footnote `* Corresponding author…` and the supplementary
  pointer recorded as their own element types (the latter
  is not misread as a section).
- References: R1 full (2001, DOI `10.1126/science.1061051`),
  R2 full (2006, no DOI in source → `doi: null`), R3 full
  (2025), R4 `raw_only` (garbled line preserved verbatim,
  no fields invented). Parse rate 0.75.
- Damage: `missing_page 3`, `garbled_line` on page 4 —
  flagged, not reconstructed.
- Stripped: the running header logged on all 3 pages.
- Validation: all required fields true, anchor coverage
  1.0 over 25 elements, hyphenation joins counted,
  text-mode warning stated (no coordinates → reading
  order taken as-is).

## Sample 2 — two-column layout JSON (reading order)

Input: `sample/sample-layout.json` — layout blocks
deliberately interleaved in file order (RIGHT column line
stored before LEFT column line), centered title/authors/
affiliation crossing the gutter, headers/footers/page
numbers in the margin zones.

```
$ python3 scripts/parse_document.py sample/sample-layout.json \
    sample/sample-layout.structured.json
mode=layout pages=2 sections=1 ... anchor_coverage=1.0 damage=0
```

Resulting paragraph order (verbatim from output):

1. `LEFT column line one: titania is a common
   photocatalyst whose wide band gap limits visible-light
   activity. Nitrogen doping narrows the band gap to
   2.9 eV.`
2. `RIGHT column line one: the doped catalyst removed
   92% of methylene blue in 120 min, whereas undoped
   titania removed 41%.`
3. `RIGHT column line two: kinetics followed
   pseudo-first-order behaviour with k = 0.021. …`

Left column is read fully before the right column; the
column switch breaks the paragraph; title/authors/
affiliations are detected from font size and name-list
heuristics (body lines are not misread as authors).
Stripped log: header/footer/pagenum on both pages.

## Sample 3 — real PDF end-to-end (fallback extractor)

```
$ python3 scripts/make_sample_pdf.py /tmp/sample.pdf
wrote /tmp/sample.pdf (1247 bytes)
$ python3 scripts/pdf_text_extract.py /tmp/sample.pdf \
    sample/sample-pdf.layout.json
pages=2 lines=13
$ python3 scripts/parse_document.py sample/sample-pdf.layout.json \
    sample/sample-pdf.structured.json
mode=layout pages=2 sections=1 ... anchor_coverage=1.0 damage=0
```

The generated PDF (FlateDecode streams, Tm positioning,
two columns on page 1) is extracted by the stdlib
fallback and parsed with correct column order:
`LEFT one: titania is a common photocatalyst whose wide
band gap limits visible-light use.` precedes
`RIGHT one: the doped catalyst removed 92% of the dye in
120 min at pH 7.0.` Title detected from font size.

## Negative tests

- Malformed JSON input → exit 2 with the JSON error, no
  partial output written.
- Non-PDF input to the extractor → exit 2
  (`extract failed: not a PDF file`).
- Re-running the parser on sample 1 produces
  byte-identical JSON (deterministic).

## Known limits exercised / not exercised

Exercised: hyphenation joins, margin stripping, gutter
detection with centered front matter, table units,
caption vs in-text-reference discrimination, garbled-line
and missing-page damage, reference parse statuses.
Not exercised: scanned-page OCR (no OCR in stdlib —
reported as `empty_page` damage by design), merged-cell
tables spanning rows, three-column layouts, CID-font
garbling beyond the synthetic garbled line.
