# Manuscript consistency report

- Draft: `sample/draft-flawed.md`
- Manifest: `sample/manifest.json`
- Errors: 10  Warnings: 21  Placeholders: 1
- Claims: 6/7 written, 6 anchored; unanchored factual sentences: 3

## Derived-number recomputation

- `relative_improvement`: declared 43.1, recomputed 43.11475409836065, tolerance 0.05 — OK

## Quantity values by section (abstract = results = tables)

- `baseline_efficiency` — Results: [61.0]
- `degradation_efficiency` — Abstract: [83.7]; Conclusion: [87.3]; Discussion: [87.3]; Results: [83.7, 87.3]
- `n_runs` — Methods: [102.0]; Results: [120.0]
- `p_value` — Abstract: [0.003]; Results: [0.003]
- `rate_constant` — Abstract: [0.042]; Results: [0.042]
- `relative_improvement` — Results: [48.2]
- `temperature` — Methods: [180.0]

## Unanchored factual sentences (need an anchor or removal)

- [Methods, line 13] Each condition was evaluated across 102 independent runs.
- [Discussion, line 23] The composite also offers a 37% lower treatment cost than the unmodified catalyst, which strengthens its practical appeal.
- [Discussion, line 23] The composite had no effect on solution pH.

## Errors (must fix)

- (caption_number_mismatch) Caption of Figure 1 reports 83.7, which matches no manifest quantity [Results, line 19]
- (declaration_missing) Declaration field 'Data availability' is absent from the draft (write it from the materials or as an [AUTHOR: ...] placeholder)
- (missing_section) Required section 'Data availability' is absent from the draft
- (numeric_mismatch) Quantity 'degradation_efficiency' reported as 83.7 but manifest value is 87.3 (matched: 'degradation efficiency of 83.7') [Abstract, line 5]
- (numeric_mismatch) Quantity 'n_runs' reported as 102.0 but manifest value is 120.0 (matched: '102 independent runs') [Methods, line 13]
- (numeric_mismatch) Quantity 'relative_improvement' reported as 48.2 but manifest value is 43.11475409836065 (matched: 'relative improvement of 48.2') [Results, line 17]
- (numeric_mismatch) Quantity 'degradation_efficiency' reported as 83.7 but manifest value is 87.3 (matched: 'degradation efficiency of 83.7') [Results, line 19]
- (phantom_reference_entry) Reference list entry [wang2022] is not in the manifest reference list [References, line 37]
- (undeclared_figure_table) Text mentions Table 3, which is not in the manifest [Results, line 17]
- (unresolved_citation) Citation [wang2022] is not in the manifest reference list (phantom or reconstructed reference) [Introduction, line 9]

## Warnings (review)

- (abbreviation_not_defined) Abbreviation 'MB' is first used without its expansion 'methylene blue' [Introduction, line 9]
- (absence_overclaim) Absence claim without a declared equivalence margin; non-significance is not evidence of no effect: "The composite had no effect on solution pH." [Discussion, line 23]
- (abstract_missing_element) Abstract states no method/design element (design, sample, or measurement); add one sentence from the Methods facts [Abstract]
- (caption_missing) Figure 2 is declared in the manifest but the draft carries no caption line for it
- (caption_missing) Table 1 is declared in the manifest but the draft carries no caption line for it
- (caption_number_not_supported) Caption of Figure 1 reports numbers, none of which is a quantity this figure supports [Results, line 19]
- (claim_anchor_not_in_sentence) Claim 'C5' anchor quantity:relative_improvement resolves in section 'Results' but not in the claim's own sentence; move the anchor into the claim sentence [Results]
- (claim_not_written) Claim 'C5' is in the ledger but its keywords do not appear in section 'Results' [Results]
- (duplicate_sentence) Sentence duplicates one at [Conclusion, line 27]: "The composite photocatalyst degrades methylene blue efficiently under visible light, with a degradation efficiency of 87" [Conclusion, line 27]
- (hedge_stacking) Sentence stacks 4 hedges; one hedge calibrated to the evidence reads stronger: "The composite may possibly suggest a potentially promising direction for dye wastewater treatment." [Discussion, line 23]
- (reference_field_missing) Reference [chen2021] lacks field(s) venue in the provided materials; flag for the author, do not reconstruct
- (rq_not_stated) Research question 'RQ1' keywords do not appear in the introduction; the aim must be stated where the reader can find it [Introduction]
- (term_variant) Non-canonical term 'photo-catalyst' used; canonical form is 'photocatalyst' [Methods, line 13]
- (unanchored_claims) 3 factual sentence(s) carry no evidence anchor (no citation, no manifest quantity, no ledger claim); see claim_audit.unanchored_sentences in the JSON report
- (uncited_reference) Reference [park2021] is in the manifest but never cited in the draft
- (unmentioned_figure_table) Figure 2 is declared in the manifest but never mentioned in the draft text
- (untraceable_number) Number 83.7 matches no manifest quantity; verify it comes from the materials or add it to the manifest with its source [Abstract, line 5]
- (untraceable_number) Number 37 matches no manifest quantity; verify it comes from the materials or add it to the manifest with its source [Discussion, line 23]
- (untraceable_number) Number 102 matches no manifest quantity; verify it comes from the materials or add it to the manifest with its source [Methods, line 13]
- (untraceable_number) Number 48.2 matches no manifest quantity; verify it comes from the materials or add it to the manifest with its source [Results, line 17]
- (untraceable_number) Number 83.7 matches no manifest quantity; verify it comes from the materials or add it to the manifest with its source [Results, line 19]

## Placeholders (author input needed)

- (placeholder) Placeholder '[AUTHOR: confirm funding grant number]' awaits author input [Funding, line 31]
