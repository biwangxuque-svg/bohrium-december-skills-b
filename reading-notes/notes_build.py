#!/usr/bin/env python3
"""Driver for the reading-annotation-knowledge skill (v5).

Modes:
  run-case   --input-dir /input --work /app/work --out-dir /app/output
             [--case /input/case.json]
             One command: init + inventory + extract + draft +
             build + verify. Writes the complete artifact set,
             work/review_checklist.md (confirm/refine items), and
             prints a one-line summary. This is the main path.
  init       --case /input/case.json --out-dir /app/output
             Write a provisional, contract-complete artifact set
             immediately (case_id + every output_contract field
             present, unfilled ones named). After init the output
             directory is never empty.
  inventory  --input-dir /input --work /app/work
             Hash and classify every input file; detect exact
             duplicates, version groups and alias candidates;
             parse metadata sidecars and administrative version
             notes; record directory hierarchy and readability.
             Writes work/inventory.json and merges document
             skeletons into work/notes.json (agent notes are
             never overwritten).
  extract    --input-dir /input --work /app/work
             Mechanically mine the material: PDF annotation layer
             + text runs (stdlib parser), DOCX comments, HTML
             marks, JSON/CSV annotation exports, TXT/MD structure.
             Writes work/sources/<doc>.txt (so quote verification
             always runs), work/extracted.json (structure,
             sections, sentences, annotations), merges annotations
             with fuzzy anchor correction and cross-version
             fingerprint merging, and drafts atomic anchored
             notes, concept/method cards, graded questions,
             basis-gated links, coverage skips and case-question
             answer drafts into the work files. Agent-authored
             content is never overwritten; drafts merge by anchor
             fingerprint.
  build      --work /app/work --out-dir /app/output [--case PATH]
             [--sources DIR]
             Validate notes/annotations (anchors, cards, tags,
             question grades, coverage reconciliation incl.
             section coverage when structure is present, alias
             reconciliation, synthesis sourcing), build the
             retrieval index, execute probe + case-question +
             material-derived searches, compute same-input gain
             evidence against a naive baseline, fill result.json
             output_contract fields from the computed artifacts
             (two-level: exact/alias, then token-overlap), and
             render notes.md / digest.md / operation-log.json /
             structure.json. Any failure still writes the full
             artifact set with status partial and named limits;
             exit 2 only when the output directory is unwritable.
  verify     --out-dir /app/output [--case PATH] [--sources DIR]
             Independently recompute counts, coverage, index
             consistency and contract completeness from the
             delivered artifacts. Prints SELF_CHECK: PASS/FAIL
             with named failures. Exit 0/1.
  repair     --work /app/work
             Apply only safe mechanical repairs with change_log
             records: drop dangling links, merge exact-duplicate
             notes (union of anchors/links). Writes
             work/repair-plan.json describing every action.

Stdlib only. Deterministic: same input -> byte-identical output.
"""
import argparse
import csv
import hashlib
import html as html_lib
import io
import json
import os
import re
import sys
import zipfile
import zlib
from collections import Counter, defaultdict

NOTE_TYPES = {"summary", "claim", "method", "question",
              "critique", "connection", "synthesis"}
ORIGINS = {"quotation", "paraphrase", "inference"}
STATUSES = {"active", "superseded", "open", "answered"}
RELATIONS = {"supports", "contradicts", "extends", "uses_method",
             "same_claim_as", "answers", "derived_from", "about"}
CONFIDENCES = {"high", "medium", "low"}
VERIFICATION = {"verified", "unverified", "disputed"}
QUESTION_GRADES = {"self_answerable", "needs_lookup", "open"}
CARD_KINDS = {"concept", "method"}

POSITIVE = ["increase", "increases", "increased", "raise", "raises",
            "higher", "improve", "improves", "supports", "supported",
            "effective", "promotes", "enhances",
            "提高", "增加", "上升", "支持", "有效", "促进", "增强", "改善"]
NEGATIVE = ["decrease", "decreases", "decreased", "lower", "lowers",
            "reduce", "reduces", "refutes", "refuted", "ineffective",
            "inhibits", "worsens", "no effect",
            "降低", "减少", "下降", "反对", "无效", "抑制", "恶化", "无显著"]
STOP_TOKENS = {"the", "a", "an", "of", "in", "on", "to", "and", "or",
               "is", "are", "was", "were", "what", "which", "how",
               "does", "do", "did", "with", "for", "from", "by",
               "的", "了", "是", "在", "和", "与", "或", "吗", "呢"}

MAX_BODY_CHARS = 600
MULTI_CLAIM_SENTENCES = 4

ARTIFACTS = ["result.json", "annotations.json", "notes.json",
             "notes.md", "index.json", "digest.md",
             "operation-log.json", "case-questions.json",
             "structure.json"]


# ---------------------------------------------------------------- utils

def norm(text):
    t = (text or "").lower()
    t = re.sub(r"-\s*\n\s*", "", t)
    t = re.sub(r"\s+", " ", t)
    return t.strip()


def norm_key(text):
    return re.sub(r"[^a-z0-9\u4e00-\u9fff]+", "", (text or "").lower())


def sentences(text):
    # CJK sentence-final punctuation needs no following space
    # (v4 required \s+ after 。！？ too, so a Chinese paragraph
    # mined as one giant "sentence" and claim mining collapsed).
    parts = re.split(r"(?<=[。！？])\s*|(?<=[.!?])\s+",
                     (text or "").strip())
    return [p for p in parts if p]


_TOK_CACHE = {}


def tokens(text):
    # CJK runs become bigrams (v4 emitted whole unspaced clauses
    # as single tokens, so Chinese overlap/search matching
    # silently failed). Short runs (<= 4 chars) also keep the
    # whole run so exact term matching still works. Cached:
    # pairwise overlap loops re-tokenized both sides per pair,
    # which made long two-version documents quadratic-slow.
    key = text or ""
    hit = _TOK_CACHE.get(key)
    if hit is not None:
        return hit
    t = norm(key)
    toks = []
    cjk_stop = set("的了是在和与或吗呢什么有没也都就还何")
    for m in re.finditer(r"[a-z0-9][a-z0-9\-]*|[\u4e00-\u9fff]+", t):
        w = m.group(0)
        if w.isascii():
            toks.append(w)
        elif len(w) == 1:
            toks.append(w)
        else:
            # bigrams carrying a function character （毒有/什么/
            # 么影） never match note text and only dilute
            # Chinese question scores
            toks += [w[i:i + 2] for i in range(len(w) - 1)
                     if w[i] not in cjk_stop
                     and w[i + 1] not in cjk_stop]
            if len(w) <= 4 and not any(c in cjk_stop for c in w):
                toks.append(w)
    out = [x for x in toks if x not in STOP_TOKENS and len(x) > 1]
    if len(_TOK_CACHE) > 30000:
        _TOK_CACHE.clear()
    _TOK_CACHE[key] = out
    return out


def decode_bytes(raw):
    """Decode file bytes: BOM sniff, then UTF-8, then GB18030
    (Chinese Windows tools), else UTF-8 with replacement. v4
    decoded everything as UTF-8/replace, silently mojibaking
    GBK text/CSV/HTML and BOM-marked JSON into garbage."""
    if raw.startswith(b"\xef\xbb\xbf"):
        return raw.decode("utf-8-sig", errors="replace")
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        return raw.decode("utf-16", errors="replace")
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        pass
    try:
        return raw.decode("gb18030")
    except UnicodeDecodeError:
        return raw.decode("utf-8", errors="replace")


def read_text_file(path):
    with open(path, "rb") as f:
        return decode_bytes(f.read())


def polarity(text):
    t = norm(text)

    def hits(words):
        out = []
        for w in words:
            if w.isascii():
                if re.search(r"\b" + re.escape(w) + r"\b", t):
                    out.append(w)
            elif w in t:
                out.append(w)
        return out

    return hits(POSITIVE), hits(NEGATIVE)


def load_json(path, default=None):
    try:
        return json.loads(read_text_file(path))
    except (OSError, json.JSONDecodeError):
        return default


def write_json(path, obj):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2, sort_keys=True)
        f.write("\n")


def write_text(path, text):
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def out_writable(out_dir):
    try:
        os.makedirs(out_dir, exist_ok=True)
        probe = os.path.join(out_dir, ".write-probe")
        with open(probe, "w") as f:
            f.write("ok")
        os.remove(probe)
        return True
    except OSError:
        return False


# ---------------------------------------------------------------- case

def read_case(case_path):
    """Return (case_id, contract_fields, case_questions, problems)."""
    problems = []
    case_id = "unknown"
    fields = []
    questions = []
    if not case_path:
        return case_id, fields, questions, ["no --case path given"]
    data = load_json(case_path)
    if not isinstance(data, dict):
        return case_id, fields, questions, [
            f"case file unreadable or not an object: {case_path}"]
    case_id = data.get("case_id") or data.get("id") or "unknown"
    contract = data.get("output_contract") or {}
    if isinstance(contract, dict):
        fields = list(contract.keys())
    elif isinstance(contract, list):
        fields = [str(x) for x in contract]
    raw_q = data.get("questions") or data.get("searches") or \
        data.get("queries") or []
    for i, q in enumerate(raw_q, 1):
        if isinstance(q, str):
            questions.append({"qid": f"cq{i:03d}", "text": q})
        elif isinstance(q, dict):
            questions.append({
                "qid": q.get("qid") or q.get("id") or f"cq{i:03d}",
                "text": q.get("text") or q.get("question") or ""})
    return case_id, fields, questions, problems


def empty_notes():
    return {"documents": [], "notes": [], "questions": [],
            "tag_registry": {}, "section_skips": [],
            "paragraph_skips": [], "annotation_skips": [],
            "document_skips": [], "concept_relations": [],
            "numeric_conflicts": [], "change_log": []}


def provisional_result(case_id, fields, problems):
    result = {"case_id": case_id, "status": "部分完成",
              "evidence": {"stage": "init",
                           "note": "provisional set; run build to fill"},
              "uncertainties": problems +
              ["provisional set written by init; content not yet built"],
              "unfilled_contract_fields": list(fields)}
    for f in fields:
        result[f] = None
    return result


def write_artifact_set(out_dir, result, annotations, notes, index,
                       notes_md, digest_md, op_log, case_questions,
                       structure=None):
    write_json(os.path.join(out_dir, "result.json"), result)
    write_json(os.path.join(out_dir, "annotations.json"), annotations)
    write_json(os.path.join(out_dir, "notes.json"), notes)
    write_json(os.path.join(out_dir, "index.json"), index)
    write_text(os.path.join(out_dir, "notes.md"), notes_md)
    write_text(os.path.join(out_dir, "digest.md"), digest_md)
    write_json(os.path.join(out_dir, "operation-log.json"), op_log)
    write_json(os.path.join(out_dir, "case-questions.json"),
               {"questions": case_questions})
    write_json(os.path.join(out_dir, "structure.json"),
               structure or {"documents": [],
                             "note": "no extraction structure yet; "
                                     "run extract or run-case"})


def empty_index():
    return {"by_topic": {}, "by_entity": {}, "by_document": {},
            "by_tag": {}, "by_type": {}, "by_date": {},
            "vocabulary": [], "test_searches": []}


# ---------------------------------------------------------------- init

def cmd_init(args):
    if not out_writable(args.out_dir):
        print(f"output directory unwritable: {args.out_dir}",
              file=sys.stderr)
        return 2
    case_id, fields, questions, problems = read_case(args.case)
    result = provisional_result(case_id, fields, problems)
    cq = [{"qid": q["qid"], "text": q["text"], "status": "unanswered",
           "answer": "", "citations": [], "reason": "not yet processed"}
          for q in questions]
    op_log = {"files": [], "events": [
        {"event": "init", "case_id": case_id,
         "contract_fields": fields, "case_questions": len(cq),
         "problems": problems}], "failures": []}
    write_artifact_set(
        args.out_dir, result,
        {"color_legend": {}, "annotations": []}, empty_notes(),
        empty_index(),
        "# Notes\n\n(provisional — run inventory/build)\n",
        "# Digest\n\n(provisional — run inventory/build)\n",
        op_log, cq)
    if args.work:
        os.makedirs(args.work, exist_ok=True)
        for name, obj in (("notes.json", empty_notes()),
                          ("annotations.json",
                           {"color_legend": {}, "annotations": []}),
                          ("case-questions.json", {"questions": cq})):
            p = os.path.join(args.work, name)
            if not os.path.exists(p):
                write_json(p, obj)
    print(f"INIT case_id={case_id} contract_fields={len(fields)} "
          f"case_questions={len(cq)} artifacts={len(ARTIFACTS)}")
    return 0


# ---------------------------------------------------------------- inventory

VERSION_SUFFIX = re.compile(
    r"([_\-\s]*(v\d+|ver\d+|final|copy|\(\d+\)|副本|最终版|修订版))+$",
    re.IGNORECASE)


def stem_key(filename):
    stem = os.path.splitext(os.path.basename(filename))[0].lower()
    stem = VERSION_SUFFIX.sub("", stem)
    return re.sub(r"[^a-z0-9\u4e00-\u9fff]+", "-", stem).strip("-")


def doc_id_from(filename):
    return stem_key(filename) or "doc"


def parse_metadata_sidecar(path):
    data = load_json(path)
    if isinstance(data, dict) and any(
            k in data for k in ("title", "doi", "authors", "year")):
        md = {k: data.get(k) for k in
              ("title", "authors", "year", "doi", "venue")
              if data.get(k) not in (None, "", [])}
        target = data.get("doc_id") or data.get("file")
        if target:
            target = stem_key(str(target))
        else:
            target = stem_key(path)
            for prefix in ("metadata-", "meta-"):
                if target.startswith(prefix):
                    target = target[len(prefix):]
        return target, md
    return None, None


def parse_bibtex(path):
    """BibTeX entries -> [{citekey, metadata}]. v4 treated .bib
    files as unmineable documents, silently losing the library's
    metadata carrier."""
    try:
        text = read_text_file(path)
    except OSError:
        return []
    entries = []
    for m in re.finditer(r"@\w+\s*\{\s*([^,\s]+)\s*,(.*?)\n\}",
                         text, re.S):
        body = m.group(2)
        md = {}
        for fm in re.finditer(
                r"(\w+)\s*=\s*(\{(?:[^{}]|\{[^{}]*\})*\}|"
                r"\"[^\"]*\"|\d+)", body):
            key = fm.group(1).lower()
            val = fm.group(2).strip()
            if val.startswith("{"):
                val = val[1:-1]
            elif val.startswith('"'):
                val = val[1:-1]
            val = re.sub(r"\s+", " ", val.replace("{", "")
                         .replace("}", "")).strip()
            if not val:
                continue
            if key == "title":
                md["title"] = val
            elif key == "author":
                md["authors"] = "; ".join(
                    a.strip() for a in re.split(r"\s+and\s+", val))
            elif key in ("year", "date"):
                ym = re.search(r"(19|20)\d{2}", val)
                if ym:
                    md["year"] = ym.group(0)
            elif key == "doi":
                md["doi"] = val
            elif key in ("journal", "booktitle"):
                md["venue"] = val
        if md:
            entries.append({"citekey": m.group(1), "metadata": md,
                            "source": os.path.basename(path)})
    return entries


def parse_ris(path):
    """RIS records -> [{citekey, metadata}] (ID field as citekey)."""
    try:
        text = read_text_file(path)
    except OSError:
        return []
    entries, cur = [], None
    field_map = {"TI": "title", "T1": "title", "DO": "doi",
                 "JO": "venue", "JF": "venue", "T2": "venue"}
    for line in text.splitlines():
        m = re.match(r"^([A-Z0-9]{2})\s+-\s+(.*)$", line.strip())
        if not m:
            continue
        tag, val = m.group(1), m.group(2).strip()
        if tag == "TY":
            cur = {"citekey": "", "metadata": {},
                   "source": os.path.basename(path), "_authors": []}
        elif tag == "ER":
            if cur is not None:
                if cur["_authors"]:
                    cur["metadata"]["authors"] = "; ".join(
                        cur["_authors"])
                del cur["_authors"]
                if cur["metadata"]:
                    entries.append(cur)
            cur = None
        elif cur is not None:
            if tag in ("AU", "A1"):
                cur["_authors"].append(val)
            elif tag in ("PY", "Y1"):
                ym = re.search(r"(19|20)\d{2}", val)
                if ym:
                    cur["metadata"]["year"] = ym.group(0)
            elif tag == "ID":
                cur["citekey"] = val
            elif tag in field_map and val:
                cur["metadata"][field_map[tag]] = val
    return entries


def parse_version_notes(path, alias_only=False):
    """Extract administrative version-note entries from a text file.
    alias_only scans just the alias-statement lines (used for
    ordinary text files, so an alias declaration in a file whose
    name does not say "version" is no longer silently missed)."""
    try:
        text = read_text_file(path)
    except OSError:
        return []
    entries = []
    if not alias_only:
        for m in re.finditer(
                r"(?im)^[^\n]*?\b(v\d+|version\s*\d+|第[一二三四五六七八九十\d]+版)"
                r"[^\n]*$", text):
            line = m.group(0).strip()
            entries.append({"version": m.group(1), "note": line,
                            "source": os.path.basename(path)})
    for m in re.finditer(r"(?im)^[^\n]*\balias\b[^\n]*$", text):
        line = m.group(0).strip()
        if line and all(e["note"] != line for e in entries):
            entries.append({"version": "alias", "note": line,
                            "source": os.path.basename(path)})
    # alias statements phrased without the word "alias" (EN + ZH):
    # v3 silently missed these, leaving alias documents split.
    for m in re.finditer(
            r"(?im)^[^\n]*(?:same (?:paper|work|document)|"
            r"duplicate of|同一(?:文献|文件|论文)|的副本|别名|"
            r"与[^\n]{1,40}为同一)[^\n]*$", text):
        line = m.group(0).strip()
        if line and all(e["note"] != line for e in entries):
            entries.append({"version": "alias", "note": line,
                            "source": os.path.basename(path)})
    return entries


def cmd_inventory(args):
    if not os.path.isdir(args.input_dir):
        print(f"input dir not found: {args.input_dir}", file=sys.stderr)
        return 2
    os.makedirs(args.work, exist_ok=True)
    files = []
    for root, dirs, names in os.walk(args.input_dir):
        dirs.sort()
        for name in sorted(names):
            path = os.path.join(root, name)
            rel = os.path.relpath(path, args.input_dir)
            entry = {"path": rel,
                     "directory": os.path.dirname(rel) or ".",
                     "ext": os.path.splitext(name)[1].lower(),
                     "size": 0}
            try:
                # getsize follows symlinks: a broken link used to
                # crash inventory outright (v4); record it as an
                # unreadable file instead.
                entry["size"] = os.path.getsize(path)
                st = os.stat(path)
                entry["mode_octal"] = oct(st.st_mode & 0o777)
                entry["writable"] = os.access(path, os.W_OK)
            except OSError as e:
                entry["mode_octal"] = ""
                entry["writable"] = False
                entry["failure"] = f"stat failed: {e}"
            try:
                entry["sha256"] = sha256_file(path)
                entry["readable"] = True
            except OSError as e:
                entry["sha256"] = None
                entry["readable"] = False
                entry["failure"] = str(e)
            files.append(entry)

    by_hash = defaultdict(list)
    for f in files:
        if f["sha256"]:
            by_hash[f["sha256"]].append(f["path"])
    duplicates = [{"sha256": h, "files": sorted(ps)}
                  for h, ps in sorted(by_hash.items()) if len(ps) > 1]

    by_stem = defaultdict(list)
    for f in files:
        by_stem[stem_key(f["path"])].append(f["path"])
    version_groups = [{"stem": s, "files": sorted(ps)}
                      for s, ps in sorted(by_stem.items())
                      if len(ps) > 1 and
                      len({next(x["sha256"] for x in files
                                if x["path"] == p) for p in ps}) > 1]

    metadata = {}
    version_notes = []
    sidecar_paths = set()
    bib_entries = []
    doc_stems = {stem_key(f["path"]) for f in files}
    for f in files:
        full = os.path.join(args.input_dir, f["path"])
        if f["ext"] == ".json":
            target, md = parse_metadata_sidecar(full)
            if md:
                metadata[target] = md
                sidecar_paths.add(f["path"])
            elif json_annotations(full):
                # pure annotation export: material, not a document
                sidecar_paths.add(f["path"])
        if f["ext"] in (".csv", ".tsv") and csv_annotations(full):
            sidecar_paths.add(f["path"])
        if f["ext"] in (".bib", ".ris"):
            # bibliography sidecars carry metadata, not document
            # text; entries match documents by file stem or
            # citekey here, by title after extraction otherwise.
            sidecar_paths.add(f["path"])
            entries = (parse_bibtex(full) if f["ext"] == ".bib"
                       else parse_ris(full))
            fstem = stem_key(f["path"])
            for prefix in ("metadata-", "meta-"):
                if fstem.startswith(prefix):
                    fstem = fstem[len(prefix):]
            for e in entries:
                target = None
                if fstem in doc_stems and len(entries) == 1:
                    target = fstem
                elif stem_key(e["citekey"]) in doc_stems:
                    target = stem_key(e["citekey"])
                if target:
                    cur = metadata.setdefault(target, {})
                    for k, v in e["metadata"].items():
                        cur.setdefault(k, v)
                else:
                    bib_entries.append(e)
        if f["ext"] == ".md" and md_annotations(full) and \
                md_export_like(full):
            # page-marked blockquote annotation export: material
            sidecar_paths.add(f["path"])
        if f["ext"] in (".md", ".txt"):
            if re.search(r"version|changelog|版本|修订|说明|整理|"
                         r"readme", f["path"], re.I):
                version_notes += parse_version_notes(full)
                sidecar_paths.add(f["path"])
            else:
                # alias statements hide in ordinary text files too
                version_notes += parse_version_notes(
                    full, alias_only=True)

    # alias candidates: same normalized metadata title, different stems
    title_to_stems = defaultdict(list)
    for stem, md in metadata.items():
        if md.get("title"):
            title_to_stems[norm_key(md["title"])].append(stem)
    alias_candidates = [{"title_key": t, "stems": sorted(s)}
                        for t, s in sorted(title_to_stems.items())
                        if len(s) > 1]

    documents = []
    seen_doc_ids = {}
    for stem, paths in sorted(by_stem.items()):
        if all(os.path.basename(p) in ("case.json", "task.md")
               for p in paths):
            continue
        if all(p in sidecar_paths for p in paths):
            continue
        doc_id = stem
        if doc_id in seen_doc_ids:
            doc_id = f"{stem}-{len(seen_doc_ids)}"
        seen_doc_ids[doc_id] = True
        md = metadata.get(stem, {})
        missing = [k for k in ("title", "authors", "year", "doi")
                   if not md.get(k)]
        versions = []
        for p in sorted(paths):
            m = re.search(r"(v\d+|ver\d+)", p, re.I)
            versions.append(m.group(1).lower() if m else "v1")
        documents.append({
            "doc_id": doc_id,
            "title": md.get("title") or stem,
            "source_file": sorted(paths)[0],
            "files": sorted(paths),
            "sha256": next((x["sha256"] for x in files
                            if x["path"] == sorted(paths)[0]), None),
            "versions": sorted(set(versions)),
            "aliases": [],
            "metadata": md,
            "metadata_missing": missing,
            "version_notes": [v for v in version_notes
                              if norm_key(stem) in norm_key(v["note"]) or
                              norm_key(v["source"]).startswith(
                                  norm_key(stem))],
        })

    # directory hierarchy + file-type summary (completeness rubric:
    # 文件类型 / 目录层级 / 权限与来源 must be delivered, not implied)
    hierarchy = {}
    for f in files:
        node = hierarchy
        parts = [p for p in f["directory"].split(os.sep)
                 if p and p != "."]
        for part in parts:
            node = node.setdefault(part, {})
        node.setdefault("_files", []).append(f["path"])
    file_types = {}
    for f in files:
        key = f["ext"] or "(no extension)"
        file_types.setdefault(key, {"count": 0, "files": []})
        file_types[key]["count"] += 1
        file_types[key]["files"].append(f["path"])

    inventory = {"files": files, "duplicates": duplicates,
                 "version_groups": version_groups,
                 "alias_candidates": alias_candidates,
                 "version_notes": version_notes,
                 "unmatched_metadata": bib_entries,
                 "documents": documents,
                 "directory_hierarchy": hierarchy,
                 "file_types": file_types,
                 "permissions": {
                     "files_total": len(files),
                     "readable": sum(1 for f in files
                                     if f.get("readable")),
                     "unreadable": [f["path"] for f in files
                                    if not f.get("readable")],
                     "per_file": [{"path": f["path"],
                                   "mode_octal": f.get("mode_octal"),
                                   "readable": f.get("readable"),
                                   "writable": f.get("writable")}
                                  for f in files]}}
    write_json(os.path.join(args.work, "inventory.json"), inventory)

    notes_path = os.path.join(args.work, "notes.json")
    notes = load_json(notes_path) or empty_notes()
    existing = {d.get("doc_id") for d in notes.get("documents", [])}
    added = 0
    for d in documents:
        if d["doc_id"] not in existing:
            notes.setdefault("documents", []).append(d)
            added += 1
    write_json(notes_path, notes)
    print(f"INVENTORY files={len(files)} documents={len(documents)} "
          f"duplicates={len(duplicates)} "
          f"version_groups={len(version_groups)} "
          f"alias_candidates={len(alias_candidates)} "
          f"version_notes={len(version_notes)} "
          f"documents_added={added}")
    return 0


# ---------------------------------------------------------------- checks

def run_checks(notes, annotations, source_texts, case_questions,
               structure=None):
    errors, warnings = [], []

    def err(code, nid, msg):
        errors.append({"code": code, "note_id": nid, "message": msg})

    def warn(code, nid, msg):
        warnings.append({"code": code, "note_id": nid, "message": msg})

    documents = {d.get("doc_id"): d for d in notes.get("documents", [])}
    note_list = notes.get("notes", [])
    note_ids = {n.get("note_id") for n in note_list}
    tag_registry = notes.get("tag_registry") or {}
    ann_list = (annotations or {}).get("annotations", [])
    ann_ids = {a.get("annotation_id") for a in ann_list}

    # alias reconciliation
    title_groups = defaultdict(list)
    for d in documents.values():
        title_groups[norm_key(d.get("title"))].append(d.get("doc_id"))
    for tkey, ids in title_groups.items():
        if len(ids) > 1 and tkey:
            for did in ids:
                others = [x for x in ids if x != did]
                declared = set(documents[did].get("aliases") or []) | \
                    set(documents[did].get("version_group") or [])
                if not set(others) <= declared:
                    err("alias_unreconciled", did,
                        f"documents {sorted(ids)} share a normalized "
                        f"title; declare aliases/version_group or merge")

    for d in documents.values():
        missing = d.get("metadata_missing") or [
            k for k in ("title", "authors", "year", "doi")
            if not (d.get("metadata") or {}).get(k)]
        if missing:
            warn("metadata_incomplete", d.get("doc_id"),
                 f"metadata fields missing: {', '.join(missing)}")

    seen_ids = set()
    anchor_fingerprints = {}
    covered_annotations = set()
    for n in note_list:
        nid = n.get("note_id")
        if not nid:
            err("missing_note_id", None, "note without note_id")
            continue
        if nid in seen_ids:
            err("duplicate_note_id", nid, "note_id used twice")
        seen_ids.add(nid)
        for field in ("type", "title", "body", "origin", "anchors"):
            if field not in n or n[field] in (None, "", []):
                err("missing_field", nid,
                    f"required field '{field}' missing/empty")
        if n.get("type") not in NOTE_TYPES:
            err("bad_type", nid, f"type {n.get('type')!r} not in closed set")
        if n.get("origin") not in ORIGINS:
            err("bad_origin", nid,
                f"origin {n.get('origin')!r} not in closed set")
        if n.get("status", "active") not in STATUSES:
            err("bad_status", nid,
                f"status {n.get('status')!r} not in closed set")
        conf = n.get("confidence")
        if conf is not None and conf not in CONFIDENCES:
            err("bad_confidence", nid,
                f"confidence {conf!r} not in closed set")
        if n.get("origin") == "inference" and conf is None:
            err("inference_no_confidence", nid,
                "inference note must declare confidence")
        vs = n.get("verification_status", "verified")
        if vs not in VERIFICATION:
            err("bad_verification_status", nid,
                f"verification_status {vs!r} not in closed set")
        if n.get("origin") == "quotation" and n.get("body") and \
                not re.search(r"[\"“「『]", n["body"]):
            warn("quotation_unmarked", nid,
                 "origin=quotation but body carries no quotation marks")
        # a body that is only the anchor quote restated is an
        # excerpt, not a structured note (rubric: 笔记退化为摘抄）
        _body_norm = norm(re.sub(r"[\"“”「『』]", "",
                                 n.get("body") or ""))
        _anchor_norms = {norm(a.get("quote"))
                         for a in n.get("anchors") or []}
        if _body_norm and _body_norm in _anchor_norms and \
                not (n.get("structured") or {}).get("reusable_point"):
            warn("note_body_bare_quote", nid,
                 "body restates the anchor quote without a derived "
                 "statement; add structured slots or a reusable "
                 "point")

        # cards
        card = n.get("card")
        card_kind = n.get("card_kind") or (card or {}).get("kind")
        if n.get("type") == "method" and card_kind != "method":
            err("method_without_card", nid,
                "method note must carry a method card "
                "(steps/applicability/limitations)")
        if card_kind is not None and card_kind not in CARD_KINDS:
            err("bad_card_kind", nid,
                f"card_kind {card_kind!r} not in closed set")
        if card_kind == "method":
            card = card or {}
            if not card.get("steps"):
                err("method_card_incomplete", nid,
                    "method card steps missing/empty")
            if not (card.get("applicability") or "").strip():
                err("method_card_incomplete", nid,
                    "method card applicability missing")
            if not (card.get("limitations") or "").strip():
                err("method_card_incomplete", nid,
                    "method card limitations missing")
            if (card.get("applicability") or "").startswith(
                    "not stated") or (card.get("limitations")
                                      or "").startswith("not stated"):
                warn("method_card_unstated", nid,
                     "method card applicability/limitations not "
                     "stated in source; fill from context or keep "
                     "the honest gap")
        if card_kind == "concept":
            card = card or {}
            if not (card.get("definition") or "").strip():
                err("concept_card_incomplete", nid,
                    "concept card definition missing")
            if not card.get("applications"):
                err("concept_card_incomplete", nid,
                    "concept card applications missing/empty")
            if "related_concepts" not in card:
                err("concept_card_incomplete", nid,
                    "concept card related_concepts field missing")
            sa = card.get("source_anchor") or {}
            anchor_quotes = {norm(a.get("quote"))
                             for a in n.get("anchors") or []}
            if norm(sa.get("quote")) not in anchor_quotes:
                err("concept_card_anchor", nid,
                    "concept card source_anchor quote must match one "
                    "of the note anchors")
            if (card.get("applications") or [None])[0] and \
                    str(card["applications"][0]).startswith(
                        "no application sentence") and \
                    not card.get("relations"):
                warn("concept_card_thin", nid,
                     "concept card has no applications and no "
                     "relations; enrich from the material or keep "
                     "the honest gap")

        for tag in n.get("tags") or []:
            if tag not in tag_registry:
                err("unknown_tag", nid,
                    f"tag {tag!r} not in tag_registry")

        anchors = n.get("anchors") or []
        if not anchors:
            err("unanchored", nid, "note has no anchor")
        anchor_docs = set()
        for a in anchors:
            doc_id = a.get("doc_id")
            anchor_docs.add(doc_id)
            if doc_id not in documents:
                err("anchor_unknown_doc", nid,
                    f"anchor doc_id {doc_id!r} not in documents[]")
            if not (a.get("page") or a.get("locator")):
                err("anchor_no_locator", nid,
                    "anchor has neither page nor locator")
            quote = a.get("quote") or ""
            if not quote.strip():
                err("anchor_no_quote", nid, "anchor quote is empty")
            else:
                fp = (doc_id, norm(quote))
                if fp in anchor_fingerprints and \
                        anchor_fingerprints[fp] != nid and \
                        n.get("type") != "synthesis":
                    warn("duplicate_anchor", nid,
                         f"same quote+document as {anchor_fingerprints[fp]}")
                anchor_fingerprints[fp] = nid
                if doc_id in source_texts and \
                        norm(quote) not in source_texts[doc_id]:
                    err("quote_not_found", nid,
                        f"quote not found in source text of {doc_id}: "
                        f"{quote[:60]!r}")
            aid = a.get("annotation_id")
            if aid:
                covered_annotations.add(aid)
                if ann_ids and aid not in ann_ids:
                    err("anchor_unknown_annotation", nid,
                        f"annotation_id {aid!r} not in annotations file")
        if n.get("type") == "synthesis" and len(anchor_docs) < 2:
            err("synthesis_single_source", nid,
                "synthesis note needs anchors from >=2 documents")

        body = n.get("body") or ""
        if len(body) > MAX_BODY_CHARS:
            warn("atomicity_length", nid,
                 f"body is {len(body)} chars (> {MAX_BODY_CHARS})")
        if len(sentences(body)) >= MULTI_CLAIM_SENTENCES:
            warn("atomicity_multi_claim", nid,
                 f"body has {len(sentences(body))} sentences")

        for link in n.get("links") or []:
            to = link.get("to")
            if to not in note_ids and to not in documents:
                err("dangling_link", nid,
                    f"link target {to!r} does not exist")
            if link.get("relation") not in RELATIONS:
                err("bad_relation", nid,
                    f"relation {link.get('relation')!r} not in closed set")
            if not (link.get("basis") or "").strip():
                err("link_no_basis", nid, f"link to {to!r} has no basis")

    # questions grading
    for q in notes.get("questions", []):
        qid = q.get("qid")
        if q.get("status") not in ("open", "answered"):
            err("bad_question_status", qid,
                f"question status {q.get('status')!r} not open/answered")
        grade = q.get("grade")
        if grade not in QUESTION_GRADES:
            err("question_ungraded", qid,
                "question must declare grade "
                "(self_answerable/needs_lookup/open)")
        if grade == "needs_lookup" and \
                not (q.get("lookup_path") or "").strip():
            err("question_no_lookup_path", qid,
                "needs_lookup question must state lookup_path")
        if q.get("status") == "answered" and \
                not (q.get("answer_note_refs") or q.get("note_refs")):
            err("question_answered_no_refs", qid,
                "answered question must cite answer_note_refs")
        if q.get("status") == "open" and grade == "self_answerable":
            warn("question_self_answerable_open", qid,
                 "self_answerable question still open; answer or regrade")
        for ref in (q.get("note_refs") or []) + \
                (q.get("answer_note_refs") or []):
            if ref not in note_ids:
                err("question_bad_ref", qid,
                    f"question references unknown note {ref!r}")

    # coverage reconciliation
    ann_skips = {s.get("annotation_id"): s.get("reason")
                 for s in notes.get("annotation_skips", [])}
    for aid in sorted(ann_ids):
        if aid not in covered_annotations:
            if aid in ann_skips and (ann_skips[aid] or "").strip():
                continue
            err("uncovered_annotation", aid,
                "annotation has no note and no skip reason")
    doc_skips = {s.get("doc_id"): s.get("reason")
                 for s in notes.get("document_skips", [])}
    docs_with_notes = set()
    for n in note_list:
        for a in n.get("anchors") or []:
            docs_with_notes.add(a.get("doc_id"))
    for did in sorted(documents):
        if did not in docs_with_notes and \
                not (doc_skips.get(did) or "").strip():
            warn("document_without_notes", did,
                 "document has no notes and no skip reason")
    for s in notes.get("section_skips", []):
        if not (s.get("reason") or "").strip() or not s.get("doc_id") \
                or not s.get("section"):
            err("section_skip_incomplete", s.get("doc_id"),
                "section skip needs doc_id, section and reason")

    # section coverage reconciliation (v3, when extraction structure
    # is present): every extracted section must carry notes or a
    # named skip. Matching is lenient: anchor section field, locator
    # mentioning the section title, or anchor page inside the
    # section's page range.
    section_coverage = {}
    if structure:
        skip_keys = {(s.get("doc_id"), s.get("section"))
                     for s in notes.get("section_skips", [])
                     if (s.get("reason") or "").strip()}
        for sdoc in structure.get("documents", []):
            did = sdoc.get("doc_id")
            doc_anchors = [a for n in note_list
                           for a in n.get("anchors") or []
                           if a.get("doc_id") == did]
            covered_secs, skipped_secs = [], []
            for sec in sdoc.get("sections", []):
                title = sec.get("title") or ""
                hit = False
                for a in doc_anchors:
                    if a.get("section") and \
                            norm_key(a["section"]) == norm_key(title):
                        hit = True
                        break
                    loc = str(a.get("locator") or "")
                    if title and norm_key(title) and \
                            norm_key(title) in norm_key(loc):
                        hit = True
                        break
                    pages = sec.get("pages") or []
                    if pages and a.get("page") in pages:
                        hit = True
                        break
                if hit:
                    covered_secs.append(title)
                elif (did, title) in skip_keys:
                    skipped_secs.append(title)
                else:
                    err("section_uncovered", did,
                        f"section {title!r} has no notes and no "
                        f"section_skip reason")
            section_coverage[did] = {
                "sections_total": len(sdoc.get("sections", [])),
                "sections_covered": covered_secs,
                "sections_skipped": skipped_secs}

    # paragraph coverage reconciliation (v4): every extracted
    # paragraph carries a note anchored in it or a named skip.
    paragraph_coverage = {}
    if structure:
        para_skip_keys = {(s.get("doc_id"), s.get("paragraph"))
                          for s in notes.get("paragraph_skips", [])
                          if (s.get("reason") or "").strip()}
        for s in notes.get("paragraph_skips", []):
            if not (s.get("reason") or "").strip() or \
                    s.get("paragraph") is None or not s.get("doc_id"):
                err("paragraph_skip_incomplete", s.get("doc_id"),
                    "paragraph skip needs doc_id, paragraph and "
                    "reason")
        total_p = covered_p = 0
        for sdoc in structure.get("documents", []):
            if sdoc.get("merged_into"):
                continue
            did = sdoc.get("doc_id")
            doc_anchors = [a for n in note_list
                           for a in n.get("anchors") or []
                           if a.get("doc_id") == did]
            covered_idx = set()
            for a in doc_anchors:
                if a.get("paragraph") is not None:
                    covered_idx.add(a["paragraph"])
                elif a.get("quote"):
                    nq = norm(a["quote"])
                    for pi2, para2 in enumerate(
                            sdoc.get("paragraphs") or []):
                        if nq and nq in norm(para2.get("text")):
                            covered_idx.add(pi2)
                            break
            skipped_idx = []
            for pi2, para2 in enumerate(
                    sdoc.get("paragraphs") or []):
                total_p += 1
                if pi2 in covered_idx:
                    covered_p += 1
                elif (did, pi2) in para_skip_keys:
                    skipped_idx.append(pi2)
                else:
                    err("paragraph_uncovered", did,
                        f"paragraph {pi2} "
                        f"({para2.get('locator')}) has no note "
                        f"and no paragraph_skip reason")
            paragraph_coverage[did] = {
                "paragraphs_total": len(sdoc.get("paragraphs")
                                        or []),
                "paragraphs_covered": sorted(covered_idx),
                "paragraphs_skipped": skipped_idx}
        paragraph_coverage["_totals"] = {
            "paragraphs_total": total_p,
            "paragraphs_covered": covered_p}

    # alias consolidation nudge: declared alias pairs should be
    # consolidated or explicitly kept separate with a reason
    for d in documents.values():
        for other in d.get("aliases") or []:
            od = documents.get(other) or {}
            if d.get("merged_into") or od.get("merged_into"):
                continue
            if (d.get("alias_decision") or {}).get("decision") == \
                    "keep_separate":
                continue
            warn("alias_not_consolidated", d.get("doc_id"),
                 f"alias pair {d.get('doc_id')} / {other} declared "
                 f"but not consolidated; merge the documents or "
                 f"record alias_decision keep_separate with a "
                 f"reason")
            break

    # case questions ledger
    for cq in case_questions:
        st = cq.get("status")
        if st not in ("answered", "partial", "unanswerable"):
            err("case_question_unresolved", cq.get("qid"),
                "case question must be answered/partial/unanswerable")
        if st == "answered" and not cq.get("citations"):
            err("case_question_no_citations", cq.get("qid"),
                "answered case question must cite notes/anchors")
        if st in ("partial", "unanswerable") and \
                not (cq.get("reason") or "").strip():
            err("case_question_no_reason", cq.get("qid"),
                f"{st} case question must state a reason")
        for c in cq.get("citations") or []:
            if isinstance(c, str) and c not in note_ids and \
                    c not in documents and c not in (
                        "operation-log.json", "structure.json",
                        "index.json", "notes.json",
                        "annotations.json", "digest.md"):
                err("case_question_bad_citation", cq.get("qid"),
                    f"citation {c!r} does not resolve")

    # contradiction candidates
    candidates = []
    for i, a in enumerate(note_list):
        for b in note_list[i + 1:]:
            if a.get("type") == "synthesis" or \
                    b.get("type") == "synthesis":
                continue  # synthesis composes both sides by design
            shared = (set(a.get("topics") or []) &
                      set(b.get("topics") or [])) | \
                     (set(a.get("entities") or []) &
                      set(b.get("entities") or []))
            if not shared:
                continue
            pa, na = polarity((a.get("title") or "") + " " +
                              (a.get("body") or ""))
            pb, nb = polarity((b.get("title") or "") + " " +
                              (b.get("body") or ""))
            if not ((pa and nb) or (na and pb)):
                continue
            linked = any(l.get("to") == b.get("note_id") and
                         l.get("relation") == "contradicts"
                         for l in a.get("links") or []) or \
                     any(l.get("to") == a.get("note_id") and
                         l.get("relation") == "contradicts"
                         for l in b.get("links") or [])
            candidates.append({
                "pair": [a.get("note_id"), b.get("note_id")],
                "shared": sorted(shared),
                "already_linked_contradicts": linked})
            if not linked:
                warn("contradiction_candidate", a.get("note_id"),
                     f"possible contradiction with {b.get('note_id')} "
                     f"(shared: {', '.join(sorted(shared))})")

    coverage = build_coverage(notes, ann_list, covered_annotations)
    if section_coverage:
        coverage["section_coverage"] = section_coverage
    if paragraph_coverage:
        coverage["paragraph_coverage"] = paragraph_coverage
    return errors, warnings, candidates, coverage


def build_coverage(notes, ann_list, covered_annotations):
    documents = {d.get("doc_id"): d for d in notes.get("documents", [])}
    ann_skips = {s.get("annotation_id"): s.get("reason")
                 for s in notes.get("annotation_skips", [])}
    doc_skips = {s.get("doc_id"): s.get("reason")
                 for s in notes.get("document_skips", [])}
    per_doc = {}
    for did in sorted(documents):
        doc_anns = [a for a in ann_list if a.get("doc_id") == did]
        covered = [a["annotation_id"] for a in doc_anns
                   if a["annotation_id"] in covered_annotations]
        skipped = [{"annotation_id": a["annotation_id"],
                    "reason": ann_skips.get(a["annotation_id"], "")}
                   for a in doc_anns
                   if a["annotation_id"] not in covered_annotations]
        doc_notes = [n["note_id"] for n in notes.get("notes", [])
                     if any(a.get("doc_id") == did
                            for a in n.get("anchors") or [])]
        per_doc[did] = {
            "annotations_total": len(doc_anns),
            "annotations_covered": len(covered),
            "annotations_skipped": skipped,
            "notes": doc_notes,
            "document_skip_reason": doc_skips.get(did, ""),
            "section_skips": [s for s in notes.get("section_skips", [])
                              if s.get("doc_id") == did],
        }
    total = len(ann_list)
    covered_total = len([a for a in ann_list
                         if a["annotation_id"] in covered_annotations])
    return {"per_document": per_doc,
            "annotations_total": total,
            "annotations_covered": covered_total,
            "annotation_coverage": (round(covered_total / total, 4)
                                    if total else None)}


# ---------------------------------------------------------------- index/search

def build_index(notes):
    index = {"by_topic": defaultdict(list),
             "by_entity": defaultdict(list),
             "by_document": defaultdict(list),
             "by_tag": defaultdict(list),
             "by_type": defaultdict(list),
             "by_date": defaultdict(list)}
    vocab = set()
    for n in notes.get("notes", []):
        nid = n.get("note_id")
        for t in n.get("topics") or []:
            index["by_topic"][t].append(nid)
        for e in n.get("entities") or []:
            index["by_entity"][e].append(nid)
        for t in n.get("tags") or []:
            index["by_tag"][t].append(nid)
        for a in n.get("anchors") or []:
            if nid not in index["by_document"][a.get("doc_id")]:
                index["by_document"][a.get("doc_id")].append(nid)
        index["by_type"][n.get("type")].append(nid)
        if n.get("date"):
            index["by_date"][str(n["date"])].append(nid)
        vocab |= set(tokens((n.get("title") or "") + " " +
                            (n.get("body") or "")))
        vocab |= {norm(x) for x in (n.get("topics") or []) +
                  (n.get("entities") or []) + (n.get("tags") or [])}
    out = {k: {kk: sorted(vv) for kk, vv in sorted(v.items())}
           for k, v in index.items()}
    out["vocabulary"] = sorted(v for v in vocab if v)
    return out


def note_search_text(n):
    parts = [n.get("title") or "", n.get("body") or ""]
    parts += n.get("topics") or []
    parts += n.get("entities") or []
    parts += n.get("tags") or []
    card = n.get("card") or {}
    parts += [card.get("definition") or ""]
    parts += card.get("applications") or []
    parts += card.get("steps") or []
    return norm(" ".join(parts))


SYNONYM_GROUPS = [
    {"raise", "increase", "boost", "enhance", "improve", "promote",
     "higher", "elevate"},
    {"decrease", "lower", "reduce", "decline", "drop", "inhibit"},
    {"agree", "consistent", "comparable", "match", "align"},
    {"method", "procedure", "protocol", "technique", "approach"},
    {"effect", "impact", "influence"},
    {"show", "demonstrate", "indicate", "suggest", "reveal"},
]


def _stem(tok):
    t = tok
    for suf in ("ing", "edly", "ed", "es", "s"):
        if t.endswith(suf) and len(t) - len(suf) >= 3:
            t = t[:-len(suf)]
            break
    return t


def _synonyms(tok):
    out = {tok}
    for group in SYNONYM_GROUPS:
        if tok in group:
            out |= group
    return out


def run_search(notes, query):
    qtoks = tokens(query)
    note_list = notes.get("notes", [])
    texts = {n.get("note_id"): note_search_text(n) for n in note_list}
    stemmed = {nid: {_stem(t) for t in tokens(txt)}
               for nid, txt in texts.items()}

    def token_hit(tok, text, nid=None):
        if not tok.isascii():
            return tok in text
        if re.search(r"\b" + re.escape(tok) + r"\b", text):
            return True
        if nid is not None:
            stems = stemmed.get(nid, set())
            if _stem(tok) in stems:
                return True
            return any(_stem(s) in stems for s in _synonyms(tok))
        return False

    df = {t: sum(1 for nid, txt in texts.items()
                 if token_hit(t, txt, nid))
          for t in qtoks}
    generic = {t for t in qtoks
               if df[t] > max(2, len(note_list) // 2)}
    hits, false_positives = [], []
    for n in note_list:
        text = texts[n.get("note_id")]
        matched = [t for t in qtoks
                   if token_hit(t, text, n.get("note_id"))]
        if not matched:
            continue
        score = len(matched) / max(len(qtoks), 1)
        entry = {"note_id": n.get("note_id"),
                 "matched_tokens": matched,
                 "score": round(score, 4),
                 "anchors": [{"doc_id": a.get("doc_id"),
                              "locator": a.get("locator") or
                              a.get("page"),
                              "quote": (a.get("quote") or "")[:80]}
                             for a in n.get("anchors") or []]}
        if set(matched) <= generic and score < 0.5:
            entry["false_positive_suspect"] = True
            entry["reason"] = ("matched only corpus-generic tokens: " +
                               ", ".join(sorted(generic & set(matched))))
            false_positives.append(entry)
        else:
            entry["false_positive_suspect"] = False
            hits.append(entry)
    hits.sort(key=lambda h: (-h["score"], h["note_id"] or ""))
    false_positives.sort(key=lambda h: (-h["score"],
                                        h["note_id"] or ""))
    return qtoks, hits, false_positives


def nearest_terms(vocab, qtoks):
    out = []
    for t in qtoks:
        cands = [v for v in vocab
                 if v.startswith(t[:4]) or t.startswith(v[:4])]
        out += sorted(cands)[:3]
    return sorted(set(out))[:6]


def execute_searches(notes, index, case_questions):
    searches = []
    vocab = index.get("vocabulary", [])
    probes = [{"probe": "case_question", "query": cq.get("text") or "",
               "qid": cq.get("qid")} for cq in case_questions]
    probes += [
        {"probe": "all_method_notes", "query": "method procedure protocol"},
        {"probe": "contradictions", "query": "contradicts opposite decrease"},
        {"probe": "open_questions", "query": "question unknown verify"},
    ]
    # material-derived probes (v3): every concept-card term and the
    # most frequent entities must be retrievable by name.
    concept_terms = sorted({
        (n.get("card") or {}).get("term") or n.get("title") or ""
        for n in notes.get("notes", [])
        if (n.get("card_kind") == "concept" or
            (n.get("card") or {}).get("kind") == "concept")})
    for term in [t for t in concept_terms if t][:5]:
        probes.append({"probe": "concept_lookup", "query": term})
    entity_counts = Counter()
    for n in notes.get("notes", []):
        for e in n.get("entities") or []:
            entity_counts[e] += 1
    for ent, _ in sorted(entity_counts.items(),
                         key=lambda kv: (-kv[1], kv[0]))[:3]:
        probes.append({"probe": "entity_lookup", "query": ent})
    for p in probes:
        qtoks, hits, fps = run_search(notes, p["query"])
        entry = {"probe": p["probe"], "query": p["query"],
                 "hits": hits,
                 "false_positives": fps}
        if p.get("qid"):
            entry["qid"] = p["qid"]
        if not hits:
            missing = [t for t in qtoks if t not in vocab]
            entry["miss"] = {
                "cause": ("query terms absent from index vocabulary"
                          if missing else
                          "terms indexed but no note matched"),
                "missing_terms": missing,
                "nearest_vocabulary_terms": nearest_terms(vocab, qtoks)}
        searches.append(entry)
    return searches


# ---------------------------------------------------------------- gain evidence

def gain_evidence(notes, annotations, source_texts, inventory,
                  case_questions=None, searches=None):
    note_list = notes.get("notes", [])
    naive_pairs = 0
    gated_pairs = set()
    for n in note_list:
        for l in n.get("links") or []:
            gated_pairs.add(tuple(sorted([n.get("note_id"),
                                          l.get("to")])))
    for i, a in enumerate(note_list):
        for b in note_list[i + 1:]:
            shared = (set(a.get("topics") or []) &
                      set(b.get("topics") or [])) | \
                     (set(a.get("entities") or []) &
                      set(b.get("entities") or []))
            if shared:
                naive_pairs += 1
    gated = len([p for p in gated_pairs if p[0] in
                 {n.get("note_id") for n in note_list}])
    unverified = 0
    total_quotes = 0
    for n in note_list:
        for a in n.get("anchors") or []:
            total_quotes += 1
            doc_id = a.get("doc_id")
            if doc_id in source_texts and \
                    norm(a.get("quote")) not in source_texts[doc_id]:
                unverified += 1
    merged = 0
    if inventory:
        dup_files = sum(len(d["files"]) - 1
                        for d in inventory.get("duplicates", []))
        merged = dup_files
    ann_list = (annotations or {}).get("annotations", [])
    corrections = [a for a in ann_list if a.get("anchor_correction")]
    verified_quotes = 0
    for n in note_list:
        for a in n.get("anchors") or []:
            doc_id = a.get("doc_id")
            if doc_id in source_texts and \
                    norm(a.get("quote")) in source_texts[doc_id]:
                verified_quotes += 1
    # retrieval comparison on the same input: raw full-text token
    # grep (baseline) vs the note index (skill), per case question
    retrieval_cmp = []
    cq_searches = {s.get("qid"): s for s in (searches or [])
                   if s.get("probe") == "case_question"}
    for cq in case_questions or []:
        qtoks = set(tokens(cq.get("text") or ""))
        baseline_hits = 0
        for text in (source_texts or {}).values():
            if qtoks and len(qtoks & set(tokens(text))) / \
                    max(len(qtoks), 1) >= 0.5:
                baseline_hits += 1
        s = cq_searches.get(cq.get("qid")) or {}
        retrieval_cmp.append({
            "qid": cq.get("qid"),
            "baseline_documents_matching": baseline_hits,
            "skill_note_hits": len(s.get("hits") or []),
            "skill_false_positive_suspects":
                len(s.get("false_positives") or []),
            "skill_hits_carry_anchors": all(
                h.get("anchors") for h in s.get("hits") or []),
        })
    structured_notes = sum(
        1 for n in note_list
        if (n.get("structured") or {}).get("reusable_point"))
    return {
        "naive_keyword_link_pairs": naive_pairs,
        "basis_gated_links": sum(len(n.get("links") or [])
                                 for n in note_list),
        "over_connection_avoided": max(naive_pairs - gated, 0),
        "anchor_quotes_checked": total_quotes,
        "quotes_failing_verification": unverified,
        "quotes_machine_verified": verified_quotes,
        "duplicate_files_merged": merged,
        "annotations_total": len(ann_list),
        "anchor_corrections_applied": len(corrections),
        "notes_machine_drafted": sum(
            1 for n in note_list if n.get("drafted_by") == "extract"),
        "notes_with_derived_statements": structured_notes,
        "notes_total": len(note_list),
        "concept_relations_extracted": len(
            notes.get("concept_relations", [])),
        "numeric_conflicts_found": len(
            notes.get("numeric_conflicts", [])),
        "retrieval_comparison": retrieval_cmp,
        "note": "same-input baseline: keyword-overlap linking and "
                "unverified quote copying computed on this run's "
                "own notes; gated linking and quote verification "
                "are the skill's mechanisms; retrieval_comparison "
                "contrasts raw full-text token grep with the "
                "anchored note index on the same questions",
    }


# ---------------------------------------------------------------- contract fill

def contract_pool(case_id, notes, annotations, index, searches,
                  coverage, gain, errors, warnings, op_log,
                  case_questions, candidates, extraction=None):
    note_list = notes.get("notes", [])
    documents = notes.get("documents", [])
    counts = {
        "documents": len(documents),
        "notes": len(note_list),
        "annotations": len((annotations or {}).get("annotations", [])),
        "links": sum(len(n.get("links") or []) for n in note_list),
        "by_type": dict(sorted(Counter(
            n.get("type") for n in note_list).items())),
        "by_origin": dict(sorted(Counter(
            n.get("origin") for n in note_list).items())),
        "questions_open": sum(1 for q in notes.get("questions", [])
                              if q.get("status") == "open"),
        "questions_total": len(notes.get("questions", [])),
        "contradiction_candidates": len(candidates),
        "errors": len(errors), "warnings": len(warnings),
    }
    structure = {
        "documents": [{"doc_id": d.get("doc_id"),
                       "title": d.get("title"),
                       "source_file": d.get("source_file"),
                       "versions": d.get("versions"),
                       "aliases": d.get("aliases"),
                       "metadata_missing": d.get("metadata_missing")}
                      for d in documents],
        "notes": [{"note_id": n.get("note_id"), "type": n.get("type"),
                   "title": n.get("title"),
                   "body": n.get("body"),
                   "origin": n.get("origin"),
                   "confidence": n.get("confidence"),
                   "verification_status":
                       n.get("verification_status", "verified"),
                   "anchors": n.get("anchors"),
                   "structured": n.get("structured"),
                   "links": n.get("links"),
                   "tags": n.get("tags")} for n in note_list],
        "cards": [{"note_id": n.get("note_id"),
                   "card_kind": n.get("card_kind"),
                   "card": n.get("card")}
                  for n in note_list if n.get("card")],
        "coverage": coverage,
    }
    failures = op_log.get("failures", []) + [
        {"code": e["code"], "note_id": e["note_id"],
         "message": e["message"], "recovery":
         "named in digest; fix and rebuild, or ship as partial"}
        for e in errors]
    ann_list = (annotations or {}).get("annotations", [])
    annotation_summary = {
        "total": len(ann_list),
        "by_kind": dict(sorted(Counter(
            a.get("kind") for a in ann_list).items())),
        "by_color": dict(sorted(Counter(
            a.get("color") for a in ann_list
            if a.get("color")).items())),
        "by_document": dict(sorted(Counter(
            a.get("doc_id") for a in ann_list).items())),
        "by_anchor_status": dict(sorted(Counter(
            a.get("anchor_status", "verified")
            for a in ann_list).items())),
        "color_legend": (annotations or {}).get("color_legend", {}),
        "anchor_corrections": [
            {"annotation_id": a.get("annotation_id"),
             "doc_id": a.get("doc_id"),
             "correction": a.get("anchor_correction")}
            for a in ann_list if a.get("anchor_correction")],
    }
    concept_cards = [{"note_id": n.get("note_id"),
                      "term": (n.get("card") or {}).get("term"),
                      "card": n.get("card")}
                     for n in note_list
                     if (n.get("card_kind") == "concept" or
                         (n.get("card") or {}).get("kind") == "concept")]
    method_cards = [{"note_id": n.get("note_id"),
                     "title": n.get("title"), "card": n.get("card")}
                    for n in note_list
                    if (n.get("card_kind") == "method" or
                        (n.get("card") or {}).get("kind") == "method")]
    cq_searches = [s for s in searches if s.get("probe") ==
                   "case_question"]
    retrieval_test = {
        "searches": searches,
        "case_questions_with_hits": sum(
            1 for s in cq_searches if s.get("hits")),
        "case_questions_total": len(cq_searches),
        "concept_probes": [s for s in searches
                           if s.get("probe") == "concept_lookup"],
        "misses": [{"probe": s.get("probe"), "query": s.get("query"),
                    "miss": s.get("miss")}
                   for s in searches if s.get("miss")],
    }
    version_relations = {
        "documents": [{"doc_id": d.get("doc_id"),
                       "versions": d.get("versions"),
                       "aliases": d.get("aliases"),
                       "version_group": d.get("version_group"),
                       "version_notes": d.get("version_notes"),
                       "files": d.get("files")}
                      for d in documents],
        "version_groups": op_log.get("version_groups", []),
        "alias_candidates": op_log.get("alias_candidates", []),
        "duplicates": op_log.get("duplicates", []),
        "version_conflicts": (extraction or {}).get(
            "version_conflicts", []),
        "merged_annotations": (extraction or {}).get(
            "merged_annotations", []),
    }
    structure_outline = {
        "documents": [
            {"doc_id": sd.get("doc_id"),
             "carrier": sd.get("carrier"),
             "pages": sd.get("pages"),
             "text_layer": sd.get("text_layer"),
             "sections": [{"title": s.get("title"),
                           "locator": s.get("locator"),
                           "pages": s.get("pages")}
                          for s in sd.get("sections", [])],
             "tables_figures": sd.get("tables_figures", [])}
            for sd in (extraction or {}).get("documents", [])],
        "section_coverage": coverage.get("section_coverage", {}),
    }
    metadata_completeness = {
        "fields_checked": ["title", "authors", "year", "doi"],
        "documents": [{
            "doc_id": d.get("doc_id"),
            "present": [k for k in ("title", "authors", "year",
                                    "doi")
                        if (d.get("metadata") or {}).get(k)],
            "missing": d.get("metadata_missing") or [],
            "recovered_from_text": sorted(
                (d.get("metadata") or {}).get(
                    "_provenance", {}).keys()),
            "merged_into": d.get("merged_into"),
        } for d in documents],
    }
    pool = {
        "case_id": case_id,
        "summary": (f"{counts['documents']} documents, "
                    f"{counts['annotations']} annotations, "
                    f"{counts['notes']} notes, "
                    f"{counts['links']} basis-gated links; "
                    f"annotation coverage "
                    f"{coverage.get('annotation_coverage')}"),
        "knowledge_structure": structure,
        "documents": structure["documents"],
        "notes": structure["notes"],
        "annotations": ann_list,
        "annotation_summary": annotation_summary,
        "concept_cards": concept_cards,
        "method_cards": method_cards,
        "concept_relations": notes.get("concept_relations", []),
        "numeric_conflicts": notes.get("numeric_conflicts", []),
        "metadata_completeness": metadata_completeness,
        "permissions": op_log.get("permissions", {}),
        "directory_hierarchy": op_log.get("directory_hierarchy",
                                          {}),
        "file_types": op_log.get("file_types", {}),
        "recovery_operations": (extraction or {}).get(
            "recovery_operations", []),
        "paragraph_coverage": coverage.get("paragraph_coverage",
                                           {}),
        "structure_outline": structure_outline,
        "version_relations": version_relations,
        "retrieval_test": retrieval_test,
        "change_records": notes.get("change_log", []),
        "index": {k: v for k, v in index.items()
                  if k != "vocabulary"},
        "test_searches": searches,
        "coverage": coverage,
        "counts": counts,
        "contradictions": candidates,
        "questions": notes.get("questions", []),
        "case_questions": case_questions,
        "gain_evidence": gain,
        "evidence": {"validation": {"errors": errors,
                                    "warnings": warnings},
                     "counts": counts,
                     "gain_evidence": gain,
                     "extraction": {
                         "documents_mined": len(
                             (extraction or {}).get("documents",
                                                    [])),
                         "failures": (extraction or {}).get(
                             "failures", []),
                         "version_conflicts": len(
                             (extraction or {}).get(
                                 "version_conflicts", [])),
                         "structure_file": "structure.json"},
                     "operation_log": "operation-log.json",
                     "searches_executed": len(searches)},
        "operation_evidence": {"files": op_log.get("files", []),
                               "events": op_log.get("events", []),
                               "output_hashes":
                                   op_log.get("output_hashes", {})},
        "failures_and_recovery": failures,
        "uncertainties": [],
    }
    aliases = {
        "knowledge_structure": ["knowledge", "structure", "notes",
                                "知识结构", "知识", "沉淀", "资料结果",
                                "result", "library", "清单"],
        "operation_evidence": ["operation", "evidence", "操作证据",
                               "证据", "log", "日志", "hash", "哈希",
                               "provenance", "文件清单",
                               "file_inventory", "哈希清单"],
        "failures_and_recovery": ["failure", "recovery", "失败", "恢复",
                                  "跳过", "skip", "conflict", "冲突",
                                  "异常处理", "失败记录"],
        "notes": ["笔记", "结构化笔记", "笔记条目", "知识条目",
                  "note", "structured_notes"],
        "questions": ["疑点", "待验证", "读者问题",
                      "open_questions", "疑问"],
        "uncertainties": ["不确定性", "uncertainty"],
        "case_questions": ["case_question", "questions", "问题",
                           "searches", "检索问题", "answers", "回答"],
        "index": ["index", "索引", "retrieval", "检索", "检索入口",
                  "search_index"],
        "retrieval_test": ["retrieval", "检索测试", "recall", "召回",
                           "search_test", "检索验证", "误召回"],
        "coverage": ["coverage", "覆盖", "completeness", "完整性"],
        "contradictions": ["contradiction", "矛盾", "conflicts"],
        "annotations": ["annotation", "批注", "标注"],
        "annotation_summary": ["annotation_summary", "批注汇总",
                               "批注统计", "标注汇总", "highlights",
                               "高亮", "锚点校正", "锚点", "anchor",
                               "anchor_correction"],
        "documents": ["document", "文件", "目录", "清单", "inventory"],
        "structure_outline": ["outline", "结构大纲", "章节", "目录结构",
                              "sections", "文档结构", "tables",
                              "图表清单"],
        "version_relations": ["version", "版本", "alias", "别名",
                              "版本关系", "duplicate", "重复",
                              "版本差异", "归并", "跨版本",
                              "版本冲突", "version_conflict"],
        "concept_cards": ["concept", "概念", "概念卡", "术语",
                          "glossary", "词表"],
        "method_cards": ["method_card", "方法卡", "方法", "methods"],
        "change_records": ["change", "变更", "修改记录", "diff",
                           "change_log"],
        "summary": ["summary", "摘要", "overview", "概述"],
        "gain_evidence": ["gain", "增益", "comparison", "对照",
                          "增益证据", "对照证据"],
        "counts": ["count", "统计", "numbers"],
        "metadata_completeness": ["metadata", "元数据", "元数据字段",
                                  "metadata_fields", "字段完整性",
                                  "元数据完整性", "缺失字段"],
        "permissions": ["permission", "权限", "可读性"],
        "directory_hierarchy": ["directory", "目录层级", "层级",
                                "hierarchy", "文件夹结构"],
        "file_types": ["file_type", "文件类型", "类型统计", "formats"],
        "recovery_operations": ["恢复操作", "修复记录",
                                "recovery_operations", "修复"],
        "concept_relations": ["concept_relation", "概念关系",
                              "关系抽取", "知识关联"],
        "paragraph_coverage": ["paragraph", "段落覆盖", "段落",
                               "逐段"],
        "numeric_conflicts": ["numeric_conflict", "数值冲突",
                              "数值不一致"],
    }
    return pool, aliases


def _field_tokens(text):
    """Tokens for contract matching: latin words + CJK bigrams."""
    t = (text or "").lower()
    toks = set(re.findall(r"[a-z0-9]{2,}", t))
    cjk = re.findall(r"[\u4e00-\u9fff]+", t)
    for run in cjk:
        toks |= {run[i:i + 2] for i in range(len(run) - 1)}
        if len(run) == 1:
            toks.add(run)
    return toks


def fill_contract(fields, pool, aliases):
    filled, unfilled = {}, []
    for f in fields:
        if f in pool:
            filled[f] = pool[f]
            continue
        fk = norm_key(f)
        hit = None
        # level 1: exact / alias substring, longest alias wins so a
        # specific alias (批注汇总) beats a generic one (批注);
        # token overlap breaks ties.
        ftoks0 = _field_tokens(f)
        best1 = None
        for key, words in aliases.items():
            matched = [norm_key(w) for w in words
                       if norm_key(w) and norm_key(w) in fk]
            if not matched:
                continue
            ktoks = _field_tokens(key)
            for w in words:
                ktoks |= _field_tokens(w)
            overlap = (len(ftoks0 & ktoks) / len(ftoks0)
                       if ftoks0 else 0.0)
            score = (max(len(m) for m in matched), overlap)
            if best1 is None or score > best1[0]:
                best1 = (score, key)
        if best1 is not None:
            hit = best1[1]
        if hit is None:
            for key in pool:
                if norm_key(key) and (norm_key(key) in fk or
                                      fk in norm_key(key)):
                    hit = key
                    break
        # level 2: token-overlap scoring (v3). A field matches a pool
        # key when at least half of the field's tokens appear in the
        # key's token set (key name + alias words). Fields with no
        # honest source stay unfilled.
        if hit is None:
            ftoks = _field_tokens(f)
            if ftoks:
                best, best_score = None, 0.0
                for key in pool:
                    ktoks = _field_tokens(key)
                    for w in aliases.get(key, []):
                        ktoks |= _field_tokens(w)
                    shared = ftoks & ktoks
                    if not shared:
                        continue
                    score = len(shared) / len(ftoks)
                    if score > best_score:
                        best, best_score = key, score
                if best is not None and best_score >= 0.5:
                    hit = best
        if hit is not None:
            filled[f] = pool[hit]
        else:
            filled[f] = None
            unfilled.append(f)
    return filled, unfilled


# ---------------------------------------------------------------- rendering

def render_notes_md(notes):
    lines = ["# Reading notes", ""]
    by_doc = defaultdict(list)
    for n in notes.get("notes", []):
        docs = {a.get("doc_id") for a in n.get("anchors") or []}
        for d in docs or {"(unanchored)"}:
            by_doc[d].append(n)
    for doc_id in sorted(by_doc):
        lines += [f"## Document: {doc_id}", ""]
        for n in sorted(by_doc[doc_id], key=lambda x: x.get("note_id") or ""):
            lines.append(f"### [{n.get('note_id')}] {n.get('title')}")
            meta = [f"type: {n.get('type')}",
                    f"origin: {n.get('origin')}"]
            if n.get("confidence"):
                meta.append(f"confidence: {n['confidence']}")
            meta.append("verification: " +
                        n.get("verification_status", "verified"))
            if n.get("tags"):
                meta.append("tags: " + " ".join(
                    f"#{t}" for t in n["tags"]))
            lines.append("- " + " · ".join(meta))
            lines.append(f"- {n.get('body')}")
            card = n.get("card") or {}
            if n.get("card_kind") == "concept" or card.get("kind") == "concept":
                lines.append(f"- Concept: {card.get('definition')}")
                if card.get("related_concepts"):
                    lines.append("- Related: " + ", ".join(
                        card["related_concepts"]))
                if card.get("applications"):
                    lines.append("- Applications: " + "; ".join(
                        card["applications"]))
            if n.get("card_kind") == "method" or card.get("kind") == "method":
                for i, s in enumerate(card.get("steps") or [], 1):
                    lines.append(f"  {i}. {s}")
                lines.append(f"- Applicability: {card.get('applicability')}")
                lines.append(f"- Limitations: {card.get('limitations')}")
            for a in n.get("anchors") or []:
                lines.append(
                    f"- Anchor: {a.get('doc_id')} "
                    f"{a.get('locator') or a.get('page')} — "
                    f"\"{a.get('quote')}\"")
            for l in n.get("links") or []:
                lines.append(f"- Link: {l.get('relation')} → "
                             f"[[{l.get('to')}]] ({l.get('basis')})")
            lines.append("")
    return "\n".join(lines) + "\n"


def render_digest(notes, coverage, candidates, searches, gain,
                  errors, warnings, case_questions):
    note_list = notes.get("notes", [])
    lines = ["# Notes digest", ""]
    lines.append(f"- Documents: {len(notes.get('documents', []))} · "
                 f"Notes: {len(note_list)} · Links: "
                 f"{sum(len(n.get('links') or []) for n in note_list)}")
    lines.append(f"- Annotation coverage: "
                 f"{coverage.get('annotations_covered')}/"
                 f"{coverage.get('annotations_total')} "
                 f"({coverage.get('annotation_coverage')})")
    lines.append(f"- Validation: {len(errors)} errors, "
                 f"{len(warnings)} warnings")
    lines += ["", "## Coverage by document", ""]
    for did, c in sorted(coverage.get("per_document", {}).items()):
        lines.append(f"- {did}: annotations "
                     f"{c['annotations_covered']}/{c['annotations_total']}"
                     f", notes {len(c['notes'])}")
        for s in c["annotations_skipped"]:
            lines.append(f"  - skipped {s['annotation_id']}: "
                         f"{s['reason'] or '(no reason — defect)'}")
        if c["document_skip_reason"]:
            lines.append(f"  - document skip: {c['document_skip_reason']}")
    sec_cov = coverage.get("section_coverage") or {}
    if sec_cov:
        lines += ["", "## Section coverage", ""]
        for did in sorted(sec_cov):
            c = sec_cov[did]
            lines.append(
                f"- {did}: {len(c['sections_covered'])} covered, "
                f"{len(c['sections_skipped'])} skipped with reason "
                f"of {c['sections_total']} sections")
    para_cov = coverage.get("paragraph_coverage") or {}
    if para_cov:
        lines += ["", "## Paragraph coverage", ""]
        for did in sorted(k for k in para_cov if k != "_totals"):
            c = para_cov[did]
            lines.append(
                f"- {did}: {len(c['paragraphs_covered'])} covered, "
                f"{len(c['paragraphs_skipped'])} skipped with "
                f"reason of {c['paragraphs_total']} paragraphs")
    relations = notes.get("concept_relations") or []
    if relations:
        lines += ["", "## Concept relations", ""]
        for r in relations:
            anc = r.get("anchor") or {}
            lines.append(
                f"- {r.get('subject')} —{r.get('relation')}→ "
                f"{r.get('object')} [{anc.get('doc_id')} "
                f"{anc.get('locator')}] \"{anc.get('quote')}\"")
    nconf = notes.get("numeric_conflicts") or []
    if nconf:
        lines += ["", "## Numeric conflicts", ""]
        for c in nconf:
            lines.append(
                f"- {c.get('entity')} / {c.get('metric')}: "
                f"{c.get('values')} (notes "
                f"{', '.join(c.get('notes') or [])})")
    answered_qs = [q for q in notes.get("questions", [])
                   if q.get("status") == "answered"]
    if answered_qs:
        lines += ["", "## Answered reader questions", ""]
        for q in answered_qs:
            lines.append(f"- {q.get('qid')}: {q.get('text')}")
            lines.append(f"  - answer: {q.get('answer')}")
    lines += ["", "## Open questions by grade", ""]
    open_qs = [q for q in notes.get("questions", [])
               if q.get("status") == "open"]
    if open_qs:
        for q in open_qs:
            lines.append(f"- {q.get('qid')} [{q.get('grade')}]: "
                         f"{q.get('text')}")
            if q.get("lookup_path"):
                lines.append(f"  - lookup: {q['lookup_path']}")
    else:
        lines.append("- (none)")
    lines += ["", "## Case questions", ""]
    if case_questions:
        for cq in case_questions:
            lines.append(f"- {cq.get('qid')} [{cq.get('status')}]: "
                         f"{cq.get('text')}")
            if cq.get("answer"):
                lines.append(f"  - answer: {cq['answer']}")
            if cq.get("citations"):
                lines.append(f"  - citations: "
                             f"{', '.join(map(str, cq['citations']))}")
            if cq.get("reason"):
                lines.append(f"  - reason: {cq['reason']}")
    else:
        lines.append("- (none provided)")
    lines += ["", "## Contradiction candidates", ""]
    if candidates:
        for c in candidates:
            state = "linked" if c["already_linked_contradicts"] \
                else "UNLINKED"
            lines.append(f"- {c['pair'][0]} × {c['pair'][1]} "
                         f"(shared: {', '.join(c['shared'])}) — {state}")
    else:
        lines.append("- (none)")
    lines += ["", "## Unverified / disputed notes", ""]
    unver = [n for n in note_list
             if n.get("verification_status", "verified") != "verified"]
    lines += [f"- {n.get('note_id')}: "
              f"{n.get('verification_status')} — {n.get('title')}"
              for n in unver] or ["- (none)"]
    lines += ["", "## Test searches", ""]
    for s in searches:
        lines.append(f"- [{s['probe']}] {s['query']!r}: "
                     f"{len(s['hits'])} hits")
        for h in s["hits"][:5]:
            lines.append(f"  - {h['note_id']} (score {h['score']})")
        if s.get("miss"):
            lines.append(f"  - miss: {s['miss']['cause']}; nearest: "
                         f"{', '.join(s['miss']['nearest_vocabulary_terms'])}")
        if s.get("false_positives"):
            lines.append(f"  - false-positive suspects: "
                         f"{len(s['false_positives'])}")
    lines += ["", "## Same-input gain evidence", ""]
    for k, v in gain.items():
        lines.append(f"- {k}: {v}")
    if errors:
        lines += ["", "## Errors", ""]
        lines += [f"- [{e['code']}] {e['note_id']}: {e['message']}"
                  for e in errors]
    if warnings:
        lines += ["", "## Warnings", ""]
        lines += [f"- [{w['code']}] {w['note_id']}: {w['message']}"
                  for w in warnings]
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------- build

def load_sources(sources_dir, documents):
    texts = {}
    if sources_dir and os.path.isdir(sources_dir):
        for d in documents:
            p = os.path.join(sources_dir, f"{d.get('doc_id')}.txt")
            if os.path.exists(p):
                with open(p, encoding="utf-8", errors="replace") as f:
                    texts[d.get("doc_id")] = norm(f.read())
    return texts


def cmd_build(args):
    if not out_writable(args.out_dir):
        print(f"output directory unwritable: {args.out_dir}",
              file=sys.stderr)
        return 2
    case_id, fields, case_qs_seed, problems = read_case(args.case)
    notes = load_json(os.path.join(args.work, "notes.json")) or \
        empty_notes()
    annotations = load_json(os.path.join(args.work, "annotations.json")) \
        or {"color_legend": {}, "annotations": []}
    inventory = load_json(os.path.join(args.work, "inventory.json"))
    cq_data = load_json(os.path.join(args.work, "case-questions.json")) \
        or {}
    case_questions = cq_data.get("questions") or [
        {"qid": q["qid"], "text": q["text"], "status": "unanswered",
         "answer": "", "citations": [], "reason": "not yet processed"}
        for q in case_qs_seed]
    sources_dir = args.sources
    if not sources_dir and os.path.isdir(
            os.path.join(args.work, "sources")):
        sources_dir = os.path.join(args.work, "sources")
    source_texts = load_sources(sources_dir, notes.get("documents", []))
    extraction = load_json(os.path.join(args.work, "extracted.json"))

    errors, warnings, candidates, coverage = run_checks(
        notes, annotations, source_texts, case_questions,
        structure=extraction)
    index = build_index(notes)
    searches = execute_searches(notes, index, case_questions)
    index["test_searches"] = searches
    gain = gain_evidence(notes, annotations, source_texts, inventory,
                         case_questions=case_questions,
                         searches=searches)

    op_log = {"files": (inventory or {}).get("files", []),
              "duplicates": (inventory or {}).get("duplicates", []),
              "version_groups": (inventory or {}).get(
                  "version_groups", []),
              "alias_candidates": (inventory or {}).get(
                  "alias_candidates", []),
              "directory_hierarchy": (inventory or {}).get(
                  "directory_hierarchy", {}),
              "file_types": (inventory or {}).get("file_types", {}),
              "permissions": (inventory or {}).get("permissions",
                                                   {}),
              "events": [{"event": "build", "case_id": case_id,
                          "errors": len(errors),
                          "warnings": len(warnings),
                          "quote_checks": ("performed" if source_texts
                                           else "skipped (no --sources)")},
                         ],
              "failures": [{"file": f["path"],
                            "failure": f.get("failure", "unreadable"),
                            "recovery": "skipped; named here and in "
                                        "result uncertainties"}
                           for f in (inventory or {}).get("files", [])
                           if not f.get("readable", True)]}

    pool, aliases = contract_pool(
        case_id, notes, annotations, index, searches, coverage, gain,
        errors, warnings, op_log, case_questions, candidates,
        extraction=extraction)
    filled, unfilled = fill_contract(fields, pool, aliases)

    uncertainties = list(problems)
    if not source_texts:
        uncertainties.append("quote verification skipped: no source "
                             "texts supplied via --sources")
    for e in errors:
        uncertainties.append(f"[{e['code']}] {e['note_id']}: "
                             f"{e['message']}")
    for cq in case_questions:
        if cq.get("status") in ("partial", "unanswerable"):
            uncertainties.append(
                f"case question {cq.get('qid')} {cq.get('status')}: "
                f"{cq.get('reason')}")
    if unfilled:
        uncertainties.append("contract fields without an honest "
                             "source: " + ", ".join(unfilled))

    if not notes.get("documents") and not notes.get("notes"):
        status = "无法判断"
    elif errors or unfilled:
        status = "部分完成"
    else:
        status = "成功"

    result = {"case_id": case_id, "status": status,
              "evidence": pool["evidence"],
              "uncertainties": uncertainties,
              "unfilled_contract_fields": unfilled}
    result.update(filled)
    if "uncertainties" in fields:
        result["uncertainties"] = uncertainties

    notes_md = render_notes_md(notes)
    digest_md = render_digest(notes, coverage, candidates, searches,
                              gain, errors, warnings, case_questions)
    write_artifact_set(args.out_dir, result, annotations, notes, index,
                       notes_md, digest_md, op_log, case_questions,
                       structure=extraction)
    op_log["output_hashes"] = {
        name: sha256_file(os.path.join(args.out_dir, name))
        for name in ARTIFACTS if name != "operation-log.json"}
    write_json(os.path.join(args.out_dir, "operation-log.json"), op_log)

    print(f"BUILD status={status} errors={len(errors)} "
          f"warnings={len(warnings)} unfilled={len(unfilled)} "
          f"notes={len(notes.get('notes', []))} "
          f"coverage={coverage.get('annotation_coverage')}")
    return 0


# ---------------------------------------------------------------- verify

def cmd_verify(args):
    failures = []
    result = load_json(os.path.join(args.out_dir, "result.json"))
    notes = load_json(os.path.join(args.out_dir, "notes.json"))
    annotations = load_json(os.path.join(args.out_dir,
                                         "annotations.json"))
    index = load_json(os.path.join(args.out_dir, "index.json"))
    cq_data = load_json(os.path.join(args.out_dir,
                                     "case-questions.json")) or {}
    op_log = load_json(os.path.join(args.out_dir,
                                    "operation-log.json")) or {}
    for name, obj in (("result.json", result), ("notes.json", notes),
                      ("annotations.json", annotations),
                      ("index.json", index)):
        if obj is None:
            failures.append(f"{name} missing or unreadable")
    if failures:
        print("SELF_CHECK: FAIL")
        for f in failures:
            print(f"- {f}")
        return 1

    case_id, fields, _, _ = read_case(args.case)
    if result.get("case_id") in (None, "", "unknown") and \
            case_id != "unknown":
        failures.append("result.json case_id missing/unknown")
    unfilled = set(result.get("unfilled_contract_fields") or [])
    for f in fields:
        if f not in result:
            failures.append(f"contract field absent: {f}")
        elif result[f] is None and f not in unfilled:
            failures.append(f"contract field null but not listed "
                            f"unfilled: {f}")
    for f in unfilled:
        if result.get(f) is not None:
            failures.append(f"field listed unfilled but has value: {f}")

    sources_dir = args.sources
    if not sources_dir:
        guess = os.path.join(os.path.dirname(
            os.path.abspath(args.out_dir)), "work", "sources")
        if os.path.isdir(guess):
            sources_dir = guess
    source_texts = load_sources(sources_dir,
                                notes.get("documents", []))
    extraction = load_json(os.path.join(args.out_dir,
                                        "structure.json"))
    if extraction and not extraction.get("documents"):
        extraction = None
    errors, warnings, candidates, coverage = run_checks(
        notes, annotations, source_texts,
        cq_data.get("questions", []), structure=extraction)
    for e in errors:
        failures.append(f"[{e['code']}] {e['note_id']}: {e['message']}")

    ev_counts = ((result.get("evidence") or {}).get("counts") or {})
    if ev_counts.get("notes") not in (None, len(notes.get("notes", []))):
        failures.append("result evidence note count does not match "
                        "notes.json")
    note_ids = {n.get("note_id") for n in notes.get("notes", [])}
    indexed = set()
    for facet in ("by_topic", "by_entity", "by_document", "by_tag",
                  "by_type"):
        for ids in (index.get(facet) or {}).values():
            indexed |= set(ids)
    ghost = indexed - note_ids
    if ghost:
        failures.append(f"index references unknown notes: "
                        f"{sorted(ghost)}")
    doc_indexed = set()
    for ids in (index.get("by_document") or {}).values():
        doc_indexed |= set(ids)
    missing_index = note_ids - doc_indexed
    anchored = {n.get("note_id") for n in notes.get("notes", [])
                if n.get("anchors")}
    missing_index &= anchored
    if missing_index:
        failures.append(f"anchored notes missing from by_document "
                        f"index: {sorted(missing_index)}")
    hashes = op_log.get("output_hashes") or {}
    for name, h in hashes.items():
        p = os.path.join(args.out_dir, name)
        if not os.path.exists(p) or sha256_file(p) != h:
            failures.append(f"output hash mismatch: {name}")
    if result.get("status") == "成功" and (errors or unfilled):
        failures.append("status 成功 but errors/unfilled present")

    if failures:
        print("SELF_CHECK: FAIL")
        for f in failures:
            print(f"- {f}")
        return 1
    print(f"SELF_CHECK: PASS notes={len(note_ids)} "
          f"warnings={len(warnings)} "
          f"coverage={coverage.get('annotation_coverage')}")
    return 0


# ---------------------------------------------------------------- repair

def cmd_repair(args):
    notes_path = os.path.join(args.work, "notes.json")
    notes = load_json(notes_path)
    if notes is None:
        print("notes.json unreadable", file=sys.stderr)
        return 2
    note_ids = {n.get("note_id") for n in notes.get("notes", [])}
    doc_ids = {d.get("doc_id") for d in notes.get("documents", [])}
    actions = []
    for n in notes.get("notes", []):
        kept = []
        for l in n.get("links") or []:
            if l.get("to") in note_ids or l.get("to") in doc_ids:
                kept.append(l)
            else:
                actions.append({"action": "drop_dangling_link",
                                "note_id": n.get("note_id"),
                                "to": l.get("to")})
        n["links"] = kept
    seen = {}
    merged_notes = []
    for n in notes.get("notes", []):
        fp = (norm(n.get("title")), norm(n.get("body")))
        if fp in seen:
            keep = seen[fp]
            have = {(a.get("doc_id"), norm(a.get("quote")))
                    for a in keep.get("anchors") or []}
            for a in n.get("anchors") or []:
                if (a.get("doc_id"), norm(a.get("quote"))) not in have:
                    keep.setdefault("anchors", []).append(a)
            keep_links = {(l.get("to"), l.get("relation"))
                          for l in keep.get("links") or []}
            for l in n.get("links") or []:
                if (l.get("to"), l.get("relation")) not in keep_links:
                    keep.setdefault("links", []).append(l)
            actions.append({"action": "merge_duplicate_note",
                            "kept": keep.get("note_id"),
                            "merged": n.get("note_id")})
        else:
            seen[fp] = n
            merged_notes.append(n)
    notes["notes"] = merged_notes
    for a in actions:
        notes.setdefault("change_log", []).append(
            {"repair": a, "by": "notes_build.py repair"})
    write_json(notes_path, notes)
    write_json(os.path.join(args.work, "repair-plan.json"),
               {"actions": actions})
    print(f"REPAIR actions={len(actions)}")
    return 0


# ---------------------------------------------------------------- v3 extraction

SECTION_LEADS = [
    "abstract", "introduction", "background", "methods", "method",
    "materials and methods", "experimental", "results", "discussion",
    "conclusion", "conclusions", "references", "bibliography",
    "acknowledgments", "acknowledgements", "funding", "appendix",
    "摘要", "引言", "背景", "方法", "实验", "结果", "讨论", "结论",
    "参考文献", "致谢", "附录",
]
REFERENCE_LEADS = {"references", "bibliography", "参考文献"}
ADMIN_LEADS = {"acknowledgments", "acknowledgements", "funding",
               "致谢"}

DEF_PATTERNS = [
    (re.compile(r"([A-Z][A-Za-z0-9\-]{1,30}(?: [A-Za-z0-9\-]{1,30}){0,4})"
                r"(?:\s*\([A-Z]{2,6}\))?\s+is defined as\b"), 1),
    (re.compile(r"([A-Za-z][A-Za-z0-9\-]{1,30}(?: [A-Za-z0-9\-]{1,30}){0,4})"
                r"(?:\s*\([A-Z]{2,6}\))?\s+refers to\b"), 1),
    (re.compile(r"([A-Za-z][A-Za-z0-9\-]{1,30}(?: [A-Za-z0-9\-]{1,30}){0,4})"
                r"(?:\s*\([A-Z]{2,6}\))?\s+is known as\b"), 1),
    (re.compile(r"称为\s*([^\s，。；：]{2,24})"), 1),
    (re.compile(r"([^\s，。；：]{2,24})是指"), 1),
    (re.compile(r"定义为\s*([^\s，。；：]{2,24})"), 1),
    (re.compile(r"([A-Za-z][A-Za-z\- ]{3,40})\s*\(([A-Z]{2,6})\)"), 2),
]
GENERIC_TERMS = {"the", "this", "it", "we", "they", "a", "an",
                 "结果", "方法", "研究", "实验", "数据", "分析"}
METHOD_CUES = ["prepared by", "was prepared", "were prepared",
               "followed by", "using", "we used", "was measured",
               "were measured", "procedure", "protocol", "synthesized",
               "采用", "通过", "制备", "测量", "步骤", "方法为", "使用"]
LIMIT_CUES = ["however", "not quantified", "not measured",
              "limitation", "does not", "disappears", "fails",
              "局限", "不足", "未量化", "未测量", "然而", "但是", "缺点"]
CONCLUSION_CUES = ["therefore", "thus", "conclude", "conclusion",
                   "show that", "shows that", "demonstrate",
                   "indicate that", "indicates", "suggest that",
                   "因此", "表明", "结论", "显示", "说明了", "证明"]
USE_CUES = ["used for", "applied", "application", "useful for",
            "用于", "应用", "可用于"]
DOUBT_CUES = ["?", "？", "ask", "verify", "check", "doubt",
              "疑问", "待验证", "核实", "为什么", "是否"]
CONDITION_CUES = ["under condition", "under the condition",
                  "when ", "at ph", "适用于", "条件下", "条件时"]
# Condition clauses are extracted as clauses, never by single-char
# substring: v3's bare "在" cue matched almost any Chinese sentence
# and silently filled method-card applicability with arbitrary text.
CONDITION_PATTERNS = [
    re.compile(r"\bwhen\s+([^,.;]{4,60})", re.I),
    re.compile(r"\bunder\s+(?:the\s+)?(?:conditions?\s+of\s+)?"
               r"([^,.;]{4,60})", re.I),
    re.compile(r"\bat\s+(pH\s*[\d.]+|[^,.;]{0,24}?\b(?:°C|℃|K)\b)",
               re.I),
    re.compile(r"\bfor\s+([^,.;]{4,40}?\b(?:samples?|systems?|"
               r"materials?|cases?)\b)", re.I),
    re.compile(r"在([^，。；]{2,24}条件下)"),
    re.compile(r"当([^，。；]{2,24}时)"),
    re.compile(r"适用于([^，。；]{2,30})"),
    re.compile(r"([^，。；]{2,24}条件下)"),
]
# Concept-relation patterns: (regex with groups subject, object,
# relation label). Subject/object must resolve to concept terms or
# noun phrases; every triple keeps its sentence anchor.
RELATION_PATTERNS = [
    (re.compile(r"(.{2,60}?)\s+(?:inhibits?|suppress(?:es)?|"
                r"reduces?|lowers?|decreases?)\s+(?:the\s+)?"
                r"(.{2,60}?)(?:\.|,|;|$)"), "inhibits"),
    (re.compile(r"(.{2,60}?)\s+(?:promotes?|enhances?|increases?|"
                r"raises?|improves?)\s+(?:the\s+)?"
                r"(.{2,60}?)(?:\.|,|;|$)"), "promotes"),
    (re.compile(r"(.{2,60}?)\s+(?:causes?|leads to|results in)\s+"
                r"(?:the\s+)?(.{2,60}?)(?:\.|,|;|$)"), "causes"),
    (re.compile(r"(.{2,60}?)\s+(?:depends on|requires)\s+"
                r"(?:the\s+)?(.{2,60}?)(?:\.|,|;|$)"), "depends_on"),
    (re.compile(r"(.{2,60}?)\s+(?:is used for|is applied to|"
                r"serves as)\s+(?:the\s+)?(.{2,60}?)(?:\.|,|;|$)"),
     "used_for"),
    (re.compile(r"(.{2,60}?)\s+(?:affects?|influences?|"
                r"determines?)\s+(?:the\s+)?(.{2,60}?)(?:\.|,|;|$)"),
     "affects"),
    (re.compile(r"([^，。；]{2,30}?)(?:抑制|降低|减少了?|削弱)"
                r"([^，。；]{2,30}?)(?:。|，|；|$)"), "inhibits"),
    (re.compile(r"([^，。；]{2,30}?)(?:促进|提高|增加了?|增强)"
                r"([^，。；]{2,30}?)(?:。|，|；|$)"), "promotes"),
    (re.compile(r"([^，。；]{2,30}?)(?:导致|引起|造成)"
                r"([^，。；]{2,30}?)(?:。|，|；|$)"), "causes"),
    (re.compile(r"([^，。；]{2,30}?)(?:依赖于?|取决于)"
                r"([^，。；]{2,30}?)(?:。|，|；|$)"), "depends_on"),
    (re.compile(r"([^，。；]{2,30}?)(?:用于|应用于)"
                r"([^，。；]{2,30}?)(?:。|，|；|$)"), "used_for"),
    (re.compile(r"([^，。；]{2,30}?)(?:影响|决定了?)"
                r"([^，。；]{2,30}?)(?:。|，|；|$)"), "affects"),
]
RELATION_LABELS = {"inhibits", "promotes", "causes", "depends_on",
                   "used_for", "affects", "related_to"}
# Library-fact case questions are answered from computed inventory /
# structure facts, not from note-quote search.
LIBRARY_Q_PATTERNS = [
    ("duplicates", re.compile(
        r"duplicate|重复|副本|same file|identical", re.I)),
    ("aliases", re.compile(
        r"alias|别名|same (?:paper|work|document)|同一(?:文献|文件|论文)",
        re.I)),
    ("versions", re.compile(
        r"version|版本|revision|修订|supersed|取代|最新版", re.I)),
    ("metadata", re.compile(
        r"metadata|元数据|missing (?:field|metadata)|缺失.*(?:字段|信息)|"
        r"doi|作者|年份", re.I)),
    ("permissions", re.compile(
        r"permission|权限|readable|可读|access", re.I)),
    ("inventory", re.compile(
        r"how many (?:files|documents)|文件.*(?:数量|清单)|"
        r"inventory|盘点|目录", re.I)),
    ("coverage", re.compile(
        r"coverage|覆盖|uncovered|未覆盖|skipped|跳过", re.I)),
    ("conflicts", re.compile(
        r"conflict|冲突|inconsisten|不一致|contradict|矛盾", re.I)),
    ("retrieval", re.compile(
        r"retriev|search|检索|召回|find|查找", re.I)),
    ("failures", re.compile(
        r"fail|失败|corrupt|损坏|unreadable|无法读取|恢复", re.I)),
]
NUMERIC_RE = re.compile(r"\d+(?:\.\d+)?\s*(%|°|degrees|mg|ml|g\b|"
                        r"mm|cm|nm|µm|um|h\b|min|s\b|k\b|mpa|pa|"
                        r"mol|ppm|°c|℃|倍|个|次|小时|分钟)")


def _pdf_objects(data):
    objs = {}
    # First pass: header positions. Stream bodies are then sliced
    # by /Length when available (v4's regex slice truncated on
    # stream bytes containing "endstream"/"endobj" sequences and
    # on streams not newline-terminated).
    headers = [(int(m.group(1)), m.end())
               for m in re.finditer(rb"(\d+)\s+(\d+)\s+obj\b", data)]
    raw_bodies = {}
    for i, (num, start) in enumerate(headers):
        end = headers[i + 1][1] if i + 1 < len(headers) else len(data)
        raw_bodies[num] = data[start:end]
    int_objs = {}
    for num, body in raw_bodies.items():
        m = re.match(rb"\s*(\d+)\s*(?:endobj|$)", body)
        if m:
            int_objs[num] = int(m.group(1))

    def stream_length(dict_text):
        m = re.search(rb"/Length\s+(\d+)\s+(\d+)\s+R", dict_text)
        if m:
            return int_objs.get(int(m.group(1)))
        m = re.search(rb"/Length\s+(\d+)", dict_text)
        return int(m.group(1)) if m else None

    for num, body in raw_bodies.items():
        stream = None
        dict_text = body
        sm = re.search(rb"\bstream(\r\n|\n|\r)", body)
        if sm:
            dict_text = body[:sm.start()]
            sstart = sm.end()
            length = stream_length(dict_text)
            sliced = None
            if length is not None and sstart + length <= len(body):
                tail = body[sstart + length:sstart + length + 12]
                if re.match(rb"\s*endstream", tail):
                    sliced = body[sstart:sstart + length]
            if sliced is None:
                em = re.search(rb"\r?\nendstream|\rendstream|"
                               rb"endstream", body[sstart:])
                if em:
                    sliced = body[sstart:sstart + em.start()]
                    if sliced.endswith(b"\r\n"):
                        sliced = sliced[:-2]
                    elif sliced.endswith((b"\n", b"\r")):
                        sliced = sliced[:-1]
            stream = sliced
            em = re.search(rb"\bendobj\b", body[sstart:])
            if em and stream is None:
                dict_text = body[:sstart + em.start()]
        else:
            em = re.search(rb"\bendobj\b", body)
            if em:
                dict_text = body[:em.start()]
        objs[num] = (dict_text, stream)
    # object streams: embedded compressed objects
    for num, (dict_text, stream) in list(objs.items()):
        if stream is None or b"/ObjStm" not in dict_text:
            continue
        raw = _pdf_decode_stream(dict_text, stream)
        if raw is None:
            continue
        nm = re.search(rb"/N\s+(\d+)", dict_text)
        fm = re.search(rb"/First\s+(\d+)", dict_text)
        if not nm or not fm:
            continue
        count, first = int(nm.group(1)), int(fm.group(1))
        header = raw[:first].split()
        pairs = []
        for i in range(0, min(len(header), count * 2), 2):
            try:
                pairs.append((int(header[i]), int(header[i + 1])))
            except ValueError:
                break
        for j, (onum, off) in enumerate(pairs):
            end = first + (pairs[j + 1][1] if j + 1 < len(pairs)
                           else len(raw) - first)
            if onum not in objs:
                objs[onum] = (raw[first + off:end], None)
    return objs


def _pdf_unpredict(dict_text, data):
    """Undo PNG predictors (DecodeParms /Predictor >= 10), used by
    object/xref streams; v4 fed predictor bytes to the ObjStm
    parser and silently lost embedded objects."""
    pm = re.search(rb"/Predictor\s+(\d+)", dict_text)
    if not pm or int(pm.group(1)) < 10:
        return data
    cm = re.search(rb"/Columns\s+(\d+)", dict_text)
    cols = int(cm.group(1)) if cm else 1
    colors_m = re.search(rb"/Colors\s+(\d+)", dict_text)
    colors = int(colors_m.group(1)) if colors_m else 1
    bpp = max(1, colors)
    row_len = cols * bpp
    out = bytearray()
    prev = bytearray(row_len)
    pos = 0
    while pos + row_len + 1 <= len(data):
        ftype = data[pos]
        row = bytearray(data[pos + 1:pos + 1 + row_len])
        pos += row_len + 1
        if ftype == 1:
            for i in range(bpp, row_len):
                row[i] = (row[i] + row[i - bpp]) & 0xFF
        elif ftype == 2:
            for i in range(row_len):
                row[i] = (row[i] + prev[i]) & 0xFF
        elif ftype == 3:
            for i in range(row_len):
                left = row[i - bpp] if i >= bpp else 0
                row[i] = (row[i] + ((left + prev[i]) // 2)) & 0xFF
        elif ftype == 4:
            for i in range(row_len):
                a = row[i - bpp] if i >= bpp else 0
                b = prev[i]
                c = prev[i - bpp] if i >= bpp else 0
                p = a + b - c
                pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
                pred = a if (pa <= pb and pa <= pc) else \
                    (b if pb <= pc else c)
                row[i] = (row[i] + pred) & 0xFF
        out += row
        prev = row
    return bytes(out)


def _pdf_decode_stream(dict_text, raw):
    if raw is None:
        return None
    data = raw
    if b"ASCII85Decode" in dict_text:
        import base64
        try:
            data = base64.a85decode(
                re.sub(rb"\s+", b"", data).strip(b"<~>"),
                adobe=False)
        except Exception:
            return None
    if b"ASCIIHexDecode" in dict_text:
        hexs = re.sub(rb"[^0-9A-Fa-f]", b"", data)
        if len(hexs) % 2:
            hexs += b"0"
        try:
            data = bytes.fromhex(hexs.decode("ascii"))
        except ValueError:
            return None
    if b"FlateDecode" in dict_text:
        try:
            data = zlib.decompress(data)
        except zlib.error:
            try:
                data = zlib.decompress(data.strip())
            except zlib.error:
                return None
        return _pdf_unpredict(dict_text, data)
    if b"/Filter" in dict_text:
        return None  # unsupported filter; caller records failure
    return data


def _pdf_refs(text):
    return [int(x) for x in re.findall(rb"(\d+)\s+\d+\s+R", text)]


def _pdf_scan_string(data, i):
    """Balanced literal-string scan starting at data[i] == '('.
    Returns (raw_including_parens, end_index)."""
    depth = 1
    k = i + 1
    n = len(data)
    while k < n and depth:
        c = data[k:k + 1]
        if c == b"\\":
            k += 2
            continue
        if c == b"(":
            depth += 1
        elif c == b")":
            depth -= 1
        k += 1
    return data[i:k], k


def _pdf_scan_value(data, i):
    """Scan one PDF value at data[i:]; returns (raw, end)."""
    n = len(data)
    while i < n and data[i:i + 1] in b" \t\r\n\x00\x0c":
        i += 1
    if i >= n:
        return None, i
    c = data[i:i + 1]
    if c == b"(":
        return _pdf_scan_string(data, i)
    if c == b"<" and data[i + 1:i + 2] != b"<":
        j = data.find(b">", i)
        return (data[i:j + 1], j + 1) if j >= 0 else (None, n)
    if c == b"[":
        depth = 1
        j = i + 1
        while j < n and depth:
            cc = data[j:j + 1]
            if cc == b"(":
                _s, j = _pdf_scan_string(data, j)
                continue
            if cc == b"[":
                depth += 1
            elif cc == b"]":
                depth -= 1
            j += 1
        return data[i:j], j
    if c == b"<":
        depth = 1
        j = i + 2
        while j < n and depth:
            if data[j:j + 2] == b"<<":
                depth += 1
                j += 2
                continue
            if data[j:j + 2] == b">>":
                depth -= 1
                j += 2
                continue
            if data[j:j + 1] == b"(":
                _s, j = _pdf_scan_string(data, j)
                continue
            j += 1
        return data[i:j], j
    m = re.match(rb"\d+\s+\d+\s+R|/[^\s<>\[\]()/%]+|"
                 rb"-?\d+(?:\.\d+)?|true|false|null", data[i:])
    if m:
        return m.group(0), i + len(m.group(0))
    return None, i + 1


def _pdf_get(dict_text, key):
    # v4's regex truncated literal strings at the first ')',
    # mangling annotation comments containing parentheses.
    m = re.search(rb"/" + re.escape(key) + rb"(?![\w])", dict_text)
    if not m:
        return None
    raw, _end = _pdf_scan_value(dict_text, m.end())
    return raw


def _pdf_string_bytes(raw):
    if raw is None:
        return b""
    raw = raw.strip()
    if raw.startswith(b"<"):
        hexs = re.sub(rb"\s+", b"", raw[1:-1])
        if len(hexs) % 2:
            hexs += b"0"
        try:
            return bytes.fromhex(hexs.decode("ascii"))
        except ValueError:
            return b""
    if not raw.startswith(b"("):
        return b""
    inner = raw[1:-1] if raw.endswith(b")") else raw[1:]
    out = bytearray()
    i = 0
    while i < len(inner):
        c = inner[i:i + 1]
        if c == b"\\" and i + 1 < len(inner):
            nxt = inner[i + 1:i + 2]
            mapping = {b"n": b"\n", b"r": b"\r", b"t": b"\t",
                       b"b": b"\b", b"f": b"\f", b"(": b"(",
                       b")": b")", b"\\": b"\\"}
            if nxt in mapping:
                out += mapping[nxt]
                i += 2
            elif nxt in (b"\n", b"\r"):
                i += 2
                if nxt == b"\r" and inner[i:i + 1] == b"\n":
                    i += 1
            elif nxt.isdigit():
                j = i + 1
                oct_digits = b""
                while j < len(inner) and len(oct_digits) < 3 and \
                        inner[j:j + 1].isdigit():
                    oct_digits += inner[j:j + 1]
                    j += 1
                out.append(int(oct_digits, 8) & 0xFF)
                i = j
            else:
                out += nxt
                i += 2
        else:
            out += c
            i += 1
    return bytes(out)


def _pdf_string(raw):
    b = _pdf_string_bytes(raw)
    if b.startswith(b"\xfe\xff"):
        return b[2:].decode("utf-16-be", errors="replace")
    if b.startswith(b"\xff\xfe"):
        return b[2:].decode("utf-16-le", errors="replace")
    return b.decode("latin-1", errors="replace")


def _pdf_get_string(dict_text, key, objs):
    """String value of /key, resolving an indirect reference.
    v4 fed the literal text '20 0 R' to the string decoder and
    produced garbage comments for indirect /Contents."""
    raw = _pdf_get(dict_text, key)
    if raw is None:
        return ""
    m = re.match(rb"(\d+)\s+\d+\s+R", raw.strip())
    if m and objs and int(m.group(1)) in objs:
        body = objs[int(m.group(1))][0].strip()
        val, _e = _pdf_scan_value(body, 0)
        return _pdf_string(val)
    return _pdf_string(raw)


def _pdf_get_array_nums(dict_text, key, objs):
    raw = _pdf_get(dict_text, key)
    if raw is None:
        return []
    m = re.match(rb"(\d+)\s+\d+\s+R", raw.strip())
    if m and objs and int(m.group(1)) in objs:
        raw = objs[int(m.group(1))][0]
    return [float(v) for v in
            re.findall(rb"-?\d+(?:\.\d+)?", raw or b"")]


def _pdf_tounicode(objs, font_num):
    """(code_length, {code: str}) from a font's /ToUnicode CMap.
    Without this, CID-font text (most Chinese PDFs) decoded as
    raw glyph-id bytes — silent garbage (v4)."""
    if font_num not in objs:
        return None
    raw = _pdf_get(objs[font_num][0], b"ToUnicode")
    if raw is None:
        return None
    m = re.match(rb"(\d+)\s+\d+\s+R", raw.strip())
    if not m or int(m.group(1)) not in objs:
        return None
    tnum = int(m.group(1))
    data = _pdf_decode_stream(objs[tnum][0], objs[tnum][1])
    if not data:
        return None
    codelen = 2
    cm = re.search(rb"begincodespacerange\s*<([0-9A-Fa-f]+)>", data)
    if cm:
        codelen = max(1, len(cm.group(1)) // 2)
    mapping = {}

    def dst_text(hexs):
        b = bytes.fromhex(hexs.decode("ascii"))
        return b.decode("utf-16-be", errors="replace")

    for bm in re.finditer(rb"beginbfchar(.*?)endbfchar", data, re.S):
        for pm in re.finditer(rb"<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>",
                              bm.group(1)):
            mapping[int(pm.group(1), 16)] = dst_text(pm.group(2))
    for bm in re.finditer(rb"beginbfrange(.*?)endbfrange", data, re.S):
        for pm in re.finditer(
                rb"<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>\s*"
                rb"(?:<([0-9A-Fa-f]+)>|\[(.*?)\])",
                bm.group(1), re.S):
            lo, hi = int(pm.group(1), 16), int(pm.group(2), 16)
            if pm.group(3):
                base = int(pm.group(3), 16)
                width = len(pm.group(3))
                for code in range(lo, hi + 1):
                    mapping[code] = dst_text(
                        ("%0*X" % (width, base + code - lo))
                        .encode("ascii"))
            else:
                dsts = re.findall(rb"<([0-9A-Fa-f]+)>", pm.group(4))
                for i, d in enumerate(dsts):
                    if lo + i <= hi:
                        mapping[lo + i] = dst_text(d)
    return (codelen, mapping) if mapping else None


def _pdf_font_maps(page_dict, objs):
    """{resource_name: (codelen, map)} for fonts with ToUnicode."""
    out = {}
    raw = _pdf_get(page_dict, b"Resources")
    if raw is None:
        return out
    m = re.match(rb"(\d+)\s+\d+\s+R", raw.strip())
    res_text = objs[int(m.group(1))][0] \
        if m and int(m.group(1)) in objs else raw
    fraw = _pdf_get(res_text, b"Font")
    if fraw is None:
        return out
    m = re.match(rb"(\d+)\s+\d+\s+R", fraw.strip())
    font_text = objs[int(m.group(1))][0] \
        if m and int(m.group(1)) in objs else fraw
    for fm in re.finditer(rb"/([^\s<>\[\]()/%]+)\s+(\d+)\s+\d+\s+R",
                          font_text):
        name = fm.group(1).decode("latin-1")
        tu = _pdf_tounicode(objs, int(fm.group(2)))
        if tu:
            out[name] = tu
    return out


def _pdf_content_runs(stream, font_maps=None):
    """Extract text runs (x, y, size, text) from a content stream.
    font_maps: {resource name: (code_length, {code: str})} from
    /ToUnicode CMaps; CID text is decoded through the current
    font's map instead of as raw glyph-id bytes."""
    font_maps = font_maps or {}
    runs = []
    tx = ty = 0.0
    size = 10.0
    leading = 12.0
    font_name = None
    ctm = (1.0, 0.0, 0.0, 1.0, 0.0, 0.0)
    ctm_stack = []
    i = 0
    n = len(stream)
    operands = []

    def decode(b):
        tu = font_maps.get(font_name) if font_name else None
        if not tu:
            if b.startswith(b"\xfe\xff"):
                return b[2:].decode("utf-16-be", errors="replace")
            if b.startswith(b"\xff\xfe"):
                return b[2:].decode("utf-16-le", errors="replace")
            return b.decode("latin-1", errors="replace")
        codelen, mapping = tu
        out = []
        for k in range(0, len(b) - codelen + 1, codelen):
            code = int.from_bytes(b[k:k + codelen], "big")
            ch = mapping.get(code)
            if ch is None:
                ch = chr(code) if 0x20 <= code < 0x7F else ""
            out.append(ch)
        return "".join(out)

    def emit(text):
        a, b_, c_, d, e, f = ctm
        x = a * tx + c_ * ty + e
        y = b_ * tx + d * ty + f
        scale = (a * a + b_ * b_) ** 0.5 or 1.0
        runs.append((x, y, size * scale, text))

    def advance(text):
        nonlocal tx
        w = sum(1.0 if ord(ch) > 0x2E7F else 0.5 for ch in text)
        tx += w * size

    while i < n:
        c = stream[i:i + 1]
        if c in b" \t\r\n\x00\x0c":
            i += 1
            continue
        if c == b"%":
            j = stream.find(b"\n", i)
            i = n if j < 0 else j + 1
            continue
        if c == b"(":
            s, i = _pdf_scan_string(stream, i)
            operands.append(("str", _pdf_string_bytes(s)))
            continue
        if c == b"<" and stream[i + 1:i + 2] != b"<":
            j = stream.find(b">", i)
            if j < 0:
                break
            operands.append(
                ("str", _pdf_string_bytes(stream[i:j + 1])))
            i = j + 1
            continue
        if c == b"<":
            _raw, i = _pdf_scan_value(stream, i)
            operands.append(("dict", None))
            continue
        if c == b"[":
            depth = 1
            j = i + 1
            parts = []
            while j < n and depth:
                cc = stream[j:j + 1]
                if cc == b"(":
                    s, j = _pdf_scan_string(stream, j)
                    parts.append(("str", _pdf_string_bytes(s)))
                    continue
                if cc == b"<" and stream[j + 1:j + 2] != b"<":
                    # hex strings inside TJ arrays (v4 skipped
                    # them, losing whole CID-font lines)
                    k = stream.find(b">", j)
                    if k < 0:
                        break
                    parts.append(
                        ("str", _pdf_string_bytes(stream[j:k + 1])))
                    j = k + 1
                    continue
                if cc == b"[":
                    depth += 1
                elif cc == b"]":
                    depth -= 1
                else:
                    m = re.match(rb"-?\d+(?:\.\d+)?", stream[j:])
                    if m:
                        parts.append(("num", float(m.group(0))))
                        j += len(m.group(0))
                        continue
                j += 1
            operands.append(("arr", parts))
            i = j
            continue
        m = re.match(rb"/[^\s<>\[\]()/%]+", stream[i:])
        if m:
            operands.append(
                ("name", m.group(0)[1:].decode("latin-1")))
            i += len(m.group(0))
            continue
        m = re.match(rb"-?\d+(?:\.\d+)?", stream[i:])
        if m:
            operands.append(("num", float(m.group(0))))
            i += len(m.group(0))
            continue
        m = re.match(rb"[A-Za-z'\"*]+", stream[i:])
        if m:
            op = m.group(0).decode("latin-1")
            i += len(m.group(0))
            nums = [v for t, v in operands if t == "num"]
            strs = [v for t, v in operands if t == "str"]
            names = [v for t, v in operands if t == "name"]
            if op == "q":
                ctm_stack.append(ctm)
            elif op == "Q":
                if ctm_stack:
                    ctm = ctm_stack.pop()
            elif op == "cm" and len(nums) >= 6:
                ma, mb, mc, md, me, mf = nums[-6:]
                a, b_, c_, d, e, f = ctm
                ctm = (ma * a + mb * c_, ma * b_ + mb * d,
                       mc * a + md * c_, mc * b_ + md * d,
                       me * a + mf * c_ + e, me * b_ + mf * d + f)
            elif op == "BT":
                tx = ty = 0.0
            elif op == "Tm" and len(nums) >= 6:
                tx, ty = nums[4], nums[5]
            elif op in ("Td", "TD") and len(nums) >= 2:
                tx += nums[0]
                ty += nums[1]
                if op == "TD":
                    leading = -nums[1]
            elif op == "TL" and nums:
                leading = nums[0]
            elif op == "T*":
                ty -= leading
                tx = 0.0
            elif op == "Tf" and nums:
                size = nums[-1]
                if names:
                    font_name = names[-1]
            elif op == "Tj" and strs:
                text = decode(strs[-1])
                emit(text)
                advance(text)
            elif op == "TJ":
                arrs = [v for t, v in operands if t == "arr"]
                if arrs:
                    text = ""
                    for t, v in arrs[-1]:
                        if t == "str":
                            text += decode(v)
                        elif t == "num" and v < -120:
                            text += " "
                    emit(text)
                    advance(text)
            elif op in ("'", '"') and strs:
                ty -= leading
                tx = 0.0
                text = decode(strs[-1])
                emit(text)
                advance(text)
            operands = []
            continue
        i += 1
    return [r for r in runs if r[3].strip()]


def _pdf_lines(runs):
    if not runs:
        return [], 1
    ordered = sorted(runs, key=lambda r: (-r[1], r[0]))
    lines = []
    for r in ordered:
        placed = False
        for ln in lines:
            if abs(ln[0][1] - r[1]) <= max(2.0, r[2] * 0.5):
                ln.append(r)
                placed = True
                break
        if not placed:
            lines.append([r])
    lines.sort(key=lambda ln: -ln[0][1])
    # two-column detection by line x-start clustering
    starts = sorted(min(r[0] for r in ln) for ln in lines)
    columns = 1
    split = None
    for a, b in zip(starts, starts[1:]):
        if b - a > 60:
            left = [ln for ln in lines if min(r[0] for r in ln) <= a]
            right = [ln for ln in lines if min(r[0] for r in ln) > a]
            if len(left) >= 3 and len(right) >= 3:
                columns = 2
                split = a
            break
    if columns == 2:
        left = [ln for ln in lines if min(r[0] for r in ln) <= split]
        right = [ln for ln in lines if min(r[0] for r in ln) > split]
        ordered_lines = left + right
    else:
        ordered_lines = lines
    out = []
    for ln in ordered_lines:
        ln.sort(key=lambda r: r[0])
        text = ""
        for r in ln:
            if text and not text.endswith((" ", "-")):
                text += " "
            text += r[3]
        out.append({"text": text.strip(),
                    "x": min(r[0] for r in ln), "y": ln[0][1],
                    "size": max(r[2] for r in ln)})
    return [o for o in out if o["text"]], columns


PDF_KIND = {"Highlight": "highlight", "Underline": "underline",
            "Squiggly": "underline", "StrikeOut": "underline",
            "Text": "margin_note", "FreeText": "margin_note",
            "Ink": "handwriting", "Square": "margin_note",
            "Circle": "margin_note", "Caret": "margin_note",
            "Stamp": "margin_note"}


def pdf_extract(path):
    """Return {pages, encrypted, failures}. Pages carry text lines
    and annotation records with covered-text quotes."""
    result = {"pages": [], "encrypted": False, "failures": []}
    try:
        with open(path, "rb") as f:
            data = f.read()
    except OSError as e:
        result["failures"].append(f"unreadable: {e}")
        return result
    if not data.startswith(b"%PDF"):
        result["failures"].append("not a PDF file (no %PDF header)")
        return result
    if b"/Encrypt" in data:
        result["encrypted"] = True
    objs = _pdf_objects(data)
    if not objs:
        result["failures"].append("no PDF objects parsed")
        return result

    def page_order():
        catalog = None
        for num, (dt, _) in objs.items():
            if b"/Catalog" in dt:
                catalog = num
                break
        pages = []

        def walk(num, depth=0):
            if depth > 8 or num not in objs:
                return
            dt = objs[num][0]
            if b"/Page" in dt and b"/Pages" not in dt:
                pages.append(num)
                return
            kids = _pdf_get(dt, b"Kids")
            if kids:
                for ref in _pdf_refs(kids):
                    walk(ref, depth + 1)

        if catalog is not None:
            pref = _pdf_get(objs[catalog][0], b"Pages")
            if pref:
                refs = _pdf_refs(pref)
                if refs:
                    walk(refs[0])
        if not pages:
            pages = sorted(num for num, (dt, _) in objs.items()
                           if b"/Type" in dt and
                           re.search(rb"/Type\s*/Page\b", dt))
        return pages

    for pno, pnum in enumerate(page_order(), 1):
        dt = objs[pnum][0]
        page = {"page": pno, "lines": [], "columns": 1,
                "annotations": [], "text": ""}
        runs = []
        font_maps = _pdf_font_maps(dt, objs)
        contents = _pdf_get(dt, b"Contents")
        content_refs = _pdf_refs(contents) if contents else []
        for cref in content_refs:
            if cref in objs and objs[cref][1] is not None:
                raw = _pdf_decode_stream(objs[cref][0],
                                         objs[cref][1])
                if raw is None:
                    result["failures"].append(
                        f"page {pno}: content stream filter "
                        f"unsupported")
                else:
                    runs += _pdf_content_runs(raw, font_maps)
        lines, columns = _pdf_lines(runs)
        page["lines"] = lines
        page["columns"] = columns
        page["text"] = "\n".join(ln["text"] for ln in lines)

        annot_refs = []
        annots_raw = _pdf_get(dt, b"Annots")
        if annots_raw:
            if annots_raw.strip().startswith(b"["):
                annot_refs = _pdf_refs(annots_raw)
            else:
                refs = _pdf_refs(annots_raw)
                if refs and refs[0] in objs:
                    annot_refs = _pdf_refs(objs[refs[0]][0])
        for aref in annot_refs:
            if aref not in objs:
                continue
            adt = objs[aref][0]
            subtype_raw = _pdf_get(adt, b"Subtype") or b""
            subtype = subtype_raw.decode("latin-1").lstrip("/")
            kind = PDF_KIND.get(subtype)
            if kind is None:
                continue
            rect = None
            nums = _pdf_get_array_nums(adt, b"QuadPoints", objs)
            if len(nums) >= 8:
                xs = nums[0::2]
                ys = nums[1::2]
                rect = [min(xs), min(ys), max(xs), max(ys)]
            else:
                nums = _pdf_get_array_nums(adt, b"Rect", objs)
                if len(nums) == 4:
                    rect = [min(nums[0], nums[2]), min(nums[1], nums[3]),
                            max(nums[0], nums[2]),
                            max(nums[1], nums[3])]
            color = ""
            cnums = _pdf_get_array_nums(adt, b"C", objs)
            if len(cnums) == 3:
                color = "#%02X%02X%02X" % tuple(
                    max(0, min(255, round(c * 255)))
                    for c in cnums)
            contents_text = _pdf_get_string(adt, b"Contents", objs)
            author = _pdf_get_string(adt, b"T", objs)
            covered = ""
            if rect and runs:
                def run_center(r):
                    w = sum(1.0 if ord(ch) > 0x2E7F else 0.5
                            for ch in r[3]) * r[2]
                    return r[0] + w / 2
                picked = [r for r in runs
                          if rect[0] - 2 <= run_center(r)
                          <= rect[2] + 2
                          and rect[1] - r[2] <= r[1]
                          <= rect[3] + r[2] * 0.35]
                if not picked and kind in ("margin_note",
                                           "handwriting"):
                    # margin marks sit beside the text: anchor to
                    # the single line with the largest vertical
                    # overlap between its text box [y, y+size] and
                    # the mark's rect
                    by_line = {}
                    for r in runs:
                        overlap = min(r[1] + r[2], rect[3]) - \
                            max(r[1], rect[1])
                        if overlap > 0:
                            by_line.setdefault(round(r[1], 1),
                                               []).append(
                                                   (overlap, r))
                    if by_line:
                        best_y = max(
                            by_line,
                            key=lambda yy: sum(o for o, _r
                                               in by_line[yy]))
                        picked = [r for _o, r in by_line[best_y]]
                picked.sort(key=lambda r: (-r[1], r[0]))
                covered = " ".join(r[3] for r in picked).strip()
                covered = re.sub(r"\s+", " ", covered)
            page["annotations"].append({
                "kind": kind, "subtype": subtype, "page": pno,
                "rect": rect, "color": color,
                "quote": covered,
                "comment": contents_text.strip(),
                "author": author,
                "anchor_status": ("verified" if covered
                                  else "unverified"),
                "locator": f"p.{pno}"})
        result["pages"].append(page)
    if result["encrypted"] and not any(
            p["text"] for p in result["pages"]):
        result["failures"].append(
            "encrypted PDF: no text layer could be decoded")
    return result


# ------------------------------------------------------------ other carriers

def docx_extract(path):
    result = {"paragraphs": [], "annotations": [], "failures": []}
    try:
        zf = zipfile.ZipFile(path)
    except (OSError, zipfile.BadZipFile) as e:
        result["failures"].append(f"docx unreadable: {e}")
        return result
    W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    import xml.etree.ElementTree as ET

    def text_of(elem):
        return "".join(t.text or "" for t in elem.iter(W + "t"))

    comments = {}
    try:
        root = ET.fromstring(zf.read("word/comments.xml"))
        for c in root.iter(W + "comment"):
            cid = c.get(W + "id")
            comments[cid] = {
                "comment": text_of(c).strip(),
                "author": c.get(W + "author") or "",
                "date": c.get(W + "date") or ""}
    except (KeyError, ET.ParseError):
        pass
    try:
        root = ET.fromstring(zf.read("word/document.xml"))
    except (KeyError, ET.ParseError) as e:
        result["failures"].append(f"docx document.xml unreadable: {e}")
        return result
    covered = {}
    active = {}
    for elem in root.iter():
        if elem.tag == W + "commentRangeStart":
            # Word allows overlapping comment ranges; v4 tracked a
            # single "current" range, so the outer comment lost
            # its covered text and the inner one was truncated.
            active[elem.get(W + "id")] = []
        elif elem.tag == W + "commentRangeEnd":
            cid = elem.get(W + "id")
            if cid in active:
                covered[cid] = "".join(active.pop(cid)).strip()
        elif elem.tag == W + "t":
            for buf in active.values():
                buf.append(elem.text or "")
    for p in root.iter(W + "p"):
        style = ""
        ppr = p.find(W + "pPr")
        if ppr is not None:
            st = ppr.find(W + "pStyle")
            if st is not None:
                style = st.get(W + "val") or ""
        text = text_of(p).strip()
        if text:
            result["paragraphs"].append(
                {"text": text, "style": style, "page": None})
    for cid, c in sorted(comments.items()):
        result["annotations"].append({
            "kind": "comment", "page": None, "color": "",
            "quote": covered.get(cid, ""),
            "comment": c["comment"], "author": c["author"],
            "date": c["date"],
            "anchor_status": ("verified" if covered.get(cid)
                              else "unverified"),
            "locator": "docx comment"})
    return result


def html_extract(path):
    result = {"paragraphs": [], "annotations": [], "failures": []}
    try:
        raw = read_text_file(path)
    except OSError as e:
        result["failures"].append(f"html unreadable: {e}")
        return result
    raw = re.sub(r"(?is)<(script|style)\b.*?</\1>", " ", raw)
    raw = re.sub(r"(?s)<!--.*?-->", " ", raw)
    heading = ""
    token_re = re.compile(
        r"(?is)<(h[1-6]|p|li|mark|blockquote)\b[^>]*>(.*?)</\1>")
    mark_re = re.compile(r"(?is)<mark\b[^>]*>(.*?)</mark>")

    def clean(s):
        s = re.sub(r"(?s)<[^>]+>", " ", s)
        return re.sub(r"\s+", " ", html_lib.unescape(s)).strip()

    def add_mark(inner):
        text = clean(inner)
        if text:
            result["annotations"].append({
                "kind": "highlight", "page": None, "color": "",
                "quote": text, "comment": "", "author": "",
                "anchor_status": "verified",
                "locator": heading or "html"})

    for m in token_re.finditer(raw):
        tag, inner = m.group(1).lower(), m.group(2)
        text = clean(inner)
        if not text:
            continue
        if tag.startswith("h"):
            heading = text
            result["paragraphs"].append(
                {"text": text, "style": "heading", "page": None})
        elif tag == "mark":
            add_mark(inner)
            result["paragraphs"].append(
                {"text": text, "style": "", "page": None})
        else:
            # marks nested inside p/li/blockquote were consumed
            # by the outer match in v4 and never became
            # annotations — the common web-clip shape.
            for mm in mark_re.finditer(inner):
                add_mark(mm.group(1))
            result["paragraphs"].append(
                {"text": text, "style": "", "page": None})
    if not result["paragraphs"]:
        text = clean(raw)
        if text:
            result["paragraphs"].append(
                {"text": text, "style": "", "page": None})
    return result


def text_extract(path):
    result = {"paragraphs": [], "annotations": [], "failures": []}
    try:
        raw = read_text_file(path)
    except OSError as e:
        result["failures"].append(f"text unreadable: {e}")
        return result
    heading = ""
    # Line-based paragraphing: a heading line starts a new section
    # even when no blank line separates it from the body (v3's
    # block split glued "Abstract\n<text>" into front matter and
    # section detection silently collapsed).
    buf = []

    def flush():
        if not buf:
            return
        text = re.sub(r"\s+", " ", " ".join(buf)).strip()
        buf.clear()
        if not text:
            return
        for hm2 in re.finditer(r"==(.+?)==\s*", text + " ", re.S):
            result["annotations"].append({
                "kind": "highlight", "page": None, "color": "",
                "quote": re.sub(r"\s+", " ", hm2.group(1)).strip(),
                "comment": "", "author": "",
                "anchor_status": "verified",
                "locator": heading or "text"})
        result["paragraphs"].append(
            {"text": text.replace("==", ""), "style": "",
             "page": None})

    for line in raw.splitlines():
        stripped = line.strip()
        if not stripped:
            flush()
            continue
        hm = re.match(r"^(#{1,6})\s+(.+)$", stripped)
        if hm:
            flush()
            heading = hm.group(2).strip()
            result["paragraphs"].append(
                {"text": heading, "style": "heading", "page": None})
            continue
        if _is_heading(stripped):
            flush()
            heading = stripped.rstrip(".:：")
            result["paragraphs"].append(
                {"text": heading, "style": "heading", "page": None})
            continue
        buf.append(stripped)
    flush()
    return result


def _rec_key(k):
    return re.sub(r"[^a-z0-9\u4e00-\u9fff]+", "", str(k).lower())


def _annotation_from_record(rec, source_file):
    # Keys are matched after stripping case/punctuation, and the
    # alias sets cover Zotero camelCase exports and Chinese
    # spreadsheet headers — v4 matched exact lowercase English
    # keys only, so those exports silently yielded zero records.
    norm_rec = {}
    for rk, rv in rec.items():
        norm_rec.setdefault(_rec_key(rk), rv)

    def pick(*keys):
        for k in keys:
            rv = norm_rec.get(_rec_key(k))
            if rv not in (None, ""):
                return rv
        return None

    quote = pick("quote", "highlight", "selected_text", "text",
                 "content", "passage", "annotationText",
                 "highlighted_text", "excerpt", "原文", "划线文本",
                 "高亮文本", "选中文本", "摘录")
    comment = pick("comment", "note", "annotation", "remark",
                   "annotationComment", "批注", "注释", "评论",
                   "备注", "笔记") or ""
    if quote is None and not comment:
        return None
    page = pick("page", "page_number", "pageno",
                "annotationPageLabel", "页码", "页")
    if page is not None and not isinstance(page, int):
        pm = re.search(r"\d+", str(page))
        page = int(pm.group(0)) if pm else None
    kind_raw = str(pick("kind", "type", "annotation_type",
                        "annotationType", "类型") or
                   "highlight").lower()
    kind = {"highlight": "highlight", "underline": "underline",
            "note": "margin_note", "comment": "comment",
            "margin": "margin_note", "handwriting": "handwriting",
            "ink": "handwriting", "text": "margin_note",
            "image": "clip", "clip": "clip",
            "bookmark": "bookmark", "高亮": "highlight",
            "划线": "underline", "批注": "margin_note",
            "手写": "handwriting"}.get(kind_raw, "highlight")
    return {"kind": kind, "page": page,
            "color": str(pick("color", "colour", "annotationColor",
                              "颜色") or ""),
            "quote": str(quote or "").strip(),
            "comment": str(comment).strip(),
            "author": str(pick("author", "creator", "作者") or ""),
            "doc_hint": str(pick("doc_id", "file", "document",
                                 "source", "文件", "来源", "文献")
                            or ""),
            "anchor_status": "unverified",
            "locator": (f"p.{page}" if page else "export"),
            "source_file": source_file}


def json_annotations(path):
    data = load_json(path)
    found = []

    def walk(node):
        if isinstance(node, list):
            for item in node:
                walk(item)
        elif isinstance(node, dict):
            keys = {_rec_key(k) for k in node}
            if keys & {"quote", "highlight", "selectedtext",
                       "annotationtext", "highlightedtext",
                       "excerpt", "原文", "划线文本"} and \
                    keys & {"page", "comment", "note", "color",
                            "kind", "type", "annotation",
                            "annotationcomment",
                            "annotationpagelabel",
                            "annotationcolor", "annotationtype",
                            "批注", "页码", "颜色", "类型"}:
                rec = _annotation_from_record(
                    node, os.path.basename(path))
                if rec:
                    found.append(rec)
            for v in node.values():
                walk(v)

    walk(data)
    return found


def csv_annotations(path):
    found = []
    try:
        text = read_text_file(path)
    except OSError:
        return found
    try:
        dialect = csv.Sniffer().sniff(text[:4096],
                                      delimiters=",\t;|")
    except csv.Error:
        dialect = csv.excel
    reader = csv.DictReader(io.StringIO(text), dialect=dialect)
    if not reader.fieldnames:
        return found
    keys = {_rec_key(k) for k in reader.fieldnames if k}
    if not (keys & {"quote", "highlight", "selectedtext", "text",
                    "annotationtext", "excerpt", "原文", "划线文本",
                    "高亮文本", "摘录"}):
        return found
    for row in reader:
        rec = _annotation_from_record(
            {k: v for k, v in row.items() if k},
            os.path.basename(path))
        if rec:
            found.append(rec)
    return found


_MD_QUOTE_RE = re.compile(
    r"^>\s*[\"“「]?(.*?)[\"”」]?\s*"
    r"(?:\(\s*(?:p\.?|page)\s*(\d+)\s*\)|"
    r"[（(]\s*第\s*(\d+)\s*页\s*[）)]|"
    r"[-—]\s*(?:p\.?|第)\s*(\d+)\s*页?)\s*$")


def md_annotations(path):
    """Page-marked blockquote annotation exports (Zotero/Readwise
    style): `> "quote" (p. 3)` plus an optional comment line.
    v4 mined such files as ordinary document text and produced
    no annotation records."""
    try:
        text = read_text_file(path)
    except OSError:
        return []
    found = []
    heading = ""
    lines = text.splitlines()
    for i, line in enumerate(lines):
        hm = re.match(r"^#{1,6}\s+(.+)$", line.strip())
        if hm:
            heading = hm.group(1).strip()
            continue
        m = _MD_QUOTE_RE.match(line.strip())
        if not m:
            continue
        quote = re.sub(r"\s+", " ", m.group(1)).strip(" \"“”")
        if len(quote) < 4:
            continue
        page = next((int(g) for g in m.groups()[1:] if g), None)
        comment = ""
        for nxt in lines[i + 1:i + 3]:
            s = nxt.strip()
            if s and not s.startswith(("#", ">")):
                comment = s
                break
            if s.startswith("#"):
                break
        found.append({
            "kind": "highlight", "page": page, "color": "",
            "quote": quote, "comment": comment, "author": "",
            "doc_hint": heading,
            "anchor_status": "unverified",
            "locator": (f"p.{page}" if page else "export"),
            "source_file": os.path.basename(path)})
    return found


def md_export_like(path):
    """True when most non-empty lines belong to a page-marked
    blockquote export, so the file is annotation material rather
    than a document in its own right."""
    try:
        text = read_text_file(path)
    except OSError:
        return False
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    if not lines:
        return False
    export_lines = sum(
        1 for ln in lines
        if ln.startswith(("#", ">")) or _MD_QUOTE_RE.match(ln))
    quoted = sum(1 for ln in lines if _MD_QUOTE_RE.match(ln))
    return quoted >= 1 and export_lines / len(lines) >= 0.5


# ------------------------------------------------------------ structure

def _is_heading(text, style=""):
    t = text.strip()
    if style == "heading" or style.startswith("Heading"):
        return True
    if len(t) > 90:
        return False
    low = t.lower().rstrip(".:：")
    if low in SECTION_LEADS:
        return True
    m_num = re.match(r"^\d+(\.\d+)*[\s.、]\s*(\S.*)$", t)
    if m_num and not re.search(r"[.!?。！？]\s+\S", t):
        rest = m_num.group(2)
        # wrapped body lines starting with a number ("80 degrees
        # in flow, catalyst X decreases ...") are not headings:
        # reject comma-bearing or continuation-ending lines and
        # require an uppercase/CJK start after the number
        if "," in t or "，" in t:
            return False
        if re.search(r"(?:\b(?:the|a|an|and|of|to|in|on|with|"
                     r"for|by)|[的了、，])$", t.lower()):
            return False
        if not re.match(r"[A-Z\u4e00-\u9fff]", rest):
            return False
        return True
    if re.match(r"^(第[一二三四五六七八九十\d]+[章节部分])\s*\S*", t):
        return True
    return False


def build_structure(paragraphs):
    """Group paragraphs into sections; returns (sections, enriched
    paragraphs with section + locator)."""
    sections = []
    current = {"title": "(front matter)", "locator": "start",
               "pages": [], "paragraphs": []}
    sections.append(current)
    enriched = []
    for idx, p in enumerate(paragraphs):
        text = p["text"].strip()
        # lead-in section starts like "Abstract. ..." in plain text
        lead = None
        m = re.match(r"^([A-Za-z][A-Za-z ]{2,28}|[\u4e00-\u9fff]{2,8})"
                     r"[.：:]\s+", text)
        if m and m.group(1).strip().lower() in SECTION_LEADS:
            lead = m.group(1).strip()
        if _is_heading(text, p.get("style", "")):
            current = {"title": text.rstrip(".:："),
                       "locator": text.rstrip(".:："),
                       "pages": [], "paragraphs": []}
            sections.append(current)
            continue
        if lead:
            current = {"title": lead, "locator": lead,
                       "pages": [], "paragraphs": []}
            sections.append(current)
            text = text[m.end():].strip()
            if not text:
                continue
        para = {"text": text, "page": p.get("page"),
                "section": current["title"],
                "locator": (f"p.{p['page']}" if p.get("page")
                            else f"§{current['title']} ¶{idx + 1}")}
        enriched.append(para)
        current["paragraphs"].append(len(enriched) - 1)
        if p.get("page") and p["page"] not in current["pages"]:
            current["pages"].append(p["page"])
    sections = [s for s in sections if s["paragraphs"]]
    for s in sections:
        s["pages"] = sorted(s["pages"])
    return sections, enriched


def tables_figures(paragraphs):
    out = []
    for p in paragraphs:
        m = re.match(r"^\s*(Table|Figure|Fig\.|表|图)\s*(\d+)\s*[.：:]?\s*(.*)",
                     p["text"])
        if m:
            out.append({"label": f"{m.group(1)} {m.group(2)}",
                        "caption": m.group(3).strip()[:160],
                        "locator": p.get("locator", "")})
    return out


def mine_sentences(paragraphs):
    out = []
    for pi, p in enumerate(paragraphs):
        for si, s in enumerate(sentences(p["text"])):
            s = s.strip()
            # CJK chars carry more content per character: a
            # 12-char floor silently dropped short Chinese
            # claim sentences ("产率提高了。").
            cjk = len(re.findall(r"[\u4e00-\u9fff]", s))
            if len(s) < (6 if cjk * 2 >= len(s) else 12):
                continue
            out.append({"text": s, "section": p["section"],
                        "locator": p["locator"], "page": p.get("page"),
                        "paragraph": pi, "sentence": si})
    return out


def sentence_cues(s):
    low = s.lower()
    cues = set()
    if NUMERIC_RE.search(s) or re.search(r"\d+\s*%", s):
        cues.add("numeric")
    pos, neg = polarity(s)
    if pos or neg:
        cues.add("polarity")
    if any(c in low for c in CONCLUSION_CUES):
        cues.add("conclusion")
    if any(c in low for c in METHOD_CUES):
        cues.add("method")
    if any(c in low for c in LIMIT_CUES):
        cues.add("limitation")
    if any(c in low for c in CONDITION_CUES):
        cues.add("condition")
    if s.rstrip().endswith(("?", "？")):
        cues.add("question")
    for pat, _g in DEF_PATTERNS:
        if pat.search(s):
            cues.add("definition")
            break
    return cues


def extract_concepts(sentences_list):
    concepts = {}
    for s in sentences_list:
        for pat, group in DEF_PATTERNS:
            m = pat.search(s["text"])
            if not m:
                continue
            term = m.group(group).strip(" .,:;，。；：")
            term = re.sub(r"^(The|the|A|a|An|an)\s+", "", term)
            # a glued section lead ("Abstract Catalyst ...") is not
            # part of the term
            words = term.split()
            while len(words) > 1 and \
                    words[0].lower().rstrip(".:：") in SECTION_LEADS:
                words = words[1:]
            term = " ".join(words)
            if not term or len(term) > 60 or \
                    term.lower() in GENERIC_TERMS:
                continue
            if len(term.split()) > 6:
                continue
            expansion = ""
            am = re.search(re.escape(term) + r"\s*\(([A-Z]{2,6})\)",
                           s["text"])
            if am:
                expansion = term
                term = am.group(1)
            key = norm_key(term)
            if key and key not in concepts:
                concepts[key] = {"term": term, "sentence": s,
                                 "expansion": expansion}
            break
    return concepts


def entities_of(text, concept_terms):
    ents = set()
    for term in concept_terms:
        if term and term.lower() in text.lower():
            ents.add(term)
    for m in re.finditer(r"\b[A-Z][a-z]+(?: [A-Z][a-z]+)+\b", text):
        ents.add(m.group(0))
    for m in re.finditer(r"\b[a-z]+ [A-Z]\b", text):
        ents.add(m.group(0))
    for m in re.finditer(r"\b[A-Z]{2,6}\b", text):
        ents.add(m.group(0))
    return sorted(ents)[:6]


def token_overlap(a, b):
    ta, tb = set(tokens(a)), set(tokens(b))
    if not ta or not tb:
        return 0.0
    return len(ta & tb) / len(ta | tb)


def numeric_tokens(text):
    return set(re.findall(r"\d+(?:\.\d+)?", text or ""))


# ------------------------------------------------- v4 structured depth

def extract_conditions(sentence):
    """Condition clauses of a sentence, as clauses (never bare
    substring hits). Returns deduplicated clause strings."""
    out = []
    for pat in CONDITION_PATTERNS:
        # temporal conditions ("when the temperature reached
        # 220 °C") keep their measurement; locative ones
        # ("under condition C was 63.4%") end where the main
        # clause's measurement begins
        temporal = bool(re.search(r"when|当", pat.pattern))
        for m in pat.finditer(sentence or ""):
            clause = re.sub(r"\s+", " ", m.group(1)).strip(" ,.;")
            if not temporal:
                clause = re.split(
                    r"\s+(?:was|were|is|are|reached)\s+(?=\d)",
                    clause)[0]
            if clause.count("(") > clause.count(")"):
                clause = clause.split("(", 1)[0]
            clause = clause.strip(" ,.;")
            if clause and clause.lower() not in [c.lower()
                                                 for c in out]:
                out.append(clause)
    return out[:3]


_METRIC_STOP = {"the", "a", "an", "to", "of", "from", "by", "was",
                "were", "is", "are", "reached", "reach", "at", "in",
                "on", "with", "and", "or", "than", "then", "after",
                "before", "about", "approximately", "nearly",
                "increased", "decreased", "rose", "fell", "dropped",
                "improved", "reduced", "raised", "lowered", "grew",
                "increases", "decreases", "raises", "lowers",
                "reduces", "improves", "under", "condition",
                "conditions", "case", "value", "values"}
# Measurement nouns (EN + ZH): when one appears before the number
# it is the metric, regardless of surrounding filler words.
_METRIC_NOUNS = {"yield", "conversion", "selectivity", "rate",
                 "time", "temperature", "pressure", "concentration",
                 "efficiency", "accuracy", "loss", "error", "score",
                 "count", "mass", "volume", "activity", "stability",
                 "content", "fraction", "ratio", "density",
                 "thickness", "diameter", "length", "weight",
                 "energy", "power", "voltage", "current",
                 "resistance", "capacity", "sensitivity",
                 "specificity", "ph", "产率", "转化率", "选择性", "速率",
                 "时间", "温度", "压力", "浓度", "效率", "准确率",
                 "误差", "活性", "含量", "质量", "体积", "分数",
                 "数量", "损失", "稳定性", "灵敏度", "特异性"}
_METRIC_PREFIX = {"mean", "average", "total", "maximum", "minimum",
                  "overall", "net", "gross", "median", "平均", "总"}


def assertion_slots(sentence):
    """Mechanically extract assertion slots from a sentence:
    metric / value / unit / direction / conditions / role. Slots are
    derived from the sentence text itself; nothing is invented."""
    s = sentence or ""
    cues = sentence_cues(s)
    pos, neg = polarity(s)
    direction = ("increase" if pos and not neg else
                 "decrease" if neg and not pos else
                 "mixed" if pos and neg else "")
    metric, value, unit, from_value = "", "", "", ""
    num_pat = r"(\d+(?:\.\d+)?)\s*(%|°C|℃|mg/L|mg|ml|mm|cm|nm|" \
              r"µm|um|MPa|Pa|mol/L|ppm|min|s\b|h\b|K\b|g\b|" \
              r"倍|个|次|小时|分钟|秒)?"
    m = re.search(num_pat, s)
    # "from X to Y" / "从X到Y": the headline value is Y
    ft = re.search(r"\bfrom\s+" + num_pat + r"\s+to\s+" + num_pat, s,
                   re.I)
    if ft:
        from_value = ft.group(1)
        value = ft.group(3)
        unit = (ft.group(4) or ft.group(2) or "").strip()
        before = s[:ft.start()]
    elif m:
        # headline number: prefer a % value, then any unit-bearing
        # value, then the first number (a sentence like "At pH 7
        # and 80 degrees ... yield ... (38% versus 44%)" is about
        # the yield, not the pH)
        cands = list(re.finditer(num_pat, s))
        pick = next((c for c in cands
                     if (c.group(2) or "").strip() == "%"), None) or \
            next((c for c in cands if (c.group(2) or "").strip()),
                 None) or m
        value = pick.group(1)
        unit = (pick.group(2) or "").strip()
        before = s[:pick.start()]
    if value:
        words = [w for w in re.findall(r"[A-Za-z][A-Za-z\-]*", before)
                 if w.lower() not in _METRIC_STOP and len(w) > 1]
        # a measurement noun before the number is the metric
        hit = None
        for i in range(len(words) - 1, -1, -1):
            if words[i].lower() in _METRIC_NOUNS:
                hit = i
                break
        if hit is not None:
            start = hit
            if hit > 0 and words[hit - 1].lower() in _METRIC_PREFIX:
                start = hit - 1
            elif hit > 0 and words[hit].lower() in (
                    "time", "rate", "ratio") and \
                    words[hit - 1].lower() not in _METRIC_NOUNS:
                start = hit - 1  # e.g. "residence time"
            metric = " ".join(words[start:hit + 1])
        elif words:
            # no measurement noun: an arbitrary last word ("darkens")
            # is not a metric; leave metric empty and let the
            # relation/clause derivation speak
            metric = ""
        else:
            cjk_runs = re.findall(r"[\u4e00-\u9fff]{2,10}", before)
            zh_hit = ""
            for run in cjk_runs:
                for noun in _METRIC_NOUNS:
                    if noun in run and len(noun) >= 2 and \
                            not noun.isascii():
                        zh_hit = noun
            if zh_hit:
                metric = zh_hit
            elif cjk_runs:
                metric = cjk_runs[-1][-4:]
    conditions = extract_conditions(s)
    if "question" in cues:
        role = "open_question"
    elif "definition" in cues:
        role = "definition"
    elif "limitation" in cues and "numeric" not in cues:
        role = "limitation"
    elif "method" in cues and "numeric" not in cues:
        role = "method"
    elif "numeric" in cues or "polarity" in cues:
        role = "evidence"
    elif "conclusion" in cues:
        role = "conclusion"
    else:
        role = "statement"
    return {"metric": metric, "value": value, "unit": unit,
            "from_value": from_value,
            "direction": direction, "conditions": conditions,
            "role": role}


def derived_statement(sentence, slots):
    """A reusable point derived from the sentence's own slots.
    Returns '' when the sentence carries no extractable assertion,
    so the note honestly stays a quotation."""
    metric = slots.get("metric") or ""
    value = slots.get("value") or ""
    unit = slots.get("unit") or ""
    direction = slots.get("direction") or ""
    conditions = slots.get("conditions") or []
    if metric and value:
        from_value = slots.get("from_value") or ""
        if from_value:
            verb = {"increase": "increases", "decrease": "decreases",
                    "mixed": "changes"}.get(direction, "changes")
            stmt = (f"{metric} {verb} from {from_value}{unit} "
                    f"to {value}{unit}")
        else:
            verb = {"increase": "increases to",
                    "decrease": "decreases to",
                    "mixed": "changes to"}.get(direction, "is")
            stmt = f"{metric} {verb} {value}{unit}"
        if conditions:
            stmt += f" (conditions: {'; '.join(conditions)})"
        return stmt
    if slots.get("role") == "limitation":
        clause = re.split(r"[,;，；]", sentence)[0].strip()
        return f"Limitation: {clause}" if clause else ""
    # relation sentences ("X inhibits Y") derive a triple statement
    for pat, label in RELATION_PATTERNS:
        m = pat.search(sentence or "")
        if m:
            subj = _clean_phrase(m.group(1))
            obj = _clean_phrase(m.group(2))
            if subj and obj and subj != obj:
                stmt = f"{subj} {label} {obj}"
                if conditions:
                    stmt += f" (conditions: {'; '.join(conditions)})"
                return stmt
    if slots.get("role") == "conclusion":
        clause = re.split(r"[,;，；]", sentence)[0].strip()
        clause = re.sub(r"^(in conclusion|overall|therefore|thus|"
                        r"hence|consequently|综上|因此|总之)[,，]?\s*",
                        "", clause, flags=re.I)
        return clause[:160].rstrip(" .,;:，。；：")
    return ""


def _clean_phrase(text, limit=48):
    t = re.sub(r"\s+", " ", (text or "")).strip(" .,;:，。；：")
    # a leading condition clause is not part of the subject:
    # "Under condition C (...), catalyst X" -> "catalyst X"
    if "," in t and re.match(
            r"(under|at|in|when|after|before|在|当)\b", t, re.I):
        t = t.rsplit(",", 1)[-1].strip()
    # an object capture ends at the first measurement/boundary:
    # "yield from 41% to 63% ..." -> "yield"
    t = re.split(r"\s*\(", t)[0]
    t = re.split(r"\s+(?:from|to|by|at|under|with|without)\s+"
                 r"(?=[\d(])", t)[0]
    t = re.split(r"(?<=[\u4e00-\u9fff])(?:从|到|至)(?=\d)", t)[0]
    t = re.sub(r"^(the|a|an|this|that|these|those)\s+", "", t,
               flags=re.I)
    t = re.sub(r"^(we|it|they|he|she)\s+", "", t, flags=re.I)
    # keep the tail noun phrase of a long capture, at a word
    # boundary (never mid-word)
    while len(t) > limit and " " in t:
        t = t.split(" ", 1)[1]
    return t.strip(" .,;:，。；：")


def extract_relations(sentences_list, concept_terms):
    """Concept-relation triples （概念-关系-概念） with sentence
    anchors. Subject/object must resolve to a known concept term or
    a clean noun phrase; both sides keep the verbatim anchor."""
    relations = []
    seen = set()
    term_low = {t.lower(): t for t in concept_terms if t}

    def resolve(phrase):
        p = _clean_phrase(phrase)
        if not p:
            return ""
        low = p.lower()
        for tl, term in term_low.items():
            if tl in low:
                return term
        # accept a clean noun phrase: no verbs, no measurements
        # (a relation endpoint is a concept, not a number)
        if len(p) < 3 or re.fullmatch(r"[\d\s.,%°]+", p):
            return ""
        if re.search(r"\d", p):
            return ""
        if re.search(r"\b(was|were|is|are|has|have|had)\b", low):
            return ""
        return p

    for s in sentences_list:
        text = s["text"]
        for pat, label in RELATION_PATTERNS:
            m = pat.search(text)
            if not m:
                continue
            subj = resolve(m.group(1))
            obj = resolve(m.group(2))
            if not subj or not obj or subj == obj:
                continue
            key = (subj.lower(), label, obj.lower())
            if key in seen:
                continue
            seen.add(key)
            relations.append({
                "subject": subj, "relation": label, "object": obj,
                "anchor": {"doc_id": s.get("doc_id"),
                           "page": s.get("page"),
                           "locator": s["locator"],
                           "section": s["section"],
                           "quote": _trim_quote(text)},
                "basis": f"relation pattern '{label}' in anchored "
                         f"sentence"})
            break
    return relations


_DOI_RE = re.compile(r"\b10\.\d{4,9}/[^\s\"'<>，。；]+")
_YEAR_RE = re.compile(r"\b(19|20)\d{2}\b")


def recover_metadata(doc, sdoc):
    """Fill missing metadata from the document's own text (DOI,
    year, title from first heading, authors line) with provenance.
    Returns recovery records; never invents values."""
    md = dict(doc.get("metadata") or {})
    provenance = dict(md.get("_provenance") or {})
    records = []
    text = sdoc.get("text") or ""
    sents = sdoc.get("sentences") or []

    def sentence_with(needle):
        for s in sents:
            if needle in s["text"]:
                return s
        return None

    if not md.get("doi"):
        m = _DOI_RE.search(text)
        if not m:
            # DOI split across a line break after the slash
            m = _DOI_RE.search(
                re.sub(r"(10\.\d{4,9}/)\s+", r"\1", text))
        if m:
            doi = m.group(0).rstrip(").,;")
            md["doi"] = doi
            s = sentence_with(doi[:12])
            provenance["doi"] = {
                "source": "document text",
                "quote": _trim_quote(s["text"]) if s else doi,
                "locator": s["locator"] if s else ""}
            records.append({"field": "doi", "value": doi,
                            "doc_id": doc["doc_id"]})
    if not md.get("year"):
        for s in sents[:40]:
            m = _YEAR_RE.search(s["text"])
            if m and re.search(r"publish|©|copyright|发表|出版|"
                               r"received|accepted|收稿|修回|录用|"
                               r"刊登|20\d{2}\s*年",
                               s["text"], re.I):
                md["year"] = m.group(0)
                provenance["year"] = {
                    "source": "document text",
                    "quote": _trim_quote(s["text"]),
                    "locator": s["locator"]}
                records.append({"field": "year",
                                "value": md["year"],
                                "doc_id": doc["doc_id"]})
                break
    if not md.get("title") or md.get("title") == doc["doc_id"]:
        masthead = re.compile(
            r"issn|vol\.?\s*\d|第\s*\d+\s*卷|"
            r"no\.\s*\d+\s*,?\s*(19|20)\d\d", re.I)
        candidates = []
        for p in sdoc.get("paragraphs") or []:
            t = (p.get("text") or "").strip()
            if t and p.get("section") in ("(front matter)", None) \
                    and len(t) >= 8 and not masthead.search(t):
                candidates.append((0, p, t))
        for sec in sdoc.get("sections") or []:
            t = (sec.get("title") or "").strip()
            bare = re.sub(r"^\d+(\.\d+)*[\s.、]\s*", "", t).lower()
            if len(t) >= 4 and t != "(front matter)" and \
                    bare not in SECTION_LEADS and \
                    not masthead.search(t):
                # heading-carried titles (HTML/DOCX) have no
                # front-matter paragraph; section title is the
                # fallback, never preferred over front matter.
                candidates.append(
                    (1, {"locator": sec.get("locator", "")}, t))
                break
        if candidates:
            _rank, p, t = sorted(
                candidates, key=lambda c: c[0])[0]
            # a merged front-matter block (title + authors +
            # dates on joined lines) is cut at the first
            # administrative cue so the title stays a title
            head = re.split(
                r"\s*(?:作者[:：]|Authors?[:：]|收稿日期|"
                r"DOI[:：]|摘要[:：]?)\s*", t)[0].strip()
            if len(head) >= 8:
                t = head
            md["title"] = t[:160]
            provenance["title"] = {
                "source": "document text (first heading)",
                "quote": _trim_quote(t),
                "locator": p.get("locator", "")}
            records.append({"field": "title",
                            "value": md["title"],
                            "doc_id": doc["doc_id"]})
    if not md.get("authors"):
        for s in sents[:25]:
            # "作者：张三" has no space after the colon, and the
            # author line often sits mid-sentence in a merged
            # front-matter paragraph; v4's anchored match missed
            # both shapes.
            m = re.search(
                r"(?:^|[。；;]\s*)(?:authors?|by)[:：]?\s+"
                r"([^\n。；;]{3,80})", s["text"].strip(), re.I) or \
                re.search(r"(?:^|[。；;\s])作者[:：]\s*"
                          r"([^\n。；;]{2,80})", s["text"].strip())
            if m and len(m.group(1).strip()) >= 2:
                aval = re.split(
                    r"\s*(?:收稿|修回|录用|DOI[:：]|日期|摘要|"
                    r"Received|Accepted)", m.group(1))[0]
                md["authors"] = aval.strip(" .")[:160]
                provenance["authors"] = {
                    "source": "document text",
                    "quote": _trim_quote(s["text"]),
                    "locator": s["locator"]}
                records.append({"field": "authors",
                                "value": md["authors"],
                                "doc_id": doc["doc_id"]})
                break
    if records:
        md["_provenance"] = provenance
        doc["metadata"] = md
        doc["metadata_missing"] = [
            k for k in ("title", "authors", "year", "doi")
            if not md.get(k)]
        if md.get("title"):
            doc["title"] = md["title"]
    return records


AUTO_TAGS = {
    "key-claim": "numeric, polarity or conclusion claim sentence",
    "definition": "term definition anchored to its defining sentence",
    "method-step": "procedure or preparation step from the source",
    "limitation": "stated limitation, failure mode or caveat",
    "to-verify": "reader doubt or open point needing verification",
    "annotation": "note derived from a reader annotation",
    "summary": "section-level summary anchored to its lead sentence",
}

MAX_DRAFT_PER_DOC = 60


def _version_rank(fname):
    m = re.search(r"v(\d+)", fname, re.I)
    return int(m.group(1)) if m else 1


def extract_document(doc, input_dir):
    """Extract one inventory document across its files/versions."""
    files = sorted(doc.get("files") or [doc.get("source_file")])
    per_file = []
    failures = []
    for fname in files:
        path = os.path.join(input_dir, fname)
        ext = os.path.splitext(fname)[1].lower()
        entry = {"file": fname, "version": f"v{_version_rank(fname)}",
                 "paragraphs": [], "annotations": [], "pages": 0,
                 "text_layer": False, "carrier": ext.lstrip(".")}
        if ext == ".pdf":
            res = pdf_extract(path)
            entry["pages"] = len(res["pages"])
            entry["carrier"] = "pdf"
            failures += [f"{fname}: {f}" for f in res["failures"]]
            for page in res["pages"]:
                for ln in page["lines"]:
                    entry["paragraphs"].append(
                        {"text": ln["text"], "style": "",
                         "page": page["page"]})
                for a in page["annotations"]:
                    a = dict(a)
                    a["source_file"] = fname
                    a["version"] = entry["version"]
                    entry["annotations"].append(a)
            entry["text_layer"] = any(p["text"] for p in res["pages"])
            entry["encrypted"] = res["encrypted"]
        elif ext == ".docx":
            res = docx_extract(path)
            entry["paragraphs"] = res["paragraphs"]
            entry["text_layer"] = bool(res["paragraphs"])
            failures += [f"{fname}: {f}" for f in res["failures"]]
            for a in res["annotations"]:
                a = dict(a)
                a["source_file"] = fname
                a["version"] = entry["version"]
                entry["annotations"].append(a)
        elif ext in (".html", ".htm"):
            res = html_extract(path)
            entry["paragraphs"] = res["paragraphs"]
            entry["text_layer"] = bool(res["paragraphs"])
            failures += [f"{fname}: {f}" for f in res["failures"]]
            for a in res["annotations"]:
                a = dict(a)
                a["source_file"] = fname
                a["version"] = entry["version"]
                entry["annotations"].append(a)
        elif ext in (".txt", ".md", ".markdown"):
            res = text_extract(path)
            entry["paragraphs"] = res["paragraphs"]
            entry["text_layer"] = bool(res["paragraphs"])
            failures += [f"{fname}: {f}" for f in res["failures"]]
            for a in res["annotations"]:
                a = dict(a)
                a["source_file"] = fname
                a["version"] = entry["version"]
                entry["annotations"].append(a)
        elif ext in (".json", ".csv"):
            # annotation exports / sidecars are mined by the export
            # scan in cmd_extract, not as document text
            entry["carrier"] = "export"
        else:
            failures.append(f"{fname}: carrier {ext or '(none)'} "
                            f"not mined mechanically")
        per_file.append(entry)

    # Prefer the newest text-bearing version: a scanned v2 must
    # not blank out a readable v1 (v4 picked by version alone).
    primary = max(per_file, key=lambda e: (
        bool(e["paragraphs"]), _version_rank(e["file"]),
        len(e["paragraphs"])))
    # merge consecutive PDF lines into paragraphs per page
    paras = []
    if primary["carrier"] == "pdf":
        buf, buf_page = [], None
        for p in primary["paragraphs"]:
            if _is_heading(p["text"]):
                if buf:
                    paras.append({"text": " ".join(buf), "style": "",
                                  "page": buf_page})
                    buf = []
                paras.append({"text": p["text"], "style": "heading",
                              "page": p["page"]})
                buf_page = p["page"]
                continue
            if buf_page is not None and p["page"] != buf_page:
                paras.append({"text": " ".join(buf), "style": "",
                              "page": buf_page})
                buf = []
            buf_page = p["page"]
            buf.append(p["text"])
            if p["text"].rstrip().endswith((".", "。", ":", "：")) and \
                    len(" ".join(buf)) > 220:
                paras.append({"text": " ".join(buf), "style": "",
                              "page": buf_page})
                buf = []
        if buf:
            paras.append({"text": " ".join(buf), "style": "",
                          "page": buf_page})
    else:
        paras = primary["paragraphs"]
    sections, enriched = build_structure(paras)
    sents = mine_sentences(enriched)
    for s in sents:
        s["doc_id"] = doc["doc_id"]

    # cross-version sentence conflicts: near-duplicate sentences with
    # different numeric tokens
    conflicts = []
    if len(per_file) > 1:
        by_version = {}
        for e in per_file:
            _secs, enr = build_structure(e["paragraphs"])
            by_version[e["version"]] = mine_sentences(enr)
        versions = sorted(by_version)
        prepared = {v: [(s, numeric_tokens(s["text"]),
                         set(tokens(s["text"])))
                        for s in by_version[v]]
                    for v in versions}
        for i, va in enumerate(versions):
            for vb in versions[i + 1:]:
                for sa, na, ta in prepared[va]:
                    for sb, nb, tb in prepared[vb]:
                        if na == nb:
                            continue
                        if ta and tb and \
                                len(ta & tb) / len(ta | tb) >= 0.8:
                            conflicts.append({
                                "doc_id": doc["doc_id"],
                                "versions": [va, vb],
                                "quotes": [sa["text"], sb["text"]],
                                "note": "anchored text changed "
                                        "across versions; cite the "
                                        "superseding version"})
    # annotation merge across versions by quote fingerprint
    by_fp = {}
    annotations = []
    raw_annotations = []
    for e in per_file:
        raw_annotations += e["annotations"]
    for a in raw_annotations:
        fp = norm(a.get("quote"))
        # page-aware fingerprint: the same sentence highlighted
        # on two pages of one version is two annotations; the
        # fuzzy pass below still merges it across versions.
        key = (fp, a.get("page"))
        if fp and a.get("page") is None:
            key = next((k for k in by_fp if k[0] == fp), key)
        if fp and key in by_fp:
            rec = by_fp[key]
            if a.get("version") not in rec["versions"]:
                rec["versions"].append(a.get("version"))
            rec["version_locators"].append(
                {"version": a.get("version"), "page": a.get("page"),
                 "locator": a.get("locator")})
            continue
        rec = dict(a)
        rec["doc_id"] = doc["doc_id"]
        rec["versions"] = [a.get("version")]
        rec["version_locators"] = [
            {"version": a.get("version"), "page": a.get("page"),
             "locator": a.get("locator")}]
        annotations.append(rec)
        if fp:
            by_fp[key] = rec
    # fuzzy pass: same-kind annotations whose quotes nearly match
    # across versions merge too; changed numbers become an
    # annotation-level version conflict instead of a silent skip
    # (v3 merged exact fingerprints only).
    fuzzy_merged = []
    for a in annotations:
        host = None
        for h in fuzzy_merged:
            if h.get("kind") != a.get("kind"):
                continue
            if set(h.get("versions") or []) & \
                    set(a.get("versions") or []):
                continue
            if token_overlap(h.get("quote"), a.get("quote")) >= 0.8:
                host = h
                break
        if host is None:
            fuzzy_merged.append(a)
            continue
        for v in a.get("versions") or []:
            if v not in host["versions"]:
                host["versions"].append(v)
        host["version_locators"] += a.get("version_locators") or []
        # the newest version's quote is the live anchor; older
        # wording is preserved as a variant, never silently dropped
        def _vr(vs):
            m = re.search(r"v(\d+)", (vs or ["v1"])[0])
            return int(m.group(1)) if m else 1
        host_quote_before = host.get("quote")
        numbers_differ = numeric_tokens(host_quote_before) != \
            numeric_tokens(a.get("quote"))
        if _vr(a.get("versions")) > _vr(host.get("versions")):
            host.setdefault("quote_variants", []).append(
                {"version": host["versions"][0],
                 "quote": host_quote_before})
            host["quote"] = a.get("quote")
            host["page"] = a.get("page")
            host["locator"] = a.get("locator")
        elif numbers_differ:
            host.setdefault("quote_variants", []).append(
                {"version": (a.get("versions") or ["?"])[0],
                 "quote": a.get("quote")})
        if numbers_differ:
            conflicts.append({
                "doc_id": doc["doc_id"],
                "versions": [host["versions"][0],
                             (a.get("versions") or ["?"])[0]],
                "quotes": [host_quote_before, a.get("quote")],
                "note": "annotation anchored text changed across "
                        "versions; both quotes kept"})
    annotations = fuzzy_merged
    annotations.sort(key=lambda a: (a.get("page") or 0,
                                    a.get("locator") or "",
                                    a.get("quote") or ""))
    text = "\n".join(
        (f"[[page {p['page']}]]\n" if p.get("page") else "") +
        p["text"] for p in enriched)
    return {
        "doc_id": doc["doc_id"], "carrier": primary["carrier"],
        "pages": primary["pages"], "text_layer": primary["text_layer"],
        "primary_file": primary["file"],
        "sections": [{"title": s["title"], "locator": s["locator"],
                      "pages": s["pages"],
                      "paragraphs": s["paragraphs"]}
                     for s in sections],
        "paragraphs": enriched, "sentences": sents,
        "tables_figures": tables_figures(enriched),
        "annotations": annotations, "text": text,
        "version_conflicts": conflicts, "failures": failures,
    }


def _contained(quote, text_norm):
    """Verbatim containment, whitespace-insensitive for CJK
    quotes (PDF line joining inserts spaces inside Chinese
    sentences, so a spaceless export quote never substring-
    matched the extracted text in v4)."""
    q = norm(quote)
    if not q or not text_norm:
        return False
    if q in text_norm:
        return True
    if re.search(r"[\u4e00-\u9fff]", q):
        return re.sub(r"\s+", "", q) in \
            re.sub(r"\s+", "", text_norm)
    return False


def correct_anchors(annotations, doc_texts, doc_sentences):
    """Verify annotation quotes; fuzzy re-anchor drifted quotes."""
    corrections = []
    sent_tokens = {did: [(s, set(tokens(s["text"])))
                         for s in sents]
                   for did, sents in doc_sentences.items()}
    for a in annotations:
        quote = (a.get("quote") or "").strip()
        did = a.get("doc_id")
        text_norm = doc_texts.get(did, "")
        if not quote:
            a["anchor_status"] = "unverified"
            if not a.get("anchor_correction"):
                a["anchor_correction"] = (
                    "no covered text could be extracted "
                    "(scanned or unpositioned annotation)")
            continue
        if _contained(quote, text_norm):
            a["anchor_status"] = "verified"
            continue
        qtoks = set(tokens(quote))
        best, best_score = None, 0.0
        for s, stoks in sent_tokens.get(did, []):
            if not qtoks or not stoks:
                continue
            score = len(qtoks & stoks) / len(qtoks | stoks)
            if score > best_score:
                best, best_score = s, score
        if best is not None and best_score >= 0.6:
            a["anchor_correction"] = (
                f"quote re-anchored by token-overlap match "
                f"(score {best_score:.2f}) to {best['locator']}; "
                f"original: {quote[:80]!r}")
            a["quote"] = best["text"]
            a["locator"] = best["locator"]
            if best.get("page"):
                a["page"] = best["page"]
            a["anchor_status"] = "verified"
            corrections.append(a.get("annotation_id"))
        else:
            a["anchor_status"] = "unverified"
            a["anchor_correction"] = (
                f"quote not found in source text; best "
                f"token-overlap {best_score:.2f} below 0.60 "
                f"threshold — needs agent/OCR review")
    return corrections


def _trim_quote(text, limit=220):
    t = re.sub(r"\s+", " ", text).strip()
    if len(t) <= limit:
        return t
    cut = t[:limit]
    if " " in cut:
        cut = cut.rsplit(" ", 1)[0]
    return cut


def _title_of(text):
    t = re.sub(r"\s+", " ", text).strip()
    parts = re.split(r"[,;:—]", t)
    if parts and len(parts[0]) >= 20:
        t = parts[0]
    return t[:70].rstrip()


def _section_of(sdoc, quote="", page=None):
    """Resolve the section an annotation/sentence belongs to, by
    page range or quote containment. Returns '' when unknown —
    topics must never fall back to a locator string (v3 polluted
    the topic index with 'p.3'-style topics)."""
    for sec in sdoc.get("sections") or []:
        if page and page in (sec.get("pages") or []):
            return sec["title"]
    if quote:
        nq = norm(quote)
        for p in sdoc.get("paragraphs") or []:
            if nq and nq in norm(p.get("text")):
                return p.get("section") or ""
    return ""


def _note_body(sentence_text, slots):
    """Note body = derived reusable point + verbatim anchor quote.
    A bare-quote body is the rubric's named failure （笔记退化为
    摘抄）; when no assertion slots extract, the body honestly
    stays a quotation and build warns about it."""
    stmt = derived_statement(sentence_text, slots)
    quote = _trim_quote(sentence_text, 180)
    if stmt:
        return f'{stmt} (anchored: "{quote}")', "paraphrase", stmt
    return f'"{quote}"', "quotation", ""


def _note_title(sentence_text, slots, fallback=""):
    metric = slots.get("metric") or ""
    value = slots.get("value") or ""
    unit = slots.get("unit") or ""
    if metric and value:
        return f"{metric}: {value}{unit}"[:70]
    return _title_of(fallback or sentence_text)


def _answer_question_mechanically(qtext, sdoc_sentences, note_list):
    """Try to answer a reader question from the material itself.
    Returns (answer_text, note_id) or (None, None). An answer
    requires a non-question sentence with strong token overlap and
    an answer-bearing cue (numeric/definition/conclusion)."""
    qtoks = set(tokens(qtext))
    if not qtoks:
        return None, None
    best, best_score = None, 0.0
    for s in sdoc_sentences:
        cues = sentence_cues(s["text"])
        if "question" in cues:
            continue
        if not (cues & {"numeric", "definition", "conclusion"}):
            continue
        stoks = set(tokens(s["text"]))
        if not stoks:
            continue
        score = len(qtoks & stoks) / len(qtoks)
        if score > best_score:
            best, best_score = s, score
    if best is None or best_score < 0.5:
        return None, None
    slots = assertion_slots(best["text"])
    stmt = derived_statement(best["text"], slots) or \
        _trim_quote(best["text"], 160)
    note_id = None
    for n in note_list:
        for a in n.get("anchors") or []:
            if norm(a.get("quote")) == norm(
                    _trim_quote(best["text"])):
                note_id = n.get("note_id")
                break
        if note_id:
            break
    answer = (f"{stmt} [{best.get('doc_id')} {best['locator']}]")
    return answer, note_id


def _library_answer(kind, inventory, extraction, notes, coverage):
    """Compute a library-fact answer from inventory/extraction
    facts. Returns (answer, citations, reason) — answer '' means
    the facts do not support an answer."""
    inv = inventory or {}
    docs = notes.get("documents", [])
    if kind == "duplicates":
        dups = inv.get("duplicates") or []
        if not dups:
            return ("No exact-duplicate files: every file hash is "
                    "unique in the inventory.", ["operation-log.json"],
                    "")
        parts = ["; ".join(d["files"]) +
                 f" (sha256 {d['sha256'][:12]}…)" for d in dups]
        return ("Exact-duplicate file groups: " + " | ".join(parts),
                ["operation-log.json"], "")
    if kind == "aliases":
        merged = [d for d in docs if d.get("merged_into")]
        declared = [(d["doc_id"], d.get("aliases"))
                    for d in docs if d.get("aliases")]
        if merged:
            parts = [f"{d['doc_id']} consolidated into "
                     f"{d['merged_into']}" for d in merged]
            return ("Alias documents consolidated: " +
                    "; ".join(parts),
                    [d["doc_id"] for d in merged], "")
        if declared:
            parts = [f"{did} aliases {als}" for did, als in declared]
            return ("Declared alias relations: " +
                    "; ".join(parts),
                    [did for did, _ in declared], "")
        return ("No alias relations found: no equal metadata "
                "titles and no administrative alias statements.",
                ["operation-log.json"], "")
    if kind == "versions":
        groups = inv.get("version_groups") or []
        conflicts = (extraction or {}).get("version_conflicts") or []
        parts = []
        for g in groups:
            parts.append(f"{g['stem']}: {', '.join(g['files'])}")
        for vc in conflicts:
            parts.append(
                f"numeric conflict in {vc['doc_id']} "
                f"({' vs '.join(vc['versions'])}): "
                f"{vc['quotes'][0][:60]!r} -> "
                f"{vc['quotes'][1][:60]!r}")
        if parts:
            return ("Version relations: " + " | ".join(parts),
                    ["operation-log.json", "structure.json"], "")
        return ("No version groups or version conflicts detected.",
                ["operation-log.json"], "")
    if kind == "metadata":
        rows = []
        for d in docs:
            miss = d.get("metadata_missing") or []
            rec = [k for k in (d.get("metadata") or {}).get(
                "_provenance", {})]
            rows.append(
                f"{d['doc_id']}: missing {miss or 'none'}"
                + (f"; recovered from text: {rec}" if rec else ""))
        return ("Metadata completeness per document: " +
                " | ".join(rows),
                [d["doc_id"] for d in docs] or ["operation-log.json"],
                "")
    if kind == "permissions":
        perm = inv.get("permissions") or {}
        unread = perm.get("unreadable") or []
        return (f"{perm.get('readable', 0)}/{perm.get('files_total', 0)}"
                f" files readable; unreadable: "
                f"{unread or 'none'}; per-file mode/readable/"
                f"writable recorded in operation-log.json.",
                ["operation-log.json"], "")
    if kind == "inventory":
        types = inv.get("file_types") or {}
        tparts = [f"{k}: {v['count']}" for k, v in sorted(
            types.items())]
        return (f"{len(inv.get('files') or [])} files, "
                f"{len(docs)} documents; file types: "
                + ", ".join(tparts) +
                "; directory hierarchy in result.json.",
                ["operation-log.json"], "")
    if kind == "coverage":
        ann_cov = coverage.get("annotation_coverage")
        sec = coverage.get("section_coverage") or {}
        para = coverage.get("paragraph_coverage") or {}
        return (f"Annotation coverage {ann_cov}; section coverage "
                f"reconciled for {len(sec)} documents; paragraph "
                f"coverage: {para.get('paragraphs_covered', 0)}/"
                f"{para.get('paragraphs_total', 0)} paragraphs "
                f"covered, remainder skipped with named reasons.",
                ["structure.json"], "")
    if kind == "conflicts":
        conflicts = (extraction or {}).get("version_conflicts") or []
        nconf = notes.get("numeric_conflicts") or []
        if not conflicts and not nconf:
            return ("No version or numeric conflicts detected in "
                    "the consolidated material.",
                    ["structure.json"], "")
        parts = [f"{vc['doc_id']} {' vs '.join(vc['versions'])}: "
                 f"{vc['quotes'][0][:50]!r} -> "
                 f"{vc['quotes'][1][:50]!r}" for vc in conflicts]
        parts += [f"{c['entity']} {c['metric']}: {c['values']}"
                  for c in nconf]
        return ("Conflicts: " + " | ".join(parts),
                ["structure.json"], "")
    if kind == "failures":
        fails = (extraction or {}).get("failures") or []
        recs = (extraction or {}).get("recovery_operations") or []
        return (f"Extraction failures: {fails or 'none'}; "
                f"recovery operations executed: "
                f"{len(recs)} (alias consolidations and metadata "
                f"recoveries recorded in result.json).",
                ["operation-log.json"], "")
    return "", [], ""


def draft_content(notes, annotations, case_questions, extraction,
                  checklist, inventory=None):
    """Draft notes/questions/links/skips/case answers mechanically.
    Never overwrites agent-authored content; merges by fingerprint."""
    note_list = notes.setdefault("notes", [])
    existing_fp = set()
    max_n = 0
    for n in note_list:
        m = re.match(r"n(\d+)$", n.get("note_id") or "")
        if m:
            max_n = max(max_n, int(m.group(1)))
        for a in n.get("anchors") or []:
            existing_fp.add((a.get("doc_id"), norm(a.get("quote"))))
    registry = notes.setdefault("tag_registry", {})
    for tag, definition in AUTO_TAGS.items():
        registry.setdefault(tag, definition)

    def next_id():
        nonlocal max_n
        max_n += 1
        return f"n{max_n:03d}"

    drafted = []
    questions = notes.setdefault("questions", [])
    max_q = 0
    for q in questions:
        m = re.match(r"q(\d+)$", q.get("qid") or "")
        if m:
            max_q = max(max_q, int(m.group(1)))

    fp_note = {}
    for n in note_list:
        for a in n.get("anchors") or []:
            fp_note[(a.get("doc_id"), norm(a.get("quote")))] = n

    def attach_anchors(host, note):
        # A merged-away twin must not take its provenance with
        # it: its anchors (annotation ids, sections, pages)
        # move onto the host note, or annotation/section
        # coverage silently loses them.
        if host is None:
            return
        have = {(x.get("doc_id"), norm(x.get("quote")),
                 x.get("page"), x.get("paragraph"),
                 x.get("section"), x.get("annotation_id"))
                for x in host.get("anchors") or []}
        for a in note["anchors"]:
            key = (a.get("doc_id"), norm(a.get("quote")),
                   a.get("page"), a.get("paragraph"),
                   a.get("section"), a.get("annotation_id"))
            if key not in have:
                host["anchors"].append(dict(a))
                have.add(key)
                existing_fp.add((a.get("doc_id"),
                                 norm(a.get("quote"))))
                fp_note[(a.get("doc_id"),
                         norm(a.get("quote")))] = host

    def add_note(note, force=False):
        fp = {(a.get("doc_id"), norm(a.get("quote")))
              for a in note["anchors"]}
        if not force and fp & existing_fp:
            # sorted(): set iteration order varies across
            # processes (hash randomization) and would make
            # merge outcomes — hence outputs — nondeterministic
            host = fp_note.get(sorted(fp & existing_fp)[0])
            attach_anchors(host, note)
            return None
        if not force:
            # near-duplicate quotes (annotation fragment vs full
            # sentence) must not spawn twin notes; containment
            # (not Jaccard) so a fragment of a sentence counts,
            # and numeric tokens must nest so two genuinely
            # different values are never merged. When the new
            # note is richer (it carries the measurement the
            # fragment lacked), merge its content into the
            # existing note instead of dropping it.
            for a in note["anchors"]:
                for (edoc, equote) in sorted(existing_fp):
                    if edoc != a.get("doc_id") or not equote:
                        continue
                    ta = set(tokens(a.get("quote")))
                    tb = set(tokens(equote))
                    if not ta or not tb:
                        continue
                    containment = len(ta & tb) / min(len(ta), len(tb))
                    nums_a = {t for t in ta if any(c.isdigit()
                                                   for c in t)}
                    nums_b = {t for t in tb if any(c.isdigit()
                                                   for c in t)}
                    if containment >= 0.85 and \
                            (nums_a <= nums_b or nums_b <= nums_a):
                        old = fp_note.get((edoc, equote))
                        new_st = note.get("structured") or {}
                        if old is not None and new_st.get("value") \
                                and not (old.get("structured")
                                         or {}).get("value"):
                            old["structured"] = new_st
                            old["body"] = note["body"]
                            old["title"] = note["title"]
                        attach_anchors(old, note)
                        return None
        note["note_id"] = next_id()
        note["drafted_by"] = "extract"
        note.setdefault("status", "active")
        note_list.append(note)
        drafted.append(note)
        existing_fp.update(fp)
        for a in note["anchors"]:
            fp_note[(a.get("doc_id"), norm(a.get("quote")))] = note
        return note

    ann_by_id = {a.get("annotation_id"): a
                 for a in annotations.get("annotations", [])}
    covered_ann = {a.get("annotation_id") for n in note_list
                   for a in n.get("anchors") or []
                   if a.get("annotation_id")}
    ann_skips = {s.get("annotation_id")
                 for s in notes.get("annotation_skips", [])}

    all_relations = []
    for sdoc in extraction["documents"]:
        if sdoc.get("merged_into"):
            continue
        did = sdoc["doc_id"]
        sents = sdoc["sentences"]
        concepts = extract_concepts(sents)
        concept_terms = [c["term"] for c in concepts.values()]
        relations = extract_relations(sents, concept_terms)
        all_relations += relations
        doc_drafted = 0
        overflow = 0

        # 1) annotation notes (coverage by construction)
        for a in sdoc["annotations"]:
            aid = a.get("annotation_id")
            if aid in covered_ann or aid in ann_skips:
                continue
            quote = (a.get("quote") or "").strip()
            comment = (a.get("comment") or "").strip()
            if a.get("anchor_status") != "verified" and \
                    sdoc["text_layer"]:
                notes.setdefault("annotation_skips", []).append({
                    "annotation_id": aid,
                    "reason": "quote could not be re-anchored to "
                              "the source text; needs agent/OCR "
                              "review (see anchor_correction)"})
                checklist.append(
                    f"MISSING {aid} ({did}): annotation quote "
                    f"unverified — re-anchor manually or accept "
                    f"the skip")
                continue
            if not quote and comment:
                quote = comment
            if not quote:
                notes.setdefault("annotation_skips", []).append({
                    "annotation_id": aid,
                    "reason": "annotation carries no extractable "
                              "text (scanned mark without OCR)"})
                checklist.append(
                    f"MISSING {aid} ({did}): scanned annotation "
                    f"without text — OCR with a runtime tool or "
                    f"accept the skip")
                continue
            doubt = any(c in comment.lower() for c in DOUBT_CUES)
            ntype = "question" if doubt else (
                "critique" if a.get("kind") == "margin_note"
                else "claim")
            slots = assertion_slots(quote)
            section = _section_of(sdoc, quote, a.get("page"))
            if comment and doubt:
                stmt = derived_statement(quote, slots)
                body = (f"{comment} — anchored claim: "
                        f"{stmt or chr(34) + _trim_quote(quote, 140) + chr(34)}")
                origin = "paraphrase"
            elif comment:
                stmt = derived_statement(quote, slots)
                body = (f"{comment} — anchored claim: "
                        f"{stmt or chr(34) + _trim_quote(quote, 140) + chr(34)}")
                origin = "paraphrase"
            else:
                body, origin, stmt = _note_body(quote, slots)
            ents = entities_of(quote, concept_terms)
            if slots.get("metric") and \
                    slots["metric"] not in ents:
                ents = (ents + [slots["metric"]])[:8]
            topics = [t for t in [section] + ents[:2] if t] or [did]
            anchor = {"doc_id": did, "page": a.get("page"),
                      "locator": a.get("locator"),
                      "quote": _trim_quote(quote),
                      "annotation_id": aid}
            if section:
                anchor["section"] = section
            note = add_note({
                "type": ntype,
                "title": _note_title(quote, slots,
                                     fallback=comment or quote),
                "body": body,
                "origin": origin,
                "confidence": "high",
                "verification_status": (
                    "verified" if a.get("anchor_status") == "verified"
                    else "unverified"),
                "anchors": [anchor],
                "topics": topics,
                "entities": ents,
                "tags": ["annotation"] + (["to-verify"] if doubt
                                          else ["key-claim"]),
                "structured": {**slots,
                               "reusable_point": stmt,
                               "reader_comment": comment},
                "links": []})
            if note is None:
                continue
            doc_drafted += 1
            if doubt:
                max_q += 1
                questions.append({
                    "qid": f"q{max_q:03d}", "text": comment,
                    "status": "open", "grade": "needs_lookup",
                    "lookup_path": f"re-check {did} "
                                   f"{a.get('locator')} and the "
                                   f"data it cites",
                    "note_refs": [note["note_id"]],
                    "answer_note_refs": []})

        # 2) concept cards from definition sentences
        for key in sorted(concepts):
            c = concepts[key]
            s = c["sentence"]
            if doc_drafted >= MAX_DRAFT_PER_DOC:
                overflow += 1
                continue
            term_low = c["term"].lower()
            # definition = the definitional clause, not the whole
            # sentence restated
            definition = _trim_quote(s["text"], 300)
            dm = re.search(r"(?:is defined as|refers to|is known as|"
                           r"是指|定义为|称为)\s*(.+)", s["text"],
                           re.I)
            if dm:
                definition = _trim_quote(dm.group(1), 300)
            # related concepts: relation triples + same-paragraph
            # co-occurrence (v3 used the definition sentence only,
            # which is almost always empty)
            related = sorted({
                r["object"] if r["subject"] == c["term"]
                else r["subject"]
                for r in relations
                if c["term"] in (r["subject"], r["object"])})
            para_terms = sorted({
                t for t in concept_terms
                if t != c["term"] and any(
                    x["paragraph"] == s["paragraph"] and
                    t.lower() in x["text"].lower() for x in sents)})
            related = sorted(set(related) | set(para_terms))
            card_relations = [
                {"subject": r["subject"], "relation": r["relation"],
                 "object": r["object"],
                 "quote": r["anchor"]["quote"]}
                for r in relations
                if c["term"] in (r["subject"], r["object"])]
            applications = [
                _trim_quote(x["text"], 160) for x in sents
                if term_low in x["text"].lower()
                and any(u in x["text"].lower() for u in USE_CUES)]
            evidence = [
                _trim_quote(x["text"], 160) for x in sents
                if term_low in x["text"].lower()
                and x is not s
                and ({"numeric", "polarity"} &
                     sentence_cues(x["text"]))][:3]
            to_verify = [
                _trim_quote(x["text"], 160) for x in sents
                if term_low in x["text"].lower()
                and ({"limitation", "question"} &
                     sentence_cues(x["text"]))][:3]
            body = (f"{c['term']}: {definition} "
                    f"(anchored: \"{_trim_quote(s['text'], 140)}\")")
            note = add_note({
                "type": "summary", "title": f"Concept: {c['term']}",
                "body": body,
                "origin": "paraphrase", "confidence": "high",
                "verification_status": "verified",
                "anchors": [{"doc_id": did, "page": s.get("page"),
                             "locator": s["locator"],
                             "section": s["section"],
                             "paragraph": s["paragraph"],
                             "quote": _trim_quote(s["text"])}],
                "topics": [s["section"], c["term"]],
                "entities": [c["term"]],
                "tags": ["definition"], "links": [],
                "structured": {"role": "definition",
                               "reusable_point":
                                   f"{c['term']}: {definition}"},
                "card_kind": "concept",
                "card": {"kind": "concept", "term": c["term"],
                         "definition": definition,
                         "source_anchor": {
                             "doc_id": did,
                             "quote": _trim_quote(s["text"])},
                         "related_concepts": related,
                         "relations": card_relations,
                         "evidence": evidence,
                         "to_verify": to_verify,
                         "applications": applications or [
                             "no application sentence found in "
                             "the source text"]}})
            if note:
                doc_drafted += 1
                checklist.append(
                    f"CONFIRM {note['note_id']} ({did}): concept "
                    f"card for {c['term']!r} drafted from its "
                    f"defining sentence")

        # 3) method cards per paragraph cluster of method sentences
        method_paras = {}
        for s in sents:
            if "method" in sentence_cues(s["text"]):
                method_paras.setdefault(s["paragraph"], []).append(s)
        for para_idx in sorted(method_paras):
            if doc_drafted >= MAX_DRAFT_PER_DOC:
                overflow += 1
                continue
            group = method_paras[para_idx]
            first = group[0]
            steps = []
            for s in group:
                parts = re.split(r",?\s+followed by\s+|;\s+",
                                 s["text"])
                steps += [p.strip(" .") for p in parts if p.strip()]
            section_sents = [x for x in sents
                             if x["section"] == first["section"]]
            # applicability = extracted condition clauses from the
            # method's own sentences/section (v3's substring cue
            # silently picked arbitrary sentences)
            conds = []
            for x in group + section_sents:
                for clause in extract_conditions(x["text"]):
                    if clause not in conds:
                        conds.append(clause)
            applicability = ("; ".join(conds[:3]) if conds else
                             "not stated in the anchored passage")
            limitations = next(
                (_trim_quote(x["text"], 200) for x in section_sents
                 if "limitation" in sentence_cues(x["text"])),
                "not stated in the anchored passage")
            slots = assertion_slots(first["text"])
            body = (f"Method ({len(steps[:8])} steps): "
                    f"{steps[0][:110] if steps else ''} "
                    f"(anchored: \"{_trim_quote(first['text'], 140)}\")")
            note = add_note({
                "type": "method",
                "title": _title_of(first["text"]),
                "body": body,
                "origin": "paraphrase", "confidence": "high",
                "verification_status": "verified",
                "anchors": [{"doc_id": did, "page": first.get("page"),
                             "locator": first["locator"],
                             "section": first["section"],
                             "paragraph": first["paragraph"],
                             "quote": _trim_quote(first["text"])}],
                "topics": [first["section"]],
                "entities": entities_of(first["text"], concept_terms),
                "tags": ["method-step"], "links": [],
                "structured": {**slots, "role": "method",
                               "reusable_point":
                                   f"Method: {steps[0][:120]}"
                                   if steps else ""},
                "card_kind": "method",
                "card": {"kind": "method", "steps": steps[:8],
                         "applicability": applicability,
                         "limitations": limitations}})
            if note:
                doc_drafted += 1
                if "not stated" in applicability or \
                        "not stated" in limitations:
                    checklist.append(
                        f"CONFIRM {note['note_id']} ({did}): "
                        f"method card applicability/limitations "
                        f"not stated in source — fill from "
                        f"context or accept")

        # 4) claim / limitation / question sentences — mined
        # paragraph-spread: every paragraph's strongest sentence is
        # drafted (score >= 1), stronger sentences anywhere too
        # (score >= 2). v3 mined globally by score, concentrating
        # notes and leaving whole paragraphs unprocessed.
        def _sent_score(cues):
            return (3 if "numeric" in cues else 0) + \
                (2 if "polarity" in cues else 0) + \
                (2 if "conclusion" in cues else 0) + \
                (1 if "limitation" in cues else 0) + \
                (2 if "question" in cues else 0) + \
                (1 if "method" in cues else 0)

        scored = []
        para_best = {}
        for s in sents:
            cues = sentence_cues(s["text"])
            score = _sent_score(cues)
            if score >= 2:
                scored.append((-score, s["paragraph"], s["sentence"],
                               s, cues))
            cur = para_best.get(s["paragraph"])
            if cur is None or score > cur[0]:
                para_best[s["paragraph"]] = (score, s, cues)
        chosen = {(x[3]["paragraph"], x[3]["sentence"])
                  for x in scored}
        for para_idx, (score, s, cues) in sorted(para_best.items()):
            if score >= 1 and (para_idx, s["sentence"]) not in chosen:
                scored.append((-score, para_idx, s["sentence"], s,
                               cues))
        scored.sort(key=lambda x: (x[0], x[1], x[2]))
        for _neg, _p, _si, s, cues in scored:
            if doc_drafted >= MAX_DRAFT_PER_DOC:
                overflow += 1
                continue
            if "question" in cues:
                ntype, tag = "question", "to-verify"
            elif "limitation" in cues and "numeric" not in cues:
                ntype, tag = "critique", "limitation"
            else:
                ntype, tag = "claim", "key-claim"
            slots = assertion_slots(s["text"])
            body, origin, stmt = _note_body(s["text"], slots)
            ents = entities_of(s["text"], concept_terms)
            if slots.get("metric") and \
                    slots["metric"] not in ents:
                ents = (ents + [slots["metric"]])[:8]
            note = add_note({
                "type": ntype,
                "title": _note_title(s["text"], slots),
                "body": body,
                "origin": origin, "confidence": "high",
                "verification_status": "verified",
                "anchors": [{"doc_id": did, "page": s.get("page"),
                             "locator": s["locator"],
                             "section": s["section"],
                             "paragraph": s["paragraph"],
                             "quote": _trim_quote(s["text"])}],
                "topics": [t for t in [s["section"]] + ents[:2] if t],
                "entities": ents,
                "tags": [tag], "links": [],
                "structured": {**slots, "reusable_point": stmt}})
            if note:
                doc_drafted += 1
                if ntype == "question":
                    max_q += 1
                    questions.append({
                        "qid": f"q{max_q:03d}", "text": s["text"],
                        "status": "open", "grade": "open",
                        "lookup_path": "",
                        "note_refs": [note["note_id"]],
                        "answer_note_refs": []})

        # 5) section summaries for sections still without notes
        noted_sections = {a.get("section") for n in note_list
                          for a in n.get("anchors") or []
                          if a.get("doc_id") == did and a.get("section")}
        for sec in sdoc["sections"]:
            title = sec["title"]
            if title in noted_sections:
                continue
            sec_sents = [s for s in sents if s["section"] == title]
            low = title.lower()
            if low == "(front matter)":
                # front matter earns a summary only from a
                # claim-bearing sentence; title/author lines are
                # metadata, recorded on the document record
                claim_sents = [s for s in sec_sents
                               if sentence_cues(s["text"])]
                if not claim_sents:
                    notes.setdefault("section_skips", []).append({
                        "doc_id": did, "section": title,
                        "reason": "front matter (title/authors); "
                                  "metadata recorded on the "
                                  "document record"})
                    continue
                sec_sents = claim_sents
                reason = None
            elif low in REFERENCE_LEADS:
                reason = ("bibliographic entries; no claim-bearing "
                          "sentences to consolidate")
            elif low in ADMIN_LEADS:
                reason = ("administrative text without research "
                          "claims")
            elif not sec_sents:
                reason = ("no extractable sentences in this section")
            elif doc_drafted >= MAX_DRAFT_PER_DOC:
                reason = ("draft cap reached; key sentences listed "
                          "in the review checklist")
            else:
                reason = None
            if reason:
                notes.setdefault("section_skips", []).append({
                    "doc_id": did, "section": title,
                    "reason": reason})
                continue
            first = sec_sents[0]
            slots = assertion_slots(first["text"])
            body, origin, stmt = _note_body(first["text"], slots)
            note = add_note({
                "type": "summary",
                "title": f"{title}: lead statement",
                "body": body,
                "origin": origin, "confidence": "high",
                "verification_status": "verified",
                "anchors": [{"doc_id": did, "page": first.get("page"),
                             "locator": first["locator"],
                             "section": title,
                             "paragraph": first["paragraph"],
                             "quote": _trim_quote(first["text"])}],
                "topics": [title],
                "entities": entities_of(first["text"],
                                        concept_terms),
                "tags": ["summary"], "links": [],
                "structured": {**slots, "reusable_point": stmt}})
            if note:
                doc_drafted += 1

        # 5b) paragraph coverage: every paragraph carries a note
        # anchored in it or a named skip with a mechanical reason
        # (per-paragraph annotation is the rubric's structuring
        # standard; v3 reconciled sections only).
        covered_paras = set()
        for n in note_list:
            for a in n.get("anchors") or []:
                if a.get("doc_id") != did:
                    continue
                if a.get("paragraph") is not None:
                    covered_paras.add(a["paragraph"])
                elif a.get("quote"):
                    nq = norm(a["quote"])
                    for pi2, para2 in enumerate(
                            sdoc.get("paragraphs") or []):
                        if nq and nq in norm(para2.get("text")):
                            covered_paras.add(pi2)
                            break
        para_skips = {(s.get("doc_id"), s.get("paragraph"))
                      for s in notes.get("paragraph_skips", [])}
        for pi, para in enumerate(sdoc.get("paragraphs") or []):
            if pi in covered_paras or (did, pi) in para_skips:
                continue
            p_sents = [s for s in sents if s["paragraph"] == pi]
            low = (para.get("section") or "").lower()
            if low in REFERENCE_LEADS:
                reason = ("bibliographic entries; no claim-bearing "
                          "sentences to consolidate")
            elif low in ADMIN_LEADS:
                reason = ("administrative text without research "
                          "claims")
            elif not p_sents:
                reason = "no extractable sentences in this paragraph"
            elif all(not sentence_cues(s["text"]) for s in p_sents):
                reason = ("no claim-bearing cues (connective or "
                          "background text); retained in the "
                          "structure record")
            elif doc_drafted >= MAX_DRAFT_PER_DOC:
                reason = ("per-document draft cap reached; key "
                          "sentences listed in the review checklist")
            else:
                reason = ("sentences below the draft threshold; "
                          "retained in the structure record")
            notes.setdefault("paragraph_skips", []).append({
                "doc_id": did, "paragraph": pi,
                "locator": para.get("locator"),
                "section": para.get("section"),
                "reason": reason})
        if overflow:
            checklist.append(
                f"OPTIONAL {did}: {overflow} further key sentences "
                f"not drafted (per-document cap "
                f"{MAX_DRAFT_PER_DOC}); add notes manually if "
                f"the case needs them")
        if not sdoc["sentences"] and not sdoc["annotations"]:
            notes.setdefault("document_skips", []).append({
                "doc_id": did,
                "reason": "no extractable text or annotations; "
                          "see extraction failures"})

    # 6) links: polarity pairs, same-claim, uses-method
    def add_link(note, to, relation, basis):
        links = note.setdefault("links", [])
        if any(l.get("to") == to and l.get("relation") == relation
               for l in links):
            return
        if len(links) >= 4:
            return
        links.append({"to": to, "relation": relation, "basis": basis})

    numeric_conflicts = []
    for i, a in enumerate(drafted):
        for b in drafted[i + 1:]:
            sa = a.get("structured") or {}
            sb = b.get("structured") or {}
            same_metric = bool(sa.get("metric")) and \
                norm_key(sa.get("metric")) == \
                norm_key(sb.get("metric"))
            shared = (set(a.get("entities") or []) &
                      set(b.get("entities") or [])) | \
                     (set(a.get("topics") or []) &
                      set(b.get("topics") or []))
            if same_metric:
                # the shared metric itself is the shared subject
                shared = shared | {sa["metric"]}
            if not shared:
                continue
            pa, na = polarity((a.get("title") or "") + " " +
                              (a.get("body") or ""))
            pb, nb = polarity((b.get("title") or "") + " " +
                              (b.get("body") or ""))
            qa = (a["anchors"][0].get("quote") or "") if a.get(
                "anchors") else ""
            qb = (b["anchors"][0].get("quote") or "") if b.get(
                "anchors") else ""
            # numeric conflict: same entity+metric, different
            # values — the strongest contradiction evidence
            if same_metric and sa.get("value") and sb.get("value") \
                    and sa["value"] != sb["value"]:
                shared_ents = (set(a.get("entities") or []) &
                               set(b.get("entities") or []))
                ent = sorted(shared_ents)[0] if shared_ents \
                    else sa["metric"]
                add_link(a, b["note_id"], "contradicts",
                         f"same metric '{sa['metric']}' on {ent} "
                         f"with different anchored values: "
                         f"{sa['value']}{sa.get('unit', '')} vs "
                         f"{sb['value']}{sb.get('unit', '')}")
                numeric_conflicts.append({
                    "entity": ent, "metric": sa["metric"],
                    "values": [sa["value"] + (sa.get("unit") or ""),
                               sb["value"] + (sb.get("unit") or "")],
                    "notes": [a["note_id"], b["note_id"]],
                    "quotes": [qa, qb]})
            elif (pa and nb) or (na and pb):
                basis = (f"opposite polarity on "
                         f"{sorted(shared)[0]}: anchored quotes "
                         f"disagree in direction")
                if same_metric:
                    basis += (f" (same metric '{sa['metric']}')")
                add_link(a, b["note_id"], "contradicts", basis)
            elif (pa and pb) or (na and nb):
                add_link(a, b["note_id"], "supports",
                         f"same-direction anchored claims on "
                         f"{sorted(shared)[0]}"
                         + (f" (same metric '{sa['metric']}')"
                            if same_metric else ""))
            # cross-paragraph echo: same entity, one note states
            # conditions the other lacks -> extends
            pa_idx = (a["anchors"][0].get("paragraph")
                      if a.get("anchors") else None)
            pb_idx = (b["anchors"][0].get("paragraph")
                      if b.get("anchors") else None)
            if pa_idx is not None and pb_idx is not None and \
                    pa_idx != pb_idx and \
                    bool(sa.get("conditions")) != \
                    bool(sb.get("conditions")):
                cond_note = a if sa.get("conditions") else b
                other = b if cond_note is a else a
                add_link(cond_note, other["note_id"], "extends",
                         f"adds conditions "
                         f"{(cond_note.get('structured') or {}).get('conditions')} "
                         f"for the shared entity "
                         f"{sorted(shared)[0]} stated without "
                         f"conditions in the other note")
            if qa and qb and token_overlap(qa, qb) >= 0.75 and \
                    a["anchors"][0].get("doc_id") != \
                    b["anchors"][0].get("doc_id"):
                add_link(a, b["note_id"], "same_claim_as",
                         f"anchor quotes overlap "
                         f"{token_overlap(qa, qb):.2f} across "
                         f"documents")
    if numeric_conflicts:
        existing = notes.setdefault("numeric_conflicts", [])
        keys = {(c.get("entity"), c.get("metric"),
                 tuple(c.get("notes") or [])) for c in existing}
        # the same value pair found via two note pairs is one
        # conflict, reported once
        val_keys = {(c.get("metric"),
                     frozenset(c.get("values") or []))
                    for c in existing}
        for c in numeric_conflicts:
            vk = (c["metric"], frozenset(c["values"]))
            if (c["entity"], c["metric"],
                    tuple(c["notes"])) not in keys and \
                    vk not in val_keys:
                existing.append(c)
                val_keys.add(vk)
    method_notes = [n for n in drafted if n.get("type") == "method"]
    for n in drafted:
        if n.get("type") != "claim":
            continue
        body_low = (n.get("body") or "").lower()
        for mn in method_notes:
            if mn["anchors"][0].get("doc_id") != \
                    n["anchors"][0].get("doc_id"):
                continue
            mtoks = [t for t in tokens(mn.get("title") or "")
                     if len(t) > 3]
            if mtoks and sum(1 for t in mtoks if t in body_low) >= 2:
                add_link(n, mn["note_id"], "uses_method",
                         "claim sentence names the method's "
                         "procedure terms")

    # 7) synthesis drafts for entities claimed in >=2 documents
    by_entity = defaultdict(list)
    for n in drafted:
        if n.get("type") == "claim":
            for e in n.get("entities") or []:
                by_entity[e].append(n)
    for entity in sorted(by_entity):
        group = by_entity[entity]
        docs = {n["anchors"][0].get("doc_id") for n in group}
        if len(docs) < 2:
            continue
        picked = []
        seen_docs = set()
        for n in group:
            d = n["anchors"][0].get("doc_id")
            if d not in seen_docs:
                picked.append(n)
                seen_docs.add(d)
            if len(picked) == 2:
                break
        if len(picked) < 2:
            continue
        q1 = picked[0]["anchors"][0]["quote"]
        q2 = picked[1]["anchors"][0]["quote"]
        d1 = picked[0]["anchors"][0]["doc_id"]
        d2 = picked[1]["anchors"][0]["doc_id"]
        s1 = picked[0].get("structured") or {}
        s2 = picked[1].get("structured") or {}
        stmt1 = s1.get("reusable_point") or _trim_quote(q1, 110)
        stmt2 = s2.get("reusable_point") or _trim_quote(q2, 110)
        if s1.get("metric") and norm_key(s1.get("metric")) == \
                norm_key(s2.get("metric")) and s1.get("value") and \
                s2.get("value"):
            verdict = ("agree" if s1["value"] == s2["value"] else
                       f"disagree on {s1['metric']}: "
                       f"{s1['value']}{s1.get('unit', '')} vs "
                       f"{s2['value']}{s2.get('unit', '')}")
        elif s1.get("direction") and s2.get("direction"):
            verdict = ("agree in direction"
                       if s1["direction"] == s2["direction"]
                       else "disagree in direction")
        else:
            verdict = "report complementary aspects"
        note = add_note({
            "type": "synthesis",
            "title": f"Cross-document position on {entity}",
            "body": f"On {entity}, {d1} reports: {stmt1} "
                    f"[{picked[0]['note_id']}]; {d2} reports: "
                    f"{stmt2} [{picked[1]['note_id']}]. "
                    f"The two sources {verdict}.",
            "origin": "paraphrase", "confidence": "medium",
            "verification_status": "verified",
            "anchors": [picked[0]["anchors"][0],
                        picked[1]["anchors"][0]],
            "topics": [entity], "entities": [entity],
            "tags": ["key-claim"], "links": [],
            "structured": {"role": "synthesis",
                           "reusable_point":
                               f"{entity}: sources {verdict}"}},
            force=True)
        if note:
            checklist.append(
                f"CONFIRM {note['note_id']}: synthesis draft "
                f"composes two anchored quotes on {entity!r}; "
                f"rewrite the interpretation in your own words")

    # 7b) answer reader questions from the material when it can
    # (v3 left every question open; self_answerable was never
    # assigned mechanically)
    all_sents = [s for sdoc in extraction["documents"]
                 if not sdoc.get("merged_into")
                 for s in sdoc["sentences"]]
    for q in questions:
        if q.get("status") == "answered":
            continue
        answer, note_id = _answer_question_mechanically(
            q.get("text") or "", all_sents, note_list)
        if answer:
            q["status"] = "answered"
            q["grade"] = "self_answerable"
            q["answer"] = answer
            q["answer_note_refs"] = [note_id] if note_id else []
            q["lookup_path"] = ""
        else:
            # concrete lookup path naming where to verify; keep a
            # more specific path already recorded (e.g. from the
            # annotation that raised the doubt)
            ents = entities_of(q.get("text") or "", [])
            q["grade"] = "needs_lookup"
            if not (q.get("lookup_path") or "").strip():
                q["lookup_path"] = (
                    "search the consolidated index for "
                    + (", ".join(ents[:3]) if ents else
                       "the question's key terms")
                    + "; if absent, check the source documents' "
                      "results/discussion sections and the data "
                      "they cite")
            if re.search(r"future|further|remain|尚待|未来|进一步",
                         q.get("text") or "", re.I):
                q["grade"] = "open"
                q["lookup_path"] = ""

    # 8) case-question answers: library-fact questions are computed
    # from inventory/extraction facts; content questions are
    # composed from the top notes' derived statements with
    # citations (v3 concatenated raw quotes, which does not answer
    # library-repair questions at all).
    coverage_now = build_coverage(
        notes, annotations.get("annotations", []),
        {a.get("annotation_id") for n in note_list
         for a in n.get("anchors") or [] if a.get("annotation_id")})
    # paragraph coverage for library answers
    para_total = para_covered = 0
    for sdoc in extraction["documents"]:
        if sdoc.get("merged_into"):
            continue
        cov = set()
        for n in note_list:
            for a in n.get("anchors") or []:
                if a.get("doc_id") == sdoc["doc_id"] and \
                        a.get("paragraph") is not None:
                    cov.add(a["paragraph"])
        para_total += len(sdoc.get("paragraphs") or [])
        para_covered += len(cov)
    coverage_now["paragraph_coverage"] = {
        "paragraphs_total": para_total,
        "paragraphs_covered": para_covered}
    note_by_id = {n.get("note_id"): n for n in note_list}
    for cq in case_questions:
        if cq.get("status") in ("answered", "partial",
                                "unanswerable") and \
                not cq.get("draft"):
            continue
        qtext = cq.get("text") or ""
        # a question can ask about several library facts at
        # once ("哪些文件是重复或别名？"); answer each matched
        # kind instead of only the first pattern that hits.
        lib_kinds = [k for k, pat in LIBRARY_Q_PATTERNS
                     if pat.search(qtext)][:3]
        if lib_kinds:
            answers, citations = [], []
            for lib_kind in lib_kinds:
                a2, c2, _r = _library_answer(
                    lib_kind, inventory, extraction, notes,
                    coverage_now)
                if a2:
                    answers.append(a2)
                    citations += [c for c in c2
                                  if c not in citations]
            if answers:
                cq["status"] = "answered"
                cq["answer"] = " | ".join(answers)
                cq["citations"] = citations
                cq["reason"] = ""
                cq["draft"] = True
                checklist.append(
                    f"CONFIRM {cq.get('qid')}: library-fact answer "
                    f"computed from inventory/extraction records "
                    f"({', '.join(lib_kinds)}) — verify against "
                    f"operation-log.json, then remove the draft "
                    f"flag")
                continue
        _qt, hits, _fps = run_search(notes, qtext)
        if hits and hits[0]["score"] >= 0.5:
            top = hits[:3]
            parts = []
            citations = []
            for h in top:
                citations.append(h["note_id"])
                n = note_by_id.get(h["note_id"]) or {}
                stmt = (n.get("structured") or {}).get(
                    "reusable_point") or n.get("title") or ""
                anc = (h["anchors"] or [{}])[0]
                parts.append(
                    f"{stmt} [{h['note_id']}, "
                    f"{anc.get('doc_id')} {anc.get('locator')}]")
            cq["status"] = "answered"
            cq["answer"] = "; ".join(parts)
            cq["citations"] = citations
            cq["reason"] = ""
            cq["draft"] = True
            checklist.append(
                f"CONFIRM {cq.get('qid')}: answer composed from "
                f"{len(top)} notes' derived statements — verify "
                f"it answers the question, then remove the draft "
                f"flag")
        elif hits and hits[0]["score"] >= 0.34:
            parts = []
            for h in hits[:2]:
                n = note_by_id.get(h["note_id"]) or {}
                stmt = (n.get("structured") or {}).get(
                    "reusable_point") or n.get("title") or ""
                parts.append(f"{stmt} [{h['note_id']}]")
            cq["status"] = "partial"
            cq["answer"] = ("Partially supported by the notes: " +
                            "; ".join(parts))
            cq["citations"] = [h["note_id"] for h in hits[:2]]
            cq["reason"] = ("search hits are weak (top score "
                            f"{hits[0]['score']}); the material "
                            f"may not fully answer this question")
            cq["draft"] = True
            checklist.append(
                f"MISSING {cq.get('qid')}: only weak search hits "
                f"— read the material for a fuller answer or "
                f"accept partial")
        else:
            cq["status"] = "unanswerable"
            cq["answer"] = ""
            cq["citations"] = []
            cq["reason"] = ("no consolidated note matches this "
                            "question"
                            + (f" (weak token matches below the "
                               f"0.34 threshold discarded: top "
                               f"score {hits[0]['score']})"
                               if hits else "")
                            + "; the provided material does "
                              "not contain the answer")
            cq["draft"] = True
            checklist.append(
                f"CONFIRM {cq.get('qid')}: no search hits — "
                f"confirm the material truly lacks this answer")

    # concept relations are a first-class deliverable
    if all_relations:
        existing = notes.setdefault("concept_relations", [])
        keys = {(r.get("subject"), r.get("relation"),
                 r.get("object")) for r in existing}
        for r in all_relations:
            if (r["subject"], r["relation"],
                    r["object"]) not in keys:
                existing.append(r)

    return drafted


_ALIAS_STMT_PATTERNS = [
    re.compile(r"alias[:：]\s*(?:the file\s*)?([\w.\-]+)"
               r"\s+is the same(?:\s+as)?\s+([\w.\-]+)", re.I),
    re.compile(r"([\w.\-]+)\s+is the same\s+"
               r"(?:paper|work|document)\s+as\s+([\w.\-]+)", re.I),
    re.compile(r"([\w.\-]+)\s+and\s+([\w.\-]+)\s+are the same\s+"
               r"(?:paper|work|document)", re.I),
    re.compile(r"([\w.\-]+)\s+is a duplicate of\s+([\w.\-]+)", re.I),
    re.compile(r"([\w.\-]+)\s+duplicates\s+([\w.\-]+)", re.I),
    re.compile(r"([\w.\-\u4e00-\u9fff]+)\s*与\s*"
               r"([\w.\-\u4e00-\u9fff]+)\s*为同一(?:文献|文件|论文)"),
    re.compile(r"([\w.\-\u4e00-\u9fff]+)\s*和\s*"
               r"([\w.\-\u4e00-\u9fff]+)\s*是同一(?:篇|文献|文件|论文)"),
    re.compile(r"([\w.\-\u4e00-\u9fff]+)\s*是\s*"
               r"([\w.\-\u4e00-\u9fff]+)\s*的(?:副本|别名)"),
]


def _alias_statement_pairs(note_text, doc_ids):
    """(stem_a, stem_b) pairs from an administrative alias
    statement. At least one side must resolve to a known document
    stem, so stray prose cannot fabricate a merge."""
    pairs = []
    for pat in _ALIAS_STMT_PATTERNS:
        m = pat.search(note_text or "")
        if not m:
            continue
        a, b = stem_key(m.group(1)), stem_key(m.group(2))
        if a and b and a != b and (a in doc_ids or b in doc_ids):
            pairs.append((a, b))
    return pairs


def alias_groups(notes, inventory, extraction_docs):
    """Alias groups with basis and consolidation decision.

    Consolidation (actual merge) requires an administrative alias
    statement, or equal metadata titles corroborated by text
    overlap >= 0.5. Title-only matches are declared but not merged
    (two different works can share a generic title)."""
    documents = {d.get("doc_id"): d for d in notes.get("documents", [])}
    doc_ids = set(documents)
    sdoc_by_id = {s["doc_id"]: s for s in extraction_docs}
    groups = []  # {members, basis, consolidate}

    def text_overlap(a, b):
        ta = (sdoc_by_id.get(a) or {}).get("text") or ""
        tb = (sdoc_by_id.get(b) or {}).get("text") or ""
        if not ta or not tb:
            return 0.0
        return token_overlap(ta[:4000], tb[:4000])

    # Union-find over statement pairs and equal-title groups.
    # v4 subtracted already-grouped members from title groups,
    # orphaning a third same-title document (e.g. the PDF beside
    # a TXT + its alias) and failing alias reconciliation.
    parent = {d: d for d in doc_ids}

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a, b):
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[rb] = ra

    stmt_pairs = []
    for vn in (inventory or {}).get("version_notes", []):
        stmt_pairs += _alias_statement_pairs(vn.get("note", ""),
                                             doc_ids)
    stmt_members = set()
    for a, b in stmt_pairs:
        if a in doc_ids and b in doc_ids and a != b:
            union(a, b)
            stmt_members |= {a, b}
    title_groups = defaultdict(list)
    for d in documents.values():
        if d.get("merged_into"):
            continue
        title_groups[norm_key(d.get("title"))].append(d.get("doc_id"))
    title_corroborated = {}
    for tkey, ids in sorted(title_groups.items()):
        ids = sorted(set(ids))
        if len(ids) < 2 or not tkey:
            continue
        overlaps = [text_overlap(ids[0], x) for x in ids[1:]]
        title_corroborated[tuple(ids)] = all(
            o >= 0.5 for o in overlaps)
        for x in ids[1:]:
            union(ids[0], x)
    components = defaultdict(list)
    for d in sorted(doc_ids):
        components[find(d)].append(d)
    for members in sorted(components.values()):
        if len(members) < 2:
            continue
        members = sorted(members)
        stmt_sub = [m for m in members if m in stmt_members]
        if stmt_sub:
            # statement-connected members merge; same-title
            # members join the merge only with corroborating
            # text overlap against a statement member, so a
            # generic-title stranger is declared, not absorbed.
            merge_members = list(stmt_sub)
            for m in members:
                if m in merge_members:
                    continue
                if any(text_overlap(m, s) >= 0.5
                       for s in stmt_sub):
                    merge_members.append(m)
            basis = ("administrative version-note alias statement"
                     + (" + equal titles with text overlap "
                        ">= 0.5" if len(merge_members) > len(
                            stmt_sub) else ""))
        else:
            corroborated = title_corroborated.get(
                tuple(members), False)
            merge_members = list(members) if corroborated else []
            basis = ("equal normalized metadata titles"
                     + (" + text overlap >= 0.5" if corroborated
                        else "; text overlap below 0.5, "
                             "declared only"))
        groups.append({
            "members": members,
            "basis": basis,
            "consolidate": len(merge_members) >= 2,
            "consolidate_members": sorted(merge_members)})
    return groups


def _canonical_of(members, documents, sdoc_by_id):
    def rank(did):
        d = documents[did]
        vrank = max([_version_rank(f) for f in d.get("files") or []]
                    or [1])
        md_fields = sum(1 for k in ("title", "authors", "year",
                                    "doi")
                        if (d.get("metadata") or {}).get(k))
        sents = len((sdoc_by_id.get(did) or {}).get("sentences")
                    or [])
        return (vrank, md_fields, sents)
    return sorted(members, key=lambda d: (rank(d), d))[-1]


def consolidate_aliases(notes, inventory, extraction_docs, checklist):
    """Execute alias recovery: declare every alias group; for
    consolidation groups, merge alias documents into the canonical
    document (annotations/sentences re-pointed with provenance,
    metadata unioned, merged_into recorded). Returns recovery
    operation records. v3 only declared aliases and left the
    library split — the recovery operation itself never ran."""
    documents = {d.get("doc_id"): d for d in notes.get("documents", [])}
    sdoc_by_id = {s["doc_id"]: s for s in extraction_docs}
    recovery = []
    for group in alias_groups(notes, inventory, extraction_docs):
        members = [m for m in group["members"] if m in documents]
        if len(members) < 2:
            continue
        for did in members:
            cur = documents[did].setdefault("aliases", [])
            for o in members:
                if o != did and o not in cur:
                    cur.append(o)
        notes.setdefault("change_log", []).append({
            "alias_declaration": members,
            "basis": group["basis"],
            "by": "notes_build.py extract"})
        if not group["consolidate"]:
            checklist.append(
                f"CONFIRM aliases {members}: declared from "
                f"{group['basis']} — confirm they are the same "
                f"work; consolidation was not executed "
                f"automatically")
            continue
        merge_members = [m for m in
                         group.get("consolidate_members") or members
                         if m in documents]
        canonical = _canonical_of(merge_members, documents,
                                  sdoc_by_id)
        csdoc = sdoc_by_id.get(canonical)
        cdoc = documents[canonical]
        for alias in merge_members:
            if alias == canonical:
                continue
            adoc = documents[alias]
            asdoc = sdoc_by_id.get(alias)
            adoc["merged_into"] = canonical
            notes.setdefault("document_skips", []).append({
                "doc_id": alias,
                "reason": f"alias consolidated into canonical "
                          f"document {canonical}; annotations and "
                          f"sentences re-pointed with provenance"})
            # metadata union: canonical values win, alias fills gaps
            amd = adoc.get("metadata") or {}
            cmd_ = dict(cdoc.get("metadata") or {})
            prov = dict(cmd_.get("_provenance") or {})
            for k, v in amd.items():
                if k != "_provenance" and v and not cmd_.get(k):
                    cmd_[k] = v
                    prov[k] = {"source": f"alias document {alias} "
                                         f"metadata"}
            if cmd_ != (cdoc.get("metadata") or {}):
                cmd_["_provenance"] = prov
                cdoc["metadata"] = cmd_
                cdoc["metadata_missing"] = [
                    k for k in ("title", "authors", "year", "doi")
                    if not cmd_.get(k)]
            n_ann_repointed = len((asdoc or {}).get("annotations")
                                  or [])
            if csdoc is not None and asdoc is not None:
                for a in asdoc.get("annotations") or []:
                    a = dict(a)
                    a["original_doc_id"] = alias
                    a["doc_id"] = canonical
                    csdoc["annotations"].append(a)
                base_para = len(csdoc.get("paragraphs") or [])
                for s in asdoc.get("sentences") or []:
                    s = dict(s)
                    s["source_doc"] = alias
                    s["doc_id"] = canonical
                    s["paragraph"] = base_para + s["paragraph"]
                    csdoc["sentences"].append(s)
                csdoc["paragraphs"] = (csdoc.get("paragraphs") or []) \
                    + (asdoc.get("paragraphs") or [])
                have_secs = {s["title"]
                             for s in csdoc.get("sections") or []}
                for sec in asdoc.get("sections") or []:
                    if sec["title"] not in have_secs:
                        csdoc["sections"].append(sec)
                # numeric conflicts across the alias boundary
                for sa in list(csdoc["sentences"]):
                    if sa.get("source_doc"):
                        continue
                    for sb in asdoc.get("sentences") or []:
                        if numeric_tokens(sa["text"]) == \
                                numeric_tokens(sb["text"]):
                            continue
                        if token_overlap(sa["text"],
                                         sb["text"]) >= 0.8:
                            csdoc.setdefault(
                                "version_conflicts", []).append({
                                    "doc_id": canonical,
                                    "versions": [canonical, alias],
                                    "quotes": [sa["text"],
                                               sb["text"]],
                                    "note": "anchored text differs "
                                            "between alias "
                                            "documents; cite the "
                                            "canonical document"})
                csdoc["text"] = (csdoc.get("text") or "") + \
                    f"\n[[alias document {alias}]]\n" + \
                    (asdoc.get("text") or "")
                asdoc["merged_into"] = canonical
                asdoc["sections"] = []
                asdoc["sentences"] = []
                asdoc["annotations"] = []
                asdoc["paragraphs"] = []
            recovery.append({
                "operation": "alias_consolidation",
                "alias_document": alias,
                "canonical_document": canonical,
                "basis": group["basis"],
                "annotations_repointed": n_ann_repointed})
            notes.setdefault("change_log", []).append({
                "alias_consolidation": {
                    "alias": alias, "canonical": canonical,
                    "basis": group["basis"]},
                "by": "notes_build.py extract"})
            checklist.append(
                f"CONFIRM alias consolidation {alias} -> "
                f"{canonical}: executed from {group['basis']} — "
                f"verify the merge or split by editing "
                f"merged_into and re-running extract")
    return recovery


def cmd_extract(args):
    os.makedirs(args.work, exist_ok=True)
    inventory = load_json(os.path.join(args.work, "inventory.json"))
    if inventory is None:
        rc = cmd_inventory(args)
        if rc != 0:
            return rc
        inventory = load_json(os.path.join(args.work,
                                           "inventory.json"))
    notes = load_json(os.path.join(args.work, "notes.json")) or \
        empty_notes()
    annotations = load_json(os.path.join(args.work,
                                         "annotations.json")) or \
        {"color_legend": {}, "annotations": []}
    case_id, _fields, case_qs_seed, _problems = read_case(args.case)
    cq_data = load_json(os.path.join(args.work,
                                     "case-questions.json")) or {}
    case_questions = cq_data.get("questions") or [
        {"qid": q["qid"], "text": q["text"], "status": "unanswered",
         "answer": "", "citations": [], "reason": "not yet processed"}
        for q in case_qs_seed]

    checklist = []
    extraction_docs = []
    doc_texts, doc_sentences = {}, {}
    all_failures = []
    version_conflicts = []
    merged_annotations = []
    recovery_operations = []
    notes_docs = {d.get("doc_id"): d
                  for d in notes.get("documents", [])}
    for doc in inventory.get("documents", []):
        sdoc = extract_document(doc, args.input_dir)
        extraction_docs.append(sdoc)
        all_failures += sdoc["failures"]
        version_conflicts += sdoc["version_conflicts"]
    # metadata recovery from document text (before canonical choice,
    # so completeness reflects recovered fields with provenance)
    for sdoc in extraction_docs:
        ndoc = notes_docs.get(sdoc["doc_id"])
        if ndoc is None:
            continue
        for rec in recover_metadata(ndoc, sdoc):
            recovery_operations.append({
                "operation": "metadata_recovery",
                "doc_id": rec["doc_id"], "field": rec["field"],
                "value": rec["value"],
                "basis": "value stated in the document text; "
                         "provenance recorded in metadata"})
            notes.setdefault("change_log", []).append({
                "metadata_recovery": rec,
                "by": "notes_build.py extract"})
    # bibliography entries that matched no stem/citekey at
    # inventory time match by title against the recovered
    # document title; gaps fill with provenance, never invented.
    for entry in inventory.get("unmatched_metadata", []):
        etitle = norm_key((entry.get("metadata") or {}).get("title"))
        if not etitle:
            continue
        for sdoc in extraction_docs:
            ndoc = notes_docs.get(sdoc["doc_id"])
            if ndoc is None:
                continue
            if norm_key(ndoc.get("title")) != etitle:
                continue
            md = dict(ndoc.get("metadata") or {})
            prov = dict(md.get("_provenance") or {})
            filled = []
            for k, v in entry["metadata"].items():
                if v and not md.get(k):
                    md[k] = v
                    prov[k] = {"source": "bibliography file "
                                         f"{entry.get('source')}",
                               "citekey": entry.get("citekey", "")}
                    filled.append(k)
            if filled:
                md["_provenance"] = prov
                ndoc["metadata"] = md
                ndoc["metadata_missing"] = [
                    k for k in ("title", "authors", "year", "doi")
                    if not md.get(k)]
                if md.get("title"):
                    ndoc["title"] = md["title"]
                recovery_operations.append({
                    "operation": "bibliography_metadata",
                    "doc_id": sdoc["doc_id"], "fields": filled,
                    "basis": f"title match in "
                             f"{entry.get('source')}"})
            break
    # alias consolidation executes the recovery merge (v3 only
    # declared aliases and left documents split)
    recovery_operations += consolidate_aliases(
        notes, inventory, extraction_docs, checklist)
    for sdoc in extraction_docs:
        version_conflicts += [vc for vc in
                              sdoc.get("version_conflicts") or []
                              if vc not in version_conflicts]
        if sdoc.get("merged_into"):
            continue
        doc_texts[sdoc["doc_id"]] = norm(sdoc["text"])
        doc_sentences[sdoc["doc_id"]] = sdoc["sentences"]
        if sdoc["text_layer"] and sdoc["text"].strip():
            src_dir = os.path.join(args.work, "sources")
            os.makedirs(src_dir, exist_ok=True)
            write_text(os.path.join(src_dir,
                                    f"{sdoc['doc_id']}.txt"),
                       sdoc["text"])
    # annotation exports living beside the documents
    doc_ids = {d["doc_id"] for d in inventory.get("documents", [])
               if not notes_docs.get(d["doc_id"], {}).get(
                   "merged_into")}
    for f in inventory.get("files", []):
        path = os.path.join(args.input_dir, f["path"])
        found = []
        if f["ext"] == ".json":
            found = json_annotations(path)
        elif f["ext"] in (".csv", ".tsv"):
            found = csv_annotations(path)
        elif f["ext"] == ".md":
            found = md_annotations(path)
        for rec in found:
            hint = stem_key(rec.get("doc_hint") or "")
            target = hint if hint in doc_ids else None
            if target is None and hint:
                # headings like "paper-gbk 批注导出" carry the
                # document stem as a substring
                cands = [d for d in doc_ids
                         if len(d) >= 4 and (d in hint or
                                             hint in d)]
                if len(cands) == 1:
                    target = cands[0]
            if target is None:
                # fallback: associate by quote containment in a
                # document's text (v3 dropped such records)
                quote = norm(rec.get("quote"))
                quote_ns = re.sub(r"\s+", "", quote)
                best, best_score = None, 0.0
                for did, text in doc_texts.items():
                    if quote and (quote in text or
                                  (quote_ns and quote_ns in
                                   re.sub(r"\s+", "", text))):
                        best, best_score = did, 1.0
                        break
                    score = max((token_overlap(rec.get("quote"),
                                               s["text"])
                                 for s in doc_sentences.get(did, [])),
                                default=0.0)
                    if score > best_score:
                        best, best_score = did, score
                if best is not None and best_score >= 0.6:
                    target = best
                    rec["association_basis"] = (
                        f"quote containment/overlap "
                        f"{best_score:.2f} in {best}")
            if target is None and len(doc_ids) == 1:
                target = next(iter(doc_ids))
            if target is None:
                checklist.append(
                    f"MISSING annotation export {f['path']}: "
                    f"could not associate a record with a "
                    f"document; assign doc_id manually")
                continue
            rec["doc_id"] = target
            for sdoc in extraction_docs:
                if sdoc["doc_id"] == target:
                    sdoc["annotations"].append(rec)
    # merge annotations: extracted + existing agent records.
    # Dedupe is page-aware: the same sentence highlighted on two
    # pages is two annotations (v4 collapsed them into one).
    def ann_key(a):
        q = norm(a.get("quote"))
        if not q:
            q = (f"empty:{a.get('rect')}:"
                 f"{norm(a.get('comment'))}")
        return (a.get("doc_id"), q, a.get("kind"))

    merged = []

    def is_dup(a):
        key = ann_key(a)
        for m in merged:
            if ann_key(m) != key:
                continue
            pa, pm = a.get("page"), m.get("page")
            if pa is None or pm is None or pa == pm:
                return True
        return False

    for sdoc in extraction_docs:
        for a in sdoc["annotations"]:
            if not is_dup(a):
                merged.append(a)
    for a in annotations.get("annotations", []):
        if not is_dup(a):
            merged.append(a)
    max_a = 0
    for a in merged:
        m = re.match(r"a(\d+)$", a.get("annotation_id") or "")
        if m:
            max_a = max(max_a, int(m.group(1)))
    for a in merged:
        if not a.get("annotation_id"):
            max_a += 1
            a["annotation_id"] = f"a{max_a:03d}"
        a.setdefault("anchor_correction", "")
        a.setdefault("color", "")
        a.setdefault("comment", "")
        a.setdefault("version", "v1")
    correct_anchors(merged, doc_texts, doc_sentences)
    for a in merged:
        if a.get("anchor_correction") and \
                a.get("anchor_status") == "verified":
            checklist.append(
                f"CONFIRM {a['annotation_id']} ({a.get('doc_id')}): "
                f"anchor corrected — {a['anchor_correction']}")
    annotations["annotations"] = merged
    # keep per-doc annotation views in sync for drafting
    for sdoc in extraction_docs:
        sdoc["annotations"] = [a for a in merged
                               if a.get("doc_id") == sdoc["doc_id"]]
        merged_annotations += [
            {"doc_id": a.get("doc_id"), "quote": a.get("quote"),
             "versions": a.get("versions")}
            for a in sdoc["annotations"]
            if len(a.get("versions") or []) > 1]

    extraction = {"documents": extraction_docs,
                  "version_conflicts": version_conflicts,
                  "merged_annotations": merged_annotations,
                  "recovery_operations": recovery_operations,
                  "failures": all_failures}
    drafted = draft_content(notes, annotations, case_questions,
                            extraction, checklist,
                            inventory=inventory)
    notes.setdefault("change_log", []).append({
        "extract": {"documents": len(extraction_docs),
                    "annotations": len(merged),
                    "notes_drafted": len(drafted),
                    "failures": len(all_failures)},
        "by": "notes_build.py extract"})

    write_json(os.path.join(args.work, "notes.json"), notes)
    write_json(os.path.join(args.work, "annotations.json"),
               annotations)
    write_json(os.path.join(args.work, "case-questions.json"),
               {"questions": case_questions})
    write_json(os.path.join(args.work, "extracted.json"), extraction)

    lines = ["# Review checklist — mechanical drafts to confirm",
             "",
             f"- Documents mined: {len(extraction_docs)} · "
             f"annotations: {len(merged)} · notes drafted: "
             f"{len(drafted)} · extraction failures: "
             f"{len(all_failures)}",
             "- Drafted notes carry verbatim anchored quotes plus "
             "mechanically derived structured statements. They "
             "pass build checks as-is, but synthesis "
             "interpretations, case answers and alias "
             "consolidations MUST be verified against the "
             "material before shipping — a draft flag left in "
             "place means unverified.",
             ""]
    if all_failures:
        lines += ["## Extraction failures", ""]
        lines += [f"- {f}" for f in all_failures]
        lines.append("")
    if version_conflicts:
        lines += ["## Version conflicts", ""]
        for vc in version_conflicts:
            lines.append(f"- {vc['doc_id']} "
                         f"{' vs '.join(vc['versions'])}: "
                         f"{vc['quotes'][0][:70]!r} → "
                         f"{vc['quotes'][1][:70]!r}")
        lines.append("")
    lines += ["## Confirm / missing items", ""]
    lines += [f"- {c}" for c in checklist] or ["- (none)"]
    lines += ["", "After refining work files, rebuild:",
              "python3 /skills/weekly-skill/notes_build.py build "
              "--work /app/work --out-dir /app/output "
              "--case /input/case.json --sources /app/work/sources",
              "python3 /skills/weekly-skill/notes_build.py verify "
              "--out-dir /app/output --case /input/case.json "
              "--sources /app/work/sources", ""]
    write_text(os.path.join(args.work, "review_checklist.md"),
               "\n".join(lines))
    print(f"EXTRACT documents={len(extraction_docs)} "
          f"annotations={len(merged)} notes_drafted={len(drafted)} "
          f"failures={len(all_failures)} "
          f"checklist_items={len(checklist)}")
    return 0


def cmd_run_case(args):
    class NS:
        pass

    def ns(**kw):
        o = NS()
        o.__dict__.update(kw)
        return o

    rc = cmd_init(ns(case=args.case, out_dir=args.out_dir,
                     work=args.work))
    if rc != 0:
        return rc
    rc = cmd_inventory(ns(input_dir=args.input_dir, work=args.work))
    if rc != 0:
        return rc
    rc = cmd_extract(ns(input_dir=args.input_dir, work=args.work,
                        case=args.case))
    if rc != 0:
        return rc
    rc = cmd_build(ns(work=args.work, out_dir=args.out_dir,
                      case=args.case,
                      sources=os.path.join(args.work, "sources")))
    if rc != 0:
        return rc
    vrc = cmd_verify(ns(out_dir=args.out_dir, case=args.case,
                        sources=os.path.join(args.work, "sources")))
    print(f"RUN-CASE verify={'PASS' if vrc == 0 else 'FAIL'} "
          f"checklist={os.path.join(args.work, 'review_checklist.md')}")
    return 0



def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="mode", required=True)

    p = sub.add_parser("init")
    p.add_argument("--case", default="/input/case.json")
    p.add_argument("--out-dir", default="/app/output")
    p.add_argument("--work", default="/app/work")

    p = sub.add_parser("inventory")
    p.add_argument("--input-dir", default="/input")
    p.add_argument("--work", default="/app/work")

    p = sub.add_parser("extract")
    p.add_argument("--input-dir", default="/input")
    p.add_argument("--work", default="/app/work")
    p.add_argument("--case", default="/input/case.json")

    p = sub.add_parser("run-case")
    p.add_argument("--input-dir", default="/input")
    p.add_argument("--work", default="/app/work")
    p.add_argument("--out-dir", default="/app/output")
    p.add_argument("--case", default="/input/case.json")

    p = sub.add_parser("build")
    p.add_argument("--work", default="/app/work")
    p.add_argument("--out-dir", default="/app/output")
    p.add_argument("--case", default="/input/case.json")
    p.add_argument("--sources")

    p = sub.add_parser("verify")
    p.add_argument("--out-dir", default="/app/output")
    p.add_argument("--case", default="/input/case.json")
    p.add_argument("--sources")

    p = sub.add_parser("repair")
    p.add_argument("--work", default="/app/work")

    args = ap.parse_args()
    return {"init": cmd_init, "inventory": cmd_inventory,
            "extract": cmd_extract, "run-case": cmd_run_case,
            "build": cmd_build, "verify": cmd_verify,
            "repair": cmd_repair}[args.mode](args)


if __name__ == "__main__":
    sys.exit(main())
