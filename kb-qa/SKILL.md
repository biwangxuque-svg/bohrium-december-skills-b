---
name: research-kb-qa
description: Answer questions from a research knowledge base (a file collection with duplicates, historical versions, aliases and mixed formats incl. PDF/DOCX/XLSX/PPTX) with quote-level grounding. One command (run-case) inventories and indexes the corpus, auto-applies supplied recovered texts and alias decisions, and mechanically drafts slot-aware per-question answers - a sentence settles an aspect only when it carries the requested value with a relation cue, affirmed polarity, and compatible stage/version - with document/version/locator anchors (page, table/row, sheet/row, slide), per-aspect status, direct answers mapped to claims, conflict adjudication with warrants, grounded follow-up suggestions, and a same-input baseline comparison. The agent then reviews the draft against a MISSING-item checklist and runs assemble, which repairs fixable gate failures and verifies the deliverable. Use when answers must be verifiable against a specific corpus rather than plausible.
---

# Research Knowledge-Base QA — 科研知识库问答

## Main path — 3 steps (do these first, in order)

### Step 1 — Run the one-command draft

```bash
python3 /skills/weekly-skill/kb_qa.py run-case --case /input/case.json --task /input/task.md --input-dir /input --out-dir /app/output --work-dir /app/work
```

This single command does all mechanical work and leaves a complete,
verified deliverable in `/app/output` even if you stop here:

- Discovers the corpus, manifest, questions and requested operations
  under `/input` (case.json / task.md are instructions; questions may
  be imperative task lines without "?", and operation requests such
  as "recover the scan and rebuild the index" are extracted as
  operations, not questions — the classification is recorded in the
  index).
- Inventories every file across six dimensions (file type, metadata
  fields with sources, directory hierarchy, duplicates by SHA-256 +
  normalized text, version chains with supersession edges and
  mechanical version diffs, permissions + provenance), extracts text
  from plain-text formats, HTML/XML, CSV (header=value rows), JSON
  (recursive records), PDF (operator-aware Tj/TJ parsing with
  kerning-aware joins, odd-length hex strings padded per spec,
  Flate/ASCII85/ASCIIHex stream decoding, block-scoped ToUnicode
  CMaps incl. array-form bfrange, page-ordered), DOCX
  (paragraphs, tables, footnotes, headers/footers), XLSX
  (sheet/row, data rows labelled `header=value` so bare numeric
  rows carry their quantity names), PPTX (slide) and ODT, and
  chunks text with stable
  anchors (`doc_id#pNNN`) plus locators (page, table/row, sheet/row,
  slide, json_path, line range). Unreadable files are recorded with
  reasons, never silently skipped. A duplicate copy (exact or
  normalized-text near-duplicate) is excluded from retrieval only
  while its canonical copy is actually searchable. Version
  filenames `protocol_v2`, `protocol_v2_final`, `协议第2版` and
  `协议v2` all parse into chains; when the newest chain member is
  unreadable, retrieval falls back to the newest readable version
  (searchable-latest) and the unreadable latest is named as a
  coverage limitation instead of producing a false not-in-KB.
- Auto-applies supplied recovery inputs (`recovered/` texts,
  `*_recovered.txt`) and alias decisions, recording every operation
  (`recovery_attempted`, `text_recovered`, `alias_resolved`,
  `index_rebuilt`) in the index and `result.json`.
- Scans for conflicts across numeric, date, status and categorical
  facts (same quantity, different values; planned-vs-actual stage
  contrasts kept separate; duplicate copies never count as
  independent sources; each conflict carries sides and adjudication
  hints). Facts cluster by quantity qualifier — the concepts
  modifying the value, minus unit/stage/subject concepts — so
  storage temperature 4 °C never merges into an incubation
  temperature conflict, while planned-vs-actual sample sizes still
  cluster as a stage contrast.
- For every question: plans it (type, version/stage policy,
  completeness sensitivity, aspects each with a requested slot —
  numeric value, status, entity, date, method, reason, list,
  comparison), then scores **every** sentence of every eligible
  document for each aspect. A sentence **settles** an aspect only
  with concept coverage ≥ 0.5 (≥ 2 concepts; CJK concept forms of
  length ≥ 2 match by substring, so 统计显著/样本量 are findable),
  an answer-bearing value for the slot whose unit fits the asked
  quantity family (a temperature value never settles a sample-size
  slot; years, date parts and 表3-style reference numbers are not
  values), a relation cue, affirmed polarity, and compatible
  stage/version. Polarity is scoped to the value-bearing
  comma/semicolon segment with proximity rules: "无菌条件下30°C"
  and "30 degrees showed no contamination" stay affirmed, "未达到
  30°C" and "was not 30" are negated; status values match
  longest-marker-first on word boundaries ("not available" →
  unavailable, "incomplete" → incomplete). When a sentence carries
  several values, the one closest to the asked concept is the
  answer value ("样本量为150例，孵育温度为30°C" answers 30 for
  temperature). A short value sentence inherits its chunk heading's
  concepts ("## 样本量 / 150例。"). Multi-quantity questions
  ("样本量和孵育温度分别是多少？") split into per-quantity
  aspects; leading context fragments ("根据现行协议") merge into
  their aspect instead of becoming aspects to settle. Topical
  sentences without the requested value never settle — they are
  cited as nearest evidence with `why_not_settle` reasons. Weak
  aspects trigger alias/co-occurrence reformulations, then an
  all-versions fallback labelled as history. Alias questions
  ("the current protocol") match the alias-resolved document by
  provenance. Verdicts are mechanical: **answered** (every aspect
  settled), **partially_answered** (some aspects settled, the gap
  names the rest), **not_in_kb** (no settling evidence — nearest
  evidence cited with why-not-settle reasons; a passage stating the
  value is not yet available is positive absence evidence),
  **conflicting_evidence** (both sides cited with provenance).
  List/all questions are downgraded when any file is unreadable,
  since an unreadable file cannot be proven irrelevant from its
  filename. Comparative questions gain a synthesized claim whose
  arithmetic the checker re-derives.
- Adjudicates conflicts only with a warrant the materials supply:
  an explicit correction/supersession marker settles it (governing
  claim flagged, warrant in `adjudication`); a stage contrast is
  presented with stage labels; single-base version discipline
  settles current-value questions; anything else stays unresolved
  and both sides are presented.
- Emits per question: a direct answer first (each sentence mapped
  to `claim_ids`), the aspect table (slot, status, answer value,
  nearest evidence), claims bound to verbatim quotes + locators,
  searches attempted, and grounded follow-up suggestions (each
  names the missing/conflicting aspect, the evidence seen, and the
  document that would settle it).
- Writes `/app/work/review_checklist.md` naming every MISSING item,
  then finalizes and verifies: `result.json` carries `case_id` +
  every `output_contract` field (filled from real artifact content
  via exact → alias (EN+ZH, incl. 哈希/权限/置信度/召回/定位/
  知识结构） → separator-insensitive squash (camelCase
  `directAnswers` hits `direct_answer`) → token-overlap tiers;
  unfillable fields stay `null`, are listed in
  `unfilled_contract_fields`, and force status 部分完成）, plus
  `answers.md`, `answers.json`, `kb-index.json`, `qa-log.json`,
  `citation-check.json`, `conflicts.json` and
  `baseline-comparison.json` (a naive all-versions top-coverage
  baseline on the same input vs the full pipeline: version/stage
  errors, conflict sides, false-answered, absence handling).

### Step 2 — Review the draft against the checklist

1. Read `/app/work/review_checklist.md` and `/app/work/answers.json`.
   Work through every MISSING item.
2. For each question, read the cited sentences against their claims
   and aspect slots: the checker verifies presence (anchors
   resolve, quotes verbatim, numbers present, computed arithmetic),
   you verify support — the value really answers the requested
   slot (a significance level is not a p-value), polarity/negation
   scope, planned-vs-actual stage, version. A claim the passage
   contradicts is a defect even if every number matches. Check the
   aspect table: a `weak`/`absent` aspect must stay unsettled
   unless you find settling evidence the scan missed (cite it).
   Check each adjudication warrant: governing claims need the
   correction/supersession passage actually cited. Check follow-up
   suggestions are grounded in the aspect table, not generic.
3. Edit `/app/work/answers.json` only where the draft is wrong or
   thin. Rules that keep the deliverable honest:
   - **Quotes stay verbatim** substrings of their cited chunks;
     every number in a claim must occur in a cited passage (or be
     arithmetically derivable from cited numbers, layer
     `synthesized`). Keep each citation's locator.
   - **Layers**: `stated` = passage says it; `synthesized` =
     combined/computed from ≥2 cited passages; `inferred` =
     reasoning beyond the text, premises cited, wording not
     outrunning them.
   - **Direct answers are derived**: `direct_answer` and
     `answer_sentences` are rebuilt from claims at assemble time —
     fix the claims, not the derived text.
   - **Versions never blend**: cite the latest version by default;
     history questions cite each version labelled. Two copies of one
     document are never two independent sources.
   - **Conflicts are shown**: both sides with provenance; adjudicate
     only where the materials themselves settle it and put the
     warrant in `adjudication`.
   - **Not in KB is an answer**: keep `verdict: not_in_kb`, name what
     is missing, cite the nearest evidence and say why it does not
     settle the question. Name unreadable files that could have
     affected the answer. Outside knowledge may gloss a term fenced
     as "(outside the corpus: …)" and never carries a citation.
   - Keep the corpus's own strength: hedges, conditions, sample
     sizes and units travel with the numbers they qualify.
   - If the question language differs from the corpus language, keep
     claim text in the corpus language (it is the quoted evidence);
     add your translation in a `translation` field on the claim —
     it is rendered in `answers.md` but never replaces the quote.
4. If an unreadable file (scan without text layer) might hold the
   answer and extraction tooling is available, extract its text into
   `/app/work/recovered/` (named after the original relative path,
   `.txt` suffix), then run:

   ```bash
   python3 /skills/weekly-skill/kb_qa.py repair --index /app/work/index.json --recovered-dir /app/work/recovered --out /app/work/index.json --log /app/work/recovery-log.json
   ```

   and re-run Step 1's `run-case` command to redraft on the repaired
   index. Never work around access controls; a permission-denied
   file stays a named coverage gap.

### Step 3 — Assemble and verify

```bash
python3 /skills/weekly-skill/kb_qa.py assemble --case /input/case.json --index /app/work/index.json --answers /app/work/answers.json --draft /app/work/draft-answers.json --out-dir /app/output
```

Assemble re-checks every claim, repairs fixable gate failures
honestly (drops unsupported claims, downgrades verdicts to what the
remaining evidence supports, adds counter-side claims to one-sided
conflicts, backfills missing search records by actually searching —
every repair is recorded), rebuilds derived fields (aspect table,
direct answers, follow-ups, baseline comparison) from the current
claims, computes confidence by written rules with an auditable
basis (**high** = answered, every aspect settled, every claim
supported, and independent sources agree on the same value or
settle distinct aspects of a multi-hop answer; **medium** =
answered, single source, or an adjudicated conflict with explicit
warrant; **low** = partially answered, inferred/partially-supported
claim, unresolved conflict, or relevant coverage gap; **none** =
not in KB), records your edits against the mechanical draft
(`change_records`), fills the contract, renders `answers.md`, and
runs the independent verify gate (incl. direct-answer, aspect,
locator, follow-up, baseline and operations gates). It must print
`SELF_CHECK: PASS`. Any FAIL names the exact defect; fix it in
`answers.json` and re-run assemble. If a FAIL is genuinely
unfixable (a contract field the corpus cannot fill), the honest
state is already recorded via `unfilled_contract_fields` and status
部分完成 — deliver that, with the limit named.

## Failure handling

- **Scan without text layer / unsupported binary** → inventoried with
  its status, excluded from retrieval visibly, named in affected
  answers; recover via Step 2.4 when extraction is possible.
  Supplied recovered texts are applied automatically in Step 1.
- **Permission denied** → path + error recorded; never work around
  access controls; answers state the file was not searchable.
- **Empty corpus** → inventory + not-in-KB verdicts with the empty
  searches shown; status 部分完成.
- **Version conflict** (note vs filename chain, two "current"
  claims) → conflict record; both sides presented labelled; no
  silent pick.
- **No questions found** in case.json/task.md/question files →
  run-case still delivers the inventory, conflicts and an honest
  partial result naming the missing questions; re-check where the
  case puts its questions before finishing.
- **Tool failure mid-run** → the provisional set written at run-case
  start plus whatever artifacts exist are the deliverable; state in
  `uncertainties` which step failed. Never claim a check that did
  not happen.

## Worked example (sample corpus, verbatim commands)

The sample (constructed, labelled as such) is a 6-file corpus:
protocol v1 (120 samples, 25 °C), protocol v2 (150, 30 °C), a
byte-identical v2 copy, a results memo (148 processed, incubation
performed at 28 °C, p-values pending), a budget distractor, and a
scan stub without a text layer. Four questions cover direct,
multi-hop, not-in-KB and conflicting evidence.

```bash
mkdir -p /tmp/kbqa-v4/input/corpus
cp /skills/weekly-skill/sample/corpus/* /tmp/kbqa-v4/input/corpus/
python3 -c "open('/tmp/kbqa-v4/input/corpus/scanned_report.pdf','wb').write(b'%PDF-1.4\n% stub scan, no text layer\n')"
cp /skills/weekly-skill/sample/case.json /tmp/kbqa-v4/input/case.json
cp /skills/weekly-skill/sample/manifest.json /tmp/kbqa-v4/input/manifest.json
printf '# Task\n\n## Questions\n\n1. What sample size does the current protocol specify?\n2. How many samples were actually processed, and how does that compare with the planned sample size?\n3. What was the p-value for the site comparison?\n4. At what temperature was incubation performed?\n' > /tmp/kbqa-v4/input/task.md
python3 /skills/weekly-skill/kb_qa.py run-case --case /tmp/kbqa-v4/input/case.json --task /tmp/kbqa-v4/input/task.md --input-dir /tmp/kbqa-v4/input --out-dir /tmp/kbqa-v4/out --work-dir /tmp/kbqa-v4/work
cat /tmp/kbqa-v4/work/review_checklist.md
python3 /skills/weekly-skill/kb_qa.py assemble --case /tmp/kbqa-v4/input/case.json --index /tmp/kbqa-v4/work/index.json --answers /tmp/kbqa-v4/work/answers.json --draft /tmp/kbqa-v4/work/draft-answers.json --out-dir /tmp/kbqa-v4/out
```

Expected: run-case indexes 5 of 6 files (scan logged
`no_text_layer`), drafts Q1 answered (150, v2), Q2 answered with a
synthesized "differ by 2" claim, Q3 not_in_kb citing "no p-values
are available yet" (the 0.05 significance level does not settle a
p-value slot), Q4 conflicting_evidence (30 planned vs 28
performed); finalize fills 6 of 7 contract fields
(`journal_submission_id` is deliberately unfillable → status
部分完成）; assemble prints `SELF_CHECK: PASS`. Confidences: Q1
medium (single source), Q2 high (protocol + memo settle distinct
aspects), Q3 none, Q4 low (unresolved conflict). The v4 truth
suite (`sample/selftest_v4.py`) additionally plants a correction
adjudication, a status conflict, a topical trap, a recovered scan,
DOCX/XLSX locators and a list downgrade, and asserts the baseline
comparison shows the naive baseline false-answering where the full
pipeline refuses. The v5 suite (`sample/selftest_v5.py`, 44/44)
plants the defect regressions: PDF TJ/hex/CMap/ASCII85 variants
(generated in a temp dir at runtime — the package ships no PDF),
polarity traps （无菌/未达到/was-not), status word order,
year/table-number false settles, multi-value direct answers, 分别
aspect splitting, heading-context values, XLSX header labelling,
storage-vs-incubation conflict separation, searchable-latest
fallback, and camelCase/Chinese contract fields.

## Tool reference

`kb_qa.py` (stdlib-only, deterministic). Main path: `run-case` →
review → `assemble`. Lower-level subcommands remain for targeted
work:

```
python3 kb_qa.py run-case --case case.json --task task.md --input-dir DIR --out-dir DIR --work-dir DIR
python3 kb_qa.py assemble --case case.json --index index.json --answers answers.json [--draft draft-answers.json] --out-dir DIR
python3 kb_qa.py init     --case case.json --out-dir DIR
python3 kb_qa.py build    --corpus DIR --out index.json [--manifest manifest.json]
python3 kb_qa.py search   --index index.json --query "…" [--topk 5] [--doc DOC_OR_ALIAS] [--version latest|all|2] [--expand] [--question-id Q1] [--log qa-log.json]
python3 kb_qa.py check    --index index.json --claims answers.json
python3 kb_qa.py conflicts --index index.json
python3 kb_qa.py repair   --index index.json --recovered-dir DIR [--alias-decisions decisions.json] --out index.json
python3 kb_qa.py finalize --case case.json --index index.json --answers answers.json --qa-log qa-log.json --out-dir DIR
python3 kb_qa.py verify   --case case.json --out-dir DIR
```

Exit codes: 0 = ok/complete; 1 = checks failed or partial deliverable
written; 2 = bad input / output unwritable. The tool does the
mechanical layer (discovery, inventory, extraction, dedup,
versioning, aliases, BM25 + concept expansion, slot-aware sentence
evidence, draft verdicts, conflict detection + adjudication,
citation checking, contract filling, repairs, baseline comparison,
gates); judging semantic support remains the agent's job — the
draft is evidence, not the final answer.

## Configuration

Adaptable per run, recorded in `result.json` evidence: chunk
granularity (paragraph default; CSV/JSON/XLSX record-level),
settling thresholds (concept coverage ≥ 0.5 with ≥ 2 concepts
matched, plus slot value + relation cue + affirmed polarity +
stage/version compatibility), version policy (latest-only default;
history questions use all versions), duplicate handling
(canonical-cite default, searchable-canonical rule), answer
language (match the question; claims stay quote-anchored in the
corpus language), checker overlap floor (`--min-overlap`).
Configuration may tune retrieval but never relaxes anchoring,
verbatim quotes, slot settling, the not-in-KB rule, or the verify
gate.

## Honest limits

- Draft claims are extractive: they quote the best settling
  sentences. Slot settling (value + relation + polarity +
  stage/version) removes the common false-settle traps, but the
  checker still verifies presence and arithmetic, not full semantic
  support — a claim can pass while misreading a subtle negation or
  qualifier. Step 2's read-back pass is therefore mandatory, and
  draft verdicts are provisional until reviewed.
- Retrieval is lexical (BM25 + stemming + a finite EN/ZH synonym
  table): paraphrase-heavy questions can still miss passages. The
  exhaustive sentence scan plus reformulations reduce the miss
  rate, but recall on synonym-distant corpora is a real limit; weak
  hits are surfaced as nearest evidence rather than hidden.
- Conflict detection covers numeric, date, status and categorical
  facts with mechanical clustering; candidates require reading
  confirmation, and absence of a candidate is not proof of
  consistency. Adjudication settles only on explicit
  correction/supersession, stage, or single-base version warrants.
- PDF extraction covers FlateDecode/ASCII85/ASCIIHex content
  streams with operator-aware Tj/TJ parsing and block-scoped
  ToUnicode CMaps, page-ordered; LZWDecode streams and image-only
  scans yield recorded coverage gaps, not text. DOCX reads
  paragraphs,
  tables, footnotes and headers/footers (no tracked changes);
  XLSX/PPTX/ODT extraction is cell/paragraph-level.
- Version detection from filenames is a heuristic; manifest
  declarations override it, and chains the tool cannot justify are
  left unmerged for the agent to record as conflicts.
