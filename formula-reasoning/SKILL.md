---
name: formula-reasoning-audit
description: Parse formulas from scientific documents into faithful structured form (LaTeX + expression tree), build a symbol table grounded in the document's own definitions, audit derivations step by step, and verify computable formulas by dimensional analysis and numeric substitution. Use when a task asks to transcribe, explain, or check formulas from a paper, PDF, publisher XML/MathML, or formula images — and report honestly when the material contains no formula representation to work from.
---

# Formula Reasoning Audit — 公式解析与数学推理

## Why this skill exists

Formula reading fails in four predictable ways, and each maps to a
distinct damage:

1. **Mis-transcription** （认不准） — a subscript flattened into the
   baseline, a summation bound dropped, `v²` read as `v2`, a Greek
   letter swapped. Every downstream conclusion inherits the error.
2. **Invented definitions** （讲不清） — a symbol table filled from
   "common sense" instead of the document: the paper's `k` is a rate
   constant, the table says spring constant, and the reader never
   knows the guess happened.
3. **Unaudited derivations** （推不顺） — "it follows that" steps that
   hide an approximation, a dropped term, or an outright gap, quoted
   onward as if proven.
4. **Unchecked arithmetic** （算不回） — a claimed number nobody
   recomputed, carrying a sign error, a unit error, or a factor of
   1000 into the next paper that cites it.

This skill treats a formula the way an auditor treats an account:
transcribe exactly, define from source, check every step, recompute
every number — and say plainly where the material does not support
any of that.

## Runtime contract

- Inputs: `/input/case.json` and `/input/task.md`, plus the case
  materials they reference (documents, PDFs, publisher XML, MathML
  formula nodes, images). Read the actual files; never assume content
  from labels.
- Publisher XML inputs: when `artifacts/publisher-source.xml` and
  `artifacts/source-formulas.xml` are present, the MathML nodes are
  the authoritative formula representation — parse them with the
  bundled script (below), preserving source IDs. The formula catalog
  is a set of nodes, **not** a linearized answer: structure comes
  from the MathML tree, meaning comes from the surrounding text.
- Missing-formula branch: if a case's material contains no formula
  representation, no per-item predictions, and no recomputable raw
  data, do not reconstruct a formula from prose, do not back-derive
  one from reported aggregates, and never fill unknowns with 0.
  Verify what is explicitly stated (metrics, conditions, thresholds)
  and report `partial` / `insufficient_evidence` for anything that
  would require the missing object, naming exactly what is missing.
- Work under `/app/work`. Deliver under `/app/output`:
  `result.json` (the `case_id` plus every field of the case's
  `output_contract`), and the formula-analysis artifacts the
  contract asks for (transcription table, symbol table, derivation
  audit, verification report) as editable text files.
- Write a provisional `result.json` early — after Step 1, before
  deep analysis — with honest `status` per field, then improve it
  incrementally. A partial result must identify its limits.
- Never fabricate a derivation, a definition, a unit, or a numeric
  value. Missing software state or missing scientific data is
  reported as missing.

## The procedure

### Step 1 — Inventory the material

List every formula-bearing object in the case: MathML nodes (with
source IDs), display equations (with numbers), inline formulas,
formula images, tables of symbols, worked numeric examples. For
each, record its locator (source ID / equation number / page /
section). Note what is absent (e.g. "no formula representation in
this snapshot") — absence is a finding, and it routes the case to
the missing-formula branch above.

### Step 2 — Faithful transcription （认得准）

For each formula, produce two aligned forms:

- **LaTeX** that preserves subscripts, superscripts, fraction
  structure, summation/product bounds, bracket nesting, Greek
  letters, and units. `x_i` stays `x_i`; `\sum_{i=1}^{n}` keeps both
  bounds; a piecewise definition stays piecewise.
- **An expression tree** (JSON, format in `formula_check.py`) or the
  parsed MathML tree, so the structure is machine-checkable rather
  than eyeballed.

Rules:

- Ambiguous glyphs (1/l/I, 0/O, ν/v, ×/x, prime vs apostrophe,
  subscript vs baseline digit) are flagged with the alternatives
  listed and the chosen reading justified by context — never
  silently resolved.
- Truncated or illegible formula images: transcribe the legible
  part, mark the rest `[illegible: …]`, and state what would be
  needed to resolve it. Do not complete a formula from memory of
  similar papers.
- Cross-check LaTeX against tree: the script emits LaTeX from the
  tree (`latex_from_tree`); any divergence between the two is a
  transcription bug to fix before proceeding.

### Step 3 — Symbol inventory and definitions （讲得清）

Build the symbol table (template: `symbol-table.template.md`):

- Every symbol in every tree appears exactly once, with occurrence
  count and locations (the script's `symbol_inventory` gives both).
- Each definition is sourced, in this priority order, and labelled
  by source class:
  1. `document` — defined in the material; quote or pinpoint the
     defining sentence (section / page / equation vicinity).
  2. `inferred` — not defined verbatim but forced by usage in the
     document (e.g. appears only as a summation index over a stated
     range); state the inference and its basis.
  3. `external` — supplied from general knowledge; allowed only
     when labelled as external and never presented as the paper's
     definition.
  4. `undefined` — no definition found. Listed as undefined. A
     silent guess is a defect; an explicit "undefined in the
     document" is a result.
- Record unit and stated range/domain for each symbol when the
  document gives them; "not stated" when it does not.
- Notation conflicts across documents or sections (same glyph, two
  meanings; two glyphs, one quantity) get their own rows and a
  conflict note — do not merge them.

### Step 4 — Dimensional / unit consistency

Run `formula_check.py` with a unit table built from Step 3 (only
units the document states, or `external`-labelled standard units
where the document is silent and the check is still meaningful).
The script checks: both sides of an equation share one dimension;
added/subtracted terms share one dimension; exponents and
exp/log/trig arguments are dimensionless; summation bounds are
dimensionless integers. Every mismatch is reported with the node
path and both dimension vectors. A symbol with no unit yields
"dimension unknown", never a guessed unit.

### Step 5 — Derivation audit （推得顺）

For each derivation the document presents (or the task asks to
explain), produce a step table:

| Step | From → To | Operation applied | Justification (document / standard identity / assumption) | Follows? |
|---|---|---|---|---|

- One row per algebraic or logical move. "Simplify" is not an
  operation; name the actual move (substitute eq. (3), divide both
  sides by m, take log, drop the second-order term under assumption
  X).
- Assumptions, approximations, and boundary conditions are rows of
  their own, quoted or pinpointed from the document. If the
  document uses an approximation without stating it, mark the step
  `gap: unstated approximation` — a gap reported is worth more than
  a gap papered over.
- Cross-formula dependencies are explicit: "step 4 uses eq. (2)
  with n replaced by N" — so a reader can re-walk the chain.
- Verdict per derivation: `sound` / `sound under stated assumptions`
  / `gap at step k` / `does not follow at step k`, with the reason.

### Step 6 — Special cases, limits, and numeric verification （算得回）

- **Boundary behaviour**: evaluate the formula at the boundaries the
  document claims (zero, infinity, a stated limit, a degenerate
  case) and check the behaviour matches the claim. Divergence at a
  claimed boundary is a finding.
- **Numeric spot-checks**: wherever the document provides input
  values and a claimed result, recompute with the script and
  compare within a stated tolerance. Report computed value,
  claimed value, relative difference, and the intermediate values
  (the script's trace) so the recomputation is itself auditable.
- **Order-of-magnitude sanity**: when no worked example exists,
  substitute representative values from the document's own ranges
  and check the output magnitude is plausible against quantities
  the document reports. Label these as sanity checks, not
  verifications.
- A mismatch is reported as a mismatch with the numbers side by
  side. Candidate causes (sign, unit conversion, dropped factor,
  transcription error in Step 2) may be listed as hypotheses,
  clearly marked as such; the formula is never silently "fixed" to
  make the numbers agree.

### Step 7 — Plain-language statement

For each audited formula, one short paragraph: what quantity it
defines or relates, what each side means in words, under what
conditions the document claims it holds, and the audit verdict.
This is the part a non-specialist reader uses; it must not claim
more than Steps 2–6 established.

### Step 8 — Assemble the deliverable

`result.json` carries `case_id`, every `output_contract` field, and
per-field evidence locators and uncertainty. Artifacts under
`/app/output`: transcription table (formula ID → LaTeX → tree),
symbol table, derivation audit, verification report (script output
included verbatim or by reference to the saved report file). Status
vocabulary: `success` / `partial` / `insufficient_evidence` /
`cannot_determine`, each with a reason a human can act on.

## Audit checklist (run before delivering)

1. Every formula in the material inventoried, or its absence
   recorded? Locators present?
2. LaTeX ↔ tree cross-check clean? Ambiguous glyphs flagged with
   alternatives?
3. Every symbol in the table exactly once, definition labelled
   document / inferred / external / undefined? No silent guesses?
4. Dimensional check run; mismatches reported with paths and both
   vectors? Unknown units reported as unknown?
5. Derivation steps one move per row; assumptions and gaps marked;
   dependencies named?
6. Every document-claimed number recomputed or explicitly marked
   not recomputable (and why)? Intermediates recorded?
7. Boundary/limit behaviour checked against the document's claims?
8. Plain-language statements claim no more than the audit
   established?
9. `result.json` written early and final version honest about
   status and limits? No fabricated derivations anywhere?

## Failure handling

- **Illegible / truncated formula image**: transcribe the legible
  fragment, mark the gap, downgrade dependent conclusions to
  `partial`, name what a human would need (higher-resolution image,
  the publisher XML) to resolve it.
- **No formula representation in the material**: missing-formula
  branch — verify stated metrics/conditions only; report
  `partial` / `insufficient_evidence` for derivation or
  recomputation requests; never back-derive a formula from
  aggregates or fill unknowns with 0.
- **Notation conflicts across documents**: keep both usages as
  separate symbol-table rows with a conflict note; state which
  reading each audited formula uses and why.
- **Symbol defined nowhere**: `undefined` row; dimensional and
  numeric checks that depend on it report "unknown", and the
  affected conclusions are scoped accordingly.
- **Unit missing or non-standard**: dimension reported unknown for
  that symbol; if a standard unit is assumed for a sanity check,
  the assumption is labelled `external` and the check is labelled
  a sanity check, not a verification.
- **Numeric evaluation fails** (division by zero, sqrt of negative,
  missing value): report the failure with the node path — a formula
  that cannot be evaluated at the document's own values is itself
  a finding.
- **MathML outside the supported subset** (matrices, cases,
  annotated constructs): the script records a parse note and keeps
  the node visible; transcribe those constructs by hand into the
  tree format, or report them as transcribed-in-LaTeX-only with the
  limitation stated.

## Configuration

- `formula_check.py` (stdlib-only Python 3): parse JSON trees or
  MathML, inventory symbols, check dimensions, evaluate test
  points. No installation, no network.
- Tolerance for numeric comparison: relative, default `1e-6`,
  overridable per case (`"tolerance"` in the case JSON); always
  state the tolerance used in the report.
- Unit table: built per case from the document (Step 3); the
  script's built-in derived units cover SI basics (J, W, N, Pa, Hz,
  C, V, ohm and compounds like `kg/m^3`, `Pa*s`). Unknown units are
  reported, not guessed — extend the table in the case file, not by
  editing verdicts.
- Budgets: transcription and symbol work are the bulk of the cost;
  run the script early (right after Step 2) so structural problems
  surface before derivation auditing begins.

## Bundled resources

- `formula_check.py` — parser + dimensional checker + numeric
  verifier (JSON tree and MathML input).
- `symbol-table.template.md` — symbol table with source-class
  labelling.
- `audit-report.template.md` — per-formula audit report skeleton.
- `sample-consistent.json`, `sample-flawed.json`,
  `sample-formulas.xml`, `sample-units.json`, `sample-tests.json`,
  `sample-edge.json` — runnable samples (one consistent, one with a
  planted dimensional error and wrong claimed value, MathML
  samples, one missing-unit edge case).
- `self-test.md` — the samples with their real script outputs and
  audit excerpts.
