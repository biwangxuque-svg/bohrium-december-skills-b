#!/usr/bin/env python3
"""Parameter-optimization advisor core (stdlib only).

Given prior experiment runs (CSV) and a parameter-domain contract (JSON),
compute:
  * per-parameter response summaries (observed range, Pearson correlation,
    best observed level mean),
  * the best observed run(s),
  * a quadratic surrogate fit with leave-one-out RMSE (when enough runs),
  * feasibility + surrogate evaluation of candidate plans,
  * a next-batch proposal: half exploitation (around the surrogate optimum),
    half exploration (maximin space-filling inside the feasible domain),
  * extrapolation flags for every proposed/evaluated point,
  * run-cost arithmetic from the contract's cost model,
  * stopping-criteria checks.

Usage:
  python3 optimize_params.py --runs runs.csv --domains domains.json \
      [--candidates candidates.json] [--batch 6] [--seed 7] \
      --out-json advice.json --out-md advice.md

Exit codes: 0 ok; 1 infeasible/empty input data (advice still written when
possible); 2 unreadable input.
"""

import argparse
import csv
import json
import math
import random
import sys


# ---------------------------------------------------------------- utilities

def load_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def load_runs(path):
    with open(path, encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))
    return rows


def fnum(v):
    try:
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
    """Gaussian elimination with partial pivoting. Returns None if singular."""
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


# ------------------------------------------------------------ domain handling

class Domain:
    def __init__(self, spec):
        self.spec = spec
        self.params = spec["parameters"]
        self.names = [p["name"] for p in self.params]
        self.response = spec.get("response", {})
        self.resp_name = self.response.get("name", "response")
        self.maximize = self.response.get("direction", "maximize") == "maximize"
        self.constraints = spec.get("constraints", [])
        self.cost = spec.get("cost_model", {})
        self.budget = spec.get("budget")
        self.stopping = spec.get("stopping", {})

    def span(self, p):
        return float(p["max"]) - float(p["min"])

    def normalize(self, point):
        out = []
        for p in self.params:
            v = point[p["name"]]
            if p.get("type") == "categorical":
                levels = p["levels"]
                out.append(levels.index(v) / max(1, len(levels) - 1))
            else:
                out.append((float(v) - float(p["min"])) / self.span(p))
        return out

    def violations(self, point):
        """Return list of hard-constraint violation strings (empty = feasible)."""
        bad = []
        for p in self.params:
            name = p["name"]
            if name not in point or point[name] is None:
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
            coeffs = c.get("coeffs", {})
            total = 0.0
            ok = True
            for name, k in coeffs.items():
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

    def run_cost(self, point):
        cost = float(self.cost.get("fixed_per_run", 0.0))
        for name, k in self.cost.get("per_unit", {}).items():
            fv = fnum(point.get(name))
            if fv is not None:
                cost += float(k) * fv
        return cost

    def snap(self, point):
        """Clip to domain and snap to step / categorical level."""
        out = {}
        for p in self.params:
            name = p["name"]
            if p.get("type") == "categorical":
                out[name] = point[name] if point[name] in p["levels"] else p["levels"][0]
                continue
            v = min(max(float(point[name]), float(p["min"])), float(p["max"]))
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
    """Ridge-regularized quadratic least squares. Returns (coef, loo_rmse)."""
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
    # leave-one-out RMSE
    errs = []
    for k in range(len(F)):
        sub_F = F[:k] + F[k + 1:]
        sub_y = ys[:k] + ys[k + 1:]
        c = fit(sub_F, sub_y)
        if c is None:
            continue
        pred = sum(ci * fi for ci, fi in zip(c, F[k]))
        errs.append((pred - ys[k]) ** 2)
    loo = math.sqrt(sum(errs) / len(errs)) if errs else None
    return coef, loo


def predict(coef, x):
    return sum(c * f for c, f in zip(coef, quad_features(x)))


def surrogate_optimum(dom, coef, rng, tries=4000):
    """Grid+random search for the surrogate optimum inside the domain."""
    best, best_val = None, None
    for _ in range(tries):
        pt = dom.random_point(rng)
        if dom.violations(pt):
            continue
        val = predict(coef, dom.normalize(pt))
        if best_val is None or (val > best_val if dom.maximize else val < best_val):
            best, best_val = pt, val
    if best is None:
        return None, None
    # local coordinate refinement
    cur, cur_val = best, best_val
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
                    val = predict(coef, dom.normalize(trial))
                    if (val > cur_val + 1e-12) if dom.maximize else (val < cur_val - 1e-12):
                        cur, cur_val, improved = trial, val, True
    return cur, cur_val


# ------------------------------------------------------------------- analysis

def dist(a, b):
    return math.sqrt(sum((x - y) ** 2 for x, y in zip(a, b)))


def extrapolation_flag(dom, point, observed_norm):
    """Flag points outside the observed bounding box or far from any run."""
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


def better(dom, a, b):
    return a > b if dom.maximize else a < b


def analyze(dom, rows, candidates, batch_n, seed):
    rng = random.Random(seed)
    runs = []
    for idx, row in enumerate(rows):
        point = {}
        ok = True
        for p in dom.params:
            raw = row.get(p["name"])
            if raw is None or str(raw).strip() == "":
                ok = False
                break
            point[p["name"]] = raw if p.get("type") == "categorical" else fnum(raw)
            if point[p["name"]] is None:
                ok = False
                break
        resp = fnum(row.get(dom.resp_name))
        if not ok or resp is None:
            continue
        runs.append({
            "index": idx,
            "point": point,
            "response": resp,
            "cost": fnum(row.get("cost")) if fnum(row.get("cost")) is not None else dom.run_cost(point),
            "violations": dom.violations(point),
        })
    feasible_runs = [r for r in runs if not r["violations"]]
    norm_points = [dom.normalize(r["point"]) for r in feasible_runs]
    ys = [r["response"] for r in feasible_runs]

    advice = {
        "response": dom.response,
        "n_runs_total": len(rows),
        "n_runs_usable": len(runs),
        "n_runs_feasible": len(feasible_runs),
        "infeasible_runs": [
            {"index": r["index"], "point": r["point"], "violations": r["violations"]}
            for r in runs if r["violations"]
        ],
        "parameter_summaries": [],
        "best_observed": None,
        "surrogate": None,
        "candidate_evaluation": [],
        "next_batch": [],
        "cost_arithmetic": {},
        "stopping_checks": [],
        "notes": [],
    }
    if not feasible_runs:
        advice["notes"].append("No feasible prior runs: cannot analyze response. "
                                "Collect a space-filling first batch inside the domain.")
        # still propose an initial design
        advice["next_batch"] = propose_batch(dom, None, None, [], batch_n, rng)
        return advice

    # per-parameter summaries
    for p in dom.params:
        name = p["name"]
        entry = {"parameter": name, "unit": p.get("unit", ""),
                 "domain": [p.get("min"), p.get("max")] if p.get("type") != "categorical" else p["levels"]}
        if p.get("type") == "categorical":
            by_level = {}
            for r in feasible_runs:
                by_level.setdefault(r["point"][name], []).append(r["response"])
            entry["level_means"] = {k: round(sum(v) / len(v), 4) for k, v in by_level.items()}
            entry["level_counts"] = {k: len(v) for k, v in by_level.items()}
        else:
            xs = [float(r["point"][name]) for r in feasible_runs]
            entry["observed_range"] = [min(xs), max(xs)]
            entry["domain_coverage"] = round((max(xs) - min(xs)) / dom.span(p), 3) if dom.span(p) else None
            r_pearson = pearson(xs, ys)
            entry["pearson_r_with_response"] = round(r_pearson, 3) if r_pearson is not None else None
            best_i = max(range(len(xs)), key=lambda i: ys[i]) if dom.maximize else min(range(len(xs)), key=lambda i: ys[i])
            entry["value_at_best_run"] = xs[best_i]
        advice["parameter_summaries"].append(entry)

    best_run = max(feasible_runs, key=lambda r: r["response"]) if dom.maximize \
        else min(feasible_runs, key=lambda r: r["response"])
    advice["best_observed"] = {
        "run_index": best_run["index"],
        "settings": best_run["point"],
        "response": best_run["response"],
        "cost": round(best_run["cost"], 4),
    }

    # surrogate
    coef, loo = fit_surrogate(norm_points, ys)
    opt_point, opt_val = (None, None)
    if coef is not None:
        opt_point, opt_val = surrogate_optimum(dom, coef, rng)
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
            "optimum_on_boundary": on_boundary,
            "optimum_extrapolation": extrapolation_flag(dom, opt_point, norm_points) if opt_point else None,
        }
        if on_boundary:
            advice["notes"].append(
                f"Surrogate optimum sits on the domain boundary for {on_boundary}: "
                "the true optimum may lie outside the allowed domain — do not extend "
                "the domain without re-checking equipment/material/safety limits.")
    else:
        advice["notes"].append(
            f"Too few feasible runs ({len(ys)}) for a quadratic surrogate in "
            f"{len(dom.params)} parameters; recommendations rely on observed "
            "summaries and space-filling design only.")

    # candidate plans
    for cand in candidates or []:
        name = cand.get("name", "candidate")
        point = cand.get("settings", {})
        viol = dom.violations(point)
        entry = {
            "name": name,
            "settings": point,
            "feasible": not viol,
            "violations": viol,
            "cost": round(dom.run_cost(point), 4),
            "extrapolation": extrapolation_flag(dom, point, norm_points) if not viol else "infeasible",
            "predicted_response": None,
            "prediction_band": None,
        }
        if coef is not None and not viol:
            pred = predict(coef, dom.normalize(point))
            entry["predicted_response"] = round(pred, 4)
            if loo is not None:
                entry["prediction_band"] = [round(pred - loo, 4), round(pred + loo, 4)]
        advice["candidate_evaluation"].append(entry)

    # next batch
    advice["next_batch"] = propose_batch(dom, coef, opt_point, norm_points, batch_n, rng,
                                         loo=loo, best_response=best_run["response"])

    # cost arithmetic
    spent = sum(r["cost"] for r in feasible_runs)
    batch_cost = sum(b["cost"] for b in advice["next_batch"])
    advice["cost_arithmetic"] = {
        "currency": dom.cost.get("currency", ""),
        "cost_model": dom.cost,
        "spent_on_feasible_runs": round(spent, 4),
        "next_batch_cost": round(batch_cost, 4),
        "budget": dom.budget,
        "remaining_after_batch": round(dom.budget - spent - batch_cost, 4) if dom.budget is not None else None,
    }
    if dom.budget is not None and spent + batch_cost > dom.budget:
        advice["notes"].append("Next batch exceeds remaining budget: trim exploration points first.")

    # stopping checks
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
            "check": "surrogate LOO RMSE",
            "value": round(loo, 4),
            "threshold": st["max_loo_rmse"],
            "met": loo <= float(st["max_loo_rmse"]),
        })
    return advice


def propose_batch(dom, coef, opt_point, norm_points, batch_n, rng, loo=None, best_response=None):
    proposals = []
    chosen_norm = list(norm_points)
    n_exploit = batch_n // 2 if opt_point else 0
    n_explore = batch_n - n_exploit

    def add(point, kind, rationale):
        point = dom.snap(point)
        if dom.violations(point):
            return False
        x = dom.normalize(point)
        entry = {
            "settings": point,
            "kind": kind,
            "cost": round(dom.run_cost(point), 4),
            "extrapolation": extrapolation_flag(dom, point, norm_points),
            "expected_information_gain": rationale,
            "predicted_response": None,
            "prediction_band": None,
        }
        if coef is not None:
            pred = predict(coef, x)
            if "outside observed range" in entry["extrapolation"]:
                # A quadratic surrogate extrapolated beyond the observed box
                # produces numbers with no evidential value; report none.
                entry["predicted_response"] = None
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

    # exploitation: the surrogate optimum itself, then perturbations around it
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
    # exploration: maximin space-filling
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


# --------------------------------------------------------------------- output

def render_md(advice, dom):
    L = []
    L.append("# Parameter optimization advice (script output)\n")
    L.append(f"- Response: {dom.resp_name} ({dom.response.get('unit','')}), "
             f"direction: {'maximize' if dom.maximize else 'minimize'}")
    L.append(f"- Runs: {advice['n_runs_usable']} usable / {advice['n_runs_total']} total, "
             f"{advice['n_runs_feasible']} feasible")
    if advice["infeasible_runs"]:
        L.append(f"- Infeasible prior runs (excluded from analysis): "
                 f"{[r['index'] for r in advice['infeasible_runs']]}")
    L.append("\n## Per-parameter summaries\n")
    for s in advice["parameter_summaries"]:
        L.append(f"- **{s['parameter']}** ({s['unit']}): domain {s['domain']}; "
                 + (f"observed {s.get('observed_range')}, coverage {s.get('domain_coverage')}, "
                    f"Pearson r={s.get('pearson_r_with_response')}, value at best run "
                    f"{s.get('value_at_best_run')}" if "observed_range" in s
                    else f"level means {s.get('level_means')}"))
    if advice["best_observed"]:
        b = advice["best_observed"]
        L.append(f"\n## Best observed\n\nRun #{b['run_index']}: {b['settings']} → "
                 f"{dom.resp_name}={b['response']} (cost {b['cost']})")
    if advice["surrogate"]:
        s = advice["surrogate"]
        L.append(f"\n## Surrogate\n\n{s['model']}; n={s['n_points']}, LOO RMSE={s['loo_rmse']}. "
                 f"Predicted optimum {s['predicted_optimum']} → {s['predicted_optimum_response']}. "
                 f"Boundary parameters: {s['optimum_on_boundary'] or 'none'}. "
                 f"Extrapolation: {s['optimum_extrapolation']}.")
    if advice["candidate_evaluation"]:
        L.append("\n## Candidate plans\n")
        for c in advice["candidate_evaluation"]:
            L.append(f"- **{c['name']}**: feasible={c['feasible']}"
                     + (f", violations={c['violations']}" if c["violations"] else "")
                     + f", cost={c['cost']}, predicted={c['predicted_response']} "
                       f"band={c['prediction_band']}, extrapolation: {c['extrapolation']}")
    L.append("\n## Next batch\n")
    for i, b in enumerate(advice["next_batch"], 1):
        L.append(f"{i}. [{b['kind']}] {b['settings']} — cost {b['cost']}, "
                 f"predicted {b['predicted_response']} band {b['prediction_band']}, "
                 f"gain vs best observed {b.get('predicted_gain_vs_best_observed')}, "
                 f"extrapolation: {b['extrapolation']}. {b['expected_information_gain']}")
    ca = advice["cost_arithmetic"]
    L.append(f"\n## Cost arithmetic\n\nSpent on feasible runs: {ca.get('spent_on_feasible_runs')} "
             f"{ca.get('currency','')}; next batch: {ca.get('next_batch_cost')}; "
             f"budget: {ca.get('budget')}; remaining after batch: {ca.get('remaining_after_batch')}.")
    if advice["stopping_checks"]:
        L.append("\n## Stopping checks\n")
        for s in advice["stopping_checks"]:
            L.append(f"- {s['check']}: {s}")
    if advice["notes"]:
        L.append("\n## Notes\n")
        for n in advice["notes"]:
            L.append(f"- {n}")
    return "\n".join(L) + "\n"


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--runs", required=True)
    ap.add_argument("--domains", required=True)
    ap.add_argument("--candidates")
    ap.add_argument("--batch", type=int, default=6)
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--out-json", required=True)
    ap.add_argument("--out-md")
    args = ap.parse_args()

    try:
        dom = Domain(load_json(args.domains))
        rows = load_runs(args.runs)
        candidates = load_json(args.candidates) if args.candidates else []
    except (OSError, ValueError, KeyError) as e:
        print(f"ERROR: unreadable input: {e}", file=sys.stderr)
        return 2

    advice = analyze(dom, rows, candidates, args.batch, args.seed)
    with open(args.out_json, "w", encoding="utf-8") as f:
        json.dump(advice, f, ensure_ascii=False, indent=2)
    if args.out_md:
        with open(args.out_md, "w", encoding="utf-8") as f:
            f.write(render_md(advice, dom))
    print(f"usable runs: {advice['n_runs_usable']}, feasible: {advice['n_runs_feasible']}, "
          f"proposals: {len(advice['next_batch'])}")
    return 0 if advice["n_runs_feasible"] > 0 else 1


if __name__ == "__main__":
    sys.exit(main())
