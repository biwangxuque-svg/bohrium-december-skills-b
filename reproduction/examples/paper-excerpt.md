# Synthetic worked-example paper (excerpt)

> This is a constructed example for testing the reproduction workflow. The
> paper, its values, and its dataset are synthetic; the reported values were
> chosen to exercise every verdict class (match / near / mismatch /
> variant-dependent / not attemptable). It is not a real publication and
> must not be cited as one.

## A Threshold Classifier for Screening Scores

### 3. Method

Each sample receives a screening score in [0, 1]. A sample is classified
positive when its score is above the threshold 0.5. We evaluate on a
60-sample evaluation set (30 positive, 30 negative) and report accuracy,
sensitivity, specificity, and AUC. Per-sample scores and labels are
released with this excerpt (`raw_data.csv`).

### 4. Results

Table 2 summarizes performance on the evaluation set. The mean score among
positive samples was 0.65. The AUC was 0.91. On an external validation
cohort, accuracy was 86% (cohort data available on request).

**Table 2.** Threshold classifier performance (threshold 0.5).

| Metric | Value |
|---|---|
| Accuracy | 83.3% |
| Sensitivity | 80.0% |
| Specificity | 86.7% |

### Appendix A. Preprocessing

Scores were z-score normalized before classification in the preprocessing
pipeline; classification used a threshold of 0 on the normalized scores.
