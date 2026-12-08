---
name: deep-research-ledger
description: Conduct deep research on a concrete scientific question as an auditable, re-runnable process — decompose the question into independently searchable sub-questions with declared dependencies, plan retrieval per sub-question (sources, queries, stopping rules, screening rules fixed before results are seen), record every tool step with parameters and returns, collect evidence into a ledger where each entry is anchored to an exact source passage and graded for quality with a stated basis, map every conclusion sentence to its evidence entries, present conflicting findings with an explicit adjudication attempt instead of picking a side, and label each conclusion established, contested, or unknown with research gaps tied to their retrieval basis. Use when a research task needs more than a one-shot answer and a reviewer must be able to re-run the path from question to conclusion.
---

# Deep Research — 深度研究（问题拆解 · 检索规划 · 证据台账）

## Runtime contract (read first)

- Inputs live under `/input/`: `case.json`, `task.md`, plus the
  material files they reference (source papers, records,
  datasets, protocol/constraint files). Read the actual files;
  never infer content from file names or labels. The fixed
  cases for this challenge are multi-source: a small set of
  actual sources/records, a concrete domain question, and
  explicit bounded proposal/constraint scenarios. Treat the
  provided corpus as the evidence universe unless the task
  explicitly grants live search; when live search is used,
  every retrieved item enters the same ledger as provided
  items, with its retrieval recorded.
- Work under `/app/work/`. Deliver under `/app/output/`:
  - `result.json` — `case_id` + every field the case's
    `output_contract` requires + `status`, `evidence`,
    `uncertainties`
  - `research-report.md` — answer-first report: conclusions
    labelled established / contested / unknown, per-sub-question
    evidence tables, conflicts with adjudication, research gaps
    with their basis, methods (search log), limitations
  - `ledger.json` — the research ledger (schema below): the
    single source of truth from which the report is derived
  - `coverage.json` — output of `research_ledger.py` run on
    the final ledger (coverage states, claim validation)
  - `evidence-matrix.csv` — one row per evidence entry
    (sub-question, source, locator, finding, direction,
    quality, conditions)
  - `tool-log.jsonl` — one JSON object per tool/search step:
    step id, sub-question, tool, parameters, return summary,
    status (ok / empty / error / retry), timestamp or sequence
- Write a provisional `result.json` early (case_id + contract
  fields + status + the decomposition), then improve.
  **Never fabricate sources, passages, hit counts, or
  findings.** Do not claim global completeness, novelty, or
  completed experiments the materials do not show: coverage
  claims are bounded to the searched corpus and stated
  stopping rules. A partial result names its limits.

## The contract

1. **Decomposition before retrieval.** The research question
   is split into sub-questions that can each be searched
   independently, with dependencies declared. A sub-question
   is a question with an evidence requirement, not a keyword
   list: it names the object, mechanism or comparison, the
   conditions that matter, and what kind of evidence would
   answer it.
2. **Protocol before results.** For each sub-question the
   search plan — sources, query forms, inclusion/exclusion
   (screening) rules, stopping rule — is written down before
   its results are examined. Rules changed mid-run are
   recorded as changes with reasons, never silently edited.
3. **Every finding is anchored.** Evidence entries carry
   `source_id` + locator (paragraph/section/table/figure as
   the material provides) + a short verbatim quote. A finding
   without an anchor is an opinion and does not enter the
   ledger as evidence.
4. **Every conclusion sentence is mapped.** Each claim lists
   the evidence entry ids it rests on. Claims are labelled
   `established` (supporting evidence of usable quality, no
   live conflict), `contested` (credible evidence on both
   sides), or `unknown` (evidence insufficient). The label
   follows the ledger state, not the writer's confidence.
5. **Conflicts are adjudicated, not averaged.** When sources
   disagree, both sides stay in the ledger with conditions
   attached; the report attempts adjudication (condition
   differences, quality, recency, measurement comparability)
   and states what would settle it. "尚存争议" without the
   two sides and their conditions is a defect.
6. **Gaps carry their basis.** A research gap is labelled by
   how it was established: `retrieval_gap` (not yet
   searched), `searched_empty` (searched under the stated
   protocol, nothing admissible found), `weak_evidence_only`,
   or `single_source`. A gap claimed from an unsearched
   sub-question is a retrieval gap, not a field gap.
7. **The path is re-runnable.** Decomposition tree, queries,
   screening decisions, tool parameters and returns, and
   every ledger edit are recorded so another agent can
   reproduce the route from question to conclusion.

## Procedure

### Step 1 — Fix the question and scope

From `task.md` and `case.json`, write down: the research
question verbatim, the decision or judgement it serves, scope
in/out (objects, settings, time range, evidence types), and
any bounded proposal/constraint scenario the case defines
(e.g. "recommend within these constraints"). Proposals are
bounded: a recommendation may only use evidence in the ledger
and must name the constraints it respects and the evidence
gaps that limit it.

### Step 2 — Decompose into sub-questions

Split the question along its load-bearing joints: object /
mechanism / method / comparison / conditions / time. Each
sub-question gets: `id` (SQ1…), the question, `depends_on`
(sub-questions whose answers change how this one is searched
or interpreted), and an evidence requirement ("what would
answer this: e.g. controlled comparisons under stated
conditions"). Check the decomposition: every part of the
original question is owned by ≥1 sub-question; no two
sub-questions would retrieve the same evidence for the same
purpose (merge or differentiate them); dependencies form no
cycle. Record the tree in the ledger; `research_ledger.py`
validates the dependency structure.

### Step 3 — Write the search protocol per sub-question

For each sub-question, before searching: sources to use
(provided corpus sections, databases if live search is
granted), query forms (exact strings/field limits where
applicable), inclusion/exclusion rules (study type,
conditions, date, language — each rule decidable from a
record's fields), and a stopping rule (e.g. "two consecutive
rounds add no admissible item", "corpus exhausted for
condition X"). Order execution by dependencies: prerequisite
sub-questions first; independent ones may run in parallel.
Shared retrieval across sub-questions is done once and
reused — the tool log shows which sub-questions consumed
each retrieval.

### Step 4 — Execute and log every step

Run searches/screening/parsing/calculation step by step.
Each step appends one line to `tool-log.jsonl`: what was
called, with what parameters, what came back (counts,
identifiers), status. Empty results are results: log them
with the query that produced them. On tool error, timeout,
or rate limit: log the failure, retry once with recorded
parameter changes if the failure looks transient, otherwise
mark the affected sub-question's search `executed: false`
with the failure named — a failed search is a retrieval
gap, never "no evidence exists". PDF/parse failures: fall
back to whatever text layer or metadata the material
provides, mark affected locators as coarse (section-level),
and record the degradation.

Screen retrieved items against the Step-3 rules; record
screened counts and exclusion reasons in aggregate (per
rule). Items excluded by a rule changed mid-run trigger a
protocol-change record and re-screening of already-screened
items under the new rule.

### Step 5 — Extract evidence into the ledger

For each admissible source passage, add an evidence entry:
`{id, sub_question, source_id, locator, quote, finding,
direction, quality, quality_basis, conditions}`.

- `finding` states what the passage shows, in the passage's
  own terms, with numbers/units/conditions attached.
- `direction` is relative to the sub-question:
  `supports` / `contradicts` / `mixed` / `descriptive`.
- `quality` grades the evidence for this sub-question
  (design fit, sample/replication, condition match,
  reporting completeness): `high` / `moderate` / `low` /
  `unrated`, always with `quality_basis` naming the reason.
  A vendor claim without data is `low`; a review's summary
  is at most `moderate` for a primary-effect question.
- One passage may yield several entries (different
  sub-questions); one entry never fuses two passages.
- Register every source in `sources[]` with its own
  identity (title/DOI as provided; never copied across
  sources).

### Step 6 — Coverage check and iteration

Run `python3 research_ledger.py ledger.json --out-dir /app/work/ledger-check`.
It derives per-sub-question coverage states (`sufficient`,
`conflicting`, `thin_single_source`, `thin_weak_only`,
`searched_no_evidence`, `not_searched`), validates claim
links, and flags dependency/search-log problems.

Iteration rule: findings may reopen a sub-question (e.g. a
conflict reveals a missing condition split). Reopening means:
add the new sub-question or amend the protocol with a
recorded change, search again under the amended protocol,
and re-run the ledger check. Termination: every
sub-question is `sufficient` or `conflicting` with an
adjudication attempt recorded, or its gap is classified with
basis and the stopping rule has fired; or the execution
budget is near its limit — then deliver the honest partial
state. Do not keep searching past a fired stopping rule for
marginal items.

### Step 7 — Draft claims and adjudicate conflicts

Write claims per sub-question, each with `evidence` ids and
a status label justified by the ledger state:

- `established` requires ≥1 usable-quality supporting entry
  and no live contradiction among cited evidence. The ledger
  checker rejects `established` over conflicting or
  low-only evidence — fix the claim or the adjudication,
  never the checker.
- `contested` requires both sides cited. Write the
  adjudication attempt: do conditions differ (matrix, pH,
  population, dose)? Does one side's method fit the
  sub-question better? Are the numbers comparable (units,
  baselines, denominators)? State the residual disagreement
  and the specific evidence that would settle it.
- `unknown` states what is missing and what search or study
  would supply it.

For bounded proposal scenarios: each proposal element cites
its claims, names the constraints applied, and inherits the
weakest label among its supporting claims (a proposal resting
on a contested claim is presented as conditional).

### Step 8 — Assemble the report and verify

1. Generate the skeleton: `research_ledger.py` writes
   `report.md` (answer-first claims by status, evidence
   tables with quotes, conflicts, gaps with basis, search
   log). Edit it into `research-report.md`: add the
   adjudication prose, the synthesis across sub-questions,
   and the limitations. Do not edit numbers away from the
   ledger; if the ledger changes, regenerate.
2. Export `evidence-matrix.csv` from the ledger (one row
   per evidence entry).
3. Verification pass: every claim in the report appears in
   the ledger with the same label; every number in the
   report matches its evidence entry; every cited source
   exists in `sources[]`; the six required points are all
   present （问题拆解 / 检索覆盖 / 证据回链 / 冲突证据 /
   综合结论 / 研究空白）.
4. `result.json`: `case_id`, all `output_contract` fields,
   `status` （成功 / 部分完成 / 无法判断 / 失败 with reason),
   `evidence` (ledger-check output summary + tool-log
   pointer), `uncertainties` (contested claims, gaps,
   degraded steps).

## Ledger schema

```json
{
  "research_question": "…",
  "scope": {"in": ["…"], "out": ["…"]},
  "sub_questions": [
    {"id": "SQ1", "question": "…", "depends_on": [],
     "search": {"executed": true, "sources": ["…"],
       "queries": ["…"], "stopping": "…",
       "hits": 41, "screened": 9}}
  ],
  "sources": [
    {"source_id": "S1", "title": "…", "kind": "primary-study",
     "year": 2023, "locator_scheme": "paragraph"}
  ],
  "evidence": [
    {"id": "E1", "sub_question": "SQ1", "source_id": "S1",
     "locator": "p-014", "quote": "short verbatim fragment",
     "finding": "what the passage shows, with conditions",
     "direction": "supports", "quality": "high",
     "quality_basis": "why this grade", "conditions": "…"}
  ],
  "claims": [
    {"id": "C1", "text": "…", "sub_question": "SQ1",
     "evidence": ["E1"], "status": "established"}
  ]
}
```

Locators are whatever the material actually provides —
paragraph IDs, section numbers, table/figure numbers, or
pages when a real PDF page exists. Never convert one locator
scheme into another.

## Evidence grading rules

Grade the evidence *for the sub-question it serves*, on:
design fit (does the design answer this question?),
condition match (same object/setting/conditions?), data
completeness (n, replication, uncertainty reported?),
reporting transparency (methods and numbers checkable?).
`high` = fit on all four; `moderate` = one material
weakness; `low` = assertion without checkable data, or
severe mismatch; `unrated` = grade not yet assessed (a
temporary state; claims may not rest on `unrated` alone).
Reviews and meta-summaries are graded as secondary evidence:
they can corroborate, never outrank the primary entries they
summarize. Two entries from the same source are one source
for corroboration purposes — `thin_single_source` counts
distinct usable sources, so split passages from one paper do
not manufacture sufficiency. (The checker counts entries;
when entries share a source, say so in the claim text.)

## Failure handling

- Search returns nothing → log the empty return with its
  query; broaden once per protocol (record the change);
  still empty → `searched_empty` gap with the queries named.
- Tool error / rate limit / permission denied → log, retry
  once if transient, else mark the step failed and the
  sub-question `not_searched` (retrieval gap); continue with
  other sub-questions; report the failure in `uncertainties`.
- PDF or file parse failure → use the provided text layer /
  metadata; locators degrade to section level and are
  marked coarse; unreadable sources are listed, not skipped
  silently.
- Evidence conflicts → Step 7 adjudication; never resolve
  by vote-counting entries or by dropping the weaker side.
- Corpus too small / question unanswerable from materials →
  deliver the decomposition, the executed searches, and
  `unknown` claims with gap bases; status 部分完成 or
  无法判断 with the reason. An honest "the provided
  materials do not answer this" beats a padded synthesis.
- Budget pressure → stop at the next checkpoint: finalize
  the ledger as-is, run the checker, ship the partial report
  with unfinished sub-questions labelled by state.

## Configuration

Adaptable per run, recorded in `result.json`: sub-question
granularity, quality-grade thresholds for `established`,
whether live search is in scope, report language (match the
task), export set. Configuration may narrow scope but never
relaxes anchoring (Step 5), claim–evidence mapping
(Step 7), or gap-basis labelling (Step 6).
