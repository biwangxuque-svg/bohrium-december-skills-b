---
name: research-kb-qa
description: Answer questions from a research knowledge base (a file collection with duplicates, historical versions, aliases and mixed formats) with quote-level grounding — every factual claim in the answer traces to a retrieved passage anchored by document, version and paragraph; "not in the knowledge base" is a first-class answer with the gap named; conflicting sources are presented side by side with provenance instead of being silently resolved; and the whole run (inventory, hashes, retrieval log, citation check) is recorded so another person can re-walk the same Q&A. Use when answers must be verifiable against a specific corpus rather than plausible.
---

# Research Knowledge-Base QA — 科研知识库问答

## Runtime contract (read first)

- Inputs live under `/input/` (`case.json`, `task.md`, plus the
  knowledge-base material they reference — document files, directory
  trees, manifests, metadata exports, question lists). Read the
  actual files; never infer content from file names or labels. A
  manifest's administrative notes (aliases, version notes,
  provenance) are evidence about the library, not a substitute for
  reading the documents.
- Work under `/app/work/`. Deliver under `/app/output/`:
  - `result.json` — `case_id` + every field the case's
    `output_contract` requires + `status`, `evidence`,
    `uncertainties`
  - `answers.md` (or the contract's answer artifact) — one section
    per question: answer, per-claim citations, verdict
    (answered / partially answered / not in knowledge base /
    conflicting evidence), and what is missing when not answered
  - `kb-index.json` — the built index (inventory, duplicate and
    version records, chunks with anchors, build log)
  - `qa-log.json` — per-question retrieval record (queries issued,
    hits with scores, passages used) so the run can be re-walked
  - `citation-check.json` — the support-checker output for the
    delivered claims
- Write a provisional `result.json` early (case_id + contract
  fields + status), then improve. A partial result must name its
  limits. **Never fabricate sources, passages, page numbers or
  answers the corpus does not contain.** Outside knowledge may
  explain a term, labelled as outside knowledge; it is never
  presented as corpus evidence.

## The contract

1. **Every claim lands on file + version + paragraph.** Each
   factual claim in an answer carries at least one citation
   `{doc_id, version, chunk_id/paragraph, quote}`. A claim without
   a resolving citation is deleted or rewritten as an explicit
   gap statement — never left standing on plausibility.
2. **"Not in the knowledge base" is an answer, not a failure.**
   When retrieval finds no passage that supports an answer, say
   so, name what is missing (the quantity, document type or time
   range that would settle it), and show the nearest evidence
   found with why it does not settle the question. Padding a gap
   with general knowledge dressed as corpus knowledge is the
   worst defect this skill exists to prevent.
3. **Versions are distinguished, never blended.** Retrieval
   defaults to the latest version of each document; superseded
   versions enter only when the question is about change or
   history, and then every hit is labelled with its version.
   Numbers from different versions are never averaged, merged or
   quoted without their version.
4. **Duplicates are counted once, recorded always.** Exact
   duplicates (same content hash) and near duplicates (same
   normalized text) are grouped; retrieval cites one canonical
   copy and the inventory records the group. Two copies of a
   document are never presented as two independent sources.
5. **Conflicts are shown, not resolved by fiat.** When passages
   disagree, present both with provenance (document, version,
   date, planned-vs-actual status where the text supports it).
   Adjudicate only where the materials themselves settle it
   (e.g. a memo stating it supersedes or corrects an earlier
   value); otherwise the conflict is the answer's content.
6. **The run is re-walkable.** Inventory (paths, hashes,
   permissions, provenance), build log (skipped/failed/conflicted
   items with reasons), per-question retrieval log and the
   citation-check output ship with the answers. Another person
   with the same corpus and this record must reach the same
   passages.
7. **Unreadable material is an evidence gap, not silence.**
   Scans without a text layer, permission-denied files and empty
   files are inventoried with status and reason, excluded from
   retrieval visibly, and named in any answer they could have
   affected ("the scanned report could not be searched").

## Procedure

### Step 1 — Inventory the library (six dimensions)

Record for every file: **file type** (extension/format),
**metadata fields** (title/author/date/version where the file or
manifest provides them — never invented), **directory hierarchy**
(path as given), **duplicates** (exact by SHA-256; near by
normalized-text hash), **version relations** (chains by base name
+ version marker or manifest declaration, with the latest marked
and supersession notes preserved), and **permissions &
provenance** (readability, source/owner notes from the manifest).
Use `kb_qa.py build` for the mechanical pass; read the build log
and resolve or record every non-indexed file. Administrative
version notes in a manifest ("v2 supersedes v1") are recorded as
provenance evidence and cross-checked against file content where
possible — a note and a file that disagree become a conflict
record, not a silent choice.

### Step 2 — Chunk and index with anchors

Chunk readable text at paragraph granularity. Each chunk carries:
`chunk_id` (`<doc_id>#pNNN`), document, version, paragraph
number, heading context, character offsets, and the verbatim
text. Anchors must let a reviewer open the file and find the
passage in seconds. When the material provides its own locators
(page numbers in a real PDF text layer, JATS paragraph IDs,
table/figure numbers), record those alongside; never convert one
locator scheme into another (a paragraph number is not a page).

### Step 3 — Understand the question before retrieving

Classify each question: **direct** (one passage settles it),
**multi-hop** (needs facts from ≥2 passages/documents — decompose
into sub-questions, retrieve per sub-question, show the chain),
**version-sensitive** (answer differs by version — retrieve
latest by default, state the version, offer the change),
**conflict-prone** (planned vs actual, draft vs final — retrieve
broadly and expect disagreement), or **out-of-scope** (the corpus
plausibly never contained it — still search, then answer "not in
the knowledge base" with the search shown). Ambiguous questions
are answered under the most defensible reading with the reading
stated; if two readings give different answers, give both,
labelled.

### Step 4 — Retrieve with discipline

- Search the provided corpus first and only. Use
  `kb_qa.py search` (BM25 over chunks; CJK-aware tokenization)
  with metadata filters: latest version by default, duplicates
  excluded, document filter when the question names a source.
- Issue more than one query formulation for non-trivial
  questions (synonyms, the corpus's own terminology — harvest
  terms from first-round hits). Record every query and its hits
  in `qa-log.json`.
- Judge evidence sufficiency per sub-question: a passage counts
  as evidence only if it actually states the needed fact, not
  merely shares vocabulary. The tool's `weak_evidence` /
  `no_evidence` verdicts are starting points; the reading agent
  confirms by reading the passage. A passage saying "testing is
  pending, no p-values yet" is positive evidence that the
  p-value is **not** in the knowledge base — cite it as such.
- For multi-hop questions, each hop must land on its own cited
  passage; a chain with an uncited hop is reported as broken at
  that hop.

### Step 5 — Compose the answer claim by claim

Write the answer as a list of claims, each with its citation(s)
attached at the sentence it supports. Keep the corpus's own
strength: hedges, conditions, sample sizes and units travel with
the numbers they qualify. Distinguish in wording: what a
document **planned/specified**, what a later document **reported
actually happened**, and what **you computed** from cited values
(computations show their inputs). Outside-knowledge glosses, if
used at all, are fenced and labelled ("outside the corpus: …").

### Step 6 — Verify citations mechanically, then by reading

- Run `kb_qa.py check` on the claim list: anchors resolve,
  numbers in claims occur in cited passages, content-term
  overlap is adequate. Fix every flag by correcting the claim or
  its citation — never by deleting the check.
- Then read each cited passage against its claim once more: the
  checker verifies presence, the reader verifies support
  (negation scope, planned-vs-actual, version). A claim the
  passage contradicts is a defect even if every number matches.

### Step 7 — Grade uncertainty and deliver

Per question, deliver: verdict (**answered** / **partially
answered** / **not in knowledge base** / **conflicting
evidence**), the answer with citations, the evidence table
(passages used, with anchors and versions), and the gap
statement when applicable (what is missing, which files could
not be searched, what would settle it). Uncertainty is graded,
not binary: state whether the limit is retrieval (searched,
nothing found), coverage (relevant files unreadable), conflict
(sources disagree), or ambiguity (question or text admits two
readings). `result.json` carries `status` （成功/部分完成/
无法判断/失败 with reason), `evidence` (index coverage,
checker output, retrieval log summary) and `uncertainties`.

## Schemas

Index (`kb-index.json`, produced by `kb_qa.py build`):

```json
{
  "format": "kb-qa-index/1",
  "documents": [{"doc_id": "protocol_v2.md", "path": "protocol_v2.md",
    "directory": ".", "file_type": "md", "size_bytes": 709,
    "sha256": "…", "readable": true, "permission": "0o644",
    "provenance": "lab shared drive, /protocols",
    "version_note": "current version; supersedes v1",
    "version": "2", "is_latest_version": true,
    "duplicate_of": null, "status": "indexed", "chunk_count": 3}],
  "duplicate_groups_exact": [["protocol_v2.md", "protocol_v2_copy.md"]],
  "version_chains": [{"base_name": "protocol",
    "versions": [{"doc_id": "protocol_v1.md", "version": "1"},
                 {"doc_id": "protocol_v2.md", "version": "2"}],
    "latest": "protocol_v2.md"}],
  "chunks": [{"chunk_id": "protocol_v2.md#p002", "doc_id": "protocol_v2.md",
    "paragraph": 2, "heading": "Design", "char_start": 0, "char_end": 0,
    "text": "…", "token_count": 42}],
  "build_log": [{"path": "scanned_report.pdf", "event": "no_text_layer"}],
  "coverage": {"files_seen": 6, "indexed": 5, "chunks": 14}
}
```

Answer record (per question, in `answers.md` and mirrored in
`result.json` evidence):

```json
{"question_id": "Q1", "verdict": "answered",
 "claims": [{"claim_id": "Q1.c1",
   "text": "The current protocol specifies 150 samples.",
   "citations": [{"doc_id": "protocol_v2.md", "version": "2",
     "chunk_id": "protocol_v2.md#p002", "quote": "planned sample size is 150"}]}],
 "gap": "", "uncertainty": "none | retrieval | coverage | conflict | ambiguity"}
```

## Failure handling

- **Scan without text layer / unreadable file** → inventoried
  with `no_text_layer` (or the concrete error), excluded from
  retrieval, named as a coverage gap in affected answers. If
  PDF/OCR tooling is available at runtime, extract text, rebuild
  the index, and record the extraction in the build log.
- **Permission denied** → record path + error; never work around
  access controls; answers state the file was not searchable.
- **Empty directory / empty corpus** → deliver the inventory and
  "not in the knowledge base" verdicts with the empty search
  shown; status 部分完成 with the reason.
- **Version conflict** (manifest note vs file content, or two
  files claiming to be latest) → conflict record; retrieval
  presents both labelled; no silent pick.
- **Contradictory evidence** → both passages cited, provenance
  compared (date, version, planned vs actual); adjudication
  only on textual warrant inside the corpus.
- **Retrieval returns nothing** → reformulate once with corpus
  terminology; if still nothing, the verdict is not-in-KB with
  queries shown. Never answer from memory and backfill
  citations.
- **Checker unavailable** → perform Step 6 by hand (anchor
  resolution + number presence + read-back) and say so in
  `evidence`. Never claim a check that did not happen.

## Configuration

Adaptable per run, recorded in `result.json`: chunk granularity
(paragraph default; sentence-level for dense legal/clinical
text), BM25 evidence thresholds (`--min-score`, coverage floor),
version policy (latest-only default; all-versions for history
questions), duplicate handling (canonical-cite default),
answer language (match the question), and the checker overlap
floor. Configuration may tune retrieval but never relaxes
anchoring (Step 2), the not-in-KB rule (Contract 2), or citation
verification (Step 6).

## Tool

`kb_qa.py` (stdlib-only, deterministic):

```
python3 kb_qa.py build  --corpus DIR --out kb-index.json [--manifest manifest.json]
python3 kb_qa.py search --index kb-index.json --query "…" [--topk 5]
                        [--version latest|all|2] [--doc DOC_ID]
python3 kb_qa.py check  --index kb-index.json --claims claims.json
```

Exit codes: 0 ok; 1 = check found unsupported claims; 2 = bad
input. The tool does the mechanical layer (inventory, hashing,
dedup, versioning, BM25, support checking); reading passages and
judging support remain the agent's job — the tool's verdicts are
evidence, not the answer.
