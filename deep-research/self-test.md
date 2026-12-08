# Self-test — deep-research-ledger

All outputs below are real runs of `research_ledger.py`
(stdlib only). Sample sources are synthetic, constructed to
exercise the ledger mechanics; they are labelled
"(synthetic sample)" in the sample itself and are not
presented as real literature.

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
