#!/usr/bin/env python3
"""Literature screening & ranking engine (stdlib only).

Takes candidate literature records + an explicit criteria file and produces:
  - dedup report (DOI / normalized-title clusters, preprint<->published links)
  - per-record include / exclude / borderline decisions with matched-rule reasons
  - weighted ranking of included records with per-factor breakdown
  - PRISMA-style flow counts with exclusion reasons tallied

Deterministic: same records + same criteria -> same decisions and same order.
Ties are broken by the rule stated in the criteria file (default:
higher relevance, then newer year, then record id ascending).

Usage:
  python3 screen_rank.py records.json criteria.json [--out result.json] [--md ledger.md]

Records JSON: list of objects with fields (all optional except id/title):
  id, title, authors (list or string), year, abstract, source, doi,
  type (e.g. rct/cohort/review/meta_analysis/preprint/methods/other),
  fulltext_available (bool), fulltext_notes (string, stage-2 evidence)

Criteria JSON:
  {
    "question": "...",
    "facets": [{"name": "...", "keywords": [...], "weight": 1.0}],
    "include_rules": [{"id": "I1", "description": "...", "conditions": {...}}],
    "exclude_rules": [{"id": "E1", "description": "...", "conditions": {...}}],
    "weights": {"relevance": 0.45, "evidence_type": 0.25, "recency": 0.10, "method_quality": 0.20},
    "evidence_type_scores": {"meta_analysis": 1.0, "rct": 0.9, ...},
    "recency": {"matters": true, "window_years": 10, "reference_year": 2026},
    "method_signals": [{"signal": "randomized", "points": 0.3}, ...],
    "include_threshold": 0.35,
    "borderline_margin": 0.08,
    "tie_break": "relevance_desc,year_desc,id_asc"
  }

Rule conditions (all present conditions must hold for the rule to match):
  keywords_any: [..]   any keyword in title+abstract (case-insensitive substring)
  keywords_all: [..]   all keywords present
  keywords_none: [..]  none present
  year_min / year_max: int bounds (missing year -> condition fails, noted)
  types_in: [..]       record type in list
  types_not_in: [..]
"""
import json, re, sys, unicodedata
from collections import Counter, defaultdict

def norm_text(s):
    s = unicodedata.normalize("NFKD", s or "")
    s = "".join(c for c in s if not unicodedata.combining(c))
    return s.lower()

def norm_title(s):
    return re.sub(r"[^a-z0-9 ]+", " ", norm_text(s)).split()

def norm_doi(d):
    if not d:
        return None
    d = str(d).strip().lower()
    d = re.sub(r"^https?://(dx\.)?doi\.org/", "", d)
    return d or None

def first_author_key(authors):
    if isinstance(authors, list):
        a = authors[0] if authors else ""
    else:
        a = str(authors or "").split(";")[0].split(",")[0]
    toks = norm_title(a)
    return toks[-1] if toks else ""

def title_similarity(a, b):
    sa, sb = set(a), set(b)
    if not sa or not sb:
        return 0.0
    return len(sa & sb) / len(sa | sb)

def dedup(records):
    """Cluster duplicates. Returns (canonical_records, dedup_report)."""
    clusters = []  # list of dicts: members[], reason
    by_doi = {}
    for r in records:
        d = norm_doi(r.get("doi"))
        if d:
            by_doi.setdefault(d, []).append(r)
    used = set()
    doi_canonicals = []
    def richness(r):
        return (0 if r.get("type") == "preprint" else 1,
                1 if r.get("abstract") else 0,
                1 if r.get("doi") else 0,
                len(r.get("abstract") or ""))
    for d, members in by_doi.items():
        if len(members) > 1:
            canon = max(members, key=richness)
            clusters.append({"key": f"doi:{d}", "members": [m["id"] for m in members],
                             "reason": "identical DOI"})
            used.update(m["id"] for m in members)
            doi_canonicals.append(canon)
    rest = [r for r in records if r["id"] not in used]
    # title-based clustering over DOI-cluster representatives + remaining records
    # (catches preprint<->published pairs whose DOIs differ)
    pool = doi_canonicals + rest
    title_clusters = []
    for r in pool:
        placed = False
        for c in title_clusters:
            rep = c["rep"]
            sim = title_similarity(norm_title(r.get("title")), norm_title(rep.get("title")))
            same_author = first_author_key(r.get("authors")) == first_author_key(rep.get("authors"))
            y1, y2 = r.get("year"), rep.get("year")
            year_close = (y1 is None or y2 is None) or abs(int(y1) - int(y2)) <= 1
            if sim >= 0.9 and same_author and year_close:
                c["members"].append(r)
                placed = True
                break
        if not placed:
            title_clusters.append({"rep": r, "members": [r]})
    for c in title_clusters:
        if len(c["members"]) > 1:
            # expand DOI-cluster representatives to their full member sets
            member_ids = []
            for m in c["members"]:
                doi_cluster = next((dc for dc in clusters if m["id"] in dc["members"]), None)
                if doi_cluster:
                    member_ids += doi_cluster["members"]
                    clusters.remove(doi_cluster)
                else:
                    member_ids.append(m["id"])
            by_id_tmp = {r["id"]: r for r in records}
            types = [by_id_tmp[i].get("type") for i in member_ids]
            reason = ("preprint/published version pair" if "preprint" in types
                      else "near-identical title + same first author + year within 1")
            clusters.append({"key": "title:" + " ".join(norm_title(c["rep"].get("title"))[:6]),
                             "members": member_ids, "reason": reason})
            used.update(member_ids)
    # canonical choice per cluster: published over preprint, then richer metadata
    def richness(r):
        return (0 if r.get("type") == "preprint" else 1,
                1 if r.get("abstract") else 0,
                1 if r.get("doi") else 0,
                len(r.get("abstract") or ""))
    canonical, dropped = [], []
    by_id = {r["id"]: r for r in records}
    clustered_ids = set()
    report_clusters = []
    for c in clusters:
        members = [by_id[i] for i in c["members"]]
        canon = max(members, key=richness)
        others = [m for m in members if m["id"] != canon["id"]]
        # metadata conflicts worth flagging
        conflicts = []
        years = {m.get("year") for m in members if m.get("year")}
        if len(years) > 1:
            conflicts.append(f"year differs across versions: {sorted(years)}")
        dois = {norm_doi(m.get("doi")) for m in members if norm_doi(m.get("doi"))}
        if len(dois) > 1:
            conflicts.append(f"multiple DOIs: {sorted(dois)}")
        canon = dict(canon)
        canon["_versions"] = [m["id"] for m in others]
        canonical.append(canon)
        dropped.extend(m["id"] for m in others)
        clustered_ids.update(c["members"])
        report_clusters.append({**c, "canonical": canon["id"],
                                "dropped": [m["id"] for m in others],
                                "metadata_conflicts": conflicts})
    for r in records:
        if r["id"] not in clustered_ids:
            canonical.append(r)
    return canonical, {"clusters": report_clusters, "duplicates_removed": len(dropped),
                       "dropped_ids": dropped}

def rule_matches(rule, rec, text):
    cond = rule.get("conditions", {})
    notes = []
    if "keywords_any" in cond:
        if not any(norm_text(k) in text for k in cond["keywords_any"]):
            return False, notes
    if "keywords_all" in cond:
        missing = [k for k in cond["keywords_all"] if norm_text(k) not in text]
        if missing:
            return False, notes
    if "keywords_none" in cond:
        if any(norm_text(k) in text for k in cond["keywords_none"]):
            return False, notes
    if "year_min" in cond or "year_max" in cond:
        y = rec.get("year")
        if y is None:
            notes.append("year missing; year condition not met")
            return False, notes
        if "year_min" in cond and int(y) < cond["year_min"]:
            return False, notes
        if "year_max" in cond and int(y) > cond["year_max"]:
            return False, notes
    if "types_in" in cond and rec.get("type") not in cond["types_in"]:
        return False, notes
    if "types_not_in" in cond and rec.get("type") in cond["types_not_in"]:
        return False, notes
    return True, notes

def relevance_score(rec, facets, text):
    if not facets:
        return 0.0, []
    total_w = sum(f.get("weight", 1.0) for f in facets) or 1.0
    got, hits = 0.0, []
    for f in facets:
        kws = f.get("keywords", [])
        matched = [k for k in kws if norm_text(k) in text]
        neg = [k for k in f.get("exclude_keywords", []) if norm_text(k) in text]
        frac = len(matched) / len(kws) if kws else 0.0
        if neg:
            frac = 0.0  # negation guard: "without retrieval" must not count as retrieval
        got += f.get("weight", 1.0) * frac
        hits.append({"facet": f["name"], "matched": matched,
                     "negated_by": neg, "coverage": round(frac, 3)})
    return round(got / total_w, 4), hits

def recency_score(rec, cfg):
    if not cfg or not cfg.get("matters", True):
        return 0.5, "recency neutral (criteria say it does not matter)"
    y = rec.get("year")
    if y is None:
        return 0.0, "year missing; recency scored 0 and flagged"
    ref = cfg.get("reference_year", 2026)
    win = cfg.get("window_years", 10)
    age = ref - int(y)
    if age <= 0:
        return 1.0, f"published {y} (within window)"
    s = max(0.0, 1.0 - age / win)
    return round(s, 4), f"published {y}, age {age}y over {win}y window"

def method_score(rec, signals, text):
    if not signals:
        return 0.0, []
    total = sum(s.get("points", 0) for s in signals) or 1.0
    got, found = 0.0, []
    for s in signals:
        if norm_text(s["signal"]) in text:
            got += s.get("points", 0)
            found.append(s["signal"])
    return round(min(got / total, 1.0), 4), found

def screen_and_rank(records, criteria):
    weights = criteria.get("weights", {"relevance": 0.45, "evidence_type": 0.25,
                                       "recency": 0.10, "method_quality": 0.20})
    wsum = sum(weights.values()) or 1.0
    weights = {k: v / wsum for k, v in weights.items()}
    et_scores = criteria.get("evidence_type_scores", {})
    threshold = criteria.get("include_threshold", 0.35)
    margin = criteria.get("borderline_margin", 0.08)

    canonical, dedup_report = dedup(records)
    decisions = []
    for rec in canonical:
        text = norm_text((rec.get("title") or "") + " " + (rec.get("abstract") or ""))
        has_abstract = bool((rec.get("abstract") or "").strip())
        inc_hits, exc_hits, notes = [], [], []
        for rule in criteria.get("include_rules", []):
            m, n = rule_matches(rule, rec, text)
            notes += n
            if m:
                inc_hits.append(rule["id"])
        for rule in criteria.get("exclude_rules", []):
            m, n = rule_matches(rule, rec, text)
            notes += n
            if m:
                exc_hits.append(rule["id"])
        rel, facet_hits = relevance_score(rec, criteria.get("facets", []), text)
        et = et_scores.get(rec.get("type"), et_scores.get("other", 0.3))
        rec_s, rec_note = recency_score(rec, criteria.get("recency", {}))
        meth, meth_found = method_score(rec, criteria.get("method_signals", []), text)
        total = round(weights.get("relevance", 0) * rel
                      + weights.get("evidence_type", 0) * et
                      + weights.get("recency", 0) * rec_s
                      + weights.get("method_quality", 0) * meth, 4)

        # Stage-1 decision logic (title/abstract)
        deciding = None
        hard_exc = [r for r in exc_hits
                    if next((x for x in criteria.get("exclude_rules", [])
                             if x["id"] == r), {}).get("hard")]
        if hard_exc:
            decision, deciding = "exclude", f"hard exclusion rule(s) matched: {hard_exc}"
        elif exc_hits and inc_hits:
            decision, deciding = "borderline", (
                f"rule conflict: include {inc_hits} and exclude {exc_hits} both matched; "
                "needs stage-2 / human adjudication")
        elif exc_hits:
            decision, deciding = "exclude", f"exclusion rule(s) matched: {exc_hits}"
        elif not inc_hits:
            decision, deciding = "exclude", "no inclusion rule matched"
        elif not has_abstract:
            decision, deciding = "borderline", (
                "inclusion rule matched on title only; abstract missing, "
                "stage-2 full-text check required")
        elif abs(total - threshold) <= margin:
            decision, deciding = "borderline", (
                f"score {total} within ±{margin} of threshold {threshold}; "
                "deciding factor: " + ("relevance" if rel < 0.5 else "method/evidence strength"))
        elif total >= threshold:
            decision, deciding = "include", f"score {total} ≥ threshold {threshold}, no exclusion matched"
        else:
            decision, deciding = "exclude", f"score {total} < threshold {threshold}"

        # Stage-2: full-text notes can resolve borderline cases
        stage2 = None
        if decision == "borderline" and rec.get("fulltext_available") and rec.get("fulltext_notes"):
            ft = norm_text(rec["fulltext_notes"])
            ft_inc = [r["id"] for r in criteria.get("include_rules", [])
                      if rule_matches(r, rec, text + " " + ft)[0]]
            ft_exc = [r["id"] for r in criteria.get("exclude_rules", [])
                      if rule_matches(r, rec, text + " " + ft)[0]]
            if ft_exc and not ft_inc:
                decision = "exclude"
                stage2 = f"stage-2 full text triggered exclusion {ft_exc}"
            elif ft_inc and not ft_exc and total >= threshold - margin:
                decision = "include"
                stage2 = f"stage-2 full text confirmed inclusion {ft_inc}"
            else:
                stage2 = "stage-2 full text did not resolve; escalated to human review"
        elif decision == "borderline":
            stage2 = "escalated: no full text available to resolve"

        # Tier label (分层标签): core evidence / supporting / pending / excluded
        if decision == "include" and total >= 0.6 and rec.get("type") in ("rct", "meta_analysis", "review"):
            tier = "core_evidence"
        elif decision == "include":
            tier = "supporting"
        elif decision == "borderline":
            tier = "pending_review"
        else:
            tier = "excluded"
        decisions.append({
            "id": rec["id"], "title": rec.get("title"), "year": rec.get("year"),
            "type": rec.get("type"), "source": rec.get("source"),
            "tier": tier,
            "versions_merged": rec.get("_versions", []),
            "decision": decision, "deciding_factor": deciding, "stage2": stage2,
            "include_rules_matched": inc_hits, "exclude_rules_matched": exc_hits,
            "score": total,
            "score_breakdown": {
                "relevance": rel, "evidence_type": et, "recency": rec_s,
                "method_quality": meth,
                "weighted": {k: round(weights[k] * v, 4) for k, v in
                             [("relevance", rel), ("evidence_type", et),
                              ("recency", rec_s), ("method_quality", meth)]},
            },
            "facet_hits": facet_hits, "method_signals_found": meth_found,
            "recency_note": rec_note, "has_abstract": has_abstract,
            "notes": sorted(set(notes)),
        })

    included = [d for d in decisions if d["decision"] == "include"]
    # deterministic ranking: score desc, then tie-break chain
    def sort_key(d):
        return (-d["score"], -d["score_breakdown"]["relevance"],
                -(d["year"] or 0), str(d["id"]))
    included.sort(key=sort_key)
    ranking = []
    prev_score, rank = None, 0
    for i, d in enumerate(included, 1):
        if d["score"] != prev_score:
            rank = i
            prev_score = d["score"]
        ranking.append({"rank": rank, "id": d["id"], "title": d["title"],
                        "score": d["score"],
                        "tie_note": ("tied score; order by relevance, then year desc, then id asc"
                                     if sum(1 for x in included if x["score"] == d["score"]) > 1
                                     else None)})

    exc_reasons = Counter()
    for d in decisions:
        if d["decision"] == "exclude":
            for r in d["exclude_rules_matched"]:
                exc_reasons[r] += 1
            if not d["exclude_rules_matched"]:
                exc_reasons["below_threshold_or_no_include_rule"] += 1
    flow = {
        "identified": len(records),
        "duplicates_removed": dedup_report["duplicates_removed"],
        "after_dedup": len(canonical),
        "screened_title_abstract": len(canonical),
        "excluded": sum(1 for d in decisions if d["decision"] == "exclude"),
        "borderline_escalated": sum(1 for d in decisions if d["decision"] == "borderline"),
        "included": len(included),
        "exclusion_reasons_tally": dict(exc_reasons),
    }
    return {"question": criteria.get("question"), "weights_used": weights,
            "threshold": threshold, "dedup_report": dedup_report,
            "decisions": decisions, "ranking": ranking, "flow_counts": flow}

def to_markdown(result):
    lines = ["# Screening ledger", "", f"**Question:** {result['question']}", "",
             f"Weights: {result['weights_used']}  |  Include threshold: {result['threshold']}", "",
             "## Flow counts (PRISMA-style)", ""]
    for k, v in result["flow_counts"].items():
        lines.append(f"- {k}: {v}")
    lines += ["", "## Ranking (included)", "",
              "| Rank | ID | Score | Title |", "|---|---|---|---|"]
    for r in result["ranking"]:
        lines.append(f"| {r['rank']} | {r['id']} | {r['score']} | {r['title']} |")
    lines += ["", "## Per-record decisions", ""]
    for d in result["decisions"]:
        lines.append(f"### {d['id']} — {d['decision']} / tier {d.get('tier')} (score {d['score']})")
        lines.append(f"- Title: {d['title']}")
        lines.append(f"- Deciding factor: {d['deciding_factor']}")
        if d["stage2"]:
            lines.append(f"- Stage 2: {d['stage2']}")
        lines.append(f"- Rules: include {d['include_rules_matched']} / exclude {d['exclude_rules_matched']}")
        lines.append(f"- Breakdown: {d['score_breakdown']['weighted']}")
        if d["versions_merged"]:
            lines.append(f"- Merged versions: {d['versions_merged']}")
        lines.append("")
    return "\n".join(lines)

def main(argv):
    if len(argv) < 3:
        print(__doc__)
        return 2
    records = json.load(open(argv[1], encoding="utf-8"))
    criteria = json.load(open(argv[2], encoding="utf-8"))
    result = screen_and_rank(records, criteria)
    out = "screening_result.json"
    md = None
    args = argv[3:]
    while args:
        if args[0] == "--out":
            out = args[1]; args = args[2:]
        elif args[0] == "--md":
            md = args[1]; args = args[2:]
        else:
            args = args[1:]
    json.dump(result, open(out, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    if md:
        open(md, "w", encoding="utf-8").write(to_markdown(result))
    print(json.dumps(result["flow_counts"], ensure_ascii=False))
    print("ranking:", [(r["rank"], r["id"], r["score"]) for r in result["ranking"]])
    return 0

if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
