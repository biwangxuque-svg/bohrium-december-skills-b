---
name: citation-and-fact-verification
description: Verify citations and factual claims in a scientific manuscript claim-by-claim against the sources actually provided — build a verification ledger (claim text, manuscript anchor, cited source, source anchor, verdict), check citation integrity mechanically (markers resolve, entries cited, quoted numbers match source values with units and conditions), distinguish "citation exists" from "citation supports this sentence", grade severity, and issue corrections that never invent replacement citations. Use when a manuscript's references and facts must be audited with evidence a second reviewer can re-check.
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
  never fabricate a reference, DOI, page or quotation.

## Runtime contract

- Inputs: `/input/case.json` and `/input/task.md`; manuscript
  and source materials under `/input/` in whatever form the
  case provides (PDF, text, tables, organizer-supplied
  Crossref/EuropePMC/publisher responses). Read the actual
  files; never infer source content from labels or filenames.
- Work under `/app/work/`. Deliver under `/app/output/`,
  including `result.json` carrying `case_id` and **every**
  field of the case `output_contract`, plus the full
  verification ledger and report as editable artifacts.
- Write a provisional `result.json` early (case_id, contract
  fields, honest `status: partial`, claims inventoried so
  far), then improve it incrementally. Budget: 64 model
  requests / 900 s / 16384 tokens per response — spend it on
  claims in the abstract, results and conclusions first, but
  account for every extracted claim in the ledger, checked or
  explicitly unchecked.
- Honest status always: `completed` only when every extracted
  claim has a verdict and the coverage checklist (Step 7) is
  fully resolved; otherwise `partial` with the limits named.
  Record sources used, uncertainties, and what was not
  checked. Never fabricate missing source content, page
  numbers, statistics or benchmark scores.

## Step 1 — Inventory materials and fix the audit frame

1. List everything provided: manuscript file(s) and version,
   bibliography location, each source's material level
   (full text / abstract only / metadata only / not
   provided), supplementary tables or datasets. Assign stable
   IDs: manuscript `MS`, sources `SRC-01`, `SRC-02`, … keyed
   to bibliography entries.
2. Record each source's status **only as evidenced in the
   provided materials**: peer-reviewed, preprint, corrected,
   retracted, version (e.g. preprint v2 vs published). Absent
   evidence, status is `unknown` — do not assert retraction
   or publication status from memory.
3. Declare the coverage checklist before judging (Step 7):
   factual verification, citation support, method design,
   statistical reporting, argument chain, academic norms.
   Every class ends as checked, not applicable, or not
   checked with a reason — silence is not a verdict.

## Step 2 — Extract checkable claims

Extract every unit that makes a checkable assertion:

- every sentence (or clause) carrying a citation marker;
- every numeric or factual assertion, cited or not (effect
  sizes, percentages, sample sizes, dates, "first/largest/
  only" claims);
- every attribution verb phrase ("X showed / proved /
  demonstrated / found") — the verb's strength is part of
  the claim;
- claims repeated in abstract, results, tables, figure
  captions and conclusions are separate rows (they can
  disagree with each other).

Assign `claim_id` C001, C002, … in manuscript order. Record
the verbatim claim text and a manuscript anchor:
`MS §<section> ¶<paragraph> S<sentence>` plus page number
when the manuscript is paginated. A claim split across a
marker ("...declined [1], mainly after 2015") is two claims
if the marker supports only one part.

## Step 3 — Mechanical citation-integrity audit

Run the bundled script on the manuscript text (extract text
from PDF first if needed; keep the extraction method in the
work log):

```
python3 citation_audit.py <manuscript.txt> [--refs <refs.txt>] [--json audit.json]
```

It checks: every in-text marker resolves to a bibliography
entry (dangling markers), every entry is cited at least once
(uncited entries), duplicate keys, author–year mismatches,
mixed citation styles, and it inventories every number in
citation-bearing sentences for Step 4 matching. Record its
errors/warnings as findings (they are integrity findings,
not verdicts on support). If the manuscript uses a style the
script does not parse (superscript numbers, footnotes,
narrative citations), say so, do the same checks manually,
and record that the script layer was substituted — never
report script results that did not run.

Also verify by eye what the script cannot: marker placement
(a marker at paragraph end covering several distinct claims
is a finding), bibliography completeness of each entry
(authors, year, title, venue — missing elements flagged, not
filled in), and duplicate references under different keys.

## Step 4 — Semantic verification, claim by claim

For each claim, open the cited source material and find the
deciding fragment. Record the source anchor
(`SRC-02 Results ¶2`, `SRC-03 Table 2`, page if paginated)
and a short verbatim excerpt. Then run four sub-checks:

1. **Scope match** — population, intervention/exposure,
   comparator, outcome, direction, time frame and conditions
   in the claim vs the source fragment. Any widening
   (adults → adolescents, one cohort → "students", lab
   condition → everyday setting) is a scope excess.
2. **Strength match** — claim wording vs source design and
   wording. Causal verbs ("reduces", "improves", "proves")
   require a design that supports causation; an
   observational association supports "is associated with"
   only. "Significant" requires the source's own test, not
   the reviewer's impression.
3. **Number match** — every number in the claim (use the
   Step 3 inventory) against the source value: magnitude,
   unit, denominator/base, sample size, CI and p-value,
   and the conditions attached to the number. Match means
   equal after the manuscript's stated rounding; a
   difference beyond the rounding unit, a dropped unit, a
   percentage whose base changed, or a CI/p pair that does
   not cohere is a mismatch. Recompute percentages from
   counts when counts are given.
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

### Verdicts (exactly one per claim)

- **supported** — scope, strength, numbers and quotations
  all match the deciding fragment(s).
- **partially_supported** — the core assertion matches, but
  a condition, population limit, magnitude qualifier or part
  of a compound claim is missing or overstated. Name the
  unsupported part precisely.
- **unsupported** — the cited source(s) do not contain
  evidence for the claim (related material is not evidence),
  or the claim has no citation and none is provided.
- **contradicted** — the cited source states the opposite
  direction, a materially different value, or a null result
  where the claim asserts an effect. Contradicted is
  stronger than unsupported: the evidence speaks against
  the claim.
- **unverifiable_from_provided_sources** — judgment needs
  material not provided (source absent, abstract lacks the
  deciding detail, status/version cannot be confirmed).
  State exactly what material would decide it.

Distinguish "not in the provided excerpt" from "not in the
source": if only an abstract was provided and the abstract
is silent, the verdict is unverifiable, not unsupported.

## Step 5 — Source reliability and status findings

Per source, record findings where evidence allows:

- **Source level vs claim weight** — a strong causal or
  clinical claim resting solely on a preprint, conference
  abstract or non-peer-reviewed report is a finding (the
  claim's strength exceeds its evidence base), graded by
  consequence, not by snobbery about venues.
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
  material provided. Errors that still identify the source
  uniquely are minor; errors that point to a different work
  are major.

## Step 6 — Internal consistency and argument chain

- **Numeric consistency inside the manuscript**: abstract vs
  results vs tables vs figure captions vs conclusions —
  same quantity, same value, same N, same direction.
  Significance language must cohere with reported p/CI
  ("significant" with p = 0.08 or a CI crossing the null is
  a finding; "no effect" from a wide CI is an overclaim of
  absence).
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

Grade every finding by consequence for the manuscript's
conclusions, not by error category alone:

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

Each finding carries: claim_id or location, finding type
(factual / citation_support / numeric_statistical /
method_design / argument_chain / academic_norm), the two
anchors that collide (or the missing material), severity,
and a **minimal correction**, chosen from: soften the claim
to the source's scope/strength; replace the number with the
source value (anchor cited); restore the missing condition;
move or split the citation so each part is supported;
remove the claim; or "supply a supporting source — none in
the provided set supports this as written". Pointing to a
provided source that genuinely supports the claim is
allowed and encouraged; inventing one is prohibited.

## Step 8 — Assemble, self-audit, deliver

Deliverables per case (mapped into `output_contract`
fields):

1. **Verification ledger** (`ledger.template.json` schema):
   one row per claim — claim text, manuscript anchor, cited
   sources, source anchor + excerpt, four sub-check results,
   verdict, severity, correction.
2. **Findings list**: integrity errors (Step 3), source
   findings (Step 5), consistency/argument findings
   (Step 6), each with anchors and severity.
3. **Coverage checklist**: six classes resolved as checked /
   not applicable / not checked + reason; sections covered
   (abstract, methods, results, discussion, tables,
   captions).
4. **Correction list**: the minimal fixes, ordered by
   severity.
5. **Status block**: completed/partial, sources and
   material levels used, uncertainties, unchecked items,
   script run record.

Self-audit before finalizing:

- Ledger rows = extracted claims (counts reconcile); every
  row has a verdict or an explicit unchecked mark.
- Every supported/partially_supported verdict quotes a
  deciding fragment; every contradicted verdict quotes the
  opposing fragment. No verdict rests on memory.
- Every number in the Step 3 inventory is either matched,
  flagged, or listed as unchecked with a reason.
- Severity follows consequence: re-read S1/S2 items and
  confirm each names the conclusion it endangers.
- No correction contains a citation, DOI, page or number
  absent from the provided materials.
- Re-running the audit mentally from the ledger alone
  reproduces the same verdicts; if a row needs unstated
  knowledge, the row is incomplete — fix the row.

## Failure handling

- **PDF unparseable / scanned without text layer** — extract
  what is extractable, mark affected claims
  unverifiable with the reason, deliver partial; never
  reconstruct text from the title or abstract.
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
  with guessed verdicts.

## Configuration notes

- **Rounding tolerance**: numbers match when equal after
  the manuscript's stated rounding (e.g. source 0.314 →
  manuscript 0.31 matches; 0.31 → 0.35 does not). State the
  tolerance used in the status block.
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

- `citation_audit.py` — mechanical citation-integrity audit
  (markers resolve, entries cited, duplicates, year
  mismatches, number inventory). Stdlib only.
- `ledger.template.json` — verification-ledger schema.
- `sample/` — fictional self-test manuscripts and source
  excerpts used by `self-test.md`.
- `self-test.md` — recorded runs: script on a good and a
  broken sample, and a worked claim ledger covering all
  five verdicts.
