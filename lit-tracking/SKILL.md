---
name: literature-discovery-tracking
description: Discover and track new literature on a topic as an incremental, replayable loop — fix a baseline snapshot with a watermark (seed set, search strategy, cutoff), design date-bounded update searches per source with forward-citation chasing from seeds, diff each window's records against the previous snapshot, deduplicate and link preprint/published versions instead of double-counting, triage every item as genuinely new / previously seen / duplicate / version update / late-indexed / retraction with reasons, grade relevance against the tracking question, and emit a change report plus a maintainable watch specification so the next update is incremental. Use when a topic must be followed over time and "what is new since last time" must be provable, not re-guessed.
---

# Literature Discovery & Tracking — 最新文献发现与追踪

## Principle

Tracking is a stateful loop, not a repeated search. A result is
only "new" relative to a stated previous snapshot and a stated
time window, and every increment judgment must be replayable:
same snapshot + same window records + same rules → same new-item
list. If you cannot say what the watermark was, which records
were compared against it, and why each item was judged new,
duplicate, or a version update, you have run a search, not a
tracker. Never fabricate papers, dates, or version relations to
fill a window.

## Runtime contract

- Inputs: `/input/case.json` and `task.md`, plus the tracking
  materials the case provides — seed papers, prior result sets /
  baseline snapshots, date windows, source responses (e.g.
  Crossref / Europe PMC exports), reference graphs, and any
  organizer-local incremental import states. Read the actual
  files; never infer record content from labels or filenames.
- Work under `/app/work`. Deliver under `/app/output/`:
  `result.json` carrying `case_id` and every field of the case
  output_contract, plus tracking report artifacts
  (`tracking_report.md` and the machine-readable run record the
  bundled script emits).
- Write a provisional `result.json` early (honest partial state:
  baseline fixed, window stated, records inventoried), then
  improve incrementally within budget (64 requests / 900 s).
- Honest status always: completed / partial with named limits.
  "New" means new **relative to the provided snapshot and
  window**; never claim global latest-publication coverage,
  live remote coverage, or full-text/citation facts the
  materials do not contain. Missing metadata is reported as
  missing.
- The bundled `track_update.py` (Python 3, standard library
  only) implements watermark diffing, dedup/version linking,
  date-window filtering, relevance pre-screening, alert
  decisions and change counts deterministically. Use it for the
  mechanical pass, then adjudicate its borderline queue yourself
  (Step 5).

## Step 1 — Define the baseline and the watermark

1. Restate the tracking question in one sentence, decomposed
   into facets (population/setting, intervention or exposure,
   outcome, task/context). Facets drive relevance grading.
2. Fix the **baseline snapshot**: the seed set and/or prior
   result set as provided, each record normalized (Step 4 keys).
   Record its provenance (source, export date) exactly as given.
3. Fix the **watermark**: the point up to which the baseline is
   known-complete — normally the baseline's cutoff date/time
   with timezone. State explicitly what the watermark means:
   records indexed at or before it are assumed seen; records
   after it are candidates for "new". If the materials give a
   snapshot without a cutoff, derive the watermark from the
   latest indexed date present and flag it as derived, not
   given.
4. Freeze baseline + watermark before inspecting update
   outcomes. Any later change is logged with its effect on the
   increment list.

## Step 2 — Design the update search (the watch specification)

Write the watch spec before running anything; it is both the
execution plan and the deliverable that makes the next update
incremental:

1. **Per-source date-bounded queries**: for each source, the
   query string built from facet keyword blocks (AND across
   facets, OR within a facet, negation guards where a term is
   ambiguous), bounded to the window
   `(watermark, window_end]` on the source's **indexed/created
   date** where available (that is what "newly arrived" means),
   with publication date recorded separately.
2. **Forward-citation chasing**: from each seed paper, citing
   records inside the window, where the materials provide a
   reference graph or citation responses. Chasing results enter
   the same diff pipeline; a citing record is not automatically
   relevant (Step 5 grades it).
3. **Author / journal watches**: only where the materials
   support them (seed authors, venues named in the case). Do
   not invent watch targets.
4. **Window discipline**: window start = watermark (exclusive),
   window end stated with timezone; adjacent windows share the
   boundary instant so coverage is continuous — no gap, no
   overlap. Late-indexed records (published before the window,
   indexed inside it) are caught by the indexed-date bound and
   flagged, not dropped (Step 5).
5. **Cadence and dedup keys** are part of the spec (Step 7
   emits the maintained spec).

If live search is unavailable or the case provides fixed source
responses instead, execute the diff on the provided records and
deliver the watch spec with execution marked **pending** for
the live part — never invent the records a live search "would
have" returned.

## Step 3 — Execute the window and inventory

1. Collect the window's records per source (provided responses
   or executed queries). Count per source; record each source's
   success/failure and the exact query + bounds used.
2. A failed source does **not** advance the watermark (Step 7):
   the window stays open for that source, and the report says
   so. Partial coverage is reported as partial, never rounded
   up to complete.
3. Empty window (no records from any source) is a valid result:
   report zero increments with the queries that were run.

## Step 4 — Deduplicate and link versions

Normalize first: DOIs stripped of resolver prefixes and
lowercased; arXiv IDs stripped of version suffix for identity
(version kept as metadata); titles Unicode-folded, lowercased,
punctuation removed; first-author surname folded likewise.

Cluster records — within the window batch and against the
baseline — in this order:

1. identical normalized DOI;
2. identical arXiv ID (any version);
3. near-identical normalized title (Jaccard ≥ 0.9) + same first
   author + year within 1 — catches cross-source re-exports
   and title punctuation/case variants.

Within a cluster, build the **version chain** instead of
picking a winner silently:

- preprint (arXiv/bioRxiv/medRxiv or type=preprint) → published
  version (journal DOI) → correction/erratum → retraction.
- Canonical record for display: published over preprint, then
  richer metadata. All version IDs stay attached to the chain.
- A published version whose preprint is already in the baseline
  is a **version update**, not a new discovery; a preprint and
  its published version arriving in the same window count once,
  as one new item with a two-link chain.
- Retractions and corrections are first-class events on the
  chain, never merged away.
- Metadata conflicts inside a cluster (different years, two
  DOIs, conflicting dates) are listed, not silently resolved;
  if a conflict changes the increment judgment, escalate
  (Step 5).

## Step 5 — Triage every item and grade relevance

Every window record receives exactly one triage class, with the
evidence for it:

| Class | Meaning | Alert |
|---|---|---|
| `genuinely_new` | Not in baseline by any dedup key; indexed inside the window | per relevance |
| `version_update` | New version (published/corrected) of a baseline chain | digest, or immediate if it changes conclusions |
| `retraction_correction` | Retraction/erratum touching a baseline or window item | immediate |
| `late_indexed` | Published before the window but indexed inside it (database lag) | per relevance, flagged as backfill |
| `previously_seen` | Matches a baseline record (same version) | suppressed |
| `duplicate` | Same item re-exported within the window batch | suppressed |
| `out_of_window` | Indexed outside the window bounds | suppressed, listed for audit |

Then grade relevance of `genuinely_new`, `version_update` and
`late_indexed` items against the tracking question:

- **Pre-screen** (script): keyword-block matching over
  title+abstract — each facet block matched or not, with the
  matched terms recorded as the reason. Blocks: all required
  facets hit → `high`; core facet hit but a secondary facet
  missing → `medium`; only peripheral terms hit → `low`; no
  facet hit → `noise`.
- **Adjudicate** (you): read the title/abstract of every
  `medium` and every item whose pre-screen reason looks
  fragile (negation traps, ambiguous terms, missing abstract).
  Confirm or change the grade, citing the fragment that
  decides. Missing abstract → grade stays provisional and is
  flagged; never grade relevance from a title alone without
  saying so.
- Each graded item carries one line of "why this matters for
  the tracking question" — or "noise because …". An item with
  no stated reason does not enter the change report.

## Step 6 — Alert rules (merge and suppress)

Alerts are a budget, not a firehose:

- **Immediate**: retractions/corrections; `high` relevance new
  items when the watch spec sets `alert_high: immediate`.
- **Digest** (one merged message per window): `medium` items,
  version updates, late-indexed backfills, and `high` items
  when the spec prefers digest.
- **Suppressed**: duplicates, previously seen, out-of-window,
  `noise` (counted in the report, never alerted).
- **Idempotency**: every alert carries an `alert_key`
  (dedup key + triage class + window end). Re-running the same
  window reproduces the same keys, so a retry after failure
  cannot double-push. The run record lists alert keys emitted;
  a re-run diffs against them.
- **Failure retry**: on source timeout/rate-limit, retry with
  backoff up to the spec's limit; a source still failing leaves
  the watermark un-advanced for that source and its alerts
  un-emitted — the next run re-covers the same interval.

## Step 7 — Change report, watermark advance, maintained watch spec

Deliver, per window:

1. **Change report** (`tracking_report.md`): what is new since
   the baseline (genuinely new items with grades and reasons),
   what changed the picture (version updates, retractions,
   late-indexed backfills that alter the baseline's coverage),
   and what is noise (suppressed counts by class). Counts
   reconcile: window records = sum of all triage classes.
2. **Watermark advance**: new watermark = window end **only
   if** every source in the spec succeeded; otherwise the
   watermark holds at the last fully-covered instant and the
   uncovered interval is named. The advance (or hold) is a
   stated decision with its basis.
3. **Updated snapshot**: baseline ∪ accepted window items
   (canonical records with version chains), so the next run
   diffs against this state.
4. **Maintained watch specification**: queries per source,
   facet keyword blocks, sources, cadence, window/timezone
   rule, dedup keys, alert rules, retry limits — complete
   enough that another agent can run the next window without
   re-deriving anything.
5. **Replay record**: config hash, window bounds, per-source
   queries and counts, dedup keys, triage decisions, alert
   keys. Anyone can re-run the script on the same inputs and
   reproduce the increment list byte-for-byte in content.

## Output (per case, follow output_contract fields)

`result.json`: case_id; tracking question and facets; baseline
description and watermark; window bounds with timezone;
per-source queries and success status; triaged items (class,
grade, reasons, metadata, source locator, version chain);
change summary counts; alert decisions with keys; watermark
decision; maintained watch specification; run status and
uncertainties. `tracking_report.md`: the same in human-readable
form. Every window record appears exactly once across the
triage classes — coverage is checked, not assumed.

## Failure handling

- **No live search / fixed responses only**: run the diff on
  provided records; mark live execution pending in the watch
  spec. Never fabricate the missing records.
- **Source failure, rate limit, timeout**: retry per spec;
  persistent failure → watermark holds for that source, gap
  named in the report, no alerts emitted for the uncovered
  interval.
- **Missing dates**: a record without an indexed date cannot be
  proven in-window → class `out_of_window` is wrong; instead
  triage as `genuinely_new` only if it also lacks any baseline
  match **and** flag `date_missing: true`, grade provisional,
  and list it in uncertainties. Never invent a date.
- **Missing DOI/arXiv ID**: fall back to title+author key;
  flag the weaker key. Two records matching only on a weak key
  with conflicting years are escalated, not merged.
- **Timezone/boundary records**: compare instants, not local
  dates; a record indexed exactly at window end belongs to
  this window (end inclusive, start exclusive) — stated once,
  applied everywhere.
- **Retraction of a baseline item**: immediate alert, baseline
  chain marked retracted in the updated snapshot, and the
  change report states which prior conclusions cited it if the
  materials say so — otherwise "impact not assessed".
- **Empty window**: zero increments, queries listed, watermark
  advances (all sources succeeded and returned nothing is
  coverage, not failure).
- **Unparseable records**: listed by ID with the parse problem
  in the run record; never dropped silently.
- **Re-run of the same window**: identical inputs → identical
  triage and alert keys; the run record's `run_id` (hash of
  baseline + window records + config) makes double execution
  detectable.

## Configuration

All knobs live in the watch-spec JSON consumed by
`track_update.py`: tracking question and facet keyword blocks
(terms, required flag, negation guards), sources with query
templates, window bounds and timezone, watermark, dedup
thresholds (title Jaccard), relevance grade cutoffs, alert
rules (`alert_high`, digest composition), retry limits.
Changing the topic means writing a new watch spec — the engine
and procedure stay fixed. `sample/watch_spec.json` is a worked
example; `sample/baseline.json` + `sample/update.json` +
`sample/tracking_report.md` show a full run with a
preprint/published pair, a late-indexed backfill, a retraction,
a duplicate and an out-of-window item (see `self-test.md`).

## Hard rules

- No "new" without a baseline, a watermark, and a window.
- No fabricated papers, dates, DOIs, or version relations.
- Preprint and published version are one chain, never two
  discoveries.
- Watermark advances only on full source coverage; gaps are
  named, not papered over.
- Every alert is keyed and replayable; re-runs never
  double-push.
- Alerts report literature events; they are not scientific
  conclusions, and the report never presents them as such.
