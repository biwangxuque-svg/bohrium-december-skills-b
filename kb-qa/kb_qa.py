#!/usr/bin/env python3
"""kb_qa.py — knowledge-base QA support tool (stdlib only), v3.

Subcommands:

  run-case  One-command main path: discover the corpus and questions
            under the input directory, build the index (incl. PDF/DOCX
            text extraction), mechanically draft per-question answers
            (extractive claims bound to verbatim evidence sentences,
            verdicts incl. not-in-KB and conflicting evidence), write a
            review checklist naming every MISSING item, then finalize
            and verify so a complete deliverable exists even if the
            agent stops after this step.
  assemble  Re-run finalize + verify after the agent edits the draft
            answers; auto-repairs fixable gate failures (drops
            unsupported claims, downgrades verdicts honestly, adds
            counter-side claims for one-sided conflicts, backfills
            missing search records) and records every change.
  init      Read /input/case.json, write a provisional, contract-complete
            deliverable set (result.json with every output_contract field
            present, skeleton answers.md / qa-log.json /
            citation-check.json) so /app/output is never empty.
  build     Scan a corpus directory (or a manifest), record per-file
            metadata (type, directory, hash, permissions, provenance,
            extracted title/dates), detect exact/near duplicates and
            version chains, parse administrative version notes into
            supersession edges (note-vs-content disagreements become
            version-conflict records), build an alias map, chunk the
            readable text with stable anchors, and write a BM25 index.
  search    BM25 retrieval with metadata filters (document incl. alias
            resolution, version). Optional --expand second pass harvests
            corpus terms from first-round hits; --log appends a coverage
            record (docs searched / excluded with reasons / hits).
  check     Answer-support checker: anchors resolve, quotes are verbatim
            substrings of the cited chunks, numbers occur in cited
            passages, content-term overlap is adequate. Emits an explicit
            unanchored-claims list.
  conflicts Mechanical conflict candidates: numeric facts grouped by
            quantity key; groups with differing values across documents
            or versions are reported with anchors for presentation.
  repair    Recovery/index operations: merge agent-supplied extracted
            text for previously unreadable files, rebuild the index, and
            record every operation (before/after status, hashes).
  finalize  Assemble the deliverable set: validate verdicts, compute
            confidence grades, fill every output_contract field from the
            produced artifacts (unfillable fields stay null, are listed,
            and force status partial), render answers.md.
  verify    Independent gate over /app/output: contract completeness,
            case_id, anchor resolution, verbatim quotes, numbers,
            not-in-KB search records, conflict presentation, confidence
            honesty. Prints SELF_CHECK lines.

The tool never invents text. Files it cannot read are recorded with a
reason and excluded visibly.

Exit codes: 0 = ok/complete; 1 = checks failed or partial deliverable
written; 2 = bad input / output directory unwritable.
"""

import argparse
import hashlib
import io
import json
import math
import os
import re
import shutil
import sys
import zipfile
import zlib

TEXT_EXTS = {".txt", ".md", ".markdown", ".json", ".csv", ".tsv", ".rst",
             ".tex", ".html", ".htm", ".xml", ".log"}
STOP_EN = {
    "the", "a", "an", "and", "or", "of", "to", "in", "on", "for", "with",
    "is", "are", "was", "were", "be", "been", "by", "at", "as", "it",
    "this", "that", "these", "those", "from", "what", "which", "how",
    "does", "do", "did", "can", "could", "should", "would", "there",
    "their", "they", "we", "you", "i", "not", "no", "yes", "if", "than",
    "then", "so", "such", "into", "about", "between", "per", "each",
    "many", "much", "when", "where", "who", "whom", "whose", "why",
}
STOP_ZH = {"的", "了", "是", "在", "和", "与", "或", "对", "为", "中", "有",
           "个", "这", "那", "什么", "如何", "是否", "请", "问", "吗", "呢"}
VERSION_RE = re.compile(r"^(?P<base>.+?)[._\-\s]v(?P<ver>\d+(?:\.\d+)?)$", re.I)
COPY_RE = re.compile(r"^(?P<base>.+?)(?:[._\-\s](?:copy|副本)|\s*\(\d+\))$", re.I)
CJK_RE = re.compile(r"[一-鿿]+")
WORD_RE = re.compile(r"[a-z0-9][a-z0-9._%+-]*")
NUMBER_RE = re.compile(r"\d+(?:\.\d+)?%?")
DATE_RE = re.compile(r"\b\d{4}-\d{2}-\d{2}\b")
SUPERSEDES_RE = re.compile(r"supersedes?\s+(?:version\s+)?v?(\d+(?:\.\d+)?)", re.I)
SUPERSEDED_BY_RE = re.compile(r"superseded\s+by\s+(?:version\s+)?v?(\d+(?:\.\d+)?)", re.I)
CURRENT_RE = re.compile(r"\bcurrent\s+version\b|\b现行版|最新版", re.I)
FACT_RE = re.compile(
    r"(?P<num>\d+(?:\.\d+)?)\s*(?P<unit>degrees?\s+Celsius|°C|°F|samples?|"
    r"CNY|RMB|USD|%|hours?|days?|minutes?|mg/L|g/L|mL|L|kg|g|mm|cm|m|"
    r"例|个|次|天|小时|分钟|元|倍)"
    r"(?P<qual>\s+(?:per|each|每)\s+[A-Za-z一-鿿]+)?")
PVAL_RE = re.compile(r"\bp\s*=\s*(\d+(?:\.\d+)?)", re.I)
PLANNED_MARKERS = {"planned", "specifies", "specified", "specify",
                   "protocol", "design", "target", "计划", "规定", "拟"}
ACTUAL_MARKERS = {"performed", "processed", "collected", "actual",
                  "reported", "observed", "measured", "completed",
                  "实际", "已完成", "测得"}

# Synonym groups for query expansion (EN + ZH). Each group is a set of
# surface forms treated as one query concept during retrieval.
SYNONYM_GROUPS = [
    {"sample", "samples", "specimen", "specimens", "样本", "样本量",
     "样本数", "例数"},
    {"size", "count", "number", "数量", "数目"},
    {"protocol", "procedure", "协议", "方案", "规程"},
    {"current", "latest", "现行", "最新", "当前"},
    {"specify", "specified", "specifies", "planned", "require",
     "required", "规定", "计划", "拟定"},
    {"actual", "actually", "performed", "processed", "实际", "实测",
     "完成"},
    {"temperature", "celsius", "degrees", "温度", "孵育温度", "摄氏度"},
    {"incubation", "incubated", "incubate", "孵育", "培养"},
    {"p-value", "p-values", "significance", "significant", "显著性",
     "统计显著"},
    {"compare", "comparison", "compared", "difference", "对比",
     "比较", "差异"},
    {"result", "results", "outcome", "结果", "结局"},
    {"method", "methods", "approach", "方法"},
    {"site", "sites", "location", "站点", "地点"},
    {"version", "edition", "版本"},
    {"document", "file", "文件", "文档"},
    {"author", "作者"},
    {"date", "日期", "时间"},
    {"value", "数值", "值"},
    {"concentration", "浓度"},
    {"dose", "dosage", "剂量"},
    {"patient", "patients", "患者", "病人"},
    {"study", "trial", "研究", "试验"},
    {"analysis", "analyses", "分析"},
    {"data", "dataset", "数据", "数据集"},
    {"missing", "absent", "缺失", "缺少"},
    {"conflict", "disagree", "冲突", "不一致"},
    {"budget", "cost", "预算", "费用"},
    {"centrifuge", "离心机"},
    {"rotor", "rotors", "转子"},
    {"speed", "rpm", "转速", "速度"},
    {"model", "型号", "模型"},
]
SYNONYM_OF = {}
for _g in SYNONYM_GROUPS:
    for _w in _g:
        SYNONYM_OF.setdefault(_w, set()).update(_g)

ABSENCE_MARKERS = ("no ", "not ", "none", "pending", "unavailable",
                   "not yet", "no p-values", "暂无", "未", "没有",
                   "尚未", "待", "缺失", "无")
COMPARATIVE_MARKERS = ("compare", "comparison", "compared", "difference",
                       "versus", " vs ", "对比", "比较", "相比", "差异")
HISTORY_MARKERS = ("history", "earlier", "previous", "changed", "change",
                   "originally", "历史", "变化", "之前", "原先", "修订")


def stem_token(tok):
    """Light suffix stemmer for retrieval (not used by the checker)."""
    if len(tok) > 5 and tok.endswith("ing"):
        tok = tok[:-3]
    elif len(tok) > 4 and tok.endswith("ed"):
        tok = tok[:-2]
    elif len(tok) > 4 and tok.endswith("es"):
        tok = tok[:-2]
    elif len(tok) > 3 and tok.endswith("s") and not tok.endswith("ss"):
        tok = tok[:-1]
    return tok


_CJK_STOP_BIGRAMS = {"多少", "什么", "如何", "是否", "请问", "哪些",
                     "哪个", "怎么", "为什么"}
_CJK_SYNONYM_TERMS = sorted(
    {w for w in SYNONYM_OF if CJK_RE.fullmatch(w) and len(w) >= 2},
    key=len, reverse=True)


def query_concepts(query):
    """Group query tokens into concepts (token + stem + synonyms).

    CJK text is segmented by longest known synonym terms first, so
    样本量 is one concept (not 样本+本量+unigrams); leftover CJK spans
    contribute bigrams without stop characters.
    """
    concepts, seen = [], set()

    def add(term):
        forms = {term, stem_token(term)}
        forms.update(SYNONYM_OF.get(term, set()))
        forms.update(SYNONYM_OF.get(stem_token(term), set()))
        group = SYNONYM_OF.get(term) or SYNONYM_OF.get(stem_token(term))
        key = frozenset(group) if group else frozenset({stem_token(term)})
        if key not in seen:
            seen.add(key)
            concepts.append({"term": term, "forms": sorted(forms)})

    for w in WORD_RE.findall(query.lower()):
        w = w.strip("._%+-")
        if w and w not in STOP_EN:
            add(w)
    for run in CJK_RE.findall(query):
        spans, i = [], 0
        while i < len(run):
            hit = next((t for t in _CJK_SYNONYM_TERMS
                        if run.startswith(t, i)), None)
            if hit:
                spans.append(hit)
                i += len(hit)
            else:
                spans.append(run[i])
                i += 1
        buf = ""
        for piece in spans:
            if len(piece) >= 2:
                if len(buf) >= 2:
                    for j in range(len(buf) - 1):
                        bg = buf[j:j + 2]
                        if bg not in _CJK_STOP_BIGRAMS and not any(
                                ch in STOP_ZH for ch in bg):
                            add(bg)
                buf = ""
                add(piece)
            else:
                buf += piece
        if len(buf) >= 2:
            for j in range(len(buf) - 1):
                bg = buf[j:j + 2]
                if bg not in _CJK_STOP_BIGRAMS and not any(
                        ch in STOP_ZH for ch in bg):
                    add(bg)
        elif buf and buf not in STOP_ZH:
            add(buf)
    return concepts


def is_strong_sentence(sent, total_concepts):
    """Strong evidence: coverage >= 0.5 with >= 2 concepts matched
    (a single matched word in a two-word aspect is not an answer)."""
    if sent["coverage"] < 0.5:
        return False
    if total_concepts <= 1:
        return len(sent["matched_concepts"]) >= 1
    return len(sent["matched_concepts"]) >= 2


def fact_stage(snippet):
    toks = set(tokenize(snippet))
    if toks & ACTUAL_MARKERS:
        return "actual"
    if toks & PLANNED_MARKERS:
        return "planned"
    return "neutral"

VERDICTS = ("answered", "partially_answered", "not_in_kb", "conflicting_evidence")
LAYERS = ("stated", "synthesized", "inferred")


# ---------------------------------------------------------------- utils

def tokenize(text):
    """Lowercase ASCII words + CJK unigrams/bigrams, stopwords removed."""
    tokens = []
    low = text.lower()
    for w in WORD_RE.findall(low):
        w = w.strip("._%+-")
        if w and w not in STOP_EN:
            tokens.append(w)
    for run in CJK_RE.findall(text):
        for i, ch in enumerate(run):
            if ch not in STOP_ZH:
                tokens.append(ch)
            if i + 1 < len(run):
                tokens.append(run[i:i + 2])
    return tokens


def sha256_bytes(data):
    return hashlib.sha256(data).hexdigest()


def normalized_text_hash(text):
    norm = re.sub(r"\s+", " ", text.lower()).strip()
    return sha256_bytes(norm.encode("utf-8"))


def norm_ws(text):
    return re.sub(r"\s+", " ", (text or "")).strip()


def parse_version(stem):
    """Return (base_name, version_tuple or None, is_copy)."""
    is_copy = False
    m = COPY_RE.match(stem)
    if m:
        stem = m.group("base")
        is_copy = True
    m = VERSION_RE.match(stem)
    if m:
        ver = tuple(int(x) for x in m.group("ver").split("."))
        return m.group("base"), ver, is_copy
    return stem, None, is_copy


def ver_tuple(s):
    return tuple(int(x) for x in str(s).lstrip("v").split("."))


def chunk_text(doc_id, text):
    """Split into paragraph chunks with heading context and offsets."""
    chunks = []
    heading = ""
    pos = 0
    n = 0
    for block in re.split(r"\n\s*\n", text):
        start = text.find(block, pos) if block else pos
        if block.strip():
            pos = start + len(block)
        stripped = block.strip()
        if not stripped:
            continue
        first = stripped.splitlines()[0]
        if first.startswith("#"):
            heading = first.lstrip("#").strip()
            rest = "\n".join(stripped.splitlines()[1:]).strip()
            if not rest:
                continue
            body = rest
        else:
            body = stripped
        n += 1
        chunks.append({
            "chunk_id": f"{doc_id}#p{n:03d}",
            "doc_id": doc_id,
            "paragraph": n,
            "heading": heading,
            "char_start": start,
            "char_end": start + len(block),
            "line_start": text.count("\n", 0, start) + 1,
            "line_end": text.count("\n", 0, start + len(block)) + 1,
            "text": body,
        })
    return chunks


SENTENCE_RE = re.compile(r"[^.!?。！？\n]+[.!?。！？]?")


def split_sentences(text):
    """Sentence list (verbatim substrings, whitespace-normalized).

    Decimal points inside numbers (0.05) are protected so a sentence
    is never truncated mid-number.
    """
    protected = re.sub(r"(\d)\.(\d)",
                       lambda m: m.group(1) + "\x00" + m.group(2),
                       text or "")
    out = []
    for m in SENTENCE_RE.finditer(protected):
        s = norm_ws(m.group(0).replace("\x00", "."))
        if len(s) >= 8:
            out.append(s)
    return out


# ------------------------------------------------------------- extractors

def _pdf_literal(raw):
    """Decode a PDF literal string body (bytes between parentheses)."""
    out = bytearray()
    i = 0
    while i < len(raw):
        b = raw[i]
        if b == 0x5C and i + 1 < len(raw):  # backslash escape
            nxt = raw[i + 1]
            esc = {0x6E: 10, 0x72: 13, 0x74: 9, 0x62: 8, 0x66: 12,
                   0x28: 40, 0x29: 41, 0x5C: 92}
            if nxt in esc:
                out.append(esc[nxt])
                i += 2
            elif 0x30 <= nxt <= 0x37:
                j = i + 1
                oct_digits = b""
                while j < len(raw) and len(oct_digits) < 3 \
                        and 0x30 <= raw[j] <= 0x37:
                    oct_digits += bytes([raw[j]])
                    j += 1
                out.append(int(oct_digits, 8) & 0xFF)
                i = j
            else:
                i += 1
        else:
            out.append(b)
            i += 1
    if out[:2] == b"\xfe\xff":
        return out[2:].decode("utf-16-be", errors="replace")
    return out.decode("latin-1", errors="replace")


def extract_pdf_text(data):
    """Extract text from PDF content streams (FlateDecode + Tj/TJ ops).

    Returns (text, detail). Image-only PDFs yield empty text and are
    recorded as coverage gaps by the caller.
    """
    pieces = []
    for m in re.finditer(rb"stream\r?\n(.*?)endstream", data, re.S):
        raw = m.group(1).rstrip(b"\r\n")
        try:
            content = zlib.decompress(raw)
        except zlib.error:
            content = raw
        if b"Tj" not in content and b"TJ" not in content \
                and b"'" not in content:
            continue
        i = 0
        while i < len(content):
            c = content[i:i + 1]
            if c == b"(":
                depth, j, buf = 1, i + 1, bytearray()
                while j < len(content) and depth:
                    ch = content[j]
                    if ch == 0x5C:
                        buf += content[j:j + 2]
                        j += 2
                        continue
                    if ch == 0x28:
                        depth += 1
                    elif ch == 0x29:
                        depth -= 1
                        if depth == 0:
                            break
                    buf.append(ch)
                    j += 1
                tail = content[j + 1:j + 40]
                if re.match(rb"\s*(Tj|'|\")", tail) or b"TJ" in tail[:20]:
                    pieces.append(_pdf_literal(bytes(buf)))
                i = j + 1
            elif c == b"<" and content[i:i + 2] != b"<<":
                j = content.find(b">", i)
                if j == -1:
                    break
                hexs = re.sub(rb"\s+", b"", content[i + 1:j])
                tail = content[j + 1:j + 40]
                if len(hexs) % 2 == 0 and hexs and \
                        (re.match(rb"\s*(Tj|'|\")", tail)
                         or b"TJ" in tail[:20]):
                    try:
                        raw_bytes = bytes.fromhex(hexs.decode("ascii"))
                        if raw_bytes[:2] == b"\xfe\xff":
                            pieces.append(raw_bytes[2:].decode(
                                "utf-16-be", errors="replace"))
                        else:
                            pieces.append(raw_bytes.decode(
                                "latin-1", errors="replace"))
                    except (ValueError, UnicodeDecodeError):
                        pass
                i = j + 1
            elif content[i:i + 2] in (b"Td", b"TD", b"T*") or c == b"\n":
                pieces.append("\n")
                i += 2 if content[i:i + 2] in (b"Td", b"TD", b"T*") else 1
            else:
                i += 1
    text = " ".join(pieces)
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n\s*\n+", "\n\n", text).strip()
    if len(text) < 20:
        return "", "no extractable text (image-only or unsupported encoding)"
    return text, "pdf content-stream text extraction (FlateDecode/Tj/TJ)"


def extract_docx_text(data):
    """Extract paragraph text from a DOCX (zip + document.xml)."""
    try:
        zf = zipfile.ZipFile(io.BytesIO(data))
        xml = zf.read("word/document.xml").decode("utf-8", errors="replace")
    except (zipfile.BadZipFile, KeyError, OSError) as e:
        return "", f"docx unreadable: {e}"
    xml = re.sub(r"</w:p>", "\n\n", xml)
    xml = re.sub(r"<w:tab[^>]*/>", " ", xml)
    text = re.sub(r"<[^>]+>", "", xml)
    text = (text.replace("&amp;", "&").replace("&lt;", "<")
            .replace("&gt;", ">").replace("&quot;", '"')
            .replace("&apos;", "'"))
    text = re.sub(r"[ \t]+", " ", text).strip()
    if len(text) < 10:
        return "", "docx contains no paragraph text"
    return text, "docx document.xml paragraph extraction"


def strip_html(text):
    text = re.sub(r"(?is)<(script|style)[^>]*>.*?</\1>", " ", text)
    text = re.sub(r"(?i)</(p|div|li|tr|h[1-6])>", "\n\n", text)
    text = re.sub(r"<[^>]+>", " ", text)
    text = (text.replace("&amp;", "&").replace("&lt;", "<")
            .replace("&gt;", ">").replace("&quot;", '"')
            .replace("&nbsp;", " "))
    return re.sub(r"[ \t]+", " ", text).strip()


def structured_chunks(doc_id, ext, text):
    """Chunk CSV/JSON by record so anchors stay meaningful; else None."""
    if ext in (".csv", ".tsv"):
        sep = "\t" if ext == ".tsv" else ","
        lines = [ln for ln in text.splitlines() if ln.strip()]
        if len(lines) < 2:
            return None
        header = lines[0]
        chunks, n = [], 0
        for i in range(1, len(lines), 5):
            n += 1
            body = header + "\n" + "\n".join(lines[i:i + 5])
            chunks.append({
                "chunk_id": f"{doc_id}#p{n:03d}", "doc_id": doc_id,
                "paragraph": n, "heading": f"rows {i}-{min(i + 4, len(lines) - 1)}",
                "char_start": 0, "char_end": len(body),
                "line_start": i + 1, "line_end": min(i + 5, len(lines)),
                "text": body})
        return chunks
    if ext == ".json":
        try:
            obj = json.loads(text)
        except json.JSONDecodeError:
            return None
        entries = obj if isinstance(obj, list) else [obj]
        chunks = []
        for n, entry in enumerate(entries[:200], 1):
            body = json.dumps(entry, ensure_ascii=False, indent=1)[:4000]
            chunks.append({
                "chunk_id": f"{doc_id}#p{n:03d}", "doc_id": doc_id,
                "paragraph": n, "heading": f"record {n}",
                "char_start": 0, "char_end": len(body),
                "line_start": 1, "line_end": body.count("\n") + 1,
                "text": body})
        return chunks or None
    return None


def extract_metadata(text, meta):
    """Title/dates from manifest first, else content; record the source."""
    out = {"title": "", "title_source": "", "author": "", "date": "",
           "dates_in_content": []}
    if meta.get("title"):
        out["title"] = str(meta["title"])
        out["title_source"] = "manifest"
    else:
        for line in text.splitlines():
            s = line.strip()
            if s.startswith("#"):
                out["title"] = s.lstrip("#").strip()[:160]
                out["title_source"] = "content_heading"
                break
            if s:
                out["title"] = s[:160]
                out["title_source"] = "content_first_line"
                break
    if meta.get("author"):
        out["author"] = str(meta["author"])
    if meta.get("date"):
        out["date"] = str(meta["date"])
    out["dates_in_content"] = sorted(set(DATE_RE.findall(text)))[:5]
    return out


def load_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def write_json(path, obj):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)


def load_case(path):
    """Normalize case.json into {case_id, contract_fields, raw}."""
    raw = load_json(path)
    case_id = raw.get("case_id") or raw.get("id") or raw.get("caseId") or ""
    contract = raw.get("output_contract") or raw.get("outputContract") or {}
    fields = []
    if isinstance(contract, dict):
        fields = list(contract.keys())
    elif isinstance(contract, list):
        for item in contract:
            if isinstance(item, str):
                fields.append(item)
            elif isinstance(item, dict):
                name = item.get("name") or item.get("field") or item.get("key")
                if name:
                    fields.append(name)
    return {"case_id": str(case_id), "contract_fields": fields, "raw": raw}


def provisional_result(case, reason):
    fields = case["contract_fields"]
    result = {"case_id": case["case_id"]}
    for f in fields:
        result[f] = None
    result["status"] = "部分完成"
    result["evidence"] = {"stage": "provisional", "reason": reason}
    result["uncertainties"] = [f"provisional deliverable: {reason}"]
    result["unfilled_contract_fields"] = list(fields)
    return result


def write_provisional_set(out_dir, case, reason):
    os.makedirs(out_dir, exist_ok=True)
    write_json(os.path.join(out_dir, "result.json"),
               provisional_result(case, reason))
    with open(os.path.join(out_dir, "answers.md"), "w", encoding="utf-8") as f:
        f.write("# Answers (provisional)\n\n"
                f"Run in progress: {reason}. "
                "This file is replaced by finalize.\n")
    qa_path = os.path.join(out_dir, "qa-log.json")
    if not os.path.exists(qa_path):
        write_json(qa_path, {"searches": []})
    write_json(os.path.join(out_dir, "citation-check.json"),
               {"claims_checked": 0, "results": [], "stage": "provisional"})


# ----------------------------------------------------------------- init

def cmd_init(args):
    try:
        case = load_case(args.case)
    except (OSError, json.JSONDecodeError) as e:
        print(f"error: cannot read case file: {e}", file=sys.stderr)
        return 2
    try:
        write_provisional_set(args.out_dir, case, "init: run started")
    except OSError as e:
        print(f"error: output directory unwritable: {e}", file=sys.stderr)
        return 2
    print(json.dumps({"case_id": case["case_id"],
                      "contract_fields": case["contract_fields"],
                      "provisional_written": True}, ensure_ascii=False))
    return 0


# ---------------------------------------------------------------- build

def build_index(corpus, manifest):
    man_docs = manifest.get("documents", {})
    relpaths = []
    for root, dirs, files in os.walk(corpus):
        dirs.sort()
        for fn in sorted(files):
            relpaths.append(os.path.relpath(os.path.join(root, fn), corpus))
    relpaths.sort()

    docs, chunks, log = [], [], []
    for rel in relpaths:
        path = os.path.join(corpus, rel)
        stem, ext = os.path.splitext(os.path.basename(rel))
        ext = ext.lower()
        doc_id = re.sub(r"[^A-Za-z0-9_.-]+", "_", rel)
        meta = man_docs.get(rel) or man_docs.get(
            os.path.basename(rel), {})
        if meta.get("doc_id"):
            doc_id = meta["doc_id"]
        rec = {
            "doc_id": doc_id,
            "path": rel,
            "directory": os.path.dirname(rel) or ".",
            "extension": ext,
            "file_type": ext.lstrip(".") or "unknown",
            "size_bytes": None,
            "sha256": None,
            "readable": False,
            "permission": None,
            "provenance": meta.get("provenance", ""),
            "version_note": meta.get("version_note", ""),
            "aliases": meta.get("aliases", []),
            "status": "",
            "status_detail": "",
            "chunk_count": 0,
            "metadata": {"title": meta.get("title", ""), "title_source": "",
                         "author": meta.get("author", ""),
                         "date": meta.get("date", ""),
                         "dates_in_content": []},
        }
        try:
            st = os.stat(path)
            rec["size_bytes"] = st.st_size
            rec["permission"] = oct(st.st_mode & 0o777)
            with open(path, "rb") as f:
                data = f.read()
        except PermissionError as e:
            rec["status"] = "permission_denied"
            rec["status_detail"] = str(e)
            log.append({"path": rel, "event": "permission_denied",
                        "detail": str(e)})
            docs.append(rec)
            continue
        except OSError as e:
            rec["status"] = "unreadable"
            rec["status_detail"] = str(e)
            log.append({"path": rel, "event": "unreadable", "detail": str(e)})
            docs.append(rec)
            continue
        rec["sha256"] = sha256_bytes(data)
        text, extraction = "", ""
        if ext == ".pdf":
            text, extraction = extract_pdf_text(data)
        elif ext == ".docx":
            text, extraction = extract_docx_text(data)
        elif ext in TEXT_EXTS:
            try:
                text = data.decode("utf-8")
            except UnicodeDecodeError:
                text = data.decode("utf-8", errors="replace")
                rec["status_detail"] = "decoded with replacement characters"
            extraction = "plain text decode"
            if ext in (".html", ".htm", ".xml"):
                text = strip_html(text)
                extraction = "html/xml tag stripping"
        rec["extraction_method"] = extraction
        if text.strip():
            rec["readable"] = True
            rec["status"] = "indexed"
            rec["metadata"] = extract_metadata(text, meta)
            doc_chunks = structured_chunks(doc_id, ext, text) \
                or chunk_text(doc_id, text)
            rec["chunk_count"] = len(doc_chunks)
            rec["_norm_hash"] = normalized_text_hash(text)
            rec["_text"] = text
            chunks.extend(doc_chunks)
        elif ext in TEXT_EXTS or ext in (".pdf", ".docx"):
            rec["status"] = "empty" if ext in TEXT_EXTS else "no_text_layer"
            rec["status_detail"] = (
                extraction or "file contains no extractable text; "
                "supply extracted text (e.g. via OCR) and run repair, "
                "or record as an evidence gap")
            log.append({"path": rel, "event": rec["status"],
                        "detail": rec["status_detail"]})
        else:
            rec["status"] = "no_text_layer"
            rec["status_detail"] = (
                f"{ext or 'binary'} file: unsupported format for text "
                "extraction; supply extracted text and run repair, or "
                "record as an evidence gap")
            log.append({"path": rel, "event": "no_text_layer",
                        "detail": rec["status_detail"]})
        base, ver, is_copy = parse_version(stem)
        if meta.get("base_name"):
            base = meta["base_name"]
        if meta.get("version"):
            ver = ver_tuple(meta["version"])
        rec["base_name"] = base
        rec["version"] = ".".join(str(x) for x in ver) if ver else None
        rec["_version_tuple"] = ver
        rec["is_copy_name"] = is_copy
        docs.append(rec)

    def group_by(key):
        groups = {}
        for d in docs:
            k = d.get(key)
            if k:
                groups.setdefault(k, []).append(d["doc_id"])
        return [sorted(v) for v in groups.values() if len(v) > 1]

    exact_dups = group_by("sha256")
    near_dups = group_by("_norm_hash")
    dup_of = {}
    for g in exact_dups:
        for did in g[1:]:
            dup_of[did] = g[0]
    for d in docs:
        d["duplicate_of"] = dup_of.get(d["doc_id"])

    # Version chains by base name (copies excluded).
    chains = {}
    for d in docs:
        if d.get("_version_tuple") is not None and not d["is_copy_name"]:
            chains.setdefault(d["base_name"], []).append(d)
    version_chains = []
    for base in sorted(chains):
        members = sorted(chains[base], key=lambda d: d["_version_tuple"])
        if len(members) > 1:
            latest = members[-1]["doc_id"]
            for d in members:
                d["is_latest_version"] = d["doc_id"] == latest
            version_chains.append({
                "base_name": base,
                "versions": [{"doc_id": d["doc_id"], "version": d["version"]}
                             for d in members],
                "latest": latest,
            })
    for d in docs:
        d.setdefault("is_latest_version", None)

    # Mechanical version diffs: line-level change counts + numeric
    # facts whose values changed between consecutive versions.
    version_diffs = []
    for chain in version_chains:
        members = [next(d for d in docs if d["doc_id"] == v["doc_id"])
                   for v in chain["versions"]]
        for prev, cur in zip(members, members[1:]):
            prev_lines = [ln.strip() for ln in
                          (prev.get("_text") or "").splitlines()
                          if ln.strip()]
            cur_lines = [ln.strip() for ln in
                         (cur.get("_text") or "").splitlines()
                         if ln.strip()]
            prev_set, cur_set = set(prev_lines), set(cur_lines)
            changed_facts = []
            prev_facts = {}
            for m in FACT_RE.finditer(prev.get("_text") or ""):
                prev_facts.setdefault(
                    re.sub(r"\s+", " ", (m.group("unit") or "").lower()),
                    set()).add(m.group("num"))
            for m in FACT_RE.finditer(cur.get("_text") or ""):
                unit = re.sub(r"\s+", " ", (m.group("unit") or "").lower())
                if unit in prev_facts and m.group("num") not in prev_facts[unit]:
                    changed_facts.append({
                        "quantity": unit,
                        "from_values": sorted(prev_facts[unit]),
                        "to_value": m.group("num")})
            version_diffs.append({
                "base_name": chain["base_name"],
                "from_doc": prev["doc_id"], "to_doc": cur["doc_id"],
                "from_version": prev.get("version"),
                "to_version": cur.get("version"),
                "lines_added": len(cur_set - prev_set),
                "lines_removed": len(prev_set - cur_set),
                "lines_unchanged": len(cur_set & prev_set),
                "changed_numeric_facts": changed_facts[:20],
            })

    # Administrative version notes -> supersession edges + conflicts.
    by_base_ver = {}
    for d in docs:
        if d.get("_version_tuple") is not None:
            by_base_ver[(d["base_name"], d["_version_tuple"])] = d["doc_id"]
    edges, version_conflicts = [], []
    current_claims = {}
    for d in docs:
        note = d.get("version_note") or ""
        if not note:
            continue
        m = SUPERSEDES_RE.search(note)
        if m:
            target = by_base_ver.get((d["base_name"], ver_tuple(m.group(1))))
            edges.append({"from": d["doc_id"], "supersedes": target,
                          "supersedes_version": m.group(1),
                          "source": "manifest version_note"})
            if target and d.get("is_latest_version") is False:
                version_conflicts.append({
                    "doc_id": d["doc_id"], "kind": "note_vs_chain",
                    "detail": (f"note says this document supersedes "
                               f"v{m.group(1)} but the filename chain marks "
                               f"another document as latest")})
        m2 = SUPERSEDED_BY_RE.search(note)
        if m2:
            target = by_base_ver.get((d["base_name"], ver_tuple(m2.group(1))))
            edges.append({"from": target, "supersedes": d["doc_id"],
                          "supersedes_version": d.get("version"),
                          "source": "manifest version_note"})
        if CURRENT_RE.search(note):
            current_claims.setdefault(d["base_name"], []).append(d["doc_id"])
            if d.get("is_latest_version") is False:
                version_conflicts.append({
                    "doc_id": d["doc_id"], "kind": "note_vs_chain",
                    "detail": ("note claims current version but the "
                               "filename chain marks another document "
                               "as latest")})
    for base, claimants in current_claims.items():
        if len(claimants) > 1:
            version_conflicts.append({
                "doc_id": claimants[0], "kind": "multiple_current_claims",
                "detail": f"multiple documents claim to be current: {claimants}"})

    # Alias map: manifest aliases + base-name variants -> canonical doc_id.
    alias_map = {}
    for d in docs:
        for alias in d.get("aliases", []):
            alias_map[str(alias)] = d["doc_id"]
        alias_map[d["doc_id"]] = d["doc_id"]
        alias_map[os.path.basename(d["path"])] = d["doc_id"]
        if d.get("is_latest_version"):
            alias_map[f"latest {d['base_name']}"] = d["doc_id"]
            alias_map[f"current {d['base_name']}"] = d["doc_id"]

    for d in docs:
        d.pop("_version_tuple", None)
        d.pop("_norm_hash", None)
        d.pop("_text", None)

    # Six-dimension metadata summary (file type / metadata fields /
    # directory hierarchy / duplicates / version relations /
    # permissions & provenance) for the deliverable inventory.
    metadata_summary = {
        "file_types": sorted({d["file_type"] for d in docs}),
        "directories": sorted({d["directory"] for d in docs}),
        "metadata_fields_present": {
            field: sum(1 for d in docs
                       if d.get("metadata", {}).get(field))
            for field in ("title", "author", "date")},
        "documents_with_provenance": sum(1 for d in docs
                                         if d.get("provenance")),
        "documents_with_aliases": sum(1 for d in docs if d.get("aliases")),
        "duplicate_groups_exact": len(exact_dups),
        "duplicate_groups_near": len(near_dups),
        "version_chains": len(version_chains),
        "version_diffs": len(version_diffs),
        "permissions_recorded": sum(1 for d in docs
                                    if d.get("permission")),
        "extraction_methods": sorted({d.get("extraction_method", "")
                                      for d in docs if d.get(
                                          "extraction_method")}),
    }

    index = {
        "format": "kb-qa-index/3",
        "metadata_summary": metadata_summary,
        "version_diffs": version_diffs,
        "corpus_dir": corpus,
        "documents": docs,
        "duplicate_groups_exact": exact_dups,
        "duplicate_groups_near": near_dups,
        "version_chains": version_chains,
        "supersession_edges": edges,
        "version_conflicts": version_conflicts,
        "alias_map": alias_map,
        "chunks": chunks,
        "build_log": log,
    }
    rebuild_bm25(index)
    return index


def rebuild_bm25(index):
    chunks = index["chunks"]
    df, total_len = {}, 0
    for c in chunks:
        toks = tokenize(c["text"])
        c["token_count"] = len(toks)
        total_len += len(toks)
        tf = {}
        for t in toks:
            tf[t] = tf.get(t, 0) + 1
            st = stem_token(t)
            if st != t:
                tf[st] = tf.get(st, 0) + 0.5
        c["_tf"] = tf
        for t in tf:
            df[t] = df.get(t, 0) + 1
    n = len(chunks)
    index["bm25"] = {"n_chunks": n, "avgdl": (total_len / n if n else 0.0),
                     "df": df, "k1": 1.5, "b": 0.75}
    docs = index["documents"]
    index["coverage"] = {
        "files_seen": len(docs),
        "indexed": sum(1 for d in docs if d["status"].startswith("indexed")),
        "unreadable_or_empty": sum(1 for d in docs
                                   if not d["status"].startswith("indexed")),
        "chunks": n,
        "duplicate_groups_exact": len(index.get("duplicate_groups_exact", [])),
        "version_chains": len(index.get("version_chains", [])),
        "version_conflicts": len(index.get("version_conflicts", [])),
    }


def cmd_build(args):
    if not os.path.isdir(args.corpus):
        print(f"error: corpus directory not found: {args.corpus}",
              file=sys.stderr)
        return 2
    manifest = {}
    if args.manifest:
        try:
            manifest = load_json(args.manifest)
        except (OSError, json.JSONDecodeError) as e:
            print(f"error: cannot read manifest: {e}", file=sys.stderr)
            return 2
    index = build_index(args.corpus, manifest)
    try:
        write_json(args.out, index)
    except OSError as e:
        print(f"error: cannot write index: {e}", file=sys.stderr)
        return 2
    print(json.dumps(index["coverage"], ensure_ascii=False))
    print(f"exact duplicate groups: {len(index['duplicate_groups_exact'])}; "
          f"near duplicate groups: {len(index['duplicate_groups_near'])}; "
          f"version chains: {len(index['version_chains'])}; "
          f"supersession edges: {len(index['supersession_edges'])}; "
          f"version conflicts: {len(index['version_conflicts'])}")
    for entry in index["build_log"]:
        print(f"log: {entry['path']}: {entry['event']}")
    return 0


# --------------------------------------------------------------- search

def bm25_score(index, chunk, qtokens):
    bm = index["bm25"]
    n, avgdl, df = bm["n_chunks"], bm["avgdl"], bm["df"]
    k1, b = bm["k1"], bm["b"]
    dl = chunk["token_count"] or 1
    tf = chunk.get("_tf", {})
    score, matched = 0.0, []
    for t in set(qtokens):
        if t in tf:
            idf = math.log(1 + (n - df.get(t, 0) + 0.5) / (df.get(t, 0) + 0.5))
            f = tf[t]
            score += idf * (f * (k1 + 1)) / (f + k1 * (1 - b + b * dl / (avgdl or 1)))
            matched.append(t)
    return score, sorted(matched)


def resolve_doc(index, name):
    if not name:
        return None
    alias_map = index.get("alias_map", {})
    if name in alias_map:
        return alias_map[name]
    low = name.lower()
    for alias, doc_id in alias_map.items():
        if alias.lower() == low:
            return doc_id
    return name


def run_search(index, query, topk, doc_filter, version, include_dups,
               min_score):
    docs = {d["doc_id"]: d for d in index["documents"]}
    concepts = query_concepts(query)
    qtokens = sorted({f for c in concepts for f in c["forms"]})
    searched, excluded = [], []
    scored = []
    for d in index["documents"]:
        reason = None
        if not d["status"].startswith("indexed"):
            reason = f"not_indexed:{d['status']}"
        elif doc_filter and d["doc_id"] != doc_filter:
            reason = "doc_filter"
        elif version == "latest" and d.get("is_latest_version") is False:
            reason = "superseded_version"
        elif version not in ("latest", "all") and d.get("version") != version:
            reason = "version_filter"
        elif d.get("duplicate_of") and not include_dups:
            reason = f"duplicate_of:{d['duplicate_of']}"
        if reason:
            excluded.append({"doc_id": d["doc_id"], "reason": reason})
        else:
            searched.append(d["doc_id"])
    searched_set = set(searched)
    for c in index["chunks"]:
        if c["doc_id"] not in searched_set:
            continue
        s, matched = bm25_score(index, c, qtokens)
        if s > 0:
            scored.append((s, c, matched))
    scored.sort(key=lambda x: (-x[0], x[1]["chunk_id"]))
    hits = []
    for s, c, matched in scored[:topk]:
        d = docs[c["doc_id"]]
        matched_set = set(matched)
        concepts_hit = [cpt["term"] for cpt in concepts
                        if matched_set & set(cpt["forms"])]
        hits.append({
            "chunk_id": c["chunk_id"], "doc_id": c["doc_id"],
            "path": d["path"], "version": d.get("version"),
            "is_latest_version": d.get("is_latest_version"),
            "paragraph": c["paragraph"], "heading": c["heading"],
            "line_start": c.get("line_start"), "line_end": c.get("line_end"),
            "score": round(s, 4), "matched_terms": matched,
            "matched_concepts": concepts_hit,
            "query_term_coverage": round(len(concepts_hit) / len(concepts), 3)
            if concepts else 0.0,
            "text": c["text"],
        })
    if not hits:
        verdict = "no_evidence"
        reason = "no indexed passage contains any query content term"
    elif hits[0]["score"] < min_score or hits[0]["query_term_coverage"] < 0.34:
        verdict = "weak_evidence"
        reason = ("best passage scores below the evidence threshold or "
                  "covers too few query terms; treat as insufficient "
                  "evidence")
    else:
        verdict, reason = "evidence_found", ""
    return {
        "query": query, "query_terms": qtokens,
        "query_concepts": [c["term"] for c in concepts],
        "verdict": verdict,
        "reason": reason, "hits": hits,
        "coverage": {
            "docs_total": len(index["documents"]),
            "docs_searched": searched,
            "docs_excluded": excluded,
            "docs_with_hits": sorted({h["doc_id"] for h in hits}),
            "chunks_searched": sum(1 for c in index["chunks"]
                                   if c["doc_id"] in searched_set),
        },
    }


def cmd_search(args):
    try:
        index = load_json(args.index)
    except (OSError, json.JSONDecodeError) as e:
        print(f"error: cannot read index: {e}", file=sys.stderr)
        return 2
    doc_filter = resolve_doc(index, args.doc)
    out = run_search(index, args.query, args.topk, doc_filter,
                     args.version, args.include_duplicates, args.min_score)
    out["filters"] = {"doc": doc_filter, "doc_as_given": args.doc,
                      "version": args.version,
                      "include_duplicates": args.include_duplicates,
                      "min_score": args.min_score, "topk": args.topk}
    if args.question_id:
        out["question_id"] = args.question_id
    if args.expand and out["hits"]:
        # Harvest corpus terms from first-round hits, re-query once.
        df = index["bm25"]["df"]
        qset = set(out["query_terms"])
        cand = {}
        for h in out["hits"][:3]:
            for t in tokenize(h["text"]):
                if t not in qset and df.get(t, 0) > 0:
                    cand[t] = cand.get(t, 0) + 1
        added = [t for t, _ in sorted(cand.items(),
                                      key=lambda kv: (-kv[1], kv[0]))[:6]]
        if added:
            q2 = args.query + " " + " ".join(added)
            out2 = run_search(index, q2, args.topk, doc_filter,
                              args.version, args.include_duplicates,
                              args.min_score)
            seen = {h["chunk_id"]: h for h in out["hits"]}
            for h in out2["hits"]:
                if h["chunk_id"] not in seen:
                    seen[h["chunk_id"]] = h
            merged = sorted(seen.values(),
                            key=lambda h: (-h["score"], h["chunk_id"]))
            out["expansion"] = {"added_terms": added, "second_query": q2,
                                "second_verdict": out2["verdict"]}
            out["hits"] = merged[:args.topk]
            if out["verdict"] == "no_evidence" and out2["verdict"] != "no_evidence":
                out["verdict"] = out2["verdict"]
                out["reason"] = "evidence found after query expansion"
            out["coverage"]["docs_with_hits"] = sorted(
                {h["doc_id"] for h in out["hits"]})
    if args.log:
        log = {"searches": []}
        if os.path.exists(args.log):
            try:
                log = load_json(args.log)
            except (OSError, json.JSONDecodeError):
                log = {"searches": []}
        record = {k: out[k] for k in ("query", "query_terms", "verdict",
                                      "reason", "filters", "coverage")
                  if k in out}
        record["hit_chunk_ids"] = [h["chunk_id"] for h in out["hits"]]
        if "question_id" in out:
            record["question_id"] = out["question_id"]
        if "expansion" in out:
            record["expansion"] = out["expansion"]
        log.setdefault("searches", []).append(record)
        write_json(args.log, log)
    text = json.dumps(out, ensure_ascii=False, indent=1)
    if args.out:
        with open(args.out, "w", encoding="utf-8") as f:
            f.write(text + "\n")
    print(text)
    return 0


# ---------------------------------------------------------------- check

def claim_numbers(text):
    return set(NUMBER_RE.findall(text or ""))


def check_claims(index, claims, min_overlap):
    chunk_map = {c["chunk_id"]: c for c in index["chunks"]}
    results, unanchored = [], []
    for cl in claims:
        cid = cl.get("claim_id", "?")
        text = cl.get("text", "")
        raw_cites = cl.get("citations", [])
        cites = []
        for c in raw_cites:
            if isinstance(c, str):
                cites.append({"chunk_id": c})
            elif isinstance(c, dict) and c.get("chunk_id"):
                cites.append(c)
        problems = []
        missing = [c["chunk_id"] for c in cites
                   if c["chunk_id"] not in chunk_map]
        if missing:
            problems.append(f"citation anchors do not resolve: {missing}")
        if not cites:
            problems.append("claim has no citations")
        quote_fail = []
        for c in cites:
            chunk = chunk_map.get(c["chunk_id"])
            quote = c.get("quote")
            if chunk is not None and quote:
                if norm_ws(quote) not in norm_ws(chunk["text"]):
                    quote_fail.append(c["chunk_id"])
        if quote_fail:
            problems.append(
                f"quote is not a verbatim substring of the cited "
                f"passage: {quote_fail}")
        cited_text = " ".join(chunk_map[c["chunk_id"]]["text"]
                              for c in cites if c["chunk_id"] in chunk_map)
        cnums, pnums = claim_numbers(text), claim_numbers(cited_text)
        missing_nums = sorted(cnums - pnums)
        computed = []
        if missing_nums and cl.get("layer") in ("synthesized", "inferred"):
            # A synthesized/inferred claim may carry numbers computed
            # from cited inputs; allow a missing number only when it is
            # the sum/difference/product/quotient of two cited numbers.
            pvals = []
            for n in pnums:
                try:
                    pvals.append(float(n.rstrip("%")))
                except ValueError:
                    pass
            still_missing = []
            for n in missing_nums:
                try:
                    target = float(n.rstrip("%"))
                except ValueError:
                    still_missing.append(n)
                    continue
                ok = False
                for i, a in enumerate(pvals):
                    for b in pvals[i:]:
                        cands = [a + b, abs(a - b), a * b]
                        if b:
                            cands += [a / b, b / a]
                        if any(abs(c - target) <= max(0.01, abs(target) * 0.005)
                               or round(c, 2) == target for c in cands):
                            ok = True
                            break
                    if ok:
                        break
                (computed if ok else still_missing).append(n)
            missing_nums = still_missing
        if missing_nums:
            problems.append(
                f"numbers not present in cited passages: {missing_nums}")
        ctoks, ptoks = set(tokenize(text)), set(tokenize(cited_text))
        overlap = (len(ctoks & ptoks) / len(ctoks)) if ctoks else 0.0
        if overlap < min_overlap:
            problems.append(
                f"content-term overlap with cited passages is "
                f"{overlap:.2f} (< {min_overlap}); claim may not be "
                f"supported")
        if missing or not cites or quote_fail:
            verdict = "unsupported"
        elif problems:
            verdict = "partially_supported"
        else:
            verdict = "supported"
        if verdict == "unsupported":
            unanchored.append({"claim_id": cid, "text": text,
                               "problems": problems})
        results.append({
            "claim_id": cid, "verdict": verdict,
            "layer": cl.get("layer", "stated"),
            "term_overlap": round(overlap, 3),
            "claim_numbers": sorted(cnums),
            "computed_numbers": computed,
            "cited_chunk_ids": [c["chunk_id"] for c in cites],
            "problems": problems,
        })
    return {"claims_checked": len(results), "results": results,
            "unanchored_claims": unanchored,
            "summary": {
                "supported": sum(1 for r in results
                                 if r["verdict"] == "supported"),
                "partially_supported": sum(
                    1 for r in results if r["verdict"] == "partially_supported"),
                "unsupported": sum(1 for r in results
                                   if r["verdict"] == "unsupported"),
            }}


def flatten_claims(answers):
    claims = []
    for q in answers.get("questions", []):
        for cl in q.get("claims", []):
            entry = dict(cl)
            entry.setdefault("claim_id",
                             f"{q.get('question_id', '?')}.c{len(claims)+1}")
            entry["question_id"] = q.get("question_id")
            claims.append(entry)
    return claims


def cmd_check(args):
    try:
        index = load_json(args.index)
        data = load_json(args.claims)
    except (OSError, json.JSONDecodeError) as e:
        print(f"error: cannot read input: {e}", file=sys.stderr)
        return 2
    if isinstance(data, dict) and "questions" in data:
        claims = flatten_claims(data)
    elif isinstance(data, dict):
        claims = data.get("claims", [])
    else:
        claims = data
    out = check_claims(index, claims, args.min_overlap)
    text = json.dumps(out, ensure_ascii=False, indent=1)
    if args.out:
        with open(args.out, "w", encoding="utf-8") as f:
            f.write(text + "\n")
    print(text)
    return 1 if out["summary"]["unsupported"] else 0


# ------------------------------------------------------------ conflicts

def sentence_around(text, start, end):
    lo = max(text.rfind(". ", 0, start), text.rfind("\n", 0, start)) + 1
    hi_candidates = [i for i in (text.find(". ", end), text.find("\n", end))
                     if i != -1]
    hi = min(hi_candidates) + 1 if hi_candidates else len(text)
    return text[lo:hi].strip()[:300]


def stem(tok):
    return tok[:6] if len(tok) > 6 else tok


def extract_facts(index):
    docs = {d["doc_id"]: d for d in index["documents"]}
    facts = []
    for c in index["chunks"]:
        if docs.get(c["doc_id"], {}).get("duplicate_of"):
            continue  # a duplicate copy is not an independent source
        text = c["text"]
        for m in FACT_RE.finditer(text):
            unit = (m.group("unit") or "").strip().lower()
            if not unit:
                continue
            snippet = sentence_around(text, m.start(), m.end())
            unit_toks = set(tokenize(unit))
            sig = {stem(t) for t in tokenize(snippet)
                   if t not in unit_toks and not t[0].isdigit()}
            qual = re.sub(r"\s+", " ", (m.group("qual") or "").strip().lower())
            facts.append({
                "quantity_key": re.sub(r"\s+", " ", unit)
                + (f" {qual}" if qual else ""),
                "value": m.group("num"), "stage": fact_stage(snippet),
                "doc_id": c["doc_id"], "chunk_id": c["chunk_id"],
                "paragraph": c["paragraph"], "snippet": snippet,
                "_sig": sig,
            })
        for m in PVAL_RE.finditer(text):
            snippet = sentence_around(text, m.start(), m.end())
            facts.append({
                "quantity_key": "p-value", "value": m.group(1),
                "doc_id": c["doc_id"], "chunk_id": c["chunk_id"],
                "paragraph": c["paragraph"], "snippet": snippet,
                "_sig": {stem(t) for t in tokenize(snippet)
                         if not t[0].isdigit()},
            })
    return facts


def find_conflicts(index):
    docs = {d["doc_id"]: d for d in index["documents"]}
    groups = {}
    for f in extract_facts(index):
        f = dict(f)
        d = docs.get(f["doc_id"], {})
        f["version"] = d.get("version")
        f["base_name"] = d.get("base_name")
        groups.setdefault(f["quantity_key"], []).append(f)
    conflicts = []
    for key in sorted(groups):
        facts = groups[key]
        # Cluster by shared context signature so distinct quantities
        # sharing a unit (planned size vs processed count) stay apart,
        # while the same quantity in different words (incubated /
        # incubation) still groups.
        parent = list(range(len(facts)))

        def find(i):
            while parent[i] != i:
                parent[i] = parent[parent[i]]
                i = parent[i]
            return i

        for i in range(len(facts)):
            for j in range(i + 1, len(facts)):
                if facts[i]["_sig"] & facts[j]["_sig"]:
                    parent[find(i)] = find(j)
        clusters = {}
        for i, f in enumerate(facts):
            clusters.setdefault(find(i), []).append(f)
        for cluster in clusters.values():
            values = {}
            for f in cluster:
                values.setdefault(f["value"], []).append(f)
            doc_ids = {f["doc_id"] for f in cluster}
            if len(values) > 1 and len(doc_ids) > 1:
                stages = {f.get("stage", "neutral") for f in cluster}
                kind = ("stage_contrast"
                        if stages == {"planned", "actual"} else "conflict")
                clean = [{k: v for k, v in f.items() if k != "_sig"}
                         for f in sorted(cluster,
                                         key=lambda x: (x["doc_id"],
                                                        x["chunk_id"]))]
                conflicts.append({
                    "quantity_key": key, "kind": kind,
                    "distinct_values": sorted(values.keys()),
                    "facts": clean,
                    "note": ("candidate conflict: same quantity carries "
                             "different values in different documents; "
                             "present both sides or adjudicate on textual "
                             "warrant" if kind == "conflict" else
                             "planned-vs-actual contrast: present both "
                             "stages labelled, never blend"),
                })
    return {"conflict_candidates": conflicts,
            "version_conflicts": index.get("version_conflicts", []),
            "facts_extracted": sum(len(v) for v in groups.values())}


def cmd_conflicts(args):
    try:
        index = load_json(args.index)
    except (OSError, json.JSONDecodeError) as e:
        print(f"error: cannot read index: {e}", file=sys.stderr)
        return 2
    out = find_conflicts(index)
    text = json.dumps(out, ensure_ascii=False, indent=1)
    if args.out:
        with open(args.out, "w", encoding="utf-8") as f:
            f.write(text + "\n")
    print(text)
    return 0


# --------------------------------------------------------------- repair

def cmd_repair(args):
    try:
        index = load_json(args.index)
    except (OSError, json.JSONDecodeError) as e:
        print(f"error: cannot read index: {e}", file=sys.stderr)
        return 2
    operations = []
    docs = {d["doc_id"]: d for d in index["documents"]}
    if args.recovered_dir:
        if not os.path.isdir(args.recovered_dir):
            print(f"error: recovered dir not found: {args.recovered_dir}",
                  file=sys.stderr)
            return 2
        recovered = {}
        for root, _dirs, files in os.walk(args.recovered_dir):
            for fn in sorted(files):
                rel = os.path.relpath(os.path.join(root, fn),
                                      args.recovered_dir)
                recovered[rel] = os.path.join(root, fn)
                recovered[os.path.splitext(rel)[0]] = os.path.join(root, fn)
        for d in index["documents"]:
            if d["status"].startswith("indexed"):
                continue
            candidates = [d["path"], d["doc_id"],
                          os.path.splitext(d["path"])[0] + ".txt",
                          d["doc_id"] + ".txt"]
            src = next((recovered[c] for c in candidates if c in recovered),
                       None)
            if not src:
                operations.append({"doc_id": d["doc_id"],
                                   "action": "recovery_attempted",
                                   "result": "no recovered text supplied",
                                   "before_status": d["status"]})
                continue
            try:
                with open(src, encoding="utf-8") as f:
                    text = f.read()
            except (OSError, UnicodeDecodeError) as e:
                operations.append({"doc_id": d["doc_id"],
                                   "action": "recovery_attempted",
                                   "result": f"recovered text unreadable: {e}",
                                   "before_status": d["status"]})
                continue
            if not text.strip():
                operations.append({"doc_id": d["doc_id"],
                                   "action": "recovery_attempted",
                                   "result": "recovered text empty",
                                   "before_status": d["status"]})
                continue
            new_chunks = chunk_text(d["doc_id"], text)
            index["chunks"] = [c for c in index["chunks"]
                               if c["doc_id"] != d["doc_id"]] + new_chunks
            operations.append({
                "doc_id": d["doc_id"], "action": "text_recovered",
                "before_status": d["status"],
                "after_status": "indexed_recovered",
                "recovered_from": os.path.relpath(src, args.recovered_dir),
                "recovered_sha256": sha256_bytes(text.encode("utf-8")),
                "chunks_added": len(new_chunks),
            })
            d["status"] = "indexed_recovered"
            d["readable"] = True
            d["chunk_count"] = len(new_chunks)
            d["status_detail"] = "text supplied via repair; original file unchanged"
    if args.alias_decisions:
        try:
            decisions = load_json(args.alias_decisions)
        except (OSError, json.JSONDecodeError) as e:
            print(f"error: cannot read alias decisions: {e}",
                  file=sys.stderr)
            return 2
        for alias, doc_id in decisions.items():
            target = resolve_doc(index, str(doc_id))
            if target in docs:
                index.setdefault("alias_map", {})[str(alias)] = target
                operations.append({"action": "alias_resolved",
                                   "alias": str(alias), "doc_id": target})
            else:
                operations.append({"action": "alias_rejected",
                                   "alias": str(alias),
                                   "reason": f"unknown doc_id: {doc_id}"})
    rebuild_bm25(index)
    index.setdefault("recovery_operations", []).extend(operations)
    try:
        write_json(args.out, index)
        if args.log:
            write_json(args.log, {"operations": operations,
                                  "coverage_after": index["coverage"]})
    except OSError as e:
        print(f"error: cannot write output: {e}", file=sys.stderr)
        return 2
    print(json.dumps({"operations": operations,
                      "coverage_after": index["coverage"]},
                     ensure_ascii=False, indent=1))
    return 0


# ------------------------------------------------------ draft QA (v3)

def sentence_evidence(index, query, version="latest", topk=8):
    """Sentence-level evidence for a query, scored by concept coverage.

    Returns (sentences, search_record). Each sentence carries its
    chunk anchor, verbatim text, matched concepts and coverage.
    """
    result = run_search(index, query, max(topk, 8), None, version,
                        False, 0.0)
    concepts = query_concepts(query)
    docs = {d["doc_id"]: d for d in index["documents"]}
    sentences = []
    seen = set()
    for hit in result["hits"]:
        for sent in split_sentences(hit["text"]):
            key = (hit["chunk_id"], sent)
            if key in seen:
                continue
            seen.add(key)
            stoks = set(tokenize(sent))
            stoks |= {stem_token(t) for t in list(stoks)}
            hit_concepts = [c["term"] for c in concepts
                            if stoks & set(c["forms"])]
            coverage = len(hit_concepts) / len(concepts) if concepts else 0.0
            if not hit_concepts:
                continue
            d = docs.get(hit["doc_id"], {})
            sentences.append({
                "chunk_id": hit["chunk_id"], "doc_id": hit["doc_id"],
                "path": hit["path"], "version": hit.get("version"),
                "is_latest_version": hit.get("is_latest_version"),
                "paragraph": hit["paragraph"],
                "line_start": hit.get("line_start"),
                "sentence": sent,
                "matched_concepts": hit_concepts,
                "coverage": round(coverage, 3),
                "chunk_score": hit["score"],
                "stage": fact_stage(sent),
                "numbers": sorted(claim_numbers(sent)),
                "base_name": d.get("base_name", hit["doc_id"]),
            })
    df = index["bm25"]["df"]
    n_chunks = max(index["bm25"]["n_chunks"], 1)

    def idf_sum(s):
        total = 0.0
        for term in s["matched_concepts"]:
            forms = set()
            for c in concepts:
                if c["term"] == term:
                    forms = set(c["forms"])
            best = max((math.log(1 + n_chunks / (1 + df.get(f, 0)))
                        for f in forms), default=0.0)
            total += best
        return total
    sentences.sort(key=lambda s: (-s["coverage"], -idf_sum(s),
                                  -s["chunk_score"], s["chunk_id"],
                                  s["sentence"]))
    return sentences[:topk], result


def split_aspects(question):
    """Split a multi-aspect question into aspect strings."""
    parts = re.split(r"(?:,?\s+and\s+|;\s*|，?\s*以及\s*|，?\s*且\s*|、)",
                     question)
    aspects = [p.strip(" ?？") for p in parts if len(p.strip()) >= 6]
    return aspects if len(aspects) > 1 else [question]


def is_absence_sentence(sent, concepts):
    low = sent.lower()
    if not any(m in low for m in ABSENCE_MARKERS):
        return False
    stoks = set(tokenize(sent))
    return any(stoks & set(c["forms"]) for c in concepts)


def make_claim(qid, n, sent, layer="stated", text=None):
    return {
        "claim_id": f"{qid}.c{n}",
        "text": text or sent["sentence"],
        "layer": layer,
        "citations": [{"chunk_id": sent["chunk_id"],
                       "quote": sent["sentence"]}],
        "evidence": {
            "doc_id": sent["doc_id"], "path": sent["path"],
            "version": sent["version"], "paragraph": sent["paragraph"],
            "line_start": sent["line_start"],
            "coverage": sent["coverage"],
            "matched_concepts": sent["matched_concepts"],
            "stage": sent["stage"],
        },
    }


def draft_question(index, qid, question, conflicts):
    """Mechanically draft one answer record + its search record."""
    low_q = question.lower()
    version = "all" if any(m in low_q for m in HISTORY_MARKERS) else "latest"
    concepts = query_concepts(question)
    sentences, search = sentence_evidence(index, question, version)
    aspects = split_aspects(question)
    aspect_results = []
    for aspect in aspects:
        a_concepts = query_concepts(aspect)
        a_sents, _ = sentence_evidence(index, aspect, version, topk=4)
        best_cov = a_sents[0]["coverage"] if a_sents else 0.0
        strong = bool(a_sents) and is_strong_sentence(a_sents[0],
                                                      len(a_concepts))
        # Absence override: a sentence explicitly negating the head
        # concept (e.g. "no p-values are available yet") beats generic
        # topical evidence unless a sentence carries a concrete value
        # for that concept (p = 0.03, or a number tied to it).
        absent = False
        if a_concepts:
            head = a_concepts[0]
            head_absence = [s for s in a_sents
                            if head["term"] in s["matched_concepts"]
                            and is_absence_sentence(s["sentence"],
                                                    a_concepts)]
            if head_absence:
                if head["term"] in ("p-value", "p-values"):
                    value_present = any(
                        PVAL_RE.search(s["sentence"]) for s in a_sents)
                else:
                    value_present = any(
                        s["numbers"] and head["term"] in
                        s["matched_concepts"]
                        and not is_absence_sentence(s["sentence"],
                                                    a_concepts)
                        for s in a_sents)
                if not value_present:
                    absent = True
                    strong = False
        aspect_results.append({"aspect": aspect, "best_coverage": best_cov,
                               "strong": strong, "absent": absent,
                               "sentences": a_sents})
    strong_aspects = [a for a in aspect_results if a["strong"]]
    weak_aspects = [a for a in aspect_results
                    if not a["strong"] and a["best_coverage"] > 0]
    missing_aspects = [a for a in aspect_results
                       if a["best_coverage"] == 0]

    absence = [s for s in sentences if is_absence_sentence(s["sentence"],
                                                           concepts)]
    # Conflict linkage (precision-gated): a candidate links only when
    # at least two distinct live values each have a fact whose snippet
    # matches >= 2 question concepts — one shared word (e.g. "site")
    # or a value that merely appears in some retrieved sentence is
    # not a conflict about this question. Stage contrasts link only
    # when the question asks for the actual/performed value without
    # comparative framing (comparative questions get the synthesized
    # both-sides answer instead).
    linked_conflicts = []
    docs_map0 = {d["doc_id"]: d for d in index["documents"]}
    asks_actual = any(m in low_q for m in
                      ("performed", "actual", "actually", "实际", "实测"))
    asks_compare = any(m in low_q for m in
                       ("compare", "comparison", "对比", "比较", "相比"))
    for cand in conflicts.get("conflict_candidates", []):
        if cand.get("kind") == "stage_contrast" and not (
                asks_actual and not asks_compare):
            continue
        qualifying_values = set()
        for f in cand["facts"]:
            if docs_map0.get(f["doc_id"], {}).get(
                    "is_latest_version") is False:
                continue
            ftoks = set(tokenize(f["snippet"]))
            ftoks |= {stem_token(t) for t in list(ftoks)}
            matched = [c["term"] for c in concepts
                       if ftoks & set(c["forms"])]
            if len(matched) >= 2 and len(matched) >= 0.5 * len(concepts):
                qualifying_values.add(f["value"])
        if len(qualifying_values) >= 2:
            linked_conflicts.append(cand)

    claims, gap, adjudication, verdict, uncertainty = [], "", "", "", "none"
    nearest = sentences[:2]
    if linked_conflicts and sentences:
        cand = linked_conflicts[0]
        docs_map = {d["doc_id"]: d for d in index["documents"]}
        live_facts = [f for f in cand["facts"]
                      if docs_map.get(f["doc_id"], {}).get(
                          "is_latest_version") is not False]
        superseded_facts = [f for f in cand["facts"]
                            if f not in live_facts]
        if len({f["value"] for f in live_facts}) < 2:
            live_facts, superseded_facts = cand["facts"], []
        by_value = {}
        for f in live_facts:
            by_value.setdefault(f["value"], f)
        n = 0
        for value in sorted(by_value.keys()):
            f = by_value[value]
            sent = {"chunk_id": f["chunk_id"], "doc_id": f["doc_id"],
                    "path": f["doc_id"], "version": f.get("version"),
                    "paragraph": f.get("paragraph"), "line_start": None,
                    "sentence": f["snippet"], "coverage": 1.0,
                    "matched_concepts": [], "stage": f.get("stage",
                                                            "neutral"),
                    "numbers": [value]}
            n += 1
            claims.append(make_claim(qid, n, sent))
        verdict = "conflicting_evidence"
        uncertainty = "conflict"
        sides = "; ".join(
            f"{f['doc_id']} states {f['value']} {cand['quantity_key']}"
            + (f" ({f['stage']} stage)" if f.get("stage") != "neutral"
               else "")
            for f in (by_value[v] for v in sorted(by_value.keys())))
        if cand.get("kind") == "stage_contrast":
            adjudication = ("Planned-vs-actual contrast, presented "
                            f"labelled, never blended: {sides}. The "
                            "performed/actual value answers what "
                            "happened; the planned value answers what "
                            "was specified.")
        else:
            adjudication = (f"Sources disagree: {sides}. Both sides are "
                            "cited; confirm in review whether the corpus "
                            "itself settles which value governs (e.g. a "
                            "correction or supersession note).")
        gap = (f"Quantity '{cand['quantity_key']}' carries conflicting "
               f"values {sorted(by_value.keys())} across sources.")
        if superseded_facts:
            gap += (" Superseded versions state "
                    + ", ".join(sorted({f['value']
                                        for f in superseded_facts}))
                    + " (history, not a live side).")
    elif absence and not strong_aspects:
        n = 0
        for s in absence[:2]:
            n += 1
            claims.append(make_claim(qid, n, s))
        verdict = "not_in_kb"
        uncertainty = "retrieval"
        missing_terms = [c["term"] for c in concepts
                         if c["term"] not in
                         {t for s in absence for t in s["matched_concepts"]}]
        gap = ("The knowledge base records that this is not yet "
               "available (see cited passage). Missing: "
               + (", ".join(missing_terms) or "the requested result")
               + "; the completed analysis or a document reporting it "
               "would settle the question.")
    elif strong_aspects and not missing_aspects and not weak_aspects:
        picked, seen_docs = [], set()
        for a in aspect_results:
            for s in a["sentences"]:
                if is_strong_sentence(s, len(query_concepts(a["aspect"]))) \
                        and s["sentence"] not in \
                        {p["sentence"] for p in picked}:
                    picked.append(s)
                    seen_docs.add(s["doc_id"])
                    break
        best_aspect_cov = max((a["best_coverage"]
                               for a in aspect_results), default=0.0)
        for s in sentences:
            if len(picked) >= 3:
                break
            if is_strong_sentence(s, len(concepts)) \
                    and s["coverage"] > best_aspect_cov \
                    and s["sentence"] not in \
                    {p["sentence"] for p in picked}:
                picked.append(s)
        n = 0
        for s in picked[:3]:
            n += 1
            claims.append(make_claim(qid, n, s))
        # Synthesized comparison when two numeric facts share a
        # quantity across documents and the question is comparative
        # (explicit comparison, or actual-vs-planned framing).
        comparative = any(m in low_q for m in COMPARATIVE_MARKERS) or (
            any(m in low_q for m in ("actual", "actually", "performed",
                                     "实际"))
            and any(m in low_q for m in ("planned", "计划", "specified",
                                         "规定")))
        if comparative:
            facts_by_qty = {}
            for s in picked:
                for m in FACT_RE.finditer(s["sentence"]):
                    unit = re.sub(r"\s+", " ",
                                  (m.group("unit") or "").lower())
                    qual = re.sub(r"\s+", " ",
                                  (m.group("qual") or "").strip().lower())
                    qty_key = unit + (f" {qual}" if qual else "")
                    facts_by_qty.setdefault(qty_key, []).append(
                        (s, m.group("num")))
            for unit, entries in facts_by_qty.items():
                docs_seen = {e[0]["doc_id"] for e in entries}
                vals = {e[1] for e in entries}
                if len(docs_seen) >= 2 and len(vals) >= 2:
                    (s1, v1), (s2, v2) = entries[0], entries[1]
                    try:
                        diff = abs(float(v1) - float(v2))
                    except ValueError:
                        continue
                    diff_s = str(int(diff)) if diff == int(diff) else \
                        str(round(diff, 2))

                    def _stage_word(sent):
                        toks = set(tokenize(sent["sentence"]))
                        for w in ("planned", "processed", "performed",
                                  "collected", "actual", "specified"):
                            if w in toks:
                                return f" ({w})"
                        return ""
                    n += 1
                    claims.append({
                        "claim_id": f"{qid}.c{n}",
                        "text": (f"{v1} {unit}{_stage_word(s1)} and "
                                 f"{v2} {unit}{_stage_word(s2)} "
                                 f"differ by {diff_s} {unit}."),
                        "layer": "synthesized",
                        "citations": [
                            {"chunk_id": s1["chunk_id"],
                             "quote": s1["sentence"]},
                            {"chunk_id": s2["chunk_id"],
                             "quote": s2["sentence"]}],
                        "evidence": {"computed_from": [v1, v2],
                                     "quantity": unit},
                    })
                    break
        verdict = "answered"
        uncertainty = "none"
    elif strong_aspects:
        n = 0
        for a in strong_aspects:
            s = a["sentences"][0]
            n += 1
            claims.append(make_claim(qid, n, s))
        verdict = "partially_answered"
        uncertainty = "coverage"
        missing_names = [a["aspect"] for a in missing_aspects + weak_aspects]
        gap = ("Covered: " + "; ".join(a["aspect"]
                                        for a in strong_aspects)
               + ". Not settled by the corpus: "
               + "; ".join(missing_names)
               + ". The nearest evidence is cited; a document "
               "reporting the missing aspect would settle it.")
    else:
        n = 0
        for s in nearest:
            n += 1
            claims.append(make_claim(qid, n, s))
        verdict = "not_in_kb"
        uncertainty = "retrieval"
        uncovered = [c["term"] for c in concepts
                     if c["term"] not in
                     {t for s in sentences for t in s["matched_concepts"]}]
        gap = ("No passage in the knowledge base settles this "
               "question. Uncovered aspects: "
               + (", ".join(uncovered) if uncovered
                  else "the requested fact itself")
               + ". Nearest evidence is cited where it exists; it "
               "does not answer the question. A document reporting "
               + (", ".join(uncovered[:3]) if uncovered
                  else "the requested fact")
               + " would settle it.")
    unreadable = [d["doc_id"] for d in index["documents"]
                  if not d["status"].startswith("indexed")]
    if unreadable and verdict != "answered":
        gap += (" Coverage note: unreadable files could not be "
                "searched: " + ", ".join(unreadable) + ".")
    record = {
        "question_id": qid, "question": question, "verdict": verdict,
        "uncertainty": uncertainty, "gap": gap, "claims": claims,
        "draft": True, "review_status": "pending_agent_review",
        "retrieval": {
            "version_policy": version,
            "concepts": [c["term"] for c in concepts],
            "aspects": [{"aspect": a["aspect"],
                         "best_coverage": a["best_coverage"]}
                        for a in aspect_results],
            "evidence_sentences": [
                {"chunk_id": s["chunk_id"], "sentence": s["sentence"],
                 "coverage": s["coverage"],
                 "matched_concepts": s["matched_concepts"]}
                for s in sentences[:5]],
            "nearest_evidence": [
                {"chunk_id": s["chunk_id"], "sentence": s["sentence"],
                 "coverage": s["coverage"]} for s in nearest],
            "linked_conflicts": [c["quantity_key"]
                                 for c in linked_conflicts],
            "unreadable_docs": unreadable,
        },
    }
    if adjudication:
        record["adjudication"] = adjudication
    search_record = {
        "question_id": qid, "query": question,
        "query_terms": search["query_terms"],
        "query_concepts": search["query_concepts"],
        "verdict": search["verdict"], "reason": search["reason"],
        "filters": {"version": version, "draft_retrieval": True},
        "coverage": search["coverage"],
        "hit_chunk_ids": [h["chunk_id"] for h in search["hits"]],
    }
    return record, search_record


# ------------------------------------------------- discovery (run-case)

def _collect_questions_from_obj(obj, out, depth=0):
    if depth > 4:
        return
    if isinstance(obj, dict):
        for key in ("questions", "items", "queries", "tasks"):
            val = obj.get(key)
            if isinstance(val, list):
                for item in val:
                    if isinstance(item, str) and item.strip():
                        out.append({"id": None, "question": item.strip()})
                    elif isinstance(item, dict):
                        q = item.get("question") or item.get("text") \
                            or item.get("query") or item.get("prompt")
                        if q:
                            out.append({"id": item.get("id")
                                        or item.get("question_id"),
                                        "question": str(q).strip()})
        q = obj.get("question")
        if isinstance(q, str) and q.strip():
            out.append({"id": obj.get("id") or obj.get("question_id"),
                        "question": q.strip()})
        for v in obj.values():
            _collect_questions_from_obj(v, out, depth + 1)
    elif isinstance(obj, list):
        for v in obj:
            _collect_questions_from_obj(v, out, depth + 1)


def extract_questions(case_raw, task_text, extra_texts):
    """Questions from case.json, task.md and question files, deduped."""
    found = []
    _collect_questions_from_obj(case_raw, found)
    for text in [task_text] + extra_texts:
        if not text:
            continue
        for line in text.splitlines():
            s = line.strip().lstrip("-*•0123456789.)、 ").strip()
            if ("?" in s or "？" in s) and len(s) >= 8:
                found.append({"id": None, "question": s})
    questions, seen = [], set()
    for item in found:
        norm = re.sub(r"\s+", " ", item["question"].lower()).strip()
        if norm in seen or len(norm) < 6:
            continue
        seen.add(norm)
        qid = item.get("id") or f"Q{len(questions) + 1}"
        questions.append({"question_id": str(qid),
                          "question": item["question"]})
    return questions


def discover_inputs(input_dir, case_path, task_path):
    """Classify input files: instructions / manifest / questions / corpus."""
    case_raw = {}
    try:
        case_raw = load_json(case_path)
    except (OSError, json.JSONDecodeError):
        pass
    task_text = ""
    if task_path and os.path.exists(task_path):
        with open(task_path, encoding="utf-8", errors="replace") as f:
            task_text = f.read()
    instruction_names = {"case.json", "task.md"}
    manifest, manifest_path = {}, None
    question_texts, corpus_files, classified = [], [], []
    for root, dirs, files in os.walk(input_dir):
        dirs.sort()
        for fn in sorted(files):
            path = os.path.join(root, fn)
            rel = os.path.relpath(path, input_dir)
            low = fn.lower()
            if low in instruction_names:
                classified.append({"path": rel, "role": "instruction"})
                continue
            ext = os.path.splitext(low)[1]
            if ext == ".json":
                try:
                    obj = load_json(path)
                except (OSError, json.JSONDecodeError):
                    obj = None
                if isinstance(obj, dict) and isinstance(
                        obj.get("documents"), dict):
                    manifest, manifest_path = obj, rel
                    classified.append({"path": rel, "role": "manifest"})
                    continue
                probe = []
                _collect_questions_from_obj(obj, probe)
                if probe and ("question" in low or len(probe) >= 2):
                    question_texts.append(json.dumps(obj,
                                                     ensure_ascii=False))
                    classified.append({"path": rel,
                                       "role": "question_file"})
                    continue
            if ext in (".md", ".txt") and ("question" in low
                                           or "问题" in fn):
                with open(path, encoding="utf-8", errors="replace") as f:
                    question_texts.append(f.read())
                classified.append({"path": rel, "role": "question_file"})
                continue
            corpus_files.append(rel)
            classified.append({"path": rel, "role": "corpus"})
    return {"case_raw": case_raw, "task_text": task_text,
            "manifest": manifest, "manifest_path": manifest_path,
            "question_texts": question_texts,
            "corpus_files": corpus_files, "classified": classified}


def write_review_checklist(path, answers, index, check):
    check_by_id = {r["claim_id"]: r for r in check["results"]}
    lines = ["# Review checklist — draft answers need your judgement", "",
             "The draft in `answers.json` was produced mechanically "
             "(extractive claims bound to verbatim evidence sentences). "
             "Work through every MISSING item below, edit "
             "`answers.json` where the draft is wrong or thin, then "
             "run the assemble command. Keep every quote a verbatim "
             "substring of its cited chunk and every number present "
             "in a cited passage.", ""]
    for q in answers.get("questions", []):
        qid = q["question_id"]
        lines.append(f"## {qid} — {q['question']}")
        lines.append(f"- Draft verdict: **{q['verdict']}** "
                     f"(uncertainty: {q.get('uncertainty', 'none')})")
        ret = q.get("retrieval", {})
        for a in ret.get("aspects", []):
            lines.append(f"- Aspect `{a['aspect']}`: best evidence "
                         f"coverage {a['best_coverage']}")
        for cl in q.get("claims", []):
            r = check_by_id.get(cl["claim_id"], {})
            lines.append(f"- Claim {cl['claim_id']} "
                         f"(check: {r.get('verdict', 'unchecked')}): "
                         f"{cl['text']}")
        missing = []
        if q["verdict"] == "partially_answered":
            missing.append("MISSING: confirm the uncovered aspects in "
                           "the gap statement are truly absent; if a "
                           "passage settles one, add a claim and "
                           "upgrade the verdict")
        if q["verdict"] == "not_in_kb":
            missing.append("MISSING: confirm the nearest evidence "
                           "really does not settle the question; "
                           "check synonyms and version=all before "
                           "keeping not_in_kb")
        if q["verdict"] == "conflicting_evidence":
            missing.append("MISSING: read both sides; keep the "
                           "adjudication only if the corpus itself "
                           "settles the conflict, otherwise state "
                           "that it does not")
        if q["verdict"] == "answered":
            missing.append("MISSING: read each cited sentence against "
                           "its claim (negation scope, planned vs "
                           "actual, version); the checker verifies "
                           "presence, you verify support")
        if ret.get("unreadable_docs"):
            missing.append("MISSING: unreadable files "
                           + ", ".join(ret["unreadable_docs"])
                           + " — extract text and run repair if "
                           "tooling allows, else keep them named as "
                           "coverage gaps")
        for m in missing:
            lines.append(f"- {m}")
        lines.append("")
    lines.append("After edits: run assemble, confirm SELF_CHECK: PASS, "
                 "and that every MISSING item above is resolved or "
                 "honestly carried into the gap statements.")
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")


def cmd_run_case(args):
    try:
        case = load_case(args.case)
    except (OSError, json.JSONDecodeError) as e:
        print(f"error: cannot read case file: {e}", file=sys.stderr)
        return 2
    os.makedirs(args.work_dir, exist_ok=True)
    os.makedirs(args.out_dir, exist_ok=True)
    write_provisional_set(args.out_dir, case, "run-case: provisional")
    disc = discover_inputs(args.input_dir, args.case, args.task)
    # Build the index over corpus files only: stage them in work/corpus.
    corpus_dir = os.path.join(args.work_dir, "corpus")
    if os.path.isdir(corpus_dir):
        shutil.rmtree(corpus_dir)
    os.makedirs(corpus_dir)
    for rel in disc["corpus_files"]:
        src = os.path.join(args.input_dir, rel)
        dst = os.path.join(corpus_dir, rel)
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        shutil.copyfile(src, dst)
    index = build_index(corpus_dir, disc["manifest"])
    index["input_classification"] = disc["classified"]
    index_path = os.path.join(args.work_dir, "index.json")
    write_json(index_path, index)
    conflicts = find_conflicts(index)
    questions = extract_questions(disc["case_raw"], disc["task_text"],
                                  disc["question_texts"])
    answers = {"questions": []}
    searches = []
    for q in questions:
        record, search_record = draft_question(
            index, q["question_id"], q["question"], conflicts)
        answers["questions"].append(record)
        searches.append(search_record)
    qa_log = {"searches": searches}
    answers_path = os.path.join(args.work_dir, "answers.json")
    write_json(answers_path, answers)
    write_json(os.path.join(args.work_dir, "draft-answers.json"), answers)
    check = check_claims(index, flatten_claims(answers), 0.5)
    write_review_checklist(os.path.join(args.work_dir,
                                        "review_checklist.md"),
                           answers, index, check)
    fin_args = argparse.Namespace(
        case=args.case, index=index_path, answers=answers_path,
        qa_log=None, out_dir=args.out_dir, min_overlap=0.5,
        draft=os.path.join(args.work_dir, "draft-answers.json"),
        qa_log_obj=qa_log)
    rc = _finalize_impl(fin_args)
    ver_args = argparse.Namespace(case=args.case, out_dir=args.out_dir,
                                  min_overlap=0.5)
    vrc = cmd_verify(ver_args)
    verdicts = {}
    for q in answers["questions"]:
        verdicts[q["verdict"]] = verdicts.get(q["verdict"], 0) + 1
    print(json.dumps({
        "stage": "run-case draft complete",
        "questions_found": len(questions),
        "questions_answered_draft": len(answers["questions"]),
        "draft_verdicts": verdicts,
        "corpus_files": len(disc["corpus_files"]),
        "indexed": index["coverage"]["indexed"],
        "unreadable": index["coverage"]["unreadable_or_empty"],
        "conflict_candidates": len(conflicts["conflict_candidates"]),
        "finalize_rc": rc, "verify_rc": vrc,
        "next": "read review_checklist.md, edit answers.json, "
                "then run assemble",
    }, ensure_ascii=False, indent=1))
    return 0 if vrc == 0 else 1


# ------------------------------------------------------------- finalize

def compute_confidence(question, check_by_id, docs):
    """Written grading rules; the script, not the agent, assigns grades.

    high   answered, every claim supported, >=2 independent sources
           (distinct base documents) agree
    medium answered, every claim supported, single source
    low    partially answered, any inferred claim, any partially
           supported claim, or conflicting evidence
    none   not in knowledge base
    """
    verdict = question.get("verdict", "")
    if verdict == "not_in_kb":
        return "none"
    claims = question.get("claims", [])
    if verdict == "conflicting_evidence":
        return "low"
    if verdict != "answered" or not claims:
        return "low"
    bases = set()
    for cl in claims:
        r = check_by_id.get(cl.get("claim_id"), {})
        if r.get("verdict") != "supported":
            return "low"
        if cl.get("layer") == "inferred":
            return "low"
        for c in cl.get("citations", []):
            cid = c["chunk_id"] if isinstance(c, dict) else c
            doc_id = cid.split("#")[0]
            bases.add(docs.get(doc_id, {}).get("base_name", doc_id))
    return "high" if len(bases) >= 2 else "medium"


def validate_question(question, check_by_id, qa_searches, conflicts, docs):
    """Return list of gate failures for one question record."""
    fails = []
    qid = question.get("question_id", "?")
    verdict = question.get("verdict", "")
    claims = question.get("claims", [])
    if verdict not in VERDICTS:
        fails.append(f"{qid}: verdict '{verdict}' not in {VERDICTS}")
        return fails
    supported = [c for c in claims
                 if check_by_id.get(c.get("claim_id"), {}).get("verdict")
                 == "supported"]
    if verdict == "answered":
        if not claims:
            fails.append(f"{qid}: answered but no claims")
        elif len(supported) != len(claims):
            fails.append(f"{qid}: answered but not every claim is supported")
    if verdict == "partially_answered":
        if not supported:
            fails.append(f"{qid}: partially_answered but no supported claim")
        if not (question.get("gap") or "").strip():
            fails.append(f"{qid}: partially_answered but gap is empty")
    if verdict == "not_in_kb":
        if not (question.get("gap") or "").strip():
            fails.append(f"{qid}: not_in_kb but gap is empty")
        recs = [s for s in qa_searches if s.get("question_id") == qid]
        if not recs:
            fails.append(f"{qid}: not_in_kb but no search record in qa-log")
    if verdict == "conflicting_evidence":
        doc_ids = set()
        for c in claims:
            for cite in c.get("citations", []):
                cid = cite["chunk_id"] if isinstance(cite, dict) else cite
                doc_ids.add(cid.split("#")[0])
        if len(doc_ids) < 2 and not (question.get("adjudication") or "").strip():
            fails.append(f"{qid}: conflicting_evidence but citations cover "
                         f"<2 documents and no adjudication given")
    # Conflict presentation: a claim asserting one side of a conflict
    # candidate must cite both sides or carry an adjudication.
    # Superseded versions of a cited base document are exempt: version
    # discipline (cite latest, label the version) already handles them.
    claim_text = " ".join(c.get("text", "") for c in claims).lower()
    claim_nums = claim_numbers(claim_text)
    cited_docs = set()
    for c in claims:
        for cite in c.get("citations", []):
            cid = cite["chunk_id"] if isinstance(cite, dict) else cite
            cited_docs.add(cid.split("#")[0])
    cited_bases = {docs.get(d, {}).get("base_name", d) for d in cited_docs}
    q_concepts = query_concepts(question.get("question", ""))
    for cand in conflicts.get("conflict_candidates", []):
        if cand.get("kind") == "stage_contrast":
            continue  # planned-vs-actual: present labelled, gate-free
        if not (claim_nums & set(cand["distinct_values"])):
            continue
        # Precision: only facts whose snippet matches >= 2 question
        # concepts and >= half of them count as sides of *this*
        # question's conflict, and only when qualifying facts span
        # >= 2 distinct values; a shared unit word alone, or another
        # document stating the same value, does not make an answer
        # one-sided.
        cand_docs, cand_values = set(), set()
        for f in cand["facts"]:
            if f.get("base_name") in cited_bases and docs.get(
                    f["doc_id"], {}).get("is_latest_version") is False:
                continue
            ftoks = set(tokenize(f["snippet"]))
            ftoks |= {stem_token(t) for t in list(ftoks)}
            matched = [c["term"] for c in q_concepts
                       if ftoks & set(c["forms"])]
            if (len(matched) >= 2
                    and len(matched) >= 0.5 * len(q_concepts)) \
                    or f["doc_id"] in cited_docs:
                cand_docs.add(f["doc_id"])
                cand_values.add(f["value"])
        if len(cand_values) < 2:
            continue
        if cited_docs & cand_docs and not cand_docs <= cited_docs:
            if not (question.get("adjudication") or "").strip():
                fails.append(
                    f"{qid}: quantity '{cand['quantity_key']}' is in "
                    f"conflict across {sorted(cand_docs)} but the answer "
                    f"cites only {sorted(cited_docs & cand_docs)} with "
                    f"no adjudication")
    return fails


def render_answers_md(answers, check, qa_log, conflicts, index,
                      repairs=None, change_records=None):
    docs = {d["doc_id"]: d for d in index["documents"]}
    check_by_id = {r["claim_id"]: r for r in check["results"]}
    lines = ["# Knowledge-base answers", ""]
    cov = index.get("coverage", {})
    lines.append(f"Corpus coverage: {cov.get('indexed', '?')} of "
                 f"{cov.get('files_seen', '?')} files indexed, "
                 f"{cov.get('chunks', '?')} chunks. "
                 f"Duplicate groups (exact): "
                 f"{cov.get('duplicate_groups_exact', '?')}; "
                 f"version chains: {cov.get('version_chains', '?')}; "
                 f"version conflicts: {cov.get('version_conflicts', '?')}.")
    lines.append("")
    for q in answers.get("questions", []):
        qid = q.get("question_id", "?")
        lines.append(f"## {qid} — {q.get('question', '')}")
        lines.append("")
        lines.append(f"- Verdict: **{q.get('verdict', '')}**")
        lines.append(f"- Confidence: **{q.get('confidence', '')}**")
        lines.append(f"- Uncertainty: {q.get('uncertainty', 'none')}")
        recs = [s for s in qa_log.get("searches", [])
                if s.get("question_id") == qid]
        for s in recs:
            c = s.get("coverage", {})
            lines.append(
                f"- Search: `{s.get('query', '')}` → {s.get('verdict', '')}; "
                f"searched {len(c.get('docs_searched', []))} docs, "
                f"hits in {c.get('docs_with_hits', [])}; excluded: "
                + ", ".join(f"{e['doc_id']} ({e['reason']})"
                            for e in c.get("docs_excluded", [])))
            if s.get("expansion"):
                lines.append(f"  - Expansion terms: "
                             f"{s['expansion'].get('added_terms', [])}")
        lines.append("")
        for cl in q.get("claims", []):
            r = check_by_id.get(cl.get("claim_id"), {})
            lines.append(f"- [{cl.get('layer', 'stated')}] {cl.get('text', '')} "
                         f"(check: {r.get('verdict', 'unchecked')})")
            for cite in cl.get("citations", []):
                if isinstance(cite, str):
                    cite = {"chunk_id": cite}
                cid = cite.get("chunk_id", "")
                doc_id = cid.split("#")[0]
                d = docs.get(doc_id, {})
                ver = f" v{d['version']}" if d.get("version") else ""
                quote = cite.get("quote", "")
                lines.append(f"  - `{cid}`{ver}"
                             + (f" — \"{quote}\"" if quote else ""))
        if q.get("adjudication"):
            lines.append(f"- Adjudication: {q['adjudication']}")
        if q.get("gap"):
            lines.append(f"- Gap: {q['gap']}")
        nearest = q.get("retrieval", {}).get("nearest_evidence", [])
        if q.get("verdict") in ("not_in_kb", "partially_answered") \
                and nearest:
            lines.append("- Nearest evidence (does not settle the "
                         "question):")
            for n in nearest:
                lines.append(f"  - `{n['chunk_id']}` "
                             f"(coverage {n['coverage']}): "
                             f"\"{n['sentence']}\"")
        lines.append("")
    lines.append("## Question coverage reconciliation")
    lines.append("")
    by_verdict = {}
    for q in answers.get("questions", []):
        by_verdict[q.get("verdict", "?")] = by_verdict.get(
            q.get("verdict", "?"), 0) + 1
    lines.append(f"Questions total: {len(answers.get('questions', []))}; "
                 f"by verdict: {by_verdict}. Every question below has "
                 f"exactly one disposition; counts conserve.")
    lines.append("")
    for q in answers.get("questions", []):
        lines.append(f"- {q.get('question_id')}: {q.get('verdict')} "
                     f"(confidence {q.get('confidence')}, "
                     f"{len(q.get('claims', []))} claim(s))")
    lines.append("")
    if repairs:
        lines.append("## Finalize repairs (honest downgrades)")
        lines.append("")
        for r in repairs:
            lines.append(f"- {r}")
        lines.append("")
    if change_records:
        lines.append("## Change records vs mechanical draft")
        lines.append("")
        for r in change_records:
            lines.append(f"- {json.dumps(r, ensure_ascii=False)}")
        lines.append("")
    unanchored = check.get("unanchored_claims", [])
    lines.append("## Unanchored claims (must be empty for a complete run)")
    lines.append("")
    if unanchored:
        for u in unanchored:
            lines.append(f"- {u['claim_id']}: {u['text']} — "
                         f"{'; '.join(u['problems'])}")
    else:
        lines.append("- none")
    lines.append("")
    lines.append("## Conflict candidates in the corpus")
    lines.append("")
    cands = conflicts.get("conflict_candidates", [])
    if cands:
        for cand in cands:
            lines.append(f"- `{cand['quantity_key']}`: values "
                         f"{cand['distinct_values']} across "
                         f"{sorted({f['doc_id'] for f in cand['facts']})}")
    else:
        lines.append("- none detected mechanically")
    lines.append("")
    return "\n".join(lines)


FIELD_ALIASES = [
    (("answer", "qa", "question", "答案", "问答", "问题"), "answers"),
    (("version", "版本"), "version_relations"),
    (("duplicate", "dedup", "重复", "去重"), "duplicates"),
    (("metadata", "元数据"), "metadata"),
    (("index", "inventory", "catalog", "library", "manifest", "索引",
      "清单", "目录", "盘点"), "kb_index"),
    (("coverage", "retrieval", "search", "覆盖", "检索"), "retrieval"),
    (("citation", "verification", "check", "grounding", "引用",
      "核验", "校验"), "citation_check"),
    (("conflict", "冲突"), "conflicts"),
    (("failure", "skipped", "skip", "失败", "跳过"), "failures"),
    (("recovery", "repair", "恢复"), "recovery"),
    (("operation", "log", "record", "日志", "操作", "记录"), "operations"),
    (("gap", "uncertaint", "missing", "limitation", "缺口", "不确定",
      "缺失"), "uncertainties"),
    (("evidence", "source", "provenance", "证据", "来源"), "evidence"),
    (("status", "状态"), "status"),
    (("case",), "case_id"),
]


_GENERIC_FIELD_TOKENS = {"id", "name", "field", "value", "info", "data",
                         "detail", "details", "list", "summary"}


def _field_tokens(name):
    low = name.lower()
    toks = set(re.split(r"[^a-z0-9]+", low)) - {""} - _GENERIC_FIELD_TOKENS
    for run in CJK_RE.findall(name):
        toks.update(run[i:i + 2] for i in range(len(run) - 1))
        toks.update(run)
    return toks


def fill_contract(fields, values):
    """Two-tier fill: exact/alias (EN+ZH, longest needle first), then
    token-overlap scoring incl. CJK bigrams. Values embed real
    content, never file-path pointers."""
    filled, unfilled = {}, []
    for field in fields:
        if field in values:
            filled[field] = values[field]
            continue
        low = field.lower()
        target, best_len = None, 0
        for needles, key in FIELD_ALIASES:
            for n in needles:
                if n in low and len(n) > best_len:
                    target, best_len = key, len(n)
        if target is None:
            ftoks = _field_tokens(field)
            best, best_score = None, 0.0
            for key in values:
                ktoks = _field_tokens(key)
                if not ktoks or not ftoks:
                    continue
                score = len(ftoks & ktoks) / min(len(ftoks), len(ktoks))
                if score > best_score:
                    best, best_score = key, score
            target = best if best_score >= 0.5 else None
        if target is not None and target in values:
            filled[field] = values[target]
        else:
            filled[field] = None
            unfilled.append(field)
    return filled, unfilled


def _repair_answers(index, answers, qa_log, conflicts, min_overlap):
    """Auto-repair fixable gate failures; return repair records.

    Repairs are honest downgrades, never silent upgrades: unsupported
    claims are dropped, verdicts fall to what the remaining evidence
    supports, one-sided conflicts gain their counter-side claims, and
    missing search records are backfilled by actually searching.
    """
    repairs = []
    searches = qa_log.setdefault("searches", [])
    have_search = {s.get("question_id") for s in searches}
    docs = {d["doc_id"]: d for d in index["documents"]}
    for q in answers.get("questions", []):
        qid = q.get("question_id")
        if qid not in have_search:
            version = "all" if any(m in (q.get("question", "").lower())
                                   for m in HISTORY_MARKERS) else "latest"
            res = run_search(index, q.get("question", ""), 5, None,
                             version, False, 1.0)
            searches.append({
                "question_id": qid, "query": q.get("question", ""),
                "query_terms": res["query_terms"],
                "query_concepts": res["query_concepts"],
                "verdict": res["verdict"], "reason": res["reason"],
                "filters": {"version": version, "backfilled": True},
                "coverage": res["coverage"],
                "hit_chunk_ids": [h["chunk_id"] for h in res["hits"]]})
            repairs.append(f"{qid}: search record backfilled by "
                           f"running the search during finalize")
    for _round in range(3):
        claims = flatten_claims(answers)
        check = check_claims(index, claims, min_overlap)
        check_by_id = {r["claim_id"]: r for r in check["results"]}
        changed = False
        for q in answers.get("questions", []):
            qid = q.get("question_id", "?")
            bad = [c for c in q.get("claims", [])
                   if check_by_id.get(c.get("claim_id"), {}).get(
                       "verdict") == "unsupported"]
            if bad:
                bad_ids = {c["claim_id"] for c in bad}
                q["claims"] = [c for c in q["claims"]
                               if c["claim_id"] not in bad_ids]
                repairs.append(
                    f"{qid}: dropped unsupported claim(s) "
                    f"{sorted(bad_ids)} (anchors/quotes did not verify)")
                changed = True
        claims = flatten_claims(answers)
        check = check_claims(index, claims, min_overlap)
        check_by_id = {r["claim_id"]: r for r in check["results"]}
        for q in answers.get("questions", []):
            qid = q.get("question_id", "?")
            fails = validate_question(q, check_by_id, searches,
                                      conflicts, docs)
            if not fails:
                continue
            supported = [c for c in q.get("claims", [])
                         if check_by_id.get(c.get("claim_id"), {}).get(
                             "verdict") == "supported"]
            verdict = q.get("verdict")
            if verdict == "answered" and len(supported) != len(
                    q.get("claims", [])):
                if supported:
                    q["verdict"] = "partially_answered"
                    weak = [c["claim_id"] for c in q["claims"]
                            if c not in supported]
                    q["gap"] = (q.get("gap") or "") + (
                        f" Downgraded during finalize: claim(s) "
                        f"{weak} are not fully supported by their "
                        f"citations, so the answer is partial.")
                    repairs.append(f"{qid}: answered -> "
                                   f"partially_answered (unsupported "
                                   f"claims remain)")
                else:
                    q["verdict"] = "not_in_kb"
                    q["gap"] = (q.get("gap") or "") + (
                        " Downgraded during finalize: no claim is "
                        "supported by a verifiable citation, so the "
                        "knowledge base is treated as not settling "
                        "this question.")
                    repairs.append(f"{qid}: answered -> not_in_kb "
                                   f"(no supported claims)")
                changed = True
            elif verdict == "partially_answered" and not supported:
                q["verdict"] = "not_in_kb"
                q["gap"] = (q.get("gap") or "") + (
                    " Downgraded during finalize: no supported claim "
                    "remains.")
                repairs.append(f"{qid}: partially_answered -> "
                               f"not_in_kb (no supported claims)")
                changed = True
            if q.get("verdict") in ("partially_answered", "not_in_kb") \
                    and not (q.get("gap") or "").strip():
                nearest = q.get("retrieval", {}).get("nearest_evidence",
                                                     [])
                near_txt = (" Nearest evidence: " + "; ".join(
                    f"{n['chunk_id']} \u2014 {n['sentence']}"
                    for n in nearest[:2])) if nearest else ""
                q["gap"] = ("The corpus does not fully settle this "
                            "question; see the search coverage record "
                            "for what was searched." + near_txt)
                repairs.append(f"{qid}: empty gap filled with an "
                               f"honest missing-evidence statement")
                changed = True
            # One-sided conflict: add counter-side claims.
            for fail in list(fails):
                if "is in conflict across" in fail:
                    qnums = claim_numbers(" ".join(
                        c.get("text", "") for c in q.get("claims", [])))
                    cited = set()
                    for c in q.get("claims", []):
                        for cite in c.get("citations", []):
                            cid = cite["chunk_id"] if isinstance(
                                cite, dict) else cite
                            cited.add(cid.split("#")[0])
                    q_concepts = query_concepts(q.get("question", ""))
                    for cand in conflicts.get("conflict_candidates", []):
                        if not (qnums & set(cand["distinct_values"])):
                            continue
                        n = len(q.get("claims", []))
                        for f in cand["facts"]:
                            if f["doc_id"] in cited:
                                continue
                            ftoks = set(tokenize(f["snippet"]))
                            ftoks |= {stem_token(t)
                                      for t in list(ftoks)}
                            _m = [c["term"] for c in q_concepts
                                  if ftoks & set(c["forms"])]
                            if len(_m) < 2 or len(_m) < 0.5 * len(
                                    q_concepts):
                                continue
                            n += 1
                            q.setdefault("claims", []).append({
                                "claim_id": f"{qid}.c{n}",
                                "text": f["snippet"],
                                "layer": "stated",
                                "citations": [{
                                    "chunk_id": f["chunk_id"],
                                    "quote": f["snippet"]}],
                                "evidence": {"auto_added_counter_side":
                                             cand["quantity_key"]}})
                            cited.add(f["doc_id"])
                            repairs.append(
                                f"{qid}: counter-side claim added "
                                f"from {f['doc_id']} for quantity "
                                f"'{cand['quantity_key']}'")
                            changed = True
                    if q.get("verdict") == "answered":
                        q["verdict"] = "conflicting_evidence"
                        q["uncertainty"] = "conflict"
                        q["gap"] = (q.get("gap") or "") + (
                            " Sources disagree on a cited quantity; "
                            "both sides are now presented.")
                        repairs.append(f"{qid}: answered -> "
                                       f"conflicting_evidence "
                                       f"(one-sided conflict repaired)")
                        changed = True
            if q.get("verdict") == "conflicting_evidence" and not (
                    q.get("adjudication") or "").strip():
                doc_ids = set()
                for c in q.get("claims", []):
                    for cite in c.get("citations", []):
                        cid = cite["chunk_id"] if isinstance(
                            cite, dict) else cite
                        doc_ids.add(cid.split("#")[0])
                if len(doc_ids) < 2:
                    q["adjudication"] = (
                        "The cited sources conflict, but the corpus "
                        "as indexed does not settle which side "
                        "governs; both the conflict and this limit "
                        "are recorded for human review.")
                    repairs.append(f"{qid}: adjudication recorded as "
                                   f"unsettled by the corpus")
                    changed = True
        if not changed:
            break
    return repairs


def _change_records(draft_path, answers):
    """Diff final answers against the mechanical draft snapshot."""
    if not draft_path or not os.path.exists(draft_path):
        return []
    try:
        draft = load_json(draft_path)
    except (OSError, json.JSONDecodeError):
        return []
    draft_q = {q.get("question_id"): q for q in draft.get("questions", [])}
    records = []
    for q in answers.get("questions", []):
        qid = q.get("question_id")
        dq = draft_q.get(qid)
        if dq is None:
            records.append({"question_id": qid, "change": "question_added"})
            continue
        if dq.get("verdict") != q.get("verdict"):
            records.append({"question_id": qid, "change": "verdict",
                            "from": dq.get("verdict"),
                            "to": q.get("verdict")})
        draft_claims = {c.get("claim_id"): c.get("text", "")
                        for c in dq.get("claims", [])}
        final_claims = {c.get("claim_id"): c.get("text", "")
                        for c in q.get("claims", [])}
        for cid in sorted(set(final_claims) - set(draft_claims)):
            records.append({"question_id": qid, "change": "claim_added",
                            "claim_id": cid})
        for cid in sorted(set(draft_claims) - set(final_claims)):
            records.append({"question_id": qid,
                            "change": "claim_removed", "claim_id": cid})
        for cid in sorted(set(draft_claims) & set(final_claims)):
            if draft_claims[cid] != final_claims[cid]:
                records.append({"question_id": qid,
                                "change": "claim_edited",
                                "claim_id": cid})
        if (dq.get("gap") or "") != (q.get("gap") or ""):
            records.append({"question_id": qid, "change": "gap_edited"})
    return records


def _finalize_impl(args):
    try:
        case = load_case(args.case)
        index = load_json(args.index)
    except (OSError, json.JSONDecodeError) as e:
        print(f"error: cannot read input: {e}", file=sys.stderr)
        return 2
    try:
        os.makedirs(args.out_dir, exist_ok=True)
    except OSError as e:
        print(f"error: output directory unwritable: {e}", file=sys.stderr)
        return 2
    answers, answers_missing = {"questions": []}, False
    if getattr(args, "answers", None) and os.path.exists(args.answers):
        try:
            answers = load_json(args.answers)
        except (OSError, json.JSONDecodeError):
            answers_missing = True
    else:
        answers_missing = True
    qa_log = getattr(args, "qa_log_obj", None) or {"searches": []}
    qa_path = getattr(args, "qa_log", None)
    if qa_path and os.path.exists(qa_path):
        try:
            qa_log = load_json(qa_path)
        except (OSError, json.JSONDecodeError):
            qa_log = {"searches": []}
    conflicts = find_conflicts(index)
    docs = {d["doc_id"]: d for d in index["documents"]}
    repairs = []
    if not answers_missing:
        repairs = _repair_answers(index, answers, qa_log, conflicts,
                                  args.min_overlap)
    claims = flatten_claims(answers)
    check = check_claims(index, claims, args.min_overlap)
    check_by_id = {r["claim_id"]: r for r in check["results"]}
    gate_fails = []
    for q in answers.get("questions", []):
        q["confidence"] = compute_confidence(q, check_by_id, docs)
        if q.get("draft"):
            q["review_status"] = q.get("review_status",
                                       "pending_agent_review")
        gate_fails.extend(validate_question(
            q, check_by_id, qa_log.get("searches", []), conflicts, docs))
    if answers_missing:
        gate_fails.append("answers file missing or unreadable; "
                          "no questions answered")
    if check["summary"]["unsupported"]:
        gate_fails.append(f"{check['summary']['unsupported']} unsupported "
                          f"claim(s) remain")
    change_records = _change_records(getattr(args, "draft", None), answers)
    coverage_by_q = {}
    for s in qa_log.get("searches", []):
        qid = s.get("question_id")
        if not qid:
            continue
        entry = coverage_by_q.setdefault(qid, {"searches": 0,
                                               "docs_with_hits": set(),
                                               "verdicts": []})
        entry["searches"] += 1
        entry["docs_with_hits"].update(
            s.get("coverage", {}).get("docs_with_hits", []))
        entry["verdicts"].append(s.get("verdict"))
    for entry in coverage_by_q.values():
        entry["docs_with_hits"] = sorted(entry["docs_with_hits"])
    by_verdict = {}
    for q in answers.get("questions", []):
        by_verdict[q.get("verdict", "?")] = by_verdict.get(
            q.get("verdict", "?"), 0) + 1
    question_coverage = {
        "questions_total": len(answers.get("questions", [])),
        "by_verdict": by_verdict,
        "dispositions": [{"question_id": q.get("question_id"),
                          "verdict": q.get("verdict"),
                          "confidence": q.get("confidence"),
                          "claims": len(q.get("claims", [])),
                          "searches_recorded": coverage_by_q.get(
                              q.get("question_id"), {}).get("searches", 0)}
                         for q in answers.get("questions", [])],
    }
    index_summary = {
        "artifact": "kb-index.json",
        "coverage": index.get("coverage", {}),
        "metadata_summary": index.get("metadata_summary", {}),
        "documents": [{"doc_id": d["doc_id"], "path": d["path"],
                       "directory": d.get("directory"),
                       "file_type": d.get("file_type"),
                       "version": d.get("version"),
                       "is_latest_version": d.get("is_latest_version"),
                       "duplicate_of": d.get("duplicate_of"),
                       "status": d["status"], "sha256": d.get("sha256"),
                       "permission": d.get("permission"),
                       "provenance": d.get("provenance", ""),
                       "extraction_method": d.get("extraction_method", ""),
                       "metadata": d.get("metadata", {})}
                      for d in index["documents"]],
        "duplicate_groups_exact": index.get("duplicate_groups_exact", []),
        "duplicate_groups_near": index.get("duplicate_groups_near", []),
        "version_chains": index.get("version_chains", []),
        "version_diffs": index.get("version_diffs", []),
        "supersession_edges": index.get("supersession_edges", []),
        "version_conflicts": index.get("version_conflicts", []),
        "alias_map": index.get("alias_map", {}),
        "recovery_operations": index.get("recovery_operations", []),
        "build_log": index.get("build_log", []),
        "input_classification": index.get("input_classification", []),
    }
    uncertainties = []
    for q in answers.get("questions", []):
        if q.get("gap"):
            uncertainties.append(f"{q.get('question_id')}: {q['gap']}")
    for d in index["documents"]:
        if not d["status"].startswith("indexed"):
            uncertainties.append(
                f"{d['doc_id']}: not searchable ({d['status']})")
    uncertainties.extend(gate_fails)
    status = "成功" if not gate_fails else "部分完成"
    evidence_table = []
    for q in answers.get("questions", []):
        cites = []
        for cl in q.get("claims", []):
            for cite in cl.get("citations", []):
                if isinstance(cite, str):
                    cite = {"chunk_id": cite}
                cid = cite.get("chunk_id", "")
                doc_id = cid.split("#")[0]
                d = docs.get(doc_id, {})
                cites.append({"claim_id": cl.get("claim_id"),
                              "chunk_id": cid, "doc_id": doc_id,
                              "path": d.get("path"),
                              "version": d.get("version"),
                              "quote": cite.get("quote", "")})
        evidence_table.append({"question_id": q.get("question_id"),
                               "verdict": q.get("verdict"),
                               "confidence": q.get("confidence"),
                               "citations": cites})
    failures = {
        "unreadable_or_empty": [
            {"doc_id": d["doc_id"], "path": d["path"],
             "status": d["status"], "detail": d.get("status_detail", "")}
            for d in index["documents"]
            if not d["status"].startswith("indexed")],
        "build_log": index.get("build_log", []),
        "version_conflicts": index.get("version_conflicts", []),
        "unanchored_claims": check.get("unanchored_claims", []),
        "gate_failures": gate_fails,
    }
    values = {
        "case_id": case["case_id"],
        "answers": answers.get("questions", []),
        "kb_index": index_summary,
        "version_relations": {
            "version_chains": index.get("version_chains", []),
            "supersession_edges": index.get("supersession_edges", []),
            "version_conflicts": index.get("version_conflicts", []),
            "version_diffs": index.get("version_diffs", []),
            "alias_map": index.get("alias_map", {})},
        "duplicates": {
            "duplicate_groups_exact": index.get(
                "duplicate_groups_exact", []),
            "duplicate_groups_near": index.get(
                "duplicate_groups_near", []),
            "duplicate_of": {d["doc_id"]: d["duplicate_of"]
                             for d in index["documents"]
                             if d.get("duplicate_of")}},
        "metadata": {"summary": index.get("metadata_summary", {}),
                     "documents": index_summary["documents"]},
        "retrieval": {"qa_log": qa_log,
                      "coverage_by_question": coverage_by_q,
                      "question_coverage": question_coverage},
        "citation_check": check,
        "conflicts": conflicts,
        "failures": failures,
        "recovery": {"recovery_operations": index.get(
            "recovery_operations", []),
            "build_log": index.get("build_log", [])},
        "operations": {"build_log": index.get("build_log", []),
                       "recovery_operations": index.get(
                           "recovery_operations", []),
                       "searches_recorded": len(
                           qa_log.get("searches", [])),
                       "repairs": repairs,
                       "change_records": change_records},
        "evidence": {
            "index_coverage": index.get("coverage", {}),
            "metadata_summary": index.get("metadata_summary", {}),
            "citation_check_summary": check["summary"],
            "searches_recorded": len(qa_log.get("searches", [])),
            "gate_failures": gate_fails,
            "repairs": repairs,
            "change_records": change_records,
            "question_coverage": question_coverage,
            "evidence_table": evidence_table,
            "artifacts": ["answers.md", "kb-index.json", "qa-log.json",
                          "citation-check.json", "conflicts.json"],
        },
        "uncertainties": uncertainties,
        "status": status,
    }
    filled, unfilled = fill_contract(case["contract_fields"], values)
    if unfilled and status == "成功":
        status = "部分完成"
        values["status"] = status
        filled, unfilled = fill_contract(case["contract_fields"], values)
    result = {"case_id": case["case_id"]}
    result.update(filled)
    result["status"] = status
    result["evidence"] = values["evidence"]
    result["uncertainties"] = uncertainties
    result["unfilled_contract_fields"] = unfilled
    try:
        write_json(os.path.join(args.out_dir, "result.json"), result)
        with open(os.path.join(args.out_dir, "answers.md"), "w",
                  encoding="utf-8") as f:
            f.write(render_answers_md(answers, check, qa_log, conflicts,
                                      index, repairs, change_records))
        write_json(os.path.join(args.out_dir, "kb-index.json"), index)
        write_json(os.path.join(args.out_dir, "qa-log.json"), qa_log)
        write_json(os.path.join(args.out_dir, "citation-check.json"), check)
        write_json(os.path.join(args.out_dir, "conflicts.json"), conflicts)
        write_json(os.path.join(args.out_dir, "answers.json"), answers)
    except OSError as e:
        print(f"error: cannot write output: {e}", file=sys.stderr)
        return 2
    print(json.dumps({"status": status, "unfilled": unfilled,
                      "gate_failures": gate_fails,
                      "repairs": repairs,
                      "questions": len(answers.get("questions", []))},
                     ensure_ascii=False, indent=1))
    return 0 if status == "成功" else 1


def cmd_finalize(args):
    return _finalize_impl(args)


def cmd_assemble(args):
    """Finalize + verify in one step (main-path step 3)."""
    rc = _finalize_impl(args)
    vrc = cmd_verify(argparse.Namespace(case=args.case,
                                        out_dir=args.out_dir,
                                        min_overlap=args.min_overlap))
    if vrc == 0:
        print("ASSEMBLE: deliverable verified")
    else:
        print("ASSEMBLE: verify failed — fix the named defects in "
              "answers.json and re-run assemble")
    return vrc


# --------------------------------------------------------------- verify

def cmd_verify(args):
    checks = []

    def record(name, ok, detail=""):
        checks.append({"check": name, "pass": bool(ok), "detail": detail})

    try:
        case = load_case(args.case)
    except (OSError, json.JSONDecodeError) as e:
        print(f"SELF_CHECK: FAIL (cannot read case: {e})")
        return 2
    out = args.out_dir
    result = None
    try:
        result = load_json(os.path.join(out, "result.json"))
        record("result_json_parses", True)
    except (OSError, json.JSONDecodeError) as e:
        record("result_json_parses", False, str(e))
    if result is None:
        for c in checks:
            print(f"{'PASS' if c['pass'] else 'FAIL'} {c['check']} {c['detail']}")
        print("SELF_CHECK: FAIL")
        return 1
    record("case_id_matches", result.get("case_id") == case["case_id"],
           f"result={result.get('case_id')} case={case['case_id']}")
    missing_keys = [f for f in case["contract_fields"] if f not in result]
    record("contract_fields_present", not missing_keys,
           f"missing: {missing_keys}")
    unfilled = result.get("unfilled_contract_fields", [])
    inconsistent = [f for f in case["contract_fields"]
                    if (result.get(f) is None) != (f in unfilled)]
    record("unfilled_list_consistent", not inconsistent,
           f"inconsistent: {inconsistent}")
    record("status_honest",
           not (result.get("status") == "成功" and unfilled),
           f"status={result.get('status')} unfilled={unfilled}")
    try:
        index = load_json(os.path.join(out, "kb-index.json"))
        record("index_present", True)
    except (OSError, json.JSONDecodeError) as e:
        index = None
        record("index_present", False, str(e))
    answers = {"questions": []}
    try:
        answers = load_json(os.path.join(out, "answers.json"))
        record("answers_present", True)
    except (OSError, json.JSONDecodeError) as e:
        record("answers_present", False, str(e))
    qa_log = {"searches": []}
    try:
        qa_log = load_json(os.path.join(out, "qa-log.json"))
    except (OSError, json.JSONDecodeError):
        pass
    if index is not None:
        claims = flatten_claims(answers)
        check = check_claims(index, claims, args.min_overlap)
        check_by_id = {r["claim_id"]: r for r in check["results"]}
        docs = {d["doc_id"]: d for d in index["documents"]}
        record("no_unsupported_claims",
               check["summary"]["unsupported"] == 0,
               f"unsupported: {check['summary']['unsupported']}")
        conflicts = find_conflicts(index)
        gate_fails = []
        conf_fails = []
        for q in answers.get("questions", []):
            gate_fails.extend(validate_question(
                q, check_by_id, qa_log.get("searches", []), conflicts, docs))
            computed = compute_confidence(q, check_by_id, docs)
            if q.get("confidence") != computed:
                conf_fails.append(f"{q.get('question_id')}: stated "
                                  f"{q.get('confidence')} != computed "
                                  f"{computed}")
        record("verdict_gates", not gate_fails, "; ".join(gate_fails))
        record("confidence_honest", not conf_fails, "; ".join(conf_fails))
        record("questions_answered", len(answers.get("questions", [])) > 0,
               f"questions: {len(answers.get('questions', []))}")
    md_path = os.path.join(out, "answers.md")
    if os.path.exists(md_path):
        with open(md_path, encoding="utf-8") as f:
            md = f.read()
        missing_q = [q.get("question_id") for q in answers.get("questions", [])
                     if q.get("question_id") not in md]
        record("answers_md_covers_questions", not missing_q,
               f"missing: {missing_q}")
    else:
        record("answers_md_covers_questions", False, "answers.md missing")
    for c in checks:
        print(f"{'PASS' if c['pass'] else 'FAIL'} {c['check']}"
              + (f" — {c['detail']}" if c["detail"] else ""))
    all_pass = all(c["pass"] for c in checks)
    print(f"SELF_CHECK: {'PASS' if all_pass else 'FAIL'}")
    return 0 if all_pass else 1


# ----------------------------------------------------------------- main

def main():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="cmd", required=True)

    pi = sub.add_parser("init", help="write provisional contract-complete set")
    pi.add_argument("--case", required=True)
    pi.add_argument("--out-dir", required=True)
    pi.set_defaults(fn=cmd_init)

    prc = sub.add_parser(
        "run-case",
        help="one-command main path: discover, index, draft, finalize, "
             "verify")
    prc.add_argument("--case", default="/input/case.json")
    prc.add_argument("--task", default="/input/task.md")
    prc.add_argument("--input-dir", default="/input")
    prc.add_argument("--out-dir", default="/app/output")
    prc.add_argument("--work-dir", default="/app/work")
    prc.set_defaults(fn=cmd_run_case)

    pas = sub.add_parser("assemble",
                         help="finalize + verify after editing answers")
    pas.add_argument("--case", required=True)
    pas.add_argument("--index", required=True)
    pas.add_argument("--answers", default=None)
    pas.add_argument("--qa-log", default=None)
    pas.add_argument("--draft", default=None,
                     help="mechanical draft snapshot for change records")
    pas.add_argument("--out-dir", required=True)
    pas.add_argument("--min-overlap", type=float, default=0.5)
    pas.set_defaults(fn=cmd_assemble)

    pb = sub.add_parser("build", help="build index from a corpus directory")
    pb.add_argument("--corpus", required=True)
    pb.add_argument("--out", required=True)
    pb.add_argument("--manifest", default=None,
                    help="optional JSON with per-document metadata "
                         "(doc_id, provenance, version, base_name, aliases, "
                         "version_note, title, author, date)")
    pb.set_defaults(fn=cmd_build)

    ps = sub.add_parser("search", help="BM25 search over the index")
    ps.add_argument("--index", required=True)
    ps.add_argument("--query", required=True)
    ps.add_argument("--topk", type=int, default=5)
    ps.add_argument("--doc", default=None,
                    help="doc_id, path, or manifest alias")
    ps.add_argument("--version", default="latest",
                    help="'latest' (default), 'all', or a version string")
    ps.add_argument("--min-score", type=float, default=1.0)
    ps.add_argument("--include-duplicates", action="store_true")
    ps.add_argument("--expand", action="store_true",
                    help="second pass with terms harvested from top hits")
    ps.add_argument("--question-id", default=None)
    ps.add_argument("--log", default=None,
                    help="append a coverage record to this qa-log.json")
    ps.add_argument("--out", default=None)
    ps.set_defaults(fn=cmd_search)

    pc = sub.add_parser("check", help="verify claims against cited passages")
    pc.add_argument("--index", required=True)
    pc.add_argument("--claims", required=True,
                    help="claims JSON, or answers.json with questions")
    pc.add_argument("--min-overlap", type=float, default=0.5)
    pc.add_argument("--out", default=None)
    pc.set_defaults(fn=cmd_check)

    pf = sub.add_parser("conflicts", help="mechanical conflict candidates")
    pf.add_argument("--index", required=True)
    pf.add_argument("--out", default=None)
    pf.set_defaults(fn=cmd_conflicts)

    pr = sub.add_parser("repair", help="recovery/index operations")
    pr.add_argument("--index", required=True)
    pr.add_argument("--recovered-dir", default=None,
                    help="directory with extracted text for unreadable files")
    pr.add_argument("--alias-decisions", default=None,
                    help="JSON {alias: doc_id} decisions to merge")
    pr.add_argument("--out", required=True)
    pr.add_argument("--log", default=None)
    pr.set_defaults(fn=cmd_repair)

    pz = sub.add_parser("finalize", help="assemble the deliverable set")
    pz.add_argument("--case", required=True)
    pz.add_argument("--index", required=True)
    pz.add_argument("--answers", default=None)
    pz.add_argument("--qa-log", default=None)
    pz.add_argument("--draft", default=None,
                    help="mechanical draft snapshot for change records")
    pz.add_argument("--out-dir", required=True)
    pz.add_argument("--min-overlap", type=float, default=0.5)
    pz.set_defaults(fn=cmd_finalize)

    pv = sub.add_parser("verify", help="independent gate over the output set")
    pv.add_argument("--case", required=True)
    pv.add_argument("--out-dir", required=True)
    pv.add_argument("--min-overlap", type=float, default=0.5)
    pv.set_defaults(fn=cmd_verify)

    args = p.parse_args()
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
