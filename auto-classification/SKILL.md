---
name: literature-auto-classification
description: Organize a research file library reproducibly in three commands — init inventories the actual input files with hashes and permission bits, extracts metadata without inventing missing fields (including PDF Info/XMP metadata and hex-string text), fixes a taxonomy with definitions/boundaries/examples and justifies it (per-category derivation basis plus a mutual-exclusivity audit of shared terms, subset pairs, empirical overlap, and veto contradictions), pre-classifies every item with evidence anchors and a full evidence chain (criteria hit with verbatim quotes, criteria missed, score decomposition by field, vetoes, competing-category comparison, and the mechanical decision path), calibrated confidence, provisional filings for weak-but-real evidence, boundary adjudication records naming the deciding factors and settling evidence, and immediately writes a contract-complete result set plus organized copies in a topic/type/year hierarchy; build applies only the review decisions MISSING names, deduplicates and resolves preprint/published/supplement versions, generates collision-free names, builds a searchable index (CJK-bigram aware), answers case search questions from the library only, runs consistency self-verification (anchor re-matching, score recomputation, category cohesion, isolated-filing flags), diffs the result item-by-item against filename/title and naive-keyword baselines, and prints a MISSING list; verify independently re-checks contract completeness, coverage, hashes, index consistency, evidence chains, boundary records, taxonomy justification, and baseline diffs. Every item ends filed (decided or provisional with reasons), queued with the settling evidence named, or rejected with its reason — nothing is silently forced or dropped; originals are never moved or deleted. Use when a mixed literature/materials collection must actually be filed, tagged, renamed, deduplicated, and made searchable — not merely given suggested labels.
---

# Literature & Materials Auto-Classification — 文献与资料自动分类

## Do this first — 3 commands (the whole mandatory path)

```bash
python3 /skills/weekly-skill/classify_library.py init  --case /input/case.json --input-dir /input --work-dir /app/work/classify --output-dir /app/output
# Read the MISSING list init prints. Edit ONLY /app/work/classify/review.json
# for items it names: confirm a provisional filing by setting its
# primary_category, override a category, reject, correct metadata with a
# source, approve a proposed category. If MISSING names nothing you can
# settle from the materials, skip the edit — the init result already stands.
python3 /skills/weekly-skill/classify_library.py build --case /input/case.json --work-dir /app/work/classify --output-dir /app/output
python3 /skills/weekly-skill/classify_library.py verify --case /input/case.json --work-dir /app/work/classify --output-dir /app/output
```

Each command is self-contained (absolute paths, no shell variables), so
the three steps work even when every command runs in a fresh shell.

`init` alone already delivers a complete, honest result set in
`/app/output`: `result.json` (case_id + every output_contract field,
unfillable fields null and listed), `classification.json`,
`manifest.json`, `audit_report.md`, `library_index.json`/`.csv`,
`search_results.json`, `INDEX.md`, and the organized library copies
under `library/`. `build` re-runs the same assembly after your review
edits and prints the final `MISSING:` list. `verify` must print
`SELF_CHECK: PASS`; if it prints FAIL, fix the named check (usually a
review edit that broke coverage) and re-run build + verify. Never
hand-edit the output JSONs — all corrections go through
`review.json` so they stay auditable.

## What init does (so you know what you are reviewing)

1. **Inventory the actual files** under the input dir: path, type,
   size, SHA-256, readability. `case.json`/`task.md` are control
   files; metadata sidecars and administrative notes are evidence
   files (disposition `rejected: sidecar_evidence_file_not_a_document`,
   still inventoried and used). Unreadable files stay in the
   inventory with the failure recorded.
2. **Extract text and metadata** from what exists: labeled fields,
   headings, BibTeX/RIS, JSON/CSV sidecars and case-embedded records
   (merged by path/filename/DOI/title/hash, source named per field),
   Office XML, and PDF text (literal and hex Tj/TJ strings with
   full escape handling; odd-length hex strings are padded per spec,
   never fatal; strings decoding to CID glyph-code noise are dropped
   so a font without ToUnicode reports no text instead of fake text)
   plus PDF metadata — the Info dictionary
   (Title/Author/Keywords/CreationDate year) and XMP
   (dc:title/dc:creator/pdf:Keywords/prism:doi) fill fields the
   extracted text does not carry, with `pdf_info_dict`/`pdf_xmp`
   named as the source. Info values are read from the
   trailer-referenced Info object only (outline/bookmark `/Title`
   entries are never taken as the document title), garbage titles
   (word-processor leftovers, filename-like strings, placeholders)
   are rejected, a `dc:identifier` counts as a DOI only when
   DOI-shaped, and PDF metadata ranks **below** case/sidecar records
   at merge time (a reprint's CreationDate year never overrides a
   record's publication year). Encrypted PDFs with no extractable
   text are recorded as `pdf-encrypted-no-text`, never guessed at. DOIs are
   normalized and syntax-checked; an invalid DOI is flagged, never
   repaired. Missing authors/years/DOIs stay missing — they degrade
   names honestly (`unknown-author-unknown-year-…`), they are never
   guessed.
3. **Fix the taxonomy before classifying.** A supplied taxonomy is
   used verbatim; otherwise categories are derived deterministically
   (supplied labels → meaningful folders → recurring topic phrases →
   document types). Every category carries a definition, inclusion
   terms, exclusion (veto) terms, a boundary rule, and positive and
   negative examples; derived definitions say so
   (`definition_source`). Missing pieces are completed mechanically:
   positive examples come from batch items carrying inclusion
   evidence in any field (body-only terms count), else an explicitly
   marked illustration built from the inclusion terms; negative
   examples come from other categories' positives. Review-approved
   new categories are completed the same way, so a correct approval
   never fails verification for missing examples. The taxonomy is versioned
   (`taxonomy_version`) and frozen for the run; changes happen only
   through `review.json` and land in `change_log`. The run also
   emits a **taxonomy justification**: per category, the derivation
   basis (supplied vs derived, and from what), each inclusion
   term's discriminating power (how many classifiable items and how
   many filed members it matches; terms matching >60% of items are
   flagged low-discrimination), veto-hit counts, and member counts;
   plus a **mutual-exclusivity audit** — inclusion terms shared by
   two categories, token-subset term pairs (a broad term in one
   category subsuming a narrower term in another), empirical
   overlap (items scoring/passing in two categories), and veto
   contradictions (an exclusion term that is another category's
   inclusion term or appears in its positive examples). Overlaps
   are reported, not hidden: multi-label mode keeps both labels,
   single-label mode files the tiebreak winner provisionally with
   both candidates named.
4. **Pre-classify with evidence.** Field-weighted term scoring
   (title/keywords 3, abstract 2, body/venue/filename 1); exclusion
   hits veto. Body evidence is made independent first (title and
   abstract text are stripped from the body field, so a title match
   cannot inflate itself into multi-field evidence); filename stems
   are split on `_`/`-` so filename evidence can actually match.
   Every assignment carries evidence anchors — the matched term,
   the verbatim quote, and its locator (`path#abstract`, `path:L12`,
   …) — and a full **evidence chain** per item: for every category
   with any score or veto, the criteria hit (term, per-field score,
   verbatim quote, locator), the criteria missed, the score
   decomposition by field, vetoes with quotes, and a verdict
   (primary/label/competitor_passing/competitor_below_threshold/vetoed/
   no_evidence); quotes are windowed around the match so every quote
   actually contains its term; then
   the mechanical **decision path** — vetoes applied, threshold
   outcome, evidence fields, margin vs the strongest competitor,
   tiebreak rule when scores tie, the confidence rule that fired,
   rescue/review/cluster adjustments when they occurred. Confidence
   is calibrated: high needs score ≥ high_min, margin ≥
   high_margin, ≥2 evidence fields.
5. **File provisionally on weak-but-real evidence; queue only the
   truly undecidable.** Any non-vetoed evidence earns a filing:
   below-threshold scores, title-only evidence, and single-label
   near-ties (deterministic tiebreak: more evidence fields, then
   category id) are filed as **provisional** — organized into the
   category folder, flagged `provisional` with reasons, listed in
   MISSING and the review queue with the settling evidence named.
   Only zero-evidence items and items whose every evidence-bearing
   category is vetoed stay `needs_human`. Every boundary case —
   provisional filing, near-tie (margin below high_margin),
   multi-label overlap, a veto that changed the outcome, a
   cluster-aligned filing — gets a **boundary adjudication record**
   (`boundary_adjudications`): the candidate categories with scores,
   evidence fields, top terms, and vetoes; the deciding factors
   (margin, tiebreak, veto quote, field independence); and the
   settling evidence that would confirm or overturn the filing,
   naming the specific unmatched inclusion terms and competitor
   terms. Under a **derived**
   taxonomy, zero-evidence items first get rescue categories derived
   from their own recurring phrases (shared-phrase clusters, then
   singletons; labeled `derived_rescue_*`, logged, membership
   provisional); a supplied taxonomy is never extended silently —
   its gaps stay `needs_human` with a threshold-gated proposal.
   Every item ends with exactly one disposition: `classified`
   (decided or provisional), `needs_human`, or `rejected`
   (unsupported/unreadable, permission denied, sidecar evidence
   file, review rejection — each with its reason and recovery
   attempts). Coverage is arithmetic: input = classified +
   needs_human + rejected, checked by verify; status stays
   `partial` while any provisional filing is unconfirmed.
6. **Deduplicate and resolve versions.** Clusters link by SHA-256 →
   DOI → title+author+year. One canonical member (formal version
   over preprint, then richer metadata) stays filed; exact duplicates
   archive to `_archive/duplicates/`, preprints to
   `_archive/versions/`, supplements stay filed as related material.
   Near-duplicates must share the canonical's primary category;
   adjustments are recorded, never silent. A cluster-aligned member
   with no evidence of its own (e.g. a textless scan of a filed work)
   carries a `cluster` evidence anchor naming the cluster, its link
   basis (hash/DOI/title), and the canonical member — same-work
   identity is its stated filing basis, re-verified by the
   consistency self-check. Administrative notes that
   contradict hashes (e.g. "revised version" with an identical hash)
   are reported as conflicts.
7. **Name, organize, index.** Names come from the declared template
   with explicit missing-field degradation and deterministic
   collision suffixes. Organized copies follow a topic → document
   type → year hierarchy: `library/<category path>/…`, with a
   document-type subfolder when the category holds more than one
   type; every record carries `type_axis` and `year_axis`, and the
   `directory_hierarchy` fact spells out the tree with counts.
   Copies are hash-verified against the manifest; originals are
   never moved or deleted, and rollback is removing the copies via
   the manifest inverses. `library_index.json`/`.csv` plus an
   inverted `search_index` make the result searchable, and case
   search questions are answered from the library only — a no-hit
   question is reported as `no_hit_in_library`, never answered from
   outside knowledge. Published/preprint wording in a question
   ranks the canonical or preprint member first. The result also
   carries `file_types` (extension/type tallies, unreadable and
   no-text-layer items), `version_relations` (cluster canonicals
   and members), `tag_vocabulary` (canonical tags with counts and
   the synonym map), and per-file permission bits (`mode_octal`,
   readable/writable) so file type, metadata, hierarchy, duplicates,
   versions, permissions, and sources are each accounted for.
   Search is CJK-aware: unsegmented Chinese text is indexed and
   queried by character bigrams (Latin terms keep word-boundary
   matching), so a Chinese question can hit a Chinese document and
   a Chinese no-hit is still reported honestly. A CJK-only match
   needs real coverage (≥2 matched bigrams covering ≥25% of the
   query's bigrams); sharing one generic bigram （研究/方法/分析） is
   not treated as an answer.
8. **Self-verify and diff against baselines.** The consistency
   block re-derives its own claims: every evidence anchor is
   re-matched against its field text (review-supplied anchors are
   checked for a non-empty quote instead), every stored score
   triple is recomputed from the source items, category cohesion
   (mean pairwise Jaccard of member evidence-term sets) and
   isolated filings (a member sharing no evidence term with any
   other member of its category) are reported, and label
   co-occurrence pairs are counted. Anchor or score mismatches are
   problems; cohesion and isolation are notes for the reviewer.
   `baseline_comparison` then diffs the full pipeline item-by-item
   against two baselines on identical inputs: the same taxonomy on
   filename+title only, and a naive keyword counter (filename+title
   term counts, no threshold, no veto, no field weights). Each item
   gets a diff class (agree / baseline missed filing / baseline
   wrong top / veto avoided / baseline top but full pipeline queued
   / both unfiled) with a reason; the naive baseline's filings into
   vetoed categories are counted by item id, and dedup/naming gain
   is quantified (archive members, same-basename-different-path
   collision groups). It compares coverage, evidence completeness,
   and error classes; accuracy is claimed only when gold labels are
   supplied (legacy mode reports gold agreement).

## Reviewing MISSING (your only manual step)

`review.json` is pre-filled with one entry per `needs_human` item
and per provisional filing (the latter shows
`provisional_filed_under`). For each, do exactly one of:

- **confirm a provisional filing**: set `primary_category` to the
  filed category (or a better one) with a `rationale` and an
  `evidence_quote` copied from the item itself. The rebuild marks
  it decided.
- **override**: set `primary_category` (and `labels` in multi-label
  mode) with a `rationale` and an `evidence_quote` copied from the
  item itself. Use this only when the materials contain the deciding
  evidence (abstract, full text, metadata record).
- **reject**: `decision: "reject"` with a rationale (out of scope,
  not a document, duplicate identity you cannot resolve).
- **leave it**: provisional filings stay filed and flagged;
  `needs_human` items stay in `_review/uncertain/` with their
  reason and settling evidence named. An honest flag beats a
  silent guess either way.

Competing categories are shown per item (`adjudication`:
top-3 scores, margin, why the primary won), and the full
`evidence_chain` plus the item's `boundary` record (when present)
show every candidate's criteria hit/missed, the deciding factors,
and the settling evidence — read those before overriding. In
multi-label mode, passing secondary categories are retained as
labels; in single-label mode a near-tie is filed provisionally
under the deterministic tiebreak winner, with both candidates
named for your adjudication.

**New-category proposals** appear when ≥ threshold unclassified
items share a recurring term/doc-type/venue (threshold =
max(2, ⌈10% of batch⌉), printed in the output). Approve one by
adding a `taxonomy_changes` `add_category` entry with definition,
boundary rule, inclusion terms, and examples; the rebuild then
classifies those items and logs the change. Proposals are never
applied silently.

**Metadata corrections** go in `metadata_corrections` and must cite
a `source`; the correction is recorded in `metadata_sources`.
Correcting a field you cannot source is fabrication — leave it
missing instead.

## Consistency and gain evidence (built in, not asserted)

- Same-work split primaries, decided-despite-veto,
  decided-without-evidence, missing taxonomy definitions/examples,
  and >60% category dominance are mechanically checked
  (`consistency` in the output; problems appear in MISSING).
- The same block self-verifies the evidence itself: anchor
  re-matching (every anchor's term must actually occur in its
  field text), score recomputation (stored scores must reproduce
  from the source items), category cohesion, isolated filings,
  and label co-occurrence. A tampered score or a fabricated anchor
  surfaces as a consistency problem, and `verify` fails on it
  (`self_verification_clean`).
- `verify` additionally requires: an evidence chain with a
  non-empty decision path and a primary verdict for every decided
  item (`evidence_chains_present`); boundary records that cover
  every provisional filing and match the per-item records
  (`boundary_records_consistent`); a taxonomy justification whose
  category basis covers every category
  (`taxonomy_justification_present`); and baseline diff classes
  that account for every item (`baseline_diff_consistent`).
- `baseline_comparison` (step 8 above) reports the per-item diff
  classes against the filename+title baseline and the naive
  keyword baseline, the baseline errors the full pipeline avoided
  (by item id and reason), and dedup/naming gain. It compares
  coverage and evidence completeness; accuracy is claimed only
  when gold labels are supplied (legacy mode reports gold
  agreement).
- Re-running build is byte-identical; verify re-derives coverage,
  contract honesty, organized-copy hashes, and index consistency
  from the delivered files, so a tampered or hand-edited result
  fails.

## Output contract

`result.json` carries `case_id`, `status` (`completed` only when
nothing is unfilled, queued, provisional, rejected, or in conflict;
otherwise `partial` with `missing` naming every limit), and every
output_contract field filled semantically from the generated
artifacts (inventory, classification, manifest, duplicates/versions,
review queue including provisional filings, rejected items,
conflicts, recovery, search results, index, organized files,
directory hierarchy, file types, version relations, tag vocabulary,
permissions, audit report, baseline comparison, taxonomy
justification, boundary adjudications, evidence chains,
consistency, uncertainties, change log). Filling is two-level:
exact/alias match with the longest alias winning （分类体系 beats
分类， 目录层级 beats 目录， 类目论证/证据链/边界处理/一致性检查 and
their English counterparts map to the justification/chain/boundary/
consistency facts), then token overlap with CJK bigrams. In
`result.json` the evidence chains are compact (decision path,
verdicts, criteria terms; full verbatim quotes and locators live in
`classification.json` and in each record's `evidence_anchors`), so
the same evidence is not triplicated across result blocks. A field
with no honest source stays `null` and is listed in
`unfilled_contract_fields`. The three required result blocks map
as: 资料结果 = classification + organized `library/`; 操作证据 =
hashes, manifest, audit report, index, evidence chains, taxonomy
justification, consistency self-verification; 失败与恢复 = review
queue, rejected items, conflicts, boundary adjudications, and
recovery records (extraction attempts, rollback via manifest
inverses, index rebuild from manifest + classification).

## Failure handling

- **Corrupt/encrypted file, scan without a text layer**: inventoried
  with `text_available: false` and the extraction attempt recorded
  (encrypted PDFs are named `pdf-encrypted-no-text`; CID glyph-code
  noise without a ToUnicode map reports `pdf-no-text-layer`, not
  fake text; Info/XMP metadata still fills what it honestly can);
  classified only on surviving metadata, else `needs_human` with
  the settling evidence named. Extracted text is never invented.
  One malformed PDF stream or hex string never loses the whole
  document: extraction failures degrade per string, then per file,
  with the failure recorded.
- **Permission denied**: inventoried, hash unavailable, disposition
  `rejected: permission_denied`; the rest of the batch proceeds.
- **Same name, different version/source**: distinct archive folders
  plus deterministic suffixes; no overwrite, no deletion.
- **Metadata conflict inside a cluster** (note vs hash, DOI vs
  title): reported in `conflicts`, never resolved by preference.
- **Taxonomy gap**: review queue + threshold-gated new-category
  proposal; thresholds are never relaxed to manufacture filings.
- **Empty batch / everything uncertain**: the inventory, taxonomy,
  and queue are still delivered with reasons.
- **Bad case JSON / missing input dir**: init still writes a
  contract-complete partial set naming what is missing; verify
  reports the gap instead of crashing.

## Legacy mode (items + taxonomy JSON)

`python3 classify_library.py --items items.json --taxonomy taxonomy.json [--gold gold.json] --out-dir out`
runs the original mechanical pass (classification/manifest/audit
only, exit 1 when the review queue is non-empty). Use it when an
inventory JSON already exists; the v2 commands above are the default
for case runs. `sample/taxonomy.json` + `sample/items.json` +
`sample/gold.json` are the legacy worked example; `sample/case.json`
+ `sample/input/` are the v2 worked example (run the three commands
at the top with those paths — see `self-test.md`).

## Configuration

Taxonomy knobs: `mode` (multi_label/single_label), `categories`
(id, label, path, definition, boundary_rule, inclusion, exclusion,
positive/negative examples), `confidence` (assign_min, high_min,
high_margin), `synonyms` (tag canonicalization), `tags.max_tags`,
`naming` (template, max_len), `new_category_threshold`. Field
weights are fixed in the script and published in every score
breakdown. Changing a library's scheme means a new taxonomy version
through `review.json` — the engine and procedure stay fixed.
Templates: `templates/taxonomy.template.json`,
`templates/items.template.json`, `templates/review.template.json`.

## Hard rules

- No assignment without an evidence anchor and an evidence chain:
  the chain must show the criteria hit (with quotes), the criteria
  missed, the competing categories' scores, and the decision path.
  Weak-but-real evidence files provisionally (flagged, reasons
  named, confirmable in review, boundary record attached); zero
  evidence or an all-vetoed item is never filed on a guess — it
  queues with its reason and settling evidence.
- Taxonomy overlaps are reported, never hidden: shared terms,
  subset pairs, empirical overlap, and veto contradictions appear
  in the justification audit even when they make the scheme look
  imperfect.
- No fabricated metadata: missing authors/years/DOIs stay missing
  and degrade names honestly; corrections cite a source.
- Nothing is deleted and originals are never moved. Duplicates and
  old versions are archived as copies with a manifest entry and an
  inverse op.
- Taxonomy frozen before classification; changes are proposed,
  approved in `review.json`, and versioned — never silent.
- Every run is reproducible from the published taxonomy; coverage
  counts must balance or the imbalance is reported as a defect.
