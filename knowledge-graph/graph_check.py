#!/usr/bin/env python3
"""Validate an evidence-anchored literature knowledge graph JSON (v2).

Mechanical checks only; semantic judgement (is this entity real?
is this direction right?) stays with the agent re-reading anchors.
Checks live in kg_build.run_checks and include, beyond v1:
confidence/evidence_strength presence, type-constraint violations,
supports+contradicts contradiction pairs, claim value conflicts under
identical conditions, part_of/derived_from cycles, undecided merge
candidates, merge_decision completeness, per-source heading coverage
(section field preferred) and anchor-coverage rates.

Usage: python3 graph_check.py graph.json
Exit 0 = no flags; 1 = flags found (printed); 2 = unreadable input.
"""
import json, os, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
try:
    from kg_build import run_checks, normalize
except Exception as e:  # pragma: no cover
    print(f"UNREADABLE: cannot load kg_build checks: {e}")
    sys.exit(2)


def main(path):
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except Exception as e:
        print(f"UNREADABLE: {e}"); return 2
    normalize(data)  # fills derivable confidence/strength so raw v1 graphs check fairly
    flags, notes, stats, _ = run_checks(data)
    print(f"Graph: {stats['entity_count']} entities, {stats['relation_count']} relations, "
          f"{len(data.get('merges', []) or [])} merges, {len(data.get('queries', []) or [])} queries.")
    print(f"Anchor coverage: entities {stats['entity_anchor_coverage']}, "
          f"stated relations {stats['stated_relation_anchor_coverage']}.")
    if notes:
        print(f"NOTES ({len(notes)}):")
        for n in notes: print(" -", n)
    if flags:
        print(f"FLAGS ({len(flags)}):")
        for f_ in flags: print(" -", f_)
        print("Note: flags are prompts for review, not verdicts.")
        return 1
    print("OK: no mechanical flags.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else "graph.json"))
