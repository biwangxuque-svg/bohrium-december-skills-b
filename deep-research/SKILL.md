---
name: deep-research-ledger
description: Conduct deep research on a concrete scientific question as an auditable, re-runnable process — decompose the question into independently searchable sub-questions with declared dependencies and evidence requirements, fix a retrieval/screening protocol per sub-question before seeing results, record every tool step, register every corpus record with an inclusion/exclusion disposition, collect evidence into a ledger where each entry is anchored to an exact source passage and graded against a fixed source-credibility standard, map every conclusion to its evidence with a derived strength label (multi-source consistent / single source / conflicting / weak only / inference), adjudicate conflicts explicitly instead of picking a side, and label each conclusion established, contested, or unknown with gaps tied to their retrieval basis. Use when a research task needs more than a one-shot answer and a reviewer must be able to re-run the path from question to conclusion.
---

# Deep Research — 深度研究（问题拆解 · 检索规划 · 证据台账）

## Runtime contract (read first)

- Inputs live under `/input/`: `case.json`, `task.md`, plus the
  material files they reference. Read the actual files; never infer
  content from file names or labels. The fixed cases are
  multi-source: a small set of actual sources/records, a concrete
  domain question, and explicit bounded proposal/constraint
  scenarios. Treat the provided corpus as the evidence universe
  unless the task explicitly grants live search; retrieved items
  enter the same ledger with their retrieval recorded.
- The Skill is installed at `/skills/weekly-skill`. Always call the
  driver by absolute path:
  `python3 /skills/weekly-skill/research_ledger.py <mode> ...`
- Work under `/app/work/`. Deliver under `/app/output/`:
  `result.json` (case_id + every `output_contract` field + status +
  evidence + uncertainties), `research-report.md`, `ledger.json`,
  `coverage.json`, `evidence-matrix.csv`, `screening-ledger.csv`,
  `metrics.json`, `tool-log.jsonl`, `verification.json`.
- **Never fabricate sources, passages, hit counts, or findings.**
  Coverage claims are bounded to the searched corpus and stated
  stopping rules. A partial result names its limits.

## The contract

1. **Decomposition before retrieval.** Sub-questions are searchable
   independently, declare dependencies, and each carries an
   `evidence_requirement` — what evidence would answer it.
2. **Protocol before results.** Per sub-question: sources, queries,
   inclusion/exclusion rules, stopping rule — written before results
   are examined. Mid-run changes are recorded with reasons and
   trigger re-screening.
3. **Every record has a disposition.** Every corpus record enters
   `records[]` as included / excluded / duplicate / unreadable with
   a reason code; screened = included + excluded must reconcile.
4. **Every finding is anchored.** Evidence entries carry source +
   locator + verbatim quote. No anchor, no evidence.
5. **Credibility is graded by a fixed standard** (table below), and
   coverage counts *distinct usable sources* — split passages from
   one paper never manufacture sufficiency.
6. **Every conclusion is mapped and strength-labelled.** Claims cite
   evidence ids; strength is derived (multi-source consistent /
   single source / conflicting / weak only / inference), and the
   established/contested/unknown label follows the ledger state.
7. **Conflicts are adjudicated, not averaged.** Both sides stay in
   the ledger; a structured adjudication record (condition
   differences, quality, comparability, residual uncertainty,
   settling evidence) is mandatory.
8. **Gaps carry their basis.** retrieval_gap / searched_empty /
   weak_evidence_only / single_source / unresolved_conflict, each
   with the evidence that would close it.
9. **The path is re-runnable.** Decomposition, protocol, tool log,
   screening ledger and every ledger edit are recorded; the driver
   re-derives coverage and verifies artifact integrity by hash.

## Source-credibility standard (fixed)

| Tier | Source types | Use |
|---|---|---|
| A | peer-reviewed primary study, meta-analysis, systematic review | can anchor established claims |
| B | curated dataset/registry, institutional report, preprint | usable; preprint needs corroboration for strong claims |
| C | narrative review, secondary reporting, conference abstract | corroboration only, never sole basis for a primary-effect claim |
| D | vendor/marketing claim, unsourced assertion | recorded, never usable as support |
| U | type not recorded | treated as not usable until classified |

Evidence quality (high/moderate/low/unrated) additionally grades fit
for the sub-question: design fit, condition match, data
completeness, reporting transparency — always with `quality_basis`.
"Usable" evidence = quality ≥ moderate AND tier A/B.

## Procedure (imperative; run in order)

### Step 0 — Write the provisional artifact set first

Run exactly:

```
python3 /skills/weekly-skill/research_ledger.py init --case /input/case.json --work-dir /app/work --out-dir /app/output
```

This inventories `/input`, creates `/app/work/ledger.json` and
`/app/work/tool-log.jsonl` if absent, and writes a
contract-complete provisional result set to `/app/output` (status
partial, unfilled fields named). From here on `/app/output` is
never empty; every later step only improves it.

### Step 1 — Fix the question, scope, and decomposition

Read `/input/task.md` and the material files. In
`/app/work/ledger.json` set: `research_question` verbatim,
`scope.in` / `scope.out`, and `sub_questions[]`. Split along the
load-bearing joints (object / mechanism / method / comparison /
conditions / time). Each sub-question MUST have: `id`, `question`,
`depends_on`, `evidence_requirement`, `needed_evidence`. Check:
every part of the original question is owned by ≥1 sub-question;
no two sub-questions retrieve the same evidence for the same
purpose; dependencies are acyclic (the driver validates this).

### Step 2 — Write the search protocol before searching

For each sub-question fill `search`: `sources`, `queries` (exact
strings), `inclusion_rules`, `exclusion_rules` (each decidable
from a record's fields), `stopping`. Set `executed: false` until
run. Order execution by dependencies; shared retrieval is done
once and logged with `serves` listing every consuming sub-question.

### Step 3 — Execute, log, and screen

Run searches/screening/parsing/calculation step by step. Append one
JSON line per step to `/app/work/tool-log.jsonl`:
`{seq, sub_question|serves, tool, params, result, status, note}`
with status ok / empty / error / retry / degraded. Empty results
are results — log them with their query. On tool error: log it,
retry once if transient, else leave the sub-question unsearched
(a retrieval gap, never "no evidence exists"). PDF/parse failure:
fall back to the text layer/metadata, mark locators coarse, record
the degradation.

Register every corpus record in `records[]` with `disposition`
(included / excluded / duplicate / unreadable), `reason_code`
(included, duplicate, out_of_scope, wrong_population, wrong_method,
no_relevant_evidence, unreadable, superseded_version,
insufficient_metadata, other+note) and the sub-questions it was
screened for. Set per-sub-question `hits / screened / included /
excluded` so screened = included + excluded reconciles. Register
every included source in `sources[]` with `source_type` (per the
credibility table), `credibility_basis`, identifier as provided —
never copy identity across sources.

### Step 4 — Extract evidence into the ledger

For each admissible passage add one `evidence[]` entry:
`{id, sub_question, source_id, locator, quote, finding, direction,
quality, quality_basis, conditions}`. `finding` states what the
passage shows in its own terms, numbers/units/conditions attached.
`direction`: supports / contradicts / mixed / descriptive, relative
to the sub-question. One passage may yield several entries (one
per sub-question); one entry never fuses two passages.

### Step 5 — Build, read the problems, fix them

Run exactly:

```
python3 /skills/weekly-skill/research_ledger.py build --case /input/case.json --ledger /app/work/ledger.json --tool-log /app/work/tool-log.jsonl --out-dir /app/output
```

The driver derives per-sub-question coverage states (sufficient /
conflicting / thin_single_source / thin_weak_only /
searched_no_evidence / not_searched) counting distinct usable
sources, validates every link, fills `result.json` from the case
`output_contract` (unknown fields stay null and are named in
`unfilled_contract_fields`), and writes the report, matrices and
metrics. Read every `PROBLEM:` line and fix the ledger — never
edit generated outputs by hand. Re-run build after each fix round.
Iteration rule: a finding may reopen a sub-question (add it or
amend the protocol with a recorded change + re-screening, then
search again). Termination: every sub-question is sufficient, or
conflicting with an adjudication record, or its gap is classified
with basis and its stopping rule has fired.

### Step 6 — Draft claims, adjudicate conflicts, bound proposals

Write `claims[]` per sub-question: `{id, text, sub_question,
evidence, status, claim_kind, scope, scope_bounded, uncertainty,
needed_evidence}`.

- `established` requires derived strength multi-source consistent,
  or a single high-quality A/B-tier source with `scope_bounded:
  true` and the scope stated. No live usable contradiction.
- `contested` requires usable evidence on both sides AND a
  `conflicts[]` adjudication record for that sub-question.
- `unknown` names `needed_evidence`.
- Inference claims (`claim_kind: inference`) list `premise_claims`
  and `reasoning`; they may be established only if every premise is
  established.
- Register every factual assertion destined for the report in
  `assertions[]` with its evidence ids; unanchored assertions block
  completion.
- For bounded proposal scenarios add `proposals[]`:
  `{id, text, supporting_claims, constraints, risks}`. A proposal
  inherits the weakest status among its supporting claims and may
  only use ledger evidence.
- Fill `limitations` and `uncovered_scope` explicitly.

Conflict adjudication record (one per conflicting sub-question):
`{id, sub_question, supporting_evidence, contradicting_evidence,
condition_differences, quality_comparison, comparability,
adjudication, residual_uncertainty, settling_evidence}`. Never
resolve by vote-counting or by dropping the weaker side.

### Step 7 — Final build and verify gate

```
python3 /skills/weekly-skill/research_ledger.py build --case /input/case.json --ledger /app/work/ledger.json --tool-log /app/work/tool-log.jsonl --out-dir /app/output
python3 /skills/weekly-skill/research_ledger.py verify --case /input/case.json --out-dir /app/output
```

Verify re-reads the delivered artifacts: contract fields present,
coverage recomputes identically, report carries every claim with
its label and all six required sections （问题拆解 / 检索覆盖 /
证据回链 / 冲突证据 / 综合结论 / 研究空白）, matrices match the
ledger row-for-row, status is honest, hashes match. Fix every FAIL
by fixing the ledger and rebuilding; ship only on `VERIFY PASS`.
Status semantics: `complete` = workflow complete (gaps honestly
classified are allowed); `partial` = problems, unfilled contract
fields, unsearched sub-questions, or missing adjudication;
`unable_to_judge` = searches executed but no usable evidence for
the main question.

### Step 8 — Worked example (runnable verbatim)

The bundled sample (synthetic, labelled as such) exercises the
full path — a sufficient sub-question, a conflicting one with
adjudication, and a weak-evidence-only gap:

```
python3 /skills/weekly-skill/research_ledger.py build --case sample/case.json --ledger sample/ledger.json --tool-log sample/tool-log.jsonl --out-dir sample/out-v2
python3 /skills/weekly-skill/research_ledger.py verify --case sample/case.json --out-dir sample/out-v2
```

Expected: `BUILD status=partial problems=0
unfilled=['journal_submission_id']` (the sample case deliberately
contains one unfillable field) and `VERIFY PASS (48/48)`. The
truth suite `sample/selftest_v2.py` (31 assertions) covers
same-source de-duplication, adjudication gating, screening
reconciliation, credibility tiers, inference gating, tamper
detection, malformed-input fallback, and a platform-layout
simulation. See `self-test.md` for recorded real outputs.

## Failure handling

- Search returns nothing → log the empty return with its query;
  broaden once per protocol (record the change); still empty →
  `searched_empty` gap with queries named.
- Tool error / rate limit / permission denied → log, retry once if
  transient, else mark the step failed and the sub-question
  unsearched; continue with other sub-questions; the failure lands
  in `uncertainties` via the gap basis.
- PDF/file parse failure → text layer/metadata fallback, coarse
  locators marked, unreadable records listed with disposition
  unreadable — never silently skipped.
- Evidence conflicts → Step 6 adjudication; the weaker side stays.
- Corpus too small / question unanswerable → deliver the
  decomposition, executed searches, screening ledger and `unknown`
  claims with gap bases; status partial or unable_to_judge.
- Budget pressure → stop at the next checkpoint: build + verify
  the ledger as-is and ship the honest partial state. The Step 0
  provisional set guarantees a deliverable exists at all times.
- Malformed ledger/tool-log input → build writes a field-complete
  partial set naming the read error; it never exits with zero
  artifacts while the output directory is writable.

## Ledger schema (summary)

Full template: `templates/ledger.template.json`. Top-level keys:
`research_question`, `scope{in,out}`, `sub_questions[]` (id,
question, depends_on, evidence_requirement, needed_evidence,
search{executed,sources,queries,inclusion_rules,exclusion_rules,
stopping,hits,screened,included,excluded,protocol_changes}),
`sources[]` (source_id, title, source_type, credibility_basis,
year, identifier, locator_scheme), `records[]` (id, source_id,
title, disposition, reason_code, reason_note, sub_questions),
`evidence[]` (id, sub_question, source_id, locator, quote, finding,
direction, quality, quality_basis, conditions), `claims[]` (id,
text, sub_question, evidence, status, claim_kind, scope,
scope_bounded, uncertainty, needed_evidence, premise_claims,
reasoning), `conflicts[]`, `assertions[]`, `proposals[]`,
`limitations`, `uncovered_scope`, `contract_values` (explicit
fills for contract fields the driver cannot derive), `change_log`.

Locators are whatever the material actually provides — paragraph
IDs, section numbers, table/figure numbers, or pages when a real
PDF page exists. Never convert one locator scheme into another.

## Configuration

Adaptable per run, recorded in the ledger: sub-question
granularity, whether live search is in scope, report language
(match the task). Configuration may narrow scope but never relaxes
anchoring (Step 4), claim–evidence mapping (Step 6), screening
reconciliation (Step 3), or gap-basis labelling.
