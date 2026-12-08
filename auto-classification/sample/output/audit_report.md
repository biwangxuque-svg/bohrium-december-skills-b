# Classification audit report

- Input items: 14; decided: 10; uncertain (review queue): 4
- Per-category primary counts: {'clinical-medicine': 3, 'ecology-environment': 1, 'machine-learning': 2, 'materials-chemistry': 4}
- Confidence (decided): {'high': 10}
- Metadata missing tally: {'authors': 1, 'doi': 2, 'title': 1, 'venue': 2, 'year': 1}
- Dedup/version clusters: 3; naming collisions resolved: 1

## Uncertain queue (never forced)
| item | reasons | candidates |
|---|---|---|
| i08 | no_category_evidence | - |
| i09 | no_category_evidence | - |
| i10 | no_category_evidence | - |
| i13 | all_passing_categories_vetoed_by_exclusion | - |

## Dedup / version clusters
- C1 (version_pair_preprint_published): members ['i01', 'i02'], canonical i01, supplements []. keep i01 in category folder; archive other non-supplement members under _archive/ (never delete); supplements stay filed as related material
- C2 (exact_duplicate): members ['i03', 'i04'], canonical i03, supplements []. keep i03 in category folder; archive other non-supplement members under _archive/ (never delete); supplements stay filed as related material
- C3 (supplement_relation): members ['i05', 'i06'], canonical i05, supplements ['i06']. keep i05 in category folder; archive other non-supplement members under _archive/ (never delete); supplements stay filed as related material

## Naming
- i10: unknown-author-unknown-year-scan_0042.pdf (degraded: first_author, year, title)
- Collision at 02-Clinical-Medicine/Smith-2022-Randomized-Trial-of-Therapy-X-in-Patients-with.pdf: ['i03', 'i14'] (deterministic -2/-3 suffixes applied)

## Gold comparison
- Gold items: 7; agree: 6; undecided among gold: 0; accuracy on decided: 0.8571428571428571
- Disagreement i12: gold=ecology-environment predicted=materials-chemistry labels=['materials-chemistry', 'ecology-environment'] top=[{'category_id': 'materials-chemistry', 'score': 13}, {'category_id': 'ecology-environment', 'score': 8}]. rule evidence favored another category; check gold single-label vs multi-label and taxonomy term coverage

## Reconciliation
- input = decided + uncertain: True
- manifest covers each item exactly once: True
- Moves/renames preserve content hashes; rollback = apply inverse ops in reverse order.
