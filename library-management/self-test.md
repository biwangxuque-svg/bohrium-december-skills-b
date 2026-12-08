# Self-test — research-library-file-management

Sample data below is **constructed for this self-test** (not a formal
case, not a prepared answer). All outputs are real runs of
`scripts/plan_library.py` on the sample inventory.

## Sample inventory (`sample/inventory.json`, 12 files)

Planted situations:

- A version chain: `论文初稿.docx` (03-01) → `论文初稿_v2.docx`
  (03-05) → `论文初稿_终稿.docx` (03-09, alias `终稿2`), three
  different hashes.
- An exact-duplicate trio: `smith2024.pdf` in three places, one
  hash; one copy already sits at its scheme-conforming path.
- Near-duplicates: `raw data #3.csv` vs `raw-data-3.csv` — same
  size (12000), different hashes.
- A naming collision: `王强/raw_data_3.csv` sanitizes to the same
  proposed path as `数据/raw-data-3.csv` (same date).
- Case-variant names: `README.md` vs `readme.md`, different
  content, no project metadata.
- An unhashable file: `scan_001.tif` with `hash: null`.
- Chinese and special-character names throughout (`#`, spaces,
  parentheses).

## Real run

```
$ python3 scripts/plan_library.py sample/inventory.json \
    --scheme templates/scheme.template.json --out sample/out
files=12 actions={'flag-review': 1, 'keep': 1, 'move': 6, 'quarantine': 4} \
  dup_groups=1 chains=1 collisions=1 quarantine=4 recon=PASS
(exit 0)
```

What the outputs show (`sample/out/`):

- **Version chain judged by content**: `chain:论文初稿.docx`,
  current = `备份/论文初稿_终稿.docx` (latest mtime; the 终稿
  marker is evidence, not the decision). The two earlier members
  are quarantined as superseded with the chain named; proposed
  names carry `_v01/_v02/_v03`.
- **Exact duplicates by hash**: one group of 3; the copy already
  at the conforming path is the canonical (`keep — already
  conforms`, proving idempotence), the other two are quarantined
  as duplicates of it. Nothing is deleted.
- **Near-duplicates not merged**: the two 12000-byte CSVs are
  reported as a near-duplicate set ("review, do not auto-merge")
  and both are placed; they are *not* treated as a version chain
  (no version evidence — slug equality after sanitization is not
  version evidence).
- **Collision resolved, never overwritten**: `raw_data_3.csv`
  proposed the same path as `raw-data-3.csv`; resolved as
  `…raw-data-3_3333cccc.csv` (hash-prefix disambiguator) and
  recorded in `collisions.json`.
- **Case variants kept distinct**: `README.md`/`readme.md` land
  as separate dated entries under `unclassified/` (no project
  metadata → honest bucket, provenance `unknown`).
- **Unhashable file flagged, not skipped**: `scan_001.tif` gets
  `flag-review` with "no hash — judgments provisional".
- **Reconciliation PASS**: every input accounted for exactly
  once, hash multiset preserved, proposed paths unique
  (case-insensitively). Re-running produces byte-identical
  output (verified with `diff -r`).
- **Sidecar index**: the 终稿 entry carries its alias `终稿2`,
  chain relation `current`, and per-field provenance
  (`project: provided`, `hash: provided`).

## Defects the self-test caught and fixed

1. Chain ordering initially ranked an explicit `_v2` above a
   later-dated `_终稿`; ordering is now mtime-primary with the
   version number as tiebreak.
2. `README.md`/`readme.md` and the `raw data #3` pair were
   initially misjudged as version chains on slug equality alone;
   a chain now requires version evidence (an explicit marker, or
   identical case-sensitive stems in one directory).
3. The already-conforming file was initially re-prefixed
   (double scheme prefix); slug derivation now strips an existing
   scheme prefix, so conforming files yield `keep`.

## Edge cases

- Empty inventory (`{"files": []}`): valid zeroed outputs,
  reconciliation PASS, exit 0.
- Malformed JSON: exit 2 with the parse error named.
- Limits (stated, not hidden): the planner consumes an inventory
  JSON; hashing actual files and executing moves are Agent steps
  governed by SKILL.md (hash when files are provided; execute
  only from the manifest when authorized). Near-duplicate
  detection is size-based; content-similarity (fuzzy hashing) is
  out of scope and flagged as review instead.
