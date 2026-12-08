---
name: multi-document-compare-integrate
description: Compare and integrate multiple research documents on the same question — extract each document separately first with every claim, method, result and condition anchored to its exact source_document_id and paragraph_id, align items across documents onto one common-field definition (exact matches matched, near-matches flagged and never silently merged), test comparability of task, metric definition, units, material, pollutant/dataset and budget before any quantitative synthesis, build an agreement/conflict matrix that treats silence as neither agreement nor disagreement, analyse conflicts against candidate explanations (conditions, populations, methods, dates) and adjudicate only where the materials permit, and deliver a provenance-preserving synthesis plus a cell-by-cell comparison table a reviewer can re-check. Use when several papers must be read together and the answer must show where they agree, where they conflict, where one is silent, and why — without pooling unlike datasets, averaging incompatible numbers, or letting a majority vote stand in for truth.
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
- Work under `/app/work/`. Deliver under `/app/output/`:
  - `result.json` — `case_id` + every field the case's
    `output_contract` requires + `status`, `evidence`,
    `uncertainties`
  - `comparison-matrix.csv` and `comparison-matrix.md` — the
    common-field comparison table (one row per aligned field,
    one column per document, every cell anchored)
  - `agreement-conflict-matrix.json` — pairwise verdicts with
    comparability test results (output of `compare_docs.py`)
  - `synthesis.md` — the integrated report (agreement, conflict
    analysis, open questions), every integrated statement
    traceable to its documents
  - `provenance-index.json` — statement/field → documents,
    item IDs, anchors
  - `extractions/<document_id>.json` — the per-document
    extraction files the comparison was built from (so a
    reviewer can re-run `compare_docs.py` and reproduce the
    matrix)
- Write a provisional `result.json` early (case_id + contract
  fields + status + what is still missing), then improve it.
  **Never fabricate document contents, values, paragraph IDs,
  page numbers, or conditions the material does not contain.**
  A partial result must name its limits per document and per
  field. Save honest partial deliverables early; improve
  incrementally within budget.

## The contract

1. **Per-document extraction first, comparison second.** Each
   document is extracted on its own terms before any
   cross-document judgement: its claims, methods, results and
   conditions, each anchored to that document. No value is
   "corrected", completed, or reworded using another document.
2. **Every cell is anchored.** Every extracted item carries
   `{source_document_id, paragraph_id, quote}` — the exact
   document ID and paragraph/section/table locator the material
   provides, plus a short verbatim fragment. An item without an
   anchor does not enter the matrix. Never convert one locator
   scheme into another (a paragraph ID is not a page number).
3. **Numbers never travel without their conditions.** A numeric
   item records value, unit, and its conditions (material,
   pollutant/dataset, task, metric definition, pH/temperature/
   dose/time, sample, budget, baseline — whatever the document
   states). A number stripped of unit or conditions is a defect.
4. **Alignment is explicit; near-matches are flagged, not
   merged.** Two items align only when they denote the same
   question, quantity, or method under the common-field
   definition. Similar-but-not-identical fields (e.g.
   decolorization rate vs TOC-based removal efficiency;
   specific surface area by BET vs unspecified "surface area")
   are recorded as near-matches with the reason they were not
   merged.
5. **Comparability is tested before synthesis.** Before any
   quantitative comparison or pooling, test task, metric
   definition, units, material, pollutant/dataset, and budget.
   Items that fail are retained in the matrix as
   *noncomparable* with the blocking reason — never dropped,
   never pooled. Unlike datasets or dyes are never combined
   into one number.
6. **Silence is silence.** A document that does not report a
   field is recorded as `silent` for that field. Silence is
   never counted as agreement, disagreement, zero, or "no
   effect".
7. **Conflicts are analysed, not voted away.** A conflict gets
   candidate explanations drawn from the documents themselves
   (different conditions, populations, methods, dates,
   definitions). Adjudication ("document X is right") happens
   only where the materials themselves permit it (e.g. one
   document reports the other's condition and shows the effect
   reverses); otherwise the conflict is presented as open with
   both sides anchored. **Majority vote is never used as
   truth**: three documents saying 90% and one saying 50% is
   recorded as 3-vs-1 with conditions, not resolved to 90%.
8. **Synthesis preserves provenance.** Every integrated
   statement names the documents and item IDs it rests on.
   A synthesis sentence that cannot be traced is rewritten or
   removed. Single-source statements are labelled single-source.

## Common-field schema (adapt per task, record adaptations)

Define the field set from the task/workorder before extracting.
Default field groups for research-paper comparison:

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
the value type (`numeric` / `categorical` / `claim`), required
condition keys, and the extraction rule ("what counts as this
field; what does not"). The field dictionary is written to
`/app/work/field-dictionary.md` and shipped with the output so
the comparison can be re-run or extended with new documents
without redefining fields.

## Extraction item schema

One JSON per document (`extractions/<document_id>.json`):

```json
{
  "document_id": "doc-A",
  "title": "…",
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
- Conditions the document does not state are recorded as
  `"not reported"` — never filled from another document or
  from field knowledge.
- Author-stated results and results attributed to prior work
  are separate items; attributed items get
  `"attribution": "cited"` and never count as this document's
  own evidence.
- Same field reported twice in one document (e.g. abstract vs
  table disagree) → two items, and an intra-document
  inconsistency note; do not silently pick one.

## Procedure

### Step 1 — Inventory and fix the comparison job

From `task.md`, `case.json` and `comparison-workorder.json`
record: the comparison question, the document set (each with
its `source_document_id`), the fields/dimensions to compare,
any named target values or quantities, and the deliverable
shapes required. List each document's structural headings for
the later coverage check. If the workorder names fields,
adopt them; additions are recorded as additions.

### Step 2 — Extract per document (independently)

Read each document fully before extracting it. Extract items
per the schema, anchored. Resist cross-document vocabulary
drift: if document B calls it "degradation rate" and document
A calls it "removal efficiency", record B's own label and
metric definition; alignment (Step 3) decides whether they
are the same field. Mark unreadable/missing sections per
document (`extraction_gaps`) instead of guessing.

### Step 3 — Align onto common fields

- Exact alignment: same canonical field, same quantity/
  question/method under the field definition → aligned.
- Near-match: labels or definitions are close but not
  identical (different metric definition, different method
  behind the same name, subset/superset scope). Record in
  `near_matches[]` with both item IDs and the blocking
  difference. Near-matched items stay in separate rows,
  cross-referenced.
- Unaligned: an item that fits no common field stays as a
  document-specific row (it may still matter for synthesis
  as single-source evidence).

`compare_docs.py` proposes alignments mechanically (field
grouping + token-overlap near-match candidates); the agent
confirms or overrides each candidate and records the basis.

### Step 4 — Comparability test (before any numbers meet)

For every aligned field, test each pair of items on:
`task`, `metric_definition`, `unit` (convertible units are
converted with the conversion recorded; non-convertible →
noncomparable), `material`, `pollutant`/`dataset`, `budget`.
Outcomes:

- `comparable` — all blocking keys match (or are convertible).
- `comparable_with_condition_difference` — blocking keys
  match but secondary conditions differ (pH, temperature,
  dose, time, sample size, date). Quantitative comparison is
  allowed, but any difference is first read against the
  condition difference.
- `noncomparable` — a blocking key differs or is unreported
  where it matters. The pair is listed with the reason and
  excluded from quantitative verdicts. Unreported blocking
  keys make the pair `noncomparable` for pooling but still
  listable side by side.

### Step 5 — Agreement / conflict matrix

For each field × document-pair, one verdict:

- `agree` — comparable, and values within tolerance
  (numeric: relative tolerance, default 5%, recorded;
  categorical/claim: same value/direction).
- `partial` — same direction, materially different strength,
  or agreement on a subset of conditions.
- `conflict_explainable_by_conditions` — values differ beyond
  tolerance and a recorded condition difference plausibly
  accounts for it. "Plausibly" must cite the differing
  condition and, where available, a document's own evidence
  that the condition matters; otherwise downgrade to
  `conflict_open` with the condition difference listed as a
  candidate explanation.
- `conflict_open` — values/directions differ beyond tolerance
  under matching conditions, or no explanation in the
  materials. Both sides stay, anchored.
- `noncomparable` — from Step 4; no agree/conflict verdict.
- `silent` — one side does not report the field. Recorded in
  the silence report, never as a verdict on the field.

Run `python3 compare_docs.py extractions/ --out /app/output/`
to generate the matrix mechanically, then review every
`conflict_*` and `near_match` line against the anchors;
mechanical verdicts that misread a definition are corrected
in the extraction/field dictionary (and re-run), not edited
in the output.

### Step 6 — Conflict analysis

For each conflict, write a short analysis: the two (or more)
anchored positions; candidate explanations, each tied to a
recorded difference (conditions, population/sample, method,
metric definition, date/version, baseline); what the
materials themselves say about the explanation (direct
evidence / indirect / none); and the disposition —
`explained` (materials settle it, cite where),
`candidate_explanations_listed` (open), or
`unresolvable_from_materials` (state what additional
information would resolve it). Never resolve by counting
documents, by recency alone, or by preferring the
better-written paper.

### Step 7 — Integrated synthesis

Write `synthesis.md` in this order:

1. **Scope** — question, documents, fields, comparability
   summary (how many field-pairs were comparable /
   noncomparable / silent).
2. **Where the documents agree** — per field, the agreed
   statement with its conditions and the documents/items
   behind it.
3. **Where they conflict** — per conflict, the Step 6
   analysis in brief; open conflicts stay open.
4. **Where only one speaks** — single-source findings,
   labelled as such, with the silence of the others noted.
5. **What cannot be concluded** — fields blocked by
   noncomparability or missing conditions; what would be
   needed to conclude.
6. **Comparison table** — pointer to `comparison-matrix.md`
   (and reproduce the key rows inline when the output
   contract asks for the table in the report).

Every paragraph carries its provenance (document IDs + item
IDs or anchors). Numbers appear only with unit + conditions.
No pooled/averaged figure appears unless every pooled item
passed Step 4 as `comparable` and the pooling rule is stated;
even then the per-document values stay visible beside it.

### Step 8 — QA and finish

- Re-run `compare_docs.py`; confirm outputs are stable.
- Cell audit: sample cells from the matrix and re-check each
  against its anchor quote (value, unit, conditions all
  present and from the named document).
- Silence audit: every `silent` cell checked — the document
  truly does not report the field (search its headings/full
  text once more), not merely "not extracted".
- Coverage: every document heading's substance is either
  extracted, aligned as document-specific, or listed as
  deliberately out of scope with reason.
- `result.json`: `case_id`, all `output_contract` fields,
  `status` （成功 / 部分完成 / 无法判断 / 失败 + reason),
  `evidence` (anchor scheme, script run record, audit
  results), `uncertainties` (near-matches left unmerged,
  open conflicts, extraction gaps), `change_log` if this run
  extends a previous comparison.

## Failure handling

- **Incommensurable documents** (different tasks/materials
  throughout): deliver the matrix with `noncomparable`
  verdicts and a synthesis that explains *why* they cannot
  be quantitatively integrated; a forced common conclusion
  is a defect. Status 部分完成 with the reason named.
- **Missing sections / unreadable document**: extract what
  is readable, record `extraction_gaps` per document, mark
  affected fields `silent (unreadable)` distinctly from
  `silent (not reported)`.
- **Same paper, multiple versions** (preprint vs published):
  treat as separate documents, align versions explicitly,
  and report value changes between versions as findings —
  never merge versions into one column.
- **Off-topic document** in the set: keep its column, mark
  fields `silent`, and state in the synthesis that it does
  not address the comparison question; do not drop it
  silently.
- **Conflicting values within one document**: two items +
  intra-document inconsistency note (Step 2); the matrix
  shows both.
- **Script unavailable**: build the matrix by hand following
  Steps 3–5 and say so in `evidence`; never claim a script
  run that did not happen.

## Configuration

Recorded in `result.json` per run: field dictionary version,
numeric tolerance (default 5% relative), unit conversions
applied, blocking comparability keys, whether pooling was
permitted and under what rule, output set. Configuration may
narrow scope but never relaxes anchoring (Step 2), the
comparability test (Step 4), or the silence/majority rules
(Steps 5–7).

## Script

`compare_docs.py` (Python 3, standard library only) takes a
directory of per-document extraction JSONs and builds:

- `alignment-table.csv` — field × document cells with values,
  units, conditions summary, anchors; near-match candidates
  flagged.
- `agreement-conflict-matrix.json` — pairwise verdicts with
  comparability outcomes and numeric tolerance checks.
- `silence-report.md` — per field, which documents are
  silent (not reported / unreadable).
- `provenance-index.json` — field → items → anchors.
- `comparison-matrix.md` — readable table for the report.

Usage:

```bash
python3 compare_docs.py extractions/ --out /app/output/ \
    [--tolerance 0.05]
```

Exit code 0 = matrix built (verdicts may include conflicts);
exit code 2 = input problem (missing anchors, malformed
JSON) with the offending item named. The script never
invents values: unreported conditions stay `not reported`
and block pooling exactly as Step 4 requires.
