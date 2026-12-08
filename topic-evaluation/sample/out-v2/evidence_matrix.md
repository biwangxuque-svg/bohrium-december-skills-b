# Evidence matrix

## Screening (inclusion / exclusion)
- Identified: 40; screened: 25; included: 9
- Excluded x10: different task definition
- Excluded x6: no comparable evaluation

## Topic x closest-prior-work matrix

| topic | source | task | method | data | evaluation | conclusion | covers delta | comparable |
|---|---|---|---|---|---|---|---|---|
| GT1 | G1 | same task | prior method | prior data | prior metric | prior conclusion | no | yes |
| GT1 | G2 | same task | prior method | prior data | prior metric | prior conclusion | no | yes |
| GT1 | G3 | same task | prior method | prior data | prior metric | prior conclusion | no | yes |
| GT4 | G8 | same task | prior method | prior data | prior metric | prior conclusion | no | yes |
| GT4 | G9 | same task | prior method | prior data | prior metric | prior conclusion | no | yes |
| GT3 | G6 | same task | prior method | prior data | prior metric | prior conclusion | no | yes |
| GT3 | G7 | same task | prior method | prior data | prior metric | prior conclusion | no | yes |
| GT2 | G4 | same task | prior method | prior data | prior metric | prior conclusion | yes @ Section 4.2 | yes |
| GT2 | G5 | same task | prior method | prior data | prior metric | prior conclusion | no | yes |

## Score evidence index
- GT6/testability = 5.0: G2 @Methods [fact]: Lead time at fixed false-alarm rate defined
- GT6/significance = 5.0: G3 @Introduction [fact]: Downtime cost quantified for this equipment class
- GT6/feasibility = 5.0: G2 @Data availability [fact]: Two public run-to-failure datasets match
- GT6/risk_manageability = 5.0: G2 @Limitations [fact]: Rig-to-field gap noted; scope limited to rigs
- GT1/testability = 5.0: G1 @Methods [fact]: Bias endpoint and cohorts defined
- GT1/novelty = 5.0: G1 @Table 2 [fact]: Closest estimators assume non-informative censoring; G2 @Discussion [fact]: Informative-censoring case listed as open
- GT1/significance = 4.0: G3 @Introduction [fact]: Biased risk estimates mislead treatment thresholds
- GT1/feasibility = 4.0: G1 @Data availability [fact]: Three public cohorts match the object
- GT1/risk_manageability = 4.0: G2 @Limitations [fact]: Instability at small n; mitigation is minimum-n rule
- GT4/testability = 4.0: G8 @Evaluation [fact]: pass@1 defined
- GT4/novelty = 4.0: G8 @Table 1 [fact]: Prior comparisons not compute-matched; G9 @Discussion [fact]: Equal-compute question open
- GT4/significance = 3.0: G9 @Introduction [fact]: Decoding cost matters at scale
- GT4/feasibility = 3.0: G8 @Setup [fact]: Compute budget stated
- GT4/risk_manageability = 2.0: G9 @Limitations [fact]: Area moves fast
- GT3/testability = 4.0: G6 @Methods [fact]: Readmission endpoint defined
- GT3/novelty = 3.0: G6 @Related work [fact]: Claims-only analyses; registry linkage absent
- GT3/significance = 4.0: G7 @Introduction [fact]: Readmission cost quantified
- GT3/feasibility = 2.0: G6 @Data [fact]: Registry described as existing
- GT3/risk_manageability = 3.0: G7 @Ethics [fact]: Approval pathway described
- GT2/testability = 4.0: G4 @Evaluation [fact]: AUROC protocol defined
- GT2/novelty = 0.0: G4 @Section 4.2 [fact]: Identical comparison already published
- GT2/significance = 3.0: G5 @Introduction [fact]: Benchmark choice affects practice
- GT2/feasibility = 4.0: G4 @Data [fact]: Datasets public
- GT2/risk_manageability = 3.0: G5 @Limitations [fact]: Leaderboard churn noted
