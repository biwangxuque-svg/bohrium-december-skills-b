#!/usr/bin/env python3
"""Literature screening & ranking engine (stdlib only) — v2.

Takes candidate literature records + an explicit, frozen criteria file and
produces a fully reconciled screening result:

  - dedup report (DOI / normalized-title clusters, preprint<->published links)
  - per-record include / exclude / pending decisions, each with a reason code,
    matched rule IDs and keyword evidence
  - relevance grades (direct / indirect / none) anchored on core facets
  - weighted ranking of included records with per-factor breakdown and a
    weight-perturbation sensitivity report
  - PRISMA-style flow counts with explicit conservation equations
    (identified = duplicates_removed + after_dedup;
     after_dedup = included + excluded + pending + unprocessable)
  - borderline flip analysis: how much each factor would have to change to
    flip a pending decision
  - a built-in self-check (coverage, reasons, conservation, contract fields)

Deterministic: same records + same criteria -> same decisions and same order.

Usage:
  # case mode (platform runtime): contract-complete outputs under --out-dir
  python3 screen_rank.py run --case /input/case.json --records records.json \
      --criteria criteria.json --out-dir /app/output

  # legacy mode
  python3 screen_rank.py records.json criteria.json [--out result.json] [--md ledger.md]

  # verify a produced result.json (exit 0 = pass, 1 = fail)
  python3 screen_rank.py verify /app/output/result.json

Records JSON: list of objects with fields (all optional except title; a
missing id is synthesized and flagged, a missing title sends the record to
the unprocessable queue instead of crashing):
  id, title, authors (list or string), year, abstract, source, doi,
  type (e.g. rct/cohort/review/meta_analysis/preprint/methods/other),
  fulltext_available (bool), fulltext_notes (string, stage-2 evidence)

Criteria JSON: see sample/criteria.json. Facets may carry "core": true/false
(core facets anchor the relevance grade; default: weight >= 1.0 is core).
"""
import hashlib, json, os, re, sys, unicodedata
from collections import Counter

# --------------------------------------------------------------------------
# text helpers
# --------------------------------------------------------------------------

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

def criteria_hash(criteria):
    canon = json.dumps(criteria, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(canon.encode("utf-8")).hexdigest()[:16]

# --------------------------------------------------------------------------
# input sanitation: never crash on malformed records
# --------------------------------------------------------------------------

def sanitize_records(raw):
    """Return (records, unprocessable). Every input row is accounted for."""
    records, unprocessable = [], []
    seen_ids = Counter()
    if not isinstance(raw, list):
        return [], [{"row": 0, "problem": "records payload is not a list"}]
    for i, r in enumerate(raw):
        if not isinstance(r, dict):
            unprocessable.append({"row": i, "problem": "record is not an object"})
            continue
        r = dict(r)
        rid = r.get("id")
        if rid is None or str(rid).strip() == "":
            rid = f"row_{i}"
            r["_id_synthesized"] = True
        rid = str(rid)
        seen_ids[rid] += 1
        if seen_ids[rid] > 1:
            r["_id_disambiguated_from"] = rid
            rid = f"{rid}#{seen_ids[rid]}"
        r["id"] = rid
        if not (r.get("title") or "").strip():
            unprocessable.append({"id": rid, "row": i,
                                  "problem": "missing or empty title"})
            continue
        records.append(r)
    return records, unprocessable

# --------------------------------------------------------------------------
# dedup (union-find over DOI identity + title/author/year similarity)
# --------------------------------------------------------------------------

def _richness(r):
    return (0 if r.get("type") == "preprint" else 1,
            1 if r.get("abstract") else 0,
            1 if r.get("doi") else 0,
            len(r.get("abstract") or ""))

def dedup(records):
    parent = {r["id"]: r["id"] for r in records}
    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x
    def union(a, b):
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[rb] = ra
    link_reason = {}
    by_doi = {}
    for r in records:
        d = norm_doi(r.get("doi"))
        if d:
            by_doi.setdefault(d, []).append(r["id"])
    for d, ids in by_doi.items():
        for other in ids[1:]:
            union(ids[0], other)
            link_reason[(ids[0], other)] = f"identical DOI {d}"
    # pairwise title similarity (candidate sets are case-sized; cap work)
    n = len(records)
    if n <= 3000:
        toks = {r["id"]: norm_title(r.get("title")) for r in records}
        for i in range(n):
            for j in range(i + 1, n):
                a, b = records[i], records[j]
                if find(a["id"]) == find(b["id"]):
                    continue
                sim = title_similarity(toks[a["id"]], toks[b["id"]])
                if sim < 0.9:
                    continue
                if first_author_key(a.get("authors")) != first_author_key(b.get("authors")):
                    continue
                y1, y2 = a.get("year"), b.get("year")
                if y1 is not None and y2 is not None:
                    try:
                        if abs(int(y1) - int(y2)) > 1:
                            continue
                    except (TypeError, ValueError):
                        pass
                union(a["id"], b["id"])
                link_reason[(a["id"], b["id"])] = (
                    f"near-identical title (Jaccard {sim:.3f}) + same first author + year within 1")
    groups = {}
    for r in records:
        groups.setdefault(find(r["id"]), []).append(r)
    canonical, dropped, report_clusters = [], [], []
    for root, members in groups.items():
        if len(members) == 1:
            canonical.append(members[0])
            continue
        canon = dict(max(members, key=_richness))
        others = [m for m in members if m["id"] != canon["id"]]
        canon["_versions"] = [m["id"] for m in others]
        canonical.append(canon)
        dropped.extend(m["id"] for m in others)
        conflicts = []
        years = {m.get("year") for m in members if m.get("year") is not None}
        if len(years) > 1:
            conflicts.append(f"year differs across versions: {sorted(str(y) for y in years)}")
        dois = {norm_doi(m.get("doi")) for m in members if norm_doi(m.get("doi"))}
        if len(dois) > 1:
            conflicts.append(f"multiple DOIs: {sorted(dois)}")
        types = [m.get("type") for m in members]
        reason = ("preprint/published version pair" if "preprint" in types
                  else "duplicate cluster (DOI and/or title-author-year match)")
        report_clusters.append({
            "members": [m["id"] for m in members], "canonical": canon["id"],
            "dropped": [m["id"] for m in others], "reason": reason,
            "metadata_conflicts": conflicts})
    # stable order: keep input order of canonicals
    order = {r["id"]: i for i, r in enumerate(records)}
    canonical.sort(key=lambda r: order[r["id"]])
    return canonical, {"clusters": report_clusters,
                       "duplicates_removed": len(dropped),
                       "dropped_ids": dropped}

# --------------------------------------------------------------------------
# rule matching with evidence
# --------------------------------------------------------------------------

def rule_matches(rule, rec, text, title_text):
    """Return (matched, evidence). Evidence names what hit and what failed."""
    cond = rule.get("conditions", {})
    ev = {"matched_keywords": [], "failed_conditions": [], "notes": []}
    def kw_hit(k):
        nk = norm_text(k)
        if nk in text:
            ev["matched_keywords"].append(
                {"keyword": k, "field": "title" if nk in title_text else "abstract"})
            return True
        return False
    if "keywords_any" in cond:
        if not any(kw_hit(k) for k in cond["keywords_any"]):
            ev["failed_conditions"].append(
                f"keywords_any none of {cond['keywords_any']} present")
            return False, ev
    if "keywords_all" in cond:
        missing = [k for k in cond["keywords_all"] if not kw_hit(k)]
        if missing:
            ev["failed_conditions"].append(f"keywords_all missing {missing}")
            return False, ev
    if "keywords_none" in cond:
        present = [k for k in cond["keywords_none"] if norm_text(k) in text]
        if present:
            ev["failed_conditions"].append(f"keywords_none violated by {present}")
            return False, ev
    if "year_min" in cond or "year_max" in cond:
        y = rec.get("year")
        if y is None:
            ev["failed_conditions"].append("year missing; year condition not met")
            ev["notes"].append("year missing")
            return False, ev
        try:
            y = int(y)
        except (TypeError, ValueError):
            ev["failed_conditions"].append(f"year unparseable: {rec.get('year')!r}")
            return False, ev
        if "year_min" in cond and y < cond["year_min"]:
            ev["failed_conditions"].append(f"year {y} < year_min {cond['year_min']}")
            return False, ev
        if "year_max" in cond and y > cond["year_max"]:
            ev["failed_conditions"].append(f"year {y} > year_max {cond['year_max']}")
            return False, ev
    if "types_in" in cond and rec.get("type") not in cond["types_in"]:
        ev["failed_conditions"].append(
            f"type {rec.get('type')!r} not in {cond['types_in']}")
        return False, ev
    if "types_not_in" in cond and rec.get("type") in cond["types_not_in"]:
        ev["failed_conditions"].append(
            f"type {rec.get('type')!r} in excluded {cond['types_not_in']}")
        return False, ev
    return True, ev

# --------------------------------------------------------------------------
# scoring factors
# --------------------------------------------------------------------------

def relevance_score(rec, facets, text, title_text):
    if not facets:
        return 0.0, [], "none"
    total_w = sum(f.get("weight", 1.0) for f in facets) or 1.0
    got, hits = 0.0, []
    core_total, core_hit = 0, 0
    for f in facets:
        kws = f.get("keywords", [])
        matched = [k for k in kws if norm_text(k) in text]
        neg = [k for k in f.get("exclude_keywords", []) if norm_text(k) in text]
        frac = len(matched) / len(kws) if kws else 0.0
        if neg:
            frac = 0.0  # negation guard: "without retrieval" is not retrieval evidence
        got += f.get("weight", 1.0) * frac
        is_core = f.get("core", f.get("weight", 1.0) >= 1.0)
        if is_core:
            core_total += 1
            if frac > 0:
                core_hit += 1
        hits.append({"facet": f["name"], "core": bool(is_core),
                     "matched": matched, "negated_by": neg,
                     "coverage": round(frac, 3)})
    rel = round(got / total_w, 4)
    # relevance grade anchors (stated, checkable):
    # direct   = every core facet hit AND relevance >= 0.6
    # indirect = relevance >= 0.3 (partial facet coverage)
    # none     = below that
    if core_total and core_hit == core_total and rel >= 0.6:
        grade = "direct"
    elif rel >= 0.3:
        grade = "indirect"
    else:
        grade = "none"
    return rel, hits, grade

def recency_score(rec, cfg):
    if not cfg or not cfg.get("matters", True):
        return 0.5, "recency neutral (criteria say it does not matter)"
    y = rec.get("year")
    if y is None:
        return 0.0, "year missing; recency scored 0 and flagged"
    try:
        y = int(y)
    except (TypeError, ValueError):
        return 0.0, f"year unparseable ({rec.get('year')!r}); recency scored 0 and flagged"
    ref = cfg.get("reference_year", 2026)
    win = cfg.get("window_years", 10)
    age = ref - y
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

def weighted_total(weights, rel, et, rec_s, meth):
    return round(weights.get("relevance", 0) * rel
                 + weights.get("evidence_type", 0) * et
                 + weights.get("recency", 0) * rec_s
                 + weights.get("method_quality", 0) * meth, 4)

def flip_analysis(total, threshold, weights, breakdown):
    """For a score-margin pending record: what change flips the decision?"""
    delta = round(threshold - total, 4)
    out = {"score": total, "threshold": threshold, "delta_to_threshold": delta}
    factors = []
    for name, wkey in (("relevance", "relevance"), ("evidence_type", "evidence_type"),
                       ("method_quality", "method_quality"), ("recency", "recency")):
        w = weights.get(wkey, 0)
        cur = breakdown[name]
        if w <= 0:
            continue
        need = delta / w  # factor increase needed to reach threshold
        feasible = (cur + need) <= 1.0 if delta > 0 else (cur + need) >= 0.0
        factors.append({"factor": name, "current": cur, "weight": round(w, 4),
                        "change_needed": round(need, 4), "feasible": bool(feasible)})
    factors.sort(key=lambda f: (not f["feasible"], abs(f["change_needed"])))
    out["factor_changes"] = factors
    out["cheapest_flip"] = (factors[0]["factor"] if factors else None)
    return out

# --------------------------------------------------------------------------
# main screening
# --------------------------------------------------------------------------

def screen_and_rank(raw_records, criteria):
    weights_in = criteria.get("weights", {"relevance": 0.45, "evidence_type": 0.25,
                                          "recency": 0.10, "method_quality": 0.20})
    wsum = sum(weights_in.values()) or 1.0
    weights = {k: v / wsum for k, v in weights_in.items()}
    et_scores = criteria.get("evidence_type_scores", {})
    threshold = criteria.get("include_threshold", 0.35)
    margin = criteria.get("borderline_margin", 0.08)
    top_k = criteria.get("top_k")

    records, unprocessable = sanitize_records(raw_records)
    canonical, dedup_report = dedup(records)

    decisions = []
    for rec in canonical:
        title_text = norm_text(rec.get("title") or "")
        text = norm_text((rec.get("title") or "") + " " + (rec.get("abstract") or ""))
        has_abstract = bool((rec.get("abstract") or "").strip())
        inc_hits, exc_hits, rule_evidence, notes = [], [], {}, []
        for rule in criteria.get("include_rules", []):
            m, ev = rule_matches(rule, rec, text, title_text)
            rule_evidence[rule["id"]] = ev
            notes += ev["notes"]
            if m:
                inc_hits.append(rule["id"])
        for rule in criteria.get("exclude_rules", []):
            m, ev = rule_matches(rule, rec, text, title_text)
            rule_evidence[rule["id"]] = ev
            notes += ev["notes"]
            if m:
                exc_hits.append(rule["id"])
        rel, facet_hits, grade = relevance_score(rec, criteria.get("facets", []), text, title_text)
        et = et_scores.get(rec.get("type"), et_scores.get("other", 0.3))
        rec_s, rec_note = recency_score(rec, criteria.get("recency", {}))
        meth, meth_found = method_score(rec, criteria.get("method_signals", []), text)
        total = weighted_total(weights, rel, et, rec_s, meth)
        breakdown = {"relevance": rel, "evidence_type": et, "recency": rec_s,
                     "method_quality": meth}

        hard_exc = [r for r in exc_hits
                    if next((x for x in criteria.get("exclude_rules", [])
                             if x["id"] == r), {}).get("hard")]
        flip = None
        if hard_exc:
            decision, code = "exclude", "hard_exclusion"
            deciding = f"hard exclusion rule(s) matched: {hard_exc}"
        elif exc_hits and inc_hits:
            decision, code = "borderline", "rule_conflict"
            deciding = (f"rule conflict: include {inc_hits} and exclude {exc_hits} "
                        "both matched; needs stage-2 / human adjudication")
        elif exc_hits:
            decision, code = "exclude", "soft_exclusion"
            deciding = f"exclusion rule(s) matched: {exc_hits}"
        elif not inc_hits:
            decision, code = "exclude", "no_include_rule"
            deciding = "no inclusion rule matched"
        elif not has_abstract:
            decision, code = "borderline", "insufficient_info"
            deciding = ("inclusion rule matched on title only; abstract missing, "
                        "stage-2 full-text check required")
        elif abs(total - threshold) <= margin:
            decision, code = "borderline", "score_margin"
            flip = flip_analysis(total, threshold, weights, breakdown)
            deciding = (f"score {total} within ±{margin} of threshold {threshold}; "
                        f"cheapest flip factor: {flip['cheapest_flip']}")
        elif total >= threshold:
            decision, code = "include", "included_score"
            deciding = f"score {total} ≥ threshold {threshold}, no exclusion matched"
        else:
            decision, code = "exclude", "below_threshold"
            deciding = f"score {total} < threshold {threshold}"

        # Stage-2: full-text notes can resolve borderline cases; rescore with them
        stage2 = None
        stage2_score = None
        if decision == "borderline" and rec.get("fulltext_available") and rec.get("fulltext_notes"):
            ft = norm_text(rec["fulltext_notes"])
            aug = text + " " + ft
            ft_inc = [r["id"] for r in criteria.get("include_rules", [])
                      if rule_matches(r, rec, aug, title_text)[0]]
            ft_exc = [r["id"] for r in criteria.get("exclude_rules", [])
                      if rule_matches(r, rec, aug, title_text)[0]]
            rel2, _, grade2 = relevance_score(rec, criteria.get("facets", []), aug, title_text)
            meth2, _ = method_score(rec, criteria.get("method_signals", []), aug)
            stage2_score = weighted_total(weights, rel2, et, rec_s, meth2)
            if ft_exc and not ft_inc:
                decision, code = "exclude", "stage2_exclusion"
                stage2 = f"stage-2 full text triggered exclusion {ft_exc}"
            elif ft_inc and not ft_exc and stage2_score >= threshold - margin:
                decision, code = "include", "stage2_inclusion"
                stage2 = (f"stage-2 full text confirmed inclusion {ft_inc}; "
                          f"rescored {stage2_score} (stage-1 {total})")
                total = stage2_score
                breakdown = {"relevance": rel2, "evidence_type": et,
                             "recency": rec_s, "method_quality": meth2}
                grade = grade2
            else:
                stage2 = "stage-2 full text did not resolve; escalated to human review"
        elif decision == "borderline":
            stage2 = "escalated: no full text available to resolve"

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
            "doi": norm_doi(rec.get("doi")),
            "tier": tier, "relevance_grade": grade,
            "versions_merged": rec.get("_versions", []),
            "decision": decision, "reason_code": code,
            "deciding_factor": deciding, "stage2": stage2,
            "stage2_score": stage2_score,
            "include_rules_matched": inc_hits, "exclude_rules_matched": exc_hits,
            "rule_evidence": {k: v for k, v in rule_evidence.items()
                              if v["matched_keywords"] or v["failed_conditions"]},
            "score": total,
            "score_breakdown": {
                **breakdown,
                "weighted": {k: round(weights.get(k, 0) * v, 4) for k, v in breakdown.items()},
            },
            "facet_hits": facet_hits, "method_signals_found": meth_found,
            "recency_note": rec_note, "has_abstract": has_abstract,
            "flip_analysis": flip,
            "notes": sorted(set(notes)),
        })

    included = [d for d in decisions if d["decision"] == "include"]

    def sort_key(d, w=None):
        if w is None:
            s = d["score"]
        else:
            b = d["score_breakdown"]
            s = weighted_total(w, b["relevance"], b["evidence_type"],
                               b["recency"], b["method_quality"])
        return (-s, -d["score_breakdown"]["relevance"], -(d["year"] or 0), str(d["id"]))

    included.sort(key=sort_key)
    ranking = []
    prev_score, rank = None, 0
    score_counts = Counter(d["score"] for d in included)
    for i, d in enumerate(included, 1):
        if d["score"] != prev_score:
            rank = i
            prev_score = d["score"]
        ranking.append({"rank": rank, "id": d["id"], "title": d["title"],
                        "score": d["score"], "tier": d["tier"],
                        "relevance_grade": d["relevance_grade"],
                        "tie_note": ("tied score; order by relevance, then year desc, then id asc"
                                     if score_counts[d["score"]] > 1 else None),
                        "score_breakdown": d["score_breakdown"]})

    # sensitivity: perturb relevance weight ±0.15, redistribute proportionally
    sensitivity = {"perturbations": []}
    base_order = [d["id"] for d in included]
    k = top_k if isinstance(top_k, int) and top_k > 0 else min(10, len(included))
    for delta in (0.15, -0.15):
        w2 = dict(weights)
        old = w2.get("relevance", 0.45)
        new = min(0.95, max(0.05, old + delta))
        rest = 1.0 - new
        others = {kk: vv for kk, vv in w2.items() if kk != "relevance"}
        osum = sum(others.values()) or 1.0
        w2 = {"relevance": new, **{kk: rest * vv / osum for kk, vv in others.items()}}
        order2 = [d["id"] for d in sorted(included, key=lambda d: sort_key(d, w2))]
        moved = [{"id": rid, "base_rank": base_order.index(rid) + 1,
                  "perturbed_rank": order2.index(rid) + 1}
                 for rid in base_order if base_order.index(rid) != order2.index(rid)]
        sensitivity["perturbations"].append({
            "relevance_weight_delta": delta,
            "weights": {kk: round(vv, 4) for kk, vv in w2.items()},
            "order": order2, "moved": moved,
            "top_k_stable": set(order2[:k]) == set(base_order[:k]) if k else True,
            "top_k": k})
    sensitivity["unstable_ids"] = sorted({
        m["id"] for p in sensitivity["perturbations"] for m in p["moved"]})

    exc_by_code = Counter(d["reason_code"] for d in decisions if d["decision"] == "exclude")
    exc_by_rule = Counter()
    for d in decisions:
        if d["decision"] == "exclude":
            for r in d["exclude_rules_matched"]:
                exc_by_rule[r] += 1
    n_in = len(included)
    n_exc = sum(1 for d in decisions if d["decision"] == "exclude")
    n_pen = sum(1 for d in decisions if d["decision"] == "borderline")
    flow = {
        "identified": len(raw_records) if isinstance(raw_records, list) else 0,
        "unprocessable": len(unprocessable),
        "duplicates_removed": dedup_report["duplicates_removed"],
        "after_dedup": len(canonical),
        "screened_title_abstract": len(canonical),
        "included": n_in, "excluded": n_exc, "pending": n_pen,
        "exclusion_reasons_by_code": dict(exc_by_code),
        "exclusion_reasons_by_rule": dict(exc_by_rule),
        "pending_reasons_by_code": dict(Counter(
            d["reason_code"] for d in decisions if d["decision"] == "borderline")),
        "included_by_tier": dict(Counter(d["tier"] for d in included)),
        "conservation": {
            "identified_eq_unprocessable_plus_records":
                (len(raw_records) if isinstance(raw_records, list) else 0)
                == len(unprocessable) + len(records),
            "records_eq_duplicates_plus_after_dedup":
                len(records) == dedup_report["duplicates_removed"] + len(canonical),
            "after_dedup_eq_included_plus_excluded_plus_pending":
                len(canonical) == n_in + n_exc + n_pen,
        },
    }
    result = {
        "question": criteria.get("question"),
        "criteria_hash": criteria_hash(criteria),
        "criteria_frozen": True,
        "weights_used": {k: round(v, 4) for k, v in weights.items()},
        "threshold": threshold, "borderline_margin": margin,
        "tie_break": criteria.get("tie_break", "score_desc,relevance_desc,year_desc,id_asc"),
        "dedup_report": dedup_report,
        "unprocessable_records": unprocessable,
        "decisions": decisions,
        "ranking": ranking,
        "sensitivity": sensitivity,
        "flow_counts": flow,
    }
    result["self_check"] = self_check(result, raw_records)
    return result

# --------------------------------------------------------------------------
# self-check / verify
# --------------------------------------------------------------------------

def self_check(result, raw_records=None):
    checks = []
    flow = result.get("flow_counts", {})
    # recompute the equations from the numbers; do not trust stored booleans
    cons = {
        "identified_eq_unprocessable_plus_records":
            flow.get("identified") == flow.get("unprocessable", 0)
            + flow.get("duplicates_removed", 0) + flow.get("after_dedup", 0),
        "records_eq_duplicates_plus_after_dedup":
            flow.get("identified", 0) - flow.get("unprocessable", 0)
            == flow.get("duplicates_removed", 0) + flow.get("after_dedup", 0),
        "after_dedup_eq_included_plus_excluded_plus_pending":
            flow.get("after_dedup") == flow.get("included", 0)
            + flow.get("excluded", 0) + flow.get("pending", 0),
    }
    checks.append({"check": "conservation_equations_hold",
                   "pass": bool(flow) and all(cons.values()),
                   "detail": cons})
    decisions = result.get("decisions", [])
    exc_no_reason = [d["id"] for d in decisions
                     if d["decision"] == "exclude" and not d.get("reason_code")]
    checks.append({"check": "every_exclusion_has_reason_code",
                   "pass": not exc_no_reason, "detail": exc_no_reason})
    pen_no_factor = [d["id"] for d in decisions
                     if d["decision"] == "borderline" and not d.get("deciding_factor")]
    checks.append({"check": "every_pending_names_deciding_factor",
                   "pass": not pen_no_factor, "detail": pen_no_factor})
    # coverage: decisions + dropped duplicates + unprocessable == identified
    dropped = result.get("dedup_report", {}).get("dropped_ids", [])
    unproc = result.get("unprocessable_records", [])
    covered = len(decisions) + len(dropped) + len(unproc)
    checks.append({"check": "coverage_all_input_rows_accounted",
                   "pass": covered == flow.get("identified"),
                   "detail": {"covered": covered, "identified": flow.get("identified")}})
    ids = [d["id"] for d in decisions]
    checks.append({"check": "decision_ids_unique",
                   "pass": len(ids) == len(set(ids)),
                   "detail": {"n": len(ids)}})
    rank_ids = [r["id"] for r in result.get("ranking", [])]
    inc_ids = [d["id"] for d in decisions if d["decision"] == "include"]
    checks.append({"check": "ranking_covers_exactly_included",
                   "pass": sorted(rank_ids) == sorted(inc_ids),
                   "detail": {"ranking": len(rank_ids), "included": len(inc_ids)}})
    return {"passed": all(c["pass"] for c in checks), "checks": checks}

# --------------------------------------------------------------------------
# case-mode contract filling
# --------------------------------------------------------------------------

def contract_fields(case):
    oc = case.get("output_contract") if isinstance(case, dict) else None
    if isinstance(oc, dict):
        return list(oc.keys())
    if isinstance(oc, list):
        out = []
        for item in oc:
            if isinstance(item, str):
                out.append(item)
            elif isinstance(item, dict) and item.get("name"):
                out.append(item["name"])
        return out
    return []

def fill_contract(result, case):
    """Fill every output_contract field semantically; list what stays unfilled."""
    fields = contract_fields(case)
    decisions = result["decisions"]
    included = [d for d in decisions if d["decision"] == "include"]
    excluded = [d for d in decisions if d["decision"] == "exclude"]
    pending = [d for d in decisions if d["decision"] == "borderline"]
    pool = {
        "ranked": result["ranking"], "ranking": result["ranking"],
        "included": included, "retained": included, "selected": included,
        "excluded": excluded, "exclusions": excluded,
        "pending": pending, "borderline": pending, "uncertain": pending,
        "decisions": decisions, "screening": decisions,
        "flow": result["flow_counts"], "counts": result["flow_counts"],
        "prisma": result["flow_counts"],
        "dedup": result["dedup_report"], "duplicates": result["dedup_report"],
        "criteria": {"hash": result["criteria_hash"], "weights": result["weights_used"],
                     "threshold": result["threshold"],
                     "borderline_margin": result["borderline_margin"],
                     "tie_break": result["tie_break"]},
        "sensitivity": result["sensitivity"],
        "omission": result.get("omission_note", ""),
        "question": result.get("question"),
        "summary": result.get("summary", ""),
        "status": result.get("status", "completed"),
        "self_check": result.get("self_check"),
        "unprocessable": result.get("unprocessable_records", []),
    }
    filled, unfilled = {}, []
    for f in fields:
        key = f.lower()
        hit = None
        for token, value in pool.items():
            if token in key:
                hit = value
                break
        if hit is None:
            unfilled.append(f)
        else:
            filled[f] = hit
    return filled, unfilled

def build_case_result(result, case):
    flow = result["flow_counts"]
    result["summary"] = (
        f"Screened {flow['after_dedup']} deduplicated records "
        f"({flow['identified']} identified, {flow['duplicates_removed']} duplicates removed, "
        f"{flow['unprocessable']} unprocessable): {flow['included']} included, "
        f"{flow['excluded']} excluded, {flow['pending']} pending review. "
        f"Criteria hash {result['criteria_hash']}; weights {result['weights_used']}; "
        f"threshold {result['threshold']}.")
    result["omission_note"] = (
        "Coverage is limited to the candidate set supplied with the case; "
        "sources not present in the input were not searched. "
        f"{flow['unprocessable']} record(s) could not be processed (see unprocessable_records). "
        "Pending records name their deciding factor; no record was force-decided.")
    filled, unfilled = fill_contract(result, case)
    out = {"case_id": case.get("case_id") if isinstance(case, dict) else None,
           **filled}
    # computed status wins over any contract-filled status value
    out["status"] = ("completed" if not unfilled and result["self_check"]["passed"]
                     else "partial")
    # always carry the full evidence payload alongside contract fields
    for k in ("question", "criteria_hash", "weights_used", "threshold",
              "borderline_margin", "tie_break", "dedup_report",
              "unprocessable_records", "decisions", "ranking", "sensitivity",
              "flow_counts", "self_check", "summary", "omission_note"):
        out.setdefault(k, result[k])
    out["unfilled_contract_fields"] = unfilled
    out["artifacts"] = ["result.json", "ranked_records.json",
                        "excluded_records.json", "flow_counts.json",
                        "screening_ledger.md"]
    return out

# --------------------------------------------------------------------------
# markdown ledger
# --------------------------------------------------------------------------

def to_markdown(result):
    flow = result["flow_counts"]
    lines = ["# Screening ledger", "", f"**Question:** {result.get('question')}", "",
             f"Criteria hash: `{result.get('criteria_hash')}` | Weights: {result.get('weights_used')} "
             f"| Threshold: {result.get('threshold')} | Margin: {result.get('borderline_margin')}", "",
             "## Flow counts (PRISMA-style, reconciled)", ""]
    for k in ("identified", "unprocessable", "duplicates_removed", "after_dedup",
              "screened_title_abstract", "included", "excluded", "pending"):
        lines.append(f"- {k}: {flow.get(k)}")
    lines.append(f"- exclusion_reasons_by_code: {flow.get('exclusion_reasons_by_code')}")
    lines.append(f"- exclusion_reasons_by_rule: {flow.get('exclusion_reasons_by_rule')}")
    lines.append(f"- pending_reasons_by_code: {flow.get('pending_reasons_by_code')}")
    lines.append(f"- conservation: {flow.get('conservation')}")
    lines += ["", "## Ranking (included)", "",
              "| Rank | ID | Score | Grade | Tier | Title |", "|---|---|---|---|---|---|"]
    for r in result["ranking"]:
        lines.append(f"| {r['rank']} | {r['id']} | {r['score']} | {r.get('relevance_grade')} "
                     f"| {r.get('tier')} | {r['title']} |")
    sens = result.get("sensitivity", {})
    lines += ["", "## Sensitivity", "",
              f"Unstable under ±0.15 relevance-weight perturbation: {sens.get('unstable_ids')}"]
    lines += ["", "## Per-record decisions", ""]
    for d in result["decisions"]:
        lines.append(f"### {d['id']} — {d['decision']} ({d.get('reason_code')}) / "
                     f"tier {d.get('tier')} / grade {d.get('relevance_grade')} (score {d['score']})")
        lines.append(f"- Title: {d['title']}")
        lines.append(f"- Deciding factor: {d['deciding_factor']}")
        if d.get("stage2"):
            lines.append(f"- Stage 2: {d['stage2']}")
        lines.append(f"- Rules: include {d['include_rules_matched']} / exclude {d['exclude_rules_matched']}")
        lines.append(f"- Breakdown (weighted): {d['score_breakdown']['weighted']}")
        if d.get("flip_analysis"):
            lines.append(f"- Flip analysis: delta {d['flip_analysis']['delta_to_threshold']}, "
                         f"cheapest flip: {d['flip_analysis']['cheapest_flip']}")
        if d["versions_merged"]:
            lines.append(f"- Merged versions: {d['versions_merged']}")
        lines.append("")
    if result.get("unprocessable_records"):
        lines += ["## Unprocessable records", ""]
        for u in result["unprocessable_records"]:
            lines.append(f"- {u}")
    return "\n".join(lines)

# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------

def _load_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)

def run_case_mode(args):
    opts = {}
    it = iter(args)
    for a in it:
        if a.startswith("--"):
            opts[a[2:].replace("-", "_")] = next(it, None)
    out_dir = opts.get("out_dir") or "/app/output"
    os.makedirs(out_dir, exist_ok=True)
    case = {}
    if opts.get("case") and os.path.exists(opts["case"]):
        case = _load_json(opts["case"])
    try:
        records = _load_json(opts["records"])
        criteria = _load_json(opts["criteria"])
        result = screen_and_rank(records, criteria)
        final = build_case_result(result, case)
    except Exception as e:  # fallback: field-complete partial, never empty output
        final = {"case_id": case.get("case_id") if isinstance(case, dict) else None,
                 "status": "partial",
                 "summary": f"Screening run failed before completion: {type(e).__name__}: {e}",
                 "error": f"{type(e).__name__}: {e}",
                 "ranking": [], "decisions": [], "flow_counts": {},
                 "unfilled_contract_fields": contract_fields(case),
                 "artifacts": ["result.json"]}
        with open(os.path.join(out_dir, "result.json"), "w", encoding="utf-8") as f:
            json.dump(final, f, ensure_ascii=False, indent=2)
        print(f"SELF_CHECK: FAIL (fallback partial written: {e})")
        return 1
    with open(os.path.join(out_dir, "result.json"), "w", encoding="utf-8") as f:
        json.dump(final, f, ensure_ascii=False, indent=2)
    with open(os.path.join(out_dir, "ranked_records.json"), "w", encoding="utf-8") as f:
        json.dump(final["ranking"], f, ensure_ascii=False, indent=2)
    excluded = [d for d in final["decisions"] if d["decision"] == "exclude"]
    with open(os.path.join(out_dir, "excluded_records.json"), "w", encoding="utf-8") as f:
        json.dump(excluded, f, ensure_ascii=False, indent=2)
    with open(os.path.join(out_dir, "flow_counts.json"), "w", encoding="utf-8") as f:
        json.dump(final["flow_counts"], f, ensure_ascii=False, indent=2)
    with open(os.path.join(out_dir, "screening_ledger.md"), "w", encoding="utf-8") as f:
        f.write(to_markdown(final))
    sc = final["self_check"]["passed"]
    print(json.dumps(final["flow_counts"], ensure_ascii=False))
    print("ranking:", [(r["rank"], r["id"], r["score"]) for r in final["ranking"]])
    print(f"SELF_CHECK: {'PASS' if sc else 'FAIL'} status={final['status']} "
          f"unfilled_contract_fields={final['unfilled_contract_fields']}")
    return 0 if sc else 1

def verify_mode(path):
    result = _load_json(path)
    # rebuild a self-check from the stored payload
    probe = {"flow_counts": result.get("flow_counts", {}),
             "decisions": result.get("decisions", []),
             "ranking": result.get("ranking", []),
             "dedup_report": result.get("dedup_report", {}),
             "unprocessable_records": result.get("unprocessable_records", [])}
    sc = self_check(probe)
    contract_ok = "case_id" in result
    for c in sc["checks"]:
        print(f"{'PASS' if c['pass'] else 'FAIL'} {c['check']}: {c['detail']}")
    print(f"{'PASS' if contract_ok else 'FAIL'} case_id_present")
    ok = sc["passed"] and contract_ok
    print(f"VERIFY: {'PASS' if ok else 'FAIL'}")
    return 0 if ok else 1

def main(argv):
    if len(argv) >= 2 and argv[1] == "run":
        return run_case_mode(argv[2:])
    if len(argv) >= 3 and argv[1] == "verify":
        return verify_mode(argv[2])
    if len(argv) < 3:
        print(__doc__)
        return 2
    records = _load_json(argv[1])
    criteria = _load_json(argv[2])
    result = screen_and_rank(records, criteria)
    out, md = "screening_result.json", None
    args = argv[3:]
    while args:
        if args[0] == "--out":
            out = args[1]; args = args[2:]
        elif args[0] == "--md":
            md = args[1]; args = args[2:]
        else:
            args = args[1:]
    with open(out, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)
    if md:
        with open(md, "w", encoding="utf-8") as f:
            f.write(to_markdown(result))
    print(json.dumps(result["flow_counts"], ensure_ascii=False))
    print("ranking:", [(r["rank"], r["id"], r["score"]) for r in result["ranking"]])
    print(f"SELF_CHECK: {'PASS' if result['self_check']['passed'] else 'FAIL'}")
    return 0 if result["self_check"]["passed"] else 1

if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
