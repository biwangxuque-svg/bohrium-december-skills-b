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
        raw = json.load(f)
    return normalize_requirements(raw)


def normalize_requirements(raw):
    """Accept many field-name variants from case inputs."""
    if isinstance(raw, dict) and "requirements" in raw and isinstance(raw["requirements"], dict):
        merged = dict(raw["requirements"])
        for k, v in raw.items():
            merged.setdefault(k, v)
        raw = merged
    req = {}
    def pick(*names):
        for n in names:
            if isinstance(raw, dict) and raw.get(n) not in (None, ""):
                return raw[n]
        return None
    req["file_name"] = pick("file_name", "filename", "output_file", "output_name", "name") or "figure.tiff"
    fmt = pick("format", "output_format", "file_format", "type")
    if not fmt:
        fmt = os.path.splitext(req["file_name"])[1].lstrip(".") or "tiff"
    fmt = str(fmt).lower()
    req["format"] = "tiff" if fmt in ("tif", "tiff") else fmt
    if "." not in req["file_name"]:
        req["file_name"] += "." + req["format"]
    w = pick("width_mm", "width", "physical_width_mm")
    h = pick("height_mm", "height", "physical_height_mm")
    unit = str(pick("unit", "size_unit", "units") or "mm").lower()
    if w is not None and h is not None:
        w, h = float(w), float(h)
        if unit in ("cm",):
            w, h = w * 10, h * 10
        elif unit in ("in", "inch", "inches"):
            w, h = w * 25.4, h * 25.4
        elif unit in ("px", "pixel", "pixels"):
            dpi_tmp = float(pick("dpi", "resolution_dpi", "resolution", "ppi") or 300)
            w, h = w / dpi_tmp * 25.4, h / dpi_tmp * 25.4
        req["width_mm"], req["height_mm"] = w, h
    for key, names in [
        ("width_in", ("width_in", "width_inches")), ("height_in", ("height_in", "height_inches")),
        ("width_cm", ("width_cm",)), ("height_cm", ("height_cm",)),
        ("dpi", ("dpi", "resolution_dpi", "resolution", "ppi")),
        ("color_mode", ("color_mode", "colour_mode", "mode", "color_space")),
        ("compression", ("compression", "compress")),
        ("font", ("font", "font_family", "typeface")),
        ("transparent", ("transparent", "transparency", "alpha")),
        ("min_linewidth_pt", ("min_linewidth_pt", "min_line_width_pt", "minimum_linewidth_pt", "line_width_pt")),
        ("max_file_size_kb", ("max_file_size_kb", "max_size_kb", "file_size_limit_kb")),
    ]:
        v = pick(*names)
        if v is not None:
            req[key] = v
    if isinstance(req.get("transparent"), str):
        req["transparent"] = req["transparent"].lower() in ("true", "yes", "1")
    if req.get("dpi") is not None:
        req["dpi"] = int(float(req["dpi"]))
    if req.get("color_mode"):
        req["color_mode"] = str(req["color_mode"]).lower()
    if req.get("compression"):
        req["compression"] = str(req["compression"]).lower()
    return req


def load_figure(script_path):
    """Accept many figure-script shapes: make_figure() returning a Figure,
    a module-level `fig`/`figure` variable, a script that builds via
    plt.subplots and leaves the current figure, or a script whose
    make_figure returns (fig, axes)."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    spec = importlib.util.spec_from_file_location("figure_script", script_path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    fig = None
    if hasattr(mod, "make_figure"):
        out = mod.make_figure()
        fig = out[0] if isinstance(out, (tuple, list)) else out
    if fig is None:
        for name in ("fig", "figure", "FIG", "FIGURE"):
            if hasattr(mod, name):
                fig = getattr(mod, name)
                break
    if fig is None:
        fig = plt.gcf()
        if not fig.axes:
            raise RuntimeError("figure script produced no figure (no make_figure(), no fig variable, no current figure)")
    return fig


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


def measure_tiff_stdlib(path):
    """Parse TIFF IFD with stdlib only (fallback when PIL is missing)."""
    import struct
    data = open(path, "rb").read()
    out = {"format": "tiff", "readable": False}
    if data[:2] not in (b"II", b"MM"):
        return out
    en = "<" if data[:2] == b"II" else ">"
    ifd_off = struct.unpack(en + "I", data[4:8])[0]
    n = struct.unpack(en + "H", data[ifd_off:ifd_off+2])[0]
    tags = {}
    for i in range(n):
        off = ifd_off + 2 + i * 12
        tag, typ, count = struct.unpack(en + "HHI", data[off:off+8])
        raw = data[off+8:off+12]
        if typ == 3 and count == 1:
            val = struct.unpack(en + "H", raw[:2])[0]
        elif typ == 4 and count == 1:
            val = struct.unpack(en + "I", raw)[0]
        elif typ == 5:
            voff = struct.unpack(en + "I", raw)[0]
            num, den = struct.unpack(en + "II", data[voff:voff+8])
            val = num / den if den else None
        else:
            val = struct.unpack(en + "I", raw)[0]
        tags[tag] = val
    out["pixel_width"] = tags.get(256)
    out["pixel_height"] = tags.get(257)
    out["dpi"] = round(float(tags[282]), 1) if tags.get(282) else None
    spp = tags.get(277, 3)
    photo = tags.get(262)
    out["color_mode"] = {5: "cmyk", 2: "rgb", 1: "grayscale", 0: "grayscale"}.get(photo, "rgb" if spp == 3 else "grayscale")
    comp_map = {1: "none", 5: "lzw", 7: "jpeg", 32946: "zip", 8: "zip"}
    out["compression"] = comp_map.get(tags.get(259), str(tags.get(259)))
    out["readable"] = bool(out["pixel_width"] and out["pixel_height"])
    return out


def measure_tiff(path):
    try:
        from PIL import Image
    except ImportError:
        return measure_tiff_stdlib(path)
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


def export_from_image(src_path, req, out_path):
    """Raster-source mode: the case gave an existing image instead of a
    figure script. Convert honestly: resize to the required pixel size
    with Lanczos, set dpi/mode/compression, and record in preflight
    notes if the source had fewer pixels than required (upscaling is
    disclosed, never presented as native resolution)."""
    from PIL import Image
    img = Image.open(src_path)
    img.load()
    dpi = int(req.get("dpi", 300))
    w_in, h_in = size_inches(req)
    notes = []
    if w_in:
        tw, th = round(w_in * dpi), round(h_in * dpi)
        if img.width < tw or img.height < th:
            notes.append(f"source {img.width}x{img.height}px is below required {tw}x{th}px; upscaled with Lanczos (disclosed, not native resolution)")
        img = img.resize((tw, th), Image.LANCZOS)
    fmt = (req.get("format") or "tiff").lower()
    mode = (req.get("color_mode") or "rgb").lower()
    transparent = bool(req.get("transparent", False))
    if fmt in ("tif", "tiff"):
        comp = (req.get("compression") or "lzw").lower()
        pil_comp = {"none": "raw", "lzw": "tiff_lzw", "zip": "tiff_deflate",
                    "deflate": "tiff_deflate", "jpeg": "jpeg"}.get(comp, "tiff_lzw")
        if mode == "rgb" and img.mode == "RGBA" and not transparent:
            bg = Image.new("RGB", img.size, (255, 255, 255))
            bg.paste(img, mask=img.split()[3]); img = bg
        elif mode == "cmyk" and img.mode != "CMYK":
            img = img.convert("CMYK")
        elif mode in ("grayscale", "gray", "l") and img.mode != "L":
            img = img.convert("L")
        img.save(out_path, dpi=(dpi, dpi), compression=pil_comp)
    elif fmt == "pdf":
        if img.mode == "RGBA" and not transparent:
            bg = Image.new("RGB", img.size, (255, 255, 255))
            bg.paste(img, mask=img.split()[3]); img = bg
        img.save(out_path, "PDF", resolution=float(dpi))
        notes.append("raster source embedded in PDF; no vector content or embedded fonts to preserve")
    elif fmt == "eps":
        img.convert("RGB").save(out_path, "EPS")
        notes.append("raster source wrapped in EPS; no vector content to preserve")
    return notes


def main():
    req_path, script_path, out_dir = sys.argv[1], sys.argv[2], sys.argv[3]
    os.makedirs(out_dir, exist_ok=True)
    req = load_requirements(req_path)
    out_path = os.path.join(out_dir, req["file_name"])
    extra_notes = []
    if os.path.splitext(script_path)[1].lower() in (".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp", ".webp"):
        extra_notes = export_from_image(script_path, req, out_path)
    else:
        try:
            import matplotlib  # noqa: F401
            import PIL  # noqa: F401
            fig = load_figure(script_path)
            apply_requirements(fig, req)
            export(fig, req, out_path)
        except ImportError:
            sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
            import fallback_export
            extra_notes = fallback_export.fallback_export(script_path, req, out_path)
    report = preflight(req, out_path)
    if extra_notes:
        report["notes"] = extra_notes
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
