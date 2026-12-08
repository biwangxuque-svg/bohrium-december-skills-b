# Topic evaluation — comparison table

Weights (normalized, declared before scoring): testability=0.15, novelty=0.3, significance=0.2, feasibility=0.2, risk_manageability=0.15
Evidence scope: Provided records G1..G9 (fictional placeholders for self-test) (sources: G1, G2, G3, G4, G5, G6, G7, G8, G9)

| rank | topic | score | coverage | testability | novelty | significance | feasibility | risk_manageability | rank range |
|---|---|---|---|---|---|---|---|---|---|
| 1 | GT6 Missing novelty evidence: strong but unassessed delta | 5.00 | 0.70 (provisional) | 5.0 | cannot assess | 5.0 | 5.0 | 5.0 | 1–1 |
| 2 | GT1 True novelty: new estimator for censored outcomes | 4.45 | 1.00 | 5.0 | 5.0 | 4.0 | 4.0 | 4.0 | 2–2 |
| 3 | GT4 High scoop risk: crowded benchmark race | 3.30 | 1.00 | 4.0 | 4.0 | 3.0 | 3.0 | 2.0 | 3–3 |
| 4 | GT3 Infeasible: needs registry data that is not accessible | 3.15 | 1.00 | 4.0 | 3.0 | 4.0 | 2.0 | 3.0 | 4–4 |
| 5 | GT2 Duplicate: re-run of published benchmark comparison | 2.45 | 1.00 | 4.0 | 0.0 | 3.0 | 4.0 | 3.0 | 5–5 |

## Needs sharpening (not scored as-is)
- GT5 Vague: AI for better healthcare: missing variables, baseline, falsifiable

## Mechanical caps applied (claimed -> effective)
- GT2/novelty: 4 -> 0 (delta_type=none_found: no delta claimed, novelty is 0)
- GT3/feasibility: 5 -> 2 (premise data_access is missing: feasibility capped at 2)
- GT4/risk_manageability: 4 -> 2 (risk scoop is high-probability/high-impact with no mitigation: risk_manageability capped at 2)

## Sensitivity (10 single-weight perturbations, x0.8 / x1.25)
- No pairwise rank flips under any perturbation.
- Flip threshold: GT4 vs GT3 reverses if significance weight x1.75 (base score diff 0.15)
- Flip threshold: GT4 vs GT2 reverses if novelty weight x3.6693 (base score diff 0.85)
- Flip threshold: GT3 vs GT2 reverses if feasibility weight x2.75 (base score diff 0.7)
- Dominance: GT6 >= GT1 on all common criteria (testability, significance, feasibility, risk_manageability)
- Dominance: GT6 >= GT4 on all common criteria (testability, significance, feasibility, risk_manageability)
- Dominance: GT6 >= GT3 on all common criteria (testability, significance, feasibility, risk_manageability)
- Dominance: GT6 >= GT2 on all common criteria (testability, significance, feasibility, risk_manageability)
- Dominance: GT1 >= GT4 on all common criteria (testability, novelty, significance, feasibility, risk_manageability)
- Dominance: GT1 >= GT3 on all common criteria (testability, novelty, significance, feasibility, risk_manageability)
- Dominance: GT1 >= GT2 on all common criteria (testability, novelty, significance, feasibility, risk_manageability)
- Margin: GT6 leads GT1 by 0.55
- Margin: GT1 leads GT4 by 1.15
- Margin: GT4 leads GT3 by 0.15
- Margin: GT3 leads GT2 by 0.7

## Deciding evidence (provisional topics)
- GT6 missing novelty (now rank 1, score 5.0): tie below GT1 (rank 2) needs 3.1667

## Cannot-assess, risks, improvements
- GT6: cannot assess novelty (excluded from score, not zeroed)
- GT6 risk [scoop]: Active area; gap may close (p=low, i=medium; mitigation: Pre-register protocol and monitor preprints)
- GT6 risk [dead_end]: Effect may not exist (p=low, i=high; mitigation: Pilot on archived data first)
- GT6 risk [method]: Known instability of the estimator (p=medium, i=medium; mitigation: Cross-validate with second implementation)
- GT6 improvement: Supply graph-vs-spectral comparison on the same rigs
- GT1 risk [scoop]: Active area; gap may close (p=low, i=medium; mitigation: Pre-register protocol and monitor preprints)
- GT1 risk [dead_end]: Effect may not exist (p=low, i=high; mitigation: Pilot on archived data first)
- GT1 risk [method]: Known instability of the estimator (p=medium, i=medium; mitigation: Cross-validate with second implementation)
- GT1 improvement: Add a semi-synthetic validation with known ground truth
- GT4 risk [scoop]: Active area; gap may close (p=high, i=high; mitigation: none identified)
- GT4 risk [dead_end]: Effect may not exist (p=low, i=high; mitigation: Pilot on archived data first)
- GT4 risk [method]: Known instability of the estimator (p=medium, i=medium; mitigation: Cross-validate with second implementation)
- GT4 improvement: Pre-register the equal-compute protocol publicly to claim priority
- GT3 risk [scoop]: Active area; gap may close (p=low, i=medium; mitigation: Pre-register protocol and monitor preprints)
- GT3 risk [dead_end]: Effect may not exist (p=medium, i=high; mitigation: Secure data agreement before hiring)
- GT3 risk [method]: Known instability of the estimator (p=medium, i=medium; mitigation: Cross-validate with second implementation)
- GT3 improvement: Run the pipeline on synthetic registry-shaped data meanwhile
- GT2 risk [scoop]: Active area; gap may close (p=low, i=medium; mitigation: Pre-register protocol and monitor preprints)
- GT2 risk [dead_end]: Effect may not exist (p=low, i=high; mitigation: Pilot on archived data first)
- GT2 risk [method]: Known instability of the estimator (p=medium, i=medium; mitigation: Cross-validate with second implementation)
- GT2 improvement: Add two post-2024 datasets to create a real delta

## Decision summary
- Recommended: GT6 Missing novelty evidence: strong but unassessed delta (score 5.0, provisional) — closest-prior-work comparison supplied
- What would change it: Weight flip: GT4 vs GT3 reverses if significance weight is multiplied by 1.75
- What would change it: Weight flip: GT4 vs GT2 reverses if novelty weight is multiplied by 3.6693
- What would change it: Weight flip: GT3 vs GT2 reverses if feasibility weight is multiplied by 2.75
