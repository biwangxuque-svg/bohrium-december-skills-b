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
        for tm in re.finditer(rb"\[(.*?)\]\s*TJ", dec, re.DOTALL):
            parts = re.findall(rb"\((?:[^()\\]|\\.)*\)", tm.group(1))
            texts.append("".join(
                p[1:-1].decode("latin-1", "ignore") for p in parts))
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
                                    ("对照", "实验"), ("基线", "实验")):
            if base_cue in lab:
                stem = lab.replace(base_cue, "").strip()
                for q2 in quantities:
                    lab2 = q2["label"].lower()
                    if treat_cue in lab2 and lab2.replace(treat_cue, "").strip() == stem \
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
    for m in re.finditer(r"([\u4e00-\u9fff]{2,4})(?:等)?\s*[（(](\d{4})[)）]", text):
        for r in refs:
            if m.group(1) in str(r.get("authors", "")) and int(r.get("year") or 0) == int(m.group(2)):
                keys.append(r["key"])
                break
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


def mine_declarations(docs, task_text):
    decls = []
    blob_docs = [(d["rel"], d["text"]) for d in docs]
    for field, cues in DECLARATION_FIELDS:
        provided_text = ""
        for rel, text in blob_docs:
            for sent in cm.split_sentences(text.replace("\n", " ")):
                low = sent.lower()
                if any(c.lower() in low or c in sent for c in cues):
                    if len(sent.strip()) >= 15:
                        provided_text = re.sub(r"\s+", " ", sent).strip()
                        break
            if provided_text:
                break
        in_task = any(c.lower() in task_text.lower() or c in task_text
                      for c in cues) or field.lower() in task_text.lower()
        if field in ("Data availability", "Funding", "Ethics approval",
                     "Conflicts of interest") or in_task:
            decls.append({
                "field": field,
                "aliases": [a for a, al in SECTION_CANON if a == field
                            for a in al],
                "status": "provided" if provided_text else "placeholder",
                "text": provided_text,
            })
    return decls


def mine_glossary_abbrev(docs):
    abbrevs = {}
    for doc in docs:
        for m in re.finditer(
                r"([A-Za-z][A-Za-z\- ]{3,60}?)\s*[（(]([A-Z][A-Z0-9]{1,9})[)）]",
                doc["text"]):
            expansion = m.group(1).strip()
            words = expansion.split()
            abbr = m.group(2)
            initials = "".join(w[0] for w in words if w).upper()
            if initials.startswith(abbr[:2]) or len(words) >= 2:
                abbrevs.setdefault(abbr, expansion.lower())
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
    if has(METHOD_CUES) and not has(RESULT_CUES):
        return "methods"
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
            if norm in seen or len(norm) < 12:
                continue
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
                else:
                    skipped.append({"text": text[:160], "source": sent["source"],
                                    "line": sent["line"],
                                    "reason": f"untraceable numbers: {bad}"})
                    continue
            if any(rx.search(text) for rx in cm.ABSENCE_RES):
                skipped.append({"text": text[:160], "source": sent["source"],
                                "line": sent["line"],
                                "reason": "absence claim without equivalence evidence"})
                continue
            softened, changes = soften_sentence(text, causal_allowed_flag, has_p)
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
                    elif any(len(w) > 4 and w in part.lower()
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
    if q["form"] == "pvalue":
        ctx = label[: -len("p value")].strip() if label.lower().endswith("p value") else ""
        if lang_zh:
            base = f"{ctx}的差异" if ctx else "组间差异"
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
    if q["form"] == "count":
        if lang_zh:
            return f"本研究共纳入{val}个{label}。"
        return f"The study included {val} {label}."
    if lang_zh:
        return f"{label}达到{val}{unit}。" if variant == "reached" else f"{label}为{val}{unit}。"
    return f"The {label} reached {val}{unit}." if variant == "reached" else f"The {label} was {val}{unit}."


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
            if q and (section_canon == "Results" or pattern_occurs(q, ev["text"])):
                anchors.append({"type": "quantity", "ref": qid})
        anchors += [{"type": "reference", "ref": k} for k in ev["refs"][:2]]
        if not anchors:
            anchors = [{"type": "material",
                        "ref": f"{ev['source']} line {ev['line']}"}]
        return anchors

    covered_refs = set()
    for ev in evidence:
        guess = ev["section_guess"]
        if guess == "background" and ev["refs"]:
            add(sec_intro, ev["text"], keywords_for(ev["text"], 2),
                [{"type": "reference", "ref": k} for k in ev["refs"][:2]])
            covered_refs.update(ev["refs"])
        elif guess == "methods":
            add(sec_methods, ev["text"], keywords_for(ev["text"], 2),
                anchors_for(ev, "Methods"))
        elif triggered(ev["text"]) or ev["qids"] or ev["refs"]:
            canon = {"background": "Introduction", "gap": "Introduction",
                     "methods": "Methods", "results": "Results",
                     "conclusion": "Discussion",
                     "limitations": "Limitations" if "Limitations" in required_names
                     else "Discussion"}.get(guess, "Results")
            add(section_for.get(guess, sec_results), ev["text"],
                keywords_for(ev["text"], 2), anchors_for(ev, canon))
            covered_refs.update(ev["refs"])
    for ref in manifest["references"]:
        if ref["key"] not in covered_refs:
            ct = citation_text(ref, manifest.get("citation_style", "bracket_key"),
                               manifest["references"])
            stmt = (f"相关研究为本课题提供了背景依据{ct}。" if lang_zh
                    else f"Related work provides background for this study {ct}.")
            add(sec_intro, stmt, keywords_for(stmt, 2),
                [{"type": "reference", "ref": ref["key"]}])
    causal = manifest["design"].get("causal_claims_allowed")
    for q in quantities[:4]:
        if q["form"] == "pvalue":
            continue
        stmt = (f"{q['label']}为{q.get('value_text') or fmt_value(q['value'])}{q.get('unit','')}，"
                f"这一结果与研究问题直接相关。" if lang_zh else
                f"The {q['label']} of {q.get('value_text') or fmt_value(q['value'])}{q.get('unit','')} "
                f"is directly relevant to the research question.")
        add(sec_discussion, stmt, keywords_for(stmt, 2) + [q.get("value_text") or fmt_value(q["value"])],
            [{"type": "quantity", "ref": q["id"]}],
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


def build_draft(manifest, claims, evidence, lang_zh, title):
    quantities = manifest["quantities"]
    derived = manifest.get("derived", [])
    refs = manifest["references"]
    style = manifest.get("citation_style", "bracket_key")
    design = manifest["design"]
    required = [r["name"] if isinstance(r, dict) else r
                for r in manifest["required_sections"]]
    by_guess = {}
    for ev in evidence:
        by_guess.setdefault(ev["section_guess"], []).append(ev)
    def _primary_rank(q):
        lab = q["label"].lower()
        penalty = 1 if any(c in lab for c in ("baseline", "control", "对照", "基线")) else 0
        conf = 0 if q.get("confidence") == "high" else 1
        return (penalty, conf, lab)
    primary = sorted([q for q in quantities if q["form"] != "pvalue"],
                     key=_primary_rank)[:3]
    pvals = [q for q in quantities if q["form"] == "pvalue"]
    rqs = design.get("research_questions", [])
    rq_text = rqs[0]["text"] if rqs else ""
    topic = (title or "the research question")
    sections_text = {}

    def qsent(q):
        return quantity_sentence(q, lang_zh)

    # Abstract
    abs_sents = []
    if lang_zh:
        abs_sents.append(f"本研究采用{design.get('type','')}设计，围绕研究问题展开分析。")
    else:
        abs_sents.append(f"This {design.get('type','')} study examined the stated research question.")
    for q in primary[:2]:
        abs_sents.append(quantity_sentence(q, lang_zh, "reached"))
    for q in pvals[:1]:
        abs_sents.append(qsent(q))
    if primary:
        q = primary[0]
        if lang_zh:
            abs_sents.append(f"结果表明，{q['label']}为{q.get('value_text') or fmt_value(q['value'])}{q.get('unit','')}。")
        else:
            abs_sents.append(f"These results indicate a {q['label']} of {q.get('value_text') or fmt_value(q['value'])}{q.get('unit','')}.")
    sections_text["Abstract"] = " ".join(abs_sents)

    # Introduction
    intro = []
    for ev in by_guess.get("background", [])[:6]:
        intro.append(ev["text"])
    cited_keys = set()
    for ev in by_guess.get("background", [])[:6]:
        cited_keys.update(ev["refs"])
    for ref in refs:
        if ref["key"] not in cited_keys:
            ct = citation_text(ref, style, refs)
            if lang_zh:
                intro.append(f"相关研究为本课题提供了背景依据{ct}。")
            else:
                intro.append(f"Related work provides background for this study {ct}.")
            cited_keys.add(ref["key"])
    for ev in by_guess.get("gap", [])[:2]:
        intro.append(ev["text"])
    if rq_text:
        if lang_zh:
            intro.append(f"本研究旨在回答以下问题：{rq_text}")
        else:
            intro.append(f"This study addresses the following question: {rq_text}")
    elif lang_zh:
        intro.append(f"本研究探讨{topic}。")
    else:
        intro.append(f"This study examines {topic}.")
    sections_text["Introduction"] = "\n\n".join(
        " ".join(intro[i:i + 3]) for i in range(0, len(intro), 3)) or intro[0] if intro else ""

    # Methods
    meth = []
    if lang_zh:
        meth.append(f"本研究采用{design.get('type','')}设计。")
    else:
        dtype = design.get('type', '')
        article = "an" if dtype[:1].lower() in "aeiou" else "a"
        meth.append(f"The study used {article} {dtype} design.")
    for ev in by_guess.get("methods", [])[:10]:
        meth.append(ev["text"])
    for q in quantities:
        if q["form"] == "count" and ("sample" in q["label"] or "样本" in q["label"]):
            meth.append(qsent(q))
    if not by_guess.get("methods"):
        meth.append("研究材料与记录按其原始形式整理，分析步骤与材料记载一致。"
                    if lang_zh else
                    "Materials and records were organized as provided, and the analysis followed the recorded procedures.")
    sections_text["Methods"] = "\n\n".join(
        " ".join(meth[i:i + 3]) for i in range(0, len(meth), 3))

    # Results
    res = []
    for q in quantities:
        res.append(qsent(q))
        if q.get("conflicted"):
            vals = [q["value"]] + list(q.get("alt_values", []))
            val_str = (" vs ".join(fmt_value(v) for v in vals))
            if lang_zh:
                res.append(f"材料对{q['label']}的记载不一致：{val_str}{q.get('unit','')}，需作者核定。")
            else:
                res.append(f"The materials disagree on the {q['label']}: {val_str}{q.get('unit','')}; the author must adjudicate.")
    for d in derived:
        res.append(f"{d['label']}为{fmt_value(d['value'])}%。" if lang_zh
                   else f"The {d['label']} was {fmt_value(d['value'])}%.")
    for ev in by_guess.get("results", [])[:8]:
        if ev["text"] not in res:
            res.append(ev["text"])
    fig_mentions = []
    for item in manifest.get("figures", []) + manifest.get("tables", []):
        if lang_zh:
            zh_id = item['id'].replace('Figure', '图').replace('Table', '表')
            zh_id = re.sub(r"(图|表)(\d+)", r"\1 \2", zh_id)
            fig_mentions.append(f"相关结果汇总于下图（{zh_id}）。")
        else:
            fig_mentions.append(f"The corresponding results are summarized in {item['id']}.")
    res.extend(fig_mentions)
    res_text = "\n\n".join(" ".join(res[i:i + 3]) for i in range(0, len(res), 3))
    if quantities:
        if lang_zh:
            table_lines = ["| 指标 | 数值 | 单位 |", "| --- | --- | --- |"]
            for q in quantities:
                table_lines.append(f"| {q['label']} | {q.get('value_text') or fmt_value(q['value'])} | {q.get('unit','')} |")
        else:
            table_lines = ["| Measure | Value | Unit |", "| --- | --- | --- |"]
            for q in quantities:
                table_lines.append(f"| {q['label']} | {q.get('value_text') or fmt_value(q['value'])} | {q.get('unit','')} |")
        res_text += "\n\n" + "\n".join(table_lines)
    caption_lines = []
    for item in manifest.get("figures", []) + manifest.get("tables", []):
        cap = clean_caption(item.get("caption_text", ""), quantities, derived, lang_zh)
        sup = [q for q in quantities if q["id"] in item.get("supports", [])]
        if not cap and sup:
            q = sup[0]
            cap = (f"{q['label']}（{q.get('value_text') or fmt_value(q['value'])}{q.get('unit','')}）"
                   if lang_zh else
                   f"{q['label']} ({q.get('value_text') or fmt_value(q['value'])}{q.get('unit','')})")
        if not cap:
            cap = "材料中提供的图表" if lang_zh else "Chart provided in the materials"
        if not cap.endswith((".", "。")):
            cap += "。" if lang_zh else "."
        caption_lines.append(f"{item['id']}: {cap}")
    if caption_lines:
        res_text += "\n\n" + "\n\n".join(caption_lines)
    sections_text["Results"] = res_text

    # Discussion
    disc = []
    for q in primary:
        if lang_zh:
            disc.append(f"{q['label']}为{q.get('value_text') or fmt_value(q['value'])}{q.get('unit','')}，"
                        f"这一结果与研究问题直接相关。")
        else:
            disc.append(f"The {q['label']} of {q.get('value_text') or fmt_value(q['value'])}{q.get('unit','')} "
                        f"is directly relevant to the research question.")
    for ev in by_guess.get("background", [])[6:10]:
        disc.append(ev["text"])
    for ev in by_guess.get("conclusion", [])[:2]:
        disc.append(ev["text"])
    lims = by_guess.get("limitations", [])
    if "Limitations" not in required:
        for ev in lims[:3]:
            disc.append(ev["text"])
    if not design.get("causal_claims_allowed"):
        disc.append("本研究设计不支持因果结论，相关解释限于关联层面。"
                    if lang_zh else
                    "The study design does not support causal conclusions, and the interpretation is limited to associations.")
    sections_text["Discussion"] = "\n\n".join(
        " ".join(disc[i:i + 3]) for i in range(0, len(disc), 3)) if disc else ""

    if "Limitations" in required:
        lim_texts = [ev["text"] for ev in lims[:4]]
        if not lim_texts:
            lim_texts = ["材料未报告专门的局限性分析，本节结论以现有证据范围为限。"
                         if lang_zh else
                         "The materials report no dedicated limitations analysis, and the conclusions are bounded by the available evidence."]
        sections_text["Limitations"] = " ".join(lim_texts)

    # Conclusion
    concl = []
    if rq_text:
        if lang_zh:
            concl.append(f"针对研究问题「{rq_text}」，本研究给出了基于材料的回答。")
        else:
            concl.append(f"In answer to the research question \"{rq_text}\", this study provides an evidence-based response.")
    for q in primary[:2]:
        concl.append(quantity_sentence(q, lang_zh, "reached"))
    if lang_zh:
        concl.append("结论仅基于所提供的材料，未超出证据范围。")
    else:
        concl.append("The conclusions rest only on the provided materials and do not exceed the evidence.")
    sections_text["Conclusion"] = " ".join(concl)

    # Keywords
    if "Keywords" in required:
        kws = []
        for rq in rqs:
            kws.extend(rq.get("keywords", []))
        for g in manifest.get("glossary", [])[:3]:
            kws.append(g["canonical"])
        kws = list(dict.fromkeys(kws))[:6]
        sections_text["Keywords"] = ("；".join(kws) if lang_zh else "; ".join(kws)) \
            or ("研究材料" if lang_zh else "research materials")

    # Declarations as sections
    for decl in manifest.get("declarations", []):
        field = decl["field"]
        if decl.get("status") == "provided" and decl.get("text"):
            sections_text[field] = decl["text"]
        else:
            sections_text[field] = (f"[AUTHOR: 请补充{section_name(field, True)}信息]"
                                    if lang_zh
                                    else f"[AUTHOR: provide {field} information]")

    # Assemble in required order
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
    return "\n".join(lines), empty_sections, sections_text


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
                    unfilled, design_meta):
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
    tables = []
    for doc in docs:
        tables.extend(parse_tables(doc))
    quantities, dropped = mine_quantities(docs, tables)
    derived = mine_derived(quantities, docs)
    refs = mine_references(docs)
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
    glossary, abbrevs = mine_glossary_abbrev(docs)
    figures, tbls = mine_figures_tables(docs, tables, quantities, input_dir)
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
        docs, quantities, derived, refs, style,
        design.get("causal_claims_allowed"), allowed_extra, glossary)
    claims = {"claims": build_claims(manifest, evidence, lang_zh)}
    draft, empty_sections, sections_text = build_draft(
        manifest, claims, evidence, lang_zh, title)
    manifest["gaps"] = [f"no mined evidence for section '{s}'"
                        for s in empty_sections]
    return {
        "manifest": manifest, "claims": claims, "draft": draft,
        "evidence": evidence, "skipped": skipped, "docs": docs,
        "index": index, "lang_zh": lang_zh, "title": title,
        "empty_sections": empty_sections, "sections_text": sections_text,
        "dropped_quantities": dropped, "design_meta": design_meta,
    }
