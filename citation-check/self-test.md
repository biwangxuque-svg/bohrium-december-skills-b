# Self-test record — citation-and-fact-verification (2026-12-08)

All samples are fictional and were written for workflow
verification only (`sample/`). No official case material was
used. Script runs below are real executions of the bundled
`citation_audit.py` (Python 3, stdlib only).

## 1. Mechanical audit — good sample

Input: `sample/good-manuscript.md` (numeric style; markers
[1], [1,2], [3], [1-3]; three bibliography entries).

Command: `python3 citation_audit.py sample/good-manuscript.md`

Real output (exit code 0):

```json
{
  "entries_parsed": 3,
  "markers_found": 8,
  "marker_counts": { "[1]": 3, "[2]": 3, "[3]": 2 },
  "errors": [],
  "warnings": [],
  "number_inventory": [
    {
      "sentence": "Evening screen exposure is associated with later sleep onset in several cohorts [1,2], and experimental light exposure delays melatonin onset by about 30 min under controlled conditions [3].",
      "markers": ["[1]", "[2]", "[3]"],
      "numbers": ["30 min"]
    },
    {
      "sentence": "## Results  In our sample, students reporting more than 2 h of evening screen time slept 42 min less on school nights (n = 412, p = 0.003) [2].",
      "markers": ["[2]"],
      "numbers": ["2 h", "42 min", "n = 412", "p = 0.003"]
    },
    {
      "sentence": "A meta-analysis reported a pooled correlation of r = 0.31 between screen time and poor sleep quality [1-3].",
      "markers": ["[1]", "[2]", "[3]"],
      "numbers": ["0.31"]
    }
  ],
  "pass": true
}
```

Range expansion ([1-3] → [1],[2],[3]) and compound markers
([1,2]) resolve correctly; every entry is cited; the number
inventory captures values with units, n and p for manual
matching.

## 2. Mechanical audit — broken sample

Input: `sample/broken-manuscript.md` (author–year style with
three planted defects: dangling (Garcia, 2018), year mismatch
(Lee, 2019) vs entry Lee 2021, uncited entry Patel 2022).

Command: `python3 citation_audit.py sample/broken-manuscript.md`

Real output (exit code 1):

```json
{
  "entries_parsed": 3,
  "markers_found": 4,
  "marker_counts": {
    "(Chen, 2021)": 2,
    "(Lee, 2019)": 1,
    "(Garcia, 2018)": 1
  },
  "errors": [
    {
      "type": "year_mismatch",
      "marker": "(Lee, 2019)",
      "detail": "surname matches bibliography entry Lee 2021 but the year differs"
    },
    {
      "type": "dangling_marker",
      "marker": "(Garcia, 2018)",
      "detail": "in-text author-year marker has no bibliography entry"
    }
  ],
  "warnings": [
    {
      "type": "uncited_entry",
      "key": "patel 2022",
      "detail": "bibliography entry is never cited in the text"
    }
  ],
  "number_inventory": [
    {
      "sentence": "Evening screen exposure delays melatonin onset by about 30 min (Lee, 2019), and one large survey found that 68% of students use phones in bed (Garcia, 2018).",
      "markers": ["(Lee, 2019)", "(Garcia, 2018)"],
      "numbers": ["30 min", "68%"]
    },
    {
      "sentence": "## Results  Students with more than 2 h of evening screen time slept 42 min less on school nights (Chen, 2021).",
      "markers": ["(Chen, 2021)"],
      "numbers": ["2 h", "42 min"]
    }
  ],
  "pass": false
}
```

All three planted defects are caught and typed correctly;
the year-mismatched entry is not double-reported as uncited
(surname match counts as cited, flagged once as mismatch).

## 3. Semantic verification — worked ledger excerpt

Sources: `sample/source-excerpts.md` (SRC-01 Chen & Wang
2021; SRC-02 Patel & Nguyen 2022; SRC-03 Garcia & Smith
2020). Claims from the good sample, plus C006 from the
broken sample and C007, a deliberate variant sentence, so
all five verdicts are exercised.

| ID | Claim (anchor) | Source anchor + deciding excerpt | Verdict | Severity | Correction |
|---|---|---|---|---|---|
| C001 | "Adolescent sleep duration has declined over the past decade [1]." (MS §Introduction ¶1 S1) | SRC-01 Abstract: "mean school-night sleep duration among adolescents aged 12–18 declined by 38 min over the decade" | supported | — | none |
| C002 | "Evening screen exposure is associated with later sleep onset in several cohorts [1,2]" (MS §Introduction ¶1 S2a) | SRC-02 Results: ">2 h evening screen time slept on average 42 min less … observational … should not be read as a causal effect" | partially_supported | S3 | "Several cohorts" overstates the provided set (one cohort, SRC-02; SRC-01 is a trend survey). Soften to "in a school-based cohort" or supply the other cohorts. |
| C003 | "experimental light exposure delays melatonin onset by about 30 min under controlled conditions [3]" (MS §Introduction ¶1 S2b) | SRC-03 Results: "In 24 healthy adults aged 18–30 … delayed melatonin onset by 30 min … Effects in adolescents were not studied." | partially_supported | S2 | Number matches (30 min), population does not: manuscript is about adolescents, source studied adults and says so. Add "in adults; adolescent effects untested" or remove the implied generalization. |
| C004 | "students reporting more than 2 h … slept 42 min less (n = 412, p = 0.003) [2]" (MS §Results ¶1 S1) | SRC-02 Results: "n = 412 … 42 min less … (p = 0.003)" | supported | — | none (values, unit, n, p all match; wording stays associational) |
| C005 | "A meta-analysis reported a pooled correlation of r = 0.31 [1-3]." (MS §Results ¶1 S2) | No provided source is a meta-analysis; none reports r = 0.31 | unsupported | S2 | Remove the claim or supply the meta-analysis. Do not re-point [1-3] at it: none of the three supports it. |
| C006 | "68% of students use phones in bed (Garcia, 2018)" (broken sample, MS §Introduction ¶1 S3) | No Garcia 2018 entry or source material provided (script: dangling_marker) | unverifiable_from_provided_sources | S2 | Supply the source and bibliography entry, or delete the statistic. Verdict becomes judgeable only with the material. |
| C007 | Variant: "evening screen time improves sleep quality [2]" | SRC-02 Results: more screen time → "42 min less" sleep; association is negative | contradicted | S1 | The cited source reports the opposite direction. Rewrite to the supported associational claim or remove; keeping [2] on the current sentence misrepresents the source. |

Ledger discipline demonstrated: every verdict rests on a
quoted deciding fragment (or, for C005/C006, on the recorded
absence of any deciding fragment in the provided set);
C002/C003 show scope/strength excess graded separately from
number match (C003's number is right, its population is
wrong); no correction invents a citation — C005 and C006
require the authors to supply sources or delete claims.

## 4. Coverage checklist on the samples

- Citation support: checked (C001–C007).
- Factual verification: checked for cited claims; uncited
  factual assertions beyond the samples: none present.
- Numeric/statistical: checked via inventory (30 min, 2 h,
  42 min, n = 412, p = 0.003, 0.31, 68%); p/CI coherence:
  only one p reported, no CI in samples — noted, not
  penalized.
- Method design: checked where it bears on wording
  (SRC-01 cross-sectional trend, SRC-02 observational →
  causal wording would be flagged; samples stay
  associational).
- Argument chain: checked (C002 "several cohorts"
  generalization; C003 adult→adolescent leap).
- Academic norms: not applicable to the fictional samples
  (no ethics/funding statements in scope); recorded as
  such rather than silently skipped.

## 5. Known limits

- Script parses bracket-numeric and author–year markers;
  superscript/footnote/narrative citations need the manual
  fallback in SKILL.md Step 3 (not exercised here).
- Samples are short English texts; Chinese manuscripts and
  full-length PDFs with tables/figures were not exercised
  in this self-test. Platform case performance is for the
  evaluator to measure.
- Semantic verdicts above were produced by applying
  SKILL.md to the excerpts by hand; they validate the
  procedure and ledger format, not model performance.
