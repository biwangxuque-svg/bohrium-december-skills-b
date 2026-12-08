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
