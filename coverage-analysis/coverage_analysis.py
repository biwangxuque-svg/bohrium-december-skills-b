#!/usr/bin/env python3
"""Coverage & omission analysis for literature searches.

Computes, from per-source result sets and a frozen reference (seed) set:
per-source and combined seed recall, per-seed hit status with match tier,
unique contributions, pairwise overlap matrix, missed-seed list with
evidence-based cause classification, marginal-yield / saturation curve,
query-block diagnostics, citation-chasing yield, two-source
capture-recapture estimates (with assumptions), and a remediation plan
ranked by known-seed yield.

Standard library only. Deterministic: same input -> same output.

Usage:
  python3 coverage_analysis.py INPUT.json --out result.json --md report.md
  python3 coverage_analysis.py --sources sources.json --seeds seeds.json \
      --out result.json --md report.md

Combined INPUT.json schema (all sections except sources+reference_set
are optional):
{
  "case_id": "string",
  "reference_set": {
    "version": "v1-frozen", "source": "where the seeds came from",
    "items": [{"id": "S01", "doi": "...", "title": "...",
               "first_author": "Smith J", "year": 2021,
               "language": "en", "status": "eligible|retracted|unavailable",
               "inclusion_reason": "...", "indexed_in": ["PubMed"],
               "keywords": ["..."], "controlled_terms": ["..."],
               "term_locations": ["title","abstract","keywords"]}]
  },
  "sources": [{"name": "PubMed", "date_range": [2015, 2026],
               "languages": ["en"], "fields_searched": ["title","abstract"],
               "records": [{"id": "...", "doi": "...", "title": "...",
                            "first_author": "...", "year": 2020}]}],
  "queries": [{"id": "Q1", "source": "PubMed",
               "concept_blocks": {"population": ["..."], "intervention": ["..."]},
               "controlled_terms": ["..."], "exclusions": ["..."],
               "hits": ["record-id", ...]}],
  "citation_chasing": {"backward": ["id", ...], "forward": ["id", ...]},
  "source_order": ["PubMed", "Embase"]
}

Simple form also accepted: {"sources": {"A": ["id1", ...]},
"seeds": ["S01", ...]} with plain ID strings.
"""

import argparse
import hashlib
import itertools
import json
import math
import re
import sys
import unicodedata

VERSION = "1.0.0"
TITLE_JACCARD_HIT = 0.90       # title+author+year approximate hit
TITLE_JACCARD_CANDIDATE = 0.97  # title-only candidate -> adjudication queue


# --------------------------------------------------------------------------
# Normalization helpers
# --------------------------------------------------------------------------

def norm_doi(doi):
    if not doi:
        return ""
    d = str(doi).strip().lower()
    for prefix in ("https://doi.org/", "http://doi.org/", "doi.org/", "doi:"):
        if d.startswith(prefix):
            d = d[len(prefix):]
    return d.strip().strip(".,;)")


def norm_text(text):
    if not text:
        return ""
    t = unicodedata.normalize("NFKD", str(text))
    t = "".join(c for c in t if not unicodedata.combining(c))
    t = t.lower()
    t = re.sub(r"[^a-z0-9]+", " ", t)
    return re.sub(r"\s+", " ", t).strip()


def title_tokens(title):
    return set(norm_text(title).split())


def jaccard(a, b):
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def surname(first_author):
    if not first_author:
        return ""
    parts = norm_text(first_author).split()
    return parts[0] if parts else ""


def as_record(item, source_name, idx):
    """Coerce a plain ID string or dict into a record dict."""
    if isinstance(item, str):
        return {"id": item, "doi": "", "title": "", "first_author": "",
                "year": None, "_source": source_name, "_idx": idx}
    rec = dict(item)
    rec.setdefault("id", f"{source_name}#{idx}")
    rec.setdefault("doi", "")
    rec.setdefault("title", "")
    rec.setdefault("first_author", "")
    rec.setdefault("year", None)
    rec["_source"] = source_name
    rec["_idx"] = idx
    return rec


# --------------------------------------------------------------------------
# Matching
# --------------------------------------------------------------------------

def match_seed_to_record(seed, rec):
    """Return (tier, score) or (None, best_title_jaccard).

    Tiers: exact_id, exact_doi, approx_title_author_year (counted hits);
    candidate_title_only (adjudication queue, NOT counted as hit).
    """
    if seed.get("id") and rec.get("id") and str(seed["id"]) == str(rec["id"]):
        return "exact_id", 1.0
    sd, rd = norm_doi(seed.get("doi")), norm_doi(rec.get("doi"))
    if sd and rd and sd == rd:
        return "exact_doi", 1.0
    st, rt = title_tokens(seed.get("title")), title_tokens(rec.get("title"))
    jac = jaccard(st, rt)
    if jac >= TITLE_JACCARD_HIT:
        same_author = surname(seed.get("first_author")) and \
            surname(seed.get("first_author")) == surname(rec.get("first_author"))
        sy, ry = seed.get("year"), rec.get("year")
        year_ok = (sy is not None and ry is not None and abs(int(sy) - int(ry)) <= 1)
        if same_author and year_ok:
            return "approx_title_author_year", jac
        if jac >= TITLE_JACCARD_CANDIDATE:
            return "candidate_title_only", jac
    return None, jac


HIT_TIERS = ("exact_id", "exact_doi", "approx_title_author_year")


# --------------------------------------------------------------------------
# Miss-cause classification (evidence-gated)
# --------------------------------------------------------------------------

def classify_miss(seed, sources_meta, queries, near_candidates):
    """Assign cause codes ONLY where the input carries the evidence.

    Returns (primary_code, [all_codes], [evidence strings],
    [evidence still needed]).
    """
    codes, evidence, needed = [], [], []
    year, lang = seed.get("year"), (seed.get("language") or "").lower()
    indexed_in = seed.get("indexed_in")
    searched_names = [s["name"] for s in sources_meta]

    # M4 date window: year outside every source's date_range that has one
    ranges = [(s["name"], s["date_range"]) for s in sources_meta if s.get("date_range")]
    if year is not None and ranges:
        outside = [n for n, (lo, hi) in ranges if not (lo <= int(year) <= hi)]
        if len(outside) == len(ranges):
            codes.append("M4_date_window")
            evidence.append(
                f"seed year {year} outside date_range of all sources {ranges}")
    elif year is None:
        needed.append("seed publication year (to test date-window cause)")

    # M5 language limit
    lang_sets = [(s["name"], [x.lower() for x in s.get("languages") or []])
                 for s in sources_meta if s.get("languages")]
    if lang and lang_sets:
        if all(lang not in ls for _, ls in lang_sets):
            codes.append("M5_language_limit")
            evidence.append(f"seed language '{lang}' excluded by all source language limits {lang_sets}")
    elif not lang:
        needed.append("seed language (to test language-limit cause)")

    # M6 source not indexed
    if indexed_in is not None:
        if not set(indexed_in) & set(searched_names):
            codes.append("M6_source_not_indexed")
            evidence.append(f"seed indexed_in={indexed_in}, none of searched sources {searched_names}")
    else:
        needed.append("seed indexed_in / journal coverage (to test source-gap cause)")

    # M1 terminology gap / M2 controlled vocabulary / M8 query logic
    seed_kw = [norm_text(k) for k in seed.get("keywords") or []]
    seed_ct = [norm_text(c) for c in seed.get("controlled_terms") or []]
    if queries:
        all_block_terms = set()
        all_ct = set()
        all_excl = set()
        for q in queries:
            for terms in (q.get("concept_blocks") or {}).values():
                all_block_terms.update(norm_text(t) for t in terms)
            all_ct.update(norm_text(t) for t in q.get("controlled_terms") or [])
            all_excl.update(norm_text(t) for t in q.get("exclusions") or [])
        if seed_kw and all_block_terms:
            missing = [k for k in seed_kw if k and k not in all_block_terms]
            if len(missing) == len([k for k in seed_kw if k]):
                codes.append("M1_terminology_gap")
                evidence.append(f"none of seed keywords {seed.get('keywords')} appear in any query concept block")
            elif missing:
                codes.append("M1_terminology_gap")
                evidence.append(f"seed keywords absent from query blocks: {missing} (partial)")
        elif not seed_kw:
            needed.append("seed title/abstract keywords (to test terminology cause)")
        if seed_ct and all_ct and not (set(seed_ct) & all_ct):
            codes.append("M2_controlled_vocabulary_gap")
            evidence.append(f"seed controlled terms {seed.get('controlled_terms')} absent from query controlled terms")
        if seed_kw and all_excl and (set(seed_kw) & all_excl):
            codes.append("M8_query_logic")
            evidence.append(f"seed keywords match query exclusion terms: {sorted(set(seed_kw) & all_excl)}")

    # M3 field restriction
    locs = seed.get("term_locations")
    fields = set()
    for s in sources_meta:
        fields.update(s.get("fields_searched") or [])
    if locs and fields:
        if not (set(locs) & fields):
            codes.append("M3_field_restriction")
            evidence.append(f"seed matching terms located only in {locs}; sources searched fields {sorted(fields)}")
    elif not locs:
        needed.append("where seed's matching terms occur (title/abstract/keywords/fulltext)")

    # M7 identifier anomaly: a near candidate exists but did not pass hit rules
    if near_candidates:
        codes.append("M7_identifier_anomaly")
        best = near_candidates[0]
        evidence.append(
            f"near-match candidate {best['record_id']} in {best['source']} "
            f"(title Jaccard {best['title_jaccard']:.3f}, tier {best['tier']}) "
            "failed hit rules — check DOI/title/author/year variants")

    if not codes:
        codes.append("M10_unclassified_needs_evidence")
    # Primary cause: structural exclusions first (they fully explain the miss),
    # then query-side causes, then identifier anomaly.
    priority = ["M4_date_window", "M5_language_limit", "M6_source_not_indexed",
                "M8_query_logic", "M3_field_restriction", "M1_terminology_gap",
                "M2_controlled_vocabulary_gap", "M7_identifier_anomaly",
                "M10_unclassified_needs_evidence"]
    primary = next(c for c in priority if c in codes)
    return primary, codes, evidence, needed


REMEDIATION_BY_CAUSE = {
    "M1_terminology_gap": "Add the missed seeds' own synonyms/abbreviations to the concept block that lost them; re-run and count NEW seed hits only.",
    "M2_controlled_vocabulary_gap": "Add the controlled-vocabulary terms (MeSH/Emtree etc.) carried by missed seeds; check explosion/narrower terms.",
    "M3_field_restriction": "Broaden searched fields (add keywords/full text where the database allows) or add a field-specific supplementary query.",
    "M4_date_window": "Widen or remove the date limit; if the window is a protocol constraint, report the excluded seeds as out-of-scope by design, not as search failures.",
    "M5_language_limit": "Drop the language limit or add a language-specific supplementary search; report language-excluded seeds separately.",
    "M6_source_not_indexed": "Add a source that indexes these items (check journal coverage lists), or retrieve via citation chasing / publisher site and log it as supplementary retrieval.",
    "M7_identifier_anomaly": "Adjudicate near-match candidates manually; fix identifier variants (DOI typos, title changes, preprint/published pairs) in the reference set and re-match.",
    "M8_query_logic": "Review NOT/AND logic: the exclusion or an over-narrow AND block is removing relevant items; test the block by ablation.",
    "M10_unclassified_needs_evidence": "Collect the listed missing evidence first (year, language, indexing, term locations); do not guess a cause.",
}


# --------------------------------------------------------------------------
# Capture-recapture
# --------------------------------------------------------------------------

def capture_recapture(n1, n2, m, observed_union):
    """Chapman estimator with Seber variance. Returns dict or not-estimable."""
    if m == 0:
        return {"estimable": False,
                "reason": "zero overlap between the two lists; estimator undefined"}
    n_chapman = ((n1 + 1) * (n2 + 1) / (m + 1)) - 1
    var = ((n1 + 1) * (n2 + 1) * (n1 - m) * (n2 - m)) / (((m + 1) ** 2) * (m + 2))
    se = math.sqrt(var)
    lo = max(observed_union, n_chapman - 1.96 * se)
    hi = n_chapman + 1.96 * se
    return {
        "estimable": True,
        "n1": n1, "n2": n2, "overlap_m": m, "observed_union": observed_union,
        "estimated_total_chapman": round(n_chapman, 1),
        "estimated_unseen": round(n_chapman - observed_union, 1),
        "se": round(se, 1),
        "ci95_approx": [round(lo, 1), round(hi, 1)],
    }


CR_ASSUMPTIONS = [
    "Closed population: the universe of retrievable records does not change between the two captures.",
    "Independence: being captured by source A does not change the probability of capture by source B. Bibliographic databases usually violate this (shared journal coverage and indexing create positive dependence), which biases the estimate DOWNWARD (total underestimated).",
    "Equal catchability: every record has the same capture probability within a source. Records differ (language, journal prestige, indexing lag), so treat the estimate as a rough bound, not a count.",
    "Perfect matching: overlaps are identified without error; identifier variants that fail matching inflate the estimate.",
    "The estimate concerns records retrievable by this kind of search, not 'all relevant papers in the world'. For the relevant-population version, both lists must first be relevance-filtered by the same criteria.",
]


# --------------------------------------------------------------------------
# Main analysis
# --------------------------------------------------------------------------

def load_input(args):
    if args.sources and args.seeds:
        with open(args.sources, encoding="utf-8") as f:
            sources_raw = json.load(f)
        with open(args.seeds, encoding="utf-8") as f:
            seeds_raw = json.load(f)
        data = {"sources": sources_raw, "reference_set": seeds_raw}
        digest_src = json.dumps(data, sort_keys=True).encode()
    else:
        with open(args.input, encoding="utf-8") as f:
            raw = f.read()
        data = json.loads(raw)
        digest_src = raw.encode()
    return data, hashlib.sha256(digest_src).hexdigest()


def normalize_input(data):
    # sources: list of dicts, or {name: [ids]}
    sources = []
    raw_sources = data.get("sources") or []
    if isinstance(raw_sources, dict):
        raw_sources = [{"name": k, "records": v} for k, v in raw_sources.items()]
    for s in raw_sources:
        name = s.get("name") or "source"
        records = [as_record(r, name, i) for i, r in enumerate(s.get("records") or [])]
        sources.append({
            "name": name,
            "date_range": s.get("date_range"),
            "languages": s.get("languages"),
            "fields_searched": s.get("fields_searched"),
            "records": records,
        })
    # reference set: {"items": [...]}, plain list, or {"seeds": [...]}
    ref = data.get("reference_set") or data.get("seeds") or []
    if isinstance(ref, dict):
        items = ref.get("items") or ref.get("seeds") or []
        ref_meta = {"version": ref.get("version", "unspecified"),
                    "source": ref.get("source", "unspecified")}
    else:
        items, ref_meta = ref, {"version": "unspecified", "source": "unspecified"}
    seeds = []
    for i, it in enumerate(items):
        if isinstance(it, str):
            seeds.append({"id": it, "status": "eligible"})
        else:
            s = dict(it)
            s.setdefault("id", f"seed#{i}")
            s.setdefault("status", "eligible")
            seeds.append(s)
    return sources, seeds, ref_meta


def dedupe_seeds(seeds):
    """Deduplicate reference items by normalized DOI, then exact ID."""
    seen, kept, dupes = {}, [], []
    for s in seeds:
        key = norm_doi(s.get("doi")) or f"id:{s.get('id')}"
        if key in seen:
            dupes.append({"id": s.get("id"), "duplicate_of": seen[key],
                          "key": key})
        else:
            seen[key] = s.get("id")
            kept.append(s)
    return kept, dupes


def dedupe_records_across_sources(sources):
    """Cluster records across sources (for overlap / capture-recapture).

    Cluster key: normalized DOI if present, else record ID, else
    normalized title. Returns per-source sets of cluster keys and a
    key -> representative map.
    """
    per_source_keys = {}
    rep = {}
    for s in sources:
        keys = set()
        for rec in s["records"]:
            doi = norm_doi(rec.get("doi"))
            if doi:
                key = f"doi:{doi}"
            elif rec.get("title"):
                key = f"title:{norm_text(rec['title'])}"
            else:
                key = f"id:{rec['id']}"
            keys.add(key)
            rep.setdefault(key, {"id": rec["id"], "doi": rec.get("doi", ""),
                                 "title": rec.get("title", "")})
        per_source_keys[s["name"]] = keys
    return per_source_keys, rep


def analyze(data):
    sources, seeds_raw, ref_meta = normalize_input(data)
    seeds, seed_dupes = dedupe_seeds(seeds_raw)
    eligible = [s for s in seeds if s.get("status") not in ("retracted", "withdrawn")]
    ineligible = [s for s in seeds if s.get("status") in ("retracted", "withdrawn")]
    queries = data.get("queries") or []
    source_names = [s["name"] for s in sources]
    order = data.get("source_order") or source_names
    order = [n for n in order if n in source_names] + \
            [n for n in source_names if n not in order]

    # ---- per-seed matching -------------------------------------------------
    seed_status = []
    hits_by_source = {n: set() for n in source_names}   # eligible seed ids
    adjudication_queue = []
    for seed in seeds:
        per_source = {}
        best_candidates = []
        for s in sources:
            best = None
            for rec in s["records"]:
                tier, score = match_seed_to_record(seed, rec)
                if tier in HIT_TIERS:
                    if best is None or HIT_TIERS.index(tier) < HIT_TIERS.index(best[0]):
                        best = (tier, rec["id"], score)
                elif tier == "candidate_title_only":
                    best_candidates.append({
                        "seed_id": seed["id"], "source": s["name"],
                        "record_id": rec["id"], "tier": tier,
                        "title_jaccard": round(score, 3),
                        "reason": "title near-identical but author/year rule failed; manual adjudication required"})
                elif score >= 0.6:
                    best_candidates.append({
                        "seed_id": seed["id"], "source": s["name"],
                        "record_id": rec["id"], "tier": "near_miss",
                        "title_jaccard": round(score, 3),
                        "reason": "title similarity below hit threshold"})
            if best:
                per_source[s["name"]] = {"tier": best[0], "record_id": best[1],
                                         "score": round(best[2], 3)}
                if seed in eligible:
                    hits_by_source[s["name"]].add(seed["id"])
        best_candidates.sort(key=lambda c: -c["title_jaccard"])
        is_hit = bool(per_source)
        entry = {
            "seed_id": seed["id"],
            "doi": seed.get("doi", ""),
            "title": seed.get("title", ""),
            "status_in_reference_set": seed.get("status"),
            "in_eligible_denominator": seed in eligible,
            "hit": is_hit,
            "matched_in": per_source,
        }
        if not is_hit and seed in eligible:
            primary, codes, evidence, needed = classify_miss(
                seed, sources, queries, best_candidates[:3])
            entry["miss_diagnosis"] = {
                "primary_cause": primary, "causes": codes,
                "evidence": evidence, "evidence_still_needed": needed,
                "near_candidates": best_candidates[:3]}
            for c in best_candidates:
                if c["tier"] == "candidate_title_only":
                    adjudication_queue.append(c)
        seed_status.append(entry)

    eligible_ids = {s["id"] for s in eligible}
    combined_hits = set().union(*hits_by_source.values()) if hits_by_source else set()
    missed_ids = sorted(eligible_ids - combined_hits)
    n_elig = len(eligible_ids)

    def recall(hit_set):
        return round(len(hit_set) / n_elig, 4) if n_elig else None

    # ---- per-source stats --------------------------------------------------
    per_source_keys, _rep = dedupe_records_across_sources(sources)
    all_keys = set().union(*per_source_keys.values()) if per_source_keys else set()
    per_source_stats = {}
    for s in sources:
        n = s["name"]
        others_keys = set().union(*[per_source_keys[o] for o in source_names if o != n]) \
            if len(source_names) > 1 else set()
        others_hits = set().union(*[hits_by_source[o] for o in source_names if o != n]) \
            if len(source_names) > 1 else set()
        per_source_stats[n] = {
            "records_returned": len(s["records"]),
            "unique_records_after_cross_source_dedup": len(per_source_keys[n]),
            "seed_hits": len(hits_by_source[n]),
            "seed_recall": recall(hits_by_source[n]),
            "unique_seed_contributions": sorted(hits_by_source[n] - others_hits),
            "unique_record_contributions": len(per_source_keys[n] - others_keys),
            "leave_one_out_seed_recall": recall(others_hits),
            "leave_one_out_loss": (round(recall(combined_hits) - recall(others_hits), 4)
                                   if n_elig else None),
        }

    # ---- overlap matrix ----------------------------------------------------
    overlap = {}
    for a, b in itertools.combinations(source_names, 2):
        inter = len(per_source_keys[a] & per_source_keys[b])
        union = len(per_source_keys[a] | per_source_keys[b])
        seed_inter = len(hits_by_source[a] & hits_by_source[b])
        overlap[f"{a} x {b}"] = {
            "record_intersection": inter,
            "record_union": union,
            "record_jaccard": round(inter / union, 4) if union else None,
            "seed_intersection": seed_inter,
        }

    # ---- saturation / marginal yield ---------------------------------------
    saturation = []
    cum_seeds, cum_keys = set(), set()
    for n in order:
        new_seeds = hits_by_source[n] - cum_seeds
        new_keys = per_source_keys[n] - cum_keys
        cum_seeds |= hits_by_source[n]
        cum_keys |= per_source_keys[n]
        saturation.append({
            "source_added": n,
            "new_seed_hits": len(new_seeds),
            "new_seed_ids": sorted(new_seeds),
            "new_records": len(new_keys),
            "cumulative_seed_recall": recall(cum_seeds),
            "cumulative_records": len(cum_keys),
        })

    # ---- capture-recapture -------------------------------------------------
    cr_pairs = {}
    for a, b in itertools.combinations(source_names, 2):
        n1, n2 = len(per_source_keys[a]), len(per_source_keys[b])
        m = len(per_source_keys[a] & per_source_keys[b])
        union = len(per_source_keys[a] | per_source_keys[b])
        cr_pairs[f"{a} x {b}"] = {
            "all_records": capture_recapture(n1, n2, m, union),
            "seed_hits_only_diagnostic": capture_recapture(
                len(hits_by_source[a]), len(hits_by_source[b]),
                len(hits_by_source[a] & hits_by_source[b]),
                len(hits_by_source[a] | hits_by_source[b])),
        }

    # ---- query diagnostics -------------------------------------------------
    query_diag = []
    record_id_to_seed = {}
    for entry in seed_status:
        for src, mrec in entry["matched_in"].items():
            record_id_to_seed[mrec["record_id"]] = entry["seed_id"]
    for q in queries:
        q_hits = set(q.get("hits") or [])
        q_seeds = {record_id_to_seed[h] for h in q_hits if h in record_id_to_seed}
        blocks = q.get("concept_blocks") or {}
        query_diag.append({
            "query_id": q.get("id"), "source": q.get("source"),
            "records_returned": len(q_hits),
            "seed_hits": len(q_seeds & eligible_ids),
            "seed_recall": recall(q_seeds & eligible_ids),
            "concept_blocks": {k: v for k, v in blocks.items()},
            "note": "Per-block ablation requires re-running the query with one block removed/relaxed; record each ablation's seed recall before blaming a block.",
        })

    # ---- citation chasing --------------------------------------------------
    chasing = data.get("citation_chasing") or {}
    chasing_out = {}
    if chasing:
        seed_id_set = {s["id"] for s in seeds}
        seed_dois = {norm_doi(s.get("doi")) for s in seeds if s.get("doi")}
        for direction in ("backward", "forward"):
            ids = chasing.get(direction) or []
            found = []
            for item in ids:
                rid = item if isinstance(item, str) else item.get("id", "")
                rdoi = "" if isinstance(item, str) else norm_doi(item.get("doi"))
                if rid in missed_ids or (rdoi and rdoi in seed_dois):
                    found.append(rid)
            chasing_out[direction] = {
                "candidates_examined": len(ids),
                "missed_seeds_recovered": sorted(set(found) & set(missed_ids)),
                "note": "Recovered seeds prove the database search missed retrievable items; they reduce residual omission only after being added to the candidate set with provenance 'citation chasing'.",
            }

    # ---- remediation plan (ranked by known-seed yield) ---------------------
    cause_counts = {}
    cause_seeds = {}
    for entry in seed_status:
        diag = entry.get("miss_diagnosis")
        if diag:
            c = diag["primary_cause"]
            cause_counts[c] = cause_counts.get(c, 0) + 1
            cause_seeds.setdefault(c, []).append(entry["seed_id"])
    remediation = []
    for cause, count in sorted(cause_counts.items(), key=lambda kv: -kv[1]):
        remediation.append({
            "cause": cause,
            "missed_seeds_attributed": count,
            "seed_ids": sorted(cause_seeds[cause]),
            "expected_known_seed_yield": count,
            "action": REMEDIATION_BY_CAUSE.get(cause, ""),
            "yield_note": "Yield counts known reference items only. Gain on unknown items is an extrapolation and must be reported as such after re-running.",
        })

    upper_bound_hits = len(combined_hits) + len(
        {c["seed_id"] for c in adjudication_queue} - combined_hits)

    return {
        "tool": {"name": "coverage_analysis.py", "version": VERSION},
        "case_id": data.get("case_id", "unspecified"),
        "reference_set": {
            "version": ref_meta["version"], "source": ref_meta["source"],
            "items_raw": len(seeds_raw),
            "duplicates_removed": seed_dupes,
            "items_deduped": len(seeds),
            "eligible_denominator": n_elig,
            "excluded_from_denominator": [
                {"id": s["id"], "status": s.get("status"),
                 "reason": "retracted/withdrawn items are reported but excluded from the eligible denominator"}
                for s in ineligible],
            "denominator_note": "Coverage is computed against this frozen reference set only. It is NOT coverage of all relevant literature; the reference set's own completeness is a separate, stated limitation.",
        },
        "coverage": {
            "combined_seed_hits": len(combined_hits),
            "combined_seed_recall": recall(combined_hits),
            "omission_rate_vs_reference": (round(1 - recall(combined_hits), 4)
                                           if n_elig else None),
            "recall_if_all_adjudication_candidates_confirmed": (
                round(upper_bound_hits / n_elig, 4) if n_elig else None),
            "per_source": per_source_stats,
            "total_unique_records": len(all_keys),
        },
        "seed_status": seed_status,
        "missed_seeds": missed_ids,
        "adjudication_queue": adjudication_queue,
        "overlap_matrix": overlap,
        "saturation_by_source_order": saturation,
        "capture_recapture": {
            "pairs": cr_pairs,
            "assumptions": CR_ASSUMPTIONS,
            "interpretation": "Estimates are rough bounds under violated assumptions (positive dependence between databases biases totals downward). Report the range across pairs, never a single precise total. 'seed_hits_only_diagnostic' checks the independence assumption against the known reference population; it does not estimate unknown relevant papers.",
        },
        "query_diagnostics": query_diag,
        "citation_chasing": chasing_out,
        "remediation_plan_ranked": remediation,
        "stopping_guidance": "Stop supplementary searching when a full round (new source + revised query + one citation-chasing round) adds zero new reference items AND the residual misses all carry an explained cause (out-of-scope by protocol, not indexed anywhere searched, or identifier-unresolvable). Zero new hits from re-running the same query with cosmetic synonym swaps is NOT evidence that omission fell.",
        "limitations": [
            "Recall is relative to the frozen reference set; items relevant to the question but absent from the reference set are invisible to this measurement.",
            "Approximate matches (title+author+year) can false-positive on distinct papers with similar titles; adjudication queue items are excluded from recall until confirmed.",
            "Cause classification is evidence-gated: M10 means the input lacked the metadata to diagnose, not that no cause exists.",
            "Capture-recapture totals assume independence and equal catchability, both typically violated by bibliographic databases; use as bounds only.",
        ],
    }


# --------------------------------------------------------------------------
# Markdown report
# --------------------------------------------------------------------------

def render_md(r):
    lines = []
    lines.append(f"# Coverage & omission report — case {r['case_id']}")
    lines.append("")
    ref = r["reference_set"]
    lines.append("## Reference set (denominator)")
    lines.append(f"- Version: {ref['version']} · Source: {ref['source']}")
    lines.append(f"- Items raw {ref['items_raw']} → deduped {ref['items_deduped']} "
                 f"→ eligible denominator {ref['eligible_denominator']}")
    if ref["duplicates_removed"]:
        lines.append(f"- Duplicates removed: {ref['duplicates_removed']}")
    for ex in ref["excluded_from_denominator"]:
        lines.append(f"- Excluded from denominator: {ex['id']} ({ex['status']})")
    lines.append(f"- {ref['denominator_note']}")
    cov = r["coverage"]
    lines.append("")
    lines.append("## Coverage")
    lines.append(f"- Combined seed recall: **{cov['combined_seed_hits']}/{ref['eligible_denominator']} "
                 f"= {cov['combined_seed_recall']}** · omission vs reference: {cov['omission_rate_vs_reference']}")
    lines.append(f"- If all adjudication candidates confirmed: {cov['recall_if_all_adjudication_candidates_confirmed']}")
    lines.append("")
    lines.append("| Source | Records | Seed hits | Seed recall | Unique seeds | Unique records | Leave-one-out loss |")
    lines.append("|---|---|---|---|---|---|---|")
    for name, s in cov["per_source"].items():
        lines.append(f"| {name} | {s['records_returned']} | {s['seed_hits']} | {s['seed_recall']} "
                     f"| {len(s['unique_seed_contributions'])} {s['unique_seed_contributions']} "
                     f"| {s['unique_record_contributions']} | {s['leave_one_out_loss']} |")
    lines.append("")
    lines.append("## Overlap")
    for pair, o in r["overlap_matrix"].items():
        lines.append(f"- {pair}: record intersection {o['record_intersection']}, union {o['record_union']}, "
                     f"Jaccard {o['record_jaccard']}, seed intersection {o['seed_intersection']}")
    lines.append("")
    lines.append("## Saturation (marginal yield by source order)")
    for s in r["saturation_by_source_order"]:
        lines.append(f"- + {s['source_added']}: +{s['new_seed_hits']} seeds {s['new_seed_ids']}, "
                     f"+{s['new_records']} records → cumulative recall {s['cumulative_seed_recall']}")
    lines.append("")
    lines.append("## Missed seeds and diagnoses")
    if not r["missed_seeds"]:
        lines.append("- None against this reference set.")
    for entry in r["seed_status"]:
        if entry["seed_id"] in r["missed_seeds"]:
            d = entry.get("miss_diagnosis", {})
            lines.append(f"- **{entry['seed_id']}** {entry.get('title','')} — primary cause "
                         f"`{d.get('primary_cause')}`; causes {d.get('causes')}")
            for ev in d.get("evidence", []):
                lines.append(f"  - evidence: {ev}")
            for need in d.get("evidence_still_needed", []):
                lines.append(f"  - still needed: {need}")
    if r["adjudication_queue"]:
        lines.append("")
        lines.append("## Adjudication queue (not counted as hits)")
        for c in r["adjudication_queue"]:
            lines.append(f"- seed {c['seed_id']} ↔ record {c['record_id']} in {c['source']} "
                         f"(title Jaccard {c['title_jaccard']}): {c['reason']}")
    lines.append("")
    lines.append("## Capture-recapture (bounds, not counts)")
    for pair, p in r["capture_recapture"]["pairs"].items():
        a = p["all_records"]
        if a.get("estimable"):
            lines.append(f"- {pair} (all records): n1={a['n1']}, n2={a['n2']}, m={a['overlap_m']}, "
                         f"estimated total {a['estimated_total_chapman']} (95% CI {a['ci95_approx']}), "
                         f"estimated unseen {a['estimated_unseen']}")
        else:
            lines.append(f"- {pair} (all records): not estimable — {a.get('reason')}")
    lines.append("- Assumptions: " + " ".join(r["capture_recapture"]["assumptions"]))
    lines.append(f"- {r['capture_recapture']['interpretation']}")
    if r["query_diagnostics"]:
        lines.append("")
        lines.append("## Query diagnostics")
        for q in r["query_diagnostics"]:
            lines.append(f"- {q['query_id']} ({q['source']}): {q['records_returned']} records, "
                         f"seed recall {q['seed_recall']}; blocks {q['concept_blocks']}")
    if r["citation_chasing"]:
        lines.append("")
        lines.append("## Citation chasing yield")
        for direction, c in r["citation_chasing"].items():
            lines.append(f"- {direction}: examined {c['candidates_examined']}, "
                         f"recovered missed seeds {c['missed_seeds_recovered']}")
    lines.append("")
    lines.append("## Remediation plan (ranked by known-seed yield)")
    for i, a in enumerate(r["remediation_plan_ranked"], 1):
        lines.append(f"{i}. `{a['cause']}` — {a['missed_seeds_attributed']} seeds {a['seed_ids']}: {a['action']}")
    lines.append("")
    lines.append(f"**Stopping guidance:** {r['stopping_guidance']}")
    lines.append("")
    lines.append("## Limitations")
    for lim in r["limitations"]:
        lines.append(f"- {lim}")
    lines.append("")
    return "\n".join(lines)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("input", nargs="?", help="combined input JSON")
    p.add_argument("--sources", help="per-source result sets JSON")
    p.add_argument("--seeds", help="seed/reference set JSON")
    p.add_argument("--out", help="write result JSON here")
    p.add_argument("--md", help="write Markdown report here")
    args = p.parse_args(argv)
    if not args.input and not (args.sources and args.seeds):
        p.error("provide INPUT.json or both --sources and --seeds")
    data, digest = load_input(args)
    result = analyze(data)
    result["reproducibility"] = {
        "input_sha256": digest,
        "script_version": VERSION,
        "match_thresholds": {"title_jaccard_hit": TITLE_JACCARD_HIT,
                             "title_jaccard_candidate": TITLE_JACCARD_CANDIDATE},
        "note": "Re-running this script on the same input reproduces this result exactly.",
    }
    if args.out:
        with open(args.out, "w", encoding="utf-8") as f:
            json.dump(result, f, ensure_ascii=False, indent=2)
    if args.md:
        with open(args.md, "w", encoding="utf-8") as f:
            f.write(render_md(result))
    cov = result["coverage"]
    print(json.dumps({
        "case_id": result["case_id"],
        "eligible_denominator": result["reference_set"]["eligible_denominator"],
        "combined_seed_hits": cov["combined_seed_hits"],
        "combined_seed_recall": cov["combined_seed_recall"],
        "missed_seeds": result["missed_seeds"],
        "adjudication_queue": len(result["adjudication_queue"]),
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
