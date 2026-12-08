# Self-test — literature-discovery-tracking

Sample data is synthetic and illustrative (not formal case
results). Run from the package root:

```
python3 track_update.py --baseline sample/baseline.json \
  --update sample/update.json --spec sample/watch_spec.json \
  --out-json sample/run.json --out-md sample/tracking_report.md
```

## Setup

- Baseline snapshot: 4 records (B1 preprint arXiv:2511.01001,
  B2–B4 published articles), watermark = window start.
- Window: (2026-12-01, 2026-12-08], UTC+8.
- Window batch: 8 records with planted cases — a published
  version of the baseline preprint (U1), a genuinely new
  high-relevance paper exported twice with DOI-prefix/case and
  title-punctuation variants (U2/U3), a re-export of a baseline
  article (U4), a late-indexed backfill published 2026-11-20
  but indexed 2026-12-05 (U5), a retraction of baseline B4
  (U6), an out-of-window record indexed 2026-11-15 (U7), and an
  off-topic new record (U8, solar cells).

## Real output (run efa97dcefbfdcf77)

```
run efa97dcefbfdcf77: 8 records -> 7 items, counts={'version_update': 1, 'genuinely_new': 2, 'previously_seen': 1, 'late_indexed': 1, 'retraction_correction': 1, 'out_of_window': 1}, reconcile=True, watermark_advance=True
```

| Item | Triage | Grade | Alert | Basis shown in report |
|---|---|---|---|---|
| U1 | version_update | high | digest | newer version of baseline B1 (arXiv exact); chain [article 10.1000/clin.2026.88 → preprint B1] |
| U2 (+U3 absorbed) | genuinely_new | high | immediate | no baseline match; duplicate export U3 absorbed via DOI normalization (resolver prefix + case) |
| U4 | previously_seen | — | suppressed | matches baseline B2 (DOI exact), same version level |
| U5 | late_indexed | high | immediate | published 2026-11-20, indexed 2026-12-05 — backfill flagged, not dropped |
| U6 | retraction_correction | noise* | immediate | retraction touching baseline B4 (DOI exact) |
| U7 | out_of_window | — | suppressed | indexed 2026-11-15 outside window |
| U8 | genuinely_new | noise | suppressed | new but no facet block matched → counted, never alerted |

\* U6's relevance pre-screen grades the retraction notice text
itself (no facet terms) as noise, but the retraction class
overrides grading for alerting — a retraction of a tracked
paper is always immediate. The report shows both facts.

Counts reconcile: 7 canonical items + 1 absorbed duplicate = 8
window records. Watermark advances to 2026-12-08 (all sources
succeeded).

## Idempotency check

Re-running the identical command reproduced run_id
`efa97dcefbfdcf77` and the identical alert-key list
(`idempotent run_id: True | alert keys equal: True`) — a retry
cannot double-push.

## Source-failure check

With `sources_succeeded` reduced to `["crossref"]` (Europe PMC
failed), the same batch yields:

```
watermark_advance=False
{'advance': False, 'new_watermark': '2026-12-01', 'basis': 'sources failed: europepmc — watermark holds, interval stays open'}
```

Triage results are unchanged, but the watermark holds so the
next run re-covers the interval instead of silently losing the
failed source's records.

## What the sample does not cover

Live query execution against Crossref/Europe PMC (the engine
consumes record JSON; query strings live in the watch spec and
SKILL.md Step 2), forward-citation chasing (needs a reference
graph input), and records with missing indexed dates (handled
by the `date_missing` flag path in code, not exercised here).
