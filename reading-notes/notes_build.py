#!/usr/bin/env python3
"""Driver for the reading-annotation-knowledge skill (v2).

Modes:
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
  build      --work /app/work --out-dir /app/output [--case PATH]
             [--sources DIR]
             Validate notes/annotations (anchors, cards, tags,
             question grades, coverage reconciliation, alias
             reconciliation, synthesis sourcing), build the
             retrieval index, execute probe + case-question
             searches, compute same-input gain evidence against
             a naive baseline, fill result.json output_contract
             fields from the computed artifacts, and render
             notes.md / digest.md / operation-log.json.
             Any failure still writes the full artifact set with
             status partial and named limits; exit 2 only when
             the output directory is unwritable.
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
import hashlib
import json
import os
import re
import sys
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
             "operation-log.json", "case-questions.json"]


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
                       notes_md, digest_md, op_log, case_questions):
    write_json(os.path.join(out_dir, "result.json"), result)
    write_json(os.path.join(out_dir, "annotations.json"), annotations)
    write_json(os.path.join(out_dir, "notes.json"), notes)
    write_json(os.path.join(out_dir, "index.json"), index)
    write_text(os.path.join(out_dir, "notes.md"), notes_md)
    write_text(os.path.join(out_dir, "digest.md"), digest_md)
    write_json(os.path.join(out_dir, "operation-log.json"), op_log)
    write_json(os.path.join(out_dir, "case-questions.json"),
               {"questions": case_questions})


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

def run_checks(notes, annotations, source_texts, case_questions):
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
                        anchor_fingerprints[fp] != nid:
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


def run_search(notes, query):
    qtoks = tokens(query)
    note_list = notes.get("notes", [])
    texts = {n.get("note_id"): note_search_text(n) for n in note_list}

    def token_hit(tok, text):
        if tok.isascii():
            return re.search(r"\b" + re.escape(tok) + r"\b",
                             text) is not None
        return tok in text

    df = {t: sum(1 for txt in texts.values() if token_hit(t, txt))
          for t in qtoks}
    generic = {t for t in qtoks
               if df[t] > max(2, len(note_list) // 2)}
    hits, false_positives = [], []
    for n in note_list:
        text = texts[n.get("note_id")]
        matched = [t for t in qtoks if token_hit(t, text)]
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
    return {
        "naive_keyword_link_pairs": naive_pairs,
        "basis_gated_links": sum(len(n.get("links") or [])
                                 for n in note_list),
        "over_connection_avoided": max(naive_pairs - gated, 0),
        "anchor_quotes_checked": total_quotes,
        "quotes_failing_verification": unverified,
        "duplicate_files_merged": merged,
        "note": "same-input baseline: keyword-overlap linking and "
                "unverified quote copying computed on this run's "
                "own notes; gated linking and quote verification "
                "are the skill's mechanisms",
    }


# ---------------------------------------------------------------- contract fill

def contract_pool(case_id, notes, annotations, index, searches,
                  coverage, gain, errors, warnings, op_log,
                  case_questions, candidates):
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
        "annotations": (annotations or {}).get("annotations", []),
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
        "coverage": ["coverage", "覆盖", "completeness", "完整性"],
        "contradictions": ["contradiction", "矛盾", "conflicts"],
        "annotations": ["annotation", "批注", "标注"],
        "documents": ["document", "文件", "目录", "清单", "inventory"],
        "summary": ["summary", "摘要", "overview", "概述"],
        "gain_evidence": ["gain", "增益", "comparison", "对照"],
        "counts": ["count", "统计", "numbers"],
    }
    return pool, aliases


def fill_contract(fields, pool, aliases):
    filled, unfilled = {}, []
    for f in fields:
        if f in pool:
            filled[f] = pool[f]
            continue
        fk = norm_key(f)
        hit = None
        for key, words in aliases.items():
            if any(norm_key(w) and norm_key(w) in fk for w in words):
                hit = key
                break
        if hit is None:
            for key in pool:
                if norm_key(key) and (norm_key(key) in fk or
                                      fk in norm_key(key)):
                    hit = key
                    break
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
    source_texts = load_sources(args.sources, notes.get("documents", []))

    errors, warnings, candidates, coverage = run_checks(
        notes, annotations, source_texts, case_questions)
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
        errors, warnings, op_log, case_questions, candidates)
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
                       notes_md, digest_md, op_log, case_questions)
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

    source_texts = load_sources(args.sources,
                                notes.get("documents", []))
    errors, warnings, candidates, coverage = run_checks(
        notes, annotations, source_texts,
        cq_data.get("questions", []))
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


# ---------------------------------------------------------------- main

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
            "build": cmd_build, "verify": cmd_verify,
            "repair": cmd_repair}[args.mode](args)


if __name__ == "__main__":
    sys.exit(main())
