# Self-test — research-kb-qa

## v4 (2026-12-09 iteration; v3 attempt 151234 = 63.6667, three-version decline 67.33 → 65.0 → 63.67)

attempt 151234's `scoringDetails.summary` is again only the band
text ("Solid — refine for a more complete and rigorous solution"),
outcome partial; the raw-messages endpoint returns only our own
submission trace, no replay diagnosis. Platform max 71.6667.

**Version-comparison audit (conclusion).** v1 (67.33) was
agent-led semantic QA — question classification, multi-hop
decomposition, read-back semantic support, concise composed
answers; its weakness was delivery (script never read case.json or
wrote result.json, no provisional set, aliases unused, no
mechanical conflict/coverage/verify, no PDF extraction). v2 (65.0)
fixed delivery gates (provisional set, inventory/aliases/
supersession, search coverage, numeric conflicts, verbatim check,
finalize gates/confidence/contract, verify/repair) but fell
because the main path ran 17 steps with cross-code-block `$TOOL`
shell variables, all content was hand-written, contract filling
was English-only and narrow, and PDF/DOCX extraction was absent.
v3 (63.67) recovered delivery (one-command `run-case`, PDF/DOCX
extraction, sentence evidence, mechanical draft, two-tier
contract, auto-repairs) but introduced **semantic shallowness** —
the v4 diagnosis:

1. "Strong evidence" meant concept coverage only — no
   requested-slot/value/relation/polarity/stage/version check.
   Topical sentences settled aspects; extractive whole-sentence
   claims passed the presence checker, manufacturing false
   confidence while the core semantic-answering action was not
   executed.
2. Aspect splitting was crude; aspect status was best coverage
   only — no per-aspect answer value, missing reason, or
   why-nearest-evidence-doesn't-settle.
3. Retrieval scanned only top-8 chunks → sentences; no exhaustive
   sentence scan, no alias/entity expansion in the draft, no
   reformulation loop for weak aspects.
4. Conflicts were numeric-only; adjudication stayed generic
   ("confirm in review"); stage/version adjudication underused.
5. Confidence "high" counted distinct bases across all claims,
   not agreement on the same value.
6. Not-in-KB absence keyed to the head concept only; unreadable
   files did not downgrade completeness-sensitive answers; no
   follow-up suggestions.
7. Discovery missed imperative task lines without "?"; run-case
   never auto-applied supplied recovered texts/alias decisions;
   manifest accepted only JSON-dict form; doc_id collisions
   unhandled.
8. Extraction: PDF Tj/TJ only (no ToUnicode, no page locators);
   DOCX paragraphs only; no XLSX/PPTX/ODT; naive CSV split; JSON
   top-level only.
9. No same-input baseline comparison (rubric 增益可验证性 5 +
   创新证据 5 unaddressed); answers.md had no direct answer first;
   verify PASSed despite wrong verdicts.

**v4 changes** (restore depth, keep delivery): slot-aware settling
(concept coverage + slot value + relation cue + affirmed polarity
scoped to the value-bearing clause + stage/version compatibility;
p-value slots accept only explicit `p = …`, so a 0.05 significance
level no longer settles); exhaustive sentence scan with
alias/co-occurrence reformulations and an all-versions history
fallback; per-aspect results (slot, status, answer value, nearest
evidence with `why_not_settle`, searches attempted); conflicts
across numeric/date/status/categorical facts with adjudication
warrants (explicit correction → governing claim; stage contrast
labelled; single-base version discipline; else unresolved);
locators on every citation (page, table/row, sheet/row, slide,
json_path) with ToUnicode-aware PDF and DOCX-table/XLSX/PPTX/ODT
extraction; direct answers mapped to claim_ids and rebuilt at
assemble; confidence by auditable basis (high needs same-value
agreement or multi-hop aspect settlement); grounded follow-up
suggestions; same-input baseline comparison
(`baseline-comparison.json`); auto-applied recovery/alias
operations with records; imperative-line discovery; list/all
questions downgraded by any unreadable file; searchable-canonical
duplicate rule (a recovered copy is searched when its canonical
twin is unreadable); stemmer plural fix (temperatures →
temperature); contract `result_fields` list form accepted.

Real v4 runs (`sample/selftest_v4.py`, **22/22 passed**; v3 suite
**24/24**, v2 suite **34/34** — no regressions):

- **Truth set** (9 questions over a planted KB: protocol v1/v2,
  results memo, correction notice, status note, centrifuge budget
  trap, recovered scan + unrecovered broken scan, DOCX table,
  XLSX sheet): draft verdicts match exactly — Q1 answered
  (correction adjudicates 28 → governing 30, direct answer carries
  30 with claim mapping), Q2 conflicting_evidence (status
  completed vs pending, both sides cited), Q3 not_in_kb (budget
  passage topical but carries no centrifuge model/rotor speed —
  both aspects weak, nearest evidence cited), Q4 answered via
  alias "current protocol" → v2 value 30, Q5 answered from the
  auto-applied recovered scan (4 °C; `text_recovered` +
  `index_rebuilt` operations recorded), Q6 not_in_kb (absence
  statement; no p-value settle), Q7 partially_answered (list of
  incubation temperatures downgraded by unreadable broken_scan,
  named in the gap), Q8 answered citing the DOCX table (locator
  table 1 row 1), Q9 answered citing the XLSX (locator sheet
  Volumes row 2). Every claim citation carries a locator.
- **Follow-ups**: 5 grounded suggestions (evidence + expected
  settling document on each).
- **Contract**: Chinese fields 直接答案/追问建议/基线对比/来源清单/
  变更记录/方面覆盖 filled; only `journal_submission_id`
  unfilled → status 部分完成； `SELF_CHECK: PASS`.
- **Baseline comparison** (same input): naive baseline
  false-answered 4 questions and made 1 version error with 0
  absence handling; full pipeline 0 version errors, 2 absence
  cases handled, 4 conflict sides presented vs baseline 2,
  12 supported claims vs 9.
- **Determinism + platform layout**: rerun answers byte-identical;
  run-case PASS from a foreign cwd with relative paths.
- **Regressions caught and fixed during v4**: sentence-initial
  common words no longer count as entity answers; a supported
  absence claim no longer marks a not-in-KB aspect settled;
  checker presence alone no longer overrides a draft absent/weak
  aspect; stale direct answers are rebuilt after repairs drop
  claims.

v4 limits: settling is still lexical/slot-mechanical — subtle
negation or qualifier misreading can pass presence checks, so the
Step 2 read-back remains mandatory; synonym-distant paraphrases
can still miss and surface only as nearest evidence; conflict
clustering is mechanical (status/categorical subjects are
heuristic) and adjudication settles only on explicit warrants;
PDF extraction needs a text layer or ToUnicode-mapped operators
(image-only scans stay recorded gaps); XLSX/PPTX/ODT extraction is
cell/paragraph-level.

---

## v3 (2026-12-09 iteration; v2 attempt 151143 = 65.0, down from v1 67.33)

v2 attempt 151143's `scoringDetails.summary` is only the band text
("Solid — refine for a more complete and rigorous solution"), outcome
partial, no per-item diagnosis. Attribution from v2 code audit —
the same five failure modes as sibling v2 regressions:

1. **Main path too long**: Steps 0–7 (17 numbered steps); every
   question needed its own search commands and a hand-written
   `answers.json`. Under a 64-request budget the replay agent
   plausibly ran out mid-composition → partial outcome.
2. **Cross-code-block shell variables**: SKILL.md set
   `SKILL_DIR`/`TOOL` once and every later command used `$TOOL`;
   each fresh shell breaks the chain.
3. **Content entirely hand-written**: `init` wrote only a skeleton;
   no mechanical draft answers existed, so an agent that stopped
   early shipped near-empty products.
4. **Contract filling too narrow**: English substring aliases only,
   an 8-key value pool with no version-relations / duplicates /
   metadata / failures / operations content; plausible field names
   (`version_relations`, Chinese fields) stayed unfilled → partial.
5. **No PDF/DOCX extraction**: PDFs were recorded `no_text_layer`
   and left to manual repair, although the runtime contract states
   PDF parsing receives the actual PDF.

v3 changes: one-command `run-case` main path (discover corpus /
manifest / questions under the input dir → index with PDF
FlateDecode+Tj/TJ and DOCX paragraph extraction, CSV/JSON
record-level chunks, line-range anchors, mechanical version diffs
and a six-dimension metadata summary → sentence-level evidence with
concept expansion (light stemming + EN/ZH synonyms, CJK
synonym-term segmentation) → mechanical draft answers: extractive
claims bound to verbatim sentences, aspect-level verdicts
(answered / partially_answered / not_in_kb with nearest evidence /
conflicting_evidence with both sides), absence-evidence override
("no p-values yet" beats topical method sentences), synthesized
comparison claims with re-derived arithmetic → review checklist
naming every MISSING item → finalize + verify). `assemble`
re-finalizes after agent edits with honest auto-repairs (drop
unsupported claims, downgrade verdicts, add counter-side claims,
backfill search records) and `change_records` diffing against the
draft snapshot. Contract filling is two-tier (EN+ZH aliases,
longest-needle-first, then token overlap incl. CJK bigrams with
generic tokens excluded) over a content-embedded value pool
(version_relations, duplicates, metadata, failures, recovery,
operations, question-coverage reconciliation). Conflict linkage
and the one-sided-conflict gate are precision-gated (≥2 concepts
and ≥ half of question concepts per fact, ≥2 distinct values).
SKILL.md rewritten as a 3-step main path with absolute paths and
zero shell variables.

Real v3 runs (`sample/selftest_v3.py`, **24/24 passed**; v2 suite
still **34/34**):

- **Lazy-agent main path** (run-case only, platform-shaped input:
  10 questions in task.md, corpus incl. generated text-layer PDF +
  DOCX + stub scan): `SELF_CHECK: PASS`; draft verdicts match the
  truth set exactly — Q1 answered, Q2 answered with synthesized
  "differ by 2" claim, Q3 not_in_kb (absence passage cited), Q4
  conflicting_evidence (28 performed vs 30 planned, superseded 25
  noted as history), Q5 partially_answered (sample size settled,
  p-value absent), Q6 answered via synonyms (specimens/latest/
  require → 150), Q7 answered via Chinese question （现行协议规定的
  样本量 → 150), Q8 answered citing the PDF, Q9 answered citing the
  DOCX (5 mg/L), Q10 not_in_kb with nearest evidence (centrifuge
  budget passage) and named missing aspects.
- **Grounding**: all 16 draft claims `supported` (extractive
  verbatim quotes; decimal-safe sentence splitting keeps "0.05"
  intact).
- **Contract**: 11 of 12 fields filled incl. Chinese fields
  （版本关系/重复文件/文件清单/操作日志/检索覆盖/引用核验/冲突记录/
  失败与恢复/缺口说明/问答结果/元数据） with embedded content;
  `journal_submission_id` honestly unfilled → status 部分完成；
  question-coverage counts conserve (10 dispositions).
- **Index**: PDF indexed via content-stream extraction; version
  diff v1→v2 records samples 120→150 as a changed numeric fact.
- **Assemble/repair**: a planted unsupported claim (fabricated
  quote) is dropped by repair, Q1 stays answered, verify PASS;
  `change_records` tracks the agent's gap edit.
- **Determinism + platform layout**: rerun drafts byte-identical;
  package copied to an independent skill directory, run-case and
  assemble run from a foreign cwd in fresh shells — PASS.
- **Worked example** (SKILL.md commands verbatim on the sample):
  Q1 answered/medium, Q2 answered/high with synthesized claim, Q3
  not_in_kb/none, Q4 conflicting_evidence/low; 6 of 7 contract
  fields filled; `SELF_CHECK: PASS`.

v3 limits: draft claims are extractive sentences — semantic support
(negation scope, planned-vs-actual reading) still needs the Step 2
read-back; retrieval is lexical (BM25 + stemming + finite synonym
table), so synonym-distant paraphrases can miss and surface only as
nearest evidence; PDF extraction covers FlateDecode Tj/TJ streams
(image-only scans remain recorded gaps); DOCX reads paragraph text
only; conflict candidates remain mechanical and precision-gated,
requiring reading confirmation.

---

## v2 (2026-12-08 iteration; v1 attempt 150858 = 67.33)

v1 weaknesses found against the rubric: the script never read
`case.json` and never wrote `result.json` (contract completeness
depended on the replay agent hand-assembling fields); no provisional
deliverable or fallback set (a bad corpus path exited 2 with zero
products); SKILL.md was prose, not imperative commands with exact
paths; aliases were recorded but never used in retrieval; no
mechanical conflict detection; citations were checked for numbers and
overlap but quotes were never verified verbatim; no per-question
retrieval-coverage record (searched/excluded docs with reasons); no
claim layering (stated/synthesized/inferred) or written confidence
grading; no recovery/index operations for unreadable files; no final
verify gate.

v2 changes: `init` writes a contract-complete provisional set before
any work; `build` parses administrative version notes into
supersession edges (note-vs-chain disagreements become version-conflict
records), extracts title/author/date metadata with sources, and builds
an alias map used by `search --doc`; `search --expand --log` records
coverage (docs searched, docs excluded with reasons, hits, expansion
terms); `conflicts` mechanically groups numeric facts by quantity key
+ context signature + stage (planned/actual), excluding duplicate
copies as non-independent; `check` verifies verbatim quotes, emits an
explicit unanchored-claims list, and re-derives computed numbers for
synthesized/inferred claims arithmetically; `finalize` validates
verdict gates (answered ⇒ all claims supported; not-in-KB ⇒ gap +
search record; conflict ⇒ both sides cited or adjudication),
computes confidence by written rules (high/medium/low/none), fills
every `output_contract` field from the artifacts (unfillable fields
stay null, are listed, and force status 部分完成）, and renders
`answers.md`; `verify` independently re-checks the deliverable set;
`repair` merges recovered text for unreadable files and records each
operation with before/after status and hashes. SKILL.md rewritten as
imperative Step 0–7 with exact commands and a verbatim worked example.

Real v2 runs (`sample/selftest_v2.py`, **34/34 passed**):

- **Init**: provisional `result.json` carries all 7 sample contract
  keys, all listed unfilled; skeleton artifacts exist.
- **Build**: alias `current protocol` → `protocol_v2.md`;
  supersession edge v2→v1 parsed from the manifest note; metadata
  title/author/date extracted; rebuild byte-identical.
- **Search**: Q1 top hit `protocol_v2.md#p002`; coverage record names
  exclusions (`protocol_v1.md` superseded_version,
  `protocol_v2_copy.md` duplicate_of, `scanned_report.pdf`
  not_indexed:no_text_layer); `--doc "current protocol"` resolves
  through the alias map; Q3 reaches the "no p-values are available
  yet" passage.
- **Conflicts**: `degrees celsius` 25/28/30 conflict across v1/v2/memo
  (duplicate copy excluded); `samples` 120/148/150 classified
  stage_contrast (planned vs actual), not a conflict; per-site counts
  separated as `samples per site` 40/50.
- **Check**: all 6 sample claims supported; the synthesized "2 below
  the planned 150" passes by arithmetic re-derivation (150−148);
  an altered quote fails the verbatim check; dangling-anchor and
  uncited claims land in `unanchored_claims`.
- **Finalize/verify**: 6 of 7 contract fields filled,
  `journal_submission_id` honestly unfilled → status 部分完成，
  gate failures empty; confidences Q1 medium / Q2 high / Q3 none /
  Q4 low by rule; `SELF_CHECK: PASS`; tampering a claim number to 999
  makes verify FAIL. Lazy-agent run (init only) still leaves a full
  artifact set and verify names the failures; finalize without an
  answers file writes a partial set instead of crashing.
- **Repair**: supplying recovered text for `scanned_report.pdf`
  records a `text_recovered` operation (before/after status, SHA-256,
  chunks added) and the scan becomes searchable.
- **Platform layout**: package copied to an independent skill
  directory, build run from a foreign cwd with SKILL.md's commands —
  PASS. v1 claims regression unchanged (c1/c2 supported, c3/c4
  partially_supported, c5 unsupported).

v2 limits: conflict candidates are mechanical (unit + signature +
stage markers) and need reading confirmation; stage markers are
lexical; contract filling maps by field-name semantics (exact →
alias → ≥2-token overlap), so a semantically foreign field name
stays honestly unfilled; the checker still verifies presence and
arithmetic, not semantic support — the read-back pass remains
mandatory.

---

## v1 record (kept)

Sample corpus and questions are constructed for this test (labelled
as such; they are not platform case material). All outputs below are
real runs of `kb_qa.py` against that sample. Full JSON artifacts are
in `sample/out/`.

## Sample corpus (`sample/corpus/`, 6 files)

| File | Role in the test |
|---|---|
| `protocol_v1.md` | Superseded protocol: sample size 120, incubation 25 °C |
| `protocol_v2.md` | Current protocol: sample size 150, incubation 30 °C |
| `protocol_v2_copy.md` | Byte-identical copy of v2 (exact duplicate) |
| `results_memo.md` | Reports 148 processed; incubation actually 28 °C (thermostat fault); p-values pending |
| `budget_notes.txt` | Distractor (centrifuge budget) |
| `scanned_report.pdf` | Stub scan with no text layer (unreadable) |

`sample/manifest.json` supplies provenance and administrative
version notes ("v2 supersedes v1, lab meeting 2026-11-02").

## Build (real output)

```
$ python3 kb_qa.py build --corpus sample/corpus --manifest sample/manifest.json --out sample/out/index.json
{"files_seen": 6, "indexed": 5, "unreadable_or_empty": 1, "chunks": 14}
exact duplicate groups: 1; near duplicate groups: 1; version chains: 1
log: scanned_report.pdf: no_text_layer
```

Inventory facts from `sample/out/index.json`: version chain
`protocol` = v1 → v2 with `protocol_v2.md` marked latest;
`protocol_v2_copy.md` recorded as `duplicate_of: protocol_v2.md`;
`scanned_report.pdf` status `no_text_layer` with the recovery
instruction recorded; every document carries sha256, size,
permission bits, directory, file type and manifest provenance.
Rebuilding produces a byte-identical index (verified by diff).

## Retrieval (real outputs, `sample/out/search-q*.json`)

- **Q1 "What sample size does the current protocol specify?"** —
  verdict `evidence_found`; top hit `protocol_v2.md#p002`
  (version 2, latest), score 3.2722. The superseded v1 and the
  duplicate copy are excluded by default.
- **Q2 "How many samples were actually processed, and how does
  that compare with the planned sample size?"** — multi-hop:
  hits include both `protocol_v2.md#p002` (planned 150) and
  `results_memo.md#p001` (148 processed), so both hops land on
  cited passages.
- **Q3 "What was the p-value for the site comparison?"** —
  verdict `weak_evidence` (best score 0.8114, coverage 0.333).
  The top passage is the memo's "Final statistical testing is
  pending … no p-values are available yet" — positive evidence
  that the value is not in the knowledge base.
- **Q4 "At what temperature was incubation performed?"** — two
  hits returned: memo (28 °C, performed) ranked above protocol
  v2 (30 °C, planned). Both are evidence; they conflict as
  planned-vs-actual and must both be presented.
- With `--version all`, "planned sample size" returns v1
  (4.3191) slightly above v2 (4.1454) — stale versions can win on
  term frequency, which is why latest-only is the default and
  all-version hits must carry version labels.

## Example answers (composed per SKILL.md Steps 5–7)

**Q1 — answered.** The current protocol specifies a planned
sample size of 150 samples (50 per site)
[`protocol_v2.md#p002`, v2]. The superseded v1 specified 120
[`protocol_v1.md#p002`, v1]; v2's revision note attributes the
increase to the pilot variance estimate.

**Q2 — answered (two hops).** 148 samples were collected and
processed [`results_memo.md#p001`], against a planned 150
[`protocol_v2.md#p002`, v2] — two samples from site B were lost
in transit [`results_memo.md#p001`].

**Q3 — not in knowledge base.** No p-value is recorded. The memo
states final statistical testing is pending and no p-values are
available yet [`results_memo.md#p003`]; the protocol specifies
only the planned test and significance level
[`protocol_v2.md#p003`, v2]. Missing: the completed analysis
results. (Coverage note: `scanned_report.pdf` has no text layer
and could not be searched.)

**Q4 — conflicting evidence.** The protocol specifies incubation
at 30 °C [`protocol_v2.md#p002`, v2]; the results memo reports
incubation was performed at 28 °C because the incubator
thermostat faulted, with the affected batch repeated
[`results_memo.md#p002`]. Planned 30 °C vs performed 28 °C —
presented as planned-vs-actual, not averaged.

## Citation check (real output, `sample/out/check-claims.json`)

Five claims checked, exit code 1:

- `c1` "current protocol specifies 150" → **supported**
  (overlap 0.625, number 150 present).
- `c2` "148 samples were collected and processed" →
  **supported** (overlap 1.0).
- `c3` "site comparison reached p = 0.01" →
  **partially_supported**, flagged: number `0.01` not in the
  cited passage; overlap 0.29. This is the fabricated-result
  pattern the checker exists to catch.
- `c4` "Incubation was performed at 30 °C" citing the memo →
  **partially_supported**, flagged: number `30` absent from the
  cited passage (the memo says 28). Catches planned-vs-actual
  citation confusion mechanically.
- `c5` claim citing `budget_notes.txt#p999` → **unsupported**:
  anchor does not resolve.

## Limits (stated, not hidden)

- The checker verifies presence (anchors, numbers, term overlap),
  not semantic support: a claim can pass while misreading negation
  scope or planned-vs-actual status if the numbers coincide.
  SKILL.md Step 6 therefore mandates a read-back pass after the
  mechanical check.
- BM25 is lexical: paraphrase-heavy questions can miss relevant
  passages. The procedure compensates with query reformulation
  using corpus terminology and per-sub-question evidence judging,
  but recall on synonym-distant corpora is a real limit.
- The tool extracts text only from plain-text formats. PDFs and
  scans need an extraction step (parser/OCR) before `build`;
  until then they are recorded as coverage gaps, never silently
  skipped.
- Version detection from filenames (`_v2`, `(2)`, `_copy`) is a
  heuristic; manifest declarations override it, and chains the
  tool cannot justify are left unmerged for the agent to record
  as conflicts.
