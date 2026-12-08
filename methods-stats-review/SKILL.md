---
name: research-methods-statistics-review
description: Review the research methods and statistics of a scientific manuscript across five faces — study design, variable definitions, statistical methods, sample size and power, and results reporting — producing an author-answerable review sheet in which every finding is anchored to a manuscript location, typed (factual error / insufficient evidence / norm issue / advisory), graded by consequence (invalidates conclusion / weakens / reporting gap / advisory), backed by recomputed arithmetic wherever reported numbers allow it, and paired with a concrete fix. Use when a manuscript's methods and statistics must be audited with evidence a second reviewer can re-run.
---

# Research Methods & Statistics Review — 研究方法与统计审查

## Principle

A methods review is useful only if the author can answer it
point by point: which section, table or sentence is wrong,
what kind of defect it is, how much it matters, what the
evidence is, and what to change. This skill produces that
review sheet. It never issues a verdict from impression:
every finding carries a manuscript anchor, and every numeric
claim that can be recomputed from reported values is
recomputed, with the arithmetic shown.

Three distinctions are absolute:

- **"Not reported" is not "done wrong."** If the manuscript
  does not state how randomization was performed, the finding
  is a reporting gap with a `cannot_judge` verdict on the
  underlying conduct — not an accusation that randomization
  failed. Conversely, a stated method that contradicts the
  stated design is a factual finding, not a gap.
- **Severity follows consequence, not category.** A wrong
  percentage in a baseline table and a wrong p-value under
  the headline conclusion are both "numeric errors"; only
  the second invalidates a conclusion. Grade by what breaks.
- **Recomputation outranks impression.** Where reported
  summaries (means/SD/n, counts, r/n, estimate/SE, design
  dimensions) determine a statistic, the recomputed value is
  the evidence. Where they do not (medians without raw data,
  model-based estimates without the model), the item is
  marked `not_recomputable` with the reason — never
  approximated into a verdict.

## Runtime contract

- Inputs: `/input/case.json` and `/input/task.md`; the
  manuscript and any materials (tables, figures,
  supplementary files, statistical output) under `/input/`
  in whatever form the case provides. Read the actual files;
  never infer methods or numbers from filenames or labels.
- Work under `/app/work/`. Deliver under `/app/output/`,
  including `result.json` carrying `case_id` and **every**
  field of the case `output_contract`, plus the full review
  report as an editable artifact (findings sheet, recomputation
  record, coverage checklist).
- Write a provisional `result.json` early (case_id, contract
  fields, honest `status: partial`, faces inventoried so
  far), then improve it incrementally. Budget: 64 model
  requests / 900 s / 16384 tokens per response — spend it on
  the abstract's claims, the primary analysis and the
  conclusions first, but account for every inventoried
  statistic and every check item, judged or explicitly
  unchecked.
- Honest status always: `completed` only when all five faces
  and the coverage checklist (Step 1) are resolved and every
  inventoried statistic has a recomputation verdict or an
  explicit `not_recomputable` / unchecked mark; otherwise
  `partial` with the limits named. Record materials used,
  uncertainties, and what was not checked. Never fabricate
  data, test results, sample sizes, or benchmark scores.

## Step 1 — Inventory materials and fix the audit frame

1. List everything provided: manuscript file(s) and version,
   sections present, tables/figures and whether their
   contents are legible/extractable, supplementary material,
   any statistical output or data dictionary. Assign the
   manuscript ID `MS` and stable anchors:
   `MS §<section> ¶<paragraph>`, `MS Table <n>`,
   `MS Fig. <n>`, plus page numbers when paginated.
2. Identify the study design **as conducted**, from the
   Methods text (not from the label in the title/abstract):
   design family (randomized trial, cohort, case–control,
   cross-sectional, diagnostic accuracy, qualitative-quant
   mix, simulation, …), unit of allocation/observation,
   comparator, follow-up structure. A label–conduct mismatch
   is itself a finding (Step 4, Face 1).
3. Declare the coverage frame before judging. Five review
   faces (each ends `pass` / `problem` / `cannot_judge` /
   `not_checked` + reason):
   F1 study design, F2 variable definitions, F3 statistical
   methods, F4 sample size & power, F5 results reporting.
   Six coverage classes (each ends checked / not applicable
   / not checked + reason): factual verification, citation
   support, method design, statistical reporting, argument
   chain, academic norms. This skill's home ground is F1–F5
   plus the statistical-reporting, method-design and
   argument-chain classes; factual/citation/norm classes are
   checked where they bear on methods claims (e.g. a cited
   power reference that does not contain the claimed effect
   size, missing ethics/registration statements visible in
   the materials) and otherwise marked with the reason —
   silence is not a verdict.

## Step 2 — Extract the reviewable units

Build two inventories before judging anything:

**Design-and-methods inventory** — one row per stated fact:
research question/hypothesis as stated; primary outcome and
any stated secondary outcomes; eligibility criteria;
allocation method; blinding (who, how); comparator/control
condition; every variable definition (exposure, outcome,
covariates, grouping variables: definition, measurement
instrument, unit, coding, cutpoints); missing-data handling
as stated; sample-size statement; analysis population
(ITT/per-protocol/complete-case); statistical tests/models
named, with the outcome each is applied to; multiplicity
handling; software if stated. Record the anchor for each
row. Absences are rows too ("no sample-size statement
found in MS §Methods"), because Step 4 grades absences.

**Statistics inventory** — one row per reported statistic:
every test statistic with its df, every p-value, every
effect estimate with CI/SE, every percentage with its
count/base where given, every n (total and per group, per
analysis), in text, tables, figures and abstract — the same
quantity in two places is two rows (they can disagree).
Assign `stat_id` S001, S002, … in manuscript order. For
each row record what recomputation inputs the manuscript
itself supplies (e.g. means/SD/n for a t; the 2×2 counts
for a chi-square) or mark the row `not_recomputable` with
the missing input named.

## Step 3 — Recomputation layer

Transcribe every recomputable statistics-inventory row into
the script's structured input, preserving the manuscript's
rounding and inequality forms (`"2.31"`, `"<0.001"`), then
run:

```
python3 stats_recheck.py <stats-input.json> [--alpha 0.05] [--json recheck.json]
```

It recomputes: Student/Welch t and paired t from summaries;
chi-square (with expected counts and df) from tables;
percentages and count sums; correlation significance; ANOVA
df and F→p; CIs from estimate+SE (z or t) and from two-group
summaries; and p-value/CI coherence. Comparison uses
rounding tolerance — a value matches when the recomputed
number rounds to the reported number at the reported
decimals — and p-values additionally get a
significance-decision check at the manuscript's stated
alpha (default 0.05, two-sided, unless the manuscript
states otherwise).

Record every script verdict as evidence:

- `decision_error` — recomputed p crosses alpha against the
  reported claim: the significance conclusion printed in the
  manuscript is not supported by its own numbers. Always a
  finding; severity by what rests on it.
- `mismatch` — value beyond rounding tolerance: a finding
  with the recomputed value and arithmetic quoted.
- assumption warnings (e.g. smallest expected count < 5) —
  findings about test choice (Face 3), not numeric errors.
- `cannot_recompute` — the row stays in the ledger as
  unchecked-by-recomputation with the reason; judge it by
  the qualitative checks of Step 4 instead.

If a statistic's form is outside the script's kinds
(regression coefficients without SEs, survival estimates,
Bayesian intervals), do the equivalent hand check where
arithmetic allows (e.g. CI width vs SE, HR CI symmetry on
the log scale) and record that the script layer was
substituted — never report script results that did not run.

## Step 4 — The five faces

Work face by face. Every finding needs: anchor(s), finding
type (Step 6 taxonomy), the basis (quoted manuscript text,
recomputed arithmetic, or the two anchors that collide),
severity, and a concrete fix. A face with no findings still
gets a `pass` verdict listing what was checked.

### F1 — Study design （研究设计审查）

- **Question–design alignment**: can this design answer the
  stated question? (Causal question + cross-sectional
  design = misalignment; prevalence question + case series
  = misalignment.) Name the question as stated and the
  design as conducted.
- **Label vs conduct**: "randomized", "double-blind",
  "prospective", "controlled" in title/abstract vs what
  Methods actually describes (self-selected groups,
  unblinded assessment, retrospective records). Each
  unsupported label word is a finding.
- **Comparator and controls**: is there a comparator where
  the claim is comparative? Negative/positive controls,
  sham/placebo, usual care — present, absent, or
  inappropriate for the claim?
- **Allocation and bias control**: randomization method and
  allocation concealment where randomization is claimed;
  blinding of participants, providers, assessors, analysts
  as relevant; confounding control strategy for
  observational designs (restriction, matching, adjustment
  set with rationale); selection-bias exposure (sampling
  frame, response/attrition).
- **Endpoint discipline**: primary outcome and hypothesis
  stated before results; outcomes in Results that never
  appear in Methods (or vice versa); composite outcomes
  whose components move in opposite directions; surrogate
  endpoints carrying clinical conclusions.
- **Unit-of-analysis integrity**: clustering (patients
  within sites, repeated measures within subjects, litter/
  classroom effects) recognized in design and carried into
  analysis; pseudoreplication (technical replicates counted
  as independent n) is a design-level finding.

### F2 — Variable definitions （变量定义审查）

- **Definition completeness**: exposure, outcome,
  covariates and grouping variables each have a definition,
  measurement instrument/method, unit and coding. A
  variable that appears in Results without a Methods
  definition is a finding.
- **Consistency of definition**: the same variable defined
  identically in Methods, tables, footnotes and supplements
  (cutpoints, reference categories, time windows, units).
  Two different cutpoints for one variable = factual
  inconsistency, graded by whether group membership — and
  hence results — change.
- **Cutpoints and categorization**: dichotomization of
  continuous variables justified (clinical threshold,
  prespecified) or arbitrary/data-driven; information loss
  acknowledged; categories exhaustive and mutually
  exclusive.
- **Measurement validity as reported**: instrument named
  with reliability/validity basis where the claim depends
  on it; assay/detection limits, calibration, and handling
  of below-limit values stated where relevant.
- **Missing data at the variable level**: amount missing
  per variable, mechanism discussion, handling method
  (complete-case, imputation model, sensitivity analysis)
  — "excluded incomplete cases" without counts is a gap.
- **Type–model match**: variable type (continuous, binary,
  ordinal, count, time-to-event) vs the model applied to
  it in Face 3; ordinal outcomes forced into linear models
  or binary outcomes into t-tests without justification are
  findings here, cross-referenced in F3.

### F3 — Statistical methods （统计方法审查）

- **Test choice vs data structure**: each named test
  against the outcome type, group structure, pairing,
  independence and distribution. Paired data analyzed as
  independent (or vice versa), repeated measures flattened
  into independent observations, clustered data without
  cluster-robust/mixed handling — findings with the
  design anchor and the test anchor colliding.
- **Assumptions**: normality/variance/proportional-hazards/
  linearity assumptions stated and checked (diagnostics,
  robustness checks), or a method chosen that does not
  need them. "Data were normally distributed" asserted
  without any check on small samples is an evidence gap;
  a clearly violated assumption with no remedy is a method
  error.
- **Multiplicity**: number of tests/outcomes/subgroups vs
  correction or hierarchical/gatekeeping strategy; a
  single p ≈ 0.04 highlighted out of many uncorrected
  tests is graded on the multiplicity context, with the
  count of tests quoted.
- **Model specification**: covariate adjustment set
  justified (confounders vs mediators/colliders),
  interactions prespecified or exploratory-labelled,
  overfitting exposure (events-per-variable for logistic
  models), variable-selection method disclosed.
- **Sensitivity and robustness**: prespecified sensitivity
  analyses present where assumptions are fragile (missing
  data, outliers, model form); absence where conclusions
  hinge on one fragile choice is a weakness finding.
- **Recomputation cross-check**: every Step 3
  `decision_error`/`mismatch` lands here as a finding
  (type `recomputation_mismatch`) unless it is purely a
  transcription slip in a table with correct text values —
  then it is a reporting finding (F5) and the two anchors
  are quoted.

### F4 — Sample size and power （样本量与检验效能审查）

- **A priori calculation**: present or absent; if present,
  its inputs are checkable: target effect size and its
  source (prior study, pilot, minimal clinically important
  difference), alpha, power, allocation ratio, attrition
  allowance, and whether the calculation matches the
  primary analysis actually performed. An effect-size
  source that does not contain the claimed value is a
  factual finding.
- **Achieved vs planned**: enrolled, excluded, analyzed
  numbers reconcile across flow diagram, text and tables
  (Step 3 count checks feed this); shortfalls and their
  handling (extended recruitment, revised power) stated.
- **Attrition and exclusions**: losses by group with
  reasons; differential attrition addressed; analysis
  population (ITT vs per-protocol vs complete-case) named
  and consistent with the conclusions drawn.
- **Power misuse**: post-hoc ("observed") power computed
  from the observed effect used to excuse a null result is
  a method finding; a null result interpreted as "no
  effect" without a precision argument (CI width vs
  meaningful effect) is graded in Step 5. Small-sample
  claims of precision are checked against the reported CI
  width, not against hope.

### F5 — Results reporting （结果报告审查）

- **Effect sizes with uncertainty**: estimates reported
  with CIs (and exact p-values), not p-values alone;
  "significant/not significant" as the only quantitative
  language is a reporting gap.
- **Test identification**: every p-value traceable to a
  named test with statistic and df (e.g. t(58) = 1.64,
  p = 0.107), sidedness stated where non-default; bare
  "p < 0.05" without statistic is a gap.
- **Denominators everywhere**: n per group per analysis in
  tables as well as text; percentages with counts and
  bases; flow numbers consistent (feeds Step 3).
- **Internal numeric consistency**: abstract vs text vs
  tables vs figures vs conclusions — same quantity, same
  value, same direction, same significance language.
  Significance words must cohere with reported p/CI
  ("significant" at p = 0.08; "no effect" under a CI that
  includes meaningful effects). Every collision quotes
  both anchors.
- **Guideline fit**: reporting elements expected for the
  design family (CONSORT for trials, STROBE for
  observational, STARD for diagnostic accuracy, ARRIVE
  for animal studies, …) — check the elements that bear
  on methods judgement (registration, protocol access,
  harms, funding/ethics statements) and name the guideline
  applied; do not grade a manuscript against a guideline
  for a different design.
- **Selective reporting signals**: outcomes, subgroups or
  timepoints in Methods missing from Results; results
  emphasized that were not prespecified; "data not shown"
  carrying a conclusion. Each signal quotes the Methods
  anchor and the Results anchor (or its absence).

## Step 5 — Conclusion calibration （论证链）

Compare every conclusion sentence (abstract, discussion,
conclusions) against what F1–F5 support:

- **Causal calibration**: causal verbs ("improves",
  "reduces", "proves", "leads to") require a design that
  supports causation as conducted; observational
  associations support associational language. Grade by
  whether the causal claim is the paper's headline.
- **Strength calibration**: "demonstrates/proves" vs
  "suggests/is consistent with" against the evidence
  (single small study, borderline p, uncorrected
  multiplicity, fragile sensitivity).
- **Absence claims**: "no effect / no difference" requires
  precision (CI excludes meaningful effects) or an
  equivalence design; a non-significant p with a wide CI
  supports only "not detected".
- **Scope calibration**: population, setting, dose,
  duration and comparator in conclusions vs those studied;
  subgroup findings promoted to whole-population claims;
  surrogate outcomes promoted to clinical claims.
- **Load-bearing check**: for each S1/S2 candidate, name
  the conclusion sentence that falls if the finding stands.
  If none falls, the severity is wrong — regrade.

## Step 6 — Finding taxonomy and severity

Each finding carries exactly one primary type:

- `factual_error` — the manuscript states something its own
  numbers/text contradict (recomputation mismatch, two
  definitions of one variable, df incompatible with n,
  label contradicted by Methods).
- `insufficient_evidence` — the claim may be true but the
  manuscript supplies no checkable basis (assumptions
  asserted unchecked, sample-size basis missing,
  "data not shown" under a conclusion).
- `norm_issue` — deviation from reporting/method norms for
  the design family (missing registration/ethics statement,
  p-only reporting, uncorrected multiplicity presented as
  confirmatory).
- `advisory` — improvements that strengthen without
  changing verdicts (add effect-size CIs, prespecify
  sensitivity analyses, report exact p).

Severity grades by consequence for the manuscript's
conclusions:

- **S1 — invalidates conclusion**: a decision error under
  the headline result; design incapable of supporting the
  central claim (causal conclusion on a design that cannot
  identify causation, pseudoreplication inflating the key
  test); primary outcome switched to a significant
  secondary without disclosure; numbers that reverse the
  reported direction.
- **S2 — weakens**: uncorrected multiplicity around the
  key finding; assumption violations with plausible impact;
  differential attrition unaddressed; conclusion scope
  exceeding the studied population; key numbers
  irreconcilable between text and tables.
- **S3 — reporting gap**: missing n per group, unnamed
  tests, absent sample-size rationale where results are
  otherwise checkable, percentages without bases,
  guideline elements missing. The science may be sound;
  the record does not let a reader verify it.
- **S4 — advisory**: precision and transparency
  improvements (exact p instead of thresholds, CI for
  secondary estimates, sensitivity analysis suggested).

Per-item verdicts in the ledger: `pass` (checked, no
problem), `problem` (finding issued), `cannot_judge`
(materials insufficient — name what is missing), and
`not_checked` (out of scope or budget, with reason). These
map to the required result states 通过 / 问题 / 待复核 /
未检查项； `cannot_judge` items are the 待复核 set and must
list the exact material that would decide them.

Every finding's fix must be concrete and minimal: correct
the number to the recomputed value (arithmetic cited);
report the missing element (named); re-run the named
analysis with the correct structure (paired/clustered/
corrected); soften the conclusion to the supported
strength/scope (replacement wording offered); disclose the
outcome switch and restore the primary result; or "supply
the missing material — the point cannot be judged from the
manuscript as provided". Fixes never invent data, analyses
or references.

## Step 7 — Assemble, self-audit, deliver

Deliverables per case (mapped into `output_contract`
fields):

1. **Review sheet** (`review.template.json` schema): one
   row per finding — face, type, severity, anchors, basis
   (quotation / recomputed arithmetic / colliding anchors),
   verdict, concrete fix; plus pass/cannot_judge/
   not_checked rows so coverage is explicit.
2. **Recomputation record**: script input, script output,
   and the per-statistic verdicts, including
   `not_recomputable` rows with reasons.
3. **Coverage checklist**: F1–F5 verdicts and the six
   classes resolved as checked / not applicable / not
   checked + reason; sections and tables covered.
4. **Author action list**: fixes ordered by severity,
   phrased so the author can reply point by point.
5. **Status block**: completed/partial, materials and
   versions used, alpha and tolerance applied,
   uncertainties, unchecked items, script run record.

Self-audit before finalizing:

- Statistics inventory rows = recomputation records
  (checked + not_recomputable + unchecked reconcile);
  design inventory rows each map to a face verdict.
- Every S1/S2 finding names the conclusion it endangers;
  every `cannot_judge` names the missing material; every
  numeric finding quotes recomputed arithmetic or the two
  colliding anchors. No finding rests on memory of "how
  studies usually go".
- Severity re-read: advisories are not inflated into
  errors; decision errors are not buried as suggestions;
  "not reported" findings are not worded as misconduct.
- Text–table–abstract collisions were checked for every
  quantity appearing in more than one place.
- Re-running the review mentally from the sheet alone
  reproduces the same verdicts; if a row needs unstated
  knowledge, the row is incomplete — fix the row.

## Failure handling

- **Methods underspecified** — the affected items are
  `cannot_judge` with the deciding material named (e.g.
  "allocation method not stated; cannot judge selection
  bias — supply the randomization procedure"). Never fill
  the gap with the design label from the abstract.
- **PDF unparseable / scanned without text layer** —
  extract what is extractable, mark affected faces/items
  cannot_judge with the reason, deliver partial; never
  reconstruct numbers from the abstract alone.
- **Tables/figures illegible or missing** — statistics
  that exist only there are inventoried as present-but-
  unreadable; recomputation rows become
  `not_recomputable` (input illegible), and text claims
  resting on them are flagged as unverifiable from the
  provided materials.
- **Statistical output absent** — judge from the
  manuscript's reported summaries only; model-based claims
  without coefficients/SEs are insufficient_evidence
  findings, not assumed correct.
- **Numbers not recomputable** (medians/IQR without raw
  data, adjusted estimates without the model) — record
  `not_recomputable` + missing input; apply coherence
  checks that remain possible (CI/p coherence, df vs n,
  direction vs wording).
- **Language mix / unfamiliar guideline** — review what is
  legible, name the guideline actually applied, mark the
  rest not_checked with reason.
- **Budget exhaustion** — finalize the provisional result
  as partial with unchecked faces/items enumerated; an
  honest partial sheet beats a complete-looking one with
  guessed verdicts.

## Configuration notes

- **Alpha and sidedness**: use the manuscript's stated
  alpha and sidedness for decision checks; default
  two-sided 0.05. State what was applied in the status
  block. One-sided tests claimed post hoc are a finding.
- **Rounding tolerance**: script default — match when the
  recomputed value rounds to the reported value at the
  reported decimals. Percentages reported without counts
  are checked only for internal coherence (parts sum to
  ~100 within rounding), and the limitation is recorded.
- **Guideline selection**: by design as conducted (Step 1),
  not by the manuscript's self-label. If the design family
  is ambiguous, apply the stricter applicable elements and
  say so.
- **Prioritization under budget**: abstract claims →
  primary analysis (design, test, numbers) → conclusions →
  secondary outcomes → baseline/descriptive material.
  Descriptive statistics still enter the inventory,
  possibly as unchecked with reason if budget runs out.

## Hard rules

- No finding without an anchor and a basis (quotation,
  recomputed arithmetic, or colliding anchors); no verdict
  without a check actually performed.
- "Not reported" is never worded as "done wrong";
  `cannot_judge` never silently becomes a pass or a fail.
- Never invent data, analyses, references, guideline
  requirements, or replacement numbers beyond recomputation
  from the manuscript's own reported values.
- Distinguish factual error / insufficient evidence / norm
  issue / advisory in every finding; severity follows
  consequence for conclusions.
- This review judges methods–statistics–conclusion fit in
  the provided manuscript; it does not re-run the study,
  does not substitute for domain peer review of the
  underlying science, and says so in the output.

## Bundled resources

- `stats_recheck.py` — recomputation of checkable
  statistics from reported summaries (t, chi-square,
  percentages, df, correlation, CIs, p/CI coherence) under
  rounding tolerance, with significance-decision checks.
  Stdlib only.
- `review.template.json` — review-sheet schema (findings,
  verdicts, coverage, status).
- `sample/` — fictional self-test inputs: a consistent
  statistics set, a set with planted errors, and a
  manuscript excerpt with planted methods defects.
- `self-test.md` — recorded runs: script on both samples
  and a worked review sheet over the excerpt.
