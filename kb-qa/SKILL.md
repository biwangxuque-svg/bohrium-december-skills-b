---
name: research-kb-qa
description: Answer questions from a research knowledge base (a file collection with duplicates, historical versions, aliases and mixed formats) with quote-level grounding — every factual claim traces to a retrieved passage anchored by document, version and paragraph with a verbatim quote; "not in the knowledge base" is a first-class answer backed by a search-coverage record; conflicting sources are presented side by side with provenance; and the run ships a contract-complete result.json plus inventory, retrieval log and citation check so another person can re-walk the same Q&A. Use when answers must be verifiable against a specific corpus rather than plausible.
---

# Research Knowledge-Base QA — 科研知识库问答

## Runtime contract (read first)

- Inputs: `/input/case.json`, `/input/task.md`, and the knowledge-base
  material they reference (document files, directory trees, manifests,
  metadata exports, question lists). Read the actual files; never infer
  content from file names or labels. A manifest's administrative notes
  (aliases, version notes, provenance) are evidence about the library,
  not a substitute for reading the documents.
- Work under `/app/work/`. Deliver under `/app/output/`:
  - `result.json` — `case_id` + **every** field of the case's
    `output_contract` + `status`, `evidence`, `uncertainties`,
    `unfilled_contract_fields`
  - `answers.md` — one section per question: verdict, confidence,
    claims with citations, search coverage, gap statement
  - `answers.json` — the structured answer record the markdown renders
  - `kb-index.json` — inventory, duplicates, version relations,
    aliases, chunks with anchors, build log
  - `qa-log.json` — per-question retrieval record (queries, coverage,
    hits, exclusions, expansion path)
  - `citation-check.json` — mechanical support check incl. the
    unanchored-claims list
  - `conflicts.json` — mechanical conflict candidates with anchors
- **Never fabricate** sources, passages, page numbers, quotes or
  answers the corpus does not contain. Outside knowledge may explain a
  term, labelled as outside knowledge; it is never corpus evidence.
  A partial result names its limits; an unfillable contract field
  stays `null`, is listed in `unfilled_contract_fields`, and forces
  status 部分完成.

## Procedure — run these steps in order

Set `SKILL_DIR=/skills/weekly-skill` (where this skill is installed)
and `TOOL=$SKILL_DIR/kb_qa.py`. Every command below is exact; do not
invent flags.

### Step 0 — Provisional deliverable first

1. Read `/input/case.json` and `/input/task.md`. Note `case_id`, the
   `output_contract` fields, where the corpus lives, and the
   questions (from case.json, task.md, or a referenced question file).
2. Run:
   `python3 $TOOL init --case /input/case.json --out-dir /app/output`
   This writes a contract-complete provisional set. From here on
   `/app/output` is never empty; improve it in place.

### Step 1 — Inventory and index the library

3. Run:
   `python3 $TOOL build --corpus <corpus-dir> --out /app/work/index.json`
   adding `--manifest <manifest.json>` when the case supplies one.
4. Read the build output and `build_log`. For every non-indexed file
   (scan without text layer, permission denied, empty): if text
   extraction tooling is available at runtime, extract text into
   `/app/work/recovered/` (name each file after the original relative
   path, `.txt` suffix) and run
   `python3 $TOOL repair --index /app/work/index.json --recovered-dir /app/work/recovered --out /app/work/index.json --log /app/work/recovery-log.json`.
   If extraction is not possible, keep the file as a named coverage
   gap — never silently skip it, never work around access controls.
5. Check `version_conflicts` in the index. A manifest note that
   disagrees with the filename chain, or two documents claiming to be
   current, is a conflict record: retrieval presents both labelled;
   never silently pick one.

### Step 2 — Scan for conflicts before answering

6. Run:
   `python3 $TOOL conflicts --index /app/work/index.json --out /app/work/conflicts.json`
   Read the candidates. `kind: conflict` = same quantity, different
   values, compatible stage — any answer asserting one side must cite
   both sides or carry an adjudication. `kind: stage_contrast` =
   planned vs actual — present both stages labelled, never blend or
   average. Candidates are mechanical (unit + context signature);
   confirm by reading the snippets before treating one as real.

### Step 3 — Retrieve per question, with a coverage record

7. Classify each question: **direct** (one passage settles it),
   **multi-hop** (needs facts from ≥2 passages — decompose into
   sub-questions), **version-sensitive** (answer differs by version),
   **conflict-prone** (planned vs actual, draft vs final), or
   **out-of-scope** (corpus plausibly never contained it — still
   search, then answer not-in-KB with the search shown).
8. For each question (and each sub-question), run:
   `python3 $TOOL search --index /app/work/index.json --query "<query>" --question-id <QID> --expand --log /app/output/qa-log.json`
   Use the corpus's own terminology; when the question names a source
   by alias, `--doc <alias>` resolves through the alias map. Default
   filters are latest-version-only and duplicates excluded; use
   `--version all` only for history/change questions and label every
   hit with its version.
9. Read the hits. A passage counts as evidence only if it actually
   states the needed fact. A passage saying "testing is pending, no
   p-values yet" is positive evidence the value is **not** in the
   knowledge base — cite it as such. If the first pass finds nothing,
   the `--expand` second pass is already recorded; one further manual
   reformulation with corpus terms is allowed and must also be logged
   (same command, new `--query`). Never answer from memory and
   backfill citations.

### Step 4 — Compose `answers.json` claim by claim

10. Write `/app/work/answers.json` in this schema:

```json
{"questions": [{
  "question_id": "Q1", "question": "…",
  "verdict": "answered | partially_answered | not_in_kb | conflicting_evidence",
  "uncertainty": "none | retrieval | coverage | conflict | ambiguity",
  "gap": "what is missing (required unless verdict=answered)",
  "adjudication": "only when sources conflict and the corpus itself settles it",
  "claims": [{
    "claim_id": "Q1.c1", "text": "one factual sentence",
    "layer": "stated | synthesized | inferred",
    "citations": [{"chunk_id": "protocol_v2.md#p002",
                   "quote": "verbatim substring of the chunk"}]
  }]
}]}
```

11. Apply these rules while writing:
    - **Layers.** `stated` = the passage says it. `synthesized` =
      combined or computed from ≥2 cited passages (show inputs in the
      text; the checker re-derives computed numbers arithmetically).
      `inferred` = reasoning beyond the text (cite the premises;
      wording must not outrun them).
    - **Quotes are verbatim.** Copy the quote from the chunk text
      exactly; the checker verifies substring membership.
    - **Versions never blend.** Cite the latest version by default;
      numbers from different versions are never averaged or quoted
      without their version. Two copies of one document are never
      two independent sources.
    - **Conflicts are shown.** When passages disagree, write claims
      for both sides with provenance (document, version, date,
      planned-vs-actual). Adjudicate only where the materials
      themselves settle it (a memo stating it supersedes or corrects
      an earlier value) and put the warrant in `adjudication`.
    - **Not in KB is an answer.** Set `verdict: not_in_kb`, name what
      is missing (quantity, document type or time range that would
      settle it), cite the nearest evidence and say why it does not
      settle the question. Name unreadable files that could have
      affected the answer.
    - **Out-of-scope questions** get `not_in_kb` with the search
      shown. Outside-knowledge glosses, if used at all, go in the
      claim text fenced as "(outside the corpus: …)" and never carry
      a citation.
    - Keep the corpus's own strength: hedges, conditions, sample
      sizes and units travel with the numbers they qualify.

### Step 5 — Mechanical citation check, then read-back

12. Run:
    `python3 $TOOL check --index /app/work/index.json --claims /app/work/answers.json --out /app/work/citation-check.json`
13. Fix every flag by correcting the claim or its citation — never
    by deleting the check. `unanchored_claims` must end empty.
14. Read each cited passage against its claim once more: the checker
    verifies presence (anchors, verbatim quotes, numbers, overlap,
    computed arithmetic), you verify support (negation scope,
    planned-vs-actual, version). A claim the passage contradicts is
    a defect even if every number matches.

### Step 6 — Finalize (contract injection + gates)

15. Run:
    `python3 $TOOL finalize --case /input/case.json --index /app/work/index.json --answers /app/work/answers.json --qa-log /app/output/qa-log.json --out-dir /app/output`
    Finalize computes confidence grades (you do not assign them),
    validates verdicts, fills every contract field from the produced
    artifacts, and renders `answers.md`. Confidence rules:
    **high** = answered, all claims supported, ≥2 independent base
    documents agree; **medium** = answered, all supported, single
    source; **low** = partially answered, any inferred or partially
    supported claim, or conflicting evidence; **none** = not in KB.
16. If finalize reports `gate_failures`, fix the named question
    records (missing gap, missing search record, one-sided conflict
    citation, unsupported claim) and re-run Step 5–6. Exit 1 means a
    partial set was written — improve it, do not ship it silently.

### Step 7 — Verify gate (mandatory before finishing)

17. Run:
    `python3 $TOOL verify --case /input/case.json --out-dir /app/output`
    It must print `SELF_CHECK: PASS`. Any FAIL names the exact
    defect; fix and re-run finalize + verify. If a FAIL is genuinely
    unfixable (e.g. a contract field the corpus cannot fill), the
    honest state is already recorded via `unfilled_contract_fields`
    and status 部分完成 — deliver that, with the limit named.

## Failure handling

- **Scan without text layer / unreadable file** → inventoried with
  its status, excluded from retrieval visibly, named in affected
  answers. Recover via Step 1.4 when extraction is possible; the
  recovery is recorded in `recovery_operations`.
- **Permission denied** → record path + error; never work around
  access controls; answers state the file was not searchable.
- **Empty corpus / empty directory** → deliver the inventory and
  not-in-KB verdicts with the empty searches shown; status 部分完成.
- **Version conflict** (note vs content, two "current" claims) →
  conflict record; present both labelled; no silent pick.
- **Retrieval returns nothing** → expansion pass, then one manual
  reformulation, both logged; still nothing → `not_in_kb` with
  queries shown.
- **Tool failure mid-run** → the provisional set from Step 0 plus
  whatever artifacts exist are the deliverable; state in
  `uncertainties` which step failed. Never claim a check that did
  not happen; if `check` cannot run, do Step 5 by hand (anchor
  resolution + verbatim quote + number presence + read-back) and
  say so in `evidence`.

## Worked example (sample corpus, verbatim commands)

The sample (constructed, labelled as such) is a 6-file corpus:
protocol v1 (120 samples, 25 °C), protocol v2 (150, 30 °C), a
byte-identical v2 copy, a results memo (148 processed, incubation
performed at 28 °C, p-values pending), a budget distractor, and a
scan stub without a text layer. Four questions cover direct,
multi-hop, not-in-KB and conflicting evidence.

```bash
SKILL_DIR=/skills/weekly-skill   # in this repo: the kb-qa directory
mkdir -p /tmp/kbqa-work/corpus /tmp/kbqa-work/out
cp $SKILL_DIR/sample/corpus/* /tmp/kbqa-work/corpus/
python3 -c "open('/tmp/kbqa-work/corpus/scanned_report.pdf','wb').write(b'%PDF-1.4\n% stub scan, no text layer\n')"
python3 $SKILL_DIR/kb_qa.py init --case $SKILL_DIR/sample/case.json --out-dir /tmp/kbqa-work/out
python3 $SKILL_DIR/kb_qa.py build --corpus /tmp/kbqa-work/corpus --manifest $SKILL_DIR/sample/manifest.json --out /tmp/kbqa-work/index.json
python3 $SKILL_DIR/kb_qa.py conflicts --index /tmp/kbqa-work/index.json
python3 $SKILL_DIR/kb_qa.py search --index /tmp/kbqa-work/index.json --query "What sample size does the current protocol specify" --question-id Q1 --expand --log /tmp/kbqa-work/out/qa-log.json
python3 $SKILL_DIR/kb_qa.py search --index /tmp/kbqa-work/index.json --query "How many samples were actually processed planned sample size" --question-id Q2 --expand --log /tmp/kbqa-work/out/qa-log.json
python3 $SKILL_DIR/kb_qa.py search --index /tmp/kbqa-work/index.json --query "p-value site comparison statistical significance" --question-id Q3 --expand --log /tmp/kbqa-work/out/qa-log.json
python3 $SKILL_DIR/kb_qa.py search --index /tmp/kbqa-work/index.json --query "incubation temperature performed degrees Celsius" --question-id Q4 --expand --log /tmp/kbqa-work/out/qa-log.json
python3 $SKILL_DIR/kb_qa.py check --index /tmp/kbqa-work/index.json --claims $SKILL_DIR/sample/answers.json
python3 $SKILL_DIR/kb_qa.py finalize --case $SKILL_DIR/sample/case.json --index /tmp/kbqa-work/index.json --answers $SKILL_DIR/sample/answers.json --qa-log /tmp/kbqa-work/out/qa-log.json --out-dir /tmp/kbqa-work/out
python3 $SKILL_DIR/kb_qa.py verify --case $SKILL_DIR/sample/case.json --out-dir /tmp/kbqa-work/out
```

Expected: build indexes 5 of 6 files (scan logged `no_text_layer`);
conflicts reports `degrees celsius` 25/28/30 as a conflict and
`samples` 120/148/150 as a planned-vs-actual stage contrast; check
supports all 6 claims (the synthesized "2 below planned" passes by
arithmetic re-derivation); finalize fills 6 of 7 contract fields
(`journal_submission_id` is deliberately unfillable → status
部分完成）; verify prints `SELF_CHECK: PASS`. Confidences: Q1 medium
(single source), Q2 high (protocol + memo agree), Q3 none, Q4 low
(conflicting evidence, presented with adjudication).

## Configuration

Adaptable per run, recorded in `result.json` evidence: chunk
granularity (paragraph default), BM25 evidence thresholds
(`--min-score`), version policy (latest-only default;
`--version all` for history questions), duplicate handling
(canonical-cite default), answer language (match the question),
checker overlap floor (`--min-overlap`). Configuration may tune
retrieval but never relaxes anchoring, verbatim quotes, the
not-in-KB rule, or the verify gate.

## Tool reference

`kb_qa.py` (stdlib-only, deterministic):

```
python3 kb_qa.py init     --case case.json --out-dir DIR
python3 kb_qa.py build    --corpus DIR --out index.json [--manifest manifest.json]
python3 kb_qa.py search   --index index.json --query "…" [--topk 5]
                          [--doc DOC_OR_ALIAS] [--version latest|all|2]
                          [--expand] [--question-id Q1] [--log qa-log.json]
python3 kb_qa.py check    --index index.json --claims answers.json
python3 kb_qa.py conflicts --index index.json
python3 kb_qa.py repair   --index index.json --recovered-dir DIR
                          [--alias-decisions decisions.json] --out index.json
python3 kb_qa.py finalize --case case.json --index index.json
                          --answers answers.json --qa-log qa-log.json --out-dir DIR
python3 kb_qa.py verify   --case case.json --out-dir DIR
```

Exit codes: 0 = ok/complete; 1 = checks failed or partial deliverable
written; 2 = bad input / output unwritable. The tool does the
mechanical layer (inventory, hashing, dedup, versioning, aliases,
BM25, coverage logging, conflict candidates, citation checking,
contract filling, gates); reading passages and judging support
remain the agent's job — the tool's verdicts are evidence, not the
answer.

## Honest limits

- The checker verifies presence and arithmetic, not semantic support:
  a claim can pass while misreading negation scope if numbers and
  quotes coincide. Step 5's read-back pass is therefore mandatory.
- Conflict candidates are mechanical (unit + context signature +
  stage markers): same-quantity phrasings with no shared signature
  token can be missed, and stage markers are lexical. Candidates
  require reading confirmation; absence of a candidate is not proof
  of consistency.
- BM25 is lexical: paraphrase-heavy questions can miss passages.
  Expansion harvests corpus terms from first-round hits, but recall
  on synonym-distant corpora is a real limit.
- Text extraction covers plain-text formats; PDFs/scans need a
  parser/OCR step before `repair` can index them. Until then they
  are recorded coverage gaps, never silently skipped.
- Version detection from filenames is a heuristic; manifest
  declarations override it, and chains the tool cannot justify are
  left unmerged for the agent to record as conflicts.
