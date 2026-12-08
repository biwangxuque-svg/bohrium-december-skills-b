---
name: citation-and-fact-verification
description: Verify citations and factual claims in a scientific manuscript claim-by-claim against the sources actually provided — extract every checkable claim into a ledger with manuscript anchors, run a mechanical citation-integrity audit, judge each claim with four sub-checks (scope, strength, numbers recomputed arithmetically, quotations) under hard verdict gates, distinguish "citation exists" from "citation supports this sentence", grade severity by consequence, and deliver a contract-complete result.json whose summary any second reviewer can recompute. Use when a manuscript's references and facts must be audited with evidence that survives re-checking.
---

# Citation & Fact Verification — 引用与事实核验

## Principle

A citation is not evidence because it exists; it is evidence
only if the cited source supports the sentence it is attached
to, at the strength, scope and numbers the sentence claims.
This skill audits that relationship claim by claim and leaves a
ledger in which every verdict can be re-checked by a second
reviewer from the recorded anchors alone.

Two boundaries are absolute:

- **Verification is limited to provided sources.** If the
  material needed to judge a claim was not provided (source not
  supplied, abstract only, database inaccessible), the verdict
  is `unverifiable_from_provided_sources` — never a guess from
  memory of the literature.
- **Corrections never invent citations.** A fix may soften a
  claim to what its source supports, correct a number to the
  source value, restore a missing condition, or point to a
  provided source that genuinely supports the claim. It may
  never fabricate a reference, DOI, page or quotation. The
  driver enforces this mechanically: a DOI string in a
  correction that appears nowhere in the provided sources
  fails the build.

## Runtime contract

- Inputs: `/input/case.json` and `/input/task.md`; manuscript
  and source materials under `/input/` in whatever form the
  case provides (PDF, text, tables, organizer-supplied
  Crossref/EuropePMC/publisher responses). Read the actual
  files; never infer source content from labels or filenames.
- Work under `/app/work/`. Deliver under `/app/output/`
  exactly this artifact set (the driver writes all of them):
  `result.json` (carrying `case_id`, honest `status`, and
  **every** field of the case `output_contract`),
  `ledger.json` (the full claim ledger), `audit.json`
  (mechanical audit), `findings.md`, `corrections.md`,
  `verification_report.md`.
- `result.json` always contains: `case_id`, `status`
  (`completed` only when every gate passes, every contract
  field is filled and no claim is unchecked; otherwise
  `partial`), `summary` (recomputed counts), `ledger`,
  `findings`, `sources`, `coverage_checklist`,
  `uncertainties`, `unchecked_items`, `gate_failures`,
  `gate_warnings`, `unfilled_contract_fields`, plus each
  `output_contract` field filled from the same payload.
  A contract field with no honest source is listed in
  `unfilled_contract_fields` and forces `partial` — never
  fabricate a value for it.
- Budget: 64 model requests / 900 s / 16384 tokens per
  response. Spend it on claims in the abstract, results and
  conclusions first, but account for **every** extracted
  claim in the ledger: checked with a verdict, or explicitly
  unchecked with a reason.
- Never fabricate missing source content, page numbers,
  statistics, source status or benchmark scores.

## Step 0 — Locate the skill and write the provisional result

Run, in order:

```
SKILL_DIR=/skills/weekly-skill
[ -f "$SKILL_DIR/verify_citations.py" ] || SKILL_DIR=$(dirname "$(find /skills -name verify_citations.py 2>/dev/null | head -1)")
mkdir -p /app/work /app/output
python3 "$SKILL_DIR/verify_citations.py" init --case /input/case.json --out-dir /app/output
```

`init` writes a contract-complete provisional `result.json`
(status `partial`) and an empty ledger skeleton. A deliverable
exists from this moment; every later step only improves it.

## Step 1 — Inventory materials and fix the audit frame

1. List everything provided: manuscript file(s) and version,
   bibliography location, each source's material level
   (full text / abstract only / metadata only / not
   provided), supplementary tables or datasets. Assign stable
   IDs: manuscript `MS`, sources `SRC-01`, `SRC-02`, … keyed
   to bibliography entries.
2. For each source record in the ledger `sources` array:
   `source_id`, `bibliography_key`, `material_available`,
   `existence_status` (one of
   `confirmed_in_provided_material`,
   `bibliographic_entry_only`,
   `metadata_response_match`,
   `not_found_in_provided_material`,
   `conflicting_records`), `bibliographic_match`
   (`authors`/`year`/`title`/`venue`/`doi`, each
   `match`/`mismatch`/`not_checked`, judged only against
   provided material), `version_status` (`published`,
   `preprint`, `corrected`, `retracted`, `unknown` — only
   as evidenced in provided materials; absent evidence means
   `unknown`), `status_evidence_anchor`, and `data_period`
   (`start_year`/`end_year`) when the source states one.
3. Declare the coverage checklist before judging: the six
   classes `factual_verification`, `citation_support`,
   `method_design`, `statistical_reporting`,
   `argument_chain`, `academic_norms`. Every class ends as
   `checked`, `not_applicable`, or
   `not_checked: <reason>` — the build rejects an unresolved
   class and a reasonless `not_checked`.

## Step 2 — Extract checkable claims (script draft, reviewer confirms)

Run:

```
python3 "$SKILL_DIR/verify_citations.py" extract --manuscript /app/work/manuscript.txt --out /app/work/claims_draft.json
```

(Extract text from PDF first if needed; keep the extraction
method in the work log. The draft lists every sentence
carrying a citation marker, a number, an attribution verb, a
causal verb, a superlative or significance wording, each with
a manuscript anchor `MS §<section> ¶<paragraph> S<sentence>`.)

Then confirm the draft into the ledger:

1. Keep every candidate as a ledger row unless it is not an
   assertion (pure transition, section label); record dropped
   candidates in `unchecked_items` with the reason — the
   build warns when ledger rows fall below the candidate
   count.
2. Split compound sentences when parts have different
   support ("...declined [1], mainly after 2015" is two
   claims if the marker supports only one part). Claims
   repeated in abstract, results, tables, captions and
   conclusions are separate rows — they can disagree.
3. Add claims the draft cannot see: assertions in tables and
   figure captions, "first/largest/only" claims without
   numbers, attribution phrases in narrative citations
   ("Smith (2020) showed…").
4. Every row carries verbatim `claim_text` and
   `manuscript_anchor`. Assign `claim_id` C001, C002, … in
   manuscript order.

## Step 3 — Mechanical citation-integrity audit

Run:

```
python3 "$SKILL_DIR/verify_citations.py" audit --manuscript /app/work/manuscript.txt --out /app/work/audit.json
```

It checks: markers resolve (dangling markers, year
mismatches), entries cited (uncited entries), duplicate keys,
probable duplicate references (token-similar entries under
different keys), bibliography completeness (missing year,
entries too short to identify a work), DOI syntax, marker
placement (one marker group carrying several numbers),
narrative citations the script cannot resolve, possible
sample-size inconsistencies, and a number inventory per
citation-bearing sentence.

Adjudicate every error and warning into the ledger
`findings` array (`finding_id`, `type`, `location`,
`anchors`, `severity`, `detail`, `correction`,
`related_claims`) or record why it is benign. Also verify by
eye what the script cannot: marker placement covering
several distinct claims, bibliography completeness per entry
(authors, year, title, venue — missing elements flagged,
never filled in), duplicate references under different keys.
If the manuscript uses a style the script does not parse
(superscript numbers, footnotes), say so, do the same checks
manually, and record that the script layer was substituted —
never report script results that did not run.

## Step 4 — Semantic verification, claim by claim

For each claim, open the cited source material and find the
deciding fragment. Record `source_anchor`
(`SRC-02 Results ¶2`, `SRC-03 Table 2`, page if paginated)
and a short verbatim `source_excerpt`. Then run four
sub-checks and record each as
`{result: match|excess|mismatch|na, basis: <one sentence>}`:

1. **Scope match** — population, intervention/exposure,
   comparator, outcome, direction, time frame and conditions
   in the claim vs the source fragment. Any widening
   (adults → adolescents, one cohort → "students", lab
   condition → everyday setting) is `excess`. Record
   `claim_period` when the claim names years; the build
   warns when it extends beyond the source `data_period`.
2. **Strength match** — claim wording vs source design and
   wording. Causal verbs ("reduces", "improves", "proves")
   require a design that supports causation; an
   observational association supports "is associated with"
   only. "Significant" requires the source's own test, not
   the reviewer's impression.
3. **Number match** — record every number as a structured
   entry so the driver recomputes it arithmetically:
   `{claim_value, claim_unit, source_value, source_unit,
   source_anchor, counts: {numerator, denominator} (when the
   source gives counts behind a percentage),
   rounding_decimals (default: decimals in the claim)}`.
   The driver checks: unit equality, source value rounding
   to the claim value, and percentage recomputation from
   counts (a count read as a percentage is caught here).
   For significance assertions add
   `p_ci: {claim_significant, p_value, ci: [lo, hi],
   null_value}`; the driver flags wording that contradicts
   the reported p or a CI crossing the null. Set
   `quantity_key` (e.g. `cohort_n`) on numbers that report
   the same quantity in several places; the build warns when
   one key carries conflicting values.
4. **Quotation match** — quoted text verbatim, ellipses and
   bracketed changes honest, quoted claim not reversed by
   omitted context.

Multiple citations on one claim: the claim is supported only
if the cited set jointly supports it; if one citation
supports part and another is unrelated, record per-source
results and grade the claim on the union, flagging the
unrelated citation as a finding. A citation that is merely
*related* (same topic, different question) does not support
the claim.

### Verdict gates (exactly one verdict per claim; machine-enforced)

- **supported** — all four sub-checks are `match` or `na`,
  the deciding excerpt and anchor are recorded, and no cited
  source has `existence_status =
  not_found_in_provided_material`. The build rejects
  `supported` when any recorded number recomputes as a
  mismatch.
- **partially_supported** — the core assertion matches the
  excerpt, but a condition, population limit, magnitude
  qualifier or part of a compound claim is missing or
  overstated. `unsupported_part` must name the unsupported
  part precisely; the build rejects the verdict without it.
- **unsupported** — the provided sources contain no evidence
  for the claim (related material is not evidence), or the
  claim has no citation and none is provided.
  `searched_scope` must list the provided sources actually
  searched — evidence of absence is a record, not an
  impression. If a cited source was **not provided**, this
  verdict is rejected: that is unverifiable, not unsupported.
- **contradicted** — the cited source states the opposite
  direction, a materially different value (beyond rounding),
  or a null result where the claim asserts an effect. The
  opposing excerpt must be recorded. Contradicted is
  stronger than unsupported: the evidence speaks against
  the claim.
- **unverifiable_from_provided_sources** — judgment needs
  material not provided (source absent, abstract lacks the
  deciding detail, status/version cannot be confirmed).
  `missing_material` must state exactly what would decide
  it. Distinguish "not in the provided excerpt" from "not
  in the source": an abstract that is silent makes the
  claim unverifiable, not unsupported.

## Step 5 — Source reliability and status findings

Per source, record findings where evidence allows:

- **Existence** — a bibliography entry whose work cannot be
  confirmed in any provided material (no source text, no
  metadata response) is `bibliographic_entry_only` at best;
  a marker with no entry at all is an integrity error
  (Step 3). Absence of a record in provided responses is
  reported as such, never as proof a source does not exist.
- **Source level vs claim weight** — a strong causal or
  clinical claim resting solely on a preprint, conference
  abstract or non-peer-reviewed report is a finding (the
  claim's strength exceeds its evidence base), graded by
  consequence, not by venue prestige.
- **Version differences** — if both preprint and published
  versions are provided and numbers or conclusions differ,
  the manuscript must cite the version it used; mismatch is
  a finding with both anchors recorded.
- **Corrections/retractions** — only when the provided
  materials evidence them. A retracted source carrying a
  load-bearing claim is S1; a corrected value superseding
  the cited one is graded by whether conclusions change.
- **Bibliographic accuracy** — author names, year, title,
  venue, volume/pages or DOI as printed vs the source
  material provided (`bibliographic_match`). Errors that
  still identify the source uniquely are minor; errors that
  point to a different work are major.

## Step 6 — Internal consistency and argument chain

- **Numeric consistency inside the manuscript**: abstract vs
  results vs tables vs figure captions vs conclusions —
  same quantity, same value, same N, same direction. Use
  `quantity_key` (Step 4) so conflicts surface mechanically;
  adjudicate each warning (subgroups may legitimately
  differ — record the adjudication). Significance language
  must cohere with reported p/CI ("significant" with
  p = 0.08 or a CI crossing the null is a finding; "no
  effect" from a wide CI is an overclaim of absence — judge
  it in `strength_match`, the p/CI arithmetic only checks
  significance wording).
- **Argument chain**: flag conclusion leaps (data show A,
  conclusion asserts B), overgeneralization beyond the
  studied population/setting, circular support (claim cites
  a source that itself cites this manuscript's claim),
  missing comparator where the claim is comparative, and
  selective citation (provided sources contain contrary
  results the manuscript omits while asserting consensus).
  Each flag needs the two anchors that collide.
- **Method-design and norm facets** (coverage classes):
  flag method issues only where they change what a claim
  may assert (e.g. causal wording on a cross-sectional
  design), and norm issues visible in the materials
  (missing ethics/funding/conflict/data-availability
  statements, duplicate-publication signals in provided
  materials). This skill does not re-review the whole
  study design; it records what bears on claim support and
  marks the rest in the coverage checklist.

## Step 7 — Severity grading and the correction list

Grade every claim verdict and finding by consequence for the
manuscript's conclusions, not by error category alone:

- **S1 critical** — a contradicted load-bearing claim; a
  fabricated or unresolvable reference presented as real; a
  retracted source (as evidenced) carrying a conclusion; a
  number wrong in a way that reverses or voids the
  conclusion; a citation attached to a claim it refutes.
- **S2 major** — an unsupported key claim; causal or
  population overstatement beyond the source; a dangling
  citation on a substantive claim; abstract/results numbers
  in conflict; significance language contradicting the
  reported statistics.
- **S3 minor** — partial support missing a condition;
  uncited bibliography entry; bibliographic errors that do
  not misidentify the source; rounding/unit sloppiness that
  does not change interpretation.
- **S4 advisory** — precision improvements: tighter
  locators, hedging calibrated to design, style consistency,
  "consider citing the primary source" where a provided
  secondary source is used.

S1 and S2 rows must carry `endangered_conclusion` (the
conclusion the error endangers) and a `correction`; the
build rejects them otherwise. Each correction is minimal
and chosen from: soften the claim to the source's
scope/strength; replace the number with the source value
(anchor cited); restore the missing condition; move or
split the citation so each part is supported; remove the
claim; or "supply a supporting source — none in the
provided set supports this as written". Pointing to a
provided source that genuinely supports the claim is
allowed and encouraged; inventing one is prohibited and
mechanically rejected (Step 4 gates).

## Step 8 — Build, repair, verify (mandatory final gate)

Run:

```
python3 "$SKILL_DIR/verify_citations.py" build --case /input/case.json --ledger /app/work/ledger.json --audit /app/work/audit.json --claims /app/work/claims_draft.json --out-dir /app/output
python3 "$SKILL_DIR/verify_citations.py" verify --out-dir /app/output --case /input/case.json
```

Repair loop — fix the ledger, never the checker:

| Build output | Fix |
|---|---|
| `supported without source_excerpt/anchor` | paste the deciding fragment + anchor, or downgrade the verdict |
| `supported but <check>=...` | the sub-check contradicts `supported`; re-judge the claim |
| `number[i] recomputes as mismatch but verdict is supported` | correct the claim's number record or the verdict; the arithmetic is right |
| `partially_supported without unsupported_part` | name the unsupported part |
| `unsupported without searched_scope` | list the provided sources actually searched |
| `unsupported but cited source was not provided` | change verdict to unverifiable and name the missing material |
| `unverifiable without missing_material` | state exactly what material would decide the claim |
| `S1/S2 without endangered_conclusion/correction` | name the endangered conclusion; write the minimal correction |
| `correction cites DOI ... absent` | remove the invented DOI; point only to provided sources |
| `coverage: class unresolved` | resolve all six classes (checked / not_applicable / not_checked: reason) |
| `unfilled=['...']` | the contract field has no honest source; leave it unfilled and `partial`, or map real payload content to it |
| `VERIFY: FAIL summary...` | result.json was edited after build; re-run build, never hand-edit outputs |

Finish only when `verify` prints PASS, or when the remaining
failures are honest limits (unfilled contract fields,
unchecked claims) recorded in `result.json` with
`status: partial`. Re-running the audit mentally from the
ledger alone must reproduce the same verdicts; if a row
needs unstated knowledge, the row is incomplete — fix the
row.

## Worked example (bundled sample, runnable verbatim)

```
cd "$SKILL_DIR"
python3 verify_citations.py extract --manuscript sample/manuscript-v2.md --out /tmp/claims.json
python3 verify_citations.py audit --manuscript sample/manuscript-v2.md --out /tmp/audit.json
python3 verify_citations.py build --case sample/case.json --ledger sample/ledger-v2.json --audit /tmp/audit.json --claims /tmp/claims.json --out-dir /tmp/out
python3 verify_citations.py verify --out-dir /tmp/out --case sample/case.json
```

Expected: extract finds 12 candidate claims; audit reports
the (Garcia, 2018) year mismatch, uncited entries [4]/[5],
a probable duplicate reference and a sample-size
inconsistency; build prints `SELF_CHECK: PASS
status=completed` with verdicts supported 3 /
partially_supported 2 / unsupported 2 / contradicted 3 /
unverifiable 2; verify prints PASS. The sample plants a
fabricated meta-analysis claim, a count read as a percentage
(68 of 412 → "68%"), an exaggerated effect (42 → 60 min), a
population leap (adults → adolescents), significance wording
at p = 0.08, an n conflict (412 vs 421) and a reversed
conclusion — see `sample/ledger-v2.json` for the judged
rows and `self-test.md` for the recorded runs. The sample is
fictional and is **not** a formal case answer.

## Failure handling

- **PDF unparseable / scanned without text layer** — extract
  what is extractable, mark affected claims unverifiable
  with the reason, deliver partial; never reconstruct text
  from the title or abstract.
- **Source not provided** — claims citing it are
  unverifiable_from_provided_sources; list the missing
  sources as a material gap, do not judge from the
  bibliography entry alone.
- **Abstract-only source** — judge only what the abstract
  decides; silence in the abstract is unverifiable, not
  unsupported.
- **Ambiguous marker or duplicate references** — record the
  ambiguity, judge the claim under each plausible reading
  if they differ, and flag the ambiguity as a finding.
- **Version conflict** (preprint vs published values
  differ) — judge against the version the manuscript
  cites; if unclear, flag and judge both, marking the
  claim unverifiable until the version is fixed.
- **Database/permission limits** — provided organizer
  responses are the evidence ceiling; absence of a record
  in provided responses is reported as such, never as
  proof a source does not exist.
- **Budget exhaustion** — finalize the provisional result
  as partial with unchecked claims enumerated; a partial
  ledger with honest gaps beats a complete-looking one
  with guessed verdicts. The build always writes a
  field-complete artifact set, even from an empty ledger.

## Configuration notes

- **Rounding tolerance**: numbers match when the source
  value rounds to the claim value at the claim's decimal
  places (source 0.314 → claim 0.31 matches; 0.35 does
  not). Override per number with `rounding_decimals` when
  the manuscript states a different rounding; the driver
  records the tolerance used in `recomputed_detail`.
- **Claim granularity**: sentence-level by default; split
  compound sentences when parts have different support.
  Tables/figures: each reported value that a text claim
  relies on is a claim row.
- **Languages/styles**: numeric and author–year styles,
  Chinese or English manuscripts; the script covers both
  marker families — other styles fall back to manual
  integrity checks (Step 3).
- **Prioritization under budget**: abstract → conclusions →
  results → discussion → introduction → methods/background;
  background claims still enter the ledger, possibly as
  unchecked with reason if budget runs out.

## Hard rules

- No verdict without a source anchor and excerpt, or an
  explicit unverifiable mark naming the missing material.
- "Citation exists" never counts as "citation supports".
- Never invent references, DOIs, pages, quotations, source
  status, or replacement numbers.
- Distinguish error / insufficient evidence / advisory
  suggestion in every finding; do not inflate advisories
  into errors or bury contradictions as suggestions.
- This audit judges claim–evidence fit; it does not replace
  peer review of the underlying science and says so in the
  output.

## Bundled resources

- `verify_citations.py` — driver: `init` (provisional
  contract-complete result), `extract` (claim candidates
  with anchors), `audit` (mechanical integrity + extended
  checks), `build` (verdict gates, numeric recomputation,
  contract filling, artifact set), `verify` (independent
  recomputation). Stdlib only.
- `citation_audit.py` — mechanical citation-integrity audit
  used by the driver (markers resolve, entries cited,
  duplicates, year mismatches, number inventory).
- `ledger.template.json` — verification-ledger schema (v2).
- `sample/` — fictional self-test manuscripts, source
  excerpts, a sample case contract, a judged v2 ledger and
  its built outputs (`sample/out/`).
- `self-test.md` — recorded runs: v1 mechanical audit, the
  v2 end-to-end worked example with planted defects, gate
  negative tests, numeric unit checks and known limits.
