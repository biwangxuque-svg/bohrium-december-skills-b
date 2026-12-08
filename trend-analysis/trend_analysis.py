#!/usr/bin/env python3
"""Research frontier & trend analysis — mechanical layer.

Takes bibliometric records (JSON) and computes the numbers behind every
trend claim: yearly volume/growth with smoothing and candidate
inflections, term burst scores (recent vs baseline window), topic
maturity staging with stated criteria, citation-velocity leaders,
venue/author concentration, stage-representative selection with
per-paper rationale, and gap *candidates* (never gap claims — those
require the exclusion-evidence procedure in SKILL.md).

Standard library only. Deterministic: same input + same config ->
byte-identical output.

Usage:
    python3 trend_analysis.py records.json [--config config.json]
        [--out-json trend_tables.json] [--out-md trend_report.md]

Records JSON: a list, or {"records": [...]}. Each record:
    {"id": str, "year": int, "terms": [str, ...], "citations": int,
     "venue": str, "authors": [str, ...], "title": str (optional),
     "date_type": "online"|"issue"|"preprint" (optional)}

Config JSON (all optional):
    {"recent_years": 3, "min_term_support": 5, "min_recent_support": 3,
     "aliases": {"canonical term": ["variant", ...]},
     "current_year": 2025, "top_n": 15}
"""

import argparse
import json
import math
import sys
from collections import Counter, defaultdict


# ---------------------------------------------------------------- loading

def load_records(path):
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    records = data["records"] if isinstance(data, dict) else data
    clean, problems = [], []
    for i, r in enumerate(records):
        rid = r.get("id", f"row{i}")
        year = r.get("year")
        if not isinstance(year, int):
            problems.append({"id": rid, "problem": "missing_or_bad_year",
                             "value": year})
            continue
        terms = [str(t).strip().lower() for t in r.get("terms", []) if str(t).strip()]
        clean.append({
            "id": str(rid), "year": year, "terms": terms,
            "citations": int(r.get("citations", 0) or 0),
            "venue": str(r.get("venue", "") or "").strip(),
            "authors": [str(a).strip() for a in r.get("authors", []) if str(a).strip()],
            "title": str(r.get("title", "") or ""),
            "date_type": str(r.get("date_type", "") or ""),
        })
    return clean, problems


def apply_aliases(records, aliases):
    """Merge term variants into canonical terms; return merge log."""
    if not aliases:
        return []
    variant_to_canonical = {}
    for canonical, variants in aliases.items():
        c = canonical.strip().lower()
        for v in variants:
            variant_to_canonical[v.strip().lower()] = c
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
                    "cagr": None, "candidate_inflections": []}
    span = list(range(years[0], years[-1] + 1))
    counts = Counter(r["year"] for r in records)
    total = len(records)
    rows = []
    for y in span:
        rows.append({"year": y, "count": counts.get(y, 0),
                     "share": round(counts.get(y, 0) / total, 4) if total else 0.0})
    # year-over-year growth (None where previous year is 0)
    for i, row in enumerate(rows):
        prev = rows[i - 1]["count"] if i > 0 else None
        row["yoy"] = (round((row["count"] - prev) / prev, 4)
                      if prev else None)
    # centered 3-year moving average
    for i, row in enumerate(rows):
        window = [rows[j]["count"] for j in (i - 1, i, i + 1) if 0 <= j < len(rows)]
        row["ma3"] = round(sum(window) / len(window), 2)
    # candidate inflections: sign change of ma3 growth sustained to next point
    inflections = []
    ma = [r["ma3"] for r in rows]
    for i in range(1, len(ma) - 1):
        d_prev = ma[i] - ma[i - 1]
        d_next = ma[i + 1] - ma[i]
        if d_prev == 0 or d_next == 0:
            continue
        if (d_prev > 0) != (d_next > 0):
            kind = "peak" if d_prev > 0 else "trough"
            inflections.append({"year": rows[i]["year"], "kind": kind,
                                "ma3_before": ma[i - 1], "ma3_at": ma[i],
                                "ma3_after": ma[i + 1]})
    # CAGR over full span (first nonzero to last)
    nonzero = [r for r in rows if r["count"] > 0]
    cagr = None
    if len(nonzero) >= 2:
        n = nonzero[-1]["year"] - nonzero[0]["year"]
        if n > 0:
            cagr = round((nonzero[-1]["count"] / nonzero[0]["count"]) ** (1 / n) - 1, 4)
    summary = {"span": [span[0], span[-1]], "total_records": total,
               "cagr": cagr, "candidate_inflections": inflections}
    return rows, summary


def term_stats(records, cfg):
    years = sorted({r["year"] for r in records})
    if not years:
        return [], {"recent_window": None, "baseline_window": None,
                    "records_recent": 0, "records_baseline": 0,
                    "recent_years": cfg.get("recent_years", 3),
                    "baseline_years": 0}
    last = years[-1]
    recent_years = cfg.get("recent_years", 3)
    recent_start = last - recent_years + 1
    baseline_years = [y for y in years if y < recent_start]
    n_recent = sum(1 for r in records if r["year"] >= recent_start)
    n_baseline = sum(1 for r in records if r["year"] < recent_start)
    n_recent_years = recent_years
    n_baseline_years = max(len(baseline_years), 1)

    per_term = defaultdict(lambda: {"total": 0, "recent": 0, "baseline": 0,
                                    "first_year": None, "last_year": None,
                                    "by_year": Counter(), "citations": 0})
    for r in records:
        for t in set(r["terms"]):
            s = per_term[t]
            s["total"] += 1
            s["by_year"][r["year"]] += 1
            s["citations"] += r["citations"]
            if r["year"] >= recent_start:
                s["recent"] += 1
            else:
                s["baseline"] += 1
            s["first_year"] = r["year"] if s["first_year"] is None else min(s["first_year"], r["year"])
            s["last_year"] = r["year"] if s["last_year"] is None else max(s["last_year"], r["year"])

    min_support = cfg.get("min_term_support", 5)
    min_recent = cfg.get("min_recent_support", 3)
    rows = []
    for term, s in per_term.items():
        if s["total"] < min_support:
            continue
        recent_rate = s["recent"] / n_recent if n_recent else 0.0
        baseline_rate = s["baseline"] / n_baseline if n_baseline else 0.0
        burst = round(recent_rate - baseline_rate, 4)
        ratio = (round(recent_rate / baseline_rate, 3)
                 if baseline_rate > 0 else None)
        # maturity staging — criteria stated in output
        if s["recent"] >= min_recent and (ratio is None or ratio >= 2.0) and burst > 0:
            stage = "emerging"
        elif burst > 0.01:
            stage = "growing"
        elif burst < -0.01:
            stage = "declining"
        else:
            stage = "mature/stable"
        rows.append({
            "term": term, "total": s["total"],
            "recent_count": s["recent"], "baseline_count": s["baseline"],
            "recent_rate": round(recent_rate, 4),
            "baseline_rate": round(baseline_rate, 4),
            "burst": burst, "rate_ratio": ratio,
            "first_year": s["first_year"], "last_year": s["last_year"],
            "by_year": {str(y): s["by_year"].get(y, 0)
                        for y in range(years[0], years[-1] + 1)},
            "stage": stage,
        })
    rows.sort(key=lambda r: (-r["burst"], r["term"]))
    windows = {"recent_window": [recent_start, last],
               "baseline_window": [years[0], recent_start - 1] if baseline_years else None,
               "records_recent": n_recent, "records_baseline": n_baseline,
               "recent_years": n_recent_years, "baseline_years": n_baseline_years}
    return rows, windows


def citation_velocity(records, cfg):
    years = sorted({r["year"] for r in records})
    current = cfg.get("current_year", years[-1] if years else 0)
    rows = []
    for r in records:
        age = max(current - r["year"] + 1, 1)
        rows.append({"id": r["id"], "year": r["year"], "title": r["title"],
                     "citations": r["citations"], "age_years": age,
                     "velocity": round(r["citations"] / age, 3),
                     "terms": r["terms"]})
    rows.sort(key=lambda x: (-x["velocity"], -x["citations"], x["id"]))
    return rows


def concentration(records, field):
    """HHI + top share for a categorical field (venue) or list field (authors)."""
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
    """Per maturity stage, pick representative papers by combined criteria:
    citation velocity within stage, term centrality (covers stage terms),
    and earliest occurrence (method-originator candidate). Each pick
    carries its rationale; total citations alone never decides."""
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
            picks.append({"id": r["id"], "year": r["year"], "title": r["title"],
                          "citations": r["citations"],
                          "velocity": round(r["_velocity"], 3),
                          "stage_terms_covered": sorted(set(r["terms"]) & tset),
                          "rationale": why})

        by_velocity = sorted(pool, key=lambda r: (-r["_velocity"], r["id"]))
        if by_velocity:
            add(by_velocity[0], "highest citation velocity in stage")
        by_coverage = sorted(pool, key=lambda r: (-r["_coverage"], -r["_velocity"], r["id"]))
        if by_coverage:
            add(by_coverage[0], "broadest coverage of stage terms")
        earliest = min(pool, key=lambda r: (r["year"], r["id"]))
        add(earliest, "earliest work in stage (originator candidate)")
        latest = max(pool, key=lambda r: (r["year"], -r["_velocity"]))
        add(latest, "most recent work in stage (current frontier marker)")
        out[stage] = {"terms": sorted(tset), "pool_size": len(pool),
                      "representatives": picks}
    for r in records:
        r.pop("_velocity", None)
        r.pop("_coverage", None)
    return out


def gap_candidates(records, terms, cfg):
    """Candidates only. A candidate becomes a gap claim only after the
    exclusion-evidence procedure in SKILL.md (documented search that
    would have found the work if it existed)."""
    top_n = cfg.get("top_n", 15)
    top_terms = [t["term"] for t in terms[:top_n]]
    cooccur = Counter()
    for r in records:
        ts = sorted(set(r["terms"]) & set(top_terms))
        for i in range(len(ts)):
            for j in range(i + 1, len(ts)):
                cooccur[(ts[i], ts[j])] += 1
    never = []
    for i in range(len(top_terms)):
        for j in range(i + 1, len(top_terms)):
            pair = tuple(sorted((top_terms[i], top_terms[j])))
            if cooccur.get(pair, 0) == 0:
                never.append({"pair": list(pair), "cooccurrences": 0,
                              "kind": "unexplored_intersection_candidate"})
    abandoned = []
    years = sorted({r["year"] for r in records})
    last = years[-1] if years else 0
    for t in terms:
        if t["total"] >= cfg.get("min_term_support", 5) and t["last_year"] <= last - 3:
            abandoned.append({"term": t["term"], "last_year": t["last_year"],
                              "total": t["total"],
                              "kind": "abandoned_topic_candidate"})
    return {"unexplored_intersections": never[:20],
            "abandoned_topics": abandoned,
            "note": "Candidates only — verify with documented exclusion "
                    "search before claiming a research gap."}


# ---------------------------------------------------------------- report

def render_md(result):
    L = []
    L.append("# Trend analysis — computed tables")
    L.append("")
    c = result["corpus"]
    L.append(f"Corpus: {c['records_used']} records used, "
             f"{c['records_rejected']} rejected (see problems). "
             f"Span {c['span'][0]}–{c['span'][1]}. "
             f"Recent window {result['windows']['recent_window']}, "
             f"baseline {result['windows']['baseline_window']}.")
    L.append("")
    L.append("## Yearly volume")
    L.append("")
    L.append("| year | count | share | YoY | 3y MA |")
    L.append("|---|---|---|---|---|")
    for r in result["yearly"]:
        yoy = "—" if r["yoy"] is None else f"{r['yoy']:+.1%}"
        L.append(f"| {r['year']} | {r['count']} | {r['share']:.1%} | {yoy} | {r['ma3']} |")
    s = result["yearly_summary"]
    L.append("")
    L.append(f"CAGR (first→last nonzero year): {s['cagr']}. "
             f"Candidate inflections (smoothed sign change): "
             f"{s['candidate_inflections'] or 'none'}.")
    L.append("")
    L.append("## Terms by burst (recent rate − baseline rate)")
    L.append("")
    L.append("| term | total | recent | baseline | burst | ratio | first | stage |")
    L.append("|---|---|---|---|---|---|---|---|")
    for t in result["terms"]:
        ratio = "—" if t["rate_ratio"] is None else f"{t['rate_ratio']}×"
        L.append(f"| {t['term']} | {t['total']} | {t['recent_count']} | "
                 f"{t['baseline_count']} | {t['burst']:+.4f} | {ratio} | "
                 f"{t['first_year']} | {t['stage']} |")
    L.append("")
    L.append("Stage criteria: emerging = recent support ≥ min_recent and "
             "rate ratio ≥ 2 (or no baseline presence) with positive burst; "
             "growing = burst > 0.01; declining = burst < −0.01; "
             "otherwise mature/stable. Rates are per-record shares within "
             "each window, so corpus growth alone cannot create a burst.")
    L.append("")
    L.append("## Citation-velocity leaders (citations / age in years)")
    L.append("")
    L.append("| id | year | citations | velocity |")
    L.append("|---|---|---|---|")
    for r in result["velocity_leaders"][:10]:
        L.append(f"| {r['id']} | {r['year']} | {r['citations']} | {r['velocity']} |")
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
        L.append(f"### {stage} (pool {info['pool_size']} papers; terms: "
                 f"{', '.join(info['terms'])})")
        for p in info["representatives"]:
            L.append(f"- {p['id']} ({p['year']}, {p['citations']} cit, "
                     f"velocity {p['velocity']}) — {p['rationale']}")
        L.append("")
    L.append("## Gap candidates (not gap claims)")
    L.append("")
    g = result["gap_candidates"]
    for n in g["unexplored_intersections"]:
        L.append(f"- Unexplored intersection candidate: "
                 f"{n['pair'][0]} × {n['pair'][1]} (0 co-occurrences)")
    for a in g["abandoned_topics"]:
        L.append(f"- Abandoned-topic candidate: {a['term']} "
                 f"(last seen {a['last_year']}, {a['total']} papers)")
    L.append("")
    L.append(g["note"])
    return "\n".join(L) + "\n"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("records")
    ap.add_argument("--config")
    ap.add_argument("--out-json", default="trend_tables.json")
    ap.add_argument("--out-md", default="trend_report.md")
    args = ap.parse_args()

    cfg = {}
    if args.config:
        with open(args.config, encoding="utf-8") as f:
            cfg = json.load(f)

    records, problems = load_records(args.records)
    merge_log = apply_aliases(records, cfg.get("aliases", {}))

    yearly, ysummary = yearly_series(records)
    terms, windows = term_stats(records, cfg)
    velocity = citation_velocity(records, cfg)
    result = {
        "corpus": {"records_used": len(records),
                   "records_rejected": len(problems),
                   "problems": problems,
                   "span": ysummary.get("span", [None, None]),
                   "alias_merges": merge_log},
        "windows": windows,
        "yearly": yearly,
        "yearly_summary": ysummary,
        "terms": terms,
        "velocity_leaders": velocity[: cfg.get("top_n", 15)],
        "concentration": [concentration(records, "venue"),
                          concentration(records, "authors")],
        "representatives": stage_representatives(records, terms, cfg),
        "gap_candidates": gap_candidates(records, terms, cfg),
        "config_used": cfg,
    }
    with open(args.out_json, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2, sort_keys=True)
    with open(args.out_md, "w", encoding="utf-8") as f:
        f.write(render_md(result))
    stages = Counter(t["stage"] for t in terms)
    print(f"records={len(records)} rejected={len(problems)} "
          f"terms={len(terms)} stages={dict(stages)} "
          f"inflections={len(ysummary.get('candidate_inflections', []))}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
