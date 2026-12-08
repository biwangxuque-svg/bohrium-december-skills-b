# Reading notes

## Document: paper-a

### [n001] yield: 63%
- type: claim · origin: paraphrase · confidence: high · verification: verified · tags: #annotation #key-claim
- yield increases from 41% to 63% (anchored: "catalyst X increases the yield from 41% to 63%")
- Anchor: paper-a Abstract — "catalyst X increases the yield from 41% to 63%"
- Link: contradicts → [[n006]] (same metric 'yield' on catalyst X with different anchored values: 63% vs 38%)

### [n002] fouling not quantified - ask about reuse cycles
- type: question · origin: paraphrase · confidence: high · verification: verified · tags: #annotation #to-verify
- fouling not quantified - ask about reuse cycles — anchored claim: "the reaction mixture darkens after 30 minutes"
- Anchor: paper-a Results, last paragraph — "the reaction mixture darkens after 30 minutes"

### [n003] Catalyst X is prepared by impregnation of the support with the precurs
- type: method · origin: paraphrase · confidence: high · verification: verified · tags: #method-step
- Method (2 steps): Catalyst X is prepared by impregnation of the support with the precursor solution (anchored: "Catalyst X is prepared by impregnation of the support with the precursor solution, followed by drying at 120 degrees for 6 hours and")
  1. Catalyst X is prepared by impregnation of the support with the precursor solution
  2. drying at 120 degrees for 6 hours and calcination at 450 degrees for 3 hours
- Applicability: condition C
- Limitations: The effect disappears above pH 9.
- Anchor: paper-a §Abstract ¶2 — "Catalyst X is prepared by impregnation of the support with the precursor solution, followed by drying at 120 degrees for 6 hours and calcination at 450 degrees for 3 hours."

### [n004] mean yield: 63.4%
- type: claim · origin: paraphrase · confidence: high · verification: verified · tags: #key-claim
- mean yield is 63.4% (conditions: condition C) (anchored: "Across five replicate batches, the mean yield with catalyst X under condition C was 63.4% (sd 1.7).")
- Anchor: paper-a §Results ¶3 — "Across five replicate batches, the mean yield with catalyst X under condition C was 63.4% (sd 1.7)."
- Link: contradicts → [[n005]] (same metric 'mean yield' on mean yield with different anchored values: 63.4% vs 41.2%)

### [n005] mean yield: 41.2%
- type: claim · origin: paraphrase · confidence: high · verification: verified · tags: #key-claim
- mean yield is 41.2% (anchored: "Without catalyst the mean yield was 41.2% (sd 2.4).")
- Anchor: paper-a §Results ¶3 — "Without catalyst the mean yield was 41.2% (sd 2.4)."

### [n009] Cross-document position on catalyst X
- type: synthesis · origin: paraphrase · confidence: medium · verification: verified · tags: #key-claim
- On catalyst X, paper-a reports: yield increases from 41% to 63% [n001]; paper-b reports: yield decreases to 38% (conditions: pH 7) [n006]. The two sources disagree on yield: 63% vs 38%.
- Anchor: paper-a Abstract — "catalyst X increases the yield from 41% to 63%"
- Anchor: paper-b Results — "catalyst X decreases the yield relative to the empty reactor"

## Document: paper-b

### [n006] yield: 38%
- type: claim · origin: paraphrase · confidence: high · verification: verified · tags: #annotation #key-claim
- yield decreases to 38% (conditions: pH 7) (anchored: "At pH 7 and 80 degrees in flow, catalyst X decreases the yield relative to the empty reactor (38% versus 44%).")
- Anchor: paper-b Results — "catalyst X decreases the yield relative to the empty reactor"
- Anchor: paper-b §(front matter) ¶2 — "At pH 7 and 80 degrees in flow, catalyst X decreases the yield relative to the empty reactor (38% versus 44%)."

### [n007] part of the feed bypasses the catalyst bed
- type: claim · origin: quotation · confidence: high · verification: verified · tags: #annotation #key-claim
- "part of the feed bypasses the catalyst bed"
- Anchor: paper-b Results — "part of the feed bypasses the catalyst bed"

### [n008] Batch and flow results are therefore not directly comparable without a
- type: claim · origin: paraphrase · confidence: high · verification: verified · tags: #key-claim
- Batch and flow results are therefore not directly comparable without a residence-time correction (anchored: "Batch and flow results are therefore not directly comparable without a residence-time correction.")
- Anchor: paper-b §(front matter) ¶2 — "Batch and flow results are therefore not directly comparable without a residence-time correction."

### [n009] Cross-document position on catalyst X
- type: synthesis · origin: paraphrase · confidence: medium · verification: verified · tags: #key-claim
- On catalyst X, paper-a reports: yield increases from 41% to 63% [n001]; paper-b reports: yield decreases to 38% (conditions: pH 7) [n006]. The two sources disagree on yield: 63% vs 38%.
- Anchor: paper-a Abstract — "catalyst X increases the yield from 41% to 63%"
- Anchor: paper-b Results — "catalyst X decreases the yield relative to the empty reactor"

