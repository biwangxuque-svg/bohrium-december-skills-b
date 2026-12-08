#!/usr/bin/env python3
"""Scoring ledger for research-topic evaluation (stdlib only).

Reads a JSON ledger: criteria+weights declared up front, per-topic
sharpened question, per-criterion scores each carrying evidence
references (or null = cannot assess), and a risk register. Emits a
JSON report and a Markdown comparison table.

Rules enforced mechanically:
- Weights are normalized; criteria/weights come from the config in
  the input, i.e. declared before scoring, never fitted afterwards.
- A criterion scored null (missing evidence) is EXCLUDED from the
  weighted mean and the weights renormalize over assessed criteria.
  It is never zeroed. Coverage (assessed weight / total weight) is
  reported, and any topic with coverage < 1 is ranked provisionally.
- A score with no evidence references is rejected as invalid:
  scores must be accompanied by their evidence.
- A topic whose sharpened question lacks required fields (object,
  variables, baseline, falsifiable condition) is flagged
  needs_sharpening and excluded from the ranking, not scored as-is.
- Sensitivity: each criterion weight is perturbed x0.8 and x1.25
  (renormalized); per-topic rank ranges and pairwise rank flips are
  reported. A ranking that flips under small perturbations is
  reported as unstable in that region.

Usage:
  python3 evaluate_topics.py ledger.json --out report.json --md table.md
Exit codes: 0 ok, 1 validation problems found, 2 bad input.
"""
import argparse
import json
import sys

SHARPENING_FIELDS = ["object", "variables", "baseline", "falsifiable"]
DELTA_TYPES = {"new_question", "new_method", "new_population",
               "new_combination", "conclusion_revision", "none_found"}


def load(path):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def validate(ledger):
    problems = []
    criteria = ledger.get("criteria") or []
    if not criteria:
        problems.append("no criteria declared")
    ids = [c.get("id") for c in criteria]
    if len(ids) != len(set(ids)):
        problems.append("duplicate criterion ids")
    for c in criteria:
        if not isinstance(c.get("weight"), (int, float)) or c["weight"] <= 0:
            problems.append(f"criterion {c.get('id')}: weight must be > 0")
    crit_ids = set(ids)
    for t in ledger.get("topics", []):
        tid = t.get("id", "?")
        scores = t.get("scores") or {}
        for cid, entry in scores.items():
            if cid not in crit_ids:
                problems.append(f"{tid}: score for undeclared criterion {cid}")
                continue
            if entry is None:
                continue
            s = entry.get("score")
            if not isinstance(s, (int, float)) or not (0 <= s <= 5):
                problems.append(f"{tid}/{cid}: score must be 0-5 or null")
            ev = entry.get("evidence") or []
            if not ev:
                problems.append(
                    f"{tid}/{cid}: score without evidence references (invalid)")
            for e in ev:
                if not e.get("source") or not e.get("locator"):
                    problems.append(
                        f"{tid}/{cid}: evidence entry missing source/locator")
            dt = entry.get("delta_type")
            if dt is not None and dt not in DELTA_TYPES:
                problems.append(f"{tid}/{cid}: unknown delta_type {dt}")
    return problems


def sharpening_gaps(topic):
    q = topic.get("sharpened_question") or {}
    return [f for f in SHARPENING_FIELDS if not str(q.get(f, "")).strip()]


def weighted_score(topic, weights):
    """Return (score or None, coverage, assessed_ids, missing_ids)."""
    total_w = sum(weights.values())
    num = 0.0
    den = 0.0
    assessed, missing = [], []
    for cid, w in weights.items():
        entry = (topic.get("scores") or {}).get(cid)
        if entry is None:
            missing.append(cid)
            continue
        assessed.append(cid)
        num += w * float(entry["score"])
        den += w
    if den == 0:
        return None, 0.0, assessed, missing
    return num / den, den / total_w, assessed, missing


def rank_topics(topics, weights):
    scored = []
    for t in topics:
        s, cov, assessed, missing = weighted_score(t, weights)
        scored.append({"id": t["id"], "score": s, "coverage": cov,
                       "assessed": assessed, "missing": missing})
    scored.sort(key=lambda r: (r["score"] is None,
                               -(r["score"] or 0), r["id"]))
    rank = 0
    prev = None
    for i, r in enumerate(scored, 1):
        if r["score"] is None:
            r["rank"] = None
            continue
        if prev is None or abs(r["score"] - prev) > 1e-9:
            rank = i
            prev = r["score"]
        r["rank"] = rank
    return scored


def sensitivity(topics, weights):
    base = {r["id"]: r["rank"] for r in rank_topics(topics, weights)}
    rank_range = {tid: [rk, rk] for tid, rk in base.items() if rk is not None}
    flips = []
    tie_breaks = []
    scenarios = []
    for cid in weights:
        for factor in (0.8, 1.25):
            w2 = dict(weights)
            w2[cid] = w2[cid] * factor
            tot = sum(w2.values())
            w2 = {k: v / tot for k, v in w2.items()}
            scenarios.append((f"{cid} x{factor}", w2))
    for name, w2 in scenarios:
        ranks = {r["id"]: r["rank"] for r in rank_topics(topics, w2)}
        for tid, rk in ranks.items():
            if rk is None:
                continue
            lo, hi = rank_range[tid]
            rank_range[tid] = [min(lo, rk), max(hi, rk)]
        ids = [t for t in base if base[t] is not None]
        for i in range(len(ids)):
            for j in range(i + 1, len(ids)):
                a, b = ids[i], ids[j]
                if (base[a] - base[b]) * (ranks[a] - ranks[b]) < 0:
                    flips.append({"pair": [a, b], "scenario": name,
                                  "base_ranks": [base[a], base[b]],
                                  "perturbed_ranks": [ranks[a], ranks[b]]})
                elif base[a] == base[b] and ranks[a] != ranks[b]:
                    tie_breaks.append({"pair": [a, b], "scenario": name,
                                       "base_ranks": [base[a], base[b]],
                                       "perturbed_ranks": [ranks[a], ranks[b]]})
    return {"rank_range": rank_range, "flips": flips,
            "tie_breaks": tie_breaks,
            "scenarios_run": len(scenarios)}


def build_report(ledger):
    problems = validate(ledger)
    criteria = ledger.get("criteria") or []
    tot = sum(c["weight"] for c in criteria) or 1.0
    weights = {c["id"]: c["weight"] / tot for c in criteria}
    topics = ledger.get("topics") or []
    rankable, needs = [], []
    for t in topics:
        gaps = sharpening_gaps(t)
        if gaps:
            needs.append({"id": t.get("id"), "gaps": gaps})
        else:
            rankable.append(t)
    ranking = rank_topics(rankable, weights)
    sens = sensitivity(rankable, weights) if rankable else {
        "rank_range": {}, "flips": [], "tie_breaks": [], "scenarios_run": 0}
    by_id = {t["id"]: t for t in rankable}
    rows = []
    for r in ranking:
        t = by_id[r["id"]]
        rows.append({
            "id": r["id"], "title": t.get("title", ""),
            "rank": r["rank"],
            "weighted_score": (round(r["score"], 4)
                               if r["score"] is not None else None),
            "coverage": round(r["coverage"], 4),
            "provisional": r["coverage"] < 1.0 - 1e-9,
            "cannot_assess": r["missing"],
            "rank_range_under_perturbation": sens["rank_range"].get(r["id"]),
            "per_criterion": {
                cid: ({"score": (t.get("scores") or {})[cid]["score"],
                       "evidence": (t.get("scores") or {})[cid].get("evidence", []),
                       "delta_type": (t.get("scores") or {})[cid].get("delta_type")}
                      if (t.get("scores") or {}).get(cid) is not None
                      else "cannot_assess")
                for cid in weights},
            "risks": t.get("risks", []),
            "improvement_suggestions": t.get("improvement_suggestions", []),
        })
    return {
        "weights_normalized": {k: round(v, 4) for k, v in weights.items()},
        "validation_problems": problems,
        "needs_sharpening": needs,
        "ranking": rows,
        "sensitivity": sens,
        "notes": [
            "Missing evidence is excluded and weights renormalized; "
            "it is never scored as zero.",
            "Topics with coverage < 1 are ranked provisionally.",
            "Rank flips under x0.8/x1.25 single-weight perturbations "
            "mark unstable regions of the ranking.",
        ],
    }


def to_markdown(report, ledger):
    crit = [c["id"] for c in ledger.get("criteria", [])]
    lines = ["# Topic evaluation — comparison table", ""]
    lines.append("Weights (normalized, declared before scoring): " +
                 ", ".join(f"{k}={v}" for k, v in
                           report["weights_normalized"].items()))
    lines.append("")
    head = ["rank", "topic", "score", "coverage"] + crit + ["rank range"]
    lines.append("| " + " | ".join(head) + " |")
    lines.append("|" + "---|" * len(head))
    for r in report["ranking"]:
        cells = [str(r["rank"]), f"{r['id']} {r['title']}",
                 ("—" if r["weighted_score"] is None
                  else f"{r['weighted_score']:.2f}"),
                 f"{r['coverage']:.2f}" + (" (provisional)"
                                            if r["provisional"] else "")]
        for cid in crit:
            v = r["per_criterion"][cid]
            cells.append("cannot assess" if v == "cannot_assess"
                         else str(v["score"]))
        rr = r["rank_range_under_perturbation"]
        cells.append(f"{rr[0]}–{rr[1]}" if rr else "—")
        lines.append("| " + " | ".join(cells) + " |")
    lines.append("")
    if report["needs_sharpening"]:
        lines.append("## Needs sharpening (not scored as-is)")
        for n in report["needs_sharpening"]:
            lines.append(f"- {n['id']}: missing {', '.join(n['gaps'])}")
        lines.append("")
    flips = report["sensitivity"]["flips"]
    lines.append(f"## Sensitivity ({report['sensitivity']['scenarios_run']} "
                 "single-weight perturbations, x0.8 / x1.25)")
    if flips:
        for f in flips:
            lines.append(f"- Rank flip {f['pair'][0]} vs {f['pair'][1]} "
                         f"under {f['scenario']}: base {f['base_ranks']} "
                         f"-> perturbed {f['perturbed_ranks']}")
    else:
        lines.append("- No pairwise rank flips under any perturbation.")
    for f in report["sensitivity"].get("tie_breaks", []):
        lines.append(f"- Base tie {f['pair'][0]} = {f['pair'][1]} breaks "
                     f"under {f['scenario']}: perturbed {f['perturbed_ranks']} "
                     "(the tie is weight-dependent, not a finding)")
    lines.append("")
    lines.append("## Cannot-assess and risks")
    for r in report["ranking"]:
        if r["cannot_assess"]:
            lines.append(f"- {r['id']}: cannot assess "
                         f"{', '.join(r['cannot_assess'])} "
                         "(excluded from score, not zeroed)")
        for risk in r["risks"]:
            lines.append(f"- {r['id']} risk: {risk}")
    lines.append("")
    lines.append("## Improvement suggestions")
    for r in report["ranking"]:
        for s in r["improvement_suggestions"]:
            lines.append(f"- {r['id']}: {s}")
    return "\n".join(lines) + "\n"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("ledger")
    ap.add_argument("--out", default="report.json")
    ap.add_argument("--md", default="comparison.md")
    args = ap.parse_args()
    try:
        ledger = load(args.ledger)
    except (OSError, json.JSONDecodeError) as exc:
        print(f"bad input: {exc}", file=sys.stderr)
        return 2
    report = build_report(ledger)
    with open(args.out, "w", encoding="utf-8") as fh:
        json.dump(report, fh, ensure_ascii=False, indent=2)
    with open(args.md, "w", encoding="utf-8") as fh:
        fh.write(to_markdown(report, ledger))
    for r in report["ranking"]:
        print(f"{r['id']}: rank={r['rank']} score={r['weighted_score']} "
              f"coverage={r['coverage']} provisional={r['provisional']} "
              f"cannot_assess={r['cannot_assess']}")
    for n in report["needs_sharpening"]:
        print(f"{n['id']}: needs_sharpening gaps={n['gaps']}")
    print(f"flips={len(report['sensitivity']['flips'])} "
          f"problems={len(report['validation_problems'])}")
    return 1 if report["validation_problems"] else 0


if __name__ == "__main__":
    sys.exit(main())
