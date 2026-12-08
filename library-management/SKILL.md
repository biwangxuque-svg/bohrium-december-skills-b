---
name: research-library-file-management
description: Organize a researcher's file and literature library safely and reversibly — inventory first, judge duplicates and versions by content hash rather than filename, design a documented naming scheme and folder taxonomy, and deliver a dry-run migration manifest, sidecar metadata index, quarantine list, and reconciliation check before anything is moved or deleted. Use for library cleanup, handover/archival packaging, duplicate and version-chain repair, metadata/index recovery, and "find it again in six months" reorganization tasks.
---

# Research Library & File Management — 科研资料库与文件管理

## Why this skill exists

Research libraries rarely fail because files are in the wrong
folder. They fail because nobody can prove what happened: a
same-name file overwrote its predecessor, a "cleanup" silently
skipped the files with Chinese names or no permission, metadata
was guessed from filenames, and six months later the batch
cannot be found, trusted, or handed over. The dangerous move is
the confident bulk rename. This skill therefore separates
**deciding** from **doing**: inventory → classify by content →
plan → dry-run report → (only if execution is explicitly in
scope) execute → reconcile. Every file is accounted for exactly
once, duplicates and versions are judged by hash and content
relations rather than names, and nothing is deleted — superseded
material goes to a quarantine list with its reason.

## Runtime contract

- Inputs: `/input/case.json` and `task.md`, plus the provided
  materials — file inventories, directory listings, metadata
  tables, alias/version notes, or actual files as given. Read
  the actual materials; never assume file contents, metadata, or
  permissions from labels or filenames.
- Work under `/app/work`. Deliver under `/app/output`:
  `result.json` (containing `case_id` and every field of the
  original `output_contract`), plus the organization artifacts:
  inventory, duplicate/version report, migration manifest
  (old path → new path), sidecar index, quarantine list, and
  the dry-run/reconciliation report.
- Write a provisional `result.json` early (inventory counts +
  honest status), then improve it incrementally. A partial
  result must name its limits.
- Honest status, always: files that could not be read, hashed,
  classified, or moved are listed as skipped/failed with the
  reason — never folded into "all complete". Material missing,
  judgment impossible, and execution failed are three different
  states; report them separately.
- Never fabricate file contents, hashes, metadata values,
  permissions, or version relations. A field you cannot source
  is `unknown` with the gap named.
- Destructive-sounding actions (delete, overwrite, bulk move)
  are delivered as plan + manifest unless the task explicitly
  authorizes execution. Even then: dry-run first, execute from
  the manifest, reconcile after.

## The procedure (run it literally)

### Step 1 — Inventory before opinions

Build the inventory from the materials as given: path, size,
mtime, hash (compute if actual files are provided and hashing
is feasible; record `hash: null` + reason when not — oversized,
unreadable, no permission), and any provided metadata. Count
what exists: file types, size distribution, date range, depth,
special-character and non-ASCII names, empty directories,
broken links. Every input file enters the inventory exactly
once; the inventory count is the denominator every later report
must reconcile against. Files you cannot access are inventoried
as present-but-unreadable, not omitted.

### Step 2 — Judge duplicates and versions by content

Group by content, never by name alone:

- **Exact duplicates**: same hash. One canonical copy is
  proposed; the rest go to the quarantine list (not deletion).
- **Version chains**: same logical document, different hashes.
  Reconstruct the chain from explicit version markers, mtimes,
  and any administrative version notes in the materials; state
  who supersedes whom and on what evidence. The latest
  evidenced version is `current`; earlier ones are `superseded`
  and quarantined with their chain position recorded.
- **Near-duplicates / variants**: same size different hash,
  same stem different format (docx vs pdf export), aliases of
  the same item under different names. These are flagged for
  review, never auto-merged — a format variant may be the only
  readable copy.
- **Name collisions**: different content, same (or
  case-insensitively same) name. Never resolved by overwrite;
  resolved by the naming scheme in Step 3 plus a disambiguator,
  and listed in the collision report.

Filename similarity is a hint for grouping candidates; the
hash (or, absent a hash, size+mtime+provided notes) is the
judgment. Where no hash exists, say the judgment is
provisional and what would confirm it.

### Step 3 — Design the scheme before touching names

Document, in this order, before proposing any rename:

1. **Folder taxonomy**: by project → type → status (or the
   task's own convention when one is given). Each level has a
   stated rationale; `unclassified` is an honest bucket, not a
   failure to hide.
2. **Naming scheme**: deterministic and sortable, e.g.
   `{project}_{yyyymmdd}_{slug}_v{nn}{ext}`. Rules: one date
   source (mtime or metadata date, declared), slug derived from
   the original stem with unsafe characters replaced by `-`
   (non-ASCII letters preserved unless the target system
   forbids them — declare which), version suffix only for
   version-chain members, collision disambiguator = short hash
   prefix. The scheme must be collision-free by construction:
   prove it on the inventory, don't assert it.
3. **Metadata schema**: the sidecar fields (see Step 5) and
   each field's source hierarchy: provided metadata > file
   content > filename inference. Inferred values are marked
   `inferred` with the rule that produced them.

### Step 4 — Produce the migration manifest (dry run)

For every inventory entry, one manifest line: old path, new
path, action (`keep` / `rename` / `move` / `quarantine` /
`flag-review`), reason, hash. Then the dry-run report:

- counts by action, reconciled to the inventory total;
- collision report (proposed-path collisions and how each was
  disambiguated; case-insensitive collisions flagged
  separately);
- quarantine list with per-file reason (exact duplicate of X,
  superseded by Y in chain Z);
- skip/failure list (unreadable, unhashable, unclassifiable)
  with recovery options;
- reversibility statement: the manifest is the inverse map —
  applying it backwards restores the original layout.

`scripts/plan_library.py` (bundled) generates exactly this
from an inventory JSON + scheme config. It only plans; it
never moves a file.

### Step 5 — Sidecar index and metadata enrichment

Emit a sidecar index (JSON/CSV) keyed by new path: original
path(s) and aliases, hash, size, dates, project/type/status,
version relations (`supersedes` / `superseded_by` /
`duplicate_of` / `variant_of`), links to papers/projects/notes
where the materials support them, and per-field provenance
(`provided` / `content` / `inferred` / `unknown`). The index
is what makes the library searchable and hand-over-able after
the folders change; aliases keep old citations and memory
("the file called 终稿2") resolvable.

### Step 6 — Execute only if authorized, then reconcile

If — and only if — the task authorizes actual moves: execute
from the manifest (copy-verify-delete or move with hash check
per file; never overwrite an existing target — a target that
appears mid-run halts that line and is reported), then
reconcile: post-move inventory vs manifest (counts, hash
multiset, per-file presence). Any mismatch is reported as a
failure with the affected lines named; the run is not "mostly
complete". Archive/handover packages add: manifest + index +
checksums file + retention/permission notes as provided.

### Step 7 — Recovery and index operations

When the task is repair (broken index, lost metadata, alias
drift): rebuild the index from the files themselves (hashes
and content beat stale metadata), diff old index vs rebuilt
index line by line, and report recovered / changed /
unrecoverable entries separately. Search questions over the
library are answered from the rebuilt index with the matched
entries cited — if the index cannot answer, say so rather
than guessing from filenames.

## Naming rules (defaults; task convention overrides)

- Sortable date prefix `yyyymmdd` from the declared date
  source; no date → `nodate`, never today's date.
- Slug: original stem, whitespace/unsafe chars → `-`, repeated
  separators collapsed, leading/trailing separators trimmed;
  non-ASCII (e.g. Chinese) characters preserved.
- Version suffix `_vNN` only inside a reconstructed chain;
  `final`/`终稿`/`copy`/`副本` markers are evidence for the
  chain, not part of the new name.
- Collision disambiguator: `_{hash8}` (first 8 hex of the
  content hash); without a hash, `_{size}-{mtime}` and a
  `flag-review` action.
- Extensions lowercased; format variants keep their own
  extension and are cross-linked in the index, not merged.

## Failure handling

| Failure | Handling |
|---|---|
| No permission / unreadable file | Inventory as present-unreadable; excluded from moves; listed with recovery option (re-request access, owner export) |
| Hash unavailable (too large, streaming) | Group provisionally by size+mtime+notes, mark judgments provisional; never claim duplicate certainty |
| Proposed-path collision | Disambiguate by hash suffix; case-insensitive collisions flagged; overwrite is never an option |
| Broken link / missing target | Recorded as broken with its target path; kept in inventory, excluded from moves |
| Unknown file type | Taxonomy `unclassified`; naming still applied; flagged for review, not dropped |
| Metadata conflicts (notes vs filename vs content) | Higher source wins per Step 3 hierarchy; conflict recorded in index provenance |
| Execution target appears mid-run | Halt that manifest line, report, continue others; reconcile names the halt |
| Storage insufficient for copy-verify | Switch to move-with-hash-check if authorized, else deliver plan only and say why |

## Configuration

Scheme config (JSON) drives `plan_library.py`: taxonomy fields
and type map, naming template, date source, quarantine policy
(`exact-duplicates`, `superseded-versions`), collision policy.
Defaults are in `templates/scheme.template.json`; a task-given
convention overrides defaults field by field, and overrides
are recorded in the report.

## Hard rules

- Inventory first; every input accounted for exactly once, in
  every report.
- Duplicates and versions are judged by content (hash), not
  filename; name-only judgments are labelled provisional.
- Nothing is deleted by this skill's plans. Quarantine with a
  reason replaces deletion; overwrite replaces nothing.
- The manifest precedes any move; execution follows the
  manifest; reconciliation follows execution.
- Skipped, failed, and unclassifiable files are reported by
  name with reasons — "all complete" is only written when the
  reconciliation proves it.
- Metadata carries provenance; guessed fields are marked
  inferred or left unknown, never presented as sourced.

## Bundled resources

- `scripts/plan_library.py` — stdlib-only planner: inventory
  JSON + scheme config → duplicate/version groups, migration
  manifest, collision report, quarantine list, sidecar index,
  reconciliation check, dry-run report. Plans only; never
  moves files.
- `templates/scheme.template.json` — naming/taxonomy/quarantine
  configuration with defaults.
- `templates/inventory.template.json` — inventory input shape.
- `self-test.md` — constructed sample inventory (duplicates,
  a version chain, collisions, special-character names, an
  unhashable file) with real planner outputs.
- `SUBMISSION.md` — 好任务 / 好作品 / 好效果.
