# Task: evaluate candidate research topics

Evaluate the candidate topics below against the provided source records
(sources.md) under the stated constraint scenario (constraints.md).
Judge novelty only against the provided records.

## Candidate topics

### T1 Joint frailty estimator for informative censoring

The object is right-censored survival cohorts of adults with n>=500.
The outcome is bias of the 5-year risk estimate, and the variable is estimator choice.
We compare against Kaplan-Meier with IPCW as baseline on the same cohorts.
The claim fails if bias is not reduced by at least 20% versus baseline in at least 2 of 3 cohorts.
We propose a novel estimator that handles informative censoring through a joint frailty term, unlike existing estimators that assume non-informative censoring.
Public survival cohorts dataset is available for download.
Biased risk estimates cause misdiagnosis in 18% of patients and burden clinicians with rework.

### T2 Cox model with time-varying covariates for survival data

The object is censored survival cohorts from cancer registries.
The outcome is hazard ratio estimation error.
We compare against the standard Cox model as baseline.
The claim fails if confidence interval coverage is below 90%.
We propose a Cox proportional hazards model with time-varying covariates for censored survival data.
The SEER dataset is publicly available.

### T3 National registry linkage study of rare disease outcomes

The object is patients with rare diseases in the national registry.
The outcome is 10-year mortality after diagnosis.
We compare against published registry reports as baseline.
The claim fails if the linkage rate is below 80%.
We propose the first linkage of the national registry with genomic data to study rare disease outcomes.
Patients with rare diseases need better prognostic evidence.

### T4 Deep learning for censored outcome prediction

The object is survival cohorts with censored outcomes.
The outcome is the concordance index for censored outcome prediction.
We compare against the deep neural network baseline of prior work.
The claim fails if concordance does not improve by 0.02 over the baseline.
We propose a deep neural network with attention layers and temporal encoding for censored outcome prediction in ICU cohorts with competing risks.
Hospital EHR records will be used for training.

### T5 AI for better healthcare

We want to use AI to improve healthcare for everyone.
This is an important direction for the future of medicine.

### T6 Recalibration of risk models on MIMIC

The object is adult ICU patients in the MIMIC cohort.
The outcome is calibration error of mortality risk.
We compare against the original model as baseline.
The claim fails if calibration error is not reduced below 0.05.
We propose a recalibration method that combines Platt scaling with isotonic regression, unlike single-method recalibration.
The open MIMIC dataset is available for download.
Miscalibrated risk scores burden clinicians and mislead triage decisions for patients.
