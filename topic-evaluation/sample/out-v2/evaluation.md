# Topic evaluation — per-topic assessments

Evidence scope: Provided records G1..G9 (fictional placeholders for self-test)
Search protocol: databases ['provided records']; queries ['topic keywords AND method terms']
Screening: identified 40, screened 25, included 9

## GT6 — Missing novelty evidence: strong but unassessed delta (rank 1, score 5.0, coverage 0.7, provisional)

### Sharpened question
- **object**: Bearing vibration records, run-to-failure rigs
- **variables**: Graph features vs detection lead time
- **baseline**: Spectral features, same classifier and false-alarm rate
- **falsifiable**: Claim fails if lead time does not exceed spectral baseline

### Novelty vs closest prior work
- Delta: Graph features may capture cross-sensor coupling
- method difference: graph features
- data difference: same rigs
- conclusion difference: unknown

### Scores with evidence
- **testability**: 5.0 — anchor: Question fully specified: bounded object, variables, baseline, falsifiable condition
  evidence: G2 @Methods [fact]: Lead time at fixed false-alarm rate defined
- **novelty**: cannot assess (evidence missing; excluded, not zeroed)
- **significance**: 5.0 — anchor: Named beneficiaries and quantified cost of the status quo in the materials
  evidence: G3 @Introduction [fact]: Downtime cost quantified for this equipment class
- **feasibility**: 5.0 — anchor: Every premise evidenced (data, compute, equipment, time, skills, ethics)
  evidence: G2 @Data availability [fact]: Two public run-to-failure datasets match
- **risk_manageability**: 5.0 — anchor: Scoop, dead-end and method risks each assessed with a concrete mitigation
  evidence: G2 @Limitations [fact]: Rig-to-field gap noted; scope limited to rigs

### Feasibility premises
- data_access: evidenced (G1 @ Methods: data_access premise documented)
- compute: evidenced (G1 @ Methods: compute premise documented)
- equipment: evidenced (G1 @ Methods: equipment premise documented)
- time_window: evidenced (G1 @ Methods: time_window premise documented)
- skills: evidenced (G1 @ Methods: skills premise documented)
- ethics_compliance: evidenced (G1 @ Methods: ethics_compliance premise documented)
- Verdict: feasible on evidenced premises

### Risk register
- [scoop] Active area; gap may close (probability low, impact medium; mitigation: Pre-register protocol and monitor preprints)
- [dead_end] Effect may not exist (probability low, impact high; mitigation: Pilot on archived data first)
- [method] Known instability of the estimator (probability medium, impact medium; mitigation: Cross-validate with second implementation)

### Improvement suggestions
- Supply graph-vs-spectral comparison on the same rigs

### Conclusion
- decision: provisional leader; novelty evidence decides
- conditions: closest-prior-work comparison supplied
- what_would_change: prior graph-feature work on the same rigs

## GT1 — True novelty: new estimator for censored outcomes (rank 2, score 4.45, coverage 1.0)

### Sharpened question
- **object**: Right-censored survival cohorts, n>=500
- **variables**: Estimator choice vs bias of 5-year risk estimate
- **baseline**: Kaplan-Meier with IPCW, same cohorts
- **falsifiable**: Claim fails if bias is not reduced by >=20% vs baseline in >=2 of 3 cohorts

### Novelty vs closest prior work
- Delta: First estimator handling informative censoring via joint frailty term
- method difference: joint frailty term absent in G1-G3
- data difference: same cohorts
- conclusion difference: prior work assumes non-informative censoring
- Delta type: new_method; novelty score 5.0 (claimed 5)
- G1: task=same task | method=prior method | data=prior data | evaluation=prior metric | conclusion=prior conclusion | does not cover delta
- G2: task=same task | method=prior method | data=prior data | evaluation=prior metric | conclusion=prior conclusion | does not cover delta
- G3: task=same task | method=prior method | data=prior data | evaluation=prior metric | conclusion=prior conclusion | does not cover delta

### Scores with evidence
- **testability**: 5.0 — anchor: Question fully specified: bounded object, variables, baseline, falsifiable condition
  evidence: G1 @Methods [fact]: Bias endpoint and cohorts defined
- **novelty**: 5.0 — anchor: New question or method; closest work clearly separated; coverage checked
  evidence: G1 @Table 2 [fact]: Closest estimators assume non-informative censoring; G2 @Discussion [fact]: Informative-censoring case listed as open
- **significance**: 4.0 — anchor: Clear beneficiary and change-if-successful, sourced
  evidence: G3 @Introduction [fact]: Biased risk estimates mislead treatment thresholds
- **feasibility**: 4.0 — anchor: Premises evidenced or minor stated assumptions
  evidence: G1 @Data availability [fact]: Three public cohorts match the object
- **risk_manageability**: 4.0 — anchor: Main risks identified; mitigations exist for the largest
  evidence: G2 @Limitations [fact]: Instability at small n; mitigation is minimum-n rule

### Feasibility premises
- data_access: evidenced (G1 @ Methods: data_access premise documented)
- compute: evidenced (G1 @ Methods: compute premise documented)
- equipment: evidenced (G1 @ Methods: equipment premise documented)
- time_window: evidenced (G1 @ Methods: time_window premise documented)
- skills: evidenced (G1 @ Methods: skills premise documented)
- ethics_compliance: evidenced (G1 @ Methods: ethics_compliance premise documented)
- Verdict: feasible on evidenced premises

### Risk register
- [scoop] Active area; gap may close (probability low, impact medium; mitigation: Pre-register protocol and monitor preprints)
- [dead_end] Effect may not exist (probability low, impact high; mitigation: Pilot on archived data first)
- [method] Known instability of the estimator (probability medium, impact medium; mitigation: Cross-validate with second implementation)

### Improvement suggestions
- Add a semi-synthetic validation with known ground truth

### Conclusion
- decision: proceed
- conditions: pre-register minimum-n rule
- what_would_change: a preprint covering the frailty term

## GT4 — High scoop risk: crowded benchmark race (rank 3, score 3.3, coverage 1.0)

### Sharpened question
- **object**: Code-generation benchmark tasks
- **variables**: Decoding strategy vs pass@1
- **baseline**: Greedy decoding, same model
- **falsifiable**: Claim fails if pass@1 gain <2 points

### Novelty vs closest prior work
- Delta: Asks whether verifier-guided decoding helps under equal compute
- method difference: equal-compute protocol new
- data difference: same benchmark
- conclusion difference: prior gains confounded by compute
- Delta type: new_question; novelty score 4.0 (claimed 4)
- G8: task=same task | method=prior method | data=prior data | evaluation=prior metric | conclusion=prior conclusion | does not cover delta
- G9: task=same task | method=prior method | data=prior data | evaluation=prior metric | conclusion=prior conclusion | does not cover delta

### Scores with evidence
- **testability**: 4.0 — anchor: All four fields present; one field broad but still checkable
  evidence: G8 @Evaluation [fact]: pass@1 defined
- **novelty**: 4.0 — anchor: Clear delta of a named type; nearest neighbours compared; no coverage in scope
  evidence: G8 @Table 1 [fact]: Prior comparisons not compute-matched; G9 @Discussion [fact]: Equal-compute question open
- **significance**: 3.0 — anchor: Plausible importance, partly inferred rather than sourced
  evidence: G9 @Introduction [fact]: Decoding cost matters at scale
- **feasibility**: 3.0 — anchor: Feasible under named assumptions; one premise unverified
  evidence: G8 @Setup [fact]: Compute budget stated
- **risk_manageability**: 2.0 — anchor: A high-probability, high-impact risk has no mitigation
  evidence: G9 @Limitations [fact]: Area moves fast

### Feasibility premises
- data_access: evidenced (G1 @ Methods: data_access premise documented)
- compute: assumed — stated assumption
- equipment: evidenced (G1 @ Methods: equipment premise documented)
- time_window: evidenced (G1 @ Methods: time_window premise documented)
- skills: evidenced (G1 @ Methods: skills premise documented)
- ethics_compliance: evidenced (G1 @ Methods: ethics_compliance premise documented)
- Verdict: feasible if assumed premise(s) hold: compute

### Risk register
- [scoop] Active area; gap may close (probability high, impact high; mitigation: none identified)
- [dead_end] Effect may not exist (probability low, impact high; mitigation: Pilot on archived data first)
- [method] Known instability of the estimator (probability medium, impact medium; mitigation: Cross-validate with second implementation)

### Improvement suggestions
- Pre-register the equal-compute protocol publicly to claim priority

### Conclusion
- decision: proceed only with a 4-week sprint plan
- conditions: results before the next benchmark release
- what_would_change: a competing preprint with equal-compute protocol

## GT3 — Infeasible: needs registry data that is not accessible (rank 4, score 3.15, coverage 1.0)

### Sharpened question
- **object**: National registry patients, 2015-2024
- **variables**: Exposure vs 1-year readmission
- **baseline**: Propensity-matched unexposed group
- **falsifiable**: Claim fails if adjusted risk ratio CI includes 1

### Novelty vs closest prior work
- Delta: First linkage of exposure registry to readmission outcomes
- method difference: linkage design new
- data difference: registry linkage not previously done
- conclusion difference: prior work uses claims only
- Delta type: new_combination; novelty score 3.0 (claimed 3)
- G6: task=same task | method=prior method | data=prior data | evaluation=prior metric | conclusion=prior conclusion | does not cover delta
- G7: task=same task | method=prior method | data=prior data | evaluation=prior metric | conclusion=prior conclusion | does not cover delta

### Scores with evidence
- **testability**: 4.0 — anchor: All four fields present; one field broad but still checkable
  evidence: G6 @Methods [fact]: Readmission endpoint defined
- **novelty**: 3.0 — anchor: Real but incremental delta (combination/population) with a stated reason it matters
  evidence: G6 @Related work [fact]: Claims-only analyses; registry linkage absent
- **significance**: 4.0 — anchor: Clear beneficiary and change-if-successful, sourced
  evidence: G7 @Introduction [fact]: Readmission cost quantified
- **feasibility**: 2.0 — anchor: A premise is missing; feasible only if it materializes
  evidence: G6 @Data [fact]: Registry described as existing
- **risk_manageability**: 3.0 — anchor: Risks listed; mitigations partial or generic
  evidence: G7 @Ethics [fact]: Approval pathway described

### Feasibility premises
- data_access: missing — not in materials
- compute: evidenced (G1 @ Methods: compute premise documented)
- equipment: evidenced (G1 @ Methods: equipment premise documented)
- time_window: evidenced (G1 @ Methods: time_window premise documented)
- skills: evidenced (G1 @ Methods: skills premise documented)
- ethics_compliance: evidenced (G1 @ Methods: ethics_compliance premise documented)
- Verdict: not feasible as stated; blocked on missing premise(s): data_access

### Risk register
- [scoop] Active area; gap may close (probability low, impact medium; mitigation: Pre-register protocol and monitor preprints)
- [dead_end] Effect may not exist (probability medium, impact high; mitigation: Secure data agreement before hiring)
- [method] Known instability of the estimator (probability medium, impact medium; mitigation: Cross-validate with second implementation)

### Improvement suggestions
- Run the pipeline on synthetic registry-shaped data meanwhile

### Conclusion
- decision: defer until data agreement signed
- conditions: registry access granted
- what_would_change: signed data-use agreement

## GT2 — Duplicate: re-run of published benchmark comparison (rank 5, score 2.45, coverage 1.0)

### Sharpened question
- **object**: Tabular benchmarks, 12 datasets
- **variables**: Model family vs AUROC
- **baseline**: Published leaderboard entries
- **falsifiable**: Claim fails if ranking matches the published one

### Novelty vs closest prior work
- Delta: Same comparison on the same datasets
- method difference: identical
- data difference: identical
- conclusion difference: identical
- Delta type: none_found; novelty score 0.0 (claimed 4)
- G4: task=same task | method=prior method | data=prior data | evaluation=prior metric | conclusion=prior conclusion | covers delta @ Section 4.2
- G5: task=same task | method=prior method | data=prior data | evaluation=prior metric | conclusion=prior conclusion | does not cover delta

### Scores with evidence
- **testability**: 4.0 — anchor: All four fields present; one field broad but still checkable
  evidence: G4 @Evaluation [fact]: AUROC protocol defined
- **novelty**: 0.0 — anchor: No delta: restates existing work
  evidence: G4 @Section 4.2 [fact]: Identical comparison already published
- **significance**: 3.0 — anchor: Plausible importance, partly inferred rather than sourced
  evidence: G5 @Introduction [fact]: Benchmark choice affects practice
- **feasibility**: 4.0 — anchor: Premises evidenced or minor stated assumptions
  evidence: G4 @Data [fact]: Datasets public
- **risk_manageability**: 3.0 — anchor: Risks listed; mitigations partial or generic
  evidence: G5 @Limitations [fact]: Leaderboard churn noted

### Feasibility premises
- data_access: evidenced (G1 @ Methods: data_access premise documented)
- compute: evidenced (G1 @ Methods: compute premise documented)
- equipment: evidenced (G1 @ Methods: equipment premise documented)
- time_window: evidenced (G1 @ Methods: time_window premise documented)
- skills: evidenced (G1 @ Methods: skills premise documented)
- ethics_compliance: evidenced (G1 @ Methods: ethics_compliance premise documented)
- Verdict: feasible on evidenced premises

### Risk register
- [scoop] Active area; gap may close (probability low, impact medium; mitigation: Pre-register protocol and monitor preprints)
- [dead_end] Effect may not exist (probability low, impact high; mitigation: Pilot on archived data first)
- [method] Known instability of the estimator (probability medium, impact medium; mitigation: Cross-validate with second implementation)

### Improvement suggestions
- Add two post-2024 datasets to create a real delta

### Conclusion
- decision: do not proceed as research; usable as replication exercise
- conditions: reframe as replication study
- what_would_change: new datasets or a new metric

## GT5 — Vague: AI for better healthcare (needs sharpening)
Missing fields: variables, baseline, falsifiable. Not scored as-is; supply the missing fields (or the evidence that fills them) before scoring.
- Name the population, outcome, comparator and failure condition

## Conflicting evidence
- GT1: G2 reports instability below n=300; G3 reports stable estimates at n=200 (G2 vs G3) — resolution: Score to G2 (direct simulation on the target cohorts); basis: G2 evaluates the same estimator family on the same cohorts; G3 uses a different estimator

## Research gaps
- No equal-compute comparison of verifier-guided decoding exists in scope (evidence: G9 @Discussion [fact]: Equal-compute question listed as open)

