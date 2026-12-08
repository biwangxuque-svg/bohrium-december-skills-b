---
name: reading-annotation-knowledge
description: Turn scattered reading annotations (PDF highlights/underlines/margin notes, scanned handwritten marks, web clips, document comments) and messy document libraries (duplicate downloads, aliases, versions, administrative version notes, incomplete metadata) into durable, retrievable knowledge. One command mechanically mines the material — a stdlib PDF parser extracts the annotation layer and text runs with covered-text quotes, DOCX comments, HTML marks, JSON/CSV annotation exports and text structure — re-anchors drifted quotes by token-overlap matching, merges annotations across versions by fingerprint, consolidates alias documents and recovers missing metadata from the text itself, drafts structured verbatim-anchored notes (metric/value/conditions slots with derived reusable statements, concept-relation triples, numeric conflicts), concept/method cards, graded and mechanically answered questions, basis-gated links, paragraph-level coverage reconciliation and case-question answers computed from the library inventory, then builds and independently verifies the full artifact set. Use when reading products or a document library must survive leaving the original files and enter later research, writing, or handover.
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
carry verbatim anchored quotes plus mechanically derived
structured statements and already pass build checks; the output
is deliverable as-is, but Step 2 verification is where the
judgment the machine cannot make gets applied.

**Step 2 — verify and refine from the checklist (mandatory).**
Read `/app/work/review_checklist.md`. Synthesis interpretations,
case answers and alias consolidations MUST be verified against
the material before shipping — a `"draft": true` flag left in
place means unverified. The checklist names every item needing
your judgment with the exact file to edit:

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
   lines and Chinese alias statements); records the directory
   hierarchy, file-type counts and per-file permissions
   (mode/readable/writable); pure annotation exports are
   materials, not documents; logs unreadable files as failures.
2. **Extract** — mines each document by carrier:
   - **PDF** (stdlib parser, no external tools): annotation layer
     (Highlight/Underline/Text/FreeText/Ink/Square/… with page,
     rect/quadpoints, color, contents) plus content-stream text
     runs with positions; covered text is mapped from the text
     layer under each annotation rect (margin marks anchor to the
     nearest line by vertical overlap); two-column pages are
     ordered column-major; object streams supported; encrypted
     or undecodable files recorded as failures. CID/Type0 fonts
     decode through their ToUnicode CMaps (bfchar/bfrange), hex
     strings inside TJ arrays and indirect `/Contents`
     references resolve, PNG-predictor and ASCII85/ASCIIHex
     streams decode, and comment strings with balanced nested
     parentheses stay intact — Chinese journal PDFs extract as
     text, not glyph-id garbage.
   - **DOCX** comments with their covered text ranges
     (overlapping comments keep their own ranges); **HTML**
     headings + `<mark>` highlights (including marks nested in
     paragraphs) and blockquotes; **JSON/CSV/TSV** annotation
     exports (BOM and GB18030-encoded files, Zotero field names
     and Chinese headers recognized); **BibTeX/RIS** bibliography
     sidecars fill missing metadata with provenance;
     **page-marked Markdown** annotation exports; **TXT/MD**
     heading structure + `==highlight==` marks. Chinese text
     splits into sentences at 。！？ without requiring spaces,
     and search/overlap matching tokenizes CJK text into
     bigrams, so unspaced Chinese material anchors, searches
     and answers questions instead of silently matching nothing.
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
     per-version locators; near-duplicate quotes (token overlap
     ≥ 0.80) merge fuzzily, and when the numbers changed the
     annotation itself carries a `version_conflict` with both
     wordings kept; near-duplicate sentences whose numbers
     changed across versions become `version_conflicts`.
   - **Metadata recovery**: missing DOI/year/title/authors are
     recovered from values stated in the document text itself,
     each with provenance (locator + quote) — never invented;
     every recovery is logged in `recovery_operations`.
   - **Alias consolidation (executed, not just declared)**:
     administrative alias statements (EN + ZH) merge the alias
     document into its canonical document — annotations and
     sentences re-point with `original_doc_id` provenance,
     metadata unions, the merged record stays visible with
     `merged_into`; equal titles merge only when the texts
     actually overlap (≥ 0.5), otherwise the alias stays a
     declared candidate for your Step-2 decision. Numeric
     conflicts across the alias boundary are detected after the
     merge.
   - **Export association fallback**: an annotation-export
     record whose document hint matches nothing is associated by
     quote containment/overlap (≥ 0.6) with `association_basis`
     recorded, instead of being dropped.
3. **Draft** — every paragraph's strongest claim sentence (plus
   every globally strong sentence) becomes an atomic note whose
   body is a *derived reusable statement* — assertion slots
   (metric, value, unit, direction, condition clauses, role)
   extracted mechanically and composed into e.g. "yield
   increases from 41% to 63% (conditions: condition C)" — followed
   by its verbatim anchor; notes never degenerate into bare
   excerpts (a body that is only its quote is flagged
   `note_body_bare_quote`). Concept-relation triples
   (subject–relation–object: inhibits/promotes/causes/depends_on/
   used_for/affects, EN + ZH patterns) are extracted with
   sentence anchors into `concept_relations`; definition
   sentences become concept cards (definition clause, relations,
   evidence sentences, to-verify items, applications); method
   sentence clusters become method cards (steps, applicability
   from condition *clauses*, limitations or an honest "not
   stated"); annotations become notes by construction
   (coverage), and reader doubts are answered mechanically when
   the material answers them (status `answered` with the
   answering note cited), else graded `needs_lookup` with a
   concrete path or `open`. Links are drafted only with a stated
   basis — same metric with different anchored values →
   `contradicts` plus a `numeric_conflicts` record carrying both
   values and quotes; polarity pairs → `contradicts`/`supports`;
   cross-paragraph condition additions → `extends`;
   cross-document quote overlap → `same_claim_as`; method-term
   mentions → `uses_method`. Every paragraph gets an anchored
   note or a `paragraph_skip` with a mechanical reason
   (references/administrative/connective text), and every
   section notes or a `section_skip`; cross-document synthesis
   notes compose the derived statements of both sides and state
   agreement/disagreement on the shared metric. Case questions
   are answered two ways: library-fact questions (duplicates,
   aliases, versions, metadata completeness, permissions,
   inventory, coverage, conflicts, failures) are *computed* from
   the inventory and extraction records; content questions are
   composed from the top notes' derived statements with
   citations (weak hits → `partial`, none → `unanswerable`, both
   with reasons). Agent-authored content is never overwritten —
   drafts merge by anchor fingerprint, and a richer draft merges
   its content into a poorer twin instead of duplicating it.
4. **Build** — validates anchors/cards/tags/question grades,
   reconciles annotation + section + paragraph coverage, builds
   the topic/entity/document/tag/type/date index, executes
   case-question, concept-lookup and entity-lookup searches
   (hits carry anchors; misses record cause + nearest vocabulary;
   corpus-generic-only matches flagged as false-positive
   suspects), computes same-input gain evidence (including a
   retrieval comparison: raw-text grep baseline vs the notes
   index, per case question), and fills every
   `output_contract` field in two levels (exact/alias, then
   token-overlap incl. CJK bigrams) from a pool that includes
   metadata completeness, permissions, directory hierarchy,
   file types, recovery operations, concept relations, numeric
   conflicts and paragraph coverage; notes embedded in
   `result.json` carry their bodies and structured slots, not
   hollow shells. Fields without an honest source stay `null`,
   are named in `unfilled_contract_fields`, and downgrade
   status — never fabricated.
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
   anchor, related_concepts, relations, evidence, to_verify,
   applications}. Claim notes carry `structured` slots; a body
   that merely restates its anchor quote is a defect
   (`note_body_bare_quote`).
4. **Tags are controlled.** Every tag exists in `tag_registry`
   with a definition. Topics/entities stay free-form.
5. **Questions are graded.** `grade` ∈ {self_answerable,
   needs_lookup, open}; `needs_lookup` requires a concrete
   `lookup_path`; answered questions cite `answer_note_refs`.
6. **Coverage is explicit.** Every annotation is referenced by a
   note anchor or listed in `annotation_skips` with a reason;
   every section has notes or a `section_skips` entry; every
   paragraph of a structured document has an anchored note or a
   `paragraph_skips` entry with a reason; documents without
   notes get `document_skips`. Silence is a defect.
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
| `paragraph_uncovered` | add a note anchored in that paragraph, or a `paragraph_skips` entry with a real reason |
| `note_body_bare_quote` (warning) | the body only restates its quote — write the reusable point (what the passage claims and under what conditions), keep the anchor |
| `alias_not_consolidated` (warning) | the alias is declared but not merged — merge it, or record a keep-separate decision in `change_log` |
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
# EXTRACT documents=2 annotations=4 notes_drafted=9 failures=0
# BUILD status=成功 errors=0 warnings=2 unfilled=0 notes=9 coverage=1.0
# SELF_CHECK: PASS notes=9 warnings=2 coverage=1.0
```

The sample library (duplicate download, v2 file with a corrected
number, alias sidecar, version notes) exercises inventory repair,
the v1→v2 numeric version conflict, structured derived
statements ("yield increases from 41% to 63%"), concept-relation
triples (catalyst X promotes/inhibits yield), numeric conflicts
(63% vs 38%; mean yield 63.4% vs 41.2%), annotation coverage 4/4,
a batch-vs-flow `contradicts` link, cross-document synthesis, and
case questions answered/answered/unanswerable with citations.
The defect sample (`sample/notes.json` + `sample/case.json`,
manual v2 flow) builds to 部分完成 with 12 named errors and
`mystery_field` honestly unfilled; see `self-test.md`.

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
metadata incl. `_provenance` for recovered fields,
metadata_missing, version_notes, merged_into), `notes[]` (note_id,
type, title, body, origin, confidence, verification_status,
anchors[{doc_id, page, locator, section, paragraph, quote,
annotation_id}], topics, entities, tags, structured{metric,
value, unit, from_value, direction, conditions, role,
reusable_point}, card_kind + card, links, status, drafted_by),
`questions[]` (qid, text, grade, status, answer,
answer_note_refs, lookup_path), `concept_relations[]` (subject,
relation, object, anchor, basis), `numeric_conflicts[]` (entity,
metric, values, notes, quotes), `tag_registry`, `section_skips`,
`paragraph_skips`, `annotation_skips`, `document_skips`,
`change_log`. Anchors use whatever locator the material
provides — PDF page, heading path, paragraph index; never
convert one scheme into another. Quotes are short and verbatim;
normalization happens only inside the checker.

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
  annotations were processed. A broken symlink or a file that
  vanishes mid-scan is recorded unreadable in the inventory —
  it never aborts the run.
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
  `sample/out-clean/`), `sample/selftest_v2.py` (28 assertions),
  `sample/selftest_v3.py` (25 assertions: synthetic PDF/DOCX/
  HTML library, anchor correction, cards, coverage, contract
  filling, determinism) and `sample/selftest_v4.py` (30
  assertions: library-repair ground truth — exact duplicate,
  Chinese administrative alias consolidation, metadata recovery,
  relation triples, numeric conflicts, paragraph coverage,
  reader-question answering, computed library-fact answers) and
  `sample/selftest_v5.py` (39 assertions: realistic Chinese
  library — CID/ToUnicode PDF, GBK text and CSV, BOM Zotero
  JSON, TSV and Markdown exports, BibTeX sidecar, DOCX overlap,
  alias-in-整理说明 consolidation, broken-symlink resilience,
  long-document timing, determinism); see `self-test.md`.
