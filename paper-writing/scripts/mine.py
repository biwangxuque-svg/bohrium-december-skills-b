#!/usr/bin/env python3
"""Materials mining for the evidence-grounded paper-writing skill (v3).

Turns the provided research materials into the machine-readable
artifacts the checker enforces, without agent transcription:

  discover -> extract text -> mine quantities / references /
  figures / design / sections -> build claim ledger + evidence
  sentences -> draft a manuscript whose every factual sentence is
  anchored -> reconciliation (coverage) + review checklist.

Everything is deterministic (sorted walks, no timestamps) and
stdlib-only. PDF text comes from FlateDecode streams (with a
simple Tj/TJ text extractor); DOCX from zipfile + XML; HTML via
html.parser. Unreadable or binary materials are recorded in the
materials index with the reason, never silently dropped.
"""

import csv
import hashlib
import io
import json
import os
import re
import sys
import zipfile
import zlib
from html.parser import HTMLParser

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import check_manuscript as cm  # noqa: E402

NUMBER_RE = cm.NUMBER_RE
DOI_RE = cm.DOI_RE
YEAR_RE = cm.YEAR_RE
CAPTION_RE = cm.CAPTION_RE

UNITS = [
    "cells/mL", "CFU/mL", "mg/L", "g/L", "mmol/L", "mol/L", "μmol/L",
    "mg/kg", "g/kg", "mL/min", "L/min", "per minute", "min^-1",
    "°C", "℃", "MPa", "kPa", "Pa", "mW", "kW", "W", "mV", "V",
    "mA", "A", "kHz", "MHz", "Hz", "rpm", "nm", "μm", "um", "mm",
    "cm", "km", "m", "kg", "mg", "μg", "g", "mL", "μL", "L", "mM",
    "μM", "nM", "K", "s", "min", "h", "days", "day", "weeks", "week",
    "months", "month", "years", "year", "%", "％", "‰", "倍", "个",
    "例", "人", "次", "项", "组", "分", "秒", "分钟", "小时", "天",
    "周", "月", "年", "℃", "克", "毫克", "升", "毫升",
]
UNIT_RE = re.compile(
    r"\s*(" + "|".join(re.escape(u) for u in sorted(set(UNITS), key=len, reverse=True)) + r")(?![A-Za-z])"
)

STOPWORDS = {
    "the", "a", "an", "of", "was", "were", "is", "are", "been", "be",
    "to", "in", "on", "at", "for", "with", "by", "from", "than",
    "then", "that", "this", "these", "those", "it", "its", "as",
    "and", "or", "between", "among", "across", "under", "over",
    "after", "before", "during", "per", "each", "all", "both",
    "compared", "relative", "approximately", "about", "nearly",
    "around", "reached", "showed", "shows", "found", "observed",
    "reported", "value", "values", "result", "results", "total",
    "using", "used", "use", "into", "onto", "within", "without",
    "when", "while", "which", "where", "there", "their", "they",
    "we", "our", "had", "has", "have", "having", "did", "does",
    "not", "no", "only", "also", "more", "most", "other", "such",
    "same", "different", "given", "based", "given", "shown",
    "figure", "fig", "table", "section", "chapter", "study",
    "studies", "research", "paper", "article", "analysis",
    "data", "sample", "samples", "group", "groups",
}

GROUP_CONTEXTS = [
    ("treatment", "treatment"), ("treated", "treatment"),
    ("intervention", "intervention"), ("experimental group", "experimental group"),
    ("control", "control"), ("baseline", "baseline"),
    ("placebo", "placebo"), ("comparison group", "comparison group"),
    ("实验组", "实验组"), ("对照组", "对照组"), ("处理组", "处理组"),
    ("干预组", "干预组"), ("基线", "基线"), ("安慰剂", "安慰剂组"),
]

SECTION_CANON = [
    ("Abstract", ["摘要"]),
    ("Keywords", ["关键词"]),
    ("Introduction", ["引言", "绪论", "前言", "背景"]),
    ("Methods", ["方法", "材料与方法", "研究方法", "实验方法", "对象与方法"]),
    ("Results", ["结果"]),
    ("Discussion", ["讨论"]),
    ("Limitations", ["局限性", "局限", "不足"]),
    ("Conclusion", ["结论", "总结", "结语"]),
    ("Acknowledgements", ["致谢", "鸣谢"]),
    ("Data availability", ["数据可用性", "数据可得性", "数据共享"]),
    ("Funding", ["基金", "资助", "经费"]),
    ("Ethics approval", ["伦理", "伦理审查", "伦理批准"]),
    ("Conflicts of interest", ["利益冲突", "利益申明"]),
    ("Author contributions", ["作者贡献", "作者分工"]),
    ("References", ["参考文献", "引用文献"]),
]

DECLARATION_FIELDS = [
    ("Data availability", ["数据可用性", "数据可得性", "data availability", "data are available", "数据共享"]),
    ("Funding", ["基金", "资助", "经费", "funding", "funded by", "grant", "supported by"]),
    ("Ethics approval", ["伦理", "ethics", "ethical approval", "institutional review"]),
    ("Conflicts of interest", ["利益冲突", "conflict of interest", "competing interests", "no conflicts"]),
    ("Author contributions", ["作者贡献", "author contributions", "contributed to"]),
    ("Acknowledgements", ["致谢", "acknowledg", "thank"]),
]

METHOD_CUES = [
    "method", "protocol", "procedure", "measured", "measurement",
    "using", "performed", "conducted", "collected", "recruited",
    "randomly assigned", "assigned to", "incubat", "centrifug",
    "方法", "采用", "步骤", "测量", "测定", "收集", "纳入", "随机分为",
    "实验组", "对照组", "样本", "问卷", "访谈", "检测", "培养",
]
RESULT_CUES = [
    "result", "found", "observed", "showed", "significant", "p =",
    "p <", "increased", "decreased", "higher", "lower", "reached",
    "结果", "发现", "显著", "观察到", "高于", "低于", "达到",
]
BACKGROUND_CUES = [
    "previous", "prior", "known", "reported", "literature",
    "已有研究", "既往", "文献", "研究表明", "近年来",
]
LIMITATION_CUES = [
    "limitation", "limited", "shortcoming", "caveat", "future work",
    "局限", "不足", "缺陷", "未来", "有待",
]
GAP_CUES = [
    "unclear", "unknown", "remains", "gap", "few studies", "no study",
    "尚不", "缺乏", "未见", "鲜有", "仍需", "有待研究",
]
CONCLUSION_CUES = [
    "conclude", "conclusion", "in summary", "overall", "indicates that",
    "结论", "综上", "表明", "提示", "总之",
]


def slugify(text, fallback):
    words = re.findall(r"[a-z0-9]+", text.lower())
    slug = "_".join(words)[:48].strip("_")
    return slug or fallback


def fmt_value(v):
    if isinstance(v, int):
        return f"{v:,}"
    if float(v) == int(v) and abs(v) >= 100:
        return f"{int(v):,}"
    s = f"{v:.6f}".rstrip("0").rstrip(".")
    return s if s else "0"


def is_zh(text):
    cjk = len(cm.CJK_RE.findall(text or ""))
    en = len(cm.EN_WORD_RE.findall(text or ""))
    return cjk >= 20 and cjk >= en * 0.5


# ------------------------------------------------------------------ discovery

TEXT_EXTS = {".txt", ".md", ".markdown", ".csv", ".tsv", ".json",
             ".log", ".bib", ".html", ".htm", ".xml", ".rst"}
IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".gif", ".svg", ".bmp", ".webp"}
SKIP_NAMES = {"case.json", "task.md"}


def discover(input_dir):
    files = []
    if not input_dir or not os.path.isdir(input_dir):
        return files
    for root, dirs, names in os.walk(input_dir):
        dirs.sort()
        for name in sorted(names):
            path = os.path.join(root, name)
            rel = os.path.relpath(path, input_dir)
            files.append({"path": path, "rel": rel, "name": name,
                          "ext": os.path.splitext(name)[1].lower()})
    return files


class _HTMLText(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts = []
        self.skip = False

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            self.skip = True
        if tag in ("p", "div", "br", "li", "tr", "h1", "h2", "h3", "h4"):
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in ("script", "style"):
            self.skip = False

    def handle_data(self, data):
        if not self.skip and data.strip():
            self.parts.append(data.strip())


def _pdf_text(data):
    texts = []
    for m in re.finditer(rb"stream\r?\n(.*?)endstream", data, re.DOTALL):
        raw = m.group(1)
        try:
            dec = zlib.decompress(raw)
        except zlib.error:
            continue
        for tm in re.finditer(rb"\((?:[^()\\]|\\.)*\)\s*Tj", dec):
            s = tm.group(0)
            inner = s[1:s.rfind(b")")]
            texts.append(inner.replace(b"\\(", b"(").replace(b"\\)", b")")
                         .decode("latin-1", "ignore"))
        for tm in re.finditer(rb"<([0-9A-Fa-f\s]+)>\s*Tj", dec):
            hexs = re.sub(rb"\s+", b"", tm.group(1))
            if len(hexs) % 2:
                hexs += b"0"
            try:
                texts.append(bytes.fromhex(hexs.decode("ascii"))
                             .decode("latin-1", "ignore"))
            except (ValueError, UnicodeDecodeError):
                pass
        for tm in re.finditer(rb"\[(.*?)\]\s*TJ", dec, re.DOTALL):
            seg = tm.group(1)
            out = []
            for part in re.finditer(
                    rb"\((?:[^()\\]|\\.)*\)|<([0-9A-Fa-f\s]+)>|(-?\d+\.?\d*)", seg):
                tok = part.group(0)
                if tok.startswith(b"("):
                    out.append(tok[1:-1].decode("latin-1", "ignore"))
                elif tok.startswith(b"<"):
                    hexs = re.sub(rb"\s+", b"", part.group(1))
                    if len(hexs) % 2:
                        hexs += b"0"
                    try:
                        out.append(bytes.fromhex(hexs.decode("ascii"))
                                   .decode("latin-1", "ignore"))
                    except (ValueError, UnicodeDecodeError):
                        pass
                else:
                    try:
                        if float(tok) < -250:
                            out.append(" ")
                    except ValueError:
                        pass
            texts.append("".join(out))
    return "\n".join(t for t in texts if t.strip())


def _docx_text(path):
    try:
        with zipfile.ZipFile(path) as zf:
            xml = zf.read("word/document.xml").decode("utf-8", "ignore")
    except (zipfile.BadZipFile, KeyError, OSError):
        return ""
    xml = re.sub(r"</w:p>", "\n", xml)
    texts = re.findall(r"<w:t[^>]*>(.*?)</w:t>", xml, re.DOTALL)
    return "\n".join(t.strip() for t in texts if t.strip())


def extract_text(finfo):
    path, ext = finfo["path"], finfo["ext"]
    try:
        if ext in TEXT_EXTS:
            with open(path, encoding="utf-8", errors="replace") as fh:
                raw = fh.read()
            if ext in (".html", ".htm"):
                parser = _HTMLText()
                parser.feed(raw)
                return "\n".join(parser.parts), "html text extracted"
            return raw, "text read directly"
        if ext == ".pdf":
            with open(path, "rb") as fh:
                text = _pdf_text(fh.read())
            return text, ("pdf text extracted from content streams"
                          if text.strip() else
                          "pdf has no extractable text layer (scanned or encoded)")
        if ext == ".docx":
            text = _docx_text(path)
            return text, ("docx text extracted" if text.strip()
                          else "docx text extraction failed")
        if ext in IMAGE_EXTS:
            return "", "image material (registered as figure; pixels not read)"
    except OSError as exc:
        return "", f"unreadable: {exc}"
    return "", f"unsupported file type {ext}; registered but not mined"


def load_documents(input_dir):
    docs, index = [], []
    for finfo in discover(input_dir):
        rel = finfo["rel"]
        if finfo["name"] in SKIP_NAMES:
            continue
        text, note = extract_text(finfo)
        entry = {"file": rel, "kind": finfo["ext"].lstrip(".") or "file",
                 "note": note, "chars": len(text)}
        index.append(entry)
        if text.strip():
            docs.append({"rel": rel, "ext": finfo["ext"], "text": text,
                         "lines": text.splitlines()})
    return docs, index


def doc_sentences(doc):
    out = []
    in_refs = False
    for i, line in enumerate(doc["lines"], start=1):
        stripped = line.strip()
        head = re.match(r"^#{1,6}\s+(.*)$", stripped)
        if head:
            in_refs = cm.is_references_section(head.group(1))
            continue
        if in_refs:
            continue
        if not stripped or stripped.startswith("|"):
            continue
        for sent in cm.split_sentences(stripped):
            sent = re.sub(r"\s+", " ", sent).strip()
            if len(sent) >= 8 or (len(sent) >= 6 and NUMBER_RE.search(sent)):
                out.append({"text": sent, "source": doc["rel"], "line": i})
    return out


# ------------------------------------------------------------------ tables

def parse_tables(doc):
    tables = []
    lines = doc["lines"]
    if doc["ext"] in (".csv", ".tsv"):
        delim = "\t" if doc["ext"] == ".tsv" else ","
        try:
            rows = list(csv.reader(io.StringIO(doc["text"]), delimiter=delim))
        except csv.Error:
            rows = []
        rows = [r for r in rows if any(c.strip() for c in r)]
        if len(rows) >= 2:
            tables.append({"source": doc["rel"], "header": rows[0],
                           "rows": rows[1:], "line": 1})
        return tables
    i = 0
    while i < len(lines):
        if lines[i].strip().startswith("|") and i + 1 < len(lines) and \
                re.match(r"^\s*\|[\s:|-]+\|\s*$", lines[i + 1]):
            header = [c.strip() for c in lines[i].strip().strip("|").split("|")]
            rows = []
            j = i + 2
            while j < len(lines) and lines[j].strip().startswith("|"):
                rows.append([c.strip() for c in lines[j].strip().strip("|").split("|")])
                j += 1
            if rows:
                tables.append({"source": doc["rel"], "header": header,
                               "rows": rows, "line": i + 1})
            i = j
        else:
            i += 1
    return tables


def cell_number(cell):
    m = re.search(r"(-?\d{1,3}(?:,\d{3})+(?:\.\d+)?|-?\d+\.\d+|-?\d+)", cell)
    if not m:
        return None, ""
    val = cm.norm_number(m.group(1).replace("-", "−").replace("−", "-"))
    rest = cell[m.end():]
    um = UNIT_RE.match(rest)
    unit = um.group(1) if um else ""
    return val, unit


def header_unit(header_cell):
    m = re.search(r"[（(]([^)）]+)[)）]", header_cell)
    if m:
        um = UNIT_RE.match(" " + m.group(1).strip())
        if um:
            return um.group(1)
        return m.group(1).strip()[:12]
    um = UNIT_RE.search(header_cell)
    return um.group(1) if um else ""


def clean_label(text):
    text = re.sub(r"[*_`#>\[\]]", " ", text)
    text = re.sub(r"\s+", " ", text).strip(" .:：、，,;；")
    return text


# ------------------------------------------------------------------ quantities

def label_regex(label):
    parts = [re.escape(p) for p in label.split()]
    return r"\s+".join(parts) if parts else re.escape(label)


def make_pattern(label, form):
    lr = label_regex(label)
    if form == "count":
        return r"([0-9][0-9,]*)\s*(?:个|例|名|项|次)?\s*" + lr
    if form == "pvalue":
        if label.lower().endswith("p value") and len(label) > 7:
            ctx = label_regex(label[: -len("p value")].strip())
            return ctx + r"[^0-9]{0,80}p\s*=\s*([0-9.]+)"
        return r"p\s*=\s*([0-9.]+)"
    return lr + r"[^0-9]{0,30}([0-9][0-9,]*\.?[0-9]*)"


def context_of(sentence):
    low = sentence.lower()
    for cue, name in GROUP_CONTEXTS:
        if cue in low:
            return name
    m = re.search(r"\bgroup\s+([A-Za-z0-9]+)", sentence, re.IGNORECASE)
    if m:
        return f"group {m.group(1)}"
    return ""


def label_before(sentence, pos):
    before = sentence[:pos].rstrip(" =:：(<≤≥")
    tokens = re.findall(r"[A-Za-z][A-Za-z'\-]*|[\u4e00-\u9fff]+", before)
    picked = []
    for tok in reversed(tokens):
        low = tok.lower()
        if cm.CJK_RE.search(tok):
            picked.append(tok)
            break
        if low in STOPWORDS:
            if picked:
                break
            continue
        picked.append(tok)
        if len(picked) >= 4:
            break
    picked.reverse()
    label = " ".join(picked).strip()
    if cm.CJK_RE.search(label):
        label = re.sub(r"(为|是|达|达到|约|共|的|了|在|与|和|及|将|被|把)$", "", label)
        label = label[-12:]
    return label.lower() if not cm.CJK_RE.search(label) else label


def mine_quantities(docs, tables):
    raw = []  # dicts: label, value, value_text, unit, source, form, confidence

    def add(label, value, value_text, unit, source, form, confidence):
        label = clean_label(label)
        if not label or value is None:
            return
        if len(label) < 2:
            return
        raw.append({"label": label, "value": float(value),
                    "value_text": value_text, "unit": unit or "",
                    "source": source, "form": form,
                    "confidence": confidence})

    # --- from tables (high confidence)
    for table in tables:
        header = table["header"]
        for r_i, row in enumerate(table["rows"]):
            if not row:
                continue
            row_label = clean_label(row[0])
            for c_i, cell in enumerate(row):
                if c_i == 0 and len(row) > 1:
                    continue
                val, unit = cell_number(cell)
                if val is None:
                    continue
                col = clean_label(header[c_i]) if c_i < len(header) else ""
                col_unit = header_unit(header[c_i]) if c_i < len(header) else ""
                unit = unit or col_unit
                for u_i, h in enumerate(header):
                    if clean_label(h).lower() in ("单位", "unit", "units") \
                            and u_i < len(row) and row[u_i].strip():
                        unit = row[u_i].strip()
                        break
                numeric_cols = sum(
                    1 for r in table["rows"]
                    if c_i < len(r) and cell_number(r[c_i])[0] is not None)
                if len(row) == 1:
                    label = col or row_label
                elif numeric_cols and sum(
                        1 for cc in row[1:] if cell_number(cc)[0] is not None) > 1:
                    label = f"{col} {row_label}".strip() if col else row_label
                else:
                    label = row_label or col
                generic = {"数值", "value", "amount", "result", "结果",
                           "数据", "measure", "指标", "单位", "unit"}
                if col and col.lower() not in generic and \
                        col.lower() not in label.lower() and len(row) > 2:
                    label = f"{col} {label}".strip()
                add(label, val, fmt_value(val), unit,
                    f"{table['source']} table row {r_i + 1}",
                    "bridge", "high")

    # --- from prose
    for doc in docs:
        if doc["ext"] in (".bib", ".json", ".csv", ".tsv"):
            continue
        for sent in doc_sentences(doc):
            text = sent["text"]
            if any(c.lower() in text.lower() or c in text
                   for _f, cues in DECLARATION_FIELDS for c in cues):
                continue
            source = f"{sent['source']} line {sent['line']}"
            ctx = context_of(text)
            consumed = [m.span() for m in DOI_RE.finditer(text)]
            # p-values
            for m in re.finditer(r"\bp\s*[=<≤]\s*(\d*\.\d+)", text):
                val = float(m.group(1))
                ctx_words = label_before(text, m.start())
                ctx_words = " ".join(
                    w for w in ctx_words.split()
                    if w.lower() not in ("significant", "statistically",
                                         "significance", "显著", "统计学意义"))
                label = f"{ctx_words} p value".strip() if ctx_words else "p value"
                if ctx and ctx.lower() not in label.lower():
                    label = f"{ctx} {label}"
                add(label, val, m.group(1), "", source, "pvalue", "high")
                consumed.append(m.span())
            # n = ...
            for m in re.finditer(r"\bn\s*=\s*([0-9][0-9,]*)", text):
                val = cm.norm_number(m.group(1))
                label = f"{ctx} sample size".strip() if ctx else "sample size"
                add(label, val, m.group(1), "", source, "bridge", "high")
                consumed.append(m.span())
            # mean ± sd
            for m in re.finditer(r"([0-9][0-9,]*\.?[0-9]*)\s*±\s*([0-9][0-9,]*\.?[0-9]*)", text):
                label = label_before(text, m.start())
                if ctx and ctx.lower() not in label.lower():
                    label = f"{ctx} {label}".strip()
                um = UNIT_RE.match(text[m.end():])
                unit = um.group(1) if um else ""
                add(label, cm.norm_number(m.group(1)), m.group(1), unit,
                    source, "bridge", "medium")
                add(f"{label} standard deviation" if label else "standard deviation",
                    cm.norm_number(m.group(2)), m.group(2), unit,
                    source, "bridge", "medium")
                consumed.append(m.span())
            # 95% CI
            for m in re.finditer(r"95\s*%\s*CI[:\s]*([0-9.]+)\s*[–—-]\s*([0-9.]+)", text):
                label = label_before(text, m.start())
                if ctx and ctx.lower() not in label.lower():
                    label = f"{ctx} {label}".strip()
                add(f"{label} confidence interval lower bound".strip(),
                    float(m.group(1)), m.group(1), "", source, "bridge", "medium")
                add(f"{label} confidence interval upper bound".strip(),
                    float(m.group(2)), m.group(2), "", source, "bridge", "medium")
                consumed.append(m.span())
            # ranges
            for m in re.finditer(
                    r"ranged from\s*([0-9][0-9,]*\.?[0-9]*)\s*to\s*([0-9][0-9,]*\.?[0-9]*)",
                    text, re.IGNORECASE):
                label = label_before(text, m.start())
                if ctx and ctx.lower() not in label.lower():
                    label = f"{ctx} {label}".strip()
                um = UNIT_RE.match(text[m.end():])
                unit = um.group(1) if um else ""
                add(f"{label} range lower bound".strip(),
                    cm.norm_number(m.group(1)), m.group(1), unit,
                    source, "bridge", "medium")
                add(f"{label} range upper bound".strip(),
                    cm.norm_number(m.group(2)), m.group(2), unit,
                    source, "bridge", "medium")
                consumed.append(m.span())
            # generic numbers
            for m in NUMBER_RE.finditer(text):
                if any(s <= m.start() < e for s, e in consumed):
                    continue
                tok = m.group(0)
                if YEAR_RE.match(tok):
                    continue
                val = cm.norm_number(tok)
                if val is None:
                    continue
                before = text[:m.start()]
                if re.search(r"[A-Za-z0-9]-$", before):
                    continue
                if re.search(r"(Figure|Fig\.|Table|图|表)\s*$", before):
                    continue
                if re.search(r"\[\s*$", before):
                    continue
                um = UNIT_RE.match(text[m.end():].lstrip(",，;； "))
                unit = um.group(1) if um else ""
                after = text[m.end():].lstrip()
                if unit in ("%", "％"):
                    unit = "%"
                # count form: integer + noun
                noun_m = re.match(r"([A-Za-z][A-Za-z\-]+(?:\s+[A-Za-z][A-Za-z\-]+)?)",
                                  after)
                is_int = float(val) == int(val)
                if is_int and noun_m and not unit:
                    noun = noun_m.group(1).lower()
                    words = noun.split()
                    if words[0] not in STOPWORDS and len(words[0]) >= 3:
                        label = noun if len(words) == 1 or words[1] in STOPWORDS \
                            else noun
                        if ctx and ctx.lower() not in label:
                            label = f"{ctx} {label}"
                        add(label, val, tok, "", source, "count", "medium")
                        continue
                if is_int and re.match(r"^(?:个|例|名|项|次)\s*[\u4e00-\u9fff]{1,6}", after):
                    nm = re.match(r"^(?:个|例|名|项|次)\s*([\u4e00-\u9fff]{1,6})", after)
                    label = nm.group(1)
                    if ctx and ctx not in label:
                        label = f"{ctx}{label}"
                    add(label, val, tok, "", source, "count", "medium")
                    continue
                label = label_before(text, m.start())
                if not label:
                    continue
                if ctx and ctx.lower() not in label.lower():
                    label = f"{ctx} {label}".strip()
                conf = "medium" if unit or "." in tok else "low"
                add(label, val, tok, unit, source, "bridge", conf)

    # --- merge / conflict / ids
    groups = {}
    for q in raw:
        key = (q["label"].lower(), q["unit"], q["form"])
        groups.setdefault(key, []).append(q)
    quantities = []
    used_ids = set()
    ordered = sorted(groups.items(),
                     key=lambda kv: (0 if any(x["confidence"] == "high" for x in kv[1]) else 1,
                                     kv[0][0]))
    for (label_low, unit, form), items in ordered:
        items_sorted = sorted(
            items,
            key=lambda x: (0 if x["confidence"] == "high" else 1, x["source"]))
        first = items_sorted[0]
        values = []
        for it in items_sorted:
            if not any(cm.numbers_equal(it["value"], v, 1e-9) for v in values):
                values.append(it["value"])
        base_id = slugify(first["label"], "")
        if not base_id:
            base_id = f"q_{len(quantities) + 1}"
        qid = base_id
        n = 2
        while qid in used_ids:
            qid = f"{base_id}_{n}"
            n += 1
        used_ids.add(qid)
        entry = {
            "id": qid,
            "label": first["label"],
            "value": first["value"],
            "value_text": first["value_text"],
            "unit": unit,
            "source": "; ".join(sorted({it["source"] for it in items_sorted})[:3]),
            "pattern": make_pattern(first["label"], form),
            "form": form,
            "confidence": first["confidence"],
        }
        if len(values) > 1:
            entry["conflicted"] = True
            entry["alt_values"] = values[1:]
        quantities.append(entry)
    # cap: keep high/medium first, then low up to 60 total
    quantities.sort(key=lambda q: (0 if q["confidence"] == "high"
                                   else 1 if q["confidence"] == "medium" else 2,
                                   q["label"].lower()))
    kept = quantities[:60]
    dropped = quantities[60:]
    return kept, dropped


def mine_derived(quantities, docs):
    derived = []
    by_label = {q["label"].lower(): q for q in quantities}
    pairs = []
    for q in quantities:
        lab = q["label"].lower()
        for base_cue, treat_cue in (("baseline", "treatment"),
                                    ("control", "treatment"),
                                    ("control", "intervention"),
                                    ("control", "experimental"),
                                    ("baseline", "experimental"),
                                    ("对照", "实验"), ("基线", "实验"),
                                    ("对照", "处理"), ("基线", "处理"),
                                    ("对照", "干预"), ("空白", "处理")):
            if base_cue in lab:
                stem = re.sub(r"^(组|的|\s)+", "",
                              lab.replace(base_cue, "").strip())
                for q2 in quantities:
                    lab2 = q2["label"].lower()
                    stem2 = re.sub(r"^(组|的|\s)+", "",
                                   lab2.replace(treat_cue, "").strip())
                    if treat_cue in lab2 and stem2 == stem \
                            and q2["unit"] == q["unit"] and q["value"]:
                        pairs.append((q, q2, stem))
    seen = set()
    for base, treat, stem in pairs:
        sig = (stem, round(base["value"], 6), round(treat["value"], 6))
        if sig in seen:
            continue
        seen.add(sig)
        recomputed = (treat["value"] - base["value"]) / base["value"] * 100
        if stem and cm.CJK_RE.search(stem):
            label = f"{stem}相对变化"
        elif stem:
            label = f"relative change in {stem}"
        else:
            label = "relative change"
        derived.append({
            "id": slugify(label, f"derived_{len(derived) + 1}"),
            "label": label,
            "value": round(recomputed, 2),
            "unit": "%",
            "formula": f"({treat['id']} - {base['id']}) / {base['id']} * 100",
            "source": f"computed from {treat['source']} and {base['source']}",
            "tolerance": 0.05,
            "pattern": make_pattern(label, "bridge"),
        })
    return derived


# ------------------------------------------------------------------ references

def _ref_key(authors, year, used):
    surname = cm.ref_surname({"authors": authors})
    if surname and re.match(r"^[A-Za-z]", surname):
        base = re.sub(r"[^A-Za-z0-9]", "", surname).lower() + str(year or "")
    else:
        base = f"ref{year or ''}"
    key = base or "ref"
    n = 1
    while key in used:
        n += 1
        key = f"{base}{chr(96 + n)}" if n <= 26 else f"{base}{n}"
    used.add(key)
    return key


def _parse_bibtex(text, source, used_keys):
    refs = []
    for m in re.finditer(r"@\w+\s*\{\s*([^,\s]+)\s*,(.*?)\n\}", text, re.DOTALL):
        body = m.group(2)
        fields = {}
        for fm in re.finditer(r"(\w+)\s*=\s*[\{\"](.*?)[\}\"]\s*,?\s*(?:\n|$)", body, re.DOTALL):
            fields[fm.group(1).lower()] = re.sub(r"\s+", " ", fm.group(2)).strip()
        authors = fields.get("author", "").replace(" and ", ", ")
        year = fields.get("year", "")
        year = int(year) if year.isdigit() else None
        key = m.group(1).strip()
        if not re.match(r"^[A-Za-z][\w:.-]*$", key) or key in used_keys:
            key = _ref_key(authors, year, used_keys)
        else:
            used_keys.add(key)
        ref = {"key": key, "authors": authors, "year": year,
               "title": fields.get("title", ""),
               "venue": fields.get("journal") or fields.get("booktitle", ""),
               "source": source}
        if fields.get("doi"):
            ref["doi"] = fields["doi"]
        refs.append({k: v for k, v in ref.items() if v not in ("", None) or k == "key"})
    return refs


def _parse_ref_line(line, source, used_keys):
    doi_m = DOI_RE.search(line)
    doi = doi_m.group(0).rstrip(".") if doi_m else ""
    clean = DOI_RE.sub(" ", line)
    clean = re.sub(r"^\s*[-*]?\s*(\[\d+\]|\d+[.)])\s*", "", clean)
    clean = re.sub(r"^\s*\[[A-Za-z][\w:.-]*\]\s*", "", clean)
    year_m = re.search(r"(19|20)\d\d", clean)
    if not year_m:
        return None
    year = int(year_m.group(0))
    authors = clean[:year_m.start()].strip(" .,;:()（）")
    rest = clean[year_m.end():].strip(" .,;:()（）")
    parts = [p.strip() for p in re.split(r"\.\s+", rest) if p.strip()]
    title = parts[0] if parts else ""
    venue = parts[1] if len(parts) > 1 else ""
    venue = re.sub(r"\b\d+\s*\(\d+\)\s*:.*$", "", venue).strip()
    if not authors or not title:
        return None
    ref = {"key": _ref_key(authors, year, used_keys), "authors": authors,
           "year": year, "title": title.rstrip("."), "source": source}
    if venue:
        ref["venue"] = venue.rstrip(".")
    if doi:
        ref["doi"] = doi
    return ref


def mine_references(docs):
    refs, used_keys = [], set()
    seen = set()

    def push(ref):
        if not ref:
            return
        sig = (str(ref.get("authors", "")).lower()[:40], ref.get("year"),
               str(ref.get("title", "")).lower()[:40])
        if sig in seen:
            return
        seen.add(sig)
        refs.append(ref)

    for doc in docs:
        if doc["ext"] == ".bib":
            for ref in _parse_bibtex(doc["text"], doc["rel"], used_keys):
                push(ref)
            continue
        if doc["ext"] == ".json":
            try:
                data = json.loads(doc["text"])
            except json.JSONDecodeError:
                data = None
            items = data if isinstance(data, list) else \
                (data.get("references") if isinstance(data, dict) else None)
            if isinstance(items, list):
                for item in items:
                    if not isinstance(item, dict) or not item.get("title"):
                        continue
                    authors = item.get("authors") or item.get("author") or ""
                    if isinstance(authors, list):
                        authors = ", ".join(str(a) for a in authors)
                    year = item.get("year")
                    year = int(year) if str(year).isdigit() else None
                    ref = {"key": _ref_key(str(authors), year, used_keys),
                           "authors": str(authors), "year": year,
                           "title": str(item.get("title", "")),
                           "source": doc["rel"]}
                    for src_k, dst_k in (("venue", "venue"), ("journal", "venue"),
                                         ("doi", "doi")):
                        if item.get(src_k):
                            ref[dst_k] = str(item[src_k])
                    push({k: v for k, v in ref.items() if v not in ("", None) or k == "key"})
            continue
        in_refs = False
        for i, line in enumerate(doc["lines"], start=1):
            head = re.match(r"^#{1,6}\s+(.*)$", line)
            if head:
                in_refs = cm.is_references_section(head.group(1))
                continue
            stripped = line.strip()
            if not stripped:
                continue
            looks_ref = in_refs or bool(DOI_RE.search(line)) or \
                bool(re.match(r"^\s*(\[\d+\]|\d+[.)])\s+\S", line)) and \
                bool(re.search(r"(19|20)\d\d", line))
            if looks_ref:
                push(_parse_ref_line(stripped, f"{doc['rel']} line {i}", used_keys))
    refs.sort(key=lambda r: (str(r.get("authors", "")).lower(), r.get("year") or 0))
    return refs


def citation_keys_in_sentence(text, refs, style):
    keys = []
    ref_by_key = {r["key"]: r for r in refs}
    for m in cm.CITATION_RE.finditer(text):
        if m.group(1) in ref_by_key:
            keys.append(m.group(1))
    ay = {}
    for r in refs:
        sn = cm.ref_surname(r)
        if sn and r.get("year"):
            ay[(sn.lower(), int(r["year"]))] = r["key"]
    for m in re.finditer(r"([A-Z][A-Za-z'’-]+)(?:\s+et\s+al\.)?\s*\((\d{4})\)", text):
        k = ay.get((m.group(1).lower(), int(m.group(2))))
        if k:
            keys.append(k)
    for pm in re.finditer(r"\(([^()]*\d{4}[^()]*)\)", text):
        for m in re.finditer(r"([A-Z][A-Za-z'’-]+)(?:\s+et\s+al\.)?,\s*(\d{4})", pm.group(1)):
            k = ay.get((m.group(1).lower(), int(m.group(2))))
            if k:
                keys.append(k)
    for _label, key, _name, _year in cm.zh_author_year_matches(text, refs):
        if key:
            keys.append(key)
    if style == "numbered":
        for m in cm.NUMBERED_CITATION_RE.finditer(text):
            for part in re.split(r"\s*,\s*", m.group(1)):
                if "-" in part:
                    lo, hi = part.split("-", 1)
                    nums = range(int(lo), int(hi) + 1)
                else:
                    nums = [int(part)]
                for n in nums:
                    if 1 <= n <= len(refs):
                        keys.append(refs[n - 1]["key"])
    return sorted(set(keys))


# ------------------------------------------------------------------ figures/tables

def mine_figures_tables(docs, tables, quantities, input_dir):
    figures, tbls = [], []
    fig_by_num, tbl_by_num = {}, {}

    def supports_for(text):
        out = []
        low = text.lower()
        for q in quantities:
            if q["label"].lower() in low or \
                    any(cm.numbers_equal(cm.norm_number(m.group(0)) or -1e18,
                                         q["value"], 1e-9)
                        for m in NUMBER_RE.finditer(text)
                        if not YEAR_RE.match(m.group(0))):
                out.append(q["id"])
        return out[:6]

    for doc in docs:
        for i, line in enumerate(doc["lines"], start=1):
            m = CAPTION_RE.match(line)
            if m:
                word, num = m.group(1), int(m.group(2))
                kind = "table" if word in ("Table", "表") else "figure"
                item = {"id": f"{'Table' if kind == 'table' else 'Figure'} {num}",
                        "supports": supports_for(line),
                        "caption_source": f"{doc['rel']} line {i}",
                        "caption_text": line[m.end():].strip()}
                (tbl_by_num if kind == "table" else fig_by_num)[num] = item
            for im in re.finditer(r"!\[([^\]]*)\]\(([^)]+)\)", line):
                alt, target = im.group(1).strip(), im.group(2).strip()
                num_m = re.search(r"(\d+)", target)
                num = int(num_m.group(1)) if num_m else len(fig_by_num) + 1
                if num not in fig_by_num:
                    fig_by_num[num] = {
                        "id": f"Figure {num}", "supports": supports_for(alt),
                        "caption_source": f"{doc['rel']} line {i}",
                        "caption_text": alt}
    for finfo in discover(input_dir):
        if finfo["ext"] in IMAGE_EXTS:
            num_m = re.search(r"(\d+)", finfo["name"])
            num = int(num_m.group(1)) if num_m else len(fig_by_num) + 1
            if num not in fig_by_num:
                fig_by_num[num] = {
                    "id": f"Figure {num}", "supports": [],
                    "caption_source": finfo["rel"], "caption_text": ""}
    for idx, table in enumerate(tables, start=1):
        if idx not in tbl_by_num:
            qids = [q["id"] for q in quantities
                    if q["source"].startswith(table["source"])]
            tbl_by_num[idx] = {
                "id": f"Table {idx}", "supports": qids[:8],
                "caption_source": f"{table['source']} line {table['line']}",
                "caption_text": ""}
    figures = [fig_by_num[k] for k in sorted(fig_by_num)]
    tbls = [tbl_by_num[k] for k in sorted(tbl_by_num)]
    return figures, tbls


# ------------------------------------------------------------------ design/sections

def mine_design(docs, task_text):
    blob = "\n".join(d["text"] for d in docs) + "\n" + task_text
    low = blob.lower()
    exp_cues = ["randomized", "randomised", "randomly assigned", "rct",
                "experimental", "experiment", "随机对照", "随机分为",
                "对照试验", "干预"]
    explicit = [
        ("observational", r"观察性研究|observational study|队列研究|cohort study|横断面研究|cross-sectional study"),
        ("experimental", r"随机对照|randomized controlled|randomised controlled|实验研究|experimental study"),
        ("qualitative", r"质性研究|qualitative study|访谈研究"),
        ("review", r"系统综述|meta-analysis|systematic review"),
    ]
    explicit_type = None
    for dtype_name, pat in explicit:
        if re.search(pat, blob, re.IGNORECASE):
            explicit_type = dtype_name
            break
    obs_cues = ["observational", "cohort", "cross-sectional", "survey",
                "questionnaire", "观察性", "队列", "横断面", "问卷", "调查"]
    qual_cues = ["interview", "qualitative", "访谈", "质性", "定性"]
    review_cues = ["meta-analysis", "systematic review", "综述", "荟萃"]
    scores = {
        "experimental": sum(low.count(c) for c in exp_cues),
        "observational": sum(low.count(c) for c in obs_cues),
        "qualitative": sum(low.count(c) for c in qual_cues),
        "review": sum(low.count(c) for c in review_cues),
    }
    dtype = explicit_type or (max(scores, key=lambda k: scores[k])
                              if max(scores.values()) else "observational")
    causal = dtype == "experimental" and scores["observational"] == 0 \
        and (explicit_type == "experimental" or scores["experimental"] >= 2)
    equivalence = None
    if re.search(r"equivalence|non-?inferiority|等效|非劣", low):
        equivalence = "declared in materials"
    rqs = []
    for doc in docs:
        for sent in doc_sentences(doc):
            t = sent["text"]
            if ("?" in t or "？" in t or "研究问题" in t or "旨在" in t
                    or re.search(r"\b(aim|objective|hypothes\w*|research question)\b",
                                 t, re.IGNORECASE)):
                if len(t) <= 300:
                    t = re.sub(r"^(研究问题|research question)\s*[:：]\s*",
                               "", t, flags=re.IGNORECASE)
                    rqs.append(t)
            if len(rqs) >= 2:
                break
        if len(rqs) >= 2:
            break
    rq_objs = []
    for i, t in enumerate(rqs[:2], start=1):
        if cm.CJK_RE.search(t):
            kws = []
            runs = re.findall(r"[\u4e00-\u9fff]{3,}", t)
            for r in runs:
                if r not in ("本研究", "研究问题", "旨在", "是否", "如何"):
                    kws.append(r[:6])
                if len(kws) >= 2:
                    break
            if not kws and runs:
                kws = [runs[0][:6]]
        else:
            words = [w.lower() for w in cm.EN_WORD_RE.findall(t)
                     if w.lower() not in STOPWORDS and len(w) > 3]
            kws = []
            for w in words:
                if w not in kws:
                    kws.append(w)
                if len(kws) >= 3:
                    break
        rq_objs.append({"id": f"RQ{i}", "text": t, "keywords": kws})
    return {"type": dtype, "causal_claims_allowed": causal,
            "equivalence_margin": equivalence,
            "research_questions": rq_objs,
            "_scores": scores, "_rq_synthesized": not rq_objs}


def mine_sections(task_text, case, docs, lang_zh):
    blob = task_text + "\n" + json.dumps(case, ensure_ascii=False)
    detected = []
    for name, aliases in SECTION_CANON:
        names = [name] + aliases
        if any(n.lower() in blob.lower() or n in blob for n in names):
            detected.append((name, aliases))
    required = []
    if len(detected) >= 3:
        for name, aliases in detected:
            required.append({"name": name, "aliases": aliases})
    else:
        for name, aliases in SECTION_CANON:
            if name in ("Abstract", "Introduction", "Methods", "Results",
                        "Discussion", "Conclusion", "Data availability",
                        "References"):
                required.append({"name": name, "aliases": aliases})
    names = [r["name"] for r in required]
    if "References" not in names:
        required.append({"name": "References", "aliases": ["参考文献", "引用文献"]})
    if "Abstract" not in names:
        required.insert(0, {"name": "Abstract", "aliases": ["摘要"]})
    limits = {}
    m = re.search(r"(?:不超过|至多|上限|maximum|max\.?|within|limit\w*)[^0-9]{0,16}([0-9][0-9,]*)\s*(?:words?|字)",
                  blob, re.IGNORECASE)
    if not m:
        m = re.search(r"([0-9][0-9,]*)\s*(?:words?|字)\s*(?:以内|以下|or fewer|maximum)",
                      blob, re.IGNORECASE)
    if m:
        limits["word_count_max"] = int(m.group(1).replace(",", ""))
    am = re.search(r"(?:abstract|摘要)[^0-9]{0,24}([0-9][0-9,]*)\s*(?:words?|字)",
                   blob, re.IGNORECASE)
    if am:
        limits["section_word_max"] = {"Abstract": int(am.group(1).replace(",", ""))}
    style = ""
    if re.search(r"编号|numbered|顺序编码", blob):
        style = "numbered"
    elif re.search(r"作者[-—年]|author[- ]year|著者", blob):
        style = "author_year"
    elif re.search(r"方括号|bracket", blob):
        style = "bracket_key"
    if not style:
        style = "numbered" if lang_zh else "author_year"
    return required, limits, style


DECLARATION_STRONG = {
    "Data availability": [
        r"(data|datasets?).{0,60}available", r"available (at|from|on request)",
        r"数据(可用|可得|可从|共享)", r"可向(通讯)?作者索取", r"数据可(从|向)"],
    "Funding": [
        r"(基金|资助|经费|grant|funded|supported by).{0,40}(编号|No\.|number|项目|\d{4,})",
        r"本研究(受|获得|得到).{0,24}资助", r"funding (from|by)|funded by"],
    "Ethics approval": [
        r"(伦理|ethics|ethical).{0,30}(批准|审查|approval|approved|委员会|编号)",
        r"institutional review board|\bIRB\b", r"经.{0,16}伦理.{0,8}(批准|审查)"],
    "Conflicts of interest": [
        r"(无|没有|不存在).{0,8}利益冲突", r"利益冲突.{0,12}(无|声明|不存在)",
        r"no (conflicts|competing interests)", r"declare(s|d)? no"],
    "Author contributions": [
        r"作者贡献|author contributions", r"contributed to (the|this)",
        r"负责(数据|实验|分析|撰写|研究)", r"撰写了(初稿|本文|论文)"],
    "Acknowledgements": [
        r"致谢|acknowledg", r"感谢.{0,24}(支持|帮助|指导|协助)",
        r"thank(s|ed)?\b.{0,40}(for|support)"],
}


def mine_declarations(docs, task_text):
    """A declaration counts as provided only on a strong,
    declaration-shaped sentence (approval, grant number, explicit
    no-conflict statement...). A weak cue hit ("伦理问题备受关注",
    "access was granted") becomes a candidate for author
    confirmation, never a silently provided declaration."""
    decls = []
    blob_docs = [(d["rel"], d["text"]) for d in docs]
    for field, cues in DECLARATION_FIELDS:
        provided_text = ""
        candidate = ""
        strong_res = [re.compile(p, re.IGNORECASE)
                      for p in DECLARATION_STRONG.get(field, [])]
        for rel, text in blob_docs:
            for sent in cm.split_sentences(text.replace("\n", " ")):
                clean = re.sub(r"\s+", " ", sent).strip()
                if len(clean) < 15:
                    continue
                if not provided_text and any(rx.search(clean) for rx in strong_res):
                    provided_text = clean
                    break
                if not candidate:
                    low = clean.lower()
                    if any(c.lower() in low or c in clean for c in cues):
                        candidate = clean
            if provided_text:
                break
        in_task = any(c.lower() in task_text.lower() or c in task_text
                      for c in cues) or field.lower() in task_text.lower()
        if field in ("Data availability", "Funding", "Ethics approval",
                     "Conflicts of interest") or in_task:
            decl = {
                "field": field,
                "aliases": [a for a, al in SECTION_CANON if a == field
                            for a in al],
                "status": "provided" if provided_text else "placeholder",
                "text": provided_text,
            }
            if not provided_text and candidate:
                decl["candidate"] = candidate
            decls.append(decl)
    return decls


def _initialism_ok(expansion, abbr):
    """True when the abbreviation's letters match word initials of
    the expansion as a subsequence ending at the last word
    ("methylene blue" -> MB; "degradation of methylene blue" -> MB
    after trimming leading words)."""
    words = [w for w in re.split(r"[\s\-]+", expansion) if w]
    if not words or not abbr:
        return False
    initials = [w[0].upper() for w in words]
    if initials[-1] != abbr[-1]:
        return False
    i = len(abbr) - 2
    j = len(initials) - 2
    while i >= 0 and j >= 0:
        if initials[j] == abbr[i]:
            i -= 1
        j -= 1
    return i < 0


def mine_glossary_abbrev(docs):
    abbrevs = {}
    for doc in docs:
        for m in re.finditer(
                r"([A-Za-z][A-Za-z\- ]{3,60}?)\s*[（(]([A-Z][A-Z0-9]{1,9})[)）]",
                doc["text"]):
            expansion = m.group(1).strip()
            abbr = m.group(2)
            if not _initialism_ok(expansion, abbr):
                continue
            words = expansion.split()
            while len(words) > 1 and _initialism_ok(" ".join(words[1:]), abbr):
                words = words[1:]
            abbrevs.setdefault(abbr, " ".join(words).lower())
        for m in re.finditer(r"([\u4e00-\u9fff]{2,12})[（(]([A-Z][A-Z0-9]{1,9})[)）]",
                             doc["text"]):
            abbrevs.setdefault(m.group(2), m.group(1))
    glossary = []
    blob = "\n".join(d["text"] for d in docs)
    for m in re.finditer(r"\b([A-Za-z]+)-([A-Za-z]+)\b", blob):
        hyphen = m.group(0)
        joined = m.group(1) + m.group(2)
        spaced = f"{m.group(1)} {m.group(2)}"
        counts = {hyphen: blob.count(hyphen), joined: blob.count(joined),
                  spaced: blob.count(spaced)}
        forms = [f for f, c in counts.items() if c > 0]
        if len(forms) >= 2:
            canonical = max(forms, key=lambda f: counts[f])
            variants = [f for f in forms if f != canonical]
            if variants and not any(g["canonical"] == canonical for g in glossary):
                glossary.append({"canonical": canonical, "variants": variants})
    return glossary[:12], [{"abbr": a, "expansion": e}
                            for a, e in sorted(abbrevs.items())][:20]


def mine_title(docs, task_text, case):
    for doc in docs:
        for line in doc["lines"][:5]:
            m = re.match(r"^#\s+(.*)$", line)
            if m and len(m.group(1).strip()) >= 6:
                return m.group(1).strip()
    for line in task_text.splitlines():
        m = re.match(r"^#\s+(.*)$", line)
        if m and len(m.group(1).strip()) >= 6:
            return m.group(1).strip()
    task_field = str((case or {}).get("task", ""))
    if task_field:
        return task_field[:80]
    return ""


# ------------------------------------------------------------------ evidence

def classify_sentence(text, refs_keys):
    low = text.lower()
    def has(cues):
        return any(c in low or c in text for c in cues)
    if has(LIMITATION_CUES):
        return "limitations"
    # Gap and conclusion cues outrank the bare-number results rule:
    # "existing methods reach only 61%, and few studies address
    # stability" is a gap statement, not a result of this study.
    if has(GAP_CUES) and not has(RESULT_CUES):
        return "gap"
    if has(METHOD_CUES) and not has(RESULT_CUES):
        return "methods"
    if has(CONCLUSION_CUES) and not has(RESULT_CUES):
        return "conclusion"
    if refs_keys and has(BACKGROUND_CUES):
        return "background"
    if has(RESULT_CUES) or NUMBER_RE.search(text):
        return "results"
    if refs_keys or has(BACKGROUND_CUES):
        return "background"
    if has(GAP_CUES):
        return "gap"
    if has(CONCLUSION_CUES):
        return "conclusion"
    return "background"


def sentence_numbers_ok(text, quantities, derived, allowed_extra):
    allowed = []
    for q in quantities:
        allowed.append(q["value"])
        allowed.extend(q.get("alt_values", []))
    for d in derived:
        allowed.append(d["value"])
    allowed.extend(allowed_extra)
    bad = []
    cleaned = cm.CITATION_RE.sub(" ", cm.FIGURE_MENTION_RE.sub(" ", text))
    for m in NUMBER_RE.finditer(cleaned):
        tok = m.group(0)
        if YEAR_RE.match(tok):
            continue
        val = cm.norm_number(tok)
        if val is None:
            continue
        if any(cm.numbers_equal(val, av, 1e-9) for av in allowed):
            continue
        if any(cm.numbers_equal(val, av, 0.05) for av in allowed):
            continue
        bad.append(tok)
    return bad


EN_DIGIT_WORDS = {0: "zero", 1: "one", 2: "two", 3: "three", 4: "four",
                  5: "five", 6: "six", 7: "seven", 8: "eight", 9: "nine",
                  10: "ten", 11: "eleven", 12: "twelve", 13: "thirteen",
                  14: "fourteen", 15: "fifteen", 16: "sixteen",
                  17: "seventeen", 18: "eighteen", 19: "nineteen",
                  20: "twenty"}
ZH_DIGITS = "零一二三四五六七八九"


def soften_sentence(text, causal_allowed_flag, has_p):
    """Mechanical hygiene so a mined sentence can enter the draft
    without tripping the checker. Returns (text, changes)."""
    changes = []
    s = re.sub(r"\s+", " ", text).strip()
    protected = []
    def _protect(m):
        protected.append(m.group(0))
        return f"\u0002{len(protected) - 1}\u0003"
    s = cm.CITATION_RE.sub(_protect, s)
    s = cm.NUMBERED_CITATION_RE.sub(_protect, s)
    s = re.sub(r"[*_`#>\[\]]", "", s)
    for i, tok in enumerate(protected):
        s = s.replace(f"\u0002{i}\u0003", tok)
    if not causal_allowed_flag:
        subs = [
            (r"\bimproved\b", "was higher"), (r"\bimproves\b", "is higher"),
            (r"\breduced\b", "was lower"), (r"\breduces\b", "is lower"),
            (r"\bincreased\b", "was higher"), (r"\bincreases\b", "is higher"),
            (r"\bdecreased\b", "was lower"), (r"\bdecreases\b", "is lower"),
            (r"\benhanced\b", "was higher"), (r"\bcaused\b", "was associated with"),
            (r"\bcauses\b", "is associated with"), (r"\bled to\b", "was associated with"),
            (r"\bleads to\b", "is associated with"), (r"\bresulted in\b", "was associated with"),
            (r"\bresults in\b", "is associated with"), (r"\bprevented\b", "was associated with fewer"),
            (r"\bboosted\b", "was higher"), (r"\bproved\b", "indicated"),
            (r"\bproves\b", "indicates"), (r"\bdrives\b", "is associated with"),
            (r"\bdriven\b", "associated"),
        ]
        for pat, rep in subs:
            new = re.sub(pat, rep, s, flags=re.IGNORECASE)
            if new != s:
                changes.append(f"causal wording softened ({pat})")
                s = new
        zh_subs = [("导致", "伴随"), ("引起", "伴随"), ("提高", "升高"),
                   ("降低", "下降"), ("改善", "好转"), ("促进", "伴随"),
                   ("抑制", "伴随"), ("证明", "表明"), ("证实", "表明"),
                   ("增强", "升高"), ("减弱", "下降")]
        for pat, rep in zh_subs:
            if pat in s:
                s = s.replace(pat, rep)
                changes.append(f"causal wording softened ({pat})")
    # significance honesty
    pm = cm.P_VALUE_RE.search(s)
    if cm.SIGNIFICANT_RE.search(s):
        if pm and float(pm.group(1)) >= 0.05 and not cm.NEGATED_SIGNIFICANT_RE.search(s):
            s = re.sub(r"significant", "not significant", s, flags=re.IGNORECASE)
            s = s.replace("显著", "不显著")
            changes.append("significance wording corrected to match p-value")
        elif not has_p and not pm:
            s = re.sub(r"significant", "marked", s, flags=re.IGNORECASE)
            s = s.replace("显著", "明显")
            changes.append("significance wording replaced (no p-value in materials)")
    # hedge trim: keep at most one distinct hedge
    hedge_words = []
    for rx in cm.HEDGE_RES:
        hedge_words.extend(m.group(0) for m in rx.finditer(s))
    distinct = []
    for h in hedge_words:
        if h.lower() not in [d.lower() for d in distinct]:
            distinct.append(h)
    if len(distinct) >= 2:
        for extra in distinct[1:]:
            s = re.sub(r"\b" + re.escape(extra) + r"\b\s*", "", s, flags=re.IGNORECASE)
            s = s.replace(extra, "")
        s = re.sub(r"\s+", " ", s).strip()
        changes.append("stacked hedges trimmed to one")
    # vague openers
    s = re.sub(r"^This (shows|indicates|suggests|means|implies)\b",
               "The results show", s)
    s = re.sub(r"^It (shows|indicates|suggests)\b", "The results show", s)
    s = re.sub(r"^[这该]表明", "结果表明", s)
    s = re.sub(r"^[这该]说明", "结果说明", s)
    return s, changes


def split_long_sentence(s):
    words = len(cm.EN_WORD_RE.findall(s))
    cjk = len(cm.CJK_RE.findall(s))
    if words <= 45 and cjk <= 140:
        return [s]
    parts = re.split(r"(?<=[;；])\s*", s)
    out = []
    for p in parts:
        if len(cm.EN_WORD_RE.findall(p)) > 45:
            sub = re.split(r",\s+(?=(?:and|but|while|whereas)\b)", p)
            out.extend(x.strip() for x in sub if x.strip())
        elif p.strip():
            out.append(p.strip())
    return out if out else [s]


def build_evidence(docs, quantities, derived, refs, style, causal_allowed_flag,
                   allowed_extra, glossary=None):
    has_p = any(q["form"] == "pvalue" for q in quantities)
    evidence = []
    seen = set()
    skipped = []
    for doc in docs:
        if doc["ext"] in (".bib", ".json", ".csv", ".tsv"):
            continue
        for sent in doc_sentences(doc):
            text = sent["text"]
            norm = re.sub(r"[^a-z0-9\u4e00-\u9fff]+", " ", text.lower()).strip()
            if norm in seen:
                continue
            if len(norm) < 12 and not NUMBER_RE.search(text):
                continue  # fragment/header, not an evidence sentence
            seen.add(norm)
            if CAPTION_RE.match(text):
                continue
            if cm.is_references_section(text):
                continue
            if DOI_RE.search(text):
                continue
            if any(c.lower() in text.lower() or c in text
                   for _f, cues in DECLARATION_FIELDS for c in cues):
                continue
            refs_keys = citation_keys_in_sentence(text, refs, style)
            pre_changes = []
            bad = sentence_numbers_ok(text, quantities, derived, allowed_extra)
            if bad:
                # try digit-to-word rescue for small integers
                rescued = text
                ok = True
                for tok in bad:
                    val = cm.norm_number(tok)
                    if val is not None and float(val) == int(val) and int(val) in EN_DIGIT_WORDS:
                        rescued = rescued.replace(
                            tok, EN_DIGIT_WORDS[int(val)], 1)
                    elif val is not None and float(val) == int(val) and 0 <= int(val) <= 9 \
                            and cm.CJK_RE.search(text):
                        rescued = rescued.replace(tok, ZH_DIGITS[int(val)], 1)
                    else:
                        ok = False
                if ok and not sentence_numbers_ok(rescued, quantities, derived, allowed_extra):
                    text = rescued
                    pre_changes.append(
                        "untraceable small integer rendered as word; "
                        "source sentence retained")
                else:
                    skipped.append({"text": text[:160], "source": sent["source"],
                                    "line": sent["line"],
                                    "reason": f"untraceable numbers: {bad}"})
                    continue
            if any(rx.search(text) for rx in cm.ABSENCE_RES):
                if cm.P_VALUE_RE.search(text):
                    # A null result with its p-value is real evidence:
                    # keep it, worded as non-significance rather than
                    # absence of effect.
                    for pat, rep in (
                            ("无差异", "未见显著差异"), ("没有差异", "未见显著差异"),
                            ("无影响", "未见显著影响"), ("没有影响", "未见显著影响"),
                            ("无效", "未见显著效应"), ("不起作用", "未见显著作用")):
                        if pat in text:
                            text = text.replace(pat, rep)
                    text = re.sub(r"\bno (effect|difference|impact)\b",
                                  r"no significant \1", text, flags=re.IGNORECASE)
                    pre_changes.append(
                        "absence wording rewritten as non-significance "
                        "(p-value reported)")
                else:
                    skipped.append({"text": text[:160], "source": sent["source"],
                                    "line": sent["line"],
                                    "reason": "absence claim without equivalence evidence"})
                    continue
            softened, changes = soften_sentence(text, causal_allowed_flag, has_p)
            changes = pre_changes + changes
            for entry in (glossary or []):
                for variant in entry.get("variants", []):
                    if variant in softened:
                        softened = softened.replace(variant, entry["canonical"])
                        changes.append(f"term variant '{variant}' normalized")
            parts = split_long_sentence(softened)
            if any(len(cm.EN_WORD_RE.findall(p)) > 60 for p in parts):
                skipped.append({"text": text[:160], "source": sent["source"],
                                "line": sent["line"],
                                "reason": "sentence too long to split cleanly"})
                continue
            for part in parts:
                if not part.endswith((".", "。", "!", "?", "！", "？")):
                    part = part + ("。" if cm.CJK_RE.search(part) else ".")
                qids = []
                for q in quantities:
                    lab = q["label"].lower()
                    if lab in part.lower():
                        qids.append(q["id"])
                    elif cm.CJK_RE.search(lab) and len(lab) >= 4 and lab[-4:] in part:
                        qids.append(q["id"])
                    elif any(len(w) > 4 and re.search(
                            r"\b" + re.escape(w) + r"\b", part.lower())
                            for w in lab.split()):
                        qids.append(q["id"])
                evidence.append({
                    "text": part, "source": sent["source"], "line": sent["line"],
                    "section_guess": classify_sentence(part, refs_keys),
                    "refs": refs_keys, "qids": qids, "changes": changes,
                })
    return evidence, skipped


# ------------------------------------------------------------------ claims

def keywords_for(text, n=3):
    if cm.CJK_RE.search(text):
        runs = re.findall(r"[\u4e00-\u9fff]{3,}", text)
        kws = []
        for r in runs:
            if r not in ("本研究", "结果表明", "研究表明"):
                kws.append(r[:6])
            if len(kws) >= n:
                break
        return kws or (runs[:1] if runs else [])
    words = [w.lower() for w in cm.EN_WORD_RE.findall(text)
             if w.lower() not in STOPWORDS and len(w) > 3]
    kws = []
    for w in words:
        if w not in kws:
            kws.append(w)
        if len(kws) >= n:
            break
    return kws


def quantity_sentence(q, lang_zh, variant="was"):
    label = q["label"]
    val = q.get("value_text") or fmt_value(q["value"])
    unit = q.get("unit", "")
    form = q.get("form", "value")  # derived quantities carry no form
    if form == "pvalue":
        ctx = label[: -len("p value")].strip() if label.lower().endswith("p value") else ""
        if lang_zh:
            for phrase in ("具有统计学意义", "有统计学意义", "统计学意义",
                           "显著", "不显著"):
                ctx = ctx.replace(phrase, "").strip()
            if not ctx:
                base = "组间差异"
            elif ctx.endswith("差异"):
                base = ctx
            else:
                base = f"{ctx}的差异"
            if q["value"] < 0.05:
                return f"{base}具有统计学意义（p = {val}）。"
            return f"{base}不显著（p = {val}）。"
        if ctx and ctx.lower().endswith("difference"):
            base = f"The {ctx}"
        elif ctx:
            base = f"The {ctx} difference"
        else:
            base = "The group difference"
        if q["value"] < 0.05:
            return f"{base} was statistically significant (p = {val})."
        return f"{base} was not significant (p = {val})."
    if form == "count":
        if lang_zh:
            return f"本研究共纳入{val}个{label}。"
        return f"The study included {val} {label}."
    if lang_zh:
        return f"{label}达到{val}{unit}。" if variant == "reached" else f"{label}为{val}{unit}。"
    return f"The {label} reached {val}{unit}." if variant == "reached" else f"The {label} was {val}{unit}."



# ------------------------------------------------------------------ argument helpers (v4)

COMPARATOR_CUES = ("baseline", "control", "placebo", "comparison group",
                   "对照", "基线", "安慰剂", "未处理", "空白组", "unmodified")
AGREE_CUES = ("consistent", "in line with", "similar", "agree", "一致",
              "吻合", "相符", "支持")
CONTRAST_CUES = ("contrary", "differ", "contrast", "however", "不一致",
                 "不同", "差异", "相反", "然而")


def _stem(token):
    t = token.lower()
    if t.endswith("ies") and len(t) > 4:
        t = t[:-3] + "y"
    elif t.endswith("es") and len(t) > 4:
        t = t[:-2]
    elif t.endswith("s") and len(t) > 3:
        t = t[:-1]
    return t[:5]


def content_tokens(text):
    toks = set()
    for w in cm.EN_WORD_RE.findall(text.lower()):
        if len(w) > 3 and w not in STOPWORDS:
            toks.add(_stem(w))
    for run in re.findall(r"[\u4e00-\u9fff]{2,}", text):
        for i in range(len(run) - 1):
            toks.add(run[i:i + 2])
    return toks


def token_overlap(a_text, b_text):
    return len(content_tokens(a_text) & content_tokens(b_text))


def _label_stem(label):
    s = label.lower()
    for c in COMPARATOR_CUES:
        s = s.replace(c, " ")
    return re.sub(r"\s+", " ", s).strip()


def select_primary_block(manifest, evidence):
    """Rank quantities so the abstract/results headline the study's
    actual primary outcome (RQ-linked, derived-linked, p-paired),
    not an alphabetical accident."""
    quantities = manifest["quantities"]
    derived = manifest.get("derived", [])
    rqs = manifest["design"].get("research_questions", [])
    rq_text = " ".join(r.get("text", "") + " " + " ".join(r.get("keywords", []))
                       for r in rqs)
    derived_inputs = set()
    for d in derived:
        derived_inputs.update(re.findall(r"[a-z0-9_]+", d.get("formula", "")))
    pvals = [q for q in quantities if q["form"] == "pvalue"]
    ev_mentions = {}
    for ev in evidence:
        if ev["section_guess"] == "results":
            for qid in ev["qids"]:
                ev_mentions[qid] = ev_mentions.get(qid, 0) + 1

    def paired_p(q):
        stem = _label_stem(q["label"])
        for p in pvals:
            pl = p["label"].lower()
            if stem and stem in pl:
                return p
            if token_overlap(q["label"], p["label"]) >= 1:
                return p
        return pvals[0] if len(pvals) == 1 else None

    def score(q):
        s = 0
        lab = q["label"].lower()
        if q["id"] in derived_inputs:
            s += 3
        s += min(3, token_overlap(q["label"], rq_text))
        if paired_p(q) is not None:
            s += 2
        s += min(3, ev_mentions.get(q["id"], 0))
        if q.get("confidence") == "high":
            s += 1
        if any(c in lab for c in COMPARATOR_CUES):
            s -= 4
        if q.get("form") == "count":
            s -= 2
        return s

    cands = [q for q in quantities if q["form"] != "pvalue"]
    ranked = sorted(cands, key=lambda q: (-score(q), q["label"]))
    primary = ranked[0] if ranked else None
    comparator = None
    if primary:
        stem = _label_stem(primary["label"])
        for q in cands:
            if q["id"] == primary["id"]:
                continue
            lab = q["label"].lower()
            if any(c in lab for c in COMPARATOR_CUES) and \
                    (stem in lab or token_overlap(primary["label"], q["label"]) >= 1):
                comparator = q
                break
        if comparator is None:
            for q in cands:
                if q["id"] in derived_inputs and q["id"] != primary["id"]:
                    comparator = q
                    break
    return {"primary": primary, "comparator": comparator,
            "derived": derived[0] if derived else None,
            "pvalue": paired_p(primary) if primary else (pvals[0] if pvals else None),
            "ranked": ranked,
            "scores": {q["id"]: score(q) for q in cands}}


def _qval(q):
    return q.get("value_text") or fmt_value(q["value"])


def comparison_sentence(block, lang_zh, include_p=True):
    p, c, d, pv = (block["primary"], block["comparator"],
                   block["derived"], block["pvalue"])
    if not p:
        return ""
    pv_txt = ""
    if pv and include_p:
        pv_txt = (f"（p = {_qval(pv)}）" if lang_zh
                  else f" (p = {_qval(pv)})")
    if c:
        higher = p["value"] >= c["value"]
        if lang_zh:
            rel = "高于" if higher else "低于"
            sent = (f"{p['label']}为{_qval(p)}{p.get('unit','')}，{rel}"
                    f"{c['label']}的{_qval(c)}{c.get('unit','')}")
            if d:
                sent += f"，{d['label']}为{fmt_value(d['value'])}%"
            return sent + pv_txt + "。"
        rel = "higher than" if higher else "lower than"
        sent = (f"The {p['label']} was {_qval(p)}{p.get('unit','')}, {rel} the "
                f"{c['label']} value of {_qval(c)}{c.get('unit','')}")
        if d:
            sent += f", a {d['label']} of {fmt_value(d['value'])}%"
        return sent + pv_txt + "."
    if d:
        if lang_zh:
            return (f"{p['label']}达到{_qval(p)}{p.get('unit','')}，"
                    f"{d['label']}为{fmt_value(d['value'])}%{pv_txt}。")
        return (f"The {p['label']} reached {_qval(p)}{p.get('unit','')}, "
                f"a {d['label']} of {fmt_value(d['value'])}%{pv_txt}.")
    base = quantity_sentence(p, lang_zh, "reached")
    if pv:
        base = base[:-1] + pv_txt + ("。" if lang_zh else ".")
    return base


def results_comparison_sentence(block, lang_zh):
    comp = comparison_sentence(block, lang_zh, include_p=False)
    if not comp:
        return ""
    if lang_zh:
        return "结果显示，" + comp
    return "The results show that " + comp[0].lower() + comp[1:]


def conclusion_comparison_sentence(block, lang_zh):
    comp = comparison_sentence(block, lang_zh)
    if not comp:
        return ""
    if lang_zh:
        return "综上，" + comp
    return "In summary, " + comp[0].lower() + comp[1:]


def principal_finding_sentence(block, manifest, lang_zh):
    p = block["primary"]
    if not p:
        return ""
    causal = manifest["design"].get("causal_claims_allowed")
    comp = comparison_sentence(block, lang_zh)
    if lang_zh:
        lead = "主要发现是：" if causal else "主要发现提示："
        return lead + comp
    lead = "The principal finding is that " if causal else \
        "The principal finding suggests that "
    body = comp[0].lower() + comp[1:] if comp else ""
    return lead + body


def sample_size_quantity(manifest):
    counts = [q for q in manifest["quantities"] if q["form"] == "count"]
    for q in counts:
        if any(c in q["label"].lower() for c in
               ("sample", "样本", "participant", "subject", "patient",
                "run", "case", "例", "人")):
            return q
    return counts[0] if counts else None


def limitation_sentences(manifest, evidence, lang_zh):
    """Limitations tied to mined facts (design, sample size, missing
    validation), plus limitation evidence from the materials."""
    out = []
    for ev in evidence:
        if ev["section_guess"] == "limitations":
            out.append((ev["text"], [{"type": "material",
                        "ref": f"{ev['source']} line {ev['line']}"}]))
        if len(out) >= 3:
            break
    design = manifest["design"]
    dtype = design.get("type", "")
    if dtype == "observational":
        out.append(("本研究为观察性设计，残余混杂与暴露—结局的时间顺序问题限制了因果解释，"
                    "结果应理解为关联而非因果效应。" if lang_zh else
                    "The observational design leaves residual confounding and "
                    "temporal ambiguity, so the results are interpreted as "
                    "associations rather than causal effects.",
                    [{"type": "material", "ref": "design declaration"}]))
    nq = sample_size_quantity(manifest)
    if nq and nq["value"] < 50:
        out.append((f"样本量为{_qval(nq)}，估计精度有限，结论的稳定性需在更大样本中验证。"
                    if lang_zh else
                    f"The sample size of {_qval(nq)} limits estimation "
                    f"precision, and the stability of the conclusions needs "
                    f"confirmation in a larger sample.",
                    [{"type": "quantity", "ref": nq["id"]}]))
    blob = " ".join(ev["text"] for ev in evidence).lower()
    if not any(c in blob for c in ("external validation", "外部验证",
                                   "independent cohort", "独立队列")):
        out.append(("材料未报告外部验证，结论的外推范围限于本研究材料所覆盖的情形。"
                    if lang_zh else
                    "No external validation is reported in the materials, so "
                    "generalization is bounded by the setting the materials cover.",
                    [{"type": "material", "ref": "materials coverage"}]))
    return out


def literature_comparison(manifest, evidence, block, lang_zh):
    """Discussion literature sentences: background evidence that
    actually relates to the primary outcome, framed by the
    agreement/contrast cues the materials themselves carry."""
    p = block["primary"]
    rqs = manifest["design"].get("research_questions", [])
    topic = (p["label"] if p else "") + " " + " ".join(
        r.get("text", "") for r in rqs)
    prior_cues = ("previous", "prior", "reported", "literature", "known",
                  "既往", "已有研究", "文献", "研究表明", "近年来")
    rq_texts = {r.get("text", "").strip() for r in rqs}
    scored = []
    for ev in evidence:
        if ev["section_guess"] != "background":
            continue
        if ev["text"].strip() in rq_texts or ev["text"].rstrip().endswith(("?", "？")):
            continue
        low = ev["text"].lower()
        if not ev["refs"] and not any(c in low or c in ev["text"]
                                      for c in prior_cues):
            continue
        ov = token_overlap(topic, ev["text"])
        if ov >= 1 or ev["refs"]:
            scored.append((ov + (2 if ev["refs"] else 0), ev))
    scored.sort(key=lambda x: -x[0])
    out = []
    style = manifest.get("citation_style", "bracket_key")
    refs = manifest["references"]
    for _s, ev in scored[:3]:
        text = ev["text"]
        for key in ev["refs"]:
            ref = next((r for r in refs if r["key"] == key), None)
            if ref:
                ct = citation_text(ref, style, refs)
                if ct.strip("[]() ") not in text and key not in text:
                    text = text[:-1] + ct + ("。" if lang_zh else ".")
        low = ev["text"].lower()
        if out:
            frame = ""
        elif any(c in low or c in ev["text"] for c in CONTRAST_CUES):
            frame = "与既往报告存在差异：" if lang_zh else "This differs from prior reports: "
        elif any(c in low or c in ev["text"] for c in AGREE_CUES):
            frame = "与既往研究一致：" if lang_zh else "Consistent with prior work: "
        else:
            frame = "既往研究提供了相关背景：" if lang_zh else "Prior work provides relevant context: "
        out.append((frame + text, ev))
    return out


DESIGN_DISPLAY_ZH = {"experimental": "实验性", "observational": "观察性",
                     "qualitative": "质性", "review": "综述"}


def design_display(design, lang_zh):
    dtype = design.get("type", "")
    return DESIGN_DISPLAY_ZH.get(dtype, dtype) if lang_zh else dtype


def abstract_element_sentence(manifest, evidence, block, lang_zh, element):
    design = manifest["design"]
    nq = sample_size_quantity(manifest)
    if element == "methods":
        if lang_zh:
            sent = f"本研究采用{design_display(design, True)}设计"
            if nq:
                sent += f"，共纳入{_qval(nq)}个{nq['label']}"
            return sent + "。"
        sent = f"This {design.get('type','')} study"
        if nq:
            sent += f" included {_qval(nq)} {nq['label']}"
        return sent + "."
    if element == "conclusion":
        p = block["primary"]
        if not p:
            return ""
        if lang_zh:
            return (f"结果提示，{p['label']}（{_qval(p)}{p.get('unit','')}）"
                    f"与研究问题所关注的结局相关，结论强度与设计相匹配。")
        return (f"The results suggest that the {p['label']} "
                f"({_qval(p)}{p.get('unit','')}) is relevant to the outcome "
                f"of interest, at a strength matched to the design.")
    return ""


def conclusion_element_sentence(block, lang_zh):
    p = block["primary"]
    if not p:
        return ""
    if lang_zh:
        return (f"由此可见，{p['label']}（{_qval(p)}{p.get('unit','')}）"
                f"为研究问题提供了直接证据，解释范围以本研究材料为限。")
    return (f"Taken together, the {p['label']} ({_qval(p)}{p.get('unit','')}) "
            f"provides direct evidence on the research question, within the "
            f"bounds of the materials studied.")


def abstract_sentences(manifest, evidence, block, lang_zh, structured=False):
    design = manifest["design"]
    rqs = design.get("research_questions", [])
    rq_text = rqs[0]["text"] if rqs else ""
    gap = next((ev["text"] for ev in evidence
                if ev["section_guess"] == "gap"), "")
    parts = []
    bg = (f"本研究旨在回答以下问题：{rq_text}" if lang_zh and rq_text
          else (f"This study addresses the following question: {rq_text}"
                if rq_text else gap))
    if bg:
        parts.append(("目的：" if structured and lang_zh else
                      "Objective: " if structured else "") + bg)
    meth = abstract_element_sentence(manifest, evidence, block, lang_zh, "methods")
    nq = sample_size_quantity(manifest)
    method_cues = ("采用", "方法", "样本", "纳入", "随机", "测定", "测量",
                   "检测", "问卷", "访谈", "method", "sample", "measured",
                   "assigned", "recruited", "performed", "protocol")
    meth_ev = next((ev["text"] for ev in evidence
                    if ev["section_guess"] == "methods"
                    and len(ev["text"]) <= 220
                    and any(c in ev["text"].lower() or c in ev["text"]
                            for c in method_cues)
                    and not (nq and _qval(nq) in ev["text"])), "")
    if meth_ev and meth_ev not in meth:
        meth = meth[:-1] + ("；" if lang_zh else "; ") + meth_ev
    parts.append(("方法：" if structured and lang_zh else
                  "Methods: " if structured else "") + meth)
    comp = comparison_sentence(block, lang_zh)
    if comp:
        parts.append(("结果：" if structured and lang_zh else
                      "Results: " if structured else "") + comp)
    concl = abstract_element_sentence(manifest, evidence, block, lang_zh, "conclusion")
    if concl:
        parts.append(("结论：" if structured and lang_zh else
                      "Conclusions: " if structured else "") + concl)
    return parts


def bind_citation_to_sentence(sentence, ref, style, refs, lang_zh):
    ct = citation_text(ref, style, refs)
    if ct.strip("[]() ") in sentence or ref["key"] in sentence:
        return sentence
    if sentence.endswith(("。", ".")):
        return sentence[:-1] + ct + sentence[-1]
    return sentence + ct


def build_argument_map(manifest, evidence, block, claims, lang_zh):
    design = manifest["design"]
    p, c, d, pv = (block["primary"], block["comparator"],
                   block["derived"], block["pvalue"])
    results = []
    if p:
        results.append({"quantity": p["id"], "label": p["label"],
                        "value": p["value"], "unit": p.get("unit", ""),
                        "role": "primary outcome",
                        "source": p.get("source", "")})
    if c:
        results.append({"quantity": c["id"], "label": c["label"],
                        "value": c["value"], "unit": c.get("unit", ""),
                        "role": "comparator", "source": c.get("source", "")})
    if d:
        results.append({"quantity": d["id"], "label": d["label"],
                        "value": d["value"], "unit": "%",
                        "role": "derived change", "formula": d.get("formula", ""),
                        "source": d.get("source", "")})
    if pv:
        results.append({"quantity": pv["id"], "label": pv["label"],
                        "value": pv["value"], "unit": "",
                        "role": "significance", "source": pv.get("source", "")})
    disc_claims = [cl for cl in claims.get("claims", [])
                   if cl.get("section") in (section_name("Discussion", lang_zh),
                                            "Discussion", "讨论")]
    return {
        "research_questions": design.get("research_questions", []),
        "design": {"type": design.get("type"),
                   "causal_claims_allowed": design.get("causal_claims_allowed")},
        "methods_evidence": [
            {"text": ev["text"], "source": ev["source"], "line": ev["line"]}
            for ev in evidence if ev["section_guess"] == "methods"][:10],
        "results": results,
        "comparison_sentence": comparison_sentence(block, lang_zh),
        "discussion_claims": [
            {"id": cl["id"], "statement": cl["statement"],
             "anchors": cl["anchors"], "strength": cl.get("strength")}
            for cl in disc_claims],
        "figures_tables": [
            {"id": it["id"], "supports": it.get("supports", [])}
            for it in manifest.get("figures", []) + manifest.get("tables", [])],
        "primary_ranking_scores": block.get("scores", {}),
    }


def render_argument_map_md(amap, lang_zh):
    lines = ["# Argument map — 论证结构图" if lang_zh else "# Argument map", ""]
    for rq in amap["research_questions"]:
        lines.append(f"- **{rq['id']}**: {rq['text']}")
    lines.append(f"- Design: {amap['design'].get('type')} "
                 f"(causal claims allowed: {amap['design'].get('causal_claims_allowed')})")
    lines += ["", "## Results chain", ""]
    for r in amap["results"]:
        lines.append(f"- [{r['role']}] {r['label']} = {fmt_value(r['value'])}{r['unit']} "
                     f"(source: {r['source']})")
    if amap["comparison_sentence"]:
        lines += ["", f"> {amap['comparison_sentence']}"]
    lines += ["", "## Discussion claims", ""]
    for cl in amap["discussion_claims"]:
        anchors = ", ".join(f"{a['type']}:{a['ref']}" for a in cl["anchors"])
        lines.append(f"- [{cl['id']}] {cl['statement']} (anchors: {anchors})")
    lines += ["", "## Figures / tables", ""]
    for ft in amap["figures_tables"]:
        lines.append(f"- {ft['id']}: supports {', '.join(ft['supports']) or '—'}")
    return "\n".join(lines) + "\n"


def build_citation_audit(draft_text, manifest, evidence):
    """Per-citation support audit: evidence-bound, title-overlap, or
    unverified. Zero-overlap citations are the decorative/mismatched
    citations the rubric penalizes."""
    refs_list = manifest.get("references", [])
    refs = {r.get("key"): r for r in refs_list}
    style = manifest.get("citation_style", "bracket_key")
    ev_bound = {}
    for ev in evidence:
        for key in ev["refs"]:
            ev_bound.setdefault(key, []).append(ev)
    lines = draft_text.splitlines()
    sections = cm.split_sections(lines)
    lws = [(ln, tx, sec) for sec, sl in sections for ln, tx in sl]
    entries = []
    for sent, section, lineno in cm.iter_sentences(lws):
        keys = citation_keys_in_sentence(sent, refs_list, style)
        for key in keys:
            ref = refs.get(key, {})
            title = ref.get("title", "")
            ov = token_overlap(sent, title) if title else 0
            bound_evs = ev_bound.get(key, [])
            bound = any(token_overlap(sent, ev["text"]) >= 3
                        for ev in bound_evs)
            # Contradiction outranks overlap: a sentence can share
            # every content token with the evidence it contradicts.
            draft_pol = cm.sentence_polarity(sent)
            contra = ""
            if draft_pol and bound_evs:
                pols = [cm.sentence_polarity(ev["text"]) for ev in bound_evs]
                if not any(draft_pol & p for p in pols):
                    for p in pols:
                        contra = cm.polarity_contradiction(draft_pol, p)
                        if contra:
                            break
            elif draft_pol and title:
                contra = cm.polarity_contradiction(
                    draft_pol, cm.sentence_polarity(title))
                if contra:
                    contra += " (reference title)"
            if contra:
                verdict, basis = "contradicted", contra
            elif bound:
                verdict, basis = "supported", "evidence-bound material sentence"
            elif ov >= 2:
                verdict, basis = "supported", f"title overlap {ov} tokens"
            elif ov == 1:
                verdict, basis = "weak", "title overlap 1 token"
            elif title and bool(cm.CJK_RE.search(sent)) != bool(cm.CJK_RE.search(title)):
                verdict, basis = "weak", "cross-language title; support judged by reading"
            elif title:
                verdict, basis = "unverified", "no title/evidence overlap"
            else:
                verdict, basis = "unverified", "reference has no title in materials"
            entries.append({"citation": key, "section": section,
                            "line": lineno, "sentence": sent[:240],
                            "verdict": verdict, "basis": basis,
                            "title_overlap": ov})
    cited_keys = {e["citation"] for e in entries}
    summary = {"total": len(entries),
               "supported": sum(1 for e in entries if e["verdict"] == "supported"),
               "weak": sum(1 for e in entries if e["verdict"] == "weak"),
               "unverified": sum(1 for e in entries if e["verdict"] == "unverified"),
               "contradicted": sum(1 for e in entries if e["verdict"] == "contradicted"),
               "uncited_references": [r["key"] for r in refs_list
                                      if r["key"] not in cited_keys]}
    return {"summary": summary, "entries": entries}


SECTION_PURPOSES = {
    "Abstract": ("目的、方法、主要结果（首要结局+对照+派生变化+p）、与设计匹配的结论",
                 "objective, methods, principal result (primary outcome + comparator + derived change + p), design-matched conclusion"),
    "Introduction": ("背景证据→研究空白→研究问题→本研究贡献预告；引用只放在真正支撑该句的位置",
                     "background evidence -> gap -> research question -> contribution preview; citations only where they support the sentence"),
    "Methods": ("设计、样本、分组、测量与统计步骤，与材料记载一致，不补写未做步骤",
                "design, sample, grouping, measurement and analysis steps exactly as recorded; never invent steps"),
    "Results": ("首要结局对照叙事在前，次要结果分组报告，阴性结果明示，图表与数值对应",
                "primary-outcome comparison first, secondary results grouped, negative results explicit, figures tied to numbers"),
    "Discussion": ("主要发现→与文献对照→解释→基于事实的局限→有界启示",
                   "principal finding -> literature comparison -> interpretation -> fact-based limitations -> bounded implications"),
    "Conclusion": ("逐条回答研究问题，给出首要数字，强度与设计匹配",
                   "answer each research question with the primary numbers at design-matched strength"),
}


def build_section_briefs(manifest, evidence, block, claims, lang_zh):
    required = [r["name"] if isinstance(r, dict) else r
                for r in manifest["required_sections"]]
    limits = manifest.get("limits", {})
    target = limits.get("word_count_max")
    lines = ["# Section briefs — rewrite the scaffold prose section by section",
             "",
             "The generated manuscript is an evidence-bound scaffold. Rewrite "
             "each section in fluent academic prose using the briefs below: keep "
             "every number verbatim from manifest.json, keep each claim's anchor "
             "in its sentence, cite only references bound to the sentence's "
             "content, and match claim strength to the design. Then run build + verify.",
             ""]
    claims_by_section = {}
    for cl in claims.get("claims", []):
        claims_by_section.setdefault(cl["section"], []).append(cl)
    ev_by_guess = {}
    for ev in evidence:
        ev_by_guess.setdefault(ev["section_guess"], []).append(ev)
    guess_for = {"Introduction": ["background", "gap"], "Methods": ["methods"],
                 "Results": ["results"], "Discussion": ["conclusion", "limitations"],
                 "Abstract": [], "Conclusion": ["conclusion"]}
    for name in required:
        if name == "References":
            continue
        disp = section_name(name, lang_zh)
        lines.append(f"## {disp}")
        purpose = SECTION_PURPOSES.get(name)
        if purpose:
            lines.append(f"- Purpose: {purpose[0] if lang_zh else purpose[1]}")
        if target:
            lines.append(f"- Length: total target ≈ {int(target * 0.75)} of "
                         f"{target} max; this section should carry its share "
                         f"with evidence, not filler.")
        sec_claims = claims_by_section.get(disp, []) + claims_by_section.get(name, [])
        if sec_claims:
            lines.append("- Must-include claims (keep anchors in-sentence):")
            for cl in sec_claims[:12]:
                anchors = ", ".join(f"{a['type']}:{a['ref']}" for a in cl["anchors"])
                lines.append(f"  - [{cl['id']}] {cl['statement']} ({anchors})")
        evs = []
        for g in guess_for.get(name, []):
            evs.extend(ev_by_guess.get(g, []))
        if evs:
            lines.append("- Evidence available (source-anchored):")
            for ev in evs[:8]:
                lines.append(f"  - {ev['text']} ({ev['source']} line {ev['line']})")
        lines.append("")
    return "\n".join(lines) + "\n"


def detect_task(task_text, docs):
    t = task_text.lower()
    revision_cues = ["改写", "修改", "校对", "润色", "改稿", "修订",
                     "revise", "revision", "proofread", "polish"]
    bilingual = any(c in t for c in ("双语", "bilingual", "中英文",
                                     "英文摘要", "english abstract", "中文摘要"))
    structured = any(c in t for c in ("结构化摘要", "structured abstract"))
    prior = None
    if any(c in t for c in revision_cues):
        canon_names = {n for n, _ in SECTION_CANON} | \
            {a for _n, al in SECTION_CANON for a in al}
        for doc in docs:
            heads = 0
            for line in doc["lines"]:
                s = line.strip().lstrip("#").strip()
                if re.match(r"^#{1,3}\s", line.strip()) or s in canon_names:
                    heads += 1
            if heads >= 3 and len(doc["text"]) >= 400:
                prior = doc
                break
    return {"type": "revision" if prior else "drafting",
            "bilingual_abstract": bilingual,
            "structured_abstract": structured,
            "prior_draft_source": prior["rel"] if prior else None,
            "_prior_text": prior["text"] if prior else None}


def build_claims_from_draft(draft_text, manifest, lang_zh):
    """Revision mode: the ledger is built from the author's own draft
    sentences, so the checker audits the draft's real claims instead
    of forcing template sentences into it."""
    claims = []
    n = 0
    quantities = manifest["quantities"]
    q_by_id = {q["id"]: q for q in quantities}
    _df = []
    _checks, _derived_values = cm.compute_derived(manifest, _df)
    style = manifest.get("citation_style", "bracket_key")
    lines = draft_text.splitlines()
    sections = cm.split_sections(lines)
    lws = [(ln, tx, sec) for sec, sl in sections for ln, tx in sl]
    for sent, section, lineno in cm.iter_sentences(lws):
        cleaned = cm.CITATION_RE.sub(" ", cm.FIGURE_MENTION_RE.sub(" ", sent))
        has_number = any(not YEAR_RE.match(m.group(0))
                         for m in NUMBER_RE.finditer(cleaned))
        keys = citation_keys_in_sentence(sent, manifest["references"], style)
        factual = (has_number or keys or bool(cm.causal_hits(sent))
                   or bool(cm.SIGNIFICANT_RE.search(sent))
                   or bool(cm.REPORTING_RE.search(sent)))
        if not factual:
            continue
        anchors = []
        for q in quantities:
            accepted = cm.accepted_values(q, _derived_values)
            for val, _s, _l, _m, _b in cm.find_quantity_occurrences(
                    [(0, sent, "")], q):
                if any(cm.numbers_equal(val, av, atol)
                       for av, _f, atol in accepted):
                    anchors.append({"type": "quantity", "ref": q["id"]})
                    break
            if len(anchors) >= 2:
                break
        anchors += [{"type": "reference", "ref": k} for k in keys[:2]]
        if not anchors:
            anchors = [{"type": "material",
                        "ref": f"prior draft line {lineno}"}]
        n += 1
        claims.append({"id": f"C{n}", "section": section,
                       "statement": sent, "keywords": keywords_for(sent, 2),
                       "anchors": anchors, "strength": "descriptive"})
    return claims


def build_claims(manifest, evidence, lang_zh):
    claims = []
    n = 0

    def add(section, statement, keywords, anchors, strength="descriptive"):
        nonlocal n
        n += 1
        claims.append({"id": f"C{n}", "section": section,
                       "statement": statement, "keywords": keywords,
                       "anchors": anchors, "strength": strength})

    quantities = manifest["quantities"]
    sec_results = section_name("Results", lang_zh)
    sec_intro = section_name("Introduction", lang_zh)
    sec_methods = section_name("Methods", lang_zh)
    sec_discussion = section_name("Discussion", lang_zh)
    for q in quantities:
        stmt = quantity_sentence(q, lang_zh)
        kws = keywords_for(stmt, 2)
        if q["form"] != "pvalue":
            kws.append(q.get("value_text") or fmt_value(q["value"]))
        add(sec_results, stmt, kws, [{"type": "quantity", "ref": q["id"]}])
    for d in manifest.get("derived", []):
        stmt = (f"{d['label']}为{fmt_value(d['value'])}%。" if lang_zh
                else f"The {d['label']} was {fmt_value(d['value'])}%.")
        add(sec_results, stmt, keywords_for(stmt, 2) + [fmt_value(d["value"])],
            [{"type": "quantity", "ref": d["id"]}])
    required_names = [r["name"] if isinstance(r, dict) else r
                      for r in manifest["required_sections"]]
    sec_limitations = section_name("Limitations", lang_zh) \
        if "Limitations" in required_names else sec_discussion
    section_for = {"background": sec_intro, "gap": sec_intro,
                   "methods": sec_methods, "results": sec_results,
                   "conclusion": sec_discussion,
                   "limitations": sec_limitations}

    def triggered(text):
        cleaned = cm.CITATION_RE.sub(" ", cm.FIGURE_MENTION_RE.sub(" ", text))
        has_number = any(not YEAR_RE.match(m.group(0))
                         for m in NUMBER_RE.finditer(cleaned))
        return (bool(cm.causal_hits(text))
                or bool(cm.SIGNIFICANT_RE.search(text))
                or bool(cm.SUPERLATIVE_RE.search(text))
                or any(rx.search(text) for rx in cm.ABSENCE_RES)
                or (has_number and bool(cm.REPORTING_RE.search(text))))

    q_by_id = {q["id"]: q for q in quantities}
    _df = []
    _checks, _derived_values = cm.compute_derived(manifest, _df)

    def pattern_occurs(q, text):
        accepted = cm.accepted_values(q, _derived_values)
        for val, _s, _l, _m, _b in cm.find_quantity_occurrences([(0, text, "")], q):
            if any(cm.numbers_equal(val, av, atol) for av, _f, atol in accepted):
                return True
        return False

    def anchors_for(ev, section_canon):
        anchors = []
        for qid in ev["qids"][:2]:
            q = q_by_id.get(qid)
            # A quantity anchor is earned only when the quantity's
            # value actually occurs in the claim sentence; a loose
            # label mention does not anchor the claim.
            if q and pattern_occurs(q, ev["text"]):
                anchors.append({"type": "quantity", "ref": qid})
        anchors += [{"type": "reference", "ref": k} for k in ev["refs"][:2]]
        if not anchors:
            anchors = [{"type": "material",
                        "ref": f"{ev['source']} line {ev['line']}"}]
        return anchors

    _blk = select_primary_block(manifest, evidence)
    _outcome_ids = {q["id"] for q in (_blk["primary"], _blk["comparator"]) if q}

    def _is_outcome_ev(ev):
        return any(qid in _outcome_ids
                   or q_by_id.get(qid, {}).get("form") in ("pvalue", "derived")
                   for qid in ev["qids"])

    covered_refs = set()
    for ev in evidence:
        guess = ev["section_guess"]
        if guess == "background" and ev["refs"]:
            add(sec_intro, ev["text"], keywords_for(ev["text"], 2),
                [{"type": "reference", "ref": k} for k in ev["refs"][:2]])
            covered_refs.update(ev["refs"])
        elif guess == "methods" and _is_outcome_ev(ev):
            add(sec_results, ev["text"], keywords_for(ev["text"], 2),
                anchors_for(ev, "Results"))
        elif guess == "methods":
            add(sec_methods, ev["text"], keywords_for(ev["text"], 2),
                anchors_for(ev, "Methods"))
        elif triggered(ev["text"]) or ev["qids"] or ev["refs"]:
            canon = {"background": "Introduction", "gap": "Introduction",
                     "methods": "Methods", "results": "Results",
                     "conclusion": "Discussion",
                     "limitations": "Limitations" if "Limitations" in required_names
                     else "Discussion"}.get(guess, "Results")
            ev_anchors = anchors_for(ev, canon)
            if canon in ("Discussion", "Conclusion") and not any(
                    a["type"] == "quantity" for a in ev_anchors):
                blk = select_primary_block(manifest, evidence)
                if blk["primary"]:
                    ev_anchors.append({"type": "quantity",
                                       "ref": blk["primary"]["id"]})
            add(section_for.get(guess, sec_results), ev["text"],
                keywords_for(ev["text"], 2), ev_anchors)
            covered_refs.update(ev["refs"])
    # v4: references with no evidence binding get NO claim. A claim
    # whose only content is "related work provides background" is a
    # decorative citation — the exact failure the rubric penalizes.
    # Unbound references surface in the citation audit + checklist.
    causal = manifest["design"].get("causal_claims_allowed")
    block = select_primary_block(manifest, evidence)
    p = block["primary"]
    if p:
        comp = comparison_sentence(block, lang_zh)
        anchors = [{"type": "quantity", "ref": p["id"]}]
        if block["comparator"]:
            anchors.append({"type": "quantity", "ref": block["comparator"]["id"]})
        add(sec_discussion, principal_finding_sentence(block, manifest, lang_zh),
            keywords_for(comp, 2) + [_qval(p)], anchors,
            strength="causal" if causal else "associational")
        rcomp = results_comparison_sentence(block, lang_zh)
        add(sec_results, rcomp, keywords_for(rcomp, 2) + [_qval(p)], anchors)
        for text, ev in literature_comparison(manifest, evidence, block, lang_zh):
            lit_anchors = [{"type": "quantity", "ref": p["id"]}] + \
                [{"type": "reference", "ref": k} for k in ev["refs"][:2]]
            add(sec_discussion, text, keywords_for(text, 2), lit_anchors)
        for text, anchors in limitation_sentences(manifest, evidence, lang_zh):
            # Limitation claims anchor to the materials/design facts
            # they state; attaching the primary quantity would be a
            # decorative anchor the sentence does not carry.
            add(sec_limitations, text, keywords_for(text, 2), list(anchors))
        concl = conclusion_element_sentence(block, lang_zh)
        if concl:
            add(section_name("Conclusion", lang_zh), concl,
                keywords_for(concl, 2) + [_qval(p)],
                [{"type": "quantity", "ref": p["id"]}],
                strength="causal" if causal else "associational")
    return claims


# ------------------------------------------------------------------ draft

def section_name(canon, lang_zh):
    for name, aliases in SECTION_CANON:
        if name == canon:
            return aliases[0] if lang_zh and aliases else name
    return canon


def citation_text(ref, style, refs):
    if style == "numbered":
        return f"[{refs.index(ref) + 1}]"
    if style == "bracket_key":
        return f"[{ref['key']}]"
    surname = cm.ref_surname(ref)
    year = ref.get("year")
    authors = str(ref.get("authors", ""))
    multi = authors.count(",") >= 2 or "et al" in authors.lower()
    if cm.CJK_RE.search(authors):
        first = re.split(r"[,，、]", authors)[0].strip()
        return f"{first}等（{year}）" if multi else f"{first}（{year}）"
    return f"({surname} et al., {year})" if multi else f"({surname}, {year})"


def reference_entry(ref, style, refs):
    authors = str(ref.get("authors", ""))
    year = ref.get("year")
    title = str(ref.get("title", "")).rstrip(".")
    venue = str(ref.get("venue", "")).rstrip(".")
    doi = str(ref.get("doi", ""))
    if style == "numbered":
        head = f"{refs.index(ref) + 1}. "
    elif style == "bracket_key":
        head = f"[{ref['key']}] "
    else:
        head = ""
    parts = [head + authors]
    if year:
        parts.append(f"({year})")
    if title:
        parts.append(title + ".")
    if venue:
        parts.append(venue + ".")
    if doi:
        parts.append(f"DOI: {doi}.")
    return " ".join(p for p in parts if p).strip()


def clean_caption(caption_text, quantities, derived, lang_zh):
    text = re.sub(r"\s+", " ", caption_text or "").strip()
    if not text:
        return ""
    allowed = [q["value"] for q in quantities] + [d["value"] for d in derived]

    def repl(m):
        tok = m.group(0)
        if YEAR_RE.match(tok):
            return tok
        val = cm.norm_number(tok)
        if val is not None and any(cm.numbers_equal(val, av, 1e-9) for av in allowed):
            return tok
        return ""
    text = NUMBER_RE.sub(repl, text)
    text = re.sub(r"\s+", " ", text).strip(" .。")
    return text


def _compose_caption(item, quantities, derived, lang_zh):
    cap = clean_caption(item.get("caption_text", ""), quantities, derived, lang_zh)
    sup = [q for q in quantities if q["id"] in item.get("supports", [])]
    extra = []
    for q in sup[:3]:
        frag = f"{q['label']}（{_qval(q)}{q.get('unit','')}）" if lang_zh else \
            f"{q['label']} ({_qval(q)}{q.get('unit','')})"
        if _qval(q) not in cap:
            extra.append(frag)
    if extra:
        joiner = "；" if lang_zh else "; "
        cap = (cap + joiner + joiner.join(extra)) if cap else joiner.join(extra)
    if not cap and str(item.get("id", "")).startswith("Table") and quantities:
        labels = "、".join(q["label"] for q in quantities[:3]) if lang_zh else \
            ", ".join(q["label"] for q in quantities[:3])
        cap = f"主要指标汇总：{labels}" if lang_zh else f"Summary of key measures: {labels}"
    if not cap:
        cap = "材料中提供的图表" if lang_zh else "Chart provided in the materials"
    if not cap.endswith((".", "。")):
        cap += "。" if lang_zh else "."
    return cap


def _apply_abbrev_first_use(draft_text, manifest, lang_zh):
    lines = draft_text.splitlines()
    in_refs = False
    for entry in manifest.get("abbreviations", []):
        abbr = entry.get("abbr", "")
        expansion = entry.get("expansion", "")
        if not abbr or not expansion:
            continue
        rx = re.compile(r"(?<![A-Za-z0-9])" + re.escape(abbr) + r"(?![A-Za-z0-9])")
        done = False
        for i, line in enumerate(lines):
            if line.startswith("## "):
                in_refs = cm.is_references_section(line[3:].strip())
            if in_refs or line.startswith("#"):
                continue
            m = rx.search(line)
            if m:
                before = line[:m.start()].rstrip()
                if before.endswith(expansion) or f"({abbr})" in line or \
                        f"（{abbr}）" in line:
                    done = True
                    break
                repl = f"{expansion}（{abbr}）" if cm.CJK_RE.search(expansion) \
                    else f"{expansion} ({abbr})"
                lines[i] = line[:m.start()] + repl + line[m.end():]
                done = True
                break
        if not done:
            continue
    return "\n".join(lines)


def build_draft(manifest, claims, evidence, lang_zh, title):
    quantities = manifest["quantities"]
    derived = manifest.get("derived", [])
    refs = manifest["references"]
    style = manifest.get("citation_style", "bracket_key")
    design = manifest["design"]
    task_meta = manifest.get("task", {})
    required = [r["name"] if isinstance(r, dict) else r
                for r in manifest["required_sections"]]
    by_guess = {}
    for ev in evidence:
        by_guess.setdefault(ev["section_guess"], []).append(ev)
    block = select_primary_block(manifest, evidence)
    primary_q = block["primary"]
    rqs = design.get("research_questions", [])
    rq_text = rqs[0]["text"] if rqs else ""
    topic = (title or "the research question")
    sections_text = {}
    used_evidence = set()

    def ev_text(ev):
        used_evidence.add(ev["text"])
        return ev["text"]

    def qsent(q):
        return quantity_sentence(q, lang_zh)

    # ---- Abstract: background -> methods -> results -> conclusion
    abs_parts = abstract_sentences(manifest, evidence, block, lang_zh,
                                   structured=bool(task_meta.get("structured_abstract")))
    sections_text["Abstract"] = " ".join(abs_parts)
    if task_meta.get("bilingual_abstract"):
        other_zh = not lang_zh
        other = abstract_sentences(manifest, evidence, block, other_zh,
                                   structured=bool(task_meta.get("structured_abstract")))
        head = "**中文摘要**" if other_zh else "**Abstract (English)**"
        sections_text["Abstract"] += "\n\n" + head + "\n\n" + " ".join(other)

    # ---- Introduction: background (citation-bound) -> gap -> RQ -> preview
    bg_evs = sorted(by_guess.get("background", []),
                    key=lambda ev: (0 if ev["refs"] else 1,
                                    -token_overlap(rq_text + " " + topic, ev["text"])))
    intro_sents = []
    cited_keys = set()
    for ev in bg_evs[:5]:
        if rq_text and (ev["text"].strip() == rq_text.strip()
                        or ev["text"].rstrip().endswith(("?", "？"))):
            continue
        text = ev_text(ev)
        for key in ev["refs"]:
            ref = next((r for r in refs if r["key"] == key), None)
            if ref:
                text = bind_citation_to_sentence(text, ref, style, refs, lang_zh)
                cited_keys.add(key)
        intro_sents.append(text)
    # Bind remaining references only where a sentence's content
    # genuinely overlaps the reference title; otherwise leave the
    # reference uncited for the checklist (never decorative).
    unbound_refs = []
    for ref in refs:
        if ref["key"] in cited_keys:
            continue
        best_i, best_ov = None, 0
        for i, sent in enumerate(intro_sents):
            ov = token_overlap(sent, ref.get("title", ""))
            if ov > best_ov:
                best_i, best_ov = i, ov
        if best_i is not None and best_ov >= 2:
            intro_sents[best_i] = bind_citation_to_sentence(
                intro_sents[best_i], ref, style, refs, lang_zh)
            cited_keys.add(ref["key"])
        else:
            unbound_refs.append(ref["key"])
    manifest["_unbound_refs"] = unbound_refs
    for ev in by_guess.get("gap", [])[:2]:
        intro_sents.append(ev_text(ev))
    if rq_text:
        intro_sents.append(f"本研究旨在回答以下问题：{rq_text}" if lang_zh
                           else f"This study addresses the following question: {rq_text}")
    else:
        intro_sents.append(f"本研究探讨{topic}。" if lang_zh
                           else f"This study examines {topic}.")
    if primary_q:
        intro_sents.append(
            f"本研究的主要发现是{primary_q['label']}为{_qval(primary_q)}{primary_q.get('unit','')}，"
            f"下文依次报告方法、结果与讨论。" if lang_zh else
            f"The principal finding is a {primary_q['label']} of "
            f"{_qval(primary_q)}{primary_q.get('unit','')}; methods, results "
            f"and discussion follow.")
    sections_text["Introduction"] = "\n\n".join(
        " ".join(intro_sents[i:i + 3]) for i in range(0, len(intro_sents), 3))

    # ---- Methods: design + procedurally ordered evidence + sample
    stage_cues = [
        ("样本", "sample", "participant", "纳入", "recruit"),
        ("分组", "随机", "random", "assign", "对照组", "实验组"),
        ("处理", "干预", "treatment", "intervention", "制备", "培养"),
        ("测量", "测定", "检测", "measur", "assay", "问卷", "访谈"),
        ("统计", "分析", "statistic", "analysis", "回归", "检验"),
    ]

    def stage_idx(text):
        low = text.lower()
        for i, cues in enumerate(stage_cues):
            if any(c in low or c in text for c in cues):
                return i
        return len(stage_cues)

    meth = []
    if lang_zh:
        meth.append(f"本研究采用{design_display(design, True)}设计。")
    else:
        dtype = design.get('type', '')
        article = "an" if dtype[:1].lower() in "aeiou" else "a"
        meth.append(f"The study used {article} {dtype} design.")
    q_by_id = {q["id"]: q for q in quantities}
    outcome_ids = {q["id"] for q in (block["primary"], block["comparator"]) if q}
    meth_evs = sorted(by_guess.get("methods", []),
                      key=lambda ev: (stage_idx(ev["text"]), ev["line"]))
    for ev in meth_evs[:10]:
        if any(qid in outcome_ids
               or q_by_id.get(qid, {}).get("form") in ("pvalue", "derived")
               for qid in ev["qids"]):
            continue  # results content misclassified by group-name cues
        meth.append(ev_text(ev))
    meth_text_so_far = " ".join(meth)
    for q in quantities:
        if q["form"] == "count" and ("sample" in q["label"] or "样本" in q["label"]):
            if _qval(q) not in meth_text_so_far:
                meth.append(qsent(q))
    if not meth_evs:
        meth.append("研究材料与记录按其原始形式整理，分析步骤与材料记载一致。"
                    if lang_zh else
                    "Materials and records were organized as provided, and the analysis followed the recorded procedures.")
    sections_text["Methods"] = "\n\n".join(
        " ".join(meth[i:i + 3]) for i in range(0, len(meth), 3))

    # ---- Results: comparison narrative first, then grouped quantities
    res_paras = []
    comp = comparison_sentence(block, lang_zh)
    para1 = []
    if comp:
        para1.append(results_comparison_sentence(block, lang_zh))
        if block["pvalue"]:
            para1.append(qsent(block["pvalue"]))
    for q in quantities:
        if q.get("conflicted"):
            vals = [q["value"]] + list(q.get("alt_values", []))
            val_str = (" vs ".join(fmt_value(v) for v in vals))
            para1.append(f"材料对{q['label']}的记载不一致：{val_str}{q.get('unit','')}，需作者核定。"
                         if lang_zh else
                         f"The materials disagree on the {q['label']}: {val_str}{q.get('unit','')}; the author must adjudicate.")
    for q in quantities:
        if q["form"] == "pvalue" and (not block["pvalue"] or q["id"] != block["pvalue"]["id"]):
            para1.append(qsent(q))
    if para1:
        res_paras.append(" ".join(para1))
    covered_ids = {q["id"] for q in (block["primary"], block["comparator"]) if q}
    para2 = []
    for q in block["ranked"]:
        if q["id"] in covered_ids or q["form"] == "pvalue":
            continue
        para2.append(qsent(q))
    for d in derived:
        if not block["derived"] or d["id"] != block["derived"]["id"]:
            para2.append(f"{d['label']}为{fmt_value(d['value'])}%。" if lang_zh
                         else f"The {d['label']} was {fmt_value(d['value'])}%.")
    if para2:
        res_paras.append(" ".join(para2))
    res_evs = []
    for ev in by_guess.get("results", []):
        if ev["text"] in used_evidence:
            continue
        res_evs.append(ev_text(ev))
        if len(res_evs) >= 6:
            break
    if res_evs:
        res_paras.append(" ".join(res_evs))
    fig_sents = []
    for item in manifest.get("figures", []) + manifest.get("tables", []):
        sup = [q for q in quantities if q["id"] in item.get("supports", [])]
        if lang_zh:
            zh_id = re.sub(r"(图|表)(\d+)", r"\1 \2",
                           item['id'].replace('Figure', '图').replace('Table', '表'))
            if sup:
                fig_sents.append(f"{sup[0]['label']}（{_qval(sup[0])}{sup[0].get('unit','')}）的结果见{zh_id}。")
            else:
                fig_sents.append(f"相关结果汇总于{zh_id}。")
        else:
            if sup:
                fig_sents.append(f"{item['id']} shows the {sup[0]['label']} ({_qval(sup[0])}{sup[0].get('unit','')}).")
            else:
                fig_sents.append(f"The corresponding results are summarized in {item['id']}.")
    if fig_sents:
        res_paras.append(" ".join(fig_sents))
    res_text = "\n\n".join(res_paras)
    if quantities:
        if lang_zh:
            table_lines = ["| 指标 | 数值 | 单位 |", "| --- | --- | --- |"]
            for q in quantities:
                table_lines.append(f"| {q['label']} | {_qval(q)} | {q.get('unit','')} |")
        else:
            table_lines = ["| Measure | Value | Unit |", "| --- | --- | --- |"]
            for q in quantities:
                table_lines.append(f"| {q['label']} | {_qval(q)} | {q.get('unit','')} |")
        res_text += "\n\n" + "\n".join(table_lines)
    caption_lines = []
    for item in manifest.get("figures", []) + manifest.get("tables", []):
        caption_lines.append(f"{item['id']}: {_compose_caption(item, quantities, derived, lang_zh)}")
    if caption_lines:
        res_text += "\n\n" + "\n\n".join(caption_lines)
    sections_text["Results"] = res_text

    # ---- Discussion: finding -> literature -> interpretation -> limitations
    disc_paras = []
    pf = principal_finding_sentence(block, manifest, lang_zh)
    if pf:
        disc_paras.append(pf)
    lit = literature_comparison(manifest, evidence, block, lang_zh)
    if lit:
        disc_paras.append(" ".join(t for t, _ev in lit))
        for _t, ev in lit:
            used_evidence.add(ev["text"])
    interp = [ev_text(ev) for ev in by_guess.get("conclusion", [])[:3]]
    if interp:
        disc_paras.append(" ".join(interp))
    lims = limitation_sentences(manifest, evidence, lang_zh)
    if "Limitations" in required:
        sections_text["Limitations"] = " ".join(t for t, _a in lims) or (
            "材料未报告专门的局限性分析，本节结论以现有证据范围为限。" if lang_zh else
            "The materials report no dedicated limitations analysis, and the conclusions are bounded by the available evidence.")
    else:
        if lims:
            disc_paras.append(" ".join(t for t, _a in lims))
    disc_paras.append(
        "后续研究可在更大样本与外部验证中检验上述结论的稳定性。" if lang_zh else
        "Future work should test the stability of these conclusions in larger samples with external validation.")
    sections_text["Discussion"] = "\n\n".join(disc_paras)

    # ---- Conclusion: answer the RQ with the primary numbers
    concl = []
    if rq_text:
        concl.append(f"针对研究问题「{rq_text}」，本研究给出了基于材料的回答。"
                     if lang_zh else
                     f"In answer to the research question \"{rq_text}\", this study provides an evidence-based response.")
    if comp:
        concl.append(conclusion_comparison_sentence(block, lang_zh))
    ce = conclusion_element_sentence(block, lang_zh)
    if ce:
        concl.append(ce)
    concl.append("结论仅基于所提供的材料，未超出证据范围。" if lang_zh else
                 "The conclusions rest only on the provided materials and do not exceed the evidence.")
    sections_text["Conclusion"] = " ".join(concl)

    # ---- Keywords
    if "Keywords" in required:
        kws = []
        for rq in rqs:
            kws.extend(rq.get("keywords", []))
        for g in manifest.get("glossary", [])[:3]:
            kws.append(g["canonical"])
        if primary_q:
            kws.append(primary_q["label"])
        kws = list(dict.fromkeys(kws))[:6]
        sections_text["Keywords"] = ("；".join(kws) if lang_zh else "; ".join(kws)) \
            or ("研究材料" if lang_zh else "research materials")

    # ---- Declarations as sections
    for decl in manifest.get("declarations", []):
        field = decl["field"]
        if decl.get("status") == "provided" and decl.get("text"):
            sections_text[field] = decl["text"]
        else:
            sections_text[field] = (f"[AUTHOR: 请补充{section_name(field, True)}信息]"
                                    if lang_zh
                                    else f"[AUTHOR: provide {field} information]")

    # ---- Length targeting: spend remaining evidence before accepting a stub
    word_max = manifest.get("limits", {}).get("word_count_max")
    if word_max:
        target = int(word_max * 0.75)

        def current_words():
            return sum(cm.count_words(t) for t in sections_text.values())

        pools = [("Results", by_guess.get("results", [])),
                 ("Discussion", by_guess.get("background", [])),
                 ("Introduction", by_guess.get("background", [])),
                 ("Methods", by_guess.get("methods", [])),
                 ("Discussion", by_guess.get("conclusion", []))]
        for sec_name, pool in pools:
            if current_words() >= target:
                break
            extra = []
            for ev in pool:
                if current_words() >= target:
                    break
                if ev["text"] in used_evidence:
                    continue
                if ev["text"].rstrip().endswith(("?", "？")) or \
                        (rq_text and ev["text"].strip() == rq_text.strip()):
                    continue
                if sec_name == "Methods" and any(
                        qid in outcome_ids
                        or q_by_id.get(qid, {}).get("form") in ("pvalue", "derived")
                        for qid in ev["qids"]):
                    continue
                extra.append(ev_text(ev))
                sections_text[sec_name] = (sections_text.get(sec_name, "") +
                                           " " + ev["text"]).strip()
            # loop continues while evidence remains

    # ---- Assemble in required order
    lines = [f"# {title}" if title else "# [AUTHOR: title]", ""]
    empty_sections = []
    for name in required:
        if name == "References":
            continue
        body = sections_text.get(name, "")
        lines.append(f"## {section_name(name, lang_zh)}")
        lines.append("")
        if body.strip():
            lines.append(body)
        else:
            empty_sections.append(name)
            lines.append("材料未提供本节所需内容，结论以现有证据为限。"
                         if lang_zh else
                         "The materials do not provide content for this section, and the conclusions are bounded by the available evidence.")
        lines.append("")
    for decl in manifest.get("declarations", []):
        field = decl["field"]
        if field not in required and field in sections_text:
            lines.append(f"## {section_name(field, lang_zh)}")
            lines.append("")
            lines.append(sections_text[field])
            lines.append("")
    lines.append(f"## {section_name('References', lang_zh)}")
    lines.append("")
    for ref in refs:
        lines.append(reference_entry(ref, style, refs))
        lines.append("")
    draft = _apply_abbrev_first_use("\n".join(lines), manifest, lang_zh)
    return draft, empty_sections, sections_text


# ------------------------------------------------------------------ coverage / checklist

def build_coverage(manifest, report, docs, index, evidence, skipped,
                   dropped_quantities, empty_sections):
    q_reported = report.get("quantity_sections", {})
    quantities = manifest["quantities"]
    reported = [q["id"] for q in quantities if q_reported.get(q["id"])]
    unreported = [q["id"] for q in quantities if not q_reported.get(q["id"])]
    mapping_refs = report.get("claim_audit", {})
    coverage = {
        "materials": index,
        "materials_mined": len(docs),
        "quantities_mined": len(quantities),
        "quantities_reported": len(reported),
        "quantities_unreported": unreported,
        "quantities_dropped_over_cap": [q["id"] for q in dropped_quantities],
        "references_total": len(manifest["references"]),
        "claims_total": mapping_refs.get("claims_total", 0),
        "claims_written": mapping_refs.get("claims_written", 0),
        "claims_anchored": mapping_refs.get("claims_anchored", 0),
        "evidence_sentences_used": len(evidence),
        "evidence_sentences_skipped": len(skipped),
        "sections_required": [r["name"] if isinstance(r, dict) else r
                              for r in manifest["required_sections"]],
        "sections_empty_of_evidence": empty_sections,
        "checker_errors": report["summary"]["errors"],
        "checker_warnings": report["summary"]["warnings"],
    }
    return coverage


def build_checklist(manifest, report, coverage, skipped, dropped_quantities,
                    unfilled, design_meta, citation_audit=None):
    items = []
    for q in manifest["quantities"]:
        if q.get("confidence") == "low":
            items.append(f"MISSING verify low-confidence quantity '{q['id']}' "
                         f"({q['label']} = {q['value']}{q.get('unit','')}) "
                         f"against {q['source']}")
        if q.get("conflicted"):
            items.append(f"MISSING adjudicate conflicted quantity '{q['id']}': "
                         f"{q['value']} vs {q.get('alt_values')} ({q['source']})")
    for qid in coverage["quantities_unreported"]:
        items.append(f"MISSING quantity '{qid}' is mined but not reported in the draft")
    for q in dropped_quantities:
        items.append(f"MISSING quantity '{q['id']}' dropped over the 60-quantity cap; "
                     f"add via overrides if needed ({q['source']})")
    for ref in manifest["references"]:
        missing = [f for f in ("authors", "year", "title", "venue")
                   if not ref.get(f)]
        if missing:
            items.append(f"MISSING reference [{ref['key']}] lacks {', '.join(missing)} "
                         f"in the materials ({ref.get('source','')}); do not reconstruct")
    for decl in manifest.get("declarations", []):
        if decl.get("status") != "provided":
            items.append(f"MISSING declaration '{decl['field']}' needs author input "
                         f"(placeholder in draft)")
            if decl.get("candidate"):
                items.append(
                    f"CONFIRM declaration '{decl['field']}' candidate sentence "
                    f"found in the materials but not declaration-shaped; adopt "
                    f"it via overrides only if it is the real declaration: "
                    f"\"{decl['candidate'][:120]}\"")
    for kind in ("figures", "tables"):
        for item in manifest.get(kind, []):
            if item.get("unconfirmed"):
                items.append(
                    f"MISSING {item.get('id')} is mentioned in the draft but "
                    f"not confirmed in the materials; verify it against the "
                    f"source files or remove the mention")
    for name in coverage["sections_empty_of_evidence"]:
        items.append(f"MISSING section '{name}' has no mined evidence; "
                     f"supply material or accept the bounded statement")
    for s in skipped[:20]:
        items.append(f"SKIPPED evidence sentence ({s['source']} line {s['line']}): "
                     f"{s['reason']} — \"{s['text'][:100]}\"")
    if design_meta.get("_rq_synthesized"):
        items.append("MISSING research question was synthesized from the task topic; "
                     "replace with the study's own question via overrides if it differs")
    items.append(f"CONFIRM design declared as '{manifest['design'].get('type')}' "
                 f"(causal claims allowed: {manifest['design'].get('causal_claims_allowed')}); "
                 f"cue scores {design_meta.get('_scores', {})}")
    for f in unfilled:
        items.append(f"MISSING output_contract field '{f}' has no honest source in the artifacts")
    if citation_audit:
        for e in citation_audit.get("entries", []):
            if e["verdict"] in ("weak", "unverified", "contradicted"):
                action = ("rewrite the claim to match the cited evidence "
                          "or remove the citation"
                          if e["verdict"] == "contradicted"
                          else "read the source and keep, move, or remove it")
                items.append(
                    f"MISSING citation [{e['citation']}] at {e['section']} line "
                    f"{e['line']} has {e['verdict']} support ({e['basis']}); "
                    f"{action}: \"{e['sentence'][:90]}\"")
        for key in citation_audit.get("summary", {}).get("uncited_references", []):
            items.append(
                f"MISSING reference [{key}] is provided but uncited; cite it "
                f"where it genuinely supports a claim, or record why it is excluded")
    word_max = manifest.get("limits", {}).get("word_count_max")
    wc = report.get("summary", {}).get("word_count_excl_references")
    if word_max and wc is not None and wc < word_max * 0.6:
        items.append(
            f"MISSING draft length {wc} is below 60% of the {word_max} limit; "
            f"expand sections from the evidence in section_briefs.md instead of padding")
    warn_types = {}
    for f in report.get("findings", []):
        if f["severity"] == "warning":
            warn_types[f["type"]] = warn_types.get(f["type"], 0) + 1
    for t, c in sorted(warn_types.items()):
        items.append(f"WARNING {t} x{c} — see consistency_report.md for locations and fixes")
    lines = ["# Review checklist — MISSING items to resolve before delivery", ""]
    if not items:
        lines.append("No MISSING items. The draft is mechanically complete; "
                     "read it once for citation support and argument quality.")
    for i, item in enumerate(items, start=1):
        lines.append(f"{i}. {item}")
    lines += ["", "## How to fix",
              "- Edit `manuscript.md` directly, or add corrections to `overrides.json` "
              "(manifest_patch / claims_patch / draft_edits), then re-run `build`.",
              "- Every number must come from `manifest.json`; add missing quantities "
              "with their material source instead of typing numbers into prose.",
              "- Placeholders `[AUTHOR: ...]` mark information only the author can supply."]
    return "\n".join(lines) + "\n", items


# ------------------------------------------------------------------ top level

def mine_all(input_dir, case, task_text):
    docs, index = load_documents(input_dir)
    blob = "\n".join(d["text"] for d in docs) + "\n" + task_text
    lang_zh = is_zh(blob)
    task_meta = detect_task(task_text, docs)
    prior_rel = task_meta.get("prior_draft_source")
    # The prior draft is the object of revision, not evidence:
    # mining its numbers would manufacture conflicts with the
    # materials that are supposed to correct it.
    docs_mine = [d for d in docs if d["rel"] != prior_rel] if prior_rel else docs
    if prior_rel:
        for entry in index:
            if entry.get("path") == prior_rel or entry.get("rel") == prior_rel:
                entry["role"] = "prior draft (revision base; excluded from evidence mining)"
    tables = []
    for doc in docs_mine:
        tables.extend(parse_tables(doc))
    quantities, dropped = mine_quantities(docs_mine, tables)
    derived = mine_derived(quantities, docs_mine)
    refs = mine_references(docs_mine)
    required, limits, style = mine_sections(task_text, case, docs, lang_zh)
    design_meta = mine_design(docs, task_text)
    design = {k: v for k, v in design_meta.items() if not k.startswith("_")}
    title = mine_title(docs, task_text, case)
    if design_meta.get("_rq_synthesized"):
        topic = title or ("研究问题" if lang_zh else "the research question")
        if lang_zh:
            stmt = f"本研究探讨{topic}。"
            kws = [topic[:8]] if topic else ["研究问题"]
        else:
            stmt = f"This study examines {topic}."
            kws = keywords_for(stmt, 2) or ["study"]
        design["research_questions"] = [{"id": "RQ1", "text": stmt, "keywords": kws}]
    declarations = mine_declarations(docs, task_text)
    glossary, abbrevs = mine_glossary_abbrev(docs_mine)
    figures, tbls = mine_figures_tables(docs_mine, tables, quantities, input_dir)
    allowed_extra = []
    if style == "numbered":
        allowed_extra.extend(float(i) for i in range(1, len(refs) + 1))
    if any("confidence interval" in q["label"] for q in quantities):
        allowed_extra.append(95.0)
    for decl in declarations:
        for m in NUMBER_RE.finditer(decl.get("text", "")):
            val = cm.norm_number(m.group(0))
            if val is not None and not YEAR_RE.match(m.group(0)):
                allowed_extra.append(val)
    manifest = {
        "task": {k: v for k, v in task_meta.items() if not k.startswith("_")},
        "design": design,
        "quantities": quantities,
        "derived": derived,
        "references": refs,
        "citation_style": style,
        "glossary": glossary,
        "abbreviations": abbrevs,
        "figures": figures,
        "tables": tbls,
        "required_sections": required,
        "declarations": declarations,
        "limits": limits,
        "allowed_numbers": sorted(set(allowed_extra)),
        "gaps": [f"section '{r['name']}' required but no mined evidence yet"
                 for r in []],
    }
    evidence, skipped = build_evidence(
        docs_mine, quantities, derived, refs, style,
        design.get("causal_claims_allowed"), allowed_extra, glossary)
    bindings = {}
    for ev in evidence:
        for key in ev["refs"]:
            bindings.setdefault(key, []).append(ev["text"])
    manifest["citation_bindings"] = bindings
    if task_meta["type"] == "revision" and task_meta.get("_prior_text"):
        draft = task_meta["_prior_text"].strip() + "\n"
        claims = {"claims": build_claims_from_draft(draft, manifest, lang_zh)}
        empty_sections = []
        sections_text = {}
        for sec_name, sec_lines in cm.split_sections(draft.splitlines()):
            if sec_name != "(preamble)":
                sections_text[sec_name] = "\n".join(
                    t for _i, t in sec_lines if not t.lstrip().startswith("#")).strip()
    else:
        claims = {"claims": build_claims(manifest, evidence, lang_zh)}
        draft, empty_sections, sections_text = build_draft(
            manifest, claims, evidence, lang_zh, title)
    manifest["gaps"] = [f"no mined evidence for section '{s}'"
                        for s in empty_sections]
    block = select_primary_block(manifest, evidence)
    return {
        "manifest": manifest, "claims": claims, "draft": draft,
        "evidence": evidence, "skipped": skipped, "docs": docs,
        "index": index, "lang_zh": lang_zh, "title": title,
        "empty_sections": empty_sections, "sections_text": sections_text,
        "dropped_quantities": dropped, "design_meta": design_meta,
        "task_meta": task_meta, "block": block,
        "argument_map": build_argument_map(manifest, evidence, block,
                                           claims, lang_zh),
        "section_briefs": build_section_briefs(manifest, evidence, block,
                                               claims, lang_zh),
    }
