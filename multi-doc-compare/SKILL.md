---
name: multi-document-compare-integrate
description: Compare and integrate multiple research documents on the same question — extract each document separately first with every claim, method, result and condition anchored to its exact source_document_id and paragraph_id, align items onto one common-field definition (exact matches aligned, near-matches decided by recorded alignment decisions and never silently merged), test comparability of task, metric definition, units, material, pollutant/dataset and budget before any quantitative verdict, classify each field as consensus / conflict / complementary / single-source / silence, quantify conflicts (absolute and relative difference, ratio) with structured candidate explanations graded by evidence (direct / indirect / none), reconcile coverage cell by cell (reported / silent-not-reported / silent-unreadable), and deliver a provenance-preserving synthesis plus a cell-by-cell comparison table a reviewer can re-check. A driver script builds every artifact, fills the case output_contract into result.json, self-checks, and verifies. Use when several papers must be read together and the answer must show where they agree, where they conflict, where coverage is complementary, where one is silent, and why — without pooling unlike datasets, averaging incompatible numbers, or letting a majority vote stand in for truth.
---

# Multi-Document Comparison & Integration — 多文档比较与整合

## Runtime contract (read first)

- Inputs live under `/input/`: `case.json`, `task.md`,
  `comparison-workorder.json` (when present), and all supplied
  corpus documents (papers as PDF/XML/text, manifests). Read the
  actual files; never infer content from file names, folder
  labels, or a workorder summary. Each document keeps its own
  identity: title, DOI, authors and dates belong to the document
  they name and are never copied onto another document.
- Work under `/app/work/`. Deliver under `/app/output/` — the
  driver script writes all of these; do not hand-assemble them:
  - `result.json` — `case_id` + every field the case's
    `output_contract` requires + `status`, `evidence`,
    `uncertainties`
  - `comparison-matrix.md` / `alignment-table.csv` /
    `comparison-matrix.json` — the common-field comparison
    table (one row per aligned field, one column per document,
    every cell anchored, field relation shown)
  - `agreement-conflict-matrix.json` — pairwise verdicts with
    comparability test results, conflict quantification and
    candidate explanations
  - `statements.json` + `synthesis.md` — integrated statements
    (consensus / conflict / complementary / single-source /
    silence / noncomparable), each traceable to item IDs
  - `terminology-table.md` / `.json` — labels and metric
    definitions per document, 同名异义 flags, alignment
    decisions
  - `coverage-report.md` — doc × field cell reconciliation
    (reported / silent_not_reported / silent_unreadable),
    heading coverage, quarantined items
  - `silence-report.md`, `provenance-index.json`,
    `field-dictionary.json` (the dictionary actually used)
  - `extractions/<document_id>.json` — copies of the
    per-document extraction files the comparison was built
    from, so a reviewer can re-run the driver and reproduce
    the matrix
- **Never fabricate document contents, values, paragraph IDs,
  page numbers, or conditions the material does not contain.**
  A partial result must name its limits per document and per
  field. Save honest partial deliverables early (Step 1);
  improve incrementally within budget.

## The contract

1. **Per-document extraction first, comparison second.** Each
   document is extracted on its own terms before any
   cross-document judgement: its claims, methods, results and
   conditions, each anchored to that document. No value is
   "corrected", completed, or reworded using another document.
2. **Every cell is anchored.** Every extracted item carries
   `{source_document_id, paragraph_id, quote}` — the exact
   document ID and paragraph/section/table locator the material
   provides, plus a short verbatim fragment. An item without a
   resolvable anchor is quarantined by the driver and named;
   it never enters the matrix. Never convert one locator
   scheme into another (a paragraph ID is not a page number).
3. **Numbers never travel without their conditions.** A numeric
   item records value, unit, and its conditions (material,
   pollutant/dataset, task, metric definition, pH/temperature/
   dose/time, sample, budget, baseline — whatever the document
   states). Conditions the document does not state are recorded
   as `"not reported"` — never filled from another document or
   from field knowledge.
4. **Alignment is decided, never silent.** Two field labels
   align only when they denote the same quantity/question under
   the common-field definition. The driver flags alignment
   candidates （异名同义： identical metric definition under
   different labels; 同名近义： similar labels, different
   definitions). Every candidate needs a recorded decision in
   `alignments.json` — `merged` (with `canonical_field` +
   basis), `rejected` (with reason), or left undecided (status
   stays partial). Undecided candidates are never merged.
5. **Comparability is tested before synthesis.** Before any
   quantitative verdict, the driver tests the blocking keys
   `task`, `metric_definition`, `material`, `pollutant`,
   `dataset`, `budget`, and unit family. A mismatch — or a
   blocking key reported on one side and unreported on the
   other — makes the pair `noncomparable`: retained in the
   matrix with the blocking reason, excluded from quantitative
   verdicts, never pooled. Unlike datasets or dyes are never
   combined into one number. Secondary condition differences
   (pH, temperature, dose, duration, sample size, baseline,
   date, scope) make the pair
   `comparable_with_condition_difference`: comparison proceeds,
   but any difference is first read against the condition
   difference.
6. **Relations are classified, silence is silence.** Each pair
   gets one verdict — `agree` （一致）, `partial` （部分一致）,
   `complementary` （互补： same direction under disjoint
   scopes, or different sub-propositions — coverage that does
   not contradict), `conflict_explainable_by_conditions`,
   `conflict_open`, `noncomparable`. Each field gets a relation
   set (consensus / conflict / complementary / noncomparable /
   single_source / silence) and a consensus strength (strong /
   moderate / weak / contested) with its source count. A
   document that does not report a field is `silent` for it —
   never counted as agreement, disagreement, zero, or "no
   effect". `silent_unreadable` (material present but
   illegible) is marked distinctly from `silent_not_reported`.
7. **Conflicts are quantified and analysed, not voted away.**
   A numeric conflict reports absolute difference, relative
   difference and ratio, plus structured candidate explanations
   — each tied to a recorded difference (condition / sample /
   method / definition / date) and graded `direct` (a document
   itself states the mechanism, anchor cited), `indirect`, or
   `none`. A conflict is marked `explained` only through a
   disposition citing a resolvable evidence anchor (a mechanism
   note or an anchored item); the driver downgrades
   anchor-less "explained" claims. Otherwise the conflict stays
   open with both sides anchored. **Majority vote is never used
   as truth**: three documents saying 90% and one saying 50% is
   recorded as 3-vs-1 with conditions, not resolved to 90%.
8. **Synthesis preserves provenance.** Every integrated
   statement names the documents and item IDs it rests on
   (statement IDs S-01… in `statements.json`, carried into
   `synthesis.md`). A synthesis sentence that cannot be traced
   is rewritten or removed. Single-source statements are
   labelled single-source. No pooled/averaged figure appears
   unless every pooled item passed the comparability test as
   `comparable` and the pooling rule is stated; even then the
   per-document values stay visible beside it.

## Common-field schema (adapt per task, record adaptations)

Define the field set from the task/workorder before extracting
(Step 2). Default field groups for research-paper comparison:

- `research_question` / `task` — what question or task the
  document addresses
- `material_or_system` — material, compound, model, system
- `data_source` — dataset, corpus, sample, pollutant (with
  version/split/size when stated)
- `method` — method, protocol, instrument-as-used, settings
- `conditions` — experimental/operational conditions (pH,
  temperature, dose, duration, budget, baseline, controls)
- `metric` — evaluation metric with its exact definition
- `result` — main quantitative or qualitative findings
- `conclusion` — the document's stated conclusion and its
  direction/strength
- `limitations` — stated limitations, failure cases, scope

Each field has: a canonical `field` key, a one-line definition,
the value type (`numeric` / `categorical` / `claim`),
`required_condition_keys`, an optional per-field `tolerance`,
for claims a `proposition`, for categorical fields an optional
`oppositions` list (value pairs that count as conflicts). The
dictionary is written to `/app/work/field-dictionary.json` and
shipped with the output so the comparison can be re-run or
extended with new documents without redefining fields.

## Extraction item schema

One JSON per document (`extractions/<document_id>.json`):

```json
{
  "document_id": "doc-A",
  "title": "…",
  "headings": ["Introduction", "Results", "Appendix"],
  "heading_coverage": {
    "Introduction": {"status": "extracted", "items": ["A-01"]},
    "Appendix": {"status": "gap", "reason": "scan illegible"}
  },
  "extraction_gaps": ["Appendix supplementary table illegible (scan)"],
  "field_gaps": {"specific_surface_area": "unreadable: supplementary table"},
  "mechanism_notes": [
    {"note_id": "MN-B1", "about_key": "pH",
     "text": "Acidic pH reduces adsorption of the cationic dye…",
     "anchor": {"source_document_id": "doc-B", "paragraph_id": "p-004",
                "quote": "short verbatim fragment"}}
  ],
  "items": [
    {
      "item_id": "A-01",
      "field": "removal_efficiency",
      "label": "Removal efficiency",
      "kind": "numeric",
      "value": 92.0,
      "unit": "%",
      "direction": null,
      "claim_text": "92% of methylene blue removed in 60 min",
      "conditions": {
        "task": "photocatalytic dye removal",
        "material": "TiO2 P25",
        "pollutant": "methylene blue",
        "metric_definition": "absorbance at 664 nm, initial concentration basis",
        "pH": 7.0,
        "duration_min": 60,
        "budget": "not reported"
      },
      "anchor": {
        "source_document_id": "doc-A",
        "paragraph_id": "p-012",
        "quote": "short verbatim fragment"
      }
    }
  ]
}
```

Rules:

- `kind: "claim"` items carry `direction` (`supports` /
  `opposes` / `mixed` / `null`) relative to the field's stated
  proposition, plus `claim_text` in the document's own terms.
  Add `proposition_id` when a field splits into sub-questions
  (different proposition IDs → complementary, not conflict),
  and `condition_scope` (e.g. `{"cycles": [6, 10]}`) when a
  claim is explicitly scoped (disjoint scopes + same direction
  → complementary).
- Author-stated results and results attributed to prior work
  are separate items; attributed items get
  `"attribution": "cited"` and never count as this document's
  own evidence.
- Same field reported twice in one document (e.g. abstract vs
  table disagree) → two items; the driver flags the
  intra-document conflict with both anchors. Do not silently
  pick one.
- `mechanism_notes` record a document's own causal/mechanistic
  statements (about a condition key) with anchors; they are
  what lets a candidate explanation earn evidence grade
  `direct` and a disposition of `explained`.
- Every document heading must appear in `heading_coverage`
  with status `extracted` / `out_of_scope` / `gap`; unmapped
  headings block status `ok`.

## Procedure — numbered commands

Set `SKILL_DIR` to the directory containing this SKILL.md
(the platform installs it under `/skills/weekly-skill`).
Run every command exactly as written; do not improvise paths.

### Step 0 — Inventory the job

1. Read `/input/case.json`, `/input/task.md`, and
   `/input/comparison-workorder.json` if present.
2. List `/input/` and record: the comparison question, the
   document set (each with its `source_document_id`), the
   fields/dimensions to compare, any named target values, and
   the deliverable shapes the `output_contract` requires.
3. `mkdir -p /app/work/extractions /app/output`

### Step 1 — Write the provisional artifact set FIRST

Run:

```bash
python3 "$SKILL_DIR/compare_docs.py" --init --case /input/case.json --out /app/output
```

This writes a complete, honest provisional set (status
partial, every contract field present and listed unfilled).
Never skip this step: if anything later fails, a valid
partial deliverable already exists.

### Step 2 — Fix the field dictionary

1. If the workorder names fields, adopt them. Otherwise start
   from the default field groups above, adapted to the task.
2. Write `/app/work/field-dictionary.json`:
   `{"version": "1", "fields": {"<field>": {"definition": "…",
   "kind": "numeric|claim|categorical",
   "required_condition_keys": [...], "tolerance": 0.05,
   "proposition": "… (claims)", "oppositions": [[a, b]] (categorical)}}}`.
3. Record any adaptation (added/renamed fields) in the
   dictionary itself; do not redefine fields mid-extraction.

### Step 3 — Extract per document (independently)

For each document, in any order but always one at a time:

1. Read the document fully before extracting it.
2. Write `/app/work/extractions/<document_id>.json` per the
   schema above: items anchored, conditions as stated
   (`"not reported"` where unstated), `headings` +
   `heading_coverage` complete, `mechanism_notes` for the
   document's own mechanistic statements,
   `extraction_gaps` / `field_gaps` for unreadable material.
3. Resist cross-document vocabulary drift: if document B calls
   it "degradation rate" and document A calls it "removal
   efficiency", record B's own label and metric definition;
   Step 4 decides whether they are the same field.

### Step 4 — Decide alignments

1. Run the build once (Step 5 command) and read
   `alignment_candidates` in
   `/app/output/agreement-conflict-matrix.json`.
2. For every candidate, write a decision in
   `/app/work/extractions/alignments.json`:
   `{"decisions": [{"fields": ["f1", "f2"], "decision":
   "merged", "canonical_field": "f1", "basis": "identical
   metric_definition …"}, {"fields": ["f3", "f4"],
   "decision": "rejected", "basis": "BET vs method not
   stated …"}]}`. Merge only when definitions genuinely
   match; when in doubt, reject and say why.
3. Rebuild (Step 5). Repeat at most twice; candidates still
   undecided after that stay unmerged and status stays
   partial — that is an honest outcome, not a failure to hide.

### Step 5 — Build

Run:

```bash
python3 "$SKILL_DIR/compare_docs.py" /app/work/extractions \
    --case /input/case.json --out /app/output
```

(The driver auto-detects `field-dictionary.json`,
`alignments.json`, `dispositions.json` and `case.json` inside
the extractions directory when present; `--dictionary`,
`--alignments`, `--dispositions`, `--workorder`,
`--tolerance` override.) Read the stdout summary and the
`SELF_CHECK` line. Then read `/app/output/result.json`
`uncertainties` and fix what is fixable using the repair
table below — fix extractions/dictionary/decisions and
rebuild; never edit generated artifacts by hand.

### Step 6 — Conflict dispositions

For each conflict pair in `agreement-conflict-matrix.json`:

1. Check its `candidate_explanations` and evidence grades.
2. Write `/app/work/extractions/dispositions.json`:
   `{"dispositions": [{"pair": "A-01|B-01", "disposition":
   "explained", "evidence_anchor": {"note_id": "MN-B1"},
   "note": "…"}, {"pair": "A-01|C-01", "disposition":
   "unresolvable_from_materials", "note": "would need …"}]}`.
   Use `explained` only when the materials themselves settle
   it, citing a mechanism note or an anchored item; the
   driver downgrades anchor-less "explained" to candidate.
   Pairs without a disposition remain
   `candidate_explanations_listed`.
3. Rebuild (Step 5). Never resolve a conflict by counting
   documents, by recency alone, or by preferring the
   better-written paper.

### Step 7 — Refine the synthesis prose

1. Open `/app/output/synthesis.md`. The driver has generated
   every statement with its `[S-xx · items …]` provenance tag.
2. You may reword statement text for readability and add a
   short interpretive paragraph per section, but: keep every
   statement ID and item tag; keep numbers with unit +
   conditions; keep open conflicts open; keep single-source
   labels. If you add a claim, give it provenance (document +
   item IDs) or delete it.
3. Rebuild is NOT needed after prose edits — but run Step 8;
   `--verify` checks that every statement ID is still present
   in `synthesis.md`.

### Step 8 — Verify gate and finish

Run:

```bash
python3 "$SKILL_DIR/compare_docs.py" --verify --case /input/case.json --out /app/output
```

- `VERIFY: PASS` → done. Report the status from
  `result.json` (`ok` / `partial` + named reasons).
- `VERIFY: FAIL` → fix the named cause in the
  extractions/dictionary/decisions (never by editing outputs
  to match), rebuild (Step 5), re-verify. At most 3 repair
  rounds; if still failing, ship the honest partial set and
  name the failing checks in your final message.
- Status `ok` requires: self-check pass, no unfilled contract
  fields, no quarantined items, no undecided alignment
  candidates, no declared extraction/field gaps, all headings
  mapped, ≥2 documents. Open conflicts and honest silence do
  NOT block `ok` — they are findings, not defects.

## Repair table （自检修复对照）

| Signal | Fix |
|---|---|
| `quarantined: … missing anchor / no paragraph_id` | Re-extract that item with the locator the material actually provides (paragraph/section/table); if none exists, the item cannot enter the matrix — leave it quarantined and say so |
| `quarantined: anchor source_document_id != …` | The item was copied across documents; re-anchor it to its own document or delete it |
| `undecided alignment candidate` | Write the decision in `alignments.json` (Step 4); merge only on a definition match |
| `unfilled contract fields` | The field has no honest source in the comparison; check the alias map in `result.json` — if a canonical key genuinely covers it, rename via a dictionary/contract note; otherwise leave null + partial |
| `SELF_CHECK: FAIL …` | Read the named check in `result.json` `evidence.self_check`; fix inputs and rebuild |
| `VERIFY: FAIL … CSV cell … does not match` | An output was hand-edited or inputs changed after build; rebuild from extractions |
| `disposition … downgraded` | `explained` needs a resolvable `evidence_anchor` (mechanism `note_id` or anchored item); supply it or accept candidate |
| `heading not mapped` | Add the heading to that document's `heading_coverage` with an honest status |
| verdict looks wrong (definition misread) | Correct the extraction's `metric_definition`/conditions or the dictionary, then rebuild — never edit the matrix |

## Worked example (verbatim, uses this package's samples)

The package ships synthetic samples (`samples/doc-A.md` …
`doc-D.md` + extraction JSONs + `case.json`,
`field-dictionary.json`, `alignments.json`,
`dispositions.json`) — four short documents about TiO2 P25
photocatalytic dye removal with planted truths: a pH-explained
conflict, a true conflict under matching conditions, a
TOC-vs-absorbance口径 conflict （同名异义）, an 异名同义 merge
with unit conversion, a budget-blocked pair, complementary
reuse-cycle scopes, an intra-document band-gap inconsistency,
silence (reported and unreadable), and a BET-vs-unstated
near-match. Run:

```bash
cd "$SKILL_DIR"
python3 compare_docs.py --init --case samples/case.json --out sample-output/
python3 compare_docs.py samples/ --out sample-output/
python3 compare_docs.py --verify --case samples/case.json --out sample-output/
```

Real stdout of the build:

```
documents: 4 (doc-A, doc-B, doc-C, doc-D)
fields: 6
verdict counts: {"agree": 8, "conflict_open": 5, "noncomparable": 8, "conflict_explainable_by_conditions": 3, "complementary": 2}
intra-document conflicts: 1
alignment candidates: 2 (undecided: 0)
quarantined items: 0
status: partial
SELF_CHECK: PASS
outputs written to sample-output/
```

`status: partial` here is correct and honest: doc-D declares
an unreadable appendix (`field_gaps`), which blocks `ok`
while every mechanical check passes. `VERIFY: PASS`. Full
expected verdicts and negative tests are in `self-test.md`;
the generated artifacts are in `sample-output/` (synthetic
example output, not a formal case result).

## Failure handling

- **Incommensurable documents** (different tasks/materials
  throughout): deliver the matrix with `noncomparable`
  verdicts and a synthesis that explains *why* they cannot be
  quantitatively integrated; a forced common conclusion is a
  defect. Status partial with the reason named.
- **Missing sections / unreadable document**: extract what is
  readable, record `extraction_gaps` and `field_gaps` per
  document; affected cells read `silent_unreadable`, distinct
  from `silent_not_reported`.
- **Same paper, multiple versions** (preprint vs published):
  treat as separate documents, align versions explicitly, and
  report value changes between versions as findings — never
  merge versions into one column.
- **Off-topic document** in the set: keep its column, mark
  fields `silent`, and state in the synthesis that it does
  not address the comparison question; do not drop it
  silently.
- **Conflicting values within one document**: two items; the
  driver flags the intra-document conflict and the matrix
  shows both.
- **Malformed extraction file**: the driver quarantines the
  offending items (named in `coverage-report.md` and
  `uncertainties`) and builds from the rest; it never aborts
  with zero artifacts. Fix the extraction and rebuild when
  possible.
- **Script unavailable**: build the matrix by hand following
  the contract above and say so in `evidence`; never claim a
  script run that did not happen.

## Configuration

Recorded in `result.json` per run: field dictionary version
and source, numeric tolerance (default 5% relative, per-field
overrides in the dictionary), unit conversions applied,
blocking comparability keys, alignment merges, pooling rule
(never pooled across noncomparable pairs). Configuration may
narrow scope but never relaxes anchoring, the comparability
test, or the silence/majority rules.

## Script

`compare_docs.py` (Python 3, standard library only):

- `--init` writes the provisional artifact set (Step 1).
- Build mode takes a directory of per-document extraction
  JSONs (plus optional `case.json`, `field-dictionary.json`,
  `alignments.json`, `dispositions.json`,
  `comparison-workorder.json` in the same directory) and
  writes the full artifact set listed in the runtime
  contract, fills `output_contract` fields into `result.json`
  (exact → alias → substring match; fields without an honest
  source are left null, listed in `unfilled_contract_fields`,
  and force status partial), runs an embedded self-check
  (`SELF_CHECK: PASS/FAIL`), and exits 0 whenever artifacts
  were written. Any unexpected failure writes the provisional
  fallback set with the cause named; exit 2 only when the
  output directory is unwritable.
- `--verify` independently re-checks the delivered files:
  recomputes verdicts from the shipped extraction copies,
  compares counts, checks CSV cells against extraction values
  and anchors, and resolves statement provenance. Exit 0 =
  PASS, 1 = FAIL with each failure named.

The script never invents values: unreported conditions stay
`not reported` and block quantitative verdicts exactly as the
contract requires; conversions are recorded; reruns on the
same inputs are byte-identical.
