# Self-test record — citation-and-fact-verification

## v2 record (2026-12-08, driver + gates + numeric recomputation)

v1 scored 64.33 on the platform (attempt 150808): the semantic
rules were sound but delivery was prose — the script never read
case.json, result.json assembly was manual, no mechanical
self-check existed, and number matching/summary counts were not
recomputable. v2 adds `verify_citations.py` (init / extract /
audit / build / verify), hard verdict gates, arithmetic number
recomputation, and a ground-truth sample with planted defects.
All runs below are real executions (Python 3, stdlib only).
Samples are fictional; no official case material was used.

### V2-1. End-to-end worked example

Inputs: `sample/case.json` (8 contract fields),
`sample/manuscript-v2.md`, `sample/sources-v2.md`,
`sample/ledger-v2.json` (12 judged claims, 5 findings).

Commands (verbatim from SKILL.md Worked example): extract →
audit → build → verify. Real output:

```
extract: 12 candidate claims from 12 sentences
audit: pass=False errors=1 warnings=3 extended_warnings=6
SELF_CHECK: PASS status=completed claims=12 verdicts={'supported': 3, 'partially_supported': 2, 'unsupported': 2, 'contradicted': 3, 'unverifiable_from_provided_sources': 2} gate_failures=0 unfilled=[]
  WARN C009: p/CI incoherence — significance wording contradicts p=0.08
  WARN quantity 'cohort_n' carries conflicting claim values: {'C002': 412.0, 'C009': 421.0}
VERIFY: PASS claims=12 ... status=completed
```

Planted-defect detection (ground truth vs outcome):

| Planted defect | Expected | Outcome |
|---|---|---|
| Fabricated meta-analysis r = 0.31 [1-3] | unsupported | C007 unsupported S2, searched_scope recorded |
| Count read as percent (68 of 412 → "68%") | contradicted | C008 contradicted; percent recomputed 68/412 = 16.5% |
| Exaggerated effect 42 → 60 min | contradicted | C005 contradicted; recompute "source 42 does not round to claim 60" |
| Population leap adults → adolescents | partially_supported | C006 partially_supported S2, unsupported_part names the population |
| Dangling (Garcia, 2018) 68% | unverifiable | C003 unverifiable; audit flags year_mismatch (surname matches Garcia 2020 [3], no 2018 entry) |
| "first study" priority, uncited | unsupported | C004 unsupported S3 |
| n conflict 412 (abstract) vs 421 (results) | finding | F04 + quantity_key warning C002/C009 |
| "significantly reduced (p = 0.08)", causal verb | partially_supported | C009 partially_supported S2 + p/CI incoherence warning |
| Abstract-only source, subgroup claim | unverifiable | C010 unverifiable, missing_material names SRC-06 full text |
| Reversed conclusion ("improves sleep quality") | contradicted S1 | C012 contradicted S1, endangered_conclusion recorded |
| Duplicate reference [2]/[4] | finding | audit probable_duplicate_reference; F01 S3 |
| Uncited entry [5] | finding | audit uncited_entry; F02 S3 |
| Correct claims (38 min decline; associational cohort; 2010–2020 trend) | supported | C001/C002/C011 supported, numbers recomputed match |

Extract anchors and claim texts match the ledger rows 12/12
(checked programmatically). Audit also emits 4
marker_covers_multiple_numeric_claims warnings (sentences
pairing an exposure number with an effect number under one
marker); these are adjudication prompts, recorded as benign
for the exposure+effect pairs in this sample — the warning
layer is deliberately recall-first. Summary recomputed by
build: numbers 7 recorded, 6 dispositioned by arithmetic
(the r = 0.31 entry has no source value and stays
unverifiable, honestly). All 8 contract fields filled;
result.json carries case_id, status, summary, ledger,
findings, sources, coverage, gate records.

### V2-2. Gate negative tests (each must FAIL the build)

- T1 supported claim with excerpt removed →
  `FAIL C001: supported without source_excerpt`; verify rc 1.
- T2 unsupported claim citing a not-provided source →
  `FAIL C004: unsupported but cited source SRC-05 was not
  provided — verdict must be unverifiable`.
- T3 exaggerated-effect claim flipped to supported →
  two failures: `supported but number_match='mismatch'` and
  `number[0] recomputes as mismatch (source 42 does not
  round to claim 60 at 0 dp) but verdict is supported`.
- T4 correction inventing a DOI →
  `FAIL C007: correction cites DOI 10.9999/fake.2024.001
  absent from provided sources (invented citation)`.
- T5 contract field with no honest source
  (`editorial_decision`) → `unfilled=['editorial_decision']`,
  status partial, artifact set still complete.
- T6 ledger file missing → build exits 0, writes the full
  partial artifact set (result/ledger/findings/corrections/
  report) with 7 gate failures named (unreadable ledger +
  six unresolved coverage classes).
- T7 determinism: rebuilding produces a byte-identical
  result.json (sha256 prefix 13e484685b13 both runs).

### V2-3. Numeric unit checks (real calls)

- Rounding: source 0.314 vs claim 0.31 → match ("rounds to
  claim at 2 dp"); claim 0.35 → mismatch.
- Unit: 30 min vs 30 s → mismatch ("unit differs").
- p/CI: significance claimed with CI [-0.1, 0.4] vs null 0
  → mismatch; CI [0.1, 0.4] → match; p = 0.08 with
  significance claimed → mismatch (C009 above).
- Boundary: "no effect" asserted from a wide CI [-0.9, 0.9]
  passes the p/CI arithmetic (the wording is not
  significance-incoherent); absence overclaim is judged in
  strength_match, not by arithmetic — recorded honestly.

### V2-4. v1 regression

`citation_audit.py` unchanged: good sample exit 0, broken
sample exit 1 (same outputs as the v1 record below).

### V2-5. Known limits

- The driver verifies ledger structure, arithmetic and
  consistency; whether an excerpt semantically supports a
  claim remains the reviewer's recorded judgment (made
  re-checkable by anchors, not machine-proven).
- Claim extraction is sentence-based on extracted text;
  table/caption claims and narrative citations still need
  reviewer additions (Step 2), and superscript/footnote
  styles fall back to manual integrity checks.
- Contract filling maps by exact name → alias → substring;
  a semantically opaque field name stays unfilled (partial)
  rather than guessed.
- Duplicate-reference detection is token-similarity
  (Jaccard ≥ 0.8): near-duplicates with reworded titles can
  evade it; bibliography completeness checks are heuristic
  (year presence, entry length).
- Samples are short fictional English texts; scanned PDFs
  and long table-dense manuscripts were not exercised
  end-to-end. Platform case performance is for the
  evaluator to measure.

---

## v1 record (2026-12-08)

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

## 6. v3 — mechanical judgment (2026-12-09)

v2 scored 55.67 on the platform (attempt 150929; v1 64.33).
Diagnosis from the v2 code: the main path was nine steps in
which the replay agent had to hand-write the entire ledger
JSON (sources array, per-claim sub-checks, findings,
corrections) inside a 64-request budget; `init` wrote only an
empty skeleton, so claims the agent never reached carried no
verdict; SKILL.md commands depended on a `$SKILL_DIR` shell
variable set in an earlier code block (breaks when each block
runs in a fresh shell); contract filling was substring-only.
The platform summary ("Partial credit — push your agent for a
more complete, genuinely-derived solution") matches an
incomplete, hand-assembled deliverable.

v3 moves the judgment into the script. `init` discovers
inputs under `/input`, extracts claims (numeric, author–year
and narrative markers), runs the integrity audit, inventories
sources against the bibliography, and mechanically judges
every claim: number recomputation (rounding,
percent-from-counts, unit), quotation verbatim search, p/CI
coherence, direction polarity (with "more/less than"
thresholds stripped), population/age scope (including
populations the source explicitly did not study), and
causal-strength vs design signals. Every claim leaves init
with a verdict; lexical matches are marked provisional with
confidence and named confirmation evidence. The agent
reviews only the provisional items in
`review_checklist.md` and records disagreements in
`overrides.json`; `build` merges overrides, mechanically
fills any verdict-less rows, enforces the gates, and fills
the contract by exact/alias then token-overlap scoring
(CJK bigrams included). SKILL.md's main path is three
absolute-path commands with zero shell variables.

Real runs (`sample/selftest_v3.py`, all assertions PASS;
sample = `sample/input/`, 15 claims, fictional):

- Lazy-agent path (init + build, no overrides): every claim
  has a verdict, zero unchecked; verdicts supported 4 /
  partially_supported 1 / unsupported 4 / contradicted 5 /
  unverifiable 1; 8 provisional, each naming its
  confirmation evidence; 12 audit findings adjudicated;
  numbers dispositioned 14/16; verify PASS; status partial
  only because the sample contract contains a deliberately
  unfillable field (`journal_submission_id`), all other
  fields filled including `issue_list` and
  `evidence_basis` via token-overlap matching.
- Planted-defect hits: count-as-percent (68/412 → "68%")
  recomputed as mismatch → contradicted; 42→60 min
  exaggeration → contradicted; adults→adolescents leap →
  partially_supported with the population excess named
  (source explicitly did not study adolescents); fabricated
  meta-analysis r = 0.31 → unsupported (searched scope
  recorded); p = 0.08 called significant → contradicted;
  reversed conclusion ("improves sleep quality") →
  contradicted S1; dangling [7] → unsupported S1; tampered
  quotation → contradicted; verbatim quotation → supported;
  abstract-only subgroup claim → unverifiable with the
  missing full text named; n conflict 412 vs 421 surfaced
  as a quantity-key warning with correct values.
- Override path: flipping the tampered-quotation verdict
  to partially_supported records `verdict_basis:
  agent_override`, clears provisional, appends a change
  record, and verify still PASSes.
- Determinism: two init runs produce byte-identical
  ledgers. Platform-layout simulation (fresh shell per
  command, cwd `/`, absolute paths) init/build/verify all
  PASS.
- v2 regression: extract/audit/build/verify on
  `sample/manuscript-v2.md` + `sample/ledger-v2.json`
  reproduce the v2 verdict distribution (3/2/2/3/2),
  status completed, verify PASS.
- Defects caught and fixed during v3 testing: polarity
  counting mistook "more than 2 h" for outcome direction
  (reversed conclusion initially missed); inferred number
  counterparts compared sentences against the whole source
  instead of the claim (fabricated r = 0.31 initially
  misjudged contradicted); short "full text provided"
  excerpts were misclassified abstract-only (searched-but-
  unsupported claims initially unverifiable); unfilled
  contract fields were absent from result.json instead of
  present-as-null.

Known limits (v3): mechanical support is evidence search,
not semantic proof — a paraphrased supporting passage can
be missed (verdict lands provisional unsupported with the
best-match score disclosed, and the review step exists to
catch it); direction polarity is a lexicon and can misread
unusual phrasings; population scope uses term lists plus
explicit-negation patterns; PDF text extraction falls back
to a zlib stream reader when pdftotext is absent, which
can scramble reading order on complex layouts (affected
claims degrade to unverifiable rather than guessed).
Platform case performance is for the evaluator to measure.
