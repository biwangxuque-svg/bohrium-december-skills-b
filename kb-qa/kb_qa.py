#!/usr/bin/env python3
"""kb_qa.py — knowledge-base QA support tool (stdlib only).

Three subcommands:

  build   Scan a corpus directory (or a manifest), record per-file
          metadata (type, directory, hash, permissions, provenance),
          detect exact/near duplicates and version chains, chunk the
          readable text with stable anchors, and write a BM25 index.
  search  BM25 retrieval over the index with metadata filters
          (document, version). Returns ranked passages with anchors,
          or an explicit no-evidence verdict.
  check   Answer-support checker: given claims with citations,
          verify that citation anchors resolve and that the numbers
          and content terms of each claim actually occur in the
          cited passages. Flags unsupported claims.

The tool never invents text. Files it cannot read (scans without a
text layer, permission errors, unknown binaries) are recorded in the
build log with a reason and excluded from the index — visibly.

Exit codes: 0 = ok; 1 = check found unsupported claims;
2 = bad input / usage error.
"""

import argparse
import hashlib
import json
import math
import os
import re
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
            # A heading-only block is context, not a chunk by itself,
            # unless it also carries body text.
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


def cmd_build(args):
    corpus = args.corpus
    if not os.path.isdir(corpus):
        print(f"error: corpus directory not found: {corpus}", file=sys.stderr)
        return 2
    manifest = {}
    if args.manifest:
        try:
            with open(args.manifest, encoding="utf-8") as f:
                manifest = json.load(f)
        except (OSError, json.JSONDecodeError) as e:
            print(f"error: cannot read manifest: {e}", file=sys.stderr)
            return 2
    man_docs = manifest.get("documents", {})

    relpaths = []
    for root, dirs, files in os.walk(corpus):
        dirs.sort()
        for fn in sorted(files):
            relpaths.append(os.path.relpath(os.path.join(root, fn), corpus))
    relpaths.sort()

    docs = []
    chunks = []
    log = []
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
            log.append({"path": rel, "event": "permission_denied", "detail": str(e)})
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
                doc_chunks = chunk_text(doc_id, text)
                rec["chunk_count"] = len(doc_chunks)
                rec["_norm_hash"] = normalized_text_hash(text)
                chunks.extend(doc_chunks)
        else:
            rec["status"] = "no_text_layer"
            rec["status_detail"] = (
                f"{ext or 'binary'} file: this tool extracts no text; "
                "supply extracted text (e.g. via a PDF parser or OCR) "
                "and rebuild, or record as an evidence gap")
            log.append({"path": rel, "event": "no_text_layer", "detail": rec["status_detail"]})
        base, ver, is_copy = parse_version(stem)
        if meta.get("base_name"):
            base = meta["base_name"]
        if meta.get("version"):
            ver = tuple(int(x) for x in str(meta["version"]).lstrip("v").split("."))
        rec["base_name"] = base
        rec["version"] = ".".join(str(x) for x in ver) if ver else None
        rec["_version_tuple"] = ver
        rec["is_copy_name"] = is_copy
        docs.append(rec)

    # Duplicate groups: exact by file hash, near by normalized text hash.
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

    # Version chains by base name (readable or not; copies excluded).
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
        d.pop("_version_tuple", None)
        d.pop("_norm_hash", None)

    # BM25 index over chunks.
    df = {}
    total_len = 0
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
    n_chunks = len(chunks)
    avgdl = total_len / n_chunks if n_chunks else 0.0

    index = {
        "format": "kb-qa-index/1",
        "corpus_dir": corpus,
        "documents": docs,
        "duplicate_groups_exact": exact_dups,
        "duplicate_groups_near": near_dups,
        "version_chains": version_chains,
        "chunks": chunks,
        "bm25": {"n_chunks": n_chunks, "avgdl": avgdl, "df": df, "k1": 1.5, "b": 0.75},
        "build_log": log,
        "coverage": {
            "files_seen": len(docs),
            "indexed": sum(1 for d in docs if d["status"] == "indexed"),
            "unreadable_or_empty": sum(1 for d in docs if d["status"] != "indexed"),
            "chunks": n_chunks,
        },
    }
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(index, f, ensure_ascii=False, indent=1, sort_keys=False)
    print(json.dumps(index["coverage"], ensure_ascii=False))
    print(f"exact duplicate groups: {len(exact_dups)}; "
          f"near duplicate groups: {len(near_dups)}; "
          f"version chains: {len(version_chains)}")
    for entry in log:
        print(f"log: {entry['path']}: {entry['event']}")
    return 0


def bm25_score(index, chunk, qtokens):
    bm = index["bm25"]
    n, avgdl, df = bm["n_chunks"], bm["avgdl"], bm["df"]
    k1, b = bm["k1"], bm["b"]
    dl = chunk["token_count"] or 1
    tf = chunk.get("_tf", {})
    score = 0.0
    matched = []
    for t in set(qtokens):
        if t in tf:
            idf = math.log(1 + (n - df.get(t, 0) + 0.5) / (df.get(t, 0) + 0.5))
            f = tf[t]
            score += idf * (f * (k1 + 1)) / (f + k1 * (1 - b + b * dl / (avgdl or 1)))
            matched.append(t)
    return score, sorted(matched)


def cmd_search(args):
    try:
        with open(args.index, encoding="utf-8") as f:
            index = json.load(f)
    except (OSError, json.JSONDecodeError) as e:
        print(f"error: cannot read index: {e}", file=sys.stderr)
        return 2
    docs = {d["doc_id"]: d for d in index["documents"]}
    qtokens = tokenize(args.query)
    if not qtokens:
        print(json.dumps({"verdict": "no_evidence",
                          "reason": "query has no content terms after tokenization",
                          "hits": []}, ensure_ascii=False))
        return 0
    scored = []
    for c in index["chunks"]:
        d = docs[c["doc_id"]]
        if args.doc and c["doc_id"] != args.doc:
            continue
        if args.version == "latest" and d.get("is_latest_version") is False:
            continue
        if args.version not in ("latest", "all") and d.get("version") != args.version:
            continue
        if d.get("duplicate_of") and not args.include_duplicates:
            continue
        s, matched = bm25_score(index, c, qtokens)
        if s > 0:
            scored.append((s, c, matched))
    scored.sort(key=lambda x: (-x[0], x[1]["chunk_id"]))
    top = scored[:args.topk]
    qset = set(qtokens)
    hits = []
    for s, c, matched in top:
        d = docs[c["doc_id"]]
        hits.append({
            "chunk_id": c["chunk_id"],
            "doc_id": c["doc_id"],
            "path": d["path"],
            "version": d.get("version"),
            "is_latest_version": d.get("is_latest_version"),
            "paragraph": c["paragraph"],
            "heading": c["heading"],
            "score": round(s, 4),
            "matched_terms": matched,
            "query_term_coverage": round(len(matched) / len(qset), 3),
            "text": c["text"],
        })
    if not hits:
        verdict = "no_evidence"
        reason = "no indexed passage contains any query content term"
    elif hits[0]["score"] < args.min_score or hits[0]["query_term_coverage"] < 0.34:
        verdict = "weak_evidence"
        reason = ("best passage scores below the evidence threshold or covers "
                  "too few query terms; treat as insufficient evidence")
    else:
        verdict = "evidence_found"
        reason = ""
    out = {"query": args.query, "query_terms": sorted(qset),
           "verdict": verdict, "reason": reason, "hits": hits}
    text = json.dumps(out, ensure_ascii=False, indent=1)
    if args.out:
        with open(args.out, "w", encoding="utf-8") as f:
            f.write(text + "\n")
    print(text)
    return 0


def claim_numbers(text):
    return set(NUMBER_RE.findall(text))


def cmd_check(args):
    try:
        with open(args.index, encoding="utf-8") as f:
            index = json.load(f)
        with open(args.claims, encoding="utf-8") as f:
            claims = json.load(f)
    except (OSError, json.JSONDecodeError) as e:
        print(f"error: cannot read input: {e}", file=sys.stderr)
        return 2
    if isinstance(claims, dict):
        claims = claims.get("claims", [])
    chunk_map = {c["chunk_id"]: c for c in index["chunks"]}
    results = []
    any_unsupported = False
    for cl in claims:
        cid = cl.get("claim_id", "?")
        text = cl.get("text", "")
        cites = cl.get("citations", [])
        problems = []
        missing = [c for c in cites if c not in chunk_map]
        if missing:
            problems.append(f"citation anchors do not resolve: {missing}")
        if not cites:
            problems.append("claim has no citations")
        cited_text = " ".join(chunk_map[c]["text"] for c in cites if c in chunk_map)
        cnums = claim_numbers(text)
        pnums = claim_numbers(cited_text)
        missing_nums = sorted(cnums - pnums)
        if missing_nums:
            problems.append(f"numbers not present in cited passages: {missing_nums}")
        ctoks = set(tokenize(text))
        ptoks = set(tokenize(cited_text))
        overlap = (len(ctoks & ptoks) / len(ctoks)) if ctoks else 0.0
        if overlap < args.min_overlap:
            problems.append(
                f"content-term overlap with cited passages is {overlap:.2f} "
                f"(< {args.min_overlap}); claim may not be supported")
        if missing or not cites:
            verdict = "unsupported"
        elif problems:
            verdict = "partially_supported"
        else:
            verdict = "supported"
        if verdict == "unsupported":
            any_unsupported = True
        results.append({
            "claim_id": cid,
            "verdict": verdict,
            "term_overlap": round(overlap, 3),
            "claim_numbers": sorted(cnums),
            "problems": problems,
        })
    out = {"claims_checked": len(results), "results": results}
    text = json.dumps(out, ensure_ascii=False, indent=1)
    if args.out:
        with open(args.out, "w", encoding="utf-8") as f:
            f.write(text + "\n")
    print(text)
    return 1 if any_unsupported else 0


def main():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="cmd", required=True)

    pb = sub.add_parser("build", help="build index from a corpus directory")
    pb.add_argument("--corpus", required=True)
    pb.add_argument("--out", required=True)
    pb.add_argument("--manifest", default=None,
                    help="optional JSON with per-document metadata "
                         "(doc_id, provenance, version, base_name, aliases, version_note)")
    pb.set_defaults(fn=cmd_build)

    ps = sub.add_parser("search", help="BM25 search over the index")
    ps.add_argument("--index", required=True)
    ps.add_argument("--query", required=True)
    ps.add_argument("--topk", type=int, default=5)
    ps.add_argument("--doc", default=None)
    ps.add_argument("--version", default="latest",
                    help="'latest' (default), 'all', or a version string like '2'")
    ps.add_argument("--min-score", type=float, default=1.0)
    ps.add_argument("--include-duplicates", action="store_true")
    ps.add_argument("--out", default=None)
    ps.set_defaults(fn=cmd_search)

    pc = sub.add_parser("check", help="verify claims against cited passages")
    pc.add_argument("--index", required=True)
    pc.add_argument("--claims", required=True)
    pc.add_argument("--min-overlap", type=float, default=0.5)
    pc.add_argument("--out", default=None)
    pc.set_defaults(fn=cmd_check)

    args = p.parse_args()
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
