#!/usr/bin/env python3
"""Validate an academic deck spec and diff two deck specs.

Stdlib only. Two modes:

  validate <deck-spec.json> [options]
      Checks assertion titles, bullet ceilings, font-size floors,
      color contrast (WCAG luminance), estimated text overflow,
      evidence coverage, number traceability (every number on a
      slide must match a value in that slide's evidence anchors),
      chart-honesty declarations, slide-count and talk-time budgets.
      Prints a JSON report; exit 0 = no errors, 1 = errors found,
      2 = input unreadable.

  diff <before.json> <after.json>
      Per-slide change report (added / removed / modified fields),
      for the edit change log. Exit 0 always on readable input.

Deck spec schema: see templates/deck-spec.template.json.
"""
import argparse
import json
import math
import re
import sys

DEFAULTS = {
    "max_bullets": 6,
    "max_bullet_chars": 90,
    "min_title_pt": 24,
    "min_body_pt": 18,
    "min_caption_pt": 10,
    "contrast_body": 4.5,
    "contrast_large": 3.0,
    "large_text_pt": 24,
    "wpm": 130,
    "slide_overhead_s": 20,
    # overflow model: average glyph width as fraction of font size,
    # line height as multiple of font size (conservative for Latin;
    # CJK glyphs are ~1.0em wide and counted separately)
    "glyph_width_factor": 0.52,
    "cjk_width_factor": 1.0,
    "line_height_factor": 1.25,
}

NUMBER_RE = re.compile(r"\d+(?:\.\d+)?")
CJK_RE = re.compile(r"[　-鿿豈-﫿＀-￯]")


def load_json(path):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def rel_luminance(hex_color):
    h = hex_color.lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    r, g, b = (int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4))

    def lin(c):
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4

    return 0.2126 * lin(r) + 0.7152 * lin(g) + 0.0722 * lin(b)


def contrast_ratio(fg, bg):
    l1, l2 = rel_luminance(fg), rel_luminance(bg)
    hi, lo = max(l1, l2), min(l1, l2)
    return (hi + 0.05) / (lo + 0.05)


def numbers_in(text):
    return NUMBER_RE.findall(text or "")


def norm_num(s):
    try:
        v = float(s)
    except ValueError:
        return s
    return str(int(v)) if v == int(v) else ("%g" % v)


def text_width_pt(text, font_pt, cfg):
    width = 0.0
    for ch in text:
        if CJK_RE.match(ch):
            width += font_pt * cfg["cjk_width_factor"]
        else:
            width += font_pt * cfg["glyph_width_factor"]
    return width


def estimate_lines(text, font_pt, box_width_pt, cfg):
    if box_width_pt <= 0:
        return 1
    # word-aware wrap: accumulate words (CJK chars are own words)
    tokens = re.findall(r"[　-鿿豈-﫿＀-￯]|\S+", text or "")
    lines, cur = 1, 0.0
    space = font_pt * cfg["glyph_width_factor"]
    for tok in tokens:
        w = text_width_pt(tok, font_pt, cfg)
        add = w if cur == 0 else cur + space + w
        if add > box_width_pt and cur > 0:
            lines += 1
            cur = w
        else:
            cur = add
    return lines


def slide_minutes(slide, cfg):
    if slide.get("minutes") is not None:
        return float(slide["minutes"])
    notes = slide.get("speaker_notes") or ""
    words = len(re.findall(r"\S+", notes)) + len(CJK_RE.findall(notes))
    return words / cfg["wpm"] + cfg["slide_overhead_s"] / 60.0


def validate(spec, cfg):
    errors, warnings = [], []
    slides = spec.get("slides") or []
    template = spec.get("template") or {}
    floors = dict(
        title=cfg["min_title_pt"], body=cfg["min_body_pt"],
        caption=cfg["min_caption_pt"])
    floors.update(template.get("font_floors") or {})
    task = spec.get("task") or {}
    max_slides = task.get("max_slides")
    budget_min = task.get("time_budget_minutes")
    inventory = {f.get("id") for f in (spec.get("figures_inventory") or [])}

    total_minutes = 0.0
    for idx, slide in enumerate(slides, 1):
        sid = slide.get("id") or f"slide-{idx:02d}"
        role = slide.get("role", "content")
        title = (slide.get("title") or "").strip()
        bullets = slide.get("bullets") or []
        evidence = slide.get("evidence") or []
        fonts = slide.get("fonts") or {}
        total_minutes += slide_minutes(slide, cfg)

        if role in ("content", "figure", "table"):
            if not title:
                errors.append(f"{sid}: missing assertion title (role={role})")
            elif len(title.split()) <= 2 and not CJK_RE.search(title):
                warnings.append(
                    f"{sid}: title '{title}' looks like a topic label, "
                    "not an assertion")
            if not evidence:
                errors.append(
                    f"{sid}: no evidence anchors — every content slide "
                    "must map to paper section/figure/table/data")

        if len(bullets) > cfg["max_bullets"]:
            errors.append(
                f"{sid}: {len(bullets)} bullets exceeds ceiling "
                f"{cfg['max_bullets']}")
        for b_i, bullet in enumerate(bullets, 1):
            text = bullet.get("text", "") if isinstance(bullet, dict) else str(bullet)
            if len(text) > cfg["max_bullet_chars"]:
                errors.append(
                    f"{sid} bullet {b_i}: {len(text)} chars exceeds "
                    f"ceiling {cfg['max_bullet_chars']} (move prose to "
                    "speaker notes)")
            elif len(text) > cfg["max_bullet_chars"] * 0.85:
                warnings.append(
                    f"{sid} bullet {b_i}: {len(text)} chars near ceiling")

        for kind, floor in floors.items():
            pt = fonts.get(kind + "_pt")
            if pt is not None and pt < floor:
                errors.append(
                    f"{sid}: {kind} font {pt}pt below floor {floor}pt")

        for pair in slide.get("color_pairs") or []:
            fg, bg = pair.get("fg"), pair.get("bg")
            pt = pair.get("font_pt", floors["body"])
            if not fg or not bg:
                continue
            try:
                ratio = contrast_ratio(fg, bg)
            except (ValueError, IndexError):
                errors.append(f"{sid}: unparsable color pair {fg}/{bg}")
                continue
            need = (cfg["contrast_large"] if pt >= cfg["large_text_pt"]
                    else cfg["contrast_body"])
            if ratio < need:
                errors.append(
                    f"{sid}: contrast {fg} on {bg} = {ratio:.2f}:1 "
                    f"below {need}:1 for {pt}pt text")

        box = slide.get("text_box") or {}
        if bullets and box.get("width_pt") and box.get("height_pt"):
            body_pt = fonts.get("body_pt", floors["body"])
            lines = sum(
                estimate_lines(
                    b.get("text", "") if isinstance(b, dict) else str(b),
                    body_pt, box["width_pt"], cfg)
                for b in bullets)
            needed = lines * body_pt * cfg["line_height_factor"]
            if needed > box["height_pt"]:
                errors.append(
                    f"{sid}: estimated text height {needed:.0f}pt "
                    f"exceeds box {box['height_pt']}pt — overflow risk "
                    f"({lines} lines at {body_pt}pt)")
            elif needed > box["height_pt"] * 0.9:
                warnings.append(
                    f"{sid}: text fills {needed / box['height_pt']:.0%} "
                    "of box — tight, verify in render")

        # number traceability: every number in title/bullets must
        # appear in this slide's evidence anchor values
        anchor_values = set()
        for ev in evidence:
            for v in ev.get("values") or []:
                anchor_values.add(norm_num(str(v)))
            for n in numbers_in(ev.get("quote", "")):
                anchor_values.add(norm_num(n))
        slide_texts = [title] + [
            b.get("text", "") if isinstance(b, dict) else str(b)
            for b in bullets]
        for text in slide_texts:
            for n in numbers_in(text):
                if norm_num(n) not in anchor_values:
                    errors.append(
                        f"{sid}: number '{n}' in slide text has no "
                        "matching evidence-anchor value (untraced number)")

        fig = slide.get("figure")
        if fig:
            if not (fig.get("caption") or "").strip():
                errors.append(f"{sid}: figure without caption")
            src = fig.get("source_id")
            if inventory and src and src not in inventory:
                errors.append(
                    f"{sid}: figure source_id '{src}' not in "
                    "figures_inventory")
            if fig.get("kind") == "bar" and fig.get("baseline") != 0:
                errors.append(
                    f"{sid}: bar chart baseline is {fig.get('baseline')!r}, "
                    "must be 0")
            if fig.get("redrawn") and not fig.get("data_source"):
                errors.append(
                    f"{sid}: redrawn figure without data_source — "
                    "charts must be rebuilt from data, not traced")
            if not fig.get("redrawn") and not fig.get("cited_original"):
                warnings.append(
                    f"{sid}: figure neither marked redrawn-from-data "
                    "nor cited_original — declare its provenance")

    if max_slides is not None and len(slides) > max_slides:
        errors.append(
            f"deck: {len(slides)} slides exceeds task limit {max_slides}")
    if budget_min is not None and total_minutes > budget_min:
        errors.append(
            f"deck: estimated talk time {total_minutes:.1f} min exceeds "
            f"budget {budget_min} min")
    elif budget_min is not None and total_minutes > budget_min * 0.9:
        warnings.append(
            f"deck: estimated talk time {total_minutes:.1f} min is "
            f"within 10% of budget {budget_min} min")

    return {
        "slides": len(slides),
        "estimated_minutes": round(total_minutes, 2),
        "errors": errors,
        "warnings": warnings,
        "verdict": "fail" if errors else "pass",
    }


def diff(before, after):
    b = {s.get("id"): s for s in before.get("slides") or []}
    a = {s.get("id"): s for s in after.get("slides") or []}
    changes = []
    for sid in a:
        if sid not in b:
            changes.append({"slide": sid, "change": "added"})
    for sid in b:
        if sid not in a:
            changes.append({"slide": sid, "change": "removed"})
    for sid in a:
        if sid in b and a[sid] != b[sid]:
            fields = sorted(
                k for k in set(a[sid]) | set(b[sid])
                if a[sid].get(k) != b[sid].get(k))
            changes.append(
                {"slide": sid, "change": "modified", "fields": fields})
    order_b = [s.get("id") for s in before.get("slides") or []]
    order_a = [s.get("id") for s in after.get("slides") or []]
    return {
        "changes": changes,
        "reordered": order_b != order_a,
        "before_slides": len(order_b),
        "after_slides": len(order_a),
    }


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="mode", required=True)
    v = sub.add_parser("validate")
    v.add_argument("spec")
    for key in ("max_bullets", "max_bullet_chars", "min_title_pt",
                "min_body_pt", "min_caption_pt", "wpm"):
        v.add_argument("--" + key.replace("_", "-"), type=float,
                       default=None)
    d = sub.add_parser("diff")
    d.add_argument("before")
    d.add_argument("after")
    args = ap.parse_args(argv)

    try:
        if args.mode == "validate":
            cfg = dict(DEFAULTS)
            for key in ("max_bullets", "max_bullet_chars", "min_title_pt",
                        "min_body_pt", "min_caption_pt", "wpm"):
                val = getattr(args, key)
                if val is not None:
                    cfg[key] = val
            report = validate(load_json(args.spec), cfg)
            print(json.dumps(report, indent=2, ensure_ascii=False))
            return 1 if report["errors"] else 0
        report = diff(load_json(args.before), load_json(args.after))
        print(json.dumps(report, indent=2, ensure_ascii=False))
        return 0
    except (OSError, json.JSONDecodeError) as exc:
        print(json.dumps({"error": str(exc)}), file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
