# Topic evaluation — comparison table

Weights (normalized, declared before scoring): testability=0.15, novelty=0.3, significance=0.2, feasibility=0.2, risk_manageability=0.15

| rank | topic | score | coverage | testability | novelty | significance | feasibility | risk_manageability | rank range |
|---|---|---|---|---|---|---|---|---|---|
| 1 | T1 Uncertainty-aware abstention for small-sample tabular classifiers | 4.00 | 1.00 | 5 | 4 | 4 | 4 | 3 | 1–2 |
| 1 | T3 Graph features for early failure prediction in rotating machinery | 4.00 | 0.70 (provisional) | 4 | cannot assess | 3 | 5 | 4 | 1–2 |
| 3 | T2 Retrieval augmentation for low-resource clinical note coding | 3.05 | 1.00 | 4 | 2 | 4 | 3 | 3 | 3–3 |

## Sensitivity (10 single-weight perturbations, x0.8 / x1.25)
- No pairwise rank flips under any perturbation.
- Base tie T1 = T3 breaks under testability x0.8: perturbed [2, 1] (the tie is weight-dependent, not a finding)
- Base tie T1 = T3 breaks under testability x1.25: perturbed [1, 2] (the tie is weight-dependent, not a finding)
- Base tie T1 = T3 breaks under significance x0.8: perturbed [2, 1] (the tie is weight-dependent, not a finding)
- Base tie T1 = T3 breaks under significance x1.25: perturbed [1, 2] (the tie is weight-dependent, not a finding)
- Base tie T1 = T3 breaks under feasibility x0.8: perturbed [1, 2] (the tie is weight-dependent, not a finding)
- Base tie T1 = T3 breaks under feasibility x1.25: perturbed [2, 1] (the tie is weight-dependent, not a finding)
- Base tie T1 = T3 breaks under risk_manageability x0.8: perturbed [1, 2] (the tie is weight-dependent, not a finding)
- Base tie T1 = T3 breaks under risk_manageability x1.25: perturbed [2, 1] (the tie is weight-dependent, not a finding)

## Cannot-assess and risks
- T1 risk: scoop: conformal abstention is an active area; a 2025 preprint may close the small-sample gap
- T1 risk: method: calibration instability below n=300
- T3: cannot assess novelty (excluded from score, not zeroed)
- T3 risk: cannot assess scoop risk: no prior-work comparison supplied for graph features in this task
- T2 risk: dead-end: access agreement may slip past the project window
- T2 risk: scoop: low - population-specific

## Improvement suggestions
- T1: Pre-register the minimum-n rule and the equal-coverage comparison before running experiments
- T3: Supply a closest-prior-work comparison (graph vs spectral features on the same rigs) so novelty can be assessed; until then any ranking is provisional
- T2: Sharpen the delta beyond population transfer, e.g. a retrieval method adapted to scarce code descriptions, or reframe as a resource paper
