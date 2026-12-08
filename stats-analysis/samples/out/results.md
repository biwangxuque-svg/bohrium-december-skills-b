# Statistical analysis results

**Research question:** Does treatment B change the primary outcome vs control A, and are secondary signals consistent?

**Design:** {"type": "independent_groups with paired pre/post sub-measure", "causal_claims_allowed": false, "note": "synthetic demonstration; design labels come from the case, not assumed"}  
**Alpha:** 0.05 (two-sided). Effect sizes with 95% CIs are the headline; p-values are exact and secondary.

**Data:** samples/synthetic.csv (SHA-256 `8656ea27f3e46260…`), 120 rows analysed.

**Duplicates:** 1 duplicate id(s) on `subject_id` (kept first occurrence; rows 122 -> 120).

| Analysis | Test (by rule) | Effect [95% CI] | p (exact) | p (Holm) | n |
|---|---|---|---|---|---|
| primary_outcome_by_arm (primary) | Mann-Whitney U (normal approx., tie-corrected) | -6.86 [-9.76, -3.92] | 1.57e-05 | 9.43e-05 | 119 |
| clean_outcome_by_arm | Welch two-sample t | -2.474 [-3.874, -1.074] | 0.0006568 | 0.002627 | 120 |
| null_outcome_by_arm | Mann-Whitney U (normal approx., tie-corrected) | 0.455 [-1.32, 2.35] | 0.5642 | 0.5642 | 119 |
| skewed_biomarker_by_arm | Mann-Whitney U (normal approx., tie-corrected) | -3.183 [-4.82, -1.688] | 8.48e-05 | 0.000424 | 119 |
| response_by_arm | Pearson chi-square | 0.1517 | 0.09652 | 0.2896 | 120 |
| pre_post_change | Paired t | 2.858 [2.071, 3.646] | 6.34e-11 | 4.44e-10 | 120 |
| dose_response_corr | Pearson correlation | 0.7347 [0.6398, 0.8076] | 1.28e-21 | 1.02e-20 | 120 |
| biomarker_vs_outcome_corr | Spearman rank correlation | 0.1294 [-0.05262, 0.303] | 0.1626 | 0.3253 | 118 |

## Per-analysis detail

### primary_outcome_by_arm

- Selection rule: normality gate failed for at least one group -> Mann-Whitney U by pre-declared rule (not by significance)
- Chart: strip + box per group (points shown; n small enough to see every observation) → `fig_primary_outcome_by_arm.svg`
- Interpretation: Headline: Hodges-Lehmann median difference (A_control - B_treatment) = -6.86 (95% CI -9.76 to -3.92). Test: Mann-Whitney U (normal approx., tie-corrected), statistic = 957, exact p = 1.572e-05, Holm-adjusted p = 9.43e-05 across the declared family. The interval excludes the null value at the declared alpha; the effect is statistically detectable. Statistical detectability is not practical importance — compare the CI with the smallest effect that would matter in this domain. Outlier sensitivity: excluding IQR-flagged values (n=[59, 59]) gives p = 2.505e-05 — same conclusion; the finding does not depend on the flagged values. Design note: causal language is not licensed by this design; report as association/difference observed, not as proof that the grouping caused the outcome.

### clean_outcome_by_arm

- Selection rule: both groups pass normality gate -> Welch t (Welch is the default; it does not assume equal variances, so the Brown-Forsythe result is reported but does not switch the test)
- Chart: strip + box per group (points shown; n small enough to see every observation) → `fig_clean_outcome_by_arm.svg`
- Interpretation: Headline: mean difference (A_control - B_treatment) = -2.474 (95% CI -3.874 to -1.074). Standardized effect: Cohen's d = -0.639 (95% CI -1.006 to -0.272); judge practical importance against the domain's meaningful difference, not against 0.2/0.5/0.8 conventions alone. Test: Welch two-sample t, statistic = -3.501, exact p = 0.0006568, Holm-adjusted p = 0.002627 across the declared family. The interval excludes the null value at the declared alpha; the effect is statistically detectable. Statistical detectability is not practical importance — compare the CI with the smallest effect that would matter in this domain. Outlier sensitivity: excluding IQR-flagged values (n=[59, 59]) gives p = 0.0004498 — same conclusion; the finding does not depend on the flagged values. Design note: causal language is not licensed by this design; report as association/difference observed, not as proof that the grouping caused the outcome.

### null_outcome_by_arm

- Selection rule: normality gate failed for at least one group -> Mann-Whitney U by pre-declared rule (not by significance)
- Chart: strip + box per group (points shown; n small enough to see every observation) → `fig_null_outcome_by_arm.svg`
- Interpretation: Headline: Hodges-Lehmann median difference (A_control - B_treatment) = 0.455 (95% CI -1.32 to 2.35). Test: Mann-Whitney U (normal approx., tie-corrected), statistic = 1661, exact p = 0.5642, Holm-adjusted p = 0.5642 across the declared family. The interval includes the null value: the data do not detect an effect at the declared alpha. This is absence of evidence, not evidence of absence — read the CI width: effects inside the interval remain compatible with the data. Precision: at 80% power this design detects effects of about 4.082 (raw units; Cohen's d ≈ 0.514) or larger; smaller true effects would likely go undetected, which bounds what this null result can claim. Outlier sensitivity: excluding IQR-flagged values (n=[56, 59]) gives p = 0.9665 — same conclusion; the finding does not depend on the flagged values. Design note: causal language is not licensed by this design; report as association/difference observed, not as proof that the grouping caused the outcome.

### skewed_biomarker_by_arm

- Selection rule: normality gate failed for at least one group -> Mann-Whitney U by pre-declared rule (not by significance)
- Chart: strip + box per group (points shown; n small enough to see every observation) → `fig_skewed_biomarker_by_arm.svg`
- Interpretation: Headline: Hodges-Lehmann median difference (A_control - B_treatment) = -3.183 (95% CI -4.82 to -1.688). Test: Mann-Whitney U (normal approx., tie-corrected), statistic = 1030, exact p = 8.481e-05, Holm-adjusted p = 0.000424 across the declared family. The interval excludes the null value at the declared alpha; the effect is statistically detectable. Statistical detectability is not practical importance — compare the CI with the smallest effect that would matter in this domain. Outlier sensitivity: excluding IQR-flagged values (n=[58, 58]) gives p = 9.15e-05 — same conclusion; the finding does not depend on the flagged values. Design note: causal language is not licensed by this design; report as association/difference observed, not as proof that the grouping caused the outcome.

### response_by_arm

- Chart: 100% stacked bar by row group with counts labelled (mosaic if both margins matter) → `fig_response_by_arm.svg`
- Interpretation: Headline: Cramér's V = 0.1517. Test: Pearson chi-square, statistic = 2.762, exact p = 0.09652, Holm-adjusted p = 0.2896 across the declared family. The interval includes the null value: the data do not detect an effect at the declared alpha. This is absence of evidence, not evidence of absence — read the CI width: effects inside the interval remain compatible with the data. Design note: causal language is not licensed by this design; report as association/difference observed, not as proof that the grouping caused the outcome.

### pre_post_change

- Selection rule: differences pass normality gate -> paired t
- Chart: paired slope plot (one line per pair) + difference histogram → `fig_pre_post_change.svg`
- Interpretation: Headline: mean change (after - before) = 2.858 (95% CI 2.071 to 3.646). Test: Paired t, statistic = 7.186, exact p = 6.345e-11, Holm-adjusted p = 4.441e-10 across the declared family. The interval excludes the null value at the declared alpha; the effect is statistically detectable. Statistical detectability is not practical importance — compare the CI with the smallest effect that would matter in this domain. Design note: causal language is not licensed by this design; report as association/difference observed, not as proof that the grouping caused the outcome.

### dose_response_corr

- Selection rule: both marginals pass normality gate -> Pearson (inspect scatterplot for linearity)
- Chart: scatterplot with marginal distributions; never a bar chart of means for a correlation → `fig_dose_response_corr.svg`
- Interpretation: Headline: Pearson r = 0.7347 (95% CI 0.6398 to 0.8076). Test: Pearson correlation, statistic = 11.77, exact p = 1.278e-21, Holm-adjusted p = 1.022e-20 across the declared family. The interval excludes the null value at the declared alpha; the effect is statistically detectable. Statistical detectability is not practical importance — compare the CI with the smallest effect that would matter in this domain. Design note: causal language is not licensed by this design; report as association/difference observed, not as proof that the grouping caused the outcome.

### biomarker_vs_outcome_corr

- Selection rule: normality gate failed -> Spearman by rule
- Chart: scatterplot with marginal distributions; never a bar chart of means for a correlation → `fig_biomarker_vs_outcome_corr.svg`
- Interpretation: Headline: Spearman rho = 0.1294 (95% CI -0.05262 to 0.303). Test: Spearman rank correlation, statistic = 1.405, exact p = 0.1626, Holm-adjusted p = 0.3253 across the declared family. The interval includes the null value: the data do not detect an effect at the declared alpha. This is absence of evidence, not evidence of absence — read the CI width: effects inside the interval remain compatible with the data. Precision: at 80% power this sample detects correlations of about |r| ≥ 0.255; weaker associations would likely go undetected. Design note: causal language is not licensed by this design; report as association/difference observed, not as proof that the grouping caused the outcome.

## Reproducibility

See `analysis_log.json` (spec/data hashes, decision rules, seed). Missing-data policy: complete-case per analysis with n reconciliation; differential missingness screened; no silent imputation. Outliers: IQR-flagged and retained; sensitivity rows in `results.json` show whether conclusions depend on them.
