#!/usr/bin/env python3
"""Verify a unified figure series against its style configuration.

Usage: verify_series.py <style_config.json> <asset_mapping.json> <inventory.json> <svg_dir>

Checks per SVG figure:
- fill/stroke colors are within the config palette (plus black/white/none)
- font-family values match the config stack
- every mapped object occurrence uses its canonical asset id (data-asset attr)
- label texts match the inventory verbatim; node counts match
Prints a JSON report; exit 0 only when all checks pass.
"""
import json
import os
import re
import sys


def load(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def main():
    cfg = load(sys.argv[1])
    mapping = load(sys.argv[2])
    inventory = load(sys.argv[3])
    svg_dir = sys.argv[4]
    palette = {v.lower() for v in cfg["palette"].values()} | {"#000000", "#ffffff", "none", "#000", "#fff"}
    fonts = {f.strip().strip("'\"").lower() for f in cfg["typography"]["font_family"].split(",")}
    asset_of = {obj: a["asset_id"] for obj, a in mapping.items()}
    report = {"figures": {}, "all_pass": True}
    for fig_id, inv in inventory.items():
        path = os.path.join(svg_dir, inv["file"])
        checks = {}
        if not os.path.exists(path):
            report["figures"][fig_id] = {"exists": False}
            report["all_pass"] = False
            continue
        svg = open(path, encoding="utf-8").read()
        colors = {c.lower() for c in re.findall(r'(?:fill|stroke)\s*[:=]\s*"?(#[0-9a-fA-F]{3,6})', svg)}
        bad_colors = sorted(colors - palette)
        checks["palette"] = {"pass": not bad_colors, "violations": bad_colors}
        used_fonts = set()
        for raw in re.findall(r'font-family\s*[:=]\s*"?([^";>]+)', svg):
            for f in raw.split(","):
                used_fonts.add(f.strip().strip("'\"").lower())
        bad_fonts = sorted(f for f in used_fonts if f not in fonts and f not in ("sans-serif", "serif"))
        checks["fonts"] = {"pass": not bad_fonts, "violations": bad_fonts}
        asset_violations = []
        for obj in inv["objects"]:
            want = asset_of.get(obj)
            found = re.findall(r'data-object="%s"\s+data-asset="([^"]+)"' % re.escape(obj), svg)
            if not found or any(a != want for a in found):
                asset_violations.append({"object": obj, "expected": want, "found": found})
        checks["assets"] = {"pass": not asset_violations, "violations": asset_violations}
        texts = re.findall(r"<text[^>]*>([^<]*)</text>", svg)
        missing_labels = [l for l in inv["labels"] if l not in texts]
        checks["labels"] = {"pass": not missing_labels, "missing": missing_labels}
        node_count = len(re.findall(r'data-object="', svg))
        checks["node_count"] = {"pass": node_count == inv["node_count"],
                                "expected": inv["node_count"], "found": node_count}
        fig_pass = all(c["pass"] for c in checks.values())
        report["figures"][fig_id] = {"exists": True, "checks": checks, "pass": fig_pass}
        report["all_pass"] = report["all_pass"] and fig_pass
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["all_pass"] else 1


if __name__ == "__main__":
    sys.exit(main())
