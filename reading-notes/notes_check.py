#!/usr/bin/env python3
"""Validate a reading-notes file and build a review digest.

Checks (all mechanical; semantic judgement stays with the agent):
  - schema: required fields per note, note type / origin / status
    from the closed sets in SKILL.md
  - anchors: every note has >=1 anchor with doc_id + locator/page
    + non-empty quote; doc_id must exist in documents[];
    annotation_id, when present, must exist in annotations when
    an annotations file is supplied via --annotations
  - quote verification (with --sources DIR): each anchor quote
    must occur in <DIR>/<doc_id>.txt under whitespace/case
    normalization; line-break hyphenation in the source is
    rejoined before matching
  - atomicity heuristics: body length and multi-claim markers
    (multiple sentence-final claims joined by conjunctions)
  - link integrity: target exists (note or document), relation
    in the closed set, basis non-empty
  - duplicate anchors: two notes anchored to the same normalized
    quote in the same document
  - questions: status valid, note_refs resolve
  - contradiction candidates: note pairs sharing a topic or
    entity whose bodies carry opposing polarity markers
    (increase/decrease, raise/lower, supports/refutes,
    提高/降低, 增加/减少, 支持/反对, 有效/无效, 促进/抑制 …)

Outputs a JSON report and, with --digest, a Markdown digest
(counts, open questions, contradiction candidates, retrieval
index summary). Deterministic: same input -> same output.

Exit codes: 0 = no errors (warnings allowed), 1 = errors found,
2 = input unreadable.
"""
import argparse
import json
import re
import sys
from collections import Counter, defaultdict

NOTE_TYPES = {"summary", "claim", "method", "question",
              "critique", "connection", "synthesis"}
ORIGINS = {"quotation", "paraphrase", "inference"}
STATUSES = {"active", "superseded", "open", "answered"}
RELATIONS = {"supports", "contradicts", "extends", "uses_method",
             "same_claim_as", "answers", "derived_from", "about"}

POSITIVE = ["increase", "increases", "increased", "raise", "raises",
            "higher", "improve", "improves", "supports", "supported",
            "effective", "promotes", "enhances",
            "提高", "增加", "上升", "支持", "有效", "促进", "增强", "改善"]
NEGATIVE = ["decrease", "decreases", "decreased", "lower", "lowers",
            "reduce", "reduces", "refutes", "refuted", "ineffective",
            "inhibits", "worsens", "no effect",
            "降低", "减少", "下降", "反对", "无效", "抑制", "恶化", "无显著"]

MAX_BODY_CHARS = 600          # atomicity: longer bodies are flagged
MULTI_CLAIM_SENTENCES = 4     # >= this many sentences -> flag


def norm(text):
    """Normalize for matching: lowercase, collapse whitespace,
    rejoin hyphenated line breaks, drop soft punctuation spaces."""
    t = text.lower()
    t = re.sub(r"-\s*\n\s*", "", t)
    t = re.sub(r"\s+", " ", t)
    return t.strip()


def sentences(text):
    parts = re.split(r"(?<=[.!?。！？])\s+", text.strip())
    return [p for p in parts if p]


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


def load_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("notes", help="notes.json in the SKILL.md schema")
    ap.add_argument("--sources", help="dir with <doc_id>.txt source texts")
    ap.add_argument("--annotations", help="annotations.json (optional)")
    ap.add_argument("--out", help="write JSON report here")
    ap.add_argument("--digest", help="write Markdown digest here")
    args = ap.parse_args()

    try:
        data = load_json(args.notes)
    except (OSError, json.JSONDecodeError) as e:
        print(f"input unreadable: {e}", file=sys.stderr)
        return 2
    if not isinstance(data, dict) or "notes" not in data:
        print("input unreadable: expected object with 'notes'", file=sys.stderr)
        return 2

    documents = {d.get("doc_id"): d for d in data.get("documents", [])}
    notes = data.get("notes", [])
    questions = data.get("questions", [])
    note_ids = {n.get("note_id") for n in notes}

    annotation_ids = None
    if args.annotations:
        try:
            ann = load_json(args.annotations)
            annotation_ids = {a.get("annotation_id")
                              for a in ann.get("annotations", [])}
        except (OSError, json.JSONDecodeError) as e:
            print(f"annotations unreadable: {e}", file=sys.stderr)
            return 2

    source_texts = {}
    if args.sources:
        import os
        for doc_id in documents:
            p = os.path.join(args.sources, f"{doc_id}.txt")
            if os.path.exists(p):
                with open(p, encoding="utf-8") as f:
                    source_texts[doc_id] = norm(f.read())

    errors, warnings = [], []

    def err(code, note_id, msg):
        errors.append({"code": code, "note_id": note_id, "message": msg})

    def warn(code, note_id, msg):
        warnings.append({"code": code, "note_id": note_id, "message": msg})

    seen_ids = set()
    anchor_fingerprints = {}
    for n in notes:
        nid = n.get("note_id")
        if not nid:
            err("missing_note_id", None, "note without note_id")
            continue
        if nid in seen_ids:
            err("duplicate_note_id", nid, "note_id used twice")
        seen_ids.add(nid)

        for field in ("type", "title", "body", "origin", "anchors"):
            if field not in n or n[field] in (None, "", []):
                err("missing_field", nid, f"required field '{field}' missing/empty")
        if n.get("type") not in NOTE_TYPES:
            err("bad_type", nid, f"type {n.get('type')!r} not in closed set")
        if n.get("origin") not in ORIGINS:
            err("bad_origin", nid, f"origin {n.get('origin')!r} not in closed set")
        if n.get("status", "active") not in STATUSES:
            err("bad_status", nid, f"status {n.get('status')!r} not in closed set")
        if n.get("origin") == "quotation" and n.get("body") and \
                not re.search(r"[\"“「『]", n["body"]):
            warn("quotation_unmarked", nid,
                 "origin=quotation but body carries no quotation marks")

        anchors = n.get("anchors") or []
        if not anchors:
            err("unanchored", nid, "note has no anchor")
        for a in anchors:
            doc_id = a.get("doc_id")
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
                if fp in anchor_fingerprints and anchor_fingerprints[fp] != nid:
                    warn("duplicate_anchor", nid,
                         f"same quote+document as {anchor_fingerprints[fp]}")
                anchor_fingerprints[fp] = nid
                if doc_id in source_texts and norm(quote) not in source_texts[doc_id]:
                    err("quote_not_found", nid,
                        f"quote not found in source text of {doc_id}: "
                        f"{quote[:60]!r}")
            aid = a.get("annotation_id")
            if aid and annotation_ids is not None and aid not in annotation_ids:
                err("anchor_unknown_annotation", nid,
                    f"annotation_id {aid!r} not in annotations file")

        body = n.get("body") or ""
        if len(body) > MAX_BODY_CHARS:
            warn("atomicity_length", nid,
                 f"body is {len(body)} chars (> {MAX_BODY_CHARS}); "
                 "consider splitting into atomic notes")
        sents = sentences(body)
        if len(sents) >= MULTI_CLAIM_SENTENCES:
            warn("atomicity_multi_claim", nid,
                 f"body has {len(sents)} sentences; check for multiple ideas")

        for link in n.get("links") or []:
            to = link.get("to")
            if to not in note_ids and to not in documents:
                err("dangling_link", nid, f"link target {to!r} does not exist")
            if link.get("relation") not in RELATIONS:
                err("bad_relation", nid,
                    f"relation {link.get('relation')!r} not in closed set")
            if not (link.get("basis") or "").strip():
                err("link_no_basis", nid,
                    f"link to {to!r} has no basis")

    for q in questions:
        qid = q.get("qid")
        if q.get("status") not in ("open", "answered"):
            err("bad_question_status", qid,
                f"question status {q.get('status')!r} not open/answered")
        for ref in q.get("note_refs") or []:
            if ref not in note_ids:
                err("question_bad_ref", qid,
                     f"question references unknown note {ref!r}")

    # Contradiction candidates: shared topic/entity + opposing polarity
    candidates = []
    for i, a in enumerate(notes):
        for b in notes[i + 1:]:
            shared = (set(a.get("topics") or []) & set(b.get("topics") or [])) | \
                     (set(a.get("entities") or []) & set(b.get("entities") or []))
            if not shared:
                continue
            pa, na = polarity((a.get("title") or "") + " " + (a.get("body") or ""))
            pb, nb = polarity((b.get("title") or "") + " " + (b.get("body") or ""))
            opposing = (pa and nb) or (na and pb)
            if not opposing:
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
                "polarity": {a.get("note_id"): {"pos": pa, "neg": na},
                             b.get("note_id"): {"pos": pb, "neg": nb}},
                "already_linked_contradicts": linked,
            })
            if not linked:
                warn("contradiction_candidate", a.get("note_id"),
                     f"possible contradiction with {b.get('note_id')} "
                     f"(shared: {', '.join(sorted(shared))}); "
                     "adjudicate and link if real")

    # Retrieval index summary
    index = {"by_topic": defaultdict(list), "by_entity": defaultdict(list),
             "by_document": defaultdict(list), "by_type": defaultdict(list)}
    for n in notes:
        nid = n.get("note_id")
        for t in n.get("topics") or []:
            index["by_topic"][t].append(nid)
        for e in n.get("entities") or []:
            index["by_entity"][e].append(nid)
        for a in n.get("anchors") or []:
            if nid not in index["by_document"][a.get("doc_id")]:
                index["by_document"][a.get("doc_id")].append(nid)
        index["by_type"][n.get("type")].append(nid)
    index = {k: dict(sorted(v.items())) for k, v in index.items()}

    counts = {
        "documents": len(documents),
        "notes": len(notes),
        "by_type": dict(sorted(Counter(n.get("type") for n in notes).items())),
        "by_origin": dict(sorted(Counter(n.get("origin") for n in notes).items())),
        "questions_open": sum(1 for q in questions if q.get("status") == "open"),
        "questions_total": len(questions),
        "links": sum(len(n.get("links") or []) for n in notes),
        "contradiction_candidates": len(candidates),
        "errors": len(errors),
        "warnings": len(warnings),
        "quote_checks": ("performed" if source_texts else "skipped (no --sources)"),
    }
    report = {"counts": counts, "errors": errors, "warnings": warnings,
              "contradiction_candidates": candidates, "index": index}
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if args.out:
        with open(args.out, "w", encoding="utf-8") as f:
            json.dump(report, f, ensure_ascii=False, indent=2)

    if args.digest:
        lines = ["# Notes digest", ""]
        lines.append(f"- Documents: {counts['documents']} · "
                     f"Notes: {counts['notes']} · Links: {counts['links']}")
        lines.append("- By type: " + ", ".join(
            f"{k} {v}" for k, v in counts["by_type"].items()))
        lines.append(f"- Quote checks: {counts['quote_checks']}")
        lines.append(f"- Validation: {counts['errors']} errors, "
                     f"{counts['warnings']} warnings")
        lines += ["", "## Open questions", ""]
        open_qs = [q for q in questions if q.get("status") == "open"]
        lines += [f"- {q.get('qid')}: {q.get('text')}" for q in open_qs] or ["- (none)"]
        lines += ["", "## Contradiction candidates", ""]
        if candidates:
            for c in candidates:
                state = "linked" if c["already_linked_contradicts"] else "UNLINKED"
                lines.append(f"- {c['pair'][0]} × {c['pair'][1]} "
                             f"(shared: {', '.join(c['shared'])}) — {state}")
        else:
            lines.append("- (none)")
        lines += ["", "## Index", ""]
        for facet in ("by_topic", "by_entity", "by_document"):
            lines.append(f"### {facet}")
            for k, v in index[facet].items():
                lines.append(f"- {k}: {', '.join(v)}")
            lines.append("")
        if errors:
            lines += ["## Errors", ""]
            lines += [f"- [{e['code']}] {e['note_id']}: {e['message']}"
                      for e in errors]
        with open(args.digest, "w", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")

    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
