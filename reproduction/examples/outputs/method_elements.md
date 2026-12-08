# Method elements checklist

| Element | Status | Paper statement / locator | Restored value | Obstacle grade | Affected targets | Justification |
|---|---|---|---|---|---|---|
| data | stated | Per-sample scores and labels released with the excerpt (60 samples). | examples/raw_data.csv (60 rows; SHA-256 in env_snapshot.json) | None |  | None |
| preprocessing | stated | Section 3 classifies raw scores at 0.5; Appendix A says scores were z-score normalized with threshold 0. The two statements cannot both describe Table 2. | Both readings run as variants (raw-score primary; normalized_z0 variant) | None |  | None |
| model | stated | Threshold classifier on screening scores in [0, 1]. | Threshold classifier, threshold 0.5 | None |  | None |
| hyperparameters | missing | Threshold 0.5 stated; the tie rule at exactly 0.5 is never stated (prose: 'above the threshold'). | Both tie readings run as variants (ge_threshold, gt_threshold) | inferable | T1, T2, T3 | None |
| random_seed | missing | No seed mentioned; the computation is a deterministic recomputation from released scores. | No stochastic step; seed not applicable | negligible | T1, T2, T3, T4, T5 | All targets are deterministic functions of the released per-sample scores; no sampling or training occurs, so no seed can change any value. Verified by independent recomputation paths agreeing exactly (checks.json). |
| environment_versions | missing | No software environment declared in the excerpt. | Recorded in env_snapshot.json (stdlib-only scripts) | negligible | T1, T2, T3, T4, T5 | Recomputation uses only integer counts and elementary float arithmetic in the Python standard library; two independent AUC paths agree to 0.0, so library-version drift cannot plausibly move any verdict. |
| evaluation_metric | inferred | Accuracy, sensitivity, specificity, AUC named; the AUC computation variant is not stated. | Rank-based (Mann-Whitney) AUC primary; full-ROC trapezoidal and coarse-grid trapezoidal run as discriminating checks (D-002) | None |  | None |
| split_protocol | stated | 60-sample evaluation set (30 positive / 30 negative); no train/test split described. | Full 60-sample set as released | None |  | None |
