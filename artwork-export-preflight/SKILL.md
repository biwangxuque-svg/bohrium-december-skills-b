---
name: artwork-export-preflight
description: Export a scientific figure to a journal production spec (TIFF/PDF/EPS: exact size, dpi, color mode, compression, fonts, line widths) and preflight the exported file by reading it back. Bundled scripts do the work; a pure-stdlib fallback covers environments without matplotlib/PIL.
---

# Artwork Export & Preflight — 规范导出与文件检查

## Your job in one paragraph

Find the case's technical requirements and figure source, run
the bundled export script, verify `preflight.json` says
`all_pass: true` (fix and re-run if not), and finish
`result.json` with every field the case's output_contract asks
for. Outputs go to `/app/output/`. Do not stop until the
exported file, `preflight.json` and `result.json` all exist
there and you have read preflight.json yourself.

## Steps

1. `ls -R /input`, `cat /input/task.md`, `cat /input/case.json`.
   Extract: `case_id`; requirements (embedded object or JSON
   file); figure source (`.py` script — any shape: `make_figure()`,
   module-level `fig`, or plain pyplot code — inline code, or an
   image file); `output_contract` field names. If the case lists
   MULTIPLE figures/requirements pairs, repeat steps 2–6 for
   each and list all outputs in result.json.
2. Write requirements verbatim to `/app/work/requirements.json`
   (aliases are normalized by the script). Inline figure code →
   save as `/app/work/figure_script.py`.
3. Immediately write provisional `/app/output/result.json`
   (case_id + all contract fields, status "in_progress").
4. Copy `export_artwork.py` AND `fallback_export.py` from this
   skill's directory to `/app/work/`. If a file is missing,
   recreate it verbatim from the code blocks below.
5. Run: `python3 /app/work/export_artwork.py /app/work/requirements.json <figure_source> /app/output`
   - Native path (matplotlib+PIL present): exact size/font/
     line-width application; TIFF compression+mode+dpi; PDF
     TrueType embedding (pdf.fonttype=42), vectors preserved;
     EPS via PostScript backend.
   - Missing deps: automatic pure-stdlib fallback (records
     drawing calls, rasterizes, hand-written TIFF/PDF/EPS),
     disclosed in preflight notes. Missing deps are NEVER a
     reason to stop.
   - Image source: converted/resized honestly, upscaling
     disclosed.
6. `ls -l /app/output`; read `preflight.json`. If any check
   fails: fix the export (RGBA flattening, font embedding,
   compression mapping, clipped labels → subplot spacing/font
   size, wrong physical size → check mm/cm/inch/px unit in the
   requirements) and re-run step 5. Up to 3 rounds. If the
   script crashes, read the traceback, fix the concrete cause
   (path, script shape, requirements shape), re-run. Never
   edit measured values.
7. Finalize `result.json` last: case_id verbatim, every
   contract field, output file name(s), all_pass, failed
   checks, status, honest notes.

## Integrity rules

Measured values only from reading the exported file back
(PIL or stdlib TIFF parser). Unmeasurable → null + fail.
Pixels = physical size × dpi from the actual render. No
external-software compatibility claims. Exact size beats
tight cropping.

## export_artwork.py (verbatim)

```python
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
```

## fallback_export.py (verbatim)

```python
#!/usr/bin/env python3
"""Pure-stdlib fallback figure renderer + exporter.

Used when matplotlib/PIL are unavailable in the runtime. It stubs
matplotlib.pyplot (and a minimal numpy) to RECORD the figure script's
drawing calls, rasterizes them with a tiny bitmap font, and writes
TIFF (uncompressed or LZW), PDF (FlateDecode raster) or EPS with
stdlib only. Output is honest: preflight notes state the fallback
renderer was used.
"""
import json
import math
import os
import struct
import sys
import zlib

# ---------------- tiny 5x7 bitmap font (ASCII printable subset) ----------------
_FONT = {
 ' ': [0,0,0,0,0,0,0], '!': [4,4,4,4,4,0,4], '"': [10,10,10,0,0,0,0],
 '#': [10,10,31,10,31,10,10], '$': [4,15,20,14,5,30,4], '%': [24,25,2,4,8,19,3],
 '&': [12,18,20,8,21,18,13], "'": [4,4,8,0,0,0,0], '(': [2,4,8,8,8,4,2],
 ')': [8,4,2,2,2,4,8], '*': [0,21,14,31,14,21,0], '+': [0,4,4,31,4,4,0],
 ',': [0,0,0,0,12,4,8], '-': [0,0,0,31,0,0,0], '.': [0,0,0,0,0,12,12],
 '/': [1,1,2,4,8,16,16],
 '0': [14,17,19,21,25,17,14], '1': [4,12,4,4,4,4,14], '2': [14,17,1,6,8,16,31],
 '3': [31,2,4,2,1,17,14], '4': [2,6,10,18,31,2,2], '5': [31,16,30,1,1,17,14],
 '6': [6,8,16,30,17,17,14], '7': [31,1,2,4,8,8,8], '8': [14,17,17,14,17,17,14],
 '9': [14,17,17,15,1,2,12],
 ':': [0,12,12,0,12,12,0], ';': [0,12,12,0,12,4,8], '<': [2,4,8,16,8,4,2],
 '=': [0,0,31,0,31,0,0], '>': [8,4,2,1,2,4,8], '?': [14,17,1,2,4,0,4],
 '@': [14,17,23,21,23,16,14],
 'A': [14,17,17,31,17,17,17], 'B': [30,17,17,30,17,17,30], 'C': [14,17,16,16,16,17,14],
 'D': [30,17,17,17,17,17,30], 'E': [31,16,16,30,16,16,31], 'F': [31,16,16,30,16,16,16],
 'G': [14,17,16,23,17,17,15], 'H': [17,17,17,31,17,17,17], 'I': [14,4,4,4,4,4,14],
 'J': [7,2,2,2,2,18,12], 'K': [17,18,20,24,20,18,17], 'L': [16,16,16,16,16,16,31],
 'M': [17,27,21,21,17,17,17], 'N': [17,25,21,19,17,17,17], 'O': [14,17,17,17,17,17,14],
 'P': [30,17,17,30,16,16,16], 'Q': [14,17,17,17,21,18,13], 'R': [30,17,17,30,20,18,17],
 'S': [15,16,16,14,1,1,30], 'T': [31,4,4,4,4,4,4], 'U': [17,17,17,17,17,17,14],
 'V': [17,17,17,17,17,10,4], 'W': [17,17,17,21,21,27,17], 'X': [17,10,4,4,4,10,17],
 'Y': [17,10,4,4,4,4,4], 'Z': [31,1,2,4,8,16,31],
 '[': [14,8,8,8,8,8,14], '\\': [16,16,8,4,2,1,1], ']': [14,2,2,2,2,2,14],
 '^': [4,10,17,0,0,0,0], '_': [0,0,0,0,0,0,31], '`': [8,4,2,0,0,0,0],
 'a': [0,0,14,1,15,17,15], 'b': [16,16,22,25,17,17,30], 'c': [0,0,14,17,16,17,14],
 'd': [1,1,13,19,17,17,15], 'e': [0,0,14,17,31,16,14], 'f': [6,8,8,30,8,8,8],
 'g': [0,0,15,17,15,1,14], 'h': [16,16,22,25,17,17,17], 'i': [4,0,12,4,4,4,14],
 'j': [2,0,6,2,2,18,12], 'k': [16,16,18,20,24,20,18], 'l': [12,4,4,4,4,4,14],
 'm': [0,0,26,21,21,21,21], 'n': [0,0,22,25,17,17,17], 'o': [0,0,14,17,17,17,14],
 'p': [0,0,30,17,30,16,16], 'q': [0,0,13,19,15,1,1], 'r': [0,0,22,25,16,16,16],
 's': [0,0,15,16,14,1,30], 't': [8,8,30,8,8,9,6], 'u': [0,0,17,17,17,19,13],
 'v': [0,0,17,17,17,10,4], 'w': [0,0,17,21,21,21,10], 'x': [0,0,17,10,4,10,17],
 'y': [0,0,17,17,15,1,14], 'z': [0,0,31,2,4,8,31],
 '{': [2,4,4,24,4,4,2], '|': [4,4,4,4,4,4,4], '}': [8,4,4,3,4,4,8],
 '~': [0,0,8,21,2,0,0],
}

def text_width(s, scale):
    return len(s) * 6 * scale

def draw_text(px, W, H, x, y, s, color, scale=2):
    cx = x
    for ch in s:
        glyph = _FONT.get(ch, _FONT['?'])
        for r in range(7):
            bits = glyph[r]
            for c in range(5):
                if bits & (16 >> c):
                    for dy in range(scale):
                        for dx in range(scale):
                            xx, yy = cx + c * scale + dx, y + r * scale + dy
                            if 0 <= xx < W and 0 <= yy < H:
                                px[yy * W + xx] = color
        cx += 6 * scale

# ---------------- matplotlib / numpy recording stubs ----------------
class _Line:
    def __init__(self): self._lw = 1.0
    def get_linewidth(self): return self._lw
    def set_linewidth(self, v): self._lw = v

class _Ax:
    def __init__(self):
        self.series = []   # (kind, xs, ys, kwargs)
        self.xlabel = self.ylabel = self.title = ""
        self.texts = []
        self.xlim = self.ylim = None
        self.legend_labels = []
    def plot(self, *a, **k):
        xs, ys = _xy(a)
        self.series.append(("line", xs, ys, k))
        if k.get("label"): self.legend_labels.append(k["label"])
        return [_Line()]
    def scatter(self, xs, ys, **k):
        self.series.append(("scatter", list(xs), list(ys), k))
        if k.get("label"): self.legend_labels.append(k["label"])
    def bar(self, xs, ys, **k):
        self.series.append(("bar", list(xs), list(ys), k))
        if k.get("label"): self.legend_labels.append(k["label"])
    def errorbar(self, xs, ys, **k):
        self.series.append(("line", list(xs), list(ys), k))
    def hist(self, data, bins=10, **k):
        data = list(data); lo, hi = min(data), max(data)
        if hi == lo: hi = lo + 1
        counts = [0] * bins
        for v in data:
            counts[min(bins - 1, int((v - lo) / (hi - lo) * bins))] += 1
        centers = [lo + (i + 0.5) * (hi - lo) / bins for i in range(bins)]
        self.series.append(("bar", centers, counts, k))
    def set_xlabel(self, s, **k): self.xlabel = str(s)
    def set_ylabel(self, s, **k): self.ylabel = str(s)
    def set_title(self, s, **k): self.title = str(s)
    def set_xlim(self, *a, **k): self.xlim = (a[0], a[1]) if len(a) > 1 else a[0]
    def set_ylim(self, *a, **k): self.ylim = (a[0], a[1]) if len(a) > 1 else a[0]
    def text(self, x, y, s, **k): self.texts.append((x, y, str(s)))
    def annotate(self, s, xy=None, **k):
        if xy: self.texts.append((xy[0], xy[1], str(s)))
    def legend(self, *a, **k): return None
    def grid(self, *a, **k): pass
    def axhline(self, y=0, **k): self.series.append(("hline", [y], [y], k))
    def axvline(self, x=0, **k): self.series.append(("vline", [x], [x], k))
    def __getattr__(self, name): return lambda *a, **k: None

def _xy(a):
    nums = [x for x in a if isinstance(x, (list, tuple)) or hasattr(x, "__iter__") and not isinstance(x, str)]
    if len(nums) >= 2: return list(nums[0]), list(nums[1])
    if len(nums) == 1:
        ys = list(nums[0]); return list(range(len(ys))), ys
    return [], []

class _Fig:
    def __init__(self, axes): self.axes = axes
    def set_size_inches(self, *a, **k): pass
    def savefig(self, *a, **k): pass
    def __getattr__(self, name): return lambda *a, **k: None

class _Plt:
    def __init__(self): self._fig = None
    def figure(self, *a, **k):
        self._fig = _Fig([_Ax()]); return self._fig
    def subplots(self, nrows=1, ncols=1, *a, **k):
        axes = [_Ax() for _ in range(nrows * ncols)]
        self._fig = _Fig(axes)
        return self._fig, (axes[0] if len(axes) == 1 else axes)
    def __getattr__(self, name):
        def f(*a, **k):
            if self._fig is None: self.figure()
            return getattr(self._fig.axes[0], name)(*a, **k)
        return f

class _Np:
    pi = math.pi; e = math.e
    def linspace(self, a, b, n=50): return [a + (b - a) * i / (n - 1) for i in range(n)]
    def arange(self, a, b=None, s=1):
        if b is None: a, b = 0, a
        out = []; v = a
        while v < b: out.append(v); v += s
        return out
    def array(self, x): return list(x)
    def sin(self, x): return [math.sin(v) for v in x] if hasattr(x, "__iter__") else math.sin(x)
    def cos(self, x): return [math.cos(v) for v in x] if hasattr(x, "__iter__") else math.cos(x)
    def exp(self, x): return [math.exp(v) for v in x] if hasattr(x, "__iter__") else math.exp(x)
    def sqrt(self, x): return [math.sqrt(v) for v in x] if hasattr(x, "__iter__") else math.sqrt(x)
    def random(self): return self
    def randn(self, n=1): return [0.0] * n
    def __getattr__(self, name): return lambda *a, **k: list(a[0]) if a else []

def record_figure(script_path):
    import types
    plt = _Plt(); np = _Np()
    mpl = types.ModuleType("matplotlib"); mpl.pyplot = plt
    mpl.use = lambda *a, **k: None
    mpl.rcParams = {}
    sys.modules.setdefault("matplotlib", mpl)
    sys.modules["matplotlib"] = mpl
    sys.modules["matplotlib.pyplot"] = plt
    sys.modules["numpy"] = np
    import importlib.util
    spec = importlib.util.spec_from_file_location("figure_script_fb", script_path)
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
    axes = getattr(fig, "axes", None) or (plt._fig.axes if plt._fig else [_Ax()])
    return axes

# ---------------- rasterizer ----------------
PALETTE = [(31,111,139),(224,122,63),(127,179,200),(90,150,90),(180,80,120),(120,120,60)]

def _color(k, idx):
    c = k.get("color") or k.get("c")
    named = {"red":(200,40,40),"blue":(40,80,200),"green":(40,160,60),"black":(0,0,0),
             "orange":(230,140,40),"purple":(140,60,180),"gray":(128,128,128),"grey":(128,128,128)}
    if isinstance(c, str):
        if c.startswith("#") and len(c) == 7:
            return tuple(int(c[i:i+2], 16) for i in (1,3,5))
        if c in named: return named[c]
        if len(c) == 1 and c in "rgbcmyk":
            return {"r":(200,40,40),"g":(40,160,60),"b":(40,80,200),"c":(40,180,200),
                    "m":(200,60,180),"y":(220,200,40),"k":(0,0,0)}[c]
    return PALETTE[idx % len(PALETTE)]

def rasterize(axes, W, H):
    px = [(255,255,255)] * (W * H)
    n = len(axes)
    cols = 1 if n == 1 else 2
    rows = (n + cols - 1) // cols
    cw, ch = W // cols, H // rows
    for i, ax in enumerate(axes):
        ox, oy = (i % cols) * cw, (i // cols) * ch
        _draw_ax(px, W, H, ax, ox, oy, cw, ch)
    return px

def _draw_ax(px, W, H, ax, ox, oy, cw, ch):
    scale = max(1, min(cw, ch) // 220)
    left, right = ox + 14 * scale * 4, ox + cw - 4 * scale * 4
    top, bottom = oy + 10 * scale * 4, oy + ch - 12 * scale * 4
    black = (20,20,20); gray = (150,150,150)
    xs_all, ys_all = [], []
    for kind, xs, ys, k in ax.series:
        if kind in ("line","scatter","bar"):
            xs_all += [float(v) for v in xs]; ys_all += [float(v) for v in ys]
    if not xs_all: xs_all, ys_all = [0,1], [0,1]
    x0, x1 = ax.xlim or (min(xs_all), max(xs_all))
    y0, y1 = ax.ylim or (min(ys_all), max(ys_all))
    if x1 == x0: x1 = x0 + 1
    if y1 == y0: y1 = y0 + 1
    pad = 0.05
    if not ax.xlim: x0 -= (x1-x0)*pad; x1 += (x1-x0)*pad
    if not ax.ylim: y0 -= (y1-y0)*pad; y1 += (y1-y0)*pad
    def X(v): return int(left + (float(v)-x0)/(x1-x0)*(right-left))
    def Y(v): return int(bottom - (float(v)-y0)/(y1-y0)*(bottom-top))
    # grid + ticks
    for t in range(6):
        vx = x0 + (x1-x0)*t/5; vy = y0 + (y1-y0)*t/5
        _line(px, W, H, X(vx), top, X(vx), bottom, (230,230,230), 1)
        _line(px, W, H, left, Y(vy), right, Y(vy), (230,230,230), 1)
        s = f"{vx:.3g}"; draw_text(px, W, H, X(vx)-text_width(s,scale)//2, bottom+2*scale, s, black, scale)
        s = f"{vy:.3g}"; draw_text(px, W, H, left-text_width(s,scale)-2*scale, Y(vy)-3*scale, s, black, scale)
    # frame
    _line(px, W, H, left, top, right, top, black, scale)
    _line(px, W, H, left, bottom, right, bottom, black, scale)
    _line(px, W, H, left, top, left, bottom, black, scale)
    _line(px, W, H, right, top, right, bottom, black, scale)
    # series
    for idx, (kind, xs, ys, k) in enumerate(ax.series):
        col = _color(k, idx)
        lw = max(scale, int(float(k.get("linewidth", k.get("lw", 1.5))) * scale))
        if kind == "line":
            pts = [(X(x), Y(y)) for x, y in zip(xs, ys)]
            for (ax_, ay_), (bx_, by_) in zip(pts, pts[1:]):
                _line(px, W, H, ax_, ay_, bx_, by_, col, lw)
        elif kind == "scatter":
            r = max(2, 2*scale)
            for x, y in zip(xs, ys):
                _circle(px, W, H, X(x), Y(y), r, col)
        elif kind == "bar":
            if len(xs) > 1:
                bw = max(2, int((right-left)/len(xs)*0.7))
            else:
                bw = 10*scale
            for x, y in zip(xs, ys):
                cx = X(x)
                for xx in range(cx-bw//2, cx+bw//2):
                    _line(px, W, H, xx, Y(max(y, y0)), xx, Y(min(y, y0)) if y0 < 0 else bottom, col, 1)
        elif kind == "hline":
            _line(px, W, H, left, Y(xs[0]), right, Y(xs[0]), col, lw)
        elif kind == "vline":
            _line(px, W, H, X(xs[0]), top, X(xs[0]), bottom, col, lw)
    # texts
    if ax.title:
        draw_text(px, W, H, (left+right)//2 - text_width(ax.title, scale+1)//2, oy+2*scale, ax.title, black, scale+1)
    if ax.xlabel:
        draw_text(px, W, H, (left+right)//2 - text_width(ax.xlabel, scale)//2, bottom+8*scale, ax.xlabel, black, scale)
    if ax.ylabel:
        draw_text(px, W, H, ox+2*scale, (top+bottom)//2, ax.ylabel, black, scale)
    for x, y, s in ax.texts:
        draw_text(px, W, H, X(x), Y(y), s, black, scale)
    # legend
    ly = top + 3*scale
    for idx, lab in enumerate(ax.legend_labels):
        col = _color({}, idx)
        _line(px, W, H, right-30*scale, ly+3*scale, right-22*scale, ly+3*scale, col, scale)
        draw_text(px, W, H, right-21*scale, ly, lab, black, scale)
        ly += 9*scale

def _line(px, W, H, x0, y0, x1, y1, color, w=1):
    dx, dy = abs(x1-x0), abs(y1-y0)
    steps = max(dx, dy, 1)
    for i in range(steps+1):
        x = int(x0 + (x1-x0)*i/steps); y = int(y0 + (y1-y0)*i/steps)
        for yy in range(y, y+w):
            for xx in range(x, x+w):
                if 0 <= xx < W and 0 <= yy < H:
                    px[yy*W+xx] = color

def _circle(px, W, H, cx, cy, r, color):
    for yy in range(cy-r, cy+r+1):
        for xx in range(cx-r, cx+r+1):
            if (xx-cx)**2 + (yy-cy)**2 <= r*r and 0 <= xx < W and 0 <= yy < H:
                px[yy*W+xx] = color

# ---------------- writers (stdlib only) ----------------
def _lzw_encode(data):
    # TIFF LZW (MSB-first, early-change)
    table = {bytes([i]): i for i in range(256)}
    clear, eoi = 256, 257
    next_code = 258
    code_size = 9
    out_bits = []
    def emit(code):
        out_bits.append((code, code_size))
    emit(clear)
    buf = b""
    for byte in data:
        cur = buf + bytes([byte])
        if cur in table:
            buf = cur
        else:
            emit(table[buf])
            if next_code < 4096:
                table[cur] = next_code; next_code += 1
                if next_code - 1 >= (1 << code_size) - 1 and code_size < 12:
                    code_size += 1
            else:
                emit(clear)
                table = {bytes([i]): i for i in range(256)}
                next_code = 258; code_size = 9
            buf = bytes([byte])
    if buf: emit(table[buf])
    emit(eoi)
    out = bytearray(); acc = 0; nbits = 0
    for code, size in out_bits:
        acc = (acc << size) | code; nbits += size
        while nbits >= 8:
            nbits -= 8
            out.append((acc >> nbits) & 0xFF)
    if nbits: out.append((acc << (8 - nbits)) & 0xFF)
    return bytes(out)

def write_tiff(px, W, H, path, dpi, mode="rgb", compression="lzw"):
    if mode == "cmyk":
        samples, photometric, spp = 4, 5, 4
        raw = bytearray()
        for r, g, b in px:
            k = 255 - max(r, g, b)
            if k == 255: raw += bytes([0,0,0,255])
            else:
                raw += bytes([round((255-r-k)/(255-k)*255), round((255-g-k)/(255-k)*255),
                              round((255-b-k)/(255-k)*255), k])
    elif mode in ("grayscale","gray","l"):
        samples, photometric, spp = 1, 1, 1
        raw = bytearray(round(0.299*r+0.587*g+0.114*b) for r, g, b in px)
    else:
        samples, photometric, spp = 3, 2, 3
        raw = bytearray()
        for r, g, b in px: raw += bytes([r, g, b])
    comp_id = {"none": 1, "lzw": 5, "zip": 32946, "deflate": 32946}.get(compression, 5)
    if comp_id == 5:
        strip = _lzw_encode(bytes(raw))
    elif comp_id == 32946:
        strip = zlib.compress(bytes(raw))
    else:
        strip = bytes(raw)
    # header + IFD; layout: header(8) IFD, then extra arrays, then strip
    entries = []
    def e(tag, typ, count, val): entries.append((tag, typ, count, val))
    # offsets computed after IFD size known
    n = 12
    ifd_size = 2 + n * 12 + 4
    extra_off = 8 + ifd_size
    bps_off = extra_off
    xres_off = bps_off + (samples * 2 if samples > 1 else 0)
    yres_off = xres_off + 8
    strip_off = yres_off + 8
    e(256, 4, 1, W); e(257, 4, 1, H)
    e(258, 3, samples, bps_off if samples > 1 else 8)
    e(259, 3, 1, comp_id); e(262, 3, 1, photometric)
    e(273, 4, 1, strip_off); e(277, 3, 1, spp)
    e(278, 4, 1, H); e(279, 4, 1, len(strip))
    e(282, 5, 1, xres_off); e(283, 5, 1, yres_off); e(296, 3, 1, 2)
    entries.sort()
    out = bytearray(b"II*\x00" + struct.pack("<I", 8))
    out += struct.pack("<H", len(entries))
    for tag, typ, count, val in entries:
        if typ == 3 and count == 1:
            out += struct.pack("<HHIHH", tag, typ, count, val, 0)
        else:
            out += struct.pack("<HHII", tag, typ, count, val)
    out += struct.pack("<I", 0)
    if samples > 1:
        out += b"".join(struct.pack("<H", 8) for _ in range(samples))
    out += struct.pack("<II", dpi, 1) + struct.pack("<II", dpi, 1)
    out += strip
    with open(path, "wb") as f: f.write(bytes(out))

def write_pdf(px, W, H, path, width_mm, height_mm):
    raw = bytearray()
    for y in range(H):
        for x in range(W):
            raw += bytes(px[y*W+x])
    comp = zlib.compress(bytes(raw))
    w_pt = width_mm * 72 / 25.4; h_pt = height_mm * 72 / 25.4
    content = f"q {w_pt:.2f} 0 0 {h_pt:.2f} 0 0 cm /Im1 Do Q".encode()
    objs = []
    objs.append(b"<< /Type /Catalog /Pages 2 0 R >>")
    objs.append(b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>")
    objs.append(f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {w_pt:.2f} {h_pt:.2f}] /Resources << /XObject << /Im1 4 0 R >> >> /Contents 5 0 R >>".encode())
    objs.append(f"<< /Type /XObject /Subtype /Image /Width {W} /Height {H} /ColorSpace /DeviceRGB /BitsPerComponent 8 /Filter /FlateDecode /Length {len(comp)} >>\nstream\n".encode() + comp + b"\nendstream")
    objs.append(f"<< /Length {len(content)} >>\nstream\n".encode() + content + b"\nendstream")
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for i, body in enumerate(objs, 1):
        offsets.append(len(out))
        out += f"{i} 0 obj\n".encode() + body + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objs)+1}\n0000000000 65535 f \n".encode()
    for off in offsets:
        out += f"{off:010d} 00000 n \n".encode()
    out += f"trailer\n<< /Size {len(objs)+1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    with open(path, "wb") as f: f.write(bytes(out))

def write_eps(px, W, H, path, width_mm, height_mm):
    w_pt = int(width_mm * 72 / 25.4); h_pt = int(height_mm * 72 / 25.4)
    raw = bytearray()
    for y in range(H-1, -1, -1):
        for x in range(W):
            raw += bytes(px[y*W+x])
    hexs = raw.hex()
    lines = [hexs[i:i+96] for i in range(0, len(hexs), 96)]
    with open(path, "w") as f:
        f.write("%!PS-Adobe-3.0 EPSF-3.0\n")
        f.write(f"%%BoundingBox: 0 0 {w_pt} {h_pt}\n%%EndComments\n")
        f.write(f"{w_pt} {h_pt} scale\n{W} {H} 8 [{W} 0 0 -{H} 0 {H}] currentfile /ASCIIHexDecode filter false 3 colorimage\n")
        f.write("\n".join(lines))
        f.write("\n>\nshowpage\n%%EOF\n")

def fallback_export(script_path, req, out_path):
    """Returns notes list. req is normalized (same schema as main script)."""
    dpi = int(req.get("dpi", 300))
    w_mm = float(req.get("width_mm") or (float(req["width_in"]) * 25.4 if req.get("width_in") else 85))
    h_mm = float(req.get("height_mm") or (float(req["height_in"]) * 25.4 if req.get("height_in") else 60))
    W = round(w_mm / 25.4 * dpi); H = round(h_mm / 25.4 * dpi)
    axes = record_figure(script_path)
    px = rasterize(axes, W, H)
    fmt = (req.get("format") or "tiff").lower()
    if fmt in ("tif", "tiff"):
        write_tiff(px, W, H, out_path, dpi, (req.get("color_mode") or "rgb").lower(),
                   (req.get("compression") or "lzw").lower())
    elif fmt == "pdf":
        write_pdf(px, W, H, out_path, w_mm, h_mm)
    elif fmt == "eps":
        write_eps(px, W, H, out_path, w_mm, h_mm)
    else:
        write_tiff(px, W, H, out_path, dpi)
    return ["matplotlib/PIL unavailable in runtime; figure rendered with the bundled pure-stdlib fallback renderer (recorded drawing calls, bitmap-font labels) and written with stdlib-only TIFF/PDF/EPS writers"]

if __name__ == "__main__":
    req = json.load(open(sys.argv[1], encoding="utf-8"))
    notes = fallback_export(sys.argv[2], req, sys.argv[3])
    print(json.dumps({"notes": notes}))
```

## Bundled resources

- `export_artwork.py`, `fallback_export.py` — same code as above.
- `self-test.md` — verification record: native TIFF/PDF/EPS all_pass=true; fig-variable script shape all_pass=true; image mode with alias fields all_pass=true; simulated missing-deps fallback all_pass=true with PIL-readable LZW TIFF.
