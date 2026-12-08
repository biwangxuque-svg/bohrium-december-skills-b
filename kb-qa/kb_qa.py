#!/usr/bin/env python3
"""kb_qa.py — knowledge-base QA support tool (stdlib only), v5.

v5 is a defect-fix iteration over v4 (same architecture and
delivery shell): operator-aware PDF parsing with block-scoped
ToUnicode CMaps and ASCII85/ASCIIHex stream decoding; CJK
substring concept matching, short-sentence retention and
heading-context scoring; segment-scoped polarity and
longest-first status matching; value ordering by concept
proximity with a unit-family guard and bare-number hygiene;
searchable-latest version fallback; qualifier-based conflict
clustering; 分别 aspect splitting; camelCase/squash contract
filling with a confidence pool. See self-test.md for the
confirmed defect list and regression evidence.

Subcommands:

  run-case  One-command main path: discover the corpus, questions and
            requested operations under the input directory, build the
            index (incl. PDF/DOCX/XLSX/PPTX/ODT/CSV/JSON/HTML text
            extraction with page/sheet/slide/table locators), apply
            supplied recovery/alias operations, plan each question
            into aspects with requested answer slots, exhaustively
            score sentences for slot-bearing evidence (value, relation,
            polarity, stage and version must fit — topical coverage
            alone never settles an aspect), draft direct answers whose
            every sentence maps to claims bound to verbatim evidence,
            adjudicate conflicts on textual warrant, generate grounded
            follow-up suggestions and a same-input baseline comparison,
            write a review checklist naming every MISSING item, then
            finalize and verify so a complete deliverable exists even
            if the agent stops after this step.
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
import csv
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
import xml.etree.ElementTree as ET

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
NUMBER_RE = re.compile(r"\d{1,3}(?:,\d{3})+(?:\.\d+)?%?|\d+(?:\.\d+)?%?")
DATE_RE = re.compile(r"\b\d{4}-\d{2}-\d{2}\b")
SUPERSEDES_RE = re.compile(r"supersedes?\s+(?:version\s+)?v?(\d+(?:\.\d+)?)", re.I)
SUPERSEDED_BY_RE = re.compile(r"superseded\s+by\s+(?:version\s+)?v?(\d+(?:\.\d+)?)", re.I)
CURRENT_RE = re.compile(r"\bcurrent\s+version\b|\b现行版|最新版", re.I)
FACT_RE = re.compile(
    r"(?P<num>\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)\s*"
    r"(?P<unit>degrees?\s+Celsius|°C|°F|samples?|participants?|subjects?|"
    r"patients?|cells?|replicates?|CNY|RMB|USD|%|percent|hours?|hrs?|"
    r"days?|minutes?|mins?|months?|weeks?|years?|seconds?|secs?|"
    r"mg/L|g/L|µL|uL|μL|microlitres?|microliters?|mL|L|kg|g|mg|km|mm|cm|m|"
    r"例|个|人|份|次|天|小时|分钟|个月|年|周|秒|毫克|克|毫升|升|微升|"
    r"转/分钟|米|厘米|毫米|公里|元|倍|degrees?|°|fold)(?![A-Za-z])"
    r"(?P<qual>\s+(?:per|each|每)\s+[A-Za-z一-鿿]+)?")
PVAL_RE = re.compile(r"\bp\s*=\s*(\d+(?:\.\d+)?)", re.I)
PLANNED_MARKERS = {"planned", "specifies", "specified", "specify",
                   "protocol", "design", "target", "计划", "规定", "拟"}
ACTUAL_MARKERS = {"performed", "processed", "collected", "actual",
                  "reported", "observed", "measured", "completed",
                  "实际", "已完成", "测得", "纳入", "入组", "招募"}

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
                   "not yet", "not available", "no p-values",
                   "暂无", "没有", "尚未", "未见", "未检出", "未报告",
                   "未提供", "未有", "尚无", "不存在", "缺失", "待定",
                   "待确认", "待测", "待公布")
# Negation that denies a stated value wherever it appears in the
# value clause, and weak markers that count only near the value or
# a matched concept (so "no contamination at 30 degrees" and
# "无菌条件下30°C" stay affirmed while "was not 30" / "未达到30"
# are negated).
_NEG_STRONG = ("not available", "unavailable", "no longer", "not yet",
               "did not reach", "not reached", "failed to",
               "暂无", "尚未", "没有", "未见", "未检出", "未发现",
               "未达到", "未完成", "未提供", "未报告", "未有", "尚无",
               "不存在", "不含", "无明显", "无显著", "无差异",
               "未超过", "未低于", "未高于", "不超过", "不低于",
               "不高于")
_NEG_WEAK_EN = ("not", "no", "never", "n't")
_NEG_WEAK_ZH = ("未", "无", "不")
_NEG_ZH_COMPOUND_NEXT = {
    "无": set("菌水毒害关论机色味臭线纸"),
    "未": set("来知"),
    "不": set("同断少止仅论但"),
}
COMPARATIVE_MARKERS = ("compare", "comparison", "compared", "difference",
                       "versus", " vs ", "对比", "比较", "相比", "差异")
HISTORY_MARKERS = ("history", "earlier", "previous", "changed", "change",
                   "originally", "历史", "变化", "之前", "原先", "修订")
ACTUAL_QUESTION_MARKERS = ("performed", "actual", "actually", "observed",
                           "measured", "processed", "completed", "实际",
                           "实测", "已完成", "执行")
PLANNED_QUESTION_MARKERS = ("planned", "specified", "specify", "protocol",
                            "current protocol", "require", "required",
                            "计划", "规定", "现行", "拟定")
COMPLETENESS_MARKERS = ("list", "all", "every", "each", "which documents",
                        "compare", "comparison", "history", "列出",
                        "全部", "所有", "哪些", "比较", "历史")
CORRECTION_MARKERS = ("corrected", "correction", "erratum", "supersedes",
                      "superseded", "replaces", "replaced", "revised",
                      "final version", "更正", "修正", "替代", "取代",
                      "以此为准", "最终版")
RELATION_CUES = {
    "is", "are", "was", "were", "specified", "specifies", "planned",
    "performed", "processed", "collected", "used", "using", "reported",
    "observed", "measured", "found", "showed", "shows", "confirmed",
    "required", "requires", "set", "at", "of", "为", "是", "规定",
    "实际", "采用", "使用", "测得", "报告", "显示", "确认", "达到",
}
STATUS_VALUES = {
    "approved": "approved", "rejected": "rejected", "pending": "pending",
    "completed": "completed", "complete": "completed",
    "incomplete": "incomplete", "in progress": "in_progress",
    "available": "available", "unavailable": "unavailable",
    "not available": "unavailable", "已批准": "approved",
    "已拒绝": "rejected", "待定": "pending", "已完成": "completed",
    "未完成": "incomplete", "进行中": "in_progress",
    "可用": "available", "不可用": "unavailable", "暂无": "unavailable",
}


def _status_value(text_low):
    """Longest-marker-first, boundary-aware status match.

    Plain substring order misread "not available"/"unavailable" as
    "available" and "incomplete" as "completed". ASCII markers must
    match on word boundaries; longer markers win."""
    for marker in sorted(STATUS_VALUES, key=len, reverse=True):
        if CJK_RE.search(marker):
            if marker in text_low:
                return marker, STATUS_VALUES[marker]
        elif re.search(r"\b" + re.escape(marker) + r"\b", text_low):
            return marker, STATUS_VALUES[marker]
    return None, None
SLOT_PATTERNS = [
    ("numeric_value", ("how many", "how much", "sample size", "count",
                       "number", "value", "temperature", "p-value",
                       "concentration", "dose", "rate", "percentage",
                       "duration", "多少", "数值", "样本量", "温度",
                       "浓度", "剂量", "比例", "时长")),
    ("date_time", ("when", "date", "time", "year", "何时", "日期", "时间",
                   "哪一年")),
    ("entity_name", ("which model", "which document", "which site",
                     "who", "author", "model", "name", "型号", "哪个",
                     "谁", "作者", "文档", "名称", "名字", "叫什么")),
    ("boolean_status", ("whether", "is there", "was there", "did", "does",
                        "status", "是否", "有没有", "能否", "状态")),
    ("method_procedure", ("how was", "how were", "method", "procedure",
                          "approach", "如何", "方法", "流程")),
    ("reason_explanation", ("why", "reason", "because", "为什么", "原因")),
    ("list_items", ("list", "which", "all", "列出", "哪些", "全部")),
    ("comparison", ("compare", "comparison", "difference", "higher",
                    "lower", "versus", " vs ", "比较", "差异", "相比")),
]


def stem_token(tok):
    """Light suffix stemmer for retrieval (not used by the checker)."""
    if len(tok) > 5 and tok.endswith("ing"):
        tok = tok[:-3]
    elif len(tok) > 4 and tok.endswith("ed"):
        tok = tok[:-2]
    elif len(tok) > 4 and tok.endswith(
            ("sses", "xes", "zes", "ches", "shes")):
        tok = tok[:-2]
    elif len(tok) > 3 and tok.endswith("s") and not tok.endswith("ss"):
        tok = tok[:-1]
    return tok


_CJK_STOP_BIGRAMS = {"多少", "什么", "如何", "是否", "请问", "哪些",
                     "哪个", "怎么", "为什么"}
_CJK_SYNONYM_TERMS = sorted(
    {w for w in SYNONYM_OF if CJK_RE.fullmatch(w) and len(w) >= 2},
    key=len, reverse=True)


_QUERY_CONCEPTS_CACHE = {}


def query_concepts(query):
    """Cached wrapper: concept extraction is pure and called often."""
    key = query or ""
    hit = _QUERY_CONCEPTS_CACHE.get(key)
    if hit is None:
        hit = _query_concepts_impl(key)
        _QUERY_CONCEPTS_CACHE[key] = hit
    return [dict(c) for c in hit]


def _query_concepts_impl(query):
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


def _form_matches(form, stoks, text_low):
    """Does one concept form occur in a sentence?

    Token intersection covers ASCII words and CJK unigrams/bigrams;
    CJK forms of length >= 2 (e.g. 统计显著, 样本量) never appear as
    tokens, so they match by substring instead."""
    if form in stoks:
        return True
    if len(form) >= 2 and CJK_RE.search(form) and form in text_low:
        return True
    return False


def _concept_matched(concept, stoks, text_low):
    return any(_form_matches(f, stoks, text_low)
               for f in concept["forms"])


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


_VERSION_SUFFIX_RE = re.compile(
    r"^(?P<base>.+?)[._\-\s]v(?P<ver>\d+(?:\.\d+)?)[._\-\s].*$", re.I)
_VERSION_ZH_RE = re.compile(r"^(?P<base>.+?)第(?P<ver>\d+(?:\.\d+)?)版$")
_VERSION_CJK_V_RE = re.compile(
    r"^(?P<base>.*[一-鿿])v(?P<ver>\d+(?:\.\d+)?)$", re.I)


def parse_version(stem):
    """Return (base_name, version_tuple or None, is_copy).

    Recognizes protocol_v2, protocol_v2_final (suffix after the
    version), 协议第2版 and 协议v2 (v glued to a CJK base)."""
    is_copy = False
    m = COPY_RE.match(stem)
    if m:
        stem = m.group("base")
        is_copy = True
    for rx in (VERSION_RE, _VERSION_SUFFIX_RE, _VERSION_ZH_RE,
               _VERSION_CJK_V_RE):
        m = rx.match(stem)
        if m:
            ver = tuple(int(x) for x in m.group("ver").split("."))
            return m.group("base"), ver, is_copy
    return stem, None, is_copy


def ver_tuple(s):
    return tuple(int(x) for x in str(s).lstrip("v").split("."))


def make_locator(doc_id, paragraph, heading="", page=None, sheet=None,
                 slide=None, table=None, row=None, line_start=None,
                 line_end=None, json_path=None):
    loc = {"doc_id": doc_id, "paragraph": paragraph, "heading": heading,
           "line_start": line_start, "line_end": line_end}
    if page is not None:
        loc["page"] = page
    if sheet is not None:
        loc["sheet"] = sheet
    if slide is not None:
        loc["slide"] = slide
    if table is not None:
        loc["table"] = table
    if row is not None:
        loc["row"] = row
    if json_path is not None:
        loc["json_path"] = json_path
    return loc


def chunk_text(doc_id, text, base_locator=None):
    """Split into paragraph chunks with heading context and offsets."""
    base_locator = base_locator or {}
    chunks = []
    heading = base_locator.get("heading", "")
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
        line_start = text.count("\n", 0, start) + 1
        line_end = text.count("\n", 0, start + len(block)) + 1
        locator = make_locator(
            doc_id, n, heading=heading,
            page=base_locator.get("page"), sheet=base_locator.get("sheet"),
            slide=base_locator.get("slide"), table=base_locator.get("table"),
            row=base_locator.get("row"), line_start=line_start,
            line_end=line_end, json_path=base_locator.get("json_path"))
        chunks.append({
            "chunk_id": f"{doc_id}#p{n:03d}",
            "doc_id": doc_id,
            "paragraph": n,
            "heading": heading,
            "page": base_locator.get("page"),
            "sheet": base_locator.get("sheet"),
            "slide": base_locator.get("slide"),
            "table": base_locator.get("table"),
            "row": base_locator.get("row"),
            "json_path": base_locator.get("json_path"),
            "locator": locator,
            "char_start": start,
            "char_end": start + len(block),
            "line_start": line_start,
            "line_end": line_end,
            "text": body,
        })
    return chunks


def chunks_from_segments(doc_id, segments):
    """Chunk extractor segments while preserving page/sheet locators."""
    chunks = []
    for seg in segments:
        text = (seg.get("text") or "").strip()
        if not text:
            continue
        seg_chunks = chunk_text(doc_id, text, base_locator=seg)
        for c in seg_chunks:
            c["chunk_id"] = f"{doc_id}#p{len(chunks) + 1:03d}"
            c["paragraph"] = len(chunks) + 1
            c["locator"]["paragraph"] = c["paragraph"]
            chunks.append(c)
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
        # Short CJK or value-bearing sentences ("产率提高了。",
        # "150例。") are real evidence; only drop short fragments
        # with neither CJK content nor a digit.
        if len(s) >= 8 or (len(s) >= 3 and (CJK_RE.search(s)
                                            or re.search(r"\d", s))):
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


def _pdf_decode_stream(raw):
    """Decode a PDF stream body: Flate, ASCII85+Flate, ASCIIHex+Flate."""
    try:
        return zlib.decompress(raw)
    except zlib.error:
        pass
    stripped = raw.strip()
    if stripped.startswith(b"<~") or stripped.endswith(b"~>"):
        try:
            import base64
            inner = base64.a85decode(stripped, adobe=True)
            try:
                return zlib.decompress(inner)
            except zlib.error:
                return inner
        except Exception:
            pass
    hexs = re.sub(rb"\s+", b"", stripped)
    if hexs and len(hexs) % 2 == 0 and \
            re.fullmatch(rb"[0-9A-Fa-f]+", hexs or b""):
        try:
            inner = bytes.fromhex(hexs.decode("ascii"))
            try:
                return zlib.decompress(inner)
            except zlib.error:
                return inner
        except (ValueError, UnicodeDecodeError):
            pass
    return raw


def _pdf_streams(data):
    """Yield (object_number, decompressed_stream_bytes)."""
    for m in re.finditer(rb"(\d+)\s+\d+\s+obj(.*?)endobj", data, re.S):
        obj_no = int(m.group(1))
        body = m.group(2)
        sm = re.search(rb"stream\r?\n(.*?)endstream", body, re.S)
        if not sm:
            continue
        raw = sm.group(1).rstrip(b"\r\n")
        yield obj_no, _pdf_decode_stream(raw)
    if b"obj" not in data:
        for i, m in enumerate(
                re.finditer(rb"stream\r?\n(.*?)endstream", data, re.S), 1):
            raw = m.group(1).rstrip(b"\r\n")
            yield i, _pdf_decode_stream(raw)


def _cmap_dst(hexs):
    """Decode a ToUnicode destination hex string to text."""
    if len(hexs) % 2:
        hexs += "0"
    raw = bytes.fromhex(hexs)
    if len(raw) % 2 == 0 and len(raw) >= 2:
        return raw.decode("utf-16-be", errors="replace")
    return raw.decode("latin-1", errors="replace")


def _parse_pdf_cmaps(data):
    """Parse ToUnicode bfchar/bfrange maps: {code_bytes: unicode_str}.

    Block-scoped: bfchar pairs are read only inside beginbfchar
    blocks and bfrange entries only inside beginbfrange blocks, so a
    range line's <lo> <hi> pair is never misread as a bfchar entry.
    Both bfrange forms are supported (sequential destination and
    explicit destination array).
    """
    cmap = {}
    for _obj, content in _pdf_streams(data):
        if b"beginbfchar" not in content and b"beginbfrange" not in content:
            continue
        text = content.decode("latin-1", errors="replace")
        for block in re.findall(r"beginbfchar(.*?)endbfchar", text, re.S):
            for src, dst in re.findall(
                    r"<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>", block):
                try:
                    cmap[bytes.fromhex(src)] = _cmap_dst(dst)
                except (ValueError, UnicodeDecodeError):
                    continue
        for block in re.findall(r"beginbfrange(.*?)endbfrange", text, re.S):
            for lo, hi, rest in re.findall(
                    r"<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>\s*"
                    r"(\[[^\]]*\]|<[0-9A-Fa-f]+>)", block):
                try:
                    lo_i, hi_i = int(lo, 16), int(hi, 16)
                    width = max(1, len(lo) // 2)
                    if rest.startswith("["):
                        dsts = re.findall(r"<([0-9A-Fa-f]+)>", rest)
                        for off, dst in enumerate(dsts):
                            code = lo_i + off
                            if code > hi_i:
                                break
                            cmap[code.to_bytes(width, "big")] = \
                                _cmap_dst(dst)
                    else:
                        dst_i = int(rest.strip("<>"), 16)
                        for code in range(lo_i, min(hi_i, lo_i + 4096) + 1):
                            cmap[code.to_bytes(width, "big")] = chr(
                                dst_i + (code - lo_i))
                except (ValueError, OverflowError, UnicodeDecodeError):
                    continue
    return cmap


def _decode_pdf_bytes(raw_bytes, cmap):
    if raw_bytes[:2] == b"\xfe\xff":
        return raw_bytes[2:].decode("utf-16-be", errors="replace")
    if cmap:
        out, i = [], 0
        widths = sorted({len(k) for k in cmap}, reverse=True)
        while i < len(raw_bytes):
            hit = None
            for w in widths:
                part = raw_bytes[i:i + w]
                if part in cmap:
                    hit = cmap[part]
                    i += w
                    break
            if hit is None:
                out.append(chr(raw_bytes[i]))
                i += 1
            else:
                out.append(hit)
        return "".join(out)
    return raw_bytes.decode("latin-1", errors="replace")


def _pdf_page_order(data):
    """Return content-stream object numbers in page order when parseable."""
    objects = {}
    for m in re.finditer(rb"(\d+)\s+\d+\s+obj(.*?)endobj", data, re.S):
        objects[int(m.group(1))] = m.group(2)
    pages = []
    for _no, body in sorted(objects.items()):
        if b"/Type" in body and b"/Page" in body and b"/Pages" not in body:
            refs = [int(x) for x in re.findall(rb"/Contents\s+(\d+)\s+\d+\s+R",
                                               body)]
            arr = re.search(rb"/Contents\s*\[([^\]]+)\]", body)
            if arr:
                refs += [int(x) for x in re.findall(rb"(\d+)\s+\d+\s+R",
                                                    arr.group(1))]
            if refs:
                pages.append(refs)
    return pages


def _pdf_read_literal(content, i):
    """Read a literal string starting at content[i] == '('.

    Returns (raw_body_bytes, next_index)."""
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
    return bytes(buf), j + 1


def _pdf_read_hex(content, i):
    """Read a hex string starting at content[i] == '<'.

    Returns (decoded_text, next_index). Odd nibble counts are padded
    with a trailing 0 per the PDF specification."""
    j = content.find(b">", i)
    if j == -1:
        return "", len(content)
    hexs = re.sub(rb"\s+", b"", content[i + 1:j])
    if len(hexs) % 2:
        hexs += b"0"
    try:
        raw = bytes.fromhex(hexs.decode("ascii")) if hexs else b""
    except (ValueError, UnicodeDecodeError):
        return "", j + 1
    return raw, j + 1


def _extract_pdf_content_text(content, cmap):
    """Operator-aware text extraction from a PDF content stream.

    Strings are collected as operands and emitted only by the text
    showing operators (Tj, TJ, ', \"), so strings in non-text
    contexts never leak in and early elements of long TJ arrays are
    never dropped. TJ kerning adjustments <= -120 (a word-space
    sized gap) become spaces; smaller adjustments join directly so
    split words stay whole. Td/TD/T* and ' / \" emit line breaks.
    """
    pieces = []
    stack = []  # operands: ("str", text) | ("num", float) | ("arr", list)
    i = 0
    n = len(content)

    def emit(text):
        if text:
            pieces.append(text)

    def show_array(arr):
        out = []
        for kind, val in arr:
            if kind == "str":
                out.append(val)
            elif kind == "num" and val <= -120:
                out.append(" ")
        emit("".join(out))

    while i < n:
        c = content[i:i + 1]
        if c == b"(":
            raw, i = _pdf_read_literal(content, i)
            stack.append(("str", _pdf_literal(raw)))
        elif c == b"<" and content[i:i + 2] != b"<<":
            raw, i = _pdf_read_hex(content, i)
            stack.append(("str", _decode_pdf_bytes(raw, cmap)
                          if isinstance(raw, bytes) else ""))
        elif c == b"[":
            arr = []
            i += 1
            while i < n and content[i:i + 1] != b"]":
                cc = content[i:i + 1]
                if cc == b"(":
                    raw, i = _pdf_read_literal(content, i)
                    arr.append(("str", _pdf_literal(raw)))
                elif cc == b"<" and content[i:i + 2] != b"<<":
                    raw, i = _pdf_read_hex(content, i)
                    arr.append(("str", _decode_pdf_bytes(raw, cmap)
                                if isinstance(raw, bytes) else ""))
                else:
                    m = re.match(rb"[+-]?\d+(?:\.\d+)?", content[i:])
                    if m:
                        arr.append(("num", float(m.group(0))))
                        i += len(m.group(0))
                    else:
                        i += 1
            i += 1  # skip ']'
            stack.append(("arr", arr))
        elif c == b"]":
            i += 1
        elif c in (b" ", b"\t", b"\r", b"\n", b"\x00", b"\x0c"):
            i += 1
        elif c == b"%":
            j = content.find(b"\n", i)
            i = n if j == -1 else j + 1
        else:
            m = re.match(rb"[+-]?\d+(?:\.\d+)?", content[i:])
            if m and (i == 0 or content[i - 1:i] in
                      (b" ", b"\t", b"\r", b"\n", b"[", b"]")):
                stack.append(("num", float(m.group(0))))
                i += len(m.group(0))
                continue
            m = re.match(rb"[A-Za-z'\"*]{1,3}", content[i:])
            if not m:
                i += 1
                continue
            op = m.group(0).decode("latin-1")
            i += len(m.group(0))
            if op == "Tj":
                strs = [v for k, v in stack if k == "str"]
                if strs:
                    emit(strs[-1])
            elif op == "TJ":
                arrs = [v for k, v in stack if k == "arr"]
                if arrs:
                    show_array(arrs[-1])
            elif op in ("'", '"'):
                emit("\n")
                strs = [v for k, v in stack if k == "str"]
                if strs:
                    emit(strs[-1])
            elif op in ("Td", "TD", "T*"):
                emit("\n")
            stack = []
    text = ""
    for p in pieces:
        if p == "\n":
            text += "\n"
        else:
            if text and not text.endswith(("\n", " ")):
                text += " "
            text += p
    text = re.sub(r"[ \t]+", " ", text)
    return re.sub(r"\n\s*\n+", "\n\n", text).strip()


def extract_pdf_segments(data):
    """Extract PDF text as page segments (ToUnicode-aware)."""
    cmap = _parse_pdf_cmaps(data)
    streams = dict(_pdf_streams(data))
    page_refs = _pdf_page_order(data)
    segments = []
    if page_refs:
        for page_no, refs in enumerate(page_refs, 1):
            texts = [_extract_pdf_content_text(streams[r], cmap)
                     for r in refs if r in streams]
            text = "\n\n".join(t for t in texts if t).strip()
            if text:
                segments.append({"text": text, "page": page_no,
                                 "heading": f"page {page_no}"})
    if not segments:
        page_no = 0
        for _obj, content in sorted(streams.items()):
            if b"Tj" not in content and b"TJ" not in content \
                    and b"'" not in content:
                continue
            text = _extract_pdf_content_text(content, cmap)
            if text:
                page_no += 1
                segments.append({"text": text, "page": page_no,
                                 "heading": f"page {page_no}"})
    return segments


def extract_pdf_text(data):
    """Extract text from PDF content streams (FlateDecode + Tj/TJ ops).

    Returns (text, detail). Image-only PDFs yield empty text and are
    recorded as coverage gaps by the caller.
    """
    segments = extract_pdf_segments(data)
    text = "\n\n".join(s["text"] for s in segments).strip()
    if len(text) < 20:
        return "", "no extractable text (image-only or unsupported encoding)"
    return text, "pdf content-stream text extraction (FlateDecode/Tj/TJ/ToUnicode)"


def _xml_local(tag):
    return tag.rsplit("}", 1)[-1]


def _xml_text(elem):
    parts = []
    for node in elem.iter():
        if _xml_local(node.tag) in ("t", "instrText") and node.text:
            parts.append(node.text)
        elif _xml_local(node.tag) == "tab":
            parts.append(" ")
        elif _xml_local(node.tag) in ("br", "cr"):
            parts.append("\n")
    return re.sub(r"[ \t]+", " ", "".join(parts)).strip()


def extract_docx_segments(data):
    """Extract DOCX paragraphs/tables/notes with locators."""
    try:
        zf = zipfile.ZipFile(io.BytesIO(data))
        names = set(zf.namelist())
        root = ET.fromstring(zf.read("word/document.xml"))
    except (zipfile.BadZipFile, KeyError, OSError, ET.ParseError) as e:
        return [], f"docx unreadable: {e}"
    segments = []
    table_no = 0
    for elem in root.iter():
        name = _xml_local(elem.tag)
        if name == "tbl":
            table_no += 1
            rows = [r for r in elem.iter() if _xml_local(r.tag) == "tr"]
            for row_no, row in enumerate(rows, 1):
                cells = [_xml_text(c) for c in row
                         if _xml_local(c.tag) == "tc"]
                text = " | ".join(c for c in cells if c)
                if text:
                    segments.append({"text": text, "table": table_no,
                                     "row": row_no,
                                     "heading": f"table {table_no} row {row_no}"})
        elif name == "p":
            # Paragraphs inside tables are captured as rows above.
            text = _xml_text(elem)
            if text:
                segments.append({"text": text})
    # The iter() walk double-counts table paragraphs; rebuild cleanly:
    segments = []
    table_no = 0
    body = next((e for e in root.iter() if _xml_local(e.tag) == "body"), root)
    for child in body:
        name = _xml_local(child.tag)
        if name == "p":
            text = _xml_text(child)
            if text:
                segments.append({"text": text})
        elif name == "tbl":
            table_no += 1
            for row_no, row in enumerate(
                    [r for r in child if _xml_local(r.tag) == "tr"], 1):
                cells = [_xml_text(c) for c in row
                         if _xml_local(c.tag) == "tc"]
                text = " | ".join(c for c in cells if c)
                if text:
                    segments.append({"text": text, "table": table_no,
                                     "row": row_no,
                                     "heading": f"table {table_no} row {row_no}"})
    for part, label in (("word/footnotes.xml", "footnotes"),
                        ("word/endnotes.xml", "endnotes")):
        if part in names:
            try:
                nroot = ET.fromstring(zf.read(part))
                for p in nroot.iter():
                    if _xml_local(p.tag) == "p":
                        text = _xml_text(p)
                        if text:
                            segments.append({"text": text, "heading": label})
            except ET.ParseError:
                pass
    for part in sorted(n for n in names
                       if re.match(r"word/(header|footer)\d*\.xml", n)):
        try:
            hroot = ET.fromstring(zf.read(part))
            for p in hroot.iter():
                if _xml_local(p.tag) == "p":
                    text = _xml_text(p)
                    if text:
                        segments.append({"text": text, "heading": part})
        except ET.ParseError:
            pass
    if not segments:
        return [], "docx contains no paragraph/table text"
    return segments, "docx XML paragraph/table/notes extraction"


def extract_docx_text(data):
    """Extract paragraph text from a DOCX (zip + document.xml)."""
    segments, detail = extract_docx_segments(data)
    text = "\n\n".join(s["text"] for s in segments).strip()
    if len(text) < 10:
        return "", detail
    return text, detail


def extract_xlsx_segments(data):
    try:
        zf = zipfile.ZipFile(io.BytesIO(data))
        names = set(zf.namelist())
        shared = []
        if "xl/sharedStrings.xml" in names:
            sroot = ET.fromstring(zf.read("xl/sharedStrings.xml"))
            for si in sroot:
                shared.append(_xml_text(si))
        sheet_names = {}
        if "xl/workbook.xml" in names:
            wroot = ET.fromstring(zf.read("xl/workbook.xml"))
            for i, sh in enumerate(
                    [e for e in wroot.iter() if _xml_local(e.tag) == "sheet"],
                    1):
                sheet_names[i] = sh.get("name") or f"sheet{i}"
    except (zipfile.BadZipFile, KeyError, OSError, ET.ParseError) as e:
        return [], f"xlsx unreadable: {e}"
    segments = []
    sheet_files = sorted(n for n in names
                         if re.match(r"xl/worksheets/sheet\d+\.xml", n))
    for idx, part in enumerate(sheet_files, 1):
        sheet = sheet_names.get(idx, f"sheet{idx}")
        try:
            root = ET.fromstring(zf.read(part))
        except ET.ParseError:
            continue
        sheet_rows = []
        for row in root.iter():
            if _xml_local(row.tag) != "row":
                continue
            row_no = int(row.get("r") or 0) or None
            cells = []
            for c in row:
                if _xml_local(c.tag) != "c":
                    continue
                ctype = c.get("t")
                vals = [e.text for e in c.iter()
                        if _xml_local(e.tag) in ("v", "t") and e.text]
                if not vals:
                    continue
                val = vals[0]
                if ctype == "s":
                    try:
                        val = shared[int(val)]
                    except (ValueError, IndexError):
                        pass
                cells.append(val)
            if any(str(v).strip() for v in cells):
                sheet_rows.append((row_no, cells))
        # Header labelling (as for CSV): a bare data row ("150 | 30")
        # carries no concept words, so render it as header=value
        # pairs the sentence scorer can settle.
        header = None
        if sheet_rows:
            first = sheet_rows[0][1]
            if len(first) >= 2 and any(
                    not re.fullmatch(r"[+-]?\d+(?:\.\d+)?%?",
                                     str(v).strip()) for v in first):
                header = first
        for idx, (row_no, cells) in enumerate(sheet_rows):
            if header and idx > 0 and len(cells) >= 2:
                text = " | ".join(
                    f"{header[j]}={cells[j]}" if j < len(header)
                    else str(cells[j]) for j in range(len(cells)))
            else:
                text = " | ".join(cells)
            if text.strip():
                segments.append({"text": text, "sheet": sheet,
                                 "row": row_no,
                                 "heading": f"{sheet} row {row_no}"})
    if not segments:
        return [], "xlsx contains no cell text"
    return segments, "xlsx sheet/cell extraction"


def extract_pptx_segments(data):
    try:
        zf = zipfile.ZipFile(io.BytesIO(data))
        names = sorted(n for n in zf.namelist()
                       if re.match(r"ppt/slides/slide\d+\.xml", n))
    except (zipfile.BadZipFile, OSError) as e:
        return [], f"pptx unreadable: {e}"
    segments = []
    for idx, part in enumerate(names, 1):
        try:
            root = ET.fromstring(zf.read(part))
        except ET.ParseError:
            continue
        paras = [_xml_text(p) for p in root.iter()
                 if _xml_local(p.tag) == "p"]
        text = "\n".join(p for p in paras if p)
        if text:
            segments.append({"text": text, "slide": idx,
                             "heading": f"slide {idx}"})
    if not segments:
        return [], "pptx contains no slide text"
    return segments, "pptx slide text extraction"


def extract_odt_segments(data):
    try:
        zf = zipfile.ZipFile(io.BytesIO(data))
        root = ET.fromstring(zf.read("content.xml"))
    except (zipfile.BadZipFile, KeyError, OSError, ET.ParseError) as e:
        return [], f"odt unreadable: {e}"
    segments = []
    for elem in root.iter():
        if _xml_local(elem.tag) in ("p", "h"):
            text = _xml_text(elem)
            if text:
                segments.append({"text": text})
    if not segments:
        return [], "odt contains no paragraph text"
    return segments, "odt content.xml paragraph extraction"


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
        try:
            rows = list(csv.reader(io.StringIO(text), delimiter=sep))
        except csv.Error:
            return None
        rows = [r for r in rows if any(c.strip() for c in r)]
        if len(rows) < 2:
            return None
        header = rows[0]
        chunks = []
        for i in range(1, len(rows), 5):
            group = rows[i:i + 5]
            body_lines = [" | ".join(header)]
            for r in group:
                body_lines.append(" | ".join(
                    f"{header[j]}={r[j]}" if j < len(header) else r[j]
                    for j in range(len(r))))
            body = "\n".join(body_lines)
            n = len(chunks) + 1
            locator = make_locator(doc_id, n, heading=f"rows {i + 1}-{i + len(group)}",
                                   row=i + 1, line_start=i + 1,
                                   line_end=i + len(group))
            chunks.append({
                "chunk_id": f"{doc_id}#p{n:03d}", "doc_id": doc_id,
                "paragraph": n, "heading": locator["heading"],
                "row": i + 1, "locator": locator,
                "char_start": 0, "char_end": len(body),
                "line_start": i + 1, "line_end": i + len(group),
                "text": body})
        return chunks
    if ext == ".json":
        try:
            obj = json.loads(text)
        except json.JSONDecodeError:
            return None
        records = []

        def walk(node, path):
            if len(records) >= 500:
                return
            if isinstance(node, dict):
                scalar = {k: v for k, v in node.items()
                          if not isinstance(v, (dict, list))}
                if scalar:
                    records.append((path or "$", scalar))
                for k, v in node.items():
                    if isinstance(v, (dict, list)):
                        walk(v, f"{path}.{k}" if path else k)
            elif isinstance(node, list):
                for i, v in enumerate(node):
                    walk(v, f"{path}[{i}]")
            else:
                records.append((path or "$", {"value": node}))

        walk(obj, "")
        chunks = []
        for n, (path, entry) in enumerate(records, 1):
            body = json.dumps(entry, ensure_ascii=False, indent=1)[:4000]
            locator = make_locator(doc_id, n, heading=path, json_path=path,
                                   line_start=1,
                                   line_end=body.count("\n") + 1)
            chunks.append({
                "chunk_id": f"{doc_id}#p{n:03d}", "doc_id": doc_id,
                "paragraph": n, "heading": path, "json_path": path,
                "locator": locator,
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
        listed = None
        for key in ("result_fields", "fields", "required_fields",
                    "output_fields"):
            if isinstance(contract.get(key), list):
                listed = contract[key]
                break
        if listed is not None:
            for item in listed:
                if isinstance(item, str):
                    fields.append(item)
                elif isinstance(item, dict):
                    name = item.get("name") or item.get("field") \
                        or item.get("key")
                    if name:
                        fields.append(name)
        else:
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

def _normalize_manifest(manifest):
    """Accept manifest documents as dict, list, or top-level list."""
    if isinstance(manifest, list):
        docs = {}
        for item in manifest:
            if isinstance(item, dict):
                key = item.get("path") or item.get("file") \
                    or item.get("filename") or item.get("doc_id")
                if key:
                    docs[str(key)] = item
        return {"documents": docs}
    if not isinstance(manifest, dict):
        return {"documents": {}}
    docs = manifest.get("documents", {})
    if isinstance(docs, list):
        out = {}
        for item in docs:
            if isinstance(item, dict):
                key = item.get("path") or item.get("file") \
                    or item.get("filename") or item.get("doc_id")
                if key:
                    out[str(key)] = item
        manifest = dict(manifest)
        manifest["documents"] = out
    return manifest


def build_index(corpus, manifest):
    manifest = _normalize_manifest(manifest)
    man_docs = manifest.get("documents", {})
    relpaths = []
    for root, dirs, files in os.walk(corpus):
        dirs.sort()
        for fn in sorted(files):
            relpaths.append(os.path.relpath(os.path.join(root, fn), corpus))
    relpaths.sort()

    docs, chunks, log = [], [], []
    used_doc_ids = {}
    for rel in relpaths:
        path = os.path.join(corpus, rel)
        stem, ext = os.path.splitext(os.path.basename(rel))
        ext = ext.lower()
        doc_id = re.sub(r"[^A-Za-z0-9_.-]+", "_", rel)
        meta = man_docs.get(rel) or man_docs.get(
            os.path.basename(rel), {})
        if meta.get("doc_id"):
            doc_id = str(meta["doc_id"])
        if doc_id in used_doc_ids and used_doc_ids[doc_id] != rel:
            suffix = hashlib.sha256(rel.encode("utf-8")).hexdigest()[:6]
            doc_id = f"{doc_id}-{suffix}"
            log.append({"path": rel, "event": "doc_id_collision",
                        "detail": f"sanitized doc_id collided; assigned {doc_id}"})
        used_doc_ids[doc_id] = rel
        aliases = meta.get("aliases", [])
        if isinstance(aliases, str):
            aliases = [a.strip() for a in re.split(r"[;,]", aliases)
                       if a.strip()]
        meta = dict(meta)
        meta["aliases"] = aliases
        if not meta.get("version_note") and meta.get("note"):
            meta["version_note"] = meta["note"]
        if not meta.get("provenance") and meta.get("source"):
            meta["provenance"] = meta["source"]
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
        text, extraction, segments = "", "", None
        if ext == ".pdf":
            segments = extract_pdf_segments(data)
            text = "\n\n".join(s["text"] for s in segments).strip()
            extraction = ("pdf content-stream text extraction "
                          "(FlateDecode/Tj/TJ/ToUnicode)") if text else \
                "no extractable text (image-only or unsupported encoding)"
        elif ext == ".docx":
            segments, extraction = extract_docx_segments(data)
            text = "\n\n".join(s["text"] for s in segments).strip()
        elif ext == ".xlsx":
            segments, extraction = extract_xlsx_segments(data)
            text = "\n\n".join(s["text"] for s in segments).strip()
        elif ext == ".pptx":
            segments, extraction = extract_pptx_segments(data)
            text = "\n\n".join(s["text"] for s in segments).strip()
        elif ext == ".odt":
            segments, extraction = extract_odt_segments(data)
            text = "\n\n".join(s["text"] for s in segments).strip()
        elif ext in TEXT_EXTS:
            decoded = False
            for enc in ("utf-8-sig", "utf-8", "gb18030"):
                try:
                    text = data.decode(enc)
                    decoded = True
                    if enc != "utf-8":
                        rec["status_detail"] = f"decoded as {enc}"
                    break
                except UnicodeDecodeError:
                    continue
            if not decoded:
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
            if segments:
                doc_chunks = chunks_from_segments(doc_id, segments)
            else:
                doc_chunks = structured_chunks(doc_id, ext, text) \
                    or chunk_text(doc_id, text)
            rec["chunk_count"] = len(doc_chunks)
            rec["_norm_hash"] = normalized_text_hash(text)
            rec["_text"] = text
            chunks.extend(doc_chunks)
        elif ext in TEXT_EXTS or ext in (".pdf", ".docx", ".xlsx",
                                         ".pptx", ".odt"):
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
    # Near duplicates (same normalized text, different bytes) are
    # also one source, not two: mark them so fact independence and
    # retrieval treat the group as a single document. The canonical
    # copy prefers an indexed, highest-version member.
    by_id = {d["doc_id"]: d for d in docs}
    for g in near_dups:
        def _canon_key(did):
            d = by_id[did]
            ver = d.get("_version_tuple") or (0,)
            return (0 if d["status"].startswith("indexed") else 1,
                    tuple(-x for x in ver), did)
        canonical = sorted(g, key=_canon_key)[0]
        for did in g:
            if did != canonical and did not in dup_of:
                dup_of[did] = canonical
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
            # Searchable-latest: the newest chain member that can
            # actually be read. When the true latest is a scan stub,
            # retrieval falls back to the newest readable version
            # instead of reporting a false not_in_kb; the unreadable
            # latest is still named as a coverage limitation.
            searchable = [d for d in members
                          if d["status"].startswith("indexed")]
            sl_id = searchable[-1]["doc_id"] if searchable else None
            for d in members:
                d["is_searchable_latest"] = d["doc_id"] == sl_id
            version_chains.append({
                "base_name": base,
                "versions": [{"doc_id": d["doc_id"], "version": d["version"]}
                             for d in members],
                "latest": latest,
                "searchable_latest": sl_id,
            })
    for d in docs:
        d.setdefault("is_latest_version", None)
        d.setdefault("is_searchable_latest", True)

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
        "format": "kb-qa-index/4",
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
        elif version == "latest" and d.get(
                "is_searchable_latest", d.get("is_latest_version")) is False:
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
    return {n.rstrip("%").replace(",", "")
            for n in NUMBER_RE.findall(text or "")}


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
    # Sentence boundaries include CJK terminators so a snippet never
    # bleeds across 。 into the next sentence's values.
    lo = 0
    for sep in (". ", "\n", "。", "！", "？", "；"):
        lo = max(lo, text.rfind(sep, 0, start) + len(sep))
    hi = len(text)
    for sep in (". ", "\n", "。", "！", "？", "；"):
        i = text.find(sep, end)
        if i != -1:
            hi = min(hi, i + len(sep))
    return text[lo:hi].strip()[:300]


def stem(tok):
    return tok[:6] if len(tok) > 6 else tok


def _concept_signature(text):
    """Concept-normalized signature for fact clustering."""
    sig = set()
    for c in query_concepts(text):
        group = SYNONYM_OF.get(c["term"]) or SYNONYM_OF.get(
            stem_token(c["term"]))
        if group:
            sig.add("concept:" + "|".join(sorted(group)[:3]))
        else:
            sig.add("term:" + stem(c["term"]))
    for t in tokenize(text):
        if not t[0].isdigit():
            sig.add("stem:" + stem(t))
    return sig


def _fact_base(c, snippet):
    return {"doc_id": c["doc_id"], "chunk_id": c["chunk_id"],
            "paragraph": c["paragraph"], "snippet": snippet,
            "locator": c.get("locator") or make_locator(
                c["doc_id"], c["paragraph"], heading=c.get("heading", ""),
                page=c.get("page"), sheet=c.get("sheet"),
                slide=c.get("slide"), table=c.get("table"),
                row=c.get("row"), line_start=c.get("line_start"),
                line_end=c.get("line_end"), json_path=c.get("json_path")),
            "stage": fact_stage(snippet),
            "correction_marker": any(m in snippet.lower()
                                     for m in CORRECTION_MARKERS),
            "_sig": _concept_signature(snippet)}


def extract_facts(index):
    docs = {d["doc_id"]: d for d in index["documents"]}
    facts = []
    for c in index["chunks"]:
        if docs.get(c["doc_id"], {}).get("duplicate_of"):
            continue  # a duplicate copy is not an independent source
        text = c["text"]
        for m in FACT_RE.finditer(text):
            unit = (m.group("unit") or "").strip().lower()
            if not unit or _is_calendar_year(m.group("num"), unit):
                continue
            snippet = sentence_around(text, m.start(), m.end())
            qual = re.sub(r"\s+", " ", (m.group("qual") or "").strip().lower())
            fact = _fact_base(c, snippet)
            fact.update({
                "fact_type": "numeric",
                "quantity_key": re.sub(r"\s+", " ", unit)
                + (f" {qual}" if qual else ""),
                "value": m.group("num").replace(",", ""),
            })
            facts.append(fact)
        for m in PVAL_RE.finditer(text):
            snippet = sentence_around(text, m.start(), m.end())
            fact = _fact_base(c, snippet)
            fact.update({"fact_type": "numeric", "quantity_key": "p-value",
                         "value": m.group(1)})
            facts.append(fact)
        for m in DATE_RE.finditer(text):
            snippet = sentence_around(text, m.start(), m.end())
            low = snippet.lower()
            attr = next((a for a in ("approved", "submitted", "collected",
                                     "published", "revised", "批准",
                                     "提交", "采集", "发表", "修订")
                         if a in low), "date")
            fact = _fact_base(c, snippet)
            fact.update({"fact_type": "date",
                         "quantity_key": f"date:{attr}",
                         "value": m.group(0)})
            facts.append(fact)
        for sent in split_sentences(text):
            low = sent.lower()
            marker, value = _status_value(low)
            if value is not None:
                fact = _fact_base(c, sent)
                # Subject = concepts before the status value, so
                # "assay status is completed" and "assay status
                # is pending review" share one quantity key.
                pre = low.split(marker)[0]
                subject = sorted(
                    cpt["term"] for cpt in query_concepts(pre)
                    if cpt["term"] not in STATUS_VALUES)
                fact.update({
                    "fact_type": "status",
                    "quantity_key": "status:" + ",".join(subject[:4]),
                    "value": value})
                facts.append(fact)
            mm = re.search(
                r"(?:model|method|procedure|型号|方法|采用)\s*(?:is|was|:|为)?\s*"
                r"([A-Za-z][A-Za-z0-9._-]{1,30}|[一-鿿]{2,12})",
                sent, re.I)
            if mm:
                fact = _fact_base(c, sent)
                subject = sorted(
                    s for s in fact["_sig"]
                    if s.startswith("concept:") or s.startswith("term:"))
                fact.update({
                    "fact_type": "categorical",
                    "quantity_key": "method/model:" + ",".join(subject[:4]),
                    "value": mm.group(1)})
                facts.append(fact)
    return facts


def _concept_keys(text):
    keys = set()
    for c in query_concepts(text):
        group = SYNONYM_OF.get(c["term"]) or SYNONYM_OF.get(
            stem_token(c["term"]))
        if group:
            keys.add("concept:" + "|".join(sorted(group)[:3]))
        else:
            keys.add("term:" + stem(c["term"]))
    return keys


_STAGE_KEYS = None


def _fact_qualifier(fact):
    """Quantity qualifier: concepts near the value, minus unit/stage.

    "storage temperature 4" and "incubation temperature 30" share a
    unit but are different quantities; the qualifier (storage vs
    incubation) keeps them in separate conflict clusters, while
    planned-vs-actual sample sizes (qualifier empty on both sides)
    still cluster as a stage contrast."""
    global _STAGE_KEYS
    if _STAGE_KEYS is None:
        _STAGE_KEYS = _concept_keys(
            "planned specified protocol design target 计划 规定 拟 "
            "actual performed processed collected reported observed "
            "measured completed 实际 测得 已完成")
    snippet = fact.get("snippet", "")
    value = str(fact.get("value", ""))
    pos = snippet.find(value)
    if pos == -1 and value.replace(",", "") != value:
        pos = snippet.find(value.replace(",", ""))
    low = snippet.lower()
    # Qualifier concepts: concept occurrences just before the value
    # (the quantity phrase), excluding the sentence subject — a
    # leading concept followed by a copula ("Samples are stored
    # at 4") names the entity, not the quantity modifier.
    occurrences = []  # (start, end, key)
    seen_occ = set()

    def _add_occ(form, key):
        p = low.find(form)
        while p != -1:
            occ = (p, p + len(form), key)
            if occ not in seen_occ:
                seen_occ.add(occ)
                occurrences.append(occ)
            p = low.find(form, p + 1)

    for c in query_concepts(snippet):
        group = SYNONYM_OF.get(c["term"]) or SYNONYM_OF.get(
            stem_token(c["term"]))
        key = ("concept:" + "|".join(sorted(group)[:3])) if group \
            else "term:" + stem(c["term"])
        for form in c["forms"]:
            _add_occ(form, key)
    # All synonym forms, not only segmented concepts: 孵育温度
    # segments as one temperature term and would hide 孵育.
    for form, group in SYNONYM_OF.items():
        _add_occ(form, "concept:" + "|".join(sorted(group)[:3]))
    if pos == -1:
        keys = {k for _s, _e, k in occurrences}
    else:
        near = {}
        for s, _e, k in occurrences:
            if pos - 32 <= s < pos:
                near[k] = max(near.get(k, -1), s)
        keys = {k for k, _s in sorted(
            near.items(), key=lambda kv: -kv[1])[:4]}
        if occurrences and len(keys) > 1:
            first_start = min(o[0] for o in occurrences)
            first_end, first_key = max(
                (o[1], o[2]) for o in occurrences if o[0] == first_start)
            tail = low[first_end:first_end + 8].lstrip()
            if first_key in keys and (
                    re.match(r"(is|are|was|were)\b", tail)
                    or tail[:1] in ("为", "是")):
                keys.discard(first_key)
    # Unit concepts: the quantity's own concept group (temperature
    # for °C facts, sample for 例 facts) must not count as a
    # qualifier, or every temperature fact would share it.
    qk = fact.get("quantity_key", "")
    expansion = ""
    if re.search(r"°[cf]|celsius|degree|摄氏", qk):
        expansion = "temperature celsius degrees 温度 摄氏度"
    elif re.search(r"sample|participant|subject|patient|cell|"
                   r"replicate|例|个|人|份", qk):
        expansion = "sample specimen 样本 样本量 例数"
    elif re.search(r"mg/l|g/l|浓度", qk):
        expansion = "concentration 浓度"
    elif re.search(r"hour|hrs|min|day|month|week|year|second|"
                   r"小时|分钟|天|个月|周|秒|年", qk):
        expansion = "duration time 时长 时间"
    unit_keys = _concept_keys(qk + " " + expansion)
    keys = keys - unit_keys - _STAGE_KEYS
    return {k for k in keys
            if not k.split(":", 1)[1].replace(".", "").isdigit()}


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

        quals = [_fact_qualifier(f) for f in facts]
        # Concepts shared by every fact in the group (e.g. the
        # subject "samples") cannot discriminate quantities.
        if quals:
            common = set.intersection(*quals)
            quals = [q - common for q in quals]
        for i in range(len(facts)):
            for j in range(i + 1, len(facts)):
                qi, qj = quals[i], quals[j]
                if qi & qj or (not qi and not qj):
                    parent[find(i)] = find(j)
                elif not qi or not qj:
                    shared = facts[i]["_sig"] & facts[j]["_sig"]
                    concept_shared = [s for s in shared
                                      if s.startswith("concept:")]
                    if concept_shared or len(shared) >= 2:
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
                sides = []
                for value in sorted(values):
                    side_facts = values[value]
                    sides.append({
                        "value": value,
                        "doc_ids": sorted({f["doc_id"]
                                           for f in side_facts}),
                        "base_names": sorted({f.get("base_name") or f["doc_id"]
                                              for f in side_facts}),
                        "stages": sorted({f.get("stage", "neutral")
                                          for f in side_facts}),
                        "versions": sorted({str(f.get("version"))
                                            for f in side_facts}),
                        "chunk_ids": [f["chunk_id"] for f in side_facts],
                        "correction_marker": any(
                            f.get("correction_marker") for f in side_facts),
                    })
                hints = []
                if any(s["correction_marker"] for s in sides):
                    hints.append("explicit correction/supersession marker "
                                 "present; the marked side may govern")
                if len({tuple(s["versions"]) for s in sides}) > 1:
                    hints.append("version-scoped sides; latest version "
                                 "governs current-value questions")
                if stages == {"planned", "actual"}:
                    hints.append("planned-vs-actual stages; actual governs "
                                 "performed questions, planned governs "
                                 "specified questions")
                conflicts.append({
                    "quantity_key": key, "kind": kind,
                    "fact_type": cluster[0].get("fact_type", "numeric"),
                    "distinct_values": sorted(values.keys()),
                    "sides": sides,
                    "adjudication_hints": hints,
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

def _refresh_searchable_latest(index):
    """Recompute searchable-latest flags after repair changes status."""
    docs = {d["doc_id"]: d for d in index["documents"]}
    for chain in index.get("version_chains", []):
        members = [docs[v["doc_id"]] for v in chain["versions"]
                   if v["doc_id"] in docs]
        members.sort(key=lambda d: ver_tuple(d["version"] or "0"))
        searchable = [d for d in members
                      if d["status"].startswith("indexed")]
        sl_id = searchable[-1]["doc_id"] if searchable else None
        for d in members:
            d["is_searchable_latest"] = d["doc_id"] == sl_id
        chain["searchable_latest"] = sl_id
    for d in index["documents"]:
        d.setdefault("is_searchable_latest", True)


def apply_repair_operations(index, recovered_map=None,
                            alias_decisions=None,
                            operations_requested=None):
    """Apply supplied recovery texts / alias decisions; record every op."""
    operations = []
    docs = {d["doc_id"]: d for d in index["documents"]}
    recovered_map = recovered_map or {}
    for d in index["documents"]:
        if d["status"].startswith("indexed"):
            continue
        candidates = [d["path"], d["doc_id"],
                      os.path.splitext(d["path"])[0] + ".txt",
                      d["doc_id"] + ".txt",
                      os.path.splitext(d["path"])[0],
                      os.path.basename(d["path"]),
                      os.path.splitext(os.path.basename(d["path"]))[0] + ".txt",
                      os.path.splitext(os.path.basename(d["path"]))[0]]
        src_key = next((c for c in candidates if c in recovered_map), None)
        if not src_key:
            if recovered_map or operations_requested:
                operations.append({"doc_id": d["doc_id"],
                                   "action": "recovery_attempted",
                                   "result": "no recovered text supplied",
                                   "before_status": d["status"]})
            continue
        text = recovered_map[src_key]
        if isinstance(text, (bytes, bytearray)):
            text = bytes(text).decode("utf-8", errors="replace")
        if not str(text).strip():
            operations.append({"doc_id": d["doc_id"],
                               "action": "recovery_attempted",
                               "result": "recovered text empty",
                               "before_status": d["status"]})
            continue
        text = str(text)
        new_chunks = chunk_text(d["doc_id"], text)
        index["chunks"] = [c for c in index["chunks"]
                           if c["doc_id"] != d["doc_id"]] + new_chunks
        operations.append({
            "doc_id": d["doc_id"], "action": "text_recovered",
            "before_status": d["status"],
            "after_status": "indexed_recovered",
            "recovered_from": src_key,
            "recovered_sha256": sha256_bytes(text.encode("utf-8")),
            "chunks_added": len(new_chunks),
        })
        d["status"] = "indexed_recovered"
        d["readable"] = True
        d["chunk_count"] = len(new_chunks)
        d["status_detail"] = "text supplied via repair; original file unchanged"
        d["extraction_method"] = "recovered text supplied by operator"
    for alias, doc_id in (alias_decisions or {}).items():
        target = resolve_doc(index, str(doc_id))
        if target in docs:
            index.setdefault("alias_map", {})[str(alias)] = target
            operations.append({"action": "alias_resolved",
                               "alias": str(alias), "doc_id": target})
        else:
            operations.append({"action": "alias_rejected",
                               "alias": str(alias),
                               "reason": f"unknown doc_id: {doc_id}"})
    for op in operations_requested or []:
        if op.get("kind") == "recovery" and not recovered_map:
            operations.append({"action": "recovery_attempted",
                               "result": "recovery requested but no "
                                         "recovered text supplied",
                               "request": op.get("text", "")})
        elif op.get("kind") == "index_rebuild":
            operations.append({"action": "index_rebuilt",
                               "result": "index rebuilt during run-case",
                               "request": op.get("text", "")})
    _refresh_searchable_latest(index)
    rebuild_bm25(index)
    index.setdefault("recovery_operations", []).extend(operations)
    return operations


def cmd_repair(args):
    try:
        index = load_json(args.index)
    except (OSError, json.JSONDecodeError) as e:
        print(f"error: cannot read index: {e}", file=sys.stderr)
        return 2
    recovered_map = {}
    if args.recovered_dir:
        if not os.path.isdir(args.recovered_dir):
            print(f"error: recovered dir not found: {args.recovered_dir}",
                  file=sys.stderr)
            return 2
        for root, _dirs, files in os.walk(args.recovered_dir):
            for fn in sorted(files):
                path = os.path.join(root, fn)
                rel = os.path.relpath(path, args.recovered_dir)
                try:
                    with open(path, encoding="utf-8") as f:
                        text = f.read()
                except (OSError, UnicodeDecodeError):
                    continue
                recovered_map[rel] = text
                recovered_map[os.path.splitext(rel)[0]] = text
                recovered_map[fn] = text
    alias_decisions = {}
    if args.alias_decisions:
        try:
            alias_decisions = load_json(args.alias_decisions)
        except (OSError, json.JSONDecodeError) as e:
            print(f"error: cannot read alias decisions: {e}",
                  file=sys.stderr)
            return 2
    operations = apply_repair_operations(index, recovered_map,
                                         alias_decisions)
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


# ------------------------------------------------------ draft QA (v4)

def _contains_marker(text, markers):
    low = (text or "").lower()
    return any(m in low for m in markers)


def detect_slot(text):
    low = (text or "").lower()
    if low.lstrip().startswith(("list", "列出", "列举")) or \
            "list all" in low or "列出所有" in low:
        return "list_items"
    for slot, markers in SLOT_PATTERNS:
        for m in markers:
            if CJK_RE.search(m):
                if m in low:
                    return slot
            elif re.search(r"\b" + re.escape(m.strip()) + r"\b", low):
                # Word boundaries: "candidate" is not a date and
                # "sometimes" is not a time.
                return slot
    if NUMBER_RE.search(text or ""):
        return "numeric_value"
    return "general_fact"


def split_aspects(question):
    """Split a multi-aspect question into aspect strings (v4)."""
    q = (question or "").strip()
    parts = re.split(
        r"(?:;\s*|；\s*|,\s+and\s+(?=(?:what|how|which|who|when|why|did|does|was|were)\b)"
        r"|\s+and\s+(?=(?:what|how|which|who|when|why)\b)"
        r"|，?\s*以及\s*|，?\s*并且\s*|，?\s*同时\s*|、|，\s*(?=[^，]{4,})"
        r"|,\s+(?=[^,]{4,}))",
        q, flags=re.I)
    aspects = []
    for p in parts:
        p = p.strip(" ?？")
        if len(p) >= 4 and p not in aspects:
            aspects.append(p)
    # "样本量和孵育温度分别是多少" asks two quantities: split on
    # 和/与/及 when 分别 is present, or when both sides carry their
    # own slot marker.
    expanded = []
    for a in aspects:
        subs = [s.strip(" ?？").replace("分别", "")
                for s in re.split(r"[和与及]", a)]
        subs = [s for s in subs if len(s) >= 2]
        if len(subs) > 1 and ("分别" in a or all(
                detect_slot(s) != "general_fact" for s in subs)):
            expanded.extend(subs)
        else:
            expanded.append(a)
    aspects = expanded
    if len(aspects) <= 1:
        return [q]
    # Keep a leading shared subject with later fragments when the
    # fragment is a bare slot phrase (e.g. "the p-value").
    out = []
    # Prefix only a shared-subject fragment (general slot), never a
    # quantity aspect of its own ("样本量 — 孵育温度" would poison
    # the second aspect's concept set).
    shared_subject = aspects[0].split(",")[0] \
        if detect_slot(aspects[0]) == "general_fact" else None
    for i, a in enumerate(aspects):
        if i and shared_subject and len(query_concepts(a)) <= 2 \
                and len(a) < 30:
            out.append(shared_subject + " — " + a)
        else:
            out.append(a)
    # A leading context fragment ("根据现行协议") that is already
    # carried into the next aspect is not itself an aspect to settle.
    merged = []
    for i, a in enumerate(out):
        if i < len(out) - 1 and detect_slot(a) == "general_fact" \
                and not NUMBER_RE.search(a):
            a_concepts = {c["term"] for c in query_concepts(a)}
            next_concepts = {c["term"]
                             for c in query_concepts(out[i + 1])}
            if a_concepts and a_concepts <= next_concepts:
                continue
        merged.append(a)
    return merged or out


def plan_question(question, index=None):
    """Mechanical question plan: type, policies, aspects and slots."""
    low = (question or "").lower()
    version = "all" if _contains_marker(low, HISTORY_MARKERS) else "latest"
    vm = re.search(r"\b(?:version|v)\s*(\d+(?:\.\d+)?)\b", low)
    if vm and not _contains_marker(low, HISTORY_MARKERS):
        version = vm.group(1)
    asks_actual = _contains_marker(low, ACTUAL_QUESTION_MARKERS)
    asks_planned = _contains_marker(low, PLANNED_QUESTION_MARKERS)
    stage_policy = ("both" if asks_actual and asks_planned else
                    "actual" if asks_actual else
                    "planned" if asks_planned else "any")
    comparative = _contains_marker(low, COMPARATIVE_MARKERS) or (
        asks_actual and asks_planned)
    completeness_sensitive = _contains_marker(low, COMPLETENESS_MARKERS) \
        or comparative or version == "all"
    aspects = []
    for i, aspect in enumerate(split_aspects(question), 1):
        slot = detect_slot(aspect if len(split_aspects(question)) > 1
                           else question)
        aspects.append({
            "aspect_id": f"A{i}",
            "aspect": aspect,
            "slot": slot,
            "concepts": [c["term"] for c in query_concepts(aspect)],
        })
    if comparative and len(aspects) == 1 and \
            aspects[0]["slot"] == "general_fact":
        aspects[0]["slot"] = "comparison"
    qtype = ("comparison" if comparative else
             "history_version" if version == "all" else
             "multi_aspect" if len(aspects) > 1 else
             "list_inventory" if aspects[0]["slot"] == "list_items" else
             "direct")
    return {
        "question": question,
        "question_type": qtype,
        "version_policy": version,
        "stage_policy": stage_policy,
        "comparative": comparative,
        "completeness_sensitive": completeness_sensitive,
        "list_completeness": aspects[0]["slot"] == "list_items" or
        _contains_marker(low, ("all ", "every", "complete list",
                               "全部", "所有", "完整")),
        "aspects": aspects,
    }


def _is_calendar_year(num, unit):
    return (unit or "").strip().lower() in ("年", "year", "years") and \
        bool(re.fullmatch(r"(?:19|20)\d{2}", (num or "").replace(",", "")))


_NON_VALUE_PREFIX_RE = re.compile(
    r"(表|图|第|页|节|章|编号|table|figure|fig\.?|section|chapter|page|"
    r"no\.?|§)\s*$", re.I)
_DATE_LIKE_RE = re.compile(r"\d{4}-\d{1,2}-\d{1,2}")


def _bare_number_values(sentence):
    """Fallback numbers that may carry a numeric slot.

    Years, date components and reference numbers (表3, Table 2,
    第5页) are not answer values: "2026年样本量统计见表3" must not
    settle a sample-size slot with 2026 or 3."""
    out = []
    date_spans = [m.span() for m in _DATE_LIKE_RE.finditer(sentence)]
    for m in NUMBER_RE.finditer(sentence):
        raw = m.group(0)
        num = raw.rstrip("%").replace(",", "")
        start, end = m.span()
        if any(start < de and end > ds for ds, de in date_spans):
            continue
        before = sentence[max(0, start - 6):start]
        after = sentence[end:end + 3]
        if _NON_VALUE_PREFIX_RE.search(before):
            continue
        if re.fullmatch(r"(?:19|20)\d{2}", num) and \
                (after.startswith("年") or before.rstrip().endswith("年")
                 or re.search(r"(?:19|20)\d{2}\s*年", sentence)):
            continue
        if after.startswith(("年", "月", "日")) and \
                re.fullmatch(r"\d{1,4}", num):
            continue
        out.append({"value": num, "unit": "", "kind": "number",
                    "_pos": start})
    return out


# Unit families: a numeric slot for one quantity must not settle
# on another quantity's value ("样本在无菌条件下孵育，孵育温度为
# 25°C" mentions samples but its value is a temperature).
_UNIT_FAMILIES = [
    ({"temperature", "celsius", "degrees", "温度", "孵育温度", "摄氏度"},
     re.compile(r"°[cf]|celsius|degree|摄氏", re.I)),
    ({"sample", "samples", "specimen", "specimens", "样本", "样本量",
      "样本数", "例数", "size", "count", "number", "数量", "数目",
      "participant", "participants", "subject", "subjects",
      "patient", "patients", "cell", "cells", "replicate",
      "replicates"},
     re.compile(r"sample|participant|subject|patient|cell|replicate|"
                r"例|个|人|份", re.I)),
    ({"duration", "时长"},
     re.compile(r"hour|hrs|min|day|month|week|year|second|sec|"
                r"小时|分钟|天|个月|周|秒|年", re.I)),
    ({"concentration", "浓度"},
     re.compile(r"mg/l|g/l|浓度", re.I)),
    ({"dose", "dosage", "剂量"},
     re.compile(r"mg|kg|g|毫克|克", re.I)),
    ({"percentage", "percent", "rate", "比例", "百分比"},
     re.compile(r"%|percent|倍|fold", re.I)),
    ({"length", "长度"},
     re.compile(r"mm|cm|km|\bm\b|米|厘米|毫米|公里", re.I)),
    ({"volume", "体积"},
     re.compile(r"ml|\bl\b|µl|ul|μl|microlitre|microliter|毫升|升|"
                r"微升", re.I)),
    ({"mass", "weight", "质量", "重量"},
     re.compile(r"mg|kg|g|毫克|克", re.I)),
]


def _unit_compatible(values, concepts):
    """True when some value's unit fits the aspect's quantity family.

    Bare (unitless) numbers stay compatible; when the aspect names
    no known quantity family the guard is inactive."""
    families = []
    forms = {f for c in concepts for f in c["forms"]}
    for form_set, unit_re in _UNIT_FAMILIES:
        if forms & form_set:
            families.append(unit_re)
    if not families:
        return True
    for v in values:
        unit = (v.get("unit") or "").strip()
        if not unit:
            return True
        if any(rx.search(unit) for rx in families):
            return True
    return False


def _order_values(sentence, values, concepts, matched_terms):
    """Order candidate values so the requested quantity comes first.

    A sentence may carry several values ("样本量为150例，孵育温度
    为30°C"); the direct answer uses values[0], so the value whose
    occurrence is closest to a matched concept form wins, with
    unit-bearing values preferred over bare numbers."""
    if len(values) <= 1:
        for v in values:
            v.pop("_pos", None)
        return values
    low = sentence.lower()
    concept_positions = []
    matched_set = set(matched_terms)
    for c in concepts:
        if c["term"] not in matched_set:
            continue
        for form in c["forms"]:
            pos = low.find(form)
            while pos != -1:
                concept_positions.append(pos)
                pos = low.find(form, pos + 1)

    def key(v):
        pos = v.get("_pos")
        if pos is None:
            pos = low.find(str(v["value"]).lower())
            if pos == -1:
                pos = len(low)
        dist = min((abs(pos - cp) for cp in concept_positions),
                   default=len(low))
        kind_rank = {"p_value": 0, "numeric": 1, "number": 2}.get(
            v.get("kind"), 1)
        return (dist, kind_rank, pos)

    ordered = sorted(values, key=key)
    for v in ordered:
        v.pop("_pos", None)
    return ordered


def extract_answer_values(sentence, slot, context=""):
    """Candidate answer values carried by a sentence for a slot."""
    values = []
    ctx = (context or "").lower()
    pvalue_context = any(m in ctx for m in ("p-value", "p value", "p值"))
    if slot in ("numeric_value", "comparison", "general_fact"):
        for m in PVAL_RE.finditer(sentence):
            values.append({"value": m.group(1), "unit": "p-value",
                           "kind": "p_value", "_pos": m.start(1)})
        if pvalue_context:
            # A significance level (alpha = 0.05) is not a p-value;
            # only an explicit p = ... settles a p-value slot.
            return values
        for m in FACT_RE.finditer(sentence):
            unit = re.sub(r"\s+", " ", (m.group("unit") or "").strip())
            if _is_calendar_year(m.group("num"), unit):
                continue  # "2026年" is a date, not a duration value
            qual = re.sub(r"\s+", " ", (m.group("qual") or "").strip())
            values.append({"value": m.group("num").replace(",", ""),
                           "unit": (unit + (f" {qual}" if qual else "")).strip(),
                           "kind": "numeric", "_pos": m.start("num")})
        if not values:
            values = _bare_number_values(sentence)
    if slot == "date_time":
        for d in DATE_RE.findall(sentence):
            values.append({"value": d, "unit": "", "kind": "date"})
        for y in re.findall(r"\b(?:19|20)\d{2}\b", sentence):
            if not any(v["value"] == y for v in values):
                values.append({"value": y, "unit": "", "kind": "year"})
    if slot == "boolean_status":
        low = sentence.lower()
        _marker, value = _status_value(low)
        if value is not None:
            values.append({"value": value, "unit": "",
                           "kind": "status"})
        if not values and re.search(r"\b(yes|no|not|never)\b|没有|未|无",
                                    low):
            values.append({"value": "negated", "unit": "",
                           "kind": "status"})
    if slot == "entity_name":
        stripped = sentence.lstrip()
        for m in re.finditer(r"\b[A-Z][A-Za-z0-9._-]{2,30}\b", sentence):
            name = m.group(0)
            if name.lower() in STOP_EN:
                continue
            sentence_initial = sentence[:m.start()].strip() == ""
            model_like = bool(re.search(r"\d", name)) or "-" in name \
                or bool(re.search(r"[a-z][A-Z]", name)) \
                or (name.isupper() and len(name) >= 2)
            # A sentence-initial common word ("Centrifuge
            # maintenance is budgeted...") is not an entity answer.
            if sentence_initial and not model_like:
                continue
            if not model_like and not sentence_initial and \
                    name.lower() in ("site", "protocol", "appendix",
                                     "table", "figure", "section"):
                continue
            values.append({"value": name, "unit": "", "kind": "entity"})
        mm = re.search(r"(?:model|型号)\s*(?:is|was|:|为)?\s*"
                       r"([A-Za-z0-9._-]{2,30})", sentence, re.I)
        if mm:
            values.insert(0, {"value": mm.group(1), "unit": "",
                              "kind": "entity"})
        # CJK entity names after an explicit naming cue ("站点名称为
        # 北京站", "型号为天行者二型") when the aspect asks for one.
        if any(m in ctx for m in ("型号", "名称", "站点", "哪个", "谁",
                                  "model", "name", "site", "who")):
            mm = re.search(
                r"(?:站点名称|型号|名称|站点|name|model)\s*"
                r"(?:为|是|:|：|is|was)\s*"
                r"([一-鿿][一-鿿A-Za-z0-9._-]{1,15})", sentence, re.I)
            if mm and not any(v["value"] == mm.group(1) for v in values):
                values.insert(0, {"value": mm.group(1), "unit": "",
                                  "kind": "entity"})
    if slot == "method_procedure":
        mm = re.search(r"(?:using|used|method|procedure|采用|使用)\s+"
                       r"([^.;；。]{2,60})", sentence, re.I)
        if mm:
            values.append({"value": mm.group(1).strip(), "unit": "",
                           "kind": "method"})
    if slot == "reason_explanation":
        mm = re.search(r"(?:because|due to|reason|因为|由于)\s+"
                       r"([^.;；。]{2,80})", sentence, re.I)
        if mm:
            values.append({"value": mm.group(1).strip(), "unit": "",
                           "kind": "reason"})
    # Dedupe preserving order.
    seen, out = set(), []
    for v in values:
        key = (v["value"], v["unit"], v["kind"])
        if key not in seen:
            seen.add(key)
            out.append(v)
    return out


def _scoped_negation(scope, concepts, values):
    """True when a negation in scope targets the slot value/concepts.

    Strong markers deny when near a value/concept anchor in either
    direction ("was not reached", "未达到30"); weak markers (not /
    no / 未 / 无 / 不） count only just before an anchor, so "no
    contamination at 30 degrees" and "无菌条件下30°C" stay affirmed
    while "was not 30" is negated."""
    low = scope.lower()
    anchors = []
    for v in values or []:
        needle = str(v.get("value", "")).lower()
        pos = low.find(needle)
        while pos != -1:
            anchors.append(pos)
            pos = low.find(needle, pos + 1)
    for c in concepts or []:
        for form in c["forms"]:
            pos = low.find(form)
            while pos != -1:
                anchors.append(pos)
                pos = low.find(form, pos + 1)
    if not anchors:
        return False
    for marker in _NEG_STRONG:
        pos = low.find(marker)
        while pos != -1:
            if any(abs(a - pos) <= 24 for a in anchors):
                return True
            pos = low.find(marker, pos + 1)
    for m in re.finditer(r"\b(not|no|never)\b|n't", low):
        if any(0 <= a - m.start() <= 24 for a in anchors):
            return True
    for i, ch in enumerate(scope):
        if ch not in _NEG_WEAK_ZH:
            continue
        nxt = scope[i + 1] if i + 1 < len(scope) else ""
        if nxt in _NEG_ZH_COMPOUND_NEXT.get(ch, set()):
            continue
        if any(0 <= a - i <= 8 for a in anchors):
            return True
    return False


def sentence_polarity(sentence, concepts, values=None):
    """affirmed / absence / negated, scoped to the value-bearing segment.

    Negation is judged inside the comma/semicolon segment carrying
    the value: "孵育温度为30°C，未见污染" affirms 30 (the negation
    aims at contamination in another segment), while "温度未达到
    30°C" and "was not 30" are negated.
    """
    segments = re.split(r"[;；，,]|\bbut\b|\balthough\b|，但|但是",
                        sentence)
    scope = sentence
    if values:
        for seg in segments:
            if any(str(v.get("value")) in seg for v in values):
                scope = seg
                break
    if values:
        return "negated" if _scoped_negation(scope, concepts,
                                             values) else "affirmed"
    if is_absence_sentence(scope, concepts) or _scoped_negation(
            scope, concepts, values):
        return "absence"
    return "affirmed"


_LIST_BOILERPLATE = {"list", "reported", "report", "knowledge", "base",
                     "document", "documents", "mentioned", "mention",
                     "all", "every", "kb"}


def score_sentence_for_aspect(sent_text, aspect, plan, doc,
                              context_text=""):
    concepts = query_concepts(aspect["aspect"])
    if not concepts:
        concepts = query_concepts(plan.get("question", ""))
    slot = aspect.get("slot", "general_fact")
    if slot == "list_items":
        effective = [c for c in concepts
                     if c["term"] not in _LIST_BOILERPLATE]
        if effective:
            concepts = effective
    stoks = set(tokenize(sent_text))
    stoks |= {stem_token(t) for t in list(stoks)}
    sent_low = sent_text.lower()
    matched = [c["term"] for c in concepts
               if _concept_matched(c, stoks, sent_low)]
    matched_in_sentence = list(matched)
    # Heading context: a value stated under a heading that names the
    # quantity ("## 样本量" / "150例。") inherits the heading's
    # concepts. The sentence itself must still carry the value, and
    # heading-only matching counts only for short value sentences or
    # when the sentence also matches a concept itself.
    if context_text:
        ctoks = set(tokenize(context_text))
        ctoks |= {stem_token(t) for t in list(ctoks)}
        ctx_low = context_text.lower()
        ctx_matched = [c["term"] for c in concepts
                       if _concept_matched(c, ctoks, ctx_low)]
        if ctx_matched and (matched_in_sentence
                            or len(sent_text) < 24):
            for term in ctx_matched:
                if term not in matched:
                    matched.append(term)
    # Alias questions ("the current protocol"): a sentence in the
    # alias-resolved document matches the alias concepts by
    # provenance, since the document itself is the named entity.
    q_low = (plan.get("question", "") or "").lower()
    for alias in (doc or {}).get("aliases", []) or []:
        alias_low = str(alias).lower()
        if alias_low and alias_low in q_low:
            alias_toks = set(tokenize(alias_low))
            for c in concepts:
                if c["term"] not in matched and \
                        set(tokenize(c["term"])) <= alias_toks:
                    matched.append(c["term"])
            break
    coverage = len(matched) / len(concepts) if concepts else 0.0
    values = extract_answer_values(sent_text, slot,
                                   context=aspect.get("aspect", ""))
    values = _order_values(sent_text, values, concepts, matched)
    if slot == "general_fact":
        answer_bearing = bool(values) or bool(
            stoks & RELATION_CUES) and coverage >= 0.5
    elif slot == "list_items":
        answer_bearing = coverage >= 0.5 and bool(
            stoks & RELATION_CUES or values)
    else:
        answer_bearing = bool(values) and _unit_compatible(values,
                                                           concepts)
    relation = bool(stoks & RELATION_CUES) or bool(values)
    polarity = sentence_polarity(sent_text, concepts, values)
    stage = fact_stage(sent_text)
    stage_policy = plan.get("stage_policy", "any")
    stage_ok = stage_policy in ("any", "both") or stage in (
        stage_policy, "neutral")
    version_policy = plan.get("version_policy", "latest")
    version_ok = True
    searchable_latest = doc.get("is_searchable_latest",
                                doc.get("is_latest_version"))
    if version_policy == "latest" and searchable_latest is False:
        version_ok = False
    if version_policy not in ("latest", "all") and \
            str(doc.get("version")) != str(version_policy):
        version_ok = False
    concept_ok = coverage >= 0.5 and (
        len(matched) >= 2 or len(concepts) <= 1)
    settling = bool(concept_ok and answer_bearing and relation
                    and stage_ok and version_ok
                    and polarity == "affirmed")
    if slot == "boolean_status" and polarity in ("absence", "negated") \
            and values:
        settling = bool(concept_ok and stage_ok and version_ok)
    reasons = []
    if not concept_ok:
        reasons.append("concept coverage below settling threshold")
    if not answer_bearing:
        if values and slot not in ("general_fact", "list_items"):
            reasons.append("value unit does not match the asked "
                           "quantity")
        else:
            reasons.append(f"no {slot} answer value in sentence")
    if not relation:
        reasons.append("no relation cue linking concepts to a value")
    if not stage_ok:
        reasons.append(f"stage mismatch: evidence is {stage}, "
                       f"question asks {stage_policy}")
    if not version_ok:
        reasons.append("superseded or non-requested version")
    if polarity != "affirmed" and slot != "boolean_status":
        reasons.append(f"polarity is {polarity}, not an affirmed value")
    score = coverage * 4 + (2 if answer_bearing else 0) \
        + (1 if relation else 0) + (1 if stage_ok else -1) \
        + (1 if version_ok else -2) + (1 if polarity == "affirmed" else -1)
    return {
        "matched_concepts": matched, "coverage": round(coverage, 3),
        "slot": slot, "answer_values": values,
        "answer_bearing": answer_bearing, "relation_cue": relation,
        "polarity": polarity, "stage": stage, "stage_ok": stage_ok,
        "version_ok": version_ok, "settling": settling,
        "why_not_settle": reasons, "slot_score": round(score, 3),
    }


def _eligible_docs(index, version):
    searched, excluded = [], []
    docs = {d["doc_id"]: d for d in index["documents"]}
    for d in index["documents"]:
        reason = None
        if not d["status"].startswith("indexed"):
            reason = f"not_indexed:{d['status']}"
        elif version == "latest" and d.get(
                "is_searchable_latest", d.get("is_latest_version")) is False:
            reason = "superseded_version"
        elif version not in ("latest", "all") and \
                str(d.get("version")) != str(version):
            reason = "version_filter"
        elif d.get("duplicate_of") and docs.get(
                d["duplicate_of"], {}).get("status", "").startswith(
                    "indexed"):
            # A duplicate is excluded only while its canonical copy
            # is actually searchable; if the canonical is unreadable
            # (or this copy was recovered), this copy must be searched.
            reason = f"duplicate_of:{d['duplicate_of']}"
        if reason:
            excluded.append({"doc_id": d["doc_id"], "reason": reason})
        else:
            searched.append(d["doc_id"])
    return searched, excluded


def sentence_evidence(index, query, version="latest", topk=8,
                      aspect=None, plan=None):
    """Exhaustive sentence-level evidence scored for answer slots.

    Every sentence in every eligible chunk is scored (the fixed
    libraries are small); a sentence settles an aspect only when it
    carries the requested slot value with a relation cue, affirmed
    polarity, and compatible stage/version. Returns
    (sentences, search_record).
    """
    plan = plan or plan_question(query, index)
    aspect = aspect or {"aspect_id": "A1", "aspect": query,
                        "slot": detect_slot(query)}
    searched, excluded = _eligible_docs(index, version)
    searched_set = set(searched)
    docs = {d["doc_id"]: d for d in index["documents"]}
    concepts = query_concepts(aspect["aspect"])
    qtokens = sorted({f for c in concepts for f in c["forms"]})
    sentences = []
    seen = set()
    hits_by_chunk = {}
    for c in index["chunks"]:
        if c["doc_id"] not in searched_set:
            continue
        chunk_score, _matched = bm25_score(index, c, qtokens)
        d = docs.get(c["doc_id"], {})
        for sent in split_sentences(c["text"]):
            key = (c["chunk_id"], sent)
            if key in seen:
                continue
            seen.add(key)
            scored = score_sentence_for_aspect(
                sent, aspect, plan, d,
                context_text=c.get("heading", ""))
            if not scored["matched_concepts"]:
                continue
            locator = c.get("locator") or make_locator(
                c["doc_id"], c["paragraph"], heading=c.get("heading", ""),
                page=c.get("page"), sheet=c.get("sheet"),
                slide=c.get("slide"), table=c.get("table"),
                row=c.get("row"), line_start=c.get("line_start"),
                line_end=c.get("line_end"), json_path=c.get("json_path"))
            rec = {
                "chunk_id": c["chunk_id"], "doc_id": c["doc_id"],
                "path": d.get("path", c["doc_id"]),
                "version": d.get("version"),
                "is_latest_version": d.get("is_latest_version"),
                "paragraph": c["paragraph"],
                "page": c.get("page"), "sheet": c.get("sheet"),
                "slide": c.get("slide"), "table": c.get("table"),
                "row": c.get("row"), "json_path": c.get("json_path"),
                "line_start": c.get("line_start"),
                "line_end": c.get("line_end"),
                "locator": locator,
                "sentence": sent,
                "matched_concepts": scored["matched_concepts"],
                "coverage": scored["coverage"],
                "chunk_score": round(chunk_score, 4),
                "stage": scored["stage"],
                "numbers": sorted(claim_numbers(sent)),
                "base_name": d.get("base_name", c["doc_id"]),
                "slot": scored["slot"],
                "answer_values": scored["answer_values"],
                "answer_bearing": scored["answer_bearing"],
                "relation_cue": scored["relation_cue"],
                "polarity": scored["polarity"],
                "stage_ok": scored["stage_ok"],
                "version_ok": scored["version_ok"],
                "settling": scored["settling"],
                "why_not_settle": scored["why_not_settle"],
                "slot_score": scored["slot_score"],
                "aspect_id": aspect.get("aspect_id", "A1"),
            }
            sentences.append(rec)
            hits_by_chunk.setdefault(c["chunk_id"], []).append(rec)
    sentences.sort(key=lambda s: (not s["settling"], -s["slot_score"],
                                  -s["coverage"], -s["chunk_score"],
                                  s["chunk_id"], s["sentence"]))
    hits = []
    for chunk_id, recs in hits_by_chunk.items():
        best = max(recs, key=lambda r: (r["settling"], r["slot_score"]))
        c = next(x for x in index["chunks"] if x["chunk_id"] == chunk_id)
        d = docs[c["doc_id"]]
        hits.append({
            "chunk_id": chunk_id, "doc_id": c["doc_id"], "path": d["path"],
            "version": d.get("version"),
            "is_latest_version": d.get("is_latest_version"),
            "paragraph": c["paragraph"], "heading": c.get("heading", ""),
            "page": c.get("page"), "sheet": c.get("sheet"),
            "slide": c.get("slide"), "table": c.get("table"),
            "row": c.get("row"), "json_path": c.get("json_path"),
            "locator": best["locator"],
            "line_start": c.get("line_start"), "line_end": c.get("line_end"),
            "score": best["chunk_score"],
            "matched_terms": sorted({t for r in recs
                                     for t in r["matched_concepts"]}),
            "matched_concepts": best["matched_concepts"],
            "query_term_coverage": best["coverage"],
            "text": c["text"],
        })
    hits.sort(key=lambda h: (-h["score"], h["chunk_id"]))
    if not sentences:
        verdict, reason = "no_evidence", \
            "no indexed sentence contains any query content term"
    elif not any(s["settling"] for s in sentences):
        verdict = "weak_evidence"
        reason = ("sentences match the topic but none carries a "
                  "settling answer slot (value/relation/polarity/"
                  "stage/version); treat as insufficient evidence")
    else:
        verdict, reason = "evidence_found", ""
    result = {
        "query": query, "query_terms": qtokens,
        "query_concepts": [c["term"] for c in concepts],
        "verdict": verdict, "reason": reason, "hits": hits[:topk],
        "coverage": {
            "docs_total": len(index["documents"]),
            "docs_searched": searched,
            "docs_excluded": excluded,
            "docs_with_hits": sorted({h["doc_id"] for h in hits}),
            "chunks_searched": sum(1 for c in index["chunks"]
                                   if c["doc_id"] in searched_set),
            "sentences_scored": len(sentences),
            "settling_sentences": sum(1 for s in sentences if s["settling"]),
        },
    }
    return sentences[:topk], result


def is_absence_sentence(sent, concepts):
    low = sent.lower()
    if not any(m in low for m in ABSENCE_MARKERS):
        return False
    stoks = set(tokenize(sent))
    stoks |= {stem_token(t) for t in list(stoks)}
    return any(_concept_matched(c, stoks, low) for c in concepts)


def make_claim(qid, n, sent, layer="stated", text=None, aspect_id=None):
    values = sent.get("answer_values") or []
    claim = {
        "claim_id": f"{qid}.c{n}",
        "text": text or sent["sentence"],
        "layer": layer,
        "aspect_id": aspect_id or sent.get("aspect_id", "A1"),
        "citations": [{"chunk_id": sent["chunk_id"],
                       "quote": sent["sentence"],
                       "locator": sent.get("locator")}],
        "evidence": {
            "doc_id": sent["doc_id"], "path": sent["path"],
            "version": sent["version"], "paragraph": sent["paragraph"],
            "page": sent.get("page"), "sheet": sent.get("sheet"),
            "slide": sent.get("slide"), "table": sent.get("table"),
            "row": sent.get("row"), "json_path": sent.get("json_path"),
            "line_start": sent["line_start"],
            "line_end": sent.get("line_end"),
            "locator": sent.get("locator"),
            "coverage": sent["coverage"],
            "matched_concepts": sent["matched_concepts"],
            "stage": sent["stage"],
            "slot": sent.get("slot"),
            "answer_values": values,
            "polarity": sent.get("polarity"),
            "settling": sent.get("settling"),
            "why_not_settle": sent.get("why_not_settle", []),
        },
    }
    if values:
        claim["answer_value"] = values[0]["value"]
        if values[0].get("unit"):
            claim["answer_unit"] = values[0]["unit"]
    return claim


def _fact_matches_aspect(fact, aspect):
    concepts = query_concepts(aspect["aspect"])
    snippet = fact.get("snippet", "")
    ftoks = set(tokenize(snippet))
    ftoks |= {stem_token(t) for t in list(ftoks)}
    matched = [c["term"] for c in concepts
               if _concept_matched(c, ftoks, snippet.lower())]
    return matched, len(matched) >= 2 and len(matched) >= 0.5 * len(concepts)


def _adjudicate_conflict(cand, plan, docs):
    """Return (settled, governing_value, warrant, sides_presented)."""
    facts = cand.get("facts", [])
    live = [f for f in facts
            if docs.get(f["doc_id"], {}).get("is_latest_version") is not False]
    if len({f["value"] for f in live}) < 2:
        live = facts
    by_value = {}
    for f in live:
        by_value.setdefault(f["value"], []).append(f)
    sides = "; ".join(
        f"{sorted({f['doc_id'] for f in fs})} state {value} "
        f"{cand['quantity_key']}"
        + (f" ({fs[0].get('stage')} stage)"
           if fs[0].get("stage") not in (None, "neutral") else "")
        for value, fs in sorted(by_value.items()))
    # Explicit correction/supersession marker on exactly one side.
    marked = [v for v, fs in by_value.items()
              if any(f.get("correction_marker") for f in fs)]
    if len(marked) == 1:
        return True, marked[0], (
            f"Explicit correction/supersession marker settles the "
            f"conflict: {sides}. The marked side governs; the other "
            f"side is presented as superseded history."), sides
    # Stage policy: actual governs performed, planned governs specified.
    if cand.get("kind") == "stage_contrast":
        stage_policy = plan.get("stage_policy", "any")
        if stage_policy == "actual":
            actual = [v for v, fs in by_value.items()
                      if any(f.get("stage") == "actual" for f in fs)]
            if len(actual) == 1:
                return False, actual[0], (
                    f"Planned-vs-actual contrast: {sides}. The "
                    f"performed/actual value {actual[0]} answers what "
                    f"happened; the planned value answers what was "
                    f"specified. Presented as conflicting evidence "
                    f"with stage labels, never blended."), sides
        if stage_policy == "planned":
            planned = [v for v, fs in by_value.items()
                       if any(f.get("stage") == "planned" for f in fs)]
            if len(planned) == 1:
                return True, planned[0], (
                    f"Planned-vs-actual contrast: {sides}. The "
                    f"specified/planned value {planned[0]} governs "
                    f"this specification question; the actual value "
                    f"is outcome context."), sides
    # Latest version governs current-value questions when sides are
    # version-scoped within one base document.
    bases = {f.get("base_name") or f["doc_id"] for f in live}
    if len(bases) == 1 and plan.get("version_policy") == "latest":
        latest_vals = {f["value"] for f in live
                       if docs.get(f["doc_id"], {}).get(
                           "is_latest_version")}
        if len(latest_vals) == 1:
            gov = next(iter(latest_vals))
            return True, gov, (
                f"Version discipline settles the conflict: {sides}. "
                f"The latest version governs current-value "
                f"questions; older values are history."), sides
    return False, None, (
        f"Sources disagree: {sides}. Both sides are cited; the "
        f"corpus as indexed does not settle which value governs, "
        f"so the conflict is presented unresolved."), sides


def _direct_answer_text(record):
    parts = []
    for s in record.get("answer_sentences", []):
        parts.append(s["text"])
    return " ".join(parts).strip()


def _build_answer_sentences(record):
    sentences = []
    claims = record.get("claims", [])
    by_aspect = {}
    for cl in claims:
        by_aspect.setdefault(cl.get("aspect_id", "A1"), []).append(cl)
    for aspect in record.get("aspect_results", []):
        aid = aspect.get("aspect_id", "A1")
        aclaims = by_aspect.get(aid, [])
        if aspect.get("status") == "settled" and aclaims:
            cl = next((c for c in aclaims if c.get("governing")),
                      aclaims[0])
            if cl.get("answer_value") is not None:
                unit = cl.get("answer_unit", "")
                text = (f"{aspect.get('aspect', aid)}: "
                        f"{cl['answer_value']}"
                        f"{(' ' + unit) if unit else ''}.")
            else:
                text = cl.get("text", "")
            sentences.append({"text": text,
                              "claim_ids": [c["claim_id"] for c in aclaims],
                              "aspect_ids": [aid]})
        elif aspect.get("status") == "conflicting" and aclaims:
            vals = sorted({str(c.get("answer_value"))
                           for c in aclaims
                           if c.get("answer_value") is not None})
            text = (f"Conflicting evidence for "
                    f"{aspect.get('aspect', aid)}: "
                    + " vs ".join(vals) + ".")
            sentences.append({"text": text,
                              "claim_ids": [c["claim_id"] for c in aclaims],
                              "aspect_ids": [aid]})
        elif aspect.get("status") in ("absent", "missing", "weak"):
            text = (f"Not settled by the knowledge base: "
                    f"{aspect.get('aspect', aid)}.")
            sentences.append({"text": text,
                              "claim_ids": [c["claim_id"] for c in aclaims],
                              "aspect_ids": [aid]})
    if record.get("verdict") == "not_in_kb" and not sentences:
        sentences.append({"text": "Not in the knowledge base.",
                          "claim_ids": [c["claim_id"] for c in claims],
                          "aspect_ids": []})
    return sentences


def generate_follow_ups(index, answers, conflicts):
    """Grounded follow-up suggestions from gaps/conflicts/coverage."""
    docs = {d["doc_id"]: d for d in index["documents"]}
    global_follow = []
    for q in answers.get("questions", []):
        follow = []
        for aspect in q.get("aspect_results", []):
            if aspect.get("status") in ("absent", "missing", "weak"):
                follow.append({
                    "question_id": q.get("question_id"),
                    "basis": "missing_aspect",
                    "suggestion": (f"Ask for or add a document reporting "
                                   f"{aspect.get('aspect')}; it would "
                                   f"settle aspect "
                                   f"{aspect.get('aspect_id')}."),
                    "evidence": aspect.get("nearest_evidence", [])[:2],
                    "expected_settling_document": (
                        "a primary record or completed analysis "
                        "reporting the missing slot"),
                })
            if aspect.get("status") == "conflicting":
                follow.append({
                    "question_id": q.get("question_id"),
                    "basis": "unresolved_conflict",
                    "suggestion": (f"Confirm which source governs "
                                   f"{aspect.get('aspect')} before "
                                   f"using either value."),
                    "evidence": aspect.get("evidence", [])[:4],
                    "expected_settling_document": (
                        "a correction, supersession note, or "
                        "authoritative record naming the governing "
                        "value"),
                })
        for doc_id in q.get("retrieval", {}).get("unreadable_relevant", []):
            d = docs.get(doc_id, {})
            follow.append({
                "question_id": q.get("question_id"),
                "basis": "unreadable_coverage_gap",
                "suggestion": (f"Recover text from {doc_id} "
                               f"({d.get('status')}) and re-ask "
                               f"{q.get('question_id')}."),
                "evidence": [{"chunk_id": None, "doc_id": doc_id,
                              "path": d.get("path")}],
                "expected_settling_document": (
                    "OCR/extracted text for the unreadable file"),
            })
        q["follow_up_suggestions"] = follow
        global_follow.extend(follow)
    for vd in index.get("version_diffs", []):
        if vd.get("changed_numeric_facts"):
            global_follow.append({
                "question_id": None, "basis": "version_diff",
                "suggestion": (f"Ask how {vd['base_name']} changed "
                               f"from v{vd.get('from_version')} to "
                               f"v{vd.get('to_version')} and which "
                               f"changed values govern current work."),
                "evidence": [{"chunk_id": None,
                              "doc_id": vd.get("to_doc")}],
                "expected_settling_document": (
                    "the latest version plus its revision note"),
            })
    return global_follow


def _reformulation_terms(index, sentences, aspect):
    """Corpus co-occurrence terms from top sentences for re-retrieval."""
    df = index["bm25"]["df"]
    qset = {f for c in query_concepts(aspect["aspect"]) for f in c["forms"]}
    cand = {}
    for s in sentences[:4]:
        for t in tokenize(s["sentence"]):
            if t not in qset and df.get(t, 0) > 0 and not t[0].isdigit():
                cand[t] = cand.get(t, 0) + 1
    return [t for t, _ in sorted(cand.items(),
                                 key=lambda kv: (-kv[1], kv[0]))[:6]]


def _alias_expansion_terms(index, question):
    terms = []
    low = question.lower()
    for alias, doc_id in index.get("alias_map", {}).items():
        if alias.lower() in low and alias.lower() != doc_id.lower():
            terms.append(doc_id)
    return sorted(set(terms))


def draft_question(index, qid, question, conflicts):
    """Mechanically draft one answer record + its search record (v4)."""
    plan = plan_question(question, index)
    plan["question"] = question
    version = plan["version_policy"]
    docs = {d["doc_id"]: d for d in index["documents"]}
    unreadable = [d["doc_id"] for d in index["documents"]
                  if not d["status"].startswith("indexed")]
    aspect_results = []
    searches_attempted = []
    all_sentences = []
    for aspect in plan["aspects"]:
        sentences, search = sentence_evidence(
            index, aspect["aspect"], version, topk=12,
            aspect=aspect, plan=plan)
        attempts = [{"attempt": "primary_exhaustive_sentence_scan",
                     "version_policy": version,
                     "settling": sum(1 for s in sentences if s["settling"]),
                     "sentences_scored": search["coverage"].get(
                         "sentences_scored", 0)}]
        settling = [s for s in sentences if s["settling"]]
        if not settling:
            # Reformulation 1: alias + co-occurrence expansion.
            extra = _alias_expansion_terms(index, question) + \
                _reformulation_terms(index, sentences, aspect)
            if extra:
                q2 = aspect["aspect"] + " " + " ".join(extra)
                s2, _search2 = sentence_evidence(
                    index, q2, version, topk=12, aspect=aspect, plan=plan)
                attempts.append({"attempt": "alias_cooccurrence_expansion",
                                 "added_terms": extra,
                                 "settling": sum(1 for s in s2
                                                 if s["settling"])})
                seen = {(s["chunk_id"], s["sentence"]) for s in sentences}
                sentences.extend(s for s in s2
                                 if (s["chunk_id"], s["sentence"]) not in seen)
                sentences.sort(key=lambda s: (not s["settling"],
                                              -s["slot_score"],
                                              -s["coverage"],
                                              s["chunk_id"], s["sentence"]))
                settling = [s for s in sentences if s["settling"]]
        if not settling and version != "all":
            # Reformulation 2: all versions, labelled history fallback.
            s3, _search3 = sentence_evidence(
                index, aspect["aspect"], "all", topk=12,
                aspect=aspect, plan=plan)
            attempts.append({"attempt": "all_versions_fallback",
                             "settling": sum(1 for s in s3 if s["settling"]),
                             "note": "superseded evidence is history, "
                                     "not a current-value settlement"})
            seen = {(s["chunk_id"], s["sentence"]) for s in sentences}
            sentences.extend(s for s in s3
                             if (s["chunk_id"], s["sentence"]) not in seen)
            sentences.sort(key=lambda s: (not s["settling"],
                                          -s["slot_score"], -s["coverage"],
                                          s["chunk_id"], s["sentence"]))
            settling = [s for s in sentences if s["settling"]
                        and s.get("version_ok")]
        absence = [s for s in sentences if s["polarity"] == "absence"]
        # Conflict linkage per aspect.
        linked = []
        for cand in conflicts.get("conflict_candidates", []):
            qualifying = []
            for f in cand["facts"]:
                _matched, ok = _fact_matches_aspect(f, aspect)
                if ok:
                    qualifying.append(f)
            if len({f["value"] for f in qualifying}) >= 2:
                linked.append(cand)
        status = "missing"
        if linked:
            status = "conflicting"
        elif settling:
            status = "settled"
        elif absence:
            status = "absent"
        elif sentences:
            status = "weak"
        nearest = []
        for s in sentences[:3]:
            if s["settling"]:
                continue
            nearest.append({
                "chunk_id": s["chunk_id"], "sentence": s["sentence"],
                "coverage": s["coverage"], "locator": s.get("locator"),
                "why_not_settle": s.get("why_not_settle", [])})
        aspect_results.append({
            "aspect_id": aspect["aspect_id"], "aspect": aspect["aspect"],
            "slot": aspect["slot"], "status": status,
            "best_coverage": sentences[0]["coverage"] if sentences else 0.0,
            "settling_evidence": [
                {"chunk_id": s["chunk_id"], "sentence": s["sentence"],
                 "answer_values": s.get("answer_values", []),
                 "locator": s.get("locator")} for s in settling[:3]],
            "evidence": [
                {"chunk_id": s["chunk_id"], "sentence": s["sentence"],
                 "coverage": s["coverage"], "settling": s["settling"],
                 "answer_values": s.get("answer_values", []),
                 "locator": s.get("locator"),
                 "why_not_settle": s.get("why_not_settle", [])}
                for s in sentences[:5]],
            "nearest_evidence": nearest,
            "linked_conflicts": [c["quantity_key"] for c in linked],
            "searches_attempted": attempts,
            "_sentences": sentences,
            "_settling": settling,
            "_absence": absence,
            "_linked": linked,
        })
        searches_attempted.extend(
            {**a, "aspect_id": aspect["aspect_id"]} for a in attempts)
        all_sentences.extend(sentences)
    # Build claims aspect by aspect.
    claims, adjudications = [], []
    n = 0
    unresolved_conflict = False
    for ar in aspect_results:
        aid = ar["aspect_id"]
        if ar["_linked"]:
            cand = ar["_linked"][0]
            settled, governing, warrant, sides = _adjudicate_conflict(
                cand, plan, docs)
            adjudications.append(warrant)
            live = [f for f in cand["facts"]
                    if docs.get(f["doc_id"], {}).get(
                        "is_latest_version") is not False]
            if len({f["value"] for f in live}) < 2:
                live = cand["facts"]
            by_value = {}
            for f in live:
                by_value.setdefault(f["value"], f)
            for value in sorted(by_value):
                f = by_value[value]
                sent = {"chunk_id": f["chunk_id"], "doc_id": f["doc_id"],
                        "path": docs.get(f["doc_id"], {}).get(
                            "path", f["doc_id"]),
                        "version": f.get("version"),
                        "paragraph": f.get("paragraph"),
                        "page": (f.get("locator") or {}).get("page"),
                        "sheet": (f.get("locator") or {}).get("sheet"),
                        "slide": (f.get("locator") or {}).get("slide"),
                        "table": (f.get("locator") or {}).get("table"),
                        "row": (f.get("locator") or {}).get("row"),
                        "json_path": (f.get("locator") or {}).get("json_path"),
                        "line_start": (f.get("locator") or {}).get("line_start"),
                        "line_end": (f.get("locator") or {}).get("line_end"),
                        "locator": f.get("locator"),
                        "sentence": f["snippet"], "coverage": 1.0,
                        "matched_concepts": [], "stage": f.get("stage",
                                                                "neutral"),
                        "numbers": [value], "slot": ar["slot"],
                        "answer_values": [{"value": value,
                                           "unit": cand["quantity_key"],
                                           "kind": cand.get("fact_type",
                                                            "numeric")}],
                        "polarity": "affirmed", "settling": settled,
                        "why_not_settle": [] if settled else
                        ["unresolved conflict side"]}
                n += 1
                claim = make_claim(qid, n, sent, aspect_id=aid)
                claim["conflict_side"] = value
                claim["governing"] = bool(settled and value == governing)
                claims.append(claim)
            if settled:
                ar["status"] = "settled"
                ar["adjudication"] = warrant
                ar["governing_value"] = governing
            else:
                ar["status"] = "conflicting"
                ar["adjudication"] = warrant
                unresolved_conflict = True
            continue
        if ar["_settling"]:
            # Prefer independent agreement: same value in >=2 bases.
            best = ar["_settling"][0]
            n += 1
            claims.append(make_claim(qid, n, best, aspect_id=aid))
            ar["status"] = "settled"
            continue
        if ar["_absence"]:
            n += 1
            claims.append(make_claim(qid, n, ar["_absence"][0],
                                     aspect_id=aid))
            ar["status"] = "absent"
            continue
        if ar["_sentences"]:
            n += 1
            claims.append(make_claim(qid, n, ar["_sentences"][0],
                                     aspect_id=aid))
            ar["status"] = "weak"
    # Synthesized comparison across settled aspects / operands.
    if plan.get("comparative"):
        facts_by_qty = {}
        for ar in aspect_results:
            for s in ar["_settling"]:
                for v in s.get("answer_values", []):
                    if v.get("kind") in ("numeric", "p_value", "number"):
                        key = (v.get("unit") or "value").lower()
                        facts_by_qty.setdefault(key, []).append((s, v))
        for unit, entries in facts_by_qty.items():
            vals = []
            seen_vals = set()
            for s, v in entries:
                if v["value"] not in seen_vals:
                    vals.append((s, v))
                    seen_vals.add(v["value"])
            if len(vals) >= 2:
                (s1, v1), (s2, v2) = vals[0], vals[1]
                try:
                    diff = abs(float(v1["value"]) - float(v2["value"]))
                except ValueError:
                    continue
                diff_s = str(int(diff)) if diff == int(diff) else \
                    str(round(diff, 4))
                n += 1
                claims.append({
                    "claim_id": f"{qid}.c{n}",
                    "text": (f"{v1['value']} {unit} ({s1['stage']}) and "
                             f"{v2['value']} {unit} ({s2['stage']}) "
                             f"differ by {diff_s} {unit}."),
                    "layer": "synthesized",
                    "aspect_id": aspect_results[0]["aspect_id"],
                    "answer_value": diff_s, "answer_unit": unit,
                    "citations": [
                        {"chunk_id": s1["chunk_id"],
                         "quote": s1["sentence"],
                         "locator": s1.get("locator")},
                        {"chunk_id": s2["chunk_id"],
                         "quote": s2["sentence"],
                         "locator": s2.get("locator")}],
                    "evidence": {"computed_from": [v1["value"], v2["value"]],
                                 "quantity": unit,
                                 "formula": f"abs({v1['value']} - "
                                            f"{v2['value']}) = {diff_s}"},
                })
                break
    settled_aspects = [a for a in aspect_results if a["status"] == "settled"]
    unsettled = [a for a in aspect_results if a["status"] != "settled"]
    # Completeness-sensitive downgrade for relevant unreadable files.
    q_concepts = {c["term"] for c in query_concepts(question)}
    unreadable_relevant = []
    for doc_id in unreadable:
        d = docs.get(doc_id, {})
        meta_text = " ".join(str(d.get(k, "")) for k in
                             ("path", "provenance", "version_note")) + " " + \
            str(d.get("metadata", {}).get("title", ""))
        dterms = {c["term"] for c in query_concepts(meta_text)}
        if plan.get("list_completeness"):
            # A list/all question cannot prove an unreadable file
            # irrelevant from its filename alone.
            unreadable_relevant.append(doc_id)
        elif plan.get("completeness_sensitive") and (
                not dterms or dterms & q_concepts):
            unreadable_relevant.append(doc_id)
    # Fallback-version evidence: when a settling sentence comes from
    # the newest *readable* version while the true latest is
    # unreadable, the answer is provisional — name the unreadable
    # latest as a coverage limitation (downgrades answered to
    # partially_answered below).
    for ar in aspect_results:
        for s in ar.get("_settling", []):
            d = docs.get(s.get("doc_id"), {})
            if d.get("is_latest_version") is False and \
                    d.get("is_searchable_latest"):
                latest_id = next(
                    (x["doc_id"] for x in index["documents"]
                     if x.get("base_name") == d.get("base_name")
                     and x.get("is_latest_version")), None)
                if latest_id and latest_id in unreadable and \
                        latest_id not in unreadable_relevant:
                    unreadable_relevant.append(latest_id)
    if unresolved_conflict:
        verdict, uncertainty = "conflicting_evidence", "conflict"
    elif settled_aspects and not unsettled:
        verdict, uncertainty = "answered", "none"
    elif settled_aspects:
        verdict, uncertainty = "partially_answered", "coverage"
    else:
        verdict, uncertainty = "not_in_kb", "retrieval"
    if verdict == "answered" and unreadable_relevant:
        verdict, uncertainty = "partially_answered", "coverage"
    gap_parts = []
    if unsettled:
        gap_parts.append(
            "Not settled: " + "; ".join(
                f"{a['aspect_id']} ({a['aspect']}): {a['status']}"
                + (f" — {a['nearest_evidence'][0]['why_not_settle'][0]}"
                   if a.get("nearest_evidence")
                   and a["nearest_evidence"][0].get("why_not_settle")
                   else "")
                for a in unsettled))
    if verdict == "not_in_kb":
        gap_parts.append(
            "Exhaustive sentence scan plus reformulations found no "
            "settling evidence; nearest evidence is cited with "
            "why-not-settle reasons. A document reporting the "
            "requested slot would settle the question.")
    if unreadable_relevant:
        gap_parts.append(
            "Coverage limitation: relevant unreadable files could "
            "not be searched: " + ", ".join(unreadable_relevant) + ".")
    gap = " ".join(gap_parts)
    adjudication = " ".join(adjudications)
    clean_aspects = []
    for ar in aspect_results:
        clean = {k: v for k, v in ar.items() if not k.startswith("_")}
        clean_aspects.append(clean)
    record = {
        "question_id": qid, "question": question, "verdict": verdict,
        "uncertainty": uncertainty, "gap": gap, "claims": claims,
        "draft": True, "review_status": "pending_agent_review",
        "question_plan": {k: v for k, v in plan.items() if k != "question"},
        "aspect_results": clean_aspects,
        "retrieval": {
            "version_policy": version,
            "stage_policy": plan.get("stage_policy"),
            "concepts": [c["term"] for c in query_concepts(question)],
            "aspects": [{"aspect": a["aspect"],
                         "aspect_id": a["aspect_id"],
                         "slot": a["slot"], "status": a["status"],
                         "best_coverage": a["best_coverage"]}
                        for a in clean_aspects],
            "searches_attempted": searches_attempted,
            "evidence_sentences": [
                {"chunk_id": s["chunk_id"], "sentence": s["sentence"],
                 "coverage": s["coverage"], "settling": s["settling"],
                 "answer_values": s.get("answer_values", []),
                 "matched_concepts": s["matched_concepts"],
                 "locator": s.get("locator")}
                for s in sorted(all_sentences,
                                key=lambda x: (not x["settling"],
                                               -x["slot_score"]))[:8]],
            "nearest_evidence": [
                ne for a in clean_aspects
                for ne in a.get("nearest_evidence", [])][:4],
            "linked_conflicts": sorted({
                c for a in clean_aspects for c in a.get("linked_conflicts",
                                                       [])}),
            "unreadable_docs": unreadable,
            "unreadable_relevant": unreadable_relevant,
        },
    }
    if adjudication:
        record["adjudication"] = adjudication
    record["answer_sentences"] = _build_answer_sentences(record)
    record["direct_answer"] = _direct_answer_text(record)
    # One search record per question (primary attempt) for qa-log compat.
    _sents, primary_search = sentence_evidence(
        index, question, version, topk=8,
        aspect={"aspect_id": "A1", "aspect": question,
                "slot": detect_slot(question)}, plan=plan)
    search_record = {
        "question_id": qid, "query": question,
        "query_terms": primary_search["query_terms"],
        "query_concepts": primary_search["query_concepts"],
        "verdict": primary_search["verdict"],
        "reason": primary_search["reason"],
        "filters": {"version": version, "draft_retrieval": True,
                    "slot_aware": True},
        "coverage": primary_search["coverage"],
        "hit_chunk_ids": [h["chunk_id"] for h in primary_search["hits"]],
        "searches_attempted": searches_attempted,
    }
    return record, search_record


# ------------------------------------------------- discovery (run-case)

_QUESTION_KEYS = ("questions", "items", "queries", "tasks", "prompts",
                  "searches", "search_questions", "qa", "requests")
_QUESTION_FIELDS = ("question", "text", "query", "prompt", "task",
                    "request", "search")
_OPERATION_MARKERS = {
    "recovery": ("recover", "recovery", "ocr", "extract text",
                 "恢复", "提取文本"),
    "index_rebuild": ("rebuild index", "rebuild the index", "reindex",
                      "re-index", "rebuild", "重建索引", "重新索引"),
    "alias": ("alias", "别名"),
    "dedupe": ("dedupe", "duplicate", "去重", "重复"),
    "version": ("version", "supersede", "版本"),
}
_IMPERATIVE_STARTERS = (
    "list", "identify", "determine", "compare", "find", "check",
    "verify", "answer", "summarize", "report", "state", "give",
    "列出", "查找", "比较", "确定", "核查", "验证", "回答", "说明",
    "给出", "判断",
)


def _collect_questions_from_obj(obj, out, depth=0):
    if depth > 5:
        return
    if isinstance(obj, dict):
        for key in _QUESTION_KEYS:
            val = obj.get(key)
            if isinstance(val, list):
                for item in val:
                    if isinstance(item, str) and item.strip():
                        out.append({"id": None, "question": item.strip()})
                    elif isinstance(item, dict):
                        q = next((item.get(f) for f in _QUESTION_FIELDS
                                  if item.get(f)), None)
                        if q:
                            out.append({"id": item.get("id")
                                        or item.get("question_id")
                                        or item.get("qid"),
                                        "question": str(q).strip()})
            elif isinstance(val, str) and val.strip():
                out.append({"id": None, "question": val.strip()})
        q = obj.get("question")
        if isinstance(q, str) and q.strip():
            out.append({"id": obj.get("id") or obj.get("question_id"),
                        "question": q.strip()})
        for v in obj.values():
            _collect_questions_from_obj(v, out, depth + 1)
    elif isinstance(obj, list):
        for v in obj:
            if isinstance(v, str) and ("?" in v or "？" in v):
                out.append({"id": None, "question": v.strip()})
            else:
                _collect_questions_from_obj(v, out, depth + 1)


def _operation_kind(text):
    low = (text or "").lower()
    for kind, markers in _OPERATION_MARKERS.items():
        if any(m in low for m in markers):
            return kind
    return None


def _collect_operations_from_text(text, out):
    for line in (text or "").splitlines():
        s = line.strip().lstrip("-*•0123456789.)、 ").strip()
        if len(s) < 6:
            continue
        if "?" in s or "？" in s:
            continue
        low = s.lower()
        for kind, markers in _OPERATION_MARKERS.items():
            if any(m in low for m in markers):
                out.append({"kind": kind, "text": s})


def extract_questions_and_operations(case_raw, task_text, extra_texts):
    """Questions + requested operations from case/task/question files."""
    found, operations = [], []
    _collect_questions_from_obj(case_raw, found)
    _collect_operations_from_text(task_text, operations)
    in_task_section = False
    for text in [task_text] + extra_texts:
        if not text:
            continue
        for line in text.splitlines():
            raw = line.strip()
            if raw.startswith("#"):
                low_h = raw.lower()
                in_task_section = any(
                    k in low_h for k in ("question", "search",
                                         "问题", "检索"))
                continue
            s = raw.lstrip("-*•0123456789.)、 ").strip()
            if len(s) < 6:
                continue
            is_question = "?" in s or "？" in s
            imperative = s.lower().startswith(_IMPERATIVE_STARTERS)
            numbered = bool(re.match(r"^\s*(?:[-*•]|\d+[.)、])\s+", line))
            generic_instruction = any(
                p in s.lower() for p in ("each question", "every question",
                                         "answer each", "answer every"))
            if is_question or (imperative and numbered
                               and not generic_instruction) or (
                    imperative and in_task_section
                    and not generic_instruction):
                if _operation_kind(s) and not is_question and \
                        s.lower().startswith(("recover", "rebuild",
                                              "reindex", "恢复", "重建")):
                    operations.append({"kind": _operation_kind(s),
                                       "text": s})
                else:
                    found.append({"id": None, "question": s})
    questions, seen, used_ids = [], set(), set()
    for item in found:
        norm = re.sub(r"\s+", " ", item["question"].lower()).strip()
        if norm in seen or len(norm) < 6:
            continue
        seen.add(norm)
        qid = str(item.get("id") or f"Q{len(questions) + 1}")
        if qid in used_ids:
            qid = f"{qid}-{len(questions) + 1}"
        used_ids.add(qid)
        questions.append({"question_id": qid,
                          "question": item["question"]})
    dedup_ops, seen_ops = [], set()
    for op in operations:
        key = (op["kind"], op["text"].lower())
        if key not in seen_ops:
            seen_ops.add(key)
            dedup_ops.append(op)
    return questions, dedup_ops


def extract_questions(case_raw, task_text, extra_texts):
    """Questions from case.json, task.md and question files, deduped."""
    questions, _ops = extract_questions_and_operations(
        case_raw, task_text, extra_texts)
    return questions


def _load_manifest_file(path, ext):
    try:
        if ext == ".json":
            obj = load_json(path)
            if isinstance(obj, dict) and ("documents" in obj
                                          or "files" in obj):
                if "files" in obj and "documents" not in obj:
                    obj = {"documents": obj["files"]}
                return _normalize_manifest(obj)
            if isinstance(obj, list) and obj and isinstance(obj[0], dict) \
                    and any(k in obj[0] for k in ("path", "file",
                                                  "filename", "doc_id")):
                return _normalize_manifest(obj)
        if ext in (".csv", ".tsv"):
            with open(path, encoding="utf-8", errors="replace") as f:
                rows = list(csv.DictReader(
                    f, delimiter="\t" if ext == ".tsv" else ","))
            docs = {}
            for row in rows:
                key = row.get("path") or row.get("file") \
                    or row.get("filename") or row.get("doc_id")
                if key:
                    docs[key] = {k: v for k, v in row.items() if v}
            if docs:
                return {"documents": docs}
    except (OSError, json.JSONDecodeError, csv.Error):
        return None
    return None


def discover_inputs(input_dir, case_path, task_path):
    """Classify input files: instructions/manifest/questions/operations/corpus."""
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
    recovered_map, alias_decisions = {}, {}
    operation_texts = []
    for root, dirs, files in os.walk(input_dir):
        dirs.sort()
        for fn in sorted(files):
            path = os.path.join(root, fn)
            rel = os.path.relpath(path, input_dir)
            low = fn.lower()
            rel_low = rel.lower().replace(os.sep, "/")
            if low in instruction_names:
                classified.append({"path": rel, "role": "instruction"})
                continue
            ext = os.path.splitext(low)[1]
            # Recovery inputs: recovered/ dirs or *_recovered text files.
            if ("recovered/" in rel_low or "recovery/" in rel_low
                    or "extracted_text/" in rel_low
                    or low.endswith(("_recovered.txt", ".recovered.txt",
                                     "_recovery.txt"))):
                try:
                    with open(path, encoding="utf-8",
                              errors="replace") as f:
                        text = f.read()
                except OSError:
                    text = ""
                recovered_map[rel] = text
                recovered_map[os.path.splitext(rel)[0]] = text
                recovered_map[fn] = text
                recovered_map[os.path.splitext(fn)[0]] = text
                classified.append({"path": rel, "role": "recovery_input"})
                continue
            if ext == ".json" and "alias" in low:
                try:
                    obj = load_json(path)
                    if isinstance(obj, dict):
                        alias_decisions.update(
                            {str(k): str(v) for k, v in obj.items()})
                        classified.append({"path": rel,
                                           "role": "alias_decisions"})
                        continue
                except (OSError, json.JSONDecodeError):
                    pass
            if ext in (".json", ".csv", ".tsv") and (
                    "manifest" in low or "inventory" in low
                    or "清单" in fn or ext == ".json"):
                man = _load_manifest_file(path, ext)
                if man is not None:
                    manifest, manifest_path = man, rel
                    classified.append({"path": rel, "role": "manifest"})
                    continue
            if ext == ".json":
                try:
                    obj = load_json(path)
                except (OSError, json.JSONDecodeError):
                    obj = None
                probe = []
                _collect_questions_from_obj(obj, probe)
                if probe and ("question" in low or "search" in low
                              or "qa" in low or len(probe) >= 2):
                    question_texts.append(json.dumps(obj,
                                                     ensure_ascii=False))
                    classified.append({"path": rel,
                                       "role": "question_file"})
                    continue
            if ext in (".md", ".txt", ".json") and (
                    "operation" in low or "操作" in fn):
                with open(path, encoding="utf-8", errors="replace") as f:
                    operation_texts.append(f.read())
                classified.append({"path": rel, "role": "operation_file"})
                continue
            if ext in (".md", ".txt") and ("question" in low
                                           or "search" in low
                                           or "问题" in fn
                                           or "检索" in fn):
                with open(path, encoding="utf-8", errors="replace") as f:
                    question_texts.append(f.read())
                classified.append({"path": rel, "role": "question_file"})
                continue
            corpus_files.append(rel)
            classified.append({"path": rel, "role": "corpus"})
    return {"case_raw": case_raw, "task_text": task_text,
            "manifest": manifest, "manifest_path": manifest_path,
            "question_texts": question_texts,
            "operation_texts": operation_texts,
            "recovered_map": recovered_map,
            "alias_decisions": alias_decisions,
            "corpus_files": corpus_files, "classified": classified}


def write_review_checklist(path, answers, index, check):
    check_by_id = {r["claim_id"]: r for r in check["results"]}
    lines = ["# Review checklist — draft answers need your judgement", "",
             "The draft in `answers.json` was produced mechanically "
             "(slot-aware claims bound to verbatim evidence sentences; "
             "a sentence settles an aspect only with the requested "
             "value, a relation cue, affirmed polarity, and compatible "
             "stage/version). Work through every MISSING item below, "
             "edit `answers.json` where the draft is wrong or thin, "
             "then run the assemble command. Keep every quote a "
             "verbatim substring of its cited chunk, every number "
             "present in a cited passage, and every direct-answer "
             "sentence mapped to claim_ids.", ""]
    for q in answers.get("questions", []):
        qid = q["question_id"]
        lines.append(f"## {qid} — {q['question']}")
        lines.append(f"- Draft verdict: **{q['verdict']}** "
                     f"(uncertainty: {q.get('uncertainty', 'none')})")
        lines.append(f"- Direct answer: {q.get('direct_answer', '')}")
        ret = q.get("retrieval", {})
        for a in q.get("aspect_results", []):
            lines.append(f"- Aspect {a.get('aspect_id')} "
                         f"`{a.get('aspect')}` [{a.get('slot')}]: "
                         f"{a.get('status')} (best coverage "
                         f"{a.get('best_coverage')})")
            for ne in a.get("nearest_evidence", [])[:2]:
                lines.append(f"  - nearest `{ne.get('chunk_id')}`: "
                             f"{'; '.join(ne.get('why_not_settle', []))}")
        for fu in q.get("follow_up_suggestions", []):
            lines.append(f"- Follow-up ({fu.get('basis')}): "
                         f"{fu.get('suggestion')}")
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
    questions, operations_requested = extract_questions_and_operations(
        disc["case_raw"], disc["task_text"],
        disc["question_texts"] + disc.get("operation_texts", []))
    index["operations_requested"] = operations_requested
    apply_repair_operations(
        index, disc.get("recovered_map", {}),
        disc.get("alias_decisions", {}), operations_requested)
    index_path = os.path.join(args.work_dir, "index.json")
    write_json(index_path, index)
    conflicts = find_conflicts(index)
    answers = {"questions": []}
    searches = []
    for q in questions:
        record, search_record = draft_question(
            index, q["question_id"], q["question"], conflicts)
        answers["questions"].append(record)
        searches.append(search_record)
    generate_follow_ups(index, answers, conflicts)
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
        "operations_requested": len(operations_requested),
        "operations_executed": len(index.get("recovery_operations", [])),
        "baseline_comparison": "baseline-comparison.json",
        "finalize_rc": rc, "verify_rc": vrc,
        "next": "read review_checklist.md, edit answers.json, "
                "then run assemble",
    }, ensure_ascii=False, indent=1))
    return 0 if vrc == 0 else 1


# ------------------------------------------------------------- finalize

def _baseline_for_question(index, question):
    """Naive baseline: top coverage sentence, no slot/version gates."""
    plan = plan_question(question, index)
    result = run_search(index, question, 5, None, "all", True, 0.0)
    docs = {d["doc_id"]: d for d in index["documents"]}
    best = None
    for hit in result["hits"]:
        for sent in split_sentences(hit["text"]):
            concepts = query_concepts(question)
            stoks = set(tokenize(sent))
            matched = [c["term"] for c in concepts
                       if stoks & set(c["forms"])]
            cov = len(matched) / len(concepts) if concepts else 0.0
            if best is None or cov > best["coverage"]:
                d = docs.get(hit["doc_id"], {})
                best = {"chunk_id": hit["chunk_id"], "doc_id": hit["doc_id"],
                        "sentence": sent, "coverage": round(cov, 3),
                        "version": d.get("version"),
                        "is_latest_version": d.get("is_latest_version"),
                        "stage": fact_stage(sent),
                        "base_name": d.get("base_name", hit["doc_id"])}
    return plan, best


def build_baseline_comparison(index, answers, conflicts, check):
    """Same-input ablation: naive top-hit baseline vs the full pipeline."""
    docs = {d["doc_id"]: d for d in index["documents"]}
    check_by_id = {r["claim_id"]: r for r in check["results"]}
    per_question = []
    agg = {"baseline_version_errors": 0, "full_version_errors": 0,
           "baseline_stage_errors": 0, "full_stage_errors": 0,
           "baseline_conflict_sides": 0, "full_conflict_sides": 0,
           "baseline_false_answered": 0, "baseline_absence_handled": 0,
           "full_absence_handled": 0, "full_aspects_settled": 0,
           "full_aspects_total": 0, "baseline_supported_claims": 0,
           "full_supported_claims": 0}
    for q in answers.get("questions", []):
        plan, base = _baseline_for_question(index, q.get("question", ""))
        base_verdict = "answered" if base else "not_in_kb"
        base_supported = False
        if base:
            bcheck = check_claims(index, [{
                "claim_id": "baseline", "text": base["sentence"],
                "layer": "stated",
                "citations": [{"chunk_id": base["chunk_id"],
                               "quote": base["sentence"]}]}], 0.5)
            base_supported = bcheck["results"][0]["verdict"] == "supported"
        base_version_error = bool(
            base and plan["version_policy"] == "latest"
            and base.get("is_latest_version") is False)
        base_stage_error = bool(
            base and plan["stage_policy"] in ("actual", "planned")
            and base.get("stage") not in (plan["stage_policy"], "neutral"))
        linked = []
        for cand in conflicts.get("conflict_candidates", []):
            for aspect in plan["aspects"]:
                _m, ok = _fact_matches_aspect(
                    cand["facts"][0], aspect) if cand["facts"] else ([], False)
                if ok:
                    linked.append(cand)
                    break
        base_sides = 1 if base and linked else 0
        full_sides = len({c.get("conflict_side")
                          for c in q.get("claims", [])
                          if c.get("conflict_side") is not None})
        if linked and full_sides == 0:
            full_sides = len({cite["chunk_id"].split("#")[0]
                              for c in q.get("claims", [])
                              for cite in c.get("citations", [])
                              if isinstance(cite, dict)})
        full_supported = sum(
            1 for c in q.get("claims", [])
            if check_by_id.get(c.get("claim_id"), {}).get("verdict")
            == "supported")
        full_version_error = any(
            docs.get(cite["chunk_id"].split("#")[0], {}).get(
                "is_latest_version") is False
            and plan["version_policy"] == "latest"
            and not c.get("conflict_side")
            for c in q.get("claims", [])
            for cite in c.get("citations", [])
            if isinstance(cite, dict))
        aspects = q.get("aspect_results", [])
        settled = sum(1 for a in aspects if a.get("status") == "settled")
        agg["baseline_version_errors"] += int(base_version_error)
        agg["full_version_errors"] += int(full_version_error)
        agg["baseline_stage_errors"] += int(base_stage_error)
        agg["baseline_conflict_sides"] += base_sides
        agg["full_conflict_sides"] += full_sides
        agg["baseline_false_answered"] += int(
            base_verdict == "answered"
            and q.get("verdict") in ("not_in_kb", "conflicting_evidence",
                                     "partially_answered"))
        agg["baseline_absence_handled"] += int(
            q.get("verdict") == "not_in_kb" and base_verdict == "not_in_kb")
        agg["full_absence_handled"] += int(q.get("verdict") == "not_in_kb")
        agg["full_aspects_settled"] += settled
        agg["full_aspects_total"] += len(aspects)
        agg["baseline_supported_claims"] += int(base_supported)
        agg["full_supported_claims"] += full_supported
        per_question.append({
            "question_id": q.get("question_id"),
            "baseline": {"verdict": base_verdict,
                         "chunk_id": base["chunk_id"] if base else None,
                         "doc_id": base["doc_id"] if base else None,
                         "version": base.get("version") if base else None,
                         "stage": base.get("stage") if base else None,
                         "supported": base_supported,
                         "version_error": base_version_error,
                         "stage_error": base_stage_error,
                         "conflict_sides_captured": base_sides},
            "full_pipeline": {"verdict": q.get("verdict"),
                              "supported_claims": full_supported,
                              "version_error": full_version_error,
                              "conflict_sides_captured": full_sides,
                              "aspects_settled": settled,
                              "aspects_total": len(aspects)},
        })
    return {
        "method": ("same-input ablation: naive BM25 top-coverage "
                   "sentence (all versions, duplicates included, no "
                   "slot/stage/version/conflict/absence gates) vs "
                   "the full slot-aware pipeline; internal evidence "
                   "only, not a platform score"),
        "aggregate": agg,
        "per_question": per_question,
    }


def _refresh_answer_derivations(index, answers, conflicts, check):
    """Derive v4 fields (plan/aspects/direct/follow-ups) for any answers.

    Draft records already carry them; agent-supplied or legacy records
    get them derived from their supported claims so the gates below
    judge every record by the same standard.
    """
    docs = {d["doc_id"]: d for d in index["documents"]}
    chunk_map = {c["chunk_id"]: c for c in index["chunks"]}
    check_by_id = {r["claim_id"]: r for r in check["results"]}
    for q in answers.get("questions", []):
        plan = q.get("question_plan") or plan_question(
            q.get("question", ""), index)
        plan["question"] = q.get("question", "")
        q["question_plan"] = {k: v for k, v in plan.items()
                              if k != "question"}
        # Enrich citations with locators.
        for cl in q.get("claims", []):
            for cite in cl.get("citations", []):
                if isinstance(cite, dict) and cite.get("chunk_id"):
                    chunk = chunk_map.get(cite["chunk_id"])
                    if chunk is not None and not cite.get("locator"):
                        cite["locator"] = chunk.get("locator")
                    if cl.get("answer_value") is None and chunk is not None:
                        vals = extract_answer_values(
                            cite.get("quote") or chunk["text"],
                            detect_slot(q.get("question", "")))
                        if vals:
                            cl["answer_value"] = vals[0]["value"]
                            if vals[0].get("unit"):
                                cl["answer_unit"] = vals[0]["unit"]
        # Assign legacy claims (no aspect_id) to aspects by concept
        # overlap with claim text + cited passages; synthesized
        # comparison claims cover every aspect they cite operands for.
        for cl in q.get("claims", []):
            if cl.get("aspect_id"):
                continue
            cited_text = " ".join(
                chunk_map[cite["chunk_id"]]["text"]
                for cite in cl.get("citations", [])
                if isinstance(cite, dict)
                and cite.get("chunk_id") in chunk_map)
            claim_text = (cl.get("text", "") + " " + cited_text).lower()
            best_aid, best_score = None, -1
            for aspect in plan["aspects"]:
                score = sum(1 for c in query_concepts(aspect["aspect"])
                            if any(f in claim_text for f in c["forms"]))
                if score > best_score:
                    best_aid, best_score = aspect["aspect_id"], score
            cl["aspect_id"] = best_aid or "A1"
        # Aspect statuses from supported claims.
        aspects = []
        for aspect in plan["aspects"]:
            aid = aspect["aspect_id"]
            aclaims = [c for c in q.get("claims", [])
                       if c.get("aspect_id") == aid
                       or c.get("layer") == "synthesized"]
            if not aclaims and len(plan["aspects"]) == 1:
                aclaims = q.get("claims", [])
            supported = [c for c in aclaims
                         if check_by_id.get(c.get("claim_id"), {}).get(
                             "verdict") == "supported"]
            existing = next((a for a in q.get("aspect_results", [])
                             if a.get("aspect_id") == aid), {})
            supported_settling = [c for c in supported
                                  if c.get("evidence", {}).get(
                                      "settling") is True
                                  or c.get("governing")]
            if q.get("verdict") == "not_in_kb":
                # A supported absence claim evidences absence; it
                # does not settle the requested slot.
                status = "absent"
            elif q.get("verdict") == "conflicting_evidence":
                status = "conflicting"
            elif existing.get("status") == "conflicting" and \
                    q.get("verdict") == "conflicting_evidence":
                status = "conflicting"
            elif existing.get("status") in ("absent", "weak", "missing") \
                    and not supported_settling:
                # Checker presence alone does not settle a slot the
                # draft judged absent/weak (e.g. polarity failure).
                status = existing["status"]
            elif supported and q.get("verdict") in ("answered",
                                                    "partially_answered"):
                status = "settled"
            elif existing.get("status"):
                status = existing["status"]
            elif supported:
                status = "settled"
            else:
                status = "missing"
            aspects.append({**existing, "aspect_id": aid,
                            "aspect": aspect["aspect"],
                            "slot": aspect["slot"], "status": status,
                            "best_coverage": existing.get(
                                "best_coverage", 1.0 if supported else 0.0),
                            "nearest_evidence": existing.get(
                                "nearest_evidence", []),
                            "linked_conflicts": existing.get(
                                "linked_conflicts", []),
                            "searches_attempted": existing.get(
                                "searches_attempted", [])})
        q["aspect_results"] = aspects
        # Derived fields are always rebuilt from current claims so
        # a repair that drops a claim cannot leave a stale direct
        # answer citing a vanished number.
        q["answer_sentences"] = _build_answer_sentences(q)
        q["direct_answer"] = _direct_answer_text(q)
    generate_follow_ups(index, answers, conflicts)
    return answers


def confidence_basis(question, check_by_id, docs):
    """Written grading rules with an auditable basis (v4).

    high   answered, every aspect settled, every claim supported,
           and independent sources agree on a value/proposition (or
           settle distinct aspects of a multi-hop answer)
    medium answered, every claim supported, single source or an
           adjudicated conflict with explicit warrant
    low    partially answered, any inferred/partially-supported
           claim, unresolved conflict, or relevant coverage gap
    none   not in knowledge base
    """
    verdict = question.get("verdict", "")
    basis = []
    if verdict == "not_in_kb":
        return "none", ["verdict is not_in_kb: no settling evidence"]
    claims = question.get("claims", [])
    if verdict == "conflicting_evidence":
        return "low", ["unresolved conflicting evidence"]
    if verdict != "answered" or not claims:
        return "low", ["not fully answered or no claims"]
    bases = set()
    values_by_base = {}
    for cl in claims:
        r = check_by_id.get(cl.get("claim_id"), {})
        if r.get("verdict") != "supported":
            return "low", [f"claim {cl.get('claim_id')} is not supported"]
        if cl.get("layer") == "inferred":
            return "low", [f"claim {cl.get('claim_id')} is inferred"]
        for c in cl.get("citations", []):
            cid = c["chunk_id"] if isinstance(c, dict) else c
            doc_id = cid.split("#")[0]
            base = docs.get(doc_id, {}).get("base_name", doc_id)
            bases.add(base)
            if cl.get("answer_value") is not None:
                values_by_base.setdefault(base, set()).add(
                    str(cl["answer_value"]))
    aspects = question.get("aspect_results", [])
    if aspects and any(a.get("status") != "settled" for a in aspects):
        return "low", ["not every aspect is settled"]
    if question.get("retrieval", {}).get("unreadable_relevant"):
        return "low", ["relevant unreadable files limit coverage"]
    agreement = False
    all_values = [v for vals in values_by_base.values() for v in vals]
    if len(values_by_base) >= 2 and all_values:
        agreement = len(set(all_values)) == 1
    multi_hop = len(aspects) > 1 and len(bases) >= 2
    synthesized = any(c.get("layer") == "synthesized" for c in claims)
    if len(bases) >= 2 and (agreement or multi_hop or synthesized):
        basis.append(f"{len(bases)} independent base documents support "
                     f"the answer")
        if agreement:
            basis.append("independent sources agree on the answer value")
        if multi_hop:
            basis.append("distinct aspects settled by distinct sources")
        if synthesized:
            basis.append("comparison operands each cited and recomputed")
        return "high", basis
    basis.append("single independent source" if len(bases) <= 1 else
                 "multiple sources without same-value agreement")
    if question.get("adjudication"):
        basis.append("conflict adjudicated on textual warrant")
    return "medium", basis


def compute_confidence(question, check_by_id, docs):
    grade, _basis = confidence_basis(question, check_by_id, docs)
    return grade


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
    # v4 aspect + direct-answer gates (derived for legacy records in
    # finalize before validation).
    aspects = question.get("aspect_results", [])
    if aspects:
        settled = [a for a in aspects if a.get("status") == "settled"]
        if verdict == "answered" and len(settled) != len(aspects):
            fails.append(f"{qid}: answered but aspect(s) "
                         f"{[a['aspect_id'] for a in aspects if a.get('status') != 'settled']} "
                         f"are not settled")
        if verdict == "partially_answered" and not settled:
            fails.append(f"{qid}: partially_answered but no aspect settled")
        if verdict == "not_in_kb" and settled:
            fails.append(f"{qid}: not_in_kb but aspect(s) "
                         f"{[a['aspect_id'] for a in settled]} settled")
    direct = question.get("direct_answer", "")
    if claims and verdict in ("answered", "partially_answered",
                              "conflicting_evidence"):
        if not direct.strip():
            fails.append(f"{qid}: direct_answer is empty")
        else:
            claim_nums = set()
            for c in claims:
                claim_nums |= claim_numbers(c.get("text", ""))
                if c.get("answer_value") is not None:
                    claim_nums.add(str(c["answer_value"]))
                r = check_by_id.get(c.get("claim_id"), {})
                claim_nums |= set(r.get("computed_numbers", []))
                claim_nums |= set(r.get("claim_numbers", []))
            direct_nums = claim_numbers(direct)
            # Aspect labels in the direct answer may carry question
            # numbers; only flag numbers absent from claims AND
            # question text.
            allowed = claim_nums | claim_numbers(question.get("question", ""))
            stray = sorted(direct_nums - allowed)
            if stray:
                fails.append(f"{qid}: direct_answer carries number(s) "
                             f"{stray} not present in claims")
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
                       if _concept_matched(c, ftoks,
                                           f["snippet"].lower())]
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
        lines.append(f"- Confidence: **{q.get('confidence', '')}**"
                     + (f" ({'; '.join(q.get('confidence_basis', []))})"
                        if q.get("confidence_basis") else ""))
        lines.append(f"- Uncertainty: {q.get('uncertainty', 'none')}")
        if q.get("direct_answer"):
            lines.append(f"- Direct answer: {q['direct_answer']}")
        for a in q.get("aspect_results", []):
            lines.append(f"- Aspect {a.get('aspect_id')} "
                         f"[{a.get('slot')}]: {a.get('status')} — "
                         f"{a.get('aspect')}")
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
        for fu in q.get("follow_up_suggestions", []):
            lines.append(f"- Follow-up ({fu.get('basis')}): "
                         f"{fu.get('suggestion')}")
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
    lines.append("## Baseline comparison (same-input ablation)")
    lines.append("")
    lines.append("`baseline-comparison.json` compares a naive BM25 "
                 "top-coverage baseline (all versions, duplicates "
                 "included, no slot/stage/version/conflict/absence "
                 "gates) with this pipeline on the same input. It is "
                 "internal gain evidence, not a platform score.")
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
    (("direct_answer", "direct answer", "直接答案"), "direct_answers"),
    (("follow_up", "followup", "follow-up", "追问", "后续问题"),
     "follow_up_suggestions"),
    (("baseline", "ablation", "对照", "增益", "基线", "消融"),
     "baseline_comparison"),
    (("change_record", "change record", "变更记录", "修改记录"),
     "change_records"),
    (("aspect", "方面", "子问题"), "aspect_coverage"),
    (("question_plan", "question plan", "问题计划"), "question_plan"),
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
    (("source", "来源", "出处"), "sources"),
    (("evidence", "provenance", "证据"), "evidence"),
    (("status", "状态"), "status"),
    (("case",), "case_id"),
    (("哈希", "hash", "校验和", "checksum"), "kb_index"),
    (("权限", "permission", "access_control"), "kb_index"),
    (("置信", "confidence"), "confidence"),
    (("召回", "recall"), "retrieval"),
    (("定位", "回链", "locator", "backlink", "坐标"), "evidence"),
    (("文件类型", "file_type", "file type"), "metadata"),
    (("知识结构", "knowledge_structure", "knowledge structure",
      "层级", "hierarchy", "结构"), "kb_index"),
    (("交接", "handoff"), "kb_index"),
    (("审计", "audit"), "operations"),
    (("摘要", "summary", "结论", "conclusion"), "direct_answers"),
    (("完整性", "completeness"), "aspect_coverage"),
    (("可核验", "verifiab"), "citation_check"),
    (("资料",), "kb_index"),
    (("建议", "recommendation"), "follow_up_suggestions"),
]


_GENERIC_FIELD_TOKENS = {"id", "name", "field", "value", "info", "data",
                         "detail", "details", "list", "summary"}


def _field_tokens(name):
    # Split camelCase ("directAnswers") before tokenizing so token
    # overlap sees the same words as snake_case keys.
    spaced = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", name)
    spaced = re.sub(r"(?<=[A-Z])(?=[A-Z][a-z])", " ", spaced)
    low = spaced.lower()
    toks = set(re.split(r"[^a-z0-9]+", low)) - {""} - _GENERIC_FIELD_TOKENS
    for run in CJK_RE.findall(name):
        toks.update(run[i:i + 2] for i in range(len(run) - 1))
        toks.update(run)
    return toks


def _squash_field(name):
    return re.sub(r"[^a-z0-9一-鿿]", "", (name or "").lower())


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
        if target is None or target not in values:
            # Squash tier: separator-insensitive match so camelCase
            # ("directAnswers") and mixed forms hit snake_case
            # needles ("direct_answer"). Also runs when the alias
            # tier matched a generic needle ("answer" inside
            # "directAnswers") whose key is absent from the pool.
            fsq = _squash_field(field)
            for needles, key in FIELD_ALIASES:
                for n in needles:
                    nsq = _squash_field(n)
                    if nsq and nsq in fsq and len(nsq) > best_len:
                        target, best_len = key, len(nsq)
            for key in values:
                if _squash_field(key) == fsq and fsq:
                    target = key
                    break
        if target is None or target not in values:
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
                                  if _concept_matched(
                                      c, ftoks, f["snippet"].lower())]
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
                        plan = q.get("question_plan") or plan_question(
                            q.get("question", ""), index)
                        settled_any = False
                        for cand in conflicts.get("conflict_candidates",
                                                  []):
                            if qnums & set(cand["distinct_values"]):
                                settled, _gov, warrant, _sides = \
                                    _adjudicate_conflict(cand, plan, docs)
                                if settled:
                                    settled_any = True
                                    q["adjudication"] = warrant
                        if settled_any:
                            repairs.append(
                                f"{qid}: one-sided conflict repaired "
                                f"with counter-side; adjudication "
                                f"warrant keeps verdict answered")
                        else:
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
    final_check = check_claims(index, flatten_claims(answers), min_overlap)
    _refresh_answer_derivations(index, answers, conflicts, final_check)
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
    if not answers_missing:
        _refresh_answer_derivations(index, answers, conflicts, check)
        claims = flatten_claims(answers)
        check = check_claims(index, claims, args.min_overlap)
    check_by_id = {r["claim_id"]: r for r in check["results"]}
    gate_fails = []
    for q in answers.get("questions", []):
        grade, basis = confidence_basis(q, check_by_id, docs)
        q["confidence"] = grade
        q["confidence_basis"] = basis
        if q.get("draft"):
            q["review_status"] = q.get("review_status",
                                       "pending_agent_review")
        gate_fails.extend(validate_question(
            q, check_by_id, qa_log.get("searches", []), conflicts, docs))
    baseline_comparison = build_baseline_comparison(
        index, answers, conflicts, check)
    follow_up_suggestions = generate_follow_ups(index, answers, conflicts)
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
                              "locator": cite.get("locator"),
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
    aspect_coverage = {
        "aspects_total": sum(len(q.get("aspect_results", []))
                             for q in answers.get("questions", [])),
        "aspects_settled": sum(
            1 for q in answers.get("questions", [])
            for a in q.get("aspect_results", [])
            if a.get("status") == "settled"),
        "per_question": [{
            "question_id": q.get("question_id"),
            "aspects": [{"aspect_id": a.get("aspect_id"),
                         "aspect": a.get("aspect"),
                         "slot": a.get("slot"),
                         "status": a.get("status")}
                        for a in q.get("aspect_results", [])],
        } for q in answers.get("questions", [])],
    }
    values = {
        "case_id": case["case_id"],
        "answers": answers.get("questions", []),
        "direct_answers": [{
            "question_id": q.get("question_id"),
            "direct_answer": q.get("direct_answer", ""),
            "answer_sentences": q.get("answer_sentences", []),
        } for q in answers.get("questions", [])],
        "sources": evidence_table,
        "change_records": change_records,
        "baseline_comparison": baseline_comparison,
        "follow_up_suggestions": follow_up_suggestions,
        "aspect_coverage": aspect_coverage,
        "question_plan": [{
            "question_id": q.get("question_id"),
            "plan": q.get("question_plan", {}),
        } for q in answers.get("questions", [])],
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
            "aspect_coverage": aspect_coverage,
            "baseline_comparison": baseline_comparison["aggregate"],
            "follow_up_suggestions": follow_up_suggestions,
            "artifacts": ["answers.md", "kb-index.json", "qa-log.json",
                          "citation-check.json", "conflicts.json",
                          "baseline-comparison.json"],
        },
        "uncertainties": uncertainties,
        "status": status,
        "confidence": [{
            "question_id": q.get("question_id"),
            "verdict": q.get("verdict"),
            "confidence": q.get("confidence"),
            "confidence_basis": q.get("confidence_basis", []),
        } for q in answers.get("questions", [])],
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
    # Runtime-contract standard keys (present regardless of contract).
    result.setdefault("answers", values["answers"])
    result["sources"] = values["sources"]
    result["change_records"] = change_records
    result["operations"] = values["operations"]
    result["baseline_comparison"] = baseline_comparison
    result["follow_up_suggestions"] = follow_up_suggestions
    result["aspect_coverage"] = aspect_coverage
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
        write_json(os.path.join(args.out_dir, "baseline-comparison.json"),
                   baseline_comparison)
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
        # v4 gates: direct answers, aspects, locators, follow-ups,
        # baseline artifact, operations.
        direct_fails = []
        for q in answers.get("questions", []):
            if q.get("claims") and q.get("verdict") in (
                    "answered", "partially_answered",
                    "conflicting_evidence") and not (
                    q.get("direct_answer") or "").strip():
                direct_fails.append(q.get("question_id"))
        record("direct_answers_present", not direct_fails,
               f"missing: {direct_fails}")
        aspect_fails = [q.get("question_id")
                        for q in answers.get("questions", [])
                        if not q.get("aspect_results")]
        record("aspect_results_present", not aspect_fails,
               f"missing: {aspect_fails}")
        locator_fails = []
        for q in answers.get("questions", []):
            for cl in q.get("claims", []):
                for cite in cl.get("citations", []):
                    if isinstance(cite, dict) and not cite.get("locator"):
                        locator_fails.append(cl.get("claim_id"))
        record("citation_locators_present", not locator_fails,
               f"missing: {locator_fails}")
        follow_fails = [q.get("question_id")
                        for q in answers.get("questions", [])
                        if q.get("verdict") in ("not_in_kb",
                                                "partially_answered",
                                                "conflicting_evidence")
                        and not q.get("follow_up_suggestions")]
        record("followups_for_unresolved", not follow_fails,
               f"missing: {follow_fails}")
        baseline_ok = os.path.exists(
            os.path.join(out, "baseline-comparison.json"))
        record("baseline_comparison_present", baseline_ok)
        classified = index.get("input_classification", [])
        needs_ops = any(c.get("role") in ("recovery_input",
                                          "alias_decisions")
                        for c in classified)
        record("operations_recorded",
               (not needs_ops) or bool(index.get("recovery_operations")),
               "recovery/alias inputs classified but no operations "
               "recorded" if needs_ops else "")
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
