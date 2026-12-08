#!/usr/bin/env python3
"""Validate an evidence-anchored literature knowledge graph JSON.

Mechanical checks only; semantic judgement (is this entity real?
is this direction right?) stays with the agent re-reading anchors.

Checks:
- entities: id present/unique, type in closed set, name non-empty,
  >=1 anchor with source_id + locator + quote
- claim entities carry conditions (flag if missing)
- relations: endpoints exist (no dangling), type in closed set,
  basis in {stated, inferred}; stated relations need >=1 anchor;
  inferred relations need an inference_note; self-loops flagged;
  duplicate (from,type,to) triples flagged
- alias-merge candidates: normalized-name collisions across
  distinct entity ids (names + aliases), reported for review
- merges: every merge record needs merge_basis + anchors;
  cross-source merges flagged for explicit review
- orphans: entities with degree 0 reported
- coverage: per-source source_headings not referenced by any
  anchor locator are flagged
- queries: fewer than 3 executed queries flagged

Usage: python3 graph_check.py graph.json
Exit 0 = no flags; 1 = flags found (printed); 2 = unreadable input.
"""
import json, re, sys, unicodedata
from collections import defaultdict

ENTITY_TYPES = {"concept", "method", "material", "dataset", "metric",
                "claim", "task", "author", "institution", "paper"}
REL_TYPES = {"uses", "improves", "outperforms", "measures",
             "contradicts", "supports", "part_of", "derived_from",
             "cites", "authored_by", "affiliated_with", "addresses",
             "same_as_candidate"}

def norm(name):
    s = unicodedata.normalize("NFKC", str(name)).lower()
    s = re.sub(r"[\s\-_/().,;:：、（）\[\]{}'\"“”‘’]+", "", s)
    return s

def anchor_ok(a):
    return bool(a.get("source_id")) and bool(a.get("locator")) and bool((a.get("quote") or "").strip())

def main(path):
    try:
        data = json.load(open(path, encoding="utf-8"))
    except Exception as e:
        print(f"UNREADABLE: {e}"); return 2
    entities = data.get("entities", [])
    rels = data.get("relations", [])
    flags, notes = [], []

    ids = {}
    for e in entities:
        eid = e.get("id")
        if not eid:
            flags.append("entity without id"); continue
        if eid in ids:
            flags.append(f"duplicate entity id {eid}")
        ids[eid] = e
        if e.get("type") not in ENTITY_TYPES:
            flags.append(f"entity {eid}: type {e.get('type')!r} not in closed set")
        if not (e.get("name") or "").strip():
            flags.append(f"entity {eid}: empty name")
        anchors = e.get("anchors") or []
        if not anchors:
            flags.append(f"entity {eid} ({e.get('name')}): no anchor")
        for a in anchors:
            if not anchor_ok(a):
                flags.append(f"entity {eid}: anchor missing source_id/locator/quote: {a}")
        if e.get("type") == "claim" and not (e.get("conditions") or "").strip():
            flags.append(f"claim {eid} ({e.get('name')}): no conditions recorded")

    # alias-merge candidates: normalized collisions across distinct ids
    by_norm = defaultdict(set)
    for e in entities:
        names = [e.get("name", "")] + [a.get("name", "") for a in (e.get("aliases") or [])]
        for n in names:
            if n.strip():
                by_norm[norm(n)].add(e.get("id"))
    merged_pairs = set()
    for m in data.get("merges", []):
        into = m.get("into")
        for n in m.get("merged_names", []):
            merged_pairs.add((into, norm(n)))
    for key, owners in sorted(by_norm.items()):
        if len(owners) > 1:
            flags.append(f"alias-merge candidate: normalized name {key!r} shared by entities {sorted(owners)} — merge with recorded basis or keep separate with candidate link")

    degree = defaultdict(int)
    seen_triples = set()
    for r in rels:
        frm, to, typ = r.get("from"), r.get("to"), r.get("type")
        label = f"relation {frm}->{to} [{typ}]"
        if frm not in ids or to not in ids:
            flags.append(f"{label}: dangling endpoint")
            continue
        degree[frm] += 1; degree[to] += 1
        if frm == to:
            flags.append(f"{label}: self-loop")
        if typ not in REL_TYPES:
            flags.append(f"{label}: type not in closed set")
        basis = r.get("basis")
        if basis not in ("stated", "inferred"):
            flags.append(f"{label}: basis {basis!r} not stated/inferred")
        anchors = r.get("anchors") or []
        if basis == "stated" and not anchors:
            flags.append(f"{label}: stated relation without anchor")
        for a in anchors:
            if not anchor_ok(a):
                flags.append(f"{label}: anchor missing source_id/locator/quote")
        if basis == "inferred" and not (r.get("inference_note") or "").strip():
            flags.append(f"{label}: inferred relation without inference_note")
        if typ == "same_as_candidate" and basis != "inferred":
            flags.append(f"{label}: same_as_candidate must be basis=inferred")
        trip = (frm, typ, to)
        if trip in seen_triples:
            flags.append(f"{label}: duplicate triple")
        seen_triples.add(trip)

    for e in entities:
        if degree.get(e.get("id"), 0) == 0:
            notes.append(f"orphan entity {e.get('id')} ({e.get('name')}): degree 0 — connect, justify, or remove")

    for m in data.get("merges", []):
        if not (m.get("merge_basis") or "").strip():
            flags.append(f"merge into {m.get('into')}: no merge_basis recorded")
        manchors = m.get("anchors") or []
        if not manchors:
            flags.append(f"merge into {m.get('into')}: no anchors")
        srcs = {a.get("source_id") for a in manchors}
        if len(srcs) > 1:
            notes.append(f"cross-source merge into {m.get('into')}: spans {sorted(s for s in srcs if s)} — verify basis is identity, not shared generic term")

    sources = data.get("sources", [])
    if sources:
        loc_text = defaultdict(str)
        for e in entities:
            for a in (e.get("anchors") or []):
                loc_text[a.get("source_id")] += " " + str(a.get("locator", ""))
        for s in sources:
            sid = s.get("source_id")
            for h in s.get("source_headings", []):
                if h and h not in loc_text.get(sid, ""):
                    flags.append(f"coverage: source {sid} heading {h!r} not referenced by any anchor locator")

    queries = data.get("queries", [])
    if len(queries) < 3:
        flags.append(f"only {len(queries)} executed queries recorded (need >= 3)")

    print(f"Graph: {len(entities)} entities, {len(rels)} relations, "
          f"{len(data.get('merges', []))} merges, {len(queries)} queries.")
    if notes:
        print(f"NOTES ({len(notes)}):")
        for n in notes: print(" -", n)
    if flags:
        print(f"FLAGS ({len(flags)}):")
        for f in flags: print(" -", f)
        print("Note: flags are prompts for review, not verdicts.")
        return 1
    print("OK: no mechanical flags.")
    return 0

if __name__ == "__main__":
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else "graph.json"))
