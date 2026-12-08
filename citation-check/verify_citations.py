#!/usr/bin/env python3
"""Driver for citation & fact verification, v3 (stdlib only).

Design (v3): the script does the whole mechanical pass itself.
`init` discovers the inputs, extracts claim candidates, runs the
citation-integrity audit, inventories the provided sources, and
mechanically judges EVERY claim (number recomputation, quotation
verbatim search, p/CI coherence, direction/scope/strength signal
checks against the cited source text). Every claim leaves `init`
with a verdict — final where the mechanical evidence decides it,
provisional (with confidence + named confirmation evidence) where
semantic judgment remains. The replay agent only reviews the
provisional items listed in review_checklist.md and records any
disagreement in overrides.json; `build` merges overrides, enforces
the verdict gates, fills the output contract, and writes the
artifact set. No step depends on shell variables or on the agent
hand-writing ledger JSON.

Subcommands:
  init    --input-dir /input --out-dir /app/output [--work-dir /app/work]
          Full mechanical pre-run: discover inputs -> extract ->
          audit -> source inventory -> mechanical judgment ->
          ledger.json + review_checklist.md + provisional artifacts.
  extract --manuscript <file> --out <claims_draft.json>   (v2 compat)
  audit   --manuscript <file> [--refs <file>] --out <audit.json> (v2 compat)
  build   --case <case.json> --ledger <ledger.json>
          [--overrides <overrides.json>] [--audit <audit.json>]
          [--claims <claims_draft.json>] --out-dir /app/output
          Merge overrides, fill any verdict-less rows mechanically,
          enforce gates, fill contract, write artifacts. Any
          failure still writes a field-complete partial set.
  verify  --out-dir /app/output [--case <case.json>]
          Independent recomputation. Exit 0 = PASS, 1 = FAIL.

Verdict taxonomy (exactly one per claim):
  supported / partially_supported / unsupported / contradicted /
  unverifiable_from_provided_sources. Every verdict carries
  verdict_basis (mechanical | agent_confirmed | agent_override),
  confidence, evidence anchors, and — when provisional — the
  confirmation evidence that would settle it.

Honest limits: mechanical support judgment is evidence search
(number/quote/direction/scope/strength signals over the provided
source text), not semantic proof. Provisional verdicts disclose
their basis and best-match scores so a second reviewer can
re-check or overturn them; the review step exists for exactly
that. Nothing is judged from memory of the literature: absent
material yields unverifiable with the missing material named.
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import zlib

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import citation_audit as ca

VERDICTS = ["supported", "partially_supported", "unsupported",
            "contradicted", "unverifiable_from_provided_sources"]
SEVERITIES = ["S1", "S2", "S3", "S4"]
COVERAGE_CLASSES = ["factual_verification", "citation_support",
                    "method_design", "statistical_reporting",
                    "argument_chain", "academic_norms"]
DOI_RE = re.compile(r"10\.\d{4,9}/[^\s\"'<>)\]]+")

ATTRIBUTION = ["showed", "shows", "demonstrated", "demonstrates", "proved",
               "proves", "found", "reported", "reports", "revealed",
               "表明", "证明", "发现", "报道", "证实", "指出"]
CAUSAL = ["reduces", "reduced", "improves", "improved", "causes", "caused",
          "leads to", "led to", "increases", "increased", "decreases",
          "decreased", "prevents", "降低", "提高", "导致", "引起", "改善",
          "减少", "增加", "预防"]
SUPERLATIVE = ["first", "largest", "only", "highest", "lowest", "best",
               "首次", "最大", "唯一", "最高", "最低", "首个"]
SIGNIFICANCE = ["significant", "significantly", "显著"]
NARRATIVE = re.compile(
    r"(?<![(\w])([A-Z][A-Za-z'’\-]+|[\u4e00-\u9fff]{2,4})"
    r"(?:\s+et al\.?|等)?\s*\(((?:19|20)\d{2})\)")

# Direction polarity lexicons (outcome-relative sign of change).
DIR_POS = ["increase", "increased", "increases", "improve", "improved",
           "improves", "enhance", "enhanced", "raise", "raised", "higher",
           "more", "longer", "greater", "elevated", "rose", "rise",
           "提高", "增加", "改善", "升高", "延长", "更多"]
DIR_NEG = ["decrease", "decreased", "decreases", "reduce", "reduced",
           "reduces", "lower", "lowered", "less", "shorter", "decline",
           "declined", "worsen", "worsened", "fell", "drop", "dropped",
           "降低", "减少", "下降", "缩短", "更少", "恶化"]
POPULATIONS = {
    "adolescents": ["adolescent", "teenager", "teen ", "青少年"],
    "children": ["children", "child ", "儿童", "幼儿"],
    "adults": ["adult", "成人", "成年人"],
    "elderly": ["elderly", "older adult", "老年"],
    "patients": ["patient", "患者", "病人"],
    "students": ["student", "学生"],
    "girls": ["girl", "女生", "女孩"],
    "boys": ["boy", "男生", "男孩"],
    "women": ["women", "woman", "女性", "妇女"],
    "men": [" men ", " man ", "男性"],
}
DESIGN_OBSERVATIONAL = ["observational", "cross-sectional", "cross sectional",
                        "association", "associated with", "correlat",
                        "should not be read as", "not establish",
                        "观察性", "横断面", "相关性", "不能推断因果"]
DESIGN_CAUSAL_OK = ["randomized", "randomised", "rct", "trial", "experiment",
                    "crossover", "随机", "试验", "实验"]
NORM_SIGNALS = {
    "ethics": ["ethics", "ethical approval", "irb", "伦理"],
    "funding": ["funding", "funded by", "grant", "基金", "资助"],
    "conflict": ["conflict of interest", "competing interest", "利益冲突"],
    "data_availability": ["data availability", "data available",
                          "数据可用", "数据共享"],
}
STOPWORDS = set(
    "the a an and or of to in on for with by from at as is are was were be "
    "been being that this these those it its we our their they than then "
    "into over under between among per vs versus et al study studies "
    "result results found show shows using used use based".split())


def load_json(path, default=None):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def write_json(path, obj):
    with open(path, "w", encoding="utf-8") as f:
        f.write(json.dumps(obj, ensure_ascii=False, indent=2) + "\n")


def case_contract(case):
    if not isinstance(case, dict):
        return "unknown", []
    case_id = case.get("case_id") or case.get("id") or "unknown"
    oc = case.get("output_contract") or case.get("output_fields") or []
    fields = []
    if isinstance(oc, dict):
        fields = list(oc.keys())
    elif isinstance(oc, list):
        for item in oc:
            if isinstance(item, str):
                fields.append(item)
            elif isinstance(item, dict):
                name = item.get("name") or item.get("field") or item.get("key")
                if name:
                    fields.append(name)
    return case_id, fields


# ---------------------------------------------------------------- text utils

def split_sentences(text):
    protected = re.sub(r"(\d)\.(\d)", r"\1<DEC>\2", text)
    parts = re.split(r"(?<=[.!?。！？])\s+", protected)
    return [p.replace("<DEC>", ".").strip() for p in parts if p.strip()]


def content_tokens(text):
    toks = [t for t in re.findall(r"[a-z0-9]+", text.lower())
            if t not in STOPWORDS and len(t) > 1]
    toks += [text[i:i + 2] for i in range(len(text) - 1)
             if "\u4e00" <= text[i] <= "\u9fff"
             and "\u4e00" <= text[i + 1] <= "\u9fff"]
    return toks


def token_overlap(a_text, b_text):
    a, b = set(content_tokens(a_text)), set(content_tokens(b_text))
    if not a:
        return 0.0
    return len(a & b) / len(a)


def norm_ws(text):
    return re.sub(r"\s+", " ", text.lower()).strip()


def polarity(text):
    low = " " + text.lower() + " "
    # "more/less than" marks a comparison threshold, not the
    # direction of the outcome; strip it before counting.
    low = re.sub(r"\b(more|less)\s+than\b", " ", low)
    pos = sum(1 for w in DIR_POS if w in low)
    neg = sum(1 for w in DIR_NEG if w in low)
    if pos > neg:
        return 1
    if neg > pos:
        return -1
    return 0


def populations_in(text):
    low = " " + text.lower() + " "
    return {k for k, words in POPULATIONS.items()
            if any(w in low for w in words)}


def excluded_populations(text):
    """Populations the source explicitly did NOT study."""
    low = text.lower()
    out = set()
    for k, words in POPULATIONS.items():
        for w in words:
            w = w.strip()
            if re.search(r"(not|no|never|without|未|没有|未曾)[^.。]{0,50}"
                         + re.escape(w), low) or \
               re.search(re.escape(w) + r"[^.。]{0,30}"
                         r"(not studied|not included|excluded|未研究|未纳入)",
                         low):
                out.add(k)
    return out


def age_range(text):
    m = re.search(r"aged?\s*(\d{1,3})\s*[-–—]\s*(\d{1,3})", text.lower())
    if m:
        return int(m.group(1)), int(m.group(2))
    m = re.search(r"(\d{1,3})\s*[-–—]\s*(\d{1,3})\s*岁", text)
    if m:
        return int(m.group(1)), int(m.group(2))
    return None


def extract_pdf_text(path):
    """Best-effort PDF text: pdftotext if present, else zlib streams."""
    if shutil.which("pdftotext"):
        try:
            out = subprocess.run(["pdftotext", "-layout", path, "-"],
                                 capture_output=True, text=True, timeout=60)
            if out.returncode == 0 and len(out.stdout.strip()) > 200:
                return out.stdout, "pdftotext"
        except Exception:
            pass
    try:
        raw = open(path, "rb").read()
    except Exception:
        return "", "unreadable"
    texts = []
    for m in re.finditer(rb"stream\r?\n(.*?)endstream", raw, re.S):
        data = m.group(1)
        try:
            data = zlib.decompress(data)
        except Exception:
            continue
        for tm in re.finditer(rb"\((?:\\.|[^\\()])*\)\s*Tj", data):
            s = tm.group(0)
            inner = s[1:s.rfind(b")")]
            texts.append(inner.decode("latin-1", "replace"))
        for tm in re.finditer(rb"\[(.*?)\]\s*TJ", data, re.S):
            parts = re.findall(rb"\((?:\\.|[^\\()])*\)", tm.group(1))
            texts.append("".join(
                p[1:-1].decode("latin-1", "replace") for p in parts))
    text = " ".join(texts)
    text = text.replace("\\(", "(").replace("\\)", ")").replace("\\\\", "\\")
    return text, "zlib-stream-fallback"


def read_text_file(path):
    low = path.lower()
    if low.endswith(".pdf"):
        return extract_pdf_text(path)
    for enc in ("utf-8", "gb18030", "latin-1"):
        try:
            with open(path, encoding=enc) as f:
                return f.read(), enc
        except Exception:
            continue
    return "", "unreadable"


# ---------------------------------------------------------------- discovery

TEXT_EXTS = (".md", ".txt", ".json", ".csv", ".tsv", ".pdf", ".tex")


def discover_inputs(input_dir):
    """Return dict: case, task_text, manuscript{path,text,method},
    source_chunks[{label,text,origin}], notes[]."""
    notes = []
    files = []
    for root, _dirs, names in os.walk(input_dir):
        for name in sorted(names):
            path = os.path.join(root, name)
            if name.lower().endswith(TEXT_EXTS):
                files.append(path)
    case = {}
    case_path = os.path.join(input_dir, "case.json")
    if os.path.exists(case_path):
        case = load_json(case_path, {}) or {}
    task_text = ""
    task_path = os.path.join(input_dir, "task.md")
    if os.path.exists(task_path):
        task_text, _ = read_text_file(task_path)

    candidates = []
    for path in files:
        base = os.path.basename(path).lower()
        if base in ("case.json", "task.md"):
            continue
        text, method = read_text_file(path)
        if not text.strip():
            notes.append(f"{os.path.basename(path)}: no extractable text "
                         f"({method}); recorded as unparseable material")
            candidates.append({"path": path, "text": "", "method": method})
            continue
        candidates.append({"path": path, "text": text, "method": method})

    def manuscript_score(c):
        base = os.path.basename(c["path"]).lower()
        score = 0
        if any(k in base for k in ("manuscript", "paper", "draft", "稿件",
                                   "论文", "article")):
            score += 10
        if any(k in base for k in ("source", "excerpt", "reference_text",
                                   "sources", "原文", "来源")):
            score -= 10
        body, refs = ca.split_refs(c["text"])
        if refs:
            score += 5
        numeric, ay = ca.find_markers(body)
        score += min(len(numeric) + len(ay), 20)
        score += min(len(c["text"]) // 4000, 5)
        return score

    manuscript = None
    if candidates:
        manuscript = max(candidates, key=manuscript_score)
        if manuscript_score(manuscript) <= 0 and len(candidates) > 1:
            notes.append("manuscript identification by marker density "
                         "was weak; largest marker-bearing file used")
    source_chunks = []
    for c in candidates:
        if manuscript is not None and c["path"] == manuscript["path"]:
            continue
        if not c["text"].strip():
            continue
        # split combined excerpt files into per-source chunks
        parts = re.split(r"(?m)^#{1,3}\s+(SRC-\d+|Source\s+\d+|来源\s*\d+)\b",
                         c["text"])
        if len(parts) > 2:
            for i in range(1, len(parts), 2):
                label = parts[i].strip()
                body = parts[i + 1] if i + 1 < len(parts) else ""
                # keep the heading line tail (title etc.) with the chunk
                source_chunks.append({
                    "label": label,
                    "text": (label + body).strip(),
                    "origin": os.path.basename(c["path"])})
        else:
            source_chunks.append({
                "label": os.path.basename(c["path"]),
                "text": c["text"],
                "origin": os.path.basename(c["path"])})
    return {"case": case, "task_text": task_text,
            "manuscript": manuscript, "source_chunks": source_chunks,
            "notes": notes}


# ---------------------------------------------------------------- sources

def chunk_sentences(text):
    """Sentences with paragraph anchors for a source chunk."""
    out = []
    paras = [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]
    for pi, para in enumerate(paras, 1):
        clean = re.sub(r"^#{1,6}\s+", "", para.replace("\n", " "))
        for si, sent in enumerate(split_sentences(clean), 1):
            out.append({"text": sent, "anchor_suffix": f"¶{pi} S{si}"})
    return out


def build_sources(entries, chunks):
    """Match bibliography entries to provided source chunks."""
    sources = []
    used_chunks = set()
    for idx, e in enumerate(entries, 1):
        sid = f"SRC-{idx:02d}"
        best, best_score = None, 0.0
        for ci, ch in enumerate(chunks):
            if ci in used_chunks:
                continue
            head = ch["text"][:600]
            score = 0.0
            if e["number"] is not None and re.search(
                    r"\[\s*" + re.escape(e["number"]) + r"\s*\]", head):
                score += 3.0
            label_num = re.search(r"(\d+)", ch["label"])
            if (label_num and e["number"] is not None
                    and int(label_num.group(1)) == int(e["number"])):
                score += 2.0
            if e["surname"] and e["surname"].lower() in head.lower():
                score += 2.0
            if e["year"] and e["year"] in head:
                score += 1.0
            score += token_overlap(e["text"], head) * 2.0
            if score > best_score:
                best, best_score = ci, score
        src = {"source_id": sid,
               "bibliography_key": (f"[{e['number']}]" if e["number"]
                                    else e["key"]),
               "entry_text": e["text"],
               "surname": e["surname"], "year": e["year"]}
        if best is not None and best_score >= 2.0:
            used_chunks.add(best)
            ch = chunks[best]
            text = ch["text"]
            low = text.lower()
            if "abstract only" in low[:600] or "abstract-only" in low[:600]:
                abstract_only = True
            elif "full text" in low[:600] or "full-text" in low[:600]:
                abstract_only = False
            else:
                abstract_only = ("abstract" in low[:400]
                                 and len(text) < 2500) or len(text) < 700
            src["material_available"] = ("abstract_only" if abstract_only
                                         else "full_text")
            src["existence_status"] = "confirmed_in_provided_material"
            src["status_evidence_anchor"] = (
                f"{sid} material in {ch['origin']} (chunk '{ch['label']}')")
            src["material_origin"] = ch["origin"]
            src["text"] = text
            src["sentences"] = chunk_sentences(text)
            # bibliographic match vs chunk head
            head = text[:800]
            bm = {}
            bm["authors"] = ("match" if e["surname"]
                             and e["surname"].lower() in head.lower()
                             else "not_checked")
            bm["year"] = ("match" if e["year"] and e["year"] in head
                          else "not_checked")
            title_tokens = [t for t in content_tokens(e["text"])
                            if not t.isdigit()]
            bm["title"] = ("match" if title_tokens and
                           token_overlap(e["text"], head) >= 0.3
                           else "not_checked")
            bm["venue"] = "not_checked"
            dois_e = DOI_RE.findall(e["text"])
            dois_c = DOI_RE.findall(text)
            bm["doi"] = ("match" if dois_e and dois_e[0].rstrip(".,;")
                         in [d.rstrip(".,;") for d in dois_c]
                         else "not_checked")
            src["bibliographic_match"] = bm
            if any(k in low for k in ("retracted", "retraction", "撤稿")):
                src["version_status"] = "retracted"
            elif any(k in low for k in ("preprint", "biorxiv", "medrxiv",
                                        "arxiv", "预印本")):
                src["version_status"] = "preprint"
            elif any(k in low for k in ("correction", "erratum", "更正")):
                src["version_status"] = "corrected"
            else:
                src["version_status"] = "published"
            yrs = [int(y) for y in re.findall(r"\b((?:19|20)\d{2})\b", text)]
            yrs = [y for y in yrs if y <= 2030]
            if len(yrs) >= 2:
                src["data_period"] = {"start_year": min(yrs),
                                      "end_year": max(yrs)}
        else:
            src["material_available"] = "not_provided"
            src["existence_status"] = "bibliographic_entry_only"
            src["status_evidence_anchor"] = (
                "bibliography entry present; no source material provided")
            src["bibliographic_match"] = {
                "authors": "not_checked", "year": "not_checked",
                "title": "not_checked", "venue": "not_checked",
                "doi": "not_checked"}
            src["version_status"] = "unknown"
            src["text"] = ""
            src["sentences"] = []
        sources.append(src)
    return sources


def entry_for_marker(marker, entries):
    m = re.match(r"\[(\d+)\]$", marker)
    if m:
        for e in entries:
            if e["number"] == m.group(1):
                return e
        return None
    m = re.match(r"\((.+),\s*((?:19|20)\d{2})\)$", marker)
    if m:
        surname, year = m.group(1).lower(), m.group(2)
        for e in entries:
            if e["surname"] and e["surname"].lower() == surname \
                    and year in e["years"]:
                return e
        return None
    return None


# ---------------------------------------------------------------- extract

def extract_claims(text):
    body, _refs = ca.split_refs(text)
    sections = []
    current = {"title": "(preamble)", "paragraphs": []}
    sections.append(current)
    para = []
    for line in body.splitlines():
        m = re.match(r"^#{1,6}\s+(.*)$", line.strip())
        if m:
            if para:
                current["paragraphs"].append(" ".join(para))
                para = []
            current = {"title": m.group(1).strip(), "paragraphs": []}
            sections.append(current)
        elif line.strip():
            para.append(line.strip())
        else:
            if para:
                current["paragraphs"].append(" ".join(para))
                para = []
    if para:
        current["paragraphs"].append(" ".join(para))

    claims = []
    total_sentences = 0
    for sec in sections:
        for pi, ptext in enumerate(sec["paragraphs"], 1):
            for si, sent in enumerate(split_sentences(ptext), 1):
                total_sentences += 1
                markers = []
                for m in ca.NUMERIC_MARKER.finditer(sent):
                    markers.extend("[" + k + "]"
                                   for k in ca.expand_numeric(m.group(1)))
                for m in ca.AUTHOR_YEAR.finditer(sent):
                    markers.append(f"({m.group(1)}, {m.group(2)})")
                for m in NARRATIVE.finditer(sent):
                    mk = f"({m.group(1)}, {m.group(2)})"
                    if mk not in markers:
                        markers.append(mk)
                bare = ca.AUTHOR_YEAR.sub(" ", ca.NUMERIC_MARKER.sub(" ", sent))
                numbers = [n.strip().rstrip(",")
                           for n in ca.NUMBER_TOKEN.findall(bare) if n.strip()]
                numbers = [n for n in numbers
                           if not re.fullmatch(r"(?:19|20)\d{2}", n)]
                low = sent.lower()
                flags = []
                if markers:
                    flags.append("has_marker")
                if numbers:
                    flags.append("has_number")
                if any(w in low for w in ATTRIBUTION):
                    flags.append("attribution_verb")
                if any(w in low for w in CAUSAL):
                    flags.append("causal_verb")
                if any(w in low for w in SUPERLATIVE):
                    flags.append("superlative")
                if any(w in low for w in SIGNIFICANCE):
                    flags.append("significance_wording")
                if flags:
                    claims.append({
                        "claim_id": f"C{len(claims) + 1:03d}",
                        "claim_text": sent,
                        "manuscript_anchor":
                            f"MS §{sec['title']} ¶{pi} S{si}",
                        "section": sec["title"],
                        "markers": markers,
                        "numbers": numbers,
                        "flags": flags,
                        "status": "candidate",
                    })
    return {"total_sentences": total_sentences,
            "candidate_claims": len(claims), "claims": claims}


# ---------------------------------------------------------------- numeric

def parse_number(s):
    if s is None:
        return None
    m = re.search(r"-?\d[\d,]*(?:\.\d+)?", str(s))
    if not m:
        return None
    return float(m.group(0).replace(",", ""))


def decimals_of(s):
    m = re.search(r"\d+\.(\d+)", str(s))
    return len(m.group(1)) if m else 0


def norm_unit(u):
    return re.sub(r"\s+", "", str(u or "").lower())


def check_number(entry):
    """Recompute one number comparison. Returns (result, detail)."""
    claim_v = parse_number(entry.get("claim_value"))
    source_v = parse_number(entry.get("source_value"))
    if claim_v is None or source_v is None:
        return "unverifiable", "claim or source value missing/non-numeric"
    dec = entry.get("rounding_decimals")
    if dec is None:
        dec = decimals_of(entry.get("claim_value"))
    cu, su = norm_unit(entry.get("claim_unit")), norm_unit(entry.get("source_unit"))
    if cu and su and cu != su:
        return "mismatch", f"unit differs: claim '{cu}' vs source '{su}'"
    counts = entry.get("counts") or {}
    num, den = parse_number(counts.get("numerator")), parse_number(counts.get("denominator"))
    if num is not None and den:
        recomputed = 100.0 * num / den
        if round(recomputed, dec) != round(claim_v, dec):
            return ("mismatch",
                    f"percent base: {num:g}/{den:g} = {recomputed:.4g}%, "
                    f"claim says {claim_v:g}%")
        return "match", f"percent recomputed {num:g}/{den:g} = {recomputed:.4g}%"
    if round(source_v, dec) == round(claim_v, dec):
        return "match", f"source {source_v:g} rounds to claim {claim_v:g} at {dec} dp"
    return ("mismatch",
            f"source {source_v:g} does not round to claim {claim_v:g} at {dec} dp")


def check_p_ci(entry):
    """p/CI coherence for a significance assertion. (result, detail)"""
    sig = entry.get("claim_significant")
    if sig is None:
        return "na", "no significance assertion recorded"
    p = parse_number(entry.get("p_value"))
    ci = entry.get("ci") or []
    null_v = parse_number(entry.get("null_value"))
    if null_v is None:
        null_v = 0.0
    evidence = []
    coherent = None
    if p is not None:
        evidence.append(f"p={p:g}")
        coherent = (p < 0.05) == bool(sig)
    if len(ci) == 2:
        lo, hi = parse_number(ci[0]), parse_number(ci[1])
        if lo is not None and hi is not None:
            excludes = hi < null_v or lo > null_v
            evidence.append(f"CI [{lo:g}, {hi:g}] vs null {null_v:g}")
            ci_ok = excludes == bool(sig)
            coherent = ci_ok if coherent is None else (coherent and ci_ok)
    if coherent is None:
        return "unverifiable", "significance asserted but no p or CI recorded"
    if coherent:
        return "match", "significance wording coheres with " + ", ".join(evidence)
    return ("mismatch",
            "significance wording contradicts " + ", ".join(evidence))


def parse_claim_numbers(claim_text):
    """Structured numbers in a claim sentence (value, unit, raw)."""
    bare = ca.AUTHOR_YEAR.sub(" ", ca.NUMERIC_MARKER.sub(" ", claim_text))
    out = []
    for m in re.finditer(
            r"(\d[\d,]*(?:\.\d+)?)\s*(%|min|h|s|days?|weeks?|months?|years?|"
            r"mm|cm|km|mL|mg|kg|g|L|m|倍|天|周|个月|年)?", bare):
        raw = m.group(0).strip()
        val = parse_number(m.group(1))
        if val is None:
            continue
        if re.fullmatch(r"(?:19|20)\d{2}", m.group(1).replace(",", "")):
            continue
        out.append({"claim_value": m.group(1).replace(",", ""),
                    "claim_unit": (m.group(2) or "").strip(),
                    "raw": raw})
    # p-values and n= are handled separately; drop bare p fragments
    return out


def parse_p_ci(claim_text):
    low = claim_text.lower()
    sig = None
    if re.search(r"not significant|non-?significant|no significant|"
                 r"不显著|无显著", low):
        sig = False
    elif "significant" in low or "显著" in low:
        sig = True
    if sig is None:
        return {}
    entry = {"claim_significant": sig}
    m = re.search(r"p\s*[=<]\s*(0?\.\d+)", low)
    if m:
        entry["p_value"] = m.group(1)
    m = re.search(r"ci[^0-9\-]*(-?\d+(?:\.\d+)?)\s*(?:to|,|-|–)\s*"
                  r"(-?\d+(?:\.\d+)?)", low)
    if m:
        entry["ci"] = [m.group(1), m.group(2)]
    return entry


def find_counts(text):
    """'68 of 412' style count pairs in a text."""
    pairs = []
    for m in re.finditer(r"(\d[\d,]*)\s*(?:of|/)\s*(\d[\d,]*)", text):
        num = parse_number(m.group(1))
        den = parse_number(m.group(2))
        if num is not None and den:
            pairs.append((num, den))
    return pairs


def source_numbers_near(src_text, unit):
    """All (value, unit, sentence) numbers in source text."""
    out = []
    for sent in split_sentences(src_text.replace("\n", " ")):
        for n in parse_claim_numbers(sent):
            out.append((parse_number(n["claim_value"]), n["claim_unit"],
                        sent))
    return out


# ---------------------------------------------------------------- judge

def best_excerpt(claim_text, src):
    """Best-overlap sentence in a source for a claim. (sent, score, anchor)"""
    best, best_score = None, -1.0
    for s in src.get("sentences", []):
        score = token_overlap(claim_text, s["text"])
        if score > best_score:
            best, best_score = s, score
    if best is None:
        return "", 0.0, ""
    return best["text"], best_score, f"{src['source_id']} {best['anchor_suffix']}"


def match_claim_number(cnum, src, claim_text=""):
    """Find the source counterpart of one claim number.

    Returns dict with source_value/unit/anchor and recomputed result,
    or None when no counterpart is located."""
    claim_v = parse_number(cnum["claim_value"])
    unit = norm_unit(cnum["claim_unit"])
    text = src.get("text", "")
    # percent-from-counts first: a count read as a percent is the
    # classic planted defect and must not be masked by a raw match.
    if unit == "%":
        for num, den in find_counts(text):
            recomputed = 100.0 * num / den
            dec = decimals_of(cnum["claim_value"])
            if round(recomputed, dec) == round(claim_v, dec):
                sent, _sc, anch = best_excerpt(
                    f"{num:g} of {den:g}", src)
                return {"claim_value": cnum["claim_value"],
                        "claim_unit": "%",
                        "source_value": f"{recomputed:.4g}",
                        "source_unit": "%",
                        "counts": {"numerator": num, "denominator": den},
                        "source_anchor": anch,
                        "source_sentence": sent}
            if num == claim_v:
                sent, _sc, anch = best_excerpt(
                    f"{num:g} of {den:g}", src)
                return {"claim_value": cnum["claim_value"],
                        "claim_unit": "%",
                        "source_value": f"{recomputed:.4g}",
                        "source_unit": "%",
                        "counts": {"numerator": num, "denominator": den},
                        "source_anchor": anch,
                        "source_sentence": sent,
                        "count_read_as_percent": True}
    # direct value search, prefer same unit
    candidates = []
    for val, sunit, sent in source_numbers_near(text, unit):
        if val is None:
            continue
        same_unit = (norm_unit(sunit) == unit) if unit else True
        candidates.append((val, sunit, sent, same_unit))
    for val, sunit, sent, same_unit in candidates:
        if same_unit and round(val, decimals_of(cnum["claim_value"])) == \
                round(claim_v, decimals_of(cnum["claim_value"])):
            _s, _sc, anch = best_excerpt(sent, src)
            return {"claim_value": cnum["claim_value"],
                    "claim_unit": cnum["claim_unit"],
                    "source_value": f"{val:g}",
                    "source_unit": sunit,
                    "source_anchor": anch,
                    "source_sentence": sent}
    # no equal value: report the same-unit value in the best-overlap
    # sentence as the counterpart (mismatch evidence) only when that
    # sentence genuinely overlaps the claim context; an unrelated
    # number elsewhere in the source is not a counterpart.
    same_unit_vals = [(v, u, s) for v, u, s, su in candidates if su]
    if same_unit_vals:
        scored = sorted(
            same_unit_vals,
            key=lambda t: token_overlap(claim_text, t[2]), reverse=True)
        val, sunit, sent = scored[0]
        if token_overlap(claim_text, sent) >= 0.3:
            _s, _sc, anch = best_excerpt(sent, src)
            return {"claim_value": cnum["claim_value"],
                    "claim_unit": cnum["claim_unit"],
                    "source_value": f"{val:g}",
                    "source_unit": sunit,
                    "source_anchor": anch,
                    "source_sentence": sent,
                    "counterpart_inferred": True}
    return None


def judge_claim(claim, entries, sources, manuscript_text):
    """Mechanical verdict for one candidate claim. Returns ledger row."""
    text = claim["claim_text"]
    section = claim.get("section", "")
    load_bearing = any(k in section.lower() for k in
                       ("abstract", "conclusion", "摘要", "结论"))
    row = {"claim_id": claim["claim_id"],
           "claim_text": text,
           "manuscript_anchor": claim["manuscript_anchor"],
           "markers": claim.get("markers", []),
           "verdict_basis": "mechanical",
           "provisional": False,
           "confidence": "high",
           "confirmation_evidence": "",
           "checks": {},
           "cited_sources": [],
           "severity": "S4",
           "correction": "",
           "finding_type": "citation_support"}
    flags = claim.get("flags", [])
    if "significance_wording" in flags:
        row["finding_type"] = "statistical_reporting"
    elif "causal_verb" in flags:
        row["finding_type"] = "method_design"
    elif "superlative" in flags:
        row["finding_type"] = "argument_chain"

    # --- resolve markers
    resolved, dangling, year_mismatches = [], [], []
    for mk in claim.get("markers", []):
        e = entry_for_marker(mk, entries)
        if e is None:
            m = re.match(r"\((.+),\s*((?:19|20)\d{2})\)$", mk)
            if m:
                surname = m.group(1).lower()
                cands = [x for x in entries
                         if x["surname"]
                         and x["surname"].lower() == surname]
                if cands:
                    e = cands[0]
                    year_mismatches.append(
                        f"{mk} vs entry year {e['year']}")
        if e is None:
            dangling.append(mk)
        else:
            resolved.append(e)
    if year_mismatches:
        row["year_mismatch"] = year_mismatches
    src_by_entry = {}
    for s in sources:
        src_by_entry[s["bibliography_key"]] = s
    cited = []
    for e in resolved:
        key = f"[{e['number']}]" if e["number"] else e["key"]
        s = src_by_entry.get(key)
        if s:
            cited.append(s)
    row["cited_sources"] = [s["source_id"] for s in cited]
    provided = [s for s in cited if s["material_available"] != "not_provided"]
    not_provided = [s for s in cited
                    if s["material_available"] == "not_provided"]

    pci = parse_p_ci(text)
    pci_result, pci_detail = (check_p_ci(pci) if pci else ("na", ""))
    if pci:
        row["checks"]["number_match"] = {"p_ci": pci}

    def finish(verdict, severity, correction, basis_note,
               provisional=False, confidence="high",
               confirmation="", excerpt="", anchor="",
               unsupported_part="", missing="", searched=None):
        row["verdict"] = verdict
        row["severity"] = severity
        row["correction"] = correction
        row["provisional"] = provisional
        row["confidence"] = confidence
        row["confirmation_evidence"] = confirmation
        row["judgment_basis"] = basis_note
        if excerpt:
            row["source_excerpt"] = excerpt[:400]
        if anchor:
            row["source_anchor"] = anchor
        if unsupported_part:
            row["unsupported_part"] = unsupported_part
        if missing:
            row["missing_material"] = missing
        if searched is not None:
            row["searched_scope"] = searched
        if severity in ("S1", "S2"):
            row["endangered_conclusion"] = (
                f"the claim itself at {claim['manuscript_anchor']} "
                f"({section or 'manuscript'}): \"{text[:140]}\"")
        return row

    # --- dangling markers: fabricated/unresolvable reference
    if dangling and not resolved:
        return finish(
            "unsupported", "S1",
            f"Add the missing bibliography entry and its source for "
            f"{', '.join(dangling)}, or remove the citation and any "
            "claim that rests on it.",
            f"marker(s) {', '.join(dangling)} resolve to no "
            "bibliography entry; the reference as presented cannot "
            "be confirmed in the provided material",
            searched=["bibliography (no entry for "
                      + ", ".join(dangling) + ")"])
    # --- no citation at all
    if not claim.get("markers"):
        if pci and pci_result == "mismatch":
            return finish(
                "contradicted", "S2",
                "Align the significance wording with the reported "
                f"statistics ({pci_detail}), or report the test that "
                "supports the wording.",
                f"manuscript-internal contradiction: {pci_detail}",
                excerpt=text[:300],
                anchor=claim["manuscript_anchor"])
        if "superlative" in flags:
            return finish(
                "unsupported", "S2",
                "Remove the primacy/superlative assertion or supply "
                "a literature-search record that supports it.",
                "superlative/primacy claim carries no citation and "
                "no provided source establishes it",
                provisional=True, confidence="medium",
                confirmation="a literature-search record or prior-art "
                             "comparison covering the claimed scope",
                searched=[s["source_id"] for s in sources
                          if s["material_available"] != "not_provided"]
                or ["provided sources (none supplied)"])
        return finish(
            "unverifiable_from_provided_sources",
            "S3" if load_bearing else "S4",
            "Provide the primary data/analysis output behind this "
            "own-study claim, or cite a provided source for it.",
            "claim carries no citation; internal numeric coherence "
            f"checked mechanically (p/CI: {pci_result}) but primary "
            "data were not provided",
            missing="primary dataset or analysis output for this "
                    "own-study claim (no citation marker present)")
    # --- cited sources not provided
    if not provided:
        names = "; ".join(
            f"{s['bibliography_key']} {s['entry_text'][:80]}"
            for s in not_provided) or "the cited source(s)"
        return finish(
            "unverifiable_from_provided_sources",
            "S2" if load_bearing else "S3",
            f"Provide the source material for {names} so the claim "
            "can be judged, or remove/soften the claim.",
            "cited source material was not provided; bibliography "
            "entry alone cannot support a verdict",
            missing=f"source text (full text, or abstract carrying "
                    f"the deciding detail) for {names}")
    # --- search provided sources
    claim_nums = parse_claim_numbers(text)
    # drop numbers that are just the sample size of own cohort when a
    # source reports its own n separately; keep them: n mismatch is
    # itself evidence and is handled by quantity keys below.
    number_entries = []
    number_mismatch = None
    numbers_matched = 0
    best_sent, best_score, best_anchor, best_src = "", 0.0, "", None
    for s in provided:
        sent, score, anch = best_excerpt(text, s)
        if score > best_score:
            best_sent, best_score, best_anchor, best_src = sent, score, anch, s
    for cnum in claim_nums:
        hit = None
        for s in provided:
            hit = match_claim_number(cnum, s, text)
            if hit:
                hit["source_id"] = s["source_id"]
                break
        if hit is None:
            number_entries.append({
                "claim_value": cnum["claim_value"],
                "claim_unit": cnum["claim_unit"],
                "source_value": None, "source_unit": None,
                "source_anchor": "",
                "recomputed_result": "unverifiable",
                "recomputed_detail": "no counterpart value located "
                                     "in cited source text"})
            continue
        result, detail = check_number(hit)
        hit["recomputed_result"] = result
        hit["recomputed_detail"] = detail
        number_entries.append(hit)
        if result == "match":
            numbers_matched += 1
        elif result == "mismatch" and number_mismatch is None:
            number_mismatch = (hit, detail)
    if number_entries or pci:
        nm = row["checks"].setdefault("number_match", {})
        if number_entries:
            nm["numbers"] = number_entries
        nm["result"] = ("mismatch" if number_mismatch else
                        "match" if numbers_matched else "unverifiable")
        nm["basis"] = ("; ".join(
            f"{e.get('claim_value')}{e.get('claim_unit','')}: "
            f"{e.get('recomputed_detail','')}"
            for e in number_entries) or pci_detail)
    # quotation check
    quotes = re.findall(r"[\"“]([^\"”]{12,})[\"”]", text)
    quote_result, quote_detail = "na", "no quotation"
    for q in quotes:
        found = any(norm_ws(q) in norm_ws(s["text"]) for s in provided)
        if not found:
            quote_result = "mismatch"
            quote_detail = (f"quoted text not found verbatim in cited "
                            f"source: \"{q[:80]}...\"")
            break
        quote_result = "match"
        quote_detail = "quoted text found verbatim in cited source"
    row["checks"]["quotation_match"] = {"result": quote_result,
                                        "basis": quote_detail}
    # scope / strength signals
    claim_pops = populations_in(text)
    src_pops = set()
    src_excluded = set()
    for s in provided:
        src_pops |= populations_in(s["text"])
        src_excluded |= excluded_populations(s["text"])
    scope_excess = ""
    if claim_pops & src_excluded:
        scope_excess = (f"population explicitly not studied by the "
                        f"cited source: {sorted(claim_pops & src_excluded)}")
    elif claim_pops and src_pops and not claim_pops.issubset(src_pops):
        scope_excess = (f"population widened: claim addresses "
                        f"{sorted(claim_pops)} but cited source studied "
                        f"{sorted(src_pops)}")
    ca_rng, sa_rng = age_range(text), None
    for s in provided:
        sa_rng = age_range(s["text"]) or sa_rng
    if ca_rng and sa_rng and not (sa_rng[0] <= ca_rng[0]
                                  and ca_rng[1] <= sa_rng[1]):
        scope_excess = (f"age range widened: claim {ca_rng[0]}-{ca_rng[1]} "
                        f"vs source {sa_rng[0]}-{sa_rng[1]}")
    row["checks"]["scope_match"] = {
        "result": "excess" if scope_excess else
                  ("match" if best_score >= 0.25 else "unverifiable"),
        "basis": scope_excess or
                 f"best source excerpt overlap {best_score:.2f} at "
                 f"{best_anchor}"}
    strength_excess = ""
    low_text = text.lower()
    src_low = " ".join(s["text"].lower() for s in provided)
    if any(w in low_text for w in CAUSAL):
        if any(w in src_low for w in DESIGN_OBSERVATIONAL) and \
                not any(w in src_low for w in DESIGN_CAUSAL_OK):
            strength_excess = ("causal wording on an observational/"
                               "associational source design")
    row["checks"]["strength_match"] = {
        "result": "excess" if strength_excess else
                  ("match" if best_score >= 0.25 else "unverifiable"),
        "basis": strength_excess or
                 "claim strength consistent with cited source design "
                 "signals"}
    # direction
    claim_pol = polarity(text)
    excerpt_pol = polarity(best_sent)
    direction_opposite = (claim_pol != 0 and excerpt_pol != 0
                          and claim_pol != excerpt_pol
                          and best_score >= 0.2)
    searched = [s["source_id"] for s in provided]

    # --- verdict synthesis (conservative)
    if number_mismatch:
        hit, detail = number_mismatch
        sev = "S1" if load_bearing else "S2"
        return finish(
            "contradicted", sev,
            f"Replace the claimed value {hit['claim_value']}"
            f"{hit.get('claim_unit','')} with the source value "
            f"{hit.get('source_value')}{hit.get('source_unit','')} "
            f"({hit.get('source_anchor','')}), or remove the claim.",
            f"number recomputation mismatch: {detail}",
            excerpt=hit.get("source_sentence") or best_sent,
            anchor=hit.get("source_anchor") or best_anchor)
    if quote_result == "mismatch":
        return finish(
            "contradicted", "S2",
            "Correct the quotation to the source's verbatim wording "
            f"({best_anchor}), or remove the quotation marks and "
            "paraphrase accurately.",
            quote_detail,
            excerpt=best_sent, anchor=best_anchor)
    if pci and pci_result == "mismatch":
        return finish(
            "contradicted", "S2",
            "Align the significance wording with the reported "
            f"statistics ({pci_detail}).",
            f"significance wording contradicts reported statistics: "
            f"{pci_detail}",
            excerpt=best_sent or text[:300],
            anchor=best_anchor or claim["manuscript_anchor"])
    if direction_opposite:
        return finish(
            "contradicted", "S1" if load_bearing else "S2",
            "Reverse or remove the claim: the cited source reports "
            f"the opposite direction ({best_anchor}).",
            f"claim direction is opposite to the cited source "
            f"excerpt at {best_anchor}",
            excerpt=best_sent, anchor=best_anchor)
    excess = scope_excess or strength_excess
    core_located = bool(numbers_matched) or best_score >= 0.2
    if excess and core_located:
        sev = "S2" if (load_bearing or strength_excess) else "S3"
        corr = ("Restrict the claim to the source's population and "
                "conditions, or supply a source covering the claimed "
                "scope." if scope_excess else
                "Soften causal wording to association language "
                "matching the source design.")
        return finish(
            "partially_supported", sev, corr,
            f"core assertion located in cited source but exceeds it: "
            f"{excess}",
            provisional=True, confidence="medium",
            confirmation=f"semantic confirmation that the excess is "
                         f"real: compare claim scope/strength with "
                         f"{best_anchor}",
            excerpt=best_sent, anchor=best_anchor,
            unsupported_part=excess)
    if numbers_matched and best_score >= 0.15:
        return finish(
            "supported", "S4", "",
            f"{numbers_matched} claim number(s) recompute as match "
            f"against {best_anchor}; excerpt overlap {best_score:.2f}",
            provisional=True, confidence="high",
            confirmation=f"semantic support of excerpt at "
                         f"{best_anchor} for the full sentence "
                         "(numbers already recomputed)",
            excerpt=best_sent, anchor=best_anchor)
    if best_score >= 0.35:
        return finish(
            "supported", "S4", "",
            f"cited source excerpt at {best_anchor} matches the "
            f"claim (token overlap {best_score:.2f}); no numeric, "
            "scope, strength or direction conflict detected",
            provisional=True, confidence="medium",
            confirmation=f"semantic support of excerpt at "
                         f"{best_anchor} (mechanical match is "
                         "lexical, not semantic proof)",
            excerpt=best_sent, anchor=best_anchor)
    # weak or no located support
    abstract_only = all(s["material_available"] == "abstract_only"
                        for s in provided)
    if abstract_only:
        return finish(
            "unverifiable_from_provided_sources",
            "S3" if load_bearing else "S4",
            "Provide the full text of the cited source so the "
            "deciding detail can be checked.",
            f"provided abstract does not carry the deciding detail "
            f"(best excerpt overlap {best_score:.2f})",
            missing="full text of "
                    + "; ".join(s["bibliography_key"] for s in provided)
                    + " (abstract silent on the claimed detail)")
    return finish(
        "unsupported", "S2" if load_bearing else "S3",
        "Supply a supporting source — none in the provided set "
        "supports this as written — or remove/soften the claim.",
        f"searched provided source text; best excerpt overlap "
        f"{best_score:.2f} at {best_anchor or 'none'} does not "
        "support the claim",
        provisional=True, confidence="medium",
        confirmation="a source passage supporting the claim, or "
                     "confirmation that the mechanical search missed "
                     "a paraphrased passage",
        excerpt=best_sent, anchor=best_anchor, searched=searched)


def audit_findings(audit, claims):
    """Adjudicate mechanical audit output into findings mechanically."""
    findings = []
    sev_map = {"dangling_marker": "S1", "duplicate_entry_key": "S2",
               "no_bibliography": "S1", "year_mismatch": "S3",
               "uncited_entry": "S3", "mixed_citation_styles": "S4",
               "probable_duplicate_reference": "S3",
               "incomplete_entry": "S3",
               "marker_covers_multiple_numeric_claims": "S4",
               "narrative_citations_present": "S4",
               "possible_sample_size_inconsistency": "S2"}
    corr_map = {
        "dangling_marker": "Add the missing bibliography entry and "
                           "source, or remove the citation.",
        "duplicate_entry_key": "Merge the duplicate entries under "
                               "one key and re-point markers.",
        "no_bibliography": "Supply the bibliography so markers can "
                           "be resolved.",
        "year_mismatch": "Correct the marker year or the entry year "
                         "to the source's actual year.",
        "uncited_entry": "Cite the entry where it supports a claim "
                         "or remove it from the bibliography.",
        "mixed_citation_styles": "Unify citation style per journal "
                                 "requirements.",
        "probable_duplicate_reference": "Confirm whether one work "
                                        "is listed twice; merge if so.",
        "incomplete_entry": "Complete the entry (authors, year, "
                            "title, venue) from the source itself; "
                            "do not invent missing elements.",
        "marker_covers_multiple_numeric_claims": "Split the marker "
                                                 "so each number is "
                                                 "tied to its source.",
        "narrative_citations_present": "Narrative citations were "
                                       "resolved mechanically in v3; "
                                       "confirm each resolves.",
        "possible_sample_size_inconsistency": "Reconcile the sample "
                                              "sizes (subgroups vs "
                                              "contradiction) and "
                                              "correct the wrong one.",
    }
    items = list(audit.get("errors", [])) + list(audit.get("warnings", []))
    items += (audit.get("extended") or {}).get("warnings", [])
    items += (audit.get("extended") or {}).get("errors", [])
    for i, it in enumerate(items, 1):
        t = it.get("type", "audit_item")
        loc = it.get("marker") or it.get("key") or \
            (", ".join(it.get("keys", [])) if it.get("keys") else "") or \
            (it.get("sentence", "")[:80])
        related = [c["claim_id"] for c in claims
                   if loc and loc in (c.get("markers") or [])]
        findings.append({
            "finding_id": f"F{i:02d}", "type": t,
            "location": loc, "anchors": [loc] if loc else [],
            "severity": sev_map.get(t, "S3"),
            "detail": it.get("detail", ""),
            "correction": corr_map.get(t, "Review and correct."),
            "related_claims": related,
            "basis": "mechanical audit (citation_audit.py)"})
    return findings


def resolve_coverage(manuscript_text, claims, findings):
    cov = {}
    cov["factual_verification"] = (
        "checked: every extracted claim received a mechanical "
        "verdict (number/quote recomputation, source search)")
    cov["citation_support"] = (
        "checked: markers resolved against the bibliography and "
        "each claim judged against its cited source text")
    cov["statistical_reporting"] = (
        "checked: p/CI coherence recomputed per claim; sample-size "
        "consistency scanned across the manuscript")
    causal = [c for c in claims
              if (c.get("checks") or {}).get("strength_match", {})
              .get("result") == "excess"]
    cov["method_design"] = (
        f"checked: causal wording screened against source design "
        f"signals ({len(causal)} excess flagged); full design "
        "re-review is out of scope for this audit")
    contra = [c for c in claims if c.get("verdict") == "contradicted"]
    cov["argument_chain"] = (
        f"checked: conclusion/abstract claims cross-checked against "
        f"cited excerpts for direction and support "
        f"({len(contra)} contradicted); selective-citation and "
        "circular-support patterns require reviewer confirmation")
    low = manuscript_text.lower()
    present = [k for k, words in NORM_SIGNALS.items()
               if any(w in low for w in words)]
    cov["academic_norms"] = (
        "checked: statement-presence scan for ethics/funding/"
        f"conflict/data-availability (found: "
        f"{', '.join(present) if present else 'none of the four'}); "
        "source version/retraction signals taken only from "
        "provided material")
    return cov


# ---------------------------------------------------------------- gates

def run_gates(ledger):
    failures = []
    warnings = []
    sources = {s.get("source_id"): s for s in ledger.get("sources", [])}
    claims = ledger.get("claims", [])
    seen_ids = set()
    for c in claims:
        cid = c.get("claim_id", "?")
        if cid in seen_ids:
            failures.append(f"{cid}: duplicate claim_id")
        seen_ids.add(cid)
        if not (c.get("claim_text") or "").strip():
            failures.append(f"{cid}: claim_text empty")
        if not (c.get("manuscript_anchor") or "").strip():
            failures.append(f"{cid}: manuscript_anchor missing")
        verdict = c.get("verdict")
        if verdict is None:
            if not (c.get("unchecked_reason") or "").strip():
                failures.append(f"{cid}: no verdict and no unchecked_reason")
            continue
        if verdict not in VERDICTS:
            failures.append(f"{cid}: verdict '{verdict}' not in taxonomy")
            continue
        if c.get("provisional") and not \
                (c.get("confirmation_evidence") or "").strip():
            failures.append(
                f"{cid}: provisional verdict without "
                "confirmation_evidence named")
        excerpt = (c.get("source_excerpt") or "").strip()
        anchor = (c.get("source_anchor") or "").strip()
        checks = c.get("checks") or {}
        if verdict in ("supported", "partially_supported", "contradicted"):
            if not excerpt:
                failures.append(f"{cid}: {verdict} without source_excerpt")
            if not anchor:
                failures.append(f"{cid}: {verdict} without source_anchor")
        if verdict == "supported":
            for name in ("scope_match", "strength_match",
                         "number_match", "quotation_match"):
                sub = checks.get(name) or {}
                if sub.get("result") not in ("match", "na", None):
                    failures.append(
                        f"{cid}: supported but {name}="
                        f"{sub.get('result')!r} (must be match/na)")
            for sid in c.get("cited_sources", []):
                src = sources.get(sid)
                if src and src.get("existence_status") == "not_found_in_provided_material":
                    failures.append(
                        f"{cid}: supported cites {sid} whose existence "
                        "is not_found_in_provided_material")
        if verdict == "partially_supported":
            if not (c.get("unsupported_part") or "").strip():
                failures.append(
                    f"{cid}: partially_supported without unsupported_part")
        if verdict == "unsupported":
            searched = c.get("searched_scope") or []
            if not searched:
                failures.append(
                    f"{cid}: unsupported without searched_scope "
                    "(evidence of absence must name searched sources)")
            for sid in c.get("cited_sources", []):
                src = sources.get(sid)
                if src and src.get("material_available") == "not_provided":
                    failures.append(
                        f"{cid}: unsupported but cited source {sid} was "
                        "not provided — verdict must be unverifiable")
        if verdict == "unverifiable_from_provided_sources":
            if not (c.get("missing_material") or "").strip():
                failures.append(
                    f"{cid}: unverifiable without missing_material named")
        sev = c.get("severity")
        if sev in ("S1", "S2"):
            if not (c.get("endangered_conclusion") or "").strip():
                failures.append(
                    f"{cid}: {sev} without endangered_conclusion")
            if not (c.get("correction") or "").strip():
                failures.append(f"{cid}: {sev} without correction")
        if verdict == "contradicted" and sev in ("S3", "S4"):
            warnings.append(
                f"{cid}: contradicted graded {sev}; confirm the claim "
                "is not load-bearing")
        nm = (checks.get("number_match") or {}).get("numbers") or []
        for i, entry in enumerate(nm):
            if entry.get("source_value") is None:
                continue
            result, detail = check_number(entry)
            entry["recomputed_result"] = result
            entry["recomputed_detail"] = detail
            if result == "mismatch" and verdict == "supported":
                failures.append(
                    f"{cid}: number[{i}] recomputes as mismatch "
                    f"({detail}) but verdict is supported")
        pci = (checks.get("number_match") or {}).get("p_ci") or {}
        if pci:
            result, detail = check_p_ci(pci)
            pci["recomputed_result"] = result
            pci["recomputed_detail"] = detail
            if result == "mismatch":
                warnings.append(f"{cid}: p/CI incoherence — {detail}")
        cp, sid0 = c.get("claim_period") or {}, (c.get("cited_sources") or [None])[0]
        src = sources.get(sid0) if sid0 else None
        if src and cp.get("end_year") and (src.get("data_period") or {}).get("end_year"):
            if cp["end_year"] > src["data_period"]["end_year"]:
                warnings.append(
                    f"{cid}: claim period ends {cp['end_year']} but "
                    f"{sid0} data ends {src['data_period']['end_year']}")
    by_q = {}
    for c in claims:
        qk = c.get("quantity_key")
        if not qk:
            continue
        if c.get("quantity_values"):
            for v in c["quantity_values"]:
                by_q.setdefault(qk, {})[c.get("claim_id")] = v
            continue
        for entry in ((c.get("checks") or {}).get("number_match") or {}).get("numbers") or []:
            v = parse_number(entry.get("claim_value"))
            if v is not None:
                by_q.setdefault(qk, {})[c.get("claim_id")] = v
    for qk, vals in by_q.items():
        if len(set(vals.values())) > 1:
            warnings.append(
                f"quantity '{qk}' carries conflicting claim values: {vals}")
    cov = ledger.get("coverage_checklist") or {}
    for cls in COVERAGE_CLASSES:
        v = cov.get(cls)
        if v is None:
            failures.append(f"coverage: class '{cls}' unresolved")
        elif isinstance(v, str) and v.startswith("not_checked") and ":" not in v:
            failures.append(f"coverage: '{cls}' not_checked without reason")
    known_dois = set()
    for s in ledger.get("sources", []):
        known_dois.update(d.rstrip(".,;") for d in DOI_RE.findall(
            json.dumps({k: v for k, v in s.items()
                        if k not in ("text", "sentences")},
                       ensure_ascii=False)))
    for c in claims:
        for d in DOI_RE.findall(c.get("correction") or ""):
            if d.rstrip(".,;") not in known_dois:
                failures.append(
                    f"{c.get('claim_id')}: correction cites DOI {d} "
                    "absent from provided sources (invented citation)")
    return failures, warnings


def compute_summary(ledger, claims_draft=None):
    claims = ledger.get("claims", [])
    verdict_counts = {v: 0 for v in VERDICTS}
    severity_counts = {s: 0 for s in SEVERITIES}
    unchecked = []
    provisional = []
    numbers_total = numbers_dispositioned = 0
    for c in claims:
        v = c.get("verdict")
        if v in verdict_counts:
            verdict_counts[v] += 1
        else:
            unchecked.append(c.get("claim_id"))
        if c.get("provisional"):
            provisional.append(c.get("claim_id"))
        if c.get("severity") in severity_counts:
            severity_counts[c["severity"]] += 1
        for entry in ((c.get("checks") or {}).get("number_match") or {}).get("numbers") or []:
            numbers_total += 1
            if entry.get("recomputed_result") in ("match", "mismatch"):
                numbers_dispositioned += 1
    findings = ledger.get("findings", [])
    for f in findings:
        if f.get("severity") in severity_counts:
            severity_counts[f["severity"]] += 1
    status_breakdown = {
        "pass": verdict_counts["supported"],
        "problem": (verdict_counts["contradicted"]
                    + verdict_counts["unsupported"]
                    + verdict_counts["partially_supported"]),
        "pending_review": verdict_counts["unverifiable_from_provided_sources"]
                          + len(provisional),
        "unchecked": len(unchecked),
    }
    summary = {
        "claims_total": len(claims),
        "claims_with_verdict": len(claims) - len(unchecked),
        "unchecked_claims": unchecked,
        "provisional_verdicts": provisional,
        "verdict_counts": verdict_counts,
        "severity_counts": severity_counts,
        "status_breakdown": status_breakdown,
        "findings_total": len(findings),
        "numbers_total": numbers_total,
        "numbers_dispositioned": numbers_dispositioned,
        "sources_total": len(ledger.get("sources", [])),
        "sources_by_material": {},
    }
    for s in ledger.get("sources", []):
        k = s.get("material_available", "unknown")
        summary["sources_by_material"][k] = \
            summary["sources_by_material"].get(k, 0) + 1
    if claims_draft:
        summary["candidate_claims_extracted"] = claims_draft.get("candidate_claims")
        summary["total_sentences"] = claims_draft.get("total_sentences")
    return summary


# ---------------------------------------------------------------- contract

ALIASES = {
    "ledger": ["verification_ledger", "claims", "claim_ledger",
               "ledger_rows", "核验台账", "台账"],
    "findings": ["issues", "problems", "finding_list", "review_findings",
                 "问题清单", "问题列表"],
    "issue_list": ["issue_list", "problem_list", "review_items",
                   "审查清单", "逐条问题"],
    "corrections": ["correction_list", "fixes", "recommendations",
                    "suggested_corrections", "revisions", "修改建议"],
    "coverage": ["coverage_checklist", "coverage", "checklist",
                 "覆盖清单", "检查覆盖"],
    "report": ["review_report", "report_markdown", "report",
               "audit_report", "审查报告", "核验报告"],
    "summary": ["summary", "statistics", "counts", "overview", "汇总"],
    "sources": ["sources", "source_inventory", "references_checked",
                "来源清单"],
    "evidence_basis": ["evidence_basis", "evidence", "basis",
                       "依据与边界", "证据定位"],
    "status_breakdown": ["status_breakdown", "result_status",
                         "结果状态", "状态汇总"],
    "uncertainties": ["uncertainties", "uncertainty", "limitations",
                      "不确定性"],
    "unchecked": ["unchecked_items", "pending_review", "to_review",
                  "待复核", "未检查项"],
    "status": ["status", "completion_status"],
    "audit": ["mechanical_audit", "citation_audit", "integrity_audit"],
    "change_records": ["change_records", "changes", "变更记录"],
    "provisional_items": ["provisional_items", "review_items_pending",
                          "待确认项"],
}


def field_tokens(name):
    toks = set(re.findall(r"[a-z0-9]+", str(name).lower()))
    s = str(name)
    toks |= {s[i:i + 2] for i in range(len(s) - 1)
             if "\u4e00" <= s[i] <= "\u9fff"
             and "\u4e00" <= s[i + 1] <= "\u9fff"}
    return toks


def fill_contract(payload, fields):
    """Two-tier fill: exact/alias, then token-overlap scoring."""
    filled, unfilled = {}, []
    canon = {}
    for key, val in payload.items():
        canon[key] = val
        for alias in ALIASES.get(key, []):
            canon.setdefault(alias, val)
    pool = list(payload.items())
    for field in fields:
        if field in canon:
            filled[field] = canon[field]
            continue
        ftoks = field_tokens(field)
        best_key, best_score = None, 0.0
        for key, _val in pool:
            ktoks = field_tokens(key)
            for alias in ALIASES.get(key, []):
                ktoks |= field_tokens(alias)
            if not ftoks or not ktoks:
                continue
            score = len(ftoks & ktoks) / len(ftoks)
            if score > best_score:
                best_key, best_score = key, score
        if best_key is not None and best_score >= 0.34:
            filled[field] = payload[best_key]
        else:
            unfilled.append(field)
    return filled, unfilled


def issue_list(ledger):
    """Structured per-problem list: location, original, verdict,
    severity, correction (the topic's delivery standard)."""
    items = []
    for c in ledger.get("claims", []):
        if c.get("verdict") in ("contradicted", "unsupported",
                                "partially_supported",
                                "unverifiable_from_provided_sources"):
            items.append({
                "id": c.get("claim_id"),
                "location": c.get("manuscript_anchor"),
                "original_text": c.get("claim_text"),
                "verdict": c.get("verdict"),
                "severity": c.get("severity"),
                "evidence": c.get("source_excerpt", ""),
                "evidence_anchor": c.get("source_anchor", ""),
                "basis": c.get("judgment_basis", ""),
                "correction": c.get("correction", ""),
                "provisional": bool(c.get("provisional")),
            })
    for f in ledger.get("findings", []):
        items.append({
            "id": f.get("finding_id"),
            "location": f.get("location"),
            "original_text": f.get("detail", ""),
            "verdict": f.get("type"),
            "severity": f.get("severity"),
            "evidence": "; ".join(f.get("anchors") or []),
            "evidence_anchor": f.get("location", ""),
            "basis": f.get("basis", ""),
            "correction": f.get("correction", ""),
            "provisional": False,
        })
    return items


def evidence_basis(ledger):
    return [{
        "claim_id": c.get("claim_id"),
        "manuscript_anchor": c.get("manuscript_anchor"),
        "verdict": c.get("verdict"),
        "source_anchor": c.get("source_anchor", ""),
        "source_excerpt": c.get("source_excerpt", ""),
        "searched_scope": c.get("searched_scope", []),
        "missing_material": c.get("missing_material", ""),
        "verdict_basis": c.get("verdict_basis", ""),
        "confidence": c.get("confidence", ""),
    } for c in ledger.get("claims", [])]


def findings_markdown(ledger, summary):
    lines = ["# Citation & fact verification — findings", ""]
    lines.append(f"Claims: {summary['claims_total']} "
                 f"(with verdict: {summary['claims_with_verdict']}); "
                 f"verdicts: {summary['verdict_counts']}; "
                 f"severity: {summary['severity_counts']}; "
                 f"provisional verdicts awaiting review: "
                 f"{len(summary['provisional_verdicts'])}.")
    lines.append("")
    lines.append("## Claim ledger (summary view)")
    lines.append("")
    lines.append("| ID | Anchor | Verdict | Severity | Correction |")
    lines.append("|---|---|---|---|---|")
    for c in ledger.get("claims", []):
        lines.append(
            f"| {c.get('claim_id')} | {c.get('manuscript_anchor','')} | "
            f"{c.get('verdict') or 'unchecked'}"
            f"{' (provisional)' if c.get('provisional') else ''} | "
            f"{c.get('severity') or '—'} | "
            f"{(c.get('correction') or '—')[:120]} |")
    lines.append("")
    lines.append("## Findings")
    lines.append("")
    for f in ledger.get("findings", []):
        lines.append(
            f"- **{f.get('finding_id')}** [{f.get('severity')}] "
            f"{f.get('type')}: {f.get('detail','')} "
            f"(anchors: {'; '.join(f.get('anchors') or [])}; "
            f"claims: {', '.join(f.get('related_claims') or [])}) "
            f"Correction: {f.get('correction','')}")
    lines.append("")
    lines.append("## Coverage checklist")
    lines.append("")
    for cls in COVERAGE_CLASSES:
        lines.append(f"- {cls}: {(ledger.get('coverage_checklist') or {}).get(cls)}")
    return "\n".join(lines) + "\n"


def corrections_markdown(ledger):
    lines = ["# Correction list (traceable to ledger rows)", ""]
    order = {"S1": 0, "S2": 1, "S3": 2, "S4": 3}
    items = []
    for c in ledger.get("claims", []):
        if (c.get("correction") or "").strip():
            items.append((order.get(c.get("severity"), 4),
                          f"- [{c.get('severity')}] {c.get('claim_id')} "
                          f"({c.get('manuscript_anchor','')}): "
                          f"{c.get('correction')}"))
    for f in ledger.get("findings", []):
        if (f.get("correction") or "").strip():
            items.append((order.get(f.get("severity"), 4),
                          f"- [{f.get('severity')}] {f.get('finding_id')}: "
                          f"{f.get('correction')}"))
    lines.extend(t for _o, t in sorted(items))
    if not items:
        lines.append("No corrections required by the recorded verdicts.")
    return "\n".join(lines) + "\n"


def review_checklist_markdown(ledger):
    lines = ["# Review checklist — provisional verdicts to confirm", "",
             "Each item below carries a mechanical verdict. Read the",
             "claim against the excerpt; if you disagree, record an",
             "override in overrides.json keyed by claim_id with the",
             "fields you change (verdict, source_excerpt,",
             "source_anchor, unsupported_part, missing_material,",
             "searched_scope, severity, correction). Items you do",
             "not override keep their mechanical verdict.", ""]
    prov = [c for c in ledger.get("claims", []) if c.get("provisional")]
    if not prov:
        lines.append("No provisional verdicts; every verdict was "
                     "decided by mechanical evidence.")
    for c in prov:
        lines.append(f"## {c.get('claim_id')} — {c.get('verdict')} "
                     f"(confidence {c.get('confidence')})")
        lines.append(f"- Claim ({c.get('manuscript_anchor')}): "
                     f"{c.get('claim_text')}")
        lines.append(f"- Mechanical basis: {c.get('judgment_basis','')}")
        lines.append(f"- Excerpt ({c.get('source_anchor','')}): "
                     f"{c.get('source_excerpt','')}")
        lines.append(f"- Confirm: {c.get('confirmation_evidence','')}")
        lines.append("")
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------- audit+

def extended_audit(body, refs_text, base):
    entries = ca.parse_entries(refs_text)
    extra_warnings = []
    extra_errors = []

    def norm_tokens(t):
        return set(re.findall(r"[a-z0-9]+", t.lower()))

    for i in range(len(entries)):
        for j in range(i + 1, len(entries)):
            a, b = entries[i], entries[j]
            if a["key"] == b["key"]:
                continue
            ta, tb = norm_tokens(a["text"]), norm_tokens(b["text"])
            if not ta or not tb:
                continue
            jac = len(ta & tb) / len(ta | tb)
            if jac >= 0.8:
                extra_warnings.append({
                    "type": "probable_duplicate_reference",
                    "keys": [a["key"], b["key"]],
                    "detail": f"entry texts are {jac:.2f} token-similar; "
                              "confirm whether one work is listed twice"})
    dois = []
    for e in entries:
        if not e["year"]:
            extra_warnings.append({
                "type": "incomplete_entry", "key": e["key"],
                "detail": "no year found in bibliography entry"})
        if len(e["text"].split()) < 6:
            extra_warnings.append({
                "type": "incomplete_entry", "key": e["key"],
                "detail": "entry is too short to identify a work "
                          "(authors/year/title/venue expected)"})
        for d in DOI_RE.findall(e["text"]):
            dois.append({"key": e["key"], "doi": d.rstrip(".,;")})
    for row in base.get("number_inventory", []):
        if len(row["numbers"]) >= 2 and len(set(row["markers"])) == 1:
            extra_warnings.append({
                "type": "marker_covers_multiple_numeric_claims",
                "sentence": row["sentence"][:160],
                "detail": "one marker group carries "
                          f"{len(row['numbers'])} numbers; confirm each "
                          "number is supported by that source"})
    n_values = {}
    for m in re.finditer(r"\bn\s*=\s*(\d[\d,]*)", body):
        n_values.setdefault(m.group(1).replace(",", ""), []).append(
            body[max(0, m.start() - 40):m.start() + 12].replace("\n", " "))
    if len(n_values) > 1:
        extra_warnings.append({
            "type": "possible_sample_size_inconsistency",
            "values": {k: v[:3] for k, v in sorted(n_values.items())},
            "detail": "several distinct n values appear; adjudicate "
                      "whether they are subgroups or a contradiction"})
    base["extended"] = {"warnings": extra_warnings, "errors": extra_errors,
                        "dois_found": dois}
    return base


def run_audit(manuscript_text):
    body, refs_text = ca.split_refs(manuscript_text)
    report = ca.audit(body, refs_text)
    return extended_audit(body, refs_text, report)


# ---------------------------------------------------------------- commands

def strip_source_text(sources):
    """Ledger copy of sources without bulk text (kept in work dir)."""
    out = []
    for s in sources:
        s2 = {k: v for k, v in s.items() if k not in ("text", "sentences")}
        out.append(s2)
    return out


def mechanical_ledger(case_id, manuscript_text, chunks, notes):
    """Full mechanical pass: audit + sources + judged claims."""
    body, refs_text = ca.split_refs(manuscript_text)
    entries = ca.parse_entries(refs_text)
    audit = run_audit(manuscript_text)
    sources = build_sources(entries, chunks)
    draft = extract_claims(manuscript_text)
    claims = [judge_claim(c, entries, sources, manuscript_text)
              for c in draft["claims"]]
    findings = audit_findings(audit, claims)
    # sample-size quantity keys: same cohort n in several places
    for c in claims:
        nvals = [parse_number(x) for x in
                 re.findall(r"\bn\s*=\s*(\d[\d,]*)", c["claim_text"])]
        nvals = [v for v in nvals if v is not None]
        if nvals:
            c["quantity_key"] = "cohort_n"
            c["quantity_values"] = nvals
    ledger = {
        "case_id": case_id,
        "manuscript": {"id": "MS", "title": "", "version_or_file": ""},
        "sources": strip_source_text(sources),
        "claims": claims,
        "findings": findings,
        "coverage_checklist": resolve_coverage(manuscript_text, claims,
                                               findings),
        "uncertainties": [
            "Mechanical support judgment is evidence search over "
            "the provided source text (number/quote/direction/"
            "scope/strength signals), not semantic proof; "
            "provisional verdicts name their confirmation evidence.",
            "Verification is limited to provided sources; absent "
            "material yields unverifiable, never a guess from "
            "memory of the literature.",
        ] + notes,
        "unchecked_items": [],
        "change_records": [],
    }
    return ledger, audit, draft


def build_payload(ledger, audit, summary, status):
    return {
        "ledger": ledger.get("claims", []),
        "findings": ledger.get("findings", []),
        "issue_list": issue_list(ledger),
        "corrections": corrections_markdown(ledger),
        "coverage": ledger.get("coverage_checklist", {}),
        "report": findings_markdown(ledger, summary),
        "summary": summary,
        "sources": ledger.get("sources", []),
        "evidence_basis": evidence_basis(ledger),
        "status_breakdown": summary.get("status_breakdown", {}),
        "uncertainties": ledger.get("uncertainties", []),
        "unchecked": ledger.get("unchecked_items", []) +
                     summary.get("unchecked_claims", []),
        "provisional_items": [c for c in ledger.get("claims", [])
                              if c.get("provisional")],
        "status": status,
        "audit": audit or {},
        "change_records": ledger.get("change_records", []),
    }


def write_artifacts(out_dir, case_id, fields, ledger, audit, draft,
                    extra_problems=None):
    failures, warnings = run_gates(ledger)
    failures = (extra_problems or []) + failures
    summary = compute_summary(ledger, draft)
    if draft and summary["claims_total"] < (draft.get("candidate_claims") or 0):
        warnings.append(
            f"ledger has {summary['claims_total']} claims but extraction "
            f"found {draft.get('candidate_claims')} candidates; merged/"
            "dropped candidates must be accounted for")
    payload = build_payload(ledger, audit, summary, "partial")
    filled, unfilled = fill_contract(payload, fields)
    status = "completed" if (not failures and not unfilled
                              and not summary["unchecked_claims"]) else "partial"
    payload["status"] = status
    filled, unfilled = fill_contract(payload, fields)
    result = {"case_id": case_id, "status": status,
              "summary": summary,
              "ledger": ledger.get("claims", []),
              "findings": ledger.get("findings", []),
              "issue_list": payload["issue_list"],
              "sources": ledger.get("sources", []),
              "coverage_checklist": ledger.get("coverage_checklist", {}),
              "uncertainties": ledger.get("uncertainties", []),
              "unchecked_items": payload["unchecked"],
              "gate_failures": failures, "gate_warnings": warnings,
              "unfilled_contract_fields": unfilled}
    result.update(filled)
    for f in unfilled:
        result.setdefault(f, None)
    result["change_records"] = ledger.get("change_records", [])
    result["case_id"] = case_id
    result["status"] = status
    write_json(os.path.join(out_dir, "result.json"), result)
    write_json(os.path.join(out_dir, "ledger.json"), ledger)
    if audit is not None:
        write_json(os.path.join(out_dir, "audit.json"), audit)
    with open(os.path.join(out_dir, "findings.md"), "w", encoding="utf-8") as f:
        f.write(findings_markdown(ledger, summary))
    with open(os.path.join(out_dir, "corrections.md"), "w", encoding="utf-8") as f:
        f.write(corrections_markdown(ledger))
    with open(os.path.join(out_dir, "verification_report.md"), "w",
              encoding="utf-8") as f:
        f.write(findings_markdown(ledger, summary))
        f.write("\n## Gate failures\n\n")
        f.write("\n".join(f"- {x}" for x in failures) or "- none")
        f.write("\n\n## Gate warnings\n\n")
        f.write("\n".join(f"- {x}" for x in warnings) or "- none")
        f.write(f"\n\nStatus: {status}; unfilled contract fields: "
                f"{unfilled or 'none'}.\n")
    return status, summary, failures, warnings, unfilled


def cmd_init(args):
    os.makedirs(args.out_dir, exist_ok=True)
    work_dir = args.work_dir or "/app/work"
    os.makedirs(work_dir, exist_ok=True)
    disc = discover_inputs(args.input_dir)
    case_id, fields = case_contract(disc["case"])
    ms = disc["manuscript"]
    problems = []
    if ms is None or not ms["text"].strip():
        problems.append("no manuscript text could be extracted from "
                        "/input; deliverable is an honest partial")
        manuscript_text = ""
    else:
        manuscript_text = ms["text"]
    ledger, audit, draft = mechanical_ledger(
        case_id, manuscript_text, disc["source_chunks"], disc["notes"])
    if ms is not None:
        ledger["manuscript"]["version_or_file"] = os.path.basename(ms["path"])
        ledger["manuscript"]["extraction_method"] = ms["method"]
    write_json(os.path.join(work_dir, "ledger.json"), ledger)
    write_json(os.path.join(work_dir, "audit.json"), audit)
    write_json(os.path.join(work_dir, "claims_draft.json"), draft)
    with open(os.path.join(work_dir, "review_checklist.md"), "w",
              encoding="utf-8") as f:
        f.write(review_checklist_markdown(ledger))
    status, summary, failures, _w, unfilled = write_artifacts(
        args.out_dir, case_id, fields, ledger, audit, draft, problems)
    print(f"init: manuscript={os.path.basename(ms['path']) if ms else 'none'} "
          f"claims={summary['claims_total']} "
          f"verdicts={summary['verdict_counts']} "
          f"provisional={len(summary['provisional_verdicts'])} "
          f"status={status} unfilled={unfilled}")
    print(f"init: review {os.path.join(work_dir, 'review_checklist.md')}; "
          "record disagreements in overrides.json, then run build")
    return 0


def cmd_extract(args):
    with open(args.manuscript, encoding="utf-8") as f:
        text = f.read()
    draft = extract_claims(text)
    draft["manuscript"] = args.manuscript
    write_json(args.out, draft)
    print(f"extract: {draft['candidate_claims']} candidate claims from "
          f"{draft['total_sentences']} sentences -> {args.out}")
    return 0


def cmd_audit(args):
    with open(args.manuscript, encoding="utf-8") as f:
        text = f.read()
    if args.refs:
        with open(args.refs, encoding="utf-8") as f:
            refs_text = f.read()
        body = text
        report = ca.audit(body, refs_text)
        report = extended_audit(body, refs_text, report)
    else:
        report = run_audit(text)
    report["manuscript"] = args.manuscript
    write_json(args.out, report)
    print(f"audit: pass={report['pass']} errors={len(report['errors'])} "
          f"warnings={len(report['warnings'])} "
          f"extended_warnings={len(report['extended']['warnings'])} -> {args.out}")
    return 0 if report["pass"] else 1


OVERRIDE_FIELDS = ("verdict", "severity", "correction", "source_excerpt",
                   "source_anchor", "unsupported_part", "missing_material",
                   "searched_scope", "checks", "endangered_conclusion",
                   "finding_type")


def apply_overrides(ledger, overrides):
    records = []
    by_id = {c.get("claim_id"): c for c in ledger.get("claims", [])}
    for cid, patch in (overrides or {}).items():
        row = by_id.get(cid)
        if row is None:
            records.append({"claim_id": cid,
                            "change": "override ignored: unknown claim_id"})
            continue
        changed = []
        for k in OVERRIDE_FIELDS:
            if k in patch:
                row[k] = patch[k]
                changed.append(k)
        row["provisional"] = False
        row["verdict_basis"] = "agent_override"
        row["confidence"] = patch.get("confidence", "high")
        row["confirmation_evidence"] = ""
        records.append({"claim_id": cid, "change": "agent override",
                        "fields": changed})
    ledger.setdefault("change_records", []).extend(records)
    return records


def cmd_build(args):
    try:
        os.makedirs(args.out_dir, exist_ok=True)
        probe = os.path.join(args.out_dir, ".writable")
        with open(probe, "w") as f:
            f.write("x")
        os.remove(probe)
    except Exception as e:
        print(f"build: output directory unwritable: {e}", file=sys.stderr)
        return 2
    case = load_json(args.case, {}) if args.case else {}
    case_id, fields = case_contract(case)
    ledger = load_json(args.ledger)
    problems = []
    if ledger is None:
        ledger = {"sources": [], "claims": [], "findings": [],
                  "coverage_checklist": {}, "uncertainties": [],
                  "unchecked_items": []}
        problems.append(f"ledger {args.ledger} unreadable; empty ledger used")
    audit = load_json(args.audit) if args.audit else None
    draft = load_json(args.claims) if args.claims else None
    # mechanical fill: any verdict-less row gets judged now, using
    # source text re-discovered next to the ledger when available.
    verdictless = [c for c in ledger.get("claims", []) if not c.get("verdict")]
    if verdictless:
        work_dir = os.path.dirname(os.path.abspath(args.ledger))
        disc = discover_inputs(args.input_dir) if args.input_dir else None
        if disc and disc["manuscript"]:
            ms_text = disc["manuscript"]["text"]
            _body, refs_text = ca.split_refs(ms_text)
            entries = ca.parse_entries(refs_text)
            sources = build_sources(entries, disc["source_chunks"])
            for c in verdictless:
                cand = {"claim_id": c.get("claim_id"),
                        "claim_text": c.get("claim_text", ""),
                        "manuscript_anchor": c.get("manuscript_anchor", ""),
                        "section": c.get("section", ""),
                        "markers": c.get("markers", []),
                        "flags": c.get("flags", [])}
                judged = judge_claim(cand, entries, sources, ms_text)
                for k, v in judged.items():
                    c.setdefault(k, v)
                c["verdict"] = judged["verdict"]
            ledger.setdefault("change_records", []).append(
                {"change": f"mechanical fill of {len(verdictless)} "
                           "verdict-less rows at build time"})
        else:
            problems.append(
                f"{len(verdictless)} ledger rows have no verdict and "
                "no input dir was given to judge them mechanically")
    if args.overrides:
        overrides = load_json(args.overrides, {})
        if overrides:
            apply_overrides(ledger, overrides)
    status, summary, failures, warnings, unfilled = write_artifacts(
        args.out_dir, case_id, fields, ledger, audit, draft, problems)
    ok = not failures
    print(f"SELF_CHECK: {'PASS' if ok else 'FAIL'} status={status} "
          f"claims={summary['claims_total']} "
          f"verdicts={summary['verdict_counts']} "
          f"provisional={len(summary['provisional_verdicts'])} "
          f"gate_failures={len(failures)} unfilled={unfilled}")
    for x in failures:
        print(f"  FAIL {x}")
    for x in warnings:
        print(f"  WARN {x}")
    return 0


def cmd_verify(args):
    result = load_json(os.path.join(args.out_dir, "result.json"))
    ledger = load_json(os.path.join(args.out_dir, "ledger.json"))
    if result is None or ledger is None:
        print("VERIFY: FAIL result.json or ledger.json unreadable")
        return 1
    problems = []
    failures, _warnings = run_gates(ledger)
    problems.extend(failures)
    summary = compute_summary(ledger)
    stored = result.get("summary") or {}
    for key in ("claims_total", "claims_with_verdict", "verdict_counts",
                "severity_counts", "numbers_total", "numbers_dispositioned"):
        if stored.get(key) != summary.get(key):
            problems.append(
                f"summary.{key}: stored {stored.get(key)!r} != "
                f"recomputed {summary.get(key)!r}")
    if args.case:
        case = load_json(args.case, {})
        _cid, fields = case_contract(case)
        for f in fields:
            if f not in result:
                problems.append(f"contract field '{f}' missing from result.json")
    if result.get("status") == "completed" and problems:
        problems.append("status=completed but verification problems exist")
    for name in ("findings.md", "corrections.md", "verification_report.md"):
        if not os.path.exists(os.path.join(args.out_dir, name)):
            problems.append(f"artifact {name} missing")
    if problems:
        print("VERIFY: FAIL")
        for p in problems:
            print(f"  FAIL {p}")
        return 1
    print(f"VERIFY: PASS claims={summary['claims_total']} "
          f"verdicts={summary['verdict_counts']} status={result.get('status')}")
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("init")
    p.add_argument("--input-dir", default="/input")
    p.add_argument("--case", default=None)
    p.add_argument("--out-dir", required=True)
    p.add_argument("--work-dir", default="/app/work")
    p = sub.add_parser("extract")
    p.add_argument("--manuscript", required=True)
    p.add_argument("--out", required=True)
    p = sub.add_parser("audit")
    p.add_argument("--manuscript", required=True)
    p.add_argument("--refs", default=None)
    p.add_argument("--out", required=True)
    p = sub.add_parser("build")
    p.add_argument("--case", default=None)
    p.add_argument("--ledger", required=True)
    p.add_argument("--overrides", default=None)
    p.add_argument("--audit", default=None)
    p.add_argument("--claims", default=None)
    p.add_argument("--input-dir", default="/input")
    p.add_argument("--out-dir", required=True)
    p = sub.add_parser("verify")
    p.add_argument("--out-dir", required=True)
    p.add_argument("--case", default=None)
    args = ap.parse_args()
    return {"init": cmd_init, "extract": cmd_extract, "audit": cmd_audit,
            "build": cmd_build, "verify": cmd_verify}[args.cmd](args)


if __name__ == "__main__":
    sys.exit(main())
