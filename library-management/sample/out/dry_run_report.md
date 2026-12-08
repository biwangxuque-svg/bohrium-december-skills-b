# Dry-run report

- Input files: 12; manifest lines: 12
- Actions: {'flag-review': 1, 'keep': 1, 'move': 6, 'quarantine': 4}
- Exact-duplicate groups: 1; version chains: 1; near-duplicate sets: 1
- Collisions resolved: 1; quarantine proposals: 4
- Reconciliation: PASS (accounted-once=True, hashes-preserved=True, paths-unique=True)

Nothing has been moved. Execute from manifest.json only if authorized; applying the manifest in reverse restores the original layout.

## Quarantine (proposed, not deleted)
- `下载/smith2024.pdf` — exact duplicate of cat-diary/papers/active/cat-diary_20260201_smith2024.pdf (hash dddd4444dddd…)
- `张伟/论文初稿.docx` — superseded in chain:论文初稿.docx by 备份/论文初稿_终稿.docx
- `张伟/论文初稿_v2.docx` — superseded in chain:论文初稿.docx by 备份/论文初稿_终稿.docx
- `李娜/smith2024 (1).pdf` — exact duplicate of cat-diary/papers/active/cat-diary_20260201_smith2024.pdf (hash dddd4444dddd…)

## Flagged for review
- `仪器导出/scan_001.tif` — taxonomy placement; no hash — judgments provisional
