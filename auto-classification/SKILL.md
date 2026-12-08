---
name: literature-auto-classification
description: Organize a research file library reproducibly — inventory files with hashes and permissions, fix a taxonomy with inclusion/exclusion criteria before classifying, extract metadata without inventing missing fields, assign categories and tags with per-item evidence and calibrated confidence (low-confidence items go to a review queue, never forced), detect exact duplicates and preprint/published/supplement version relations, generate collision-free filenames from a declared template with honest degradation, and emit a reversible move/rename manifest plus an audit report so the whole batch can be checked, rolled back, and re-run idempotently. Use when a mixed literature/materials collection must actually be filed, tagged, renamed, and deduplicated — not merely given suggested labels.
---

# Literature & Materials Auto-Classification — 文献与资料自动分类

## Principle

A classification is only trustworthy if a second reviewer, given the
same files and the same taxonomy, files every item the same way —
and if every rename, move, and dedup decision can be undone. Every
assignment names the evidence that triggered it; every missing
metadata field stays visibly missing; every file operation is
recorded in a reversible manifest before it happens. A label list
without evidence, a filename built on invented metadata, and a
deduplication that deletes are not results.

## Runtime contract

- Inputs: `/input/case.json` and `task.md`, plus the actual case
  materials (files/directories, metadata exports, library records,
  administrative version notes, aliases). Read the actual files;
  never infer content from filenames or labels alone.
- Work under `/app/work`. Deliver under `/app/output/`:
  `result.json` carrying `case_id` and every field of the case
  output_contract, plus `classification.json` (per-item labels,
  evidence, confidence, tags, metadata completeness, proposed
  names/targets), `manifest.json` (reversible move/rename plan),
  and `audit_report.md`. When the case asks for the library itself
  to be reorganized, execute the manifest into the output directory
  (or the case-specified target) and deliver the organized files
  alongside the manifest — the manifest is what makes the result
  checkable and reversible.
- Write a provisional `result.json` early (honest partial state:
  inventory done, taxonomy fixed), then improve incrementally
  within budget (64 requests / 900 s).
- Honest status always: completed / partial with named limits.
  Never fabricate titles, authors, years, venues, DOIs, hashes, or
  file contents. Missing metadata is reported as missing.
- The bundled `classify_library.py` (Python 3, standard library
  only) implements taxonomy scoring with evidence trails, confidence
  tiers, tag canonicalization, metadata/DOI checks, naming with
  collision handling, hash/DOI/title dedup clustering with version
  roles, the reversible manifest, gold comparison, and the audit
  report, deterministically. It is a planner: it never moves or
  deletes files. Use it for the mechanical pass, then adjudicate
  its uncertain queue yourself (Step 5).

## Step 1 — Inventory before touching anything

1. List every input file/item: path, filename, type/extension,
   size, source, and read permission. Record the six elements the
   result must account for: file types, metadata fields, directory
   levels, duplicate files, version differences, permissions and
   sources.
2. Compute a content hash (SHA-256) per readable file. Hashes are
   the identity anchor for dedup, alias detection (same file under
   different names/paths), and post-move reconciliation. Unreadable
   or permission-denied files are inventoried with the failure
   recorded, never silently skipped.
3. Note aliases and administrative version notes supplied with the
   case (e.g. "this is the revised version", library export
   fields). Treat notes as claims to verify against metadata, not
   as ground truth; conflicts are flagged (Step 6).

## Step 2 — Fix the taxonomy BEFORE classifying

1. Define each category by **inclusion criteria** (checkable terms/
   features on title, keywords, abstract, venue), **exclusion
   criteria** (veto terms), a target folder path, and at least one
   worked example. Criteria a second reviewer cannot verify on the
   item itself do not belong in the taxonomy.
2. Declare the labeling mode: `multi_label` (cross-topic items get
   every passing category, one primary) or `single_label` (exactly
   one; near-ties go to review). Declare confidence thresholds now
   (assign minimum, high-confidence minimum and margin), not after
   seeing outcomes.
3. Always include an explicit **other/uncertain route**
   (`_review/uncertain/`). An item that matches nothing is a
   taxonomy signal, not an item to force into the nearest folder.
4. If the case supplies its own taxonomy or labeling standard,
   transcribe it into rules verbatim and note any term that cannot
   be operationalized — it becomes a named source of uncertainty.
5. Freeze the taxonomy file before classifying. Mid-run taxonomy
   changes are logged with their effect (Step 8 proposals need
   human approval; never edit the taxonomy silently).

## Step 3 — Extract metadata; missing stays missing

1. Extract title, authors, year, venue, DOI, abstract, keywords,
   document type from the strongest available source, in order:
   embedded document metadata / text layer → supplied library
   records → filename (last resort, flagged as filename-derived).
2. Validate DOIs syntactically after normalization (strip resolver
   prefixes, lowercase; `10.<registrant>/<suffix>`). An invalid DOI
   is flagged, never "corrected" into a plausible one.
3. Record per-item metadata completeness (which of title/authors/
   year/venue/DOI are present). Missing fields drive naming
   degradation (Step 7) and confidence limits (Step 4); they are
   never filled by guessing. Mojibake/encoding damage is reported
   with the affected field; repair only deterministic encoding
   artifacts and log before/after.
4. Scans without a text layer and encrypted/corrupt files: mark
   `text_available: false`, classify only on what exists (usually
   nothing → review queue), and say why.

## Step 4 — Classify with evidence and calibrated confidence

Score every item against every category with field-weighted term
evidence (title/keywords weigh most, abstract next, venue and
filename least). Exclusion hits veto a category. Then:

- **Decided, high**: top score ≥ high minimum, margin over the
  runner-up ≥ high margin, evidence from ≥2 field types.
- **Decided, medium**: top score ≥ assign minimum with evidence
  beyond the title.
- **Uncertain → review queue**, with a named reason:
  `no_category_evidence` (nothing matched — possible taxonomy
  gap), `below_assign_threshold`, `title_only_evidence` /
  `low_confidence_title_only` (only title/filename matched —
  title-only classification is low-evidence by definition),
  `all_passing_categories_vetoed_by_exclusion`,
  `ambiguous_tie_single_label` (single-label mode, top two within
  the margin).

Multi-label mode assigns every passing category and names the
primary (highest score; ties broken by category ID for
determinism, with the tie visible in the scores). Every assignment
carries its evidence trail: which terms matched in which fields.
Scores are published with the result so "why is this here?" is
answerable in one line.

## Step 5 — Adjudicate the uncertain queue

The queue is a deliverable, not a failure. For each queued item
state the deciding factor and the cheapest evidence that would
settle it (abstract, full text, metadata record). Adjudicate
yourself only where the provided materials contain that evidence,
citing the fragment. Everything else stays in `_review/uncertain/`
with its reason. A small, well-described review queue beats a
forced filing.

## Step 6 — Deduplicate and resolve version relations

Cluster items in this order (union-find over pairwise links):

1. **Exact duplicates**: identical SHA-256.
2. **Same DOI** after normalization.
3. **Near-duplicates**: normalized-title Jaccard ≥ 0.9 + same first
   author + year within 1 (this catches preprint/published pairs
   and cross-source re-exports; with a missing year, require
   Jaccard ≥ 0.95).

Within each cluster:

- Pick one **canonical** member: formal published version over
  preprint, then richer metadata, then lowest ID. The canonical
  stays in its category folder.
- **Exact duplicates** are archived under `_archive/duplicates/`,
  **preprint versions** under `_archive/versions/` — archived,
  never deleted. The manifest records both paths and the hash, so
  any archived copy can be restored.
- **Supplements** are related material, not duplicates: they stay
  filed in the category folder, linked to the canonical, with a
  `-supplement` name marker.
- **Consistency**: near-duplicates must share the canonical's
  primary category. A member classified elsewhere is adjusted to
  the canonical primary, with the adjustment (from/to/reason)
  recorded — never silently relabeled. If the canonical itself is
  uncertain, the cluster is flagged for review.
- Administrative version notes that conflict with metadata (note
  says "revised", hash equals the original) are reported as
  conflicts, not resolved by preference.

## Step 7 — Generate names from a declared template

Default template: `{first_author}-{year}-{title_slug}` (title slug
= first 8 words, illegal filename characters stripped, CJK kept).

- **Missing-field degradation is explicit**: no author →
  `unknown-author`, no year → `unknown-year`, no title → original
  filename stem; every degraded segment is listed per item. A
  degraded name is honest; an invented author is not.
- Truncate to the configured maximum length; record truncation.
- **Collisions** (two items proposing the same target path) get
  deterministic `-2`, `-3` suffixes in item-ID order, listed in
  the audit report. Same-name-different-version files are never
  overwritten: versions live in different archive folders by
  construction (Step 6).

## Step 8 — Batch organize via a reversible manifest

1. Emit `manifest.json` first: one entry per item (`move` /
   `rename` / `none`), from/to paths, SHA-256 before and expected
   after (moves preserve content), reason codes, and the inverse
   operation. This is the dry-run plan; review it before executing.
2. Execute exactly the manifest (when the case calls for actual
   reorganization). Rollback = apply inverse ops in reverse order.
   Resume after failure = skip entries already at their target;
   report skipped/failed/conflicting entries with recovery notes.
3. **Idempotency**: re-running on an already-organized library
   yields `op: none` for every item at its target. Verify with the
   manifest, not by assumption.
4. Reconcile after execution: input count = decided + uncertain;
   manifest covers each item exactly once; hashes unchanged.
   Counts that do not reconcile are reported as defects, not
   rounded away.
5. **Index recovery**: the manifest + classification.json together
   rebuild the library index (item → category, tags, version
   cluster, current path) at any time; a misfiled item is recovered
   by its inverse op, not by re-classifying from scratch.

## Step 9 — Audit report and taxonomy maintenance

Report: per-category counts, confidence distribution, metadata
missing tallies, the uncertain queue with reasons, dedup clusters
with retention decisions, naming degradations and collisions, and
reconciliation checks. Add:

- **Distribution sanity**: empty categories and >60% dominance are
  flagged as notes (taxonomy over-broad, or a category over-matching).
- **Gold comparison** when gold labels are provided: accuracy on
  decided items, and every disagreement analyzed (predicted labels
  + top scores shown; single-label gold vs multi-label prediction
  is a common benign cause — say which).
- **New-category proposals**: recurring terms among
  no-evidence items are proposed as candidate categories with
  example items. Proposals are proposals — the taxonomy changes
  only with human approval, and the change is versioned.

## Output (per case, follow output_contract fields)

`result.json`: case_id; taxonomy as applied (categories, mode,
thresholds); per-item records (source path, hash, metadata +
completeness, labels + primary, confidence, evidence trail, tags
with sources, cluster/role, proposed name + degradations, target
path); uncertain queue with reasons and deciding factors; dedup
clusters with canonical/retention decisions; collisions; summary
counts and reconciliation; gold comparison when applicable; run
status and uncertainties. `classification.json`, `manifest.json`,
`audit_report.md`: the same content in machine- and human-readable
forms. Every input item appears exactly once across
decided/uncertain, and exactly once in the manifest — coverage is
checked, not assumed. The three required result blocks map as:
资料结果 = classification + organized folders; 操作证据 = hashes,
manifest, audit report; 失败与恢复 = uncertain queue, skipped/
failed/conflict records with recovery notes.

## Failure handling

- **Corrupt/encrypted file, scan without text layer**: inventoried
  with `text_available: false`; metadata from filename only,
  flagged; routed to review unless other evidence decides it.
  Never invent extracted text.
- **Missing abstract/keywords**: title-only evidence caps
  confidence at low → review queue with the deciding factor named.
- **Invalid DOI / metadata conflict inside a cluster**: flagged
  per item; conflicts listed, never silently resolved by picking
  the convenient value.
- **Same name, different version or source**: distinct archive
  folders + deterministic suffixes; no overwrite, no deletion.
- **Permission denied / unreadable**: inventoried, hash recorded
  as unavailable, op = none with reason; the rest of the batch
  proceeds and the failure is reported with its recovery path.
- **Taxonomy gap** (item matches nothing): review queue +
  new-category proposal from recurring terms; never forced.
- **Ambiguous item** (two categories tie in single-label mode):
  review queue with both candidates and scores.
- **Empty batch / everything uncertain**: deliver the inventory,
  taxonomy, and queue with reasons; do not relax thresholds to
  manufacture filings.
- **Duplicate item IDs / malformed input**: hard error (exit 2)
  naming the problem; nothing is classified on ambiguous identity.

## Configuration

All knobs live in the taxonomy JSON consumed by
`classify_library.py`: `mode` (multi_label/single_label),
`categories` (id, label, path, inclusion terms, exclusion terms,
examples), `confidence` (assign_min, high_min, high_margin),
`synonyms` (tag canonicalization map), `tags.max_tags`, `naming`
(template, max_len). Field weights are fixed in the script
(title 3, keywords 3, abstract 2, venue 1, filename 1) and
published in every score breakdown. Changing the library's scheme
means writing a new taxonomy file — the engine and procedure stay
fixed. `sample/taxonomy.json` + `sample/items.json` +
`sample/gold.json` form a worked example; `sample/output/` shows a
full run with a preprint/published pair, an exact duplicate, a
supplement, an interdisciplinary item, an out-of-taxonomy item, a
metadata-free scan, an exclusion-veto case, and a naming collision
(see `self-test.md`). `sample/edge-items.json` exercises
title-only evidence, invalid DOIs, single-label ties, and
new-category proposals.

## Hard rules

- No assignment without an evidence trail; no forced filing —
  low confidence goes to the review queue with its reason.
- No fabricated metadata: missing authors/years/DOIs stay missing
  and degrade names honestly.
- Nothing is deleted. Duplicates and old versions are archived
  with a manifest entry and an inverse op.
- Taxonomy frozen before classification; changes are proposed,
  approved, and versioned — never silent.
- Every run is reproducible from the published taxonomy and
  idempotent on an organized library; reconciliation counts must
  balance or the imbalance is reported as a defect.
