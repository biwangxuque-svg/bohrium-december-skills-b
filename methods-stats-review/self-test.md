# Self-test record — research-methods-statistics-review (2026-12-08)

All samples are fictional and were written for workflow
verification only (`sample/`). No official case material was
used. Script runs below are real executions of the bundled
`stats_recheck.py` (Python 3, stdlib only).

## 1. Recomputation — consistent sample

Input: `sample/stats-consistent.json` — 10 checks spanning
all ten script kinds (Student t, Welch mean-difference CI,
chi-square, paired t, correlation, percentage, proportion
sum, ANOVA df + F→p, CI from SE, p/CI coherence), with
reported values that are the correctly rounded recomputations.

Command:
`python3 stats_recheck.py sample/stats-consistent.json --json sample/consistent-report.json`

Real result (exit code 0):

```json
"summary": {"checks_run": 10, "ok": 10, "mismatch": 0,
            "decision_error": 0, "cannot_recompute": 0},
"pass": true
```

Excerpt (C01, two-group t):

```
pooled variance = ((40-1)*3.2^2 + (40-1)*2.8^2)/(40+40-2) = 9.0400
SE = sqrt(9.0400*(1/40+1/40)) = 0.6723; df = 40+40-2 = 78
t = (12.4 - 10.1)/0.6723 = 3.4210; two-sided p = 0.000996
```

Reported t "3.42", df 78, p "0.001" all verdict `ok` under
rounding tolerance. Inequality reporting is handled: C05
reports p "<0.001" against recomputed p = 0.000309 → `ok`,
decision consistent.

## 2. Recomputation — planted-errors sample

Input: `sample/stats-planted-errors.json` — 9 checks with
planted defects: a t/p pair that flips significance, a
chi-square with wrong statistic, wrong df and flipped
significance, a wrong percentage, part-counts summing past
the total, a wrong ANOVA df, an incoherent p/CI pair, a
correlation p that flips significance, a wrong CI, and one
numerically correct chi-square whose smallest expected
count (0.75) violates the chi-square approximation.

Command:
`python3 stats_recheck.py sample/stats-planted-errors.json --json sample/planted-report.json`

Real result (exit code 1):

```json
"summary": {"checks_run": 9, "ok": 1, "mismatch": 5,
            "decision_error": 3, "cannot_recompute": 0},
"pass": false
```

Per-check verdicts (real output):

| id | kind | verdict | what the recomputation showed |
|----|------|---------|-------------------------------|
| E01 | t_test | decision_error | t recomputed 1.6374 (reported "2.31"); p recomputed 0.106970 (reported "0.024") — significance flips |
| E02 | chi_square | decision_error | chi2 recomputed 0.5031 (reported "4.02"); df recomputed 1 (reported 2); p recomputed 0.478122 (reported "0.045") |
| E03 | percentage | mismatch | 100*23/80 = 28.7500% (reported "31.5") |
| E04 | proportion_sum | mismatch | part counts sum to 45 against reported total 40 (each part percentage itself consistent with base 40) |
| E05 | anova_df | mismatch | df_within = 60-3 = 57 (reported 59) |
| E06 | p_ci_coherence | mismatch | CI [0.02, 0.48] excludes null 0.0 while reported p 0.21 is not significant at alpha=0.05 |
| E07 | correlation | decision_error | r=0.18, n=40 → t = 1.128, p ≈ 0.266 (reported "0.04") |
| E08 | ci_from_se | mismatch | 1.20 ± 1.9600*0.50 = [0.2200, 2.1800] (reported ["0.45","1.95"]) |
| E09 | chi_square | ok + warning | chi2/df/p all match, but smallest expected count = 0.75 (< 5): assumption warning issued, correctly **not** counted as a numeric mismatch |

E09 is the control case for the skill's core distinction: a
numerically faithful report of an inappropriate test is a
Face-3 method finding, not a recomputation error, and the
script keeps the two apart.

## 3. Worked review sheet — manuscript excerpt

Input: `sample/manuscript-excerpt.md` (fictional; planted
defects aligned with E01/E03/E06/E07 above). Findings as
the skill issues them (excerpt; anchors use the excerpt's
section names):

| id | face | type | severity | finding (basis → fix) |
|----|------|------|----------|------------------------|
| F-01 | F1 | factual_error | S1 | Abstract claims a "randomized trial"; Methods state volunteers "chose whether to join the intervention group or the control group" (MS Abstract vs MS §Methods—Study design). Self-selection destroys the randomization basis for the causal headline. Fix: relabel as a self-selected comparison study, or supply the actual randomization procedure if one was used; soften all causal language accordingly. |
| F-02 | F1/F5 | norm_issue (selective_reporting) | S1 | Primary outcome per Methods is PSQI total (p = 0.31, null); the abstract headlines secondary outcome sleep latency. Undisclosed outcome switching promotes a null trial to a positive one. Fix: report PSQI as the primary result in the abstract; label latency as secondary/exploratory. |
| F-03 | F3 | factual_error (recomputation_mismatch) | S1 | Headline t = 2.31, p = 0.024 does not recompute from the manuscript's own 8.2 ± 2.5 vs 7.1 ± 2.7, n = 30/30: t = (8.2-7.1)/0.6718 = 1.6374, df = 58, p = 0.107 (script E01, decision_error). The claimed significant improvement is unsupported by the reported numbers. Fix: correct t/p to the recomputed values or supply the analysis output that produced 2.31; withdraw the significance claim unless the output supports it. |
| F-04 | F3 | norm_issue (multiplicity) | S2 | 12 outcomes tested at uncorrected alpha = 0.05 (MS §Methods—Statistics names no correction); the one highlighted correlation (r = 0.18, n = 40, reported p = 0.04) recomputes to p ≈ 0.266 (script E07, decision_error) and would not survive any standard correction in any case. Fix: correct the p-value; prespecify a primary family or apply a stated correction; label remaining tests exploratory. |
| F-05 | F5 | factual_error (numeric_inconsistency) | S2 | Daytime fatigue: 95% CI [0.02, 0.48] excludes the null while p = 0.21 (script E06). The two cannot both come from the same test at the stated level. Fix: identify which is wrong (or state that CI and p come from different methods, and why). |
| F-06 | argument_chain | factual_error (conclusion_overclaim) | S1 | "Prove … has no effect on daytime fatigue" (MS §Discussion) rests on p = 0.21 with CI [0.02, 0.48] — absence of evidence stated as evidence of absence, and incoherent with its own CI (F-05). Fix: replace with "no statistically significant effect was detected; the CI does not exclude effects up to 0.48". |
| F-07 | argument_chain | factual_error (conclusion_overclaim) | S2 | Conclusion claims causal improvement "in adolescents"; participants were adult university volunteers (MS §Methods) in a self-selected design (F-01). Both causation and population exceed the evidence. Fix: restrict to associational language in the studied adult volunteer population. |
| F-08 | F2 | factual_error (variable_definition) | S2 | Obesity defined as BMI ≥ 28 in Methods but BMI ≥ 24 in the Table 1 footnote. Group membership — and any obesity-stratified result — differs under the two definitions. Fix: state one definition, recompute affected table entries, note the correction. |
| F-09 | F4 | insufficient_evidence | S3 | No sample-size calculation ("recruited as many as possible"); 86 enrolled vs 80 analyzed with the 6 exclusions unexplained beyond "incomplete diaries" and no per-group attrition. Cannot judge adequacy or differential attrition. Fix: report the calculation basis or state the study as exploratory with precision (CI widths) as the interpretive frame; give per-group flow counts. |
| F-10 | F5 | norm_issue (reporting_gap) | S3 | Table 2 reports means/SDs without per-group n; tests named only as "t-tests" (no Student/Welch, no sidedness); primary outcome reported as bare p = 0.31 without effect size or CI. Fix: add n per group per analysis, name each test with statistic and df, report effect estimates with 95% CIs. |
| F-11 | F5 | factual_error (numeric_inconsistency) | S3 | "23 responders (31.5%)" of 80 recomputes to 28.8% (script E03). Baseline-table percentage; does not touch conclusions. Fix: correct to 28.8% (23/80). |
| F-12 | F3 | insufficient_evidence | cannot_judge | Normality/variance assumptions for the t-tests: no diagnostics or robustness checks reported, and no raw data provided. Verdict cannot_judge — supply assumption checks or a nonparametric sensitivity analysis. (Recorded as 待复核， not as a pass or a fail.) |

Face verdicts: F1 problem, F2 problem, F3 problem, F4
problem, F5 problem; argument chain problem. Coverage
classes: method design checked, statistical reporting
checked, argument chain checked, factual verification
checked (numeric facts), citation support not applicable
(excerpt carries no citations), academic norms checked
(registration/ethics statements absent from the excerpt —
would be `cannot_judge` on a full manuscript, since the
excerpt may simply omit the statements section).

Note the severity discipline the sheet enforces: the same
script verdict class (`mismatch`) yields S1 in F-03
(headline significance flips), S2 in F-05 (incoherent
evidence under a conclusion) and S3 in F-11 (baseline
percentage), because severity follows consequence, not
error category.

## 4. Reproduction

```
cd methods-stats-review
python3 stats_recheck.py sample/stats-consistent.json
python3 stats_recheck.py sample/stats-planted-errors.json
```

Both samples are deterministic; reruns reproduce the
summaries above byte-for-byte (JSON key order stable).
