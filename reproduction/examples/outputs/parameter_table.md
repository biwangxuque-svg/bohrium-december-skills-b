# Parameter restoration table

| Parameter | Value used | Provenance | Locator / file | Alternatives | Conflicts |
|---|---|---|---|---|---|
| classification threshold | 0.5 | paper | Section 3; Table 2 caption | None |  |
| tie rule at score exactly 0.5 | both readings run as variants (ge_threshold: >= 0.5; gt_threshold: > 0.5) | reproducer | D-001 | >= 0.5 vs > 0.5 | Section 3 prose says 'above the threshold' but never states the tie rule; Table 2 values discriminate the readings |
| score preprocessing | raw scores (primary variants); z-score normalized with threshold 0 (normalized_z0 variant) | paper | Section 3 (raw scores) vs Appendix A (z-score normalization) | raw vs z-normalized | Appendix A normalization statement conflicts with the Section 3 raw-score classification behind Table 2 |
| AUC computation variant | rank-based Mann-Whitney (primary); full-ROC trapezoidal and coarse-grid trapezoidal as discriminating checks | reproducer | D-002 | rank-based vs trapezoidal variants |  |
