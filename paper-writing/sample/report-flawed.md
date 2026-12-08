# Manuscript consistency report

- Draft: `sample/draft-flawed.md`
- Manifest: `sample/manifest.json`
- Errors: 6  Warnings: 7  Placeholders: 1

## Errors (must fix)

- (numeric_mismatch) Quantity 'degradation_efficiency' reported as 83.7 but manifest value is 87.3 (matched: 'degradation efficiency of 83.7') [Abstract, line 5]
- (numeric_mismatch) Quantity 'n_runs' reported as 102.0 but manifest value is 120 (matched: '102 independent runs') [Methods, line 13]
- (unresolved_citation) Citation [wang2022] is not in the manifest reference list (phantom or reconstructed reference) [Introduction, line 9]
- (phantom_reference_entry) Reference list entry [wang2022] is not in the manifest reference list [References, line 35]
- (missing_section) Required section 'Data availability' is absent from the draft
- (undeclared_figure_table) Text mentions Table 3, which is not in the manifest [Results, line 17]

## Warnings (review)

- (untraceable_number) Number 83.7 matches no manifest quantity; verify it comes from the materials or add it to the manifest with its source [Abstract, line 5]
- (untraceable_number) Number 102 matches no manifest quantity; verify it comes from the materials or add it to the manifest with its source [Methods, line 13]
- (untraceable_number) Number 37 matches no manifest quantity; verify it comes from the materials or add it to the manifest with its source [Discussion, line 21]
- (uncited_reference) Reference [park2021] is in the manifest but never cited in the draft
- (reference_field_missing) Reference [chen2021] lacks field(s) venue in the provided materials; flag for the author, do not reconstruct
- (term_variant) Non-canonical term 'photo-catalyst' used; canonical form is 'photocatalyst' [Methods, line 13]
- (unmentioned_figure_table) Figure 2 is declared in the manifest but never mentioned in the draft text

## Placeholders (author input needed)

- (placeholder) Placeholder '[AUTHOR: confirm funding grant number]' awaits author input [Funding, line 29]
