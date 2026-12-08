#!/usr/bin/env python3
"""stats_recheck.py — recompute checkable statistics from reported values.

Part of the research-methods-statistics-review Skill (Bohrium December
challenge, challenge-9e7302fd). Stdlib only.

Reads a JSON file of structured "reported statistics" extracted from a
manuscript and recomputes every quantity that is recomputable from the
reported summaries: t from means/SD/n, chi-square from counts,
percentages from counts, degrees of freedom from design dimensions,
correlation significance, confidence intervals from estimate+SE, and
p-value / CI coherence. Each recomputed value is compared with the
reported value under rounding tolerance (a value matches when the
recomputed number rounds to the reported number at the reported
number of decimals). p-values additionally get a significance-decision
check at the stated alpha.

Usage:
    python3 stats_recheck.py <input.json> [--alpha 0.05] [--json out.json]

Input schema:
    {"case_label": str, "checks": [check, ...]}
    check = {"id": str, "kind": str, "anchor": str (optional),
             ... kind-specific fields ..., "reported": {...}}

Reported values may be numbers or strings. Strings preserve the
manuscript's rounding ("2.31") and inequality forms ("<0.001",
">0.05"). Kinds: t_test, paired_t, chi_square, percentage,
proportion_sum, correlation, anova_df, ci_from_se, mean_diff,
p_ci_coherence.

Output: JSON with one record per check: recomputed values, the
arithmetic used, per-value verdicts (ok / mismatch / decision_error /
cannot_recompute), assumption warnings, and an overall verdict.
Exit code 0 = no mismatch, 1 = at least one mismatch or decision
error, 2 = usage/input error.
"""

import argparse
import json
import math
import sys
from statistics import NormalDist

# ---------------------------------------------------------------------------
# Distribution functions (stdlib only): regularized incomplete beta/gamma.
# ---------------------------------------------------------------------------

def _betacf(a, b, x):
    MAXIT, EPS, FPMIN = 200, 3e-14, 1e-300
    qab, qap, qam = a + b, a + 1.0, a - 1.0
    c = 1.0
    d = 1.0 - qab * x / qap
    if abs(d) < FPMIN:
        d = FPMIN
    d = 1.0 / d
    h = d
    for m in range(1, MAXIT + 1):
        m2 = 2 * m
        aa = m * (b - m) * x / ((qam + m2) * (a + m2))
        d = 1.0 + aa * d
        if abs(d) < FPMIN:
            d = FPMIN
        c = 1.0 + aa / c
        if abs(c) < FPMIN:
            c = FPMIN
        d = 1.0 / d
        h *= d * c
        aa = -(a + m) * (qab + m) * x / ((a + m2) * (qap + m2))
        d = 1.0 + aa * d
        if abs(d) < FPMIN:
            d = FPMIN
        c = 1.0 + aa / c
        if abs(c) < FPMIN:
            c = FPMIN
        d = 1.0 / d
        delta = d * c
        h *= delta
        if abs(delta - 1.0) < EPS:
            break
    return h


def betainc(a, b, x):
    """Regularized incomplete beta I_x(a, b)."""
    if x <= 0.0:
        return 0.0
    if x >= 1.0:
        return 1.0
    bt = math.exp(
        math.lgamma(a + b) - math.lgamma(a) - math.lgamma(b)
        + a * math.log(x) + b * math.log(1.0 - x)
    )
    if x < (a + 1.0) / (a + b + 2.0):
        return bt * _betacf(a, b, x) / a
    return 1.0 - bt * _betacf(b, a, 1.0 - x) / b


def gammaincc(a, x):
    """Regularized upper incomplete gamma Q(a, x)."""
    if x < 0.0 or a <= 0.0:
        return float("nan")
    if x == 0.0:
        return 1.0
    if x < a + 1.0:
        # series for P, return 1 - P
        ap, total, delta = a, 1.0 / a, 1.0 / a
        for _ in range(500):
            ap += 1.0
            delta *= x / ap
            total += delta
            if abs(delta) < abs(total) * 1e-15:
                break
        p = total * math.exp(-x + a * math.log(x) - math.lgamma(a))
        return 1.0 - p
    # continued fraction for Q
    FPMIN = 1e-300
    b, c = x + 1.0 - a, 1.0 / FPMIN
    d = 1.0 / b
    h = d
    for i in range(1, 500):
        an = -i * (i - a)
        b += 2.0
        d = an * d + b
        if abs(d) < FPMIN:
            d = FPMIN
        c = b + an / c
        if abs(c) < FPMIN:
            c = FPMIN
        d = 1.0 / d
        delta = d * c
        h *= delta
        if abs(delta - 1.0) < 1e-15:
            break
    return math.exp(-x + a * math.log(x) - math.lgamma(a)) * h


def t_p_two_sided(t, df):
    return betainc(df / 2.0, 0.5, df / (df + t * t))


def chi2_p(x, df):
    return gammaincc(df / 2.0, x / 2.0)


def f_p(f, d1, d2):
    return betainc(d2 / 2.0, d1 / 2.0, d2 / (d2 + d1 * f))


def t_quantile(prob, df):
    """Bisection inversion of the t CDF (two-sided p based)."""
    lo, hi = 0.0, 100.0
    target_two_sided = 2.0 * (1.0 - prob)
    for _ in range(200):
        mid = (lo + hi) / 2.0
        if t_p_two_sided(mid, df) > target_two_sided:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2.0


# ---------------------------------------------------------------------------
# Reported-value parsing and comparison under rounding tolerance.
# ---------------------------------------------------------------------------

def parse_reported(value):
    """Return (kind, numeric, decimals): kind in exact/lt/gt."""
    if isinstance(value, (int, float)):
        s = repr(value)
        dec = len(s.split(".")[1]) if "." in s and "e" not in s else 0
        return ("exact", float(value), dec)
    s = str(value).strip().replace("−", "-")
    kind = "exact"
    if s.startswith("<") or s.startswith("≤"):
        kind, s = "lt", s[1:].strip()
    elif s.startswith(">") or s.startswith("≥"):
        kind, s = "gt", s[1:].strip()
    elif s.startswith("="):
        s = s[1:].strip()
    dec = len(s.split(".")[1]) if "." in s else 0
    return (kind, float(s), dec)


def compare(recomputed, reported_value):
    """Verdict for one value: ok / mismatch, with the tolerance applied."""
    kind, num, dec = parse_reported(reported_value)
    tol = 0.5 * 10 ** (-dec)
    if kind == "exact":
        ok = abs(round(recomputed, dec) - num) < 1e-9 or abs(recomputed - num) <= tol + 1e-12
        return ("ok" if ok else "mismatch", tol)
    if kind == "lt":
        return ("ok" if recomputed < num + tol else "mismatch", tol)
    return ("ok" if recomputed > num - tol else "mismatch", tol)


def p_decision(recomputed_p, reported_value, alpha):
    """Significance-decision consistency for a reported p."""
    kind, num, _ = parse_reported(reported_value)
    recomp_sig = recomputed_p < alpha
    if kind == "exact":
        return "ok" if recomp_sig == (num < alpha) else "decision_error"
    if kind == "lt":
        claimed_sig = num <= alpha
        return "ok" if (not claimed_sig or recomp_sig) else "decision_error"
    claimed_nonsig = num >= alpha
    return "ok" if (not claimed_nonsig or not recomp_sig) else "decision_error"


# ---------------------------------------------------------------------------
# Check implementations. Each returns a record dict.
# ---------------------------------------------------------------------------

def base_record(check):
    return {
        "id": check.get("id"),
        "kind": check.get("kind"),
        "anchor": check.get("anchor"),
        "recomputed": {},
        "comparisons": {},
        "arithmetic": [],
        "warnings": [],
        "verdict": "ok",
    }


def add_cmp(rec, name, recomputed, reported_value, is_p=False, alpha=0.05):
    verdict, tol = compare(recomputed, reported_value)
    entry = {
        "reported": reported_value,
        "recomputed": round(recomputed, 6),
        "tolerance": tol,
        "verdict": verdict,
    }
    if is_p:
        dec = p_decision(recomputed, reported_value, alpha)
        entry["decision"] = dec
        if dec == "decision_error":
            entry["verdict"] = "decision_error"
    rec["comparisons"][name] = entry
    if entry["verdict"] == "decision_error":
        rec["verdict"] = "decision_error"
    elif entry["verdict"] == "mismatch" and rec["verdict"] == "ok":
        rec["verdict"] = "mismatch"


def need(check, *fields):
    missing = [f for f in fields if check.get(f) is None]
    return missing


def cannot(rec, reason):
    rec["verdict"] = "cannot_recompute"
    rec["warnings"].append(reason)
    return rec


def check_t_test(check, alpha):
    rec = base_record(check)
    g1, g2 = check.get("group1"), check.get("group2")
    if not g1 or not g2:
        return cannot(rec, "group1/group2 summaries missing")
    m1, s1, n1 = g1["mean"], g1["sd"], g1["n"]
    m2, s2, n2 = g2["mean"], g2["sd"], g2["n"]
    equal_var = check.get("equal_var", True)
    if equal_var:
        sp2 = ((n1 - 1) * s1 ** 2 + (n2 - 1) * s2 ** 2) / (n1 + n2 - 2)
        se = math.sqrt(sp2 * (1.0 / n1 + 1.0 / n2))
        df = n1 + n2 - 2
        rec["arithmetic"].append(
            f"pooled variance = (({n1}-1)*{s1}^2 + ({n2}-1)*{s2}^2)/({n1}+{n2}-2) = {sp2:.4f}")
        rec["arithmetic"].append(
            f"SE = sqrt({sp2:.4f}*(1/{n1}+1/{n2})) = {se:.4f}; df = {n1}+{n2}-2 = {df}")
    else:
        v1, v2 = s1 ** 2 / n1, s2 ** 2 / n2
        se = math.sqrt(v1 + v2)
        df = (v1 + v2) ** 2 / (v1 ** 2 / (n1 - 1) + v2 ** 2 / (n2 - 1))
        rec["arithmetic"].append(
            f"Welch SE = sqrt({s1}^2/{n1} + {s2}^2/{n2}) = {se:.4f}; Welch df = {df:.2f}")
    t = (m1 - m2) / se
    p = t_p_two_sided(abs(t), df)
    rec["arithmetic"].append(f"t = ({m1} - {m2})/{se:.4f} = {t:.4f}; two-sided p = {p:.6f}")
    rec["recomputed"] = {"t": round(t, 6), "df": round(df, 4), "p": round(p, 6), "se": round(se, 6)}
    rep = check.get("reported", {})
    if "t" in rep:
        add_cmp(rec, "t", abs(t) if rep["t"] is not None and float(str(rep["t"]).lstrip("<>=")) >= 0 else t, rep["t"])
    if "df" in rep:
        add_cmp(rec, "df", df, rep["df"])
    if "p" in rep:
        add_cmp(rec, "p", p, rep["p"], is_p=True, alpha=alpha)
    return rec


def check_paired_t(check, alpha):
    rec = base_record(check)
    miss = need(check, "mean_diff", "sd_diff", "n")
    if miss:
        return cannot(rec, f"missing fields: {', '.join(miss)}")
    md, sd, n = check["mean_diff"], check["sd_diff"], check["n"]
    se = sd / math.sqrt(n)
    t = md / se
    df = n - 1
    p = t_p_two_sided(abs(t), df)
    rec["arithmetic"].append(
        f"t = {md}/({sd}/sqrt({n})) = {md}/{se:.4f} = {t:.4f}; df = {n}-1 = {df}; p = {p:.6f}")
    rec["recomputed"] = {"t": round(t, 6), "df": df, "p": round(p, 6)}
    rep = check.get("reported", {})
    if "t" in rep:
        add_cmp(rec, "t", abs(t), rep["t"])
    if "df" in rep:
        add_cmp(rec, "df", df, rep["df"])
    if "p" in rep:
        add_cmp(rec, "p", p, rep["p"], is_p=True, alpha=alpha)
    return rec


def check_chi_square(check, alpha):
    rec = base_record(check)
    table = check.get("table")
    if not table:
        return cannot(rec, "contingency table missing")
    rows, cols = len(table), len(table[0])
    row_tot = [sum(r) for r in table]
    col_tot = [sum(table[i][j] for i in range(rows)) for j in range(cols)]
    total = sum(row_tot)
    chi2 = 0.0
    min_expected = None
    for i in range(rows):
        for j in range(cols):
            e = row_tot[i] * col_tot[j] / total
            min_expected = e if min_expected is None else min(min_expected, e)
            chi2 += (table[i][j] - e) ** 2 / e
    df = (rows - 1) * (cols - 1)
    p = chi2_p(chi2, df)
    rec["arithmetic"].append(
        f"chi2 = sum (O-E)^2/E over {rows}x{cols} table (N={total}) = {chi2:.4f}; "
        f"df = ({rows}-1)*({cols}-1) = {df}; p = {p:.6f}")
    if min_expected is not None and min_expected < 5:
        rec["warnings"].append(
            f"smallest expected count = {min_expected:.2f} (< 5): chi-square approximation "
            "questionable; exact test (e.g. Fisher) expected — assumption finding, not a numeric mismatch")
    rec["recomputed"] = {"chi2": round(chi2, 6), "df": df, "p": round(p, 6),
                         "min_expected": round(min_expected, 4) if min_expected is not None else None}
    rep = check.get("reported", {})
    if "chi2" in rep:
        add_cmp(rec, "chi2", chi2, rep["chi2"])
    if "df" in rep:
        add_cmp(rec, "df", df, rep["df"])
    if "p" in rep:
        add_cmp(rec, "p", p, rep["p"], is_p=True, alpha=alpha)
    return rec


def check_percentage(check, alpha):
    rec = base_record(check)
    miss = need(check, "count", "total")
    if miss:
        return cannot(rec, f"missing fields: {', '.join(miss)}")
    pct = 100.0 * check["count"] / check["total"]
    rec["arithmetic"].append(f"pct = 100*{check['count']}/{check['total']} = {pct:.4f}%")
    rec["recomputed"] = {"pct": round(pct, 6)}
    rep = check.get("reported", {})
    if "pct" in rep:
        add_cmp(rec, "pct", pct, rep["pct"])
    return rec


def check_proportion_sum(check, alpha):
    rec = base_record(check)
    parts, total = check.get("parts"), check.get("total")
    if not parts or total is None:
        return cannot(rec, "parts/total missing")
    s = sum(p["count"] for p in parts)
    rec["arithmetic"].append(f"sum of part counts = {s}; reported total = {total}")
    rec["recomputed"] = {"sum_counts": s}
    add_cmp(rec, "sum_counts", float(s), total)
    for i, part in enumerate(parts):
        if "reported_pct" in part:
            pct = 100.0 * part["count"] / total
            rec["arithmetic"].append(
                f"part[{i}] pct = 100*{part['count']}/{total} = {pct:.4f}%")
            add_cmp(rec, f"part{i}_pct", pct, part["reported_pct"])
    return rec


def check_correlation(check, alpha):
    rec = base_record(check)
    miss = need(check, "r", "n")
    if miss:
        return cannot(rec, f"missing fields: {', '.join(miss)}")
    r, n = check["r"], check["n"]
    if abs(r) >= 1:
        return cannot(rec, "|r| >= 1: t undefined")
    t = r * math.sqrt(n - 2) / math.sqrt(1 - r * r)
    df = n - 2
    p = t_p_two_sided(abs(t), df)
    rec["arithmetic"].append(
        f"t = {r}*sqrt({n}-2)/sqrt(1-{r}^2) = {t:.4f}; df = {df}; p = {p:.6f}")
    rec["recomputed"] = {"t": round(t, 6), "df": df, "p": round(p, 6)}
    rep = check.get("reported", {})
    if "t" in rep:
        add_cmp(rec, "t", abs(t), rep["t"])
    if "df" in rep:
        add_cmp(rec, "df", df, rep["df"])
    if "p" in rep:
        add_cmp(rec, "p", p, rep["p"], is_p=True, alpha=alpha)
    return rec


def check_anova_df(check, alpha):
    rec = base_record(check)
    ns = check.get("group_ns")
    k = check.get("k") or (len(ns) if ns else None)
    n_total = check.get("n_total") or (sum(ns) if ns else None)
    if not k or not n_total:
        return cannot(rec, "k / n_total (or group_ns) missing")
    dfb, dfw = k - 1, n_total - k
    rec["arithmetic"].append(
        f"df_between = {k}-1 = {dfb}; df_within = {n_total}-{k} = {dfw}")
    rec["recomputed"] = {"df_between": dfb, "df_within": dfw}
    rep = check.get("reported", {})
    if "df_between" in rep:
        add_cmp(rec, "df_between", dfb, rep["df_between"])
    if "df_within" in rep:
        add_cmp(rec, "df_within", dfw, rep["df_within"])
    if "f" in rep and "p" in rep:
        _, fnum, _ = parse_reported(rep["f"])
        p = f_p(fnum, dfb, dfw)
        rec["arithmetic"].append(f"p from reported F={fnum} on ({dfb},{dfw}) df = {p:.6f}")
        rec["recomputed"]["p_from_f"] = round(p, 6)
        add_cmp(rec, "p", p, rep["p"], is_p=True, alpha=alpha)
    return rec


def check_ci_from_se(check, alpha):
    rec = base_record(check)
    miss = need(check, "estimate", "se")
    if miss:
        return cannot(rec, f"missing fields: {', '.join(miss)}")
    est, se = check["estimate"], check["se"]
    level = check.get("level", 0.95)
    df = check.get("df")
    if df:
        crit = t_quantile((1 + level) / 2, df)
        rec["arithmetic"].append(f"critical t({df}) at {level:.0%} = {crit:.4f}")
    else:
        crit = NormalDist().inv_cdf((1 + level) / 2)
        rec["arithmetic"].append(f"critical z at {level:.0%} = {crit:.4f}")
    lo, hi = est - crit * se, est + crit * se
    rec["arithmetic"].append(
        f"CI = {est} +/- {crit:.4f}*{se} = [{lo:.4f}, {hi:.4f}]")
    rec["recomputed"] = {"ci_low": round(lo, 6), "ci_high": round(hi, 6)}
    rep = check.get("reported", {})
    if "ci_low" in rep:
        add_cmp(rec, "ci_low", lo, rep["ci_low"])
    if "ci_high" in rep:
        add_cmp(rec, "ci_high", hi, rep["ci_high"])
    return rec


def check_mean_diff(check, alpha):
    rec = base_record(check)
    g1, g2 = check.get("group1"), check.get("group2")
    if not g1 or not g2:
        return cannot(rec, "group1/group2 summaries missing")
    m1, s1, n1 = g1["mean"], g1["sd"], g1["n"]
    m2, s2, n2 = g2["mean"], g2["sd"], g2["n"]
    v1, v2 = s1 ** 2 / n1, s2 ** 2 / n2
    se = math.sqrt(v1 + v2)
    df = (v1 + v2) ** 2 / (v1 ** 2 / (n1 - 1) + v2 ** 2 / (n2 - 1))
    diff = m1 - m2
    level = check.get("level", 0.95)
    crit = t_quantile((1 + level) / 2, df)
    lo, hi = diff - crit * se, diff + crit * se
    rec["arithmetic"].append(
        f"diff = {m1}-{m2} = {diff:.4f}; Welch SE = {se:.4f}, df = {df:.2f}; "
        f"{level:.0%} CI = {diff:.4f} +/- {crit:.4f}*{se:.4f} = [{lo:.4f}, {hi:.4f}]")
    rec["recomputed"] = {"diff": round(diff, 6), "ci_low": round(lo, 6),
                         "ci_high": round(hi, 6), "df": round(df, 4)}
    rep = check.get("reported", {})
    if "diff" in rep:
        add_cmp(rec, "diff", diff, rep["diff"])
    if "ci_low" in rep:
        add_cmp(rec, "ci_low", lo, rep["ci_low"])
    if "ci_high" in rep:
        add_cmp(rec, "ci_high", hi, rep["ci_high"])
    return rec


def check_p_ci_coherence(check, alpha):
    rec = base_record(check)
    rep = check.get("reported", {})
    if "p" not in rep or "ci_low" not in rep or "ci_high" not in rep:
        return cannot(rec, "reported p / ci_low / ci_high required")
    null = check.get("null", 0.0)
    _, lo, _ = parse_reported(rep["ci_low"])
    _, hi, _ = parse_reported(rep["ci_high"])
    excludes_null = hi < null or lo > null
    kind, pnum, _ = parse_reported(rep["p"])
    if kind == "exact":
        sig = pnum < alpha
    elif kind == "lt":
        sig = pnum <= alpha
    else:
        sig = False
    rec["arithmetic"].append(
        f"CI [{lo}, {hi}] {'excludes' if excludes_null else 'includes'} null {null}; "
        f"reported p {rep['p']} is {'significant' if sig else 'not significant'} at alpha={alpha}")
    rec["recomputed"] = {"ci_excludes_null": excludes_null, "p_significant": sig}
    coherent = excludes_null == sig
    rec["comparisons"]["coherence"] = {
        "reported": f"p={rep['p']}, CI=[{lo}, {hi}]",
        "verdict": "ok" if coherent else "mismatch",
    }
    if not coherent:
        rec["verdict"] = "mismatch"
        rec["warnings"].append(
            "p-value and CI tell different significance stories at the stated alpha "
            "(same test/level assumed; if CI and p come from different methods, "
            "the manuscript must say so)")
    return rec


DISPATCH = {
    "t_test": check_t_test,
    "paired_t": check_paired_t,
    "chi_square": check_chi_square,
    "percentage": check_percentage,
    "proportion_sum": check_proportion_sum,
    "correlation": check_correlation,
    "anova_df": check_anova_df,
    "ci_from_se": check_ci_from_se,
    "mean_diff": check_mean_diff,
    "p_ci_coherence": check_p_ci_coherence,
}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("input", help="JSON file of reported statistics")
    ap.add_argument("--alpha", type=float, default=0.05)
    ap.add_argument("--json", help="also write JSON output to this path")
    args = ap.parse_args(argv)

    try:
        with open(args.input, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, json.JSONDecodeError) as exc:
        print(json.dumps({"error": f"cannot read input: {exc}"}))
        return 2

    records = []
    for check in data.get("checks", []):
        fn = DISPATCH.get(check.get("kind"))
        if fn is None:
            rec = base_record(check)
            rec["verdict"] = "cannot_recompute"
            rec["warnings"].append(f"unknown kind: {check.get('kind')}")
            records.append(rec)
            continue
        try:
            records.append(fn(check, args.alpha))
        except (KeyError, TypeError, ValueError, ZeroDivisionError) as exc:
            rec = base_record(check)
            rec["verdict"] = "cannot_recompute"
            rec["warnings"].append(f"input error: {exc}")
            records.append(rec)

    summary = {
        "checks_run": len(records),
        "ok": sum(1 for r in records if r["verdict"] == "ok"),
        "mismatch": sum(1 for r in records if r["verdict"] == "mismatch"),
        "decision_error": sum(1 for r in records if r["verdict"] == "decision_error"),
        "cannot_recompute": sum(1 for r in records if r["verdict"] == "cannot_recompute"),
    }
    out = {
        "case_label": data.get("case_label"),
        "alpha": args.alpha,
        "tolerance_rule": "value matches when recomputed rounds to reported at reported decimals",
        "summary": summary,
        "checks": records,
        "pass": summary["mismatch"] == 0 and summary["decision_error"] == 0,
    }
    text = json.dumps(out, ensure_ascii=False, indent=2)
    print(text)
    if args.json:
        with open(args.json, "w", encoding="utf-8") as fh:
            fh.write(text + "\n")
    return 0 if out["pass"] else 1


if __name__ == "__main__":
    sys.exit(main())
