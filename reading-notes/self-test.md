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
