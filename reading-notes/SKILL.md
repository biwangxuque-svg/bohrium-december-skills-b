---
name: reading-annotation-knowledge
description: Turn scattered reading annotations (PDF highlights/underlines/margin notes, scanned handwritten marks, web clips, document comments) into durable, retrievable knowledge — every annotation keeps its document, page, coordinates or locator, type and color meaning; every note is atomic, typed (summary/claim/method/question/critique/connection), and anchored to a verbatim source passage that is machine-checked against the source text; links between notes, documents, methods and projects carry a named relation and a stated basis instead of keyword overlap; duplicate downloads and document versions are reconciled so annotations are not split across copies; and the result ships with a retrieval index, executed test searches, an operation log with file hashes, and a validator script so a reviewer can re-run and check every note back to its page. Use when reading products must survive leaving the original file and enter later research, writing, or handover.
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
  - `result.json` — `case_id` + every field the case's
    `output_contract` requires + `status`, `evidence`,
    `uncertainties`
  - `annotations.json` — the annotation inventory (schema below)
  - `notes.json` — the structured notes (schema below), the
    source of truth
  - `notes.md` — human-readable rendering of the notes,
    grouped by document and topic, anchors visible
  - `index.json` — retrieval index (topic / entity / document /
    tag / date → note ids) plus the executed test searches
  - `digest.md` — review digest: what was added or changed,
    open questions, contradictions surfaced, coverage gaps
  - `operation-log.json` — file inventory with hashes,
    extraction tool + version, skipped/failed items with
    reasons, conflicts and how they were handled, so the run
    can be reproduced and checked
- Write a provisional `result.json` early (case_id + contract
  fields + status), then improve. A partial result must name
  its limits. **Never fabricate annotations, quotes, page
  numbers, coordinates, or document content the material does
  not contain.** When the material gives paragraph IDs instead
  of pages, anchor to those; do not invent PDF page numbers
  for a package that has none.

## The contract

1. **Every annotation keeps its anchor.** An annotation record
   carries its document, page (or paragraph locator),
   position (coordinates / text range / quote), type, and
   color/label as found. An annotation that cannot be placed
   is recorded as unplaced with the reason — never silently
   attached to a neighboring paragraph or page.
2. **Every note is anchored and typed.** Each note has a type
   from the closed set below and at least one anchor
   `{doc_id, page/locator, quote}` with a short verbatim
   fragment. A note whose quote cannot be found in the source
   text is flagged by the validator and fixed or downgraded —
   never shipped as if verified.
3. **Notes are atomic.** One idea per note, stated so it can
   be understood months later without the source open — but
   the source link is always present. Compound notes are
   split; the split keeps a `derived_from` trace to the
   original annotation.
4. **Quotation, paraphrase, inference stay distinct.** Every
   note declares `origin`: `quotation` (verbatim, in quotes),
   `paraphrase` (faithful restatement), or `inference` (the
   reader's own conclusion). An inference is never worded as
   something the document says.
5. **Links carry a named relation and a basis.** A link is
   `{to, relation, basis}` — relation from the closed set,
   basis one line stating why (shared method, same claim
   tested, explicit citation…). Shared keywords alone are
   not a basis; over-connection is a defect, not a feature.
6. **Versions and duplicates are reconciled, not ignored.**
   The same document downloaded twice, or in two versions,
   gets one document record with a `versions` list; its
   annotations are merged by anchor fingerprint (quote +
   surrounding context) with conflicts recorded. Notes never
   silently split across copies.
7. **The result is retrievable and checkable.** `notes_check.py`
   validates anchors, atomicity, link integrity and
   contradiction candidates; at least three real searches are
   executed against `index.json` and reported with results,
   including what a search failed to find.

## Annotation types (closed set — never merge them)

- `highlight` — highlighted passage (record color)
- `underline` — underlined passage (record color/style)
- `margin_note` — typed margin/sticky note attached to a passage
- `handwriting` — handwritten mark or note (scan; record OCR
  text + confidence when OCR is used)
- `comment` — document comment thread entry (Word/web)
- `clip` — web clip / excerpt saved outside the source
- `bookmark` — bare location marker without text

Color is data: if the material or the reader's convention
assigns meanings to colors (e.g. yellow = key claim,
pink = doubt), record the mapping in `color_legend` and keep
each annotation's raw color. Never flatten colors into one
class, and never invent a legend the material does not state.

## Note types (closed set)

- `summary` — what a passage/section/document says, compressed
- `claim` — a result or assertion, with conditions and numbers
- `method` — a reusable procedure, protocol, or technique
- `question` — an open question raised while reading
- `critique` — a doubt, flaw, or limitation, with its ground
- `connection` — a stated relation to another note/document
  (also expressed as a link; the note explains it)
- `synthesis` — a cross-document takeaway; every constituent
  claim keeps its own anchor

## Link relations (closed set)

- `supports` — evidence/note supports another note's claim
- `contradicts` — two notes/claims disagree (keep both)
- `extends` — builds on or generalizes another note
- `uses_method` — note/document uses the method in another note
- `same_claim_as` — same assertion in another document/version
- `answers` — note answers a `question` note
- `derived_from` — note split/rewritten from an annotation or note
- `about` — note is about a document/entity (indexing link)

Direction: `supports`/`extends`/`uses_method` run from the
supporting/using note to its target; `answers` runs from the
answering note to the question. When direction is genuinely
ambiguous, record it in `uncertainties` instead of guessing.

## Procedure

### Step 1 — Inventory files, versions, and permissions

List every input file: path, type, size, SHA-256 hash,
readability/permission status. Group files that are the same
document (identical hash → duplicates; same title/DOI with
different hash → versions). Record the grouping basis in
`operation-log.json`. Encrypted, corrupt, or unreadable files
are logged as skipped with the failure mode — the run
continues on what is readable and says so in `status`.

### Step 2 — Extract annotations per carrier

- **PDF with annotation layer**: read annotations with an
  available PDF tool (e.g. PyMuPDF/pypdf if installed; check
  `environment/resources.yaml`). For each annotation record:
  page, rect/quad coordinates, type, color, the covered text
  (from the text layer under the rect), and any attached
  comment text. Two-column pages: order annotations by
  column then vertical position, and verify each covered-text
  extraction against the column it came from — serial reading
  across columns is the classic anchor-drift failure.
- **Scanned pages / handwriting**: OCR the page and the marks;
  record OCR confidence per annotation. Coordinates from OCR
  drift: re-anchor each mark to the nearest verified text
  passage by quote matching, and record the correction
  (`anchor_correction`) instead of trusting raw coordinates.
  Low-confidence OCR text is marked, never silently cleaned
  into certainty.
- **Web clips / HTML**: anchor to URL + heading/paragraph
  locator + quote; record capture date if given.
- **Word comments / existing note files**: keep thread
  structure and authorship as provided.
- **No annotation layer** (plain text, metadata-only library):
  annotations are whatever the material provides (highlight
  lists, margin-note exports, note files); if a document has
  none, record zero annotations for it explicitly.

Every annotation gets a stable id (`a001`, …) and keeps
`raw` fields (original color value, original coordinates)
alongside normalized ones.

### Step 3 — Verify anchors before writing notes

For each annotation, check that its quote actually occurs in
the document's text (normalized whitespace/case). Mismatches
are investigated: wrong page, column mix-up, OCR drift,
version difference. Fix the anchor with a recorded
correction, or mark the annotation `anchor_status:
"unverified"` with the reason. Notes are written only from
annotations whose anchors are verified or explicitly marked.

### Step 4 — Structure notes

For each annotation (or coherent annotation group), write
atomic notes:

- `note_id` (`n001`, …), `type`, `title` (the idea in one
  line), `body` (self-contained statement; claims keep
  numbers, units, conditions verbatim), `origin`
  (quotation/paraphrase/inference), `anchors` (≥1, each
  `{doc_id, page/locator, quote, annotation_id}`),
  `topics`, `entities`, `links` (Step 5), `status`
  (`active` / `superseded` / `open` for questions).
- One idea per note: if an annotation supports two claims,
  write two notes, each anchored to the same annotation.
- Questions raised while reading become `question` notes
  with `status: "open"` and are collected in the digest
  until an `answers` link closes them.
- Critiques state their ground (what in the text or method
  motivates the doubt); a bare "seems wrong" is not a note.

### Step 5 — Link with basis, control over-connection

Link notes to notes, documents, methods, entities only with
a named relation and a one-line basis grounded in the
material (explicit citation, same method applied, same claim
tested under stated conditions…). Keyword overlap alone
never creates a link. Contradictions become `contradicts`
links with both anchors kept; the notes record the
disagreement, they do not adjudicate it. Cross-version
identity of a claim uses `same_claim_as` with the version
pair named.

### Step 6 — Reconcile versions and duplicates

For documents with multiple copies/versions: merge annotation
sets by anchor fingerprint (normalized quote + neighboring
context). Annotations present in only one version are kept
and tagged with their version. Where versions differ in the
anchored text itself, record a `version_conflict` (both
quotes, both locators) instead of picking one silently.
Notes point at the merged document record; their anchors
name the version the quote was verified against.

### Step 7 — Build the retrieval index and test it

Build `index.json`: inverted maps topic → notes, entity →
notes, doc_id → notes, tag → notes, plus note-type and date
facets when dates exist. Then execute at least three real
searches a researcher would run (e.g. "all method notes about
X", "claims contradicting Y", "open questions from document
Z") and report each search with its hits and anchors. A
search that finds nothing is reported as such, with the
nearest matches named and the likely cause stated (term not
in index, note not yet written, synonym gap) — recall
failures are findings, not embarrassments. False positives
(hits that do not actually answer the search) are listed
with why they matched, and the index or note topics are
fixed when the cause is indexing rather than content.

### Step 8 — Validate, digest, deliver

1. Run `python3 notes_check.py notes.json --sources <dir>`
   (sources dir holds per-document extracted text as
   `<doc_id>.txt` when available, enabling quote checks).
   Resolve every error flag or explain it in `uncertainties`;
   attach the real checker output to `evidence`.
2. `digest.md`: counts by note type/document, new vs changed
   notes (when existing notes were inputs), open questions,
   contradiction pairs, version conflicts, coverage gaps
   (documents/sections with annotations but no notes, or
   notes but no verified anchor).
3. `notes.md`: readable rendering grouped by document then
   topic; each note shows type, body, and its anchor
   (doc, page/locator, quote) so a human can spot-check
   without opening the JSON.
4. `result.json`: `case_id`, all `output_contract` fields,
   `status` （成功/部分完成/无法判断/失败 with reason),
   `evidence` (checker output + anchor scheme + search log +
   operation log reference), `uncertainties` (unverified
   anchors, OCR limits, unresolved version conflicts,
   material gaps).

### Incremental update (when new annotations/notes arrive)

Existing note ids never change. New annotations go through
Steps 2–4 against the existing set: duplicates merge by
anchor fingerprint (recorded), genuinely new notes get fresh
ids, notes that conflict with existing ones gain
`contradicts` links (never overwrite). Superseded notes keep
their record with `status: "superseded"` and a pointer to
the replacement. Every change lands in `change_log[]` in
`notes.json` and in the digest, so the update is auditable.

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
     "anchor_status": "verified",
     "anchor_correction": "",
     "source_file": "paper-a.pdf", "version": "v2"}
  ]
}
```

`notes.json`:

```json
{
  "documents": [
    {"doc_id": "paper-a", "title": "…", "source_file": "paper-a.pdf",
     "sha256": "…", "versions": ["v1", "v2"], "aliases": []}
  ],
  "notes": [
    {"note_id": "n001", "type": "claim",
     "title": "Catalyst X raises yield under condition C",
     "body": "…self-contained statement with numbers…",
     "origin": "paraphrase",
     "anchors": [{"doc_id": "paper-a", "page": 3,
        "locator": "p.3, left column",
        "quote": "verbatim fragment", "annotation_id": "a001"}],
     "topics": ["catalysis"], "entities": ["catalyst X"],
     "links": [{"to": "n002", "relation": "contradicts",
        "basis": "same catalyst and condition, opposite yield direction"}],
     "status": "active"}
  ],
  "questions": [
    {"qid": "q001", "text": "…", "status": "open", "note_refs": ["n001"]}
  ],
  "change_log": []
}
```

Anchors: `page`/`locator` is whatever the material actually
provides — PDF page, JATS paragraph ID, heading path, table
number. Never convert one locator scheme into another (a
paragraph ID is not a page). `quote` is short and verbatim;
normalization (whitespace, line-break hyphenation) is applied
only by the checker, never by rewriting the quote.

## Failure handling

- Encrypted/corrupt/permission-denied file → log it, skip it,
  mark 部分完成， name the file and failure mode; never claim
  its annotations were processed.
- Scan without text layer → OCR path (Step 2); if OCR is
  unavailable or confidence is unusable, record annotations
  by page region with `anchor_status: "unverified"` and say
  quote verification was impossible.
- Annotation from an older document version → Step 6
  reconciliation; if the anchored passage no longer exists
  in the current version, keep the annotation tagged to its
  version and flag the note anchor accordingly.
- Duplicate downloads → one document record, merged
  annotations, duplicates listed in the operation log; file
  counts in the digest distinguish files from documents.
- Checker unavailable → run Step 8 checks manually and say
  so in `evidence`. Never claim a check that did not happen.
- Material with no annotations at all → deliver the inventory
  and an honest empty annotation set; notes may still be
  written from reading, anchored to passages, with
  `annotation_id` omitted and that stated.

## Configuration

Adaptable per run, recorded in `result.json`: note-type and
relation subsets the task requires, color legend source
(material-stated vs reader convention vs none), index facets,
test-search set, label language (match material).
Configuration may narrow scope but never relaxes anchoring
(Steps 2–4), the link-basis rule (Step 5), or version
reconciliation (Step 6).

## Bundled resources

- `notes_check.py` — stdlib-only validator + digest builder:
  `python3 notes_check.py notes.json [--sources DIR]
  [--out report.json] [--digest digest.md]`. Checks anchor
  presence and (with `--sources`) quote occurrence in source
  text, atomicity heuristics, link integrity against the
  closed relation set, duplicate anchors, question refs, and
  contradiction candidates (shared topic/entity with opposing
  polarity markers). Exit 0 = clean, 1 = issues found,
  2 = input unreadable.
- `templates/notes.template.json` — empty notes file in the
  schema above.
- `sample/` — constructed sample (labeled as such) with a
  source text, a note set containing planted defects, and
  the real checker outputs; see `self-test.md`.
