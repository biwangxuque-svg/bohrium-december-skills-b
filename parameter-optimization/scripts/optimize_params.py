#!/usr/bin/env python3
"""Parameter-optimization advisor core v2 (stdlib only).

Given prior experiment runs (CSV), a parameter-domain contract (JSON) and
optionally the platform case.json, produce a complete, machine-checkable
advice bundle in an output directory:

  result.json          case_id + every output_contract field + status +
                       the three required blocks (experiment plan /
                       evidence & risks / confirmation items) + self_check
  evidence_table.json  parameter-response evidence table: one entry per
  evidence_table.csv   input row, with source anchor and disposition
  recommendations.json next-batch recommendations, each with evidence
                       anchors, expected-gain basis, risk and a concrete
                       validation design
  validation_plan.md   validation experiment plan with explicit design
                       matrices (confirmation / single-variable / factorial)
  advice.json          full analysis (superset of v1)
  advice.md            human-readable advice document

Design rules (v2, after a v1 zero-score replay):
  * Never exit without artifacts: any analysis failure still writes a
    field-complete partial result naming the failure and the fix.
  * Every input row appears in the evidence table with a disposition;
    nothing is silently dropped.
  * Every recommendation carries evidence anchors (run ids) or an
    explicit exploration/conflict rationale, an expected-gain basis,
    risks, and a validation design. No basis, no recommendation.
  * Recommended values are re-checked against the declared parameter
    space and hard constraints before delivery (self_check).

Usage:
  python3 optimize_params.py --runs runs.csv --domains domains.json \
      [--candidates candidates.json] [--case /input/case.json] \
      [--batch 6] [--seed 7] --out-dir /app/output
  python3 optimize_params.py --verify --out-dir /app/output

Legacy flags --out-json/--out-md are still honored (advice files are
also written to those paths).

Exit codes: 0 = artifacts written (status inside result.json says
complete/partial/failed); 1 = --verify found failures; 2 = output
directory unwritable.
"""

import argparse
import csv
import json
import math
import os
import random
import re
import sys


# ---------------------------------------------------------------- utilities

def load_json(path):
    with open(path, encoding="utf-8-sig") as f:
        return json.load(f)


def fnum(v):
    try:
        if isinstance(v, str):
            v = v.strip().replace(",", "")
        return float(v)
    except (TypeError, ValueError):
        return None


def pearson(xs, ys):
    n = len(xs)
    if n < 3:
        return None
    mx, my = sum(xs) / n, sum(ys) / n
    sxy = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    sxx = sum((x - mx) ** 2 for x in xs)
    syy = sum((y - my) ** 2 for y in ys)
    if sxx <= 0 or syy <= 0:
        return None
    return sxy / math.sqrt(sxx * syy)


def solve_linear(A, b):
    n = len(b)
    M = [row[:] + [b[i]] for i, row in enumerate(A)]
    for col in range(n):
        piv = max(range(col, n), key=lambda r: abs(M[r][col]))
        if abs(M[piv][col]) < 1e-12:
            return None
        M[col], M[piv] = M[piv], M[col]
        for r in range(col + 1, n):
            factor = M[r][col] / M[col][col]
            for c in range(col, n + 1):
                M[r][c] -= factor * M[col][c]
    x = [0.0] * n
    for i in range(n - 1, -1, -1):
        s = M[i][n] - sum(M[i][j] * x[j] for j in range(i + 1, n))
        x[i] = s / M[i][i]
    return x


def norm_header(h):
    """Normalize a CSV header for tolerant matching."""
    h = str(h).strip().lower()
    h = re.sub(r"\(.*?\)|（.*?）|\[.*?\]", "", h)          # drop unit annotations
    h = re.sub(r"[\s\-]+", "_", h)
    h = re.sub(r"[^0-9a-z_一-鿿]", "", h)
    return h.strip("_")


# ------------------------------------------------------------ domain handling

class Domain:
    def __init__(self, spec):
        self.spec = spec
        self.params = spec.get("parameters") or []
        if not self.params:
            raise ValueError("domains JSON has no 'parameters' list")
        self.names = [p["name"] for p in self.params]
        self.response = spec.get("response", {})
        self.resp_name = self.response.get("name", "response")
        self.maximize = self.response.get("direction", "maximize") != "minimize"
        self.constraints = spec.get("constraints", [])
        self.cost = spec.get("cost_model", {})
        self.budget = spec.get("budget")
        self.stopping = spec.get("stopping", {})

    def span(self, p):
        return float(p["max"]) - float(p["min"])

    def normalize(self, point):
        out = []
        for p in self.params:
            v = point.get(p["name"])
            if p.get("type") == "categorical":
                levels = p["levels"]
                out.append(levels.index(v) / max(1, len(levels) - 1) if v in levels else 0.5)
            else:
                fv = fnum(v)
                out.append((fv - float(p["min"])) / self.span(p) if fv is not None else 0.5)
        return out

    def violations(self, point):
        bad = []
        for p in self.params:
            name = p["name"]
            if name not in point or point[name] is None or point[name] == "":
                bad.append(f"{name}: missing value")
                continue
            v = point[name]
            if p.get("type") == "categorical":
                if v not in p["levels"]:
                    bad.append(f"{name}={v!r} not in levels {p['levels']}")
            else:
                fv = fnum(v)
                if fv is None:
                    bad.append(f"{name}={v!r} not numeric")
                    continue
                if fv < float(p["min"]) - 1e-9 or fv > float(p["max"]) + 1e-9:
                    bad.append(f"{name}={fv} outside [{p['min']}, {p['max']}] {p.get('unit','')}")
        for c in self.constraints:
            total, ok = 0.0, True
            for name, k in c.get("coeffs", {}).items():
                fv = fnum(point.get(name))
                if fv is None:
                    ok = False
                    break
                total += float(k) * fv
            if not ok:
                continue
            rhs = float(c["rhs"])
            op = c.get("op", "<=")
            if op == "<=" and total > rhs + 1e-9:
                bad.append(f"constraint '{c.get('label','')}' violated: {total:.4g} > {rhs}")
            if op == ">=" and total < rhs - 1e-9:
                bad.append(f"constraint '{c.get('label','')}' violated: {total:.4g} < {rhs}")
        return bad

    def constraint_slack(self, point):
        """Per-constraint slack (rhs-total for <=, total-rhs for >=); >0 feasible."""
        out = {}
        for c in self.constraints:
            total, ok = 0.0, True
            for name, k in c.get("coeffs", {}).items():
                fv = fnum(point.get(name))
                if fv is None:
                    ok = False
                    break
                total += float(k) * fv
            if not ok:
                continue
            rhs = float(c["rhs"])
            slack = (rhs - total) if c.get("op", "<=") == "<=" else (total - rhs)
            out[c.get("label", "constraint")] = round(slack, 4)
        return out

    def run_cost(self, point):
        cost = float(self.cost.get("fixed_per_run", 0.0))
        for name, k in self.cost.get("per_unit", {}).items():
            fv = fnum(point.get(name))
            if fv is not None:
                cost += float(k) * fv
        return cost

    def snap(self, point):
        out = {}
        for p in self.params:
            name = p["name"]
            if p.get("type") == "categorical":
                out[name] = point.get(name) if point.get(name) in p["levels"] else p["levels"][0]
                continue
            fv = fnum(point.get(name))
            if fv is None:
                fv = float(p["min"])
            v = min(max(fv, float(p["min"])), float(p["max"]))
            step = p.get("step")
            if step:
                step = float(step)
                v = float(p["min"]) + round((v - float(p["min"])) / step) * step
                v = min(max(v, float(p["min"])), float(p["max"]))
            out[name] = round(v, 6)
        return out

    def random_point(self, rng):
        point = {}
        for p in self.params:
            if p.get("type") == "categorical":
                point[p["name"]] = rng.choice(p["levels"])
            else:
                point[p["name"]] = rng.uniform(float(p["min"]), float(p["max"]))
        return self.snap(point)

    def inventory(self):
        inv = []
        for p in self.params:
            entry = {
                "name": p["name"], "unit": p.get("unit", ""),
                "type": p.get("type", "continuous"),
                "basis": p.get("basis", "provided"),
            }
            if p.get("type") == "categorical":
                entry["levels"] = p["levels"]
            else:
                entry["allowed_interval"] = [p.get("min"), p.get("max")]
                entry["step"] = p.get("step")
            inv.append(entry)
        return inv


# -------------------------------------------------------------- surrogate fit

def quad_features(x):
    feats = [1.0] + list(x)
    for i in range(len(x)):
        feats.append(x[i] * x[i])
    for i in range(len(x)):
        for j in range(i + 1, len(x)):
            feats.append(x[i] * x[j])
    return feats


def fit_surrogate(norm_points, ys, ridge=1e-6):
    if not norm_points:
        return None, None
    F = [quad_features(x) for x in norm_points]
    m = len(F[0])
    if len(F) < m + 2:
        return None, None

    def fit(Fsub, ysub):
        A = [[0.0] * m for _ in range(m)]
        b = [0.0] * m
        for row, y in zip(Fsub, ysub):
            for i in range(m):
                b[i] += row[i] * y
                for j in range(m):
                    A[i][j] += row[i] * row[j]
        for i in range(m):
            A[i][i] += ridge
        return solve_linear(A, b)

    coef = fit(F, ys)
    if coef is None:
        return None, None
    errs = []
    for k in range(len(F)):
        c = fit(F[:k] + F[k + 1:], ys[:k] + ys[k + 1:])
        if c is None:
            continue
        pred = sum(ci * fi for ci, fi in zip(c, F[k]))
        errs.append((pred - ys[k]) ** 2)
    loo = math.sqrt(sum(errs) / len(errs)) if errs else None
    return coef, loo


def predict(coef, x):
    return sum(c * f for c, f in zip(coef, quad_features(x)))


def surrogate_optimum(dom, coef, rng, tries=4000, observed_norm=None):
    """Search the surrogate optimum. When observed_norm is given, also find
    the best point inside the observed box: exploitation must stay where
    the surrogate has evidence; an out-of-box optimum becomes exploration."""
    best, best_val = None, None
    best_in, best_in_val = None, None
    box = None
    if observed_norm:
        box = [(min(o[i] for o in observed_norm), max(o[i] for o in observed_norm))
               for i in range(len(dom.params))]

    def in_box(x):
        return box is None or all(box[i][0] - 1e-9 <= x[i] <= box[i][1] + 1e-9 for i in range(len(x)))

    for _ in range(tries):
        pt = dom.random_point(rng)
        if dom.violations(pt):
            continue
        x = dom.normalize(pt)
        val = predict(coef, x)
        if best_val is None or (val > best_val if dom.maximize else val < best_val):
            best, best_val = pt, val
        if in_box(x) and (best_in_val is None or (val > best_in_val if dom.maximize else val < best_in_val)):
            best_in, best_in_val = pt, val

    def refine(cur, cur_val, keep_in_box):
        if cur is None:
            return None, None
        for p in dom.params:
            if p.get("type") == "categorical":
                continue
            span = dom.span(p)
            for frac in (0.1, 0.05, 0.02, 0.01):
                improved = True
                while improved:
                    improved = False
                    for sgn in (1, -1):
                        trial = dict(cur)
                        trial[p["name"]] = cur[p["name"]] + sgn * frac * span
                        trial = dom.snap(trial)
                        if dom.violations(trial):
                            continue
                        if keep_in_box and not in_box(dom.normalize(trial)):
                            continue
                        val = predict(coef, dom.normalize(trial))
                        if (val > cur_val + 1e-12) if dom.maximize else (val < cur_val - 1e-12):
                            cur, cur_val, improved = trial, val, True
        return cur, cur_val

    best, best_val = refine(best, best_val, False)
    best_in, best_in_val = refine(best_in, best_in_val, True)
    return best, best_val, best_in, best_in_val


def sensitivity_ranking(dom, coef, reference_point):
    """Per-parameter response range when sweeping that parameter across its
    domain with the others held at the reference point (surrogate-based)."""
    if coef is None or reference_point is None:
        return []
    out = []
    for p in dom.params:
        if p.get("type") == "categorical":
            vals = []
            for lv in p["levels"]:
                pt = dict(reference_point); pt[p["name"]] = lv
                if not dom.violations(pt):
                    vals.append(predict(coef, dom.normalize(pt)))
            rng_ = (max(vals) - min(vals)) if len(vals) >= 2 else 0.0
        else:
            vals = []
            for i in range(11):
                pt = dict(reference_point)
                pt[p["name"]] = float(p["min"]) + dom.span(p) * i / 10
                pt = dom.snap(pt)
                if not dom.violations(pt):
                    vals.append(predict(coef, dom.normalize(pt)))
            rng_ = (max(vals) - min(vals)) if vals else 0.0
        out.append({"parameter": p["name"], "surrogate_response_range": round(rng_, 4)})
    return sorted(out, key=lambda d: -d["surrogate_response_range"])


# ------------------------------------------------------------- runs ingestion

RESP_ALIASES = {"response", "result", "outcome", "y", "响应", "结果", "产率", "yield"}


def load_runs_tolerant(path, dom):
    """Read the runs CSV tolerantly. Returns (evidence_entries, header_map).

    Every data row becomes an evidence entry; nothing is dropped silently.
    """
    with open(path, encoding="utf-8-sig", newline="") as f:
        sample = f.read(4096)
        f.seek(0)
        try:
            dialect = csv.Sniffer().sniff(sample, delimiters=",;\t")
        except csv.Error:
            dialect = csv.excel
        reader = csv.DictReader(f, dialect=dialect)
        fieldnames = reader.fieldnames or []
        rows = list(reader)

    # map CSV headers -> canonical names
    header_map = {}
    targets = {norm_header(p["name"]): p["name"] for p in dom.params}
    resp_norm = norm_header(dom.resp_name)
    for h in fieldnames:
        nh = norm_header(h)
        if nh in targets:
            header_map[h] = targets[nh]
        elif nh == resp_norm or nh in RESP_ALIASES or resp_norm in nh or nh in resp_norm:
            header_map[h] = dom.resp_name
        elif nh == "cost" or nh == "成本":
            header_map[h] = "cost"
    # substring fallback for params not yet mapped
    mapped = set(header_map.values())
    for h in fieldnames:
        if h in header_map:
            continue
        nh = norm_header(h)
        for p in dom.params:
            if p["name"] in mapped:
                continue
            pn = norm_header(p["name"])
            if pn and (pn in nh or nh in pn):
                header_map[h] = p["name"]
                mapped.add(p["name"])
                break

    base = os.path.basename(path)
    entries = []
    for idx, row in enumerate(rows):
        run_id = f"R{idx + 1:02d}"
        point, conditions, problems = {}, {}, []
        for h, raw in row.items():
            canon = header_map.get(h)
            if canon is None:
                if raw not in (None, ""):
                    conditions[h] = raw
                continue
            if canon == dom.resp_name or canon == "cost":
                continue
            p = next(pp for pp in dom.params if pp["name"] == canon)
            if raw is None or str(raw).strip() == "":
                problems.append(f"{canon}: missing setting")
                continue
            if p.get("type") == "categorical":
                point[canon] = str(raw).strip()
            else:
                fv = fnum(raw)
                if fv is None:
                    problems.append(f"{canon}={raw!r} not numeric")
                else:
                    point[canon] = fv
        resp_raw = None
        for h, canon in header_map.items():
            if canon == dom.resp_name:
                resp_raw = row.get(h)
        resp = fnum(resp_raw)
        cost_raw = None
        for h, canon in header_map.items():
            if canon == "cost":
                cost_raw = fnum(row.get(h))
        viol = dom.violations(point) if point else ["no parameter settings parsed"]
        if problems:
            disposition, reason = "excluded_unparseable", "; ".join(problems)
        elif resp is None:
            disposition, reason = "excluded_missing_response", "response missing or non-numeric"
        elif viol:
            disposition, reason = "excluded_infeasible", "; ".join(viol)
        else:
            disposition, reason = "used", ""
        entries.append({
            "run_id": run_id,
            "source_anchor": f"{base}:row{idx + 2}",
            "settings": point,
            "response": resp,
            "response_name": dom.resp_name,
            "cost": cost_raw if cost_raw is not None else (round(dom.run_cost(point), 4) if point else None),
            "conditions": conditions,
            "feasible": not viol and not problems,
            "violations": viol,
            "disposition": disposition,
            "disposition_reason": reason,
        })
    return entries, {h: c for h, c in header_map.items()}


# ------------------------------------------------------------------- analysis

def dist(a, b):
    return math.sqrt(sum((x - y) ** 2 for x, y in zip(a, b)))


def extrapolation_flag(dom, point, observed_norm):
    if not observed_norm:
        return "no prior data"
    x = dom.normalize(point)
    flags = []
    for i, p in enumerate(dom.params):
        lo = min(o[i] for o in observed_norm)
        hi = max(o[i] for o in observed_norm)
        if x[i] < lo - 1e-9 or x[i] > hi + 1e-9:
            flags.append(f"{p['name']} outside observed range")
    nearest = min(dist(x, o) for o in observed_norm)
    if nearest > 0.45:
        flags.append(f"nearest prior run distance {nearest:.2f} (normalized) — sparse region")
    return "; ".join(flags) if flags else "within observed region"


def nearest_runs(dom, point, used_entries, k=3):
    x = dom.normalize(point)
    scored = sorted(used_entries, key=lambda e: dist(x, dom.normalize(e["settings"])))
    return [{"run_id": e["run_id"], "source_anchor": e["source_anchor"],
             "normalized_distance": round(dist(x, dom.normalize(e["settings"])), 3),
             "response": e["response"]} for e in scored[:k]]


def trend_analysis(dom, used_entries, noise_sd):
    """Per-parameter binned trend with run anchors. A monotone verdict
    requires >=2 runs per bin and bin-mean spread above the noise level."""
    trends = []
    ys = [e["response"] for e in used_entries]
    for p in dom.params:
        name = p["name"]
        entry = {"parameter": name, "unit": p.get("unit", "")}
        if p.get("type") == "categorical":
            bins = []
            for lv in p["levels"]:
                rs = [e for e in used_entries if e["settings"].get(name) == lv]
                if rs:
                    bins.append({"level": lv, "n": len(rs),
                                 "mean_response": round(sum(e["response"] for e in rs) / len(rs), 4),
                                 "run_ids": [e["run_id"] for e in rs]})
            entry["bins"] = bins
            entry["verdict"] = "level comparison (see bins)" if bins else "no data"
            trends.append(entry)
            continue
        xs = [float(e["settings"][name]) for e in used_entries]
        entry["observed_range"] = [min(xs), max(xs)] if xs else None
        entry["domain_coverage"] = round((max(xs) - min(xs)) / dom.span(p), 3) if xs and dom.span(p) else None
        r = pearson(xs, ys)
        entry["pearson_r_with_response"] = round(r, 3) if r is not None else None
        uniq = sorted(set(xs))
        if len(uniq) <= 6:
            groups = [(v, v) for v in uniq]
        else:
            lo, hi = min(xs), max(xs)
            groups = [(lo + (hi - lo) * i / 3, lo + (hi - lo) * (i + 1) / 3) for i in range(3)]
        bins = []
        for gi, (glo, ghi) in enumerate(groups):
            rs = [e for e in used_entries
                  if glo - 1e-9 <= float(e["settings"][name]) <= ghi + 1e-9
                  and (gi == 0 or float(e["settings"][name]) > glo + 1e-9 or len(uniq) <= 6)]
            if len(uniq) <= 6:
                rs = [e for e in used_entries if float(e["settings"][name]) == glo]
            if rs:
                bins.append({"bin": [round(glo, 4), round(ghi, 4)], "n": len(rs),
                             "mean_response": round(sum(e["response"] for e in rs) / len(rs), 4),
                             "run_ids": [e["run_id"] for e in rs]})
        entry["bins"] = bins
        means = [b["mean_response"] for b in bins]
        if len(bins) >= 3 and all(b["n"] >= 2 for b in bins):
            spread = max(means) - min(means)
            noise_bar = noise_sd if noise_sd is not None else 0.0
            if spread <= noise_bar:
                entry["verdict"] = "no trend above noise level"
            elif all(means[i] <= means[i + 1] for i in range(len(means) - 1)):
                entry["verdict"] = "increasing (bin means monotone, each bin n>=2)"
            elif all(means[i] >= means[i + 1] for i in range(len(means) - 1)):
                entry["verdict"] = "decreasing (bin means monotone, each bin n>=2)"
            else:
                entry["verdict"] = "non-monotone (interior peak/valley possible)"
        else:
            entry["verdict"] = "insufficient (bins too thin for a trend claim)"
        trends.append(entry)
    return trends


def noise_estimate(dom, used_entries):
    """Repeatability from identical / near-identical settings."""
    groups = {}
    for e in used_entries:
        key = tuple(round(v, 3) for v in dom.normalize(e["settings"]))
        groups.setdefault(key, []).append(e)
    rep = []
    ss, dof = 0.0, 0
    for key, es in groups.items():
        if len(es) >= 2:
            vals = [e["response"] for e in es]
            m = sum(vals) / len(vals)
            ss += sum((v - m) ** 2 for v in vals)
            dof += len(vals) - 1
            rep.append({"run_ids": [e["run_id"] for e in es],
                        "responses": vals,
                        "spread": round(max(vals) - min(vals), 4)})
    sd = round(math.sqrt(ss / dof), 4) if dof > 0 else None
    return {"replicate_groups": rep, "pooled_sd": sd,
            "basis": "identical settings" if rep else "no replicate settings in prior runs"}


def feasible_region(dom, rng, samples=20000):
    feasible, per_constraint_viol = [], {c.get("label", "constraint"): 0 for c in dom.constraints}
    least = None  # (total_violation, point, slack)
    for _ in range(samples):
        pt = dom.random_point(rng)
        viol = dom.violations(pt)
        if not viol:
            feasible.append(pt)
        slack = dom.constraint_slack(pt)
        total_viol = sum(-s for s in slack.values() if s < 0)
        if least is None or total_viol < least[0]:
            least = (total_viol, pt, slack)
        for label, s in slack.items():
            if s < 0:
                per_constraint_viol[label] = per_constraint_viol.get(label, 0) + 1
    region = {"samples": samples, "feasible_fraction": round(len(feasible) / samples, 4),
              "per_constraint_violation_rate": {k: round(v / samples, 4) for k, v in per_constraint_viol.items()}}
    if feasible:
        region["per_parameter_feasible_range"] = {}
        for p in dom.params:
            if p.get("type") == "categorical":
                region["per_parameter_feasible_range"][p["name"]] = sorted({pt[p["name"]] for pt in feasible})
            else:
                vals = [float(pt[p["name"]]) for pt in feasible]
                region["per_parameter_feasible_range"][p["name"]] = [min(vals), max(vals)]
    else:
        joint = {k: round(-s, 4) for k, s in least[2].items() if s < 0}
        region["conflict"] = {
            "statement": "no sampled point satisfies all hard constraints",
            "least_violating_point": least[1],
            "joint_relaxation_needed_at_least_violating_point": joint,
            "note": "joint amounts are the violations at the single least-violating sampled point; "
                    "relaxing any one constraint by its joint amount (others held) is necessary but "
                    "may not be sufficient. Relaxing a safety constraint is a researcher decision, "
                    "never automatic.",
        }
    return region


def propose_batch(dom, coef, opt_point, norm_points, batch_n, rng, loo=None, best_response=None,
                  extra_explore=None):
    proposals = []
    chosen_norm = list(norm_points)
    n_exploit = batch_n // 2 if opt_point else 0

    def add(point, kind, rationale):
        point = dom.snap(point)
        if dom.violations(point):
            return False
        x = dom.normalize(point)
        entry = {
            "settings": point, "kind": kind,
            "cost": round(dom.run_cost(point), 4),
            "extrapolation": extrapolation_flag(dom, point, norm_points),
            "expected_information_gain": rationale,
            "predicted_response": None, "prediction_band": None,
        }
        if coef is not None:
            pred = predict(coef, x)
            if "outside observed range" in entry["extrapolation"]:
                entry["prediction_note"] = ("surrogate prediction withheld: point lies "
                                            "outside the observed parameter range")
            else:
                entry["predicted_response"] = round(pred, 4)
                if loo is not None:
                    entry["prediction_band"] = [round(pred - loo, 4), round(pred + loo, 4)]
                if best_response is not None:
                    entry["predicted_gain_vs_best_observed"] = round(
                        (pred - best_response) if dom.maximize else (best_response - pred), 4)
        proposals.append(entry)
        chosen_norm.append(x)
        return True

    if opt_point:
        add(opt_point, "exploit",
            "Surrogate optimum: directly tests the predicted best settings; "
            "if the measured response falls outside the prediction band, the "
            "surrogate is wrong here and the search re-centers on observed data.")
        tries = 0
        while len(proposals) < n_exploit and tries < 200:
            tries += 1
            pt = {}
            for p in dom.params:
                if p.get("type") == "categorical":
                    pt[p["name"]] = opt_point[p["name"]]
                else:
                    pt[p["name"]] = float(opt_point[p["name"]]) + rng.uniform(-0.08, 0.08) * dom.span(p)
            add(pt, "exploit",
                "Near-optimum probe: brackets the predicted optimum so the next "
                "fit can tell a peak from a slope; a better response here shifts "
                "the recommendation toward this side.")
    if extra_explore is not None and len(proposals) < batch_n:
        add(extra_explore, "explore",
            "Unconstrained surrogate optimum outside the observed box: proposed as "
            "exploration only, prediction withheld; a strong response here would "
            "justify extending the modeled region, a weak one refutes the extrapolation.")
    pool = []
    for _ in range(3000):
        pt = dom.random_point(rng)
        if not dom.violations(pt):
            pool.append(pt)
    while len(proposals) < batch_n and pool:
        best_pt, best_d = None, -1.0
        for pt in pool:
            x = dom.normalize(pt)
            d = min((dist(x, c) for c in chosen_norm), default=1.0)
            if d > best_d:
                best_pt, best_d = pt, d
        if best_pt is None:
            break
        pool.remove(best_pt)
        add(best_pt, "explore",
            f"Maximin space-filling point (min normalized distance {best_d:.2f} to "
            "existing/selected runs): covers an untested region so interactions "
            "and missed peaks cannot hide there; a strong response here would "
            "overturn the current recommendation.")
    return proposals


def validation_design_for(dom, rec_settings, sensitivity, noise_sd, kind):
    """Concrete validation runs for one recommendation."""
    runs = []
    top = [s["parameter"] for s in sensitivity[:2]] if sensitivity else [p["name"] for p in dom.params[:2]]
    if kind == "exploit":
        reps = 2 if (noise_sd is None or noise_sd > 0) else 1
        for i in range(reps):
            runs.append({"settings": rec_settings, "purpose": f"confirmation replicate {i + 1} at recommended settings"})
        for name in top:
            p = next(pp for pp in dom.params if pp["name"] == name)
            if p.get("type") == "categorical":
                for lv in p["levels"]:
                    if lv != rec_settings.get(name):
                        pt = dict(rec_settings); pt[name] = lv
                        pt = dom.snap(pt)
                        if not dom.violations(pt):
                            runs.append({"settings": pt, "purpose": f"single-variable: {name} -> {lv} (all else at recommendation)"})
                continue
            delta = float(p["step"]) if p.get("step") else 0.1 * dom.span(p)
            for sgn, lab in ((1, "+"), (-1, "-")):
                pt = dict(rec_settings); pt[name] = float(rec_settings[name]) + sgn * delta
                pt = dom.snap(pt)
                if not dom.violations(pt) and pt != rec_settings:
                    runs.append({"settings": pt, "purpose": f"single-variable: {name} {lab}1 step (all else at recommendation)"})
        return {"type": "confirmation_plus_single_variable", "runs": runs,
                "decision_rule": "adopt the recommendation only if confirmation replicates land inside the "
                                 "prediction band (or beat the best observed run); if a single-variable "
                                 "neighbor beats the center by more than the noise SD, re-center the search there"}
    # exploration: 2-level fractional factorial around the point's region
    numeric = [p for p in dom.params if p.get("type") != "categorical"]
    runs.append({"settings": rec_settings, "purpose": "exploration point itself (coverage)"})
    for p in numeric[:4]:
        pt = dict(rec_settings)
        pt[p["name"]] = float(p["min"]) + 0.25 * dom.span(p)
        pt = dom.snap(pt)
        if not dom.violations(pt):
            runs.append({"settings": pt, "purpose": f"factorial low level: {p['name']} at 25% of domain"})
        pt = dict(rec_settings)
        pt[p["name"]] = float(p["min"]) + 0.75 * dom.span(p)
        pt = dom.snap(pt)
        if not dom.violations(pt):
            runs.append({"settings": pt, "purpose": f"factorial high level: {p['name']} at 75% of domain"})
    return {"type": "space_filling_plus_factorial_levels", "runs": runs,
            "decision_rule": "any exploration run beating the best observed response by more than the "
                             "noise SD re-centers the search; otherwise the region is recorded as "
                             "covered-and-weak and the surrogate refit includes these points"}


def build_recommendations(dom, batch, used_entries, trends, noise, sensitivity,
                          best_response, coef, loo, mode, surrogate_quality="usable"):
    recs = []
    trend_by_param = {t["parameter"]: t for t in trends}
    for i, b in enumerate(batch, 1):
        point = b["settings"]
        anchors = nearest_runs(dom, point, used_entries, k=3)
        # trend support: parameters whose trend verdict is monotone and whose
        # recommended value sits in the favorable bin
        trend_support = []
        for t in trends:
            if t["verdict"].startswith(("increasing", "decreasing")):
                favorable = t["bins"][-1] if (t["verdict"].startswith("increasing") == dom.maximize) else t["bins"][0]
                v = fnum(point.get(t["parameter"]))
                if v is not None and favorable["bin"][0] - 1e-9 <= v <= favorable["bin"][1] + 1e-9:
                    trend_support.append({"parameter": t["parameter"], "verdict": t["verdict"],
                                          "run_ids": favorable["run_ids"]})
        basis = "surrogate" if (b["kind"] == "exploit" and b.get("predicted_response") is not None
                                and surrogate_quality == "usable") else \
                ("observed" if (trend_support or b["kind"] == "exploit") else "exploration")
        gain = b.get("predicted_gain_vs_best_observed")
        noise_sd = noise.get("pooled_sd")
        if gain is not None and loo is not None and abs(gain) <= loo:
            gain_vs_noise = "within_band_uncertainty"
        elif gain is not None and noise_sd is not None:
            gain_vs_noise = "above_noise" if abs(gain) > noise_sd else "within_noise"
        elif gain is not None:
            gain_vs_noise = "unknown_noise"
        else:
            gain_vs_noise = "no_gain_claim"
        risks = []
        if "outside observed range" in b["extrapolation"]:
            risks.append("extrapolation: outside observed parameter range; no surrogate prediction claimed")
        slack = dom.constraint_slack(point)
        tight = [k for k, s in slack.items() if s >= 0 and s < 0.02 * max(1.0, abs(s) + 1)]
        for label, s in slack.items():
            if 0 <= s < 1.0:
                risks.append(f"near constraint boundary: '{label}' slack {s}")
        for p in dom.params:
            if p.get("type") != "categorical":
                v = fnum(point.get(p["name"]))
                if v is not None and (abs(v - float(p["min"])) < 1e-9 or abs(v - float(p["max"])) < 1e-9):
                    risks.append(f"boundary value: {p['name']} at domain edge; true optimum may lie outside (domain extension needs confirmation)")
        if gain_vs_noise == "within_noise":
            risks.append("predicted gain is within replicate noise; replicate the champion first")
        if gain_vs_noise == "within_band_uncertainty":
            risks.append("predicted gain is smaller than the surrogate LOO error; treat as unproven until confirmation replicates run")
        pred = b.get("predicted_response")
        if pred is not None and used_entries:
            obs_vals = [e["response"] for e in used_entries]
            obs_best = max(obs_vals) if dom.maximize else min(obs_vals)
            margin = 2 * loo if loo is not None else 0.0
            if (pred > obs_best + margin) if dom.maximize else (pred < obs_best - margin):
                risks.append("surrogate_overfit_suspect: prediction exceeds the best observed response "
                             "by more than 2x LOO RMSE; do not quote the predicted value without confirmation runs")
        if gain_vs_noise == "unknown_noise":
            risks.append("no replicate-based noise estimate; gain significance unproven until confirmation replicates run")
        if not risks:
            risks.append("no specific risk flagged; standard interaction/confounding risks apply (see risk register)")
        recs.append({
            "id": f"REC-{i:02d}",
            "kind": b["kind"],
            "settings": point,
            "basis_tag": basis,
            "evidence_anchors": anchors,
            "trend_support": trend_support,
            "expected_gain": {
                "basis": "surrogate_band" if b.get("predicted_response") is not None else
                         ("observed_trend" if trend_support else "coverage_information"),
                "predicted_response": b.get("predicted_response"),
                "prediction_band": b.get("prediction_band"),
                "predicted_gain_vs_best_observed": gain,
                "gain_vs_noise": gain_vs_noise,
                "information_gain": b["expected_information_gain"],
            },
            "risk": risks,
            "feasibility": {"violations": dom.violations(point), "constraint_slack": slack},
            "cost": b["cost"],
            "validation_design": validation_design_for(dom, point, sensitivity, noise_sd, b["kind"]),
        })
    return recs


def analyze(dom, entries, candidates, batch_n, seed):
    rng = random.Random(seed)
    used = [e for e in entries if e["disposition"] == "used"]
    norm_points = [dom.normalize(e["settings"]) for e in used]
    ys = [e["response"] for e in used]
    noise = noise_estimate(dom, used)
    trends = trend_analysis(dom, used, noise.get("pooled_sd"))
    region = feasible_region(dom, rng)

    advice = {
        "response": dom.response,
        "n_runs_total": len(entries),
        "n_runs_usable": len([e for e in entries if e["response"] is not None and e["settings"]]),
        "n_runs_feasible": len(used),
        "evidence_table": entries,
        "parameter_inventory": dom.inventory(),
        "parameter_space": {
            "declared": dom.inventory(),
            "constraints": dom.constraints,
            "feasible_region": region,
            "infeasible_region": "any point violating a listed hard constraint or outside a declared interval/level set",
        },
        "trends": trends,
        "noise": noise,
        "best_observed": None,
        "surrogate": None,
        "sensitivity": [],
        "candidate_evaluation": [],
        "next_batch": [],
        "recommendations": [],
        "cost_arithmetic": {},
        "stopping_checks": [],
        "confounding_flags": [],
        "mode": "normal",
        "notes": [],
    }

    # confounding: run order vs parameters / response
    if len(used) >= 5:
        order = [float(e["run_id"][1:]) for e in used]
        for p in dom.params:
            if p.get("type") == "categorical":
                continue
            xs = [float(e["settings"][p["name"]]) for e in used]
            r = pearson(order, xs)
            if r is not None and abs(r) > 0.7:
                advice["confounding_flags"].append(
                    f"run order correlates with {p['name']} (r={r:.2f}): its effect estimate is "
                    "confounded with any time/batch drift; randomize or block the next batch")

    if region["feasible_fraction"] == 0:
        advice["mode"] = "constraint_conflict"
        advice["notes"].append("Feasible region is empty under the declared constraints: "
                                "no parameter recommendation is made; see parameter_space.feasible_region.conflict "
                                "for the colliding constraints and joint relaxation amounts.")
        conflict = region.get("conflict", {})
        joint = conflict.get("joint_relaxation_needed_at_least_violating_point", {})
        recs = []
        for i, (label, amount) in enumerate(sorted(joint.items()), 1):
            anchors = [{"run_id": e["run_id"], "source_anchor": e["source_anchor"],
                        "normalized_distance": None, "response": e["response"]}
                       for e in entries if label in " ".join(e.get("violations", []))][:3]
            recs.append({
                "id": f"REC-{i:02d}", "kind": "relaxation_option",
                "settings": conflict.get("least_violating_point", {}),
                "basis_tag": "constraint",
                "evidence_anchors": anchors,
                "trend_support": [],
                "expected_gain": {"basis": "constraint_relaxation", "predicted_response": None,
                                  "prediction_band": None, "predicted_gain_vs_best_observed": None,
                                  "gain_vs_noise": "no_gain_claim",
                                  "information_gain": f"relaxing '{label}' by >= {amount} (joint amount at the "
                                                      "least-violating sampled point) is necessary for any feasible run"},
                "risk": [f"INFEASIBLE as stated: violates '{label}' by {amount}; "
                         "this is a decision option for the researcher, not an executable recommendation",
                         "relaxing a safety constraint requires safety review (confirmation item)"],
                "feasibility": {"violations": [f"constraint '{label}' violated by {amount} (joint, at least-violating point)"],
                                "constraint_slack": dom.constraint_slack(conflict.get("least_violating_point", {}))},
                "cost": round(dom.run_cost(conflict.get("least_violating_point", {})), 4),
                "validation_design": {"type": "decision_required", "runs": [],
                                      "decision_rule": "researcher chooses which constraint to relax and by how much; "
                                                       "then rerun this skill with the revised domain"},
            })
        advice["recommendations"] = recs
        return advice

    if not used:
        advice["mode"] = "exploration_design"
        advice["notes"].append("No usable prior runs: recommendations are a space-filling first "
                                "batch inside the feasible domain, with no optimum claim.")
        batch = propose_batch(dom, None, None, [], batch_n, rng)
        advice["next_batch"] = batch
        advice["recommendations"] = build_recommendations(dom, batch, used, trends, noise, [], None, None, None, "exploration_design")
        return advice

    best_entry = max(used, key=lambda e: e["response"]) if dom.maximize else min(used, key=lambda e: e["response"])
    advice["best_observed"] = {
        "run_id": best_entry["run_id"], "source_anchor": best_entry["source_anchor"],
        "settings": best_entry["settings"], "response": best_entry["response"],
        "cost": best_entry["cost"],
    }

    coef, loo = fit_surrogate(norm_points, ys)
    opt_point, opt_val = (None, None)
    global_opt, global_opt_val = (None, None)
    sparse_threshold = max(6, 2 * (len(dom.params) + 1))
    if coef is not None:
        global_opt, global_opt_val, opt_point, opt_val = surrogate_optimum(
            dom, coef, rng, observed_norm=norm_points)
        if opt_point is None:
            opt_point, opt_val = global_opt, global_opt_val
        on_boundary = []
        if opt_point:
            for p in dom.params:
                if p.get("type") == "categorical":
                    continue
                v = float(opt_point[p["name"]])
                if abs(v - float(p["min"])) < 1e-6 or abs(v - float(p["max"])) < 1e-6:
                    on_boundary.append(p["name"])
        advice["surrogate"] = {
            "model": "quadratic (ridge 1e-6) on normalized parameters",
            "n_points": len(ys),
            "loo_rmse": round(loo, 4) if loo is not None else None,
            "predicted_optimum": opt_point,
            "predicted_optimum_response": round(opt_val, 4) if opt_val is not None else None,
            "predicted_optimum_scope": "inside observed parameter box (exploitation target)",
            "global_surrogate_optimum": global_opt,
            "global_surrogate_optimum_response": round(global_opt_val, 4) if global_opt_val is not None else None,
            "optimum_on_boundary": on_boundary,
            "optimum_extrapolation": extrapolation_flag(dom, opt_point, norm_points) if opt_point else None,
        }
        resp_sd = math.sqrt(sum((y - sum(ys) / len(ys)) ** 2 for y in ys) / len(ys)) if ys else 0.0
        ratio = (loo / resp_sd) if (loo is not None and resp_sd > 0) else None
        m_params = len(quad_features(norm_points[0])) if norm_points else 0
        obs_best = max(ys) if dom.maximize else min(ys)
        overfit_gap = (opt_val is not None and loo is not None and
                       ((opt_val > obs_best + 2 * loo) if dom.maximize else (opt_val < obs_best - 2 * loo)))
        overfit_optimum = bool(overfit_gap and ratio is not None and ratio > 0.15)
        quality = "usable" if (ratio is not None and ratio <= 0.6 and not overfit_optimum
                               and not (len(ys) < m_params + 4 and ratio > 0.3)) else "weak"
        advice["surrogate"]["response_sd"] = round(resp_sd, 4)
        advice["surrogate"]["loo_to_sd_ratio"] = round(ratio, 3) if ratio is not None else None
        advice["surrogate"]["n_model_params"] = m_params
        advice["surrogate"]["overfit_at_optimum"] = bool(overfit_optimum)
        advice["surrogate"]["quality"] = quality
        if quality == "weak":
            advice["notes"].append(
                f"Surrogate is weak (LOO RMSE {round(loo,4) if loo is not None else None} vs response SD "
                f"{round(resp_sd,4)}, n={len(ys)} for {m_params} model params, "
                f"overfit_at_optimum={bool(overfit_optimum)}): exploitation re-centers on the best "
                "observed run; the surrogate optimum is demoted to an exploration point and its "
                "predicted gain is not claimed.")
        if global_opt is not None and opt_point is not None and global_opt != opt_point:
            advice["notes"].append(
                "The unconstrained surrogate optimum lies outside the observed parameter box; "
                "exploitation targets the best in-box point and the out-of-box optimum is "
                "proposed only as an exploration point with its prediction withheld.")
        advice["sensitivity"] = sensitivity_ranking(dom, coef, best_entry["settings"])
        if on_boundary:
            advice["notes"].append(
                f"Surrogate optimum sits on the domain boundary for {on_boundary}: "
                "the true optimum may lie outside the allowed domain — do not extend "
                "the domain without re-checking equipment/material/safety limits.")
    else:
        advice["notes"].append(
            f"Too few feasible runs ({len(ys)}) for a quadratic surrogate in "
            f"{len(dom.params)} parameters; recommendations rely on observed "
            "trends and space-filling design only.")
    if len(used) < sparse_threshold:
        advice["mode"] = "exploration_design"
        advice["notes"].append(
            f"Sparse evidence ({len(used)} feasible runs < {sparse_threshold}): "
            "recommendations are an exploratory design, not a claimed optimum.")

    for cand in candidates or []:
        name = cand.get("name", "candidate")
        point = cand.get("settings", {})
        viol = dom.violations(point)
        entry = {
            "name": name, "settings": point, "feasible": not viol, "violations": viol,
            "cost": round(dom.run_cost(point), 4),
            "extrapolation": extrapolation_flag(dom, point, norm_points) if not viol else "infeasible",
            "predicted_response": None, "prediction_band": None,
            "verdict": "reject_infeasible" if viol else "evaluate",
        }
        if coef is not None and not viol:
            pred = predict(coef, dom.normalize(point))
            if "outside observed range" not in entry["extrapolation"]:
                entry["predicted_response"] = round(pred, 4)
                if loo is not None:
                    entry["prediction_band"] = [round(pred - loo, 4), round(pred + loo, 4)]
            else:
                entry["prediction_note"] = "surrogate prediction withheld: outside observed range"
        advice["candidate_evaluation"].append(entry)

    weak_surrogate = bool(advice.get("surrogate") and advice["surrogate"].get("quality") == "weak")
    exploit_center = best_entry["settings"] if weak_surrogate else opt_point
    extra = None
    if weak_surrogate and opt_point is not None:
        extra = opt_point  # demoted surrogate optimum -> exploration
    elif global_opt is not None and global_opt != opt_point:
        extra = global_opt
    batch = propose_batch(dom, coef, exploit_center, norm_points, batch_n, rng,
                          loo=loo, best_response=best_entry["response"],
                          extra_explore=extra)
    if weak_surrogate:
        for b in batch:
            if b["kind"] == "exploit":
                b["expected_information_gain"] = (
                    "Neighborhood probe around the best observed run (surrogate too weak to "
                    "trust its optimum): brackets the champion so the next fit can tell a "
                    "peak from noise; a response beating the champion beyond the noise SD "
                    "re-centers the search here.")
    advice["next_batch"] = batch
    advice["recommendations"] = build_recommendations(
        dom, batch, used, trends, noise, advice["sensitivity"],
        best_entry["response"], coef, loo, advice["mode"],
        surrogate_quality=(advice.get("surrogate") or {}).get("quality", "usable"))

    spent = sum(e["cost"] or 0 for e in used)
    batch_cost = sum(b["cost"] for b in batch)
    advice["cost_arithmetic"] = {
        "currency": dom.cost.get("currency", ""),
        "cost_model": dom.cost,
        "spent_on_feasible_runs": round(spent, 4),
        "next_batch_cost": round(batch_cost, 4),
        "budget": dom.budget,
        "remaining_after_batch": round(dom.budget - spent - batch_cost, 4) if dom.budget is not None else None,
        "runs_affordable_remaining": (int((dom.budget - spent) // (batch_cost / len(batch)))
                                      if dom.budget is not None and batch and batch_cost > 0 else None),
    }
    if dom.budget is not None and spent + batch_cost > dom.budget:
        advice["notes"].append("Next batch exceeds remaining budget: trim exploration points first.")

    st = dom.stopping
    min_gain = float(st.get("min_improvement", 0.0))
    window = int(st.get("window_runs", 5))
    if len(ys) >= window:
        recent = ys[-window:]
        best_recent = max(recent) if dom.maximize else min(recent)
        best_before = (max(ys[:-window]) if dom.maximize else min(ys[:-window])) if len(ys) > window else None
        gain = None
        if best_before is not None:
            gain = (best_recent - best_before) if dom.maximize else (best_before - best_recent)
        advice["stopping_checks"].append({
            "check": f"improvement over last {window} runs",
            "gain": round(gain, 4) if gain is not None else None,
            "threshold": min_gain,
            "met": (gain is not None and gain < min_gain),
        })
    if loo is not None and st.get("max_loo_rmse") is not None:
        advice["stopping_checks"].append({
            "check": "surrogate LOO RMSE", "value": round(loo, 4),
            "threshold": st["max_loo_rmse"], "met": loo <= float(st["max_loo_rmse"]),
        })
    return advice


# ------------------------------------------------------------- result assembly

def contract_fields(case):
    if not case:
        return []
    oc = case.get("output_contract") or case.get("outputContract") or []
    if isinstance(oc, dict):
        return list(oc.keys())
    fields = []
    for item in oc if isinstance(oc, list) else []:
        if isinstance(item, str):
            fields.append(item)
        elif isinstance(item, dict):
            fields.append(item.get("name") or item.get("field") or item.get("key") or "")
    return [f for f in fields if f]


def build_blocks(dom, advice):
    recs = advice["recommendations"]
    plan = {
        "hypothesis_and_goal": {
            "response": dom.response,
            "direction": "maximize" if dom.maximize else "minimize",
            "decision": "choose the next parameter batch and the settings to adopt if validated",
        },
        "variables": advice["parameter_inventory"],
        "controls": "confirmation replicates at the recommended settings plus the best observed "
                    "run as the standing control; run order randomized within the batch",
        "steps": [
            "1. Run the validation design of REC-01 (confirmation + single-variable neighbors)",
            "2. Run the remaining next-batch points in randomized order",
            "3. Refit the surrogate including new runs; re-center if any run beats the champion beyond noise",
            "4. Apply the stopping criteria before proposing a further batch",
        ],
        "recommended_parameters": [
            {"id": r["id"], "settings": r["settings"], "basis_tag": r["basis_tag"],
             "feasible_interval": {p["name"]: ([p.get("min"), p.get("max")] if p.get("type") != "categorical" else p["levels"])
                                   for p in dom.params}}
            for r in recs
        ],
        "resources": advice["cost_arithmetic"],
        "readout_criteria": {
            "best_observed": advice["best_observed"],
            "stopping_checks": advice["stopping_checks"],
            "adopt_rule": "adopt a recommendation only after its validation design confirms it "
                          "(see validation_plan.md decision rules)",
        },
        "candidate_evaluation": advice["candidate_evaluation"],
        "search_strategy": advice.get("strategy", ""),
        "mode": advice["mode"],
    }
    evidence_risks = {
        "evidence_table": "evidence_table.json (one entry per input row, with source anchors and dispositions)",
        "trends": advice["trends"],
        "noise": advice["noise"],
        "surrogate": advice["surrogate"],
        "sensitivity": advice["sensitivity"],
        "parameter_space": advice["parameter_space"],
        "recommendation_evidence": [
            {"id": r["id"], "basis_tag": r["basis_tag"], "evidence_anchors": r["evidence_anchors"],
             "trend_support": r["trend_support"], "expected_gain": r["expected_gain"], "risk": r["risk"]}
            for r in recs
        ],
        "risk_register": [
            {"risk": "parameter interactions hidden by one-factor history",
             "indicator": "exploration run beats surrogate band", "mitigation": "exploration points + factorial levels in validation design"},
            {"risk": "confounding with run order / batch drift",
             "indicator": advice["confounding_flags"] or "no order correlation > 0.7 detected",
             "mitigation": "randomize next-batch run order; keep champion as control"},
            {"risk": "boundary optimum (true optimum outside declared domain)",
             "indicator": (advice["surrogate"] or {}).get("optimum_on_boundary"),
             "mitigation": "domain extension only after equipment/material/safety re-check (confirmation item)"},
            {"risk": "constraint conflict (no feasible point)",
             "indicator": advice["parameter_space"]["feasible_region"].get("conflict", "feasible region non-empty"),
             "mitigation": "minimum relaxation amounts reported; researcher decides"},
            {"risk": "data defects (missing responses, infeasible records, divergent replicates)",
             "indicator": [e["run_id"] for e in advice["evidence_table"] if e["disposition"] != "used"],
             "mitigation": "each defect dispositioned in the evidence table; none silently dropped"},
        ],
        "notes": advice["notes"],
    }
    confirmations = [
        "Safety: confirm every recommended point against current equipment/material/safety limits before running",
        "Equipment availability: confirm booking/availability for the validation batch",
        "Expert review: any domain extension beyond the declared intervals requires expert confirmation",
        "Response measurement: confirm the response method and acceptable fluctuation stated in the case material",
    ]
    if advice["mode"] == "constraint_conflict":
        confirmations.append("Constraint relaxation: choose which hard constraint to relax (amounts in parameter_space.feasible_region.conflict); safety constraints are never relaxed by this skill")
    return plan, evidence_risks, confirmations


FIELD_FILLERS = [
    (("experiment_plan", "实验方案", "plan", "方案"), "plan"),
    (("evidence_and_risks", "依据与风险", "evidence", "risk", "依据", "风险"), "evidence_risks"),
    (("confirmation_items", "确认项", "confirm", "确认"), "confirmations"),
    (("recommendations", "recommendation", "建议", "推荐"), "recommendations"),
    (("next_batch", "next", "下一批", "batch"), "next_batch"),
    (("parameter", "参数"), "parameter_inventory"),
    (("strategy", "策略", "search"), "strategy"),
    (("stopping", "停止", "stop"), "stopping_checks"),
    (("cost", "成本", "budget", "预算"), "cost_arithmetic"),
    (("best", "最优", "optimum"), "best_observed"),
    (("candidate", "候选"), "candidate_evaluation"),
    (("summary", "摘要", "结论"), "summary"),
    (("status", "状态"), "status"),
]


def choose_strategy(dom, advice):
    k = len(dom.params)
    if advice["mode"] == "constraint_conflict":
        return "none — resolve the constraint conflict first"
    if advice["mode"] == "exploration_design":
        return ("space-filling + factorial levels: evidence is too sparse for a surrogate-guided "
                "search; this batch buys coverage and interaction visibility, not a claimed optimum")
    if advice["surrogate"]:
        return ("response-surface sequential: surrogate-guided exploitation of the predicted optimum "
                "plus maximin exploration; converges fastest per run but every prediction is "
                "band-limited to the observed region and must be confirmed by real runs")
    return ("factorial-leaning exploration: no surrogate is supportable yet, so the batch spreads "
            "points to estimate main effects and expose interactions before modeling")


def assemble_result(dom, advice, case, case_id, artifacts):
    advice["strategy"] = choose_strategy(dom, advice)
    plan, evidence_risks, confirmations = build_blocks(dom, advice)
    summary = (
        f"mode={advice['mode']}; feasible runs {advice['n_runs_feasible']}/{advice['n_runs_total']}; "
        f"best observed {advice['best_observed']['response'] if advice['best_observed'] else 'none'}; "
        f"{len(advice['recommendations'])} recommendations, each with evidence anchors, "
        "expected-gain basis, risk and a validation design; see advice.md and validation_plan.md")
    pool = {
        "plan": plan, "evidence_risks": evidence_risks, "confirmations": confirmations,
        "recommendations": advice["recommendations"], "next_batch": advice["next_batch"],
        "parameter_inventory": advice["parameter_inventory"], "strategy": advice["strategy"],
        "stopping_checks": advice["stopping_checks"], "cost_arithmetic": advice["cost_arithmetic"],
        "best_observed": advice["best_observed"], "candidate_evaluation": advice["candidate_evaluation"],
        "summary": summary, "status": None,  # filled after self-check
    }
    result = {
        "case_id": case_id,
        "status": "partial",
        "experiment_plan": plan,
        "evidence_and_risks": evidence_risks,
        "confirmation_items": confirmations,
        "recommendations": advice["recommendations"],
        "artifacts": artifacts,
        "uncertainties": advice["notes"],
        "unfilled_contract_fields": [],
    }
    unfilled = []
    cfields = contract_fields(case)
    result["contract_fields"] = cfields
    for field in cfields:
        if field in result and field not in ("status",):
            continue
        low = field.lower()
        filled = False
        for tokens, key in FIELD_FILLERS:
            if any(tok in low or tok in field for tok in tokens):
                result[field] = pool[key]
                filled = True
                break
        if not filled:
            result[field] = {"status": "undetermined",
                             "reason": "no honest value derivable from the case material for this field; "
                                       "see experiment_plan / evidence_and_risks for the underlying analysis"}
            unfilled.append(field)
    result["unfilled_contract_fields"] = unfilled
    return result


def self_check(dom, advice, result, out_dir, artifact_names):
    checks = []

    def chk(name, ok, detail=""):
        checks.append({"check": name, "ok": bool(ok), "detail": detail})

    chk("case_id_present", bool(result.get("case_id")), str(result.get("case_id")))
    core = ["experiment_plan", "evidence_and_risks", "confirmation_items",
            "recommendations", "artifacts"]
    fields = core + [f for f in result.get("contract_fields", []) if f not in core]
    empty = [f for f in fields if result.get(f) in (None, "", [], {})]
    chk("result_fields_nonempty", not empty, f"empty: {empty}")
    chk("evidence_rows_match_input",
        len(advice["evidence_table"]) == advice["n_runs_total"],
        f"{len(advice['evidence_table'])} vs {advice['n_runs_total']}")
    bad_recs = []
    for r in advice["recommendations"]:
        if r.get("kind") == "relaxation_option":
            continue  # explicitly flagged infeasible decision options
        viol = dom.violations(r["settings"])
        if viol:
            bad_recs.append(f"{r['id']}: {viol}")
    chk("recommendations_feasible_and_in_space", not bad_recs, "; ".join(bad_recs))
    anchorless = [r["id"] for r in advice["recommendations"]
                  if not r["evidence_anchors"] and r["basis_tag"] not in ("exploration", "constraint")]
    chk("recommendations_have_evidence_anchors", not anchorless, f"anchorless: {anchorless}")
    anchor_ids = {e["run_id"] for e in advice["evidence_table"]}
    dangling = [f"{r['id']}:{a['run_id']}" for r in advice["recommendations"]
                for a in r["evidence_anchors"] if a["run_id"] not in anchor_ids]
    chk("evidence_anchors_resolve", not dangling, "; ".join(dangling))
    gainless = [r["id"] for r in advice["recommendations"]
                if not r["expected_gain"].get("basis")]
    chk("gain_claims_have_basis", not gainless, f"no basis: {gainless}")
    missing_files = [n for n in artifact_names
                     if not (os.path.exists(os.path.join(out_dir, n)) and os.path.getsize(os.path.join(out_dir, n)) > 0)]
    chk("artifacts_exist_nonempty", not missing_files, f"missing: {missing_files}")
    val_runs = sum(len(r["validation_design"]["runs"]) for r in advice["recommendations"])
    chk("validation_designs_present", val_runs > 0 or advice["mode"] == "constraint_conflict",
        f"{val_runs} validation runs")
    passed = all(c["ok"] for c in checks)
    return {"passed": passed, "checks": checks}


# --------------------------------------------------------------------- output

def render_validation_md(dom, advice):
    L = ["# Validation experiment plan\n"]
    L.append(f"Mode: {advice['mode']}. Strategy: {advice.get('strategy','')}\n")
    if advice["mode"] == "constraint_conflict":
        c = advice["parameter_space"]["feasible_region"].get("conflict", {})
        L.append("## Constraint conflict — no validation runs until resolved\n")
        L.append(f"- {c.get('statement','')}")
        for k, v in (c.get("joint_relaxation_needed_at_least_violating_point") or {}).items():
            L.append(f"- Joint relaxation needed for '{k}': {v} (researcher decision; safety constraints are not relaxed by this skill)")
        return "\n".join(L) + "\n"
    for r in advice["recommendations"]:
        vd = r["validation_design"]
        L.append(f"## {r['id']} [{r['kind']}] {r['settings']}\n")
        L.append(f"- Basis: {r['basis_tag']}; expected gain basis: {r['expected_gain']['basis']}; "
                 f"predicted gain vs best observed: {r['expected_gain']['predicted_gain_vs_best_observed']} "
                 f"({r['expected_gain']['gain_vs_noise']})")
        L.append(f"- Evidence anchors: {[a['run_id'] for a in r['evidence_anchors']]}")
        L.append(f"- Design type: {vd['type']}; decision rule: {vd['decision_rule']}\n")
        L.append("| # | Settings | Purpose |")
        L.append("|---|---|---|")
        for i, run in enumerate(vd["runs"], 1):
            L.append(f"| {i} | {run['settings']} | {run['purpose']} |")
        L.append("")
    L.append("## Batch execution rules\n")
    L.append("- Randomize run order within the batch; keep the best observed settings as the standing control.")
    L.append("- Record every run's actual settings and response; deviations become new evidence-table rows, not edits to old ones.")
    L.append("- Apply stopping criteria (see result.json) before proposing a further batch; a surrogate alone never declares convergence.")
    return "\n".join(L) + "\n"


def render_advice_md(dom, advice):
    L = ["# 实验参数优化建议 (script output)\n"]
    L.append(f"- Response: {dom.resp_name} ({dom.response.get('unit','')}), "
             f"direction: {'maximize' if dom.maximize else 'minimize'}")
    L.append(f"- Mode: {advice['mode']}; strategy: {advice.get('strategy','')}")
    L.append(f"- Runs: {advice['n_runs_feasible']} feasible / {advice['n_runs_total']} total "
             "(every input row is in evidence_table.json with a disposition)")
    L.append("\n## 实验方案 (experiment plan)\n")
    L.append("### Parameter inventory\n")
    for p in advice["parameter_inventory"]:
        rng_ = p.get("allowed_interval") or p.get("levels")
        L.append(f"- **{p['name']}** ({p['unit']}, {p['type']}, basis {p['basis']}): {rng_}")
    fr = advice["parameter_space"]["feasible_region"]
    L.append(f"\nFeasible region: {fr['feasible_fraction']} of sampled points feasible; "
             f"per-parameter feasible range: {fr.get('per_parameter_feasible_range')}")
    if fr.get("conflict"):
        L.append(f"CONFLICT: {fr['conflict']}")
    if advice["best_observed"]:
        b = advice["best_observed"]
        L.append(f"\nBest observed: {b['run_id']} ({b['source_anchor']}) {b['settings']} → {b['response']}")
    L.append("\n### Recommendations\n")
    for r in advice["recommendations"]:
        L.append(f"- **{r['id']}** [{r['kind']}/{r['basis_tag']}] {r['settings']} — cost {r['cost']}, "
                 f"predicted {r['expected_gain']['predicted_response']} band {r['expected_gain']['prediction_band']}, "
                 f"gain vs best {r['expected_gain']['predicted_gain_vs_best_observed']} ({r['expected_gain']['gain_vs_noise']}); "
                 f"anchors {[a['run_id'] for a in r['evidence_anchors']]}; risks: {'; '.join(r['risk'])}")
    ca = advice["cost_arithmetic"]
    L.append(f"\nCost: spent {ca.get('spent_on_feasible_runs')} {ca.get('currency','')}, "
             f"batch {ca.get('next_batch_cost')}, budget {ca.get('budget')}, "
             f"remaining {ca.get('remaining_after_batch')}.")
    L.append("\n## 依据与风险 (evidence & risks)\n")
    for t in advice["trends"]:
        L.append(f"- **{t['parameter']}**: {t['verdict']}; bins {t.get('bins')}")
    L.append(f"- Noise: {advice['noise']}")
    if advice["surrogate"]:
        s = advice["surrogate"]
        L.append(f"- Surrogate: {s['model']}, LOO RMSE={s['loo_rmse']}, optimum {s['predicted_optimum']} "
                 f"→ {s['predicted_optimum_response']}, boundary {s['optimum_on_boundary']}")
    for f in advice["confounding_flags"]:
        L.append(f"- Confounding: {f}")
    for n in advice["notes"]:
        L.append(f"- Note: {n}")
    if advice["candidate_evaluation"]:
        L.append("\n### Candidate plans\n")
        for c in advice["candidate_evaluation"]:
            L.append(f"- **{c['name']}**: feasible={c['feasible']}, violations={c['violations']}, "
                     f"predicted={c['predicted_response']} band={c['prediction_band']}, verdict={c['verdict']}")
    L.append("\n## 确认项 (confirmation items)\n")
    for c in build_blocks(dom, advice)[2]:
        L.append(f"- {c}")
    L.append("\nValidation designs with explicit run matrices: see validation_plan.md.")
    return "\n".join(L) + "\n"


ARTIFACTS = ["result.json", "evidence_table.json", "evidence_table.csv",
             "recommendations.json", "validation_plan.md", "advice.json", "advice.md"]


def write_bundle(dom, advice, case, case_id, out_dir):
    os.makedirs(out_dir, exist_ok=True)
    result = assemble_result(dom, advice, case, case_id, ARTIFACTS)
    # write artifacts first (result.json last, after self-check)
    with open(os.path.join(out_dir, "evidence_table.json"), "w", encoding="utf-8") as f:
        json.dump(advice["evidence_table"], f, ensure_ascii=False, indent=2)
    with open(os.path.join(out_dir, "evidence_table.csv"), "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["run_id", "source_anchor"] + dom.names + [dom.resp_name, "cost", "feasible", "disposition", "disposition_reason"])
        for e in advice["evidence_table"]:
            w.writerow([e["run_id"], e["source_anchor"]] +
                       [e["settings"].get(n, "") for n in dom.names] +
                       [e["response"] if e["response"] is not None else "", e["cost"],
                        e["feasible"], e["disposition"], e["disposition_reason"]])
    with open(os.path.join(out_dir, "recommendations.json"), "w", encoding="utf-8") as f:
        json.dump(advice["recommendations"], f, ensure_ascii=False, indent=2)
    with open(os.path.join(out_dir, "validation_plan.md"), "w", encoding="utf-8") as f:
        f.write(render_validation_md(dom, advice))
    with open(os.path.join(out_dir, "advice.json"), "w", encoding="utf-8") as f:
        json.dump(advice, f, ensure_ascii=False, indent=2)
    with open(os.path.join(out_dir, "advice.md"), "w", encoding="utf-8") as f:
        f.write(render_advice_md(dom, advice))
    # provisional result so the self-check can see it, then finalize
    with open(os.path.join(out_dir, "result.json"), "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)
    sc = self_check(dom, advice, result, out_dir, ARTIFACTS)
    result["self_check"] = sc
    if sc["passed"] and advice["mode"] == "normal" and not result["unfilled_contract_fields"]:
        result["status"] = "complete"
    else:
        result["status"] = "partial"
        reasons = []
        if not sc["passed"]:
            reasons.append("self-check failures: " + ", ".join(c["check"] for c in sc["checks"] if not c["ok"]))
        if advice["mode"] != "normal":
            reasons.append(f"mode={advice['mode']}")
        if result["unfilled_contract_fields"]:
            reasons.append(f"contract fields without derivable values: {result['unfilled_contract_fields']}")
        result["partial_reasons"] = reasons
    with open(os.path.join(out_dir, "result.json"), "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)
    return result


def write_fallback(out_dir, case, case_id, reason, entries=None, dom=None):
    """Minimal field-complete partial bundle; never leaves an empty output dir."""
    os.makedirs(out_dir, exist_ok=True)
    entries = entries or []
    names = dom.names if dom else []
    resp_name = dom.resp_name if dom else "response"
    result = {
        "case_id": case_id or "unknown-case",
        "status": "partial",
        "partial_reasons": [reason],
        "experiment_plan": {"status": "undetermined", "reason": reason,
                            "missing": "usable runs table and/or parameter-domain contract"},
        "evidence_and_risks": {"evidence_table": "evidence_table.json",
                               "risk": "no recommendation is made without usable evidence"},
        "confirmation_items": ["Provide the missing inputs named in partial_reasons, then rerun"],
        "recommendations": [],
        "artifacts": ARTIFACTS,
        "uncertainties": [reason],
        "unfilled_contract_fields": [],
    }
    for field in contract_fields(case):
        if field not in result:
            result[field] = {"status": "undetermined", "reason": reason}
            result["unfilled_contract_fields"].append(field)
    with open(os.path.join(out_dir, "evidence_table.json"), "w", encoding="utf-8") as f:
        json.dump(entries, f, ensure_ascii=False, indent=2)
    with open(os.path.join(out_dir, "evidence_table.csv"), "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["run_id", "source_anchor"] + names + [resp_name, "disposition", "disposition_reason"])
        for e in entries:
            w.writerow([e.get("run_id"), e.get("source_anchor")] +
                       [e.get("settings", {}).get(n, "") for n in names] +
                       [e.get("response"), e.get("disposition"), e.get("disposition_reason")])
    with open(os.path.join(out_dir, "recommendations.json"), "w", encoding="utf-8") as f:
        json.dump([], f, ensure_ascii=False, indent=2)
    with open(os.path.join(out_dir, "validation_plan.md"), "w", encoding="utf-8") as f:
        f.write(f"# Validation experiment plan\n\nNo validation runs: {reason}\n\n"
                "Corrective steps: supply a readable runs CSV (one row per prior run, "
                "parameter columns + response column) and a domains JSON (parameters with "
                "finite ranges/levels, response definition, hard constraints), then rerun "
                "the command in SKILL.md Step 3.\n")
    with open(os.path.join(out_dir, "advice.json"), "w", encoding="utf-8") as f:
        json.dump({"status": "partial", "partial_reasons": [reason],
                   "evidence_table": entries}, f, ensure_ascii=False, indent=2)
    with open(os.path.join(out_dir, "advice.md"), "w", encoding="utf-8") as f:
        f.write(f"# 实验参数优化建议\n\nStatus: partial. {reason}\n\n"
                "No parameter values are recommended without usable evidence; "
                "see validation_plan.md for the corrective steps.\n")
    result["self_check"] = {"passed": False, "checks": [
        {"check": "fallback_bundle_written", "ok": True, "detail": reason}]}
    with open(os.path.join(out_dir, "result.json"), "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)
    return result


def verify_bundle(out_dir):
    problems = []
    rpath = os.path.join(out_dir, "result.json")
    if not os.path.exists(rpath):
        print("VERIFY FAIL: result.json missing")
        return 1
    result = load_json(rpath)
    if not result.get("case_id"):
        problems.append("case_id missing")
    for name in ARTIFACTS:
        p = os.path.join(out_dir, name)
        if not (os.path.exists(p) and os.path.getsize(p) > 0):
            problems.append(f"artifact missing/empty: {name}")
    try:
        ev = load_json(os.path.join(out_dir, "evidence_table.json"))
        recs = load_json(os.path.join(out_dir, "recommendations.json"))
        ids = {e["run_id"] for e in ev}
        for r in recs:
            for a in r.get("evidence_anchors", []):
                if a["run_id"] not in ids:
                    problems.append(f"{r['id']}: dangling anchor {a['run_id']}")
            if r.get("kind") != "relaxation_option" and r.get("feasibility", {}).get("violations"):
                problems.append(f"{r['id']}: infeasible recommendation shipped")
    except Exception as e:
        problems.append(f"artifact parse error: {e}")
    if problems:
        for p in problems:
            print(f"VERIFY FAIL: {p}")
        return 1
    print(f"VERIFY PASS: status={result.get('status')}, artifacts={len(ARTIFACTS)}, "
          f"recommendations={len(result.get('recommendations', []))}")
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--runs")
    ap.add_argument("--domains")
    ap.add_argument("--candidates")
    ap.add_argument("--case", help="platform case.json (case_id + output_contract)")
    ap.add_argument("--batch", type=int, default=6)
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--out-dir", default="/app/output")
    ap.add_argument("--out-json", help="legacy: also write advice.json here")
    ap.add_argument("--out-md", help="legacy: also write advice.md here")
    ap.add_argument("--verify", action="store_true")
    args = ap.parse_args()

    if args.verify:
        return verify_bundle(args.out_dir)

    case, case_id = None, "unknown-case"
    if args.case and os.path.exists(args.case):
        try:
            case = load_json(args.case)
            case_id = str(case.get("case_id") or case.get("id") or "unknown-case")
        except Exception:
            case = None

    try:
        os.makedirs(args.out_dir, exist_ok=True)
    except OSError as e:
        print(f"ERROR: cannot create output dir: {e}", file=sys.stderr)
        return 2

    entries, dom = [], None
    try:
        if not args.runs or not args.domains:
            raise ValueError("--runs and --domains are required")
        dom = Domain(load_json(args.domains))
        entries, header_map = load_runs_tolerant(args.runs, dom)
        candidates = load_json(args.candidates) if args.candidates else []
        advice = analyze(dom, entries, candidates, args.batch, args.seed)
        advice["header_map"] = header_map
        result = write_bundle(dom, advice, case, case_id, args.out_dir)
        if args.out_json:
            with open(args.out_json, "w", encoding="utf-8") as f:
                json.dump(advice, f, ensure_ascii=False, indent=2)
        if args.out_md:
            with open(args.out_md, "w", encoding="utf-8") as f:
                f.write(render_advice_md(dom, advice))
        print(f"status: {result['status']}, mode: {advice['mode']}, "
              f"feasible runs: {advice['n_runs_feasible']}/{advice['n_runs_total']}, "
              f"recommendations: {len(advice['recommendations'])}, "
              f"self_check: {'PASS' if result['self_check']['passed'] else 'FAIL'}")
        return 0
    except Exception as e:
        reason = f"analysis failed: {type(e).__name__}: {e}"
        try:
            write_fallback(args.out_dir, case, case_id, reason, entries=entries, dom=dom)
            print(f"status: partial (fallback bundle written) — {reason}")
            return 0
        except Exception as e2:
            print(f"ERROR: fallback write failed: {e2}", file=sys.stderr)
            return 2


if __name__ == "__main__":
    sys.exit(main())
