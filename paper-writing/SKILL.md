---
name: evidence-grounded-paper-writing
description: Write or complete an academic paper draft from provided research materials (results, records, figures, references, venue requirements) with full traceability and machine-verified rigor. A mining pass turns the materials into a manifest (quantities with sources, recomputed derived numbers, references, figures, design declaration), an evidence index, and a claim ledger before any prose; the draft is then generated mechanically from that ledger so every factual sentence carries an evidence anchor, and a checker gates delivery (numeric consistency across sections, citation resolution in bracket-key/author-year/numbered styles, design-gated overclaim checks, structure and contract completeness). Use when drafting a manuscript or manuscript sections from materials, where the main risks are invented numbers, decorative citations, abstract/results drift, and conclusions stronger than the evidence.
---

# Evidence-Grounded Paper Writing — 依据材料写论文，逐条可溯源、逐条可机检

The expensive manuscript defects are not stylistic: a number in the
abstract that no result supports, a citation that does not say what
the sentence claims, a derived percentage nobody recomputed, a
conclusion that upgrades association to causation. This skill
inverts the writing order — mine the materials into a manifest and
claim ledger first; generate the draft from the ledger; verify
mechanically before delivery — so those defects are caught by
scripts, not by reviewers.

Four working principles, mirroring what reviewers check:

- **写得实 (grounded)**: every number, unit, sample size, derived
  value, and conclusion comes from the provided materials; derived
  numbers are recomputed from their formula, never trusted as
  declared.
- **引得对 (citations resolve)**: every citation supports the
  sentence it sits in, resolves to the provided reference list in
  whatever style the venue uses, and its bibliographic details
  match the materials.
- **全得起来 (complete)**: required sections in order, declarations,
  abstract elements, captions, and contract fields are present, or
  explicitly marked missing.
- **改得动 (editable)**: section hierarchy, figure/table numbering,
  and citation keys are preserved; the delivered manuscript is
  hash-bound to its check report so later edits are detectable.

## Main path (three steps — do exactly this)

The skill is installed at `/skills/weekly-skill`. Always call
scripts by that absolute path. Never set or rely on shell
variables: each command below is self-contained and works in a
fresh shell from any working directory.

**Step 1 — Mine the materials and generate the draft:**

```bash
python3 /skills/weekly-skill/scripts/paper_writing.py run-case --case /input/case.json --task /input/task.md --input-dir /input --out /app/output --work /app/work
```

`run-case` writes a provisional deliverable set first (a timed-out
run still leaves an honest partial), then mines every material
under `/input` (text, Markdown/CSV tables, JSON, BibTeX, HTML,
PDF text streams, DOCX; images registered as figures) into
`/app/work/manifest.json` (quantities with material sources and
match patterns, conflicted quantities with both values, derived
numbers with formulas, references, figures/tables with supports,
study design, required sections, declarations, word limits), an
evidence index (`/app/work/evidence.json`: material sentences with
source anchors, mechanically softened where the design does not
earn causal wording), and a claim ledger (`/app/work/claims.json`).
It then generates `/app/work/manuscript.md` from the ledger —
every factual sentence anchored to a quantity, citation, or
material location — runs the consistency checker with a mechanical
repair loop (numeric mismatches corrected to manifest values,
missing sections/declarations/captions inserted in declared
order, conflicts surfaced, unreported quantities and unwritten
claims completed, contradicted citations replaced by their bound
evidence wording, claim anchors moved into their sentences,
sourceless assertions anchored from evidence or removed with a
record, causal/absence/hedge/duplicate/long-sentence wording
repaired),
and assembles the full deliverable set in `/app/output`:
`result.json` (every `output_contract` field filled from the
checked artifacts; fields with no honest source stay `null` and
are listed in `unfilled_contract_fields`), `manuscript.md`,
`manifest.json`, `claims.json`, `consistency_report.json/.md`,
`change_log.md`, `coverage.json` (materials/quantities/references/
sections reconciliation), `materials_index.json`,
`argument_map.json/.md` (research question → design → primary
outcome chain → discussion claims, each node anchored),
`citation_audit.json` (every citation's support verdict:
evidence-bound, title-overlap, weak, contradicted, or
unverified), and
`review_checklist.md` (the MISSING items that still need you).
`/app/work/section_briefs.md` carries the per-section rewrite
briefs for Step 2.

Two task shapes are handled mechanically: if the task asks to
revise/proofread and the materials contain a prior draft, the
draft becomes the manuscript base (its numbers are excluded from
evidence mining so they cannot manufacture conflicts), the claim
ledger is built from the draft's own sentences, and every repair
is itemized in the change records. If the task asks for a
bilingual abstract, both language abstracts are generated from
the same mined facts. When a word limit is stated, the draft
spends remaining evidence to reach roughly three quarters of the
limit instead of delivering a stub.

**Step 2 — Rewrite the prose, then resolve the checklist:**

The generated manuscript is an evidence-bound scaffold: its
argument structure (primary-outcome comparison, literature
comparison, fact-based limitations) is already assembled, but the
sentences are deliberately plain. Read
`/app/work/section_briefs.md` and rewrite each section in fluent
academic prose from its brief — purpose, must-include claims with
anchors, source-anchored evidence, length target — keeping every
number verbatim from `manifest.json`, each claim's anchor in its
sentence, citations only where the cited work supports the
sentence, and strength matched to the design. Edit
`/app/work/manuscript.md` directly; `build` preserves your text
and repairs mechanical defects on top. A run that skips the
rewrite still delivers the scaffold (it passes the checker), but
the rewrite is where prose quality is won.

Then read `/app/output/review_checklist.md` and
`/app/output/citation_audit.json`. Fix each MISSING item by one
of two routes, then re-run Step 3:

- **Overrides** (preferred for facts): write
  `/app/work/overrides.json` (template:
  `/skills/weekly-skill/templates/overrides.template.json`) with
  `manifest_patch` (add/replace quantities — each needs a material
  `source` — references, design, sections, limits),
  `claims_patch` (add/remove/replace claims), `draft_edits`
  (append text to a named section, replace a sentence), or
  `title`. Overrides are applied on top of the mined artifacts and
  recorded in `change_records`.
- **Direct edits**: edit `/app/work/manuscript.md`. `build`
  detects the edit and uses your text as the draft base, applying
  mechanical repairs on top. When editing prose, keep the rules
  in "Writing rules" below: numbers verbatim from
  `/app/work/manifest.json`, one claim one anchor in the same
  sentence, citations only from the provided list, strength
  matched to the design.

**Step 3 — Rebuild and verify:**

```bash
python3 /skills/weekly-skill/scripts/paper_writing.py build --case /input/case.json --task /input/task.md --input-dir /input --out /app/output --work /app/work
python3 /skills/weekly-skill/scripts/paper_writing.py verify --case /input/case.json --out /app/output
```

`build` re-applies overrides, re-runs the repair loop, and
re-assembles the deliverable set. `verify` independently re-checks
the delivered set: result parses, `case_id` matches, all contract
fields present with no silent nulls, manuscript hash matches, the
checker re-run agrees with the recorded summary, and a `complete`
status is earned (zero errors, no unfilled fields, no
placeholders). **Do not finish on a verify FAIL** — fix the named
cause and re-run Step 3. If budget runs out mid-repair, run
`build` anyway: an honest partial set beats an unfinished repair.

## Runtime contract

- Inputs: `/input/case.json` (carries `case_id` and
  `output_contract`), `/input/task.md`, and the research materials
  under `/input` (any files; the miner discovers them).
- Work directory: `/app/work`. Deliverables: `/app/output`.
- `status: complete` is set only when checker errors = 0, every
  contract field is filled, no required section is missing or
  evidence-empty, and no `[AUTHOR: ...]` placeholders remain —
  otherwise `partial`, with the reasons in `uncertainties` and
  `review_checklist.md`. Never exit with zero deliverables.
- Budget discipline: the case allows a bounded number of requests
  and wall-clock seconds. `run-case` does the heavy lifting in
  one call; spend your requests on the checklist items and on
  reading for citation support (below), not on re-transcribing
  materials the miner already extracted.

## What the miner extracts (and what it cannot)

- **Quantities**: from tables (row/column labels, unit columns),
  prose (label–value pairs, `p =`, `n =`, mean ± SD, 95% CI,
  ranges, counts), each with a source location and a match pattern
  so the checker can verify every occurrence in the draft. The
  same label with two different values becomes a *conflicted*
  quantity: the draft reports both values with an explicit
  disagreement note and the checklist asks the author to
  adjudicate. Baseline/treatment pairs yield a derived relative
  change whose formula the checker recomputes. Low-confidence
  quantities are named in the checklist for verification.
- **References**: from BibTeX, JSON lists, and reference-list
  lines (authors/year/title/venue/DOI as provided; missing fields
  stay missing and are flagged, never reconstructed). In-text
  citations in the materials are bound to entries, so background
  claims cite the work that actually supports them.
- **Design**: an explicit design statement in the materials wins;
  otherwise cue scoring decides, and causal language is allowed
  only for experimental designs with no observational signals.
  Research questions are mined from the materials (or synthesized
  from the task topic and flagged in the checklist).
- **Structure**: required sections, word limits, citation style,
  and declaration fields come from `task.md`/`case.json` when
  stated, else from a default IMRaD skeleton. Declaration text is
  mined from the materials when present; only genuinely absent
  author information becomes a placeholder.
- **Limits**: mining is pattern-based. Unusual phrasings, numbers
  that exist only inside figure images, scanned PDFs without a
  text layer, and implicit definitions can be missed — the
  coverage reconciliation (`coverage.json`) accounts for every
  material file and every mined quantity, and unaccounted numbers
  surface in the checklist rather than disappearing. Citation
  *support* (does the cited work actually say this?) remains a
  reading judgment: the checker resolves identity, details, and
  placement; you judge support when resolving checklist items.

## Writing rules (for your Step 2 edits)

1. **Numbers verbatim from the manifest.** If a number is not in
   `/app/work/manifest.json`, it does not go in the draft — add it
   via `manifest_patch` with its material source first.
2. **One claim, one anchor, same sentence.** Every factual
   sentence carries its citation, quantity wording, or
   figure/table reference in the sentence itself.
3. **Citations only from the provided list**, placed on the
   sentence they support. Reference-list details copy the
   manifest exactly.
4. **Strength matches design.** Causal verbs only when
   `design.causal_claims_allowed` is true. "No effect" only with
   equivalence evidence; otherwise "was not significant (p =
   ...)". "Significant" only with p < 0.05 nearby. One hedge per
   sentence at most.
5. **Captions report supported numbers only**; every declared
   figure/table gets a caption and an in-text mention.
6. **Conflicts are surfaced, not resolved silently**: both values
   plus an explicit disagreement note.
7. **Author-only information is a placeholder** (`[AUTHOR: ...]`):
   ethics numbers, grant numbers, contributions. Never invent it.
8. **Abstract last**: it must carry the design, the primary
   result numbers, and the conclusion — the same numbers as
   Results.

## Finding → fix table

The repair loop fixes the mechanical classes automatically; the
table covers what remains for Step 2.

| Finding | Fix |
|---|---|
| `numeric_mismatch` | Draft number disagrees with the manifest. The repair loop corrects captured numbers to manifest values; if the manifest is wrong, patch it via `manifest_patch` from the materials. |
| `derived_mismatch` | Declared derived value ≠ recomputed formula. The repair loop adopts the recomputed value; check the formula's quantity ids if it recurs. |
| `untraceable_number` | Number matches no manifest quantity. Add it via `manifest_patch` with its source, or remove the sentence. |
| `quantity_not_reported` | A mined quantity never appears. The repair loop adds its sentence to Results; move it if it belongs elsewhere. |
| `conflict_not_surfaced` | Conflicted quantity reported as settled. The repair loop adds the disagreement sentence; adjudicate via override if the materials resolve it. |
| `unresolved_citation` / `unresolved_author_year_citation` | Citation not in the provided list. Remove it or replace with a provided reference that supports the sentence. Never invent a reference. |
| `citation_missing_from_list` | Cited key absent from the reference list. The repair loop appends the entry from the manifest. |
| `phantom_reference_entry` | Reference-list entry not in the materials. Delete it. |
| `reference_detail_mismatch` / `reference_doi_missing_in_entry` / `reference_title_mismatch` | Entry details disagree with the manifest. Restore them from the manifest. |
| `reference_field_missing` | The materials themselves lack a field (e.g. venue). Leave it missing and flagged — do not reconstruct. |
| `uncited_reference` | Provided reference never cited. The repair loop cites it in the Introduction; check the placement genuinely supports its sentence. |
| `possible_overcitation` | One reference cited >8 times. Check each placement; remove decorative citations. |
| `term_variant` | Non-canonical term spelling. Replace with the glossary form everywhere. |
| `abbreviation_not_defined` | Abbreviation used before its full form. Spell out at first use: "expansion (ABBR)". |
| `causal_language` | Causal verb under a design that does not allow it. Rewrite associationally ("was associated with", "was higher"). |
| `absence_overclaim` | "No effect" without equivalence evidence. Rewrite as "was not significant" with the p-value, or cite the equivalence analysis. |
| `significance_misreported` | "Significant" with p ≥ 0.05. The repair loop corrects the wording; verify the p-value itself against the materials. |
| `hedge_stacking` | ≥2 hedges in one sentence. Keep the single hedge the evidence warrants. |
| `duplicate_sentence` | Same sentence twice. Delete one; if emphasis was intended, say it once, precisely. |
| `long_sentence` | Sentence over the length limit. Split at the clause boundary. |
| `vague_sentence_opener` | Bare "This shows..." opener. Name the subject ("The 87.3% efficiency shows..."). |
| `caption_number_mismatch` / `caption_number_not_supported` | Caption number matches no quantity, or one the figure does not support. Correct to the supported quantity value or move the number to the text. |
| `caption_missing` / `unmentioned_figure_table` / `undeclared_figure_table` | The repair loop adds captions/mentions and registers undeclared items; confirm the figure/table truly exists in the materials. |
| `missing_section` / `section_out_of_order` | The repair loop inserts the section; supply real content via `draft_edits` if the inserted text is only the bounded statement. |
| `declaration_missing` / `declaration_placeholder_but_provided` | Write the declaration from the materials; if the author must supply it, keep `[AUTHOR: ...]` and status partial. |
| `abstract_no_quantities` / `abstract_no_conclusion` | The repair loop adds the primary result; confirm the abstract still reads as one paragraph. |
| `word_limit` / `section_word_limit` | Cut to the limit; cut interpretation before results, never numbers. |
| `claim_not_written` | Ledger claim absent from its section. The repair loop writes it; or remove it via `claims_patch` with a reason. |
| `claim_anchor_not_in_section` | Claim's anchor does not resolve in its section. Add the quantity/citation/figure reference to the claim's sentence, or re-anchor via `claims_patch`. |
| `claim_strength_exceeds_design` | Causal claim, non-experimental design. The repair loop downgrades the claim; also soften the sentence. |
| `discussion_claim_without_results_anchor` | Discussion interprets a quantity Results never reports. Add the result to Results first, or cut the interpretation. |
| `rq_not_stated` / `rq_not_answered` | Research-question keywords missing in Introduction/Conclusion. The repair loop states and answers it; confirm the wording matches the study's real question. |
| `unanchored_claims` | Factual sentences with no anchor (listed in the report), including plain property assertions ("excellent stability", "适合工业应用"). The repair loop anchors a sentence when material evidence genuinely covers it, and removes assertions with no evidence support (recorded in `change_records`); restore a removed sentence only with a real anchor. |
| `placeholder` | Author input needed. Keep only genuine author-only items; everything else gets written from the materials. |
| `decorative_citation` | Citation sits in a generic filler sentence ("related work provides background"). The repair loop deletes the filler; write a content-bearing claim the reference actually supports, or leave the reference uncited and record why. |
| `citation_support_weak` | Citation sentence shares no content term with the reference title and is not evidence-bound in the materials. Read the source: keep, move, or remove the citation. Cross-language citations are judged by reading, not token overlap. |
| `citation_support_contradicted` | The sentence asserts the opposite of its bound evidence (draft claims a significant improvement; the cited material reports a null result). The repair loop replaces the sentence with the bound evidence wording, or strips the citation when the sentence reports this study's own numbers. Read the source before restoring any stronger claim. |
| `claim_anchor_not_in_sentence` | A ledger claim's anchor resolves somewhere in its section but not in the claim's own sentence. The repair loop appends the anchor to the claim sentence; when rewriting, keep the anchor inside the sentence that makes the claim. |
| `abstract_missing_element` | Abstract lacks a methods/design element or a conclusion element. The repair loop adds one from the manifest; confirm it reads as one paragraph. |
| `discussion_no_interpretation` | Discussion has no comparison, interpretation, or limitation content. Interpret the principal finding against prior work and state fact-based limitations (design, sample size, validation gaps). |
| `results_no_comparison` | Derived change values exist but no Results sentence compares the primary outcome with its comparator. The repair loop adds the comparison sentence; check the direction wording. |

## Defect taxonomy (what the checker enforces)

- **Numbers**: cross-section value agreement (abstract = results =
  tables = captions), derived-number recomputation, percent/
  proportion form discipline, untraceable-number scan, conflict
  surfacing. Loose pattern bridges cannot steal another quantity's
  number: when two patterns capture the same value on one line,
  the shorter anchor-to-number bridge owns it.
- **Citations**: bidirectional resolution (cited ⊆ provided,
  provided cited or noted), three citation styles, reference-entry
  year/DOI/title agreement with the materials (DOIs stripped
  before year parsing so `example.chen2021` cannot masquerade as a
  year), DOI format, over-citation flag. Support is audited per
  citation: a citation whose bound evidence contradicts its
  sentence (significant claim over a null result) is flagged
  `citation_support_contradicted`, and a number in the sentence
  does not exempt an unrelated citation from the support check.
  Chinese author–year citations resolve by surname (陈等（2021）),
  and year prose ("本研究于（2023）年启动") is not a citation.
- **Claims**: ledger coverage (every planned claim written),
  anchors verified inside the claim's own sentence (not merely
  somewhere in its section), strength-vs-design gating,
  discussion-anchored-in-results, research question stated and
  answered, explicit unanchored-sentence inventory that includes
  plain property assertions. A sentence is covered by a ledger
  claim only when it carries that claim (every keyword, or most
  of the statement) — one shared topic word does not anchor it.
- **Language**: causal-verb gating by design, absence overclaims,
  significance wording vs reported p, hedge stacking, duplicate
  sentences, over-long sentences, vague openers, terminology
  variants, abbreviation first-use definition.
- **Structure**: required sections present and in order, abstract
  carries design + primary quantities, declaration fields present,
  word limits (total and per-section), captions present with
  supported numbers, every figure/table mentioned and declared.
- **Argument quality**: primary outcome ranked by research-question
  linkage, derived-change involvement, and p-value pairing (not
  alphabetically); Results opens with the primary-vs-comparator
  comparison; Discussion interprets against prior work with
  fact-based limitations; decorative citations and zero-overlap
  citation support are flagged per citation; the argument map and
  citation audit make the chain inspectable.

## Worked example (package sample, runnable verbatim)

The sample is a fictional photocatalyst study. From the package
root:

```bash
python3 scripts/check_manuscript.py sample/draft-flawed.md \
  sample/manifest.json --claims sample/claims.json \
  --out sample/report-flawed.json --md sample/report-flawed.md
# exit 1 — 10 errors, 21 warnings: abstract 83.7 vs manifest 87.3,
# 102 vs 120 runs, derived 48.2 vs recomputed 43.11, Figure 1
# caption 83.7, phantom [wang2022] citation + entry, undeclared
# Table 3, missing Data availability section + declaration,
# "no effect on solution pH", hedge stacking, duplicate sentence,
# MB never defined, claim C5 not written and its anchor outside
# the claim sentence, RQ not stated, 3 unanchored factual
# sentences.

python3 scripts/check_manuscript.py sample/draft-corrected.md \
  sample/manifest.json --claims sample/claims.json \
  --out sample/report-corrected.json --md sample/report-corrected.md
# exit 0 — 0 errors; claims 7/7 written and anchored, 0 unanchored;
# one honest warning remains (chen2021 venue missing in the
# materials) and one author placeholder (funding grant number).

python3 scripts/paper_writing.py finalize --case sample/case.json \
  --draft sample/draft-corrected.md --manifest sample/manifest.json \
  --claims sample/claims.json --out /tmp/pw-out
python3 scripts/paper_writing.py verify --case sample/case.json \
  --out /tmp/pw-out
# verify: PASS (status=partial) — partial because the sample
# contract's journal_submission_id has no honest source and the
# funding placeholder remains; both are declared, not hidden.

python3 sample/selftest_v2.py
# 63 passed, 0 failed — planted-defect variants for every checker
# family plus a simulated platform-layout run, tamper detection,
# and finalize determinism.

python3 sample/selftest_v3.py
# 61 passed, 0 failed — end-to-end mining cases (Chinese
# observational case with numbered citations, a conflicted
# quantity, PDF/DOCX materials; English experimental case with
# author-year citations reaching status=complete), overrides,
# agent-edit repair, determinism, and a platform-layout run with
# fresh shells.

python3 sample/selftest_v4.py
# 44 passed, 0 failed — argument-structure case (comparison
# narrative, argument map, citation audit, no decorative
# citations), revision mode (prior draft kept as base, wrong
# number repaired, phantom citation removed, ledger built from
# the draft's own sentences), bilingual abstract with length
# targeting, checker gates on planted decorative/mismatched
# citations, primary-outcome selection beating alphabetical
# order, platform layout.

python3 sample/selftest_v5.py
# 42 passed, 0 failed — planted ground truth for the v5 defect
# repairs: a citation contradicted by its bound evidence (flagged
# and replaced by the evidence wording), decorative citations
# that a stray number no longer exempts, a claim anchor sitting
# in the wrong sentence (moved into the claim sentence), a
# sourceless property assertion (inventoried, then removed with
# a change record), Chinese author–year traps (陈等（2021）
# resolves; 于（2023）年 prose is not a citation), a missing
# Methods section inserted in declared order, caption repair
# replacing only the wrong token, two wrong numbers on one line
# repaired without text corruption, topic-spec contract fields
# （目标产物/来源定位/版本与边界/待核清单） all filled, a negative
# result retained as non-significance, declaration text accepted
# only from strong patterns, evidence-empty sections blocking
# `complete`, platform layout, determinism.
```

`sample/result.json` is the finalized sample output for inspection.
The older subcommands (`init`, `validate-manifest`, `check`,
`finalize`) remain available for manual workflows; the three-step
main path above is the supported route.

## Failure handling

- **Materials missing or unreadable**: the miner records each file
  in `materials_index.json` with the reason, drafts what the
  readable materials support, marks evidence-empty sections with a
  bounded statement, and delivers partial. Never fill a gap from
  general knowledge.
- **Case file unreadable**: the deliverable set is still written
  with `case_id: null` and the problem recorded in uncertainties.
- **Output directory unwritable** (exit 2): fix permissions and
  re-run; do not hand-write a report.
- **Budget nearly exhausted**: stop resolving checklist items and
  run `build` + `verify` on the current state. A verified partial
  set with honest uncertainties is the correct deliverable; an
  unverified "complete" is not.
- **Revision tasks**: put the prior draft in the materials; the
  miner treats it as evidence, `build` preserves your edits, and
  every repair and override lands in `change_records`. Revisions
  are where abstract/results drift re-enters — the checker re-runs
  in full on every build.

## Boundaries (honest limits)

- The checker verifies consistency with the manifest, not the
  truth of the manifest: a quantity mined from a mis-typed source
  value will pass. The checklist names low-confidence quantities
  and conflicts so a human verifies transcription where it matters.
- Citation *support* is machine-audited for evidence binding and
  title overlap, and every citation gets a verdict in
  `citation_audit.json`; semantic support beyond binding/overlap
  (and all cross-language support) remains a reading judgment for
  Step 2. Contradiction detection is polarity-pattern based
  (significant/positive vs null/negative wording in the bound
  evidence, else the reference title): it catches the common
  shapes, not paraphrased contradictions. References that cannot
  be bound to any content-bearing sentence stay uncited and are
  named in the checklist rather than decoratively cited.
- `material` claim anchors (limitations anchored to the design
  declaration or materials coverage) are ledger assertions, not
  machine-verifiable anchors; the checker verifies quantity,
  reference, and figure/table anchors mechanically and leaves
  material anchors to Step 2 reading. Unanchored-assertion
  disposal anchors a sentence only when material evidence covers
  a substantial share of it; close paraphrases without a machine
  anchor stay flagged for human anchoring instead of being
  silently deleted.
- Language scans are mechanical (verb lists, sentence length,
  hedge counts). They catch the common overclaim shapes in English
  and Chinese; they do not judge argument quality beyond the
  ledger's anchor/strength/RQ structure.
- Generated prose is an evidence-bound scaffold: the argument
  structure is assembled mechanically (comparison narrative,
  literature comparison, fact-based limitations), but sentence
  craft is plain. Step 2's rewrite from `section_briefs.md` is
  where voice and flow are won; the scaffold alone already
  passes the checker, so budget spent rewriting is quality
  budget, not correctness budget.
- Word counting is English word tokens + CJK characters, excluding
  references and headings; venue counters may differ slightly.
