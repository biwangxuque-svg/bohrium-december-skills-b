#!/usr/bin/env python3
"""Research frontier & trend analysis — driver (v2).

Computes the numbers behind every trend claim and assembles the case
deliverables: yearly volume/share/growth with slope CIs and gated
inflections, term bursts with rate CIs and signal grades, maturity
staging with stated criteria, saturation and changepoint candidates,
date-caliber and alias sensitivity, citation velocity, concentration,
per-stage representatives with rationale, gap *candidates* scored by
independence-surprise (never gap claims — those require the
exclusion-evidence procedure in SKILL.md), interval forecasts labelled
as extrapolations, a claims register anchoring every statement to
record ids, and an evidence matrix accounting for every input record
exactly once.

Subcommands:
    init    --case case.json --out-dir DIR
            Write a provisional, contract-complete result.json plus
            artifact skeletons immediately (never zero-product).
    build   --records records.json [--config config.json]
            [--case case.json] --out-dir DIR
            Full computation -> result.json, trend_tables.json,
            trend_report.md, evidence_matrix.json, claims.json.
            Any failure still writes a field-complete partial set.
    verify  --out-dir DIR [--case case.json]
            Independently recompute from the delivered files and check
            contract completeness, conservation, claim anchors, stage
            criteria, gap-claim evidence, forecast intervals, and
            status honesty. Exit 0 only if every check passes.

Legacy mode (v1 compatible):
    trend_analysis.py records.json [--config c.json]
        [--out-json trend_tables.json] [--out-md trend_report.md]

Standard library only. Deterministic: same input + same config ->
byte-identical output.
"""

import argparse
import json
import math
import os
import sys
import traceback
from collections import Counter, defaultdict

T_CRIT_95 = {1: 12.706, 2: 4.303, 3: 3.182, 4: 2.776, 5: 2.571,
             6: 2.447, 7: 2.365, 8: 2.306, 9: 2.262, 10: 2.228,
             11: 2.201, 12: 2.179, 13: 2.160, 14: 2.145, 15: 2.131,
             16: 2.120, 17: 2.110, 18: 2.101, 19: 2.093, 20: 2.086,
             21: 2.080, 22: 2.074, 23: 2.069, 24: 2.064, 25: 2.060,
             26: 2.056, 27: 2.052, 28: 2.048, 29: 2.045, 30: 2.042}


def t_crit(df):
    if df <= 0:
        return 1.96
    return T_CRIT_95.get(df, 1.96)


def wilson_ci(k, n, z=1.96):
    """Wilson score interval for a binomial proportion."""
    if n <= 0:
        return (0.0, 1.0)
    p = k / n
    denom = 1.0 + z * z / n
    center = (p + z * z / (2 * n)) / denom
    half = (z / denom) * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return (max(0.0, center - half), min(1.0, center + half))


def diff_ci_newcombe(k1, n1, k2, n2):
    """CI for p1 - p2 by Newcombe's method from Wilson bounds."""
    p1 = k1 / n1 if n1 else 0.0
    p2 = k2 / n2 if n2 else 0.0
    l1, u1 = wilson_ci(k1, n1)
    l2, u2 = wilson_ci(k2, n2)
    d = p1 - p2
    lo = d - math.sqrt((p1 - l1) ** 2 + (u2 - p2) ** 2)
    hi = d + math.sqrt((u1 - p1) ** 2 + (p2 - l2) ** 2)
    return (round(lo, 4), round(hi, 4))


def ols_slope(xs, ys):
    """OLS slope with standard error and 95% CI. Returns dict or None."""
    n = len(xs)
    if n < 3:
        return None
    xbar = sum(xs) / n
    ybar = sum(ys) / n
    sxx = sum((x - xbar) ** 2 for x in xs)
    if sxx == 0:
        return None
    sxy = sum((x - xbar) * (y - ybar) for x, y in zip(xs, ys))
    slope = sxy / sxx
    intercept = ybar - slope * xbar
    sse = sum((y - (intercept + slope * x)) ** 2 for x, y in zip(xs, ys))
    if n > 2:
        s2 = sse / (n - 2)
        se = math.sqrt(s2 / sxx) if sxx > 0 else 0.0
    else:
        s2, se = 0.0, 0.0
    tc = t_crit(n - 2)
    return {"slope": round(slope, 6), "se": round(se, 6),
            "ci95": [round(slope - tc * se, 6), round(slope + tc * se, 6)],
            "intercept": round(intercept, 6), "n_points": n,
            "residual_sd": round(math.sqrt(s2), 6),
            "xbar": xbar, "sxx": sxx}


def predict_interval(fit, x0):
    """OLS prediction interval at x0 (normal approx via t)."""
    if fit is None:
        return None
    n = fit["n_points"]
    yhat = fit["intercept"] + fit["slope"] * x0
    if n <= 2 or fit["sxx"] == 0:
        return {"year": x0, "point": round(yhat, 4), "pi95": None}
    s = fit["residual_sd"]
    se_pred = s * math.sqrt(1 + 1 / n + (x0 - fit["xbar"]) ** 2 / fit["sxx"])
    tc = t_crit(n - 2)
    return {"year": x0, "point": round(yhat, 4),
            "pi95": [round(yhat - tc * se_pred, 4),
                     round(yhat + tc * se_pred, 4)]}


# ---------------------------------------------------------------- case I/O

def load_case(path):
    """Extract case_id and output_contract field names liberally."""
    case = {"case_id": None, "contract_fields": [], "raw_keys": [],
            "research_question": None, "protocol": None}
    if not path:
        return case
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    if not isinstance(data, dict):
        return case
    case["raw_keys"] = sorted(data.keys())
    for k in ("case_id", "caseId", "id", "caseID"):
        if data.get(k) is not None:
            case["case_id"] = str(data[k])
            break

    def find_contract(obj):
        if isinstance(obj, dict):
            for k, v in obj.items():
                if k in ("output_contract", "outputContract", "contract"):
                    return v
            for v in obj.values():
                r = find_contract(v)
                if r is not None:
                    return r
        elif isinstance(obj, list):
            for v in obj:
                r = find_contract(v)
                if r is not None:
                    return r
        return None

    contract = find_contract(data)
    fields = []
    if isinstance(contract, list):
        for item in contract:
            if isinstance(item, str):
                fields.append(item)
            elif isinstance(item, dict):
                for k in ("name", "field", "key", "id"):
                    if item.get(k):
                        fields.append(str(item[k]))
                        break
    elif isinstance(contract, dict):
        fields = [str(k) for k in contract.keys()]
    case["contract_fields"] = fields
    for k in ("research_question", "question", "task", "title"):
        if isinstance(data.get(k), str) and data[k].strip():
            case["research_question"] = data[k].strip()[:500]
            break
    for k in ("protocol", "screening_protocol", "search_protocol",
              "screening", "constraints"):
        if data.get(k) is not None:
            case["protocol"] = data[k]
            break
    return case


def _norm_key(s):
    return "".join(ch for ch in str(s).lower() if ch.isalnum())


def _tokens(s):
    out, cur = [], ""
    for ch in str(s).lower():
        if ch.isalnum():
            cur += ch
        else:
            if cur:
                out.append(cur)
            cur = ""
    if cur:
        out.append(cur)
    return set(out)


FACT_ALIASES = {
    "trend": "yearly_trend", "timetrend": "yearly_trend",
    "yearlytrend": "yearly_trend", "temporaltrend": "yearly_trend",
    "trendanalysis": "trend_report_md", "trendresult": "trend_report_md",
    "trendreport": "trend_report_md", "report": "trend_report_md",
    "evolution": "topic_evolution", "topicevolution": "topic_evolution",
    "topicstages": "stages", "stages": "stages",
    "maturitystages": "stages",
    "emergingtopics": "emerging_topics", "emerging": "emerging_topics",
    "frontiers": "emerging_topics", "frontier": "emerging_topics",
    "decliningtopics": "declining_topics",
    "representatives": "representative_works",
    "representativeworks": "representative_works",
    "representativepapers": "representative_works",
    "keypapers": "representative_works",
    "gaps": "research_gaps", "researchgaps": "research_gaps",
    "gapcandidates": "gap_candidates",
    "evidencematrix": "evidence_matrix", "evidence": "evidence_matrix",
    "uncertainty": "uncertainties", "uncertainties": "uncertainties",
    "limitations": "limitations", "boundary": "limitations",
    "forecast": "forecasts", "forecasts": "forecasts",
    "prediction": "forecasts", "projections": "forecasts",
    "counterevidence": "counter_evidence",
    "coverage": "coverage", "methods": "methods",
    "methodology": "methods", "conclusions": "conclusions",
    "findings": "conclusions", "summary": "summary",
    "corpus": "corpus_summary", "corpussummary": "corpus_summary",
    "claims": "claims", "claimregister": "claims",
    "tables": "trend_tables", "trendtables": "trend_tables",
    "aliastable": "alias_table", "aliases": "alias_table",
    "researchquestion": "research_question",
    "protocol": "screening_protocol",
    "screeningprotocol": "screening_protocol",
    "sources": "sources", "sourcelocators": "sources",
    "changelog": "change_log", "status": "status",
}


def fill_contract(contract_fields, facts):
    """Fill each contract field from facts: exact -> alias -> token
    overlap -> substring. Unfilled fields get null and are listed."""
    filled, unfilled = {}, []
    fact_norm = {_norm_key(k): k for k in facts}
    for field in contract_fields:
        nf = _norm_key(field)
        key = None
        if nf in fact_norm:
            key = fact_norm[nf]
        elif nf in FACT_ALIASES and FACT_ALIASES[nf] in facts:
            key = FACT_ALIASES[nf]
        else:
            ft = _tokens(field)
            best, best_score = None, 0.0
            for fk in facts:
                kt = _tokens(fk)
                if not ft or not kt:
                    continue
                j = len(ft & kt) / len(ft | kt)
                if j > best_score:
                    best, best_score = fk, j
            if best is not None and best_score >= 0.5:
                key = best
            else:
                for fk in facts:
                    if nf and (nf in _norm_key(fk) or _norm_key(fk) in nf):
                        key = fk
                        break
        if key is not None and facts.get(key) is not None:
            filled[field] = facts[key]
        else:
            filled[field] = None
            unfilled.append(field)
    return filled, unfilled


# ---------------------------------------------------------------- records

def _coerce_year(v):
    if isinstance(v, bool):
        return None
    if isinstance(v, int):
        return v
    if isinstance(v, float) and v.is_integer():
        return int(v)
    if isinstance(v, str):
        s = v.strip()
        if s.isdigit() or (s[:1] == "-" and s[1:].isdigit()):
            return int(s)
        # tolerate "2023-05" / "2023/05/01" style leading year
        head = s[:4]
        if head.isdigit() and 1900 <= int(head) <= 2100:
            return int(head)
    return None


def _coerce_int(v, default=0):
    try:
        return int(v)
    except (TypeError, ValueError):
        try:
            return int(float(v))
        except (TypeError, ValueError):
            return default


def _as_list(v):
    if v is None:
        return []
    if isinstance(v, list):
        return [str(x).strip() for x in v if str(x).strip()]
    if isinstance(v, str):
        parts = [p.strip() for p in v.replace(";", ",").split(",")]
        return [p for p in parts if p]
    return [str(v).strip()] if str(v).strip() else []


def load_records(path):
    """Returns (clean, problems, input_count). Never raises on row-level
    defects; raises only when the file itself is unreadable."""
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    if isinstance(data, dict):
        records = data.get("records", data.get("items", []))
        if not isinstance(records, list):
            records = []
    elif isinstance(data, list):
        records = data
    else:
        records = []
    clean, problems = [], []
    for i, r in enumerate(records):
        if not isinstance(r, dict):
            problems.append({"id": f"row{i}", "problem": "non_object_row",
                             "value": str(type(r).__name__)})
            continue
        rid = str(r.get("id", r.get("record_id", f"row{i}")))
        year = _coerce_year(r.get("year", r.get("publication_year")))
        if year is None:
            problems.append({"id": rid, "problem": "missing_or_bad_year",
                             "value": r.get("year")})
            continue
        anchor = ""
        for k in ("source_anchor", "anchor", "locator", "doi", "url",
                  "source", "file"):
            if r.get(k):
                anchor = str(r[k])
                break
        clean.append({
            "id": rid, "year": year,
            "terms": [t.lower() for t in _as_list(r.get("terms",
                        r.get("topics", r.get("keywords", []))))],
            "citations": _coerce_int(r.get("citations",
                        r.get("citation_count", 0))),
            "venue": str(r.get("venue", r.get("journal", "")) or "").strip(),
            "authors": _as_list(r.get("authors", r.get("author", []))),
            "title": str(r.get("title", "") or ""),
            "date_type": str(r.get("date_type", "") or "").strip().lower(),
            "anchor": anchor,
        })
    return clean, problems, len(records)


def dedupe(records):
    """Dedupe by id, then normalized title+year. Returns (kept, merges).
    Conservation: input = kept + merged-away + rejected (rejected are
    handled in load_records)."""
    kept, merges = [], []
    seen_ids, seen_titles = {}, {}
    for r in records:
        if r["id"] in seen_ids:
            merges.append({"kept": seen_ids[r["id"]], "merged": r["id"],
                           "rule": "duplicate_id"})
            continue
        tkey = None
        if r["title"].strip():
            tkey = (_norm_key(r["title"]), r["year"])
            if tkey in seen_titles:
                merges.append({"kept": seen_titles[tkey],
                               "merged": r["id"],
                               "rule": "same_title_year"})
                continue
        seen_ids[r["id"]] = r["id"]
        if tkey:
            seen_titles[tkey] = r["id"]
        kept.append(r)
    return kept, merges


def apply_aliases(records, aliases):
    if not aliases:
        return []
    variant_to_canonical = {}
    for canonical, variants in aliases.items():
        c = str(canonical).strip().lower()
        for v in variants or []:
            variant_to_canonical[str(v).strip().lower()] = c
    log = []
    for r in records:
        merged = []
        for t in r["terms"]:
            c = variant_to_canonical.get(t, t)
            if c != t:
                log.append({"record": r["id"], "from": t, "to": c})
            if c not in merged:
                merged.append(c)
        r["terms"] = merged
    return log


# ---------------------------------------------------------------- metrics

def yearly_series(records):
    years = sorted({r["year"] for r in records})
    if not years:
        return [], {"span": [None, None], "total_records": 0,
                    "cagr": None, "candidate_inflections": [],
                    "claimed_inflections": [], "share_slope": None,
                    "count_slope": None}
    span = list(range(years[0], years[-1] + 1))
    counts = Counter(r["year"] for r in records)
    total = len(records)
    rows = []
    for y in span:
        rows.append({"year": y, "count": counts.get(y, 0),
                     "share": round(counts.get(y, 0) / total, 4) if total else 0.0})
    for i, row in enumerate(rows):
        prev = rows[i - 1]["count"] if i > 0 else None
        row["yoy"] = (round((row["count"] - prev) / prev, 4)
                      if prev else None)
    for i, row in enumerate(rows):
        window = [rows[j]["count"] for j in (i - 1, i, i + 1)
                  if 0 <= j < len(rows)]
        row["ma3"] = round(sum(window) / len(window), 2)
        row["ma3_edge"] = len(window) < 3
    # inflections: candidate = MA3 sign change; claimed additionally
    # needs persistence (>=2 later points in the new direction) and a
    # Poisson-scale magnitude gate so noise wiggles stay candidates.
    ma = [r["ma3"] for r in rows]
    cnts = [r["count"] for r in rows]
    candidates, claimed = [], []
    for i in range(1, len(ma) - 1):
        d_prev = ma[i] - ma[i - 1]
        d_next = ma[i + 1] - ma[i]
        if d_prev == 0 or d_next == 0:
            continue
        if (d_prev > 0) == (d_next > 0):
            continue
        kind = "peak" if d_prev > 0 else "trough"
        gate = max(1.0, 0.5 * math.sqrt(max(ma[i], 0.0)))
        # magnitude: 2-step MA3 movement into and out of the turn
        # (single-year MA3 diffs understate real turns by ~3x)
        lo_i = max(i - 2, 0)
        hi_i = min(i + 2, len(ma) - 1)
        move_in = abs(ma[i] - ma[lo_i])
        move_out = abs(ma[hi_i] - ma[i])
        magnitude_ok = move_in >= gate and move_out >= gate
        later = cnts[i + 1:i + 3]
        if kind == "peak":
            persists = len(later) >= 2 and sum(later) / len(later) < cnts[i]
        else:
            persists = len(later) >= 2 and sum(later) / len(later) > cnts[i]
        entry = {"year": rows[i]["year"], "kind": kind,
                 "ma3_before": ma[i - 1], "ma3_at": ma[i],
                 "ma3_after": ma[i + 1],
                 "magnitude_gate": round(gate, 2),
                 "magnitude_ok": bool(magnitude_ok),
                 "persistence_ok": bool(persists)}
        if magnitude_ok and persists:
            entry["tier"] = "claimed"
            claimed.append(entry)
        else:
            entry["tier"] = "candidate"
            reasons = []
            if not magnitude_ok:
                reasons.append("below noise-magnitude gate")
            if not persists:
                reasons.append("new direction not sustained over "
                               ">=2 later points")
            entry["candidate_reasons"] = reasons
            candidates.append(entry)
    nonzero = [r for r in rows if r["count"] > 0]
    cagr = None
    if len(nonzero) >= 2:
        n = nonzero[-1]["year"] - nonzero[0]["year"]
        if n > 0:
            cagr = round((nonzero[-1]["count"] / nonzero[0]["count"]) ** (1 / n) - 1, 4)
    xs = [r["year"] for r in rows]
    share_slope = ols_slope(xs, [r["share"] for r in rows])
    count_slope = ols_slope(xs, [float(r["count"]) for r in rows])
    summary = {"span": [span[0], span[-1]], "total_records": total,
               "cagr": cagr, "candidate_inflections": candidates,
               "claimed_inflections": claimed,
               "share_slope": share_slope, "count_slope": count_slope}
    return rows, summary


def _stage_for(recent, baseline, burst, ratio, cfg, burst_ci=None):
    """Maturity staging with base-effect guard. Emerging additionally
    requires either solid recent support (>=5) or a burst CI excluding
    zero, so a 1->3 record wobble cannot read as emergence.
    Returns (stage, flags)."""
    min_recent = cfg.get("min_recent_support", 3)
    flags = []
    low_baseline = 0 < baseline <= 3
    if low_baseline:
        flags.append("low_baseline")
    base_effect = low_baseline and recent < 5
    if base_effect:
        flags.append("base_effect_suspect")
    ci_supports = burst_ci is not None and burst_ci[0] > 0
    if (recent >= min_recent and burst > 0
            and (ratio is None or ratio >= 2.0) and not base_effect
            and (recent >= 5 or ci_supports)):
        return "emerging", flags
    if burst > 0.01:
        return "growing", flags
    if burst < -0.01:
        return "declining", flags
    return "mature/stable", flags


def _signal_grade(burst_ci, recent, n_venues, n_authors, slope=None,
                  burst=0.0):
    ci_excludes_zero = burst_ci is not None and (burst_ci[0] > 0 or burst_ci[1] < 0)
    slope_confirms = False
    if slope and slope.get("ci95"):
        lo, hi = slope["ci95"]
        if burst > 0 and lo > 0:
            slope_confirms = True
        if burst < 0 and hi < 0:
            slope_confirms = True
    diversity = n_venues if n_venues else n_authors
    if ci_excludes_zero and recent >= 5 and diversity >= 2:
        return "strong"
    if ci_excludes_zero or slope_confirms:
        return "moderate"
    return "weak"


def term_stats(records, cfg, small_n=False):
    years = sorted({r["year"] for r in records})
    if not years:
        return [], [], {"recent_window": None, "baseline_window": None,
                        "records_recent": 0, "records_baseline": 0,
                        "recent_years": cfg.get("recent_years", 3),
                        "baseline_years": 0}
    last = years[-1]
    recent_years = cfg.get("recent_years", 3)
    recent_start = last - recent_years + 1
    baseline_years_list = [y for y in years if y < recent_start]
    n_recent = sum(1 for r in records if r["year"] >= recent_start)
    n_baseline = sum(1 for r in records if r["year"] < recent_start)
    year_totals = Counter(r["year"] for r in records)

    per_term = defaultdict(lambda: {"total": 0, "recent": 0, "baseline": 0,
                                    "first_year": None, "last_year": None,
                                    "by_year": Counter(), "citations": 0,
                                    "venues": Counter(), "authors": Counter(),
                                    "recent_ids": [], "baseline_ids": [],
                                    "all_ids": []})
    for r in records:
        for t in set(r["terms"]):
            s = per_term[t]
            s["total"] += 1
            s["by_year"][r["year"]] += 1
            s["citations"] += r["citations"]
            if r["venue"]:
                s["venues"][r["venue"]] += 1
            for a in r["authors"]:
                s["authors"][a] += 1
            s["all_ids"].append(r["id"])
            if r["year"] >= recent_start:
                s["recent"] += 1
                s["recent_ids"].append(r["id"])
            else:
                s["baseline"] += 1
                s["baseline_ids"].append(r["id"])
            s["first_year"] = r["year"] if s["first_year"] is None else min(s["first_year"], r["year"])
            s["last_year"] = r["year"] if s["last_year"] is None else max(s["last_year"], r["year"])

    min_support = 2 if small_n else cfg.get("min_term_support", 5)
    span_years = list(range(years[0], years[-1] + 1))
    rows, insufficient = [], []
    for term, s in per_term.items():
        if s["total"] < min_support:
            insufficient.append({"term": term, "total": s["total"],
                                 "first_year": s["first_year"],
                                 "last_year": s["last_year"],
                                 "record_ids": sorted(s["all_ids"])})
            continue
        recent_rate = s["recent"] / n_recent if n_recent else 0.0
        baseline_rate = s["baseline"] / n_baseline if n_baseline else 0.0
        burst = round(recent_rate - baseline_rate, 4)
        burst_ci = diff_ci_newcombe(s["recent"], n_recent,
                                    s["baseline"], n_baseline)
        ratio = (round(recent_rate / baseline_rate, 3)
                 if baseline_rate > 0 else None)
        stage, flags = _stage_for(s["recent"], s["baseline"], burst,
                                  ratio, cfg, burst_ci=burst_ci)
        # yearly share slope
        shares = [(s["by_year"].get(y, 0) / year_totals[y])
                  if year_totals.get(y) else 0.0 for y in span_years]
        slope = ols_slope(span_years, shares)
        # saturation: tail-window share slope decays to <=25% of the
        # overall slope (or <=0) while share sits near its peak
        saturation = False
        if len(span_years) >= 7 and slope and slope["slope"] > 0:
            tail_years = span_years[-4:]
            tail = ols_slope(tail_years, shares[-4:])
            if tail and tail["slope"] <= 0.25 * slope["slope"]:
                if sum(shares[-4:]) / 4 >= 0.85 * max(shares):
                    saturation = True
        # changepoint: best single split (>=2 years each side) by
        # weighted rate difference
        changepoint = None
        if len(span_years) >= 5:
            best = None
            for k in range(2, len(span_years) - 1):
                pre_years, post_years = span_years[:k], span_years[k:]
                pre_n = sum(year_totals[y] for y in pre_years)
                post_n = sum(year_totals[y] for y in post_years)
                if pre_n == 0 or post_n == 0:
                    continue
                pre_c = sum(s["by_year"].get(y, 0) for y in pre_years)
                post_c = sum(s["by_year"].get(y, 0) for y in post_years)
                delta = abs(post_c / post_n - pre_c / pre_n)
                if best is None or delta > best["delta"]:
                    best = {"split_year": post_years[0],
                            "rate_before": round(pre_c / pre_n, 4),
                            "rate_after": round(post_c / post_n, 4),
                            "delta": round(delta, 4),
                            "tier": "candidate"}
            changepoint = best
        n_venues = len(s["venues"])
        n_authors = len(s["authors"])
        grade = _signal_grade(burst_ci, s["recent"], n_venues, n_authors,
                              slope=slope, burst=burst)
        if small_n and grade == "strong":
            grade = "moderate"
        # share-vs-absolute divergence
        divergence = None
        recent_abs = s["recent"] / max(recent_years, 1)
        baseline_abs = s["baseline"] / max(len(baseline_years_list), 1)
        if burst < -0.01 and recent_abs > baseline_abs:
            divergence = "share_declining_absolute_rising"
        elif burst > 0.01 and recent_abs < baseline_abs:
            divergence = "share_rising_absolute_falling"
        rows.append({
            "term": term, "total": s["total"],
            "recent_count": s["recent"], "baseline_count": s["baseline"],
            "recent_rate": round(recent_rate, 4),
            "baseline_rate": round(baseline_rate, 4),
            "recent_rate_ci95": [round(x, 4) for x in
                                 wilson_ci(s["recent"], n_recent)],
            "baseline_rate_ci95": [round(x, 4) for x in
                                   wilson_ci(s["baseline"], n_baseline)],
            "burst": burst, "burst_ci95": list(burst_ci),
            "rate_ratio": ratio,
            "share_slope": slope,
            "first_year": s["first_year"], "last_year": s["last_year"],
            "by_year": {str(y): s["by_year"].get(y, 0) for y in span_years},
            "stage": stage, "flags": flags, "signal_grade": grade,
            "saturation_plateau": saturation,
            "changepoint": changepoint,
            "divergence": divergence,
            "distinct_venues": n_venues, "distinct_authors": n_authors,
            "anchors_recent": sorted(s["recent_ids"])[:10],
            "anchors_baseline": sorted(s["baseline_ids"])[:10],
            "statistical_basis": ("descriptive_only" if small_n
                                  else "inferential"),
        })
    rows.sort(key=lambda r: (-r["burst"], r["term"]))
    insufficient.sort(key=lambda r: (-r["total"], r["term"]))
    windows = {"recent_window": [recent_start, last],
               "baseline_window": [years[0], recent_start - 1]
               if baseline_years_list else None,
               "records_recent": n_recent, "records_baseline": n_baseline,
               "recent_years": recent_years,
               "baseline_years": max(len(baseline_years_list), 0)}
    return rows, insufficient, windows


def citation_velocity(records, cfg):
    years = sorted({r["year"] for r in records})
    current = cfg.get("current_year", years[-1] if years else 0)
    rows = []
    for r in records:
        age = max(current - r["year"] + 1, 1)
        rows.append({"id": r["id"], "year": r["year"], "title": r["title"],
                     "citations": r["citations"], "age_years": age,
                     "velocity": round(r["citations"] / age, 3),
                     "terms": r["terms"], "anchor": r.get("anchor", "")})
    rows.sort(key=lambda x: (-x["velocity"], -x["citations"], x["id"]))
    return rows


def concentration(records, field):
    counts = Counter()
    for r in records:
        if field == "venue":
            if r["venue"]:
                counts[r["venue"]] += 1
        else:
            for a in r["authors"]:
                counts[a] += 1
    total = sum(counts.values())
    if not total:
        return {"field": field, "hhi": None, "top": [], "n_categories": 0}
    hhi = round(sum((c / total) ** 2 for c in counts.values()), 4)
    top = [{"name": n, "count": c, "share": round(c / total, 4)}
           for n, c in counts.most_common(5)]
    return {"field": field, "hhi": hhi, "top": top,
            "n_categories": len(counts), "assignments": total}


def stage_representatives(records, terms, cfg):
    years = sorted({r["year"] for r in records})
    current = cfg.get("current_year", years[-1] if years else 0)
    stage_terms = defaultdict(set)
    for t in terms:
        stage_terms[t["stage"]].add(t["term"])
    out = {}
    for stage, tset in stage_terms.items():
        pool = [r for r in records if set(r["terms"]) & tset]
        if not pool:
            continue
        for r in pool:
            age = max(current - r["year"] + 1, 1)
            r["_velocity"] = r["citations"] / age
            r["_coverage"] = len(set(r["terms"]) & tset)
        picks, seen = [], set()

        def add(r, why):
            if r["id"] in seen:
                return
            seen.add(r["id"])
            picks.append({"id": r["id"], "year": r["year"],
                          "title": r["title"],
                          "citations": r["citations"],
                          "velocity": round(r["_velocity"], 3),
                          "stage_terms_covered": sorted(set(r["terms"]) & tset),
                          "anchor": r.get("anchor", ""),
                          "rationale": why})

        by_velocity = sorted(pool, key=lambda r: (-r["_velocity"], r["id"]))
        if by_velocity:
            add(by_velocity[0], "highest citation velocity in stage")
        by_coverage = sorted(pool, key=lambda r: (-r["_coverage"],
                                                  -r["_velocity"], r["id"]))
        if by_coverage:
            add(by_coverage[0], "broadest coverage of stage terms")
        earliest = min(pool, key=lambda r: (r["year"], r["id"]))
        add(earliest, "earliest work in stage (originator candidate — "
                      "verify it introduced the method/term before "
                      "calling it a first)")
        latest = max(pool, key=lambda r: (r["year"], -r["_velocity"]))
        add(latest, "most recent work in stage (current frontier marker)")
        out[stage] = {"terms": sorted(tset), "pool_size": len(pool),
                      "representatives": picks}
    for r in records:
        r.pop("_velocity", None)
        r.pop("_coverage", None)
    # coverage check: stages present in terms but without picks
    missing = [s for s in stage_terms if s not in out]
    return out, missing


def gap_candidates(records, terms, cfg):
    """Candidates scored by independence-surprise: a pair absent despite
    high expected co-occurrence is a candidate; a pair absent with low
    expectation is expected absence, not a candidate."""
    top_n = cfg.get("top_n", 15)
    expected_min = cfg.get("gap_expected_min", 2.0)
    top_terms = [t["term"] for t in terms[:top_n]]
    term_counts = {t["term"]: t["total"] for t in terms}
    total_records = len(records)
    cooccur = Counter()
    for r in records:
        ts = sorted(set(r["terms"]) & set(top_terms))
        for i in range(len(ts)):
            for j in range(i + 1, len(ts)):
                cooccur[(ts[i], ts[j])] += 1
    never, expected_absent = [], 0
    for i in range(len(top_terms)):
        for j in range(i + 1, len(top_terms)):
            a, b = top_terms[i], top_terms[j]
            pair = tuple(sorted((a, b)))
            observed = cooccur.get(pair, 0)
            expected = (term_counts[a] * term_counts[b] / total_records
                        if total_records else 0.0)
            if observed == 0 and expected >= expected_min:
                never.append({
                    "pair": [a, b], "cooccurrences": 0,
                    "expected_under_independence": round(expected, 2),
                    "surprise_score": round(expected, 2),
                    "kind": "unexplored_intersection_candidate",
                    "exclusion_evidence_required": {
                        "search_sources": None, "query": None,
                        "search_date": None, "near_misses": None,
                        "claim_boundary": None}})
            elif observed == 0:
                expected_absent += 1
    never.sort(key=lambda x: -x["surprise_score"])
    abandoned = []
    years = sorted({r["year"] for r in records})
    last = years[-1] if years else 0
    for t in terms:
        if (t["total"] >= cfg.get("min_term_support", 5)
                and t["last_year"] <= last - 3):
            abandoned.append({
                "term": t["term"], "last_year": t["last_year"],
                "total": t["total"], "kind": "abandoned_topic_candidate",
                "exclusion_evidence_required": {
                    "search_sources": None, "query": None,
                    "search_date": None, "near_misses": None,
                    "claim_boundary": None,
                    "solved_refuted_or_superseded": None}})
    return {"unexplored_intersections": never[:20],
            "abandoned_topics": abandoned,
            "expected_absent_pairs_excluded": expected_absent,
            "note": "Candidates only — a candidate becomes a gap claim "
                    "only with documented exclusion evidence (search "
                    "that would have found the work, near-misses and "
                    "why they do not fill the gap, claim boundary). "
                    "Pairs absent with low independence expectation are "
                    "expected absence and are not candidates."}


def caliber_sensitivity(records, cfg, base_terms):
    """Recompute stages shifting online/preprint records +1 year
    (issue-date proxy). Reports terms whose stage flips."""
    shifted_types = {"online", "preprint", "online-first", "epub"}
    n_shifted = sum(1 for r in records
                    if r.get("date_type") in shifted_types)
    if n_shifted == 0:
        return {"computable": False,
                "reason": "no records carry date_type online/preprint; "
                          "caliber sensitivity cannot be computed from "
                          "the materials — treat recent-edge timing as "
                          "caliber-dependent and say so",
                "records_shifted": 0, "stage_flips": []}
    import copy
    shifted = copy.deepcopy(records)
    for r in shifted:
        if r.get("date_type") in shifted_types:
            r["year"] += 1
    alt_terms, _, _ = term_stats(shifted, cfg)
    alt_stage = {t["term"]: t["stage"] for t in alt_terms}
    flips = []
    for t in base_terms:
        alt = alt_stage.get(t["term"])
        if alt and alt != t["stage"]:
            flips.append({"term": t["term"], "stage_base": t["stage"],
                          "stage_shifted": alt})
    return {"computable": True, "records_shifted": n_shifted,
            "shift": "online/preprint +1 year (issue-date proxy)",
            "stage_flips": flips}


def alias_sensitivity(records_noalias, cfg, aliases, base_terms):
    """Stage each merged canonical term's variants without the merge;
    report both readings where they differ."""
    if not aliases:
        return {"merges_applied": 0, "both_ways": []}
    alt_terms, _, _ = term_stats(records_noalias, cfg)
    alt = {t["term"]: t for t in alt_terms}
    base = {t["term"]: t for t in base_terms}
    both = []
    for canonical, variants in aliases.items():
        c = str(canonical).strip().lower()
        entry = {"canonical": c,
                 "stage_merged": base.get(c, {}).get("stage"),
                 "variants_unmerged": []}
        for v in variants or []:
            vv = str(v).strip().lower()
            entry["variants_unmerged"].append(
                {"term": vv, "stage": alt.get(vv, {}).get("stage"),
                 "burst": alt.get(vv, {}).get("burst"),
                 "rate_ratio": alt.get(vv, {}).get("rate_ratio")})
        entry["canonical_unmerged"] = {
            "stage": alt.get(c, {}).get("stage"),
            "burst": alt.get(c, {}).get("burst"),
            "rate_ratio": alt.get(c, {}).get("rate_ratio")}
        both.append(entry)
    return {"merges_applied": len(aliases), "both_ways": both}


def forecasts(records, terms, yearly_rows, cfg, small_n=False):
    """Interval forecasts labelled as extrapolations. Numeric forecasts
    only with >=5 yearly points and sufficient support; otherwise an
    explicit insufficient_data status (never a point destiny)."""
    horizon = cfg.get("forecast_horizon", 3)
    out = {"corpus": None, "terms": []}
    if len(yearly_rows) >= 5 and not small_n:
        xs = [r["year"] for r in yearly_rows]
        fit = ols_slope(xs, [float(r["count"]) for r in yearly_rows])
        if fit:
            last = xs[-1]
            preds = []
            for h in range(1, horizon + 1):
                p = predict_interval(fit, last + h)
                if p:
                    p["point"] = max(p["point"], 0.0)
                    if p["pi95"]:
                        p["pi95"] = [max(p["pi95"][0], 0.0), p["pi95"][1]]
                    preds.append(p)
            out["corpus"] = {
                "model": "OLS linear extrapolation on yearly counts",
                "fitted_window": [xs[0], xs[-1]],
                "assumptions": ["corpus coverage and inclusion rules "
                                "unchanged", "no coverage break "
                                "(backfile addition) in forecast years",
                                "recent-edge indexing lag not corrected"],
                "predictions": preds, "tier": "extrapolation"}
    if out["corpus"] is None:
        out["corpus"] = {"forecast_status": "insufficient_data",
                         "reason": "fewer than 5 yearly points or "
                                   "small-n descriptive mode; no "
                                   "quantitative corpus forecast is "
                                   "defensible",
                         "tier": "extrapolation"}
    year_totals = Counter(r["year"] for r in records)
    span_years = sorted(year_totals)
    for t in terms:
        if small_n or len(span_years) < 5:
            out["terms"].append({
                "term": t["term"], "forecast_status": "insufficient_data",
                "reason": "small-n descriptive mode or <5 yearly points",
                "tier": "extrapolation"})
            continue
        shares = [(t["by_year"].get(str(y), 0) / year_totals[y])
                  if year_totals.get(y) else 0.0 for y in span_years]
        fit = ols_slope(span_years, shares)
        if not fit:
            out["terms"].append({
                "term": t["term"], "forecast_status": "insufficient_data",
                "reason": "share series not fittable",
                "tier": "extrapolation"})
            continue
        last = span_years[-1]
        preds = []
        for h in range(1, horizon + 1):
            p = predict_interval(fit, last + h)
            if p:
                p["point"] = round(min(max(p["point"], 0.0), 1.0), 4)
                if p["pi95"]:
                    p["pi95"] = [round(min(max(p["pi95"][0], 0.0), 1.0), 4),
                                 round(min(max(p["pi95"][1], 0.0), 1.0), 4)]
                preds.append(p)
        out["terms"].append({
            "term": t["term"], "model": "OLS linear extrapolation on "
                                        "yearly share",
            "fitted_window": [span_years[0], last],
            "slope": fit["slope"], "slope_ci95": fit["ci95"],
            "assumptions": ["term definition and alias merges unchanged",
                            "corpus composition comparable across years"],
            "predictions": preds, "tier": "extrapolation"})
    return out


# ---------------------------------------------------------------- assembly

def build_claims(result):
    """Claims register: every quantitative statement the report makes,
    with numbers, window, anchors, method, and tier. Gap entries stay
    candidates until exclusion evidence is filled in by the agent."""
    claims = []
    n = [0]

    def add(type_, tier, statement, numbers, window, anchors, method,
            uncertainty, extra=None):
        n[0] += 1
        c = {"claim_id": f"C{n[0]:03d}", "type": type_, "tier": tier,
             "statement": statement, "numbers": numbers,
             "window": window, "anchors": anchors, "method": method,
             "uncertainty": uncertainty}
        if extra:
            c.update(extra)
        claims.append(c)
        return c

    ys = result["yearly_summary"]
    span = result["corpus"]["span"]
    slope = ys.get("share_slope") or {}
    add("corpus_trend", "supported",
        f"Corpus volume {span[0]}-{span[1]}: CAGR {ys.get('cagr')}, "
        f"share slope {slope.get('slope')} per year "
        f"(95% CI {slope.get('ci95')}).",
        {"cagr": ys.get("cagr"), "share_slope": slope.get("slope"),
         "share_slope_ci95": slope.get("ci95"),
         "total_records": ys.get("total_records")},
        span, ["corpus:yearly_table"],
        "yearly counts, CAGR first->last nonzero year, OLS share slope",
        "Corpus-coverage breaks (backfile additions) make absolute "
        "growth across the break uninterpretable; recent-edge years "
        "may be undercounted by indexing lag.")
    for inf in ys.get("claimed_inflections", []):
        add("inflection", "supported",
            f"Claimed {inf['kind']} inflection at {inf['year']} "
            f"(MA3 {inf['ma3_before']} -> {inf['ma3_at']} -> "
            f"{inf['ma3_after']}).",
            {"year": inf["year"], "kind": inf["kind"],
             "ma3": [inf["ma3_before"], inf["ma3_at"], inf["ma3_after"]]},
            span, ["corpus:yearly_table"],
            "MA3 sign change passing Poisson-scale magnitude gate and "
            ">=2-point persistence",
            "Inflection timing is caliber-dependent; see caliber "
            "sensitivity.")
    for inf in ys.get("candidate_inflections", []):
        add("inflection", "candidate",
            f"Candidate {inf['kind']} at {inf['year']} not claimed: "
            f"{'; '.join(inf.get('candidate_reasons', []))}.",
            {"year": inf["year"], "kind": inf["kind"]},
            span, ["corpus:yearly_table"],
            "MA3 sign change failing magnitude/persistence gate",
            "Discrete fluctuation cannot be separated from a real "
            "turn on current data.")
    w = result["windows"]
    for t in result["terms"]:
        anchors = (t["anchors_recent"][:5] + t["anchors_baseline"][:5])
        add("topic_stage",
            "supported" if t["signal_grade"] in ("strong", "moderate")
            else "candidate",
            f"Topic '{t['term']}' staged {t['stage']} "
            f"(burst {t['burst']:+.4f}, 95% CI {t['burst_ci95']}, "
            f"ratio {t['rate_ratio']}, signal {t['signal_grade']}"
            f"{', flags: ' + ', '.join(t['flags']) if t['flags'] else ''}"
            f"{', saturation plateau' if t['saturation_plateau'] else ''}).",
            {"burst": t["burst"], "burst_ci95": t["burst_ci95"],
             "rate_ratio": t["rate_ratio"],
             "recent_count": t["recent_count"],
             "baseline_count": t["baseline_count"],
             "share_slope": (t["share_slope"] or {}).get("slope")},
            {"recent": w["recent_window"], "baseline": w["baseline_window"]},
            anchors,
            "recent-vs-baseline per-record rate difference (Newcombe "
            "CI), OLS share slope, stated stage criteria",
            "Stage thresholds are conventions; caliber and alias "
            "sensitivity reported separately. "
            + ("Small-n descriptive basis." if t["statistical_basis"]
               == "descriptive_only" else ""))
        if t.get("divergence"):
            add("counter_evidence", "supported",
                f"Topic '{t['term']}' diverges: {t['divergence']} "
                f"(share burst {t['burst']:+.4f} vs absolute "
                f"{t['recent_count']} recent / {t['baseline_count']} "
                f"baseline records).",
                {"burst": t["burst"], "recent_count": t["recent_count"],
                 "baseline_count": t["baseline_count"]},
                {"recent": w["recent_window"],
                 "baseline": w["baseline_window"]},
                anchors,
                "share trend vs absolute-count trend comparison",
                "Share staging must not be reported as absolute "
                "shrinkage/growth without this pairing.")
    for stage, info in result["representatives"].items():
        for p in info["representatives"]:
            add("representative", "supported",
                f"Stage '{stage}' representative {p['id']} "
                f"({p['year']}): {p['rationale']}.",
                {"velocity": p["velocity"], "citations": p["citations"],
                 "year": p["year"]},
                span, [p["id"]],
                "combined criteria: citation velocity, term coverage, "
                "earliest, most recent (never total citations alone)",
                "Originator status requires reading verification; "
                "citation velocity only partly corrects age bias.")
    for g in result["gap_candidates"]["unexplored_intersections"]:
        add("gap", "candidate",
            f"Unexplored-intersection candidate: {g['pair'][0]} x "
            f"{g['pair'][1]} (0 co-occurrences, expected "
            f"{g['expected_under_independence']} under independence).",
            {"cooccurrences": 0,
             "expected_under_independence":
                 g["expected_under_independence"]},
            span, [], "independence-expectation surprise scoring",
            "Candidate only. A gap claim requires documented "
            "exclusion evidence: search sources/query/date, "
            "near-misses and why they do not fill the gap, and the "
            "claim boundary.",
            extra={"exclusion_evidence":
                   g["exclusion_evidence_required"]})
    for g in result["gap_candidates"]["abandoned_topics"]:
        add("gap", "candidate",
            f"Abandoned-topic candidate: {g['term']} (last seen "
            f"{g['last_year']}, {g['total']} records).",
            {"last_year": g["last_year"], "total": g["total"]},
            span, [], "last-appearance scan with support threshold",
            "Candidate only. Must distinguish solved / refuted / "
            "superseded / retrieval miss with exclusion evidence "
            "before claiming a gap.",
            extra={"exclusion_evidence":
                   g["exclusion_evidence_required"]})
    fc = result["forecasts"]
    if fc.get("corpus", {}).get("predictions"):
        add("forecast", "extrapolation",
            "Corpus volume forecast (OLS extrapolation with 95% "
            "prediction intervals; see forecasts block).",
            {"predictions": fc["corpus"]["predictions"]},
            fc["corpus"].get("fitted_window"), ["corpus:yearly_table"],
            fc["corpus"].get("model"),
            "Extrapolation, not a finding: assumes unchanged corpus "
            "coverage and inclusion rules.")
    for tf in fc.get("terms", []):
        if tf.get("predictions"):
            add("forecast", "extrapolation",
                f"Topic '{tf['term']}' share forecast (OLS "
                f"extrapolation with 95% prediction intervals).",
                {"predictions": tf["predictions"],
                 "slope": tf.get("slope")},
                tf.get("fitted_window"),
                next((t["anchors_recent"][:3] for t in result["terms"]
                      if t["term"] == tf["term"]), []),
                tf.get("model"),
                "Extrapolation under stated assumptions; intervals "
                "widen with horizon and do not cover regime change.")
    return claims


def build_evidence_matrix(input_count, kept, merges, problems):
    merged_ids = {m["merged"]: m for m in merges}
    rows = []
    for r in kept:
        rows.append({"id": r["id"], "disposition": "used",
                     "reason": None, "year": r["year"],
                     "terms": r["terms"], "citations": r["citations"],
                     "venue": r["venue"], "title": r["title"],
                     "anchor": r.get("anchor", "")})
    for mid, m in merged_ids.items():
        rows.append({"id": mid, "disposition": "duplicate_merged",
                     "reason": f"{m['rule']} -> kept {m['kept']}",
                     "year": None, "terms": [], "citations": None,
                     "venue": "", "title": "", "anchor": ""})
    for p in problems:
        rows.append({"id": p["id"], "disposition": "rejected",
                     "reason": f"{p['problem']}: {p.get('value')}",
                     "year": None, "terms": [], "citations": None,
                     "venue": "", "title": "", "anchor": ""})
    rows.sort(key=lambda x: x["id"])
    counts = Counter(r["disposition"] for r in rows)
    return {"input_records": input_count,
            "accounted": len(rows),
            "conservation_ok": len(rows) == input_count,
            "counts": dict(counts), "records": rows}


def build_coverage(records, problems, insufficient, windows, cfg):
    years = sorted({r["year"] for r in records})
    span = [years[0], years[-1]] if years else [None, None]
    per_year = Counter(r["year"] for r in records)
    zero_years = [y for y in range(span[0], span[1] + 1)
                  if per_year.get(y, 0) == 0] if years else []
    return {
        "time_span": span,
        "records_per_year": {str(y): per_year.get(y, 0)
                             for y in range(span[0], span[1] + 1)}
        if years else {},
        "zero_record_years_in_span": zero_years,
        "records_rejected_bad_year": len(problems),
        "recent_window": windows.get("recent_window"),
        "baseline_window": windows.get("baseline_window"),
        "insufficient_data_terms": insufficient,
        "uncovered_areas_note": "Subfields/time ranges absent from "
                                "the provided corpus cannot support "
                                "trend or gap claims; absence here is "
                                "a coverage statement, not a finding.",
    }


def build_counter_evidence(result):
    items = []
    for t in result["terms"]:
        if t["stage"] == "declining":
            items.append({"kind": "declining_topic", "term": t["term"],
                          "burst": t["burst"],
                          "burst_ci95": t["burst_ci95"],
                          "recent_count": t["recent_count"],
                          "baseline_count": t["baseline_count"]})
        if t.get("divergence"):
            items.append({"kind": "share_absolute_divergence",
                          "term": t["term"], "divergence": t["divergence"],
                          "burst": t["burst"]})
        if "base_effect_suspect" in t["flags"]:
            items.append({"kind": "base_effect_suspect", "term": t["term"],
                          "baseline_count": t["baseline_count"],
                          "recent_count": t["recent_count"],
                          "rate_ratio": t["rate_ratio"]})
    for flip in result["caliber_sensitivity"].get("stage_flips", []):
        items.append({"kind": "caliber_sensitive_stage", **flip})
    for bw in result["alias_sensitivity"].get("both_ways", []):
        items.append({"kind": "alias_sensitivity", **bw})
    for inf in result["yearly_summary"].get("candidate_inflections", []):
        items.append({"kind": "unclaimed_inflection_candidate",
                      "year": inf["year"], "inflection_kind": inf["kind"],
                      "reasons": inf.get("candidate_reasons", [])})
    return items


def build_uncertainties(result, cfg):
    u = []
    c = result["corpus"]
    if c["records_rejected"]:
        u.append(f"{c['records_rejected']} input record(s) rejected "
                 f"(bad/missing year or malformed rows); trend claims "
                 f"use the dated subset only.")
    if result["mode"] == "descriptive_small_n":
        u.append("Small corpus: stages and bursts are descriptive "
                 "groupings with wide intervals, not statistical "
                 "findings; quantitative forecasts withheld.")
    cs = result["caliber_sensitivity"]
    if not cs.get("computable"):
        u.append("Date caliber (online vs issue vs preprint) could "
                 "not be sensitivity-tested from the materials; "
                 "year assignments may shift topics by ~1 year.")
    elif cs.get("stage_flips"):
        u.append(f"{len(cs['stage_flips'])} topic stage(s) flip under "
                 f"the +1-year issue-date proxy; those stagings are "
                 f"caliber-dependent.")
    for conc in result["concentration"]:
        if conc.get("hhi") is not None and conc["hhi"] >= 0.25:
            u.append(f"High {conc['field']} concentration (HHI "
                     f"{conc['hhi']}): apparent trends may reflect one "
                     f"venue/group's output rather than a field "
                     f"movement.")
    yrs = result["yearly"]
    if len(yrs) >= 3 and yrs[-1]["count"] < yrs[-2]["count"]:
        u.append("Final-year count dips: recent-edge indexing lag "
                 "systematically undercounts the last 1-2 years in "
                 "most sources; recent declines are provisional "
                 "unless lag is excluded.")
    u.append("Method limits: burst/stage thresholds are stated "
             "conventions; citation velocity only partly corrects "
             "age bias; alias merges require agent justification "
             "from the materials; gap candidates are not gap claims "
             "without exclusion evidence; database coverage, "
             "language limits, and survivorship (indexed venues "
             "only) bound every claim to the provided corpus.")
    return u


def compute(records_path, cfg, case):
    records, problems, input_count = load_records(records_path)
    records, merges = dedupe(records)
    # keep a no-alias copy for sensitivity before mutating terms
    import copy
    records_noalias = copy.deepcopy(records)
    merge_log = apply_aliases(records, cfg.get("aliases", {}))

    small_n = len(records) < cfg.get("small_n_threshold", 30)
    mode = "descriptive_small_n" if small_n else "inferential"
    eff_cfg = dict(cfg)
    if small_n:
        eff_cfg.setdefault("min_recent_support", 1)

    yearly, ysummary = yearly_series(records)
    terms, insufficient, windows = term_stats(records, eff_cfg,
                                              small_n=small_n)
    velocity = citation_velocity(records, cfg)
    representatives, rep_missing = stage_representatives(records, terms,
                                                         cfg)
    result = {
        "mode": mode,
        "corpus": {"input_records": input_count,
                   "records_used": len(records),
                   "records_rejected": len(problems),
                   "duplicates_merged": len(merges),
                   "problems": problems, "merge_log": merges,
                   "span": ysummary.get("span", [None, None]),
                   "alias_merges": merge_log},
        "windows": windows,
        "yearly": yearly,
        "yearly_summary": ysummary,
        "terms": terms,
        "insufficient_data_terms": insufficient,
        "velocity_leaders": velocity[: cfg.get("top_n", 15)],
        "concentration": [concentration(records, "venue"),
                          concentration(records, "authors")],
        "representatives": representatives,
        "representative_coverage_gaps": rep_missing,
        "gap_candidates": gap_candidates(records, terms, cfg),
        "caliber_sensitivity": caliber_sensitivity(records, eff_cfg,
                                                   terms),
        "alias_sensitivity": alias_sensitivity(records_noalias, eff_cfg,
                                               cfg.get("aliases", {}),
                                               terms),
        "forecasts": forecasts(records, terms, yearly, cfg,
                               small_n=small_n),
        "config_used": cfg,
        "effective_thresholds": {
            "min_term_support": 2 if small_n
            else cfg.get("min_term_support", 5),
            "min_recent_support": eff_cfg.get("min_recent_support", 3),
            "recent_years": cfg.get("recent_years", 3),
            "stage_criteria": "emerging: recent>=min_recent, burst>0, "
                              "ratio>=2 or no baseline, not "
                              "base-effect-suspect, and (recent>=5 or "
                              "burst CI excludes 0); growing: "
                              "burst>0.01; declining: burst<-0.01; "
                              "else mature/stable",
            "signal_grades": "strong: burst CI excludes 0, recent>=5, "
                             ">=2 venues/authors; moderate: burst CI "
                             "excludes 0 or share-slope CI confirms the "
                             "burst direction; weak: otherwise (point "
                             "estimate only)",
        },
    }
    result["evidence_matrix"] = build_evidence_matrix(input_count,
                                                      records, merges,
                                                      problems)
    result["coverage"] = build_coverage(records, problems, insufficient,
                                        windows, cfg)
    result["counter_evidence"] = build_counter_evidence(result)
    result["claims"] = build_claims(result)
    result["uncertainties"] = build_uncertainties(result, cfg)
    result["timeline"] = [
        {"id": r["id"], "year": r["year"], "terms": r["terms"],
         "citations": r["citations"], "venue": r["venue"],
         "title": r["title"], "anchor": r.get("anchor", "")}
        for r in sorted(records, key=lambda x: (x["year"], x["id"]))]
    return result


def make_facts(result, case, report_md):
    stages = {}
    for t in result["terms"]:
        stages.setdefault(t["stage"], []).append(
            {"term": t["term"], "burst": t["burst"],
             "rate_ratio": t["rate_ratio"],
             "signal_grade": t["signal_grade"]})
    conclusions = [c["statement"] for c in result["claims"]
                   if c["tier"] == "supported"]
    return {
        "case_id": case.get("case_id"),
        "research_question": case.get("research_question"),
        "corpus_summary": result["corpus"],
        "yearly_trend": {"yearly": result["yearly"],
                         "summary": result["yearly_summary"],
                         "windows": result["windows"]},
        "trend_tables": result,
        "trend_report_md": report_md,
        "topic_evolution": {"stages": stages,
                            "terms": result["terms"],
                            "alias_sensitivity":
                                result["alias_sensitivity"],
                            "caliber_sensitivity":
                                result["caliber_sensitivity"]},
        "stages": stages,
        "emerging_topics": stages.get("emerging", []),
        "declining_topics": stages.get("declining", []),
        "representative_works": result["representatives"],
        "gap_candidates": result["gap_candidates"],
        "research_gaps": {
            "candidates": result["gap_candidates"],
            "claims": [],
            "note": "No gap is claimed without exclusion evidence; "
                    "candidates require the documented-search "
                    "procedure (SKILL.md Step 7) before upgrading."},
        "evidence_matrix": result["evidence_matrix"],
        "claims": result["claims"],
        "counter_evidence": result["counter_evidence"],
        "forecasts": result["forecasts"],
        "coverage": result["coverage"],
        "uncertainties": result["uncertainties"],
        "limitations": result["uncertainties"],
        "methods": {"config_used": result["config_used"],
                    "effective_thresholds":
                        result["effective_thresholds"],
                    "mode": result["mode"],
                    "metric_definitions": "rate = records with term / "
                    "records in window; burst = recent rate - "
                    "baseline rate (Newcombe 95% CI); slope = OLS on "
                    "yearly share with t-based 95% CI; inflection "
                    "claimed only with magnitude gate + >=2-point "
                    "persistence; velocity = citations / age years; "
                    "HHI = sum of squared category shares; gap "
                    "surprise = expected co-occurrence under "
                    "independence"},
        "conclusions": conclusions,
        "summary": conclusions[:8],
        "alias_table": {"aliases": result["config_used"].get("aliases", {}),
                        "merge_log": result["corpus"]["alias_merges"],
                        "both_ways": result["alias_sensitivity"]},
        "screening_protocol": case.get("protocol"),
        "sources": [{"id": r["id"], "anchor": r["anchor"],
                     "year": r["year"]}
                    for r in result["evidence_matrix"]["records"]
                    if r["disposition"] == "used"],
    }


# ---------------------------------------------------------------- report

def render_md(result):
    L = []
    L.append("# Trend analysis — computed tables")
    L.append("")
    c = result["corpus"]
    L.append(f"Mode: {result['mode']}. Corpus accounting: "
             f"{c['input_records']} input records = {c['records_used']} "
             f"used + {c['duplicates_merged']} duplicates merged + "
             f"{c['records_rejected']} rejected (see problems). "
             f"Span {c['span'][0]}-{c['span'][1]}. "
             f"Recent window {result['windows']['recent_window']}, "
             f"baseline {result['windows']['baseline_window']}.")
    if result["mode"] == "descriptive_small_n":
        L.append("")
        L.append("**Small-n descriptive mode**: stages and bursts are "
                 "descriptive groupings with wide intervals, not "
                 "statistical findings; quantitative forecasts are "
                 "withheld. The per-record timeline and evidence "
                 "matrix are the primary evidence.")
    L.append("")
    L.append("## Yearly volume")
    L.append("")
    L.append("| year | count | share | YoY | 3y MA |")
    L.append("|---|---|---|---|---|")
    for r in result["yearly"]:
        yoy = "—" if r["yoy"] is None else f"{r['yoy']:+.1%}"
        L.append(f"| {r['year']} | {r['count']} | {r['share']:.1%} | "
                 f"{yoy} | {r['ma3']} |")
    s = result["yearly_summary"]
    ss = s.get("share_slope") or {}
    L.append("")
    L.append(f"CAGR (first->last nonzero year): {s['cagr']}. "
             f"Share slope/year: {ss.get('slope')} "
             f"(95% CI {ss.get('ci95')}).")
    L.append(f"Claimed inflections (magnitude gate + persistence): "
             f"{s.get('claimed_inflections') or 'none'}.")
    L.append(f"Candidate inflections (not claimed): "
             f"{s.get('candidate_inflections') or 'none'}.")
    L.append("")
    L.append("## Terms by burst (recent rate - baseline rate)")
    L.append("")
    L.append("| term | total | recent | baseline | burst [95% CI] | "
             "ratio | slope/yr | grade | stage |")
    L.append("|---|---|---|---|---|---|---|---|---|")
    for t in result["terms"]:
        ratio = "—" if t["rate_ratio"] is None else f"{t['rate_ratio']}x"
        slope = (t["share_slope"] or {}).get("slope")
        extra = ""
        if t["saturation_plateau"]:
            extra += " [plateau]"
        if t["flags"]:
            extra += " [" + ",".join(t["flags"]) + "]"
        L.append(f"| {t['term']} | {t['total']} | {t['recent_count']} | "
                 f"{t['baseline_count']} | {t['burst']:+.4f} "
                 f"[{t['burst_ci95'][0]:+.4f}, {t['burst_ci95'][1]:+.4f}] "
                 f"| {ratio} | {slope} | {t['signal_grade']} | "
                 f"{t['stage']}{extra} |")
    L.append("")
    L.append("Stage criteria: emerging = recent support >= min_recent "
             "and rate ratio >= 2 (or no baseline presence) with "
             "positive burst, no base-effect flag, and (recent >= 5 "
             "or burst CI excludes 0); growing = burst > 0.01; "
             "declining = burst < -0.01; otherwise mature/stable. "
             "Rates are per-record shares within each "
             "window, so corpus growth alone cannot create a burst. "
             "Signal grades combine burst-CI exclusion of 0, recent "
             "support, and source diversity. Share-based stages are "
             "always paired with absolute counts above.")
    if result["insufficient_data_terms"]:
        L.append("")
        L.append("Insufficient-data terms (below support threshold; "
                 "listed, not silently dropped): " +
                 ", ".join(f"{t['term']} (n={t['total']})"
                           for t in result["insufficient_data_terms"]))
    L.append("")
    L.append("## Citation-velocity leaders (citations / age in years)")
    L.append("")
    L.append("| id | year | citations | velocity |")
    L.append("|---|---|---|---|")
    for r in result["velocity_leaders"][:10]:
        L.append(f"| {r['id']} | {r['year']} | {r['citations']} | "
                 f"{r['velocity']} |")
    L.append("")
    L.append("Velocity corrects the raw-citation age bias only partly; "
             "very recent papers have unstable velocities. Never rank "
             "representativeness by citations alone.")
    L.append("")
    for conc in result["concentration"]:
        L.append(f"## Concentration — {conc['field']} (HHI {conc['hhi']})")
        L.append("")
        for t in conc["top"]:
            L.append(f"- {t['name']}: {t['count']} ({t['share']:.1%})")
        L.append("")
    L.append("## Stage representatives")
    L.append("")
    for stage, info in result["representatives"].items():
        L.append(f"### {stage} (pool {info['pool_size']} papers; "
                 f"terms: {', '.join(info['terms'])})")
        for p in info["representatives"]:
            L.append(f"- {p['id']} ({p['year']}, {p['citations']} cit, "
                     f"velocity {p['velocity']}) — {p['rationale']}")
        L.append("")
    if result["representative_coverage_gaps"]:
        L.append("Stages without representatives: " +
                 ", ".join(result["representative_coverage_gaps"]))
        L.append("")
    L.append("## Forecasts (extrapolations, not findings)")
    L.append("")
    fc = result["forecasts"]
    corp = fc.get("corpus") or {}
    if corp.get("predictions"):
        L.append(f"Corpus ({corp.get('model')}, fitted "
                 f"{corp.get('fitted_window')}):")
        for p in corp["predictions"]:
            L.append(f"- {p['year']}: {p['point']} "
                     f"(95% PI {p['pi95']})")
    else:
        L.append(f"Corpus forecast withheld: "
                 f"{corp.get('reason', 'insufficient data')}.")
    for tf in fc.get("terms", []):
        if tf.get("predictions"):
            pts = "; ".join(f"{p['year']}: {p['point']} "
                            f"[{p['pi95'][0]}, {p['pi95'][1]}]"
                            for p in tf["predictions"])
            L.append(f"- {tf['term']} share: {pts}")
    L.append("")
    L.append("Forecasts assume unchanged corpus coverage, inclusion "
             "rules, and term definitions; intervals do not cover "
             "regime change.")
    L.append("")
    L.append("## Counter-evidence")
    L.append("")
    if result["counter_evidence"]:
        for item in result["counter_evidence"]:
            L.append(f"- {item['kind']}: {json.dumps(item, ensure_ascii=False)}")
    else:
        L.append("- None detected by the mechanical pass (declining "
                 "topics, divergences, caliber/alias flips, unclaimed "
                 "inflections). Absence here is a computation result, "
                 "not proof that no counter-evidence exists in the "
                 "materials.")
    L.append("")
    L.append("## Gap candidates (not gap claims)")
    L.append("")
    g = result["gap_candidates"]
    for nitem in g["unexplored_intersections"]:
        L.append(f"- Unexplored intersection candidate: "
                 f"{nitem['pair'][0]} x {nitem['pair'][1]} "
                 f"(0 co-occurrences, expected "
                 f"{nitem['expected_under_independence']} under "
                 f"independence)")
    for a in g["abandoned_topics"]:
        L.append(f"- Abandoned-topic candidate: {a['term']} "
                 f"(last seen {a['last_year']}, {a['total']} papers)")
    L.append(f"- Pairs absent with low independence expectation "
             f"(expected absence, not candidates): "
             f"{g['expected_absent_pairs_excluded']}")
    L.append("")
    L.append(g["note"])
    L.append("")
    L.append("## Coverage and uncertainty")
    L.append("")
    cov = result["coverage"]
    L.append(f"Time span {cov['time_span']}; zero-record years in "
             f"span: {cov['zero_record_years_in_span'] or 'none'}; "
             f"records rejected for bad year: "
             f"{cov['records_rejected_bad_year']}.")
    L.append(cov["uncovered_areas_note"])
    for u in result["uncertainties"]:
        L.append(f"- {u}")
    L.append("")
    L.append("## Claims register")
    L.append("")
    L.append("Every quantitative statement above is registered in "
             "claims.json with numbers, window, record anchors, "
             "method, and tier (supported / candidate / "
             "extrapolation). Gap entries remain candidates until "
             "exclusion evidence is filled in.")
    return "\n".join(L) + "\n"


# ---------------------------------------------------------------- commands

def _write_json(path, obj):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2, sort_keys=True)


def _write_text(path, text):
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


def _result_skeleton(case, status, unfilled, uncertainties, change_log,
                     filled=None):
    result = {"case_id": case.get("case_id"), "status": status}
    if filled:
        result.update(filled)
    for field in case.get("contract_fields", []):
        if field not in result:
            result[field] = None
    result["unfilled_contract_fields"] = unfilled
    result["uncertainties"] = uncertainties
    result["sources"] = []
    result["change_log"] = change_log
    return result


def cmd_init(args):
    os.makedirs(args.out_dir, exist_ok=True)
    case = load_case(args.case)
    unfilled = list(case["contract_fields"])
    result = _result_skeleton(
        case, "partial", unfilled,
        ["Provisional result written by init before computation; "
         "all contract fields pending build."],
        [{"step": "init", "detail": "provisional contract-complete "
                                    "result written"}])
    _write_json(os.path.join(args.out_dir, "result.json"), result)
    _write_text(os.path.join(args.out_dir, "trend_report.md"),
                "# Trend analysis — provisional\n\nComputation pending "
                "(build step). Corpus not yet inventoried.\n")
    _write_json(os.path.join(args.out_dir, "evidence_matrix.json"),
                {"input_records": 0, "accounted": 0,
                 "conservation_ok": False, "counts": {}, "records": []})
    _write_json(os.path.join(args.out_dir, "claims.json"), [])
    print(f"init: case_id={case.get('case_id')} "
          f"contract_fields={len(case['contract_fields'])} "
          f"provisional result written to {args.out_dir}")
    return 0


def _partial_fallback(out_dir, case, reason, change_log):
    os.makedirs(out_dir, exist_ok=True)
    unfilled = list(case.get("contract_fields", []))
    result = _result_skeleton(
        case, "partial", unfilled,
        [f"Computation failed or incomplete: {reason}",
         "No trend judgment is supported by this partial result."],
        change_log + [{"step": "fallback", "detail": reason}])
    _write_json(os.path.join(out_dir, "result.json"), result)
    _write_text(os.path.join(out_dir, "trend_report.md"),
                "# Trend analysis — partial\n\nComputation did not "
                f"complete: {reason}\n\nNo trend, evolution, "
                "representative, or gap judgment is supported. "
                "Fix the input problem and re-run build.\n")
    if not os.path.exists(os.path.join(out_dir, "evidence_matrix.json")):
        _write_json(os.path.join(out_dir, "evidence_matrix.json"),
                    {"input_records": 0, "accounted": 0,
                     "conservation_ok": False, "counts": {},
                     "records": []})
    if not os.path.exists(os.path.join(out_dir, "claims.json")):
        _write_json(os.path.join(out_dir, "claims.json"), [])


def cmd_build(args):
    out_dir = args.out_dir
    case = load_case(args.case) if args.case else load_case(None)
    change_log = [{"step": "build_start",
                   "detail": f"records={args.records}"}]
    cfg = {}
    if args.config:
        try:
            with open(args.config, encoding="utf-8") as f:
                cfg = json.load(f)
        except Exception as e:  # config unreadable -> partial, not crash
            _partial_fallback(out_dir, case,
                              f"config unreadable: {e}", change_log)
            print(f"build: partial (config unreadable: {e})")
            return 0
    try:
        result = compute(args.records, cfg, case)
    except Exception as e:
        traceback.print_exc(file=sys.stderr)
        _partial_fallback(out_dir, case,
                          f"{type(e).__name__}: {e}", change_log)
        print(f"build: partial fallback written ({e})")
        return 0
    os.makedirs(out_dir, exist_ok=True)
    report_md = render_md(result)
    facts = make_facts(result, case, report_md)
    filled, unfilled = fill_contract(case["contract_fields"], facts)
    status = "completed"
    status_reasons = []
    if unfilled:
        status = "partial"
        status_reasons.append(f"unfilled contract fields: {unfilled}")
    if result["corpus"]["records_used"] == 0:
        status = "partial"
        status_reasons.append("empty usable corpus")
    change_log.append({"step": "build",
                       "detail": f"records_used="
                                 f"{result['corpus']['records_used']} "
                                 f"terms={len(result['terms'])} "
                                 f"claims={len(result['claims'])} "
                                 f"status={status}"})
    out = _result_skeleton(case, status, unfilled,
                           result["uncertainties"] + status_reasons,
                           change_log, filled=filled)
    out["sources"] = facts["sources"]
    if "status" in case["contract_fields"]:
        out["status"] = status
    _write_json(os.path.join(out_dir, "result.json"), out)
    _write_json(os.path.join(out_dir, "trend_tables.json"), result)
    _write_text(os.path.join(out_dir, "trend_report.md"), report_md)
    _write_json(os.path.join(out_dir, "evidence_matrix.json"),
                result["evidence_matrix"])
    _write_json(os.path.join(out_dir, "claims.json"), result["claims"])
    if args.out_json:
        _write_json(args.out_json, result)
    if args.out_md:
        _write_text(args.out_md, report_md)
    stages = Counter(t["stage"] for t in result["terms"])
    print(f"build: status={status} records="
          f"{result['corpus']['records_used']} rejected="
          f"{result['corpus']['records_rejected']} terms="
          f"{len(result['terms'])} stages={dict(stages)} "
          f"claims={len(result['claims'])} unfilled={unfilled}")
    return 0


def cmd_verify(args):
    checks = []

    def check(name, ok, detail=""):
        checks.append((name, bool(ok), detail))

    case = load_case(args.case) if args.case else load_case(None)
    out_dir = args.out_dir

    def load_json(name):
        path = os.path.join(out_dir, name)
        if not os.path.exists(path):
            return None, f"{name} missing"
        try:
            with open(path, encoding="utf-8") as f:
                return json.load(f), ""
        except Exception as e:
            return None, f"{name} unreadable: {e}"

    result, err = load_json("result.json")
    check("result_json_present", result is not None, err)
    tables, err_t = load_json("trend_tables.json")
    check("trend_tables_present", tables is not None, err_t)
    matrix, err_m = load_json("evidence_matrix.json")
    check("evidence_matrix_present", matrix is not None, err_m)
    claims, err_c = load_json("claims.json")
    check("claims_present", claims is not None, err_c)
    report_path = os.path.join(out_dir, "trend_report.md")
    check("trend_report_present", os.path.exists(report_path))

    if result is not None:
        if case.get("case_id") is not None:
            check("case_id_match",
                  str(result.get("case_id")) == str(case["case_id"]),
                  f"result={result.get('case_id')} case={case['case_id']}")
        missing = [f for f in case["contract_fields"] if f not in result]
        check("contract_fields_present", not missing,
              f"missing: {missing}")
        unfilled = result.get("unfilled_contract_fields", [])
        null_fields = [f for f in case["contract_fields"]
                       if result.get(f) is None]
        check("unfilled_honest",
              set(null_fields) == set(unfilled),
              f"null={null_fields} declared={unfilled}")
        if result.get("status") == "completed":
            check("status_completed_consistent", not unfilled,
                  "completed with unfilled fields")
    if matrix is not None:
        check("conservation", matrix.get("conservation_ok") is True,
              f"input={matrix.get('input_records')} "
              f"accounted={matrix.get('accounted')}")
        used_ids = {r["id"] for r in matrix.get("records", [])
                    if r.get("disposition") == "used"}
    else:
        used_ids = set()
    if tables is not None and matrix is not None:
        check("used_count_match",
              tables.get("corpus", {}).get("records_used") == len(used_ids),
              f"tables={tables.get('corpus', {}).get('records_used')} "
              f"matrix_used={len(used_ids)}")
        # recompute yearly counts from matrix
        yc = Counter(r["year"] for r in matrix.get("records", [])
                     if r.get("disposition") == "used")
        table_counts = {r["year"]: r["count"]
                        for r in tables.get("yearly", [])}
        mismatch = [y for y, c in table_counts.items()
                    if yc.get(y, 0) != c]
        check("yearly_counts_recompute", not mismatch,
              f"mismatched years: {mismatch}")
        # recompute term totals
        tc = Counter()
        for r in matrix.get("records", []):
            if r.get("disposition") == "used":
                for t in set(r.get("terms", [])):
                    tc[t] += 1
        term_mismatch = [t["term"] for t in tables.get("terms", [])
                         if tc.get(t["term"], 0) != t["total"]]
        check("term_totals_recompute", not term_mismatch,
              f"mismatched terms: {term_mismatch}")
        # stage criteria recompute
        cfg = tables.get("config_used", {})
        stage_bad = []
        for t in tables.get("terms", []):
            expect, _ = _stage_for(t["recent_count"],
                                   t["baseline_count"], t["burst"],
                                   t["rate_ratio"], cfg,
                                   burst_ci=t.get("burst_ci95"))
            if expect != t["stage"]:
                stage_bad.append(t["term"])
        check("stage_criteria_recompute", not stage_bad,
              f"mismatched: {stage_bad}")
    if claims is not None:
        bad_anchor, bad_gap, bad_forecast = [], [], []
        for c in claims:
            anchors = c.get("anchors", [])
            real = [a for a in anchors
                    if not str(a).startswith("corpus:")]
            if c.get("tier") == "supported" and not anchors:
                bad_anchor.append(c.get("claim_id"))
            for a in real:
                if a not in used_ids:
                    bad_anchor.append(f"{c.get('claim_id')}:{a}")
            if c.get("type") == "gap" and c.get("tier") == "supported":
                ev = c.get("exclusion_evidence") or {}
                if not all(ev.get(k) for k in
                           ("search_sources", "query", "search_date",
                            "near_misses", "claim_boundary")):
                    bad_gap.append(c.get("claim_id"))
            if c.get("type") == "forecast" and c.get("tier") != "extrapolation":
                bad_forecast.append(c.get("claim_id"))
        check("claim_anchors_valid", not bad_anchor,
              f"bad: {bad_anchor[:8]}")
        check("gap_claims_have_exclusion_evidence", not bad_gap,
              f"unsupported gap claims: {bad_gap}")
        check("forecasts_labelled_extrapolation", not bad_forecast,
              f"bad: {bad_forecast}")
    all_ok = all(ok for _, ok, _ in checks)
    for name, ok, detail in checks:
        print(f"{'PASS' if ok else 'FAIL'} {name}"
              + (f" — {detail}" if detail and not ok else ""))
    print(f"SELF_CHECK: {'PASS' if all_ok else 'FAIL'} "
          f"({sum(1 for _, ok, _ in checks if ok)}/{len(checks)})")
    return 0 if all_ok else 1


def main():
    argv = sys.argv[1:]
    if argv and argv[0] in ("init", "build", "verify"):
        cmd = argv[0]
        ap = argparse.ArgumentParser()
        ap.add_argument("cmd")
        ap.add_argument("--case")
        ap.add_argument("--records")
        ap.add_argument("--config")
        ap.add_argument("--out-dir", default="/app/output")
        ap.add_argument("--out-json")
        ap.add_argument("--out-md")
        args = ap.parse_args(argv)
        if cmd == "init":
            return cmd_init(args)
        if cmd == "build":
            if not args.records:
                print("build requires --records", file=sys.stderr)
                return 2
            return cmd_build(args)
        return cmd_verify(args)
    # legacy v1 interface
    ap = argparse.ArgumentParser()
    ap.add_argument("records")
    ap.add_argument("--config")
    ap.add_argument("--case")
    ap.add_argument("--out-json", default="trend_tables.json")
    ap.add_argument("--out-md", default="trend_report.md")
    ap.add_argument("--out-dir")
    args = ap.parse_args(argv)
    args.out_dir = args.out_dir or os.path.dirname(
        os.path.abspath(args.out_json))
    return cmd_build(args)


if __name__ == "__main__":
    sys.exit(main())
