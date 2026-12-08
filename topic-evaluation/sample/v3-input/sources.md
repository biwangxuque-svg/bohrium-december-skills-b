# Source records

Search protocol: PubMed and Scopus were searched with the query "censored survival estimator". The search identified 120 records; after deduplication we screened 80 records and included 5 studies. We excluded 75 records lacking evaluation data.

## S1 Kaplan-Meier with IPCW for censored survival (2019)

The task is estimating 5-year survival risk under right censoring.
The method is Kaplan-Meier estimation with inverse probability of censoring weights (IPCW).
Data come from three survival cohorts with n=1200 patients.
Evaluation uses bias and coverage of the 5-year risk estimate; accuracy is reported per cohort.
Results show IPCW reduces bias but assumes non-informative censoring.
A limitation is that informative censoring remains unaddressed; future work should handle dependent censoring.

## S2 Cox model with time-varying covariates (2020)

The task is hazard ratio estimation for censored survival data.
The method is a Cox proportional hazards model with time-varying covariates for censored survival data.
Data are from the SEER dataset with n=8000 records.
Evaluation reports hazard ratio coverage and concordance.
Results show time-varying covariates improve coverage over the standard Cox model.

## S3 Gradient boosting risk prediction (2021)

The task is mortality risk prediction from EHR data.
The method is a gradient boosting risk prediction model trained on EHR features.
Data are hospital EHR records with n=5000 patients.
Evaluation uses AUC and calibration on a held-out test set.
The gradient boosting risk prediction model significantly improved AUC over logistic regression.

## S4 Deep neural networks for censored outcome prediction (2022)

The task is censored outcome prediction for survival cohorts.
The method is a deep neural network with two hidden layers for censored outcome prediction.
Data are survival cohorts with censored outcomes and n=2000 patients.
Evaluation uses the concordance index for censored outcome prediction.
Results show the deep neural network improves concordance over Cox models for censored outcome prediction.

## S5 External validation of risk prediction models (2023)

The task is external validation of mortality risk prediction models.
The method is external validation with recalibration assessment on an independent cohort.
Data are an independent ICU cohort with n=1500 patients.
Evaluation reports AUC and calibration error in external validation.
The gradient boosting risk prediction model showed no significant improvement in AUC over logistic regression in external validation.
Whether frailty terms help under informative censoring remains an open question.
