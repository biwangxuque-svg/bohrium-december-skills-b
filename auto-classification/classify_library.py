#!/usr/bin/env python3
"""Rule-based literature/material classification with reversible organization.

Mechanical pass for the literature-auto-classification skill. Reads an item
inventory JSON and a taxonomy JSON, and produces:
  - classification.json : per-item labels, evidence, confidence, tags,
                          metadata completeness, proposed name/target path
  - manifest.json       : reversible move/rename plan (dry-run; this script
                          never moves or deletes files)
  - audit_report.md     : counts, uncertain queue, dedup clusters, naming
                          issues, gold disagreements, reconciliation

Deterministic: same inputs -> byte-identical outputs. Standard library only.

Exit codes: 0 = all items decided; 1 = completed, uncertain queue non-empty
(review needed); 2 = invalid input.
"""
import argparse
import json
import re
import sys
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path

FIELD_WEIGHTS = {"title": 3, "keywords": 3, "abstract": 2, "venue": 1, "filename": 1}
DOI_RE = re.compile(r"^10\.\d{4,9}/\S+$")
ILLEGAL = re.compile(r'[\\/:*?"<>|\x00-\x1f]')


def norm_text(s):
    if not s:
        return ""
    s = unicodedata.normalize("NFKC", str(s)).casefold()
    s = re.sub(r"[^\w\u4e00-\u9fff]+", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def term_in(term, normed_field):
    t = norm_text(term)
    if not t:
        return False
    # CJK terms: substring match; latin terms: word-boundary phrase match,
    # tolerating a trailing plural "s" on the final word.
    if re.search(r"[\u4e00-\u9fff]", t):
        return t in normed_field.replace(" ", "")
    plural = "s?" if not t.endswith("s") else ""
    return re.search(r"(?<![\w])" + re.escape(t) + plural + r"(?![\w])", normed_field) is not None


def norm_doi(doi):
    if not doi:
        return None
    d = str(doi).strip().casefold()
    for p in ("https://doi.org/", "http://doi.org/", "doi.org/", "doi:"):
        if d.startswith(p):
            d = d[len(p):]
    return d.strip() or None


def surname(author):
    if not author:
        return ""
    a = str(author).strip()
    if "," in a:
        return norm_text(a.split(",")[0])
    parts = norm_text(a).split()
    return parts[0] if parts else ""


def title_tokens(title):
    return set(norm_text(title).split())


def jaccard(a, b):
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def slug_words(text, max_words=8):
    if not text:
        return ""
    t = unicodedata.normalize("NFKC", str(text))
    t = re.sub(r"[^\w\u4e00-\u9fff]+", " ", t)
    t = re.sub(r"\s+", "-", t.strip())
    parts = [p for p in t.split("-") if p]
    return "-".join(parts[:max_words])


def load_json(path, what):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except FileNotFoundError:
        print(f"error: {what} file not found: {path}", file=sys.stderr)
        sys.exit(2)
    except json.JSONDecodeError as e:
        print(f"error: {what} is not valid JSON: {e}", file=sys.stderr)
        sys.exit(2)


def validate(items, taxonomy):
    if not isinstance(items, list) or not items:
        print("error: items must be a non-empty JSON list", file=sys.stderr)
        sys.exit(2)
    ids = [it.get("id") for it in items]
    if any(i is None for i in ids):
        print("error: every item needs an 'id'", file=sys.stderr)
        sys.exit(2)
    dup = [i for i, c in Counter(ids).items() if c > 1]
    if dup:
        print(f"error: duplicate item ids: {dup}", file=sys.stderr)
        sys.exit(2)
    cats = taxonomy.get("categories") if isinstance(taxonomy, dict) else None
    if not cats:
        print("error: taxonomy needs a non-empty 'categories' list", file=sys.stderr)
        sys.exit(2)
    for c in cats:
        if not c.get("id") or not c.get("path"):
            print("error: every category needs 'id' and 'path'", file=sys.stderr)
            sys.exit(2)


def field_texts(item):
    return {
        "title": norm_text(item.get("title")),
        "keywords": norm_text(" ".join(item.get("keywords") or [])),
        "abstract": norm_text(item.get("abstract")),
        "venue": norm_text(item.get("venue")),
        "filename": norm_text(Path(item.get("filename") or "").stem),
    }


def score_category(cat, fields):
    evidence = {}
    score = 0
    vetoed_by = []
    for term in cat.get("exclusion") or []:
        for f in ("title", "keywords", "abstract"):
            if term_in(term, fields[f]):
                vetoed_by.append({"term": term, "field": f})
    for term in cat.get("inclusion") or []:
        for f, w in FIELD_WEIGHTS.items():
            if term_in(term, fields[f]):
                evidence.setdefault(f, []).append(term)
                score += w
    return score, evidence, vetoed_by


def classify(item, taxonomy):
    cfg = taxonomy.get("confidence") or {}
    assign_min = cfg.get("assign_min", 4)
    high_min = cfg.get("high_min", 7)
    high_margin = cfg.get("high_margin", 3)
    fields = field_texts(item)
    scored = []
    for cat in taxonomy["categories"]:
        score, evidence, vetoed = score_category(cat, fields)
        scored.append({
            "category_id": cat["id"],
            "path": cat["path"],
            "score": score,
            "evidence": evidence,
            "evidence_fields": sorted(evidence.keys()),
            "vetoed_by": vetoed,
        })
    scored.sort(key=lambda s: (-s["score"], s["category_id"]))
    passed = [s for s in scored if s["score"] >= assign_min and not s["vetoed_by"]]
    mode = taxonomy.get("mode", "multi_label")
    reasons = []
    labels = []
    primary = None
    confidence = "low"
    status = "uncertain"
    if not passed:
        top = scored[0] if scored else None
        if top and top["score"] > 0 and set(top["evidence_fields"]) <= {"title", "filename"}:
            reasons.append("title_only_evidence")
        if any(s["vetoed_by"] and s["score"] >= assign_min for s in scored):
            reasons.append("all_passing_categories_vetoed_by_exclusion")
        elif max((s["score"] for s in scored), default=0) == 0:
            reasons.append("no_category_evidence")
        else:
            reasons.append("below_assign_threshold")
    else:
        primary = passed[0]
        margin = primary["score"] - (passed[1]["score"] if len(passed) > 1 else 0)
        ev_fields = set(primary["evidence_fields"])
        title_only = ev_fields <= {"title", "filename"}
        if title_only:
            reasons.append("title_only_evidence")
        if mode == "single_label" and len(passed) > 1 and margin < 1:
            reasons.append("ambiguous_tie_single_label")
            primary = None
        else:
            labels = [s["category_id"] for s in passed] if mode == "multi_label" else [primary["category_id"]]
            status = "decided"
            if primary["score"] >= high_min and margin >= high_margin and len(ev_fields) >= 2 and not title_only:
                confidence = "high"
            elif not title_only:
                confidence = "medium"
            else:
                confidence = "low"
                status = "uncertain"
                reasons.append("low_confidence_title_only")
                labels = []
                primary = None
    if status == "uncertain" and passed and not reasons:
        reasons.append("low_confidence")
    return {
        "status": status,
        "primary_category": primary["category_id"] if primary else None,
        "labels": labels,
        "confidence": confidence if status == "decided" else "low",
        "uncertain_reasons": reasons,
        "candidates": [s["category_id"] for s in passed],
        "scores": scored,
    }


def canonical_tag(tag, synonyms):
    t = norm_text(tag)
    return synonyms.get(t, t)


def build_tags(item, cls, taxonomy):
    synonyms = {norm_text(k): norm_text(v) for k, v in (taxonomy.get("synonyms") or {}).items()}
    max_tags = (taxonomy.get("tags") or {}).get("max_tags", 8)
    tags = []
    seen = set()

    def add(raw, source):
        c = canonical_tag(raw, synonyms)
        if c and c not in seen:
            seen.add(c)
            tags.append({"tag": c, "source": source, "raw": raw})

    for kw in item.get("keywords") or []:
        add(kw, "keywords")
    for s in cls["scores"]:
        if s["category_id"] in cls["labels"]:
            for f, terms in s["evidence"].items():
                for t in terms:
                    add(t, f"evidence:{f}")
    if item.get("doc_type"):
        add(item["doc_type"], "doc_type")
    return tags[:max_tags], len(tags) > max_tags


def metadata_report(item):
    present = {
        "title": bool(item.get("title")),
        "authors": bool(item.get("authors")),
        "year": bool(item.get("year")),
        "venue": bool(item.get("venue")),
        "doi": bool(item.get("doi")),
    }
    doi = norm_doi(item.get("doi"))
    return {
        "present": present,
        "missing": [k for k, v in present.items() if not v],
        "doi_normalized": doi,
        "doi_valid": (bool(DOI_RE.match(doi)) if doi else None),
        "text_available": item.get("text_available", True),
    }


def propose_name(item, taxonomy):
    naming = taxonomy.get("naming") or {}
    max_len = naming.get("max_len", 120)
    degraded = []
    authors = item.get("authors") or []
    if authors:
        author_part = slug_words(surname(authors[0]).title(), 1) or "unknown-author"
    else:
        author_part = "unknown-author"
        degraded.append("first_author")
    if item.get("year"):
        year_part = str(item["year"])
    else:
        year_part = "unknown-year"
        degraded.append("year")
    if item.get("title"):
        title_part = slug_words(item["title"], 8)
    else:
        title_part = slug_words(Path(item.get("filename") or "untitled").stem, 8) or "untitled"
        degraded.append("title")
    stem = f"{author_part}-{year_part}-{title_part}"
    if (item.get("doc_type") or "").casefold() in ("supplementary", "supplement") and "supplement" not in stem.casefold():
        stem += "-supplement"
    if len(stem) > max_len:
        stem = stem[:max_len].rstrip("-")
        degraded.append("truncated_to_max_len")
    ext = Path(item.get("filename") or "").suffix or ".pdf"
    return stem + ext, degraded


def is_supplement(item):
    return (item.get("doc_type") or "").casefold() in ("supplementary", "supplement")


def is_preprint(item):
    hint = (item.get("version_hint") or "").casefold()
    dt = (item.get("doc_type") or "").casefold()
    venue = (item.get("venue") or "").casefold()
    return hint == "preprint" or dt == "preprint" or "arxiv" in venue or "biorxiv" in venue or "medrxiv" in venue


def richness(item):
    n = sum(bool(item.get(k)) for k in ("title", "authors", "year", "venue", "doi"))
    return n + (1 if item.get("abstract") else 0)


def cluster_items(items):
    parent = {it["id"]: it["id"] for it in items}

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a, b):
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[max(ra, rb)] = min(ra, rb)

    links = []
    by_id = {it["id"]: it for it in items}
    ids = sorted(by_id)
    for i, a in enumerate(ids):
        for b in ids[i + 1:]:
            ia, ib = by_id[a], by_id[b]
            kind = None
            if ia.get("sha256") and ia.get("sha256") == ib.get("sha256"):
                kind = "exact_hash"
            elif norm_doi(ia.get("doi")) and norm_doi(ia.get("doi")) == norm_doi(ib.get("doi")):
                kind = "same_doi"
            else:
                j = jaccard(title_tokens(ia.get("title")), title_tokens(ib.get("title")))
                same_author = surname((ia.get("authors") or [""])[0]) == surname((ib.get("authors") or [""])[0]) and surname((ia.get("authors") or [""])[0])
                ya, yb = ia.get("year"), ib.get("year")
                year_ok = (ya and yb and abs(int(ya) - int(yb)) <= 1) or (not ya or not yb)
                if j >= 0.9 and same_author and year_ok and (j >= 0.95 or (ya and yb)):
                    kind = "near_duplicate_title_author_year"
            if kind:
                union(a, b)
                links.append({"a": a, "b": b, "kind": kind})
    groups = defaultdict(list)
    for i in ids:
        groups[find(i)].append(i)
    clusters = []
    for n, (root, members) in enumerate(sorted(groups.items()), 1):
        if len(members) < 2:
            continue
        cid = f"C{n}"
        kinds = sorted({l["kind"] for l in links if l["a"] in members and l["b"] in members})
        member_items = [by_id[m] for m in members]
        supplements = [m for m in members if is_supplement(by_id[m])]
        contenders = [m for m in members if not is_supplement(by_id[m])]
        canonical = None
        if contenders:
            canonical = sorted(contenders, key=lambda m: (is_preprint(by_id[m]), -richness(by_id[m]), m))[0]
        has_preprint = any(is_preprint(by_id[m]) for m in contenders)
        has_formal = any(not is_preprint(by_id[m]) for m in contenders)
        if "exact_hash" in kinds:
            ctype = "exact_duplicate"
        elif supplements:
            ctype = "supplement_relation"
        elif has_preprint and has_formal:
            ctype = "version_pair_preprint_published"
        else:
            ctype = "near_duplicate"
        clusters.append({
            "cluster_id": cid,
            "type": ctype,
            "link_kinds": kinds,
            "members": sorted(members),
            "canonical": canonical,
            "supplements": sorted(supplements),
            "retention": (
                f"keep {canonical} in category folder; archive other non-supplement members under "
                f"_archive/ (never delete); supplements stay filed as related material"
                if canonical else "no canonical contender; whole cluster to review"
            ),
        })
    return clusters


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--items", required=True)
    ap.add_argument("--taxonomy", required=True)
    ap.add_argument("--gold", default=None)
    ap.add_argument("--out-dir", required=True)
    args = ap.parse_args()

    items = load_json(args.items, "items")
    taxonomy = load_json(args.taxonomy, "taxonomy")
    gold = load_json(args.gold, "gold") if args.gold else None
    validate(items, taxonomy)
    items = sorted(items, key=lambda x: x["id"])
    cat_path = {c["id"]: c["path"] for c in taxonomy["categories"]}

    records = {}
    for item in items:
        cls = classify(item, taxonomy)
        tags, tags_truncated = build_tags(item, cls, taxonomy)
        meta = metadata_report(item)
        name, degraded = propose_name(item, taxonomy)
        records[item["id"]] = {
            "id": item["id"],
            "filename": item.get("filename"),
            "source_path": item.get("path") or item.get("filename"),
            "source": item.get("source"),
            "sha256": item.get("sha256"),
            "classification": cls,
            "tags": tags,
            "tags_truncated": tags_truncated,
            "metadata": meta,
            "proposed_name": name,
            "naming_degraded": degraded,
            "cluster_id": None,
            "cluster_role": None,
            "consistency_adjustment": None,
        }

    clusters = cluster_items(items)
    by_id = {it["id"]: it for it in items}
    for cl in clusters:
        canonical = cl["canonical"]
        can_primary = records[canonical]["classification"]["primary_category"] if canonical else None
        for m in cl["members"]:
            rec = records[m]
            rec["cluster_id"] = cl["cluster_id"]
            if m in cl["supplements"]:
                rec["cluster_role"] = "supplement"
            elif m == canonical:
                rec["cluster_role"] = "canonical"
            elif cl["type"] == "version_pair_preprint_published" and is_preprint(by_id[m]):
                rec["cluster_role"] = "preprint_version"
            else:
                rec["cluster_role"] = "duplicate"
            # Consistency: near-duplicates must share the canonical primary.
            if can_primary and rec["cluster_role"] != "supplement":
                cls = rec["classification"]
                if cls["primary_category"] != can_primary:
                    rec["consistency_adjustment"] = {
                        "from": cls["primary_category"],
                        "to": can_primary,
                        "reason": "near-duplicate consistency with cluster canonical",
                    }
                    cls["primary_category"] = can_primary
                    if can_primary not in cls["labels"]:
                        cls["labels"] = [can_primary] + cls["labels"]
                    cls["status"] = "decided"
                    cls["uncertain_reasons"] = []
        cl["canonical_primary"] = can_primary
        cl["needs_review"] = canonical is None or can_primary is None

    # Target paths + collision handling (deterministic by item id).
    for rec in records.values():
        cls = rec["classification"]
        if rec["cluster_role"] == "duplicate":
            folder = f"_archive/duplicates/{rec['cluster_id']}"
        elif rec["cluster_role"] == "preprint_version":
            folder = f"_archive/versions/{rec['cluster_id']}"
        elif cls["status"] == "decided" and cls["primary_category"]:
            folder = cat_path[cls["primary_category"]]
        else:
            folder = "_review/uncertain"
        rec["target_path"] = f"{folder}/{rec['proposed_name']}"
    by_target = defaultdict(list)
    for rec in records.values():
        by_target[rec["target_path"]].append(rec["id"])
    collisions = []
    for target, members in sorted(by_target.items()):
        if len(members) < 2:
            continue
        collisions.append({"target_path": target, "items": sorted(members)})
        for n, mid in enumerate(sorted(members)[1:], 2):
            rec = records[mid]
            stem, dot, ext = rec["target_path"].rpartition(".")
            rec["target_path"] = f"{stem}-{n}.{ext}" if dot else f"{rec['target_path']}-{n}"
            rec["collision_suffix"] = n

    # Reversible manifest (plan only).
    manifest = []
    for rec in sorted(records.values(), key=lambda r: r["id"]):
        src = rec["source_path"]
        dst = rec["target_path"]
        if src == dst:
            op = "none"
        elif Path(src).parent == Path(dst).parent:
            op = "rename"
        else:
            op = "move"
        reasons = []
        if rec["cluster_role"] in ("duplicate", "preprint_version"):
            reasons.append(f"dedup_archive:{rec['cluster_id']}")
        if rec["classification"]["status"] == "uncertain":
            reasons.append("review_queue")
        if op in ("move", "rename"):
            reasons.append("classification_and_naming")
        manifest.append({
            "item_id": rec["id"],
            "op": op,
            "from": src,
            "to": dst,
            "sha256_before": rec["sha256"],
            "sha256_expected_after": rec["sha256"],
            "reasons": reasons,
            "inverse": {"op": "move" if op != "none" else "none", "from": dst, "to": src},
        })

    decided = [r for r in records.values() if r["classification"]["status"] == "decided"]
    uncertain = [r for r in records.values() if r["classification"]["status"] == "uncertain"]
    per_cat = Counter(r["classification"]["primary_category"] for r in decided)
    conf_dist = Counter(r["classification"]["confidence"] for r in decided)
    missing_tally = Counter()
    for r in records.values():
        missing_tally.update(r["metadata"]["missing"])

    sanity = []
    total_decided = max(len(decided), 1)
    for c in taxonomy["categories"]:
        n = per_cat.get(c["id"], 0)
        if n == 0:
            sanity.append(f"category {c['id']} received 0 items (taxonomy may be over-broad or batch narrow)")
        elif n / total_decided > 0.6:
            sanity.append(f"category {c['id']} holds {n}/{total_decided} decided items (>60%; check for over-matching)")

    proposals = []
    term_items = defaultdict(set)
    for r in uncertain:
        if "no_category_evidence" in r["classification"]["uncertain_reasons"]:
            for tok in title_tokens(by_id[r["id"]].get("title")):
                if len(tok) > 3:
                    term_items[tok].add(r["id"])
    for tok, mids in sorted(term_items.items()):
        if len(mids) >= 2:
            proposals.append({"candidate_terms": [tok], "item_ids": sorted(mids),
                              "note": "recurring term among unclassified items; consider a new category (taxonomy change needs human approval)"})

    gold_report = None
    if gold is not None:
        agree, disagreements, undecided_gold = 0, [], 0
        for gid, gcat in sorted(gold.items()):
            if gid not in records:
                disagreements.append({"item_id": gid, "gold": gcat, "predicted": None, "note": "gold id not in items"})
                continue
            pred = records[gid]["classification"]["primary_category"]
            gold_set = gcat if isinstance(gcat, list) else [gcat]
            if pred is None:
                undecided_gold += 1
            elif pred in gold_set:
                agree += 1
            else:
                top = records[gid]["classification"]["scores"][:2]
                disagreements.append({
                    "item_id": gid, "gold": gcat, "predicted": pred,
                    "predicted_labels": records[gid]["classification"]["labels"],
                    "top_scores": [{"category_id": s["category_id"], "score": s["score"]} for s in top],
                    "note": "rule evidence favored another category; check gold single-label vs multi-label and taxonomy term coverage",
                })
        decided_gold = agree + len([d for d in disagreements if d["predicted"]])
        gold_report = {
            "gold_items": len(gold),
            "agree": agree,
            "disagreements": disagreements,
            "undecided_among_gold": undecided_gold,
            "accuracy_on_decided": (agree / decided_gold) if decided_gold else None,
        }

    out = Path(args.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    classification_doc = {
        "taxonomy_mode": taxonomy.get("mode", "multi_label"),
        "items": [records[i] for i in sorted(records)],
        "clusters": clusters,
        "collisions": collisions,
        "summary": {
            "input_items": len(items),
            "decided": len(decided),
            "uncertain": len(uncertain),
            "per_category_primary": dict(sorted(per_cat.items())),
            "confidence_distribution": dict(sorted(conf_dist.items())),
            "metadata_missing_tally": dict(sorted(missing_tally.items())),
            "clusters": len(clusters),
            "collisions": len(collisions),
            "distribution_sanity_notes": sanity,
            "new_category_proposals": proposals,
            "gold": gold_report,
            "reconciliation": {
                "input_equals_decided_plus_uncertain": len(items) == len(decided) + len(uncertain),
                "manifest_covers_each_item_once": len(manifest) == len(items),
                "moves_preserve_content_hash": True,
            },
        },
    }
    (out / "classification.json").write_text(json.dumps(classification_doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (out / "manifest.json").write_text(json.dumps({
        "mode": "dry_run_plan_only",
        "note": "This script never moves or deletes files. Execute ops in order; roll back with each entry's inverse. Re-running on an already-organized library yields op=none for items already at target.",
        "entries": manifest,
    }, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    lines = []
    lines.append("# Classification audit report")
    lines.append("")
    lines.append(f"- Input items: {len(items)}; decided: {len(decided)}; uncertain (review queue): {len(uncertain)}")
    lines.append(f"- Per-category primary counts: {dict(sorted(per_cat.items()))}")
    lines.append(f"- Confidence (decided): {dict(sorted(conf_dist.items()))}")
    lines.append(f"- Metadata missing tally: {dict(sorted(missing_tally.items()))}")
    lines.append(f"- Dedup/version clusters: {len(clusters)}; naming collisions resolved: {len(collisions)}")
    for s in sanity:
        lines.append(f"- Sanity note: {s}")
    lines.append("")
    lines.append("## Uncertain queue (never forced)")
    if uncertain:
        lines.append("| item | reasons | candidates |")
        lines.append("|---|---|---|")
        for r in sorted(uncertain, key=lambda x: x["id"]):
            c = r["classification"]
            lines.append(f"| {r['id']} | {', '.join(c['uncertain_reasons'])} | {', '.join(c['candidates']) or '-'} |")
    else:
        lines.append("Empty.")
    lines.append("")
    lines.append("## Dedup / version clusters")
    if clusters:
        for cl in clusters:
            lines.append(f"- {cl['cluster_id']} ({cl['type']}): members {cl['members']}, canonical {cl['canonical']}, supplements {cl['supplements']}. {cl['retention']}")
    else:
        lines.append("None.")
    lines.append("")
    lines.append("## Naming")
    degraded_items = [r for r in records.values() if r["naming_degraded"]]
    if degraded_items:
        for r in sorted(degraded_items, key=lambda x: x["id"]):
            lines.append(f"- {r['id']}: {r['proposed_name']} (degraded: {', '.join(r['naming_degraded'])})")
    else:
        lines.append("No degraded names.")
    for col in collisions:
        lines.append(f"- Collision at {col['target_path']}: {col['items']} (deterministic -2/-3 suffixes applied)")
    if gold_report:
        lines.append("")
        lines.append("## Gold comparison")
        lines.append(f"- Gold items: {gold_report['gold_items']}; agree: {gold_report['agree']}; undecided among gold: {gold_report['undecided_among_gold']}; accuracy on decided: {gold_report['accuracy_on_decided']}")
        for d in gold_report["disagreements"]:
            lines.append(f"- Disagreement {d['item_id']}: gold={d['gold']} predicted={d['predicted']} labels={d.get('predicted_labels')} top={d.get('top_scores')}. {d['note']}")
    if proposals:
        lines.append("")
        lines.append("## New-category proposals (human approval required)")
        for p in proposals:
            lines.append(f"- Terms {p['candidate_terms']} in items {p['item_ids']}: {p['note']}")
    lines.append("")
    lines.append("## Reconciliation")
    lines.append(f"- input = decided + uncertain: {len(items) == len(decided) + len(uncertain)}")
    lines.append(f"- manifest covers each item exactly once: {len(manifest) == len(items)}")
    lines.append("- Moves/renames preserve content hashes; rollback = apply inverse ops in reverse order.")
    (out / "audit_report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")

    print(f"items={len(items)} decided={len(decided)} uncertain={len(uncertain)} clusters={len(clusters)} collisions={len(collisions)}")
    print(f"per_category={dict(sorted(per_cat.items()))}")
    if gold_report:
        print(f"gold agree={gold_report['agree']}/{gold_report['gold_items']} accuracy_on_decided={gold_report['accuracy_on_decided']}")
    return 1 if uncertain else 0


if __name__ == "__main__":
    sys.exit(main())
