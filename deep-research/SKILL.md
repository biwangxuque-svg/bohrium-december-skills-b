---
name: deep-research-ledger
description: Conduct deep research on a concrete scientific question as an auditable, re-runnable process — mechanically mine the provided materials into a full evidence ledger (facet decomposition with dependencies, per-sub-question screening protocol with reconciled counts, verbatim-anchored evidence graded against a fixed source-credibility standard, derived claim strengths, condition-difference conflict adjudication, gap inventory tied to retrieval basis, and a naive-baseline ablation), then review the provisional judgements and ship only through a hash-verified build gate. Use when a research task needs more than a one-shot answer and a reviewer must be able to re-run the path from question to conclusion.
---

# Deep Research — 深度研究（问题拆解 · 检索规划 · 证据台账）

## Main path (3 steps — run in order)

**Step 1 — Mine everything mechanically (one command).**

```
python3 /skills/weekly-skill/research_ledger.py run-case --case /input/case.json --input-dir /input --work-dir /app/work --out-dir /app/output
```

This reads the actual materials under `/input` (text/Markdown/JSON/CSV,
PDF text layer, DOCX XML; unreadable files are registered, never
skipped) and writes a complete provisional deliverable to `/app/output`
plus `/app/work/ledger.json`, `/app/work/tool-log.jsonl` and
`/app/work/review_checklist.md`. The driver itself performs:
question decomposition into independently searchable sub-questions
(explicit task questions when present, else facet decomposition:
overall conclusion / mechanism & factors / conditions & boundary /
comparison / evidence gaps, with declared dependencies); a screening
protocol per sub-question (facet-bearing passages only for facet
sub-questions — sub-questions never re-retrieve the same generic
evidence under a new label); screening dispositions for every record
(included / excluded / duplicate / unreadable, counts reconciled by
construction); verbatim-anchored evidence extraction (quote = exact
substring of the material, locator = file:line-range, direction and
quality drafted from recorded signals); source credibility grading;
claim drafting with derived strength labels; conflict adjudication
skeletons built from extracted condition differences; a gap inventory
derived from coverage states; and a naive-baseline ablation computed
on the same evidence. `/app/output` is never empty after this step.

**Step 2 — Review the provisional judgements.**

Read `/app/work/review_checklist.md` and edit `/app/work/ledger.json`:
sharpen sub-question wording where the facet split misses the task's
joints; confirm or overturn each evidence direction/quality (the
signal basis is recorded per entry); confirm source types (U-tier
stays unusable until classified); rewrite adjudication prose after
reading both sides in context; make every claim sentence faithfully
state its evidence (status may only move down from the derived
strength, never up). If the task grants live search, run it now:
append tool-log steps and register retrieved items through the same
screening/evidence path. Never edit generated outputs by hand.

**Step 3 — Build and verify (ship only on PASS).**

```
python3 /skills/weekly-skill/research_ledger.py build --case /input/case.json --ledger /app/work/ledger.json --tool-log /app/work/tool-log.jsonl --out-dir /app/output
python3 /skills/weekly-skill/research_ledger.py verify --case /input/case.json --out-dir /app/output
```

Build first repairs bookkeeping mechanically (screening counts
recomputed from records, illegal claim labels downgraded to the
derived legal label, missing adjudications skeleton-filled from
evidence conditions, basis-less grades demoted — every repair logged
in `change_log`), then derives coverage, fills `result.json` from the
case `output_contract` (two-level matching: alias table incl. Chinese
field names, then token overlap with CJK bigrams; genuinely
unfillable fields stay null and are named), and writes the report,
matrices and metrics. Read every `PROBLEM:` line, fix the ledger,
rebuild. Verify re-reads the delivered artifacts: contract fields
present, coverage recomputes identically, report carries every claim
and all six required sections （问题拆解 / 检索覆盖 / 证据回链 /
冲突证据 / 综合结论 / 研究空白）, matrices match the ledger
row-for-row, status is honest, hashes match.

Deliverables in `/app/output`: `result.json` (case_id + every
`output_contract` field + status + evidence + uncertainties),
`research-report.md`, `ledger.json`, `coverage.json`,
`evidence-matrix.csv`, `screening-ledger.csv`, `metrics.json`,
`tool-log.jsonl`, `verification.json`.

## Runtime contract

- Inputs live under `/input/`: `case.json`, `task.md`, plus the
  material files they reference. Read the actual files; never infer
  content from file names or labels. The fixed cases are
  multi-source: a small set of actual sources/records, a concrete
  domain question, and explicit bounded proposal/constraint
  scenarios. Treat the provided corpus as the evidence universe
  unless the task explicitly grants live search; retrieved items
  enter the same ledger with their retrieval recorded.
- The Skill is installed at `/skills/weekly-skill`. Always call the
  driver by absolute path (above). No shell variables, no relative
  paths — every command must work in a fresh shell from any cwd.
- **Never fabricate sources, passages, hit counts, or findings.**
  Coverage claims are bounded to the searched corpus and stated
  stopping rules. A partial result names its limits.

## The contract

1. **Decomposition before retrieval.** Sub-questions are searchable
   independently, declare dependencies, and each carries an
   `evidence_requirement` — what evidence would answer it.
2. **Protocol before results.** Per sub-question: sources, queries,
   inclusion/exclusion rules, stopping rule. Mid-run changes are
   recorded with reasons and trigger re-screening.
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
   settling evidence) is mandatory. The cross-source consistency
   matrix names each pair's relation (consistent / conflicting /
   conflicting under differing conditions).
8. **Gaps carry their basis.** retrieval_gap / searched_empty /
   weak_evidence_only / single_source / unresolved_conflict, each
   with the evidence that would close it.
9. **The path is re-runnable.** Decomposition, protocol, tool log,
   screening ledger and every ledger edit are recorded; the driver
   re-derives coverage and verifies artifact integrity by hash.
10. **Gain is measured, not asserted.** Metrics include an ablation
    against a naive single-passage baseline computed on the same
    evidence (sub-questions answered, distinct usable sources,
    conflicts detected, anchored claims, screening reconciliation).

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

## Claim rules (enforced by the driver)

- `established` requires derived strength multi-source consistent,
  or a single high-quality A/B-tier source with `scope_bounded:
  true` and the scope stated. No live usable contradiction.
- `contested` requires usable evidence on both sides AND a
  `conflicts[]` adjudication record for that sub-question.
- `unknown` names `needed_evidence`. An honest unknown claim asserts
  no fact: it stays listed in the anchor audit for visibility but
  does not block completion when its needed evidence is named.
- Inference claims (`claim_kind: inference`) list `premise_claims`
  and `reasoning`; they may be established only if every premise is
  established.
- Register every factual assertion destined for the report in
  `assertions[]` with its evidence ids; unanchored assertions block
  completion.
- Bounded proposals (`proposals[]`) inherit the weakest status
  among their supporting claims and may only use ledger evidence.
- Status semantics: `complete` = workflow complete (gaps honestly
  classified are allowed); `partial` = problems, unfilled contract
  fields, unsearched sub-questions, or missing adjudication;
  `unable_to_judge` = searches executed but no usable evidence for
  the main question.

## Worked example (runnable verbatim)

The bundled sample (synthetic, labelled as such) exercises the
ledger path — a sufficient sub-question, a conflicting one with
adjudication, and a weak-evidence-only gap:

```
python3 /skills/weekly-skill/research_ledger.py build --case sample/case.json --ledger sample/ledger.json --tool-log sample/tool-log.jsonl --out-dir sample/out-v2
python3 /skills/weekly-skill/research_ledger.py verify --case sample/case.json --out-dir sample/out-v2
```

Expected: `BUILD status=partial problems=0
unfilled=['journal_submission_id']` (the sample case deliberately
contains one unfillable field) and `VERIFY PASS (48/48)`. The v3
truth suite `sample/selftest_v3.py` builds a synthetic multi-source
case (consistent A-tier papers, a condition-differing contradiction,
a mechanism preprint, a vendor claim, an off-topic record, a
duplicate, an unreadable PDF) and asserts mining, verbatim
anchoring, adjudication, Chinese contract filling, ablation,
repair, determinism and platform-layout execution end to end. See
`self-test.md` for recorded real outputs.

## Failure handling

- Search returns nothing → the empty return is logged with its
  query; the sub-question derives `searched_no_evidence` and a
  `searched_empty` gap with queries named — never "no evidence
  exists" in the world.
- Tool error / rate limit / permission denied → log, retry once if
  transient, else mark the step failed and the sub-question
  unsearched; continue with other sub-questions; the failure lands
  in `uncertainties` via the gap basis.
- PDF/file parse failure → text-layer fallback; unreadable records
  keep disposition `unreadable` with the failure named — never
  silently skipped.
- Evidence conflicts → adjudication record; the weaker side stays.
- Corpus too small / question unanswerable → deliver the
  decomposition, executed searches, screening ledger and `unknown`
  claims with gap bases; status partial or unable_to_judge.
- Budget pressure → Step 1 already produced a complete provisional
  deliverable; spend remaining budget on Step 2 review in
  checklist order (decomposition → source tiers → directions →
  adjudications → claim wording), rebuilding after each round.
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

Locators are whatever the material actually provides — file:line
ranges, section numbers, table/figure numbers, or pages when a real
PDF page exists. Never convert one locator scheme into another.

## Configuration

Adaptable per run, recorded in the ledger: sub-question
granularity, whether live search is in scope, report language
(match the task). Configuration may narrow scope but never relaxes
anchoring, claim–evidence mapping, screening reconciliation, or
gap-basis labelling.
