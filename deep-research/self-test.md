# Self-test — deep-research-ledger

## v3 (current)

v3 moves transcription into the driver. `run-case` mines `/input`
materials mechanically (text/Markdown/JSON/CSV, PDF text layer via
zlib stream decoding, DOCX XML; unreadable files registered, never
skipped) and pre-fills the whole ledger: facet decomposition with
dependencies (explicit task questions first when present), per-SQ
screening protocols, record dispositions with reconciled counts,
verbatim-anchored evidence (quote = exact substring, locator =
file:line-range, direction/quality drafted from recorded signals),
source credibility classification, claim drafts with derived
strengths, adjudication skeletons from extracted condition
differences, a gap inventory derived from coverage states, and a
naive-baseline ablation. Facet sub-questions retrieve only
facet-bearing passages, so sub-questions no longer re-retrieve the
same generic evidence under new labels. `build` additionally
repairs bookkeeping mechanically (counts recomputed from records,
illegal claim labels downgraded to the derived legal label, missing
adjudications skeleton-filled, basis-less grades demoted; every
repair logged). Contract filling is two-level (alias table incl.
Chinese field names, then token overlap with CJK bigrams) over an
expanded pool (six required sections structured, claim backlink
chains, cross-source consistency matrix, ablation). The report
gains a claim→evidence→quote backlink table and a cross-source
consistency matrix. One gate refinement: an honest `unknown` claim
that names its `needed_evidence` stays listed in the anchor audit
but no longer blocks completion (it asserts no fact); unknown
claims without needed evidence still block. Claim backlink rate is
measured over factual (established/contested) claims.

### Real run — v3 truth suite (synthetic multi-source case)

```
$ python3 sample/selftest_v3.py
ALL PASS   (37 checks)
```

The suite builds a case in a temp dir: two consistent A-tier
papers, one A-tier paper contradicting under high-ionic-strength
effluent conditions, a mechanism preprint, a vendor claim, an
off-topic record, a byte-duplicate, and an unreadable PDF; the
contract mixes Chinese fields with one deliberately unfillable
field. Real derived outcomes: SQ1 conflicting (C1 contested,
adjudication names the ionic-strength condition difference), SQ2
thin_single_source (preprint only → C2 unknown), SQ3 conflicting,
SQ4 thin_single_source (C4 established on one high-quality A-tier
source, scope-bounded to pH 6.5), SQ5 gap inventory listing SQ1/SQ3
unresolved conflicts and SQ2/SQ4 single-source gaps. Screening:
8 records, 4 included, duplicate reuses the original source
registration, unreadable retained; per-SQ counts reconcile. Every
evidence quote verified as a verbatim substring of its source
material. Metrics: claim_backlink_rate 1.0, evidence_anchor_rate
1.0, 11 evidence entries, 5 claims, 2 adjudications, duplicate
retrieval steps 0. Ablation on the same evidence: naive baseline
answers 4 sub-questions with 0 conflicts detected and 4
overclaimed answers (answers on non-sufficient sub-questions);
full pipeline answers 2, detects 2 conflicts, screening
reconciled, 0 overclaimed. Chinese contract fields all filled;
only `journal_submission_id` unfilled, status honestly partial
with zero validation problems. Lazy path (run-case only) passes
verify; rebuilds are byte-identical; a corrupted ledger (illegal
established label, deleted adjudication, tampered screening
counts) is repaired by build with REPAIR lines logged and then
verifies PASS; platform-layout run from a foreign cwd via
absolute path passes.

### v3 honest limits

- Mining is pattern-based: decomposition facets, direction cues,
  quality signals and source-type signals are heuristics recorded
  with their bases in the ledger and listed in
  `review_checklist.md` for the agent to confirm or overturn. A
  direction cue can misread (e.g. "reduction" as the desired
  outcome); the checklist makes every such judgement auditable,
  not automatic.
- PDF extraction reads the text layer only (FlateDecode streams);
  scanned PDFs without a text layer are registered unreadable
  rather than OCR-guessed.
- Facet retrieval can miss facet evidence phrased without any cue
  term; the sub-question then honestly derives
  searched_no_evidence and the checklist flags it for agent
  review instead of borrowing generic evidence.
- The ablation baseline is a mechanical single-passage path on
  the same evidence pool, not the platform's base Agent; it
  proves the pipeline's structural gain (conflict detection,
  reconciliation, no overclaiming), not a case score.

## v2 records (retained)

v2 turns the v1 ledger checker into a full driver
(`research_ledger.py` modes `init` / `build` / `verify`, legacy
positional mode retained): contract injection from
`/input/case.json`, provisional artifact set before any research,
distinct-usable-source coverage, fixed source-credibility tiers,
screening-ledger reconciliation, mandatory conflict adjudication
records, claim strength derivation, unanchored-assertion audit,
tool-log validation, metrics, and hash-verified artifacts.

### Real run — worked example

```
$ python3 research_ledger.py build --case sample/case.json --ledger sample/ledger.json --tool-log sample/tool-log.jsonl --out-dir sample/out-v2
BUILD status=partial problems=0 unfilled=['journal_submission_id']
VERIFY integrity_pass=True
$ python3 research_ledger.py verify --case sample/case.json --out-dir sample/out-v2
VERIFY PASS (48/48)
```

The sample case deliberately contains one unfillable contract
field (`journal_submission_id`), so status is honestly `partial`
while artifact integrity passes. Coverage states match the planted
design (SQ1 sufficient / SQ2 conflicting / SQ3 thin_weak_only);
claim strengths derive as C1 multi_source_consistent, C2
conflicting, C3 weak_only; gaps: SQ2 unresolved_conflict, SQ3
weak_evidence_only. Metrics from the real run:
claim_backlink_rate 1.0, evidence_anchor_rate 1.0, records 10
(included 6), adjudications_complete 1, duplicate retrieval
steps 0, validation_problems 0. Proposal P1 inherits `contested`
from its weakest premise claim. Artifacts in `sample/out-v2/`
(result.json with all 10 contract fields present, report,
coverage, evidence matrix, screening ledger, metrics, tool log,
verification with SHA-256 hashes).

### Real run — truth suite

```
$ python3 sample/selftest_v2.py
31/31 passed
```

Coverage of the suite: planted states/strengths/gaps (T1);
same-source fragments demoted to thin_single_source and
single-source `established` blocked unless high-quality A/B-tier
with scope_bounded (T2); missing conflict adjudication blocked
(T3); screening arithmetic mismatch and reason-less exclusion
blocked (T4); unanchored assertion listed and quote-less evidence
blocked (T5); vendor-only (tier D) evidence cannot establish (T6);
inference on a contested premise blocked (T7); duplicate
retrieval counted and note-less failed tool step blocked (T8);
build/verify round trip, tampered report detected by hash (T9);
malformed ledger still delivers a field-complete partial set (T9);
init provisional set + platform-layout simulation from an
independent weekly-skill directory with a foreign cwd (T10);
byte-identical rebuilds (T11).

### v2 honest limits

- The driver checks structure, arithmetic and gate consistency. It
  cannot judge whether a `finding` faithfully paraphrases its
  `quote`, whether an adjudication is substantively right, or
  whether a credibility tier assignment matches the real source —
  anchors and mandatory basis fields make those judgements
  auditable, not automatic.
- Contract filling is semantic (exact → explicit `contract_values`
  → token mapping); a field with no honest source stays null and
  is named in `unfilled_contract_fields`.
- Retrieval itself (search engines, PDF parsing) remains the
  agent's runtime work; the driver validates the recorded protocol,
  screening ledger and tool log, and counts duplicate retrievals.
- Thresholds (usable = quality ≥ moderate and tier A/B;
  scope-bounded single-source exception) are declared rules, not
  statistical guarantees.

## v1 records (retained)

All outputs below are real runs of the v1 `research_ledger.py`
(stdlib only). Sample sources are synthetic, constructed to
exercise the ledger mechanics; they are labelled
"(synthetic sample)" in the sample itself and are not
presented as real literature. Note: under v2's stricter
credibility rules the v1 bad-sample probe now reports more
problems (9, including missing quotes/screening ledger) and its
state derives as thin_weak_only; the original planted defects
(unknown evidence citation, established-with-no-evidence) are
still caught with exit 1.

## Sample task

`sample/ledger.json` — research question: 磁性纳米颗粒吸附剂去除
水中磷酸盐的实际效果与适用边界是什么？ Three sub-questions
with a dependency chain (SQ2 depends on SQ1; SQ3 depends on
SQ1+SQ2), six sources, six evidence entries, three claims:

- SQ1 （受控条件下的去除效率与容量）: three supporting entries
  (high / moderate / moderate) → claim C1 `established`.
- SQ2 （真实水体基质中是否保持）: one high-quality contradicting
  entry (real effluent, 91% → 54%) vs one moderate supporting
  entry (lake water, single-ion) → claim C2 `contested`.
- SQ3 （再生循环稳定性）: search executed, only one low-quality
  vendor claim found → claim C3 `unknown`, gap classified
  `weak_evidence_only`.

## Real run — main sample

```
$ python3 research_ledger.py sample/ledger.json --out-dir sample/out
sub_questions=3 sources=6 evidence=6 claims=3
states={'conflicting': 1, 'sufficient': 1, 'thin_weak_only': 1}
gaps=1 problems=0 warnings=0
EXIT 0
```

Coverage derivation matches the planted design exactly:
SQ1 `sufficient`, SQ2 `conflicting`, SQ3 `thin_weak_only`
with gap basis "only low/unrated evidence; treat as open".
`sample/out/report.md` is the generated answer-first report:
C1/C2/C3 grouped by status with evidence ids, per-sub-question
evidence tables with verbatim quotes, a Conflicts section
naming E5 vs E4 and requiring adjudication prose before any
upgrade, the SQ3 gap with basis, and the full search log
(queries, stopping rules, hits/screened per sub-question).

## Real run — validation probe

`sample/ledger-bad.json` plants two claim defects: C1 cites a
nonexistent evidence id and is labelled `established`; C2 is
labelled `established` over one supporting + one contradicting
high-quality entry.

```
$ python3 research_ledger.py sample/ledger-bad.json --out-dir sample/out-bad
sub_questions=1 sources=1 evidence=2 claims=2
states={'conflicting': 1}
gaps=0 problems=3 warnings=0
PROBLEM: claim C1 cites unknown evidence ['E9']
PROBLEM: claim C1 is 'established' with no evidence
PROBLEM: claim C2 is 'established' but its evidence conflicts -- downgrade to 'contested' or adjudicate
EXIT 1
```

## Determinism and failure paths

- Re-run of the main sample into a fresh directory produced
  byte-identical `coverage.json` and `report.md` (`diff` clean).
- Non-JSON input → exit 2 with a parse error message.
- Missing input file → exit 2 with the OS error named.
- No output files are fabricated on failure: the script exits
  before writing when input cannot be read.

## Honest limits

- The script checks ledger structure and derives coverage
  states; it cannot judge whether a `finding` faithfully
  paraphrases its `quote`, or whether a quality grade is
  deserved. SKILL.md's verification pass (Step 8) covers that
  read-through; the checker's job is to make unanchored,
  unmapped, or over-labelled claims mechanically impossible
  to ship unnoticed.
- Coverage states count evidence entries. Two entries from
  the same source do not corroborate each other; SKILL.md
  requires this to be stated in claim text, and the
  `thin_single_source` state name keeps the distinction
  visible, but the script does not de-duplicate by source
  when deriving `sufficient` (≥2 entries with ≥1 usable).
  Reviewers should read the evidence table's Source column.
- Live search execution itself is out of the script's scope:
  the ledger records searches (queries, stopping, hits,
  screened) and the tool log records steps; running the
  searches is the agent's job under the Step-3 protocol.
