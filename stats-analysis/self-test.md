# Self-test — defensible-statistical-analysis

Synthetic sample with known ground truth; every number below is copied
from the real run in `samples/out/` (regenerate with the commands at
the end). The sample is a demonstration of interface and behaviour,
not a formal case result.

## Ground truth planted in `samples/synthetic.csv`

122 rows written (120 subjects, seed 42), two arms A_control /
B_treatment (n=60 each):

| Variable | Planted truth |
|---|---|
| `outcome_effect` | B − A = **+6** (SD 7), plus one IQR outlier (120.5) in B and one `-999` missing in A |
| `outcome_clean` | B − A = **+3** (SD 4, d = 0.75), clean normal, no defects |
| `outcome_null` | **no difference** (both N(30,5)), one blank missing, one outlier (−40) in B |
| `biomarker_skew` | lognormal; B median higher (log-shift +0.35), one `未检测` missing |
| `response` | responder rate A 0.30 / B 0.55 (planted probabilities) |
| `pre`/`post` | paired gain **+3** (SD of change 4) |
| `dose`/`dose_response` | slope 2 + noise (strong correlation) |
| duplicates | subject `S011` appears 3 times (2 extra rows) |

Plan (`samples/spec.json`, written before outcomes were examined):
8 analyses, `primary_outcome_by_arm` declared primary, alpha 0.05
two-sided, missing tokens `["", "NA", "N/A", "-999", "未检测"]`,
`dedupe_on_id: true`, causal claims not allowed.

## Data accounting (Step 2 output)

- Duplicates: 1 duplicate id (`S011` ×3) → declared dedupe kept first
  occurrence, rows 122 → 120.
- Field inventory: `outcome_effect` 1 missing (the `-999`);
  `biomarker_skew` 1 missing (the `未检测`); `outcome_null` 1 missing
  (blank). Missing excluded per analysis with n reported (119–120),
  never imputed, never read as 0.
- Outliers flagged and retained: primary analysis sensitivity row
  (excluding IQR outliers) p = 2.4e-06 vs headline 1.6e-05 — same
  conclusion, so the finding does not depend on the planted 120.5.

## Assumption gates → test selection (the rule firing, from `analysis_log.json`)

| Analysis | Gate evidence | Test chosen by rule |
|---|---|---|
| primary_outcome_by_arm | B: D'Agostino–Pearson p = 3.2e-14, skew 2.74 (the planted outlier inflates kurtosis/skew) → gate fail | Mann–Whitney U |
| clean_outcome_by_arm | both pass (DP p = 0.51 / 0.69), Brown–Forsythe p = 0.91 | Welch t |
| null_outcome_by_arm | B: skew −5.29 (planted −40 outlier) → gate fail | Mann–Whitney U |
| skewed_biomarker_by_arm | both fail (DP p = 0.011 / 0.00057) | Mann–Whitney U |
| response_by_arm | min expected count 25.5 ≥ 5 | Pearson chi-square |
| pre_post_change | differences pass gate | paired t |
| dose_response_corr | both marginals pass | Pearson |
| biomarker_vs_outcome_corr | both fail | Spearman |

The primary outcome is the instructive case: the underlying data are
normal, but one planted extreme value makes the B-group distribution
fail the normality gate, so the pre-declared rule selects
Mann–Whitney — the headline is not switched back to a t-test because
the t-test would also be significant. The sensitivity row shows the
conclusion is unchanged either way.

## Results vs ground truth (`samples/out/results.md`)

| Analysis | Effect [95% CI] | p exact | p Holm | Planted truth | Recovered? |
|---|---|---|---|---|---|
| primary (HL median diff A−B) | −6.86 [−9.76, −3.92] | 1.57e-05 | 9.4e-05 | B−A = +6 | yes (sign flipped by A−B orientation; magnitude ✓) |
| clean (mean diff A−B; d = −0.639 [−1.006, −0.272]) | −2.474 [−3.874, −1.074] | 0.00066 | 0.0026 | +3, d = 0.75 | yes (CI covers 3 and 0.75) |
| null (HL median diff) | 0.455 [−1.32, 2.35] | 0.564 | 0.564 | 0 | yes — correctly **not** significant |
| biomarker (HL median diff) | −3.18 [−4.82, −1.69] | 8.5e-05 | 4.2e-04 | B median higher | yes |
| response (Cramér's V = 0.152; OR 1.86) | rates A 35% / B 50% | 0.0965 | 0.290 | 0.30 / 0.55 planted | not detected at n=120 — reported as such, not massaged |
| pre/post (mean change) | +2.858 [2.071, 3.646] | 6.3e-11 | 4.4e-10 | +3 | yes |
| dose correlation (Pearson r) | 0.735 [0.640, 0.808] | 1.3e-21 | 1.0e-20 | slope 2 | yes |
| biomarker×outcome (Spearman ρ) | 0.129 [−0.053, 0.303] | 0.163 | 0.325 | independent by construction | yes — null respected |

Independent cross-check: recomputing the clean-outcome Welch t with
Python's `statistics` module (separate code path) gives diff = −2.4742,
t = −3.5005, matching the script's −2.474 / −3.501.

## Interpretation excerpt (verbatim from the run)

Clean outcome:

> Headline: mean difference (A_control - B_treatment) = -2.474 (95% CI
> -3.874 to -1.074). Standardized effect: Cohen's d = -0.639 (95% CI
> -1.006 to -0.272); judge practical importance against the domain's
> meaningful difference, not against 0.2/0.5/0.8 conventions alone.
> Test: Welch two-sample t, statistic = -3.501, exact p = 0.0006568,
> Holm-adjusted p = 0.002627 across the declared family. The interval
> excludes the null value at the declared alpha; the effect is
> statistically detectable. Statistical detectability is not practical
> importance — compare the CI with the smallest effect that would
> matter in this domain. Design note: causal language is not licensed
> by this design; report as association/difference observed, not as
> proof that the grouping caused the outcome.

Null outcome:

> Headline: Hodges-Lehmann median difference (A_control - B_treatment)
> = 0.455 (95% CI -1.32 to 2.35). Test: Mann-Whitney U … exact
> p = 0.5642 … The interval includes the null value: the data do not
> detect an effect at the declared alpha. This is absence of evidence,
> not evidence of absence — read the CI width: effects inside the
> interval remain compatible with the data.

## Additional verified paths

- **SQLite input + k-group**: a synthetic 3-species table (planted
  petal-length separation, null sepal width) run via
  `--db … --table measurements`: one-way ANOVA p = 1.3e-75,
  η² = 0.948, Holm pairwise follow-ups all significant; sepal width
  Kruskal–Wallis p = 0.567 (null respected). This is the input shape
  of the fixed dataset cases (SQLite snapshots, 3-class data).
- **Determinism**: re-running the sample command reproduces
  `results.json` byte-for-byte (no randomness in the analysis path;
  figure jitter is a fixed arithmetic sequence).

## Reproduce

```
python3 scripts/stats_analysis.py --data samples/synthetic.csv --spec samples/spec.json --out samples/out
```

Outputs: `samples/out/results.json`, `results.md`,
`analysis_log.json`, `fig_*.svg` (strip+box per two-group analysis).
