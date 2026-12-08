#!/usr/bin/env python3
"""Verify a local figure edit preserved everything outside the target.

Usage: verify_edit.py <before.svg> <after.svg> <target_object_id>

Checks:
- every element carrying data-object != target is byte-identical
  between before/after (same serialized element text, same order)
- all <text> contents unchanged unless they belong to the target
- the target element exists in both and actually changed
Prints JSON; exit 0 only when protection holds and target changed.
"""
import json
import re
import sys


def elements(svg):
    # capture top-level drawable elements with data-object markers
    pat = re.compile(r"<(use|g|rect|circle|path|text|image)\b[^>]*data-object=\"([^\"]+)\"[^>]*(?:/>|>.*?</\1>)", re.S)
    return [(m.group(2), m.group(0)) for m in pat.finditer(svg)]


def texts(svg):
    return re.findall(r"<text[^>]*>([^<]*)</text>", svg)


def main():
    before = open(sys.argv[1], encoding="utf-8").read()
    after = open(sys.argv[2], encoding="utf-8").read()
    target = sys.argv[3]
    b = elements(before)
    a = elements(after)
    b_map = {}
    for oid, el in b:
        b_map.setdefault(oid, []).append(el)
    a_map = {}
    for oid, el in a:
        a_map.setdefault(oid, []).append(el)
    violations = []
    for oid, els in b_map.items():
        if oid == target:
            continue
        if a_map.get(oid) != els:
            violations.append({"object": oid, "issue": "protected element changed or missing"})
    for oid in a_map:
        if oid != target and oid not in b_map:
            violations.append({"object": oid, "issue": "new non-target element appeared"})
    target_changed = b_map.get(target) != a_map.get(target) and target in a_map
    text_ok = texts(before) == texts(after)
    report = {
        "target": target,
        "target_changed": bool(target_changed),
        "protected_violations": violations,
        "texts_unchanged": text_ok,
        "pass": bool(target_changed and not violations and text_ok),
    }
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["pass"] else 1


if __name__ == "__main__":
    sys.exit(main())
