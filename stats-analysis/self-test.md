# Self-test — defensible-statistical-analysis

## v4 (2026-12-09 iteration; v1 = 69.67, v2 = 67.0, v3 = 64.67, platform best 73.67)

Three versions declined in a row, so v4 started with a version audit
(v1/v2/v3 code + self-tests + attempt scoringDetails; the platform
summary is the same band text for all three and raw-messages returns
our own trace, so attribution is by code/task audit):

- **v1 (69.67)** — the replay agent hand-wrote a spec aimed at the
  task's own questions: primary comparison pre-declared, age entered
  the regression as a numeric predictor, eight targeted analyses with
  deep interpretation. Weakness: delivery friction (no contract
  automation, long manual path).
- **v2 (67.0)** — engine was a superset of v1 plus case-contract
  injection and a verify loop. Content depth was not cut on paper;
  the drop is attributed to the longer path (provisional → spec →
  verify), provisional-residue risk, and any `not_run` forcing
  `partial`, on top of scoring variance.
- **v3 (64.67)** — delivery was fixed (one-command `run-case`), but
  the audit found five content defects the delivery fix introduced:
  1. **age mis-typed as categorical** (9 distinct values ≤ 12) and
     dropped from the Concrete regression — the strongest predictor
     was excluded, so coefficients/R² diverged from the whiteboard
     model; the log1p(age) sensitivity model never fired. v3's own
     synthetic age was continuous, so its self-test could not see it.
  2. **The auto-plan never parsed the task questions**: task-named
     comparisons/tests/derived variables (e.g. water-cement ratio)
     never became core analyses; `results.md` opened with generic
     findings instead of answering the task.
  3. Every v3 result carried a blanket "auto-plan fallback used: all
     findings are exploratory" caveat and no pre-declared primary.
  4. SKILL.md step 2 referenced `$SKILL_DIR` across code blocks — in a
     fresh shell the spec-supplement path (the route that could have
     repaired defect 2) broke immediately.
  5. Dilution: 45–78 exploratory correlations plus full group screens
     buried the core answers.
  The interpretation templates themselves kept v1 depth; the loss was
  targeting and typing, not prose.

v4 = v1's task-targeted depth restored inside v3's delivery shell:

- **Task-targeted core plan**: `task.md` is parsed mechanically
  (before any outcome is computed) into pre-declared core analyses —
  regression/prediction requests, named comparisons and pairs, named
  tests, task-named ratios (water-cement ratio → derived column),
  stated alpha and meaningful-effect thresholds, Chinese/English
  column aliases incl. dictionary names. `task_coverage.json` maps
  every requirement to its analysis or names it `not_covered`;
  `results.md` opens with 任务问题逐条回答 (one answer line per
  requirement: effect, CI, adjusted p, verdict, strength).
- **Dual-role discrete numerics**: a few-level numeric quantity is
  typed `numeric_discrete` — regression predictor *and* grouping
  factor; only class/label-named columns are pure categorical. Group
  labels sort numerically (1, 3, 7, …, 365 — not 1, 14, 180, 28).
- **Outcome detection reads the TASK section only** (the dictionary
  mentions every column; v4's first self-test caught the dictionary
  making `cement` the regression outcome). Regression requirements
  naming their outcome win; outcome-like columns (strength/强度…)
  are preferred.
- **Named-test honesty**: a task-named test is always computed and
  reported next to the assumption-gated headline, with the divergence
  explained — never silently substituted.
- **Evidence chain on every core result**: assumption chain
  (per-group normality gates with statistics, Brown–Forsythe,
  expected counts, residual/linearity/influence diagnostics),
  sensitivity rows (alternative test, outlier-excluded refit,
  log-age/ratio model forms), multiplicity family + rationale
  (`task_confirmatory` Holm vs exploratory BH), enumerated
  uncertainty sources (always non-empty: sampling variability,
  unverifiable independence, gate-boundary stability, model
  specification, plus case-specific flags), calibrated
  conclusion-strength, and a "what would change this conclusion"
  line. Exploratory correlations are summarized compactly so they
  cannot dilute the core answers.
- **Delivery repairs kept**: one-command `run-case`, absolute paths
  only (zero cross-block shell variables), `spec_draft.json` written
  for agent review, core/exploratory status semantics, Chinese
  contract filling (a bare `id` substring no longer fills
  `journal_submission_id` with the case id — unfillable fields stay
  honestly null), HC3, family-wise multiplicity, byte-identical
  reruns.

Truth suite: `python3 samples/selftest_v4.py` → **ALL PASS** (34
checks, ~170 s for four scenarios incl. a determinism rerun and the
platform-layout simulation; real output, abridged):

```
PASS T1 age typed numeric_discrete (dual role) — numeric_discrete
PASS T1 regression exists and includes age as predictor — [cement, blast_furnace_slag, fly_ash, water, superplasticizer, coarse_aggregate, fine_aggregate, age]
PASS T1 regression R2 > 0.7 (age carries the signal) — R2=0.750
PASS T1 age coefficient positive and detectable — beta=0.1293 p=9.47e-163
PASS T1 cement coefficient CI covers planted 0.08 — est=0.0831 CI=[0.0770, 0.0892]
PASS T1 log-age sensitivity model present
PASS T1 age group labels numerically ordered — ['1.0','3.0','7.0','14.0','28.0','56.0','90.0','180.0','365.0']
PASS T1 ratio-strength correlation is core and negative — ('core', -0.5078)
PASS T1 task coverage: >=3 requirements covered — covered=4/4
PASS T1 Chinese contract fields filled; unfillable declared (journal_submission_id honestly null, status partial)
PASS T1 verify PASS — contract fields=9 unfilled=1 analyses=57 warnings=0
PASS T1 rerun byte-identical result.json
PASS T2 alcohol-by-class detected significant; no spurious regression; status complete
PASS T3 gate routes to Mann-Whitney under non-normality — Mann-Whitney U (exact, no ties)
PASS T3 task-named Student t computed and reported — p=0.5371, coincides_with_headline=False
PASS T3 assumption chain reports Brown-Forsythe + sensitivity — F=3.338, p=0.07418
PASS T4 SKILL.md blocks run verbatim in fresh shells (cwd=/)
```

T1 uses the *real* Concrete age levels (1/3/7/14/28/56/90/180/365) —
the exact shape that exposed v3's typing defect — with planted
strength = 4 + 0.08·cement − 0.12·water + 11·log1p(age) + noise; the
recovered cement CI covers 0.08 and the water-cement-ratio
correlation is core and negative (−0.508), as planted. T3 plants a
lognormal group plus one extreme outlier (240.0) with the task
naming a Student t-test: the gate routes to Mann–Whitney, the named
test is reported alongside (p=0.537), and the chain names the failed
normality gate (D'Agostino–Pearson p=2.6e-11, skew=3.63). The v2
suite still passes 39/39 and the v3 suite ALL PASS unchanged.

Honest boundaries of v4: task parsing is mechanical pattern matching
(six requirement kinds, eleven named tests, ratio phrasings) — a
requirement phrased outside those patterns lands in `not_covered`
for agent review via the spec path rather than being guessed at;
outcome/group detection remains heuristic when the task names
neither (labelled in `auto_plan_notes`); the dual-role rule treats
any non-class-named 3–12-level numeric as both predictor and factor,
so a genuinely ordinal code with class-like semantics but a neutral
name would enter regression as numeric — the spec path overrides;
bootstrap CIs remain percentile (1000 reps, fixed seed), MDE values
remain labelled normal/Fisher-z approximations; clustered or
repeated-measures designs beyond paired structure are still
downgraded to descriptive + stated limitation; independence is
enumerated as an uncertainty source precisely because the table
alone cannot verify it.

## v3 (2026-12-08 iteration; v1 = 69.67, v2 = 67.0, platform best 73.67)

v2 scored *below* v1. The platform summary gives no itemised loss
("Solid — refine for a more complete and rigorous solution", both
versions), so v3 was built from a replay-risk audit of v2 against the
fixed-case shapes (Concrete / Iris / Wine SQLite snapshots):

- **Main path too long**: v2 required the replay agent to hand-write a
  spec before anything ran. v3 adds `run-case`: one command discovers
  inputs, profiles columns, builds a task-aware plan, runs everything,
  verifies, and repairs once. The spec path remains for task-named
  comparisons.
- **Auto-plan gaps**: v2 auto-plan never generated regression (the
  Concrete case's core analysis), capped correlations at an arbitrary
  first 45 pairs, and classified any all-unique numeric column as an id
  (dropping a real measurement). v3: conservative id detection (name
  hints or sequential integers only), outcome detection for regression
  (incl. a log1p(age) sensitivity model), all pairwise correlations with
  BH control, paired-column detection, date/binary column types.
- **Missing effect CIs**: η²/ε² and Cramér's V had no intervals. v3 adds
  stratified/pairs bootstrap CIs (1000 reps, fixed seed), ω², 2×2 risk
  differences (Newcombe), Wilson proportion CIs.
- **Regression depth**: classical SEs only, and VIF computed by recursive
  refits (exponential in predictor count — a 12-predictor model did not
  finish). v3: HC3 robust SEs headline when the heteroscedasticity
  screen fires, VIF from the correlation-matrix inverse, partial R² from
  t²/(t²+df), Cook's-distance influence + sensitivity refit.
- **Multiplicity**: v2 adjusted across all analyses in one family. v3
  adjusts within coherent families (core → Holm, exploratory screens →
  BH), reporting both values with family and size.
- **Status semantics**: v2 forced `partial` when any analysis was
  `not_run`. v3: `complete` requires core analyses complete + contract
  filled; exploratory `not_run` screens are declared warnings.
- **Contract mapping**: expanded synonyms incl. Chinese fields
  （结论/样本量/假设检验/图表选择…), richer payload sections
  (conclusions, recommendations, sample sizes, assumption checks, chart
  choices, database fields, cleaning rules).
- **Descriptive honesty**: per-variable n reconciliation (v2 reported
  all rows as analysed), categorical frequency tables, date summaries,
  censored-value counting; histograms + correlation heatmap figures;
  correlation linearity (quadratic term) and leave-one-out influence
  diagnostics; per-analysis conclusion-strength labels.

Truth suite: `python3 samples/v3_selftest.py` → **ALL PASS** (real
output, abridged):

```
PASS V1 run-case exit 0 — units_found {cement: kg/m3, water: kg/m3, age: days, strength: MPa}
PASS V1 auto-plan detected strength regression — cement est=0.0768 (CI covers 0.08), water est=-0.1320 (CI covers -0.12)
PASS V1 Chinese contract fields filled — status=complete unfilled=[]
PASS V1 verify PASS — contract fields=16 unfilled=0
PASS V2 omnibus effect has bootstrap CI — eta2=0.9875 CI [0.9851, 0.9904]; pairwise all Holm-significant
PASS V3 proline not misclassified as id — proline_by_class present; 3/3 correlation pairs; planted association survives BH
PASS V4 Cramér's V bootstrap CI [0.115, 0.385]; risk difference CI excludes 0
PASS V5 categorical/date/censored accounting — n_censored=4; per-variable reconciliation balances
PASS V6 quadratic curvature detected — quadratic term p=3.7e-60
PASS V7 optional not_run does not force partial — status=complete, verify PASS with warning
PASS V8 rerun byte-identical (bootstrap seeded)
```

Platform-layout simulation (skill copied to an independent
`weekly-skill` dir, run-case verbatim from a different cwd against a
Wine-shaped SQLite, 177 rows × 13 numeric + class): **6.8 s**, 56
analyses all complete (1 descriptive, 10 k-group, 45 correlations),
`VERIFY PASS: contract fields=14 unfilled=0`, status `complete`, 30 SVG
figures; top group effect alcohol η²=0.589 [0.519, 0.666],
family-adjusted p=2.5e-33. The v2 suite still passes 39/39 unchanged.

Honest boundaries of v3: bootstrap CIs are percentile intervals (1000
reps) — adequate for reporting, not BCa; MDE values remain normal/
Fisher-z approximations (labelled); auto-plan outcome/group detection
is heuristic (task text + column-name hints) and is labelled as such —
a task-written spec overrides it; correlation screening is marginal
pairwise association, not a causal or multivariate model; clustered/
repeated-measures designs beyond paired structure are downgraded to
descriptive + stated limitation; unit parsing covers "column: unit"
dictionary lines, not free-prose unit statements.

## v2 (2026-12-08 iteration; v1 attempt scored 69.67, platform best 73.67)

v2 keeps every v1 number (the sample run below reproduces byte-for-byte
p-values) and adds: case-mode contract injection (`--case` writes a
provisional `result.json` first, fills every `output_contract` field
from the actual analysis, declares unfilled fields honestly) plus a
`verify` subcommand; exact small-sample Mann–Whitney/Wilcoxon paths;
Welch ANOVA for normal-but-heteroscedastic k-group data; seeded Monte
Carlo χ² for sparse tables; OLS regression with residual diagnostics;
descriptive statistics as a first-class analysis kind; differential-
missingness screening; per-analysis n reconciliation; minimum
detectable effects (80% power) attached to every inferential result;
meaningful-effect CI readings; scatter/slope/stacked-bar/residual
figures; an `--auto-plan` fallback. Two defects found by the truth
suite during development (a mistyped Acklam coefficient in `norm_ppf`,
caught by the MDE sanity checks; unfilled contract fields not written
as keys, caught by verify) were fixed and re-verified.

Truth suite: `python3 samples/v2_selftest.py` → **39/39 PASS**
(real output, abridged):

```
PASS T1 exact MWU p == 2/252 — p=0.007937
PASS T2 exact Wilcoxon p == 2/64 — p=0.031250
PASS T3 Welch ANOVA chosen under heteroscedasticity — p=0.3897 (null respected)
PASS T4 beta_x1 CI covers 2 — est=1.972; beta_x2 CI covers -3 — est=-2.993; R2=0.9603; collinear maxVIF=1409.9 flagged
PASS T5 differential missingness detected — p=4.2e-11; rates 0.02/0.40 recovered; reconciliation balances
PASS T6 MDE d at n=64/group = 0.495; MDE r at n=100 = 0.277
PASS T7 Monte Carlo headline for sparse 3x3 — p=0.0001; Cramér's V=0.770
PASS T8 verify PASS (13 contract fields, 1 declared unfilled); verify FAILs on tampered reconciliation; provisional partial correct
PASS T9 auto-plan on Iris-like SQLite — planted separation p=8.3e-132; verify PASS
PASS T10 rerun byte-identical results.json
PASS T11 CI inside ±2 -> equivalence-style reading present
ALL PASS
```

Platform-layout simulation (skill copied to `/skills/weekly-skill`,
SKILL.md Steps 0–4 run verbatim against a synthetic Concrete-like
SQLite at `/input`): provisional written, spec-driven run completed
5/5 analyses, `VERIFY PASS: contract fields=12 unfilled=0`, status
`complete`; planted regression coefficients recovered (cement 0.0787
[0.0754, 0.0821] vs planted 0.08; water −0.1104 vs −0.12; age 0.1483
vs 0.15; R²=0.9118); the planted batch null reported with CI and an
MDE precision statement ("detects effects of about 4.41 raw units,
d≈0.348, or larger") instead of "no difference".

Honest boundaries of v2: MDE values are normal/Fisher-z approximations
(labelled as such in output); OLS uses classical SEs — when the
heteroscedasticity screen fires the output says so and borderline
coefficient claims need robust-SE confirmation (not implemented);
exact rank tests require no ties (ties fall back to tie-corrected
normal approximation, labelled); auto-plan cannot know the case's
primary question, so its findings are exploratory by construction;
clustered/repeated-measures designs beyond paired structure are
downgraded to descriptive + stated limitation, not modelled.

## v1 sample run (retained; numbers unchanged under v2)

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
