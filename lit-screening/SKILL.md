---
name: literature-screening-ranking
description: Screen and rank a candidate literature set against explicit, checkable criteria — operationalize inclusion/exclusion rules before screening, deduplicate across sources (including preprint/published version pairs), decide every record with a matched-rule reason, rank by a transparent weighted multi-factor score with per-factor breakdown, escalate borderline records with the deciding factor named, and report PRISMA-style flow counts. Use when a candidate set must be screened and ordered reproducibly rather than by title-keyword impression.
---

# Literature Screening & Ranking — 文献筛选与智能排序

## Principle

A screening result is only trustworthy if a second reviewer, given
the same records and the same criteria, reaches the same decisions
and the same order. Every retain / pending / exclude decision must
name the rule it matched and the evidence it matched on; every
rank must decompose into stated factor scores. A score without a
breakdown, and an exclusion without a rule, are not results.

## Runtime contract

- Inputs: `/input/case.json` and `task.md`, plus the candidate
  literature records and any materials the case provides (search
  exports, abstracts, PDFs, query definitions). Read the actual
  files; never infer record content from labels or filenames.
- Work under `/app/work`. Deliver under `/app/output/`:
  `result.json` carrying `case_id` and every field of the case
  output_contract, plus a screening ledger artifact
  (`screening_ledger.md`) with per-record decisions, score
  breakdowns and flow counts.
- Write a provisional `result.json` early (honest partial state:
  criteria fixed, records inventoried), then improve
  incrementally within budget (64 requests / 900 s).
- Honest status always: completed / partial with named limits.
  Never fabricate records, abstracts, scores, or full-text
  findings. Missing metadata is reported as missing.
- The bundled `screen_rank.py` (Python 3, standard library only)
  implements dedup, rule matching, weighted ranking and flow
  counts deterministically. Use it for the mechanical pass, then
  adjudicate its borderline queue yourself (Step 5).

## Step 1 — Fix the question and operationalize criteria BEFORE screening

1. Restate the research question in one sentence, decomposed into
   facets (population/setting, intervention or exposure, comparator
   if any, outcome, task/context). Facets drive relevance scoring.
2. Write inclusion and exclusion rules as **checkable conditions**,
   not impressions. Each rule gets an ID (I1…, E1…) and conditions
   a second reviewer can verify on the record itself, e.g.:
   - keyword conditions on title+abstract (any/all/none), with
     negation guards ("without retrieval" must not count as
     retrieval evidence);
   - year bounds; study-type lists; population/design markers.
   Mark metadata exclusions that admit no judgment call (e.g.
   editorials, wrong document type, outside date window) as
   **hard** exclusions; topic exclusions stay soft (Step 5).
3. Freeze the criteria file before looking at outcomes. If the
   case supplies its own labeling standard, transcribe it into
   rules verbatim and note any term that cannot be operationalized
   — that term becomes a named source of uncertainty, not a
   silent judgment call.
4. Declare the ranking weights and threshold now (Step 4), not
   after seeing the order they produce.

## Step 2 — Inventory and deduplicate

1. Count records per source. Normalize DOIs (strip resolver
   prefixes, lowercase) and titles (Unicode-fold, strip
   punctuation).
2. Cluster duplicates in this order:
   - identical DOI;
   - near-identical normalized title (Jaccard ≥ 0.9) + same first
     author + year within 1 — this catches preprint/published
     pairs and cross-database re-exports.
3. Pick one canonical record per cluster: published over preprint,
   then richer metadata (abstract present, DOI present, longer
   abstract). Record merged version IDs on the canonical record.
4. Flag metadata conflicts inside a cluster (differing years,
   multiple DOIs, conflicting abstracts). Conflicts are reported,
   never silently resolved by picking the convenient value; if a
   conflict changes a screening decision, escalate (Step 5).
5. Same study, multiple reports (e.g. conference + journal):
   treat as one evidence unit for ranking, list all reports, and
   say so — do not let one study occupy two ranks.

## Step 3 — Two-stage screening with per-record reasons

**Stage 1 (title/abstract), every deduplicated record:**

- Evaluate every include/exclude rule; record matched rule IDs.
- Hard exclusion matched → **exclude**, reason = rule ID.
- Soft exclusion + inclusion both matched → **borderline**
  (rule conflict), deciding factor named.
- No inclusion rule matched → **exclude**, reason stated.
- Inclusion matched but abstract missing → **borderline**,
  stage-2 required (title-only evidence is not enough to retain
  silently, nor to exclude).
- Otherwise score (Step 4): ≥ threshold + margin → **include**;
  ≤ threshold − margin → **exclude**; inside the margin →
  **borderline** with the deciding factor named (which factor
  would have to change, and by how much, to flip the decision).

**Stage 2 (full text, borderline records only, where available):**

- Re-run the conflicting/insufficient rules against full-text
  evidence; record the fragment (section/sentence) that decides.
- Resolved → include/exclude with stage-2 reason. Unresolved or
  no full text → stays **pending_review**, escalated with the
  deciding factor named so a human can settle it in one read.
- Never invent full-text content. If the case provides no full
  text, stage 2 is reported as not performed, with the pending
  queue as the honest output.

Assign every record a tier label: `core_evidence` （核心证据：
included, high score, strong design), `supporting` （方法参考/
背景资料： included, weaker or indirect), `pending_review`
（待定）, `excluded` （排除）. Tier boundaries are stated in the
criteria, not improvised per record.

## Step 4 — Transparent multi-factor ranking

Rank included records by a weighted sum of four factors, each
scored 0–1 with a written rubric:

| Factor | Default weight | Rubric |
|---|---|---|
| Relevance to question | 0.45 | Facet coverage of title+abstract (each facet scored separately, negation-guarded); direct facet hits outrank title-only keyword matches |
| Evidence type | 0.25 | Stated type hierarchy for the question (e.g. meta-analysis 1.0, RCT 0.9, cohort 0.7, methods 0.45, preprint 0.35, editorial 0.05) — hierarchy justified per question, not universal |
| Methodological quality signals | 0.20 | Checkable signals present in the record (randomization, preregistration, blinding, CIs, held-out evaluation, sample-size justification…) — signals are evidence of reporting, scored as found/not-found, never assumed |
| Recency | 0.10 | Linear decay over a stated window **only when recency matters for the question**; otherwise neutral 0.5 for all, with the reason stated. Landmark older work is not buried by an automatic recency term |

Rules:

- Publish weights, threshold, margin and rubrics with the result.
  Weights are normalized to sum to 1.
- **Reproducibility**: same records + same criteria → same order.
  Ties broken by a stated chain: total score desc → relevance
  desc → year desc → record ID asc. Tied records share a rank
  number and carry a tie note.
- **Sensitivity**: re-run with perturbed weights (e.g. relevance
  ±0.15 redistributed) and report which ranks move. A ranking
  that flips under small weight changes is reported as unstable
  in that region, not presented as fact.
- Every ranked record shows its per-factor breakdown (raw and
  weighted), so "why is this first?" is answerable in one line.
- Top-k: when the case asks for the top k, state k and the score
  gap at the k/k+1 boundary; if the gap is inside the margin,
  say the boundary is soft.

## Step 5 — Borderline adjudication

The borderline queue is a deliverable, not a failure. For each
pending record state: the deciding factor, what evidence would
settle it, and the cheapest way to get that evidence (full-text
section, missing abstract, author clarification). Adjudicate
yourself only where the provided materials actually contain the
deciding evidence, and cite the fragment. Everything else stays
pending — a small, well-described pending queue beats a forced
decision.

## Step 6 — Flow counts and omission note

Report PRISMA-style counts that reconcile arithmetically:

identified → duplicates removed → screened (title/abstract) →
excluded (with exclusion reasons tallied by rule ID) →
borderline escalated → included (by tier).

Add an omission note: what the candidate set may miss (sources
not searched, language/date limits of the input, records dropped
for unparseable metadata) and why. Counts never substitute for
basis; an empty included set is reported as empty with the
reasons, never padded.

## Output (per case, follow output_contract fields)

`result.json`: case_id; question and criteria as applied (rules,
weights, threshold); ranked included records with metadata,
source locator, tier, score breakdown and per-record reasons;
pending queue with deciding factors; excluded records with rule
reasons; dedup report (clusters, canonical choices, metadata
conflicts); flow counts; omission note; run status and
uncertainties. `screening_ledger.md`: the same content in
human-readable form. Every record in the input appears exactly
once across included/pending/excluded (duplicates appear in the
dedup report) — coverage is checked, not assumed.

## Failure handling

- **Missing abstract**: borderline → stage 2; if no full text,
  pending with "abstract missing" as the deciding factor. Never
  score relevance from the title alone without flagging it.
- **Missing year/type/DOI**: the affected condition fails and is
  noted per record; recency scores 0 with a flag, not a silent
  neutral. Type unknown → evidence-type score uses the stated
  "other" value and is flagged.
- **Duplicate records with conflicting metadata**: cluster,
  canonical by the stated rule, conflicts listed; if the conflict
  is decision-relevant (e.g. one version is an editorial, another
  a cohort), escalate instead of choosing quietly.
- **Criteria conflict** (case standard contradicts itself, or a
  record satisfies two rules with opposite verdicts): soft
  conflicts go to the pending queue with both rules named; hard
  exclusions win only where the criteria mark them hard.
- **Empty candidate set / all excluded**: deliver the flow counts
  and reasons; state plainly that nothing met the criteria. Do
  not relax criteria to manufacture inclusions.
- **Mass ties** (many identical scores): keep the tie-break
  chain, report the tie block size, and check whether the rubric
  is too coarse — say so rather than inventing distinctions.
- **Unparseable records**: list them by ID in an "unprocessable"
  line of the flow counts with the parse problem; never drop
  silently.
- **Permission/interface problems** in provided materials:
  report what could not be read and which decisions it affects.

## Configuration

All knobs live in the criteria JSON consumed by `screen_rank.py`:
facets (keywords, weights, negation guards), include/exclude
rules (conditions, `hard` flag), factor weights, evidence-type
score map, recency window/reference year (or `matters: false`),
method-signal list with points, include threshold, borderline
margin, tie-break chain. Changing the question means writing a
new criteria file — the engine and procedure stay fixed.
`sample/criteria.json` is a worked example; `sample/records.json`
+ `sample/ledger.md` show a full run with planted duplicates,
a preprint/published pair, a title-keyword trap and borderline
cases (see `self-test.md`).

## Hard rules

- No decision without a matched rule or a stated score basis.
- No fabricated records, abstracts, metadata or full-text claims.
- Criteria frozen before outcomes are inspected; any mid-run
  criteria change is logged with its effect on decisions.
- Ranking reproducible from the published criteria; unstable
  regions disclosed via the sensitivity re-run.
- The pending queue is delivered, not hidden: borderline records
  carry their deciding factor.
