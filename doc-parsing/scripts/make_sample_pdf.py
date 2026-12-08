#!/usr/bin/env python3
"""Build a minimal two-page, two-column PDF (stdlib only) for testing
pdf_text_extract.py. Text is written with Tm positioning and
FlateDecode-compressed content streams, like a real typeset paper.

Usage: make_sample_pdf.py OUTPUT.pdf
"""
import sys
import zlib


def esc(s):
    return s.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def text_block(x, y, size, lines, leading=13):
    ops = [f"BT /F1 {size} Tf 1 0 0 1 {x} {y} Tm {leading} TL"]
    for i, ln in enumerate(lines):
        if i:
            ops.append("T*")
        ops.append(f"({esc(ln)}) Tj")
    ops.append("ET")
    return "\n".join(ops)


def page_stream(blocks):
    return zlib.compress("\n".join(blocks).encode("latin-1"))


def build(path):
    p1 = page_stream([
        text_block(72, 750, 8, ["J. Synthetic Catalysis 12 (2026)"]),
        text_block(150, 715, 15, ["Visible-Light Activity of N-TiO2"]),
        text_block(72, 680, 10, [
            "LEFT one: titania is a common",
            "photocatalyst whose wide band",
            "gap limits visible-light use."]),
        text_block(320, 680, 10, [
            "RIGHT one: the doped catalyst",
            "removed 92% of the dye in",
            "120 min at pH 7.0."]),
        text_block(300, 40, 8, ["101"]),
    ])
    p2 = page_stream([
        text_block(72, 750, 8, ["J. Synthetic Catalysis 12 (2026)"]),
        text_block(72, 700, 10, [
            "Page two: stability over five cycles",
            "remained above 88% removal."]),
        text_block(300, 40, 8, ["102"]),
    ])
    objs = []
    objs.append(b"<< /Type /Catalog /Pages 2 0 R >>")
    objs.append(b"<< /Type /Pages /Kids [3 0 R 4 0 R] /Count 2 >>")
    objs.append(b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
                b"/Contents 5 0 R /Resources << /Font << /F1 7 0 R >> >> >>")
    objs.append(b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
                b"/Contents 6 0 R /Resources << /Font << /F1 7 0 R >> >> >>")
    objs.append(b"<< /Length %d /Filter /FlateDecode >>\nstream\n%s\nendstream"
                % (len(p1), p1))
    objs.append(b"<< /Length %d /Filter /FlateDecode >>\nstream\n%s\nendstream"
                % (len(p2), p2))
    objs.append(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for i, body in enumerate(objs, start=1):
        offsets.append(len(out))
        out += b"%d 0 obj\n%s\nendobj\n" % (i, body)
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1)
    for off in offsets:
        out += b"%010d 00000 n \n" % off
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (
        len(objs) + 1, xref)
    with open(path, "wb") as f:
        f.write(out)
    print(f"wrote {path} ({len(out)} bytes)")


if __name__ == "__main__":
    build(sys.argv[1] if len(sys.argv) > 1 else "sample.pdf")
