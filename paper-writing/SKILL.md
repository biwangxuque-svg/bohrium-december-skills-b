---
name: evidence-grounded-paper-writing
description: Write or complete an academic paper draft from provided research materials (results, records, figures, references, venue requirements) with full traceability — an evidence inventory and materials manifest are built before any prose, every empirical claim and number is tied to a material source, citations resolve only to provided references, missing author inputs stay as explicit author placeholders, and a consistency checker verifies numbers, citations, and terminology across abstract, results, and tables before delivery. Use when drafting a manuscript or manuscript sections from materials, where the main risks are invented numbers, decorative citations, and abstract/results drift.
---

# Evidence-Grounded Paper Writing — 依据材料写论文，逐条可溯源

## Why inventory before prose

The most expensive manuscript defects are not stylistic. They are a
number in the abstract that no result supports, a citation that does
not say what the sentence claims, and a methods section describing
steps the record never took. All three are created at writing time,
when a fluent sentence outruns the materials. This skill therefore
inverts the usual order: no prose until the evidence inventory and
the materials manifest exist. Every sentence then draws on a
manifest entry, and a checker script verifies the finished draft
against that manifest — numbers, citations, terminology — before
anything is delivered.

Four working principles, mirroring what reviewers actually check:

- **写得实 (grounded)**: every number, unit, sample size, and
  conclusion in the draft comes from the provided materials.
- **引得对 (citations resolve)**: every citation supports the
  sentence it sits in, and its bibliographic details come from the
  provided reference list.
- **全得起来 (complete)**: required sections, declarations, and
  fields are present, or explicitly marked missing.
- **改得动 (editable)**: the draft keeps section hierarchy, figure
  and table numbering, and citation keys, so the author can keep
  editing and re-checking it.

## Runtime contract

- **Inputs**: `/input/case.json` (case id, output contract, any
  embedded materials) and `/input/task.md` (the writing task: what
  to produce, for which venue/audience, in which format); research
  materials under `/input/materials/` or as case artifacts —
  results tables, experiment records, figures with captions,
  reference lists, outlines, venue templates. Read the actual
  files; never assume content from file names or labels.
- **Workspace**: `/app/work/` for the evidence inventory, the
  materials manifest, the claim map, and intermediate drafts.
- **Deliverables** under `/app/output/`:
  - `result.json` containing `case_id` (copied from the input),
    every field of the case's `output_contract`, `status` (honest:
    `completed`, or `partial` with the reason), `uncertainties`,
    and `sources` (the fact–source mapping summary);
  - the manuscript itself as an editable text artifact
    (`manuscript.md`, or the format the task requires), with
    section hierarchy, numbered figures/tables, and citation keys
    preserved;
  - `manifest.json` — the materials manifest the draft was checked
    against (quantities, references, glossary, required sections);
  - `consistency_report.json` / `.md` — checker output;
  - `change_log.md` when revising an existing draft: what changed,
    where, and why.
- **Provisional result early**: as soon as a first complete draft
  exists, write `result.json` and the manuscript, then improve in
  place. A timed-out run must still leave an honest, usable draft.
- **Honesty**: never fabricate results, citations, data, approvals,
  or checks. Material gaps are reported as gaps. If a verification
  step could not run, say so in `status`.

## Step 1 — Evidence inventory (before any prose)

Read every provided material and write `/app/work/inventory.md`:

- **Study identity**: research question, design, setting, what was
  actually done (from records, not from the outline's intentions).
- **Results**: each result with its exact value, unit, sample size,
  uncertainty, and source location (file + table/row/figure).
- **Negative / null results**: findings, not weaknesses; they
  belong in the inventory with the same weight as positive ones.
- **Figures and tables provided**: what each shows, its caption as
  given, and which result it supports.
- **References provided**: the closed list citations may draw on.
- **Venue / task requirements**: sections, word limits, citation
  style, declaration fields (ethics, data availability, funding,
  conflicts), language.
- **Gaps and conflicts**: results the task asks about but materials
  do not contain; numbers that disagree between materials (record
  both values and both sources — never silently pick one);
  references mentioned in materials but not in the reference list.

Anything not in the inventory does not exist for this draft. A
result the materials do not contain must never be written, however
plausible it sounds.

## Step 2 — Build the materials manifest

Convert the inventory into `/app/work/manifest.json` (schema:
`templates/manifest.template.json`). The manifest is the single
source of truth the checker verifies against:

- `quantities`: every number the draft is allowed to state —
  `id`, `label`, `value`, `unit`, `aliases` (other wordings the
  quantity may appear under), `source` (material location).
  Include sample sizes, effect sizes, CIs, p-values, conditions.
- `references`: `key` (citation key), plus authors/year/title/
  venue/DOI **as provided**. Missing fields stay missing; they are
  flagged, not completed from memory.
- `glossary`: canonical term → variants that must not appear
  (e.g. `photocatalyst` vs `photo-catalyst` / `photo catalyst`).
- `required_sections`: from the venue/task requirements.
- `figures` / `tables`: id, caption source, supported result ids.

If two materials disagree on a quantity, enter both values with
their sources and mark the quantity `conflicted`; the draft must
surface the conflict (see Step 5), not hide it.

## Step 3 — Claim map and structure

Before drafting, write the claim map in `/app/work/claim_map.md`:
for each planned section, the claims it will make, each tied to
manifest entries (quantity ids, figure ids, reference keys).
Claims with no manifest support are either dropped or converted
to explicit open questions / author placeholders — never written
as findings.

Structure follows the venue norm (default IMRaD). Each section
has one job:

| Section | Job | Draws on |
|---|---|---|
| Title | Name the study accurately; no result the materials do not support | Study identity |
| Abstract | Written **last** (Step 6); compresses the finished paper | Finished text |
| Introduction | Problem, gap, this study's aim — gap claims cited to provided references only | References, study identity |
| Methods | What was actually done, reproducibly; every step from records | Records |
| Results | Findings in the order of the research questions; numbers verbatim from manifest | Quantities, figures, tables |
| Discussion | Interpretation calibrated to evidence; comparison with provided literature; limitations the record supports | Results + references |
| Conclusion | Answer to the research question, at the strength the results earn | Results |
| Declarations | Ethics, data availability, funding, conflicts — from materials or placeholders | Materials |
| References | Provided list, formatted consistently; only cited entries | References |

## Step 4 — Drafting rules

1. **Numbers verbatim.** Write quantities exactly as in the
   manifest (value + unit). Derived numbers (percent change,
   ratios) must show their inputs and be recomputable; add them to
   the manifest as derived entries with the formula.
2. **Citations bind to sentences.** A citation is placed only
   where the cited work supports that specific claim. If the
   materials do not show what a reference says, cite it only for
   what the materials attribute to it, or not at all. Never cite
   a work outside the provided reference list. Author/year/venue/
   DOI are copied from the manifest, never reconstructed.
3. **Calibrated language.** Hedging matches evidence strength:
   one hedge where evidence is partial, none where the result is
   direct. Null results are reported as findings ("no significant
   difference was detected"), never as defects of the study and
   never upgraded to "no effect" unless the design supports an
   equivalence claim. Association language for observational
   designs; causal language only where the design earns it.
4. **Figures and tables from data only.** Captions describe what
   the provided figure/table shows; every figure/table is cited
   in the text at least once; numbering is sequential. Do not
   describe trends the figure does not show, and do not turn a
   trend into a cause.
5. **Placeholders, not inventions.** Anything only the author can
   supply (ethics approval number, funding grant id, author
   contributions, a missing result) is written as
   `[AUTHOR: <what is needed>]`. Placeholders are inventoried in
   the consistency report and listed in `uncertainties`.
6. **Terminology discipline.** Use glossary canonical forms;
   define abbreviations at first use; one term per concept
   throughout.
7. **Conflicts surfaced.** Where materials conflict, the draft
   reports the value from the primary record and flags the
   discrepancy in a bracketed note for the author
   (`[AUTHOR: materials disagree — record A gives X, record B
   gives Y]`), rather than choosing silently.

## Step 5 — Consistency check (mandatory before delivery)

Run the bundled checker against the draft and manifest:

```
python3 scripts/check_manuscript.py manuscript.md manifest.json \
    --out consistency_report.json --md consistency_report.md
```

It verifies, mechanically:

- **Numeric consistency**: each manifest quantity is reported
  with the same value everywhere it appears (abstract = results =
  tables); mismatches are reported with section and line.
- **Untraceable numbers**: numeric tokens in the draft that match
  no manifest quantity (allowing years, section/figure numbers,
  and declared derived values) are flagged for review.
- **Citation resolution**: every citation key in the text exists
  in the manifest reference list; every listed reference is cited
  at least once; reference entries missing year/venue/DOI fields
  the task requires are flagged.
- **Terminology**: non-canonical glossary variants are flagged
  with locations.
- **Placeholders**: all `[AUTHOR: ...]`, `TODO`, `TBD`, `XX`
  markers are inventoried.
- **Structure**: required sections present; every figure/table
  mentioned in text; word count against the limit when declared.

Fix every error-class finding by returning to the manifest or the
materials — never by editing the checker or deleting the flag.
Re-run until errors are zero or each remaining item is an
intentional, reported placeholder/conflict. Record the final
report in `/app/output/` and summarize it in `result.json`.

## Step 6 — Abstract last, then final pass

Write the abstract only after the body passes the checker, drawing
every number from the checked body (the checker treats the
abstract as a section, so re-run it after adding the abstract).
Then a final read-through for logic: introduction promises match
conclusion answers; discussion claims match results strength;
methods describe what results assume.

## Defect taxonomy (what this skill prevents)

| Defect | Signature | Prevention |
|---|---|---|
| Invented number | Value in draft with no material source | Manifest-only numbers; untraceable-number check |
| Abstract drift | Abstract value ≠ results value | Numeric consistency check across sections |
| Transcription error | Digits transposed vs source (0.873 → 0.837) | Verbatim rule + checker value comparison |
| Decorative citation | Citation present, claim unsupported | Sentence-level citation binding (Step 4.2) |
| Phantom reference | Cited key not in provided list, or details reconstructed | Closed reference list; resolution check |
| Orphan reference | Listed but never cited | Resolution check (reverse direction) |
| Hedge inflation | "may possibly suggest" stacked hedges | One-hedge calibration rule |
| Overclaim | Causal language from associational design; "no effect" from non-significance | Calibrated-language rules; claim map |
| Silent gap-filling | Missing approval/funding/result written as fact | `[AUTHOR: ...]` placeholders + inventory |
| Conflict hiding | Two materials disagree, draft picks one silently | Conflicted quantities surfaced (Steps 2, 4.7) |
| Term drift | Same concept under 2–3 names | Glossary + terminology check |
| Orphan figure | Figure/table never cited, or cited but absent | Structure check |

## Failure handling

- **Materials insufficient for a required section**: write the
  section with what the materials support, mark the missing parts
  `[AUTHOR: ...]`, set `status: partial`, and list the gaps in
  `uncertainties`. Never pad with generic filler.
- **Conflicting materials**: follow Step 4.7; if the conflict
  blocks a headline claim, state both values and downgrade the
  claim's strength accordingly.
- **Reference details incomplete** (no DOI/year in materials):
  cite with what is provided, flag the missing field in the
  report; do not complete it from memory.
- **Figure without caption or data**: describe only what is
  visible/provided; if the underlying data are absent, say the
  figure is reproduced as provided and its values are not
  independently verified.
- **Unknown citation style**: default to author–year with a
  consistently formatted reference list, and state the assumption
  in `uncertainties`.
- **Task asks for a rewrite/edit of an existing draft**: keep the
  same inventory/manifest/checker loop; deliver `change_log.md`
  recording each change with its reason and source.
- **Very long materials**: inventory section by section; the
  manifest, not memory, carries the numbers.

## Configuration

- `language`: follow the task (draft in the language the task
  specifies; keep citation keys and numbers unchanged).
- `citation_style`: from venue requirements; default author–year.
- `word_limit`: from requirements; checked when declared in the
  manifest (`limits.word_count_max`).
- Checker tolerances: numeric comparison is exact after
  normalizing thousands separators and trailing zeros; percentages
  and proportions of the same quantity must be declared as
  separate manifest entries or aliases with `forms` (see template)
  so the checker does not flag a legitimate 0.42 vs 42%.

## Resources in this package

- `scripts/check_manuscript.py` — stdlib-only consistency checker
  (numeric consistency, untraceable numbers, citation resolution,
  terminology, placeholders, structure). Exit 0 = no errors,
  1 = errors found, 2 = bad input.
- `templates/manifest.template.json` — manifest schema.
- `templates/section-checklist.md` — per-section completeness
  checklist for the final pass.
- `sample/` — a worked sample: materials manifest, a draft with
  planted inconsistencies, the checker output on it, and the
  corrected draft passing clean. Samples are illustrative only;
  they are not case answers.
