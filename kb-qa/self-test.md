# Self-test — research-kb-qa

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
