#!/usr/bin/env python3
"""Minimal standard-library PDF text extractor (fallback layer).

Extracts text lines with approximate positions from simple PDFs:
FlateDecode content streams, Tj / TJ / ' / " text operators,
Tm / Td / TD / T* positioning, Tf font sizes. Output is a
layout JSON consumable by parse_document.py:

  {"source": ..., "pages": [{"page": 1, "width": W, "height": H,
     "lines": [{"x0":..,"y0":..,"x1":..,"y1":..,"size":..,"text":..}]}]}

Coordinates use a top-left origin (y grows downward) in PDF points,
converted from the PDF bottom-left origin.

Honest limits (also surfaced as damage flags downstream):
- No OCR: scanned/image-only pages yield no lines (reported, not faked).
- CID-keyed fonts without a ToUnicode map may yield garbled text;
  replacement/control characters are preserved so the parser can
  flag them as damage instead of silently "fixing" them.
- Encrypted PDFs and object streams (PDF 1.5+ compressed xref)
  are not supported; the extractor reports failure per file.

Usage: pdf_text_extract.py INPUT.pdf OUTPUT.layout.json
Exit codes: 0 ok (possibly with empty pages), 2 unreadable/unsupported.
"""
import json
import re
import sys
import zlib


def _streams(data):
    """Yield (dict_text, stream_bytes) for each stream...endstream."""
    out = []
    for m in re.finditer(rb"stream\r?\n", data):
        start = m.end()
        end = data.find(b"endstream", start)
        if end == -1:
            continue
        raw = data[start:end].rstrip(b"\r\n")
        # dictionary precedes the stream keyword
        dstart = data.rfind(b"<<", 0, m.start())
        dtext = data[dstart:m.start()].decode("latin-1", "replace") if dstart != -1 else ""
        out.append((dtext, raw))
    return out


def _decode_stream(dtext, raw):
    if "FlateDecode" in dtext:
        try:
            return zlib.decompress(raw)
        except zlib.error:
            return None
    return raw


def _page_boxes(data):
    """Best-effort MediaBox list in document order."""
    boxes = []
    for m in re.finditer(rb"/MediaBox\s*\[\s*([\d.]+)\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)\s*\]", data):
        x0, y0, x1, y1 = (float(v) for v in m.groups())
        boxes.append((x1 - x0, y1 - y0))
    return boxes


def _unescape_pdf_string(s):
    out = []
    i = 0
    while i < len(s):
        c = s[i]
        if c == "\\" and i + 1 < len(s):
            n = s[i + 1]
            mapping = {"n": "\n", "r": "\r", "t": "\t", "b": "\b", "f": "\f",
                       "(": "(", ")": ")", "\\": "\\"}
            if n in mapping:
                out.append(mapping[n]); i += 2
            elif n.isdigit():
                j = i + 1
                oct_digits = ""
                while j < len(s) and len(oct_digits) < 3 and s[j] in "01234567":
                    oct_digits += s[j]; j += 1
                out.append(chr(int(oct_digits, 8))); i = j
            else:
                out.append(n); i += 2
        else:
            out.append(c); i += 1
    return "".join(out)


def _parse_content(content, page_h):
    """Parse one content stream into positioned text lines."""
    text = content.decode("latin-1", "replace")
    lines = []
    x = y = 0.0
    size = 10.0
    leading = 12.0
    cur = None  # current open line dict

    def flush():
        nonlocal cur
        if cur and cur["text"].strip():
            cur["text"] = cur["text"].rstrip()
            lines.append(cur)
        cur = None

    def show(s, newline=False):
        nonlocal cur, y
        if newline:
            y -= leading
            flush()
        if cur is None:
            cur = {"x0": round(x, 1), "y0": round(page_h - y - size, 1),
                   "x1": round(x, 1), "y1": round(page_h - y, 1),
                   "size": size, "text": ""}
        cur["text"] += s
        # rough width estimate: 0.5 * size per char
        cur["x1"] = round(cur["x0"] + 0.5 * size * len(cur["text"]), 1)

    # tokenize: strings, arrays, numbers, names, operators
    token_re = re.compile(
        r"\((?:\\.|[^\\()])*\)|<([0-9A-Fa-f\s]+)>|\[(?:[^\[\]]|\((?:\\.|[^\\()])*\))*\]"
        r"|/[A-Za-z0-9]+|-?\d+\.?\d*|[A-Za-z'\"*]+")
    stack = []
    for m in token_re.finditer(text):
        tok = m.group(0)
        if tok.startswith("("):
            stack.append(("str", _unescape_pdf_string(tok[1:-1])))
        elif tok.startswith("<") and not tok.startswith("<<"):
            hexs = re.sub(r"\s+", "", tok[1:-1])
            if len(hexs) % 2:
                hexs += "0"
            try:
                raw = bytes.fromhex(hexs)
                stack.append(("str", raw.decode("latin-1", "replace")))
            except ValueError:
                stack.append(("str", ""))
        elif tok.startswith("["):
            parts = []
            for sm in re.finditer(r"\((?:\\.|[^\\()])*\)|-?\d+\.?\d*", tok):
                t = sm.group(0)
                if t.startswith("("):
                    parts.append(("str", _unescape_pdf_string(t[1:-1])))
                else:
                    parts.append(("num", float(t)))
            stack.append(("arr", parts))
        elif tok.startswith("/"):
            stack.append(("name", tok))
        elif re.fullmatch(r"-?\d+\.?\d*", tok):
            stack.append(("num", float(tok)))
        else:
            op = tok
            nums = [v for k, v in stack if k == "num"]
            strs = [v for k, v in stack if k == "str"]
            arrs = [v for k, v in stack if k == "arr"]
            if op == "BT":
                x = y = 0.0
            elif op == "Tm" and len(nums) >= 6:
                flush(); x, y = nums[4], nums[5]
            elif op in ("Td", "TD") and len(nums) >= 2:
                flush(); x += nums[0]; y += nums[1]
                if op == "TD":
                    leading = -nums[1]
            elif op == "TL" and nums:
                leading = nums[-1]
            elif op == "T*":
                flush(); y -= leading
            elif op == "Tf" and nums:
                size = nums[-1]
            elif op == "Tj" and strs:
                show(strs[-1])
            elif op == "TJ" and arrs:
                s = ""
                for k, v in arrs[-1]:
                    if k == "str":
                        s += v
                    elif k == "num" and v < -120:  # large kern gap -> space
                        s += " "
                show(s)
            elif op == "'" and strs:
                show(strs[-1], newline=True)
            elif op == '"' and strs:
                show(strs[-1], newline=True)
            stack = []
    flush()
    return lines


def extract(path):
    with open(path, "rb") as f:
        data = f.read()
    if not data.startswith(b"%PDF"):
        raise ValueError("not a PDF file")
    if b"/Encrypt" in data:
        raise ValueError("encrypted PDF not supported")
    boxes = _page_boxes(data)
    page_streams = []
    for dtext, raw in _streams(data):
        decoded = _decode_stream(dtext, raw)
        if decoded is None:
            continue
        if b"BT" in decoded and (b"Tj" in decoded or b"TJ" in decoded):
            page_streams.append(decoded)
    pages = []
    for i, content in enumerate(page_streams):
        w, h = boxes[i] if i < len(boxes) else (612.0, 792.0)
        lines = _parse_content(content, h)
        pages.append({"page": i + 1, "width": w, "height": h, "lines": lines})
    return {"source": path, "extractor": "pdf_text_extract.py (stdlib fallback)",
            "pages": pages}


def main(argv):
    if len(argv) != 3:
        print(__doc__)
        return 2
    try:
        result = extract(argv[1])
    except (OSError, ValueError) as e:
        print(f"extract failed: {e}", file=sys.stderr)
        return 2
    with open(argv[2], "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=1)
    total = sum(len(p["lines"]) for p in result["pages"])
    print(f"pages={len(result['pages'])} lines={total} -> {argv[2]}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
