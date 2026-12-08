# Reading notes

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

### [n004] Scale-up needs reuse-cycle data first
- type: claim · origin: inference · confidence: low · verification: unverified
- Scale-up is not yet justified: fouling after 30 minutes is unquantified, so reuse-cycle stability must be measured before scale-up.
- Anchor: paper-a Results — "this was not quantified"

### [n005] Catalyst X preparation by impregnation (PLANTED DEFECT: dangling link n999)
- type: method · origin: paraphrase · confidence: high · verification: verified · tags: #preparation
- Preparation: impregnate the support with precursor solution, dry at 120 degrees for 6 hours, calcine at 450 degrees for 3 hours.
  1. Impregnate the support with precursor solution
  2. Dry at 120 degrees for 6 hours
  3. Calcine at 450 degrees for 3 hours
- Applicability: preparing catalyst X as reported in paper-a
- Limitations: single reported recipe; no parameter variation studied
- Anchor: paper-a Abstract — "Catalyst X is prepared by impregnation"
- Link: supports → [[n001]] (preparation used for the catalyst in the yield claim)

### [n006] Yield figure as reported in the abstract
- type: claim · origin: paraphrase · confidence: medium · verification: verified · tags: #yield
- The abstract reports yield increasing from 41% to 63% under condition C.
- Anchor: paper-a Abstract — "relative to the uncatalyzed baseline"

### [n007] Effect disappears above pH 9
- type: summary · origin: paraphrase · confidence: medium · verification: verified · tags: #catalysis
- The yield effect of catalyst X disappears above pH 9.
- Anchor: paper-a Abstract — "The effect disappears above pH 9"

### [n010] Synthesis: batch helps under condition C, flow needs correction
- type: synthesis · origin: inference · confidence: medium · verification: verified · tags: #yield
- Batch evidence supports catalyst X only under condition C (effect gone above pH 9), while flow evidence shows the opposite direction until residence-time effects are corrected.
- Anchor: paper-a Results — "Across five replicate batches"
- Anchor: paper-b Results — "Batch and flow results are therefore not directly comparable"
- Link: contradicts → [[n002]] (synthesis records the batch/flow disagreement it reconciles)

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
- Anchor: paper-b Results — "part of the feed bypasses the catalyst bed"

### [n009] Concept: residence-time distribution
- type: summary · origin: paraphrase · confidence: high · verification: verified · tags: #catalysis
- Residence-time distribution is the spread of times fluid elements spend inside the reactor; in the flow study it explains why part of the feed bypasses the catalyst bed.
- Concept: Spread of times fluid elements spend inside a reactor; a wide distribution means part of the feed has short catalyst contact.
- Related: catalyst bed bypass, batch vs flow comparability
- Applications: correcting flow yields before comparing with batch results
- Anchor: paper-b Results — "residence-time distribution"

### [n010] Synthesis: batch helps under condition C, flow needs correction
- type: synthesis · origin: inference · confidence: medium · verification: verified · tags: #yield
- Batch evidence supports catalyst X only under condition C (effect gone above pH 9), while flow evidence shows the opposite direction until residence-time effects are corrected.
- Anchor: paper-a Results — "Across five replicate batches"
- Anchor: paper-b Results — "Batch and flow results are therefore not directly comparable"
- Link: contradicts → [[n002]] (synthesis records the batch/flow disagreement it reconciles)

