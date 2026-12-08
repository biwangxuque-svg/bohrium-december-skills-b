# Self-test — literature-auto-classification

All sample data below is constructed for testing (labeled as such); every
number quoted is from a real run of `classify_library.py` in this package.
Reproduce with:

```
python3 sample/selftest_v5.py
python3 sample/selftest_v4.py
python3 sample/selftest_v3.py
python3 sample/selftest_v2.py
python3 classify_library.py init --case sample/case.json --input-dir sample/input --work-dir /tmp/acv2/work --output-dir /tmp/acv2/out
python3 classify_library.py build --case sample/case.json --work-dir /tmp/acv2/work --output-dir /tmp/acv2/out
python3 classify_library.py verify --case sample/case.json --work-dir /tmp/acv2/work --output-dir /tmp/acv2/out
python3 classify_library.py --items sample/items.json --taxonomy sample/taxonomy.json --gold sample/gold.json --out-dir sample/output
python3 classify_library.py --items sample/edge-items.json --taxonomy sample/taxonomy.json --out-dir sample/edge-output
```

Exit code 1 in the two legacy runs is expected: it means "completed, uncertain queue
non-empty" (see SKILL.md), not a crash.

## v5 truth suite (`sample/selftest_v5.py`, 26/26 passed; v4 54/54, v3 35/35, v2 39/39 regressions pass with assertions unchanged)

v4 scored 62.3333 on the platform (v3 65.6667). A realistic-case
audit — publisher-style PDFs (outline `/Title` before the Info
dictionary, a Word-leftover Info title, a reprint CreationDate,
an odd-length hex string, CID glyph codes, an empty-password
encrypted PDF, a same-work scan), organizer records with aliases
and admin notes, a supplied body-only-term category without
examples, and Chinese search questions — reproduced defects in the
v4 additions, each now fixed and asserted:

- **Odd-length hex strings** raised `ValueError` in `bytes.fromhex`
  and lost the whole PDF's text and metadata (`extraction_failed`).
  Hex is now padded per spec (`_hex_bytes`); the publisher PDF
  extracts and is decided.
- **Info metadata scope/priority**: the whole-file `/Title` regex
  took the outline title "Introduction", and Info fields filled
  before case records, so a 2025 reprint year and the bookmark
  title replaced the record's 2019 title/year (`Doe-2025-Introduction.pdf`,
  demoted to provisional). Info values now come from the
  trailer-referenced Info object only, garbage titles (Word
  leftovers, filename-like, placeholders) are rejected, and PDF
  metadata merges below records. With a record: title/year/name
  correct, status decided. Without one: title honestly missing,
  never "Introduction".
- **Category examples**: a supplied category whose terms occur
  only in body text got no positive examples (title/abstract-only
  matching), so verify FAILed 16/17 on correct output and review
  could not fix it; a review-approved `add_category` without
  examples failed the same way. Completion now uses any-field
  evidence, then explicitly marked illustrations, and applies to
  review-added categories. Verify passes 17/17 before and after
  the review approval; the approved category actually files the
  body-term item.
- **Anchor quotes** from the head of a one-line PDF body did not
  contain their matched term. Quotes are now windowed around the
  match (word-boundary snapped); every body anchor quote contains
  its term.
- **CJK search** answered "深海热泉微生物群落的研究方法分析" from
  generic bigrams （方法/深海， 2/15 coverage). CJK-only matches now
  need ≥2 bigrams covering ≥25% of the query bigrams; the question
  is honestly `no_hit_in_library`, the real hit question still
  ranks zh_doc first, and English ranking is unchanged.
- **CID glyph noise** counted as extracted text
  (`pdf-stream-text`). Per-string quality gating now reports
  `pdf-no-text-layer`; the item still files provisionally on its
  Info title.
- **Cluster/review anchors**: a zero-evidence same-DOI twin aligned
  by cluster now carries a `cluster` anchor (cluster id, link
  basis, canonical) that the anchor re-match validates; a review
  override without a quote anchors on its recorded rationale.
  Unit checks assert both, plus odd-hex padding, garbage-title
  detection, and the quality gate.
- **result.json** evidence chains are compact (decision path,
  verdicts, criteria terms, pointer to the full chain);
  `classification.json` keeps verbatim quotes. Rebuilds remain
  byte-identical.

## v4 truth suite (`sample/selftest_v4.py`, 54/54 passed; v3 35/35 and v2 39/39 regression suites also pass)

v3 scored 65.6667 on the platform (v1 66.6667, v2 61.6667, platform
best 70.6667): provisional filing fixed the queue inflation, but a
rubric audit found the remaining gap in classification rigor — no
taxonomy justification or mutual-exclusivity audit, anchors without
criteria hit/missed or competitor comparison, generic settling
evidence for boundary items, no anchor/score self-verification,
baseline counts without per-item diff attribution, Chinese search
broken on unsegmented text, and PDF extraction limited to literal
text with no metadata. v4 adds taxonomy justification with a
mutual-exclusivity audit, per-item evidence chains with a mechanical
decision path, boundary adjudication records, consistency
self-verification (anchor re-matching, score recomputation, category
cohesion, isolated filings), per-item baseline diff classes with a
naive keyword baseline and dedup/naming gain evidence, CJK-bigram
search, and PDF Info/XMP metadata plus hex-string text. Two real
bugs found by the v4 audit and fixed: an empty `Keywords:` line
swallowed the following line (the label regex `\s*` crossed the
newline, so abstracts were misparsed as keywords), and filename
evidence never matched underscore filenames (stems are now split on
`_`/`-` before word-boundary matching).

**Case C — supplied multi-label taxonomy** (4 categories: quantum
sensing and ocean observing share the inclusion term `sensor`;
clinical therapy vetoes `animal model`; materials chemistry carries
a CJK inclusion term. 14 items: strong multi-field, abstract-only,
veto trap, exact tie, title-only provisional, a materials trio with
one isolated member, two same-basename files in different
subfolders, a Chinese document, and three constructed PDFs —
Info-dictionary + hex-string text, XMP metadata, encrypted).
Lazy init: `classified=13 provisional=1 needs_human=1 rejected=0`,
`SELF_CHECK: PASS` including the five new verify checks
(`evidence_chains_present`, `boundary_records_consistent`,
`taxonomy_justification_present`, `baseline_diff_consistent`,
`self_verification_clean`). Verified by assertion:

- Mutual-exclusivity audit names the shared term `sensor`
  (ocean-observing + quantum-sensing), the subset pair
  `sensor` ⊂ `quantum sensor`, and empirical overlap with 3 items
  passing both categories; veto contradictions are empty on this
  clean taxonomy; the materials basis reports 5 classified members
  and per-term discriminating-power counts.
- The strong item's evidence chain gives ocean-observing verdict
  `label` with `criteria_missed == ["ocean buoy", "wave glider"]`,
  score-by-field sums equal to category scores, verbatim quotes
  containing the matched terms, and a decision path with
  assign-threshold, margin, and confidence-rule lines. The veto
  trap's chain records clinical-therapy as `vetoed` with the
  `animal model` quote and an `exclusion_veto:` path line.
- Boundary records: the tie carries `near_tie` +
  `multi_label_overlap` with a `margin 0` deciding factor; the
  provisional item's settling evidence names the unmatched terms
  `quantum sensor`/`sensor`; the veto trap carries
  `veto_decided_outcome` with `animal model` in its deciding
  factors.
- Consistency self-verification: anchor re-matching and score
  recomputation report zero mismatches (14 items recomputed); the
  spectroscopy-only materials item is flagged as an isolated
  filing; materials cohesion is reported over 5 members. Unit-level
  tampering (stored score +5, fabricated anchor term) is detected
  as `score_recomputation_mismatch` / `anchor_field_mismatch`.
- Baseline diffs: the abstract-only item is
  `baseline_missed_filing`; the veto trap is `baseline_wrong_top`
  with a veto reason, and the naive keyword baseline counts it
  under `would_file_into_vetoed_item_ids`; diff classes sum to 14;
  the `report.txt` basename collision group is counted in
  dedup/naming gain.
- PDFs: Info metadata yields title/authors/year 2024 with source
  `pdf_info_dict`, and the hex-string Tj text is extracted and
  classified; XMP yields title/authors/DOI with source `pdf_xmp`;
  the encrypted PDF records `pdf-encrypted-no-text` and stays
  `needs_human`.
- Search: `哪些文件讨论了催化治疗？` hits the Chinese document
  first via bigrams; `深海热泉微生物群落的分布` is an honest
  `no_hit_in_library`; the English magnetometer-readout question
  still ranks the strong item first.
- Contract: `类目论证/证据链/边界处理/一致性检查` and
  `taxonomy_justification/evidence_chain/boundary_adjudications/
  consistency_check` all fill; only the planted unfillable field
  stays null. Confirming the provisional item in review adds a
  `review`-field anchor and a `review_override` decision-path line
  with self-verification still clean; deleting
  `boundary_adjudications` from `classification.json` makes verify
  FAIL; rebuilds are byte-identical.

**Case D — derived taxonomy** (4 items, two topics): the
justification reports `derived: true` with a derivation string per
category, the `evidence_chains` fact covers all four items, and
verify passes.

## v3 truth suite (`sample/selftest_v3.py`, 35/35 passed)

Two constructed cases, run end-to-end through the CLI:

**Case A — supplied taxonomy, single-label** (6 items: strong,
below-threshold title-only, title-only passing, exact tie, vetoed,
zero-evidence). Lazy init: `classified=4 provisional=3 needs_human=2
rejected=0`, coverage balanced, `SELF_CHECK: PASS`. The
below-threshold item (title term only, score 3) and the title-only
passing item (score 6, title field only) are **filed provisionally**
under Quantum Sensing with reasons `below_assign_threshold` /
`low_confidence_title_only` and verbatim anchors; the exact 5–5 tie
is filed provisionally with `ambiguous_tie_single_label` and both
candidates named; the vetoed and zero-evidence items stay
`needs_human`. All three provisional filings appear in MISSING and
the review queue. A Chinese contract (`目录层级/文件类型/版本关系/
标签词表/分类体系/权限/暂定归类`) fills completely — longest-alias
priority routes 分类体系 to the taxonomy and 目录层级 to the
hierarchy fact — leaving only the planted unfillable field null.
Confirming one provisional filing in `review.json` makes it decided
after build (provisional 3 → 2); rebuilds are byte-identical.

**Case B — derived taxonomy, 9-document-style batch** (3 ML docs
including an exact duplicate, 2 economics docs, 1 geology singleton,
1 textless scan). The duplicate clusters and archives; the
economics pair files under a derived topic category; the geology
singleton gets a **rescue category** derived from its own phrases
(logged in `change_log`, membership provisional); the scan stays
`needs_human` (no text, nothing invented). Coverage balances and
verify passes.

Bugs found and fixed during v3 testing: body-field evidence leaked
the title/abstract text, inflating title-only matches into
multi-field evidence (body now strips title/abstract before
scoring); a rejected sidecar record briefly carried a provisional
flag (provisional now requires disposition `classified`); cluster
consistency alignment now clears the provisional flag it resolves.

## v2 case-contract driver (sample/case.json + sample/input/, 15 files)

Planted structure: a published/preprint/exact-copy triple
(ml_published/ml_preprint/ml_published_copy), a supplement pair
(catalyst_main/catalyst_supplement), a competing multi-label item
(catalyst_therapy), an exclusion-boundary item (animal_model), three
out-of-taxonomy economics items (econ1–3), a metadata-free scan
(scan_0042), an unsupported file (broken.bin), and two sidecar evidence
files (metadata.csv, admin_notes.md) whose "revised version" note
contradicts the copy's identical hash. The case contract includes a
deliberately unfillable field (`journal_submission_id`) and three search
questions, one with no library hit.

Real lazy-agent run (init + build, no review edits):
`items=15 classified=7 provisional=0 needs_human=5 rejected=3 status=partial`,
`SELF_CHECK: PASS (12/12)`.

- Classified (7): ml_published (canonical), ml_preprint
  (`preprint_version` → `_archive/versions/C2/`), ml_published_copy
  (`duplicate` → `_archive/duplicates/C2/`), clinical_trial,
  catalyst_main (canonical), catalyst_supplement (stays filed),
  catalyst_therapy (primary materials-chemistry 15, labels
  materials+clinical+machine-learning; competing scores 15/12/9,
  margin 3, adjudication reason recorded). Every classified item
  carries evidence anchors with verbatim quotes and locators.
- needs_human (5): animal_model
  (`all_passing_categories_vetoed_by_exclusion`), econ1–3
  (`no_category_evidence`), scan_0042 (`no_category_evidence`, name
  degraded to `unknown-author-unknown-year-scan_0042.txt`, title left
  null — not invented).
- rejected (3): broken.bin (`unsupported_or_unreadable_format`),
  metadata.csv and admin_notes.md
  (`sidecar_evidence_file_not_a_document` — used as evidence, not
  filed as literature).
- Conflicts (1): `ml_published_copy` —
  `admin_note_claims_revision_but_hash_identical` (identical to
  ml_published), reported once on the copy.
- New-category proposal: `inflation` over econ1–3 (support 3 ≥
  threshold 2). Approving it in review.json and rebuilding classifies
  all three as economics; rejecting animal_model in review is applied
  with its rationale; both land in the taxonomy change log.
- Search: "catalyst therapy" → catalyst_therapy first; "published
  version of Deep Neural Networks…" → ml_published first (canonical
  boost; sidecars excluded); "quantum gravity" →
  `no_hit_in_library`, reported in MISSING rather than answered.
- Contract: all 16 fields present; `journal_submission_id` null and
  listed in `unfilled_contract_fields`; status `partial`.
- Baseline comparison (same taxonomy/thresholds): filename+title-only
  decided 0 under the confidence gates (7 top-score assignments),
  full pipeline classified 7, all 7 evidence-anchored.
- Organized copies: 15/15 hash-verified; originals untouched;
  rebuild byte-identical; tampering with result.json counts makes
  verify FAIL; platform-layout simulation (skill copied to a
  `weekly-skill` dir, run from `/`) passes init→build→verify.

Truth suite: `sample/selftest_v2.py` — **39/39 passed** (lazy path,
review approval/rejection, determinism, tamper detection, platform
layout, legacy regression byte-identical to the v1 sample output).

Bugs found and fixed during v2 testing: a mixed exact-duplicate +
preprint cluster was typed `exact_duplicate` and the preprint archived
as a duplicate (now `version_pair_preprint_published` with per-member
roles); the revision conflict was reported on both hash twins and
duplicated per note (now once, on the non-canonical copy); the
title-only baseline leaked body text through `text_excerpt` (now
cleared, with top-score assignments reported separately); search hits
included sidecar files and ranked the preprint first for a
"published version" query (sidecars excluded, canonical/preprint
boosts added); cluster IDs skipped numbers (now sequential).

## Main sample (14 items, 4-category multi-label taxonomy)

Planted structure: a preprint/published pair (i01/i02), an exact duplicate
download under an alias filename (i03/i04, same SHA-256), a supplement
(i06 of i05), an interdisciplinary item (i07), an out-of-taxonomy economics
paper (i08), a title-only ambiguous item (i09), a metadata-free scan
(i10, `text_available: false`), a Chinese-language item (i11), a
gold-disagreement candidate (i12), an exclusion-veto case (i13, neural
network *hardware*), and a naming collision (i03/i14, same author/year and
same 8-word title slug).

Real output (`items=14 decided=10 uncertain=4 clusters=3 collisions=1`):

| item | outcome | primary (score) | notes |
|---|---|---|---|
| i01 | decided, high | machine-learning (22) | canonical of C1; tags show synonym merge `ML` → `machine learning` |
| i02 | decided, high | machine-learning (20) | C1 `version_pair_preprint_published`, role `preprint_version` → `_archive/versions/C1/` |
| i03 | decided, high | clinical-medicine (28) | canonical of C2 |
| i04 | decided, high | clinical-medicine (28) | C2 `exact_duplicate` (hash match) → `_archive/duplicates/C2/` |
| i05 | decided, high | materials-chemistry (28) | canonical of C3 |
| i06 | decided, high | materials-chemistry (25) | C3 `supplement_relation`, stays in category folder, name carries `Supplementary-Information` |
| i07 | decided, high | materials-chemistry (13) | multi-label: materials + clinical-medicine + machine-learning |
| i08 | uncertain | — | `no_category_evidence` (economics, outside taxonomy) → `_review/uncertain/` |
| i09 | uncertain | — | `no_category_evidence` (title-only, no matching terms) |
| i10 | uncertain | — | `no_category_evidence`; name degraded: `unknown-author-unknown-year-scan_0042.pdf` (first_author/year/title all missing, none invented) |
| i11 | decided, high | ecology-environment (29) | CJK terms matched （生态系统/生物多样性/湿地）; DOI `https://doi.org/10.1000/ECO.2023.009` normalized and validated |
| i12 | decided, high | materials-chemistry (13) | labels include ecology-environment (8); gold says ecology → disagreement (below) |
| i13 | uncertain | — | `all_passing_categories_vetoed_by_exclusion` (ML score 8 but `hardware accelerator` exclusion vetoes) |
| i14 | decided, high | clinical-medicine (28) | naming collision with i03 resolved deterministically: `...-with-2.pdf` |

Per-category primaries: clinical 3, ecology 1, machine-learning 2,
materials 4. Metadata missing tally: authors 1, doi 2, title 1, venue 2,
year 1 — all from i09/i10, reported rather than filled.

Gold comparison (7 gold labels): agree 6/7, accuracy on decided 0.857.
The single disagreement is i12: gold = ecology-environment, predicted
primary = materials-chemistry (13 vs 8) with ecology retained as a second
label. The audit report shows both scores and the likely cause (gold is
single-label; the item is genuinely cross-topic) — the disagreement is
analyzed, not hidden, and the item is still filed with both labels.

Reconciliation (in `audit_report.md`): input = decided + uncertain
(14 = 10 + 4); manifest covers each item exactly once; every manifest
entry carries `sha256_before`/`sha256_expected_after` and an inverse op.

## Edge sample (6 items)

- e1/e2 (title-only matches): under v3 both are **filed
  provisionally** (`low_confidence_title_only`) with anchors and
  settling evidence named — title/filename evidence alone never
  decides an item outright, but it no longer leaves it unfiled.
- e3/e4 (two economics items): `no_category_evidence`, and the audit
  report emits new-category proposals from recurring title terms
  (`inflation`, `monetary`, `policy` → items e3/e4), marked as requiring
  human approval.
- e5 (DOI `10.123/bad-doi`): classified machine-learning, high, with
  `doi_valid: false` flagged — the DOI is reported invalid, not repaired.
- e6 (catalyst/therapy, scores 8 vs 8): multi-label mode → decided,
  medium, both labels. Re-run with `mode: single_label` → filed
  provisionally with `ambiguous_tie_single_label`, candidates both
  listed. Same evidence, mode-appropriate behavior.

## Determinism, idempotency, failure paths (real checks)

- Re-running the main sample into a second directory produces
  byte-identical outputs (`diff -r` clean).
- Feeding the organized paths back as input paths (simulating a second
  run on an already-organized library) yields `op: none` for 14/14
  manifest entries — the plan is idempotent.
- Duplicate item IDs in the input → exit 2 with
  `error: duplicate item ids: ['i01']`; nothing is classified on
  ambiguous identity.

## Bugs found and fixed during testing

1. Supplement filenames kept a stray em-dash and a redundant
   `-supplement` suffix; the slugifier now strips all non-word
   characters and the suffix is skipped when the title already says
   "Supplementary".
2. The supplement cluster (i05/i06) was typed `near_duplicate`; it is now
   `supplement_relation`, matching the retention rule (supplements stay
   filed, only true duplicates/versions are archived).
3. Title-only low-evidence was only recorded when a category passed the
   threshold; it is now also recorded on the below-threshold path.
4. Latin term matching missed plurals ("Neural Networks" vs term
   "neural network"); matching now tolerates a trailing plural "s"
   (i01 ML score 17 → 22 with title evidence correctly counted).
5. (v4) An empty `Keywords:` line swallowed the following line as
   its value (the label regex `\s*` crossed the newline), so
   abstracts were misparsed as keywords; label patterns now use
   `[ \t]*` after the colon.
6. (v4) Filename evidence never matched underscore filenames
   (`therapy_notes` vs term `therapy`: `_` is a word character, so
   word-boundary matching failed); filename stems are now split on
   `_`/`-` before matching.
7. (v4) Chinese search returned no hits on unsegmented text (the
   tokenizer required whitespace); CJK text is now indexed and
   queried by character bigrams.
8. (v5) Odd-length PDF hex strings raised `ValueError` and lost the
   whole document's text and metadata; hex is now padded per spec.
9. (v5) The PDF Info `/Title` search matched outline titles anywhere
   in the file, and Info metadata outranked case records (a reprint
   CreationDate year and a bookmark title replaced the real
   title/year). Info values now come from the Info object only,
   garbage titles are rejected, and PDF metadata merges below records.
10. (v5) Categories without examples (body-only inclusion terms, or a
    review-approved `add_category`) made verify FAIL on correct
    output; completion now uses any-field evidence plus marked
    illustrations and applies to review-added categories.
11. (v5) Anchor quotes from the head of a one-line PDF body did not
    contain their matched term; quotes are now windowed around the
    match.
12. (v5) CJK search answered no-hit questions on generic shared
    bigrams; CJK-only matches now need ≥2 bigrams covering ≥25% of
    the query bigrams. CID glyph-code noise counted as text; it now
    reports no text layer.

## Honest limits

- Rule-based scoring matches declared terms; it does not do semantic
  classification. Paraphrased topics with none of the taxonomy's terms
  land in the review queue by design — that is the honest failure mode,
  and the new-category proposal mechanism is the recovery path.
- Provisional filings are evidence-backed but unconfirmed: a
  below-threshold or title-only filing can be wrong, which is why it
  carries its reasons, competing scores, and settling evidence, and
  why status stays `partial` until a reviewer confirms it. Rescue
  categories under a derived taxonomy are derived from the stranded
  items' own phrases — their membership is provisional by
  construction and labeled as such, never presented as a supplied
  scheme.
- Text extraction is standard-library only: labeled fields, headings,
  BibTeX/RIS, JSON/CSV sidecars, Office XML, and PDF text (literal and
  hex Tj/TJ strings, odd-length hex padded) with Info-dictionary and
  XMP metadata (Info object only, garbage titles rejected, merged
  below case records; a CreationDate year is a fallback, labeled by
  source). Scanned PDFs without a text layer, encrypted PDFs, and
  CID-font PDFs without a ToUnicode map yield no text (encrypted ones
  are recorded as `pdf-encrypted-no-text`, glyph-code noise as
  `pdf-no-text-layer`); those items are classified only on surviving
  metadata (usually → review queue) and the failed extraction is
  recorded. OCR is out of scope. PDF streams using object streams or
  non-Flate filters may still yield no text.
- The taxonomy justification and mutual-exclusivity audit report
  structure and empirical overlap; they do not restructure the
  taxonomy (restructuring goes through review approval). Evidence
  chains record lexical criteria hits, not semantic entailment, and
  low cohesion or an isolated filing is a reviewer prompt, not an
  automatic reclassification.
- A derived taxonomy (when the case supplies none) is only as good as
  the recurring terms in the batch; definitions are generated from
  inclusion terms and labeled `definition_source`, and a human can
  replace them through review.json. Category quality on a real
  9-document library depends on the supplied metadata/notes.
- Near-duplicate detection needs title/author/year or hashes; two copies
  with different titles and no hash/DOI will not cluster (they will still
  be classified independently and the consistency check simply does not
  apply).
- Contract filling is semantic (exact → alias → token overlap); a
  contract field with no honest source stays null and is listed as
  unfilled rather than filled by resemblance. Search is term-based
  (IDF-weighted; unsegmented Chinese via character bigrams), not
  semantic; a question phrased far from the library's vocabulary can
  return no hit, which is reported honestly.
