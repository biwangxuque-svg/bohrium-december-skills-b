---
name: citation-and-fact-verification
description: Verify citations and factual claims in a scientific manuscript claim-by-claim against the sources actually provided — a script mechanically judges every claim (number recomputation, quotation verbatim search, p/CI coherence, direction/scope/strength checks against the cited source text), grades severity by consequence, and delivers a contract-complete result.json whose every verdict a second reviewer can recompute from the recorded anchors. Use when a manuscript's references and facts must be audited with evidence that survives re-checking.
---

# Citation & Fact Verification — 引用与事实核验

## Do this first — 3 steps (the whole mandatory path)

```
python3 /skills/weekly-skill/verify_citations.py init --input-dir /input --out-dir /app/output --work-dir /app/work
```

Step 1 (`init`) discovers the manuscript and source materials
under `/input` by itself, extracts every checkable claim, runs
the citation-integrity audit, inventories the provided sources,
and **mechanically judges every claim** — number recomputation,
quotation verbatim search, p/CI coherence, direction / scope /
strength checks against the cited source text. It writes a
complete artifact set to `/app/output` (every claim already has
a verdict) plus `/app/work/review_checklist.md` listing the
provisional verdicts. A deliverable exists from this moment.

Step 2 — review. Read `/app/work/review_checklist.md`. For
each provisional verdict, compare the claim with the quoted
excerpt. If you disagree, record an override in
`/app/work/overrides.json` keyed by claim_id, changing only
the fields you mean to change:

```json
{"C007": {"verdict": "partially_supported",
          "unsupported_part": "the population is widened: ...",
          "source_excerpt": "<verbatim deciding fragment>",
          "source_anchor": "SRC-02 Results ¶2",
          "severity": "S3",
          "correction": "Restrict the claim to ..."}}
```

Claims you do not override keep their mechanical verdict.
Also scan `findings.md` for audit findings the script may
have misgraded, and correct severity/correction via the same
override file (findings are not overridable by claim_id;
note disagreements in `uncertainties` only if you cannot fix
them — severity of findings follows the fixed rubric below).

Step 3 — build and verify:

```
python3 /skills/weekly-skill/verify_citations.py build --case /input/case.json --ledger /app/work/ledger.json --overrides /app/work/overrides.json --audit /app/work/audit.json --claims /app/work/claims_draft.json --input-dir /input --out-dir /app/output
python3 /skills/weekly-skill/verify_citations.py verify --out-dir /app/output --case /input/case.json
```

Finish when `verify` prints PASS. `SELF_CHECK: PASS
status=partial` with `unfilled=[...]` means the gates pass
and the only incompleteness is a contract field with no
honest source — that is a correct finish, not an error to
repair by inventing a value. If `SELF_CHECK: FAIL`, the
printed `FAIL` lines name the gate violations; fix the
ledger via overrides (never edit outputs by hand) and re-run
build. Budget: 64 model requests / 900 s. Spend them on the
review checklist, abstract/results/conclusions first.

## Principle

A citation is not evidence because it exists; it is evidence
only if the cited source supports the sentence it is attached
to, at the strength, scope and numbers the sentence claims.
Two boundaries are absolute:

- **Verification is limited to provided sources.** If the
  material needed to judge a claim was not provided, the
  verdict is `unverifiable_from_provided_sources` with the
  missing material named — never a guess from memory of the
  literature.
- **Corrections never invent citations.** A fix may soften a
  claim to what its source supports, correct a number to the
  source value, restore a missing condition, or point to a
  provided source that genuinely supports the claim. It may
  never fabricate a reference, DOI, page or quotation; the
  driver rejects a correction DOI that appears nowhere in
  the provided sources.

## Runtime contract

- Inputs: `/input/case.json`, `/input/task.md`, and the case
  materials under `/input/` (manuscript and sources as PDF,
  text, tables, or organizer-supplied metadata responses).
  `init` discovers them; read the actual files it names in
  its output, never infer source content from labels.
- Deliver under `/app/output/` (the driver writes all of
  them): `result.json` (carrying `case_id`, honest `status`,
  and **every** field of the case `output_contract`),
  `ledger.json`, `audit.json`, `findings.md`,
  `corrections.md`, `verification_report.md`.
- `result.json` always contains: `case_id`, `status`
  (`completed` only when every gate passes, every contract
  field is filled and every claim has a verdict; otherwise
  `partial`), `summary` (recomputed counts incl. provisional
  list and pass/problem/pending/unchecked breakdown),
  `ledger`, `findings`, `issue_list` (per-problem location /
  original text / verdict / severity / correction),
  `sources`, `coverage_checklist`, `uncertainties`,
  `unchecked_items`, `gate_failures`, `gate_warnings`,
  `unfilled_contract_fields`, `change_records`, plus each
  `output_contract` field filled from the same payload. A
  contract field with no honest source stays `null`, is
  listed in `unfilled_contract_fields`, and forces `partial`.
- Never fabricate missing source content, page numbers,
  statistics, source status or benchmark scores.

## How the mechanical judgment works (what init already did)

1. **Discovery & inventory.** Manuscript identified by
   citation-marker density and bibliography presence; source
   files split into per-source chunks; each bibliography
   entry matched to its provided material (full text /
   abstract only / not provided), with existence status,
   bibliographic match (authors/year/title/DOI), version
   status (published/preprint/corrected/retracted — only as
   evidenced in provided material) and data period.
2. **Claim extraction.** Every sentence carrying a citation
   marker (numeric, author–year, or narrative "Surname
   (Year)"), a number, an attribution or causal verb, a
   superlative, or significance wording becomes a claim row
   with a manuscript anchor `MS §<section> ¶<p> S<s>`.
3. **Integrity audit.** Dangling markers, year mismatches,
   uncited entries, duplicate keys, probable duplicate
   references, incomplete entries, DOI syntax, markers
   covering several numeric claims, sample-size conflicts —
   each adjudicated into `findings` with severity and a
   correction.
4. **Per-claim judgment.** For each claim the driver:
   resolves markers to sources; recomputes every number
   arithmetically (rounding, percent-from-counts — a count
   read as a percentage is caught here — unit equality);
   searches quoted text verbatim in the cited source; checks
   p/CI coherence of significance wording; compares claim
   direction, population/age scope and causal strength
   against the cited source text (including populations the
   source explicitly did not study); and locates the
   best-matching source excerpt as evidence. Verdicts:
   - **supported** — numbers recompute as match and/or the
     excerpt matches with no scope/strength/direction
     conflict. Marked provisional when the match is lexical:
     your review confirms the excerpt semantically supports
     the sentence.
   - **partially_supported** — core located but scope or
     strength exceeds the source; `unsupported_part` names
     the excess.
   - **unsupported** — provided sources were searched and do
     not support the claim (`searched_scope` lists them), or
     the citation is dangling/fabricated.
   - **contradicted** — a number recomputes as mismatch, a
     quotation is not verbatim, significance wording
     contradicts the reported p/CI, or the source reports
     the opposite direction.
   - **unverifiable_from_provided_sources** — the cited
     source was not provided, or only an abstract lacking
     the deciding detail; `missing_material` names exactly
     what would decide it.
   Every verdict carries `verdict_basis`
   (`mechanical` / `agent_override`), `confidence`, evidence
   anchors, and — when provisional — `confirmation_evidence`
   stating what settles it.
5. **Severity by consequence.** S1: contradicted
   load-bearing claim, fabricated/unresolvable reference,
   reversed conclusion. S2: unsupported key claim, causal or
   population overstatement, significance contradicting the
   statistics, sample-size conflict. S3: partial support,
   uncited entry, bibliographic errors not misidentifying
   the source. S4: advisory precision improvements. S1/S2
   rows carry `endangered_conclusion` and a minimal
   `correction`.
6. **Coverage.** All six classes (`factual_verification`,
   `citation_support`, `method_design`,
   `statistical_reporting`, `argument_chain`,
   `academic_norms`) are resolved mechanically with their
   scope stated (e.g. argument_chain: abstract/conclusion
   claims cross-checked for direction and support;
   academic_norms: statement-presence scan for
   ethics/funding/conflict/data-availability).

## Your review step — where judgment is actually needed

The mechanical layer is evidence search, not semantic proof.
Your review adds the semantic layer on the provisional
items:

- **Supported (provisional):** read the excerpt. Does it
  support *this sentence*, or merely discuss the same
  topic? Related is not supported. Downgrade to
  `partially_supported` (name the unsupported part) or
  `unsupported` (list `searched_scope`) when the excerpt
  does not carry the claim.
- **Partially supported:** confirm the named excess is
  real (population, condition, magnitude, causal strength);
  if the source does cover it, upgrade with the deciding
  excerpt.
- **Unsupported (provisional):** the mechanical search is
  lexical and can miss a paraphrase. Search the cited
  source yourself for the deciding passage before letting
  the verdict stand; if you find it, override with the
  excerpt.
- **Compound claims:** if part of a sentence is supported
  and part is not, `partially_supported` with the
  unsupported part named precisely is the honest verdict.
- **Multiple citations:** the claim is supported only if
  the cited set jointly supports it; an unrelated citation
  in the set is itself a finding — record it by overriding
  severity/correction and noting it in the correction.
- **Source reliability:** a strong causal/clinical claim
  resting solely on a preprint or abstract is a finding
  graded by consequence; version differences (preprint vs
  published numbers) and retractions count only when the
  provided materials evidence them.

Verdict gates are machine-enforced at build: `supported`
requires excerpt + anchor and no contradicting sub-check or
recomputed number; `partially_supported` requires
`unsupported_part`; `unsupported` requires `searched_scope`
and is rejected when a cited source was not provided (that
is unverifiable); `unverifiable` requires
`missing_material`; S1/S2 require `endangered_conclusion`
and `correction`; provisional verdicts require
`confirmation_evidence`.

## Worked example (bundled sample, runnable verbatim)

```
python3 /skills/weekly-skill/verify_citations.py init --input-dir sample/input --out-dir sample/out --work-dir sample/work
python3 /skills/weekly-skill/verify_citations.py build --case sample/input/case.json --ledger sample/work/ledger.json --audit sample/work/audit.json --claims sample/work/claims_draft.json --input-dir sample/input --out-dir sample/out
python3 /skills/weekly-skill/verify_citations.py verify --out-dir sample/out --case sample/input/case.json
python3 sample/selftest_v3.py
```

Expected on the fictional sample (15 claims): verdicts
supported 4 / partially_supported 1 / unsupported 4 /
contradicted 5 / unverifiable 1, 8 provisional, verify
PASS, status `partial` only because the sample contract
contains a deliberately unfillable field
(`journal_submission_id`). The sample plants a count read
as a percentage (68 of 412 → "68%"), an exaggerated effect
(42 → 60 min), a population leap (adults → adolescents), a
fabricated meta-analysis value, significance wording at
p = 0.08, an n conflict (412 vs 421), a reversed conclusion,
a tampered quotation and a dangling citation [7] — see
`self-test.md` for the recorded runs. The sample is
fictional and is **not** a formal case answer. The v2
worked example (`sample/manuscript-v2.md`,
`sample/ledger-v2.json`) still runs through
extract/audit/build/verify unchanged.

## Failure handling

- **PDF unparseable / scanned without text layer** — init
  extracts what it can (pdftotext, else a zlib stream
  fallback) and records unparseable material in
  `uncertainties`; affected claims come out unverifiable
  with the reason. Never reconstruct text from a title.
- **Source not provided** — its claims are
  unverifiable_from_provided_sources with the missing
  source named; do not judge from the bibliography entry.
- **Abstract-only source** — judged only on what the
  abstract decides; silence is unverifiable, not
  unsupported.
- **Ambiguous marker / duplicate references** — recorded
  as findings; judge under each plausible reading when
  they differ and say so in the override basis.
- **Version conflict** (preprint vs published values
  differ) — judge against the version the manuscript
  cites; if unclear, flag it and mark the claim
  unverifiable until the version is fixed.
- **Budget exhaustion** — the init artifacts are already a
  complete, honest deliverable; build once more and stop.
  A partial ledger with honest gaps beats a
  complete-looking one with guessed verdicts.

## Configuration notes

- **Rounding tolerance**: numbers match when the source
  value rounds to the claim value at the claim's decimal
  places. Override per number with `rounding_decimals`
  when the manuscript states a different rounding.
- **Claim granularity**: sentence-level; repeated claims
  (abstract/results/conclusions) are separate rows because
  they can disagree.
- **Languages/styles**: numeric and author–year styles,
  Chinese or English manuscripts, narrative citations
  included. Superscript/footnote styles fall back to
  manual integrity checks — record the substitution in
  `uncertainties`, never report script results that did
  not run.

## Hard rules

- No verdict without a source anchor and excerpt, or an
  explicit unverifiable mark naming the missing material.
- "Citation exists" never counts as "citation supports".
- Never invent references, DOIs, pages, quotations, source
  status, or replacement numbers.
- Distinguish error / insufficient evidence / advisory
  suggestion in every finding; do not inflate advisories
  into errors or bury contradictions as suggestions.
- This audit judges claim–evidence fit; it does not
  replace peer review of the underlying science and says
  so in the output.

## Bundled resources

- `verify_citations.py` — driver: `init` (discovery +
  mechanical judgment + provisional artifacts), `extract`,
  `audit`, `build` (override merge, gates, contract
  filling), `verify` (independent recomputation). Stdlib
  only.
- `citation_audit.py` — mechanical citation-integrity
  audit used by the driver.
- `ledger.template.json` — verification-ledger schema (v3).
- `sample/` — fictional self-test inputs (`sample/input/`),
  judged outputs (`sample/out/`), the v2 sample, and
  `sample/selftest_v3.py` (truth-set assertions).
- `self-test.md` — recorded runs: v1 mechanical audit, the
  v2 end-to-end worked example, the v3 mechanical-judgment
  truth set, gate negative tests, and known limits.
