---
name: evidence-grounded-paper-writing
description: Write or complete an academic paper draft from provided research materials (results, records, figures, references, venue requirements) with full traceability and machine-verified rigor — a materials manifest with design declaration, recomputed derived numbers, and a claim ledger are built before any prose; every factual assertion carries an evidence anchor (manifest quantity, derived value, figure/table, or provided reference); citations resolve in bracket-key, author-year, and numbered styles and reference-list entries are checked against the materials (year, DOI, title); overclaiming is gated by the study design (causal verbs, absence claims, significance wording, hedge stacking); argument structure (research question stated and answered, discussion claims anchored in results) and language quality (duplicate and over-long sentences, vague openers) are mechanically scanned; and a finalize/verify pair binds the delivered manuscript to its check report by SHA-256 and fills the case output contract honestly. Use when drafting a manuscript or manuscript sections from materials, where the main risks are invented numbers, decorative citations, abstract/results drift, and conclusions stronger than the evidence.
---

# Evidence-Grounded Paper Writing — 依据材料写论文，逐条可溯源、逐条可机检

The expensive manuscript defects are not stylistic: a number in the
abstract that no result supports, a citation that does not say what
the sentence claims, a derived percentage nobody recomputed, a
conclusion that upgrades association to causation. This skill
inverts the writing order — inventory, manifest, and claim ledger
first; prose second; machine verification before delivery — so those
defects are caught by scripts, not by reviewers.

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

## Runtime contract

- The skill is installed at `/skills/weekly-skill`. Set
  `SKILL_DIR=/skills/weekly-skill` and always call scripts by
  absolute path (`$SKILL_DIR/scripts/...`). Never use relative
  script paths: your working directory is not the skill directory.
- Inputs: `/input/case.json` (carries `case_id` and
  `output_contract`) and `/input/task.md`, plus the research
  materials named there.
- Work directory: `/app/work`. Deliverables: `/app/output`.
- Deliverable set (all files, every run):
  - `result.json` — every `output_contract` field at top level plus
    `case_id`, honest `status`, `sources`/`fact_source_mapping`,
    `uncertainties`, `change_records`, `placeholders`,
    `unfilled_contract_fields`, and `manuscript_sha256`.
  - `manuscript.md` — the draft (Markdown, section hierarchy,
    figure/table numbering, citation keys preserved).
  - `manifest.json` — the materials manifest actually used.
  - `claims.json` — the claim ledger actually used.
  - `consistency_report.json` / `consistency_report.md` — checker
    output on the delivered manuscript.
  - `change_log.md` — what changed and why (revision tasks: one
    entry per substantive edit).
- Never exit with zero deliverables. Step 1 writes a provisional
  complete set before any drafting; every later failure degrades to
  an honest `partial` set, not to an empty output directory.
- Budget discipline: the case allows a bounded number of requests
  and wall-clock seconds. Prefer the scripted gates below over
  re-reading materials; run `check` once per repair round.

## Procedure (execute in order)

### Step 0 — Read the case and the materials

1. Read `/input/task.md` and `/input/case.json`. Note `case_id`,
   every `output_contract` field, required sections/elements, word
   limits, citation style, and which materials are provided.
2. Read all provided materials end to end before writing anything:
   results tables, records, figure/table files and captions,
   reference list, venue requirements, prior draft if this is a
   revision task.
3. Inventory, in notes: study design (experimental / observational
   / qualitative / review / simulation), research question(s), every
   result including null and negative ones, every quantity with its
   unit and source location, figures/tables and what each supports,
   references actually provided, declarations the venue requires,
   and every gap or conflict between materials.

### Step 1 — Write the provisional deliverable set (before drafting)

Run exactly:

```bash
SKILL_DIR=/skills/weekly-skill
python3 "$SKILL_DIR/scripts/paper_writing.py" init \
  --case /input/case.json --out /app/output --work /app/work
```

This writes a provisional `result.json` (all contract fields
present, `status: partial`) and a skeleton `manuscript.md` to
`/app/output`, and copies the manifest/claims templates into
`/app/work`. From this point the run can never produce zero
deliverables. If `init` itself fails (exit 2), create `/app/output`
manually, write a minimal `result.json` with `case_id`, every
contract field set to `null` and listed in
`unfilled_contract_fields`, `status: partial`, and a skeleton
`manuscript.md` with one `[PENDING: ...]` line per required
section — then continue with the steps below.

### Step 2 — Build the materials manifest

Create `/app/work/manifest.json` from
`/app/work/manifest.template.json`. The manifest is the single
source of truth for every fact allowed in the draft:

- `design`: `type`, `causal_claims_allowed` (true only for
  experimental/randomized designs where the materials support
  causal language), and `research_questions` (each: `id`,
  `statement`, `keywords` — keywords must literally appear where
  the question is stated and answered).
- `quantities`: every number that may appear in the draft — `id`,
  `label`, `aliases`, `value`, `unit`, `source` (exact location in
  the materials: file + table/line/figure), and a regex `pattern`
  with one capture group anchored on the quantity's wording (e.g.
  `"degradation efficiency[^0-9]*([0-9.]+)"`). Declare
  `forms: ["proportion"]` if the quantity may also be written as a
  0–1 proportion, `alt_values` + `conflicted: true` when materials
  disagree, and `tolerance` when rounding in the materials is
  coarser than 0.05.
- `derived`: every computed number (percent change, ratio, effect
  size) as `id`, `value`, and `formula` over quantity ids (e.g.
  `"(treatment - control) / control * 100"`). The checker recomputes
  each formula; a declared value that disagrees is an error, so
  compute carefully and let the checker catch slips.
- `references`: only references actually provided — `key`,
  `authors`, `year`, `title`, `venue`, `doi` as given. Never
  reconstruct a missing field from memory; a missing field is
  reported for the author instead.
- `citation_style`: `bracket_key` (`[chen2021]`), `author_year`
  (Chen et al. (2021) / (Chen & Wu, 2021)), or `numbered` ([1]).
- `glossary`: canonical term + `variants` (spellings that must not
  appear). `abbreviations`: `abbr`, `full`, `defined_in` — the
  first use in the draft must spell the full form.
- `figures` / `tables`: `id` (`"Figure 1"`), `supports` (quantity
  ids the figure/table evidences), `caption_required`.
- `required_sections`: ordered list (name + aliases, English and/or
  Chinese). `declarations`: venue-required fields (data
  availability, funding, ethics, conflicts of interest, ...) each
  with `status`: `provided` or `placeholder`.
- `limits`: `word_count_max`, per-section `section_word_max`.
- `gaps`: material gaps the author must fill; these become
  uncertainties, never invented content.

Gate — run exactly, fix every error, re-run until exit 0:

```bash
python3 "$SKILL_DIR/scripts/paper_writing.py" validate-manifest \
  --manifest /app/work/manifest.json
```

A quantity without a source, a derived formula naming an unknown
id, or a missing design declaration fails this gate. Do not draft
prose against an invalid manifest.

### Step 3 — Build the claim ledger

Create `/app/work/claims.json` from `/app/work/claims.template.json`.
One entry per factual claim the draft will make:

- `id`, `section`, `statement` (the claim in one sentence),
  `keywords` (2–4 strings that will literally appear in the written
  sentence, including the key number when numeric).
- `anchors`: at least one of `{"type": "quantity", "ref": "<id>"}`,
  `{"type": "derived", ...}`, `{"type": "reference", "ref":
  "<key>"}`, `{"type": "figure", "ref": "Figure 1"}`. A claim with
  no anchor is deleted or rewritten as an open question — it is
  never written as a finding.
- `strength`: `causal` / `associational` / `descriptive`, matched
  to the design: causal strength under a non-experimental design
  fails the checker.

Plan the argument chain in the ledger before drafting:

- Introduction states each research question (keywords present).
- Methods claims anchor to protocol facts in the materials only.
- Results claims anchor to quantities/figures/tables.
- Discussion claims anchor to results quantities (a discussion
  claim whose anchor never appears in Results is flagged).
- Conclusion answers each research question (keywords present) and
  introduces no new numbers.

### Step 4 — Draft against the manifest and ledger

Write `/app/work/manuscript.md`. Rules, in force for every sentence:

1. **Numbers verbatim from the manifest.** Copy values from
   `quantities`/`derived`; never compute in your head while
   writing — if a number is not in the manifest, it does not go in
   the draft (add it to the manifest with its source first, or
   leave a placeholder).
2. **One claim, one anchor, same sentence.** Every factual sentence
   carries its citation, quantity wording, or figure/table
   reference in the sentence itself.
3. **Citations only from the provided list**, placed on the
   sentence they support. Bibliographic details in the reference
   list copy the manifest exactly (year, DOI, title).
4. **Strength matches design.** Causal verbs (reduced, improved,
   caused, led to) only when `causal_claims_allowed` is true.
   "No effect" / "did not affect" only when the materials report an
   equivalence or adequately powered null; otherwise write "no
   statistically significant difference was detected (p = ...)".
   "Significant" only with p < 0.05 reported nearby. One hedge per
   sentence at most.
5. **Paragraph function.** Each paragraph does one job — context,
   gap, method step, result, interpretation, limitation — and its
   first sentence says which. No paragraph mixes a result with its
   interpretation.
6. **Captions report supported numbers only.** A caption number
   must be a manifest quantity the figure/table supports; every
   declared figure/table gets a caption and an in-text mention.
7. **Conflicts are surfaced, not resolved silently.** When a
   quantity is `conflicted`, report both values with an explicit
   note ("the records disagree: 87.3% vs 85.1%") plus an
   `[AUTHOR: adjudicate ...]` placeholder.
8. **Author-only information is a placeholder.** Ethics numbers,
   grant numbers, author contributions, submission ids:
   `[AUTHOR: ...]` in place, never invented.
9. **Terminology and abbreviations.** Glossary canonical forms
   only; define each abbreviation at first use ("methylene blue
   (MB)").
10. **Abstract last.** Write it after the body passes `check`; it
    must carry the design, the primary result numbers, and the
    conclusion — the same numbers as Results, copied, not
    retyped from memory.

### Step 5 — Check and repair loop

Run exactly:

```bash
python3 "$SKILL_DIR/scripts/paper_writing.py" check \
  --draft /app/work/manuscript.md \
  --manifest /app/work/manifest.json \
  --claims /app/work/claims.json \
  --out-dir /app/output
```

Exit 0 = no errors; exit 1 = errors present (report still
written); exit 2 = output directory unwritable. Read
`/app/output/consistency_report.md`. Repair every error using the
finding→fix table below, then re-run. Warnings are repaired or
carried into uncertainties with a reason; placeholders stay only
where the author genuinely must supply information. Repeat until
exit 0 or only author-input placeholders remain. Also work through
`/app/work/section-checklist.md` once for the prose-level checks
scripts cannot do (citation actually supports its sentence,
methods describe only steps the record took, discussion does not
outrun results).

### Step 6 — Finalize

Run exactly (add `--change-log /app/work/change_log.md` on revision
tasks, one bullet per substantive edit):

```bash
python3 "$SKILL_DIR/scripts/paper_writing.py" finalize \
  --case /input/case.json \
  --draft /app/work/manuscript.md \
  --manifest /app/work/manifest.json \
  --claims /app/work/claims.json \
  --out /app/output
```

Finalize assembles the full deliverable set, fills every
`output_contract` field from the checked artifacts (manuscript
text, title, abstract, fact-source mapping with derived formulas
and recomputation results, consistency summary, structure,
placeholders, uncertainties, change records), leaves fields with
no honest source `null` and lists them in
`unfilled_contract_fields`, and sets `status: complete` only when
errors = 0, no unfilled fields, no missing sections, no
placeholders, and the manuscript is not a skeleton — otherwise
`partial`. The manuscript is bound to the report by SHA-256.

### Step 7 — Verify before finishing (mandatory gate)

Run exactly:

```bash
python3 "$SKILL_DIR/scripts/paper_writing.py" verify \
  --case /input/case.json --out /app/output
```

Verify re-checks: result parses, `case_id` matches, all contract
fields present, no silent nulls, manuscript hash matches, checker
re-run agrees with the recorded summary, and a `complete` status is
earned. If verify FAILs, fix the named cause and re-run Steps 5–7.
Do not finish on a FAIL. If time or budget runs out mid-repair,
run finalize anyway: an honest partial set with the provisional
result from Step 1 already in place beats an unfinished repair.

## Finding → fix table

| Finding | Fix |
|---|---|
| `numeric_mismatch` | The draft number disagrees with the manifest. Correct the draft to the manifest value (check abstract, results, tables, captions — the report's quantity-by-section table shows every occurrence). If the manifest is wrong, fix the manifest from the materials and re-run `validate-manifest`. |
| `derived_mismatch` | Declared derived value ≠ recomputed formula. Fix the value or the formula; never edit the draft to match a wrong derived value. |
| `untraceable_number` | Number matches no manifest quantity. Trace it to the materials and add it to the manifest with source, or delete/replace the sentence. |
| `quantity_not_reported` | A manifest quantity never appears. Report it where it belongs, or record in uncertainties why it is omitted. |
| `mixed_numeric_forms` | Same quantity written as percent and proportion. Pick one form throughout. |
| `conflict_not_surfaced` | Conflicted quantity reported as settled. Report both values with an explicit disagreement note + `[AUTHOR: adjudicate ...]`. |
| `unresolved_citation` / `unresolved_author_year_citation` | Citation not in the provided list. Remove it or replace with a provided reference that supports the sentence. Never invent a reference. |
| `citation_missing_from_list` | Cited key absent from the draft's reference list. Add the entry, copying manifest details exactly. |
| `phantom_reference_entry` | Reference-list entry not in the materials. Delete it. |
| `reference_detail_mismatch` | Entry year/DOI disagrees with the manifest. Copy the manifest values exactly. |
| `reference_doi_missing_in_entry` / `reference_title_mismatch` | Entry omits or garbles manifest details. Restore them from the manifest. |
| `reference_field_missing` | The materials themselves lack a field (e.g. venue). Leave it missing, keep the warning, list it for the author — do not reconstruct. |
| `uncited_reference` | Provided reference never cited. Cite it where it genuinely supports a sentence, or note it as provided-but-unused in uncertainties. |
| `possible_overcitation` | One reference cited >8 times. Check each placement supports its sentence; remove decorative citations. |
| `term_variant` | Non-canonical term spelling. Replace with the glossary form everywhere. |
| `abbreviation_not_defined` | Abbreviation used before its full form. Spell out at first use. |
| `abbreviation_unused` / `unregistered_abbreviation` | Register the abbreviation in the manifest or remove it. |
| `causal_language` | Causal verb under a design that does not allow it. Rewrite associationally ("was associated with", "coincided with"). |
| `absence_overclaim` | "No effect" without equivalence evidence. Rewrite as "no statistically significant difference was detected" with the p-value, or cite the equivalence analysis. |
| `significance_misreported` | "Significant" with p ≥ 0.05 or no p nearby. Report the p-value and match the wording to it. |
| `hedge_stacking` | ≥2 hedges in one sentence. Keep the single hedge the evidence warrants. |
| `duplicate_sentence` | Same sentence twice. Delete one; if emphasis was intended, say it once, precisely. |
| `long_sentence` | Sentence over the length limit. Split at the clause boundary. |
| `vague_sentence_opener` | Bare "This shows..." opener. Name the subject ("The 87.3% efficiency shows..."). |
| `caption_number_mismatch` | Caption number matches no quantity (often a transposed digit). Correct to the supported quantity value. |
| `caption_number_not_supported` | Caption reports a real quantity the figure does not support. Move the number to the text or to the right caption. |
| `caption_missing` / `unmentioned_figure_table` / `undeclared_figure_table` | Add the caption / in-text mention, or remove the mention of an undeclared figure/table. |
| `missing_section` / `section_out_of_order` | Add the section with manifest-grounded content (or a `[PENDING: ...]` skeleton line if materials are absent) and restore the required order. |
| `declaration_missing` / `declaration_placeholder` | Write the declaration from the materials; if the author must supply it, leave `[AUTHOR: ...]` and keep status partial. |
| `abstract_no_quantities` / `abstract_missing_design` | Abstract lacks primary numbers or design wording. Add them, copied from Results/Methods. |
| `word_limit_exceeded` / `section_word_limit` | Cut to the limit; cut interpretation before results, never numbers. |
| `claim_not_written` | Ledger claim absent from its section. Write it (with its anchor) or remove it from the ledger with a reason in the change log. |
| `claim_unanchored` / `claim_anchor_not_in_section` | Claim's anchor does not resolve in its section. Add the quantity/citation/figure reference to the claim's sentence, or re-anchor honestly. |
| `claim_strength_exceeds_design` | Causal claim, non-experimental design. Downgrade the claim and the sentence to associational. |
| `discussion_claim_without_results_anchor` | Discussion interprets a quantity Results never reports. Add the result to Results first, or cut the interpretation. |
| `rq_not_stated` / `rq_not_answered` | Research-question keywords missing in Introduction/Conclusion. State the question and answer it in those words. |
| `unanchored_claims` | Factual sentences with no anchor (listed in the report). Anchor each to a quantity, citation, or figure/table, or delete it. |
| `placeholder` | Author input needed. Keep only genuine author-only items; everything else gets written from the materials. |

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
  year), DOI format, over-citation flag.
- **Claims**: ledger coverage (every planned claim written),
  anchor resolution in-section, strength-vs-design gating,
  discussion-anchored-in-results, research question stated and
  answered, explicit unanchored-sentence inventory.
- **Language**: causal-verb gating by design, absence overclaims,
  significance wording vs reported p, hedge stacking, duplicate
  sentences, over-long sentences, vague openers, terminology
  variants, abbreviation first-use definition.
- **Structure**: required sections present and in order, abstract
  carries design + primary quantities, declaration fields present,
  word limits (total and per-section), captions present with
  supported numbers, every figure/table mentioned and declared.

## Worked example (package sample, runnable verbatim)

The sample is a fictional photocatalyst study. From the package
root:

```bash
python3 scripts/check_manuscript.py sample/draft-flawed.md \
  sample/manifest.json --claims sample/claims.json \
  --out sample/report-flawed.json --md sample/report-flawed.md
# exit 1 — 10 errors, 19 warnings: abstract 83.7 vs manifest 87.3,
# 102 vs 120 runs, derived 48.2 vs recomputed 43.11, Figure 1
# caption 83.7, phantom [wang2022] citation + entry, undeclared
# Table 3, missing Data availability section + declaration,
# "no effect on solution pH", hedge stacking, duplicate sentence,
# MB never defined, claim C5 not written, RQ not stated,
# 3 unanchored factual sentences.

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
# family plus a simulated platform-layout run of Steps 1–7,
# tamper detection, and finalize determinism.
```

`sample/result.json` is the finalized sample output for inspection.

## Failure handling

- **Materials missing or unreadable**: build the manifest from what
  exists, list the gap in `gaps`, draft what the materials support,
  `[PENDING: ...]` the rest, finalize partial. Never fill a gap
  from general knowledge.
- **Case file unreadable**: `init`/`finalize` still write the
  deliverable set with `case_id: null` and the problem recorded in
  uncertainties; deliver partial.
- **Checker exit 2** (output unwritable): fix the output path
  permissions, re-run; do not hand-write a report.
- **Budget nearly exhausted**: stop repairing, run finalize +
  verify on the current draft. A verified partial set with honest
  uncertainties is the correct deliverable; an unverified
  "complete" is not.
- **Revision tasks**: preserve the author's structure and wording
  where they are consistent with the materials; record every
  substantive change in the change log; re-run the full check —
  revisions are where abstract/results drift re-enters.

## Boundaries (honest limits)

- The checker verifies consistency with the manifest, not the
  truth of the manifest: a quantity transcribed wrongly from the
  materials with a plausible source will pass. Transcription care
  in Step 2 is load-bearing; `validate-manifest` enforces sources
  and formula sanity, not transcription accuracy.
- Citation *support* (does the cited work actually say this?) is a
  reading judgment: the checker resolves keys, styles, and details,
  and flags over-citation, but the section checklist step is where
  support is judged.
- Language scans are mechanical (verb lists, sentence length,
  hedge counts). They catch the common overclaim shapes in English
  and Chinese; they do not judge argument quality beyond the
  ledger's anchor/strength/RQ structure.
- Word counting is English word tokens + CJK characters, excluding
  references and headings; venue counters may differ slightly.
