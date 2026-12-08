# Self-test — literature-auto-classification

All sample data below is constructed for testing (labeled as such); every
number quoted is from a real run of `classify_library.py` in this package.
Reproduce with:

```
python3 classify_library.py --items sample/items.json --taxonomy sample/taxonomy.json --gold sample/gold.json --out-dir sample/output
python3 classify_library.py --items sample/edge-items.json --taxonomy sample/taxonomy.json --out-dir sample/edge-output
```

Exit code 1 in both runs is expected: it means "completed, uncertain queue
non-empty" (see SKILL.md), not a crash.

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

- e1/e2 (title-only matches): both `uncertain` with
  `title_only_evidence` + `low_confidence_title_only` — title/filename
  evidence never decides an item alone.
- e3/e4 (two economics items): `no_category_evidence`, and the audit
  report emits new-category proposals from recurring title terms
  (`inflation`, `monetary`, `policy` → items e3/e4), marked as requiring
  human approval.
- e5 (DOI `10.123/bad-doi`): classified machine-learning, high, with
  `doi_valid: false` flagged — the DOI is reported invalid, not repaired.
- e6 (catalyst/therapy, scores 8 vs 8): multi-label mode → decided,
  medium, both labels. Re-run with `mode: single_label` → `uncertain`
  with `ambiguous_tie_single_label`, candidates both listed. Same
  evidence, mode-appropriate behavior.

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

## Honest limits

- Rule-based scoring matches declared terms; it does not do semantic
  classification. Paraphrased topics with none of the taxonomy's terms
  land in the review queue by design — that is the honest failure mode,
  and the new-category proposal mechanism is the recovery path.
- Metadata extraction from real PDFs (text layer, embedded metadata) is
  specified in SKILL.md Step 3 but the script consumes an inventory JSON;
  the agent builds that inventory from the case files at runtime.
- Near-duplicate detection needs title/author/year or hashes; two copies
  with different titles and no hash/DOI will not cluster (they will still
  be classified independently and the consistency check simply does not
  apply).
