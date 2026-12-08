---
name: reading-annotation-knowledge
description: Turn scattered reading annotations (PDF highlights/underlines/margin notes, scanned handwritten marks, web clips, document comments) and messy document libraries (duplicate downloads, aliases, versions, administrative version notes, incomplete metadata) into durable, retrievable knowledge. One command mechanically mines the material — a stdlib PDF parser extracts the annotation layer and text runs with covered-text quotes, DOCX comments, HTML marks, JSON/CSV annotation exports and text structure — re-anchors drifted quotes by token-overlap matching, merges annotations across versions by fingerprint, drafts atomic verbatim-anchored notes, concept/method cards, graded questions, basis-gated links, section-level coverage reconciliation and case-question answer drafts, then builds and independently verifies the full artifact set. Use when reading products or a document library must survive leaving the original files and enter later research, writing, or handover.
---

# Reading Annotation & Knowledge Consolidation — 阅读批注与知识沉淀

## Main path — three steps (run in order)

**Step 1 — one command mines, drafts, builds and verifies everything:**

```bash
python3 /skills/weekly-skill/notes_build.py run-case --input-dir /input --work /app/work --out-dir /app/output --case /input/case.json
```

If that path does not exist, run this single self-contained line instead:

```bash
python3 "$(find /skills -name notes_build.py 2>/dev/null | head -1)" run-case --input-dir /input --work /app/work --out-dir /app/output --case /input/case.json
```

`run-case` writes the complete artifact set under `/app/output`
(`result.json` with every `output_contract` field, `annotations.json`,
`notes.json`, `notes.md`, `index.json`, `digest.md`,
`operation-log.json`, `case-questions.json`, `structure.json`) and a
review checklist at `/app/work/review_checklist.md`. Drafted notes
carry verbatim anchored quotes and already pass build checks; the
output is deliverable as-is.

**Step 2 — refine from the checklist.** Read
`/app/work/review_checklist.md`. It names every item needing your
judgment with the exact file to edit:

- `MISSING` — scanned annotations needing OCR, unverified quotes,
  weak case answers. Fix them or accept the recorded skip/reason.
- `CONFIRM` — drafted case answers, synthesis interpretations,
  concept cards, anchor corrections, alias declarations. Verify
  each against the material; rewrite synthesis bodies and case
  answers in your own words and remove their `"draft": true` flags.
- Edit only work files: `/app/work/notes.json`,
  `/app/work/annotations.json`, `/app/work/case-questions.json`.
  Never invent annotations, quotes, page numbers or coordinates
  the material does not contain. Every note you add or change
  keeps ≥1 anchor `{doc_id, page/locator, quote}` with a short
  verbatim fragment; inference notes declare `confidence` and
  `verification_status`.

**Step 3 — rebuild and verify:**

```bash
python3 /skills/weekly-skill/notes_build.py build --work /app/work --out-dir /app/output --case /input/case.json --sources /app/work/sources
python3 /skills/weekly-skill/notes_build.py verify --out-dir /app/output --case /input/case.json --sources /app/work/sources
```

On `SELF_CHECK: FAIL`, fix the named items with the repair table
below, rebuild, re-verify (at most two loops; then ship the partial
set with failures named — never claim a check that did not pass).
`python3 /skills/weekly-skill/notes_build.py repair --work /app/work`
applies only safe mechanical repairs (drop dangling links, merge
exact-duplicate notes) with `change_log` records.

## What run-case does mechanically

1. **Inventory** — hashes every input file; detects exact
   duplicates, version groups, alias candidates; parses metadata
   sidecars and administrative version notes (including `alias:`
   lines); logs unreadable files as failures.
2. **Extract** — mines each document by carrier:
   - **PDF** (stdlib parser, no external tools): annotation layer
     (Highlight/Underline/Text/FreeText/Ink/Square/… with page,
     rect/quadpoints, color, contents) plus content-stream text
     runs with positions; covered text is mapped from the text
     layer under each annotation rect (margin marks anchor to the
     nearest line by vertical overlap); two-column pages are
     ordered column-major; object streams supported; encrypted
     or undecodable files recorded as failures.
   - **DOCX** comments with their covered text ranges; **HTML**
     headings + `<mark>` highlights; **JSON/CSV** annotation
     exports; **TXT/MD** heading structure + `==highlight==` marks.
   - Writes `/app/work/sources/<doc>.txt` so every anchor quote
     is machine-verified at build time — quote checking never
     depends on manual transcription.
   - **Anchor correction**: a quote not found verbatim is
     re-anchored by token-overlap matching against source
     sentences (score ≥ 0.60, original kept in
     `anchor_correction`); below threshold it stays `unverified`
     with the reason — never attached to a neighboring paragraph.
   - **Cross-version merge**: annotations with the same quote
     fingerprint across versions merge into one record with
     per-version locators; near-duplicate sentences whose numbers
     changed across versions become `version_conflicts`.
3. **Draft** — key sentences (numeric/polarity/conclusion/
   definition/method/limitation/question cues) become atomic
   quotation notes with verbatim anchors; definition sentences
   become concept cards (term incl. acronym expansion, definition,
   related concepts, applications); method sentence clusters
   become method cards (steps, applicability and limitations from
   condition/limitation cues or an honest "not stated");
   annotations become notes by construction (coverage), reader
   doubts become graded questions with lookup paths; links are
   drafted only with a stated basis (polarity pairs →
   `contradicts`/`supports`, cross-document quote overlap →
   `same_claim_as`, method-term mentions → `uses_method`); every
   section gets notes or a named `section_skip`; case questions
   get answer drafts composed from executed search hits with
   citations (weak hits → `partial`, none → `unanswerable`, both
   with reasons). Agent-authored content is never overwritten —
   drafts merge by anchor fingerprint.
4. **Build** — validates anchors/cards/tags/question grades,
   reconciles annotation + section coverage, builds the
   topic/entity/document/tag/type/date index, executes
   case-question, concept-lookup and entity-lookup searches
   (hits carry anchors; misses record cause + nearest vocabulary;
   corpus-generic-only matches flagged as false-positive
   suspects), computes same-input gain evidence, and fills every
   `output_contract` field in two levels (exact/alias, then
   token-overlap incl. CJK bigrams). Fields without an honest
   source stay `null`, are named in `unfilled_contract_fields`,
   and downgrade status — never fabricated.
5. **Verify** — independently recomputes contract completeness,
   counts, coverage, index consistency and output hashes from the
   delivered artifacts.

## Rules the build enforces (for your Step-2 edits)

1. **Atomic, typed, anchored.** One idea per note; `type` from
   {summary, claim, method, question, critique, connection,
   synthesis}; ≥1 anchor with a short verbatim fragment. Claims
   keep numbers, units and conditions verbatim. No unanchored
   generalizations: every assertion carries a quote or is marked
   inference.
2. **Origin stays distinct.** `origin` ∈ {quotation, paraphrase,
   inference}. Inference notes declare `confidence`
   (high/medium/low) and are never worded as what the document
   says. `verification_status` ∈ {verified, unverified, disputed}.
3. **Cards are structured.** Method notes carry a method card
   {steps, applicability, limitations}; concept notes carry a
   concept card {term, definition, source_anchor matching a note
   anchor, related_concepts, applications}.
4. **Tags are controlled.** Every tag exists in `tag_registry`
   with a definition. Topics/entities stay free-form.
5. **Questions are graded.** `grade` ∈ {self_answerable,
   needs_lookup, open}; `needs_lookup` requires a concrete
   `lookup_path`; answered questions cite `answer_note_refs`.
6. **Coverage is explicit.** Every annotation is referenced by a
   note anchor or listed in `annotation_skips` with a reason;
   every section has notes or a `section_skips` entry; documents
   without notes get `document_skips`. Silence is a defect.
7. **Links need basis.** Relation ∈ {supports, contradicts,
   extends, uses_method, same_claim_as, answers, derived_from,
   about}. Keyword overlap alone never creates a link.
   Contradictions keep both notes; notes record disagreement,
   they do not adjudicate it.
8. **Synthesis needs ≥2 documents** of anchors; each constituent
   claim keeps its own anchor.
9. **Case questions** end `answered` (with citations), `partial`
   or `unanswerable` (with reason). None may remain `unanswered`.

| Verify failure | Fix |
|---|---|
| `quote_not_found` | re-read the source passage; correct the quote/locator or mark the note unverified with reason |
| `uncovered_annotation` | write the missing note, or add an `annotation_skips` entry with a real reason |
| `section_uncovered` | add a note anchored in that section, or a `section_skips` entry with a real reason |
| `alias_unreconciled` | merge the documents or declare `aliases`/`version_group` both ways |
| `method_without_card` / `*_card_incomplete` | fill the card fields from the anchored passage |
| `question_ungraded` / `question_no_lookup_path` | grade the question; state where it can be verified |
| `case_question_unresolved` | answer it, or mark partial/unanswerable with a reason |
| `unknown_tag` | define the tag in `tag_registry` or retag the note |
| `dangling_link` | point the link at a real note/document, or run `repair` |
| contract field unfilled | check whether an artifact honestly sources it; if none exists, leave it unfilled and named |

## Worked example (constructed sample, run verbatim)

```bash
mkdir -p /app/work && cp /skills/weekly-skill/sample/annotations.json /app/work/annotations.json
python3 /skills/weekly-skill/notes_build.py run-case --input-dir /skills/weekly-skill/sample/input --work /app/work --out-dir /app/output --case /skills/weekly-skill/sample/case-clean.json
# EXTRACT documents=2 annotations=4 notes_drafted=13 failures=0
# BUILD status=成功 errors=0 warnings=1 unfilled=0 notes=13 coverage=1.0
# SELF_CHECK: PASS notes=13 warnings=1 coverage=1.0
```

The sample library (duplicate download, v2 file with a corrected
number, alias sidecar, version notes) exercises inventory repair,
alias declaration from the version note, the v1→v2 numeric version
conflict, annotation coverage 4/4, a batch-vs-flow `contradicts`
link, and case questions answered/answered/unanswerable with
citations. The defect sample (`sample/notes.json` +
`sample/case.json`, manual v2 flow) builds to 部分完成 with 13
named errors and `mystery_field` honestly unfilled; see
`self-test.md`.

## Schemas

`annotations.json`:

```json
{
  "color_legend": {"#FFFF00": "key claim (reader's convention)"},
  "annotations": [
    {"annotation_id": "a001", "doc_id": "paper-a",
     "kind": "highlight", "color": "#FFFF00",
     "page": 3, "locator": "p.3", "rect": [72, 655, 540, 672],
     "quote": "verbatim covered text",
     "comment": "reader's margin text, if any",
     "anchor_status": "verified", "anchor_correction": "",
     "source_file": "paper-a.pdf", "version": "v2",
     "versions": ["v1", "v2"]}
  ]
}
```

Annotation kinds (closed set — never merge them): `highlight`,
`underline`, `margin_note`, `handwriting`, `comment`, `clip`,
`bookmark`. Color is data: keep raw colors; a legend is recorded
only when the material states one.

`notes.json` (see `templates/notes.template.json`): `documents[]`
(doc_id, title, source_file, files, sha256, versions, aliases,
metadata, metadata_missing, version_notes), `notes[]` (note_id,
type, title, body, origin, confidence, verification_status,
anchors[{doc_id, page, locator, section, quote, annotation_id}],
topics, entities, tags, card_kind + card, links, status,
drafted_by), `questions[]`, `tag_registry`, `section_skips`,
`annotation_skips`, `document_skips`, `change_log`. Anchors use
whatever locator the material provides — PDF page, heading path,
paragraph index; never convert one scheme into another. Quotes
are short and verbatim; normalization happens only inside the
checker.

`case-questions.json`: `{"questions": [{qid, text, status:
answered|partial|unanswerable, answer, citations, reason, draft}]}`.

`structure.json` (delivered): per-document carrier, pages, text
layer flag, sections with locators/pages, tables/figures,
sentences, version conflicts and extraction failures — the
re-runnable record behind the coverage reconciliation.

## Failure handling

- Encrypted/corrupt/permission-denied file → recorded as an
  extraction failure with recovery note; build continues on
  readable material and status says 部分完成. Never claim its
  annotations were processed.
- Scan without text layer → annotations recorded by page/rect
  with `anchor_status: "unverified"`; the checklist asks for OCR
  with a runtime tool; quote checks for that document are
  reported as skipped, never as passed.
- Annotation from an older document version → merged by quote
  fingerprint; if the anchored text changed, a `version_conflict`
  keeps both quotes instead of picking one silently.
- Duplicate downloads / aliases → one document record, merged
  annotations, duplicates and alias candidates in
  `operation-log.json`; file counts distinguish files from
  documents.
- Malformed work files → build still writes the full artifact
  set with the failure named; fix the named file and rebuild.
  Zero artifacts is never an outcome.
- Material with no annotations at all → honest empty annotation
  set; notes are still drafted from reading, anchored to
  passages, with `annotation_id` omitted.

## Configuration

Adaptable per run, recorded in `result.json`: note-type and
relation subsets the task requires, color legend source
(material-stated vs reader convention vs none), index facets,
probe search set, label language (match material). Configuration
may narrow scope but never relaxes anchoring, the link-basis
rule, coverage reconciliation, or the verify gate.

## Bundled resources

- `notes_build.py` — stdlib-only driver (run-case / init /
  inventory / extract / build / verify / repair), deterministic.
- `notes_check.py` — standalone v1 validator kept for
  independent re-checking of a notes file:
  `python3 notes_check.py notes.json [--sources DIR]
  [--annotations annotations.json] [--out report.json]
  [--digest digest.md]`. Exit 0 = clean, 1 = issues,
  2 = input unreadable.
- `templates/notes.template.json`,
  `templates/case-questions.template.json` — schemas.
- `sample/` — constructed sample (labeled as such): a mini
  library (`sample/input/` with duplicate, version, alias
  sidecars, version notes), defect and clean note sets, case
  files, real build outputs (`sample/out-defect/`,
  `sample/out-clean/`), `sample/selftest_v2.py` (28 assertions)
  and `sample/selftest_v3.py` (25 assertions: synthetic PDF/DOCX/
  HTML library, anchor correction, cards, coverage, contract
  filling, determinism); see `self-test.md`.
