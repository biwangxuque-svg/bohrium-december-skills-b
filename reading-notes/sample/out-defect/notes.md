# Reading notes

## Document: (unanchored)

### [n004] Scale-up recommendation (PLANTED DEFECT: no anchor)
- type: claim · origin: inference · confidence: low · verification: unverified
- Catalyst X is probably the best option for scale-up.

## Document: paper-a

### [n001] Catalyst X raises batch yield 41% to 63% under condition C
- type: claim · origin: paraphrase · confidence: high · verification: verified · tags: #catalysis #yield
- In batch reactors under condition C (80 degrees, pH 7), catalyst X increases yield from 41% to 63% versus the uncatalyzed baseline; five replicates gave 63.1% (sd 1.8) versus 41.2% (sd 2.4).
- Anchor: paper-a Abstract — "catalyst X increases the yield from 41% to 63%"
- Link: contradicts → [[n002]] (same catalyst and nominal condition (80 degrees, pH 7), opposite yield direction in flow vs batch)

### [n003] Possible fouling after 30 min, not quantified
- type: critique · origin: paraphrase · confidence: medium · verification: unverified · tags: #stability
- The mixture darkens after 30 minutes, which the authors say may indicate catalyst surface fouling; fouling was not quantified, so reuse-cycle stability is unknown.
- Anchor: paper-a Results, last paragraph — "the reaction mixture darkens after 30 minutes"
- Link: about → [[paper-a]] (question raised by the unquantified fouling observation)

### [n005] Catalyst X preparation by impregnation (PLANTED DEFECT: dangling link n999)
- type: method · origin: paraphrase · confidence: high · verification: verified · tags: #preparation
- Preparation: impregnate the support with precursor solution, dry at 120 degrees for 6 hours, calcine at 450 degrees for 3 hours.
- Anchor: paper-a Abstract — "Catalyst X is prepared by impregnation"
- Link: supports → [[n999]] (preparation used for the catalyst in the yield claim)

### [n006] Misremembered yield figure (PLANTED DEFECT: quote mismatch)
- type: claim · origin: paraphrase · confidence: medium · verification: verified · tags: #yield
- Yield claim as recorded from memory (PLANTED DEFECT: quote does not occur in source).
- Anchor: paper-a Abstract — "catalyst X doubles the yield to 82%"

### [n007] Everything about catalyst X (PLANTED DEFECT: non-atomic, multi-claim)
- type: summary · origin: paraphrase · confidence: medium · verification: verified · tags: #kinetics
- The yield effect disappears above pH 9. The preparation uses impregnation followed by drying and calcination. Five replicate batches were run for the main comparison. Fouling may occur after 30 minutes but was not quantified. The flow study reports the opposite direction and attributes it to residence-time distribution. Overall the batch evidence supports catalyst X under condition C only, and any scale-up decision still needs reuse-cycle data and a residence-time correction before batch and flow numbers can be compared at all. This note deliberately packs several ideas into one body to exercise the atomicity heuristic of the checker, and it keeps going with additional context about pH sensitivity, replicate counts, and the limits of the reported evidence so that its length exceeds the configured threshold as well.
- Anchor: paper-a Abstract — "The effect disappears above pH 9"

### [n010] Synthesis: batch evidence alone (PLANTED DEFECT: single-source synthesis)
- type: synthesis · origin: inference · confidence: medium · verification: verified · tags: #yield
- Across the batch evidence, catalyst X helps only under condition C and the effect disappears above pH 9.
- Anchor: paper-a Abstract — "catalyst X increases the yield from 41% to 63%"
- Anchor: paper-a Abstract — "The effect disappears above pH 9"

## Document: paper-b

### [n002] Catalyst X lowers flow yield 44% to 38%
- type: claim · origin: paraphrase · confidence: high · verification: verified · tags: #catalysis #yield
- In continuous flow at pH 7 and 80 degrees, catalyst X decreases yield versus the empty reactor (38% versus 44%); the authors attribute this to residence-time distribution and warn batch and flow are not directly comparable.
- Anchor: paper-b Results — "catalyst X decreases the yield relative to the empty reactor"
- Link: uses_method → [[n008]] (flow interpretation requires the residence-time correction method)

### [n008] Residence-time correction before comparing batch and flow yields
- type: method · origin: paraphrase · confidence: high · verification: verified · tags: #catalysis
- Correct flow yields for residence-time distribution before comparing with batch results, because part of the feed bypasses the catalyst bed in flow.
  1. Measure or model the residence-time distribution of the flow reactor
  2. Compute the bypass fraction that does not contact the catalyst bed
  3. Correct the observed flow yield for the bypass fraction
  4. Compare corrected flow yield with batch yield under matched conditions
- Applicability: continuous-flow reactors where feed can bypass the catalyst bed
- Limitations: requires a residence-time measurement; neither sample source reports one
- Anchor: paper-b Results — "residence-time distribution"

### [n009] Concept: residence-time distribution
- type: summary · origin: paraphrase · confidence: high · verification: verified · tags: #catalysis
- Residence-time distribution is the spread of times fluid elements spend inside the reactor; in the flow study it explains why part of the feed bypasses the catalyst bed.
- Concept: Spread of times fluid elements spend inside a reactor; a wide distribution means part of the feed has short catalyst contact.
- Related: catalyst bed bypass, batch vs flow comparability
- Anchor: paper-b Results — "residence-time distribution"

