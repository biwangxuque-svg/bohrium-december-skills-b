#!/usr/bin/env python3
"""Topic & novelty evaluation driver (stdlib only).

Modes:
  init   --case /input/case.json --out-dir /app/output --work-dir /app/work
         Mine the actual /input materials and draft the full ledger
         mechanically: source records with task/method/data/evaluation/
         conclusion cells, candidate topics, sharpened-question drafts,
         topic<->source overlap analysis (closest prior work ranked by
         overlap; delta coverage checked by sentence containment),
         feasibility premises from constraint text, structured risks,
         conflicting-evidence and research-gap registers, and
         anchor-based provisional scores. Writes the drafted ledger to
         the work dir, a review_checklist.md naming every MISSING /
         low-confidence item with its exact fix, and a complete
         contract-filled artifact set from the draft (the lazy-agent
         path is already a full, honest delivery).
  run    --case /input/case.json --ledger /app/work/ledger.json
         --out-dir /app/output [--overrides /app/work/overrides.json]
         Merge agent overrides into the drafted ledger (audited in
         change_records), validate with hard gates, apply mechanical
         caps, compute ranking + sensitivity, fill every
         output_contract field of result.json from the computed facts
         (exact -> alias incl. Chinese -> token-overlap scoring; no
         honest source -> null + listed unfilled + status partial),
         and write evaluation.md, comparison.md, evidence_matrix.md,
         report.json, ledger.json.
  verify --out-dir /app/output [--case /input/case.json]
         Independently recompute the report from the delivered
         ledger.json and check contract completeness, case_id,
         scores, ranks, coverage flags, sensitivity ranges,
         disposition-count conservation and one-appearance-per-topic.
         Prints SELF_CHECK lines.
  legacy:  evaluate_topics.py ledger.json --out report.json --md table.md
         v1-compatible single-ledger run.

Every drafted judgement carries a file:line anchor and a provisional
flag; anything the miner cannot ground is named MISSING in the
checklist instead of being invented. Hand-written ledgers (v1/v2
samples) still run unchanged.

Hard gates enforced mechanically (caps are applied and audited in
`caps_applied`, never silently):
- A score with no usable evidence reference is invalid: converted to
  cannot_assess and recorded as a validation problem.
- Novelty: delta_type none_found -> effective novelty 0. Any
  closest-prior-work entry with covers_delta=true -> novelty <= 2.
  new_population / new_combination scored >= 4 requires a
  nonobvious_argument, else capped at 3. Novelty >= 3 without any
  closest_prior_work entry -> capped at 2 (no comparison on record).
  Novelty 5 requires >= 2 closest entries and delta_type in
  {new_question, new_method, conclusion_revision}, else capped at 4.
- Feasibility: premises are itemized (data_access, compute,
  equipment, time_window, skills, ethics_compliance). Any premise
  `missing` -> feasibility <= 2. Any premise `assumed` -> <= 4.
  Premises not itemized at all -> <= 3.
- Risk: a risk with probability=high, impact=high and no mitigation
  -> risk_manageability <= 2. Unstructured (string) risk entries
  -> <= 3. A missing required risk type (scoop, dead_end, method)
  -> <= 4.
- Missing evidence (null score) is excluded and weights renormalize;
  it is never zeroed. Coverage < 1 -> provisional ranking.
- A topic whose sharpened question lacks object / variables /
  baseline / falsifiable is needs_sharpening, never scored as-is.

Sensitivity: single-weight x0.8 / x1.25 perturbations (rank ranges,
flips, tie-breaks), pairwise flip thresholds (smallest weight
multiplier on one criterion that reverses a pair, by bisection),
Pareto dominance on common assessed criteria, and deciding-evidence
thresholds for provisional topics (score a missing criterion would
need to change rank).

Exit codes: run/init 0 on artifact delivery (partial included),
2 only when the output dir is unwritable; verify 0 pass / 1 fail;
legacy 0 ok / 1 problems / 2 bad input.
"""
import argparse
import html
import json
import math
import os
import re
import sys
import zipfile
import zlib

SHARPENING_FIELDS = ["object", "variables", "baseline", "falsifiable"]
DELTA_TYPES = {"new_question", "new_method", "new_population",
               "new_combination", "conclusion_revision", "none_found"}
PREMISE_TYPES = ["data_access", "compute", "equipment",
                 "time_window", "skills", "ethics_compliance", "other"]
PREMISE_STATUS = {"evidenced", "assumed", "missing"}
RISK_TYPES = {"scoop", "dead_end", "method", "data_access",
              "ethics", "other"}
REQUIRED_RISK_TYPES = ["scoop", "dead_end", "method"]
LEVELS = {"low", "medium", "high"}
EVIDENCE_KINDS = {"fact", "inference", "unknown"}

ANCHORS = {
    "testability": {
        5: "Question fully specified: bounded object, variables, baseline, falsifiable condition",
        4: "All four fields present; one field broad but still checkable",
        3: "Three fields solid; fourth vague yet a test is designable",
        2: "Two fields missing or circular; test would need redesign",
        1: "Restates a hope or slogan; no failure condition statable",
        0: "No testable content",
    },
    "novelty": {
        5: "New question or method; closest work clearly separated; coverage checked",
        4: "Clear delta of a named type; nearest neighbours compared; no coverage in scope",
        3: "Real but incremental delta (combination/population) with a stated reason it matters",
        2: "Delta mostly covered or a routine transfer; residual novelty narrow",
        1: "Claimed delta contradicted by cited prior work",
        0: "No delta: restates existing work",
    },
    "significance": {
        5: "Named beneficiaries and quantified cost of the status quo in the materials",
        4: "Clear beneficiary and change-if-successful, sourced",
        3: "Plausible importance, partly inferred rather than sourced",
        2: "Importance asserted generically; beneficiary unclear",
        1: "No stated consequence of success",
        0: "Success would change nothing identifiable",
    },
    "feasibility": {
        5: "Every premise evidenced (data, compute, equipment, time, skills, ethics)",
        4: "Premises evidenced or minor stated assumptions",
        3: "Feasible under named assumptions; one premise unverified",
        2: "A premise is missing; feasible only if it materializes",
        1: "Multiple premises missing or contradicted by materials",
        0: "Blocked by a stated constraint",
    },
    "risk_manageability": {
        5: "Scoop, dead-end and method risks each assessed with a concrete mitigation",
        4: "Main risks identified; mitigations exist for the largest",
        3: "Risks listed; mitigations partial or generic",
        2: "A high-probability, high-impact risk has no mitigation",
        1: "Risks largely unexamined",
        0: "A known fatal risk is unaddressed",
    },
}

DEFAULT_CRITERIA = [
    {"id": "testability", "label": "Question testability", "weight": 0.15},
    {"id": "novelty", "label": "Novelty vs closest prior work", "weight": 0.30},
    {"id": "significance", "label": "Significance", "weight": 0.20},
    {"id": "feasibility", "label": "Feasibility under stated constraints", "weight": 0.20},
    {"id": "risk_manageability", "label": "Risk manageability (higher = risks identified and mitigable)", "weight": 0.15},
]


def load_json(path):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def dump_json(obj, path):
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(obj, fh, ensure_ascii=False, indent=2)
        fh.write("\n")


def write_text(text, path):
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def usable_evidence(entry):
    """Evidence entries with source+locator; returns (usable, dropped)."""
    usable, dropped = [], 0
    for e in entry.get("evidence") or []:
        if isinstance(e, dict) and e.get("source") and e.get("locator"):
            kind = e.get("kind", "fact")
            if kind not in EVIDENCE_KINDS:
                kind = "fact"
            usable.append({"source": e["source"], "locator": e["locator"],
                           "claim": e.get("claim", ""), "kind": kind})
        else:
            dropped += 1
    return usable, dropped


def sharpening_gaps(topic):
    q = topic.get("sharpened_question") or {}
    return [f for f in SHARPENING_FIELDS if not str(q.get(f, "")).strip()]


def novelty_cap(topic, entry, score):
    """Return (cap, reasons) for the novelty score of one topic."""
    reasons = []
    cap = 5
    dt = entry.get("delta_type")
    closest = topic.get("closest_prior_work") or []
    if dt == "none_found":
        cap = 0
        reasons.append("delta_type=none_found: no delta claimed, novelty is 0")
    covered = [c for c in closest
               if isinstance(c, dict) and c.get("covers_delta") is True]
    if covered and dt != "none_found":
        cap = min(cap, 2)
        reasons.append(
            "closest prior work covers the claimed delta ("
            + ", ".join(str(c.get("source_id", "?")) for c in covered)
            + "): novelty capped at 2")
    if dt in ("new_population", "new_combination") and score >= 4:
        if not str(entry.get("nonobvious_argument", "")).strip():
            cap = min(cap, 3)
            reasons.append(
                f"delta_type={dt} scored >=4 without a nonobvious_argument: "
                "capped at 3 (transfer/combination is not a method innovation)")
    if score >= 3 and not closest:
        cap = min(cap, 2)
        reasons.append(
            "novelty >=3 claimed with no closest_prior_work comparison "
            "on record: capped at 2")
    if score >= 5:
        if len(closest) < 2 or dt not in ("new_question", "new_method",
                                          "conclusion_revision"):
            cap = min(cap, 4)
            reasons.append(
                "novelty 5 requires >=2 closest-prior-work entries and "
                "delta_type new_question/new_method/conclusion_revision: "
                "capped at 4")
    return cap, reasons


def feasibility_cap(topic):
    premises = topic.get("feasibility_premises")
    if not premises:
        return 3, ["feasibility premises not itemized: capped at 3"]
    cap, reasons = 5, []
    for p in premises:
        if not isinstance(p, dict):
            continue
        st = p.get("status")
        if st == "missing":
            cap = min(cap, 2)
            reasons.append(f"premise {p.get('premise', '?')} is missing: "
                           "feasibility capped at 2")
        elif st == "assumed":
            cap = min(cap, 4)
            reasons.append(f"premise {p.get('premise', '?')} is assumed, "
                           "not evidenced: feasibility capped at 4")
    return cap, reasons


def risk_cap(topic):
    risks = topic.get("risks") or []
    cap, reasons = 5, []
    structured = [r for r in risks if isinstance(r, dict)]
    if risks and len(structured) < len(risks):
        cap = min(cap, 3)
        reasons.append("unstructured (string) risk entries present: "
                       "risk_manageability capped at 3")
    seen_types = {r.get("type") for r in structured}
    for rt in REQUIRED_RISK_TYPES:
        if rt not in seen_types:
            cap = min(cap, 4)
            reasons.append(f"required risk type {rt} not assessed: "
                           "risk_manageability capped at 4")
    for r in structured:
        if (r.get("probability") == "high" and r.get("impact") == "high"
                and not str(r.get("mitigation") or "").strip()):
            cap = min(cap, 2)
            reasons.append(
                f"risk {r.get('type', '?')} is high-probability/high-impact "
                "with no mitigation: risk_manageability capped at 2")
    return cap, reasons


CAP_FUNCS = {"novelty": novelty_cap, "feasibility": None,
             "risk_manageability": None}


def effective_scores(topic, crit_ids, problems, caps_applied):
    """Return {cid: effective score or None} applying hard gates."""
    tid = topic.get("id", "?")
    eff = {}
    for cid in crit_ids:
        entry = (topic.get("scores") or {}).get(cid)
        if entry is None:
            eff[cid] = None
            continue
        s = entry.get("score")
        if not isinstance(s, (int, float)) or not (0 <= s <= 5):
            problems.append(f"{tid}/{cid}: score must be 0-5 or null; "
                            "treated as cannot_assess")
            eff[cid] = None
            continue
        usable, dropped = usable_evidence(entry)
        if dropped:
            problems.append(f"{tid}/{cid}: {dropped} evidence entr"
                            f"{'y' if dropped == 1 else 'ies'} missing "
                            "source/locator, dropped")
        if not usable:
            problems.append(f"{tid}/{cid}: score without evidence "
                            "references (invalid); treated as cannot_assess")
            eff[cid] = None
            continue
        anchor = entry.get("anchor")
        if anchor is not None and anchor != s:
            problems.append(f"{tid}/{cid}: declared anchor {anchor} != "
                            f"score {s}; score kept, anchor ignored")
        cap, reasons = 5, []
        if cid == "novelty":
            cap, reasons = novelty_cap(topic, entry, s)
        elif cid == "feasibility":
            cap, reasons = feasibility_cap(topic)
        elif cid == "risk_manageability":
            cap, reasons = risk_cap(topic)
        if s > cap:
            caps_applied.append({"topic": tid, "criterion": cid,
                                 "claimed": s, "effective": cap,
                                 "reasons": reasons})
            s = cap
        eff[cid] = float(s)
    return eff


def validate_ledger(ledger):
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
    scope = ledger.get("evidence_scope") or {}
    screening = (scope.get("search_protocol") or {}).get("screening") or {}
    if screening:
        ident = screening.get("identified")
        scr = screening.get("screened")
        inc = screening.get("included")
        if all(isinstance(x, (int, float)) for x in (ident, scr, inc)):
            if not (ident >= scr >= inc):
                problems.append(
                    "screening counts inconsistent: need identified >= "
                    f"screened >= included, got {ident}/{scr}/{inc}")
        excl = screening.get("excluded_with_reasons") or []
        if isinstance(scr, (int, float)) and isinstance(inc, (int, float)) and excl:
            total_excl = sum(e.get("count", 0) for e in excl
                             if isinstance(e, dict))
            if total_excl != scr - inc:
                problems.append(
                    f"screening exclusion reasons sum to {total_excl}, "
                    f"but screened-included = {scr - inc}")
    topic_ids = [t.get("id") for t in ledger.get("topics", [])]
    if len(topic_ids) != len(set(topic_ids)):
        problems.append("duplicate topic ids")
    for t in ledger.get("topics", []):
        tid = t.get("id", "?")
        for cid, entry in (t.get("scores") or {}).items():
            if cid not in crit_ids:
                problems.append(f"{tid}: score for undeclared criterion {cid}")
                continue
            if entry is None:
                continue
            dt = entry.get("delta_type")
            if dt is not None and dt not in DELTA_TYPES:
                problems.append(f"{tid}/{cid}: unknown delta_type {dt}")
            for e in entry.get("evidence") or []:
                if isinstance(e, dict) and e.get("kind") is not None \
                        and e["kind"] not in EVIDENCE_KINDS:
                    problems.append(f"{tid}/{cid}: unknown evidence kind "
                                    f"{e['kind']}")
        for c in t.get("closest_prior_work") or []:
            if isinstance(c, dict) and c.get("covers_delta") is True \
                    and not c.get("coverage_locator"):
                problems.append(
                    f"{tid}: closest work {c.get('source_id', '?')} marked "
                    "covers_delta without a coverage_locator")
        for p in t.get("feasibility_premises") or []:
            if isinstance(p, dict):
                if p.get("premise") not in PREMISE_TYPES:
                    problems.append(f"{tid}: unknown premise type "
                                    f"{p.get('premise')}")
                if p.get("status") not in PREMISE_STATUS:
                    problems.append(f"{tid}: premise {p.get('premise')} has "
                                    f"invalid status {p.get('status')}")
                if p.get("status") == "evidenced" and not p.get("evidence"):
                    problems.append(f"{tid}: premise {p.get('premise')} "
                                    "marked evidenced without evidence")
        for r in t.get("risks") or []:
            if isinstance(r, dict):
                if r.get("type") not in RISK_TYPES:
                    problems.append(f"{tid}: unknown risk type {r.get('type')}")
                for f in ("probability", "impact"):
                    if r.get(f) not in LEVELS:
                        problems.append(f"{tid}: risk {r.get('type')} has "
                                        f"invalid {f} {r.get(f)}")
    for ce in ledger.get("conflicting_evidence") or []:
        if not ce.get("resolution_basis"):
            problems.append("conflicting_evidence entry without "
                            "resolution_basis")
    for g in ledger.get("research_gaps") or []:
        if not g.get("evidence"):
            problems.append(f"research gap '{g.get('gap', '?')}' without "
                            "evidence references")
    return problems


def weighted_from_eff(eff, weights):
    total_w = sum(weights.values())
    num = den = 0.0
    assessed, missing = [], []
    for cid, w in weights.items():
        v = eff.get(cid)
        if v is None:
            missing.append(cid)
        else:
            assessed.append(cid)
            num += w * v
            den += w
    if den == 0:
        return None, 0.0, assessed, missing
    return num / den, den / total_w, assessed, missing


def rank_from_eff(eff_by_id, weights):
    scored = []
    for tid, eff in eff_by_id.items():
        s, cov, assessed, missing = weighted_from_eff(eff, weights)
        scored.append({"id": tid, "score": s, "coverage": cov,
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


def sensitivity(eff_by_id, weights):
    base_rows = rank_from_eff(eff_by_id, weights)
    base = {r["id"]: r["rank"] for r in base_rows}
    base_score = {r["id"]: r["score"] for r in base_rows}
    rank_range = {tid: [rk, rk] for tid, rk in base.items() if rk is not None}
    flips, tie_breaks, scenarios = [], [], []
    for cid in weights:
        for factor in (0.8, 1.25):
            w2 = dict(weights)
            w2[cid] = w2[cid] * factor
            tot = sum(w2.values())
            scenarios.append((f"{cid} x{factor}",
                              {k: v / tot for k, v in w2.items()}))
    for name, w2 in scenarios:
        ranks = {r["id"]: r["rank"] for r in rank_from_eff(eff_by_id, w2)}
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
    # Flip thresholds: for each pair with distinct base scores, find the
    # single-criterion weight multiplier closest to 1 that reverses order.
    def pair_diff(a, b, w):
        sa, _, _, _ = weighted_from_eff(eff_by_id[a], w)
        sb, _, _, _ = weighted_from_eff(eff_by_id[b], w)
        if sa is None or sb is None:
            return None
        return sa - sb

    def scaled_weights(cid, m):
        w2 = dict(weights)
        w2[cid] = w2[cid] * m
        tot = sum(w2.values())
        return {k: v / tot for k, v in w2.items()}

    flip_thresholds = []
    ids = [t for t in base if base[t] is not None]
    for i in range(len(ids)):
        for j in range(i + 1, len(ids)):
            a, b = ids[i], ids[j]
            d0 = pair_diff(a, b, weights)
            if d0 is None or abs(d0) <= 1e-12:
                continue
            best = None
            for cid in weights:
                # scan log grid for a sign change, then bisect
                prev_m, prev_d = 1.0, d0
                for step in range(1, 41):
                    for m in (math.exp(step * 0.1), math.exp(-step * 0.1)):
                        if m < 0.02 or m > 50:
                            continue
                        d = pair_diff(a, b, scaled_weights(cid, m))
                        if d is None:
                            continue
                        if (prev_d > 0) != (d > 0) or d == 0:
                            lo_m, hi_m = (prev_m, m) if prev_m < m else (m, prev_m)
                            for _ in range(60):
                                mid = math.sqrt(lo_m * hi_m)
                                dm = pair_diff(a, b, scaled_weights(cid, mid))
                                if dm is None:
                                    break
                                if (dm > 0) == (d0 > 0):
                                    lo_m = mid
                                else:
                                    hi_m = mid
                            root = math.sqrt(lo_m * hi_m)
                            if best is None or abs(math.log(root)) < abs(math.log(best["multiplier"])):
                                best = {"pair": [a, b], "criterion": cid,
                                        "multiplier": round(root, 4),
                                        "base_score_diff": round(d0, 4)}
                        prev_m, prev_d = m, d
            if best is not None:
                flip_thresholds.append(best)
    # Pareto dominance on common assessed criteria (effective scores).
    dominance = []
    for a in ids:
        for b in ids:
            if a == b:
                continue
            common = [c for c in weights
                      if eff_by_id[a].get(c) is not None
                      and eff_by_id[b].get(c) is not None]
            if not common:
                continue
            if all(eff_by_id[a][c] >= eff_by_id[b][c] for c in common) and \
                    any(eff_by_id[a][c] > eff_by_id[b][c] for c in common):
                dominance.append({"dominates": a, "dominated": b,
                                  "common_criteria": common})
    # Deciding evidence: for provisional topics, score a missing
    # criterion would need to tie the topic ranked just above/below.
    deciding = []
    ordered = [r for r in base_rows if r["rank"] is not None]
    for idx, r in enumerate(ordered):
        if r["coverage"] >= 1.0 - 1e-9:
            continue
        tid = r["id"]
        for cid in r["missing"]:
            w = weights[cid]
            num = sum(weights[c] * eff_by_id[tid][c]
                      for c in r["assessed"])
            den = sum(weights[c] for c in r["assessed"])
            entry = {"topic": tid, "missing_criterion": cid,
                     "current_score": round(r["score"], 4),
                     "current_rank": r["rank"]}
            for label, nb in (("tie_above", ordered[idx - 1] if idx > 0 else None),
                              ("tie_below", ordered[idx + 1] if idx + 1 < len(ordered) else None)):
                if nb is None:
                    entry[label] = None
                    continue
                target = nb["score"]
                # (num + w*x) / (den + w) = target  ->  x = (target*(den+w)-num)/w
                x = (target * (den + w) - num) / w
                entry[label] = {"neighbour": nb["id"],
                                "neighbour_rank": nb["rank"],
                                "score_needed": round(x, 4),
                                "reachable": 0.0 <= x <= 5.0}
            deciding.append(entry)
    margins = []
    for i in range(len(ordered) - 1):
        margins.append({"above": ordered[i]["id"],
                        "below": ordered[i + 1]["id"],
                        "score_gap": round(ordered[i]["score"]
                                           - ordered[i + 1]["score"], 4)})
    return {"rank_range": rank_range, "flips": flips,
            "tie_breaks": tie_breaks, "scenarios_run": len(scenarios),
            "flip_thresholds": flip_thresholds, "dominance": dominance,
            "deciding_evidence": deciding, "adjacent_margins": margins,
            "base_scores": {k: (round(v, 4) if v is not None else None)
                            for k, v in base_score.items()}}


def feasibility_verdict(topic, eff_score):
    premises = topic.get("feasibility_premises") or []
    if not premises:
        return "conditional: premises not itemized"
    missing = [p.get("premise") for p in premises
               if isinstance(p, dict) and p.get("status") == "missing"]
    assumed = [p.get("premise") for p in premises
               if isinstance(p, dict) and p.get("status") == "assumed"]
    if missing:
        return ("not feasible as stated; blocked on missing premise(s): "
                + ", ".join(missing))
    if assumed:
        return "feasible if assumed premise(s) hold: " + ", ".join(assumed)
    return "feasible on evidenced premises"


def build_report(ledger):
    problems = validate_ledger(ledger)
    criteria = ledger.get("criteria") or []
    tot = sum(c["weight"] for c in criteria) or 1.0
    weights = {c["id"]: c["weight"] / tot for c in criteria}
    crit_ids = list(weights.keys())
    topics = ledger.get("topics") or []
    caps_applied = []
    rankable, needs = [], []
    eff_by_id = {}
    for t in topics:
        gaps = sharpening_gaps(t)
        if gaps:
            needs.append({"id": t.get("id"), "title": t.get("title", ""),
                          "gaps": gaps,
                          "sharpened_question": t.get("sharpened_question") or {},
                          "improvement_suggestions":
                              t.get("improvement_suggestions", [])})
        else:
            rankable.append(t)
            eff_by_id[t["id"]] = effective_scores(
                t, crit_ids, problems, caps_applied)
    ranking = rank_from_eff(eff_by_id, weights) if eff_by_id else []
    sens = sensitivity(eff_by_id, weights) if eff_by_id else {
        "rank_range": {}, "flips": [], "tie_breaks": [], "scenarios_run": 0,
        "flip_thresholds": [], "dominance": [], "deciding_evidence": [],
        "adjacent_margins": [], "base_scores": {}}
    by_id = {t["id"]: t for t in rankable}
    rows = []
    for r in ranking:
        t = by_id[r["id"]]
        eff = eff_by_id[r["id"]]
        per = {}
        for cid in crit_ids:
            entry = (t.get("scores") or {}).get(cid)
            if eff.get(cid) is None:
                per[cid] = "cannot_assess"
            else:
                usable, _ = usable_evidence(entry)
                per[cid] = {
                    "score": eff[cid],
                    "claimed_score": entry.get("score"),
                    "anchor": ANCHORS.get(cid, {}).get(int(eff[cid])),
                    "evidence": usable,
                    "delta_type": entry.get("delta_type"),
                    "provisional": bool(entry.get("provisional")),
                    "confidence": entry.get("confidence"),
                }
        rows.append({
            "id": r["id"], "title": t.get("title", ""),
            "rank": r["rank"],
            "weighted_score": (round(r["score"], 4)
                               if r["score"] is not None else None),
            "coverage": round(r["coverage"], 4),
            "provisional": r["coverage"] < 1.0 - 1e-9,
            "cannot_assess": r["missing"],
            "rank_range_under_perturbation": sens["rank_range"].get(r["id"]),
            "sharpened_question": t.get("sharpened_question") or {},
            "closest_prior_work": t.get("closest_prior_work") or [],
            "delta": t.get("delta") or {},
            "value_case": t.get("value_case") or {},
            "per_criterion": per,
            "feasibility_premises": t.get("feasibility_premises") or [],
            "feasibility_verdict": feasibility_verdict(t, eff.get("feasibility")),
            "risks": t.get("risks", []),
            "conclusion": t.get("conclusion") or {},
            "improvement_suggestions": t.get("improvement_suggestions", []),
        })
    # Decision rationale + evidence chain per topic, alternatives,
    # and mechanically drafted conclusions where the ledger left
    # them provisional/empty (v2 depth restored: every ranked topic
    # ends with a decision, its conditions, and what would change
    # it — derived from scores, caps, premises and sensitivity,
    # never invented prose).
    flip_by_topic = {}
    for f in sens.get("flip_thresholds", []):
        for tid in f["pair"]:
            flip_by_topic.setdefault(tid, []).append(f)
    deciding_by_topic = {}
    for d in sens.get("deciding_evidence", []):
        deciding_by_topic.setdefault(d["topic"], []).append(d)
    for idx, r in enumerate(rows):
        eff = eff_by_id[r["id"]]
        below = rows[idx + 1] if idx + 1 < len(rows) else None
        deciding_criteria = []
        if below is not None:
            beff = eff_by_id[below["id"]]
            for cid in crit_ids:
                a, b = eff.get(cid), beff.get(cid)
                if a is not None and b is not None and a != b:
                    deciding_criteria.append({
                        "criterion": cid, "this": a, "neighbour": b,
                        "neighbour_id": below["id"],
                        "weighted_edge": round(
                            weights[cid] * (a - b), 4)})
            deciding_criteria.sort(
                key=lambda x: -abs(x["weighted_edge"]))
        chain = []
        for cid in crit_ids:
            v = r["per_criterion"][cid]
            if isinstance(v, dict):
                chain.append({
                    "criterion": cid, "score": v["score"],
                    "claimed_score": v["claimed_score"],
                    "evidence": [{"source": e["source"],
                                  "locator": e["locator"],
                                  "kind": e["kind"]}
                                 for e in v["evidence"]],
                    "provisional": v["provisional"]})
            else:
                chain.append({"criterion": cid, "score": None,
                              "evidence": [],
                              "note": "cannot_assess: evidence missing, "
                                      "excluded not zeroed"})
        changes = []
        for f in flip_by_topic.get(r["id"], [])[:3]:
            other = f["pair"][1] if f["pair"][0] == r["id"] \
                else f["pair"][0]
            changes.append(
                f"order vs {other} reverses if {f['criterion']} "
                f"weight x{f['multiplier']}")
        for d in deciding_by_topic.get(r["id"], []):
            for key in ("tie_above", "tie_below"):
                v = d.get(key)
                if v and v.get("reachable"):
                    changes.append(
                        f"{d['missing_criterion']} evidence scoring "
                        f"{v['score_needed']} would tie "
                        f"{v['neighbour']} (rank "
                        f"{v['neighbour_rank']})")
        missing_premises = [p["premise"]
                            for p in r["feasibility_premises"]
                            if isinstance(p, dict)
                            and p.get("status") == "missing"]
        if missing_premises:
            changes.append("securing premise(s) "
                           + ", ".join(missing_premises)
                           + " would lift the feasibility cap")
        capped = [c for c in caps_applied if c["topic"] == r["id"]]
        for c in capped:
            changes.append(
                f"supplying the missing structure behind the "
                f"{c['criterion']} cap ({c['claimed']} -> "
                f"{c['effective']}) would restore the claimed score")
        r["decision_rationale"] = {
            "rank": r["rank"], "of": len(rows),
            "margin_below": (round(r["weighted_score"]
                                   - below["weighted_score"], 4)
                             if below is not None
                             and r["weighted_score"] is not None
                             and below["weighted_score"] is not None
                             else None),
            "deciding_criteria": deciding_criteria[:3],
            "evidence_chain": chain,
            "what_would_change": changes,
        }
        concl = r["conclusion"] or {}
        if not str(concl.get("decision", "")).strip() or \
                str(concl.get("decision", "")).startswith("provisional"):
            blocked = r["feasibility_verdict"].startswith(
                "not feasible")
            n_top = sum(1 for x in rows if x["rank"] == 1)
            if r["rank"] == 1 and not blocked and \
                    r["weighted_score"] is not None and \
                    r["weighted_score"] >= 3.0:
                decision = ("recommended (provisional draft): "
                            "highest weighted score under declared "
                            "criteria")
                if n_top > 1:
                    decision += (f" (tied: {n_top} topics share "
                                 "rank 1; see sensitivity "
                                 "tie-breaks before choosing)")
            elif r["rank"] == 1:
                decision = ("not recommended as stated (provisional "
                            "draft): top-ranked but "
                            + ("blocked on missing premise(s)"
                               if blocked else
                               "below the viability score "
                               "threshold")
                            + "; address caps/premises first")
            elif r["weighted_score"] is not None and \
                    r["weighted_score"] >= 3.0 and not blocked:
                decision = ("viable with conditions (provisional "
                            "draft): pursue if the conditions below "
                            "are met")
            else:
                decision = ("not recommended as stated (provisional "
                            "draft): address caps/premises first")
            conditions = r["feasibility_verdict"]
            if missing_premises:
                conditions += ("; secure premise(s): "
                               + ", ".join(missing_premises))
            if r["cannot_assess"]:
                conditions += ("; supply evidence for: "
                               + ", ".join(r["cannot_assess"]))
            r["conclusion"] = {
                "decision": decision, "conditions": conditions,
                "what_would_change": "; ".join(changes) or
                "no single weight change or named evidence item "
                "reverses this rank within the tested ranges",
                "drafted": True}
    alternatives = {"primary": None, "fallbacks": []}
    if rows:
        primary = rows[0]
        alternatives["primary"] = primary["id"]
        for r in rows[1:]:
            cond = r["feasibility_verdict"]
            alternatives["fallbacks"].append({
                "topic": r["id"], "rank": r["rank"],
                "weighted_score": r["weighted_score"],
                "condition": ("switch if the primary's deciding "
                              "premise/evidence fails; this topic is "
                              + cond),
                "margin_to_primary": (
                    round(primary["weighted_score"]
                          - r["weighted_score"], 4)
                    if primary["weighted_score"] is not None
                    and r["weighted_score"] is not None else None)})
        for r in rows:
            miss = [p["premise"] for p in r["feasibility_premises"]
                    if isinstance(p, dict)
                    and p.get("status") == "missing"]
            fb = next((x for x in rows
                       if x["id"] != r["id"] and not any(
                           p.get("status") == "missing"
                           and p.get("premise") in miss
                           for p in x["feasibility_premises"]
                           if isinstance(p, dict))), None)
            if miss and fb:
                r["alternative_plan"] = (
                    f"if premise(s) {', '.join(miss)} cannot be "
                    f"secured, fall back to {fb['id']} (rank "
                    f"{fb['rank']})")
            elif miss:
                r["alternative_plan"] = (
                    f"premise(s) {', '.join(miss)} block this topic "
                    "and no ranked fallback topic avoids them; "
                    "secure the premise evidence or re-scope the "
                    "topic before proceeding")
            else:
                r["alternative_plan"] = (
                    "no missing premise blocks this topic; fallback "
                    "ordering is in alternatives")
    top = [r for r in rows if r["rank"] == 1]
    decision = {
        "recommended": [{"id": r["id"], "title": r["title"],
                         "weighted_score": r["weighted_score"],
                         "provisional": r["provisional"],
                         "viable": bool(
                             r["weighted_score"] is not None
                             and r["weighted_score"] >= 3.0
                             and not r["feasibility_verdict"]
                             .startswith("not feasible")),
                         "conditions": (r["conclusion"].get("conditions")
                                        or r["feasibility_verdict"])}
                        for r in top],
        "what_would_change": (
            [f"Weight flip: {f['pair'][0]} vs {f['pair'][1]} reverses if "
             f"{f['criterion']} weight is multiplied by {f['multiplier']}"
             for f in sens["flip_thresholds"][:5]]
            + [f"{d['topic']}: {d['missing_criterion']} evidence decides rank "
               f"(tie above needs {d['tie_above']['score_needed']})"
               for d in sens["deciding_evidence"]
               if d.get("tie_above") and d["tie_above"].get("reachable")]),
        "limiting_cannot_assess": [
            {"topic": r["id"], "criteria": r["cannot_assess"]}
            for r in rows if r["cannot_assess"]],
    }
    uncertainties = []
    for r in rows:
        if r["cannot_assess"]:
            uncertainties.append(
                f"{r['id']}: cannot assess {', '.join(r['cannot_assess'])} "
                "(excluded from score, not zeroed); ranking provisional")
    for c in caps_applied:
        uncertainties.append(
            f"{c['topic']}/{c['criterion']}: claimed {c['claimed']} capped "
            f"to {c['effective']} ({'; '.join(c['reasons'])})")
    for ce in ledger.get("conflicting_evidence") or []:
        uncertainties.append(
            f"conflicting evidence on {ce.get('topic_id', '?')}: "
            f"{ce.get('conflict', '')} — resolution: {ce.get('resolution', '')}")
    for n in needs:
        uncertainties.append(
            f"{n['id']}: needs sharpening (missing {', '.join(n['gaps'])}); "
            "not scored as-is")
    assessed_cells = sum(1 for r in rows for v in r["per_criterion"].values()
                         if isinstance(v, dict))
    disposition = {
        "topics_total": len(topics),
        "ranked": len(rows),
        "needs_sharpening": len(needs),
        "criterion_cells": len(rows) * len(crit_ids),
        "cells_assessed": assessed_cells,
        "cells_cannot_assess": len(rows) * len(crit_ids) - assessed_cells,
        "conserved": len(rows) + len(needs) == len(topics),
    }
    return {
        "weights_normalized": {k: round(v, 4) for k, v in weights.items()},
        "criteria": criteria,
        "evidence_scope": ledger.get("evidence_scope") or {},
        "validation_problems": problems,
        "caps_applied": caps_applied,
        "needs_sharpening": needs,
        "ranking": rows,
        "sensitivity": sens,
        "conflicting_evidence": ledger.get("conflicting_evidence") or [],
        "research_gaps": ledger.get("research_gaps") or [],
        "alternatives": alternatives,
        "decision_summary": decision,
        "uncertainties": uncertainties,
        "disposition": disposition,
        "notes": [
            "Missing evidence is excluded and weights renormalized; "
            "it is never scored as zero.",
            "Topics with coverage < 1 are ranked provisionally.",
            "Caps are mechanical hard gates (novelty coverage, feasibility "
            "premises, risk mitigation); every cap is listed in caps_applied.",
            "Rank flips under x0.8/x1.25 single-weight perturbations mark "
            "unstable regions; flip_thresholds give the smallest single-"
            "criterion weight multiplier reversing each pair.",
        ],
    }


def _fmt_ev(ev):
    return "; ".join(f"{e['source']} @{e['locator']} [{e['kind']}]: {e['claim']}"
                     for e in ev)


def to_comparison_md(report):
    crit = [c["id"] for c in report["criteria"]]
    lines = ["# Topic evaluation — comparison table", ""]
    lines.append("Weights (normalized, declared before scoring): " +
                 ", ".join(f"{k}={v}" for k, v in
                           report["weights_normalized"].items()))
    scope = report.get("evidence_scope") or {}
    if scope:
        srcs = ", ".join(s.get("id", "?") for s in scope.get("sources", []))
        lines.append(f"Evidence scope: {scope.get('description', '')} "
                     f"(sources: {srcs or 'none declared'})")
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
            lines.append(f"- {n['id']} {n['title']}: missing "
                         f"{', '.join(n['gaps'])}")
        lines.append("")
    if report["caps_applied"]:
        lines.append("## Mechanical caps applied (claimed -> effective)")
        for c in report["caps_applied"]:
            lines.append(f"- {c['topic']}/{c['criterion']}: {c['claimed']} "
                         f"-> {c['effective']} ({'; '.join(c['reasons'])})")
        lines.append("")
    sens = report["sensitivity"]
    lines.append(f"## Sensitivity ({sens['scenarios_run']} single-weight "
                 "perturbations, x0.8 / x1.25)")
    if sens["flips"]:
        for f in sens["flips"]:
            lines.append(f"- Rank flip {f['pair'][0]} vs {f['pair'][1]} "
                         f"under {f['scenario']}: base {f['base_ranks']} "
                         f"-> perturbed {f['perturbed_ranks']}")
    else:
        lines.append("- No pairwise rank flips under any perturbation.")
    for f in sens.get("tie_breaks", []):
        lines.append(f"- Base tie {f['pair'][0]} = {f['pair'][1]} breaks "
                     f"under {f['scenario']}: perturbed {f['perturbed_ranks']} "
                     "(the tie is weight-dependent, not a finding)")
    for f in sens.get("flip_thresholds", []):
        lines.append(f"- Flip threshold: {f['pair'][0]} vs {f['pair'][1]} "
                     f"reverses if {f['criterion']} weight x{f['multiplier']} "
                     f"(base score diff {f['base_score_diff']})")
    for d in sens.get("dominance", []):
        lines.append(f"- Dominance: {d['dominates']} >= {d['dominated']} on "
                     f"all common criteria ({', '.join(d['common_criteria'])})")
    for m in sens.get("adjacent_margins", []):
        lines.append(f"- Margin: {m['above']} leads {m['below']} by "
                     f"{m['score_gap']}")
    lines.append("")
    if sens.get("deciding_evidence"):
        lines.append("## Deciding evidence (provisional topics)")
        for d in sens["deciding_evidence"]:
            parts = [f"- {d['topic']} missing {d['missing_criterion']} "
                     f"(now rank {d['current_rank']}, score "
                     f"{d['current_score']})"]
            for key in ("tie_above", "tie_below"):
                v = d.get(key)
                if v:
                    parts.append(
                        f"{key.replace('_', ' ')} {v['neighbour']} "
                        f"(rank {v['neighbour_rank']}) needs "
                        f"{v['score_needed']}"
                        + ("" if v["reachable"] else " (unreachable in 0-5)"))
            lines.append(": ".join(parts))
        lines.append("")
    lines.append("## Cannot-assess, risks, improvements")
    for r in report["ranking"]:
        if r["cannot_assess"]:
            lines.append(f"- {r['id']}: cannot assess "
                         f"{', '.join(r['cannot_assess'])} "
                         "(excluded from score, not zeroed)")
        for risk in r["risks"]:
            if isinstance(risk, dict):
                lines.append(
                    f"- {r['id']} risk [{risk.get('type')}]: "
                    f"{risk.get('description', '')} "
                    f"(p={risk.get('probability')}, i={risk.get('impact')}; "
                    f"mitigation: {risk.get('mitigation') or 'none identified'})")
            else:
                lines.append(f"- {r['id']} risk: {risk}")
        for s in r["improvement_suggestions"]:
            lines.append(f"- {r['id']} improvement: {s}")
    lines.append("")
    d = report["decision_summary"]
    lines.append("## Decision summary")
    for rec in d["recommended"]:
        lines.append(f"- Recommended: {rec['id']} {rec['title']} "
                     f"(score {rec['weighted_score']}"
                     f"{', provisional' if rec['provisional'] else ''}) — "
                     f"{rec['conditions']}")
    for w in d["what_would_change"]:
        lines.append(f"- What would change it: {w}")
    alt = report.get("alternatives") or {}
    if alt.get("fallbacks"):
        lines.append("")
        lines.append("## Alternatives (fallback ordering)")
        lines.append(f"- Primary: {alt.get('primary')}")
        for fb in alt["fallbacks"]:
            lines.append(f"- Fallback {fb['topic']} (rank "
                         f"{fb['rank']}, score {fb['weighted_score']}, "
                         f"margin to primary "
                         f"{fb['margin_to_primary']}): "
                         f"{fb['condition']}")
    return "\n".join(lines) + "\n"


def to_evaluation_md(report):
    lines = ["# Topic evaluation — per-topic assessments", ""]
    scope = report.get("evidence_scope") or {}
    if scope:
        lines.append(f"Evidence scope: {scope.get('description', '')}")
        proto = scope.get("search_protocol") or {}
        if proto:
            lines.append(f"Search protocol: databases "
                         f"{proto.get('databases', [])}; queries "
                         f"{proto.get('queries', [])}")
            scr = proto.get("screening") or {}
            if scr:
                lines.append(f"Screening: identified {scr.get('identified')}, "
                             f"screened {scr.get('screened')}, included "
                             f"{scr.get('included')}")
        lines.append("")
    for r in report["ranking"]:
        lines.append(f"## {r['id']} — {r['title']} "
                     f"(rank {r['rank']}, score {r['weighted_score']}, "
                     f"coverage {r['coverage']}"
                     f"{', provisional' if r['provisional'] else ''})")
        lines.append("")
        q = r["sharpened_question"]
        lines.append("### Sharpened question")
        for f in SHARPENING_FIELDS:
            lines.append(f"- **{f}**: {q.get(f, '')}")
        lines.append("")
        delta = r["delta"] or {}
        nov = r["per_criterion"].get("novelty")
        lines.append("### Novelty vs closest prior work")
        if delta.get("statement"):
            lines.append(f"- Delta: {delta['statement']}")
        dims = delta.get("dimensions") or {}
        for dim in ("method", "data", "conclusion"):
            if dims.get(dim):
                lines.append(f"- {dim} difference: {dims[dim]}")
        if isinstance(nov, dict):
            lines.append(f"- Delta type: {nov.get('delta_type')}; "
                         f"novelty score {nov['score']} "
                         f"(claimed {nov['claimed_score']})")
        for c in r["closest_prior_work"]:
            if not isinstance(c, dict):
                continue
            cov = ("covers delta @ " + str(c.get("coverage_locator"))
                   if c.get("covers_delta") else "does not cover delta")
            comp = ("" if c.get("comparable", True)
                    else f"; non-comparable: {c.get('noncomparable_reason', '')}")
            lines.append(f"- {c.get('source_id', '?')}: task={c.get('task', '')} "
                         f"| method={c.get('method', '')} | data={c.get('data', '')} "
                         f"| evaluation={c.get('evaluation', '')} | "
                         f"conclusion={c.get('conclusion', '')} | {cov}{comp}")
        diffs = delta.get("differences") or []
        if diffs:
            lines.append("")
            lines.append("### Delta differences vs closest prior work "
                         "(per dimension, both sides anchored)")
            for d in diffs:
                lines.append(
                    f"- {d['source_id']}/{d['dimension']}: "
                    f"{d['verdict']} — topic: {d['topic_claim']} "
                    f"({d['topic_anchor'] or 'not stated'}) vs "
                    f"source: {d['source_claim']} "
                    f"({d['source_anchor'] or 'not stated'})")
        vc = r.get("value_case") or {}
        if vc:
            lines.append("")
            lines.append("### Value case (grounded components: "
                         + ", ".join(vc.get("grounded_components")
                                     or ["none"]) + ")")
            for key in ("importance", "beneficiaries",
                        "status_quo_cost", "change_if_successful",
                        "limitation_addressed"):
                e = vc.get(key)
                if e:
                    lines.append(f"- {key}: {e['claim']} "
                                 f"({e['source']} @{e['locator']})")
            if vc.get("expected_contribution"):
                lines.append("- expected_contribution: "
                             + str(vc["expected_contribution"]))
        lines.append("")
        lines.append("### Scores with evidence")
        for cid, v in r["per_criterion"].items():
            if v == "cannot_assess":
                lines.append(f"- **{cid}**: cannot assess (evidence missing; "
                             "excluded, not zeroed)")
            else:
                lines.append(f"- **{cid}**: {v['score']} — anchor: "
                             f"{v['anchor']}")
                lines.append(f"  evidence: {_fmt_ev(v['evidence'])}")
        lines.append("")
        lines.append("### Feasibility premises")
        if r["feasibility_premises"]:
            for p in r["feasibility_premises"]:
                if isinstance(p, dict):
                    ev = p.get("evidence") or {}
                    lines.append(f"- {p.get('premise')}: {p.get('status')}"
                                 + (f" ({ev.get('source', '')} @ "
                                    f"{ev.get('locator', '')}: "
                                    f"{ev.get('claim', '')})"
                                    if ev else "")
                                 + (f" — {p.get('note')}" if p.get("note") else ""))
        else:
            lines.append("- Premises not itemized (feasibility capped).")
        lines.append(f"- Verdict: {r['feasibility_verdict']}")
        lines.append("")
        lines.append("### Risk register")
        for risk in r["risks"]:
            if isinstance(risk, dict):
                lines.append(f"- [{risk.get('type')}] {risk.get('description', '')} "
                             f"(probability {risk.get('probability')}, impact "
                             f"{risk.get('impact')}; mitigation: "
                             f"{risk.get('mitigation') or 'none identified'})")
            else:
                lines.append(f"- {risk}")
        lines.append("")
        if r["improvement_suggestions"]:
            lines.append("### Improvement suggestions")
            for s in r["improvement_suggestions"]:
                lines.append(f"- {s}")
            lines.append("")
        concl = r["conclusion"] or {}
        if concl:
            lines.append("### Conclusion")
            for k, v in concl.items():
                lines.append(f"- {k}: {v}")
            lines.append("")
        rat = r.get("decision_rationale") or {}
        if rat:
            lines.append("### Decision rationale")
            lines.append(f"- rank {rat.get('rank')} of {rat.get('of')}"
                         f"; margin over next: "
                         f"{rat.get('margin_below')}")
            for dc in rat.get("deciding_criteria") or []:
                lines.append(
                    f"- deciding: {dc['criterion']} {dc['this']} vs "
                    f"{dc['neighbour']} ({dc['neighbour_id']}), "
                    f"weighted edge {dc['weighted_edge']}")
            for ch in rat.get("what_would_change") or []:
                lines.append(f"- what would change it: {ch}")
            if r.get("alternative_plan"):
                lines.append(f"- alternative plan: "
                             f"{r['alternative_plan']}")
            lines.append("")
    for n in report["needs_sharpening"]:
        lines.append(f"## {n['id']} — {n['title']} (needs sharpening)")
        lines.append(f"Missing fields: {', '.join(n['gaps'])}. Not scored "
                     "as-is; supply the missing fields (or the evidence "
                     "that fills them) before scoring.")
        for s in n["improvement_suggestions"]:
            lines.append(f"- {s}")
        lines.append("")
    if report["conflicting_evidence"]:
        lines.append("## Conflicting evidence")
        for ce in report["conflicting_evidence"]:
            lines.append(f"- {ce.get('topic_id', '?')}: {ce.get('conflict', '')} "
                         f"({ce.get('source_a', '?')} vs {ce.get('source_b', '?')}) "
                         f"— resolution: {ce.get('resolution', '')}; basis: "
                         f"{ce.get('resolution_basis', '')}")
        lines.append("")
    if report["research_gaps"]:
        lines.append("## Research gaps")
        for g in report["research_gaps"]:
            ev = _fmt_ev([e for e in g.get("evidence", [])
                          if isinstance(e, dict) and e.get("source")])
            lines.append(f"- {g.get('gap', '')} (evidence: {ev})")
        lines.append("")
    return "\n".join(lines) + "\n"


def to_evidence_matrix_md(report):
    lines = ["# Evidence matrix", ""]
    scope = report.get("evidence_scope") or {}
    proto = scope.get("search_protocol") or {}
    scr = proto.get("screening") or {}
    if scr:
        lines.append("## Screening (inclusion / exclusion)")
        lines.append(f"- Identified: {scr.get('identified')}; screened: "
                     f"{scr.get('screened')}; included: {scr.get('included')}")
        for e in scr.get("excluded_with_reasons") or []:
            if isinstance(e, dict):
                lines.append(f"- Excluded x{e.get('count', '?')}: "
                             f"{e.get('reason', '')}")
        lines.append("")
    lines.append("## Topic x closest-prior-work matrix")
    lines.append("")
    lines.append("| topic | source | task | method | data | evaluation | "
                 "conclusion | covers delta | comparable |")
    lines.append("|---|---|---|---|---|---|---|---|---|")
    for r in report["ranking"]:
        for c in r["closest_prior_work"]:
            if not isinstance(c, dict):
                continue
            cells = [r["id"], str(c.get("source_id", "?")),
                     str(c.get("task", "")), str(c.get("method", "")),
                     str(c.get("data", "")), str(c.get("evaluation", "")),
                     str(c.get("conclusion", "")),
                     ("yes @ " + str(c.get("coverage_locator"))
                      if c.get("covers_delta") else "no"),
                     ("yes" if c.get("comparable", True)
                      else "no: " + str(c.get("noncomparable_reason", "")))]
            lines.append("| " + " | ".join(
                x.replace("|", "/") for x in cells) + " |")
    lines.append("")
    lines.append("## Score evidence index")
    for r in report["ranking"]:
        for cid, v in r["per_criterion"].items():
            if isinstance(v, dict):
                lines.append(f"- {r['id']}/{cid} = {v['score']}: "
                             f"{_fmt_ev(v['evidence'])}")
    return "\n".join(lines) + "\n"


def build_facts(report, ledger, case_id):
    rows = report["ranking"]
    novelty = {}
    feasibility = {}
    for r in rows:
        nov = r["per_criterion"].get("novelty")
        novelty[r["id"]] = {
            "delta": r["delta"],
            "delta_type": (nov.get("delta_type") if isinstance(nov, dict)
                           else None),
            "score": (nov["score"] if isinstance(nov, dict) else None),
            "closest_prior_work": r["closest_prior_work"],
        }
        feasibility[r["id"]] = {
            "premises": r["feasibility_premises"],
            "verdict": r["feasibility_verdict"],
            "score": (r["per_criterion"]["feasibility"]["score"]
                      if isinstance(r["per_criterion"].get("feasibility"), dict)
                      else None),
        }
    facts = {
        "case_id": case_id,
        "criteria": report["criteria"],
        "weights": report["weights_normalized"],
        "evidence_scope": report["evidence_scope"],
        "topics": rows,
        "topic_evaluations": rows,
        "ranking": [{"id": r["id"], "title": r["title"], "rank": r["rank"],
                     "weighted_score": r["weighted_score"],
                     "coverage": r["coverage"],
                     "provisional": r["provisional"],
                     "rank_range": r["rank_range_under_perturbation"]}
                    for r in rows],
        "scores": {r["id"]: {cid: (v["score"] if isinstance(v, dict) else None)
                             for cid, v in r["per_criterion"].items()}
                   for r in rows},
        "novelty_assessment": novelty,
        "feasibility_assessment": feasibility,
        "risk_registers": {r["id"]: r["risks"] for r in rows},
        "needs_sharpening": report["needs_sharpening"],
        "cannot_assess": report["decision_summary"]["limiting_cannot_assess"],
        "sensitivity": report["sensitivity"],
        "decision_summary": report["decision_summary"],
        "recommendation": report["decision_summary"]["recommended"],
        "research_gaps": report["research_gaps"],
        "conflicting_evidence": report["conflicting_evidence"],
        "evidence_matrix": [
            {"topic": r["id"], "closest_prior_work": r["closest_prior_work"],
             "score_evidence": {cid: v["evidence"]
                                for cid, v in r["per_criterion"].items()
                                if isinstance(v, dict)}}
            for r in rows],
        "improvement_suggestions": {r["id"]: r["improvement_suggestions"]
                                    for r in rows},
        "uncertainties": report["uncertainties"],
        "validation_problems": report["validation_problems"],
        "caps_applied": report["caps_applied"],
        "sharpened_questions": {r["id"]: r["sharpened_question"]
                                for r in rows},
        "overlap_matrix": [
            {"topic": r["id"], "source": c.get("source_id"),
             "overlap": c.get("overlap"),
             "covers_delta": c.get("covers_delta"),
             "comparable": c.get("comparable")}
            for r in rows for c in r["closest_prior_work"]],
        "comparison_table": [
            {"topic": r["id"], "source": c.get("source_id"),
             "task": c.get("task"), "method": c.get("method"),
             "data": c.get("data"), "evaluation": c.get("evaluation"),
             "conclusion": c.get("conclusion"),
             "comparable": c.get("comparable"),
             "noncomparable_reason": c.get("noncomparable_reason"),
             "covers_delta": c.get("covers_delta")}
            for r in rows for c in r["closest_prior_work"]],
        "premise_table": {r["id"]: r["feasibility_premises"]
                          for r in rows},
        "premise_checks": {r["id"]: [
            {"premise": p.get("premise"), "status": p.get("status"),
             "required": p.get("required", ""),
             "available": p.get("available", ""),
             "gap": p.get("gap", ""),
             "verification": p.get("verification", "")}
            for p in r["feasibility_premises"]
            if isinstance(p, dict)] for r in rows},
        "delta_differences": {r["id"]: (r["delta"].get("differences")
                                        or []) for r in rows},
        "value_cases": {r["id"]: r.get("value_case") or {}
                        for r in rows},
        "decision_rationales": {r["id"]: r.get("decision_rationale")
                                or {} for r in rows},
        "evidence_chains": {r["id"]: (r.get("decision_rationale")
                                      or {}).get("evidence_chain", [])
                            for r in rows},
        "alternatives": report.get("alternatives") or {},
        "search_protocol": (report["evidence_scope"].get("search_protocol")
                            or {}),
        "source_records": (report["evidence_scope"].get("sources") or []),
        "disposition": report.get("disposition") or {},
    }
    return facts


ALIASES = {
    "topic_ranking": "ranking", "ranked_topics": "ranking",
    "rankings": "ranking", "evaluation": "topic_evaluations",
    "evaluations": "topic_evaluations", "assessments": "topic_evaluations",
    "per_topic_scores": "scores", "criterion_scores": "scores",
    "novelty": "novelty_assessment", "innovation_assessment": "novelty_assessment",
    "feasibility": "feasibility_assessment",
    "risks": "risk_registers", "risk_register": "risk_registers",
    "gaps": "research_gaps", "gaps_and_uncertainties": "research_gaps",
    "conflicts": "conflicting_evidence",
    "decision": "decision_summary", "conclusion": "decision_summary",
    "recommended_topic": "recommendation",
    "evidence": "evidence_matrix", "sources": "evidence_scope",
    "screening": "evidence_scope", "search_scope": "evidence_scope",
    "unassessed": "cannot_assess", "missing_evidence": "cannot_assess",
    "improvements": "improvement_suggestions",
    "suggestions": "improvement_suggestions",
    "run_status": "status", "completion_status": "status",
    "uncertainty": "uncertainties", "limitations": "uncertainties",
    "changes": "change_records", "change_log": "change_records",
    # Chinese contract field names.
    "选题评估": "topic_evaluations", "选题评价": "topic_evaluations",
    "评估结果": "topic_evaluations", "评价结果": "topic_evaluations",
    "排名": "ranking", "排序": "ranking", "选题排名": "ranking",
    "新颖性评估": "novelty_assessment", "创新性评估": "novelty_assessment",
    "新颖性": "novelty_assessment", "创新点": "novelty_assessment",
    "创新性": "novelty_assessment",
    "可行性评估": "feasibility_assessment", "可行性": "feasibility_assessment",
    "风险登记": "risk_registers", "风险": "risk_registers",
    "风险评估": "risk_registers",
    "决策结论": "decision_summary", "结论": "decision_summary",
    "综合结论": "decision_summary", "决策": "decision_summary",
    "推荐选题": "recommendation", "推荐": "recommendation",
    "研究空白": "research_gaps", "空白": "research_gaps",
    "冲突证据": "conflicting_evidence", "证据冲突": "conflicting_evidence",
    "证据矩阵": "evidence_matrix", "证据表": "evidence_matrix",
    "不确定性": "uncertainties", "局限性": "uncertainties",
    "局限": "uncertainties",
    "检索范围": "evidence_scope", "证据范围": "evidence_scope",
    "文献范围": "evidence_scope", "检索协议": "search_protocol",
    "筛选": "search_protocol", "筛选标准": "search_protocol",
    "评估标准": "criteria", "评分标准": "criteria", "判据": "criteria",
    "权重": "weights", "改进建议": "improvement_suggestions",
    "建议": "improvement_suggestions",
    "问题拆解": "sharpened_questions", "研究问题": "sharpened_questions",
    "问题定义": "sharpened_questions",
    "比较矩阵": "comparison_table", "已有工作比较": "comparison_table",
    "重叠分析": "overlap_matrix", "最近工作": "overlap_matrix",
    "前提核查": "premise_table", "可行性前提": "premise_table",
    "可行性核查": "premise_checks", "前提检查": "premise_checks",
    "前提验证": "premise_checks", "资源核查": "premise_checks",
    "状态": "status", "运行状态": "status",
    "变更记录": "change_records", "修改记录": "change_records",
    "无法评估": "cannot_assess", "待评估": "cannot_assess",
    "敏感性": "sensitivity", "敏感性分析": "sensitivity",
    "评分": "scores", "得分": "scores",
    "来源": "source_records", "文献来源": "source_records",
    "处置": "disposition", "覆盖": "disposition",
    "差异对照": "delta_differences", "增量对照": "delta_differences",
    "与已有工作差异": "delta_differences",
    "创新性分析": "delta_differences",
    "价值论证": "value_cases", "选题价值": "value_cases",
    "预期贡献": "value_cases", "研究价值": "value_cases",
    "备选方案": "alternatives", "备选": "alternatives",
    "替代方案": "alternatives", "备选选题": "alternatives",
    "决策依据": "decision_rationales", "推荐理由": "decision_rationales",
    "证据链": "evidence_chains", "评分依据": "evidence_chains",
    "value_case": "value_cases", "expected_contribution": "value_cases",
    "fallback": "alternatives", "fallback_plan": "alternatives",
    "rationale": "decision_rationales",
    "decision_rationale": "decision_rationales",
    "evidence_chain": "evidence_chains",
    "difference_table": "delta_differences",
    # Plausible real-case field names (exact-alias level only).
    "prior_work_comparison": "comparison_table",
    "prior_work": "comparison_table",
    "comparison": "comparison_table",
    "innovation_claims": "novelty_assessment",
    "innovation_claim": "novelty_assessment",
    "novelty_claims": "novelty_assessment",
    "delta_assessment": "novelty_assessment",
    "research_question": "sharpened_questions",
    "research_questions": "sharpened_questions",
    "question_definition": "sharpened_questions",
    "evidence_table": "evidence_matrix",
    "feasibility_conclusion": "feasibility_assessment",
    "screening_criteria": "search_protocol",
    "inclusion_criteria": "search_protocol",
    "literature": "source_records",
    "topic_list": "topics", "candidate_topics": "topics",
    "uncertainty_statement": "uncertainties",
    "risk_assessment": "risk_registers",
    "recommendation_rationale": "decision_rationales",
    "evidence_links": "evidence_chains",
    "premise_verification": "premise_checks",
    "value_argument": "value_cases",
    "alternatives_considered": "alternatives",
    "gap_analysis": "research_gaps",
    "conflict_register": "conflicting_evidence",
    "研究问题拆解": "sharpened_questions",
    "问题陈述": "sharpened_questions",
    "创新点判定": "novelty_assessment",
    "创新判定": "novelty_assessment",
    "增量判定": "novelty_assessment",
    "可行性结论": "feasibility_assessment",
    "可行性判断": "feasibility_assessment",
    "推荐结论": "recommendation",
    "决策建议": "decision_summary",
    "候选选题": "topics", "选题列表": "topics",
    "纳排标准": "search_protocol",
    "纳排理由": "evidence_matrix",
    "证据回链": "evidence_chains",
    "已有工作": "comparison_table",
    "最近邻工作": "comparison_table",
    "风险与应对": "risk_registers",
    "前提清单": "premise_table", "资源前提": "premise_table",
    "研究价值论证": "value_cases",
    "综合评估": "topic_evaluations",
    "总体结论": "decision_summary",
    "证据来源": "source_records", "文献清单": "source_records",
}


def norm_tokens(name):
    """Latin word tokens plus CJK bigrams, so Chinese contract field
    names tokenize into matchable units instead of one opaque token.
    CamelCase is split and a trailing plural 's' is normalized so
    field-name variants match the same fact keys."""
    toks = set()
    spaced = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", str(name))
    for w in re.findall(r"[A-Za-z][A-Za-z0-9]*", spaced):
        w = w.lower()
        if len(w) > 3 and w.endswith("s") and not w.endswith("ss"):
            w = w[:-1]
        toks.add(w)
    for run in re.findall(r"[一-鿿]+", str(name)):
        if len(run) == 1:
            toks.add(run)
        for i in range(len(run) - 1):
            toks.add(run[i:i + 2])
    return toks


def fill_contract(contract_fields, facts, status, change_records):
    """Return (result_dict, unfilled_fields).

    Three levels: exact key -> alias (English and Chinese) -> token
    overlap scoring (best fact key covering >= 50% of the field's
    tokens; deterministic tie-break by key name). A field with no
    honest source stays null, is listed unfilled, and forces partial.
    """
    pool = dict(facts)
    pool["status"] = status
    pool["change_records"] = change_records
    result, unfilled = {}, []
    fact_keys = sorted(pool.keys())
    fact_toks = {k: norm_tokens(k) for k in fact_keys}
    for field in contract_fields:
        if field in pool:
            result[field] = pool[field]
            continue
        alias = ALIASES.get(field)
        if alias and alias in pool:
            result[field] = pool[alias]
            continue
        ftoks = norm_tokens(field)
        best, best_ratio = None, 0.0
        for key in fact_keys:
            if not ftoks:
                break
            ratio = len(ftoks & fact_toks[key]) / len(ftoks)
            if ratio > best_ratio:
                best, best_ratio = key, ratio
        if best is not None and best_ratio >= 0.5:
            result[field] = pool[best]
        else:
            result[field] = None
            unfilled.append(field)
    return result, unfilled


def read_case(case_path):
    """Return (case_id, contract_fields, problems)."""
    problems = []
    case_id, fields = None, []
    if case_path:
        try:
            case = load_json(case_path)
        except (OSError, json.JSONDecodeError) as exc:
            return None, [], [f"case file unreadable: {exc}"]
        case_id = case.get("case_id") or case.get("id")
        contract = case.get("output_contract") or case.get("contract")
        if not contract and isinstance(case.get("output"), dict):
            contract = case["output"].get("contract") or \
                case["output"].get("output_contract")
        contract = contract or {}
        if isinstance(contract, dict):
            fields = list(contract.keys()) if not contract.get("fields") \
                else list(contract["fields"])
            if "fields" in contract and isinstance(contract["fields"], list):
                fields = [f.get("name", f) if isinstance(f, dict) else f
                          for f in contract["fields"]]
        elif isinstance(contract, list):
            fields = [f.get("name", f) if isinstance(f, dict) else f
                      for f in contract]
        if case_id is None:
            problems.append("case.json has no case_id")
        if not fields:
            problems.append("case.json output_contract has no fields")
    return case_id, fields, problems


def ledger_template():
    return {
        "criteria": DEFAULT_CRITERIA,
        "evidence_scope": {
            "description": "Literature basis for novelty judgements "
                           "(provided records / named databases with dates)",
            "sources": [{"id": "S1", "description": "...",
                         "date_range": "..."}],
            "search_protocol": {
                "databases": [], "queries": [],
                "screening": {"identified": 0, "screened": 0, "included": 0,
                              "excluded_with_reasons": []},
            },
        },
        "topics": [{
            "id": "T-example",
            "title": "Candidate topic title as given",
            "sharpened_question": {
                "object": "Bounded population/system/material studied",
                "variables": "What is varied or measured, and the outcome",
                "baseline": "Comparator the claim must beat",
                "falsifiable": "Concrete result that would make the central claim fail",
            },
            "closest_prior_work": [{
                "source_id": "S1", "task": "...", "method": "...",
                "data": "...", "evaluation": "...", "conclusion": "...",
                "comparable": True, "noncomparable_reason": "",
                "covers_delta": False, "coverage_locator": "",
            }],
            "delta": {
                "statement": "One sentence: what this topic does that the closest work did not",
                "dimensions": {"method": "...", "data": "...",
                               "conclusion": "..."},
            },
            "scores": {
                "testability": {"score": 0, "evidence": [
                    {"source": "S1", "locator": "section/table",
                     "claim": "What the source shows", "kind": "fact"}]},
                "novelty": {"score": 0,
                            "delta_type": "new_question | new_method | new_population | new_combination | conclusion_revision | none_found",
                            "nonobvious_argument": "Required if new_population/new_combination scored >=4",
                            "evidence": [
                                {"source": "S1", "locator": "section/table",
                                 "claim": "Closest prior work and the delta over it",
                                 "kind": "fact"}]},
                "significance": {"score": 0, "evidence": [
                    {"source": "S1", "locator": "section",
                     "claim": "Who has the problem and what changes",
                     "kind": "fact"}]},
                "feasibility": {"score": 0, "evidence": [
                    {"source": "S1", "locator": "section",
                     "claim": "Data/compute/time premise as evidenced",
                     "kind": "fact"}]},
                "risk_manageability": {"score": 0, "evidence": [
                    {"source": "S1", "locator": "section",
                     "claim": "Risk and its mitigation", "kind": "fact"}]},
            },
            "feasibility_premises": [
                {"premise": "data_access", "status": "evidenced | assumed | missing",
                 "evidence": {"source": "S1", "locator": "section",
                              "claim": "..."}, "note": ""},
                {"premise": "compute", "status": "assumed", "evidence": None,
                 "note": "stated assumption"},
                {"premise": "equipment", "status": "missing", "evidence": None,
                 "note": ""},
                {"premise": "time_window", "status": "missing",
                 "evidence": None, "note": ""},
                {"premise": "skills", "status": "missing", "evidence": None,
                 "note": ""},
                {"premise": "ethics_compliance", "status": "missing",
                 "evidence": None, "note": ""},
            ],
            "risks": [
                {"type": "scoop", "description": "...", "probability": "low | medium | high",
                 "impact": "low | medium | high", "mitigation": "..."},
                {"type": "dead_end", "description": "...",
                 "probability": "low", "impact": "low", "mitigation": "..."},
                {"type": "method", "description": "...",
                 "probability": "low", "impact": "low", "mitigation": "..."},
            ],
            "conclusion": {"decision": "...", "conditions": "...",
                           "what_would_change": "..."},
            "improvement_suggestions": ["Concrete sharpening or missing evidence to supply"],
        }],
        "conflicting_evidence": [{
            "topic_id": "T-example", "source_a": "S1", "source_b": "S2",
            "conflict": "...", "resolution": "...",
            "resolution_basis": "why the stronger/more direct source wins",
        }],
        "research_gaps": [{
            "gap": "...", "related_topics": ["T-example"],
            "evidence": [{"source": "S1", "locator": "section",
                          "claim": "...", "kind": "fact"}],
        }],
    }


def write_artifacts(out_dir, result, report, ledger, md_map):
    os.makedirs(out_dir, exist_ok=True)
    dump_json(result, os.path.join(out_dir, "result.json"))
    dump_json(report, os.path.join(out_dir, "report.json"))
    dump_json(ledger, os.path.join(out_dir, "ledger.json"))
    for name, text in md_map.items():
        write_text(text, os.path.join(out_dir, name))


def provisional_artifacts(case_id, fields, problems, note):
    report = {
        "weights_normalized": {}, "criteria": [], "evidence_scope": {},
        "validation_problems": problems, "caps_applied": [],
        "needs_sharpening": [], "ranking": [],
        "sensitivity": {"rank_range": {}, "flips": [], "tie_breaks": [],
                        "scenarios_run": 0, "flip_thresholds": [],
                        "dominance": [], "deciding_evidence": [],
                        "adjacent_margins": [], "base_scores": {}},
        "conflicting_evidence": [], "research_gaps": [],
        "decision_summary": {"recommended": [], "what_would_change": [],
                             "limiting_cannot_assess": []},
        "uncertainties": [note] + problems,
        "notes": ["Provisional artifact set written before scoring."],
    }
    facts = build_facts(report, {}, case_id)
    result, unfilled = fill_contract(
        fields, facts, "partial",
        [{"change": "provisional artifact set written", "note": note}])
    result["case_id"] = case_id
    result["status"] = "partial"
    result["unfilled_contract_fields"] = unfilled
    if "uncertainties" not in result:
        result["uncertainties"] = report["uncertainties"]
    md_map = {
        "evaluation.md": "# Topic evaluation — per-topic assessments\n\n"
                         f"Provisional: {note}\n",
        "comparison.md": "# Topic evaluation — comparison table\n\n"
                         f"Provisional: {note}\n",
        "evidence_matrix.md": "# Evidence matrix\n\n"
                              f"Provisional: {note}\n",
    }
    return result, report, md_map


# ---------------------------------------------------------------------------
# v3 material mining.
#
# init reads the actual /input materials and drafts the full ledger
# mechanically: source records with task/method/data/evaluation/conclusion
# cells, candidate topics, sharpened-question drafts, topic<->source
# overlap analysis (closest prior work ranked by overlap, delta-coverage
# check by sentence containment), feasibility premises from constraint
# text, structured risks, conflicting-evidence and research-gap registers,
# and anchor-based provisional scores. Every drafted judgement carries a
# file:line anchor and a provisional flag; anything the miner cannot
# ground is named in review_checklist.md as MISSING with the exact fix,
# never silently invented. The agent reviews the draft and corrects it
# through overrides.json; run merges overrides with an audit trail.
# ---------------------------------------------------------------------------

_STOP = set(
    "the a an and or of to in for on with by is are was were be been being "
    "this that these those we our it its as at from not no than then can "
    "could may might will would should do does did have has had using used "
    "use via per each other more most such into over under between within "
    "among about after before during their they them he she his her also "
    "however thus therefore although both either neither one two all any "
    "which who whom what when where while if but so".split())
_CJK_STOP = {"的是", "了的", "一个", "进行", "通过", "以及", "其中", "对于",
             "可以", "已经", "没有", "不是", "这个", "这些", "相关", "方面",
             "问题", "使用", "基于", "由于", "因此", "然而", "同时", "此外",
             "需要", "能够", "具有", "包括", "主要", "目前", "现有", "一种"}

_DIM_CUES = {
    "task": ["任务", "研究问题", "目标", "旨在", "task*", "problem*",
             "objective*", "aim", "question*", "investigat*", "address*"],
    "method": ["方法", "模型", "算法", "框架", "method*", "model*",
               "algorithm*", "approach*", "estimator*", "framework*",
               "technique*", "procedure*"],
    "data": ["数据", "数据集", "样本", "队列", "data", "dataset*",
             "cohort*", "sample*", "records", "benchmark*", "corpus"],
    "evaluation": ["评价", "指标", "准确率", "evaluation", "metric*",
                   "accuracy", "auc", "performance", "validated",
                   "sensitivity", "specificity"],
    "conclusion": ["结论", "结果表明", "发现", "conclusion*",
                   "results show", "found that", "demonstrat*", "suggest*",
                   "conclude*", "indicate*"],
}
_DIMENSIONS = ["task", "method", "data", "evaluation", "conclusion"]

_NOVELTY_CUES = ["创新", "首次", "新颖", "不同于", "区别于", "提出", "新方法",
                 "novel*", "first", "unlike", "differ*", "propose*", "new",
                 "innovative", "original"]
_OBJECT_CUES = ["人群", "患者", "样本", "系统", "对象", "材料", "population*",
                "patients", "cohort*", "system*", "material*", "subjects",
                "participants", "adults", "children"]
_VARIABLE_CUES = ["测量", "变量", "指标", "结局", "终点", "measure*",
                  "variable*", "outcome*", "endpoint*", "predictor*"]
_BASELINE_CUES = ["相比", "对照", "基线", "现有方法", "baseline", "versus",
                  "compared with", "comparator", "current practice",
                  "standard"]
_FALSIFIABLE_CUES = ["失败", "不成立", "推翻", "fails if", "would fail",
                     "refuted", "rejected if", "falsif*", "no improvement",
                     "not better"]
_HYPOTHESIS_CUES = ["假设", "hypothes*", "hypothes*", "we expect",
                    "预期", "预计"]
_PREMISE_CUES = {
    "data_access": ["数据", "数据集", "样本", "登记", "data", "dataset*",
                    "cohort*", "registry", "records"],
    "compute": ["算力", "gpu", "计算资源", "compute", "cluster", "cpu",
                "server*"],
    "equipment": ["设备", "仪器", "实验室", "equipment", "instrument*",
                  "laboratory", "scanner", "device*"],
    "time_window": ["周期", "期限", "时间窗", "个月", "周内", "months",
                    "weeks", "timeline", "deadline", "duration"],
    "skills": ["团队", "人员", "专家", "team", "expertise", "personnel",
               "statistician", "clinician*"],
    "ethics_compliance": ["伦理", "审批", "知情同意", "ethics", "irb",
                          "consent", "approval", "compliance"],
}
_EVIDENCED_CUES = ["已获", "可获得", "拥有", "可用", "已批准", "公开数据",
                   "可申请", "已开放", "可下载",
                   "available", "access to", "provided", "approved",
                   "open dataset", "granted", "in place", "secured",
                   "on the team", "publicly available",
                   "openly available", "freely available"]
_CONTRADICTED_CUES = ["无权限", "不可用", "无法获得", "未获批准", "禁止",
                      "不对外开放", "未开放", "暂无", "无法使用",
                      "no access", "not available", "unavailable",
                      "prohibited", "denied", "cannot obtain",
                      "not publicly available", "restricted access"]
_ASSUMED_CUES = ["假设", "若能", "若可", "若获", "计划", "拟", "assuming",
                 "plan to", "will obtain", "expected to", "subject to"]
_BENEFICIARY_CUES = ["患者", "临床", "研究者", "医生", "patients",
                     "clinicians", "researchers", "practitioners",
                     "users", "policymakers"]
_COST_CUES = ["负担", "成本", "误诊", "浪费", "延误", "burden", "cost*",
              "misdiagnos*", "waste", "delay*", "inefficien*", "harm*"]
_LIMITATION_CUES = ["局限", "不足", "缺陷", "limitation*", "shortcoming*",
                    "drawback*", "weakness*"]
_GAP_CUES = ["尚未", "空白", "未来工作", "仍需", "未解决", "future work",
             "remains", "open question", "unexplored", "gap", "unknown",
             "not yet", "unclear"]
_RATIONALE_CUES = ["因为", "由于", "挑战", "难点", "because", "challenge*",
                   "difficult", "differs", "unlike", "barrier*"]
_CHANGE_CUES = ["将使", "有望", "改善", "提高", "降低", "减少",
                "would enable", "enable*", "improve*", "reduce*",
                "lead to", "allow*", "support*"]
_IMPORTANCE_CUES = ["重要", "关键", "迫切", "important", "critical",
                    "urgent", "essential", "need*", "需要"]
_DATABASE_CUES = ["pubmed", "scopus", "web of science", "embase", "cnki",
                  "万方", "知网", "google scholar", "ieee", "acm",
                  "medline", "cochrane", "arxiv"]


def _tokens(text):
    toks = set()
    for w in re.findall(r"[A-Za-z][A-Za-z0-9\-]{1,}", text or ""):
        w = w.lower()
        if w not in _STOP and len(w) >= 2:
            toks.add(w)
    for run in re.findall(r"[一-鿿]+", text or ""):
        for i in range(len(run) - 1):
            bg = run[i:i + 2]
            if bg not in _CJK_STOP:
                toks.add(bg)
    return toks


def _stem(w):
    """Light suffix stripping for paraphrase matching only (the
    primary token stream is unchanged)."""
    for suf in ("ational", "ation", "iveness", "fulness", "ousness",
                "iveness", "tional", "biliti", "iveness", "fulness",
                "ing", "edly", "ed", "ies", "es", "ly", "ment",
                "ness", "ity", "ive", "ful", "ous", "al", "s"):
        if w.endswith(suf) and len(w) - len(suf) >= 3:
            w = w[:-len(suf)]
            if suf == "ies":
                w += "y"
            break
    return w


def _para_tokens(text):
    """Paraphrase token stream: stemmed Latin tokens plus CJK
    unigrams and bigrams, so morphological variants and Chinese
    rewordings still register overlap."""
    toks = set()
    for w in re.findall(r"[A-Za-z][A-Za-z0-9\-]{1,}", text or ""):
        w = w.lower()
        if w not in _STOP and len(w) >= 2:
            toks.add(_stem(w))
    for run in re.findall(r"[一-鿿]+", text or ""):
        for ch in run:
            toks.add(ch)
        for i in range(len(run) - 1):
            bg = run[i:i + 2]
            if bg not in _CJK_STOP:
                toks.add(bg)
    return toks


def _containment(a, b):
    if not a:
        return 0.0
    return len(a & b) / len(a)


def _jaccard(a, b):
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def _cue_re(cue):
    """Word-boundary cue match. A cue ending in '*' is a stem prefix
    (investigat* matches investigates/investigation); other Latin cues
    must match a whole word, so 'team' does not fire on 'teams' and
    'data' does not fire inside unrelated words. CJK cues match as
    substrings."""
    cue = cue.lower()
    if cue.endswith("*"):
        return re.compile(r"\b" + re.escape(cue[:-1]) + r"\w*")
    if re.search(r"[a-z]", cue):
        return re.compile(r"\b" + re.escape(cue) + r"\b")
    return re.compile(re.escape(cue))


_CUE_CACHE = {}


def _cue_hit(text, cues):
    low = (text or "").lower()
    for c in cues:
        pat = _CUE_CACHE.get(c)
        if pat is None:
            pat = _cue_re(c)
            _CUE_CACHE[c] = pat
        if pat.search(low):
            return True
    return False


def _cue_pos(text, cues):
    """Earliest match position of any cue, or None."""
    low = (text or "").lower()
    best = None
    for c in cues:
        pat = _CUE_CACHE.get(c)
        if pat is None:
            pat = _cue_re(c)
            _CUE_CACHE[c] = pat
        m = pat.search(low)
        if m and (best is None or m.start() < best):
            best = m.start()
    return best


def _cue_count(text, cues):
    low = (text or "").lower()
    n = 0
    for c in cues:
        pat = _CUE_CACHE.get(c)
        if pat is None:
            pat = _cue_re(c)
            _CUE_CACHE[c] = pat
        if pat.search(low):
            n += 1
    return n


def _anchor(sent):
    return f"{sent['file']}:{sent['line']}"


def _ev(sent, claim=None, kind="fact"):
    return {"source": sent.get("source_id") or sent["file"],
            "locator": _anchor(sent),
            "claim": claim or sent["text"][:240], "kind": kind}


_HEADING_ALT_RE = re.compile(
    r"^(?:【[^】]{1,60}】|\*\*[^*]{1,60}\*\*|"
    r"[一二三四五六七八九十]{1,3}、\S{1,30}|"
    r"（[一二三四五六七八九十]{1,3}）\S{1,30})$")


def _split_sentences(text, fname):
    out = []
    heading = ""
    for ln, raw in enumerate(text.splitlines(), 1):
        line = raw.strip()
        if not line:
            continue
        if line.startswith("#"):
            level = min(len(line) - len(line.lstrip("#")), 6)
            heading = line.lstrip("#").strip()
            out.append({"file": fname, "line": ln, "text": heading,
                        "heading": True, "level": level,
                        "section": heading})
            continue
        body = line.lstrip(">-* ").strip()
        if not body:
            continue
        if _HEADING_ALT_RE.match(body) and "。" not in body:
            heading = body.strip("*【】")
            out.append({"file": fname, "line": ln, "text": heading,
                        "heading": True, "level": 2,
                        "section": heading})
            continue
        # CJK sentence punctuation ends a sentence with or without a
        # following space; the Chinese semicolon separates clauses
        # (premise evidence is clause-granular: a contradicted clause
        # must not bind through a neighbouring evidenced clause).
        parts = re.split(r"(?<=[。！？；])\s*|(?<=[.!?])\s+", body)
        for p in parts:
            p = p.strip()
            if len(p) >= 4:
                out.append({"file": fname, "line": ln, "text": p,
                            "heading": False, "level": 0,
                            "section": heading})
    return out


def _pdf_streams(data):
    """Decoded stream payloads (FlateDecode or plain)."""
    out = []
    for m in re.finditer(rb"stream\r?\n(.*?)endstream", data, re.S):
        raw = m.group(1)
        try:
            out.append(zlib.decompress(raw))
        except zlib.error:
            if b"Tj" in raw or b"beginbfchar" in raw or b"TJ" in raw:
                out.append(raw)
    return out


def _pdf_tounicode(streams):
    """CID -> unicode map from ToUnicode CMaps. bfchar pairs are
    parsed only inside beginbfchar blocks and ranges only inside
    beginbfrange blocks — a range pattern scanned across bfchar
    lines would fabricate identity mappings for Latin dst codes."""
    cmap = {}
    for dec in streams:
        if b"beginbfchar" not in dec and b"beginbfrange" not in dec:
            continue
        text = dec.decode("latin-1", "replace")
        for block in re.findall(r"beginbfchar(.*?)endbfchar",
                                text, re.S):
            for m in re.finditer(r"<([0-9A-Fa-f]+)>\s*"
                                 r"<([0-9A-Fa-f]+)>", block):
                src, dst = m.group(1), m.group(2)
                if len(src) == 4 and len(dst) >= 4 and \
                        len(dst) % 4 == 0:
                    try:
                        cmap[int(src, 16)] = "".join(
                            chr(int(dst[i:i + 4], 16))
                            for i in range(0, len(dst), 4))
                    except ValueError:
                        pass
        for block in re.findall(r"beginbfrange(.*?)endbfrange",
                                text, re.S):
            for m in re.finditer(
                    r"<([0-9A-Fa-f]{4})>\s*<([0-9A-Fa-f]{4})>\s*"
                    r"<([0-9A-Fa-f]{4})>", block):
                lo, hi, dst = (int(m.group(1), 16),
                               int(m.group(2), 16),
                               int(m.group(3), 16))
                if 0 <= hi - lo <= 4096:
                    for code in range(lo, hi + 1):
                        cmap[code] = chr(dst + (code - lo))
            for m in re.finditer(
                    r"<([0-9A-Fa-f]{4})>\s*<([0-9A-Fa-f]{4})>\s*"
                    r"\[([^\]]*)\]", block):
                lo = int(m.group(1), 16)
                dsts = re.findall(r"<([0-9A-Fa-f]{4})>", m.group(3))
                for off, d in enumerate(dsts):
                    cmap[lo + off] = chr(int(d, 16))
    return cmap


def _pdf_unescape(raw):
    out = bytearray()
    i = 0
    while i < len(raw):
        b = raw[i]
        if b == 0x5C and i + 1 < len(raw):  # backslash
            n = raw[i + 1]
            if n in b"nrtbf":
                out.append({ord("n"): 10, ord("r"): 13, ord("t"): 9,
                            ord("b"): 8, ord("f"): 12}[n])
                i += 2
            elif n in b"()\\":
                out.append(n)
                i += 2
            elif 48 <= n <= 55:  # octal escape, up to 3 digits
                j = i + 1
                val = 0
                while j < len(raw) and j < i + 4 and 48 <= raw[j] <= 55:
                    val = val * 8 + (raw[j] - 48)
                    j += 1
                out.append(val & 0xFF)
                i = j
            elif n in (10, 13):  # line continuation
                i += 2
                if n == 13 and i < len(raw) and raw[i] == 10:
                    i += 1
            else:
                out.append(n)
                i += 2
        else:
            out.append(b)
            i += 1
    return bytes(out)


def _pdf_decode_bytes(raw, cmap):
    """Decode a PDF string payload: UTF-16BE BOM, ToUnicode CID
    codes, UTF-8, then latin-1."""
    if raw.startswith(b"\xfe\xff"):
        return raw[2:].decode("utf-16-be", "replace")
    if cmap and len(raw) >= 2 and len(raw) % 2 == 0:
        codes = [int.from_bytes(raw[i:i + 2], "big")
                 for i in range(0, len(raw), 2)]
        hits = sum(1 for c in codes if c in cmap)
        if hits >= max(1, len(codes) // 2):
            return "".join(cmap.get(c, "") for c in codes)
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return raw.decode("latin-1", "replace")


def _pdf_text(path):
    """Stdlib PDF text extraction: literal and hex strings (incl.
    UTF-16BE), TJ kerning spaces, ToUnicode CID decoding, and
    line breaks from Td/TD/T*/Tm positioning."""
    try:
        data = open(path, "rb").read()
    except OSError:
        return ""
    streams = _pdf_streams(data)
    cmap = _pdf_tounicode(streams)
    lines = []
    for dec in streams:
        if b"beginbfchar" in dec or b"beginbfrange" in dec:
            continue
        cur = ""
        # Tokenize text-showing operations in stream order.
        pos = 0
        token_re = re.compile(
            rb"\((?:\\.|[^\\()])*\)"          # literal string
            rb"|<([0-9A-Fa-f\s]+)>"           # hex string
            rb"|\[(?:[^\[\]]|\((?:\\.|[^\\()])*\))*\]\s*TJ"
            rb"|T[dD*]|T[mM]|\bTj\b|'|\"")
        pending = None
        for m in token_re.finditer(dec):
            tok = m.group(0)
            if tok.startswith(b"("):
                pending = _pdf_decode_bytes(
                    _pdf_unescape(tok[1:-1]), cmap)
            elif tok.startswith(b"<"):
                hexs = re.sub(rb"\s+", b"", m.group(1))
                if len(hexs) % 2:
                    hexs += b"0"
                try:
                    pending = _pdf_decode_bytes(
                        bytes.fromhex(hexs.decode("ascii")), cmap)
                except ValueError:
                    pending = ""
            elif tok.startswith(b"["):
                parts = []
                inner = tok[1:tok.rfind(b"]")]
                for pm in re.finditer(
                        rb"\((?:\\.|[^\\()])*\)|<([0-9A-Fa-f\s]+)>|"
                        rb"(-?\d+(?:\.\d+)?)", inner):
                    pt = pm.group(0)
                    if pt.startswith(b"("):
                        parts.append(_pdf_decode_bytes(
                            _pdf_unescape(pt[1:-1]), cmap))
                    elif pt.startswith(b"<"):
                        hexs = re.sub(rb"\s+", b"", pm.group(1))
                        if len(hexs) % 2:
                            hexs += b"0"
                        try:
                            parts.append(_pdf_decode_bytes(
                                bytes.fromhex(hexs.decode("ascii")),
                                cmap))
                        except ValueError:
                            pass
                    else:
                        try:
                            if float(pt) <= -100:
                                parts.append(" ")
                        except ValueError:
                            pass
                cur += "".join(parts)  # TJ shows text itself
                pending = None
            elif tok in (b"Td", b"TD", b"T*", b"Tm", b"TM"):
                if cur.strip():
                    lines.append(cur)
                cur = ""
                pending = None
            elif tok in (b"Tj", b"'", b'"'):
                if pending:
                    cur += pending
                if tok in (b"'", b'"'):
                    if cur.strip():
                        lines.append(cur)
                    cur = ""
                pending = None
        if cur.strip():
            lines.append(cur)
    return "\n".join(lines)


def _docx_text(path):
    """Stdlib DOCX text extraction (word/document.xml)."""
    try:
        with zipfile.ZipFile(path) as zf:
            xml = zf.read("word/document.xml").decode("utf-8", "replace")
    except (OSError, KeyError, zipfile.BadZipFile):
        return ""
    xml = re.sub(r"</w:p>", "\n", xml)
    xml = re.sub(r"<w:tab[^>]*/>", " ", xml)
    text = re.sub(r"<[^>]+>", "", xml)
    return html.unescape(text)


def _discover_inputs(input_dir, exclude_dirs=None):
    """Return (files, sentences, json_docs, problems). The driver's
    own output/work dirs are never mined, even when they sit inside
    the input tree (re-running init must not mine its own artifacts)."""
    files, sentences, json_docs, problems = [], [], {}, []
    if not input_dir or not os.path.isdir(input_dir):
        return files, sentences, json_docs, [f"input dir not found: {input_dir}"]
    excluded = {os.path.abspath(d) for d in (exclude_dirs or []) if d}
    for root, dirs, names in os.walk(input_dir):
        dirs[:] = [d for d in sorted(dirs)
                   if os.path.abspath(os.path.join(root, d))
                   not in excluded
                   and d not in ("__pycache__", ".git")]
        for name in sorted(names):
            path = os.path.join(root, name)
            rel = os.path.relpath(path, input_dir)
            low = name.lower()
            if low == "case.json":
                continue
            try:
                if low.endswith(".pdf"):
                    text = _pdf_text(path)
                    if not text.strip():
                        problems.append(f"{rel}: PDF text extraction yielded "
                                        "no text (scanned or unsupported)")
                        continue
                    printable = sum(
                        1 for ch in text
                        if ch.isalnum() or ch in " \t\n.,;:!?()[]{}"
                        "，。；：！？、%+-*/=<>'\"-_")
                    if printable / max(len(text), 1) < 0.6:
                        problems.append(
                            f"{rel}: PDF text extraction yielded unusable "
                            "text (unmapped glyphs); not mined")
                        continue
                elif low.endswith((".md", ".txt", ".csv", ".tsv")):
                    text = open(path, encoding="utf-8", errors="replace").read()
                elif low.endswith(".docx"):
                    text = _docx_text(path)
                    if not text.strip():
                        problems.append(f"{rel}: DOCX text extraction "
                                        "yielded no text; not mined")
                        continue
                elif low.endswith((".html", ".htm")):
                    raw_html = open(path, encoding="utf-8",
                                    errors="replace").read()
                    text = re.sub(r"(?is)<(script|style)[^>]*>.*?</\1>",
                                  " ", raw_html)
                    text = re.sub(r"(?i)</(p|div|li|h[1-6]|tr)>", "\n",
                                  text)
                    text = re.sub(r"<[^>]+>", " ", text)
                    text = html.unescape(text)
                elif low.endswith(".json"):
                    text = open(path, encoding="utf-8", errors="replace").read()
                    try:
                        json_docs[rel] = json.loads(text)
                    except json.JSONDecodeError:
                        problems.append(f"{rel}: JSON parse failed; "
                                        "treated as text")
                elif low.endswith((".doc", ".xlsx", ".pptx", ".rtf",
                                    ".odt", ".png", ".jpg", ".jpeg",
                                    ".gif", ".bmp", ".webp")):
                    problems.append(f"{rel}: unsupported material format; "
                                    "not mined (limits stated, content "
                                    "not invented)")
                    continue
                else:
                    continue
            except OSError as exc:
                problems.append(f"{rel}: unreadable ({exc})")
                continue
            files.append(rel)
            sentences.extend(_split_sentences(text, rel))
    return files, sentences, json_docs, problems


def _record_from_sentences(sents, rid, title):
    cells = {}
    for dim in _DIMENSIONS:
        best, best_n = None, 0
        for s in sents:
            if s.get("heading"):
                continue
            n = _cue_count(s["text"], _DIM_CUES[dim])
            if n > best_n:
                best, best_n = s, n
        cells[dim] = best
    year = None
    for s in sents:
        m = re.search(r"\b(19|20)\d{2}\b", s["text"])
        if m:
            year = m.group(0)
            break
    toks = set()
    for s in sents:
        toks |= _tokens(s["text"])
    return {"id": rid, "title": title[:160], "year": year,
            "sentences": sents, "cells": cells, "tokens": toks}


def _mine_sources(files, sentences, json_docs):
    records = []
    used_ids = set()

    def next_id(explicit=None):
        if explicit and explicit not in used_ids:
            used_ids.add(explicit)
            return explicit
        n = 1
        while f"S{n}" in used_ids:
            n += 1
        used_ids.add(f"S{n}")
        return f"S{n}"

    # JSON records: arrays of objects with title-like keys.
    for rel in sorted(json_docs):
        doc = json_docs[rel]
        items = doc if isinstance(doc, list) else None
        if isinstance(doc, dict):
            for key in ("sources", "records", "references", "papers",
                        "literature", "studies"):
                if isinstance(doc.get(key), list):
                    items = doc[key]
                    break
        if not items:
            continue
        for i, item in enumerate(items):
            if not isinstance(item, dict):
                continue
            title = str(item.get("title") or item.get("name") or
                        item.get("citation") or f"{rel} record {i + 1}")
            sents = []
            for k in sorted(item):
                v = item[k]
                if isinstance(v, str) and len(v) >= 4:
                    sents.append({"file": rel, "line": i + 1,
                                  "text": f"{k}: {v}", "heading": False,
                                  "section": ""})
                elif isinstance(v, (int, float)) and not isinstance(v, bool):
                    sents.append({"file": rel, "line": i + 1,
                                  "text": f"{k}: {v}", "heading": False,
                                  "section": ""})
            if sents:
                records.append(_record_from_sentences(
                    sents, next_id(str(item.get("id") or "") or None), title))
    # Text records: chunk by headings / reference markers.
    by_file = {}
    for s in sentences:
        by_file.setdefault(s["file"], []).append(s)
    for rel in sorted(by_file):
        sents = by_file[rel]
        chunks, cur = [], []
        for s in sents:
            is_ref_start = bool(re.match(
                r"^\[\d{1,3}\]\s+\S|^\[?[A-Za-z]?\d+\]?\s*[.)、:：]|"
                r"^【\d+】|"
                r"^[A-Z][A-Za-z\-]+(?: et al\.| & [A-Z]| and [A-Z])"
                r".{0,60}\(\d{4}\)", s["text"])) and cur
            if (s.get("heading") and cur) or is_ref_start:
                chunks.append(cur)
                cur = [s]
            else:
                cur.append(s)
        if cur:
            chunks.append(cur)
        # A chunk becomes a source record only if it carries real
        # record structure: >=3 dimension hits, or >=2 with an explicit
        # id/year heading. Candidate-topic chunks and search-protocol
        # text are not source records. Protocol exclusion requires
        # protocol-like context (>=2 screening keys, or a screening
        # key plus a database cue): a lone "screened 120 patients"
        # inside an abstract must not nuke the record.
        for chunk in chunks:
            body = [s for s in chunk if not s.get("heading")]
            if len(body) < 2:
                continue
            head_text = chunk[0]["text"] if chunk else ""
            if re.search(r"^[Tt]\d+\b|候选|选题|方案|提议", head_text):
                continue
            screen_keys = set()
            for key, pat in (
                    ("identified", r"identified|检索到|共检索|检出"),
                    ("screened", r"screened|筛选后|去重后|初筛"),
                    ("included", r"included|最终纳入|纳入")):
                if any(re.search(pat + r"\D{0,20}\d[\d,]*", s["text"], re.I)
                       for s in body):
                    screen_keys.add(key)
            has_db = any(_cue_hit(s["text"], _DATABASE_CUES)
                         for s in body)
            if len(screen_keys) >= 2 or (screen_keys and has_db):
                continue
            dims_hit = sum(1 for d in _DIMENSIONS
                           if any(_cue_hit(s["text"], _DIM_CUES[d])
                                  for s in body))
            has_id_head = bool(re.match(r"^\[?[A-Za-z]\d+\]?\b",
                                        head_text)) or bool(
                re.search(r"\b(19|20)\d{2}\b", head_text))
            if dims_hit < 3 and not (dims_hit >= 2 and has_id_head):
                continue
            title = head_text or rel
            m = re.match(r"^\[?([A-Za-z]\d+)\]?\b", title)
            records.append(_record_from_sentences(
                chunk, next_id(m.group(1) if m else None), title))
    for r in records:
        for s in r["sentences"]:
            s["source_id"] = r["id"]
    return records


def _mine_topics(case_path, files, sentences, json_docs):
    topics = []
    seen = set()

    def add_topic(title, sents, origin):
        title = (title or "").strip()
        if not title:
            return
        first_body = next((s["text"][:60] for s in sents
                           if not s.get("heading")), "")
        key = (title.lower(), first_body)
        if key in seen:
            return
        seen.add(key)
        topics.append({"title": title[:160], "sentences": sents,
                       "origin": origin})

    # case.json structured topics.
    try:
        case = load_json(case_path) if case_path else {}
    except (OSError, json.JSONDecodeError):
        case = {}
    if isinstance(case, dict):
        for key in ("topics", "candidates", "proposals",
                    "candidate_topics", "research_questions", "questions",
                    "research_topics", "proposed_topics",
                    "candidate_proposals", "options", "ideas",
                    "topic_candidates", "候选选题", "选题", "研究选题"):
            items = case.get(key)
            if isinstance(items, dict):
                items = [dict(v, id=k) if isinstance(v, dict)
                         else {"title": str(v)}
                         for k, v in sorted(items.items())]
            if isinstance(items, list):
                for i, item in enumerate(items):
                    if isinstance(item, str):
                        add_topic(item, [{"file": "case.json", "line": i + 1,
                                          "text": item, "heading": False,
                                          "section": ""}], "case.json")
                    elif isinstance(item, dict):
                        title = str(item.get("title") or item.get("name")
                                    or item.get("question") or
                                    f"candidate {i + 1}")
                        sents = [{"file": "case.json", "line": i + 1,
                                  "text": f"{k}: {v}", "heading": False,
                                  "section": ""}
                                 for k, v in sorted(item.items())
                                 if isinstance(v, str) and len(v) >= 4]
                        add_topic(title, sents, "case.json")
    # Sections in task/materials naming candidates. Heading logic:
    # stop headings end candidate mode; id headings (T1, 选题一,
    # 候选2, Topic 3) and colon titles ("选题：...") start topics;
    # pure section labels ("Candidate topics", "候选选题") and
    # level-1 document titles only open candidate mode; inside the
    # mode every other heading starts a topic. Numbered body items
    # start topics whose following sentences belong to them.
    head_pat = re.compile(
        r"候选|选题|方案|提议|proposal|candidate|topic", re.I)
    stop_pat = re.compile(
        r"参考文献|约束|附录|references|constraints|appendix|"
        r"evaluation criteria|评分|评估标准|评审", re.I)
    id_pat = re.compile(
        r"^[Tt]\d+\b|候选\s*[一二三四五六七八九十\d]|"
        r"选题\s*[一二三四五六七八九十\d]|方案\s*[一二三四五六七八九十\d]|"
        r"提议\s*[一二三四五六七八九十\d]|"
        r"[Tt]opic\s*\d|[Cc]andidate\s*\d|[Pp]roposal\s*\d")
    label_pat = re.compile(
        r"^(候选)?(选题|方案|提议|topics?|candidates?|proposals?|"
        r"candidate topics|research topics|候选选题|研究选题)"
        r"(列表|清单|如下|list)?\s*[:：]?\s*$", re.I)
    by_file = {}
    for s in sentences:
        by_file.setdefault(s["file"], []).append(s)
    for rel in sorted(by_file):
        sents = by_file[rel]
        in_candidates = bool(re.search(
            r"proposal|topic|candidate|选题|方案", rel, re.I))
        cur_title, cur = None, []
        for s in sents:
            if s.get("heading"):
                if cur_title is not None:
                    add_topic(cur_title, cur, rel)
                cur_title, cur = None, []
                if stop_pat.search(s["text"]):
                    in_candidates = False
                    continue
                if id_pat.search(s["text"]):
                    in_candidates = True
                    cur_title = s["text"]
                    cur = [s]
                    continue
                if s.get("level", 2) == 1:
                    if head_pat.search(s["text"]):
                        in_candidates = True
                    continue
                if label_pat.match(s["text"].strip()):
                    in_candidates = True
                    continue
                colon = re.search(r"[:：]\s*(\S.{3,})$", s["text"])
                if colon and not re.match(r"(?i)^(task|任务)\b",
                                          s["text"]) and \
                        (in_candidates or head_pat.search(s["text"])):
                    in_candidates = True
                    cur_title = s["text"]
                    cur = [s]
                    continue
                if in_candidates:
                    cur_title = s["text"]
                    cur = [s]
                    continue
                if head_pat.search(s["text"]):
                    in_candidates = True
                continue
            if in_candidates and re.match(r"^\d+\s*[.)、]",
                                          s["text"]):
                if cur_title is not None:
                    add_topic(cur_title, cur, rel)
                cur_title = re.sub(r"^\d+\s*[.)、]\s*", "",
                                   s["text"])[:160]
                cur = [s]
            elif in_candidates and cur_title is not None:
                cur.append(s)
        if cur_title is not None:
            add_topic(cur_title, cur, rel)
    if not topics:
        # Fallback: research-question sentences become topics.
        for s in sentences:
            if _cue_hit(s["text"], ["研究问题", "research question",
                                    "问题是", "whether", "是否"]):
                add_topic(s["text"], [s], s["file"])
                if len(topics) >= 6:
                    break
    for i, t in enumerate(topics, 1):
        t["id"] = f"T{i}"
        toks = set()
        for s in t["sentences"]:
            toks |= _tokens(s["text"])
        t["tokens"] = toks
    return topics


def _best_sentence(sents, cues, exclude=None):
    best, best_n = None, 0
    for s in sents:
        if s.get("heading"):
            continue
        if exclude is not None and exclude(s["text"]):
            continue
        n = _cue_count(s["text"], cues)
        if n > best_n:
            best, best_n = s, n
    return best


def _best_sentence_pref(topic_sents, global_sents, cues, exclude=None):
    """Topic-own sentences first: a task-level sentence must not
    outrank the topic's own statement of its question fields."""
    s = _best_sentence(topic_sents, cues, exclude)
    if s is not None:
        return s
    return _best_sentence(global_sents, cues, exclude)


def _sd_only_baseline(text):
    """'standard deviation' is a statistic, not a comparator."""
    if not re.search(r"standard deviation|标准差", text, re.I):
        return False
    return not _cue_hit(text, ["相比", "对照", "基线", "现有方法",
                               "baseline", "versus", "compared with",
                               "comparator", "current practice"])


def _draft_sharpened(topic, global_sents):
    tsents = topic["sentences"]
    q, anchors, provisional = {}, {}, []
    obj = _best_sentence_pref(tsents, global_sents, _OBJECT_CUES)
    if obj is None and tsents:
        obj = tsents[0]
        provisional.append("object")
    var = _best_sentence_pref(tsents, global_sents, _VARIABLE_CUES)
    base = _best_sentence_pref(tsents, global_sents, _BASELINE_CUES,
                               exclude=_sd_only_baseline)
    fals = _best_sentence_pref(tsents, global_sents, _FALSIFIABLE_CUES)
    if fals is None:
        hyp = _best_sentence_pref(tsents, global_sents,
                                  _HYPOTHESIS_CUES)
        if hyp is not None:
            fals = hyp
            provisional.append("falsifiable")
    for field, sent in (("object", obj), ("variables", var),
                        ("baseline", base), ("falsifiable", fals)):
        if sent is not None:
            text = sent["text"]
            if field == "falsifiable" and field in provisional:
                text = ("Hypothesis fails if the stated effect is absent "
                        "or reversed against the baseline (restated from: "
                        + text[:160] + ")")
            q[field] = text[:300]
            anchors[field] = sent
        else:
            q[field] = ""
    return q, anchors, provisional


def _draft_delta(topic, exclude_texts=None):
    """Delta statement + type, both quote-anchored. The statement is
    the topic sentence carrying novelty cues (propose/novel/first/
    unlike/提出/首次/不同于…); a delta stated without novelty
    vocabulary falls back to the strongest method sentence, then to
    the longest remaining claim. Sentences already anchored as the
    sharpened object/variables/baseline/falsifiable statement are
    never the delta. Without any candidate, the first content
    sentence stands in and confidence is low."""
    exclude = exclude_texts or set()
    sents = [s for s in topic["sentences"]
             if not s.get("heading") and s["text"] not in exclude]
    delta_sent = _best_sentence(sents, _NOVELTY_CUES)
    if delta_sent is None:
        delta_sent = _best_sentence(sents, _DIM_CUES["method"])
    if delta_sent is None and sents:
        delta_sent = max(sents,
                         key=lambda s: len(_tokens(s["text"])))
    dims = {}
    for dim in ("method", "data", "conclusion"):
        s = _best_sentence(sents, _DIM_CUES[dim])
        dims[dim] = s["text"][:240] if s else ""
    statement = (delta_sent["text"][:300] if delta_sent
                 else (sents[0]["text"][:300] if sents else topic["title"]))
    return {"statement": statement, "dimensions": dims}, delta_sent


def _draft_delta_type(delta_sent, topic, covered):
    if covered:
        return "none_found", "high"
    text = (delta_sent["text"] if delta_sent else "") + " " + \
        " ".join(s["text"] for s in topic["sentences"][:6])
    low = text.lower()
    if _cue_hit(text, ["修正", "推翻", "质疑", "重新评估", "revise*",
                       "contradict*", "re-evaluate", "reassess*"]):
        return "conclusion_revision", "medium"
    if _cue_hit(text, ["方法", "算法", "模型", "框架", "estimator*",
                       "method*", "algorithm*", "model*",
                       "framework*"]) and _cue_hit(text, [
                           "创新", "首次", "新颖", "不同于", "区别于",
                           "提出", "新方法", "novel*", "unlike",
                           "differ*", "propose*", "innovative",
                           "original"]):
        return "new_method", "medium"
    if _cue_hit(text, ["是否", "能否", "whether", "research question",
                       "研究问题"]):
        return "new_question", "medium"
    if _cue_hit(text, ["结合", "融合", "整合", "用于", "应用到", "引入",
                       "combine*", "integrate*", "joint", "fusion",
                       "linkage", "linked", "applied to",
                       "application of"]):
        return "new_combination", "medium"
    if _cue_hit(text, ["人群", "场景", "迁移", "推广", "population*",
                       "setting*", "transfer*", "apply to", "in patients",
                       "in children", "in adults"]):
        return "new_population", "medium"
    return "new_combination", "low"


def _overlap_analysis(topic, records, delta_sent):
    """Rank sources by overlap; check delta coverage by containment."""
    ranked = []
    for r in records:
        jac = _jaccard(topic["tokens"], r["tokens"])
        cont = _containment(topic["tokens"], r["tokens"])
        dim_overlaps = {}
        for dim in _DIMENSIONS:
            cell = r["cells"].get(dim)
            if cell is not None:
                dim_overlaps[dim] = round(
                    _containment(_tokens(cell["text"]), topic["tokens"]), 4)
        ranked.append({"record": r, "jaccard": round(jac, 4),
                       "containment": round(cont, 4),
                       "record_tokens": len(r["tokens"]),
                       "topic_tokens": len(topic["tokens"]),
                       "dim_overlaps": dim_overlaps})
    ranked.sort(key=lambda x: (-x["jaccard"], x["record"]["id"]))
    # Delta coverage: does any source sentence contain the delta claim?
    coverage = None
    possible = None
    if delta_sent is not None:
        dtoks = _tokens(delta_sent["text"])
        if dtoks:
            for r in records:
                for s in r["sentences"]:
                    if s.get("heading"):
                        continue
                    c = _containment(dtoks, _tokens(s["text"]))
                    if c >= 0.6:
                        coverage = {"source_id": r["id"], "sentence": s,
                                    "containment": round(c, 4)}
                        break
                    if c >= 0.45 and possible is None:
                        possible = {"source_id": r["id"], "sentence": s,
                                    "containment": round(c, 4)}
                if coverage:
                    break
        # Paraphrase-level coverage signal: raw containment misses
        # reworded duplicates (morphological variants, Chinese
        # synonyms). A stemmed/unigram match raises possible
        # coverage for review; it never hard-caps by itself.
        if coverage is None and possible is None:
            ptoks = _para_tokens(delta_sent["text"])
            if ptoks:
                best = None
                for r in records:
                    cell_union = set()
                    for dim in ("method", "conclusion"):
                        cell = r["cells"].get(dim)
                        if cell is not None:
                            cell_union |= _para_tokens(cell["text"])
                    for s in r["sentences"]:
                        if s.get("heading"):
                            continue
                        pc = _containment(ptoks, _para_tokens(s["text"]))
                        if pc >= 0.5 and (best is None
                                          or pc > best[2]):
                            best = (r["id"], s, pc)
                    if cell_union:
                        uc = _containment(ptoks, cell_union)
                        if uc >= 0.65 and (best is None
                                           or uc > best[2]):
                            anchor = (r["cells"].get("method")
                                      or r["cells"].get("conclusion"))
                            best = (r["id"], anchor, uc)
                if best is not None:
                    possible = {"source_id": best[0],
                                "sentence": best[1],
                                "containment": round(best[2], 4),
                                "paraphrase": True}
    closest = []
    for entry in ranked[:4]:
        r = entry["record"]
        row = {"source_id": r["id"]}
        comparable = True
        reasons = []
        for dim in _DIMENSIONS:
            cell = r["cells"].get(dim)
            if cell is not None:
                row[dim] = cell["text"][:240]
            else:
                row[dim] = ""
                comparable = False
                reasons.append(f"provided record does not state {dim}")
        row["comparable"] = comparable
        row["noncomparable_reason"] = "; ".join(reasons)
        row["covers_delta"] = bool(
            coverage and coverage["source_id"] == r["id"])
        row["coverage_locator"] = (
            _anchor(coverage["sentence"]) if row["covers_delta"] else "")
        row["overlap"] = {"jaccard": entry["jaccard"],
                          "containment": entry["containment"],
                          "record_tokens": entry["record_tokens"],
                          "topic_tokens": entry["topic_tokens"],
                          "dimensions": entry["dim_overlaps"]}
        row["provisional"] = True
        closest.append(row)
    return closest, coverage, possible, ranked


def _delta_differences(topic, records, closest, coverage=None,
                       delta_sent=None, possible=None):
    """Per-dimension topic-vs-source difference table for the closest
    prior works. Each cell carries both sides' anchors; the verdict
    is lexical (containment), stated as such: differs / same /
    unclear / not_stated. This is the explicit innovation-criteria
    evidence: novelty is judged dimension by dimension, not by one
    overlap number. When delta coverage is confirmed against a
    source, that source's method verdict is 'same' by construction
    (the delta sentence is contained in the source sentence)."""
    rec_by_id = {r["id"]: r for r in records}
    diffs = []
    for c in closest[:3]:
        rec = rec_by_id.get(c["source_id"])
        if rec is None:
            continue
        for dim in _DIMENSIONS:
            cell = rec["cells"].get(dim)
            if dim == "method" and coverage is not None and \
                    coverage["source_id"] == c["source_id"] and \
                    delta_sent is not None:
                diffs.append({
                    "source_id": c["source_id"], "dimension": dim,
                    "verdict": "same",
                    "topic_claim": delta_sent["text"][:240],
                    "topic_anchor": _anchor(delta_sent),
                    "source_claim": coverage["sentence"]["text"][:240],
                    "source_anchor": _anchor(coverage["sentence"]),
                    "containment": coverage["containment"]})
                continue
            t_sent = _best_sentence(topic["sentences"], _DIM_CUES[dim])
            if dim == "method" and delta_sent is not None:
                t_sent = delta_sent
            if cell is None or t_sent is None:
                diffs.append({
                    "source_id": c["source_id"], "dimension": dim,
                    "verdict": "not_stated",
                    "topic_claim": (t_sent["text"][:240]
                                    if t_sent else ""),
                    "topic_anchor": (_anchor(t_sent) if t_sent else ""),
                    "source_claim": (cell["text"][:240] if cell else ""),
                    "source_anchor": (_anchor(cell) if cell else ""),
                    "containment": None})
                continue
            cont = _containment(_tokens(t_sent["text"]),
                                _tokens(cell["text"]))
            verdict = ("differs" if cont < 0.45 else
                       "same" if cont >= 0.6 else "unclear")
            if verdict == "differs" and dim == "method" and \
                    possible is not None and \
                    possible.get("paraphrase") and \
                    possible["source_id"] == c["source_id"]:
                # Raw containment says differs but the paraphrase
                # signal says likely covered: honest verdict is
                # unclear until reviewed.
                verdict = "unclear"
            diffs.append({
                "source_id": c["source_id"], "dimension": dim,
                "verdict": verdict,
                "topic_claim": t_sent["text"][:240],
                "topic_anchor": _anchor(t_sent),
                "source_claim": cell["text"][:240],
                "source_anchor": _anchor(cell),
                "containment": round(cont, 4)})
    return diffs


_QUANT_RE = re.compile(
    r"\d+(?:\.\d+)?\s*(?:%|％|percent|百分|per\s*100|/100|例|人|名|"
    r"patients?|cases?|deaths?|元|美元|dollars?|\$|hours?|小时|"
    r"days?|天|fold|倍|million|billion|万|亿)", re.I)


def _value_case(topic, records, delta, global_sents=None):
    """Grounded value argumentation: scientific importance (related
    gap sentences), beneficiaries, status-quo cost (quantified flag),
    change-if-successful, expected contribution (the delta). Every
    component is an anchored sentence or explicitly absent. Task-level
    statements (global_sents) are a fallback when the topic text
    itself is terse — the evidence anchor still names its source."""
    gs = global_sents or []
    ben = _best_sentence_pref(topic["sentences"], gs, _BENEFICIARY_CUES)
    cost = _best_sentence_pref(topic["sentences"], gs, _COST_CUES)
    change = _best_sentence_pref(topic["sentences"], gs, _CHANGE_CUES)
    imp = _best_sentence_pref(topic["sentences"], gs, _IMPORTANCE_CUES)
    gap_sent = None
    for r in records:
        for s in r["sentences"]:
            if s.get("heading") or not _cue_hit(s["text"], _GAP_CUES):
                continue
            if len(_tokens(s["text"]) & topic["tokens"]) >= 2:
                gap_sent = s
                break
        if gap_sent is not None:
            break
    lim = None
    for r in records:
        for s in r["sentences"]:
            if s.get("heading") or not _cue_hit(s["text"],
                                                _LIMITATION_CUES):
                continue
            if len(_tokens(s["text"]) & topic["tokens"]) >= 2:
                lim = s
                break
        if lim is not None:
            break
    quantified = bool(cost and _QUANT_RE.search(cost["text"]))
    components = {
        "importance": (_ev(gap_sent or imp) if (gap_sent or imp) else None),
        "beneficiaries": (_ev(ben) if ben else None),
        "status_quo_cost": (_ev(cost) if cost else None),
        "cost_quantified": quantified,
        "change_if_successful": (_ev(change) if change else None),
        "limitation_addressed": (_ev(lim) if lim else None),
        "expected_contribution": delta.get("statement", ""),
    }
    grounded = [k for k in ("importance", "beneficiaries",
                            "status_quo_cost", "change_if_successful",
                            "limitation_addressed")
                if components[k] is not None]
    components["grounded_components"] = grounded
    return components


def _draft_premises(topic, constraint_sents):
    """Premise status from topic text first, then constraint text.
    Resource-specific constraint sentences (data/equipment) only bind
    a topic when they share a distinctive token with it or are stated
    generically; a contradiction about one registry must not block
    topics that never use it."""
    premises = []
    topic_toks = topic["tokens"]
    generic_markers = ["all ", "全部", "通用", "standard", "public",
                       "公开", "open "]
    for ptype in PREMISE_TYPES:
        if ptype == "other":
            continue
        cues = _PREMISE_CUES[ptype]
        scoped = ptype in ("data_access", "equipment")

        def binds(s, in_topic):
            if in_topic or not scoped:
                return True
            if _cue_hit(s["text"], generic_markers):
                return True
            generic_toks = {"available", "data", "dataset", "records",
                            "public", "open", "access", "study",
                            "research", "patients", "cohort", "cohorts",
                            "survival", "model", "method", "analysis",
                            "results", "outcome", "risk", "prediction",
                            "download", "external", "teams",
                            "数据", "研究", "方法", "模型", "预测",
                            "患者", "样本", "结果", "分析", "评价",
                            "临床", "药物", "相互", "作用", "使用",
                            "基于", "进行", "通过", "提高", "改善",
                            "效果", "问题", "方面", "相关", "目前",
                            "现有", "需要", "能够", "具有", "包括",
                            "主要", "一种", "这个", "这些", "已经",
                            "没有", "不是", "可以", "对于", "其中",
                            "以及", "由于", "因此", "然而", "同时",
                            "此外", "一个", "数据集", "公开", "下载",
                            "获得", "开放", "外部", "团队", "人员"}
            shared = (_tokens(s["text"]) & topic_toks) - generic_toks
            return len(shared) >= 1

        def status_owner(text):
            """A status cue (contradicted/evidenced/assumed) belongs
            to the premise type whose cue appears first in the
            sentence: 'hospital data are not open; external teams
            cannot obtain them' contradicts data access, not the
            skills premise that merely mentions a team."""
            best_type, best_pos = None, None
            for other in PREMISE_TYPES:
                if other == "other":
                    continue
                pos = _cue_pos(text, _PREMISE_CUES[other])
                if pos is not None and (best_pos is None
                                        or pos < best_pos):
                    best_type, best_pos = other, pos
            return best_type

        contra_hit = evid = assumed = mention = None
        for pool, in_topic in ((topic["sentences"], True),
                               (constraint_sents, False)):
            for s in pool:
                if not _cue_hit(s["text"], cues) or not binds(s, in_topic):
                    continue
                owned = status_owner(s["text"]) == ptype
                if owned and contra_hit is None and _cue_hit(
                        s["text"], _CONTRADICTED_CUES):
                    contra_hit = s
                elif owned and evid is None and _cue_hit(
                        s["text"], _EVIDENCED_CUES):
                    evid = s
                elif owned and assumed is None and _cue_hit(
                        s["text"], _ASSUMED_CUES):
                    assumed = s
                elif mention is None:
                    mention = s
        required_sent = _best_sentence(topic["sentences"], cues)
        required = (required_sent["text"][:240] if required_sent else
                    f"topic requires {ptype} (no explicit requirement "
                    "sentence in topic text)")
        verify_step = {
            "data_access": "obtain written data-access confirmation "
                           "for the required dataset and record it as "
                           "premise evidence",
            "compute": "confirm compute allocation (quota / cluster "
                       "account) and record it as premise evidence",
            "equipment": "confirm equipment availability/booking and "
                         "record it as premise evidence",
            "time_window": "confirm the project window covers data "
                           "collection plus analysis and record the "
                           "dated window as premise evidence",
            "skills": "name the team member(s) covering this skill "
                      "and record the assignment as premise evidence",
            "ethics_compliance": "confirm ethics approval / consent "
                                 "pathway and record the approval "
                                 "reference as premise evidence",
        }.get(ptype, "supply premise evidence via overrides")
        if contra_hit is not None:
            premises.append({
                "premise": ptype, "status": "missing",
                "evidence": _ev(contra_hit, kind="fact"),
                "note": "contradicted by materials: " +
                        contra_hit["text"][:160],
                "required": required,
                "available": "contradicted: " + contra_hit["text"][:160],
                "gap": "materials state this premise is unavailable; "
                       "topic cannot proceed as stated on this premise",
                "verification": "re-scope the topic to an accessible "
                                "alternative or secure an exception, "
                                "then record the new evidence",
                "provisional": True})
        elif evid is not None:
            premises.append({
                "premise": ptype, "status": "evidenced",
                "evidence": _ev(evid), "note": "",
                "required": required,
                "available": evid["text"][:240],
                "gap": "",
                "verification": "re-verify at project start: " +
                                verify_step,
                "provisional": True})
        elif assumed is not None:
            premises.append({
                "premise": ptype, "status": "assumed", "evidence": None,
                "note": "stated assumption: " + assumed["text"][:160],
                "required": required,
                "available": "assumed: " + assumed["text"][:160],
                "gap": "assumption stated but not evidenced",
                "verification": verify_step,
                "provisional": True})
        elif mention is not None:
            premises.append({
                "premise": ptype, "status": "assumed", "evidence": None,
                "note": "mentioned without availability evidence: " +
                        mention["text"][:160],
                "required": required,
                "available": "mentioned only: " + mention["text"][:160],
                "gap": "mentioned without availability evidence",
                "verification": verify_step,
                "provisional": True})
        else:
            # Unmentioned is not contradicted: materials that never
            # discuss a premise leave it an unverified assumption,
            # not a proven absence. "missing" is reserved for
            # premises the materials state are unavailable.
            premises.append({
                "premise": ptype, "status": "assumed", "evidence": None,
                "note": "not mentioned in provided materials; drafted "
                        "as an unverified assumption",
                "required": required,
                "available": "",
                "gap": "not mentioned in provided materials; "
                       "verification required before committing",
                "verification": verify_step,
                "provisional": True})
    return premises


def _overlap_band(entry):
    """(novelty band score, scoop probability) for one closest-work
    entry. Jaccard collapses when the record is a full paper and
    the topic is short (denominator dominated by record size), so
    size-distorted pairs are banded by topic-token containment."""
    jac = entry["jaccard"]
    cont = entry["containment"]
    rt = entry.get("record_tokens", 0)
    tt = entry.get("topic_tokens", 0)
    if tt and rt >= 3 * tt:
        if cont >= 0.85:
            return 1, "high"
        if cont >= 0.70:
            return 2, "high"
        if cont >= 0.55:
            return 3, "medium"
        return 4, "low"
    if jac < 0.12:
        return 4, "low"
    if jac < 0.25:
        return 3, "medium"
    if jac < 0.4:
        return 2, "high"
    return 1, "high"


def _draft_risks(topic, closest, premises, coverage):
    max_jac = max([c["overlap"]["jaccard"] for c in closest], default=0.0)
    nearest = closest[0]["source_id"] if closest else None
    missing = [p["premise"] for p in premises if p["status"] == "missing"]
    scoop_prob = "low"
    for c in closest:
        _, p = _overlap_band(c["overlap"])
        if p == "high":
            scoop_prob = "high"
            break
        if p == "medium":
            scoop_prob = "medium"
    if coverage:
        scoop_mit = (f"Claimed delta is already covered by "
                     f"{coverage['source_id']}; reframe the delta away "
                     "from the covered claim or drop the topic")
    elif nearest:
        scoop_mit = (f"Differentiation vs {nearest} is the stated delta; "
                     f"monitor {nearest}-line updates before committing "
                     "resources")
    else:
        scoop_mit = ("No close prior work in provided scope; run a "
                     "dated literature search before committing")
    dead_prob = "high" if len(missing) >= 2 else (
        "medium" if missing else "low")
    dead_mit = ("Secure evidence for missing premise(s): " +
                ", ".join(missing)) if missing else (
        "Premises evidenced or assumed; re-verify at project start")
    method_mit = ("Head-to-head comparison against the stated baseline "
                  "on the stated outcome before scaling")
    return [
        {"type": "scoop",
         "description": (f"Closest prior work {nearest} overlap "
                         f"(jaccard {max_jac})" if nearest else
                         "No close prior work in provided scope"),
         "probability": scoop_prob, "impact": "high",
         "mitigation": scoop_mit,
         "trigger": (f"a new publication in the {nearest} line "
                     "claims the stated delta dimensions" if nearest
                     else "a dated literature search finds work "
                          "claiming the stated delta"),
         "fallback": ("reframe the delta onto a dimension where "
                      "delta_differences verdict is 'differs', or "
                      "switch to the fallback topic in alternatives"),
         "provisional": True},
        {"type": "dead_end",
         "description": ("Missing premise(s): " + ", ".join(missing)
                         if missing else
                         "No missing premises in provided materials"),
         "probability": dead_prob,
         "impact": "high" if "data_access" in missing else "medium",
         "mitigation": dead_mit,
         "trigger": ("premise(s) " + ", ".join(missing) +
                     " still unevidenced at project start" if missing
                     else "any premise re-verification fails at "
                          "project start"),
         "fallback": ("narrow scope to evidenced premises, or switch "
                      "to the fallback topic in alternatives"),
         "provisional": True},
        {"type": "method",
         "description": "Proposed approach may not beat the baseline",
         "probability": "medium" if scoop_prob in ("medium", "high")
         else "low",
         "impact": "medium", "mitigation": method_mit,
         "trigger": "head-to-head pilot shows no improvement over "
                    "the stated baseline on the stated outcome",
         "fallback": "adopt the baseline method and re-scope the "
                     "contribution to the data/conclusion dimension "
                     "where delta_differences verdict is 'differs'",
         "provisional": True},
    ]


def _draft_scores(topic, q, q_anchors, closest, coverage, possible,
                  premises, records, delta_sent, delta_type,
                  differences=None, value_case=None, q_prov=None):
    scores = {}
    q_prov = q_prov or []
    fields_present = [f for f in SHARPENING_FIELDS if q.get(f)]
    ev = [_ev(q_anchors[f]) for f in fields_present]
    if not ev and topic["sentences"]:
        ev = [_ev(topic["sentences"][0],
                  claim="Topic statement contains no sharpened-question "
                        "fields in the provided materials")]
    t_score = {4: 4, 3: 3, 2: 2, 1: 1, 0: 0}[len(fields_present)]
    # Testability 5 requires a checkable threshold in the topic's
    # own falsifiable sentence. A falsifiable restated mechanically
    # from a hypothesis sentence is provisional and caps at 4 —
    # the restated text must not earn the threshold it invented.
    fals_anchor = q_anchors.get("falsifiable")
    if len(fields_present) == 4 and fals_anchor is not None and \
            "falsifiable" not in q_prov and \
            (re.search(r"\d", fals_anchor["text"]) or _cue_hit(
                fals_anchor["text"],
                ["fails if", "not reduced", "below", "at least",
                 "低于", "不低于", "至少"])):
        t_score = 5
    scores["testability"] = {"score": t_score, "evidence": ev,
                             "provisional": True,
                             "confidence": "high"
                             if len(fields_present) == 4 and not q_prov
                             else "medium"}
    # Novelty.
    if not records:
        scores["novelty"] = {"score": None, "delta_type": delta_type,
                             "evidence": [], "provisional": True,
                             "confidence": "low"}
    else:
        max_jac = max([c["overlap"]["jaccard"] for c in closest],
                      default=0.0)
        if coverage:
            n_score = 1
        elif closest:
            n_score = min(_overlap_band(c["overlap"])[0]
                          for c in closest)
        else:
            n_score = 4
        if possible and not coverage:
            n_score = min(n_score, 2)
        # Distinct-delta lift: when the delta sentence itself barely
        # overlaps any closest-work sentence and the delta is of a
        # strong type, the residual novelty is real even if overall
        # domain vocabulary overlaps.
        if not coverage and delta_sent is not None and n_score < 4 \
                and delta_type in ("new_question", "new_method",
                                   "conclusion_revision"):
            dtoks = _tokens(delta_sent["text"])
            dcont = 0.0
            for c in closest[:2]:
                rec = next((r for r in records
                            if r["id"] == c["source_id"]), None)
                if rec is None:
                    continue
                for s in rec["sentences"]:
                    if not s.get("heading"):
                        dcont = max(dcont,
                                    _containment(dtoks,
                                                 _tokens(s["text"])))
            if dtoks and dcont < 0.25:
                n_score += 1
        distorted = any(
            c["overlap"].get("topic_tokens")
            and c["overlap"].get("record_tokens", 0)
            >= 3 * c["overlap"]["topic_tokens"] for c in closest)
        max_cont = max([c["overlap"]["containment"] for c in closest],
                       default=0.0)
        if n_score == 4 and len(closest) >= 2 and delta_type in (
                "new_question", "new_method", "conclusion_revision") \
                and max_jac < 0.08 and (not distorted or max_cont < 0.4):
            n_score = 5
        nev = []
        if delta_sent is not None:
            nev.append(_ev(delta_sent, kind="fact"))
        for c in closest[:2]:
            rec = next(r for r in records if r["id"] == c["source_id"])
            cell = rec["cells"].get("conclusion") or \
                rec["cells"].get("method")
            if cell is not None:
                nev.append(_ev(cell, claim=(
                    f"Closest prior work {c['source_id']} (overlap "
                    f"jaccard {c['overlap']['jaccard']}): " +
                    cell["text"][:160])))
        if coverage:
            nev.append(_ev(coverage["sentence"], claim=(
                "This sentence covers the claimed delta (containment "
                f"{coverage['containment']})")))
        # Per-dimension difference evidence: each 'differs' verdict
        # against the nearest work is an anchored novelty claim.
        for d in (differences or [])[:6]:
            if d["verdict"] == "differs" and d["topic_anchor"] \
                    and d["source_anchor"]:
                nev.append({
                    "source": d["source_id"],
                    "locator": d["source_anchor"],
                    "claim": (f"{d['dimension']} differs from "
                              f"{d['source_id']}: topic states "
                              f"\"{d['topic_claim'][:120]}\" "
                              f"({d['topic_anchor']}) vs source "
                              f"\"{d['source_claim'][:120]}\" "
                              f"(containment {d['containment']})"),
                    "kind": "fact"})
        entry = {"score": n_score, "delta_type": delta_type,
                 "evidence": nev, "provisional": True,
                 "confidence": "high" if coverage else (
                     "medium" if closest else "low")}
        if delta_type in ("new_population", "new_combination") \
                and n_score >= 4:
            rat = _best_sentence(topic["sentences"], _RATIONALE_CUES)
            if rat is not None:
                entry["nonobvious_argument"] = rat["text"][:300]
            else:
                entry["score"] = 3
        scores["novelty"] = entry
    # Significance from the grounded value case (anchor-aligned:
    # 5 = named beneficiaries + quantified status-quo cost;
    # 4 = beneficiary + cost or change-if-successful, sourced;
    # 3 = beneficiary + importance/limitation evidence;
    # 2 = a single grounded component or assertion only).
    vc = value_case or _value_case(topic, records, {})
    ben = vc.get("beneficiaries")
    cost = vc.get("status_quo_cost")
    change = vc.get("change_if_successful")
    imp = vc.get("importance")
    lim = vc.get("limitation_addressed")
    sev = [e for e in (ben, cost, change, imp, lim) if e]
    if ben and cost and vc.get("cost_quantified"):
        s_score = 5
    elif ben and (cost or change):
        s_score = 4
    elif ben and (imp or lim):
        s_score = 3
    elif sev:
        s_score = 2
    elif topic["sentences"]:
        sev = [_ev(topic["sentences"][0],
                   claim="Importance asserted in topic statement only; "
                         "no beneficiary/cost evidence in materials",
                   kind="inference")]
        s_score = 2
    else:
        s_score = None
    scores["significance"] = {"score": s_score, "evidence": sev,
                              "provisional": True,
                              "confidence": "medium" if sev else "low"}
    # Feasibility.
    missing = [p for p in premises if p["status"] == "missing"]
    assumed = [p for p in premises if p["status"] == "assumed"]
    contradicted = [p for p in missing
                    if p["note"].startswith("contradicted")]
    fev = [p["evidence"] for p in premises
           if p["status"] == "evidenced" and p.get("evidence")]
    if contradicted and any(p["premise"] == "data_access"
                            for p in contradicted):
        f_score = 0
    elif len(missing) >= 2:
        f_score = 1
    elif len(missing) == 1:
        f_score = 2
    elif len(assumed) >= 2:
        f_score = 3
    elif len(assumed) == 1:
        f_score = 4
    elif len(fev) >= 6:
        f_score = 5
    else:
        f_score = 4
    if not fev:
        anchor_sent = (topic["sentences"][0] if topic["sentences"]
                       else None)
        if anchor_sent is not None:
            fev = [_ev(anchor_sent,
                       claim="No feasibility premise is evidenced in "
                             "the provided materials",
                       kind="unknown")]
    scores["feasibility"] = {"score": f_score, "evidence": fev,
                             "provisional": True, "confidence": "medium"}
    return scores


def _draft_risk_score(risks, topic, closest=None, premises=None):
    ev = []
    if topic["sentences"]:
        ev.append(_ev(topic["sentences"][0],
                      claim="Risk register drafted from overlap and "
                            "premise analysis; mitigations provisional",
                      kind="inference"))

    def concrete(r):
        mit = str(r.get("mitigation") or "")
        if len(mit) < 40:
            return False
        refs = [c["source_id"] for c in (closest or [])]
        refs += [p["premise"] for p in (premises or [])]
        refs += ["baseline", "premise", "delta"]
        return any(ref and ref in mit for ref in refs)

    types = {r.get("type") for r in risks}
    if any(r["probability"] == "high" and r["impact"] == "high"
           and not concrete(r) for r in risks):
        worst = 3  # provisional mitigation counts partial
    elif {"scoop", "dead_end", "method"} <= types and \
            all(concrete(r) for r in risks):
        worst = 5
    else:
        worst = 4
    return {"score": worst, "evidence": ev, "provisional": True,
            "confidence": "medium"}


def _mine_conflicts(records):
    conflicts = []
    pos = ["显著提高", "显著改善", "显著优于", "明显优于", "有效", "支持",
           "优于", "increase*", "effective", "improve*",
           "significant benefit", "outperform*", "superior"]
    neg = ["无显著", "不显著", "无效", "不支持", "未见显著", "无差异",
           "no significant", "not effective", "no benefit",
           "decrease*", "no difference", "not superior"]
    # Precompute per-sentence token sets and polarity once: with
    # full-paper records the naive pairwise loop re-tokenizes the
    # same sentences quadratically.
    prepared = []
    for r in records:
        rows = []
        for s in r["sentences"]:
            if s.get("heading"):
                continue
            is_neg = _cue_hit(s["text"], neg)
            is_pos = _cue_hit(s["text"], pos) and not is_neg
            rows.append((s, _tokens(s["text"]), is_pos, is_neg))
        prepared.append(rows)
    for i in range(len(records)):
        for j in range(i + 1, len(records)):
            a, b = records[i], records[j]
            shared = a["tokens"] & b["tokens"]
            if len(shared) < 3:
                continue
            for sa, toks_a, pa, na in prepared[i]:
                for sb, toks_b, pb, nb in prepared[j]:
                    if len(toks_a & toks_b) < 3:
                        continue
                    if (pa and nb) or (na and pb):
                        na_n = re.search(r"n\s*=\s*(\d+)", sa["text"])
                        nb_n = re.search(r"n\s*=\s*(\d+)", sb["text"])
                        basis = ("provisional: scored to the source with "
                                 "the larger reported sample / more "
                                 "direct evaluation cell; agent to "
                                 "confirm")
                        if na_n and nb_n:
                            basis = (f"provisional: sample sizes "
                                     f"n={na_n.group(1)} vs "
                                     f"n={nb_n.group(1)}; scored to "
                                     "larger-n source pending review")
                        conflicts.append({
                            "topic_id": "",
                            "source_a": a["id"], "source_b": b["id"],
                            "conflict": (f"{a['id']}: {sa['text'][:160]} "
                                         f"vs {b['id']}: "
                                         f"{sb['text'][:160]}"),
                            "resolution": "provisional — see basis",
                            "resolution_basis": basis,
                            "provisional": True})
                        break
                else:
                    continue
                break
    return conflicts


def _mine_gaps(records, topics):
    gaps = []
    seen = set()
    for r in records:
        for s in r["sentences"]:
            if s.get("heading") or not _cue_hit(s["text"], _GAP_CUES):
                continue
            key = s["text"][:60]
            if key in seen:
                continue
            seen.add(key)
            stoks = _tokens(s["text"])
            related = [t["id"] for t in topics
                       if len(stoks & t["tokens"]) >= 2]
            gaps.append({"gap": s["text"][:300],
                         "related_topics": related,
                         "evidence": [_ev(s)], "provisional": True})
            if len(gaps) >= 12:
                return gaps
    return gaps


def _mine_search_protocol(sentences, records):
    dbs = sorted({c for c in _DATABASE_CUES
                  if any(c in s["text"].lower() for s in sentences)})
    queries = []
    for s in sentences:
        for m in re.findall(r"[\"“]([^\"”]{6,120})[\"”]", s["text"]):
            if m not in queries:
                queries.append(m)
        if _cue_hit(s["text"], ["检索式", "search string", "query:"]):
            queries.append(s["text"][:200])
    screening = {}
    pats = {
        "identified": [r"identified\D{0,20}(\d[\d,]*)",
                       r"检索到\D{0,6}(\d[\d,]*)",
                       r"共检索\D{0,6}(\d[\d,]*)",
                       r"检出\D{0,6}(\d[\d,]*)",
                       r"(\d[\d,]*)\s+(?:records?|studies|articles?|"
                       r"papers?)\s+(?:were\s+)?identified"],
        "screened": [r"screened\D{0,20}(\d[\d,]*)",
                     r"筛选后\D{0,6}(\d[\d,]*)",
                     r"去重后\D{0,6}(\d[\d,]*)",
                     r"初筛\D{0,6}(\d[\d,]*)",
                     r"(\d[\d,]*)\s+(?:records?|studies|articles?|"
                     r"papers?)\s+(?:were\s+)?screened"],
        "included": [r"included\D{0,20}(\d[\d,]*)",
                     r"纳入\D{0,6}(\d[\d,]*)",
                     r"最终纳入\D{0,6}(\d[\d,]*)",
                     r"(\d[\d,]*)\s+(?:records?|studies|articles?|"
                     r"papers?)\s+(?:were\s+)?included"],
    }

    def _screen_score(text):
        # Prefer protocol-context sentences (unit words, multiple
        # screening keys) over incidental mentions inside abstracts
        # ("screened 120 patients").
        score = 0
        if re.search(r"篇|条|records?|studies|articles?|papers?|文献",
                     text, re.I):
            score += 2
        keys = sum(1 for ps in pats.values()
                   if any(re.search(p, text, re.I) for p in ps))
        if keys >= 2:
            score += 2
        if _cue_hit(text, ["检索", "筛选", "协议", "search",
                           "screening", "protocol"]):
            score += 1
        return score

    for key, ps in pats.items():
        best = None
        for s in sentences:
            hit = None
            for p in ps:
                m = re.search(p, s["text"], re.I)
                if m:
                    hit = int(m.group(1).replace(",", ""))
                    break
            if hit is None:
                continue
            sc = _screen_score(s["text"])
            if best is None or sc > best[0]:
                best = (sc, hit)
        if best is not None:
            screening[key] = best[1]
    if "included" not in screening and records:
        screening["included"] = len(records)
    excl = []
    for s in sentences:
        m = re.search(r"排除\D{0,10}(\d[\d,]*)", s["text"]) or \
            re.search(r"excluded\D{0,20}(\d[\d,]*)", s["text"], re.I)
        if m:
            excl.append({"reason": s["text"][:160],
                         "count": int(m.group(1).replace(",", ""))})
    if excl:
        screening["excluded_with_reasons"] = excl
    return {"databases": dbs, "queries": queries[:10],
            "screening": screening}


def mine_ledger(case_path, input_dir, exclude_dirs=None):
    """Draft a full ledger from /input materials. Returns
    (ledger, checklist_lines, mining_summary)."""
    files, sentences, json_docs, problems = _discover_inputs(
        input_dir, exclude_dirs=exclude_dirs)
    records = _mine_sources(files, sentences, json_docs)
    topics = _mine_topics(case_path, files, sentences, json_docs)
    # A candidate-topic chunk must never double as a source record:
    # drop records whose sentences mostly belong to a mined topic
    # (self-overlap would tank novelty against the topic itself).
    topic_sent_keys = {(s["file"], s["line"], s["text"])
                       for t in topics for s in t["sentences"]}
    kept_records = []
    for r in records:
        keys = [(s["file"], s["line"], s["text"]) for s in r["sentences"]]
        shared = sum(1 for k in keys if k in topic_sent_keys)
        if keys and shared / len(keys) >= 0.5:
            continue
        kept_records.append(r)
    records = kept_records
    constraint_sents = [s for s in sentences
                        if re.search(r"constraint|约束", s["file"], re.I)
                        or _cue_hit(s["text"],
                                    ["约束", "条件", "constraint",
                                     "scenario", "feasib*", "可行"])]
    topic_keys = {(s["file"], s["line"], s["text"])
                  for t in topics for s in t["sentences"]}
    global_sents = [s for s in sentences
                    if s["file"].lower().endswith("task.md")
                    and (s["file"], s["line"], s["text"]) not in topic_keys]
    checklist = []
    ledger_topics = []
    for t in topics:
        q, q_anchors, q_prov = _draft_sharpened(t, global_sents)
        delta, delta_sent = _draft_delta(
            t, exclude_texts={s["text"] for s in q_anchors.values()})
        closest, coverage, possible, ranked = _overlap_analysis(
            t, records, delta_sent)
        differences = _delta_differences(t, records, closest,
                                         coverage=coverage,
                                         delta_sent=delta_sent,
                                         possible=possible)
        delta["differences"] = differences
        # Dimension statements grounded in 'differs' verdicts vs the
        # nearest work (falls back to the cue-matched sentence).
        nearest_id = closest[0]["source_id"] if closest else None
        for dim in ("method", "data", "conclusion"):
            d = next((x for x in differences
                      if x["source_id"] == nearest_id
                      and x["dimension"] == dim
                      and x["verdict"] == "differs"), None)
            if d is not None:
                delta["dimensions"][dim] = (
                    f"differs from {nearest_id}: topic "
                    f"\"{d['topic_claim'][:140]}\" vs source "
                    f"\"{d['source_claim'][:140]}\"")
        delta_type, dt_conf = _draft_delta_type(delta_sent, t, coverage)
        premises = _draft_premises(t, constraint_sents)
        risks = _draft_risks(t, closest, premises, coverage)
        value_case = _value_case(t, records, delta,
                                 global_sents=global_sents)
        scores = _draft_scores(t, q, q_anchors, closest, coverage,
                               possible, premises, records, delta_sent,
                               delta_type, differences=differences,
                               value_case=value_case, q_prov=q_prov)
        scores["risk_manageability"] = _draft_risk_score(
            risks, t, closest=closest, premises=premises)
        suggestions = []
        for f in SHARPENING_FIELDS:
            if not q.get(f):
                suggestions.append(
                    f"MISSING sharpened field '{f}': state it from the "
                    "materials or narrow the topic until it is statable")
        for p in premises:
            if p["status"] == "missing":
                suggestions.append(
                    f"Secure evidence for premise '{p['premise']}' "
                    f"({p['note']})")
            elif p["note"].startswith("not mentioned"):
                suggestions.append(
                    f"Verify premise '{p['premise']}': not mentioned "
                    "in provided materials (drafted as assumption)")
        if coverage:
            suggestions.append(
                f"Delta covered by {coverage['source_id']} "
                f"({coverage['sentence']['text'][:120]}); reframe the "
                "delta or drop the topic")
        if possible and not coverage:
            suggestions.append(
                f"Possible delta coverage by {possible['source_id']} "
                f"(containment {possible['containment']}); verify "
                "against the full text")
        if not records:
            suggestions.append(
                "No source records in materials: novelty cannot be "
                "assessed until a literature basis is supplied")
        ledger_topics.append({
            "id": t["id"], "title": t["title"],
            "sharpened_question": q,
            "closest_prior_work": closest,
            "delta": delta,
            "value_case": value_case,
            "scores": scores,
            "feasibility_premises": premises,
            "risks": risks,
            "conclusion": {"decision": "provisional — see ranking",
                           "conditions": "",
                           "what_would_change": ""},
            "improvement_suggestions": suggestions,
            "provisional": True,
        })
        # Checklist entries.
        for f in SHARPENING_FIELDS:
            if not q.get(f):
                checklist.append(
                    f"- MISSING {t['id']} sharpened_question.{f}: add it "
                    "via overrides.json (object/variables/baseline/"
                    "falsifiable) or accept needs_sharpening.")
        for f in q_prov:
            checklist.append(
                f"- REVIEW {t['id']} sharpened_question.{f}: drafted "
                "provisionally; confirm or replace via overrides.")
        if dt_conf == "low":
            checklist.append(
                f"- REVIEW {t['id']} delta_type={delta_type} "
                "(low-confidence mechanical typing); confirm via "
                "overrides.")
        if possible and not coverage:
            checklist.append(
                f"- REVIEW {t['id']} possible delta coverage by "
                f"{possible['source_id']} at "
                f"{_anchor(possible['sentence'])} (containment "
                f"{possible['containment']}"
                + (", paraphrase-level match" if possible.get(
                    "paraphrase") else "")
                + "); set covers_delta via "
                "overrides if confirmed.")
        for p in premises:
            if p["status"] == "missing":
                checklist.append(
                    f"- MISSING {t['id']} premise {p['premise']}: "
                    f"{p['note']}. Supply evidence via overrides or "
                    "accept the feasibility cap.")
            elif p["note"].startswith("not mentioned"):
                checklist.append(
                    f"- REVIEW {t['id']} premise {p['premise']}: not "
                    "mentioned in provided materials; drafted as an "
                    "assumption. Confirm it holds or supply evidence "
                    "via overrides.")
        for cid, entry in scores.items():
            if entry.get("score") is None:
                checklist.append(
                    f"- MISSING {t['id']} {cid}: cannot assess from "
                    "materials; supply evidence via overrides.")
            elif entry.get("confidence") == "low":
                checklist.append(
                    f"- REVIEW {t['id']} {cid} draft score "
                    f"{entry['score']} (low confidence); confirm or "
                    "override with evidence.")
    # Checklist priority: items that can move the top-rank decision
    # (top-2 draft topics, delta-coverage reviews, missing premises
    # on contenders) are tagged DECIDING and listed first, so a
    # budget-limited reviewer spends requests where they change
    # the outcome.
    weights0 = {c["id"]: c["weight"] for c in DEFAULT_CRITERIA}
    draft_rank = []
    for lt in ledger_topics:
        num = den = 0.0
        for cid, w in weights0.items():
            s = (lt["scores"].get(cid) or {}).get("score")
            if s is not None:
                num += w * s
                den += w
        draft_rank.append((lt["id"], num / den if den else 0.0))
    draft_rank.sort(key=lambda x: (-x[1], x[0]))
    top_score = draft_rank[0][1] if draft_rank else 0.0
    rankable_ids = {lt["id"] for lt in ledger_topics
                    if not sharpening_gaps(lt)}
    contenders = {tid for tid, s in draft_rank
                  if tid in rankable_ids and s >= top_score - 0.6}

    def deciding(line):
        if "possible delta coverage" in line:
            return True
        if "delta_type" in line:
            return any(f" {tid} " in line for tid in contenders)
        return any(f" {tid} " in line or f" {tid}:" in line
                   or f" {tid}." in line for tid in contenders)

    tagged = [(line + (" [DECIDING: can change the top-rank "
                        "decision]" if deciding(line) else ""))
              for line in checklist]
    checklist = ([l for l in tagged if "[DECIDING" in l]
                 + [l for l in tagged if "[DECIDING" not in l])
    conflicts = _mine_conflicts(records)
    gaps = _mine_gaps(records, topics)
    protocol = _mine_search_protocol(sentences, records)
    ledger = {
        "criteria": DEFAULT_CRITERIA,
        "evidence_scope": {
            "description": (
                f"Novelty judged only against the {len(records)} source "
                "record(s) provided in the case materials; this is not "
                "a global literature search. 'Not found' means not "
                "found within this scope."),
            "sources": [{"id": r["id"], "description": r["title"],
                         "date_range": r["year"] or "as provided"}
                        for r in records],
            "search_protocol": protocol,
        },
        "topics": ledger_topics,
        "conflicting_evidence": conflicts,
        "research_gaps": gaps,
    }
    summary = {"files": files, "records": len(records),
               "topics": len(topics), "problems": problems,
               "conflicts": len(conflicts), "gaps": len(gaps)}
    return ledger, checklist, summary


def apply_overrides(ledger, overrides):
    """Merge agent overrides into the drafted ledger; return change
    records. Overrides never delete evidence silently: replaced scores
    keep an audit entry."""
    changes = []
    if not isinstance(overrides, dict):
        return changes
    weights = overrides.get("criteria_weights") or {}
    for c in ledger.get("criteria", []):
        if c["id"] in weights:
            changes.append({"change": f"criterion {c['id']} weight "
                                      f"{c['weight']} -> "
                                      f"{weights[c['id']]}",
                            "basis": "agent_override"})
            c["weight"] = weights[c["id"]]
    by_id = {t["id"]: t for t in ledger.get("topics", [])}
    for tid, ov in sorted((overrides.get("topics") or {}).items()):
        t = by_id.get(tid)
        if t is None or not isinstance(ov, dict):
            changes.append({"change": f"override for unknown topic {tid} "
                                      "ignored", "basis": "agent_override"})
            continue
        if isinstance(ov.get("sharpened_question"), dict):
            for f, v in sorted(ov["sharpened_question"].items()):
                changes.append({"change": f"{tid} sharpened_question.{f} "
                                          "set by agent",
                                "basis": "agent_override"})
                t.setdefault("sharpened_question", {})[f] = v
        if isinstance(ov.get("delta"), dict):
            old_diffs = (t.get("delta") or {}).get("differences")
            t["delta"] = ov["delta"]
            if old_diffs and "differences" not in t["delta"]:
                t["delta"]["differences"] = old_diffs
            changes.append({"change": f"{tid} delta replaced",
                            "basis": "agent_override"})
        for sid, flag in sorted((ov.get("covers_delta") or {}).items()):
            for c in t.get("closest_prior_work", []):
                if c.get("source_id") == sid:
                    changes.append({"change": f"{tid} covers_delta[{sid}] "
                                              f"{c.get('covers_delta')} "
                                              f"-> {flag}",
                                    "basis": "agent_override"})
                    c["covers_delta"] = bool(flag)
                    c["provisional"] = False
        for ptype, pov in sorted((ov.get("premises") or {}).items()):
            for p in t.get("feasibility_premises", []):
                if p.get("premise") == ptype and isinstance(pov, dict):
                    changes.append({"change": f"{tid} premise {ptype} "
                                              f"{p.get('status')} -> "
                                              f"{pov.get('status')}",
                                    "basis": "agent_override"})
                    p.update(pov)
                    p["provisional"] = False
        if isinstance(ov.get("risks"), list):
            t["risks"] = ov["risks"]
            changes.append({"change": f"{tid} risks replaced",
                            "basis": "agent_override"})
        for cid, sov in sorted((ov.get("scores") or {}).items()):
            if not isinstance(sov, dict):
                continue
            cur = t.setdefault("scores", {}).setdefault(cid, {})
            old = cur.get("score")
            cur.update(sov)
            cur["provisional"] = False
            changes.append({"change": f"{tid}/{cid} score {old} -> "
                                      f"{cur.get('score')}",
                            "basis": "agent_override"})
        if isinstance(ov.get("conclusion"), dict):
            t["conclusion"] = ov["conclusion"]
            changes.append({"change": f"{tid} conclusion set",
                            "basis": "agent_override"})
        if isinstance(ov.get("improvement_suggestions"), list):
            t["improvement_suggestions"] = ov["improvement_suggestions"]
        t["provisional"] = False
    for key in ("conflicting_evidence", "research_gaps"):
        if isinstance(overrides.get(key), list):
            ledger[key] = overrides[key]
            changes.append({"change": f"{key} replaced by agent",
                            "basis": "agent_override"})
    return changes


def _finalize(case_id, fields, case_problems, ledger, out_dir,
              extra_changes=None):
    report = build_report(ledger)
    problems = case_problems + report["validation_problems"]
    report["validation_problems"] = problems
    facts = build_facts(report, ledger, case_id)
    provisional_any = any(r["provisional"] for r in report["ranking"])
    change_records = (
        list(extra_changes or [])
        + [{"change": f"cap applied {c['topic']}/{c['criterion']}: "
                      f"{c['claimed']} -> {c['effective']}",
            "reasons": c["reasons"]} for c in report["caps_applied"]]
        + [{"change": "validation problem", "detail": p}
           for p in problems])
    result, unfilled = fill_contract(fields, facts, "partial",
                                     change_records)
    complete = (not unfilled and not problems and not provisional_any
                and bool(report["ranking"]))
    status = "completed" if complete else "partial"
    if status != "partial":
        result, unfilled = fill_contract(fields, facts, status,
                                         change_records)
    result["case_id"] = case_id
    result["status"] = status
    result["unfilled_contract_fields"] = unfilled
    if "uncertainties" not in result:
        result["uncertainties"] = report["uncertainties"] + (
            [f"unfilled contract fields: {', '.join(unfilled)}"]
            if unfilled else [])
    if "change_records" not in result:
        result["change_records"] = change_records
    if "sources" not in result:
        result["sources"] = report["evidence_scope"].get("sources") or []
    md_map = {
        "evaluation.md": to_evaluation_md(report),
        "comparison.md": to_comparison_md(report),
        "evidence_matrix.md": to_evidence_matrix_md(report),
    }
    write_artifacts(out_dir, result, report, ledger, md_map)
    return result, report, unfilled


def cmd_init(args):
    case_id, fields, problems = read_case(args.case)
    input_dir = args.input_dir or (
        os.path.dirname(os.path.abspath(args.case)) if args.case else None)
    ledger, checklist, summary = mine_ledger(
        args.case, input_dir,
        exclude_dirs=[args.out_dir, args.work_dir])
    problems = problems + summary["problems"]
    try:
        os.makedirs(args.work_dir, exist_ok=True)
        dump_json(ledger, os.path.join(args.work_dir, "ledger.json"))
        dump_json(ledger_template(),
                  os.path.join(args.work_dir, "ledger.template.json"))
        write_text(
            "# Review checklist — drafted ledger corrections\n\n"
            "init mined the case materials and drafted the full ledger "
            "mechanically. Every draft judgement is provisional and "
            "carries a file:line anchor in ledger.json. Work this list: "
            "confirm or correct each item through "
            "`/app/work/overrides.json` (schema in SKILL.md), then run "
            "`run` + `verify`. Items not corrected stay as drafted — "
            "the draft is already a complete, honest artifact set.\n\n"
            + ("\n".join(checklist) if checklist else
               "- No MISSING/REVIEW items: draft is fully grounded in "
               "the provided materials.")
            + "\n",
            os.path.join(args.work_dir, "review_checklist.md"))
        if ledger["topics"]:
            result, report, unfilled = _finalize(
                case_id, fields, problems, ledger, args.out_dir)
        else:
            result, report, md_map = provisional_artifacts(
                case_id, fields, problems,
                "init: no candidate topics found in materials; see "
                "review_checklist.md")
            write_artifacts(args.out_dir, result, report, ledger, md_map)
            unfilled = result["unfilled_contract_fields"]
    except OSError as exc:
        print(f"cannot write artifacts: {exc}", file=sys.stderr)
        return 2
    print(f"init: case_id={case_id} files={len(summary['files'])} "
          f"records={summary['records']} topics={summary['topics']} "
          f"conflicts={summary['conflicts']} gaps={summary['gaps']} "
          f"checklist_items={len(checklist)} "
          f"unfilled={unfilled} problems={len(problems)}")
    return 0


def cmd_run(args):
    case_id, fields, case_problems = read_case(args.case)
    try:
        ledger = load_json(args.ledger)
    except (OSError, json.JSONDecodeError) as exc:
        result, report, md_map = provisional_artifacts(
            case_id, fields, case_problems,
            f"ledger unreadable ({exc}); no topics scored")
        try:
            write_artifacts(args.out_dir, result, report, {}, md_map)
        except OSError as exc2:
            print(f"cannot write artifacts: {exc2}", file=sys.stderr)
            return 2
        print("run: ledger unreadable; provisional partial set written")
        return 0
    extra_changes = []
    overrides_path = args.overrides or os.path.join(
        os.path.dirname(os.path.abspath(args.ledger)), "overrides.json")
    if overrides_path and os.path.isfile(overrides_path):
        try:
            overrides = load_json(overrides_path)
            extra_changes = apply_overrides(ledger, overrides)
        except (OSError, json.JSONDecodeError) as exc:
            extra_changes = [{"change": f"overrides unreadable ({exc}); "
                                        "draft kept",
                              "basis": "agent_override"}]
    try:
        result, report, unfilled = _finalize(
            case_id, fields, case_problems, ledger, args.out_dir,
            extra_changes)
    except OSError as exc:
        print(f"cannot write artifacts: {exc}", file=sys.stderr)
        return 2
    for r in report["ranking"]:
        print(f"{r['id']}: rank={r['rank']} score={r['weighted_score']} "
              f"coverage={r['coverage']} provisional={r['provisional']} "
              f"cannot_assess={r['cannot_assess']}")
    for n in report["needs_sharpening"]:
        print(f"{n['id']}: needs_sharpening gaps={n['gaps']}")
    print(f"status={result['status']} unfilled={unfilled} "
          f"caps={len(report['caps_applied'])} "
          f"problems={len(report['validation_problems'])} "
          f"overrides_applied={len(extra_changes)}")
    return 0


def cmd_verify(args):
    fails = []

    def check(name, ok, detail=""):
        print(f"{'PASS' if ok else 'FAIL'} {name}"
              + (f" — {detail}" if detail and not ok else ""))
        if not ok:
            fails.append(name)

    try:
        result = load_json(os.path.join(args.out_dir, "result.json"))
        report = load_json(os.path.join(args.out_dir, "report.json"))
        ledger = load_json(os.path.join(args.out_dir, "ledger.json"))
    except (OSError, json.JSONDecodeError) as exc:
        print(f"FAIL load artifacts — {exc}")
        print("SELF_CHECK: FAIL")
        return 1
    case_id, fields, _ = read_case(args.case) if args.case else (None, [], [])
    if args.case:
        check("case_id matches case", result.get("case_id") == case_id,
              f"result={result.get('case_id')} case={case_id}")
        missing_fields = [f for f in fields if f not in result]
        check("all contract fields present", not missing_fields,
              f"missing {missing_fields}")
        unfilled = set(result.get("unfilled_contract_fields") or [])
        bad_unfilled = [f for f in unfilled if result.get(f) is not None]
        check("unfilled fields are null", not bad_unfilled,
              f"non-null unfilled {bad_unfilled}")
        silent_null = [f for f in fields
                       if result.get(f) is None and f not in unfilled]
        check("no silent null contract fields", not silent_null,
              f"null but not listed unfilled: {silent_null}")
    recomputed = build_report(ledger)
    check("validation problems recompute",
          recomputed["validation_problems"] ==
          [p for p in report["validation_problems"]
           if p in recomputed["validation_problems"]]
          and set(recomputed["validation_problems"]) <=
          set(report["validation_problems"]),
          "delivered problems do not cover recomputed problems")
    check("caps recompute", recomputed["caps_applied"] ==
          report["caps_applied"])
    rec_rows = {r["id"]: r for r in recomputed["ranking"]}
    del_rows = {r["id"]: r for r in report["ranking"]}
    check("ranking topic set", set(rec_rows) == set(del_rows),
          f"recomputed {sorted(rec_rows)} vs delivered {sorted(del_rows)}")
    score_ok = True
    for tid in set(rec_rows) & set(del_rows):
        a, b = rec_rows[tid], del_rows[tid]
        if a["rank"] != b["rank"] or a["provisional"] != b["provisional"] \
                or a["cannot_assess"] != b["cannot_assess"]:
            score_ok = False
        sa, sb = a["weighted_score"], b["weighted_score"]
        if (sa is None) != (sb is None) or \
                (sa is not None and abs(sa - sb) > 1e-6):
            score_ok = False
    check("scores/ranks/coverage recompute", score_ok)
    check("sensitivity rank ranges recompute",
          recomputed["sensitivity"]["rank_range"] ==
          report["sensitivity"]["rank_range"])
    ledger_ids = [t.get("id") for t in ledger.get("topics", [])]
    seen = [r["id"] for r in report["ranking"]] + \
        [n["id"] for n in report["needs_sharpening"]]
    check("every topic appears exactly once",
          sorted(seen) == sorted(ledger_ids),
          f"ledger {sorted(ledger_ids)} vs delivered {sorted(seen)}")
    ev_ok = True
    for r in report["ranking"]:
        for cid, v in r["per_criterion"].items():
            if isinstance(v, dict) and not v.get("evidence"):
                ev_ok = False
    check("every delivered score carries evidence", ev_ok)
    disp = report.get("disposition") or {}
    check("disposition counts conserved",
          disp.get("conserved") is True
          and disp.get("ranked", 0) + disp.get("needs_sharpening", 0)
          == disp.get("topics_total")
          and disp.get("cells_assessed", 0)
          + disp.get("cells_cannot_assess", 0)
          == disp.get("criterion_cells"),
          f"disposition={disp}")
    check("disposition recomputes",
          recomputed.get("disposition") == disp)
    check("decision rationales recompute",
          {r["id"]: r.get("decision_rationale")
           for r in recomputed["ranking"]}
          == {r["id"]: r.get("decision_rationale")
              for r in report["ranking"]})
    check("alternatives recompute",
          recomputed.get("alternatives") == report.get("alternatives"))
    concl_ok = all(
        str((r.get("conclusion") or {}).get("decision", "")).strip()
        and str((r.get("conclusion") or {}).get("conditions",
                                                "")).strip()
        for r in report["ranking"] if r["rank"] == 1)
    check("rank-1 conclusion has decision + conditions", concl_ok)
    diff_ok = True
    for r in report["ranking"]:
        for d in (r.get("delta") or {}).get("differences") or []:
            if d.get("verdict") in ("differs", "same", "unclear") and \
                    not (d.get("topic_anchor")
                         and d.get("source_anchor")):
                diff_ok = False
    check("delta difference verdicts carry both anchors", diff_ok)
    status = result.get("status")
    unfilled = result.get("unfilled_contract_fields") or []
    provisional_any = any(r["provisional"] for r in report["ranking"])
    honest = True
    if status == "completed" and (unfilled or provisional_any
                                  or report["validation_problems"]):
        honest = False
    check("status honest", honest,
          f"status={status} unfilled={unfilled} "
          f"provisional={provisional_any}")
    for name in ("evaluation.md", "comparison.md", "evidence_matrix.md"):
        check(f"{name} present and non-empty",
              os.path.isfile(os.path.join(args.out_dir, name)) and
              os.path.getsize(os.path.join(args.out_dir, name)) > 0)
    print("SELF_CHECK: " + ("PASS" if not fails else "FAIL"))
    return 0 if not fails else 1


def cmd_legacy(args):
    try:
        ledger = load_json(args.ledger)
    except (OSError, json.JSONDecodeError) as exc:
        print(f"bad input: {exc}", file=sys.stderr)
        return 2
    report = build_report(ledger)
    dump_json(report, args.out)
    write_text(to_comparison_md(report), args.md)
    for r in report["ranking"]:
        print(f"{r['id']}: rank={r['rank']} score={r['weighted_score']} "
              f"coverage={r['coverage']} provisional={r['provisional']} "
              f"cannot_assess={r['cannot_assess']}")
    for n in report["needs_sharpening"]:
        print(f"{n['id']}: needs_sharpening gaps={n['gaps']}")
    print(f"flips={len(report['sensitivity']['flips'])} "
          f"problems={len(report['validation_problems'])}")
    return 1 if report["validation_problems"] else 0


def main():
    argv = sys.argv[1:]
    # Legacy form: evaluate_topics.py <ledger.json> [--out ..] [--md ..]
    # (a positional that is not a subcommand name routes to legacy mode,
    # because argparse subparsers would otherwise claim it.)
    if argv and argv[0] not in ("init", "run", "verify", "-h", "--help"):
        ap = argparse.ArgumentParser()
        ap.add_argument("ledger")
        ap.add_argument("--out", default="report.json")
        ap.add_argument("--md", default="comparison.md")
        return cmd_legacy(ap.parse_args(argv))
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd")
    p_init = sub.add_parser("init")
    p_init.add_argument("--case", default="/input/case.json")
    p_init.add_argument("--input-dir", default=None)
    p_init.add_argument("--out-dir", default="/app/output")
    p_init.add_argument("--work-dir", default="/app/work")
    p_run = sub.add_parser("run")
    p_run.add_argument("--case", default="/input/case.json")
    p_run.add_argument("--ledger", default="/app/work/ledger.json")
    p_run.add_argument("--overrides", default=None)
    p_run.add_argument("--out-dir", default="/app/output")
    p_ver = sub.add_parser("verify")
    p_ver.add_argument("--case", default=None)
    p_ver.add_argument("--out-dir", default="/app/output")
    args = ap.parse_args()
    if args.cmd == "init":
        return cmd_init(args)
    if args.cmd == "run":
        return cmd_run(args)
    if args.cmd == "verify":
        return cmd_verify(args)
    ap.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())
