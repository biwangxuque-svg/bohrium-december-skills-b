---
name: literature-screening-ranking
description: Screen and rank a candidate literature set against explicit, frozen, checkable criteria — operationalize inclusion/exclusion rules before screening, deduplicate across sources (including preprint/published version pairs), decide every record with a reason code and matched-rule evidence, grade relevance direct/indirect/none on core facets, rank by a transparent weighted multi-factor score with per-factor breakdown and sensitivity disclosure, quantify what would flip each borderline decision, and reconcile PRISMA-style flow counts with conservation equations. Use when a candidate set must be screened and ordered reproducibly rather than by title-keyword impression.
---

# Literature Screening & Ranking — 文献筛选与智能排序

## Principle

A screening result is only trustworthy if a second reviewer, given
the same records and the same criteria, reaches the same decisions
and the same order. Every retain / pending / exclude decision must
name the rule it matched and the evidence it matched on; every
rank must decompose into stated factor scores; every count must
reconcile. A score without a breakdown, an exclusion without a
reason code, and a flow count that does not add up are not results.

## Runtime contract

- Inputs: `/input/case.json` and `task.md`, plus the candidate
  literature records and any materials the case provides (search
  exports, abstracts, PDFs, query definitions). Read the actual
  files; never infer record content from labels or filenames.
- Work under `/app/work`. Deliver under `/app/output/`:
  - `result.json` — carries `case_id` and **every** field of the
    case `output_contract`, filled with computed values (never
    left null silently; unfillable fields are listed in
    `unfilled_contract_fields` and force status `partial`);
  - `ranked_records.json` — the ranked included list;
  - `excluded_records.json` — every exclusion with reason code
    and matched-rule evidence;
  - `flow_counts.json` — PRISMA-style counts with conservation
    equations;
  - `screening_ledger.md` — the same content, human-readable.
- The bundled `screen_rank.py` (Python 3, standard library only)
  implements sanitation, dedup, rule matching with evidence,
  weighted ranking, sensitivity analysis, conservation checks and
  contract filling deterministically. Run it; do not hand-simulate
  its arithmetic.
- Write a provisional `result.json` early (honest partial state:
  criteria frozen, records inventoried), then replace it with the
  full run output. Honest status always: `completed` only when
  the self-check passes and no contract field is unfilled;
  otherwise `partial` with named limits. Never fabricate records,
  abstracts, scores, or full-text findings. Missing metadata is
  reported as missing.
- Budget: 64 requests / 900 s. The mechanical pass is one script
  run; spend remaining effort on borderline adjudication (Step 5).

## Step 0 — Inventory the input (exact commands)

```bash
ls -la /input/ && cat /input/case.json && cat task.md 2>/dev/null || cat /input/task.md
mkdir -p /app/work /app/output
```

Identify: the records file (JSON/CSV export), any full texts, and
the case's labeling standard if supplied. Convert records to a
JSON list at `/app/work/records.json` with fields `id, title,
authors, year, abstract, source, doi, type, fulltext_available,
fulltext_notes` (omit fields the source does not have; never
invent them). If records arrive as CSV, convert with a short
stdlib script and keep the original file untouched.

## Step 1 — Freeze criteria BEFORE screening

Write `/app/work/criteria.json` (schema: `sample/criteria.json`)
before inspecting outcomes:

1. Restate the research question in one sentence, decomposed into
   facets (population/setting, intervention or exposure, comparator
   if any, outcome, task/context). Mark core facets `"core": true`
   — they anchor the relevance grade (Step 4).
2. Write inclusion/exclusion rules as **checkable clauses** with
   IDs (I1…, E1…): keyword conditions on title+abstract
   (any/all/none, with negation guards — "without retrieval" must
   not count as retrieval evidence), year bounds, study-type
   lists. Mark metadata exclusions admitting no judgment call
   (editorials, wrong document type, outside date window) as
   `"hard": true`; topic exclusions stay soft.
3. If the case supplies its own labeling standard, transcribe it
   into rules verbatim; any term that cannot be operationalized
   becomes a named uncertainty in the output, not a silent call.
4. Declare weights, include threshold, borderline margin and the
   tie-break chain now. The script hashes the criteria
   (`criteria_hash`) into every output; any mid-run criteria
   change must be logged with its effect on decisions, and the
   hash will differ — that is the audit trail.

## Step 2 — Run the mechanical pass (exact command)

```bash
python3 screen_rank.py run --case /input/case.json \
  --records /app/work/records.json \
  --criteria /app/work/criteria.json \
  --out-dir /app/output
```

Expected stdout: one flow-counts JSON line, one `ranking:` line,
and `SELF_CHECK: PASS|FAIL status=... unfilled_contract_fields=[...]`.
The run performs, deterministically:

- **Sanitation**: records missing an id get a synthesized row id
  (flagged); duplicate ids are disambiguated (`X01#2`); records
  with no title or non-object rows go to `unprocessable_records`
  with the problem named — counted, never dropped, never a crash.
- **Dedup**: union-find over identical normalized DOI, then
  title Jaccard ≥ 0.9 + same first author + year within 1
  (catches preprint/published pairs). Canonical per cluster:
  published over preprint, then richer metadata. Cluster metadata
  conflicts (years, DOIs) are flagged, never silently resolved.
  Same study, multiple reports = one evidence unit, all reports
  listed; one study never occupies two ranks.
- **Two-stage screening** with per-record reason codes:
  `hard_exclusion`, `soft_exclusion`, `rule_conflict`,
  `no_include_rule`, `below_threshold`, `score_margin`,
  `insufficient_info`, `stage2_inclusion`, `stage2_exclusion`,
  `included_score`. Every decision carries the matched rule IDs
  and the keyword evidence (which keyword, title or abstract).
- **Stage 2**: borderline records with full text are rescored on
  title+abstract+full-text evidence; the stage-2 score and the
  confirming rules are recorded. No full text → the record stays
  pending with its deciding factor named. Stage 2 is reported as
  not performed when the case provides no full text.
- **Relevance grade** per record, anchored on core facets:
  `direct` = every core facet hit and relevance ≥ 0.6;
  `indirect` = relevance ≥ 0.3; `none` = below. The grade is
  reported alongside the numeric score, never instead of it.
- **Flip analysis** for score-margin pending records: the exact
  delta to threshold and, per factor, the change needed to flip
  (cheapest feasible factor named first).
- **Sensitivity**: relevance weight perturbed ±0.15 (redistributed
  proportionally); moved ranks and top-k stability reported;
  unstable records are named, not hidden.
- **Conservation**: `identified = unprocessable + duplicates_removed
  + after_dedup` and `after_dedup = included + excluded + pending`
  are computed and checked; exclusion reasons are tallied by
  reason code and by rule ID.

## Step 3 — Mandatory self-check gate (exact command)

```bash
python3 screen_rank.py verify /app/output/result.json
```

All six checks must print PASS (conservation recomputed from the
numbers, every exclusion has a reason code, every pending names
its deciding factor, coverage accounts for every input row,
decision ids unique, ranking covers exactly the included set)
plus `case_id_present`. If any check FAILs, fix the cause
(criteria, records conversion) and re-run Step 2 — never hand-edit
`result.json` numbers. A result that fails verify must not be
delivered as `completed`.

## Step 4 — Ranking rules (what the numbers mean)

Rank included records by the weighted sum declared in criteria
(default: relevance 0.45, evidence type 0.25, method quality
0.20, recency 0.10; weights normalized to sum 1):

| Factor | Rubric |
|---|---|
| Relevance | Facet coverage of title+abstract, per facet, negation-guarded; direct facet hits outrank title-only keyword matches |
| Evidence type | Type hierarchy stated per question (e.g. meta-analysis 1.0, RCT 0.9, cohort 0.7, methods 0.45, preprint 0.35, editorial 0.05) — justified per question, not universal |
| Method quality | Checkable reporting signals found in the record (randomization, preregistration, blinding, CIs, held-out evaluation…) — scored as found/not-found, never assumed; signals evidence *reported* rigor, not verified rigor |
| Recency | Linear decay over a stated window **only when recency matters for the question**; otherwise neutral 0.5 for all, reason stated. Landmark older work is not buried by an automatic recency term |

- Ties: total score desc → relevance desc → year desc → record
  ID asc. Tied records share a rank number and carry a tie note.
- Top-k: when the case asks for the top k, state k and the score
  gap at the k/k+1 boundary; if the gap is inside the margin,
  say the boundary is soft (the sensitivity report's `top_k_stable`
  field answers this mechanically).
- Tier labels: `core_evidence` （核心证据）, `supporting`
  （方法参考/背景资料）, `pending_review` （待定）, `excluded`
  （排除） — boundaries stated in criteria, not improvised.

## Step 5 — Borderline adjudication (your judgment, on evidence)

The pending queue is a deliverable, not a failure. For each
pending record the output already states the deciding factor and
(for score-margin cases) the flip analysis. Adjudicate yourself
only where the provided materials contain the deciding evidence:

1. Read the record's abstract/full text; verify facet hits
   semantically (keyword hits can be negated or off-topic in
   ways the guards miss — e.g. "not biomedical" matching a
   domain keyword).
2. If the evidence settles it, encode the settlement as a criteria
   refinement or a stage-2 note (`fulltext_notes`) and re-run
   Step 2 so the decision is reproducible — do not override a
   decision by editing output JSON.
3. If it does not settle, leave the record pending and state in
   the ledger what evidence would settle it and the cheapest way
   to get it. A small, well-described pending queue beats a
   forced decision.

## Step 6 — Omission note and delivery

The run already writes an omission note (candidate-set limits,
unprocessable count). Extend it if the case materials reveal
more: sources not searched, language/date limits of the input,
records dropped for unparseable metadata. An empty included set
is reported as empty with reasons — never relax criteria to
manufacture inclusions. Confirm `/app/output/` holds all five
artifacts and re-run Step 3 verify one final time before
finishing.

## Failure handling

- **Script run fails** (bad path, malformed JSON): the run writes
  a field-complete `partial` result.json with the error named and
  exits 1. Fix the input and re-run; if the input cannot be
  fixed, deliver that partial with its limits stated.
- **Missing abstract**: `insufficient_info` pending → stage 2 if
  full text exists; otherwise pending with "abstract missing" as
  the deciding factor. Never score relevance from the title alone
  without flagging it.
- **Missing year/type/DOI**: the affected condition fails and is
  noted per record; recency scores 0 with a flag, not a silent
  neutral. Unknown type uses the stated "other" score, flagged.
- **Duplicate records with conflicting metadata**: clustered,
  canonical by the stated rule, conflicts listed; if a conflict
  is decision-relevant (one version an editorial, another a
  cohort), escalate to pending instead of choosing quietly.
- **Criteria conflict** (record satisfies rules with opposite
  verdicts): `rule_conflict` pending with both rules named; hard
  exclusions win only where criteria mark them hard.
- **Empty candidate set / all excluded**: deliver flow counts and
  reasons; state plainly that nothing met the criteria.
- **Mass ties**: keep the tie-break chain, report the tie block
  size, and say if the rubric is too coarse rather than
  inventing distinctions.
- **Unparseable records**: listed in `unprocessable_records` with
  the parse problem and counted in flow; never dropped silently.
- **Permission/interface problems** in provided materials:
  report what could not be read and which decisions it affects.

## Configuration

All knobs live in the criteria JSON consumed by `screen_rank.py`:
facets (keywords, weights, `core` flag, negation guards),
include/exclude rules (conditions, `hard` flag), factor weights,
evidence-type score map, recency window/reference year (or
`matters: false`), method-signal list with points, include
threshold, borderline margin, tie-break chain, optional `top_k`.
Changing the question means writing a new criteria file — the
engine and procedure stay fixed. `sample/criteria.json` is a
worked example; `sample/records.json` + `sample/ledger.md` show
a full run; `sample/v2_edge_records.json` + `sample/case.json`
exercise the case mode on edge inputs (see `self-test.md`).

## Hard rules

- No decision without a reason code and matched-rule evidence.
- No fabricated records, abstracts, metadata or full-text claims.
- Criteria frozen before outcomes are inspected; the criteria
  hash in the output is the proof.
- Flow counts must reconcile; verify must PASS before delivery
  as `completed`.
- Ranking reproducible from the published criteria; unstable
  regions disclosed via the sensitivity report.
- The pending queue is delivered, not hidden: borderline records
  carry their deciding factor and flip analysis.
