# Self-test — reading-annotation-knowledge

All sample material is constructed for this test and labeled as
such; it is not a real paper and not a formal case answer.

## Sample

- `sample/sources/paper-a.txt`, `sample/sources/paper-b.txt` —
  two short constructed source texts about "catalyst X" with
  deliberately opposite yield directions (batch vs flow).
- `sample/annotations.json` — 3 annotations (2 highlights,
  1 margin note) with a color legend (yellow = key claim,
  pink = doubt / to verify).
- `sample/notes.json` — 7 notes, 2 documents, 2 open
  questions, with four planted defects:
  - `n004` — claim with **no anchor** (scale-up recommendation).
  - `n005` — link to nonexistent note `n999` (**dangling link**).
  - `n006` — anchor quote "catalyst X doubles the yield to 82%"
    **does not occur** in the source text.
  - `n007` — 826-char, 7-sentence body packing several ideas
    (**non-atomic**).
  - `n001` × `n002` — genuine contradiction pair (batch yield
    up vs flow yield down), already linked `contradicts`.

## Real run 1 — full sample

```
$ python3 notes_check.py sample/notes.json --sources sample/sources \
    --annotations sample/annotations.json \
    --out sample/report.json --digest sample/digest.md
EXIT:1
```

Counts: documents 2, notes 7, links 3, questions open 2/2,
errors 4, warnings 3, contradiction candidates 2,
quote checks performed.

Errors (all planted defects caught, no false positives):

- `[missing_field] n004: required field 'anchors' missing/empty`
- `[unanchored] n004: note has no anchor`
- `[dangling_link] n005: link target 'n999' does not exist`
- `[quote_not_found] n006: quote not found in source text of paper-a`

Warnings:

- `[atomicity_length] n007: body is 826 chars (> 600)`
- `[atomicity_multi_claim] n007: body has 7 sentences`
- `[contradiction_candidate] n002 × n007 … UNLINKED`
  (n007's "supports catalyst X" vs n002's decrease wording —
  a true heuristic hit on a summary note; the agent
  adjudicates, the script only surfaces it)

Contradiction candidates:

- `n001 × n002` (shared: catalysis, catalyst X, yield;
  polarity increases/raises vs decreases/lowers) —
  `already_linked_contradicts: true`, correctly not warned.
- `n002 × n007` — unlinked, warned as above.

Full output: `sample/report.json`; digest: `sample/digest.md`
(open questions q001/q002, index by topic/entity/document).

## Real run 2 — clean subset

`sample/notes-clean.json` = n001, n002, n003 + q001 only:

```
EXIT:0 — errors 0, warnings 0, quote checks performed
contradiction_candidates: 1 (n001 × n002, already linked)
```

All three anchor quotes verified against the source texts;
the margin-note annotation a002 resolves; the `about` link
to document paper-a resolves. Outputs:
`sample/report-clean.json`, `sample/digest-clean.md`.

## Real run 3 — determinism and failure paths

- Re-running run 1 produces byte-identical stdout
  (`diff` clean).
- Non-JSON input → `input unreadable`, exit 2, no fabricated
  report.
- Without `--sources`: quote checks are reported as
  `skipped (no --sources)` and the quote_not_found error
  disappears (errors 3 instead of 4) — the checker never
  claims a check it did not run.

## What the script does not check (by design)

- Semantic fidelity of paraphrases (a paraphrase can pass all
  mechanical checks and still distort meaning); SKILL.md
  Step 3/4 require the agent to re-read anchors against
  quotes, and `origin: inference` notes are labeled, not
  auto-judged.
- Contradiction detection is a polarity heuristic over shared
  topics/entities: it surfaces candidates for adjudication,
  it does not decide that two notes truly contradict.
- PDF annotation extraction itself (rect→text mapping, OCR)
  happens in the agent's Step 2 with runtime tools; the
  script validates the resulting records, including
  quote-occurrence against extracted source text.

---

# v2 — driver, coverage, cards, case questions (2026-12-08)

v1 scored 65.6667 (attempt 150856). Diagnosis against the
rubric: the validator was sound, but everything else was
prose — `result.json` contract fields were hand-assembled by
the replay agent (no `--case` injection), the seven
deliverables were hand-built, coverage (annotations without
notes, sections without processing) was never reconciled
mechanically, knowledge cards / question grading / tag
control did not exist, alias + metadata + administrative
version-note handling (the actual library-repair case
profile) was schema-deep only, searches were promised but
never executed by a script, gain evidence was narrative, and
SKILL.md invoked the checker by bare relative path.

v2 adds `notes_build.py` (stdlib-only driver:
init/inventory/build/verify/repair), v2 schemas (concept/
method cards, confidence, verification_status, graded
questions with lookup paths, tag registry, coverage skip
ledgers, document metadata + version notes, case-question
ledger), a mini library-repair sample (`sample/input/`:
duplicate download, v2 file, alias sidecar, version notes),
and `sample/selftest_v2.py` (28 assertions, all passing).
`notes_check.py` is unchanged; the v1 runs above still
reproduce (on the v2 defect sample it exits 1 with the same
4 v1-class errors).

## Real v2 runs

Inventory on `sample/input/`:

```
INVENTORY files=8 documents=2 duplicates=1 version_groups=1 alias_candidates=1 version_notes=1 documents_added=2
```

Duplicate pair `(paper-a-copy.txt, paper-a.txt)`; version
group `{paper-a.txt, paper-a-copy.txt, paper-a-v2.txt}`;
alias candidate `{batch-study, paper-a}` from equal
metadata titles; paper-b metadata gaps named `[year, doi]`;
metadata sidecars correctly excluded from documents.

Defect sample build (`sample/notes.json`, 10 notes, planted
v1 + v2 defects; `sample/case.json` with a deliberately
unfillable `mystery_field`):

```
BUILD status=部分完成 errors=13 warnings=9 unfilled=1 notes=10 coverage=0.75
```

All 11 expected error classes caught: `unanchored`,
`dangling_link`, `quote_not_found`, `method_without_card`,
`concept_card_incomplete`, `synthesis_single_source`,
`question_ungraded`, `uncovered_annotation`, `unknown_tag`,
`alias_unreconciled`, `case_question_unresolved`.
`mystery_field` is the only unfilled contract field and is
named as such. Case-question search cq001 hits n001
(score 0.7143, anchor attached); cq003 ("deactivation rate
constant") records a miss — terms `deactivation/rate/
constant` absent from the index vocabulary, nearest terms
listed, and all 10 catalyst-only matches are flagged as
false-positive suspects (corpus-generic token), not hits.
Gain evidence on the same input: keyword-overlap linking
would create 37 pairs vs 4 basis-gated links
(over-connection avoided 33); 1 of 10 anchor quotes fails
verification; 1 duplicate file merged. Verify on the
defect output: `SELF_CHECK: FAIL`, exit 1. Repair drops the
dangling `n999` link with a change_log record.

Clean sample build (`sample/notes-clean.json` +
`sample/case-clean.json`):

```
BUILD status=成功 errors=0 warnings=0 unfilled=0 notes=10 coverage=1.0
SELF_CHECK: PASS notes=10 warnings=0 coverage=1.0
```

Annotation coverage 4/4; concept/method cards complete;
questions graded (q001/q002 needs_lookup with paths, q003
answered with citation); case questions answered/partial/
unanswerable with citations and reasons; alias pair declared
both ways with a document skip reason.

Determinism: two clean builds byte-identical
(result/index/notes.md/digest.md). Lazy-agent path (init
then build with no content): full artifact set written,
status 无法判断， exit 0 — never zero artifacts. Platform
layout simulation (package copied to an independent skill
directory, commands run verbatim from a foreign cwd):
build 成功 + verify PASS. Full assertion list and outputs:
`python3 sample/selftest_v2.py` → `28/28 passed`. Real
build outputs retained in `sample/out-defect/` and
`sample/out-clean/`.

## v2 boundaries (honest)

- The driver validates structure, arithmetic and
  consistency; it does not judge paraphrase fidelity, card
  content quality, or whether a link basis is *true* — only
  that anchors exist, quotes occur, cards are complete, and
  bases are stated. Semantic judgment stays with the agent
  (SKILL.md Steps 3–6).
- Search is token-based with corpus-generic filtering; it
  is a retrieval test harness, not semantic search.
  Synonym gaps surface as recorded misses with nearest
  vocabulary terms.
- Contract filling maps fields semantically (exact → alias
  → substring); a contract field with no honest source in
  the artifacts stays null and is named in
  `unfilled_contract_fields` with status downgraded.
- Inventory alias/version detection is filename- and
  metadata-driven; build enforces reconciliation but the
  agent confirms merges. PDF rect→text extraction and OCR
  remain runtime-tool work in Step 3; the driver validates
  the resulting records and quote occurrence.
- The sample is constructed and labeled as such; it is not
  a formal case answer.

---

# v3 — mechanical extraction, anchor correction, one-command path (2026-12-09)

v2 scored 66.3333 (attempt 151082; v1 65.6667). Diagnosis: the
validator and inventory were sound, but all content was still
hand-written by the replay agent — SKILL.md ran nine steps chained
through a `SKILL_DIR` shell variable (each harness code block is a
new shell, so the chain breaks), annotation extraction was prose
("use a runtime PDF tool"), quote verification only ran if the
agent manually wrote `sources/*.txt`, case questions had no
drafted answers, section coverage was never reconciled, contract
filling was substring-only, and the rubric's named innovation
points （锚点校正， 跨版本批注归并， 批注→笔记→检索贯通） had no
mechanical implementation.

v3 adds a mechanical extraction layer to `notes_build.py` and a
three-step main path (`run-case` → checklist refinement →
build+verify, absolute paths, zero shell variables):

- **PDF parser (stdlib)**: object scan + object streams,
  FlateDecode streams, page tree order, annotation layer
  (kind/page/rect/quadpoints/color/contents), content-stream
  text runs with positions, covered-text mapping under annotation
  rects (margin marks anchor to the nearest line by vertical
  overlap), two-column ordering, encrypted/corrupt failures
  recorded.
- **Other carriers**: DOCX comments with covered ranges, HTML
  headings + `<mark>`, JSON/CSV annotation exports, TXT/MD
  structure + `==highlight==`. Extracted text is written to
  `work/sources/` so quote verification always runs.
- **Anchor correction**: unverbatim quotes re-anchored by
  token-overlap sentence matching (≥0.60, original preserved);
  below threshold stays `unverified` with reason and a named
  skip — never attached to a neighboring paragraph.
- **Cross-version merge**: annotations merge by quote
  fingerprint across versions with per-version locators;
  near-duplicate sentences with changed numbers become
  `version_conflicts`.
- **Drafting**: key sentences → atomic quotation notes;
  definition sentences → concept cards (acronym-aware); method
  clusters → method cards (steps; applicability/limitations from
  cues or honest "not stated"); annotations → notes by
  construction; doubts → graded questions with lookup paths;
  basis-gated links (polarity pairs, cross-document overlap,
  method mentions); synthesis drafts for entities claimed in ≥2
  documents; every section covered or skipped with a mechanical
  reason; case-question answers drafted from executed searches
  (stem + synonym matching; weak hits → partial, below-threshold
  → unanswerable with the discarded scores named).
- **Contract filling two-level**: exact/alias (longest alias
  wins) → token-overlap ≥0.5 with CJK bigrams; pool expanded
  (annotation_summary, structure_outline, concept/method cards,
  version_relations, retrieval_test, change_records). New
  delivered artifact `structure.json`; section coverage is a
  build/verify error when structure is present.

## Real v3 runs (`sample/selftest_v3.py`, 25/25 passed)

Synthetic library built by the test (real PDF written by the
test: 2 pages, Highlight + Text annotations, scanned-like second
page; DOCX with comment; HTML clip; JSON export with one drifted
quote and one unfindable quote; corrupt PDF):

```
EXTRACT documents=5 annotations=6 notes_drafted=9 failures=1
BUILD status=部分完成 errors=0 warnings=5 unfilled=1 notes=9 coverage=0.6667
SELF_CHECK: PASS
```

- PDF highlight: kind/color `#FFFF00`/page 1 correct, covered
  text "The mean residence time increased from 42 s to 57 s
  after the baffle change." mapped from the text layer.
- Margin note anchored to the "However, the sensor drift…"
  line by vertical overlap; its doubt became a `needs_lookup`
  question with a lookup path. Scanned-page Square annotation
  recorded `unverified` and skipped with reason.
- Drifted export quote ("18 percent") re-anchored at score 0.60
  to the verbatim "18%" sentence; unfindable quote (best overlap
  0.00) skipped with reason. Gain evidence: 3 anchor corrections
  applied, 9/9 anchor quotes machine-verified, 0 failing.
- Concept cards: RTD (acronym from its defining sentence),
  Membrane fouling, Flow maldistribution. Method card: tracer
  procedure split into 2 steps, limitations filled from the
  "not quantified" sentence, applicability honestly "not stated".
- Coverage: annotations 4/6 covered + 2 named skips = fully
  reconciled; sections 3/3 covered across mined documents.
- Contract: `version_and_alias_relations`, `retrieval_recall_test`
  and `批注汇总` filled (summary total = 6 annotations);
  `mystery_field` honestly unfilled → status 部分完成， verify
  still PASS. Corrupt PDF recorded as failure, not fatal.
- Case questions: "What is RTD?" answered from the concept card
  with citation; baffle question answered; deactivation-rate
  question unanswerable (weak token matches below threshold
  named and discarded).
- Determinism: two run-case outputs byte-identical
  (result/index/notes.md/digest.md/structure.json).
- Bundled sample via run-case (with `sample/annotations.json`
  pre-placed in work): `BUILD status=成功 errors=0 coverage=1.0`,
  13 notes drafted, alias `batch-study` declared from the
  version note, v1→v2 numeric version conflict detected
  (63.1% → 63.4%), batch-vs-flow `contradicts` link, case
  questions answered/answered/unanswerable. Platform-layout
  simulation (independent skill dir, foreign cwd, fresh shells)
  PASS. v2 regression: `sample/selftest_v2.py` still 28/28.

## v3 boundaries (honest)

- The PDF parser handles FlateDecode and unfiltered streams,
  object streams, and common annotation subtypes; other stream
  filters (e.g. JBIG2/JPEG2000 image XObjects) and encrypted
  files degrade to recorded failures, and text positioning is
  approximate (Tm/Td tracking, no font-metric advances), so
  covered-text mapping can miss on exotic layouts — those
  annotations surface as `unverified` with checklist items, and
  quote verification still guards every drafted anchor.
- Sentence mining is cue-based (numeric/polarity/conclusion/
  definition/method/limitation patterns, EN + CJK). It drafts
  verbatim quotation notes, not interpretations: paraphrase
  fidelity, synthesis wording and case-answer judgment remain
  the agent's Step-2 work, flagged in the review checklist.
- Concept extraction needs an explicit definition pattern or
  acronym introduction; concepts defined only implicitly are
  missed mechanically (the agent can add cards manually; build
  validates them the same way).
- Search is token-based with light stemming and a small synonym
  map — a retrieval test harness, not semantic search. Misses
  record cause and nearest vocabulary terms.
- The sample and the synthetic library are constructed and
  labeled as such; they are not formal case answers.

# v4 — restore depth, keep the delivery fixes (2026-12-09)

## Why v4: version audit (v2 = 66.33 → v3 = 59.67)

Platform scores: v1 65.6667, v2 66.3333, v3 (attempt 151222)
59.6667; the attempt's `scoringDetails.summary` is only the
generic tier text ("push your agent for a more complete,
genuinely-derived solution") with no per-item diagnosis, so the
audit below compares the two packages against the task brief.

v2 had a rigorous validator and inventory, but every content
item was hand-written by the replaying agent through a 9-step
SKILL.md chained by a shell variable: annotation mining was
prose guidance, quote verification ran only when the agent
hand-wrote sources, contract filling was substring-only, there
was no section coverage reconciliation and no case-answer
drafts. Content depth existed (agent-written structured notes,
real topics, card content, graded questions) but delivery
friction was high.

v3 fixed delivery (one-command `run-case`, absolute paths, zero
shell variables, mechanical extraction, anchor correction,
section coverage, two-level contract filling) but thinned the
content layer in exactly the ways the brief names as failure
modes:

1. **Core action replaced by mechanical prefill.** Note bodies
   were bare verbatim quotes — no problem/method/conclusion
   structure, no "why this sentence matters" — i.e. the brief's
   "笔记退化为摘抄" (notes degenerating into excerpts). The
   review checklist even said "refining wording is optional",
   actively discouraging Step-2 refinement. Case answers were
   search-hit quote concatenations; library-repair questions
   (duplicates/aliases/metadata/retrieval) could not be answered
   at all. The forcing functions v2 had (empty scaffolds the
   agent had to fill) were removed.
2. **Silent failure points.** Annotation-note topics were
   locators ("p.3"), polluting the topic index; the condition
   cue list contained the bare character 在， so method-card
   applicability was filled by arbitrary Chinese sentences;
   concept `related_concepts` needed definition-sentence
   co-occurrence and was near-always empty, and there were no
   concept-relation triples at all; reader questions were never
   mechanically answered; alias detection matched one English
   phrasing and aliases were declared but never consolidated
   (the recovery operation never actually ran); export records
   whose document hint missed were dropped; cross-version
   annotation merging was exact-fingerprint only; the contract
   pool lacked metadata-completeness/permissions/directory/
   file-type entries; notes embedded in `result.json` had their
   bodies stripped; gain evidence was computed over polluted
   topics with no retrieval comparison; section summaries were
   arbitrary first sentences.
3. **Key steps left to the replaying agent.** Synthesis
   interpretation, case-answer judgment, concept application,
   alias confirmation and OCR all sat in checklist CONFIRM
   items; under a ~64-request replay budget the agent most
   likely shipped the drafts as-is.

## v4 changes (depth restored, delivery kept)

- **Structured notes.** Every claim/annotation note carries
  assertion slots (metric, value, unit, from-value, direction,
  condition clauses, role) extracted mechanically; the body is a
  derived reusable statement ("yield increases from 41% to 63%
  (conditions: condition C)") plus its verbatim anchor. A body
  that merely restates its quote raises `note_body_bare_quote`.
  The headline number prefers %-values over condition numbers
  (pH/temperature); the metric comes from a measurement-noun
  lexicon (EN + ZH), never an arbitrary last word.
- **Concept relations.** Subject–relation–object triples
  (inhibits/promotes/causes/depends_on/used_for/affects, EN + ZH
  patterns) with sentence anchors, emitted as
  `concept_relations`; endpoints must resolve to concepts or
  clean noun phrases (measurements are rejected). Concept cards
  gain a definition clause, relations, evidence sentences and
  to-verify items; method-card applicability comes from
  condition clauses (the bare-在 bug is gone).
- **Paragraph coverage.** Claim mining spreads across
  paragraphs (each paragraph's strongest sentence plus globally
  strong sentences); every paragraph ends with an anchored note
  or a `paragraph_skip` with a mechanical reason; the build
  reconciles paragraph coverage (`paragraph_uncovered`).
- **Contradiction evidence.** Same metric with different
  anchored values yields a `contradicts` link and a
  `numeric_conflicts` record (both values, both quotes);
  cross-paragraph condition additions yield `extends`;
  cross-document synthesis states agreement/disagreement on the
  shared metric.
- **Reader questions answered.** When the material answers a
  reader's doubt, the question is mechanically `answered` with
  the answering statement and note cited; otherwise graded
  `needs_lookup` with a concrete path, or `open`.
- **Alias consolidation executed.** Administrative alias
  statements (8 EN + ZH patterns, at least one side resolving
  to a known document) merge alias documents into the canonical
  one: annotations/sentences re-point with provenance, metadata
  unions, `merged_into` + recovery-operation records; equal
  titles merge only with real text overlap (≥ 0.5). Declared-
  but-unmerged aliases raise `alias_not_consolidated`.
- **Metadata recovery.** Missing DOI/year/title/authors are
  recovered from values stated in the document text, with
  provenance; never invented.
- **Library-fact case answers computed** from inventory and
  extraction records (duplicates with sha256, alias merges,
  version relations, metadata completeness incl. recoveries,
  permissions, inventory, coverage, conflicts, failures);
  content answers are composed from derived statements, not
  quote dumps.
- **Contract pool extended** (metadata completeness,
  permissions, directory hierarchy, file types, recovery
  operations, concept relations, numeric conflicts, paragraph
  coverage, with Chinese aliases); `result.json` embeds note
  bodies and structured slots; gain evidence adds a retrieval
  comparison (raw-text grep baseline vs notes index).
- **Repairs found by self-test**: wrapped body lines starting
  with a number ("80 degrees in flow, …") were misread as
  headings and swallowed sentence starts — heading detection
  now rejects comma-bearing/continuation-ending lines; plain-
  text heading lines without blank-line separation now start
  sections correctly; pure annotation-export files no longer
  pose as documents; near-duplicate notes merge their content
  instead of duplicating or dropping the richer draft.
- The checklist header now states that synthesis, case answers
  and alias consolidations MUST be verified; "optional" is gone.

## Real v4 runs (`sample/selftest_v4.py`, 30/30 passed)

Ground truth: a constructed library-repair case — main paper +
byte-identical copy + Chinese administrative alias document +
sidecar missing year/DOI + annotation export with a title-style
document hint; case questions cover duplicates, metadata,
content and an absent topic; the contract includes the new pool
fields plus a `mystery_field`.

- `run-case` exit 0, verify PASS; exact duplicate detected;
  Chinese alias statement consolidated (`merged_into` =
  catalyst-study) with recovery operations recorded; DOI
  10.1234/cat.2024.001 and year 2024 recovered from text with
  provenance; concept-relation triple extracted
  ("Sulfur poisoning inhibits catalyst activity", anchored);
  concept card carries definition clause + evidence + to-verify;
  alias-document concept card survives consolidation; method
  applicability from the condition clause ("the temperature
  reached 220 °C"); numeric conflict 63.4% vs 58.2% detected
  with a `contradicts` link carrying both values; paragraph
  coverage reconciled with reasoned skips; reader question
  answered from the material (63.4% cited), genuinely open
  question stays open; export record associated by quote
  fallback; all four case questions correct (duplicates and
  metadata computed, content composed, absent topic
  unanswerable); new contract fields filled, `mystery_field`
  honestly unfilled; `result.json` embeds note bodies; gain
  evidence includes the retrieval comparison; two runs
  byte-identical; platform-layout simulation PASS.
- Bundled sample via `run-case`: `BUILD status=成功 errors=0
  warnings=2 unfilled=0 notes=9 coverage=1.0` — derived
  statements ("yield increases from 41% to 63%"), relation
  triples (catalyst X promotes/inhibits yield), numeric
  conflicts (63% vs 38%; mean yield 63.4% vs 41.2%),
  cross-document synthesis, case questions
  answered/answered/unanswerable. The two warnings are honest:
  paper-b metadata incomplete, and one annotation highlight
  whose passage yields no derivable statement
  (`note_body_bare_quote`, checklist-flagged for the agent).
- Regressions: `sample/selftest_v2.py` 28/28,
  `sample/selftest_v3.py` 25/25.

## v4 boundaries (honest)

- Relation extraction and slot derivation are pattern-based
  (EN + ZH cue/relation patterns, measurement-noun lexicon).
  Derived statements are slot-composed, not free paraphrase:
  they state what the anchored sentence asserts (metric, value,
  direction, conditions) but cannot capture nuance the patterns
  miss; synthesis interpretation and case-answer judgment
  remain Step-2 work, now explicitly mandatory in the
  checklist.
- A numeric conflict flags same-metric/different-value pairs
  for review; it does not adjudicate whether differing
  conditions explain the difference (both quotes are carried
  so the reader can). 
- Alias consolidation relies on administrative statements or
  title equality plus text overlap; an alias with neither
  signal stays a declared candidate for the agent's decision.
- Metadata recovery only recognizes explicitly stated DOI /
  year / title / author lines; anything else stays missing and
  is reported as such.
- All v3 boundaries still apply (PDF parser scope, cue-based
  mining, token search, constructed samples labeled as such).

# v5 — defect-only repairs for real Chinese libraries (2026-12-09)

## Why v5: simulation-proven defects (v4 = 66.0)

v5 changes nothing structural. A realistic Chinese-library
simulation (constructed material: CID-font Chinese PDF with
ToUnicode/hex-TJ/indirect `/Contents`/nested-paren comment/same
sentence highlighted on 2 pages; GBK text paper with split-line
DOI and 作者：/收稿 lines; BibTeX sidecar; BOM Zotero JSON; GBK
Chinese-header CSV; TSV; page-marked Markdown export; HTML with
mark nested in `<p>`; DOCX overlapping comments; alias note in
`整理说明.md`; empty/corrupt files; broken symlink; long
two-version document) proved these v4 defects before any fix:

1. CID PDF text decoded as glyph-id garbage (no ToUnicode
   CMap support); TJ hex-array lines lost; indirect
   `/Contents 20 0 R` decoded as the comment "0 0";
   nested-paren comment truncated ("check (fig 2").
2. The same quote highlighted on pages 1+2 collapsed to one
   record (page-blind fingerprint).
3. GBK txt/CSV mojibake; BOM+camelCase Zotero JSON,
   Chinese-header CSV, TSV and Markdown exports yielded zero
   annotations and were counted as documents; BibTeX treated
   as an unmineable document.
4. HTML `<mark>` nested in `<p>` lost; blockquote text lost;
   DOCX overlapping comments misattributed.
5. Alias statement in `整理说明.md` missed (filename gate), so
   the alias paper never merged; a third same-title document
   was orphaned by title-group subtraction and failed alias
   reconciliation.
6. Chinese sentences never split (whitespace required after
   。！？); Chinese tokens were whole unspaced clauses, so
   search/overlap/anchoring silently matched nothing;
   interrogative glue bigrams （毒有/什么） diluted question
   scores; split-line DOI missed; authors over-captured into
   the 收稿 line; title swallowed the front-matter block.
7. Case questions asking several library facts at once got
   only the first matched answer; contract fields
   结构化笔记/锚点校正记录 unfilled (missing aliases).
8. A broken symlink crashed inventory with a traceback; a
   long two-version document (2×1200 sentences) took 55.6s;
   a scanned v2 blanked a readable v1 as primary file;
   near-duplicate note merging dropped the merged twin's
   anchors, silently losing annotation/section coverage;
   merge-candidate iteration over a set made outputs
   nondeterministic across processes (hash randomization) —
   caught by repeated determinism runs during v5 verification
   and fixed with sorted iteration.

## v5 changes (defects only)

- PDF: ToUnicode CMaps (bfchar + both bfrange forms), hex
  strings in TJ arrays, indirect Contents/T/array resolution,
  `/Length`-sliced streams with indirect lengths, PNG
  predictors, ASCII85/ASCIIHex filters, balanced string
  scanning, CTM tracking.
- Text: BOM sniff → UTF-8 → GB18030 decode chain everywhere;
  Chinese sentence splitting at 。！？ without whitespace;
  CJK bigram tokens with a function-character stop filter;
  DOI split-line fallback; 收稿/修回/录用 year cues;
  front-matter title/author cuts.
- Exports: TSV and Markdown page-marked exports mined;
  BibTeX/RIS sidecars fill metadata with provenance; Zotero
  camelCase and Chinese field aliases; delimiter sniffing;
  page-aware annotation dedupe; whitespace-insensitive
  association fallback.
- Library repair: alias groups via union-find (statement
  pairs + title groups; same-title members join a merge only
  with text overlap ≥ 0.5 against a statement member);
  version-note scan widened （说明/整理/readme + alias-only
  scan of other md/txt); primary file prefers text-bearing
  versions; merged-twin anchors move onto the host note;
  multi-fact library questions answer every matched kind;
  contract aliases extended （结构化笔记/锚点校正记录/增益证据
  etc.); draft cap 30 → 60 per document; broken symlinks
  recorded unreadable instead of crashing; token/sentence
  precomputation cuts the long-document run to ~14s.

## Real v5 runs (`sample/selftest_v5.py`, 39/39 passed)

- CID PDF text decoded via ToUnicode; TJ hex-array line
  present; highlight covered text mapped and verified;
  indirect /Contents + UTF-16BE comment "需要复核温度条件？"
  resolved; nested-paren comment intact; same sentence
  highlighted on 2 pages stays 2 records (pages 1 and 2).
- GBK text decoded; 12 Chinese sentences split without
  spaces; short claim "产率提高了。" mined; split-line DOI
  10.1234/cat.2024.001 recovered; authors 张三，李四 without
  the 收稿 tail; title cut at the author line.
- BibTeX fills paper-zh metadata (doi 10.9999/zh.2024.7,
  year 2024, authors, missing=[]); exports and .bib are not
  counted as documents; alias-paper merged into paper-gbk
  with the alias numeric conflict recorded.
- Zotero JSON, Chinese-header CSV, TSV and Markdown exports
  all mined and associated; HTML nested mark + blockquote +
  title recovered; DOCX overlapping comments attributed
  correctly (outer/inner).
- Contract: only `mystery_field` unfilled; case questions
  cq001–cq004 all answered (alias question cites both
  duplicate and alias facts; 硫中毒 question answered from
  the Chinese relation triple); reader doubt graded.
- Robustness: empty-PDF failure recorded, zero-byte document
  skipped, broken symlink survives inventory, deterministic
  rerun byte-identical, long two-version document completes
  in ~14s with 60 drafted notes, verify PASS.
- Regressions: `sample/selftest_v2.py` 28/28,
  `sample/selftest_v3.py` 25/25, `sample/selftest_v4.py`
  30/30 — assertions unchanged. Bundled worked example
  reproduces v4 numbers exactly (annotations=4, notes=9,
  coverage=1.0, warnings=2, SELF_CHECK PASS).

## v5 boundaries (honest)

- ToUnicode decoding covers bfchar/bfrange CMaps with
  uniform code lengths; fonts without a ToUnicode map fall
  back to ASCII bytes and drop unmapped glyphs (recorded,
  never guessed). Encrypted PDFs and unsupported filters
  remain recorded failures.
- CJK tokenization is bigram-based with a small
  function-character stop list, not word segmentation;
  relation subjects can carry a trailing particle
  （硫中毒会） — anchors stay verbatim, so verification is
  unaffected.
- BibTeX/RIS matching is by file stem or citekey, then by
  recovered title; unmatched entries are inventoried, not
  forced onto a document.
- All v4 boundaries still apply (pattern-based relations and
  slots, conflict flagging without adjudication, alias
  signals required, metadata only from stated lines).
