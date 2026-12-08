#!/usr/bin/env python3
"""Recompute feasibility arithmetic for an experiment design under review.

Stdlib only. Reads a review-input JSON (schema: templates/review-input.template.json)
and independently recomputes every number the design claims:

  * budget: line totals, grand total, total vs cap, claimed vs recomputed
  * schedule: dependency cycles, critical-path duration (longest path over the
    step DAG), critical path vs stated window, claimed vs recomputed
  * materials: required quantity = per-run x runs x (1 + wastage), vs available
  * samples: total = groups x replicates x repeats, vs available
  * parameters: chosen value inside its declared finite domain
  * equipment: availability status and lead time vs first-use time

Findings print one per line:  BLOCKER|MAJOR|MINOR|INFO <path>: <message>
then a per-dimension verdict block and a summary line.

Exit codes: 0 = no BLOCKER findings; 1 = at least one BLOCKER;
2 = input unreadable / not JSON / schema unusable.

Usage: python3 check_feasibility.py <review-input.json> [--json]
"""

import json
import sys

EPS = 1e-9


def num(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool)


class Findings:
    def __init__(self):
        self.items = []  # (severity, path, message)

    def add(self, severity, path, message):
        self.items.append((severity, path, message))

    def count(self, severity):
        return sum(1 for s, _, _ in self.items if s == severity)


def check_budget(design, f):
    """Return verdict: feasible | infeasible | cannot-judge-from-materials."""
    budget = design.get("budget")
    if not isinstance(budget, dict):
        f.add("MAJOR", "budget", "no budget section in review input; cost cannot be judged")
        return "cannot-judge-from-materials"
    lines = budget.get("lines")
    if not isinstance(lines, list) or not lines:
        f.add("MAJOR", "budget.lines", "budget has no line items; a claimed total without lines is unverifiable")
        return "cannot-judge-from-materials"
    total = 0.0
    priced = True
    for i, ln in enumerate(lines):
        path = f"budget.lines[{i}]"
        if not isinstance(ln, dict):
            f.add("MAJOR", path, "line item is not an object")
            priced = False
            continue
        up, qty = ln.get("unit_price"), ln.get("quantity")
        if not num(up) or not num(qty):
            f.add("MAJOR", path, f"line '{ln.get('item', '?')}' lacks numeric unit_price/quantity; "
                                  "price must come from the case contract, never be invented")
            priced = False
            continue
        line_total = up * qty
        claimed = ln.get("claimed_line_total")
        if num(claimed) and abs(claimed - line_total) > 0.005 + EPS:
            f.add("MAJOR", path, f"line '{ln.get('item', '?')}': claimed {claimed:g} but "
                                  f"{up:g} x {qty:g} = {line_total:g}")
        total += line_total
    if not priced:
        return "cannot-judge-from-materials"
    claimed_total = budget.get("claimed_total")
    if num(claimed_total) and abs(claimed_total - total) > 0.005 + EPS:
        f.add("MAJOR", "budget.claimed_total",
              f"claimed total {claimed_total:g} but recomputed sum of lines = {total:g} "
              f"(difference {claimed_total - total:+g})")
    cap = budget.get("cap")
    if not num(cap):
        f.add("MINOR", "budget.cap", "no budget cap stated; total recomputed but cannot be judged against a cap")
        f.add("INFO", "budget", f"recomputed total = {total:g} {budget.get('currency', '')}".strip())
        return "cannot-judge-from-materials"
    f.add("INFO", "budget", f"recomputed total = {total:g}, cap = {cap:g}, headroom = {cap - total:g}")
    if total > cap + EPS:
        f.add("BLOCKER", "budget", f"recomputed total {total:g} exceeds cap {cap:g} by {total - cap:g}")
        return "infeasible"
    return "feasible"


def find_cycle(steps):
    """Return a cycle as a list of ids, or None. Iterative DFS with colors."""
    graph = {s["id"]: [d for d in s.get("depends_on", []) if d in steps_by_id(steps)] for s in steps}
    color = {}
    stack = []

    def visit(node):
        color[node] = 1
        stack.append(node)
        for dep in graph.get(node, []):
            if color.get(dep) == 1:
                i = stack.index(dep)
                return stack[i:] + [dep]
            if color.get(dep, 0) == 0:
                r = visit(dep)
                if r:
                    return r
        stack.pop()
        color[node] = 2
        return None

    for s in steps:
        if color.get(s["id"], 0) == 0:
            r = visit(s["id"])
            if r:
                return r
    return None


def steps_by_id(steps):
    return {s.get("id") for s in steps if isinstance(s, dict) and s.get("id")}


def critical_path(steps):
    """Longest path (sum of durations) over the DAG. Returns (hours, path_ids)."""
    by_id = {s["id"]: s for s in steps}
    memo = {}

    def longest(node):
        if node in memo:
            return memo[node]
        s = by_id[node]
        dur = s.get("duration_hours") if num(s.get("duration_hours")) else 0.0
        best_h, best_p = 0.0, []
        for dep in s.get("depends_on", []):
            if dep in by_id:
                h, p = longest(dep)
                if h > best_h:
                    best_h, best_p = h, p
        memo[node] = (best_h + dur, best_p + [node])
        return memo[node]

    total, path = 0.0, []
    for s in steps:
        h, p = longest(s["id"])
        if h > total:
            total, path = h, p
    return total, path


def earliest_start(steps):
    """Earliest start hour of each step along the DAG (for lead-time checks)."""
    by_id = {s["id"]: s for s in steps}
    memo = {}

    def start(node):
        if node in memo:
            return memo[node]
        s = by_id[node]
        est = 0.0
        for dep in s.get("depends_on", []):
            if dep in by_id:
                d = by_id[dep]
                dur = d.get("duration_hours") if num(d.get("duration_hours")) else 0.0
                est = max(est, start(dep) + dur)
        memo[node] = est
        return est

    return {s["id"]: start(s["id"]) for s in steps}


def check_schedule(design, f):
    sched = design.get("schedule")
    if not isinstance(sched, dict):
        f.add("MAJOR", "schedule", "no schedule section in review input; time cannot be judged")
        return "cannot-judge-from-materials"
    steps = sched.get("steps")
    if not isinstance(steps, list) or not steps:
        f.add("MAJOR", "schedule.steps", "schedule has no steps; duration claims are unverifiable")
        return "cannot-judge-from-materials"
    ids = steps_by_id(steps)
    usable = True
    for i, s in enumerate(steps):
        path = f"schedule.steps[{i}]"
        if not isinstance(s, dict) or not s.get("id"):
            f.add("MAJOR", path, "step lacks an id")
            usable = False
            continue
        if not num(s.get("duration_hours")):
            f.add("MAJOR", path, f"step '{s['id']}' has no numeric duration_hours; "
                                  "time must be estimated per step, not asserted in total")
            usable = False
        for dep in s.get("depends_on", []) or []:
            if dep not in ids:
                f.add("MAJOR", path, f"step '{s['id']}' depends on unknown step '{dep}'")
                usable = False
    if not usable:
        return "cannot-judge-from-materials"
    cycle = find_cycle(steps)
    if cycle:
        f.add("BLOCKER", "schedule", "dependency cycle: " + " -> ".join(cycle) +
              "; the plan as written can never start")
        return "infeasible"
    total, path = critical_path(steps)
    claimed = sched.get("claimed_critical_path_hours")
    if num(claimed) and abs(claimed - total) > 1e-6:
        f.add("MAJOR", "schedule.claimed_critical_path_hours",
              f"claimed critical path {claimed:g}h but recomputed = {total:g}h "
              f"({' -> '.join(path)})")
    window = sched.get("window_hours")
    f.add("INFO", "schedule", f"recomputed critical path = {total:g}h ({' -> '.join(path)})")
    if not num(window):
        f.add("MINOR", "schedule.window_hours", "no time window stated; critical path recomputed but unjudged")
        return "cannot-judge-from-materials"
    if total > window + EPS:
        f.add("BLOCKER", "schedule", f"critical path {total:g}h exceeds window {window:g}h "
                                      f"by {total - window:g}h")
        return "infeasible"
    return "feasible"


def check_materials(design, f):
    mats = design.get("materials")
    if not isinstance(mats, list) or not mats:
        f.add("MAJOR", "materials", "no materials section in review input; resource sufficiency cannot be judged")
        return "cannot-judge-from-materials"
    verdict = "feasible"
    blocked = False
    for i, m in enumerate(mats):
        path = f"materials[{i}]"
        if not isinstance(m, dict):
            f.add("MAJOR", path, "material entry is not an object")
            verdict = "cannot-judge-from-materials"
            continue
        per_run, runs = m.get("required_per_run"), m.get("runs")
        if not num(per_run) or not num(runs):
            f.add("MAJOR", path, f"material '{m.get('name', '?')}' lacks required_per_run/runs; "
                                  "sufficiency cannot be recomputed")
            verdict = "cannot-judge-from-materials"
            continue
        wastage = m.get("wastage_factor") if num(m.get("wastage_factor")) else 0.0
        required = per_run * runs * (1.0 + wastage)
        claimed = m.get("claimed_required")
        if num(claimed) and abs(claimed - required) > 1e-6:
            f.add("MAJOR", path, f"material '{m.get('name', '?')}': claimed required {claimed:g} but "
                                  f"{per_run:g} x {runs:g} x (1+{wastage:g}) = {required:g}")
        available = m.get("available")
        unit = m.get("unit", "")
        if not num(available):
            f.add("MAJOR", path, f"material '{m.get('name', '?')}' has no stated available quantity; "
                                  "'not written' is not 'sufficient'")
            verdict = "cannot-judge-from-materials"
            continue
        f.add("INFO", path, f"'{m.get('name', '?')}': required {required:g}{unit}, available {available:g}{unit}")
        if required > available + EPS:
            f.add("BLOCKER", path, f"material '{m.get('name', '?')}' shortfall: required {required:g}{unit} "
                                    f"> available {available:g}{unit} (short {required - available:g}{unit})")
            blocked = True
    return "infeasible" if blocked else verdict


def check_samples(design, f):
    s = design.get("samples")
    if not isinstance(s, dict):
        f.add("MINOR", "samples", "no samples section in review input; sample sufficiency unjudged")
        return "cannot-judge-from-materials"
    g, r, rep = s.get("groups"), s.get("replicates_per_group"), s.get("repeats")
    if not (num(g) and num(r) and num(rep)):
        f.add("MAJOR", "samples", "samples lack groups/replicates_per_group/repeats; total cannot be recomputed")
        return "cannot-judge-from-materials"
    total = g * r * rep
    claimed = s.get("claimed_total")
    if num(claimed) and abs(claimed - total) > EPS:
        f.add("MAJOR", "samples.claimed_total",
              f"claimed sample total {claimed:g} but {g:g} x {r:g} x {rep:g} = {total:g}")
    available = s.get("available")
    f.add("INFO", "samples", f"recomputed sample total = {total:g}")
    if not num(available):
        f.add("MAJOR", "samples.available", "no available sample count stated; 'not written' is not 'sufficient'")
        return "cannot-judge-from-materials"
    if total > available + EPS:
        f.add("BLOCKER", "samples", f"sample shortfall: required {total:g} > available {available:g} "
                                     f"(short {total - available:g})")
        return "infeasible"
    return "feasible"


def check_parameters(design, f):
    params = design.get("parameters")
    if not isinstance(params, list) or not params:
        f.add("MINOR", "parameters", "no parameters section in review input; parameter domains unjudged")
        return "cannot-judge-from-materials"
    verdict = "feasible"
    blocked = False
    for i, p in enumerate(params):
        path = f"parameters[{i}]"
        if not isinstance(p, dict):
            f.add("MAJOR", path, "parameter entry is not an object")
            verdict = "cannot-judge-from-materials"
            continue
        value, domain = p.get("value"), p.get("domain")
        if not num(value) or not (isinstance(domain, list) and len(domain) == 2
                                  and num(domain[0]) and num(domain[1])):
            f.add("MAJOR", path, f"parameter '{p.get('name', '?')}' lacks numeric value or finite domain [lo, hi]")
            verdict = "cannot-judge-from-materials"
            continue
        lo, hi = domain
        if lo > hi:
            f.add("MAJOR", path, f"parameter '{p.get('name', '?')}' domain [{lo:g}, {hi:g}] is empty (lo > hi)")
            blocked = True
            continue
        if value < lo - EPS or value > hi + EPS:
            f.add("BLOCKER", path, f"parameter '{p.get('name', '?')}' = {value:g}{p.get('unit', '')} "
                                    f"outside declared domain [{lo:g}, {hi:g}]")
            blocked = True
    return "infeasible" if blocked else verdict


def check_equipment(design, f):
    equip = design.get("equipment")
    if not isinstance(equip, list) or not equip:
        f.add("MINOR", "equipment", "no equipment section in review input; availability unjudged")
        return "cannot-judge-from-materials"
    verdict = "feasible"
    starts = {}
    sched = design.get("schedule")
    if isinstance(sched, dict) and isinstance(sched.get("steps"), list) and sched["steps"]:
        steps = [s for s in sched["steps"] if isinstance(s, dict) and s.get("id")]
        if steps and not find_cycle(steps):
            starts = earliest_start(steps)
    valid_status = {"available", "outsourcable", "needs_purchase", "unavailable", "unknown"}
    for i, e in enumerate(equip):
        path = f"equipment[{i}]"
        if not isinstance(e, dict):
            f.add("MAJOR", path, "equipment entry is not an object")
            verdict = "cannot-judge-from-materials"
            continue
        status = e.get("status")
        if status not in valid_status:
            f.add("MAJOR", path, f"equipment '{e.get('name', '?')}' status must be one of "
                                  "available/outsourcable/needs_purchase/unavailable/unknown")
            if verdict == "feasible":
                verdict = "cannot-judge-from-materials"
            continue
        if status == "unavailable":
            f.add("BLOCKER", path, f"equipment '{e.get('name', '?')}' is unavailable and the design depends on it")
            verdict = "infeasible"
        elif status == "unknown":
            f.add("MAJOR", path, f"equipment '{e.get('name', '?')}' availability unknown; "
                                  "'not written' is not 'available'")
            if verdict == "feasible":
                verdict = "cannot-judge-from-materials"
        elif status in ("needs_purchase", "outsourcable"):
            lead = e.get("lead_time_hours")
            first_use = e.get("first_use_step")
            if num(lead) and first_use in starts:
                if lead > starts[first_use] + EPS:
                    f.add("BLOCKER", path, f"equipment '{e.get('name', '?')}' lead time {lead:g}h exceeds "
                                            f"earliest start of first-use step '{first_use}' at {starts[first_use]:g}h")
                    verdict = "infeasible"
                else:
                    f.add("INFO", path, f"'{e.get('name', '?')}': lead {lead:g}h <= first use at {starts[first_use]:g}h")
            elif not num(lead):
                f.add("MAJOR", path, f"equipment '{e.get('name', '?')}' is {status} but no lead_time_hours stated")
                if verdict == "feasible":
                    verdict = "cannot-judge-from-materials"
    return verdict


def main(argv):
    if len(argv) < 2:
        print("usage: check_feasibility.py <review-input.json> [--json]", file=sys.stderr)
        return 2
    try:
        with open(argv[1], "r", encoding="utf-8") as fh:
            design = json.load(fh)
    except (OSError, json.JSONDecodeError) as exc:
        print(f"ERROR input: cannot read design JSON: {exc}")
        return 2
    if not isinstance(design, dict):
        print("ERROR input: top level must be a JSON object")
        return 2

    f = Findings()
    verdicts = {
        "cost": check_budget(design, f),
        "time": check_schedule(design, f),
        "materials": check_materials(design, f),
        "samples": check_samples(design, f),
        "parameters": check_parameters(design, f),
        "equipment": check_equipment(design, f),
    }

    if "--json" in argv[2:]:
        print(json.dumps({
            "plan_id": design.get("plan_id"),
            "verdicts": verdicts,
            "findings": [{"severity": s, "path": p, "message": m} for s, p, m in f.items],
            "summary": {sev: f.count(sev) for sev in ("BLOCKER", "MAJOR", "MINOR", "INFO")},
        }, ensure_ascii=False, indent=1))
    else:
        for sev, path, msg in f.items:
            print(f"{sev} {path}: {msg}")
        print("--- dimension verdicts (arithmetic only) ---")
        for dim, v in verdicts.items():
            print(f"{dim}: {v}")
        print(f"summary: blockers={f.count('BLOCKER')} majors={f.count('MAJOR')} "
              f"minors={f.count('MINOR')} infos={f.count('INFO')}")
    return 1 if f.count("BLOCKER") else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
