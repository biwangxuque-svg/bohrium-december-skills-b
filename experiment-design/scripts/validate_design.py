#!/usr/bin/env python3
"""Validate an experiment-design JSON against the design schema.

Checks (errors fail the plan; warnings flag judgment calls):
  - question + hypothesis present
  - every variable: role in {independent, dependent, controlled,
    confounder}, non-empty operational_definition, unit, method
  - every parameter: numeric value, unit, basis tag in
    {provided, standard-practice, derived, to-be-determined};
    if a domain [lo, hi] is declared the value must lie inside;
    'provided'/'derived' parameters must cite a basis_detail
  - every comparison: >=1 control, each control names the
    confound it excludes
  - readout_criteria non-empty; primary endpoint named
  - risks: >=1 entry, each with failure_mode, indicator,
    mitigation, stop_point
  - anomaly_handling non-empty
  - no orphan steps: step equipment/materials must reference
    declared resource ids; every step has duration_hours >= 0
  - arithmetic: budget total == sum(unit_price * quantity);
    sample_count == groups * replicates_per_group * repeats
    (when those fields are present); critical-path time ==
    longest dependency chain of step durations (when depends_on
    is used), else total time == sum of durations
  - variants (if present): each has criteria scores for
    information_gain, cost, time, risk, feasibility; a variant
    marked feasible must not declare constraint_violations
  - decision_points: every 'to-be-determined' parameter must
    appear in decision_points (by parameter name)
  - confirmations present (safety/ethics/availability/expert
    may be 'not-applicable' only with a reason string)

Usage: python3 validate_design.py <design.json> [--strict]
Exit: 0 ok, 1 errors (or warnings under --strict), 2 bad input.
Stdlib only, Python 3.8+.
"""
import json
import sys

ROLES = {"independent", "dependent", "controlled", "confounder"}
BASES = {"provided", "standard-practice", "derived", "to-be-determined"}
VARIANT_CRITERIA = ["information_gain", "cost", "time", "risk", "feasibility"]
EPS = 1e-6

errors = []
warnings = []


def err(path, msg):
    errors.append(f"ERROR {path}: {msg}")


def warn(path, msg):
    warnings.append(f"WARN {path}: {msg}")


def is_num(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool)


def check_variables(d):
    vars_ = d.get("variables")
    if not isinstance(vars_, list) or not vars_:
        err("variables", "missing or empty; a design needs declared variables")
        return
    roles_seen = set()
    for i, v in enumerate(vars_):
        p = f"variables[{i}]"
        if not isinstance(v, dict):
            err(p, "not an object")
            continue
        name = v.get("name") or f"#{i}"
        role = v.get("role")
        if role not in ROLES:
            err(p, f"variable '{name}' role must be one of {sorted(ROLES)}, got {role!r}")
        else:
            roles_seen.add(role)
        if not str(v.get("operational_definition") or "").strip():
            err(p, f"variable '{name}' has no operational_definition")
        if not str(v.get("unit") or "").strip():
            err(p, f"variable '{name}' has no unit")
        if not str(v.get("measurement_method") or "").strip():
            err(p, f"variable '{name}' has no measurement_method")
    if "independent" not in roles_seen:
        err("variables", "no independent variable declared")
    if "dependent" not in roles_seen:
        err("variables", "no dependent variable declared")
    if "confounder" not in roles_seen:
        warn("variables", "no confounder declared; plausible confounders should be named or explicitly ruled out")


def check_parameters(d):
    params = d.get("parameters")
    if not isinstance(params, list) or not params:
        err("parameters", "missing or empty")
        return set()
    tbd = set()
    for i, prm in enumerate(params):
        p = f"parameters[{i}]"
        if not isinstance(prm, dict):
            err(p, "not an object")
            continue
        name = prm.get("name") or f"#{i}"
        basis = prm.get("basis")
        if basis not in BASES:
            err(p, f"parameter '{name}' basis must be one of {sorted(BASES)}, got {basis!r}")
        if basis == "to-be-determined":
            tbd.add(name)
        if basis in ("provided", "derived") and not str(prm.get("basis_detail") or "").strip():
            err(p, f"parameter '{name}' basis '{basis}' requires basis_detail (source location or arithmetic)")
        val = prm.get("value")
        if basis != "to-be-determined" and not is_num(val):
            err(p, f"parameter '{name}' value must be numeric (or basis to-be-determined), got {val!r}")
        if not str(prm.get("unit") or "").strip():
            err(p, f"parameter '{name}' has no unit")
        dom = prm.get("domain")
        if dom is not None:
            if not (isinstance(dom, list) and len(dom) == 2 and all(is_num(x) for x in dom)):
                err(p, f"parameter '{name}' domain must be [lo, hi] numbers")
            elif dom[0] > dom[1]:
                err(p, f"parameter '{name}' domain lo > hi")
            elif is_num(val) and not (dom[0] - EPS <= val <= dom[1] + EPS):
                err(p, f"parameter '{name}' value {val} outside declared domain [{dom[0]}, {dom[1]}]")
        elif basis != "to-be-determined":
            warn(p, f"parameter '{name}' has no declared domain; state the allowed interval or why none applies")
        if not str(prm.get("out_of_range_handling") or "").strip():
            warn(p, f"parameter '{name}' has no out_of_range_handling")
    return tbd


def check_comparisons(d):
    comps = d.get("comparisons")
    if not isinstance(comps, list) or not comps:
        err("comparisons", "missing or empty; the hypothesis needs at least one comparison")
        return
    for i, c in enumerate(comps):
        p = f"comparisons[{i}]"
        if not isinstance(c, dict):
            err(p, "not an object")
            continue
        name = c.get("name") or f"#{i}"
        controls = c.get("controls")
        if not isinstance(controls, list) or not controls:
            err(p, f"comparison '{name}' has no controls")
            continue
        for j, ctl in enumerate(controls):
            cp = f"{p}.controls[{j}]"
            if not isinstance(ctl, dict):
                err(cp, "not an object")
                continue
            if not str(ctl.get("type") or "").strip():
                err(cp, "control has no type (blank/negative/positive/vehicle/gradient/reference)")
            if not str(ctl.get("excludes") or "").strip():
                err(cp, f"control '{ctl.get('type')}' does not name the confound/artifact it excludes")


def check_steps_and_resources(d):
    resources = d.get("resources") or {}
    eq_ids = {r.get("id") for r in resources.get("equipment", []) if isinstance(r, dict)}
    mat_ids = {r.get("id") for r in resources.get("materials", []) if isinstance(r, dict)}
    for kind in ("equipment", "materials"):
        for i, r in enumerate(resources.get(kind, []) or []):
            p = f"resources.{kind}[{i}]"
            if not isinstance(r, dict) or not r.get("id"):
                err(p, "resource entry needs an id")
                continue
            if "substitutable" not in r:
                warn(p, f"resource '{r.get('id')}' does not state substitutable true/false")
    steps = d.get("steps")
    if not isinstance(steps, list) or not steps:
        err("steps", "missing or empty")
        return
    step_ids = set()
    for i, s in enumerate(steps):
        p = f"steps[{i}]"
        if not isinstance(s, dict):
            err(p, "not an object")
            continue
        sid = s.get("id") or f"#{i}"
        step_ids.add(sid)
        if not str(s.get("action") or "").strip():
            err(p, f"step '{sid}' has no action")
        dur = s.get("duration_hours")
        if not is_num(dur) or dur < 0:
            err(p, f"step '{sid}' duration_hours must be a number >= 0, got {dur!r}")
        for ref in s.get("equipment", []) or []:
            if ref not in eq_ids:
                err(p, f"step '{sid}' references undeclared equipment '{ref}' (orphan step)")
        for ref in s.get("materials", []) or []:
            if ref not in mat_ids:
                err(p, f"step '{sid}' references undeclared material '{ref}' (orphan step)")
    for i, s in enumerate(steps):
        if isinstance(s, dict):
            for dep in s.get("depends_on", []) or []:
                if dep not in step_ids:
                    err(f"steps[{i}]", f"step '{s.get('id')}' depends_on unknown step '{dep}'")


def critical_path(steps):
    dur = {s.get("id"): float(s.get("duration_hours") or 0) for s in steps if isinstance(s, dict)}
    deps = {s.get("id"): list(s.get("depends_on") or []) for s in steps if isinstance(s, dict)}
    memo = {}

    def longest(sid, seen):
        if sid in memo:
            return memo[sid]
        if sid in seen:
            return 0.0  # cycle reported separately via total mismatch tolerance
        seen = seen | {sid}
        best = 0.0
        for dep in deps.get(sid, []):
            if dep in dur:
                best = max(best, longest(dep, seen))
        memo[sid] = dur.get(sid, 0.0) + best
        return memo[sid]

    return max((longest(sid, set()) for sid in dur), default=0.0)


def check_arithmetic(d):
    sched = d.get("schedule") or {}
    steps = [s for s in (d.get("steps") or []) if isinstance(s, dict)]
    if steps:
        total = sum(float(s.get("duration_hours") or 0) for s in steps)
        if is_num(sched.get("total_hours")) and abs(sched["total_hours"] - total) > 1e-6:
            err("schedule.total_hours", f"declared {sched['total_hours']} != sum of step durations {total}")
        if any(s.get("depends_on") for s in steps):
            cp = critical_path(steps)
            if is_num(sched.get("critical_path_hours")) and abs(sched["critical_path_hours"] - cp) > 1e-6:
                err("schedule.critical_path_hours", f"declared {sched['critical_path_hours']} != computed critical path {cp}")
            elif not is_num(sched.get("critical_path_hours")):
                warn("schedule", f"steps declare dependencies but no critical_path_hours (computed {cp})")
    samples = d.get("samples") or {}
    g, r, rep = samples.get("groups"), samples.get("replicates_per_group"), samples.get("repeats")
    if all(is_num(x) for x in (g, r, rep)):
        expect = g * r * rep
        if is_num(samples.get("total")) and abs(samples["total"] - expect) > EPS:
            err("samples.total", f"declared {samples['total']} != groups*replicates*repeats = {expect}")
        elif not is_num(samples.get("total")):
            warn("samples", f"no total declared (computed {expect})")
    if not str(samples.get("replication_basis") or "").strip():
        warn("samples", "no replication_basis; state the replicate structure and what supports n (or flag n as a decision point)")
    budget = d.get("budget") or {}
    lines = budget.get("lines")
    if isinstance(lines, list) and lines:
        ssum = 0.0
        ok = True
        for i, ln in enumerate(lines):
            p = f"budget.lines[{i}]"
            if not isinstance(ln, dict):
                err(p, "not an object")
                ok = False
                continue
            up, q = ln.get("unit_price"), ln.get("quantity")
            if not is_num(up) or not is_num(q):
                err(p, f"line '{ln.get('item')}' needs numeric unit_price and quantity")
                ok = False
                continue
            ssum += up * q
            if is_num(ln.get("line_total")) and abs(ln["line_total"] - up * q) > 1e-6:
                err(p, f"line '{ln.get('item')}' line_total {ln['line_total']} != {up}*{q} = {up*q}")
        if ok and is_num(budget.get("total")) and abs(budget["total"] - ssum) > 1e-6:
            err("budget.total", f"declared {budget['total']} != sum of lines {ssum}")
        cap = budget.get("cap")
        if ok and is_num(cap) and ssum > cap + EPS:
            err("budget", f"computed total {ssum} exceeds declared cap {cap} (infeasible as priced)")
    elif budget.get("status") != "to-be-determined":
        warn("budget", "no priced lines and budget.status is not 'to-be-determined'; price from the case contract or flag it")


def check_readout_risks(d):
    rc = d.get("readout_criteria")
    if not isinstance(rc, dict) or not rc:
        err("readout_criteria", "missing; readout criteria must be decided before running")
    else:
        if not str(rc.get("primary_endpoint") or "").strip():
            err("readout_criteria", "no primary_endpoint")
        if not str(rc.get("success_threshold") or "").strip():
            err("readout_criteria", "no success_threshold")
        if not str(rc.get("analysis_method") or "").strip():
            warn("readout_criteria", "no analysis_method named")
        if not str(rc.get("decision_on_outcome") or "").strip():
            warn("readout_criteria", "no decision_on_outcome (proceed/revise/stop per result)")
    risks = d.get("risks")
    if not isinstance(risks, list) or not risks:
        err("risks", "missing or empty; a risk register is required")
    else:
        for i, r in enumerate(risks):
            p = f"risks[{i}]"
            if not isinstance(r, dict):
                err(p, "not an object")
                continue
            for field in ("failure_mode", "indicator", "mitigation", "stop_point"):
                if not str(r.get(field) or "").strip():
                    err(p, f"risk '{r.get('failure_mode') or i}' missing {field}")
    ah = d.get("anomaly_handling")
    if not (isinstance(ah, list) and ah) and not str(ah or "").strip():
        err("anomaly_handling", "missing; predefine outlier/missing-data/failed-control handling")


def check_variants(d):
    variants = d.get("variants")
    if variants is None:
        return
    if not isinstance(variants, list) or not variants:
        err("variants", "present but empty")
        return
    for i, v in enumerate(variants):
        p = f"variants[{i}]"
        if not isinstance(v, dict):
            err(p, "not an object")
            continue
        name = v.get("name") or f"#{i}"
        scores = v.get("criteria") or {}
        for crit in VARIANT_CRITERIA:
            if crit not in scores:
                err(p, f"variant '{name}' missing criterion '{crit}' (variants are compared on explicit criteria)")
        violations = v.get("constraint_violations") or []
        if v.get("feasible") is True and violations:
            err(p, f"variant '{name}' marked feasible but declares constraint_violations {violations}")
        if v.get("feasible") is False and not violations:
            warn(p, f"variant '{name}' marked infeasible without naming the violated constraint")
    rec = d.get("recommendation") or {}
    if not str(rec.get("chosen") or "").strip():
        warn("recommendation", "variants present but no recommendation.chosen")
    elif rec.get("chosen") not in {v.get("name") for v in variants if isinstance(v, dict)}:
        warn("recommendation", f"chosen '{rec.get('chosen')}' is not one of the variants; if it is a revision, record the change record")
    if not str(rec.get("sensitivity") or "").strip():
        warn("recommendation", "no sensitivity note (which wrong assumption most changes the choice)")


def check_decisions_confirmations(d, tbd_params):
    dps = d.get("decision_points") or []
    dp_names = set()
    for i, dp in enumerate(dps):
        if isinstance(dp, dict):
            dp_names.add(str(dp.get("parameter") or dp.get("topic") or ""))
            if not str(dp.get("options") or "").strip() and not dp.get("options"):
                warn(f"decision_points[{i}]", "decision point without options/deciding evidence")
    for name in sorted(tbd_params):
        if name not in dp_names:
            err("decision_points", f"parameter '{name}' is to-be-determined but has no decision point")
    conf = d.get("confirmations")
    if not isinstance(conf, dict) or not conf:
        err("confirmations", "missing; safety/ethics/availability/expert confirmations must be listed (or marked not-applicable with a reason)")
    else:
        for key in ("safety", "ethics", "equipment_availability", "expert"):
            val = conf.get(key)
            if val is None:
                warn("confirmations", f"'{key}' not addressed")
            elif isinstance(val, str) and val.strip().lower().startswith("not-applicable") and len(val.strip()) < 25:
                warn("confirmations", f"'{key}' marked not-applicable without a reason")


def main(argv):
    strict = "--strict" in argv
    args = [a for a in argv[1:] if not a.startswith("--")]
    if len(args) != 1:
        print("usage: validate_design.py <design.json> [--strict]", file=sys.stderr)
        return 2
    try:
        with open(args[0], encoding="utf-8") as fh:
            d = json.load(fh)
    except (OSError, json.JSONDecodeError) as exc:
        print(f"ERROR input: cannot read design JSON: {exc}")
        return 2
    if not isinstance(d, dict):
        print("ERROR input: top level must be a JSON object")
        return 2

    if not str(d.get("question") or "").strip():
        err("question", "missing testable question")
    if not str(d.get("hypothesis") or "").strip():
        err("hypothesis", "missing falsifiable hypothesis")
    check_variables(d)
    tbd = check_parameters(d)
    check_comparisons(d)
    check_steps_and_resources(d)
    check_arithmetic(d)
    check_readout_risks(d)
    check_variants(d)
    check_decisions_confirmations(d, tbd)

    for line in errors + warnings:
        print(line)
    print(f"SUMMARY errors={len(errors)} warnings={len(warnings)}")
    if errors or (strict and warnings):
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
