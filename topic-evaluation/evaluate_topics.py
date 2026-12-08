#!/usr/bin/env python3
"""Topic & novelty evaluation driver (stdlib only).

Modes:
  init   --case /input/case.json --out-dir /app/output --work-dir /app/work
         Read the case, write a provisional but contract-complete
         artifact set immediately (result.json with case_id and every
         output_contract field present, unfilled fields listed), and
         drop a ledger template into the work dir. After init the
         output dir is never empty.
  run    --case /input/case.json --ledger /app/work/ledger.json
         --out-dir /app/output
         Validate the ledger with hard gates, apply mechanical caps,
         compute ranking + sensitivity, fill every output_contract
         field of result.json from the computed facts (exact -> alias
         -> token match; no honest source -> null + listed unfilled +
         status partial), and write evaluation.md, comparison.md,
         evidence_matrix.md, report.json, ledger.json.
  verify --out-dir /app/output [--case /input/case.json]
         Independently recompute the report from the delivered
         ledger.json and check contract completeness, case_id,
         scores, ranks, coverage flags, sensitivity ranges and
         one-appearance-per-topic. Prints SELF_CHECK lines.
  legacy:  evaluate_topics.py ledger.json --out report.json --md table.md
         v1-compatible single-ledger run.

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
import json
import math
import os
import sys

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
            "per_criterion": per,
            "feasibility_premises": t.get("feasibility_premises") or [],
            "feasibility_verdict": feasibility_verdict(t, eff.get("feasibility")),
            "risks": t.get("risks", []),
            "conclusion": t.get("conclusion") or {},
            "improvement_suggestions": t.get("improvement_suggestions", []),
        })
    top = [r for r in rows if r["rank"] == 1]
    decision = {
        "recommended": [{"id": r["id"], "title": r["title"],
                         "weighted_score": r["weighted_score"],
                         "provisional": r["provisional"],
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
        "decision_summary": decision,
        "uncertainties": uncertainties,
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
}


def norm_tokens(name):
    out, cur = [], ""
    for ch in str(name):
        if ch.isalnum():
            cur += ch.lower()
        else:
            if cur:
                out.append(cur)
            cur = ""
    if cur:
        out.append(cur)
    return set(out)


def fill_contract(contract_fields, facts, status, change_records):
    """Return (result_dict, unfilled_fields)."""
    pool = dict(facts)
    pool["status"] = status
    pool["change_records"] = change_records
    result, unfilled = {}, []
    fact_keys = list(pool.keys())
    for field in contract_fields:
        if field in pool:
            result[field] = pool[field]
            continue
        alias = ALIASES.get(field)
        if alias and alias in pool:
            result[field] = pool[alias]
            continue
        ftoks = norm_tokens(field)
        best, best_overlap = None, 0
        for key in fact_keys:
            overlap = len(ftoks & norm_tokens(key))
            if overlap > best_overlap:
                best, best_overlap = key, overlap
        if best is not None and best_overlap >= 1 and \
                best_overlap >= max(1, len(ftoks) - 1):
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
        contract = case.get("output_contract") or {}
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


def cmd_init(args):
    case_id, fields, problems = read_case(args.case)
    result, report, md_map = provisional_artifacts(
        case_id, fields, problems,
        "init: case read, criteria/ledger not yet filled")
    try:
        write_artifacts(args.out_dir, result, report, ledger_template(),
                        md_map)
        os.makedirs(args.work_dir, exist_ok=True)
        dump_json(ledger_template(),
                  os.path.join(args.work_dir, "ledger.template.json"))
    except OSError as exc:
        print(f"cannot write artifacts: {exc}", file=sys.stderr)
        return 2
    print(f"init: case_id={case_id} contract_fields={len(fields)} "
          f"unfilled={result['unfilled_contract_fields']} "
          f"problems={len(problems)}")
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
    report = build_report(ledger)
    problems = case_problems + report["validation_problems"]
    report["validation_problems"] = problems
    facts = build_facts(report, ledger, case_id)
    provisional_any = any(r["provisional"] for r in report["ranking"])
    change_records = (
        [{"change": f"cap applied {c['topic']}/{c['criterion']}: "
                    f"{c['claimed']} -> {c['effective']}",
          "reasons": c["reasons"]} for c in report["caps_applied"]]
        + [{"change": "validation problem", "detail": p} for p in problems])
    # First pass with provisional status guess, then settle status.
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
    md_map = {
        "evaluation.md": to_evaluation_md(report),
        "comparison.md": to_comparison_md(report),
        "evidence_matrix.md": to_evidence_matrix_md(report),
    }
    try:
        write_artifacts(args.out_dir, result, report, ledger, md_map)
    except OSError as exc:
        print(f"cannot write artifacts: {exc}", file=sys.stderr)
        return 2
    for r in report["ranking"]:
        print(f"{r['id']}: rank={r['rank']} score={r['weighted_score']} "
              f"coverage={r['coverage']} provisional={r['provisional']} "
              f"cannot_assess={r['cannot_assess']}")
    for n in report["needs_sharpening"]:
        print(f"{n['id']}: needs_sharpening gaps={n['gaps']}")
    print(f"status={status} unfilled={unfilled} "
          f"caps={len(report['caps_applied'])} problems={len(problems)}")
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
    p_init.add_argument("--out-dir", default="/app/output")
    p_init.add_argument("--work-dir", default="/app/work")
    p_run = sub.add_parser("run")
    p_run.add_argument("--case", default="/input/case.json")
    p_run.add_argument("--ledger", default="/app/work/ledger.json")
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
