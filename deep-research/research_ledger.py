#!/usr/bin/env python3
"""Research ledger for deep-research tasks.

Reads a ledger JSON (research question, sub-questions with search
plans, sources, evidence entries, claims) and produces:

  coverage.json  -- per-sub-question evidence coverage, claim
                    validation, dependency and search-log checks
  report.md      -- answer-first report skeleton filled from the
                    ledger (claims by status, evidence tables,
                    conflicts, gaps with their basis, methods)

The ledger is the audit trail: every claim must point at evidence
entries, every evidence entry must point at a source with a
locator.  The script checks those links mechanically and derives
coverage states; it never invents evidence.

Usage:
  python3 research_ledger.py <ledger.json> [--out-dir DIR]

Exit codes: 0 = ledger valid (gaps/conflicts are findings, not
errors); 1 = validation problems (unsupported claims, broken
links, dependency violations); 2 = unreadable/invalid input.

Stdlib only.  Deterministic output.
"""

import argparse
import json
import sys
from pathlib import Path

QUALITY_RANK = {"high": 3, "moderate": 2, "low": 1, "unrated": 0}
DIRECTIONS = {"supports", "contradicts", "mixed", "descriptive"}
CLAIM_STATUSES = {"established", "contested", "unknown"}


def load_ledger(path):
    try:
        text = Path(path).read_text(encoding="utf-8")
    except OSError as exc:
        print(f"error: cannot read ledger: {exc}", file=sys.stderr)
        sys.exit(2)
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        print(f"error: ledger is not valid JSON: {exc}", file=sys.stderr)
        sys.exit(2)
    if not isinstance(data, dict):
        print("error: ledger root must be a JSON object", file=sys.stderr)
        sys.exit(2)
    return data


def index_by_id(items, kind, problems):
    out = {}
    for it in items or []:
        if not isinstance(it, dict) or "id" not in it:
            problems.append(f"{kind} entry without id: {it!r}")
            continue
        if it["id"] in out:
            problems.append(f"duplicate {kind} id: {it['id']}")
        out[it["id"]] = it
    return out


def topo_order(sqs, problems):
    """Return sub-question ids in dependency order; flag cycles."""
    order, state = [], {}

    def visit(sid, stack):
        if state.get(sid) == "done":
            return
        if state.get(sid) == "visiting":
            problems.append(
                f"dependency cycle involving {sid}: {' -> '.join(stack + [sid])}")
            return
        state[sid] = "visiting"
        for dep in sqs[sid].get("depends_on", []) or []:
            if dep not in sqs:
                problems.append(f"{sid} depends on unknown sub-question {dep}")
                continue
            visit(dep, stack + [sid])
        state[sid] = "done"
        order.append(sid)

    for sid in sqs:
        visit(sid, [])
    return order


def coverage_state(ev_list, search):
    """Derive a sub-question's coverage state from its evidence."""
    executed = bool((search or {}).get("executed"))
    if not ev_list:
        return "searched_no_evidence" if executed else "not_searched"
    strong_support = [e for e in ev_list
                      if e.get("direction") == "supports"
                      and QUALITY_RANK.get(e.get("quality"), 0) >= 2]
    strong_contra = [e for e in ev_list
                     if e.get("direction") == "contradicts"
                     and QUALITY_RANK.get(e.get("quality"), 0) >= 2]
    any_support = [e for e in ev_list if e.get("direction") == "supports"]
    any_contra = [e for e in ev_list if e.get("direction") == "contradicts"]
    if (strong_support and strong_contra) or (any_support and any_contra
                                             and (strong_support or strong_contra)):
        return "conflicting"
    if len(ev_list) >= 2 and (strong_support or strong_contra):
        return "sufficient"
    if len(ev_list) >= 1 and (strong_support or strong_contra):
        return "thin_single_source"
    return "thin_weak_only"


def analyse(ledger):
    problems, warnings = [], []
    sqs = index_by_id(ledger.get("sub_questions"), "sub_question", problems)
    sources = {}
    for s in ledger.get("sources") or []:
        if not isinstance(s, dict) or "source_id" not in s:
            problems.append(f"source entry without source_id: {s!r}")
            continue
        if s["source_id"] in sources:
            problems.append(f"duplicate source_id: {s['source_id']}")
        sources[s["source_id"]] = s
    evidence = index_by_id(ledger.get("evidence"), "evidence", problems)
    claims = index_by_id(ledger.get("claims"), "claim", problems)

    # --- evidence link checks -------------------------------------
    ev_by_sq = {sid: [] for sid in sqs}
    for eid, ev in evidence.items():
        sq = ev.get("sub_question")
        if sq not in sqs:
            problems.append(f"evidence {eid} points at unknown sub-question {sq!r}")
        else:
            ev_by_sq[sq].append(ev)
        if ev.get("source_id") not in sources:
            problems.append(
                f"evidence {eid} points at unknown source {ev.get('source_id')!r}")
        if not ev.get("locator"):
            problems.append(f"evidence {eid} has no locator (unanchored)")
        if ev.get("direction") not in DIRECTIONS:
            problems.append(f"evidence {eid} direction {ev.get('direction')!r} "
                            f"not in {sorted(DIRECTIONS)}")
        if ev.get("quality") not in QUALITY_RANK:
            problems.append(f"evidence {eid} quality {ev.get('quality')!r} "
                            f"not in {sorted(QUALITY_RANK)}")
        elif ev["quality"] != "unrated" and not ev.get("quality_basis"):
            warnings.append(f"evidence {eid} graded {ev['quality']} "
                            f"without quality_basis")

    # --- dependency order + search-log checks ---------------------
    order = topo_order(sqs, problems)
    sq_report = {}
    for sid in order:
        sq = sqs[sid]
        search = sq.get("search") or {}
        ev_list = sorted(ev_by_sq[sid], key=lambda e: e["id"])
        state = coverage_state(ev_list, search)
        # A dependent sub-question searched before its dependency
        # yielded evidence is a planning smell worth flagging.
        for dep in sq.get("depends_on", []) or []:
            if dep in sq_report and search.get("executed") \
                    and sq_report[dep]["state"] in ("not_searched",
                                                    "searched_no_evidence"):
                warnings.append(
                    f"{sid} was searched although dependency {dep} has "
                    f"state {sq_report[dep]['state']} -- check whether "
                    f"{sid}'s queries assumed {dep}'s answer")
        if search.get("executed"):
            for field in ("sources", "queries", "stopping"):
                if not search.get(field):
                    warnings.append(f"{sid} search executed but {field} "
                                    f"not recorded")
        elif ev_list:
            warnings.append(f"{sid} has evidence but search.executed is "
                            f"false -- record how the evidence was found")
        sq_report[sid] = {
            "question": sq.get("question", ""),
            "depends_on": sq.get("depends_on", []) or [],
            "state": state,
            "evidence_ids": [e["id"] for e in ev_list],
            "evidence_count": len(ev_list),
            "quality_counts": {
                q: sum(1 for e in ev_list if e.get("quality") == q)
                for q in QUALITY_RANK},
            "direction_counts": {
                d: sum(1 for e in ev_list if e.get("direction") == d)
                for d in sorted(DIRECTIONS)},
            "search": {
                "executed": bool(search.get("executed")),
                "sources": search.get("sources", []),
                "queries": search.get("queries", []),
                "stopping": search.get("stopping", ""),
                "hits": search.get("hits"),
                "screened": search.get("screened"),
            },
        }

    # --- claim validation -----------------------------------------
    claim_report = {}
    for cid, cl in claims.items():
        ev_ids = cl.get("evidence", []) or []
        missing = [e for e in ev_ids if e not in evidence]
        if missing:
            problems.append(f"claim {cid} cites unknown evidence {missing}")
        ev_list = [evidence[e] for e in ev_ids if e in evidence]
        status = cl.get("status")
        if status not in CLAIM_STATUSES:
            problems.append(f"claim {cid} status {status!r} not in "
                            f"{sorted(CLAIM_STATUSES)}")
        dirs = {e.get("direction") for e in ev_list}
        sq_state = sq_report.get(cl.get("sub_question"), {}).get("state")
        if status == "established":
            if not ev_list:
                problems.append(f"claim {cid} is 'established' with no evidence")
            if "contradicts" in dirs and "supports" in dirs:
                problems.append(
                    f"claim {cid} is 'established' but its evidence "
                    f"conflicts -- downgrade to 'contested' or adjudicate")
            if ev_list and all(QUALITY_RANK.get(e.get("quality"), 0) <= 1
                               for e in ev_list):
                problems.append(
                    f"claim {cid} is 'established' on low/unrated "
                    f"evidence only")
        elif status == "contested":
            if not ("supports" in dirs and "contradicts" in dirs):
                warnings.append(
                    f"claim {cid} is 'contested' but its cited evidence "
                    f"does not show both sides (directions: {sorted(d for d in dirs if d)})")
        elif status == "unknown":
            if sq_state == "sufficient":
                warnings.append(
                    f"claim {cid} is 'unknown' although its sub-question "
                    f"has sufficient evidence -- re-check")
        claim_report[cid] = {
            "text": cl.get("text", ""),
            "sub_question": cl.get("sub_question"),
            "status": status,
            "evidence_ids": ev_ids,
            "sub_question_state": sq_state,
        }

    # --- gaps with their basis ------------------------------------
    gaps = []
    for sid in order:
        st = sq_report[sid]["state"]
        if st == "not_searched":
            gaps.append({"sub_question": sid, "kind": "retrieval_gap",
                         "basis": "sub-question not yet searched"})
        elif st == "searched_no_evidence":
            gaps.append({"sub_question": sid, "kind": "searched_empty",
                         "basis": "search executed, no admissible evidence found"})
        elif st == "thin_weak_only":
            gaps.append({"sub_question": sid, "kind": "weak_evidence_only",
                         "basis": "only low/unrated evidence; treat as open"})
        elif st == "thin_single_source":
            gaps.append({"sub_question": sid, "kind": "single_source",
                         "basis": "one usable source; corroboration missing"})

    coverage = {
        "research_question": ledger.get("research_question", ""),
        "scope": ledger.get("scope", {}),
        "sub_question_order": order,
        "sub_questions": sq_report,
        "claims": claim_report,
        "gaps": gaps,
        "problems": problems,
        "warnings": warnings,
        "summary": {
            "sub_questions": len(sqs),
            "sources": len(sources),
            "evidence": len(evidence),
            "claims": len(claims),
            "states": {st: sum(1 for r in sq_report.values()
                               if r["state"] == st)
                       for st in sorted({r["state"] for r in sq_report.values()})},
        },
    }
    return coverage, sources, evidence


def render_report(ledger, coverage, sources, evidence):
    sqs = {s["id"]: s for s in ledger.get("sub_questions") or []}
    lines = []
    lines.append(f"# Deep research report — {coverage['research_question']}")
    lines.append("")
    lines.append("## Answer first")
    lines.append("")
    by_status = {"established": [], "contested": [], "unknown": []}
    for cid, cl in coverage["claims"].items():
        if cl["status"] in by_status:
            by_status[cl["status"]].append((cid, cl))
    labels = {"established": "Established (evidence supports, no live conflict)",
              "contested": "Contested (evidence on both sides)",
              "unknown": "Unknown (evidence insufficient)"}
    for status in ("established", "contested", "unknown"):
        lines.append(f"### {labels[status]}")
        lines.append("")
        if not by_status[status]:
            lines.append("- (none)")
        for cid, cl in sorted(by_status[status]):
            ev = ", ".join(cl["evidence_ids"]) or "no evidence cited"
            lines.append(f"- **{cid}** ({cl['sub_question']}): {cl['text']} "
                         f"[evidence: {ev}]")
        lines.append("")
    lines.append("## Sub-question evidence")
    lines.append("")
    for sid in coverage["sub_question_order"]:
        rep = coverage["sub_questions"][sid]
        lines.append(f"### {sid} — {rep['question']}")
        lines.append("")
        lines.append(f"- Coverage state: **{rep['state']}** "
                     f"({rep['evidence_count']} evidence entries; "
                     f"depends on: {', '.join(rep['depends_on']) or '—'})")
        lines.append("")
        if rep["evidence_ids"]:
            lines.append("| ID | Source | Locator | Finding | Direction | Quality |")
            lines.append("|---|---|---|---|---|---|")
            for eid in rep["evidence_ids"]:
                ev = evidence[eid]
                src = sources.get(ev.get("source_id"), {})
                src_name = src.get("title") or ev.get("source_id")
                finding = (ev.get("finding") or "").replace("|", "\\|")
                lines.append(
                    f"| {eid} | {src_name} | {ev.get('locator','')} | "
                    f"{finding} | {ev.get('direction','')} | "
                    f"{ev.get('quality','')} |")
            lines.append("")
            for eid in rep["evidence_ids"]:
                ev = evidence[eid]
                if ev.get("quote"):
                    lines.append(f"> {eid} ({ev.get('source_id')}, "
                                 f"{ev.get('locator','')}): “{ev['quote']}”")
            lines.append("")
        else:
            lines.append("No evidence entries. See gaps below for the basis.")
            lines.append("")
    lines.append("## Conflicts")
    lines.append("")
    conflicts = [sid for sid in coverage["sub_question_order"]
                 if coverage["sub_questions"][sid]["state"] == "conflicting"]
    if not conflicts:
        lines.append("- No sub-question currently shows conflicting evidence.")
    for sid in conflicts:
        rep = coverage["sub_questions"][sid]
        sup = [e for e in rep["evidence_ids"]
               if evidence[e].get("direction") == "supports"]
        con = [e for e in rep["evidence_ids"]
               if evidence[e].get("direction") == "contradicts"]
        lines.append(f"- **{sid}**: supporting {sup} vs contradicting {con}. "
                     f"Adjudication (conditions, quality, recency) must be "
                     f"written here before any claim is upgraded.")
    lines.append("")
    lines.append("## Research gaps (with basis)")
    lines.append("")
    if not coverage["gaps"]:
        lines.append("- No gaps derived from the ledger.")
    for g in coverage["gaps"]:
        lines.append(f"- **{g['sub_question']}** [{g['kind']}]: {g['basis']}")
    lines.append("")
    lines.append("## Methods — search log")
    lines.append("")
    for sid in coverage["sub_question_order"]:
        s = coverage["sub_questions"][sid]["search"]
        lines.append(f"- **{sid}**: executed={s['executed']}; "
                     f"sources={s['sources']}; queries={s['queries']}; "
                     f"stopping={s['stopping']!r}; hits={s['hits']}; "
                     f"screened={s['screened']}")
    lines.append("")
    lines.append("## Ledger validation")
    lines.append("")
    lines.append(f"- Problems: {coverage['problems'] or 'none'}")
    lines.append(f"- Warnings: {coverage['warnings'] or 'none'}")
    lines.append("")
    return "\n".join(lines)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("ledger", help="path to ledger JSON")
    ap.add_argument("--out-dir", default=".",
                    help="directory for coverage.json and report.md")
    args = ap.parse_args(argv)

    ledger = load_ledger(args.ledger)
    coverage, sources, evidence = analyse(ledger)
    out = Path(args.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    (out / "coverage.json").write_text(
        json.dumps(coverage, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8")
    (out / "report.md").write_text(
        render_report(ledger, coverage, sources, evidence),
        encoding="utf-8")

    s = coverage["summary"]
    print(f"sub_questions={s['sub_questions']} sources={s['sources']} "
          f"evidence={s['evidence']} claims={s['claims']}")
    print(f"states={s['states']}")
    print(f"gaps={len(coverage['gaps'])} "
          f"problems={len(coverage['problems'])} "
          f"warnings={len(coverage['warnings'])}")
    for p in coverage["problems"]:
        print(f"PROBLEM: {p}")
    for w in coverage["warnings"]:
        print(f"warning: {w}")
    return 1 if coverage["problems"] else 0


if __name__ == "__main__":
    sys.exit(main())
