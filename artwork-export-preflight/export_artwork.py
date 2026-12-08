#!/usr/bin/env python3
"""Export a matplotlib figure to journal spec and preflight the real file.

Usage: export_artwork.py <requirements.json> <figure_script.py> <output_dir>

The figure script must provide make_figure() returning a matplotlib Figure.
The requirements JSON gives: file_name, format (tiff/pdf/eps), width_mm /
height_mm (or width_in/height_in, or width_cm), dpi, color_mode (rgb/cmyk/
grayscale), compression (tiff: none/lzw/zip/jpeg), font (family name),
transparent (bool), min_linewidth_pt, max_file_size_kb.

Outputs in <output_dir>: the exported file named by file_name,
preflight.json (required/measured/pass per check + all_pass), result.json.
Every measured value comes from reading the exported file back; nothing is
claimed that was not measured.
"""
import importlib.util
import json
import os
import sys


def load_requirements(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def load_figure(script_path):
    spec = importlib.util.spec_from_file_location("figure_script", script_path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.make_figure()


def size_inches(req):
    if "width_in" in req:
        return float(req["width_in"]), float(req["height_in"])
    if "width_mm" in req:
        return float(req["width_mm"]) / 25.4, float(req["height_mm"]) / 25.4
    if "width_cm" in req:
        return float(req["width_cm"]) / 2.54, float(req["height_cm"]) / 2.54
    return None, None


def apply_requirements(fig, req):
    import matplotlib
    w, h = size_inches(req)
    if w:
        fig.set_size_inches(w, h)
    font = req.get("font")
    if font:
        matplotlib.rcParams["font.family"] = font
        for ax in fig.axes:
            for label in ax.get_xticklabels() + ax.get_yticklabels():
                label.set_fontfamily(font)
            ax.title.set_fontfamily(font)
            ax.xaxis.label.set_fontfamily(font)
            ax.yaxis.label.set_fontfamily(font)
            leg = ax.get_legend()
            if leg:
                for t in leg.get_texts():
                    t.set_fontfamily(font)
    min_lw = req.get("min_linewidth_pt")
    if min_lw:
        for ax in fig.axes:
            for line in ax.get_lines():
                if line.get_linewidth() < float(min_lw):
                    line.set_linewidth(float(min_lw))
            for spine in ax.spines.values():
                if spine.get_linewidth() < float(min_lw):
                    spine.set_linewidth(float(min_lw))


def export(fig, req, out_path):
    fmt = (req.get("format") or os.path.splitext(out_path)[1].lstrip(".")).lower()
    dpi = int(req.get("dpi", 300))
    transparent = bool(req.get("transparent", False))
    kwargs = {"dpi": dpi, "transparent": transparent}
    if fmt in ("tif", "tiff"):
        comp = (req.get("compression") or "lzw").lower()
        pil_comp = {"none": None, "lzw": "tiff_lzw", "zip": "tiff_deflate",
                    "deflate": "tiff_deflate", "jpeg": "jpeg"}.get(comp, "tiff_lzw")
        kwargs["pil_kwargs"] = {"compression": pil_comp} if pil_comp else {}
        fig.savefig(out_path, format="tiff", **kwargs)
        # Apply color mode on the raster itself, then rewrite.
        mode = (req.get("color_mode") or "rgb").lower()
        from PIL import Image
        img = Image.open(out_path)
        if mode == "rgb" and img.mode == "RGBA" and not transparent:
            bg = Image.new("RGB", img.size, (255, 255, 255))
            bg.paste(img, mask=img.split()[3])
            bg.save(out_path, dpi=(dpi, dpi), compression=pil_comp or "raw")
        elif mode in ("cmyk", "grayscale", "gray", "l"):
            target = "CMYK" if mode == "cmyk" else "L"
            if img.mode != target:
                img = img.convert(target)
                img.save(out_path, dpi=(dpi, dpi),
                         compression=pil_comp or "raw")
    elif fmt == "pdf":
        kwargs.pop("transparent", None)
        import matplotlib
        matplotlib.rcParams["pdf.fonttype"] = 42  # embed TrueType, not Type 3
        fig.savefig(out_path, format="pdf", transparent=transparent,
                    metadata={"Creator": "export_artwork.py"})
    elif fmt == "eps":
        kwargs.pop("transparent", None)
        fig.savefig(out_path, format="eps", transparent=transparent)
    else:
        fig.savefig(out_path, format=fmt, **kwargs)


def measure_tiff(path):
    from PIL import Image
    img = Image.open(path)
    img.load()
    dpi = img.info.get("dpi", (None, None))
    comp_tag = img.tag_v2.get(259) if hasattr(img, "tag_v2") else None
    comp_map = {1: "none", 5: "lzw", 7: "jpeg", 32946: "zip", 8: "zip"}
    return {
        "format": "tiff",
        "pixel_width": img.width,
        "pixel_height": img.height,
        "dpi": round(float(dpi[0]), 1) if dpi and dpi[0] else None,
        "color_mode": {"RGB": "rgb", "CMYK": "cmyk", "L": "grayscale",
                       "RGBA": "rgba"}.get(img.mode, img.mode.lower()),
        "compression": comp_map.get(comp_tag, str(comp_tag)),
        "readable": True,
    }


def measure_pdf(path):
    data = open(path, "rb").read()
    out = {"format": "pdf", "readable": data[:4] == b"%PDF"}
    # Page size from MediaBox (points -> mm).
    import re
    m = re.search(rb"/MediaBox\s*\[\s*([\d.]+)\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)\s*\]", data)
    if m:
        w_pt = float(m.group(3)) - float(m.group(1))
        h_pt = float(m.group(4)) - float(m.group(2))
        out["width_mm"] = round(w_pt * 25.4 / 72, 2)
        out["height_mm"] = round(h_pt * 25.4 / 72, 2)
    # Embedded font programs present?
    out["fonts_embedded"] = (b"/FontFile" in data) or (b"/FontFile2" in data) or (b"/FontFile3" in data)
    out["vector_content"] = b"/Type /Page" in data or b"/Type/Page" in data
    return out


def measure_eps(path):
    data = open(path, "rb").read()
    out = {"format": "eps", "readable": data[:4] == b"%!PS"}
    import re
    m = re.search(rb"%%BoundingBox:\s*(\d+)\s+(\d+)\s+(\d+)\s+(\d+)", data)
    if m:
        out["width_mm"] = round((int(m.group(3)) - int(m.group(1))) * 25.4 / 72, 2)
        out["height_mm"] = round((int(m.group(4)) - int(m.group(2))) * 25.4 / 72, 2)
    out["fonts_embedded"] = b"%%BeginFont" in data or b"FontName" in data
    return out


def close(a, b, tol):
    return a is not None and b is not None and abs(float(a) - float(b)) <= tol


def preflight(req, out_path):
    fmt = (req.get("format") or os.path.splitext(out_path)[1].lstrip(".")).lower()
    if fmt in ("tif", "tiff"):
        m = measure_tiff(out_path)
    elif fmt == "pdf":
        m = measure_pdf(out_path)
    elif fmt == "eps":
        m = measure_eps(out_path)
    else:
        m = {"format": fmt, "readable": os.path.exists(out_path)}
    m["file_size_kb"] = round(os.path.getsize(out_path) / 1024, 1)
    w_in, h_in = size_inches(req)
    checks = {}

    def add(name, required, measured, ok):
        checks[name] = {"required": required, "measured": measured, "pass": bool(ok)}

    add("format", fmt, m.get("format"), m.get("format") == fmt)
    add("readable", True, m.get("readable"), m.get("readable") is True)
    if fmt in ("tif", "tiff"):
        dpi = int(req.get("dpi", 300))
        if w_in:
            add("pixel_width", round(w_in * dpi), m.get("pixel_width"),
                close(m.get("pixel_width"), w_in * dpi, 2))
            add("pixel_height", round(h_in * dpi), m.get("pixel_height"),
                close(m.get("pixel_height"), h_in * dpi, 2))
            add("width_mm", round(w_in * 25.4, 2),
                round(m["pixel_width"] / dpi * 25.4, 2) if m.get("pixel_width") else None,
                close(m.get("pixel_width"), w_in * dpi, 2))
        add("dpi", dpi, m.get("dpi"), close(m.get("dpi"), dpi, 1))
        req_mode = (req.get("color_mode") or "rgb").lower()
        add("color_mode", req_mode, m.get("color_mode"), m.get("color_mode") == req_mode)
        req_comp = (req.get("compression") or "lzw").lower()
        add("compression", req_comp, m.get("compression"),
            m.get("compression") == req_comp)
    else:
        if w_in:
            add("width_mm", round(w_in * 25.4, 2), m.get("width_mm"),
                close(m.get("width_mm"), w_in * 25.4, 1.0))
            add("height_mm", round(h_in * 25.4, 2), m.get("height_mm"),
                close(m.get("height_mm"), h_in * 25.4, 1.0))
        if req.get("font"):
            add("fonts_embedded", True, m.get("fonts_embedded"),
                m.get("fonts_embedded") is True)
    if req.get("max_file_size_kb"):
        add("file_size_kb", float(req["max_file_size_kb"]), m["file_size_kb"],
            m["file_size_kb"] <= float(req["max_file_size_kb"]))
    all_pass = all(c["pass"] for c in checks.values())
    return {"file": os.path.basename(out_path), "checks": checks,
            "all_pass": all_pass, "measured_raw": m}


def main():
    req_path, script_path, out_dir = sys.argv[1], sys.argv[2], sys.argv[3]
    os.makedirs(out_dir, exist_ok=True)
    req = load_requirements(req_path)
    fig = load_figure(script_path)
    apply_requirements(fig, req)
    out_path = os.path.join(out_dir, req["file_name"])
    export(fig, req, out_path)
    report = preflight(req, out_path)
    with open(os.path.join(out_dir, "preflight.json"), "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
    result = {
        "status": "completed" if report["all_pass"] else "partial",
        "output_file": req["file_name"],
        "preflight": "preflight.json",
        "all_pass": report["all_pass"],
        "failed_checks": [k for k, v in report["checks"].items() if not v["pass"]],
        "notes": "All measured values were read back from the exported file.",
    }
    with open(os.path.join(out_dir, "result.json"), "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)
    print(json.dumps(result, ensure_ascii=False))
    return 0 if report["all_pass"] else 1


if __name__ == "__main__":
    sys.exit(main())
