#!/usr/bin/env python3
"""Validate an evidence-anchored mind-map outline JSON.

Checks (mechanical only; semantic judgement stays with the agent):
- every node has id, label, type in the allowed set
- every non-root node has a parent that exists; exactly one root
- every node carries evidence (anchor string) or inference=true
- every relation references existing nodes, has a type in the
  allowed set, and carries an evidence anchor
- duplicate labels under the same parent are flagged
- depth > 5 and sibling count > 9 are flagged (readability)
- coverage: source headings listed in "source_headings" that no
  node references via evidence are flagged

Usage: python3 mindmap_check.py outline.json
Exit 0 = no flags; 1 = flags found (printed); 2 = unreadable input.
"""
import json, sys
from collections import defaultdict

NODE_TYPES = {"root", "question", "concept", "method", "evidence",
              "conclusion", "task", "risk", "resource", "decision"}
REL_TYPES = {"causes", "depends_on", "contrasts", "precedes",
             "supports", "conflicts", "cites", "part_of"}

def main(path):
    try:
        data = json.load(open(path, encoding="utf-8"))
    except Exception as e:
        print(f"UNREADABLE: {e}"); return 2
    nodes = data.get("nodes", []); rels = data.get("relations", [])
    flags = []
    ids = {}
    for n in nodes:
        nid = n.get("id")
        if not nid: flags.append("node without id"); continue
        if nid in ids: flags.append(f"duplicate node id {nid}")
        ids[nid] = n
        if n.get("type") not in NODE_TYPES:
            flags.append(f"node {nid}: type {n.get('type')!r} not allowed")
        if not (n.get("label") or "").strip():
            flags.append(f"node {nid}: empty label")
        if not n.get("evidence") and not n.get("inference"):
            flags.append(f"node {nid}: no evidence anchor and not marked inference")
    roots = [n for n in nodes if n.get("type") == "root" or n.get("parent") in (None, "")]
    if len(roots) != 1:
        flags.append(f"expected exactly 1 root, found {len(roots)}")
    children = defaultdict(list)
    for n in nodes:
        p = n.get("parent")
        if p:
            if p not in ids: flags.append(f"node {n.get('id')}: parent {p} missing")
            else: children[p].append(n)
    for p, kids in children.items():
        seen = {}
        for k in kids:
            lab = (k.get("label") or "").strip().lower()
            if lab in seen: flags.append(f"duplicate label under {p}: {k.get('label')!r}")
            seen[lab] = k.get("id")
        if len(kids) > 9:
            flags.append(f"node {p}: {len(kids)} children (>9, split or group)")
    def depth(nid, seen=None):
        seen = seen or set()
        if nid in seen: return 99
        seen.add(nid)
        p = ids.get(nid, {}).get("parent")
        return 0 if not p else 1 + depth(p, seen)
    for n in nodes:
        d = depth(n.get("id"))
        if d > 5: flags.append(f"node {n.get('id')}: depth {d} (>5)")
        if d >= 99: flags.append(f"node {n.get('id')}: cycle in parent chain")
    for r in rels:
        if r.get("from") not in ids or r.get("to") not in ids:
            flags.append(f"relation {r.get('from')}->{r.get('to')}: endpoint missing")
        if r.get("type") not in REL_TYPES:
            flags.append(f"relation {r.get('from')}->{r.get('to')}: type {r.get('type')!r} not allowed")
        if not r.get("evidence"):
            flags.append(f"relation {r.get('from')}->{r.get('to')}: no evidence anchor")
    headings = data.get("source_headings", [])
    if headings:
        ev_text = " ".join(str(n.get("evidence", "")) for n in nodes)
        for h in headings:
            if h and h not in ev_text:
                flags.append(f"coverage: source heading {h!r} not referenced by any node evidence")
    if flags:
        print(f"FLAGS ({len(flags)}):")
        for f in flags: print(" -", f)
        print("Note: flags are prompts for review, not verdicts.")
        return 1
    print(f"OK: {len(nodes)} nodes, {len(rels)} relations, no mechanical flags.")
    return 0

if __name__ == "__main__":
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else "outline.json"))
