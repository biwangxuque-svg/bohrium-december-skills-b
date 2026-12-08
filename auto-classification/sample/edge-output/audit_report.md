# Classification audit report

- Input items: 6; decided: 4; uncertain (review queue): 2
- Per-category primary counts: {'clinical-medicine': 1, 'machine-learning': 2, 'materials-chemistry': 1}
- Confidence (decided): {'high': 1, 'medium': 1, 'provisional': 2}
- Metadata missing tally: {'doi': 2, 'venue': 2}
- Dedup/version clusters: 0; naming collisions resolved: 0
- Sanity note: category ecology-environment received 0 items (taxonomy may be over-broad or batch narrow)

## Uncertain queue (never forced)
| item | reasons | candidates |
|---|---|---|
| e3 | no_category_evidence | - |
| e4 | no_category_evidence | - |

## Dedup / version clusters
None.

## Naming
No degraded names.

## New-category proposals (human approval required)
- Terms ['inflation'] in items ['e3', 'e4']: recurring term among unclassified items; consider a new category (taxonomy change needs human approval)
- Terms ['monetary'] in items ['e3', 'e4']: recurring term among unclassified items; consider a new category (taxonomy change needs human approval)
- Terms ['policy'] in items ['e3', 'e4']: recurring term among unclassified items; consider a new category (taxonomy change needs human approval)

## Reconciliation
- input = decided + uncertain: True
- manifest covers each item exactly once: True
- Moves/renames preserve content hashes; rollback = apply inverse ops in reverse order.
