---
name: local-figure-edit-version-guard
description: Edit only the specified part of a scientific figure across multiple rounds while protecting everything else — maintain a version ledger so each round starts from the designated base version and inherits all previously confirmed edits, change only the target object's color/material/shape/asset, and verify programmatically that protected elements are byte-identical before and after. Use for local figure modifications and continuous multi-round revision.
---

# Local Figure Edit & Version Guard — 局部修改与连续版本保护

## Runtime contract (read this first)

Inputs: `/input/case.json`, `/input/task.md`, figure files under
`/input/`. Outputs: `/app/output/`. Work: `/app/work/`.
Budget: 64 requests / 900 s.

Step 0: `ls -R /input`, read task.md and case.json. Extract
`case_id`, the figure files and their versions, each round's
edit instruction (target object, attribute change, protected
scope, base version), replacement assets if any, and
`output_contract` fields. Write a provisional result.json
(case_id + contract fields) immediately.

## Core idea

Local editing fails two ways: collateral change (non-target
regions drift) and version confusion (a later round restarts
from the wrong base and loses confirmed edits). Both are
prevented structurally: a **version ledger** pins every round
to its designated base, edits touch **only the target object**,
and a **diff verification** proves protected content is
unchanged before delivery.

## Workflow

1. **Build the version ledger** (`version_ledger.json`):
   one entry per version — version id, file, parent version,
   the edit that produced it, confirmed (yes/no). The case
   input designates which version each round builds on; never
   guess the base from file timestamps.
2. **Freeze the protected set** for this round: every object,
   label, background element and layout property NOT named as
   the edit target. Record target object id, attribute to
   change (color / material / shape / asset replacement), and
   the new value.
3. **Edit only the target**, preferring editable SVG:
   - locate the target element (by `data-object` id or by
     matching the case's object description);
   - change exactly the specified attribute: fill/stroke for
     color, pattern/texture fill for material, path/geometry
     for shape, `<use>` reference swap for asset replacement;
   - do not re-render, re-layout, or "improve" anything else —
     protected elements stay byte-identical;
   - for raster-only inputs, edit inside the target's bounding
     region only (mask everything outside it) and keep the
     rest of the pixels untouched; blend only at the mask edge.
   If the case requires image-model generation, condition on
   the base image + target mask and still run step 4; SVG
   editing is preferred whenever the figure is diagrammatic
   because protection is provable.
4. **Verify with the bundled `verify_edit.py`**:
   `python3 verify_edit.py <before.svg> <after.svg> <target_id>`
   — protected elements byte-identical, texts unchanged,
   target actually changed. For raster edits, verify pixel
   diff outside the target mask is zero. Fix violations by
   re-editing from the base, never by editing the report.
5. **Register the new version** in the ledger: new version id,
   parent = this round's base, edit summary, verification
   result. The next round starts from the version the case
   designates — which may be this new version (inherit the
   confirmed edit) or an earlier one (branch); the ledger
   makes the inheritance explicit and auditable.
6. **Deliver per round and overall**: edited figure file(s),
   before/after comparison (side-by-side or diff summary),
   edit record (target, attribute, old→new value, base
   version, verification outcome), `version_ledger.json`, and
   `result.json` (case_id + all output_contract fields),
   finalized last.

## Hard rules

- Base version comes from the case input / ledger, never from
  "the latest file". A wrong base silently discards confirmed
  edits — the exact failure this skill exists to prevent.
- One round, one target, one attribute change (unless the case
  explicitly bundles more). Everything else is protected by
  default, including things that look improvable.
- Confirmed edits are inherited, never re-decided. If a later
  instruction conflicts with an earlier confirmed edit, follow
  the later instruction for its target only and record the
  supersession in the ledger.
- Never invent or "restore" experimental details not present
  in the source figure.
- Verification failure = re-edit from base. Delivering an
  unverified edit is not an option; an honest partial result
  (base + record of failure) beats a silently drifted figure.

## Bundled resources

- `verify_edit.py` — protected-element diff verifier.
- `version_ledger.template.json` — ledger schema.
- `self-test.md` — recorded two-round verification: round 2
  inherits round 1's confirmed color change; a deliberate
  protected-region violation is caught by the verifier.
