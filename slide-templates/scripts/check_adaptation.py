#!/usr/bin/env python3
"""Check a slide deck spec against a template spec.

Reads a template-spec JSON (geometry, theme fonts/colors, type scale,
layouts with placeholders, required slides, footer policy) and a
deck-spec JSON (slides with layout, placeholder contents, figures),
then emits:

  - layout-mapping validation (every slide mapped to a template
    layout; every content block has a destination)
  - rule-by-rule compliance report (JSON + Markdown)
  - per-slide overflow-risk and figure-distortion flags

Stdlib only. Exit 0 = all rules pass, 1 = failures/residuals,
2 = input error.

Usage:
  check_adaptation.py TEMPLATE_SPEC.json DECK_SPEC.json [--out DIR]
                      [--floor-pt 14] [--aspect-tol 0.01]
"""

import argparse
import json
import math
import os
import re
import sys

# ---------------------------------------------------------------- helpers

def load_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def rel_dev(a, b):
    if b == 0:
        return float("inf")
    return abs(a - b) / abs(b)


def est_lines(text, chars_per_line):
    """Conservative line estimate: wrap each paragraph."""
    if not text:
        return 0
    total = 0
    for para in str(text).split("\n"):
        total += max(1, math.ceil(len(para) / max(1, chars_per_line)))
    return total


def luminance(hex_color):
    h = hex_color.lstrip("#")
    if len(h) != 6:
        return None
    r, g, b = (int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4))

    def lin(c):
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4

    return 0.2126 * lin(r) + 0.7152 * lin(g) + 0.0722 * lin(b)


def contrast_ratio(fg, bg):
    l1, l2 = luminance(fg), luminance(bg)
    if l1 is None or l2 is None:
        return None
    hi, lo = max(l1, l2), min(l1, l2)
    return (hi + 0.05) / (lo + 0.05)


# ---------------------------------------------------------------- checks

class Report:
    def __init__(self):
        self.rules = []          # rule rows
        self.slide_flags = []    # per-slide flags
        self.mapping = []        # layout mapping rows

    def rule(self, rule_id, rule, source, check, verdict, evidence, action=""):
        self.rules.append({
            "rule_id": rule_id, "rule": rule, "source": source,
            "check": check, "verdict": verdict, "evidence": evidence,
            "action": action,
        })

    def flag(self, slide_id, kind, detail):
        self.slide_flags.append({"slide": slide_id, "kind": kind, "detail": detail})


def check(tpl, deck, floor_pt, aspect_tol):
    rep = Report()
    layouts = {l["name"]: l for l in tpl.get("layouts", [])}
    theme_fonts = set(tpl.get("theme", {}).get("fonts", {}).values())
    theme_colors = {c.upper() for c in tpl.get("theme", {}).get("colors", {}).values()}
    scale = tpl.get("type_scale_pt", {})
    body_floor = max(floor_pt, scale.get("body_min_pt", 0))
    slides = deck.get("slides", [])

    # R-01 geometry: deck slide size matches template
    ts, ds = tpl.get("slide_size_in", {}), deck.get("slide_size_in", {})
    ok = (abs(ts.get("width", 0) - ds.get("width", -1)) < 0.01 and
          abs(ts.get("height", 0) - ds.get("height", -1)) < 0.01)
    rep.rule("R-01", "Slide size matches template",
             "template slide_size_in", "geometry compare",
             "pass" if ok else "fail",
             f"template {ts.get('width')}x{ts.get('height')}in vs deck "
             f"{ds.get('width')}x{ds.get('height')}in",
             "" if ok else "Resize deck to template geometry before mapping.")

    # mapping + per-slide checks
    placeholder_fail, font_fail, color_fail, floor_fail = [], [], [], []
    overflow, distortion, caption_fail = [], [], []
    ref_numbers, ref_mentions = {}, {}
    required_roles = tpl.get("required_slides", [])
    roles_present = {}

    for s in slides:
        sid = s.get("id", "?")
        role = s.get("role", "content")
        roles_present.setdefault(role, []).append(sid)
        lname = s.get("layout")
        lay = layouts.get(lname)
        rep.mapping.append({"slide": sid, "role": role, "layout": lname,
                            "layout_known": lay is not None})
        if lay is None:
            placeholder_fail.append(f"{sid}: layout '{lname}' not in template inventory")
            rep.flag(sid, "unknown_layout", f"layout '{lname}' not in template")
            continue
        ph = {p["name"]: p for p in lay.get("placeholders", [])}
        for block in s.get("blocks", []):
            bname = block.get("placeholder")
            if bname is None:
                if not block.get("free_element_reason"):
                    placeholder_fail.append(
                        f"{sid}: free element without logged reason")
                    rep.flag(sid, "unlogged_free_element",
                             "content block outside placeholders, no reason logged")
                continue
            if bname not in ph:
                placeholder_fail.append(
                    f"{sid}: placeholder '{bname}' not in layout '{lname}'")
                rep.flag(sid, "missing_placeholder",
                         f"'{bname}' not provided by layout '{lname}'")
                continue
            spec = ph[bname]
            # font / color inheritance
            font = block.get("font")
            if font and theme_fonts and font not in theme_fonts:
                font_fail.append(f"{sid}/{bname}: font '{font}' not a theme font")
                rep.flag(sid, "non_theme_font", f"{bname}: '{font}'")
            color = block.get("color")
            if color and theme_colors and color.upper() not in theme_colors:
                color_fail.append(f"{sid}/{bname}: color {color} not in theme palette")
                rep.flag(sid, "non_theme_color", f"{bname}: {color}")
            # type scale / readable floor
            size = block.get("font_size_pt")
            if size is not None:
                kind = spec.get("kind", "body")
                floor = scale.get("caption_min_pt", 10) if kind == "caption" else body_floor
                if size < floor:
                    floor_fail.append(
                        f"{sid}/{bname}: {size}pt below floor {floor}pt")
                    rep.flag(sid, "shrink_to_fit",
                             f"{bname} at {size}pt (floor {floor}pt)")
            # overflow estimate
            text = block.get("text", "")
            cap_lines = spec.get("capacity_lines")
            cpl = spec.get("chars_per_line")
            if text and cap_lines and cpl:
                need = est_lines(text, cpl)
                if need > cap_lines:
                    overflow.append(
                        f"{sid}/{bname}: needs ~{need} lines, capacity {cap_lines}")
                    rep.flag(sid, "overflow_risk",
                             f"{bname}: ~{need} lines > capacity {cap_lines}")
            # figure references in text (caption blocks label items and
            # carry source anchors; cross-references live in body text)
            if spec.get("kind") == "caption":
                continue
            for m in re.finditer(r"\b(Fig\.|Figure|Table)\s*(\d+)", str(text)):
                ref_mentions.setdefault(f"{m.group(1)} {m.group(2)}", []).append(sid)
        # figures
        for fig in s.get("figures", []):
            fid = fig.get("id", "?")
            ref_numbers[fid] = sid
            src = fig.get("source_aspect")
            placed = fig.get("placed_aspect")
            if src and placed:
                dev = rel_dev(placed, src)
                if dev > aspect_tol:
                    distortion.append(
                        f"{sid}/{fid}: aspect {src} -> {placed} "
                        f"({dev:.1%} deviation)")
                    rep.flag(sid, "figure_distortion",
                             f"{fid}: aspect deviation {dev:.1%}")
            if not fig.get("caption"):
                caption_fail.append(f"{sid}/{fid}: no caption")
                rep.flag(sid, "missing_caption", f"{fid} has no caption")

    rep.rule("R-02", "Every slide uses a template layout; content sits in "
             "placeholders (free elements logged)",
             "template layouts inventory", "mapping validation",
             "pass" if not placeholder_fail else "fail",
             "; ".join(placeholder_fail) or f"{len(slides)} slides mapped",
             "" if not placeholder_fail else "Re-map flagged slides onto template layouts.")
    rep.rule("R-03", "Text uses theme fonts (real inheritance)",
             "template theme.fonts", "font slot audit",
             "pass" if not font_fail else "fail",
             "; ".join(font_fail) or "all runs resolve to theme fonts",
             "" if not font_fail else "Replace direct font names with theme slots.")
    rep.rule("R-04", "Text/emphasis colors come from the theme palette",
             "template theme.colors", "color audit",
             "pass" if not color_fail else "fail",
             "; ".join(color_fail) or "all colors in palette",
             "" if not color_fail else "Map ad-hoc colors to theme palette entries.")
    rep.rule("R-05", f"No text below the readable floor ({body_floor}pt body)",
             "template type_scale_pt / readable floor", "type scale check",
             "pass" if not floor_fail else "fail",
             "; ".join(floor_fail) or "all sizes at or above floor",
             "" if not floor_fail else "Re-flow, split, or re-layout flagged slides; do not shrink.")
    rep.rule("R-06", "No placeholder overflow (estimated lines within capacity)",
             "layout placeholder capacities", "overflow estimate",
             "pass" if not overflow else "fail",
             "; ".join(overflow) or "all placeholders within capacity",
             "" if not overflow else "Tighten, move detail to notes/appendix, split, or re-layout.")
    rep.rule("R-07", f"Figures scaled proportionally (aspect deviation <= {aspect_tol:.0%})",
             "figure container rule", "aspect-ratio check",
             "pass" if not distortion else "fail",
             "; ".join(distortion) or "all figures proportional",
             "" if not distortion else "Re-place figures with locked aspect ratio.")
    rep.rule("R-08", "Every figure/table has a caption",
             "template caption rule", "caption presence",
             "pass" if not caption_fail else "fail",
             "; ".join(caption_fail) or "all captioned",
             "" if not caption_fail else "Add captions in the template caption position.")

    # R-09 required slides
    missing_roles = [r for r in required_roles if r not in roles_present]
    rep.rule("R-09", "Required slides present (" + ", ".join(required_roles) + ")",
             "template required_slides", "role inventory",
             "pass" if not missing_roles else "fail",
             ("missing: " + ", ".join(missing_roles)) if missing_roles
             else "all required roles present",
             "" if not missing_roles else "Add the missing required slides.")

    # R-10 footer / slide-number policy deck-wide
    pol = tpl.get("footer_policy", {})
    footer_fail = []
    if pol.get("slide_numbers"):
        for s in slides:
            if s.get("role") in pol.get("number_exempt_roles", []):
                continue
            if not s.get("has_slide_number"):
                footer_fail.append(s.get("id", "?"))
    rep.rule("R-10", "Footer/slide-number policy applied deck-wide",
             "template footer_policy", "per-slide footer audit",
             "pass" if not footer_fail else "fail",
             ("missing numbers on: " + ", ".join(footer_fail)) if footer_fail
             else "policy satisfied on all slides",
             "" if not footer_fail else "Enable master footer/numbers on flagged slides.")

    # R-11 reference resolution: every numbered item referenced, refs resolve
    def ref_key(label):
        m = re.search(r"(\d+)", label)
        kind = "table" if label.lower().startswith("table") else "fig"
        return (kind, m.group(1)) if m else (kind, label)

    item_keys = {ref_key(k): k for k in ref_numbers}
    unresolved = [m for m in ref_mentions if ref_key(m) not in item_keys]
    mentioned = {ref_key(m) for m in ref_mentions}
    unreferenced = [k for k in ref_numbers if ref_key(k) not in mentioned]
    ref_ok = not unresolved and not unreferenced
    rep.rule("R-11", "Figure/table numbering consistent (references resolve, "
             "numbered items referenced)",
             "evidence map / caption numbering", "reference resolution",
             "pass" if ref_ok else "fail",
             f"unresolved refs: {unresolved or 'none'}; "
             f"unreferenced items: {unreferenced or 'none'}",
             "" if ref_ok else "Renumber consistently and fix in-text references.")

    # R-12 contrast of theme text on background
    theme = tpl.get("theme", {}).get("colors", {})
    ratio = contrast_ratio(theme.get("text", ""), theme.get("background", ""))
    if ratio is None:
        rep.rule("R-12", "Body text contrast >= 4.5:1", "theme colors",
                 "contrast computation", "unverified",
                 "theme text/background colors not both given as hex", "")
    else:
        rep.rule("R-12", "Body text contrast >= 4.5:1", "theme colors",
                 "contrast computation",
                 "pass" if ratio >= 4.5 else "fail",
                 f"text on background = {ratio:.2f}:1",
                 "" if ratio >= 4.5 else "Darken text or lighten background per theme.")

    # R-13 slide-count limit from task (deck-level, optional)
    limit = deck.get("slide_count_limit")
    if limit:
        rep.rule("R-13", f"Slide count within task limit ({limit})",
                 "task constraints", "count check",
                 "pass" if len(slides) <= limit else "fail",
                 f"{len(slides)} slides",
                 "" if len(slides) <= limit else "Move overflow content to appendix or merge.")

    return rep


def render_md(rep, tpl_name, deck_name):
    lines = [f"# Compliance report — {deck_name} vs template {tpl_name}", ""]
    lines.append("| rule | verdict | evidence | action |")
    lines.append("|---|---|---|---|")
    for r in rep.rules:
        ev = r["evidence"].replace("|", "/")
        ac = r["action"].replace("|", "/")
        lines.append(f"| {r['rule_id']} {r['rule']} | **{r['verdict']}** | {ev} | {ac} |")
    lines += ["", "## Layout mapping", "",
              "| slide | role | layout | in template |", "|---|---|---|---|"]
    for m in rep.mapping:
        lines.append(f"| {m['slide']} | {m['role']} | {m['layout']} | "
                     f"{'yes' if m['layout_known'] else 'NO'} |")
    lines += ["", "## Per-slide flags", ""]
    if rep.slide_flags:
        for f in rep.slide_flags:
            lines.append(f"- `{f['slide']}` **{f['kind']}**: {f['detail']}")
    else:
        lines.append("- none")
    lines.append("")
    return "\n".join(lines)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("template_spec")
    ap.add_argument("deck_spec")
    ap.add_argument("--out", default=None, help="output directory")
    ap.add_argument("--floor-pt", type=float, default=14.0)
    ap.add_argument("--aspect-tol", type=float, default=0.01)
    args = ap.parse_args(argv)

    try:
        tpl = load_json(args.template_spec)
        deck = load_json(args.deck_spec)
    except (OSError, json.JSONDecodeError) as e:
        print(f"input error: {e}", file=sys.stderr)
        return 2
    if not tpl.get("layouts") or "slides" not in deck:
        print("input error: template needs layouts; deck needs slides",
              file=sys.stderr)
        return 2

    rep = check(tpl, deck, args.floor_pt, args.aspect_tol)
    fails = [r for r in rep.rules if r["verdict"] == "fail"]
    unver = [r for r in rep.rules if r["verdict"] == "unverified"]
    result = {
        "template": tpl.get("name", args.template_spec),
        "deck": deck.get("name", args.deck_spec),
        "rules": rep.rules,
        "mapping": rep.mapping,
        "slide_flags": rep.slide_flags,
        "summary": {"pass": len(rep.rules) - len(fails) - len(unver),
                    "fail": len(fails), "unverified": len(unver),
                    "slide_flags": len(rep.slide_flags)},
    }
    md = render_md(rep, result["template"], result["deck"])
    if args.out:
        os.makedirs(args.out, exist_ok=True)
        with open(os.path.join(args.out, "compliance_report.json"), "w",
                  encoding="utf-8") as f:
            json.dump(result, f, indent=2, ensure_ascii=False)
        with open(os.path.join(args.out, "compliance_report.md"), "w",
                  encoding="utf-8") as f:
            f.write(md)
    print(md)
    print(f"summary: pass={result['summary']['pass']} fail={len(fails)} "
          f"unverified={len(unver)} slide_flags={len(rep.slide_flags)}")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
