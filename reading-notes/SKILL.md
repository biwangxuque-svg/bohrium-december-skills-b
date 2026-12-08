---
name: reading-annotation-knowledge
description: Turn scattered reading annotations (PDF highlights/underlines/margin notes, scanned handwritten marks, web clips, document comments) and messy document libraries (duplicate downloads, aliases, versions, administrative version notes, incomplete metadata) into durable, retrievable knowledge. A stdlib driver script inventories and hashes every file, reconciles duplicates/versions/aliases, writes a contract-complete provisional result set before any content work, validates every note's verbatim anchor against the source text, enforces atomic typed notes with concept/method cards, confidence and verification status, graded questions with lookup paths, coverage reconciliation (every annotation accounted for), basis-gated links, an executed retrieval test, case-question answers with citations, and same-input gain evidence against a naive baseline. Use when reading products or a document library must survive leaving the original files and enter later research, writing, or handover.
---

# Reading Annotation & Knowledge Consolidation — 阅读批注与知识沉淀

## Runtime contract (read first)

- Inputs live under `/input/` (`case.json`, `task.md`, plus the
  material files they reference — PDFs, scans, web clips,
  documents, existing note files, library metadata). Read the
  actual files; never infer content, page numbers, or
  annotation positions from file names or labels. PDF cases
  arrive as real PDFs without a pre-extracted answer layer:
  extract annotations and text from the file itself.
- Work under `/app/work/`. Deliver under `/app/output/`:
  `result.json` (case_id + every `output_contract` field +
  status/evidence/uncertainties), `annotations.json`,
  `notes.json`, `notes.md`, `index.json`, `digest.md`,
  `operation-log.json`, `case-questions.json`.
- The driver `notes_build.py` writes the provisional artifact
  set and all mechanical artifacts. You supply judgment:
  annotation extraction, note writing, link bases, case
  answers. **Never fabricate annotations, quotes, page
  numbers, coordinates, or document content the material does
  not contain.** When the material gives paragraph IDs instead
  of pages, anchor to those; do not invent PDF page numbers
  for a package that has none.

## Procedure — run these steps in order

### Step 0 — Resolve paths

```bash
SKILL_DIR=/skills/weekly-skill
[ -f "$SKILL_DIR/notes_build.py" ] || SKILL_DIR=$(dirname "$(find /skills -name notes_build.py 2>/dev/null | head -1)")
WORK=/app/work; OUT=/app/output; mkdir -p "$WORK" "$OUT" "$WORK/sources"
```

### Step 1 — Write the provisional set FIRST

```bash
python3 "$SKILL_DIR/notes_build.py" init --case /input/case.json --out-dir "$OUT" --work "$WORK"
```

This writes all eight artifacts with every contract field
present (unfilled ones named). From here on `/app/output` is
never empty, whatever happens later.

### Step 2 — Inventory the library

```bash
python3 "$SKILL_DIR/notes_build.py" inventory --input-dir /input --work "$WORK"
```

Read `work/inventory.json`. It hashes every file, detects
exact duplicates, version groups and alias candidates, parses
metadata sidecars and administrative version notes, and seeds
document records into `work/notes.json`. Confirm or correct
its proposals in `documents[]`: declare `aliases` /
`version_group` for same-title documents, keep
`metadata_missing` honest, keep `version_notes` attached.
Encrypted/corrupt/unreadable files are already logged as
failures; never claim their annotations were processed.

### Step 3 — Extract annotations per carrier

Write `work/annotations.json` (schema below). Per carrier:

- **PDF with annotation layer**: read annotations with an
  available PDF tool (e.g. PyMuPDF/pypdf if installed; check
  `environment/resources.yaml`). Record page, rect/quad
  coordinates, type, color, covered text from the text layer
  under the rect, and attached comment text. Two-column
  pages: order by column then vertical position, and verify
  each covered-text extraction against its own column —
  serial reading across columns is the classic anchor drift.
- **Scanned pages / handwriting**: OCR page and marks;
  record OCR confidence per annotation. Re-anchor each mark
  to the nearest verified text passage by quote matching and
  record the correction (`anchor_correction`); never trust
  raw OCR coordinates. Low-confidence OCR text stays marked.
- **Web clips / HTML**: anchor to URL + heading/paragraph
  locator + quote; record capture date if given.
- **Word comments / existing note files**: keep thread
  structure and authorship as provided.
- **No annotation layer**: annotations are whatever the
  material provides; a document with none gets an explicit
  zero, not silence.

Also write each document's extracted text to
`work/sources/<doc_id>.txt` when a text layer exists — the
build step machine-checks every anchor quote against it.
Every annotation gets a stable id (`a001`, …), keeps its
raw color/coordinates, and records `color_legend` only when
the material or reader convention states one. An annotation
that cannot be placed is `anchor_status: "unverified"` with
the reason — never attached to a neighboring paragraph.

### Step 4 — Structure notes, cards, tags, questions

Edit `work/notes.json` (start from
`templates/notes.template.json`). Rules the build enforces:

1. **Atomic, typed, anchored.** One idea per note; `type`
   from {summary, claim, method, question, critique,
   connection, synthesis}; ≥1 anchor `{doc_id, page/locator,
   quote, annotation_id}` with a short verbatim fragment.
   Claims keep numbers, units and conditions verbatim.
2. **Origin stays distinct.** `origin` ∈ {quotation,
   paraphrase, inference}. Inference notes must declare
   `confidence` (high/medium/low) and are never worded as
   what the document says. Set `verification_status`
   (verified/unverified/disputed); unverified inferences are
   the to-verify doubts and surface in the digest.
3. **Cards are structured.** Method notes MUST carry a
   method card `{steps, applicability, limitations}`.
   Concept notes carry a concept card `{definition,
   source_anchor (quote matching a note anchor),
   related_concepts, applications}`.
4. **Tags are controlled.** Every tag must exist in
   `tag_registry` with a definition. Topics/entities stay
   free-form; tags are the retrieval vocabulary.
5. **Questions are graded.** Each reader question declares
   `grade` ∈ {self_answerable, needs_lookup, open};
   `needs_lookup` requires a concrete `lookup_path`;
   answered questions cite `answer_note_refs`.
6. **Coverage is explicit.** Every annotation must be
   referenced by a note anchor or listed in
   `annotation_skips` with a reason. Documents or sections
   without notes get `document_skips` / `section_skips`
   entries with reasons. Silence is a defect.
7. **Synthesis needs ≥2 documents** of anchors; each
   constituent claim keeps its own anchor.

### Step 5 — Link with basis; reconcile versions

Links are `{to, relation, basis}`; relation ∈ {supports,
contradicts, extends, uses_method, same_claim_as, answers,
derived_from, about}. Basis is one line grounded in the
material (explicit citation, same method applied, same claim
tested under stated conditions). **Keyword overlap alone
never creates a link** — the build computes how many pairs
keyword linking would have created and reports the
over-connection avoided. Contradictions keep both notes and
gain `contradicts` links; notes record disagreement, they
do not adjudicate it. For duplicate/version documents, merge
annotation sets by anchor fingerprint (normalized quote +
context); where versions differ in the anchored text, record
a `version_conflict` with both quotes instead of picking one.

### Step 6 — Answer the case questions

Edit `work/case-questions.json`: every case question gets
`status` answered (answer + `citations` resolving to notes),
partial (what is answerable + reason for the rest), or
unanswerable (reason). No question may remain `unanswered`.

### Step 7 — Build

```bash
python3 "$SKILL_DIR/notes_build.py" build --work "$WORK" --out-dir "$OUT" --case /input/case.json --sources "$WORK/sources"
```

Build validates everything above, reconciles coverage,
builds `index.json` (topic/entity/document/tag/type/date
facets), executes probe + case-question searches (hits with
anchors; misses with cause and nearest vocabulary terms;
corpus-generic-only matches flagged as false-positive
suspects), computes same-input gain evidence, fills every
`output_contract` field from the computed artifacts (fields
without an honest source are listed in
`unfilled_contract_fields`, never fabricated), renders
`notes.md`/`digest.md`, and hashes outputs into
`operation-log.json`. Build always writes the full set;
errors downgrade status to 部分完成， they do not erase work.

### Step 8 — Verify gate (mandatory)

```bash
python3 "$SKILL_DIR/notes_build.py" verify --out-dir "$OUT" --case /input/case.json --sources "$WORK/sources"
```

Verify independently recomputes contract completeness,
counts, coverage, index consistency and output hashes. On
`SELF_CHECK: FAIL`, fix the named items using the repair
table, rebuild, re-verify. At most two fix loops; after
that, ship the partial set with the failures named in
`uncertainties` — never claim a check that did not pass.
`python3 "$SKILL_DIR/notes_build.py" repair --work "$WORK"`
applies only safe mechanical repairs (drop dangling links,
merge exact-duplicate notes) with `change_log` records;
semantic fixes are yours.

| Verify failure | Fix |
|---|---|
| `quote_not_found` | re-read the source passage; correct the quote/locator or mark the note unverified with reason |
| `uncovered_annotation` | write the missing note, or add an `annotation_skips` entry with a real reason |
| `alias_unreconciled` | merge the documents or declare `aliases`/`version_group` both ways |
| `method_without_card` / `*_card_incomplete` | fill the card fields from the anchored passage |
| `question_ungraded` / `question_no_lookup_path` | grade the question; state where it can be verified |
| `case_question_unresolved` | answer it, or mark partial/unanswerable with a reason |
| `unknown_tag` | define the tag in `tag_registry` or retag the note |
| `dangling_link` | point the link at a real note/document, or run `repair` |
| contract field unfilled | check whether an artifact honestly sources it; if none exists, leave it unfilled and named |

### Step 9 — Deliver

Confirm `result.json` status is honest: 成功 only when
verify passes with no errors and no unfilled fields;
部分完成 names its limits; 无法判断 when material is
missing. Report counts, coverage, open questions and
contradictions from the digest — not from memory.

### Incremental update (new annotations/notes arrive)

Existing note ids never change. Run Steps 2–8 against the
existing work files: duplicates merge by anchor fingerprint
(recorded), new notes get fresh ids, conflicts gain
`contradicts` links (never overwrite), superseded notes keep
their record with `status: "superseded"` and a pointer to
the replacement. Every change lands in `change_log[]`.

## Worked example (constructed sample, run verbatim)

```bash
SKILL_DIR=/skills/weekly-skill; WORK=/app/work; OUT=/app/output
python3 "$SKILL_DIR/notes_build.py" init --case "$SKILL_DIR/sample/case-clean.json" --out-dir "$OUT" --work "$WORK"
python3 "$SKILL_DIR/notes_build.py" inventory --input-dir "$SKILL_DIR/sample/input" --work "$WORK"
cp "$SKILL_DIR/sample/notes-clean.json" "$WORK/notes.json"
cp "$SKILL_DIR/sample/annotations.json" "$SKILL_DIR/sample/case-questions.json" "$WORK/"
python3 "$SKILL_DIR/notes_build.py" build --work "$WORK" --out-dir "$OUT" --case "$SKILL_DIR/sample/case-clean.json" --sources "$SKILL_DIR/sample/sources"
python3 "$SKILL_DIR/notes_build.py" verify --out-dir "$OUT" --case "$SKILL_DIR/sample/case-clean.json" --sources "$SKILL_DIR/sample/sources"
# BUILD status=成功 errors=0 warnings=0 unfilled=0 notes=10 coverage=1.0
# SELF_CHECK: PASS notes=10 warnings=0 coverage=1.0
```

The defect sample (`sample/notes.json` + `sample/case.json`)
builds to 部分完成 with 13 named errors and
`mystery_field` honestly unfilled; see `self-test.md`.

## Schemas

`annotations.json`:

```json
{
  "color_legend": {"#FFFF00": "key claim (reader's convention)"},
  "annotations": [
    {"annotation_id": "a001", "doc_id": "paper-a",
     "kind": "highlight", "color": "#FFFF00",
     "page": 3, "locator": "p.3, left column",
     "quote": "verbatim covered text",
     "comment": "reader's margin text, if any",
     "anchor_status": "verified", "anchor_correction": "",
     "source_file": "paper-a.pdf", "version": "v2"}
  ]
}
```

Annotation kinds (closed set — never merge them): `highlight`,
`underline`, `margin_note`, `handwriting`, `comment`, `clip`,
`bookmark`. Color is data: keep raw colors; never flatten
them into one class or invent a legend.

`notes.json` (see `templates/notes.template.json` for the
full annotated form): `documents[]` (doc_id, title,
source_file, sha256, versions, aliases, metadata,
metadata_missing, version_notes), `notes[]` (note_id, type,
title, body, origin, confidence, verification_status,
anchors, topics, entities, tags, card_kind + card, links,
status), `questions[]` (qid, text, status, grade,
lookup_path, note_refs, answer_note_refs), `tag_registry`,
`section_skips`, `annotation_skips`, `document_skips`,
`change_log`. Anchors use whatever locator the material
provides — PDF page, JATS paragraph ID, heading path, table
number; never convert one scheme into another. Quotes are
short and verbatim; normalization happens only inside the
checker, never by rewriting the quote.

`case-questions.json`: `{"questions": [{qid, text, status:
answered|partial|unanswerable, answer, citations, reason}]}`.

## Failure handling

- Encrypted/corrupt/permission-denied file → inventory logs
  it as a failure with recovery note; build continues on
  readable material and status says 部分完成.
- Scan without text layer → OCR path (Step 3); if OCR is
  unavailable or unusable, record annotations by page region
  with `anchor_status: "unverified"` and state that quote
  verification was impossible (build reports quote checks
  as skipped, never as passed).
- Annotation from an older document version → Step 5
  reconciliation; if the passage no longer exists in the
  current version, keep the annotation tagged to its
  version and flag the note anchor.
- Duplicate downloads / aliases → one document record,
  merged annotations, duplicates and alias candidates listed
  in `operation-log.json`; file counts distinguish files
  from documents.
- Malformed work files → build still writes the full
  artifact set with the failure named; fix the named file
  and rebuild. Zero artifacts is never an outcome.
- Material with no annotations at all → deliver the
  inventory and an honest empty annotation set; notes may
  still be written from reading, anchored to passages, with
  `annotation_id` omitted and that stated.

## Configuration

Adaptable per run, recorded in `result.json`: note-type and
relation subsets the task requires, color legend source
(material-stated vs reader convention vs none), index
facets, probe search set, label language (match material).
Configuration may narrow scope but never relaxes anchoring
(Steps 3–4), the link-basis rule (Step 5), coverage
reconciliation (Step 4.6), or the verify gate (Step 8).

## Bundled resources

- `notes_build.py` — stdlib-only driver (init / inventory /
  build / verify / repair), deterministic.
- `notes_check.py` — standalone v1 validator kept for
  independent re-checking of a notes file:
  `python3 notes_check.py notes.json [--sources DIR]
  [--annotations annotations.json] [--out report.json]
  [--digest digest.md]`. Exit 0 = clean, 1 = issues,
  2 = input unreadable.
- `templates/notes.template.json`,
  `templates/case-questions.template.json` — v2 schemas.
- `sample/` — constructed sample (labeled as such): a mini
  library (`sample/input/` with duplicate, version, alias
  sidecars, version notes), defect and clean note sets,
  case files, real build outputs (`sample/out-defect/`,
  `sample/out-clean/`), and `sample/selftest_v2.py`
  (28-assertion truth test); see `self-test.md`.
