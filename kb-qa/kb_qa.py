#!/usr/bin/env python3
"""kb_qa.py — knowledge-base QA support tool (stdlib only), v2.

Subcommands:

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
import json
import math
import os
import re
import shutil
import sys

TEXT_EXTS = {".txt", ".md", ".markdown", ".json", ".csv", ".tsv", ".rst", ".tex"}
STOP_EN = {
    "the", "a", "an", "and", "or", "of", "to", "in", "on", "for", "with",
    "is", "are", "was", "were", "be", "been", "by", "at", "as", "it",
    "this", "that", "these", "those", "from", "what", "which", "how",
    "does", "do", "did", "can", "could", "should", "would", "there",
    "their", "they", "we", "you", "i", "not", "no", "yes", "if", "than",
    "then", "so", "such", "into", "about", "between", "per", "each",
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
            "text": body,
        })
    return chunks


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
        meta = man_docs.get(rel, {})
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
        if ext in TEXT_EXTS:
            try:
                text = data.decode("utf-8")
            except UnicodeDecodeError:
                text = data.decode("utf-8", errors="replace")
                rec["status_detail"] = "decoded with replacement characters"
            if not text.strip():
                rec["status"] = "empty"
                log.append({"path": rel, "event": "empty_file"})
            else:
                rec["readable"] = True
                rec["status"] = "indexed"
                rec["metadata"] = extract_metadata(text, meta)
                doc_chunks = chunk_text(doc_id, text)
                rec["chunk_count"] = len(doc_chunks)
                rec["_norm_hash"] = normalized_text_hash(text)
                chunks.extend(doc_chunks)
        else:
            rec["status"] = "no_text_layer"
            rec["status_detail"] = (
                f"{ext or 'binary'} file: this tool extracts no text; "
                "supply extracted text (e.g. via a PDF parser or OCR) "
                "and run repair, or record as an evidence gap")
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

    index = {
        "format": "kb-qa-index/2",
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
    qtokens = tokenize(query)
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
    qset = set(qtokens)
    hits = []
    for s, c, matched in scored[:topk]:
        d = docs[c["doc_id"]]
        hits.append({
            "chunk_id": c["chunk_id"], "doc_id": c["doc_id"],
            "path": d["path"], "version": d.get("version"),
            "is_latest_version": d.get("is_latest_version"),
            "paragraph": c["paragraph"], "heading": c["heading"],
            "score": round(s, 4), "matched_terms": matched,
            "query_term_coverage": round(len(matched) / len(qset), 3)
            if qset else 0.0,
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
        "query": query, "query_terms": sorted(qset), "verdict": verdict,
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
    for cand in conflicts.get("conflict_candidates", []):
        if cand.get("kind") == "stage_contrast":
            continue  # planned-vs-actual: present labelled, gate-free
        if not (claim_nums & set(cand["distinct_values"])):
            continue
        cand_docs = {f["doc_id"] for f in cand["facts"]
                     if not (f.get("base_name") in cited_bases
                             and docs.get(f["doc_id"], {}).get(
                                 "is_latest_version") is False)}
        if cited_docs & cand_docs and not cand_docs <= cited_docs:
            if not (question.get("adjudication") or "").strip():
                fails.append(
                    f"{qid}: quantity '{cand['quantity_key']}' is in "
                    f"conflict across {sorted(cand_docs)} but the answer "
                    f"cites only {sorted(cited_docs & cand_docs)} with "
                    f"no adjudication")
    return fails


def render_answers_md(answers, check, qa_log, conflicts, index):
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
    (("answer", "qa", "question"), "answers"),
    (("index", "inventory", "catalog", "library", "manifest"), "kb_index"),
    (("coverage", "retrieval", "search_log", "qa_log", "log"), "retrieval"),
    (("citation", "verification", "check", "grounding"), "citation_check"),
    (("conflict",), "conflicts"),
    (("gap", "uncertaint", "missing", "limitation"), "uncertainties"),
    (("evidence", "source", "provenance"), "evidence"),
    (("status",), "status"),
    (("case",), "case_id"),
]


def fill_contract(fields, values):
    filled, unfilled = {}, []
    for field in fields:
        if field in values:
            filled[field] = values[field]
            continue
        low = field.lower()
        target = None
        for needles, key in FIELD_ALIASES:
            if any(n in low for n in needles):
                target = key
                break
        if target is None:
            ftoks = set(re.split(r"[^a-z0-9]+", low)) - {""}
            best, best_overlap = None, 0
            for key in values:
                overlap = len(ftoks & set(re.split(r"[^a-z0-9]+", key)))
                if overlap > best_overlap:
                    best, best_overlap = key, overlap
            # One shared token (e.g. "id") is not evidence of meaning;
            # require at least two before filling by resemblance.
            target = best if best_overlap >= 2 else None
        if target is not None and target in values:
            filled[field] = values[target]
        else:
            filled[field] = None
            unfilled.append(field)
    return filled, unfilled


def cmd_finalize(args):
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
    if args.answers and os.path.exists(args.answers):
        try:
            answers = load_json(args.answers)
        except (OSError, json.JSONDecodeError):
            answers_missing = True
    else:
        answers_missing = True
    qa_log = {"searches": []}
    if args.qa_log and os.path.exists(args.qa_log):
        try:
            qa_log = load_json(args.qa_log)
        except (OSError, json.JSONDecodeError):
            qa_log = {"searches": []}
    conflicts = find_conflicts(index)
    claims = flatten_claims(answers)
    check = check_claims(index, claims, args.min_overlap)
    check_by_id = {r["claim_id"]: r for r in check["results"]}
    docs = {d["doc_id"]: d for d in index["documents"]}
    gate_fails = []
    for q in answers.get("questions", []):
        q["confidence"] = compute_confidence(q, check_by_id, docs)
        gate_fails.extend(validate_question(
            q, check_by_id, qa_log.get("searches", []), conflicts, docs))
    if answers_missing:
        gate_fails.append("answers file missing or unreadable; "
                          "no questions answered")
    if check["summary"]["unsupported"]:
        gate_fails.append(f"{check['summary']['unsupported']} unsupported "
                          f"claim(s) remain")
    # Per-question retrieval coverage aggregate.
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
    index_summary = {
        "artifact": "kb-index.json",
        "coverage": index.get("coverage", {}),
        "documents": [{"doc_id": d["doc_id"], "path": d["path"],
                       "version": d.get("version"),
                       "is_latest_version": d.get("is_latest_version"),
                       "duplicate_of": d.get("duplicate_of"),
                       "status": d["status"], "sha256": d.get("sha256"),
                       "title": d.get("metadata", {}).get("title", "")}
                      for d in index["documents"]],
        "duplicate_groups_exact": index.get("duplicate_groups_exact", []),
        "version_chains": index.get("version_chains", []),
        "supersession_edges": index.get("supersession_edges", []),
        "version_conflicts": index.get("version_conflicts", []),
        "alias_map": index.get("alias_map", {}),
        "recovery_operations": index.get("recovery_operations", []),
        "build_log": index.get("build_log", []),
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
    values = {
        "case_id": case["case_id"],
        "answers": answers.get("questions", []),
        "kb_index": index_summary,
        "retrieval": {"qa_log": qa_log, "coverage_by_question": coverage_by_q},
        "citation_check": check,
        "conflicts": conflicts,
        "evidence": {
            "index_coverage": index.get("coverage", {}),
            "citation_check_summary": check["summary"],
            "searches_recorded": len(qa_log.get("searches", [])),
            "gate_failures": gate_fails,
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
                                      index))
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
                      "questions": len(answers.get("questions", []))},
                     ensure_ascii=False, indent=1))
    return 0 if status == "成功" else 1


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
