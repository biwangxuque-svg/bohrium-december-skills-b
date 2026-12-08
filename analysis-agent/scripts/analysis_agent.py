#!/usr/bin/env python3
"""Checkpointed multi-step data-analysis agent driver (stdlib only).

v2: case-driven. Reads /input/case.json (case_id + output_contract),
inventories the actual input materials (CSV/TSV/SQLite/JSON), builds an
explicit step plan from the data profile and the task text, executes it
step by step with checkpoints, and writes a contract-complete
result.json plus auditable artifacts under the output directory.

Subcommands:
  init    Write a provisional contract-complete result.json immediately
          (case_id + every output_contract field present, status partial),
          so even a later crash leaves an honest partial deliverable.
  run     Full pipeline: inventory -> profile -> clean -> describe ->
          group comparisons -> correlations -> regression -> charts ->
          report -> contract fill -> self-check. A failed step degrades
          with a reason code; it never aborts the whole chain.
  fill    Re-run contract filling (merges /app/work/manual_mappings.json
          if present) without recomputing the analysis.
  verify  Independently re-check the delivered output directory:
          contract completeness, conservation accounting, headline
          statistics recomputed from the delivered cleaned tables,
          report/conclusion consistency. Exit 0 = PASS, 1 = FAIL.

Exit codes: 0 = deliverable written (complete or honest partial);
2 = output directory not writable (nothing could be delivered).
"""

import argparse
import csv
import hashlib
import json
import math
import os
import re
import sqlite3
import sys
import time

MISSING_TOKENS = {"", "na", "n/a", "null", "none", "nan", "-999", "未检测"}

# Closed reason-code set for row/value exclusions and flags.
REASON_CODES = {
    "DUP_EXACT": "exact duplicate row removed",
    "ROW_UNPARSEABLE": "row could not be parsed into the table schema",
    "MISSING_VALUE": "value missing under the declared missing-token set",
    "TYPE_COERCE_FAIL": "value present but not coercible to the column type",
    "OUTLIER_IQR_FLAG": "value outside 1.5*IQR fences (flagged, kept)",
    "STEP_EXCEPTION": "analysis step raised; degraded with diagnosis",
    "INSUFFICIENT_N": "too few observations for the requested statistic",
    "ZERO_VARIANCE": "column has zero variance; statistic not computable",
    "NO_TARGET": "no regression target identifiable from task/columns",
    "SINGULAR_DESIGN": "regression design matrix singular; degraded",
}


# ---------------------------------------------------------------- utilities

def is_missing(v):
    if v is None:
        return True
    if isinstance(v, float) and math.isnan(v):
        return True
    return str(v).strip().lower() in MISSING_TOKENS


def to_float(v):
    if is_missing(v):
        return None
    try:
        return float(str(v).strip())
    except (ValueError, TypeError):
        return None


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def write_json(path, obj):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)


def read_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def r6(x):
    return round(x, 6) if isinstance(x, float) else x


# ---------------------------------------------------------------- statistics

def mean(vals):
    return sum(vals) / len(vals)


def variance(vals, sample=True):
    n = len(vals)
    if n < 2:
        return 0.0
    m = mean(vals)
    return sum((v - m) ** 2 for v in vals) / (n - 1 if sample else n)


def quantile(sorted_vals, q):
    n = len(sorted_vals)
    if n == 1:
        return sorted_vals[0]
    pos = q * (n - 1)
    lo = int(math.floor(pos))
    hi = min(lo + 1, n - 1)
    frac = pos - lo
    return sorted_vals[lo] * (1 - frac) + sorted_vals[hi] * frac


def skewness(vals):
    n = len(vals)
    if n < 3:
        return None
    m = mean(vals)
    var = variance(vals, sample=False)
    if var == 0:
        return 0.0
    return (sum((v - m) ** 3 for v in vals) / n) / (var ** 1.5)


def excess_kurtosis(vals):
    n = len(vals)
    if n < 4:
        return None
    m = mean(vals)
    var = variance(vals, sample=False)
    if var == 0:
        return 0.0
    return (sum((v - m) ** 4 for v in vals) / n) / (var ** 2) - 3.0


def norm_cdf(z):
    return 0.5 * (1.0 + math.erf(z / math.sqrt(2.0)))


def norm_ppf(p):
    # Acklam's approximation to the inverse normal CDF.
    a = [-3.969683028665376e+01, 2.209460984245205e+02, -2.759285984469534e+02,
         1.383577518672690e+02, -3.066479806614716e+01, 2.506628277459239e+00]
    b = [-5.447609879822406e+01, 1.615858368580409e+02, -1.556989798598866e+02,
         6.680131188771972e+01, -1.328068155288572e+01]
    c = [-7.784894002430293e-03, -3.223964580411365e-01, -2.400758277161838e+00,
         -2.549732539343734e+00, 4.374664141464968e+00, 2.938163982698783e+00]
    d = [7.784695709041462e-03, 3.224671290700398e-01, 2.445134137142996e+00,
         3.754408661907416e+00]
    plow, phigh = 0.02425, 1 - 0.02425
    if p < plow:
        q = math.sqrt(-2 * math.log(p))
        return (((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q + c[5]) / \
               ((((d[0] * q + d[1]) * q + d[2]) * q + d[3]) * q + 1)
    if p > phigh:
        q = math.sqrt(-2 * math.log(1 - p))
        return -(((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q + c[5]) / \
                ((((d[0] * q + d[1]) * q + d[2]) * q + d[3]) * q + 1)
    q = p - 0.5
    r = q * q
    return (((((a[0] * r + a[1]) * r + a[2]) * r + a[3]) * r + a[4]) * r + a[5]) * q / \
           (((((b[0] * r + b[1]) * r + b[2]) * r + b[3]) * r + b[4]) * r + 1)


def _betacf(a, b, x):
    MAXIT, EPS, FPMIN = 200, 3e-12, 1e-300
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
    """Regularized incomplete beta I_x(a,b)."""
    if x <= 0:
        return 0.0
    if x >= 1:
        return 1.0
    bt = math.exp(math.lgamma(a + b) - math.lgamma(a) - math.lgamma(b)
                  + a * math.log(x) + b * math.log(1 - x))
    if x < (a + 1) / (a + b + 2):
        return bt * _betacf(a, b, x) / a
    return 1 - bt * _betacf(b, a, 1 - x) / b


def t_cdf(t, df):
    x = df / (df + t * t)
    ib = betainc(df / 2.0, 0.5, x)
    return 1 - 0.5 * ib if t >= 0 else 0.5 * ib


def t_ppf(p, df):
    lo, hi = -100.0, 100.0
    for _ in range(200):
        mid = (lo + hi) / 2
        if t_cdf(mid, df) < p:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2


def f_cdf(f, d1, d2):
    if f <= 0:
        return 0.0
    return betainc(d1 / 2.0, d2 / 2.0, d1 * f / (d1 * f + d2))


def gammainc_reg(a, x):
    """Regularized lower incomplete gamma P(a,x)."""
    if x <= 0:
        return 0.0
    if x < a + 1:
        ap, s, delta = a, 1.0 / a, 1.0 / a
        for _ in range(500):
            ap += 1
            delta *= x / ap
            s += delta
            if abs(delta) < abs(s) * 1e-12:
                break
        return s * math.exp(-x + a * math.log(x) - math.lgamma(a))
    # continued fraction for Q
    FPMIN = 1e-300
    b = x + 1 - a
    c = 1.0 / FPMIN
    d = 1.0 / b
    h = d
    for i in range(1, 500):
        an = -i * (i - a)
        b += 2
        d = an * d + b
        if abs(d) < FPMIN:
            d = FPMIN
        c = b + an / c
        if abs(c) < FPMIN:
            c = FPMIN
        d = 1.0 / d
        delta = d * c
        h *= delta
        if abs(delta - 1.0) < 1e-12:
            break
    q = math.exp(-x + a * math.log(x) - math.lgamma(a)) * h
    return 1 - q


def chi2_cdf(x, df):
    return gammainc_reg(df / 2.0, x / 2.0)


def ranks(vals):
    """Average ranks (1-based) with tie handling; returns (ranks, tie_sizes)."""
    order = sorted(range(len(vals)), key=lambda i: vals[i])
    out = [0.0] * len(vals)
    ties = []
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and vals[order[j + 1]] == vals[order[i]]:
            j += 1
        avg = (i + j) / 2 + 1
        for k in range(i, j + 1):
            out[order[k]] = avg
        if j > i:
            ties.append(j - i + 1)
        i = j + 1
    return out, ties


def describe_values(vals):
    svals = sorted(vals)
    n = len(svals)
    m = mean(svals)
    sd = math.sqrt(variance(svals)) if n > 1 else 0.0
    q1, med, q3 = quantile(svals, 0.25), quantile(svals, 0.5), quantile(svals, 0.75)
    se = sd / math.sqrt(n) if n > 1 else None
    ci = None
    if se is not None and n > 1:
        tcrit = t_ppf(0.975, n - 1)
        ci = [r6(m - tcrit * se), r6(m + tcrit * se)]
    return {
        "n": n, "mean": r6(m), "sd": r6(sd), "se": r6(se) if se is not None else None,
        "mean_ci95": ci, "min": svals[0], "q1": r6(q1), "median": r6(med),
        "q3": r6(q3), "iqr": r6(q3 - q1), "max": svals[-1],
        "skewness": r6(skewness(svals)) if skewness(svals) is not None else None,
        "excess_kurtosis": r6(excess_kurtosis(svals)) if excess_kurtosis(svals) is not None else None,
    }


def jarque_bera(vals):
    n = len(vals)
    if n < 8:
        return None
    sk = skewness(vals)
    ku = excess_kurtosis(vals)
    if sk is None or ku is None:
        return None
    jb = n / 6.0 * (sk ** 2 + ku ** 2 / 4.0)
    return {"jb": r6(jb), "p": r6(1 - chi2_cdf(jb, 2))}


def approx_normal(vals):
    """Declared heuristic for method choice (not a proof of normality)."""
    if variance(vals, sample=False) == 0:
        return False  # degenerate/constant: rank-based methods are safer
    sk = skewness(vals)
    ku = excess_kurtosis(vals)
    if sk is None:
        return False
    if abs(sk) > 1.0:
        return False
    if ku is not None and abs(ku) > 2.0:
        return False
    return True


def welch_t(a, b):
    na, nb = len(a), len(b)
    ma, mb = mean(a), mean(b)
    va, vb = variance(a), variance(b)
    se = math.sqrt(va / na + vb / nb)
    if se == 0:
        return None
    t = (ma - mb) / se
    df = (va / na + vb / nb) ** 2 / ((va / na) ** 2 / (na - 1) + (vb / nb) ** 2 / (nb - 1))
    p = 2 * (1 - t_cdf(abs(t), df))
    tcrit = t_ppf(0.975, df)
    pooled = math.sqrt(((na - 1) * va + (nb - 1) * vb) / (na + nb - 2))
    d = (ma - mb) / pooled if pooled else None
    g = d * (1 - 3 / (4 * (na + nb) - 9)) if d is not None else None
    return {
        "method": "Welch two-sample t-test", "statistic": r6(t), "df": r6(df),
        "p": r6(p), "mean_diff": r6(ma - mb),
        "mean_diff_ci95": [r6(ma - mb - tcrit * se), r6(ma - mb + tcrit * se)],
        "cohens_d": r6(d) if d is not None else None,
        "hedges_g": r6(g) if g is not None else None,
    }


def mann_whitney(a, b):
    na, nb = len(a), len(b)
    allv = list(a) + list(b)
    rk, ties = ranks(allv)
    ra = sum(rk[:na])
    u_a = ra - na * (na + 1) / 2
    u_b = na * nb - u_a
    mu = na * nb / 2
    n = na + nb
    tie_term = sum(t ** 3 - t for t in ties)
    var_u = na * nb / 12 * ((n + 1) - tie_term / (n * (n - 1))) if n > 1 else 0
    if var_u <= 0:
        return None
    z = (u_a - mu) / math.sqrt(var_u)
    p = 2 * (1 - norm_cdf(abs(z)))
    # Hodges-Lehmann estimate: median of pairwise differences a-b.
    diffs = sorted(x - y for x in a for y in b)
    hl = quantile(diffs, 0.5)
    # CI via normal-approx rank quantiles of the pairwise differences.
    k = int(round(mu - norm_ppf(0.975) * math.sqrt(var_u)))
    k = max(0, min(k, len(diffs) - 1))
    ci = [r6(diffs[k]), r6(diffs[len(diffs) - 1 - k])]
    r_rb = 1 - 2 * u_b / (na * nb)  # positive when a tends to exceed b
    return {
        "method": "Mann-Whitney U test (normal approx., tie-corrected)",
        "statistic_U": r6(u_a), "z": r6(z), "p": r6(p),
        "hl_median_diff": r6(hl), "hl_ci95": ci,
        "rank_biserial_r": r6(r_rb),
    }


def anova_oneway(groups):
    k = len(groups)
    allv = [v for g in groups for v in g]
    n = len(allv)
    grand = mean(allv)
    ss_between = sum(len(g) * (mean(g) - grand) ** 2 for g in groups)
    ss_within = sum(sum((v - mean(g)) ** 2 for v in g) for g in groups)
    ss_total = ss_between + ss_within
    df1, df2 = k - 1, n - k
    if df2 <= 0 or ss_within == 0:
        return None
    f = (ss_between / df1) / (ss_within / df2)
    p = 1 - f_cdf(f, df1, df2)
    eta2 = ss_between / ss_total if ss_total else None
    return {
        "method": "One-way ANOVA", "statistic_F": r6(f), "df": [df1, df2],
        "p": r6(p), "eta_squared": r6(eta2) if eta2 is not None else None,
    }


def kruskal(groups):
    k = len(groups)
    allv = [v for g in groups for v in g]
    n = len(allv)
    rk, ties = ranks(allv)
    idx = 0
    h = 0.0
    for g in groups:
        rg = sum(rk[idx:idx + len(g)])
        h += rg ** 2 / len(g)
        idx += len(g)
    h = 12 / (n * (n + 1)) * h - 3 * (n + 1)
    tie_term = sum(t ** 3 - t for t in ties)
    denom = 1 - tie_term / (n ** 3 - n) if n > 1 else 1
    if denom > 0:
        h = h / denom
    p = 1 - chi2_cdf(h, k - 1)
    eps2 = (h - k + 1) / (n - k) if n > k else None
    return {
        "method": "Kruskal-Wallis H test (tie-corrected)",
        "statistic_H": r6(h), "df": k - 1, "p": r6(p),
        "epsilon_squared": r6(eps2) if eps2 is not None else None,
    }


def chi_square(table):
    """table: list of rows (counts). Returns chi2 result or Fisher for 2x2 small."""
    r = len(table)
    c = len(table[0])
    row_tot = [sum(row) for row in table]
    col_tot = [sum(table[i][j] for i in range(r)) for j in range(c)]
    n = sum(row_tot)
    expected = [[row_tot[i] * col_tot[j] / n for j in range(c)] for i in range(r)]
    min_exp = min(min(row) for row in expected)
    if r == 2 and c == 2 and min_exp < 5:
        return fisher_exact_2x2(table)
    chi2 = sum((table[i][j] - expected[i][j]) ** 2 / expected[i][j]
               for i in range(r) for j in range(c) if expected[i][j] > 0)
    df = (r - 1) * (c - 1)
    p = 1 - chi2_cdf(chi2, df)
    v = math.sqrt(chi2 / (n * min(r - 1, c - 1))) if n and min(r, c) > 1 else None
    return {
        "method": "Chi-square test of independence", "statistic_chi2": r6(chi2),
        "df": df, "p": r6(p), "cramers_v": r6(v) if v is not None else None,
        "min_expected": r6(min_exp),
        "expected_below_5": bool(min_exp < 5),
    }


def fisher_exact_2x2(table):
    (a, b), (c, d) = table
    n = a + b + c + d
    r1, c1 = a + b, a + c

    def hyper(x):
        return (math.comb(c1, x) * math.comb(n - c1, r1 - x)) / math.comb(n, r1)

    p_obs = hyper(a)
    lo = max(0, r1 - (n - c1))
    hi = min(r1, c1)
    p = sum(hyper(x) for x in range(lo, hi + 1) if hyper(x) <= p_obs * (1 + 1e-9))
    odds = (a * d) / (b * c) if b * c else None
    return {
        "method": "Fisher exact test (2x2, small expected counts)",
        "p": r6(min(p, 1.0)), "odds_ratio": r6(odds) if odds is not None else None,
    }


def pearson(pairs):
    n = len(pairs)
    xs = [p[0] for p in pairs]
    ys = [p[1] for p in pairs]
    mx, my = mean(xs), mean(ys)
    sxy = sum((x - mx) * (y - my) for x, y in pairs)
    sxx = sum((x - mx) ** 2 for x in xs)
    syy = sum((y - my) ** 2 for y in ys)
    if sxx == 0 or syy == 0:
        return None
    r = sxy / math.sqrt(sxx * syy)
    r = max(-0.999999, min(0.999999, r))
    t = r * math.sqrt((n - 2) / (1 - r * r))
    p = 2 * (1 - t_cdf(abs(t), n - 2))
    z = 0.5 * math.log((1 + r) / (1 - r))
    se = 1 / math.sqrt(n - 3) if n > 3 else None
    ci = None
    if se:
        zc = norm_ppf(0.975)
        lo, hi = z - zc * se, z + zc * se
        ci = [r6((math.exp(2 * lo) - 1) / (math.exp(2 * lo) + 1)),
              r6((math.exp(2 * hi) - 1) / (math.exp(2 * hi) + 1))]
    return {"r": r6(r), "p": r6(p), "ci95": ci, "n": n}


def spearman(pairs):
    xs = [p[0] for p in pairs]
    ys = [p[1] for p in pairs]
    rx, _ = ranks(xs)
    ry, _ = ranks(ys)
    res = pearson(list(zip(rx, ry)))
    if res is None:
        return None
    res = dict(res)
    res["rho"] = res.pop("r")
    res["method"] = "Spearman rank correlation (t approximation)"
    return res


def ols(X, y, names):
    """Ordinary least squares via normal equations + Gauss-Jordan inverse.
    X: list of predictor columns (each a list of floats). Returns dict or None."""
    n = len(y)
    p = len(X) + 1  # + intercept
    if n <= p + 1:
        return None
    cols = [[1.0] * n] + X
    # XtX and XtY
    xtx = [[sum(cols[i][k] * cols[j][k] for k in range(n)) for j in range(p)] for i in range(p)]
    xty = [sum(cols[i][k] * y[k] for k in range(n)) for i in range(p)]
    # Gauss-Jordan inverse
    aug = [row[:] + [1.0 if i == j else 0.0 for j in range(p)] for i, row in enumerate(xtx)]
    for col in range(p):
        piv = max(range(col, p), key=lambda rr: abs(aug[rr][col]))
        if abs(aug[piv][col]) < 1e-12:
            return None
        aug[col], aug[piv] = aug[piv], aug[col]
        pv = aug[col][col]
        aug[col] = [v / pv for v in aug[col]]
        for rr in range(p):
            if rr != col and aug[rr][col] != 0:
                factor = aug[rr][col]
                aug[rr] = [a - factor * b for a, b in zip(aug[rr], aug[col])]
    inv = [row[p:] for row in aug]
    beta = [sum(inv[i][j] * xty[j] for j in range(p)) for i in range(p)]
    yhat = [sum(beta[j] * cols[j][k] for j in range(p)) for k in range(n)]
    resid = [y[k] - yhat[k] for k in range(n)]
    ss_res = sum(e * e for e in resid)
    ym = mean(y)
    ss_tot = sum((v - ym) ** 2 for v in y)
    df = n - p
    if df <= 0 or ss_tot == 0:
        return None
    mse = ss_res / df
    r2 = 1 - ss_res / ss_tot
    adj_r2 = 1 - (1 - r2) * (n - 1) / df
    tcrit = t_ppf(0.975, df)
    terms = []
    labels = ["(intercept)"] + names
    for j in range(p):
        se = math.sqrt(max(inv[j][j], 0) * mse)
        t = beta[j] / se if se > 0 else None
        pv = 2 * (1 - t_cdf(abs(t), df)) if t is not None else None
        terms.append({
            "term": labels[j], "coef": r6(beta[j]),
            "se": r6(se), "t": r6(t) if t is not None else None,
            "p": r6(pv) if pv is not None else None,
            "ci95": [r6(beta[j] - tcrit * se), r6(beta[j] + tcrit * se)],
        })
    rmse = math.sqrt(mse)
    std_resid = [e / rmse for e in resid] if rmse > 0 else []
    return {
        "n": n, "r_squared": r6(r2), "adj_r_squared": r6(adj_r2),
        "rmse": r6(rmse), "residual_df": df, "terms": terms,
        "residual_skewness": r6(skewness(resid)) if skewness(resid) is not None else None,
        "max_abs_std_residual": r6(max(abs(v) for v in std_resid)) if std_resid else None,
    }


# ---------------------------------------------------------------- case input

def load_case(case_path):
    """Return (case_id, contract_fields, raw_case, error). Defensive about shape."""
    if not case_path or not os.path.exists(case_path):
        return None, [], None, f"case file not found: {case_path}"
    try:
        raw = read_json(case_path)
    except Exception as e:
        return None, [], None, f"case file unreadable: {type(e).__name__}: {e}"
    case_id = None
    for key in ("case_id", "caseId", "id", "case"):
        v = raw.get(key)
        if isinstance(v, (str, int)):
            case_id = str(v)
            break
        if isinstance(v, dict) and isinstance(v.get("id"), (str, int)):
            case_id = str(v["id"])
            break
    contract = None
    for key in ("output_contract", "outputContract", "contract", "required_outputs",
                "outputs", "output_fields"):
        if key in raw:
            contract = raw[key]
            break
    fields = []
    if isinstance(contract, dict):
        # dict of field -> spec, or nested {"fields": [...]}
        inner = contract.get("fields") or contract.get("required")
        if isinstance(inner, list):
            contract = inner
        else:
            fields = [str(k) for k in contract.keys()]
            contract = None
    if isinstance(contract, list):
        for item in contract:
            if isinstance(item, str):
                fields.append(item)
            elif isinstance(item, dict):
                for k in ("name", "field", "key", "id"):
                    if isinstance(item.get(k), str):
                        fields.append(item[k])
                        break
    # de-dup, preserve order
    seen, out = set(), []
    for f in fields:
        if f not in seen:
            seen.add(f)
            out.append(f)
    return case_id, out, raw, None


def read_task_text(input_dir, case_raw):
    candidates = []
    if input_dir:
        for name in ("task.md", "task.txt", "prompt.md", "instructions.md"):
            p = os.path.join(input_dir, name)
            if os.path.exists(p):
                candidates.append(p)
    text = ""
    for p in candidates:
        try:
            with open(p, encoding="utf-8", errors="replace") as f:
                text += f.read() + "\n"
        except OSError:
            pass
    if case_raw:
        for key in ("task", "prompt", "description", "instructions", "question"):
            v = case_raw.get(key)
            if isinstance(v, str):
                text += v + "\n"
    return text


# ---------------------------------------------------------------- inventory

DATA_EXTS = {".csv", ".tsv", ".db", ".sqlite", ".sqlite3", ".json"}
DOC_EXTS = {".md", ".txt", ".yaml", ".yml"}


def inventory(input_dir, work_dir):
    """Find data files; extract SQLite tables to CSV under work_dir/extracted."""
    files = []
    tables = {}   # name -> {path, source, rows(list of dict), columns}
    schemas = {}
    if not input_dir or not os.path.isdir(input_dir):
        return files, tables, schemas, f"input dir not found: {input_dir}"
    found = []
    for root, _dirs, names in os.walk(input_dir):
        for name in sorted(names):
            found.append(os.path.join(root, name))
    extract_dir = os.path.join(work_dir, "extracted")
    for path in found:
        ext = os.path.splitext(path)[1].lower()
        rel = os.path.relpath(path, input_dir)
        try:
            rec = {"path": rel, "size": os.path.getsize(path), "sha256": sha256_file(path)}
        except OSError as e:
            files.append({"path": rel, "error": str(e)})
            continue
        files.append(rec)
        if ext in (".csv", ".tsv"):
            delim = "\t" if ext == ".tsv" else None
            try:
                rows, cols = read_delimited(path, delim)
                tname = unique_name(os.path.splitext(os.path.basename(path))[0], tables)
                tables[tname] = {"path": rel, "source": "delimited", "rows": rows, "columns": cols}
                rec["table"] = tname
                rec["rows"] = len(rows)
            except Exception as e:
                rec["error"] = f"{type(e).__name__}: {e}"
        elif ext in (".db", ".sqlite", ".sqlite3"):
            try:
                db_tables, schema = extract_sqlite(path, extract_dir)
                schemas[rel] = schema
                for tname, rows in db_tables.items():
                    name = unique_name(tname, tables)
                    cols = list(rows[0].keys()) if rows else schema.get(tname, {}).get("columns", [])
                    tables[name] = {"path": rel, "source": f"sqlite:{tname}", "rows": rows, "columns": cols}
                rec["tables"] = sorted(db_tables.keys())
            except Exception as e:
                rec["error"] = f"{type(e).__name__}: {e}"
        elif ext == ".json" and os.path.basename(path) not in ("case.json",):
            try:
                data = read_json(path)
                rows = json_to_rows(data)
                if rows is not None:
                    tname = unique_name(os.path.splitext(os.path.basename(path))[0], tables)
                    cols = []
                    for r in rows:
                        for k in r.keys():
                            if k not in cols:
                                cols.append(k)
                    tables[tname] = {"path": rel, "source": "json", "rows": rows, "columns": cols}
                    rec["table"] = tname
                    rec["rows"] = len(rows)
            except Exception as e:
                rec["error"] = f"{type(e).__name__}: {e}"
    return files, tables, schemas, None


def unique_name(base, existing):
    name = re.sub(r"[^A-Za-z0-9_.-]+", "_", base) or "table"
    if name not in existing:
        return name
    i = 2
    while f"{name}_{i}" in existing:
        i += 1
    return f"{name}_{i}"


def read_delimited(path, delim=None):
    with open(path, newline="", encoding="utf-8-sig", errors="replace") as f:
        sample = f.read(8192)
        f.seek(0)
        if delim is None:
            try:
                delim = csv.Sniffer().sniff(sample, delimiters=",\t;|").delimiter
            except csv.Error:
                delim = ","
        reader = csv.DictReader(f, delimiter=delim)
        cols = list(reader.fieldnames or [])
        rows = []
        for row in reader:
            rows.append({k: ("" if v is None else v) for k, v in row.items() if k is not None})
    return rows, cols


def extract_sqlite(path, extract_dir):
    os.makedirs(extract_dir, exist_ok=True)
    con = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    schema = {}
    tables = {}
    cur = con.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")
    for (tname,) in cur.fetchall():
        cols = [r[1] for r in con.execute(f"PRAGMA table_info('{tname}')").fetchall()]
        count = con.execute(f"SELECT COUNT(*) FROM '{tname}'").fetchone()[0]
        schema[tname] = {"columns": cols, "row_count": count}
        rows = [dict(r) for r in con.execute(f"SELECT * FROM '{tname}'").fetchall()]
        rows = [{k: ("" if v is None else v) for k, v in r.items()} for r in rows]
        tables[tname] = rows
        out_csv = os.path.join(extract_dir, f"{tname}.csv")
        with open(out_csv, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=cols)
            w.writeheader()
            w.writerows(rows)
    con.close()
    return tables, schema


def json_to_rows(data):
    if isinstance(data, list) and data and all(isinstance(x, dict) for x in data):
        return [{k: ("" if v is None else v) for k, v in x.items()} for x in data]
    if isinstance(data, dict):
        for key in ("rows", "data", "records", "items"):
            v = data.get(key)
            if isinstance(v, list) and v and all(isinstance(x, dict) for x in v):
                return [{k: ("" if val is None else val) for k, val in x.items()} for x in v]
    return None


# ---------------------------------------------------------------- profile/clean

def profile_table(name, table):
    rows, cols = table["rows"], table["columns"]
    col_info = {}
    for col in cols:
        vals = [r.get(col) for r in rows]
        missing = sum(1 for v in vals if is_missing(v))
        numeric = [to_float(v) for v in vals]
        numeric = [v for v in numeric if v is not None]
        non_missing = len(vals) - missing
        is_num = non_missing > 0 and len(numeric) >= 0.9 * non_missing
        distinct = sorted({str(v) for v in vals if not is_missing(v)})
        info = {
            "type": "numeric" if is_num else "categorical",
            "n": len(vals), "missing": missing,
            "missing_rate": r6(missing / len(vals)) if vals else None,
            "distinct": len(distinct),
        }
        if is_num and numeric:
            d = describe_values(numeric)
            info.update({k: d[k] for k in ("mean", "sd", "min", "median", "max", "skewness")})
            info["type_coerce_fail"] = non_missing - len(numeric)
        else:
            info["levels"] = distinct[:20]
            info["levels_truncated"] = len(distinct) > 20
        col_info[col] = info
    return {"table": name, "rows": len(rows), "columns": cols, "column_info": col_info}


def clean_table(name, table):
    """Remove exact duplicate rows; flag outliers; return cleaned rows + accounting."""
    rows, cols = table["rows"], table["columns"]
    seen = set()
    kept = []
    exclusions = []
    for i, r in enumerate(rows):
        key = json.dumps([str(r.get(c, "")) for c in cols], ensure_ascii=False)
        if key in seen:
            exclusions.append({"row_index": i, "code": "DUP_EXACT",
                               "detail": "row identical to an earlier row on all columns"})
            continue
        seen.add(key)
        kept.append(dict(r))
    # outlier flags on numeric columns (kept, flagged)
    flags = []
    numeric_cols = []
    for col in cols:
        vals = [(i, to_float(r.get(col))) for i, r in enumerate(kept)]
        nums = [v for _, v in vals if v is not None]
        non_missing = sum(1 for r in kept if not is_missing(r.get(col)))
        if nums and non_missing and len(nums) >= 0.9 * non_missing and len(nums) >= 4:
            numeric_cols.append(col)
            svals = sorted(nums)
            q1, q3 = quantile(svals, 0.25), quantile(svals, 0.75)
            iqr = q3 - q1
            lo, hi = q1 - 1.5 * iqr, q3 + 1.5 * iqr
            for i, v in vals:
                if v is not None and (v < lo or v > hi):
                    flags.append({"row_index_in_cleaned": i, "column": col, "value": v,
                                  "code": "OUTLIER_IQR_FLAG",
                                  "fences": [r6(lo), r6(hi)]})
    accounting = {
        "rows_in": len(rows), "rows_cleaned": len(kept),
        "excluded_by_code": {code: sum(1 for e in exclusions if e["code"] == code)
                             for code in {e["code"] for e in exclusions}},
        "conservation": f"{len(rows)} = {len(kept)} + {len(exclusions)}",
        "conservation_holds": len(rows) == len(kept) + len(exclusions),
    }
    return kept, exclusions, flags, accounting, numeric_cols


def numeric_values(rows, col):
    return [v for v in (to_float(r.get(col)) for r in rows) if v is not None]


def group_values(rows, group_col, value_col):
    groups = {}
    for r in rows:
        g = r.get(group_col)
        if is_missing(g):
            continue
        v = to_float(r.get(value_col))
        if v is None:
            continue
        groups.setdefault(str(g), []).append(v)
    return groups


# ---------------------------------------------------------------- analyses

def analyze_describe(rows, numeric_cols, cat_cols):
    out = {}
    for col in numeric_cols:
        vals = numeric_values(rows, col)
        missing = sum(1 for r in rows if is_missing(r.get(col)))
        if len(vals) < 1:
            out[col] = {"n": 0, "missing": missing, "code": "INSUFFICIENT_N"}
            continue
        d = describe_values(vals)
        d["missing"] = missing
        d["jarque_bera"] = jarque_bera(vals)
        d["approx_normal_heuristic"] = approx_normal(vals)
        out[col] = d
    cats = {}
    for col in cat_cols:
        counts = {}
        for r in rows:
            v = r.get(col)
            if is_missing(v):
                continue
            counts[str(v)] = counts.get(str(v), 0) + 1
        cats[col] = {"counts": dict(sorted(counts.items())),
                     "missing": sum(1 for r in rows if is_missing(r.get(col)))}
    return {"numeric": out, "categorical": cats}


def choose_two_group(a, b):
    """Declared method-selection rule; returns (result, decision_record)."""
    na, nb = len(a), len(b)
    if na < 3 or nb < 3:
        return None, {"code": "INSUFFICIENT_N",
                      "detail": f"group sizes {na}/{nb}; need >=3 per group"}
    if variance(a) == 0 and variance(b) == 0:
        return None, {"code": "ZERO_VARIANCE", "detail": "both groups constant"}
    normal = approx_normal(a) and approx_normal(b)
    if normal:
        res = welch_t(a, b)
        rule = ("both groups pass the declared normality heuristic "
                "(|skew|<=1, |excess kurtosis|<=2) -> Welch t-test")
    else:
        res = mann_whitney(a, b)
        rule = ("at least one group fails the normality heuristic "
                "-> Mann-Whitney U (rank-based, no normality assumption)")
    return res, {"rule": rule, "approx_normal": normal,
                 "skewness": [r6(skewness(a)) if skewness(a) is not None else None,
                              r6(skewness(b)) if skewness(b) is not None else None]}


def analyze_groups(rows, numeric_cols, cat_cols, max_comparisons=12):
    comparisons = []
    decisions = []
    for gcol in cat_cols:
        levels = sorted({str(r.get(gcol)) for r in rows if not is_missing(r.get(gcol))})
        if not (2 <= len(levels) <= 8):
            continue
        for vcol in numeric_cols:
            if len(comparisons) >= max_comparisons:
                break
            groups = group_values(rows, gcol, vcol)
            groups = {g: v for g, v in groups.items() if len(v) >= 3}
            if len(groups) < 2:
                continue
            names = sorted(groups)
            per_group = {g: describe_values(groups[g]) for g in names}
            entry = {
                "group_column": gcol, "value_column": vcol,
                "groups": names, "n_per_group": {g: len(groups[g]) for g in names},
                "per_group_describe": per_group,
            }
            if len(names) == 2:
                res, dec = choose_two_group(groups[names[0]], groups[names[1]])
                entry["test"] = res
                entry["decision"] = dec
                if res is None:
                    entry["code"] = dec.get("code")
            else:
                glist = [groups[g] for g in names]
                normal = all(approx_normal(g) for g in glist)
                if normal:
                    res = anova_oneway(glist)
                    rule = "all groups pass normality heuristic -> one-way ANOVA"
                    if res is None:
                        res = kruskal(glist)
                        rule += "; ANOVA not computable (zero within-group variance) -> Kruskal-Wallis fallback"
                else:
                    res = kruskal(glist)
                    rule = "normality heuristic failed -> Kruskal-Wallis"
                entry["test"] = res
                if res is None:
                    entry["code"] = "ZERO_VARIANCE"
                entry["decision"] = {"rule": rule, "approx_normal_all": normal}
                if res and res.get("p") is not None and res["p"] < 0.05:
                    pairs = []
                    raw = []
                    for i in range(len(names)):
                        for j in range(i + 1, len(names)):
                            r2, _ = choose_two_group(groups[names[i]], groups[names[j]])
                            if r2:
                                raw.append((names[i], names[j], r2))
                    m = len(raw)
                    ordered = sorted(raw, key=lambda x: x[2]["p"])
                    holm = {}
                    for rank, (ga, gb, r2) in enumerate(ordered):
                        holm[(ga, gb)] = min(1.0, r2["p"] * (m - rank))
                    # enforce monotonicity
                    prev = 0.0
                    for ga, gb, r2 in ordered:
                        holm[(ga, gb)] = max(prev, holm[(ga, gb)])
                        prev = holm[(ga, gb)]
                    for ga, gb, r2 in raw:
                        r2 = dict(r2)
                        r2["p_holm"] = r6(holm[(ga, gb)])
                        pairs.append({"pair": [ga, gb], "test": r2})
                    entry["pairwise_holm"] = pairs
            comparisons.append(entry)
            decisions.append({"step": "group_comparisons",
                              "comparison": f"{vcol} by {gcol}",
                              "decision": entry.get("decision")})
    # categorical x categorical (chi-square), capped
    cat_pairs = []
    for i, c1 in enumerate(cat_cols):
        for c2 in cat_cols[i + 1:]:
            l1 = sorted({str(r.get(c1)) for r in rows if not is_missing(r.get(c1))})
            l2 = sorted({str(r.get(c2)) for r in rows if not is_missing(r.get(c2))})
            if not (2 <= len(l1) <= 6 and 2 <= len(l2) <= 6):
                continue
            table = [[0] * len(l2) for _ in l1]
            for r in rows:
                if is_missing(r.get(c1)) or is_missing(r.get(c2)):
                    continue
                table[l1.index(str(r.get(c1)))][l2.index(str(r.get(c2)))] += 1
            if sum(sum(row) for row in table) < 10:
                continue
            cat_pairs.append({"columns": [c1, c2], "levels": [l1, l2],
                              "table": table, "test": chi_square(table)})
            if len(cat_pairs) >= 4:
                break
    return {"numeric_by_group": comparisons, "categorical_pairs": cat_pairs}, decisions


def analyze_correlations(rows, numeric_cols, top_k=10):
    results = []
    for i, c1 in enumerate(numeric_cols):
        for c2 in numeric_cols[i + 1:]:
            pairs = []
            for r in rows:
                x, y = to_float(r.get(c1)), to_float(r.get(c2))
                if x is not None and y is not None:
                    pairs.append((x, y))
            if len(pairs) < 4:
                continue
            xs = [p[0] for p in pairs]
            ys = [p[1] for p in pairs]
            if variance(xs) == 0 or variance(ys) == 0:
                results.append({"x": c1, "y": c2, "n": len(pairs), "code": "ZERO_VARIANCE"})
                continue
            pe = pearson(pairs)
            sp = spearman(pairs)
            normal = approx_normal(xs) and approx_normal(ys)
            chosen = "pearson" if normal else "spearman"
            results.append({
                "x": c1, "y": c2, "n": len(pairs),
                "pearson": pe, "spearman": sp, "chosen": chosen,
                "decision": {"rule": ("both approx. normal -> Pearson headline"
                                      if normal else
                                      "skew/kurtosis heuristic failed -> Spearman headline"),
                             "approx_normal": normal},
            })
    results.sort(key=lambda e: -abs((e.get("spearman") or {}).get("rho") or 0))
    return results[:top_k], len(results)


TARGET_HINTS = ["strength", "target", "outcome", "response", "y", "label",
                "compressive", "强度", "目标", "响应", "结果"]


def analyze_regression(rows, numeric_cols, task_text):
    if len(numeric_cols) < 2:
        return None, {"code": "INSUFFICIENT_N", "detail": "fewer than 2 numeric columns"}
    target = None
    low_task = task_text.lower()
    # Prefer the column named as the object of a predict/regress phrase:
    # the column mention closest *after* a predict keyword wins
    # (e.g. "预测 response" -> response, not an earlier-mentioned predictor).
    kw_positions = [m.start() for m in re.finditer(
        r"predict|regress|forecast|model|预测|回归|建模", low_task)]
    if kw_positions:
        best, best_dist = None, None
        for col in numeric_cols:
            for m in re.finditer(re.escape(col.lower()), low_task):
                for kw in kw_positions:
                    dist = m.start() - kw
                    if 0 <= dist <= 40 and (best_dist is None or dist < best_dist):
                        best, best_dist = col, dist
        target = best
    if target is None:
        for col in numeric_cols:
            if any(h == col.lower() or h in col.lower() for h in TARGET_HINTS):
                target = col
                break
    if target is None:
        return None, {"code": "NO_TARGET",
                      "detail": "no column named as regression target in task text "
                                "and no target-like column name; regression skipped"}
    predictors = [c for c in numeric_cols if c != target]
    # complete cases
    Xcols = {c: [] for c in predictors}
    y = []
    dropped = 0
    for r in rows:
        yv = to_float(r.get(target))
        xs = [to_float(r.get(c)) for c in predictors]
        if yv is None or any(v is None for v in xs):
            dropped += 1
            continue
        y.append(yv)
        for c, v in zip(predictors, xs):
            Xcols[c].append(v)
    if len(y) < len(predictors) + 5:
        return None, {"code": "INSUFFICIENT_N",
                      "detail": f"complete cases {len(y)} too few for {len(predictors)} predictors"}
    # drop zero-variance predictors
    usable = [c for c in predictors if variance(Xcols[c]) > 0]
    res = ols([Xcols[c] for c in usable], y, usable)
    if res is None:
        return None, {"code": "SINGULAR_DESIGN",
                      "detail": "normal equations singular (collinear predictors)"}
    res["target"] = target
    res["predictors"] = usable
    res["rows_dropped_incomplete"] = dropped
    res["method"] = "OLS multiple linear regression (complete cases)"
    return res, {"rule": f"target '{target}' identified from task/column naming"}


# ---------------------------------------------------------------- charts (SVG)

def _svg_header(w, h, title):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" '
            f'viewBox="0 0 {w} {h}"><rect width="100%" height="100%" fill="white"/>'
            f'<text x="{w/2}" y="22" font-size="14" text-anchor="middle" '
            f'font-family="sans-serif">{title}</text>')


def _esc(s):
    return str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def chart_histogram(vals, col, bins=12):
    w, h, ml, mr, mt, mb = 640, 420, 60, 20, 40, 50
    lo, hi = min(vals), max(vals)
    if lo == hi:
        hi = lo + 1
    width = (hi - lo) / bins
    counts = [0] * bins
    for v in vals:
        idx = min(int((v - lo) / width), bins - 1)
        counts[idx] += 1
    cmax = max(counts) or 1
    pw, ph = w - ml - mr, h - mt - mb
    parts = [_svg_header(w, h, f"Histogram: {_esc(col)} (n={len(vals)})")]
    bw = pw / bins
    for i, c in enumerate(counts):
        bh = ph * c / cmax
        parts.append(f'<rect x="{ml + i * bw:.1f}" y="{mt + ph - bh:.1f}" '
                     f'width="{bw - 2:.1f}" height="{bh:.1f}" fill="#4a7ebb"/>')
        parts.append(f'<text x="{ml + i * bw + bw / 2:.1f}" y="{mt + ph - bh - 4:.1f}" '
                     f'font-size="10" text-anchor="middle" font-family="sans-serif">{c}</text>')
    parts.append(f'<line x1="{ml}" y1="{mt + ph}" x2="{ml + pw}" y2="{mt + ph}" stroke="black"/>')
    for i in range(bins + 1):
        x = ml + i * bw
        parts.append(f'<text x="{x:.1f}" y="{mt + ph + 16}" font-size="9" '
                     f'text-anchor="middle" font-family="sans-serif">{lo + i * width:.3g}</text>')
    parts.append(f'<text x="{ml + pw / 2}" y="{h - 8}" font-size="12" text-anchor="middle" '
                 f'font-family="sans-serif">{_esc(col)}</text></svg>')
    data = [{"bin_left": r6(lo + i * width), "bin_right": r6(lo + (i + 1) * width),
             "count": counts[i]} for i in range(bins)]
    spec = {"type": "histogram", "column": col, "bins": bins, "n": len(vals),
            "x_range": [r6(lo), r6(hi)], "y_starts_at_zero": True}
    return "".join(parts), data, spec


def chart_boxplot(groups, gcol, vcol):
    w, h, ml, mr, mt, mb = 640, 420, 60, 20, 40, 60
    names = sorted(groups)
    allv = [v for g in names for v in groups[g]]
    lo, hi = min(allv), max(allv)
    pad = (hi - lo) * 0.08 or 1
    lo, hi = lo - pad, hi + pad
    pw, ph = w - ml - mr, h - mt - mb

    def Y(v):
        return mt + ph * (hi - v) / (hi - lo)

    parts = [_svg_header(w, h, f"Boxplot: {_esc(vcol)} by {_esc(gcol)}")]
    slot = pw / len(names)
    bw = slot * 0.5
    data = []
    for i, g in enumerate(names):
        svals = sorted(groups[g])
        q1, med, q3 = quantile(svals, 0.25), quantile(svals, 0.5), quantile(svals, 0.75)
        iqr = q3 - q1
        flo, fhi = q1 - 1.5 * iqr, q3 + 1.5 * iqr
        inside = [v for v in svals if flo <= v <= fhi]
        whisk_lo, whisk_hi = min(inside), max(inside)
        outliers = [v for v in svals if v < flo or v > fhi]
        cx = ml + slot * i + slot / 2
        parts.append(f'<rect x="{cx - bw / 2:.1f}" y="{Y(q3):.1f}" width="{bw:.1f}" '
                     f'height="{Y(q1) - Y(q3):.1f}" fill="#bcd3ee" stroke="black"/>')
        parts.append(f'<line x1="{cx - bw / 2:.1f}" y1="{Y(med):.1f}" x2="{cx + bw / 2:.1f}" '
                     f'y2="{Y(med):.1f}" stroke="black" stroke-width="2"/>')
        parts.append(f'<line x1="{cx:.1f}" y1="{Y(whisk_lo):.1f}" x2="{cx:.1f}" '
                     f'y2="{Y(whisk_hi):.1f}" stroke="black"/>')
        for v in outliers:
            parts.append(f'<circle cx="{cx:.1f}" cy="{Y(v):.1f}" r="3" fill="red"/>')
        parts.append(f'<text x="{cx:.1f}" y="{mt + ph + 18}" font-size="11" '
                     f'text-anchor="middle" font-family="sans-serif">{_esc(g)} (n={len(svals)})</text>')
        data.append({"group": g, "n": len(svals), "q1": r6(q1), "median": r6(med),
                     "q3": r6(q3), "whisker_low": r6(whisk_lo), "whisker_high": r6(whisk_hi),
                     "outliers": [r6(v) for v in outliers]})
    for frac in (0, 0.25, 0.5, 0.75, 1.0):
        v = lo + frac * (hi - lo)
        parts.append(f'<text x="{ml - 6}" y="{Y(v) + 4:.1f}" font-size="9" text-anchor="end" '
                     f'font-family="sans-serif">{v:.3g}</text>')
    parts.append(f'<text x="16" y="{mt + ph / 2}" font-size="12" text-anchor="middle" '
                 f'transform="rotate(-90 16 {mt + ph / 2})" font-family="sans-serif">{_esc(vcol)}</text></svg>')
    spec = {"type": "boxplot", "group_column": gcol, "value_column": vcol,
            "groups": names, "y_range": [r6(lo), r6(hi)],
            "note": "red dots = points beyond 1.5*IQR fences"}
    return "".join(parts), data, spec


def chart_scatter(pairs, xcol, ycol):
    w, h, ml, mr, mt, mb = 640, 420, 60, 20, 40, 50
    xs = [p[0] for p in pairs]
    ys = [p[1] for p in pairs]
    xlo, xhi = min(xs), max(xs)
    ylo, yhi = min(ys), max(ys)
    xpad = (xhi - xlo) * 0.06 or 1
    ypad = (yhi - ylo) * 0.06 or 1
    xlo, xhi, ylo, yhi = xlo - xpad, xhi + xpad, ylo - ypad, yhi + ypad
    pw, ph = w - ml - mr, h - mt - mb

    def X(v):
        return ml + pw * (v - xlo) / (xhi - xlo)

    def Y(v):
        return mt + ph * (yhi - v) / (yhi - ylo)

    parts = [_svg_header(w, h, f"Scatter: {_esc(ycol)} vs {_esc(xcol)} (n={len(pairs)})")]
    # OLS line
    mx, my = mean(xs), mean(ys)
    sxy = sum((x - mx) * (y - my) for x, y in pairs)
    sxx = sum((x - mx) ** 2 for x in xs)
    slope = sxy / sxx if sxx else 0
    intercept = my - slope * mx
    parts.append(f'<line x1="{X(xlo):.1f}" y1="{Y(intercept + slope * xlo):.1f}" '
                 f'x2="{X(xhi):.1f}" y2="{Y(intercept + slope * xhi):.1f}" '
                 f'stroke="#c0504d" stroke-width="2"/>')
    for x, y in pairs:
        parts.append(f'<circle cx="{X(x):.1f}" cy="{Y(y):.1f}" r="3" fill="#4a7ebb" fill-opacity="0.7"/>')
    parts.append(f'<line x1="{ml}" y1="{mt + ph}" x2="{ml + pw}" y2="{mt + ph}" stroke="black"/>')
    parts.append(f'<line x1="{ml}" y1="{mt}" x2="{ml}" y2="{mt + ph}" stroke="black"/>')
    parts.append(f'<text x="{ml + pw / 2}" y="{h - 8}" font-size="12" text-anchor="middle" '
                 f'font-family="sans-serif">{_esc(xcol)}</text>')
    parts.append(f'<text x="16" y="{mt + ph / 2}" font-size="12" text-anchor="middle" '
                 f'transform="rotate(-90 16 {mt + ph / 2})" font-family="sans-serif">{_esc(ycol)}</text></svg>')
    data = [{"x": r6(x), "y": r6(y)} for x, y in pairs]
    spec = {"type": "scatter", "x": xcol, "y": ycol, "n": len(pairs),
            "ols_slope": r6(slope), "ols_intercept": r6(intercept),
            "x_range": [r6(xlo), r6(xhi)], "y_range": [r6(ylo), r6(yhi)]}
    return "".join(parts), data, spec


# ---------------------------------------------------------------- conclusions/report

def fmt_p(p):
    if p is None:
        return "n/a"
    return "<0.001" if p < 0.001 else f"{p:.3f}"


def build_conclusions(groups_res, corr_res, reg_res, describe_res):
    conclusions = []
    for entry in groups_res.get("numeric_by_group", []):
        test = entry.get("test")
        gcol, vcol = entry["group_column"], entry["value_column"]
        if not test or test.get("p") is None:
            conclusions.append({
                "claim": f"{vcol} by {gcol}: test not computable",
                "evidence_step": "group_comparisons",
                "code": entry.get("code", "INSUFFICIENT_N"),
                "n_per_group": entry["n_per_group"],
            })
            continue
        p = test["p"]
        sig = p < 0.05
        if "mean_diff" in test:
            eff = f"mean difference {test['mean_diff']} (95% CI {test['mean_diff_ci95']}), Cohen's d {test.get('cohens_d')}"
        elif "hl_median_diff" in test:
            eff = f"Hodges-Lehmann median difference {test['hl_median_diff']} (95% CI {test['hl_ci95']}), rank-biserial r {test.get('rank_biserial_r')}"
        elif "eta_squared" in test:
            eff = f"eta-squared {test.get('eta_squared')}"
        elif "epsilon_squared" in test:
            eff = f"epsilon-squared {test.get('epsilon_squared')}"
        else:
            eff = ""
        verdict = ("statistically significant difference" if sig
                   else "no statistically significant difference detected")
        conclusions.append({
            "claim": f"{vcol} across {gcol} groups ({', '.join(entry['groups'])}): {verdict} "
                     f"({test['method']}, p={fmt_p(p)}); {eff}",
            "evidence_step": "group_comparisons",
            "artifact": "artifacts/group_comparisons.json",
            "statistic": {k: v for k, v in test.items() if k != "method"},
            "method": test["method"],
            "n_per_group": entry["n_per_group"],
            "significant_at_0.05": sig,
            "caveat": ("absence of significance is not proof of no effect; "
                       "read the effect size and CI" if not sig else
                       "check effect size/CI for practical importance"),
        })
    for entry in corr_res:
        if entry.get("code"):
            continue
        chosen = entry["chosen"]
        res = entry[chosen]
        coef = res.get("r") if chosen == "pearson" else res.get("rho")
        conclusions.append({
            "claim": f"{entry['x']} vs {entry['y']}: {chosen} coefficient {coef} "
                     f"(95% CI {res.get('ci95')}, p={fmt_p(res.get('p'))}, n={entry['n']})",
            "evidence_step": "correlations",
            "artifact": "artifacts/correlations.json",
            "statistic": res, "method": res.get("method", chosen),
            "significant_at_0.05": (res.get("p") is not None and res["p"] < 0.05),
            "caveat": "correlation does not establish causation",
        })
    if reg_res:
        sig_terms = [t for t in reg_res["terms"] if t["term"] != "(intercept)"
                     and t.get("p") is not None and t["p"] < 0.05]
        conclusions.append({
            "claim": f"OLS regression of {reg_res['target']} on "
                     f"{', '.join(reg_res['predictors'])}: R²={reg_res['r_squared']} "
                     f"(adj. {reg_res['adj_r_squared']}), RMSE={reg_res['rmse']}, n={reg_res['n']}; "
                     f"significant predictors at 0.05: "
                     f"{', '.join(t['term'] for t in sig_terms) if sig_terms else 'none'}",
            "evidence_step": "regression",
            "artifact": "artifacts/regression.json",
            "statistic": {"r_squared": reg_res["r_squared"],
                          "adj_r_squared": reg_res["adj_r_squared"],
                          "rmse": reg_res["rmse"]},
            "method": reg_res["method"],
            "caveat": "coefficients are associational; check residual diagnostics in regression.json",
        })
    return conclusions


def write_report(path, ctx):
    L = []
    L.append(f"# 数据分析报告 — case {ctx['case_id']}")
    L.append("")
    L.append("## 1. 数据与口径")
    for f in ctx["input_files"]:
        line = f"- `{f['path']}`"
        if f.get("sha256"):
            line += f"（SHA-256 {f['sha256'][:12]}…, {f.get('size')} bytes）"
        if f.get("table"):
            line += f" → 表 `{f['table']}`（{f.get('rows')} 行）"
        if f.get("tables"):
            line += f" → SQLite 表 {', '.join(f['tables'])}"
        if f.get("error"):
            line += f" ⚠️ {f['error']}"
        L.append(line)
    L.append("")
    L.append("## 2. 清洗账目（守恒对账）")
    for tname, acc in ctx["accounting"].items():
        L.append(f"- 表 `{tname}`：{acc['conservation']}（rows_in = rows_cleaned + excluded），"
                 f"排除原因 {acc['excluded_by_code'] or '无'}；异常值以 1.5×IQR 标记保留、不删除，"
                 f"标记数 {acc.get('outlier_flags', 0)}。")
    L.append("")
    L.append("## 3. 描述统计")
    for tname, desc in ctx["describe"].items():
        L.append(f"### 表 {tname}")
        for col, d in desc.get("numeric", {}).items():
            if d.get("code"):
                L.append(f"- `{col}`：不可计算（{d['code']}），缺失 {d.get('missing')}")
            else:
                L.append(f"- `{col}`：n={d['n']}，mean={d['mean']}（95% CI {d['mean_ci95']}），"
                         f"sd={d['sd']}，median={d['median']}，IQR=[{d['q1']}, {d['q3']}]，"
                         f"range=[{d['min']}, {d['max']}]，skew={d['skewness']}，缺失={d['missing']}")
        for col, d in desc.get("categorical", {}).items():
            counts = d["counts"]
            if len(counts) > 20:
                L.append(f"- `{col}`（分类）：{len(counts)} 个不同取值（ID 型高基数列，明细见 describe.json），缺失={d['missing']}")
            else:
                L.append(f"- `{col}`（分类）：{counts}，缺失={d['missing']}")
    L.append("")
    L.append("## 4. 组间比较与相关")
    for c in ctx["conclusions"]:
        L.append(f"- {c['claim']}（证据：{c.get('artifact', c.get('evidence_step'))}）")
    if not ctx["conclusions"]:
        L.append("- 无可计算的比较/相关结论（见异常说明）。")
    L.append("")
    L.append("## 5. 图表清单（与统计产物同源）")
    for ch in ctx["charts"]:
        L.append(f"- `{ch['file']}`：{ch['spec']['type']}，数据见 chart_data，"
                 f"规格 {json.dumps(ch['spec'], ensure_ascii=False)}")
    if not ctx["charts"]:
        L.append("- 无图表产物。")
    L.append("")
    L.append("## 6. 方法选择依据")
    for d in ctx["decisions"]:
        L.append(f"- {d.get('comparison') or d.get('step')}: "
                 f"{(d.get('decision') or {}).get('rule', d.get('decision'))}")
    L.append("")
    L.append("## 7. 异常、限制与不确定性")
    for note in ctx["limitations"]:
        L.append(f"- {note}")
    L.append("")
    L.append("## 8. 复现说明")
    L.append("- 每一步的输入/方法/输出/校验见 `step_ledger.json`；产物血缘见 `lineage.json`；"
             "运行日志见 `run_log.json`；自检结果见 `self_check.json`（verify 子命令可独立复核）。")
    L.append("- 本报告所有数字均由脚本从产物文件回填，与 `artifacts/` 下 JSON/CSV 同源。")
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(L) + "\n")


# ---------------------------------------------------------------- contract fill

ALIASES = {
    "analysis_summary": ["summary", "overview", "analysis_result", "result_summary"],
    "results": ["findings", "analysis_results", "outcome", "outcomes"],
    "conclusions": ["conclusion", "findings_summary"],
    "statistics": ["stats", "statistical_results", "descriptive_statistics", "summary_statistics"],
    "group_comparisons": ["comparisons", "group_differences", "tests", "hypothesis_tests"],
    "correlations": ["correlation", "correlation_results"],
    "regression": ["regression_results", "model", "model_results"],
    "charts": ["visualizations", "visualisations", "figures", "plots", "chart"],
    "cleaned_data": ["clean_data", "cleaned_table", "cleaned_dataset", "processed_data"],
    "report": ["analysis_report", "final_report"],
    "quality_checks": ["quality", "checks", "validation", "qc", "self_check", "verification"],
    "anomalies": ["exceptions", "anomaly", "issues", "abnormalities", "limitations_and_anomalies"],
    "methods": ["method", "methodology", "approach", "rules", "cleaning_rules"],
    "limitations": ["limitation", "uncertainty", "uncertainties", "caveats"],
    "evidence": ["sources", "provenance", "lineage", "reproduction", "reproducibility"],
    "data_profile": ["profile", "data_dictionary", "field_mapping", "schema"],
    "step_ledger": ["ledger", "execution_log", "run_log", "log", "steps", "pipeline"],
}


def tokens(name):
    return set(re.split(r"[^a-z0-9]+", name.lower())) - {""}


def fill_contract(fields, semantic, manual=None):
    """semantic: dict key -> value. Returns (filled_dict, unfilled_list, how)."""
    filled, unfilled, how = {}, [], {}
    manual = manual or {}
    for field in fields:
        if field in manual:
            filled[field] = manual[field]
            how[field] = "manual_mapping"
            continue
        if field in semantic:
            filled[field] = semantic[field]
            how[field] = "exact"
            continue
        matched = None
        for key, aliases in ALIASES.items():
            if field.lower() in [a.lower() for a in aliases] and key in semantic:
                matched = key
                how[field] = f"alias:{key}"
                break
        if matched is None:
            ft = tokens(field)
            best, best_score = None, 0
            for key in semantic:
                score = len(ft & tokens(key))
                if score > best_score:
                    best, best_score = key, score
            if best and best_score >= 1:
                matched = best
                how[field] = f"tokmatch:{best}"
        if matched is not None:
            filled[field] = semantic[matched]
        else:
            unfilled.append(field)
    return filled, unfilled, how


# ---------------------------------------------------------------- pipeline

class Pipeline:
    def __init__(self, case_path, input_dir, out_dir, work_dir):
        self.case_path = case_path
        self.input_dir = input_dir
        self.out_dir = os.path.abspath(out_dir)
        self.work_dir = os.path.abspath(work_dir)
        self.art_dir = os.path.join(self.out_dir, "artifacts")
        self.chart_dir = os.path.join(self.art_dir, "charts")
        self.case_id, self.fields, self.case_raw, self.case_error = load_case(case_path)
        self.steps = []
        self.decisions = []
        self.limitations = []
        self.lineage = {}
        self.semantic = {}
        self.charts = []
        self.conclusions = []
        self.accounting = {}
        self.describe_all = {}
        self.input_files = []
        self.tables = {}
        self.cleaned = {}
        self.status = "partial"

    def step(self, sid, fn):
        rec = {"id": sid, "status": "running"}
        t0 = time.time()
        try:
            detail = fn()
            rec["status"] = "passed"
            rec["detail"] = detail
        except Exception as e:
            rec["status"] = "degraded"
            rec["code"] = "STEP_EXCEPTION"
            rec["error"] = f"{type(e).__name__}: {e}"
            self.limitations.append(f"步骤 {sid} 降级：{rec['error']}")
        rec["duration_s"] = round(time.time() - t0, 3)
        self.steps.append(rec)
        return rec

    def artifact(self, name, path, step_id, inputs):
        self.lineage[name] = {"artifact": os.path.relpath(path, self.out_dir),
                              "step": step_id, "inputs": inputs}

    def write_result(self, extra_status=None):
        manual = {}
        mp = os.path.join(self.work_dir, "manual_mappings.json")
        if os.path.exists(mp):
            try:
                manual = read_json(mp)
            except Exception:
                manual = {}
        filled, unfilled, how = fill_contract(self.fields, self.semantic, manual)
        status = extra_status or self.status
        if unfilled and status == "complete":
            status = "partial"
        result = {
            "case_id": self.case_id,
            "status": status,
            "steps": [{"id": s["id"], "status": s["status"]} for s in self.steps],
            "artifacts": sorted(self.lineage.keys()),
            "unfilled_contract_fields": unfilled,
            "contract_fill_method": how,
            "limitations": self.limitations,
            "reason_codes": REASON_CODES,
        }
        result.update(filled)
        for field in unfilled:
            # Every contract field must be present as a key; unfilled ones
            # carry an explicit null and are named in unfilled_contract_fields
            # (no honest source -> never fabricated).
            result[field] = None
        write_json(os.path.join(self.out_dir, "result.json"), result)
        return result

    def provisional(self):
        os.makedirs(self.art_dir, exist_ok=True)
        os.makedirs(self.chart_dir, exist_ok=True)
        os.makedirs(self.work_dir, exist_ok=True)
        if self.case_error:
            self.limitations.append(f"case 读取问题：{self.case_error}")
        self.semantic = {
            "analysis_summary": "pending: pipeline initialized",
            "step_ledger": "step_ledger.json",
            "quality_checks": "pending",
            "limitations": self.limitations,
        }
        self.write_result("partial")

    def run(self):
        self.provisional()
        task_text = read_task_text(self.input_dir, self.case_raw)

        def s_inventory():
            files, tables, schemas, err = inventory(self.input_dir, self.work_dir)
            self.input_files, self.tables = files, tables
            if schemas:
                write_json(os.path.join(self.art_dir, "sqlite_schemas.json"), schemas)
                self.artifact("sqlite_schemas", os.path.join(self.art_dir, "sqlite_schemas.json"),
                              "inventory", [f["path"] for f in files])
            if err:
                self.limitations.append(err)
            if not tables:
                self.limitations.append("未发现可解析的数据表（CSV/TSV/SQLite/JSON）；"
                                        "后续分析步骤将降级为部分结果。")
            return {"files": len(files), "tables": sorted(tables.keys())}

        self.step("inventory", s_inventory)

        profiles = {}

        def s_profile():
            for name, table in self.tables.items():
                profiles[name] = profile_table(name, table)
            write_json(os.path.join(self.art_dir, "profile.json"), profiles)
            self.artifact("profile", os.path.join(self.art_dir, "profile.json"),
                          "profile", sorted(self.tables.keys()))
            return {"tables_profiled": sorted(profiles.keys())}

        self.step("profile", s_profile)

        def s_clean():
            anomalies = {}
            for name, table in self.tables.items():
                kept, exclusions, flags, acc, _ = clean_table(name, table)
                self.cleaned[name] = kept
                acc["outlier_flags"] = len(flags)
                self.accounting[name] = acc
                anomalies[name] = {"exclusions": exclusions, "outlier_flags": flags,
                                   "accounting": acc}
                dest = os.path.join(self.art_dir, f"cleaned_{name}.csv")
                cols = table["columns"]
                with open(dest, "w", newline="", encoding="utf-8") as f:
                    w = csv.DictWriter(f, fieldnames=cols)
                    w.writeheader()
                    w.writerows(kept)
                self.artifact(f"cleaned_{name}", dest, "clean", [table["path"]])
            write_json(os.path.join(self.art_dir, "anomalies.json"), anomalies)
            self.artifact("anomalies", os.path.join(self.art_dir, "anomalies.json"),
                          "clean", sorted(self.tables.keys()))
            return {"accounting": self.accounting}

        self.step("clean", s_clean)

        # choose primary table: largest cleaned table
        primary = None
        if self.cleaned:
            primary = max(self.cleaned, key=lambda k: len(self.cleaned[k]))
        rows = self.cleaned.get(primary, [])
        prof = profiles.get(primary, {})
        numeric_cols = [c for c, i in prof.get("column_info", {}).items() if i["type"] == "numeric"]
        cat_cols = [c for c, i in prof.get("column_info", {}).items() if i["type"] == "categorical"]

        def s_describe():
            for name, kept in self.cleaned.items():
                p = profiles[name]
                nc = [c for c, i in p["column_info"].items() if i["type"] == "numeric"]
                cc = [c for c, i in p["column_info"].items() if i["type"] == "categorical"]
                self.describe_all[name] = analyze_describe(kept, nc, cc)
            write_json(os.path.join(self.art_dir, "describe.json"), self.describe_all)
            self.artifact("describe", os.path.join(self.art_dir, "describe.json"),
                          "describe", sorted(self.cleaned.keys()))
            return {"tables": sorted(self.describe_all.keys())}

        self.step("describe", s_describe)

        groups_res = {"numeric_by_group": [], "categorical_pairs": []}

        def s_groups():
            nonlocal groups_res
            if not rows:
                return {"code": "INSUFFICIENT_N", "detail": "no primary table rows"}
            groups_res, dec = analyze_groups(rows, numeric_cols, cat_cols)
            self.decisions.extend(dec)
            write_json(os.path.join(self.art_dir, "group_comparisons.json"), groups_res)
            self.artifact("group_comparisons",
                          os.path.join(self.art_dir, "group_comparisons.json"),
                          "group_comparisons", [primary])
            return {"comparisons": len(groups_res["numeric_by_group"]),
                    "categorical_pairs": len(groups_res["categorical_pairs"])}

        self.step("group_comparisons", s_groups)

        corr_res, corr_total = [], 0

        def s_corr():
            nonlocal corr_res, corr_total
            if not rows:
                return {"code": "INSUFFICIENT_N"}
            corr_res, corr_total = analyze_correlations(rows, numeric_cols)
            write_json(os.path.join(self.art_dir, "correlations.json"),
                       {"top": corr_res, "pairs_computed": corr_total})
            self.artifact("correlations", os.path.join(self.art_dir, "correlations.json"),
                          "correlations", [primary])
            return {"pairs_computed": corr_total, "reported": len(corr_res)}

        self.step("correlations", s_corr)

        reg_res, reg_dec = None, {}

        def s_reg():
            nonlocal reg_res, reg_dec
            if not rows:
                return {"code": "INSUFFICIENT_N"}
            reg_res, reg_dec = analyze_regression(rows, numeric_cols, task_text)
            self.decisions.append({"step": "regression", "decision": reg_dec})
            if reg_res:
                write_json(os.path.join(self.art_dir, "regression.json"), reg_res)
                self.artifact("regression", os.path.join(self.art_dir, "regression.json"),
                              "regression", [primary])
                return {"target": reg_res["target"], "r_squared": reg_res["r_squared"]}
            self.limitations.append(f"回归未运行：{reg_dec.get('code')} — {reg_dec.get('detail')}")
            return {"code": reg_dec.get("code")}

        self.step("regression", s_reg)

        def s_charts():
            chart_data_all = {}
            specs = []
            # histograms for up to 4 numeric columns (prefer skewed / task-mentioned)
            hist_cols = numeric_cols[:4]
            for col in hist_cols:
                vals = numeric_values(rows, col)
                if len(vals) < 4:
                    continue
                svg, data, spec = chart_histogram(vals, col)
                fn = f"histogram_{col}.svg"
                with open(os.path.join(self.chart_dir, fn), "w", encoding="utf-8") as f:
                    f.write(svg)
                chart_data_all[fn] = data
                specs.append(spec)
                self.charts.append({"file": f"artifacts/charts/{fn}", "spec": spec})
                self.artifact(f"chart:{fn}", os.path.join(self.chart_dir, fn), "charts", [primary])
            # boxplots for first 3 group comparisons
            for entry in groups_res.get("numeric_by_group", [])[:3]:
                groups = group_values(rows, entry["group_column"], entry["value_column"])
                groups = {g: v for g, v in groups.items() if len(v) >= 3}
                if len(groups) < 2:
                    continue
                svg, data, spec = chart_boxplot(groups, entry["group_column"], entry["value_column"])
                fn = f"boxplot_{entry['value_column']}_by_{entry['group_column']}.svg"
                with open(os.path.join(self.chart_dir, fn), "w", encoding="utf-8") as f:
                    f.write(svg)
                chart_data_all[fn] = data
                specs.append(spec)
                self.charts.append({"file": f"artifacts/charts/{fn}", "spec": spec})
                self.artifact(f"chart:{fn}", os.path.join(self.chart_dir, fn), "charts", [primary])
            # scatter for strongest correlation
            for entry in corr_res:
                if entry.get("code"):
                    continue
                pairs = []
                for r in rows:
                    x, y = to_float(r.get(entry["x"])), to_float(r.get(entry["y"]))
                    if x is not None and y is not None:
                        pairs.append((x, y))
                if len(pairs) >= 4:
                    svg, data, spec = chart_scatter(pairs, entry["x"], entry["y"])
                    fn = f"scatter_{entry['y']}_vs_{entry['x']}.svg"
                    with open(os.path.join(self.chart_dir, fn), "w", encoding="utf-8") as f:
                        f.write(svg)
                    chart_data_all[fn] = data
                    specs.append(spec)
                    self.charts.append({"file": f"artifacts/charts/{fn}", "spec": spec})
                    self.artifact(f"chart:{fn}", os.path.join(self.chart_dir, fn), "charts", [primary])
                break
            write_json(os.path.join(self.art_dir, "chart_data.json"), chart_data_all)
            write_json(os.path.join(self.art_dir, "chart_specs.json"), specs)
            self.artifact("chart_data", os.path.join(self.art_dir, "chart_data.json"),
                          "charts", [primary])
            return {"charts": len(self.charts)}

        self.step("charts", s_charts)

        def s_conclusions():
            self.conclusions = build_conclusions(
                groups_res, corr_res, reg_res, self.describe_all.get(primary, {}))
            write_json(os.path.join(self.art_dir, "conclusions.json"), self.conclusions)
            self.artifact("conclusions", os.path.join(self.art_dir, "conclusions.json"),
                          "conclusions", ["group_comparisons", "correlations", "regression"])
            return {"conclusions": len(self.conclusions)}

        self.step("conclusions", s_conclusions)

        def s_report():
            ctx = {
                "case_id": self.case_id, "input_files": self.input_files,
                "accounting": self.accounting, "describe": self.describe_all,
                "conclusions": self.conclusions, "charts": self.charts,
                "decisions": self.decisions, "limitations": self.limitations,
            }
            write_report(os.path.join(self.out_dir, "report.md"), ctx)
            self.artifact("report", os.path.join(self.out_dir, "report.md"),
                          "report", ["conclusions", "describe", "charts"])
            return {"report": "report.md"}

        self.step("report", s_report)

        # limitations: standing honest notes
        self.limitations.append(
            "方法选择使用声明式启发规则（|skew|≤1 且 |超额峰度|≤2 视为近似正态），"
            "Jarque-Bera 检验结果一并报告于 describe.json；启发规则不是正态性证明。")
        self.limitations.append(
            "异常值以 1.5×IQR 标记保留在清洗表中；组间比较在含标记值的全样本上进行，"
            "标记清单见 anomalies.json，可据此做敏感性复算。")
        if len(self.tables) > 1:
            self.limitations.append(
                f"共 {len(self.tables)} 张表，组间比较/相关/回归在主表 `{primary}`（行数最多）上进行；"
                "其余表完成画像、清洗与描述统计。")

        degraded = any(s["status"] != "passed" for s in self.steps)
        if self.case_error:
            degraded = True
            self.limitations.append("case.json 不可读：契约字段未知，结果只能按部分交付处理。")
        if not rows:
            degraded = True
            self.limitations.append("主表无数据行：分析结论为空，结果为部分交付。")
        elif not self.conclusions:
            degraded = True
            self.limitations.append("未产生可计算的分析结论，结果为部分交付。")
        self.status = "partial" if degraded else "complete"

        def s_finalize():
            write_json(os.path.join(self.out_dir, "step_ledger.json"), {
                "case_id": self.case_id, "plan": [s["id"] for s in self.steps],
                "steps": self.steps, "decisions": self.decisions,
                "reason_codes": REASON_CODES,
            })
            write_json(os.path.join(self.out_dir, "lineage.json"), self.lineage)
            write_json(os.path.join(self.out_dir, "run_log.json"), {
                "case_id": self.case_id, "status": self.status,
                "steps": self.steps, "input_files": self.input_files,
                "finished_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
            })
            self.semantic = {
                "analysis_summary": {
                    "primary_table": primary,
                    "tables": sorted(self.tables.keys()),
                    "conclusions": len(self.conclusions),
                    "charts": len(self.charts),
                    "headline": [c["claim"] for c in self.conclusions[:5]],
                },
                "results": self.conclusions,
                "conclusions": self.conclusions,
                "statistics": self.describe_all.get(primary, {}),
                "group_comparisons": groups_res,
                "correlations": corr_res,
                "regression": reg_res if reg_res else {"code": reg_dec.get("code"),
                                                       "detail": reg_dec.get("detail")},
                "charts": self.charts,
                "cleaned_data": {name: {"file": f"artifacts/cleaned_{name}.csv",
                                        "accounting": acc}
                                 for name, acc in self.accounting.items()},
                "report": "report.md",
                "quality_checks": "self_check.json",
                "anomalies": "artifacts/anomalies.json",
                "methods": {"decisions": self.decisions, "reason_codes": REASON_CODES},
                "limitations": self.limitations,
                "evidence": {"lineage": "lineage.json", "run_log": "run_log.json",
                             "input_files": self.input_files},
                "data_profile": profiles,
                "step_ledger": "step_ledger.json",
            }
            self.write_result()
            return {"status": self.status}

        self.step("finalize", s_finalize)

        def s_selfcheck():
            checks = run_self_checks(self.out_dir, self.case_path)
            write_json(os.path.join(self.out_dir, "self_check.json"), checks)
            # embed summary into result via semantic refresh
            self.semantic["quality_checks"] = checks
            self.write_result()
            return {"passed": checks["passed"], "checks": len(checks["checks"])}

        self.step("self_check", s_selfcheck)
        return self.status


# ---------------------------------------------------------------- self-check/verify

def run_self_checks(out_dir, case_path):
    checks = []

    def add(name, passed, detail):
        checks.append({"name": name, "passed": bool(passed), "detail": detail})

    case_id, fields, _raw, err = load_case(case_path)
    result_path = os.path.join(out_dir, "result.json")
    if not os.path.exists(result_path):
        add("result_exists", False, "result.json missing")
        return {"passed": False, "checks": checks}
    result = read_json(result_path)
    add("case_id_present", result.get("case_id") == case_id and case_id is not None,
        f"result case_id={result.get('case_id')}, case case_id={case_id}")
    missing_fields = [f for f in fields if f not in result]
    add("contract_fields_present", not missing_fields,
        f"missing: {missing_fields}" if missing_fields else f"all {len(fields)} fields present")
    # conservation + headline recompute from delivered cleaned tables
    anomalies_path = os.path.join(out_dir, "artifacts", "anomalies.json")
    describe_path = os.path.join(out_dir, "artifacts", "describe.json")
    if os.path.exists(anomalies_path):
        anomalies = read_json(anomalies_path)
        ok, details = True, []
        for tname, entry in anomalies.items():
            acc = entry["accounting"]
            cleaned_path = os.path.join(out_dir, "artifacts", f"cleaned_{tname}.csv")
            n_clean = None
            if os.path.exists(cleaned_path):
                rows, _ = read_delimited(cleaned_path)
                n_clean = len(rows)
            holds = acc["rows_in"] == acc["rows_cleaned"] + sum(acc["excluded_by_code"].values())
            match = (n_clean == acc["rows_cleaned"])
            ok = ok and holds and match
            details.append(f"{tname}: holds={holds}, file_rows={n_clean}")
        add("conservation_accounting", ok, "; ".join(details))
        if os.path.exists(describe_path):
            describe = read_json(describe_path)
            ok2, det2 = True, []
            for tname, desc in describe.items():
                cleaned_path = os.path.join(out_dir, "artifacts", f"cleaned_{tname}.csv")
                if not os.path.exists(cleaned_path):
                    continue
                rows, _ = read_delimited(cleaned_path)
                for col, d in desc.get("numeric", {}).items():
                    if d.get("code") or d.get("n", 0) < 1:
                        continue
                    vals = numeric_values(rows, col)
                    if not vals:
                        ok2 = False
                        det2.append(f"{tname}.{col}: no values in file")
                        continue
                    m = mean(vals)
                    if abs(m - d["mean"]) > 1e-4 * max(1, abs(d["mean"])):
                        ok2 = False
                        det2.append(f"{tname}.{col}: mean recompute {m:.6f} != {d['mean']}")
                    if len(vals) != d["n"]:
                        ok2 = False
                        det2.append(f"{tname}.{col}: n recompute {len(vals)} != {d['n']}")
            add("headline_stats_recompute", ok2,
                "; ".join(det2) if det2 else "means/n recomputed from cleaned tables match")
    # conclusions traceability
    concl_path = os.path.join(out_dir, "artifacts", "conclusions.json")
    report_path = os.path.join(out_dir, "report.md")
    if os.path.exists(concl_path) and os.path.exists(report_path):
        conclusions = read_json(concl_path)
        with open(report_path, encoding="utf-8") as f:
            report = f.read()
        missing_claims = [c["claim"][:40] for c in conclusions if c["claim"] not in report]
        add("report_contains_conclusions", not missing_claims,
            f"missing {len(missing_claims)} claim(s)" if missing_claims
            else f"all {len(conclusions)} claims present in report.md")
    passed = all(c["passed"] for c in checks)
    return {"passed": passed, "checks": checks,
            "note": "recomputed from delivered files, not from in-memory state"}


# ---------------------------------------------------------------- CLI

def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("init", "run", "fill", "verify"):
        p = sub.add_parser(name)
        p.add_argument("--case", default="/input/case.json")
        p.add_argument("--input-dir", default="/input")
        p.add_argument("--out", default="/app/output")
        p.add_argument("--work", default="/app/work")
    args = ap.parse_args()

    try:
        os.makedirs(args.out, exist_ok=True)
        probe = os.path.join(args.out, ".write_probe")
        with open(probe, "w") as f:
            f.write("ok")
        os.remove(probe)
    except OSError as e:
        print(f"OUTPUT NOT WRITABLE: {e}", file=sys.stderr)
        return 2

    pipe = Pipeline(args.case, args.input_dir, args.out, args.work)
    if args.cmd == "init":
        pipe.provisional()
        print(f"INIT: provisional result.json written (case_id={pipe.case_id}, "
              f"contract fields={len(pipe.fields)})")
        return 0
    if args.cmd == "run":
        status = pipe.run()
        result = read_json(os.path.join(args.out, "result.json"))
        print(f"RUN: status={result.get('status')} steps="
              f"{[s['id'] + ':' + s['status'] for s in pipe.steps]} "
              f"unfilled={result.get('unfilled_contract_fields')}")
        return 0
    if args.cmd == "fill":
        # Re-fill contract from existing result semantic snapshot if present.
        result_path = os.path.join(args.out, "result.json")
        if os.path.exists(result_path):
            old = read_json(result_path)
            pipe.semantic = {k: old[k] for k in old if k in ALIASES or k in pipe.fields}
            pipe.status = old.get("status", "partial")
            pipe.limitations = old.get("limitations", [])
        pipe.write_result()
        print("FILL: contract re-filled")
        return 0
    if args.cmd == "verify":
        checks = run_self_checks(args.out, args.case)
        write_json(os.path.join(args.out, "self_check.json"), checks)
        for c in checks["checks"]:
            print(f"{'PASS' if c['passed'] else 'FAIL'} {c['name']}: {c['detail']}")
        print("VERIFY:", "PASS" if checks["passed"] else "FAIL")
        return 0 if checks["passed"] else 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
