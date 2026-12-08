#!/usr/bin/env python3
"""Driver for the reading-annotation-knowledge skill (v3).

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
    parts = re.split(r"(?<=[.!?。！？])\s+", (text or "").strip())
    return [p for p in parts if p]


def tokens(text):
    t = norm(text)
    toks = re.findall(r"[a-z0-9][a-z0-9\-]*|[\u4e00-\u9fff]{2,}", t)
    return [x for x in toks if x not in STOP_TOKENS and len(x) > 1]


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
        with open(path, encoding="utf-8") as f:
            return json.load(f)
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
            "annotation_skips": [], "document_skips": [],
            "change_log": []}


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


def parse_version_notes(path):
    """Extract administrative version-note entries from a text file."""
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            text = f.read()
    except OSError:
        return []
    entries = []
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
                     "size": os.path.getsize(path)}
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
    for f in files:
        full = os.path.join(args.input_dir, f["path"])
        if f["ext"] == ".json":
            target, md = parse_metadata_sidecar(full)
            if md:
                metadata[target] = md
                sidecar_paths.add(f["path"])
        if f["ext"] in (".md", ".txt") and re.search(
                r"version|changelog|版本|修订", f["path"], re.I):
            version_notes += parse_version_notes(full)
            sidecar_paths.add(f["path"])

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
        if all(p.endswith(("case.json", "task.md")) for p in paths):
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

    inventory = {"files": files, "duplicates": duplicates,
                 "version_groups": version_groups,
                 "alias_candidates": alias_candidates,
                 "version_notes": version_notes,
                 "documents": documents}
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
                    c not in documents:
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

def gain_evidence(notes, annotations, source_texts, inventory):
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
        "note": "same-input baseline: keyword-overlap linking and "
                "unverified quote copying computed on this run's "
                "own notes; gated linking and quote verification "
                "are the skill's mechanisms",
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
                   "origin": n.get("origin"),
                   "confidence": n.get("confidence"),
                   "verification_status":
                       n.get("verification_status", "verified"),
                   "anchors": n.get("anchors"),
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
                               "provenance"],
        "failures_and_recovery": ["failure", "recovery", "失败", "恢复",
                                  "跳过", "skip", "conflict", "冲突"],
        "case_questions": ["case_question", "questions", "问题",
                           "searches", "检索问题", "answers", "回答"],
        "index": ["index", "索引", "retrieval", "检索"],
        "retrieval_test": ["retrieval", "检索测试", "recall", "召回",
                           "search_test", "检索验证", "误召回"],
        "coverage": ["coverage", "覆盖", "completeness", "完整性"],
        "contradictions": ["contradiction", "矛盾", "conflicts"],
        "annotations": ["annotation", "批注", "标注"],
        "annotation_summary": ["annotation_summary", "批注汇总",
                               "批注统计", "标注汇总", "highlights",
                               "高亮"],
        "documents": ["document", "文件", "目录", "清单", "inventory"],
        "structure_outline": ["outline", "结构大纲", "章节", "目录结构",
                              "sections", "文档结构", "tables",
                              "图表清单"],
        "version_relations": ["version", "版本", "alias", "别名",
                              "版本关系", "duplicate", "重复",
                              "版本差异"],
        "concept_cards": ["concept", "概念", "概念卡", "术语",
                          "glossary", "词表"],
        "method_cards": ["method_card", "方法卡", "方法", "methods"],
        "change_records": ["change", "变更", "修改记录", "diff",
                           "change_log"],
        "summary": ["summary", "摘要", "overview", "概述"],
        "gain_evidence": ["gain", "增益", "comparison", "对照"],
        "counts": ["count", "统计", "numbers"],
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
    gain = gain_evidence(notes, annotations, source_texts, inventory)

    op_log = {"files": (inventory or {}).get("files", []),
              "duplicates": (inventory or {}).get("duplicates", []),
              "version_groups": (inventory or {}).get(
                  "version_groups", []),
              "alias_candidates": (inventory or {}).get(
                  "alias_candidates", []),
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
                  "when ", "at pH", "适用于", "条件下", "在"]
NUMERIC_RE = re.compile(r"\d+(?:\.\d+)?\s*(%|°|degrees|mg|ml|g\b|"
                        r"mm|cm|nm|µm|um|h\b|min|s\b|k\b|mpa|pa|"
                        r"mol|ppm|°c|℃|倍|个|次|小时|分钟)")


def _pdf_objects(data):
    objs = {}
    for m in re.finditer(rb"(\d+)\s+(\d+)\s+obj\b(.*?)\bendobj\b",
                         data, re.S):
        num = int(m.group(1))
        body = m.group(3)
        stream = None
        sm = re.search(rb"stream\r?\n(.*?)\r?\nendstream", body, re.S)
        dict_text = body
        if sm:
            stream = sm.group(1)
            dict_text = body[:sm.start()]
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


def _pdf_decode_stream(dict_text, raw):
    if raw is None:
        return None
    if b"FlateDecode" in dict_text:
        try:
            return zlib.decompress(raw)
        except zlib.error:
            try:
                return zlib.decompress(raw.strip())
            except zlib.error:
                return None
    if b"/Filter" in dict_text:
        return None  # unsupported filter; caller records failure
    return raw


def _pdf_refs(text):
    return [int(x) for x in re.findall(rb"(\d+)\s+\d+\s+R", text)]


def _pdf_get(dict_text, key):
    m = re.search(rb"/" + key + rb"\s*(\[[^\]]*\]|\([^)]*\)|"
                  rb"<[^>]*>|/\w+|\d+\s+\d+\s+R|-?\d+(?:\.\d+)?)",
                  dict_text)
    return m.group(1) if m else None


def _pdf_string(raw):
    if raw is None:
        return ""
    if raw.startswith(b"<"):
        hexs = re.sub(rb"\s+", b"", raw[1:-1])
        if len(hexs) % 2:
            hexs += b"0"
        try:
            b = bytes.fromhex(hexs.decode("ascii"))
        except ValueError:
            return ""
    else:
        inner = raw[1:-1]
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
        b = bytes(out)
    if b.startswith(b"\xfe\xff"):
        return b[2:].decode("utf-16-be", errors="replace")
    return b.decode("latin-1", errors="replace")


def _pdf_content_runs(stream):
    """Extract text runs (x, y, size, text) from a content stream."""
    runs = []
    x = y = 0.0
    size = 10.0
    leading = 12.0
    i = 0
    n = len(stream)
    operands = []

    def read_string(j):
        depth = 1
        k = j + 1
        while k < n and depth:
            c = stream[k:k + 1]
            if c == b"\\":
                k += 2
                continue
            if c == b"(":
                depth += 1
            elif c == b")":
                depth -= 1
            k += 1
        return stream[j:k], k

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
            s, i = read_string(i)
            operands.append(("str", _pdf_string(s)))
            continue
        if c == b"<" and stream[i + 1:i + 2] != b"<":
            j = stream.find(b">", i)
            if j < 0:
                break
            operands.append(("str", _pdf_string(stream[i:j + 1])))
            i = j + 1
            continue
        if c == b"[":
            depth = 1
            j = i + 1
            parts = []
            while j < n and depth:
                cc = stream[j:j + 1]
                if cc == b"(":
                    s, j = read_string(j)
                    parts.append(("str", _pdf_string(s)))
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
            operands.append(("name", m.group(0).decode("latin-1")))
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
            if op == "Tm" and len(nums) >= 6:
                x, y = nums[4], nums[5]
            elif op in ("Td", "TD") and len(nums) >= 2:
                x += nums[0]
                y += nums[1]
            elif op == "TL" and nums:
                leading = nums[0]
            elif op == "T*":
                y -= leading
                x = 0.0
            elif op == "Tf" and nums:
                size = nums[-1]
            elif op == "Tj" and strs:
                runs.append((x, y, size, strs[-1]))
                x += len(strs[-1]) * size * 0.5
            elif op == "TJ":
                arrs = [v for t, v in operands if t == "arr"]
                if arrs:
                    text = ""
                    for t, v in arrs[-1]:
                        if t == "str":
                            text += v
                        elif t == "num" and v < -120:
                            text += " "
                    runs.append((x, y, size, text))
                    x += len(text) * size * 0.5
            elif op in ("'", '"') and strs:
                y -= leading
                runs.append((x, y, size, strs[-1]))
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
                    runs += _pdf_content_runs(raw)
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
            quad = _pdf_get(adt, b"QuadPoints")
            rect_raw = _pdf_get(adt, b"Rect")
            nums = []
            if quad:
                nums = [float(v) for v in
                        re.findall(rb"-?\d+(?:\.\d+)?", quad)]
            if len(nums) >= 8:
                xs = nums[0::2]
                ys = nums[1::2]
                rect = [min(xs), min(ys), max(xs), max(ys)]
            elif rect_raw:
                nums = [float(v) for v in
                        re.findall(rb"-?\d+(?:\.\d+)?", rect_raw)]
                if len(nums) == 4:
                    rect = [min(nums[0], nums[2]), min(nums[1], nums[3]),
                            max(nums[0], nums[2]),
                            max(nums[1], nums[3])]
            color = ""
            craw = _pdf_get(adt, b"C")
            if craw:
                cnums = [float(v) for v in
                         re.findall(rb"-?\d+(?:\.\d+)?", craw)]
                if len(cnums) == 3:
                    color = "#%02X%02X%02X" % tuple(
                        max(0, min(255, round(c * 255)))
                        for c in cnums)
            contents_text = _pdf_string(_pdf_get(adt, b"Contents"))
            author = _pdf_string(_pdf_get(adt, b"T"))
            covered = ""
            if rect and runs:
                picked = [r for r in runs
                          if rect[0] - 2 <= (r[0] + len(r[3]) *
                                             r[2] * 0.25)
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
    current = None
    buf = []
    for elem in root.iter():
        if elem.tag == W + "commentRangeStart":
            current = elem.get(W + "id")
            buf = []
        elif elem.tag == W + "commentRangeEnd":
            if current is not None:
                covered[current] = "".join(buf).strip()
            current = None
        elif elem.tag == W + "t" and current is not None:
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
        with open(path, encoding="utf-8", errors="replace") as f:
            raw = f.read()
    except OSError as e:
        result["failures"].append(f"html unreadable: {e}")
        return result
    raw = re.sub(r"(?is)<(script|style)\b.*?</\1>", " ", raw)
    raw = re.sub(r"(?s)<!--.*?-->", " ", raw)
    heading = ""
    token_re = re.compile(
        r"(?is)<(h[1-6]|p|li|mark)\b[^>]*>(.*?)</\1>")

    def clean(s):
        s = re.sub(r"(?s)<[^>]+>", " ", s)
        return re.sub(r"\s+", " ", html_lib.unescape(s)).strip()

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
            result["annotations"].append({
                "kind": "highlight", "page": None, "color": "",
                "quote": text, "comment": "", "author": "",
                "anchor_status": "verified",
                "locator": heading or "html"})
            result["paragraphs"].append(
                {"text": text, "style": "", "page": None})
        else:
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
        with open(path, encoding="utf-8", errors="replace") as f:
            raw = f.read()
    except OSError as e:
        result["failures"].append(f"text unreadable: {e}")
        return result
    heading = ""
    for block in re.split(r"\n\s*\n", raw):
        text = block.strip()
        if not text:
            continue
        hm = re.match(r"^(#{1,6})\s+(.+)$", text)
        if hm and "\n" not in text:
            heading = hm.group(2).strip()
            result["paragraphs"].append(
                {"text": heading, "style": "heading", "page": None})
            continue
        for hm2 in re.finditer(r"==(.+?)==", text, re.S):
            result["annotations"].append({
                "kind": "highlight", "page": None, "color": "",
                "quote": re.sub(r"\s+", " ", hm2.group(1)).strip(),
                "comment": "", "author": "",
                "anchor_status": "verified",
                "locator": heading or "text"})
        result["paragraphs"].append(
            {"text": re.sub(r"\s+", " ", text.replace("==", "")),
             "style": "", "page": None})
    return result


def _annotation_from_record(rec, source_file):
    def pick(*keys):
        for k in keys:
            for rk, rv in rec.items():
                if rk.lower() == k and rv not in (None, ""):
                    return rv
        return None

    quote = pick("quote", "highlight", "selected_text", "text",
                 "content", "passage")
    comment = pick("comment", "note", "annotation", "remark") or ""
    if quote is None and not comment:
        return None
    page = pick("page", "page_number", "pageno")
    try:
        page = int(page) if page is not None else None
    except (TypeError, ValueError):
        page = None
    kind_raw = str(pick("kind", "type", "annotation_type") or
                   "highlight").lower()
    kind = {"highlight": "highlight", "underline": "underline",
            "note": "margin_note", "comment": "comment",
            "margin": "margin_note", "handwriting": "handwriting",
            "clip": "clip", "bookmark": "bookmark"}.get(
                kind_raw, "highlight")
    return {"kind": kind, "page": page,
            "color": str(pick("color", "colour") or ""),
            "quote": str(quote or "").strip(),
            "comment": str(comment).strip(),
            "author": str(pick("author", "creator") or ""),
            "doc_hint": str(pick("doc_id", "file", "document",
                                 "source") or ""),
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
            keys = {k.lower() for k in node}
            if keys & {"quote", "highlight", "selected_text"} and \
                    keys & {"page", "comment", "note", "color",
                            "kind", "type", "annotation"}:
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
        with open(path, encoding="utf-8", errors="replace",
                  newline="") as f:
            reader = csv.DictReader(f)
            if not reader.fieldnames:
                return found
            keys = {k.lower() for k in reader.fieldnames if k}
            if not (keys & {"quote", "highlight", "selected_text",
                            "text"}):
                return found
            for row in reader:
                rec = _annotation_from_record(
                    {k: v for k, v in row.items() if k},
                    os.path.basename(path))
                if rec:
                    found.append(rec)
    except OSError:
        pass
    return found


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
    if re.match(r"^\d+(\.\d+)*[\s.、]\s*\S", t) and \
            not re.search(r"[.!?。！？]\s+\S", t):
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
            if len(s) < 12:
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


AUTO_TAGS = {
    "key-claim": "numeric, polarity or conclusion claim sentence",
    "definition": "term definition anchored to its defining sentence",
    "method-step": "procedure or preparation step from the source",
    "limitation": "stated limitation, failure mode or caveat",
    "to-verify": "reader doubt or open point needing verification",
    "annotation": "note derived from a reader annotation",
    "summary": "section-level summary anchored to its lead sentence",
}

MAX_DRAFT_PER_DOC = 30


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

    primary = max(per_file, key=lambda e: (
        _version_rank(e["file"]), len(e["paragraphs"])))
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
        for i, va in enumerate(versions):
            for vb in versions[i + 1:]:
                for sa in by_version[va]:
                    for sb in by_version[vb]:
                        if numeric_tokens(sa["text"]) == \
                                numeric_tokens(sb["text"]):
                            continue
                        if token_overlap(sa["text"], sb["text"]) >= 0.8:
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
        if fp and fp in by_fp:
            rec = by_fp[fp]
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
            by_fp[fp] = rec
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


def correct_anchors(annotations, doc_texts, doc_sentences):
    """Verify annotation quotes; fuzzy re-anchor drifted quotes."""
    corrections = []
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
        if text_norm and norm(quote) in text_norm:
            a["anchor_status"] = "verified"
            continue
        best, best_score = None, 0.0
        for s in doc_sentences.get(did, []):
            score = token_overlap(quote, s["text"])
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


def draft_content(notes, annotations, case_questions, extraction,
                  checklist):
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

    def add_note(note, force=False):
        fp = {(a.get("doc_id"), norm(a.get("quote")))
              for a in note["anchors"]}
        if not force and fp & existing_fp:
            return None
        note["note_id"] = next_id()
        note["drafted_by"] = "extract"
        note.setdefault("status", "active")
        note_list.append(note)
        drafted.append(note)
        existing_fp.update(fp)
        return note

    ann_by_id = {a.get("annotation_id"): a
                 for a in annotations.get("annotations", [])}
    covered_ann = {a.get("annotation_id") for n in note_list
                   for a in n.get("anchors") or []
                   if a.get("annotation_id")}
    ann_skips = {s.get("annotation_id")
                 for s in notes.get("annotation_skips", [])}

    for sdoc in extraction["documents"]:
        did = sdoc["doc_id"]
        sents = sdoc["sentences"]
        concepts = extract_concepts(sents)
        concept_terms = [c["term"] for c in concepts.values()]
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
            body = comment if (comment and doubt) else \
                f'"{_trim_quote(quote)}"'
            note = add_note({
                "type": ntype,
                "title": _title_of(comment or quote),
                "body": body,
                "origin": "quotation" if not doubt else "paraphrase",
                "confidence": "high",
                "verification_status": (
                    "verified" if a.get("anchor_status") == "verified"
                    else "unverified"),
                "anchors": [{"doc_id": did, "page": a.get("page"),
                             "locator": a.get("locator"),
                             "quote": _trim_quote(quote),
                             "annotation_id": aid}],
                "topics": [a.get("locator") or did],
                "entities": entities_of(quote, concept_terms),
                "tags": ["annotation"] + (["to-verify"] if doubt
                                          else ["key-claim"]),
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
            related = sorted({
                t for t in concept_terms
                if t != c["term"] and
                t.lower() in s["text"].lower()})
            applications = [
                _trim_quote(x["text"], 160) for x in sents
                if c["term"].lower() in x["text"].lower()
                and any(u in x["text"].lower() for u in USE_CUES)]
            note = add_note({
                "type": "summary", "title": f"Concept: {c['term']}",
                "body": f'"{_trim_quote(s["text"])}"',
                "origin": "quotation", "confidence": "high",
                "verification_status": "verified",
                "anchors": [{"doc_id": did, "page": s.get("page"),
                             "locator": s["locator"],
                             "section": s["section"],
                             "quote": _trim_quote(s["text"])}],
                "topics": [s["section"]],
                "entities": [c["term"]],
                "tags": ["definition"], "links": [],
                "card_kind": "concept",
                "card": {"kind": "concept", "term": c["term"],
                         "definition": _trim_quote(s["text"], 300),
                         "source_anchor": {
                             "doc_id": did,
                             "quote": _trim_quote(s["text"])},
                         "related_concepts": related,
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
            applicability = next(
                (_trim_quote(x["text"], 200) for x in section_sents
                 if "condition" in sentence_cues(x["text"])),
                "not stated in the anchored passage")
            limitations = next(
                (_trim_quote(x["text"], 200) for x in section_sents
                 if "limitation" in sentence_cues(x["text"])),
                "not stated in the anchored passage")
            note = add_note({
                "type": "method",
                "title": _title_of(first["text"]),
                "body": f'"{_trim_quote(first["text"])}"',
                "origin": "quotation", "confidence": "high",
                "verification_status": "verified",
                "anchors": [{"doc_id": did, "page": first.get("page"),
                             "locator": first["locator"],
                             "section": first["section"],
                             "quote": _trim_quote(first["text"])}],
                "topics": [first["section"]],
                "entities": entities_of(first["text"], concept_terms),
                "tags": ["method-step"], "links": [],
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

        # 4) claim / limitation / question sentences
        scored = []
        for s in sents:
            cues = sentence_cues(s["text"])
            score = (3 if "numeric" in cues else 0) + \
                (2 if "polarity" in cues else 0) + \
                (2 if "conclusion" in cues else 0) + \
                (1 if "limitation" in cues else 0) + \
                (2 if "question" in cues else 0)
            if score >= 2:
                scored.append((-score, s["paragraph"], s["sentence"],
                               s, cues))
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
            note = add_note({
                "type": ntype, "title": _title_of(s["text"]),
                "body": f'"{_trim_quote(s["text"])}"',
                "origin": "quotation", "confidence": "high",
                "verification_status": "verified",
                "anchors": [{"doc_id": did, "page": s.get("page"),
                             "locator": s["locator"],
                             "section": s["section"],
                             "quote": _trim_quote(s["text"])}],
                "topics": [s["section"]],
                "entities": entities_of(s["text"], concept_terms),
                "tags": [tag], "links": []})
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
            if low in REFERENCE_LEADS:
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
            note = add_note({
                "type": "summary",
                "title": f"{title}: lead statement",
                "body": f'"{_trim_quote(first["text"])}"',
                "origin": "quotation", "confidence": "high",
                "verification_status": "verified",
                "anchors": [{"doc_id": did, "page": first.get("page"),
                             "locator": first["locator"],
                             "section": title,
                             "quote": _trim_quote(first["text"])}],
                "topics": [title],
                "entities": entities_of(first["text"],
                                        concept_terms),
                "tags": ["summary"], "links": []})
            if note:
                doc_drafted += 1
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

    for i, a in enumerate(drafted):
        for b in drafted[i + 1:]:
            shared = (set(a.get("entities") or []) &
                      set(b.get("entities") or [])) | \
                     (set(a.get("topics") or []) &
                      set(b.get("topics") or []))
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
            if (pa and nb) or (na and pb):
                add_link(a, b["note_id"], "contradicts",
                         f"opposite polarity on "
                         f"{sorted(shared)[0]}: anchored quotes "
                         f"disagree in direction")
            elif (pa and pb) or (na and nb):
                add_link(a, b["note_id"], "supports",
                         f"same-direction anchored claims on "
                         f"{sorted(shared)[0]}")
            if qa and qb and token_overlap(qa, qb) >= 0.75 and \
                    a["anchors"][0].get("doc_id") != \
                    b["anchors"][0].get("doc_id"):
                add_link(a, b["note_id"], "same_claim_as",
                         f"anchor quotes overlap "
                         f"{token_overlap(qa, qb):.2f} across "
                         f"documents")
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
        note = add_note({
            "type": "synthesis",
            "title": f"Cross-document position on {entity}",
            "body": f"Both {d1} and {d2} report on {entity}: "
                    f'"{_trim_quote(q1, 140)}" ({d1}); '
                    f'"{_trim_quote(q2, 140)}" ({d2}).',
            "origin": "paraphrase", "confidence": "medium",
            "verification_status": "verified",
            "anchors": [picked[0]["anchors"][0],
                        picked[1]["anchors"][0]],
            "topics": [entity], "entities": [entity],
            "tags": ["key-claim"], "links": []}, force=True)
        if note:
            checklist.append(
                f"CONFIRM {note['note_id']}: synthesis draft "
                f"composes two anchored quotes on {entity!r}; "
                f"rewrite the interpretation in your own words")

    # 8) case-question answer drafts from executed searches
    for cq in case_questions:
        if cq.get("status") in ("answered", "partial",
                                "unanswerable") and \
                not cq.get("draft"):
            continue
        _qt, hits, _fps = run_search(notes, cq.get("text") or "")
        if hits and hits[0]["score"] >= 0.5:
            top = hits[:3]
            parts = []
            citations = []
            for h in top:
                citations.append(h["note_id"])
                for anc in h["anchors"][:1]:
                    parts.append(f'"{anc["quote"]}" '
                                 f'[{h["note_id"]}, '
                                 f'{anc["doc_id"]} '
                                 f'{anc["locator"]}]')
            cq["status"] = "answered"
            cq["answer"] = ("From the consolidated notes: " +
                            "; ".join(parts))
            cq["citations"] = citations
            cq["reason"] = ""
            cq["draft"] = True
            checklist.append(
                f"CONFIRM {cq.get('qid')}: answer drafted from "
                f"{len(top)} search hits — verify it answers the "
                f"question, then remove the draft flag")
        elif hits and hits[0]["score"] >= 0.34:
            cq["status"] = "partial"
            cq["answer"] = ("Partially supported by the notes: " +
                            "; ".join(
                                f'"{h["anchors"][0]["quote"]}" '
                                f'[{h["note_id"]}]'
                                for h in hits[:2] if h["anchors"]))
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

    return drafted


def declare_aliases(notes, inventory, checklist):
    """Mechanically declare aliases from equal metadata titles and
    administrative version-note alias lines; agent confirms."""
    documents = {d.get("doc_id"): d for d in notes.get("documents", [])}
    title_groups = defaultdict(list)
    for d in documents.values():
        title_groups[norm_key(d.get("title"))].append(d.get("doc_id"))
    for tkey, ids in sorted(title_groups.items()):
        if len(ids) > 1 and tkey:
            for did in ids:
                others = sorted(x for x in ids if x != did)
                cur = documents[did].setdefault("aliases", [])
                for o in others:
                    if o not in cur:
                        cur.append(o)
            notes.setdefault("change_log", []).append({
                "alias_declaration": sorted(ids),
                "basis": "equal normalized metadata titles",
                "by": "notes_build.py extract"})
            checklist.append(
                f"CONFIRM aliases {sorted(ids)}: declared from "
                f"equal metadata titles — confirm they are the "
                f"same work or merge the documents")
    for vn in (inventory or {}).get("version_notes", []):
        m = re.search(r"alias[:：]\s*(?:the file\s*)?([\w.\-]+)"
                      r"\s+is the same\s+([\w.\-]+)",
                      vn.get("note", ""), re.I)
        if m:
            alias_stem = stem_key(m.group(1))
            target = stem_key(m.group(2))
            if target in documents:
                cur = documents[target].setdefault("aliases", [])
                if alias_stem not in cur:
                    cur.append(alias_stem)
                    notes.setdefault("change_log", []).append({
                        "alias_declaration": [target, alias_stem],
                        "basis": "administrative version note",
                        "by": "notes_build.py extract"})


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
    for doc in inventory.get("documents", []):
        sdoc = extract_document(doc, args.input_dir)
        extraction_docs.append(sdoc)
        all_failures += sdoc["failures"]
        version_conflicts += sdoc["version_conflicts"]
        doc_texts[doc["doc_id"]] = norm(sdoc["text"])
        doc_sentences[doc["doc_id"]] = sdoc["sentences"]
        if sdoc["text_layer"] and sdoc["text"].strip():
            src_dir = os.path.join(args.work, "sources")
            os.makedirs(src_dir, exist_ok=True)
            write_text(os.path.join(src_dir,
                                    f"{doc['doc_id']}.txt"),
                       sdoc["text"])
    # annotation exports living beside the documents
    doc_ids = {d["doc_id"] for d in inventory.get("documents", [])}
    for f in inventory.get("files", []):
        path = os.path.join(args.input_dir, f["path"])
        found = []
        if f["ext"] == ".json":
            found = json_annotations(path)
        elif f["ext"] == ".csv":
            found = csv_annotations(path)
        for rec in found:
            hint = stem_key(rec.get("doc_hint") or "")
            target = hint if hint in doc_ids else None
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
    # merge annotations: extracted + existing agent records
    def ann_fp(a):
        q = norm(a.get("quote"))
        if not q:
            q = (f"empty:{a.get('page')}:{a.get('rect')}:"
                 f"{norm(a.get('comment'))}")
        return (a.get("doc_id"), q, a.get("kind"))

    merged = []
    seen_fp = set()
    for sdoc in extraction_docs:
        for a in sdoc["annotations"]:
            fp = ann_fp(a)
            if fp in seen_fp:
                continue
            seen_fp.add(fp)
            merged.append(a)
    for a in annotations.get("annotations", []):
        fp = ann_fp(a)
        if fp in seen_fp:
            continue
        seen_fp.add(fp)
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
                  "failures": all_failures}
    declare_aliases(notes, inventory, checklist)
    drafted = draft_content(notes, annotations, case_questions,
                            extraction, checklist)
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
             "- Drafted notes carry verbatim anchored quotes and "
             "pass build checks as-is; refining wording is "
             "optional but recommended for synthesis and "
             "case answers.",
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
