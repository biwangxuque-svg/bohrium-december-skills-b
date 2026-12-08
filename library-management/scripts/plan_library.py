#!/usr/bin/env python3
"""Plan a research-library reorganization. Plans only; never moves files.

Input: inventory JSON {"files": [{path, size, hash, mtime, metadata?}]}
       scheme config JSON (see templates/scheme.template.json)
Output (into --out dir):
  manifest.json        one line per input file: old/new path, action, reason
  groups.json          exact-duplicate groups, version chains, near-duplicates
  collisions.json      proposed-path collisions and their resolution
  quarantine.json      files proposed for quarantine, with reasons
  sidecar_index.json   new path -> metadata, aliases, version relations, provenance
  reconciliation.json  counts/hash-multiset preservation proof
  dry_run_report.md    human-readable summary

Judgment rules: duplicates/versions by content hash, never by name alone.
Nothing is deleted; superseded/duplicate material is quarantined with a reason.
Exit codes: 0 ok, 1 reconciliation failed, 2 bad input.
"""
import argparse, json, os, re, sys
from collections import defaultdict

VERSION_MARKERS = [
    (r"[_.\- ]?v(\d+)$", "version"), (r"[_.\- ]?ver\.?(\d+)$", "version"),
    (r"[_.\- ]?(final|终稿|定稿)$", "final"), (r"[_.\- ]?(copy|副本|复制)(\d*)$", "copy"),
    (r"[_.\- ]?(old|旧版|备份|bak)$", "old"), (r"\((\d+)\)$", "paren"),
]
UNSAFE = re.compile(r"[^0-9A-Za-z_\-.\u4e00-\u9fff\u3400-\u4dbf]+")

def slugify(stem):
    s = UNSAFE.sub("-", stem.replace("_", "-")).strip("-._")
    s = re.sub(r"-{2,}", "-", s)
    return s or "unnamed"

def logical_key(path):
    """Normalized stem with version/copy markers stripped (chain grouping hint)."""
    base = os.path.basename(path)
    stem, ext = os.path.splitext(base)
    low = stem.lower()
    version = None
    has_marker = False
    changed = True
    while changed:
        changed = False
        for pat, kind in VERSION_MARKERS:
            m = re.search(pat, low)
            if m:
                has_marker = True
                if kind == "version" and version is None:
                    version = int(m.group(1))
                low = low[:m.start()].rstrip("_-. ")
                changed = True
                break
    return slugify(low), ext.lower(), version, has_marker, stem

def date_prefix(mtime):
    if not mtime:
        return "nodate"
    m = re.match(r"(\d{4})-(\d{2})-(\d{2})", str(mtime))
    return "".join(m.groups()) if m else "nodate"

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("inventory")
    ap.add_argument("--scheme", default=None)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    try:
        inv = json.load(open(args.inventory, encoding="utf-8"))
        files = inv["files"]
        scheme = json.load(open(args.scheme, encoding="utf-8")) if args.scheme else {}
    except Exception as e:
        print(f"bad input: {e}", file=sys.stderr); return 2
    type_map = scheme.get("type_map", {})
    quarantine_policy = set(scheme.get("quarantine", ["exact-duplicates", "superseded-versions"]))
    project_field = scheme.get("project_field", "project")
    status_field = scheme.get("status_field", "status")

    # ---- grouping by content ----
    by_hash = defaultdict(list)
    for f in files:
        if f.get("hash"):
            by_hash[f["hash"]].append(f)
    dup_groups = {h: [f["path"] for f in fs] for h, fs in by_hash.items() if len(fs) > 1}

    chains = defaultdict(list)
    for f in files:
        key, ext, ver, marker, stem = logical_key(f["path"])
        chains[(key, ext)].append((f, ver, marker, stem))
    version_chains = []
    chain_role = {}   # path -> (role, chain_id)
    for (key, ext), members in sorted(chains.items()):
        hashes = {f.get("hash") for f, _, _, _ in members}
        # A chain needs version evidence: an explicit marker on some member,
        # or identical case-sensitive stems in one directory. Slug-equal but
        # stem-different files (README vs readme, "raw data #3" vs raw-data-3)
        # are collisions/near-duplicates, not versions.
        any_marker = any(m for _, _, m, _ in members)
        same_stem_dir = len({s for _, _, _, s in members}) == 1 and \
            len({os.path.dirname(f["path"]) for f, _, _, _ in members}) == 1
        if len(members) > 1 and len(hashes) > 1 and (any_marker or same_stem_dir):
            ordered = sorted(members, key=lambda fv: (fv[0].get("mtime") or "", fv[1] if fv[1] is not None else -1))
            cid = f"chain:{key}{ext}"
            version_chains.append({"chain_id": cid, "members": [f["path"] for f, _, _, _ in ordered],
                                   "current": ordered[-1][0]["path"],
                                   "basis": "version markers + mtime (hashes differ)"})
            for i, (f, _, _, _) in enumerate(ordered):
                chain_role[f["path"]] = ("current" if i == len(ordered) - 1 else "superseded", cid)

    by_size = defaultdict(list)
    for f in files:
        if f.get("size") is not None:
            by_size[f["size"]].append(f)
    near_dups = []
    for size, fs in sorted(by_size.items()):
        hs = {f.get("hash") for f in fs}
        if len(fs) > 1 and len(hs) > 1 and size > 0:
            near_dups.append({"size": size, "paths": [f["path"] for f in fs],
                              "note": "same size, different hash — review, do not auto-merge"})

    # ---- proposed paths ----
    def propose(f):
        meta = f.get("metadata") or {}
        ext = os.path.splitext(f["path"])[1].lower()
        project = meta.get(project_field) or "unclassified"
        proj_src = "provided" if meta.get(project_field) else "unknown"
        typ = type_map.get(ext, "misc")
        status = meta.get(status_field) or "active"
        key, _, ver, _, _ = logical_key(f["path"])
        # Idempotence: a file already carrying the scheme prefix keeps its slug.
        key = re.sub(rf"^{re.escape(slugify(str(project)))}-{date_prefix(f.get('mtime'))}-", "", key)
        role, cid = chain_role.get(f["path"], (None, None))
        vpart = ""
        if role:
            members = next(c["members"] for c in version_chains if c["chain_id"] == cid)
            vpart = f"_v{members.index(f['path']) + 1:02d}"
        name = f"{slugify(str(project))}_{date_prefix(f.get('mtime'))}_{key}{vpart}{ext}"
        folder = f"{slugify(str(project))}/{typ}/{slugify(str(status))}"
        return f"{folder}/{name}", proj_src

    manifest, quarantine, collisions = [], [], []
    taken = {}
    for f in sorted(files, key=lambda x: x["path"]):
        new_path, proj_src = propose(f)
        action, reason = "move", "taxonomy placement"
        h = f.get("hash")
        role, cid = chain_role.get(f["path"], (None, None))
        if h and h in dup_groups and f["path"] != sorted(dup_groups[h])[0]:
            action, reason = "quarantine", f"exact duplicate of {sorted(dup_groups[h])[0]} (hash {h[:12]}…)"
        elif role == "superseded" and "superseded-versions" in quarantine_policy:
            cur = next(c["current"] for c in version_chains if c["chain_id"] == cid)
            action, reason = "quarantine", f"superseded in {cid} by {cur}"
        if not h:
            action = "flag-review" if action == "move" else action
            reason += "; no hash — judgments provisional"
        if new_path == f["path"]:
            action, reason = "keep", "already conforms"
        # collision resolution
        ci_key = new_path.lower()
        if ci_key in taken and taken[ci_key] != f["path"]:
            suffix = f"_{h[:8]}" if h else f"_{f.get('size', 0)}"
            stem, ext = os.path.splitext(new_path)
            resolved = f"{stem}{suffix}{ext}"
            collisions.append({"proposed": new_path, "conflicts_with": taken[ci_key],
                               "resolved_as": resolved, "case_insensitive": new_path != taken[ci_key] and ci_key == taken[ci_key].lower()})
            new_path = resolved
        taken[new_path.lower()] = new_path
        entry = {"old_path": f["path"], "new_path": new_path, "action": action,
                 "reason": reason, "hash": h, "size": f.get("size"),
                 "project_source": proj_src}
        manifest.append(entry)
        if action == "quarantine":
            quarantine.append(entry)

    # ---- sidecar index ----
    index = {}
    for f, m in zip(sorted(files, key=lambda x: x["path"]), manifest):
        meta = f.get("metadata") or {}
        role, cid = chain_role.get(f["path"], (None, None))
        rel = {}
        if f.get("hash") in dup_groups and len(dup_groups[f["hash"]]) > 1:
            rel["duplicate_group"] = dup_groups[f["hash"]]
        if role:
            rel["chain"] = cid; rel["role"] = role
        index[m["new_path"]] = {
            "old_path": f["path"], "aliases": meta.get("aliases", []),
            "hash": f.get("hash"), "size": f.get("size"), "mtime": f.get("mtime"),
            "metadata": meta, "relations": rel,
            "provenance": {"project": m["project_source"],
                           "hash": "provided" if f.get("hash") else "unknown"},
        }

    # ---- reconciliation ----
    in_hashes = sorted(f["hash"] for f in files if f.get("hash"))
    out_hashes = sorted(m["hash"] for m in manifest if m["hash"])
    recon = {"input_files": len(files), "manifest_lines": len(manifest),
             "every_input_accounted_once": len(manifest) == len(files) and
                 sorted(m["old_path"] for m in manifest) == sorted(f["path"] for f in files),
             "hash_multiset_preserved": in_hashes == out_hashes,
             "proposed_paths_unique_ci": len({m["new_path"].lower() for m in manifest}) == len(manifest),
             "actions": {a: sum(1 for m in manifest if m["action"] == a)
                         for a in sorted({m["action"] for m in manifest})}}
    ok = recon["every_input_accounted_once"] and recon["hash_multiset_preserved"] and recon["proposed_paths_unique_ci"]

    os.makedirs(args.out, exist_ok=True)
    dump = lambda name, obj: json.dump(obj, open(os.path.join(args.out, name), "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    dump("manifest.json", manifest)
    dump("groups.json", {"exact_duplicate_groups": dup_groups, "version_chains": version_chains, "near_duplicates": near_dups})
    dump("collisions.json", collisions)
    dump("quarantine.json", quarantine)
    dump("sidecar_index.json", index)
    dump("reconciliation.json", recon)
    lines = ["# Dry-run report", "",
             f"- Input files: {recon['input_files']}; manifest lines: {recon['manifest_lines']}",
             f"- Actions: {recon['actions']}",
             f"- Exact-duplicate groups: {len(dup_groups)}; version chains: {len(version_chains)}; near-duplicate sets: {len(near_dups)}",
             f"- Collisions resolved: {len(collisions)}; quarantine proposals: {len(quarantine)}",
             f"- Reconciliation: {'PASS' if ok else 'FAIL'} "
             f"(accounted-once={recon['every_input_accounted_once']}, hashes-preserved={recon['hash_multiset_preserved']}, paths-unique={recon['proposed_paths_unique_ci']})",
             "", "Nothing has been moved. Execute from manifest.json only if authorized; "
             "applying the manifest in reverse restores the original layout.", "",
             "## Quarantine (proposed, not deleted)"]
    lines += [f"- `{q['old_path']}` — {q['reason']}" for q in quarantine] or ["- (none)"]
    lines += ["", "## Flagged for review"]
    lines += [f"- `{m['old_path']}` — {m['reason']}" for m in manifest if m["action"] == "flag-review"] or ["- (none)"]
    open(os.path.join(args.out, "dry_run_report.md"), "w", encoding="utf-8").write("\n".join(lines) + "\n")
    print(f"files={len(files)} actions={recon['actions']} dup_groups={len(dup_groups)} "
          f"chains={len(version_chains)} collisions={len(collisions)} quarantine={len(quarantine)} recon={'PASS' if ok else 'FAIL'}")
    return 0 if ok else 1

if __name__ == "__main__":
    sys.exit(main())
