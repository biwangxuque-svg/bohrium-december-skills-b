#!/usr/bin/env python3
"""Defensible statistical analysis: plan-driven, assumption-gated, effect-size-first.

Stdlib only. Reads a dataset (CSV/TSV or SQLite table) plus an analysis
spec JSON that declares the research question, design, variables and
comparisons BEFORE outcomes are examined. For every declared analysis it:

  1. accounts for missing values (by token, with a differential-
     missingness check across groups), duplicate records and IQR
     outliers (flagged and retained; a with/without sensitivity is
     reported), with per-analysis n reconciliation,
  2. runs the assumption checks that gate the test choice (normality
     via D'Agostino-Pearson + Jarque-Bera + skewness; variance via
     Brown-Forsythe; expected counts for categorical tables),
  3. selects the test by a fixed decision tree stated in the log
     (never by which test gives significance): Welch t / exact-or-
     approximate Mann-Whitney; paired t / Wilcoxon; ANOVA / Welch
     ANOVA / Kruskal-Wallis; chi-square / Fisher exact / seeded
     Monte Carlo; Pearson / Spearman; OLS regression with residual
     diagnostics; descriptive statistics as a first-class analysis,
  4. reports the effect size with a confidence interval as the
     headline, the exact p-value second, Holm/BH adjusted p across
     the declared family, and the minimum detectable effect (80%
     power) so non-significant results carry a precision statement,
  5. writes results.json, results.md, analysis_log.json and SVG
     figures, so every number in the report is recomputable.

Case mode (platform runtime): with --case /input/case.json the script
reads case_id and output_contract, writes a provisional result.json
immediately (status partial, every contract field present), and on
completion fills every contract field in result.json from the actual
analysis (fields with no honest source are listed in
unfilled_contract_fields and force status partial). A `verify`
subcommand re-checks contract completeness, n reconciliation,
CI/test coherence and md-vs-json number agreement.

Usage:
  python3 stats_analysis.py --data data.csv --spec spec.json --out outdir
  python3 stats_analysis.py --db case.db --table measurements --spec spec.json --out outdir
  python3 stats_analysis.py --db case.db --table measurements --auto-plan --case /input/case.json --out /app/output
  python3 stats_analysis.py verify --case /input/case.json --out /app/output

Spec schema (see templates/analysis-plan.template.json):
{
  "research_question": "...",
  "design": {"type": "independent_groups|paired|observational", "causal_claims_allowed": false},
  "id_column": "subject_id",            // optional; enables duplicate detection
  "alpha": 0.05,
  "meaningful_effect": null,            // smallest practically important effect (raw units) or null
  "missing_tokens": ["", "NA", "N/A", "-999", "未检测"],
  "analyses": [
    {"name": "primary_outcome_by_group", "kind": "two_group",
     "outcome": "score", "group": "arm", "primary": true},
    {"name": "pre_post", "kind": "paired", "before": "pre", "after": "post"},
    {"name": "three_arms", "kind": "k_group", "outcome": "score", "group": "arm"},
    {"name": "response_by_arm", "kind": "categorical", "row": "arm", "col": "response"},
    {"name": "dose_response", "kind": "correlation", "x": "dose", "y": "score"},
    {"name": "strength_model", "kind": "regression", "y": "strength", "x": ["cement", "water", "age"]},
    {"name": "descriptives", "kind": "descriptive", "variables": ["score"], "group_by": "arm"}
  ]
}
"""
import argparse, csv, hashlib, json, math, os, random, sqlite3, sys
from collections import Counter, defaultdict

# --------------------------------------------------------------------------
# Distribution functions (stdlib implementations)
# --------------------------------------------------------------------------

def norm_cdf(z):
    return 0.5 * (1.0 + math.erf(z / math.sqrt(2.0)))

def norm_ppf(p):
    # Acklam's approximation, refined by one Newton step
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
        x = (((((c[0]*q+c[1])*q+c[2])*q+c[3])*q+c[4])*q+c[5]) / ((((d[0]*q+d[1])*q+d[2])*q+d[3])*q+1)
    elif p <= phigh:
        q = p - 0.5; r = q*q
        x = (((((a[0]*r+a[1])*r+a[2])*r+a[3])*r+a[4])*r+a[5])*q / (((((b[0]*r+b[1])*r+b[2])*r+b[3])*r+b[4])*r+1)
    else:
        q = math.sqrt(-2 * math.log(1-p))
        x = -(((((c[0]*q+c[1])*q+c[2])*q+c[3])*q+c[4])*q+c[5]) / ((((d[0]*q+d[1])*q+d[2])*q+d[3])*q+1)
    # one Halley refinement
    e = norm_cdf(x) - p
    u = e * math.sqrt(2*math.pi) * math.exp(x*x/2)
    return x - u/(1 + x*u/2)

def _betacf(a, b, x):
    MAXIT, EPS, FPMIN = 200, 3e-14, 1e-300
    qab, qap, qam = a+b, a+1, a-1
    c = 1.0; d = 1 - qab*x/qap
    if abs(d) < FPMIN: d = FPMIN
    d = 1.0/d; h = d
    for m in range(1, MAXIT+1):
        m2 = 2*m
        aa = m*(b-m)*x/((qam+m2)*(a+m2))
        d = 1 + aa*d
        if abs(d) < FPMIN: d = FPMIN
        c = 1 + aa/c
        if abs(c) < FPMIN: c = FPMIN
        d = 1.0/d; h *= d*c
        aa = -(a+m)*(qab+m)*x/((a+m2)*(qap+m2))
        d = 1 + aa*d
        if abs(d) < FPMIN: d = FPMIN
        c = 1 + aa/c
        if abs(c) < FPMIN: c = FPMIN
        d = 1.0/d; dl = d*c; h *= dl
        if abs(dl-1) < EPS: break
    return h

def betainc(a, b, x):
    if x <= 0: return 0.0
    if x >= 1: return 1.0
    bt = math.exp(math.lgamma(a+b)-math.lgamma(a)-math.lgamma(b)
                  + a*math.log(x) + b*math.log(1-x))
    if x < (a+1)/(a+b+2):
        return bt*_betacf(a, b, x)/a
    return 1 - bt*_betacf(b, a, 1-x)/b

def t_sf(t, df):  # survival function P(T > t), t>=0 handled by symmetry
    x = df/(df + t*t)
    return 0.5*betainc(df/2, 0.5, x)

def t_p_two_sided(t, df):
    return min(1.0, 2*t_sf(abs(t), df))

def t_ppf(p, df):
    lo, hi = -100.0, 100.0
    for _ in range(200):
        mid = (lo+hi)/2
        cdf = 1 - t_sf(mid, df) if mid >= 0 else t_sf(-mid, df)
        if cdf < p: lo = mid
        else: hi = mid
    return (lo+hi)/2

def _gammainc_reg(a, x):
    if x <= 0: return 0.0
    if x < a+1:
        ap = a; s = 1.0/a; dl = s
        for _ in range(500):
            ap += 1; dl *= x/ap; s += dl
            if abs(dl) < abs(s)*1e-14: break
        return s*math.exp(-x + a*math.log(x) - math.lgamma(a))
    # continued fraction for Q
    tiny = 1e-300
    b = x+1-a; c = 1/tiny; d = 1/b; h = d
    for i in range(1, 500):
        an = -i*(i-a); b += 2
        d = an*d + b
        if abs(d) < tiny: d = tiny
        c = b + an/c
        if abs(c) < tiny: c = tiny
        d = 1/d; dl = d*c; h *= dl
        if abs(dl-1) < 1e-14: break
    return 1 - math.exp(-x + a*math.log(x) - math.lgamma(a))*h

def chi2_sf(x, df):
    return 1 - _gammainc_reg(df/2, x/2)

def f_sf(f, d1, d2):
    x = d2/(d2 + d1*f)
    return betainc(d2/2, d1/2, x)

# --------------------------------------------------------------------------
# Descriptive statistics and assumption checks
# --------------------------------------------------------------------------

def quantile(sorted_x, q):
    n = len(sorted_x)
    if n == 0: return float('nan')
    if n == 1: return sorted_x[0]
    pos = q*(n-1); lo = int(math.floor(pos)); hi = min(lo+1, n-1)
    return sorted_x[lo] + (sorted_x[hi]-sorted_x[lo])*(pos-lo)

def describe(x):
    xs = sorted(x); n = len(xs)
    mean = sum(xs)/n
    var = sum((v-mean)**2 for v in xs)/(n-1) if n > 1 else 0.0
    sd = math.sqrt(var)
    q1, med, q3 = quantile(xs, .25), quantile(xs, .5), quantile(xs, .75)
    iqr = q3-q1
    lo_f, hi_f = q1-1.5*iqr, q3+1.5*iqr
    outliers = [v for v in xs if v < lo_f or v > hi_f]
    skew = (sum((v-mean)**3 for v in xs)/n) / (var**1.5) if var > 0 else 0.0
    kurt = (sum((v-mean)**4 for v in xs)/n) / (var**2) - 3 if var > 0 else 0.0
    return {"n": n, "mean": mean, "sd": sd, "median": med, "q1": q1, "q3": q3,
            "min": xs[0], "max": xs[-1], "iqr": iqr,
            "iqr_outliers": outliers, "skewness": skew, "excess_kurtosis": kurt,
            "se_mean": sd/math.sqrt(n) if n else 0.0}

def dagostino_pearson(x):
    """D'Agostino-Pearson omnibus normality test (skewness + kurtosis transforms)."""
    n = len(x)
    if n < 8:
        return {"test": "D'Agostino-Pearson", "statistic": None, "p": None,
                "note": f"n={n} too small for omnibus normality test; skewness rule applies"}
    d = describe(x); g1, g2 = d["skewness"], d["excess_kurtosis"]
    # skewness z (D'Agostino 1970)
    Y = g1*math.sqrt((n+1)*(n+3)/(6*(n-2)))
    beta2 = 3*(n*n+27*n-70)*(n+1)*(n+3)/((n-2)*(n+5)*(n+7)*(n+9))
    W2 = -1 + math.sqrt(2*(beta2-1))
    delta = 1/math.sqrt(math.log(math.sqrt(W2)))
    alpha_ = math.sqrt(2/(W2-1))
    z1 = delta*math.log(Y/alpha_ + math.sqrt((Y/alpha_)**2 + 1)) if Y != 0 else 0.0
    # kurtosis z (Anscombe-Glynn)
    E = 3*(n-1)/(n+1)
    var_g2 = 24*n*(n-2)*(n-3)/((n+1)**2*(n+3)*(n+5))
    xx = (g2+3-E)/math.sqrt(var_g2)
    sqrt_beta1 = 6*(n*n-5*n+2)/((n+7)*(n+9))*math.sqrt(6*(n+3)*(n+5)/(n*(n-2)*(n-3)))
    A = 6 + (8/sqrt_beta1)*(2/sqrt_beta1 + math.sqrt(1+4/sqrt_beta1**2))
    denom = 1 + xx*math.sqrt(2/(A-4))
    z2 = ((1 - 2/(9*A)) - ((1-2/A)/denom)**(1/3)) / math.sqrt(2/(9*A)) if denom != 0 else 0.0
    K2 = z1*z1 + z2*z2
    return {"test": "D'Agostino-Pearson", "statistic": K2, "p": chi2_sf(K2, 2),
            "z_skew": z1, "z_kurtosis": z2}

def jarque_bera(x):
    """Jarque-Bera normality test (secondary evidence; asymptotic)."""
    n = len(x)
    if n < 8:
        return {"test": "Jarque-Bera", "statistic": None, "p": None,
                "note": f"n={n} too small; asymptotic test not reported"}
    d = describe(x)
    jb = n/6 * (d["skewness"]**2 + d["excess_kurtosis"]**2/4)
    return {"test": "Jarque-Bera", "statistic": jb, "p": chi2_sf(jb, 2)}

def anova_oneway(groups, label="One-way ANOVA"):
    k = len(groups); N = sum(len(g) for g in groups)
    means = [sum(g)/len(g) for g in groups]
    grand = sum(sum(g) for g in groups)/N
    ssb = sum(len(g)*(m-grand)**2 for g, m in zip(groups, means))
    ssw = sum(sum((v-m)**2 for v in g) for g, m in zip(groups, means))
    dfb, dfw = k-1, N-k
    F = (ssb/dfb)/(ssw/dfw) if ssw > 0 and dfw > 0 else 0.0
    return {"test": label, "statistic": F, "df": [dfb, dfw], "p": f_sf(F, dfb, dfw),
            "ss_between": ssb, "ss_within": ssw, "eta_squared": ssb/(ssb+ssw) if ssb+ssw else 0.0}

def welch_anova(groups):
    """Welch's heteroscedastic one-way ANOVA (normal but unequal variances)."""
    k = len(groups)
    ns = [len(g) for g in groups]
    means = [sum(g)/n for g, n in zip(groups, ns)]
    vars_ = [sum((v-m)**2 for v in g)/(n-1) if n > 1 else 0.0
             for g, m, n in zip(groups, means, ns)]
    if any(v == 0 for v in vars_):
        return {"test": "Welch ANOVA", "statistic": None, "p": None,
                "note": "zero within-group variance; Welch weights undefined"}
    w = [n/v for n, v in zip(ns, vars_)]
    W = sum(w)
    xbar = sum(wi*m for wi, m in zip(w, means))/W
    ssb = sum(wi*(m-xbar)**2 for wi, m in zip(w, means))/(k-1)
    lam = sum((1-wi/W)**2/(n-1) for wi, n in zip(w, ns))
    F = ssb/(1 + 2*(k-2)/(k*k-1)*lam)
    df1 = k-1
    df2 = (k*k-1)/(3*lam) if lam > 0 else float('inf')
    return {"test": "Welch ANOVA (heteroscedastic)", "statistic": F,
            "df": [df1, df2], "p": f_sf(F, df1, df2)}

def brown_forsythe(groups):
    """Median-centred Levene (Brown-Forsythe) variance-homogeneity test."""
    zs = []
    for g in groups:
        med = quantile(sorted(g), .5)
        zs.append([abs(v-med) for v in g])
    return anova_oneway(zs, label="Brown-Forsythe (median Levene)")

def normality_gate(x, alpha):
    """Returns (ok, evidence). Rule: fail if omnibus p<alpha (n>=8) or |skew|>1."""
    dp = dagostino_pearson(x)
    jb = jarque_bera(x)
    d = describe(x)
    fail = False; reasons = []
    if dp["p"] is not None and dp["p"] < alpha:
        fail = True; reasons.append(f"D'Agostino-Pearson p={dp['p']:.4g} < {alpha}")
    if abs(d["skewness"]) > 1:
        fail = True; reasons.append(f"|skewness|={abs(d['skewness']):.2f} > 1")
    if len(x) < 8:
        reasons.append(f"n={len(x)} < 8: normality not assessable, nonparametric default")
        fail = True
    borderline = (dp["p"] is not None and alpha <= dp["p"] < 2*alpha)
    return (not fail), {"dagostino_pearson": dp, "jarque_bera": jb,
                        "skewness": d["skewness"],
                        "excess_kurtosis": d["excess_kurtosis"],
                        "gate": "pass" if not fail else "fail",
                        "borderline": borderline, "reasons": reasons}

# --------------------------------------------------------------------------
# Tests
# --------------------------------------------------------------------------

def welch_t(a, b):
    na, nb = len(a), len(b)
    ma, mb = sum(a)/na, sum(b)/nb
    va = sum((v-ma)**2 for v in a)/(na-1); vb = sum((v-mb)**2 for v in b)/(nb-1)
    se = math.sqrt(va/na + vb/nb)
    t = (ma-mb)/se if se > 0 else 0.0
    df = (va/na+vb/nb)**2 / ((va/na)**2/(na-1) + (vb/nb)**2/(nb-1)) if se > 0 else na+nb-2
    return {"test": "Welch two-sample t", "statistic": t, "df": df,
            "p": t_p_two_sided(t, df), "mean_diff": ma-mb, "se": se}

def student_t(a, b):
    na, nb = len(a), len(b)
    ma, mb = sum(a)/na, sum(b)/nb
    va = sum((v-ma)**2 for v in a)/(na-1); vb = sum((v-mb)**2 for v in b)/(nb-1)
    sp2 = ((na-1)*va+(nb-1)*vb)/(na+nb-2)
    se = math.sqrt(sp2*(1/na+1/nb))
    t = (ma-mb)/se if se > 0 else 0.0
    return {"test": "Student two-sample t", "statistic": t, "df": na+nb-2,
            "p": t_p_two_sided(t, na+nb-2), "mean_diff": ma-mb, "se": se}

def paired_t(before, after):
    diffs = [a-b for a, b in zip(after, before)]
    n = len(diffs); md = sum(diffs)/n
    sd = math.sqrt(sum((v-md)**2 for v in diffs)/(n-1)) if n > 1 else 0.0
    se = sd/math.sqrt(n) if n else 0.0
    t = md/se if se > 0 else 0.0
    return {"test": "Paired t", "statistic": t, "df": n-1,
            "p": t_p_two_sided(t, n-1), "mean_diff": md, "se": se, "sd_diff": sd}

def _ranks(values):
    """Average ranks (1-based) with tie handling; returns ranks aligned to input."""
    order = sorted(range(len(values)), key=lambda i: values[i])
    ranks = [0.0]*len(values); i = 0
    while i < len(order):
        j = i
        while j+1 < len(order) and values[order[j+1]] == values[order[i]]:
            j += 1
        avg = (i+j)/2 + 1
        for k in range(i, j+1):
            ranks[order[k]] = avg
        i = j+1
    return ranks

def _tie_correction(values):
    counts = Counter(values)
    return sum(t**3 - t for t in counts.values())

def _mwu_exact_p(na, nb, Ua):
    """Exact two-sided Mann-Whitney p via DP over rank-sum counts (no ties)."""
    # counts[s] = number of ways to choose na ranks from 1..na+nb summing to s
    N = na+nb
    max_sum = sum(range(N-na+1, N+1))
    counts = [0]*(max_sum+1)
    counts[0] = 1
    chosen = [0]*(max_sum+1)
    # DP over ranks with count of chosen items tracked by polynomial trick:
    # dp[k][s]
    dp = [[0]*(max_sum+1) for _ in range(na+1)]
    dp[0][0] = 1
    for r in range(1, N+1):
        for k in range(min(r, na), 0, -1):
            row, prev = dp[k], dp[k-1]
            for s in range(max_sum-r, -1, -1):
                if prev[s]:
                    row[s+r] += prev[s]
    total = sum(dp[na])
    Ra = Ua + na*(na+1)//2
    le = sum(dp[na][:Ra+1])          # P(Ra' <= Ra)
    ge = sum(dp[na][Ra:])            # P(Ra' >= Ra)
    p = 2*min(le, ge)/total
    return min(1.0, p)

def mann_whitney(a, b):
    na, nb = len(a), len(b)
    vals = list(a)+list(b)
    ranks = _ranks(vals)
    Ra = sum(ranks[:na])
    Ua = Ra - na*(na+1)/2
    Ub = na*nb - Ua
    U = min(Ua, Ub)
    # rank-biserial correlation oriented as P(a>b)-P(a<b)
    r_rb = 1 - 2*Ub/(na*nb)
    has_ties = len(set(vals)) != len(vals)
    if not has_ties and na*nb <= 600:
        p = _mwu_exact_p(na, nb, int(round(Ua)))
        return {"test": "Mann-Whitney U (exact, no ties)",
                "statistic": U, "U_a": Ua, "p": p, "rank_biserial": r_rb,
                "method": "exact enumeration of rank-sum distribution"}
    mu = na*nb/2
    tie = _tie_correction(vals)
    var = na*nb/12 * ((na+nb+1) - tie/((na+nb)*(na+nb-1)))
    sd = math.sqrt(var) if var > 0 else 0.0
    z = (U - mu + 0.5)/sd if sd > 0 else 0.0  # continuity correction toward mu
    p = min(1.0, 2*norm_cdf(-abs(z))) if sd > 0 else 1.0
    return {"test": "Mann-Whitney U (normal approx., tie-corrected)",
            "statistic": U, "U_a": Ua, "z": z, "p": p, "rank_biserial": r_rb,
            "method": "normal approximation with tie and continuity correction"}

def _wilcoxon_exact_p(n, Wp):
    """Exact two-sided Wilcoxon signed-rank p via subset-sum DP (no ties)."""
    total_sum = n*(n+1)//2
    dp = [0]*(total_sum+1); dp[0] = 1
    for r in range(1, n+1):
        for s in range(total_sum-r, -1, -1):
            dp[s+r] += dp[s]
    total = 2**n
    le = sum(dp[:Wp+1]); ge = sum(dp[Wp:])
    return min(1.0, 2*min(le, ge)/total)

def wilcoxon_signed_rank(before, after):
    diffs = [a-b for a, b in zip(after, before) if a-b != 0]
    n = len(diffs)
    if n == 0:
        return {"test": "Wilcoxon signed-rank", "statistic": 0, "p": 1.0, "note": "all differences zero"}
    absd = [abs(d) for d in diffs]
    ranks = _ranks(absd)
    Wp = sum(r for r, d in zip(ranks, diffs) if d > 0)
    Wm = sum(r for r, d in zip(ranks, diffs) if d < 0)
    W = min(Wp, Wm)
    r_rb = (Wp-Wm)/(Wp+Wm) if (Wp+Wm) else 0.0
    has_ties = len(set(absd)) != len(absd)
    if not has_ties and n <= 30:
        p = _wilcoxon_exact_p(n, int(round(Wp)))
        return {"test": "Wilcoxon signed-rank (exact, no ties)",
                "statistic": W, "W_plus": Wp, "W_minus": Wm, "p": p,
                "matched_rank_biserial": r_rb,
                "method": "exact subset-sum enumeration"}
    mu = n*(n+1)/4
    tie = _tie_correction(absd)
    var = n*(n+1)*(2*n+1)/24 - tie/48
    sd = math.sqrt(var) if var > 0 else 0.0
    z = (W - mu + 0.5)/sd if sd > 0 else 0.0
    p = min(1.0, 2*norm_cdf(-abs(z))) if sd > 0 else 1.0
    return {"test": "Wilcoxon signed-rank (normal approx., tie-corrected)",
            "statistic": W, "W_plus": Wp, "W_minus": Wm, "z": z, "p": p,
            "matched_rank_biserial": r_rb,
            "method": "normal approximation with tie and continuity correction"}

def kruskal_wallis(groups):
    vals = [v for g in groups for v in g]
    ranks = _ranks(vals)
    N = len(vals); idx = 0; H = 0.0
    for g in groups:
        R = sum(ranks[idx:idx+len(g)]); idx += len(g)
        H += R*R/len(g)
    H = 12/(N*(N+1))*H - 3*(N+1)
    tie = _tie_correction(vals)
    denom = 1 - tie/(N**3 - N)
    H = H/denom if denom else H
    k = len(groups)
    eps2 = H/(N-1) if N > 1 else 0.0
    return {"test": "Kruskal-Wallis H (tie-corrected)", "statistic": H,
            "df": k-1, "p": chi2_sf(H, k-1), "epsilon_squared": eps2}

def chi_square(table):
    r = len(table); c = len(table[0])
    row_tot = [sum(row) for row in table]
    col_tot = [sum(table[i][j] for i in range(r)) for j in range(c)]
    N = sum(row_tot)
    chi2 = 0.0; min_exp = float('inf'); expected = []
    for i in range(r):
        erow = []
        for j in range(c):
            e = row_tot[i]*col_tot[j]/N
            erow.append(e); min_exp = min(min_exp, e)
            chi2 += (table[i][j]-e)**2/e
        expected.append(erow)
    df = (r-1)*(c-1)
    V = math.sqrt(chi2/(N*min(r-1, c-1))) if N and min(r-1, c-1) else 0.0
    n_cells_lt5 = sum(1 for row in expected for e in row if e < 5)
    out = {"test": "Pearson chi-square", "statistic": chi2, "df": df,
           "p": chi2_sf(chi2, df), "expected": expected, "min_expected": min_exp,
           "cells_expected_lt5": n_cells_lt5, "n_cells": r*c,
           "cramers_v": V, "n": N}
    if r == 2 and c == 2:
        out["fisher_exact_p"] = fisher_exact_2x2(table)
        a, b, cc, dd = table[0][0], table[0][1], table[1][0], table[1][1]
        if min(a, b, cc, dd) > 0:
            orr = (a*dd)/(b*cc)
            se = math.sqrt(1/a+1/b+1/cc+1/dd)
            out["odds_ratio"] = orr
            out["odds_ratio_ci95"] = [math.exp(math.log(orr)-1.959964*se),
                                      math.exp(math.log(orr)+1.959964*se)]
    return out

def chi_square_mc_p(table, reps=9999, seed=20261208):
    """Seeded Monte Carlo (permutation) p for chi-square with small expected counts."""
    r = len(table); c = len(table[0])
    row_tot = [sum(row) for row in table]
    col_labels = []
    for j in range(c):
        col_labels += [j]*sum(table[i][j] for i in range(r))
    obs = chi_square(table)["statistic"]
    rng = random.Random(seed)
    ge = 0
    for _ in range(reps):
        rng.shuffle(col_labels)
        t = [[0]*c for _ in range(r)]
        idx = 0
        for i in range(r):
            for _k in range(row_tot[i]):
                t[i][col_labels[idx]] += 1; idx += 1
        if chi_square(t)["statistic"] >= obs - 1e-12:
            ge += 1
    return (1+ge)/(1+reps)

def fisher_exact_2x2(table):
    a, b = table[0]; c, d = table[1]
    r1, c1, N = a+b, a+c, a+b+c+d
    def prob(x):
        # hypergeometric P(X=x) with margins fixed
        return math.exp(math.lgamma(c1+1)-math.lgamma(x+1)-math.lgamma(c1-x+1)
                        + math.lgamma(N-c1+1)-math.lgamma(r1-x+1)-math.lgamma(N-c1-r1+x+1)
                        - (math.lgamma(N+1)-math.lgamma(r1+1)-math.lgamma(N-r1+1)))
    p_obs = prob(a)
    lo = max(0, r1-(N-c1)); hi = min(r1, c1)
    return min(1.0, sum(prob(x) for x in range(lo, hi+1) if prob(x) <= p_obs*(1+1e-9)))

def pearson(x, y):
    n = len(x); mx, my = sum(x)/n, sum(y)/n
    sxy = sum((a-mx)*(b-my) for a, b in zip(x, y))
    sxx = sum((a-mx)**2 for a in x); syy = sum((b-my)**2 for b in y)
    r = sxy/math.sqrt(sxx*syy) if sxx and syy else 0.0
    t = r*math.sqrt((n-2)/(1-r*r)) if abs(r) < 1 and n > 2 else 0.0
    z = 0.5*math.log((1+r)/(1-r)) if abs(r) < 1 else 0.0
    sez = 1/math.sqrt(n-3) if n > 3 else float('inf')
    ci = [math.tanh(z-1.959964*sez), math.tanh(z+1.959964*sez)]
    return {"test": "Pearson correlation", "r": r, "statistic": t, "df": n-2,
            "p": t_p_two_sided(t, n-2), "ci95_fisher_z": ci}

def spearman(x, y):
    rx, ry = _ranks(x), _ranks(y)
    res = pearson(rx, ry)
    res["test"] = "Spearman rank correlation"
    res["rho"] = res.pop("r")
    return res

# --------------------------------------------------------------------------
# Effect sizes, intervals, detectable effects
# --------------------------------------------------------------------------

def cohens_d(a, b):
    na, nb = len(a), len(b)
    ma, mb = sum(a)/na, sum(b)/nb
    va = sum((v-ma)**2 for v in a)/(na-1); vb = sum((v-mb)**2 for v in b)/(nb-1)
    sp = math.sqrt(((na-1)*va+(nb-1)*vb)/(na+nb-2))
    d = (ma-mb)/sp if sp else 0.0
    J = 1 - 3/(4*(na+nb)-9)
    g = J*d
    se = math.sqrt(1/na + 1/nb + d*d/(2*(na+nb)))
    return {"cohens_d": d, "hedges_g": g,
            "d_ci95": [d-1.959964*se, d+1.959964*se], "pooled_sd": sp}

def mean_diff_ci(test_res, alpha=0.05):
    df = test_res["df"]; se = test_res["se"]; md = test_res["mean_diff"]
    crit = t_ppf(1-alpha/2, df)
    return [md-crit*se, md+crit*se]

def median_diff_ci(a, b):
    """Hodges-Lehmann median difference with normal-approx CI via order statistics."""
    diffs = sorted(x-y for x in a for y in b)
    m = len(diffs)
    hl = quantile(diffs, .5)
    na, nb = len(a), len(b)
    mu = na*nb/2; sd = math.sqrt(na*nb*(na+nb+1)/12)
    k = int(round(mu - 1.959964*sd))
    k = max(1, min(k, m))
    return {"hodges_lehmann_median_diff": hl,
            "ci95": [diffs[k-1], diffs[m-k]]}

def walsh_median_ci(diffs):
    """Paired Hodges-Lehmann pseudomedian (median of Walsh averages) + approx CI."""
    n = len(diffs)
    walsh = sorted((diffs[i]+diffs[j])/2 for i in range(n) for j in range(i, n))
    m = len(walsh)
    est = quantile(walsh, .5)
    mu = n*(n+1)/4; sd = math.sqrt(n*(n+1)*(2*n+1)/24)
    k = int(round(mu - 1.959964*sd))
    k = max(1, min(k, m))
    return {"pseudomedian": est, "ci95": [walsh[k-1], walsh[m-k]]}

def holm(pvals):
    m = len(pvals); order = sorted(range(m), key=lambda i: pvals[i])
    adj = [0.0]*m; running = 0.0
    for rank, i in enumerate(order):
        val = min(1.0, (m-rank)*pvals[i]); running = max(running, val)
        adj[i] = running
    return adj

def bh(pvals):
    m = len(pvals); order = sorted(range(m), key=lambda i: pvals[i], reverse=True)
    adj = [0.0]*m; running = 1.0
    for rank, i in enumerate(order):
        k = m-rank
        val = min(1.0, pvals[i]*m/k); running = min(running, val)
        adj[i] = running
    return adj

def _zsum(alpha, power=0.8):
    return norm_ppf(1-alpha/2) + norm_ppf(power)

def mde_two_group(na, nb, pooled_sd, alpha):
    d = _zsum(alpha)*math.sqrt(1/na + 1/nb)
    return {"power": 0.8, "alpha": alpha, "cohens_d": d,
            "raw_units": d*pooled_sd if pooled_sd else None,
            "note": "normal approximation; exact t-based value is slightly larger"}

def mde_paired(n, sd_diff, alpha):
    dz = _zsum(alpha)/math.sqrt(n)
    return {"power": 0.8, "alpha": alpha, "cohens_dz": dz,
            "raw_units": dz*sd_diff if sd_diff else None,
            "note": "normal approximation"}

def mde_correlation(n, alpha):
    r = math.tanh(_zsum(alpha)/math.sqrt(n-3)) if n > 3 else None
    return {"power": 0.8, "alpha": alpha, "r": r,
            "note": "Fisher-z approximation"}

# noncentrality lambda for one-way ANOVA F test, alpha=0.05, power=0.8 (df1 -> lambda)
_ANOVA_LAMBDA = {1: 7.85, 2: 9.63, 3: 10.90, 4: 11.94, 5: 12.83, 6: 13.62, 7: 14.35}

def mde_k_group(k, N, alpha):
    lam = _ANOVA_LAMBDA.get(k-1)
    if lam is None or alpha != 0.05:
        return {"power": 0.8, "alpha": alpha, "cohens_f": None,
                "note": "tabulated lambda only for alpha=0.05, df1<=7; not approximated otherwise"}
    f = math.sqrt(lam/N)
    return {"power": 0.8, "alpha": alpha, "cohens_f": f,
            "eta_squared_equiv": f*f/(1+f*f),
            "note": "from tabulated noncentrality lambda (Cohen), balanced-design approximation"}

# --------------------------------------------------------------------------
# OLS regression (normal equations, Gauss-Jordan with partial pivoting)
# --------------------------------------------------------------------------

def _percentile_ci(sorted_vals, alpha=0.05):
    if not sorted_vals:
        return None
    lo = quantile(sorted_vals, alpha/2)
    hi = quantile(sorted_vals, 1-alpha/2)
    return [lo, hi]

def _eta_squared(groups):
    allv = [v for g in groups for v in g]
    if not allv:
        return 0.0
    grand = sum(allv)/len(allv)
    ssb = sum(len(g)*(sum(g)/len(g)-grand)**2 for g in groups if g)
    sst = sum((v-grand)**2 for v in allv)
    return ssb/sst if sst else 0.0

def _omega_squared(groups):
    k = len(groups); N = sum(len(g) for g in groups)
    if k < 2 or N <= k:
        return None
    allv = [v for g in groups for v in g]
    grand = sum(allv)/N
    ssb = sum(len(g)*(sum(g)/len(g)-grand)**2 for g in groups if g)
    ssw = sum(sum((v-sum(g)/len(g))**2 for v in g) for g in groups if g)
    msw = ssw/(N-k)
    sst = ssb+ssw
    return (ssb-(k-1)*msw)/(sst+msw) if sst+msw else None

def _epsilon_squared(groups):
    """Kruskal-Wallis epsilon-squared without the p-value (bootstrap-fast)."""
    pooled = []
    for gi, g in enumerate(groups):
        for v in g:
            pooled.append((v, gi))
    pooled.sort(key=lambda t: t[0])
    N = len(pooled)
    if N < 3:
        return 0.0
    ranks = [0.0]*N
    i = 0
    tie_term = 0.0
    while i < N:
        j = i
        while j+1 < N and pooled[j+1][0] == pooled[i][0]:
            j += 1
        avg = (i+j)/2 + 1
        for m in range(i, j+1):
            ranks[m] = avg
        t = j-i+1
        if t > 1:
            tie_term += t**3 - t
        i = j+1
    rank_sums = [0.0]*len(groups)
    for (_v, gi), r in zip(pooled, ranks):
        rank_sums[gi] += r
    H = 12/(N*(N+1)) * sum(rank_sums[gi]**2/len(groups[gi])
                            for gi in range(len(groups)) if groups[gi]) - 3*(N+1)
    denom = 1 - tie_term/(N**3-N) if N**3 != N else 1.0
    if denom > 0:
        H /= denom
    return max(0.0, H/(N-1)) if N > 1 else 0.0

def bootstrap_group_effect_ci(groups, stat_fn, reps=1000, seed=20261208):
    """Stratified (within-group) percentile bootstrap CI for an omnibus effect."""
    rng = random.Random(seed)
    vals = []
    for _ in range(reps):
        boot = [[g[rng.randrange(len(g))] for _ in g] for g in groups]
        try:
            vals.append(stat_fn(boot))
        except Exception:
            continue
    vals.sort()
    return _percentile_ci(vals)

def cramers_v_ci(table, reps=1000, seed=20261208):
    """Pairs-bootstrap CI for Cramér's V (resample observed row/col pairs)."""
    pairs = []
    for i, row in enumerate(table):
        for j, c in enumerate(row):
            pairs.extend([(i, j)]*int(c))
    if not pairs:
        return None
    rng = random.Random(seed)
    R, C = len(table), len(table[0])
    vals = []
    for _ in range(reps):
        bt = [[0]*C for _ in range(R)]
        for _ in range(len(pairs)):
            i, j = pairs[rng.randrange(len(pairs))]
            bt[i][j] += 1
        try:
            vals.append(chi_square(bt)["cramers_v"])
        except Exception:
            continue
    vals.sort()
    return _percentile_ci(vals)

def wilson_ci(k, n, alpha=0.05):
    if n == 0:
        return None
    z = norm_ppf(1-alpha/2)
    phat = k/n
    denom = 1+z*z/n
    centre = (phat+z*z/(2*n))/denom
    half = z*math.sqrt(phat*(1-phat)/n + z*z/(4*n*n))/denom
    return [max(0.0, centre-half), min(1.0, centre+half)]

def risk_difference_ci(table):
    """2x2: risk difference (row0 - row1) for column 0, Newcombe-style via Wilson."""
    (a, b), (c, d) = table
    n1, n2 = a+b, c+d
    if n1 == 0 or n2 == 0:
        return None
    p1, p2 = a/n1, c/n2
    ci1, ci2 = wilson_ci(a, n1), wilson_ci(c, n2)
    lo = (p1-p2) - math.sqrt((p1-ci1[0])**2 + (ci2[1]-p2)**2)
    hi = (p1-p2) + math.sqrt((ci1[1]-p1)**2 + (p2-ci2[0])**2)
    return {"risk_difference": p1-p2, "ci95": [lo, hi],
            "rates": [p1, p2], "rate_ci95": [ci1, ci2]}

def _solve(A, b):
    """Solve Ax=b and also return A^-1. A: list of lists (n x n)."""
    n = len(A)
    M = [row[:] + [1.0 if i == j else 0.0 for j in range(n)] + [b[i]]
         for i, row in enumerate(A)]
    for col in range(n):
        piv = max(range(col, n), key=lambda r: abs(M[r][col]))
        if abs(M[piv][col]) < 1e-12:
            return None, None
        M[col], M[piv] = M[piv], M[col]
        pv = M[col][col]
        M[col] = [v/pv for v in M[col]]
        for r in range(n):
            if r != col and M[r][col] != 0:
                f = M[r][col]
                M[r] = [v - f*w for v, w in zip(M[r], M[col])]
    x = [M[i][-1] for i in range(n)]
    inv = [row[n:2*n] for row in M]
    return x, inv

def ols(Xcols, y, xnames, _depth=0):
    """Xcols: list of predictor columns (each list of floats). Adds intercept."""
    n = len(y); p = len(Xcols)
    X = [[1.0] + [Xcols[j][i] for j in range(p)] for i in range(n)]
    k = p+1
    XtX = [[sum(X[i][a]*X[i][b] for i in range(n)) for b in range(k)] for a in range(k)]
    Xty = [sum(X[i][a]*y[i] for i in range(n)) for a in range(k)]
    beta, inv = _solve(XtX, Xty)
    if beta is None:
        return {"status": "not_run", "reason": "design matrix singular (perfect collinearity); OLS not identifiable"}
    yhat = [sum(X[i][a]*beta[a] for a in range(k)) for i in range(n)]
    resid = [y[i]-yhat[i] for i in range(n)]
    ybar = sum(y)/n
    sst = sum((v-ybar)**2 for v in y)
    sse = sum(e*e for e in resid)
    df_res = n-k
    sigma2 = sse/df_res if df_res > 0 else 0.0
    r2 = 1-sse/sst if sst else 0.0
    adj_r2 = 1-(1-r2)*(n-1)/df_res if df_res > 0 else r2
    F = ((sst-sse)/p)/(sse/df_res) if p and sse and df_res > 0 else 0.0
    sd_y = math.sqrt(sst/(n-1)) if n > 1 else 0.0
    coefs = []
    names = ["(intercept)"] + list(xnames)
    for a in range(k):
        se = math.sqrt(sigma2*inv[a][a]) if inv[a][a] > 0 else 0.0
        t = beta[a]/se if se > 0 else 0.0
        crit = t_ppf(0.975, df_res) if df_res > 0 else 1.959964
        entry = {"term": names[a], "estimate": beta[a], "se": se, "t": t,
                 "p": t_p_two_sided(t, df_res) if df_res > 0 else None,
                 "ci95": [beta[a]-crit*se, beta[a]+crit*se]}
        if a >= 1:
            col = Xcols[a-1]; mc = sum(col)/n
            sd_x = math.sqrt(sum((v-mc)**2 for v in col)/(n-1)) if n > 1 else 0.0
            entry["standardized_beta"] = beta[a]*sd_x/sd_y if sd_y else None
        coefs.append(entry)
    # VIF via correlation-matrix inverse diagonal (VIF_j = (R^-1)_jj) — no recursion
    vifs = {}
    if p >= 2:
        sds = []
        for col in Xcols:
            mc = sum(col)/n
            sds.append(math.sqrt(sum((v-mc)**2 for v in col)))
        R = [[0.0]*p for _ in range(p)]
        for a in range(p):
            for b in range(p):
                if sds[a] == 0 or sds[b] == 0:
                    R[a][b] = 1.0 if a == b else 0.0
                else:
                    ma = sum(Xcols[a])/n; mb = sum(Xcols[b])/n
                    R[a][b] = sum((Xcols[a][i]-ma)*(Xcols[b][i]-mb) for i in range(n))/(sds[a]*sds[b])
        _x, Rinv = _solve([row[:] for row in R], [0.0]*p)
        for j in range(p):
            vifs[xnames[j]] = Rinv[j][j] if Rinv else float('inf')
    # HC3 heteroscedasticity-robust covariance + leverage / Cook's distance
    leverage = []
    for i in range(n):
        xi = X[i]
        h = sum(xi[a]*inv[a][b]*xi[b] for a in range(k) for b in range(k))
        leverage.append(min(max(h, 0.0), 0.999999))
    meat = [[0.0]*k for _ in range(k)]
    for i in range(n):
        w = (resid[i]/(1-leverage[i]))**2
        for a in range(k):
            for b in range(k):
                meat[a][b] += w*X[i][a]*X[i][b]
    hc3 = [[sum(inv[a][m]*meat[m][q]*inv[q][b] for m in range(k) for q in range(k))
            for b in range(k)] for a in range(k)]
    crit = t_ppf(0.975, df_res) if df_res > 0 else 1.959964
    for a, entry in enumerate(coefs):
        se_h = math.sqrt(hc3[a][a]) if hc3[a][a] > 0 else 0.0
        t_h = beta[a]/se_h if se_h > 0 else 0.0
        entry["se_hc3"] = se_h
        entry["t_hc3"] = t_h
        entry["p_hc3"] = t_p_two_sided(t_h, df_res) if df_res > 0 else None
        entry["ci95_hc3"] = [beta[a]-crit*se_h, beta[a]+crit*se_h]
        if a >= 1 and df_res > 0:
            # partial R^2 from the classical t statistic: t^2/(t^2+df) — exact, no refit
            t_cl = coefs[a]["t"]
            entry["partial_r_squared"] = t_cl*t_cl/(t_cl*t_cl+df_res)
    cooks = []
    for i in range(n):
        h = leverage[i]
        d = (resid[i]**2/(k*sigma2))*(h/(1-h)**2) if sigma2 > 0 else 0.0
        cooks.append(d)
    influence = {"max_leverage": max(leverage) if leverage else None,
                 "leverage_threshold_2k_n": 2*k/n if n else None,
                 "n_leverage_above_threshold": sum(1 for h in leverage if h > 2*k/n),
                 "max_cooks_d": max(cooks) if cooks else None,
                 "cooks_threshold_4_n": 4/n if n else None,
                 "n_cooks_above_threshold": sum(1 for d in cooks if d > 4/n),
                 "most_influential_index": cooks.index(max(cooks)) if cooks else None}
    return {"status": "complete", "n": n, "n_predictors": p,
            "r_squared": r2, "adj_r_squared": adj_r2,
            "f_statistic": F, "f_df": [p, df_res],
            "f_p": f_sf(F, p, df_res) if df_res > 0 else None,
            "residual_sd": math.sqrt(sigma2),
            "coefficients": coefs, "vif": vifs, "influence": influence,
            "residuals": resid}

# --------------------------------------------------------------------------
# Data loading and accounting
# --------------------------------------------------------------------------

def load_csv(path):
    with open(path, newline='', encoding='utf-8-sig') as f:
        sample = f.read(4096); f.seek(0)
        delim = '\t' if sample.count('\t') > sample.count(',') else ','
        rows = list(csv.DictReader(f, delimiter=delim))
    return rows

def load_sqlite(db_path, table):
    con = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    cur = con.execute(f'SELECT * FROM "{table}"')
    rows = [dict(r) for r in cur.fetchall()]
    cols = [d[0] for d in cur.description]
    con.close()
    return rows, cols

def sqlite_tables(db_path):
    con = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    cur = con.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")
    names = [r[0] for r in cur.fetchall()]
    con.close()
    return names

def is_missing(v, tokens):
    if v is None: return True
    return str(v).strip() in tokens

def to_float(v):
    try:
        return float(str(v).strip().replace(',', ''))
    except (ValueError, AttributeError):
        return None

def file_hash(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(65536), b''):
            h.update(chunk)
    return h.hexdigest()

def missingness_by_group(rows, outcome, group, tokens):
    """Test whether missingness of `outcome` differs across groups (MCAR screen)."""
    table_map = defaultdict(lambda: [0, 0])  # group -> [present, missing]
    for r in rows:
        g = r.get(group)
        if is_missing(g, tokens):
            continue
        g = str(g).strip()
        if is_missing(r.get(outcome), tokens) or to_float(r.get(outcome)) is None:
            table_map[g][1] += 1
        else:
            table_map[g][0] += 1
    labels = sorted(table_map)
    if len(labels) < 2:
        return None
    table = [table_map[l] for l in labels]
    if sum(row[1] for row in table) == 0:
        return {"groups": labels, "table_present_missing": table,
                "note": "no missing values; differential-missingness check not applicable"}
    chi = chi_square(table)
    p = chi["fisher_exact_p"] if len(labels) == 2 and chi["min_expected"] < 5 else chi["p"]
    return {"groups": labels, "table_present_missing": table,
            "test": "Fisher exact" if (len(labels) == 2 and chi["min_expected"] < 5) else "Pearson chi-square",
            "p": p,
            "missing_rate_by_group": {l: (table_map[l][1]/sum(table_map[l]) if sum(table_map[l]) else None)
                                      for l in labels},
            "note": "p < alpha suggests missingness is associated with group (not MCAR); complete-case estimates may be biased and this is reported, not hidden"}

def _recon(total, analysed, excl_missing, excl_nonnumeric=0, excl_other=0):
    return {"rows_total": total, "analysed": analysed,
            "excluded_missing": excl_missing,
            "excluded_nonnumeric": excl_nonnumeric,
            "excluded_other": excl_other,
            "balances": analysed + excl_missing + excl_nonnumeric + excl_other == total}

# --------------------------------------------------------------------------
# Analysis drivers
# --------------------------------------------------------------------------

def _sorted_labels(labels):
    """Sort group labels numerically when all parse as numbers (age levels
    1,3,7,14,... must not string-sort to 1,14,180,28,...)."""
    labs = list(labels)
    if labs and all(to_float(l) is not None for l in labs):
        return sorted(labs, key=lambda s: to_float(s))
    return sorted(labs)

def _group_values(rows, outcome, group, tokens):
    groups = defaultdict(list); missing = Counter(); nonnumeric = Counter()
    group_missing = 0
    for r in rows:
        g = r.get(group)
        if is_missing(g, tokens):
            group_missing += 1; continue
        v = r.get(outcome)
        if is_missing(v, tokens):
            missing[str(g).strip()] += 1; continue
        fv = to_float(v)
        if fv is None:
            nonnumeric[str(g).strip()] += 1; continue
        groups[str(g).strip()].append(fv)
    return groups, missing, nonnumeric, group_missing

def _group_descriptives(groups, labels):
    out = {}
    for lab in labels:
        d = describe(groups[lab])
        out[lab] = {k: d[k] for k in
                    ("n", "mean", "sd", "median", "q1", "q3", "min", "max",
                     "iqr", "skewness", "excess_kurtosis", "se_mean")}
        out[lab]["n_iqr_outliers"] = len(d["iqr_outliers"])
        out[lab]["iqr_outlier_values"] = d["iqr_outliers"]
    return out

def _drop_outliers(vals):
    d = describe(vals); lo = d["q1"]-1.5*d["iqr"]; hi = d["q3"]+1.5*d["iqr"]
    return [v for v in vals if lo <= v <= hi]

def _parse_date(v):
    s = str(v).strip()
    for fmt_ in ("%Y-%m-%d", "%Y/%m/%d", "%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S"):
        try:
            import datetime
            return datetime.datetime.strptime(s[:19], fmt_).date()
        except (ValueError, TypeError):
            continue
    return None

def run_descriptive(rows, spec_a, tokens, alpha, log):
    variables = spec_a.get("variables") or []
    group_by = spec_a.get("group_by")
    res = {"name": spec_a["name"], "kind": "descriptive",
           "primary": bool(spec_a.get("primary")),
           "variables": {}, "group_by": group_by,
           "conventions": "sample SD (n-1); quartiles by linear interpolation; missing excluded from denominators and counted separately; percentages carry count and base; categorical variables get frequency tables with Wilson CIs; date variables get range/span summaries"}
    any_ok = False
    rows_with_any = 0
    for var in variables:
        entry = {"overall": None, "by_group": None}
        vals_all = []
        nmiss = nnon = ncens = 0
        groups = defaultdict(list)
        raw_vals = []
        dates = []
        for r in rows:
            v = r.get(var)
            if is_missing(v, tokens):
                nmiss += 1; continue
            raw_vals.append(str(v).strip())
            if str(v).strip().startswith(("<", ">", "≤", "≥")):
                ncens += 1; continue
            fv = to_float(v)
            if fv is None:
                d = _parse_date(v)
                if d is not None:
                    dates.append(d)
                else:
                    nnon += 1
                continue
            vals_all.append(fv)
            if group_by and not is_missing(r.get(group_by), tokens):
                groups[str(r.get(group_by)).strip()].append(fv)
        entry["n_missing"] = nmiss
        entry["n_nonnumeric"] = nnon
        entry["n_censored"] = ncens
        entry["missing_percent"] = 100*nmiss/len(rows) if rows else None
        entry["n_reconciliation"] = _recon(len(rows), len(vals_all)+len(dates),
                                           nmiss, nnon, ncens)
        if vals_all:
            rows_with_any += 1
            d = describe(vals_all)
            entry["overall"] = {k: d[k] for k in
                                ("n", "mean", "sd", "median", "q1", "q3", "min", "max",
                                 "iqr", "skewness", "excess_kurtosis", "se_mean")}
            entry["overall"]["n_iqr_outliers"] = len(d["iqr_outliers"])
            entry["overall"]["iqr_outlier_values"] = d["iqr_outliers"]
            any_ok = True
            if group_by and groups:
                entry["by_group"] = _group_descriptives(groups, sorted(groups))
                mbg = missingness_by_group(rows, var, group_by, tokens)
                if mbg: entry["missingness_by_group"] = mbg
        elif dates:
            rows_with_any += 1
            any_ok = True
            dates_sorted = sorted(dates)
            entry["date_summary"] = {"n": len(dates),
                                     "min": str(dates_sorted[0]), "max": str(dates_sorted[-1]),
                                     "span_days": (dates_sorted[-1]-dates_sorted[0]).days,
                                     "median": str(dates_sorted[len(dates_sorted)//2])}
        else:
            # categorical frequency table (counts, bases, Wilson CIs)
            cnt = Counter(raw_vals)
            base = sum(cnt.values())
            if base:
                rows_with_any += 1
                any_ok = True
                entry["frequency_table"] = {
                    k: {"count": c, "base": base, "percent": round(100*c/base, 2),
                        "wilson_ci95": wilson_ci(c, base)}
                    for k, c in cnt.most_common()}
                entry["n_distinct"] = len(cnt)
            else:
                entry["note"] = "no usable values; descriptive statistics not computable"
        res["variables"][var] = entry
    res["status"] = "complete" if any_ok else "not_run"
    if not any_ok:
        res["reason"] = "none of the declared variables has usable values"
    res["n_reconciliation"] = _recon(len(rows), len(rows), 0)
    res["n_reconciliation"]["note"] = ("all rows inventoried; per-variable analysed/excluded counts "
                                       "are in variables[*].n_reconciliation")
    res["chart"] = "histogram per numeric variable; frequency bars for categorical variables"
    log.append(f"{spec_a['name']}: descriptive statistics for {len(variables)} variable(s)"
               + (f" by {group_by}" if group_by else ""))
    return res

def run_two_group(rows, spec_a, tokens, alpha, log):
    outcome, group = spec_a["outcome"], spec_a["group"]
    groups, missing, nonnumeric, group_missing = _group_values(rows, outcome, group, tokens)
    labels = _sorted_labels(groups)
    res = {"name": spec_a["name"], "kind": "two_group", "outcome": outcome,
           "group": group, "primary": bool(spec_a.get("primary")),
           "missing_by_group": dict(missing), "nonnumeric_by_group": dict(nonnumeric),
           "groups": {}}
    analysed = sum(len(v) for v in groups.values())
    res["n_reconciliation"] = _recon(len(rows), analysed, sum(missing.values()),
                                     sum(nonnumeric.values()), group_missing)
    mbg = missingness_by_group(rows, outcome, group, tokens)
    if mbg: res["missingness_by_group"] = mbg
    if len(labels) != 2:
        res["status"] = "not_run"
        res["reason"] = f"two_group requires exactly 2 groups, found {len(labels)}: {labels}"
        return res
    a, b = groups[labels[0]], groups[labels[1]]
    res["groups"] = _group_descriptives(groups, labels)
    if len(a) < 3 or len(b) < 3:
        res["status"] = "not_run"
        res["reason"] = f"group size below 3 (n={len(a)}, {len(b)}); descriptive only"
        return res
    ok_a, ev_a = normality_gate(a, alpha)
    ok_b, ev_b = normality_gate(b, alpha)
    bf = brown_forsythe([a, b])
    res["assumption_checks"] = {
        f"normality[{labels[0]}]": ev_a, f"normality[{labels[1]}]": ev_b,
        "variance_brown_forsythe": {"statistic": bf["statistic"], "df": bf["df"], "p": bf["p"]}}
    eff_d = cohens_d(a, b)
    res["minimum_detectable_effect"] = mde_two_group(len(a), len(b), eff_d["pooled_sd"], alpha)
    if ok_a and ok_b:
        chosen = welch_t(a, b)
        rule = "both groups pass normality gate -> Welch t (Welch is the default; it does not assume equal variances, so the Brown-Forsythe result is reported but does not switch the test)"
        res["headline_effect"] = {"measure": f"mean difference ({labels[0]} - {labels[1]})",
                                  "estimate": chosen["mean_diff"],
                                  "ci95": mean_diff_ci(chosen, alpha),
                                  "cohens_d": eff_d["cohens_d"], "hedges_g": eff_d["hedges_g"],
                                  "d_ci95": eff_d["d_ci95"]}
        alt = mann_whitney(a, b)
        res["sensitivity_alternative_test"] = {
            "test": alt["test"], "p": alt["p"],
            "note": "nonparametric sensitivity; headline remains the rule-selected test"}
    else:
        chosen = mann_whitney(a, b)
        rule = "normality gate failed for at least one group -> Mann-Whitney U by pre-declared rule (not by significance)"
        hl = median_diff_ci(a, b)
        res["headline_effect"] = {"measure": f"Hodges-Lehmann median difference ({labels[0]} - {labels[1]})",
                                  "estimate": hl["hodges_lehmann_median_diff"],
                                  "ci95": hl["ci95"],
                                  "rank_biserial_r": chosen["rank_biserial"],
                                  "cohens_d_for_reference": eff_d["cohens_d"],
                                  "d_ci95_for_reference": eff_d["d_ci95"]}
        alt = welch_t(a, b)
        res["sensitivity_alternative_test"] = {
            "test": alt["test"], "p": alt["p"],
            "note": "parametric sensitivity; headline remains the rule-selected test"}
    res["test_selection_rule"] = rule
    res["test"] = {k: chosen[k] for k in chosen if k not in ("se",)}
    res["p_raw"] = chosen["p"]
    a2, b2 = _drop_outliers(a), _drop_outliers(b)
    if (len(a2), len(b2)) != (len(a), len(b)) and len(a2) >= 3 and len(b2) >= 3:
        sens = welch_t(a2, b2) if chosen["test"].startswith("Welch") else mann_whitney(a2, b2)
        res["sensitivity_excluding_iqr_outliers"] = {
            "n": [len(a2), len(b2)], "p": sens["p"],
            "note": "outliers are retained in the primary analysis; this row shows whether the conclusion depends on them"}
    res["status"] = "complete"
    res["chart"] = "strip + box per group (points shown; n small enough to see every observation)" \
        if max(len(a), len(b)) <= 200 else "box + histogram per group"
    log.append(f"{spec_a['name']}: {rule}")
    return res

def run_paired(rows, spec_a, tokens, alpha, log):
    before_c, after_c = spec_a["before"], spec_a["after"]
    before, after, nmiss = [], [], 0
    for r in rows:
        bv, av = r.get(before_c), r.get(after_c)
        if is_missing(bv, tokens) or is_missing(av, tokens):
            nmiss += 1; continue
        fb, fa = to_float(bv), to_float(av)
        if fb is None or fa is None:
            nmiss += 1; continue
        before.append(fb); after.append(fa)
    res = {"name": spec_a["name"], "kind": "paired", "before": before_c, "after": after_c,
           "primary": bool(spec_a.get("primary")), "n_pairs": len(before),
           "n_incomplete_pairs_excluded": nmiss}
    res["n_reconciliation"] = _recon(len(rows), len(before), nmiss)
    if len(before) < 3:
        res["status"] = "not_run"; res["reason"] = "fewer than 3 complete pairs"
        return res
    diffs = [a-b for a, b in zip(after, before)]
    res["descriptives"] = {"before": {k: describe(before)[k] for k in ("n","mean","sd","median","q1","q3")},
                           "after": {k: describe(after)[k] for k in ("n","mean","sd","median","q1","q3")},
                           "differences": {k: describe(diffs)[k] for k in ("n","mean","sd","median","q1","q3","skewness")}}
    ok, ev = normality_gate(diffs, alpha)
    res["assumption_checks"] = {"normality_of_differences": ev}
    sd_diff = describe(diffs)["sd"]
    res["minimum_detectable_effect"] = mde_paired(len(diffs), sd_diff, alpha)
    if ok:
        chosen = paired_t(before, after)
        rule = "differences pass normality gate -> paired t"
        dz = chosen["mean_diff"]/chosen["sd_diff"] if chosen["sd_diff"] else 0.0
        res["headline_effect"] = {"measure": "mean change (after - before)",
                                  "estimate": chosen["mean_diff"],
                                  "ci95": mean_diff_ci(chosen, alpha), "cohens_dz": dz}
        alt = wilcoxon_signed_rank(before, after)
        res["sensitivity_alternative_test"] = {"test": alt["test"], "p": alt["p"],
            "note": "nonparametric sensitivity; headline remains the rule-selected test"}
    else:
        chosen = wilcoxon_signed_rank(before, after)
        rule = "differences fail normality gate -> Wilcoxon signed-rank by rule"
        wm = walsh_median_ci(diffs)
        res["headline_effect"] = {"measure": "Hodges-Lehmann pseudomedian of paired differences (after - before)",
                                  "estimate": wm["pseudomedian"], "ci95": wm["ci95"],
                                  "matched_rank_biserial": chosen.get("matched_rank_biserial")}
        alt = paired_t(before, after)
        res["sensitivity_alternative_test"] = {"test": alt["test"], "p": alt["p"],
            "note": "parametric sensitivity; headline remains the rule-selected test"}
    res["test_selection_rule"] = rule
    res["test"] = {k: chosen[k] for k in chosen if k not in ("se", "sd_diff")}
    res["p_raw"] = chosen["p"]
    res["status"] = "complete"
    res["chart"] = "paired slope plot (one line per pair) + difference histogram"
    log.append(f"{spec_a['name']}: {rule}")
    return res

def run_k_group(rows, spec_a, tokens, alpha, log):
    outcome, group = spec_a["outcome"], spec_a["group"]
    groups, missing, nonnumeric, group_missing = _group_values(rows, outcome, group, tokens)
    labels = _sorted_labels(groups)
    res = {"name": spec_a["name"], "kind": "k_group", "outcome": outcome, "group": group,
           "primary": bool(spec_a.get("primary")), "groups": {}}
    analysed = sum(len(v) for v in groups.values())
    res["n_reconciliation"] = _recon(len(rows), analysed, sum(missing.values()),
                                     sum(nonnumeric.values()), group_missing)
    mbg = missingness_by_group(rows, outcome, group, tokens)
    if mbg: res["missingness_by_group"] = mbg
    if len(labels) < 3:
        res["status"] = "not_run"; res["reason"] = f"k_group requires >=3 groups, found {len(labels)}"
        return res
    glist = [groups[l] for l in labels]
    if any(len(g) < 3 for g in glist):
        res["groups"] = _group_descriptives(groups, labels)
        res["status"] = "not_run"
        res["reason"] = "at least one group has n<3; descriptive only"
        return res
    res["groups"] = _group_descriptives(groups, labels)
    gates = {}; all_ok = True
    for lab, vals in zip(labels, glist):
        ok, ev = normality_gate(vals, alpha); gates[lab] = ev; all_ok = all_ok and ok
    bf = brown_forsythe(glist)
    # residual normality (ANOVA assumption concerns residuals, not raw groups)
    residuals = [v-sum(g)/len(g) for g in glist for v in g]
    res_ok, res_ev = normality_gate(residuals, alpha)
    res["assumption_checks"] = {"normality": gates,
        "residual_normality": res_ev,
        "variance_brown_forsythe": {"statistic": bf["statistic"], "df": bf["df"], "p": bf["p"]}}
    N = sum(len(g) for g in glist)
    res["minimum_detectable_effect"] = mde_k_group(len(labels), N, alpha)
    if all_ok and bf["p"] >= alpha:
        chosen = anova_oneway(glist)
        rule = "all groups pass normality gate and Brown-Forsythe does not reject equal variances -> one-way ANOVA"
        eff = {"eta_squared": chosen["eta_squared"],
               "eta_squared_ci95": bootstrap_group_effect_ci(glist, _eta_squared),
               "omega_squared": _omega_squared(glist),
               "ci_method": "stratified percentile bootstrap (1000 reps, seed 20261208)"}
        pair_test = "welch"
    elif all_ok:
        chosen = welch_anova(glist)
        rule = "all groups pass normality gate but Brown-Forsythe rejects equal variances -> Welch ANOVA (heteroscedastic) by rule"
        base = anova_oneway(glist)
        eff = {"eta_squared_from_classic_decomposition": base["eta_squared"],
               "eta_squared_ci95": bootstrap_group_effect_ci(glist, _eta_squared),
               "omega_squared": _omega_squared(glist),
               "ci_method": "stratified percentile bootstrap (1000 reps, seed 20261208); eta-squared from the classic decomposition, reported with the Welch omnibus"}
        pair_test = "welch"
    else:
        chosen = kruskal_wallis(glist)
        rule = "normality gate failed for at least one group -> Kruskal-Wallis by rule"
        eff = {"epsilon_squared": chosen["epsilon_squared"],
               "epsilon_squared_ci95": bootstrap_group_effect_ci(glist, _epsilon_squared),
               "ci_method": "stratified percentile bootstrap (1000 reps, seed 20261208)"}
        pair_test = "mw"
    res["test_selection_rule"] = rule
    res["test"] = {k: chosen[k] for k in chosen if k not in ("ss_between", "ss_within")}
    _est = eff.get("eta_squared", eff.get("eta_squared_from_classic_decomposition",
                                          eff.get("epsilon_squared")))
    _ci = eff.get("eta_squared_ci95", eff.get("epsilon_squared_ci95"))
    _meas = ("eta-squared (share of variance between groups)" if "eta_squared" in eff
             or "eta_squared_from_classic_decomposition" in eff
             else "epsilon-squared (rank-based effect size)")
    res["headline_effect"] = {"measure": _meas, "estimate": _est, "ci95": _ci, **eff}
    res["p_raw"] = chosen["p"]
    # outlier sensitivity: rerun the same omnibus family without IQR outliers
    trimmed = [_drop_outliers(g) for g in glist]
    if [len(t) for t in trimmed] != [len(g) for g in glist] and all(len(t) >= 3 for t in trimmed):
        if pair_test == "welch":
            sens = anova_oneway(trimmed) if bf["p"] >= alpha else welch_anova(trimmed)
        else:
            sens = kruskal_wallis(trimmed)
        res["sensitivity_excluding_iqr_outliers"] = {
            "n": [len(t) for t in trimmed], "test": sens["test"], "p": sens["p"],
            "note": "outliers are retained in the primary analysis; this row shows whether the omnibus conclusion depends on them"}
    pairs = []
    for i in range(len(labels)):
        for j in range(i+1, len(labels)):
            if pair_test == "welch":
                t = welch_t(glist[i], glist[j]); pairs.append(
                    {"pair": [labels[i], labels[j]], "test": "Welch t", "p_raw": t["p"],
                     "mean_diff": t["mean_diff"], "ci95": mean_diff_ci(t, alpha)})
            else:
                t = mann_whitney(glist[i], glist[j]); hl = median_diff_ci(glist[i], glist[j])
                pairs.append(
                    {"pair": [labels[i], labels[j]], "test": "Mann-Whitney U", "p_raw": t["p"],
                     "hodges_lehmann_median_diff": hl["hodges_lehmann_median_diff"],
                     "ci95": hl["ci95"], "rank_biserial_r": t["rank_biserial"]})
    adj = holm([p["p_raw"] for p in pairs])
    for p, a_ in zip(pairs, adj): p["p_holm"] = a_
    res["pairwise_followups_holm"] = pairs
    res["status"] = "complete"
    res["chart"] = "box + strip per group, ordered by group median"
    log.append(f"{spec_a['name']}: {rule}")
    return res

def run_categorical(rows, spec_a, tokens, alpha, log):
    rc, cc = spec_a["row"], spec_a["col"]
    counts = Counter(); nmiss = 0
    for r in rows:
        rv, cv = r.get(rc), r.get(cc)
        if is_missing(rv, tokens) or is_missing(cv, tokens):
            nmiss += 1; continue
        counts[(str(rv).strip(), str(cv).strip())] += 1
    rlabels = sorted({k[0] for k in counts}); clabels = sorted({k[1] for k in counts})
    table = [[counts.get((r_, c_), 0) for c_ in clabels] for r_ in rlabels]
    res = {"name": spec_a["name"], "kind": "categorical", "row": rc, "col": cc,
           "primary": bool(spec_a.get("primary")), "n_excluded_missing": nmiss,
           "row_labels": rlabels, "col_labels": clabels, "table": table}
    res["n_reconciliation"] = _recon(len(rows), sum(sum(r_) for r_ in table), nmiss)
    if len(rlabels) < 2 or len(clabels) < 2:
        res["status"] = "not_run"; res["reason"] = "need at least 2x2 table"
        return res
    chi = chi_square(table)
    res["assumption_checks"] = {"min_expected_count": chi["min_expected"],
        "cells_expected_lt5": chi["cells_expected_lt5"], "n_cells": chi["n_cells"],
        "rule": "chi-square approximation requires expected counts >= 5 in (nearly) all cells; 2x2 with small expected -> Fisher exact headline; larger tables with small expected -> seeded Monte Carlo permutation p headline"}
    headline_p = chi["p"]; chosen = "Pearson chi-square"
    if len(rlabels) == 2 and len(clabels) == 2 and chi["min_expected"] < 5:
        headline_p = chi["fisher_exact_p"]; chosen = "Fisher exact (min expected < 5)"
    elif chi["min_expected"] < 5 or chi["cells_expected_lt5"] > 0.2*chi["n_cells"]:
        headline_p = chi_square_mc_p(table)
        chosen = "Pearson chi-square with Monte Carlo permutation p (seeded, 9999 reps; small expected counts)"
        res["monte_carlo"] = {"reps": 9999, "seed": 20261208, "p": headline_p,
                              "asymptotic_p_for_reference": chi["p"]}
    res["test"] = {k: chi[k] for k in chi if k != "expected"}
    res["expected_counts"] = chi["expected"]
    res["headline_test"] = chosen
    res["headline_effect"] = {"measure": "Cramér's V", "estimate": chi["cramers_v"],
                              "ci95": cramers_v_ci(table),
                              "ci_method": "pairs percentile bootstrap (1000 reps, seed 20261208)"}
    if "odds_ratio" in chi:
        res["headline_effect"]["odds_ratio"] = chi["odds_ratio"]
        res["headline_effect"]["odds_ratio_ci95"] = chi["odds_ratio_ci95"]
    if len(rlabels) == 2 and len(clabels) == 2:
        # event column: prefer an explicit positive label, else the first column
        _pos = ("yes", "true", "1", "positive", "event", "是", "阳性", "有")
        ev_idx = next((j for j, c in enumerate(clabels)
                       if c.strip().lower() in _pos), 0)
        ev_table = table if ev_idx == 0 else [[row[1], row[0]] for row in table]
        rd = risk_difference_ci(ev_table)
        if rd:
            rd["contrast"] = f"P({clabels[ev_idx]} | {rlabels[0]}) - P({clabels[ev_idx]} | {rlabels[1]})"
            res["headline_effect"]["risk_difference"] = rd
    # per-row proportions with Wilson CIs (counts and bases always shown)
    res["row_proportions"] = {}
    for i, rl in enumerate(rlabels):
        base = sum(table[i])
        res["row_proportions"][rl] = {
            clabels[j]: {"count": table[i][j], "base": base,
                         "percent": round(100*table[i][j]/base, 2) if base else None,
                         "wilson_ci95": wilson_ci(table[i][j], base)}
            for j in range(len(clabels))}
    res["p_raw"] = headline_p
    res["row_percent"] = [[round(100*v/sum(row), 2) if sum(row) else None for v in row] for row in table]
    res["status"] = "complete"
    res["chart"] = "100% stacked bar by row group with counts labelled (mosaic if both margins matter)"
    log.append(f"{spec_a['name']}: {chosen}; min expected={chi['min_expected']:.2f}")
    return res

def run_correlation(rows, spec_a, tokens, alpha, log):
    xc, yc = spec_a["x"], spec_a["y"]
    x, y, nmiss = [], [], 0
    for r in rows:
        xv, yv = r.get(xc), r.get(yc)
        if is_missing(xv, tokens) or is_missing(yv, tokens) or to_float(xv) is None or to_float(yv) is None:
            nmiss += 1; continue
        x.append(to_float(xv)); y.append(to_float(yv))
    res = {"name": spec_a["name"], "kind": "correlation", "x": xc, "y": yc,
           "primary": bool(spec_a.get("primary")), "n_pairs": len(x),
           "n_excluded_missing": nmiss}
    res["n_reconciliation"] = _recon(len(rows), len(x), nmiss)
    if len(x) < 4:
        res["status"] = "not_run"; res["reason"] = "fewer than 4 complete pairs"
        return res
    okx, evx = normality_gate(x, alpha); oky, evy = normality_gate(y, alpha)
    res["assumption_checks"] = {"normality_x": evx, "normality_y": evy,
        "note": "Pearson requires approximate bivariate normality/linearity; the gate uses marginal normality as a screen and the scatterplot must be inspected"}
    res["minimum_detectable_effect"] = mde_correlation(len(x), alpha)
    if okx and oky:
        chosen = pearson(x, y); rule = "both marginals pass normality gate -> Pearson (inspect scatterplot for linearity)"
        res["headline_effect"] = {"measure": "Pearson r", "estimate": chosen["r"],
                                  "ci95": chosen["ci95_fisher_z"]}
        alt = spearman(x, y)
        res["sensitivity_alternative_test"] = {"test": alt["test"], "p": alt["p"],
            "note": "rank-based sensitivity; headline remains the rule-selected test"}
    else:
        chosen = spearman(x, y); rule = "normality gate failed -> Spearman by rule"
        res["headline_effect"] = {"measure": "Spearman rho", "estimate": chosen["rho"],
                                  "ci95": chosen["ci95_fisher_z"]}
        alt = pearson(x, y)
        res["sensitivity_alternative_test"] = {"test": alt["test"], "p": alt["p"],
            "note": "parametric sensitivity; headline remains the rule-selected test"}
    res["test_selection_rule"] = rule
    res["test"] = {k: chosen[k] for k in chosen if k != "ci95_fisher_z"}
    res["p_raw"] = chosen["p"]
    # linearity + influence diagnostics (a correlation is not a shape check by itself)
    try:
        quad = ols([x, [v*v for v in x]], y, [xc, f"{xc}^2"], _depth=1)
        qterm = next((c for c in quad.get("coefficients", []) if c["term"] == f"{xc}^2"), None)
        lin = ols([x], y, [xc], _depth=1)
        res["linearity_check"] = {
            "quadratic_term_p": qterm["p"] if qterm else None,
            "r_squared_linear": lin.get("r_squared"),
            "r_squared_quadratic": quad.get("r_squared"),
            "note": "quadratic-term p < alpha suggests curvature; report the scatterplot shape and consider Spearman/segmented reading rather than a single linear coefficient"}
    except Exception:
        res["linearity_check"] = {"note": "quadratic linearity check not computable for this pair"}
    base_r = pearson(x, y)["r"] if len(x) >= 4 else None
    if base_r is not None and len(x) >= 5:
        worst = (0.0, None)
        for i in range(len(x)):
            xs = x[:i]+x[i+1:]; ys = y[:i]+y[i+1:]
            if describe(xs)["sd"] == 0 or describe(ys)["sd"] == 0:
                continue
            d = abs(pearson(xs, ys)["r"]-base_r)
            if d > worst[0]:
                worst = (d, i)
        res["influence_check"] = {"leave_one_out_max_abs_delta_r": worst[0],
                                  "most_influential_pair_index": worst[1],
                                  "note": "a large leave-one-out change means one observation drives the association; inspect it before reporting"}
    res["status"] = "complete"
    res["chart"] = "scatterplot with marginal distributions; never a bar chart of means for a correlation"
    log.append(f"{spec_a['name']}: {rule}")
    return res

def run_regression(rows, spec_a, tokens, alpha, log):
    yc = spec_a["y"]; xnames = list(spec_a["x"])
    y = []; Xcols = [[] for _ in xnames]; nmiss = 0
    for r in rows:
        vals = [r.get(yc)] + [r.get(xn) for xn in xnames]
        if any(is_missing(v, tokens) or to_float(v) is None for v in vals):
            nmiss += 1; continue
        y.append(to_float(vals[0]))
        for j, v in enumerate(vals[1:]):
            Xcols[j].append(to_float(v))
    res = {"name": spec_a["name"], "kind": "regression", "y": yc, "x": xnames,
           "primary": bool(spec_a.get("primary")), "n": len(y),
           "n_excluded_incomplete": nmiss}
    res["n_reconciliation"] = _recon(len(rows), len(y), nmiss)
    if len(y) < len(xnames) + 3:
        res["status"] = "not_run"
        res["reason"] = f"n={len(y)} too small for {len(xnames)} predictors (need residual df >= 2)"
        return res
    if describe(y)["sd"] == 0:
        res["status"] = "not_run"; res["reason"] = "outcome has zero variance"
        return res
    fit = ols(Xcols, y, xnames)
    if fit.get("status") != "complete":
        res["status"] = "not_run"; res["reason"] = fit.get("reason", "OLS failed")
        return res
    resid = fit.pop("residuals")
    ok_res, ev_res = normality_gate(resid, alpha)
    # heteroscedasticity screen: |resid| vs fitted correlation
    yhat = [y[i]-resid[i] for i in range(len(y))]
    het = spearman([abs(e) for e in resid], yhat)
    max_vif = max(fit["vif"].values()) if fit["vif"] else None
    res["assumption_checks"] = {
        "residual_normality": ev_res,
        "heteroscedasticity_screen": {"test": "Spearman(|residual|, fitted)",
                                      "rho": het["rho"], "p": het["p"],
                                      "note": "p < alpha suggests heteroscedasticity; OLS point estimates remain unbiased but SEs/p-values are optimistic — flagged, not hidden"},
        "collinearity_vif": fit["vif"],
        "max_vif": max_vif,
        "vif_note": "VIF > 10 (or > 5, conservatively) indicates collinearity inflating coefficient SEs; individual coefficients then need cautious reading"}
    res["model"] = {k: fit[k] for k in ("n", "n_predictors", "r_squared", "adj_r_squared",
                                        "f_statistic", "f_df", "f_p", "residual_sd")}
    res["coefficients"] = fit["coefficients"]
    res["influence"] = fit.get("influence")
    het_fires = het["p"] is not None and het["p"] < alpha
    res["headline_inference"] = ("HC3 robust standard errors (heteroscedasticity screen fired)"
                                 if het_fires else
                                 "classical OLS standard errors (screens did not fire); HC3 values reported alongside")
    for c in res["coefficients"]:
        if het_fires:
            c["headline_se"] = c.get("se_hc3"); c["headline_p"] = c.get("p_hc3")
            c["headline_ci95"] = c.get("ci95_hc3")
        else:
            c["headline_se"] = c.get("se"); c["headline_p"] = c.get("p")
            c["headline_ci95"] = c.get("ci95")
    # sensitivity: refit without high-Cook observations (reported, never substituted silently)
    infl = fit.get("influence") or {}
    if infl.get("n_cooks_above_threshold"):
        keep = [i for i in range(len(y))]
        # recompute Cook's D ordering via a refit-free pass: use leverage from a fresh fit is
        # unavailable here, so drop the single most influential point and refit
        drop = infl.get("most_influential_index")
        if drop is not None and len(y)-1 >= len(xnames)+3:
            y2 = [v for i, v in enumerate(y) if i != drop]
            X2 = [[v for i, v in enumerate(col) if i != drop] for col in Xcols]
            fit2 = ols(X2, y2, xnames, _depth=1)
            if fit2.get("status") == "complete":
                res["sensitivity_excluding_most_influential"] = {
                    "dropped_index": drop, "n": len(y2),
                    "r_squared": fit2["r_squared"],
                    "coefficients": {c["term"]: c["estimate"] for c in fit2["coefficients"]},
                    "note": "primary model retains all observations; this row shows whether conclusions hinge on the most influential point"}
    res["headline_effect"] = {"measure": "R-squared (variance explained)", "estimate": fit["r_squared"],
                              "adj_r_squared": fit["adj_r_squared"]}
    res["p_raw"] = fit["f_p"]
    res["test"] = {"test": "OLS overall F test", "statistic": fit["f_statistic"],
                   "df": fit["f_df"], "p": fit["f_p"]}
    res["test_selection_rule"] = ("OLS by design (continuous outcome, declared predictors); "
        "residual normality, heteroscedasticity (Spearman |residual| vs fitted), VIF and "
        "Cook's-distance influence reported with the model; headline coefficient inference "
        "uses HC3 robust SEs when the heteroscedasticity screen fires, classical SEs otherwise "
        "(both always reported)")
    res["status"] = "complete"
    res["chart"] = "residuals vs fitted scatterplot + observed vs fitted scatterplot"
    log.append(f"{spec_a['name']}: OLS R2={fit['r_squared']:.4f}, residual normality gate={ev_res['gate']}, "
               f"heteroscedasticity screen p={het['p']:.4g}, max VIF={max_vif}")
    return res

RUNNERS = {"two_group": run_two_group, "paired": run_paired, "k_group": run_k_group,
           "categorical": run_categorical, "correlation": run_correlation,
           "regression": run_regression, "descriptive": run_descriptive}

# --------------------------------------------------------------------------
# Figures (SVG, stdlib)
# --------------------------------------------------------------------------

def _svg_head(W, H, title):
    return [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" font-family="sans-serif">',
            f'<rect width="{W}" height="{H}" fill="white"/>',
            f'<text x="{W/2}" y="22" text-anchor="middle" font-size="15">{title}</text>']

def svg_box_strip(groups, title, ylabel):
    labels = _sorted_labels(groups)
    allv = [v for g in groups.values() for v in g]
    lo, hi = min(allv), max(allv); pad = (hi-lo)*0.08 or 1
    lo -= pad; hi += pad
    W, H = 640, 420; ml, mr, mt, mb = 70, 20, 40, 60
    pw, ph = W-ml-mr, H-mt-mb
    def Y(v): return mt + ph*(hi-v)/(hi-lo)
    parts = _svg_head(W, H, title)
    parts.append(f'<text x="18" y="{H/2}" transform="rotate(-90 18 {H/2})" text-anchor="middle" font-size="12">{ylabel}</text>')
    for i in range(6):
        v = lo + (hi-lo)*i/5
        parts.append(f'<line x1="{ml}" y1="{Y(v):.1f}" x2="{W-mr}" y2="{Y(v):.1f}" stroke="#ddd"/>'
                     f'<text x="{ml-6}" y="{Y(v)+4:.1f}" text-anchor="end" font-size="11">{v:.3g}</text>')
    slot = pw/len(labels)
    for gi, lab in enumerate(labels):
        vals = sorted(groups[lab]); d = describe(vals)
        cx = ml + slot*(gi+0.5); bw = min(70, slot*0.45)
        parts.append(f'<rect x="{cx-bw/2:.1f}" y="{Y(d["q3"]):.1f}" width="{bw:.1f}" height="{Y(d["q1"])-Y(d["q3"]):.1f}" fill="#cfe3f7" stroke="#3366aa"/>')
        parts.append(f'<line x1="{cx-bw/2:.1f}" y1="{Y(d["median"]):.1f}" x2="{cx+bw/2:.1f}" y2="{Y(d["median"]):.1f}" stroke="#3366aa" stroke-width="2"/>')
        wl = max(d["min"], d["q1"]-1.5*d["iqr"]); wh = min(d["max"], d["q3"]+1.5*d["iqr"])
        parts.append(f'<line x1="{cx:.1f}" y1="{Y(wl):.1f}" x2="{cx:.1f}" y2="{Y(wh):.1f}" stroke="#3366aa"/>')
        for vi, v in enumerate(vals):
            jitter = ((vi*37) % 21 - 10) * (bw/40)  # deterministic jitter
            parts.append(f'<circle cx="{cx+jitter:.1f}" cy="{Y(v):.1f}" r="2.4" fill="#cc4422" fill-opacity="0.65"/>')
        parts.append(f'<text x="{cx:.1f}" y="{H-mb+20}" text-anchor="middle" font-size="12">{lab} (n={len(vals)})</text>')
    parts.append('</svg>')
    return "\n".join(parts)

def svg_scatter(x, y, title, xlabel, ylabel, fit_line=None):
    W, H = 640, 420; ml, mr, mt, mb = 70, 20, 40, 60
    pw, ph = W-ml-mr, H-mt-mb
    xlo, xhi = min(x), max(x); ylo, yhi = min(y), max(y)
    xpad = (xhi-xlo)*0.06 or 1; ypad = (yhi-ylo)*0.06 or 1
    xlo -= xpad; xhi += xpad; ylo -= ypad; yhi += ypad
    def X(v): return ml + pw*(v-xlo)/(xhi-xlo)
    def Y(v): return mt + ph*(yhi-v)/(yhi-ylo)
    parts = _svg_head(W, H, title)
    parts.append(f'<text x="{W/2}" y="{H-12}" text-anchor="middle" font-size="12">{xlabel}</text>')
    parts.append(f'<text x="18" y="{H/2}" transform="rotate(-90 18 {H/2})" text-anchor="middle" font-size="12">{ylabel}</text>')
    for i in range(6):
        vx = xlo + (xhi-xlo)*i/5; vy = ylo + (yhi-ylo)*i/5
        parts.append(f'<line x1="{X(vx):.1f}" y1="{mt}" x2="{X(vx):.1f}" y2="{H-mb}" stroke="#eee"/>'
                     f'<text x="{X(vx):.1f}" y="{H-mb+16}" text-anchor="middle" font-size="11">{vx:.3g}</text>')
        parts.append(f'<line x1="{ml}" y1="{Y(vy):.1f}" x2="{W-mr}" y2="{Y(vy):.1f}" stroke="#eee"/>'
                     f'<text x="{ml-6}" y="{Y(vy)+4:.1f}" text-anchor="end" font-size="11">{vy:.3g}</text>')
    if fit_line:
        b0, b1 = fit_line
        parts.append(f'<line x1="{X(xlo+xpad):.1f}" y1="{Y(b0+b1*(xlo+xpad)):.1f}" x2="{X(xhi-xpad):.1f}" y2="{Y(b0+b1*(xhi-xpad)):.1f}" stroke="#3366aa" stroke-width="1.6"/>')
    for xv, yv in zip(x, y):
        parts.append(f'<circle cx="{X(xv):.1f}" cy="{Y(yv):.1f}" r="2.6" fill="#cc4422" fill-opacity="0.6"/>')
    parts.append(f'<text x="{W-mr}" y="{mt+4}" text-anchor="end" font-size="11">n={len(x)}</text>')
    parts.append('</svg>')
    return "\n".join(parts)

def svg_slope(before, after, title, before_label, after_label):
    W, H = 640, 420; ml, mr, mt, mb = 70, 20, 40, 60
    ph = H-mt-mb
    allv = list(before)+list(after)
    lo, hi = min(allv), max(allv); pad = (hi-lo)*0.08 or 1
    lo -= pad; hi += pad
    def Y(v): return mt + ph*(hi-v)/(hi-lo)
    x1, x2 = ml+120, W-mr-120
    parts = _svg_head(W, H, title)
    for i in range(6):
        v = lo + (hi-lo)*i/5
        parts.append(f'<line x1="{ml}" y1="{Y(v):.1f}" x2="{W-mr}" y2="{Y(v):.1f}" stroke="#eee"/>'
                     f'<text x="{ml-6}" y="{Y(v)+4:.1f}" text-anchor="end" font-size="11">{v:.3g}</text>')
    for bv, av in zip(before, after):
        col = "#3366aa" if av >= bv else "#cc4422"
        parts.append(f'<line x1="{x1}" y1="{Y(bv):.1f}" x2="{x2}" y2="{Y(av):.1f}" stroke="{col}" stroke-opacity="0.45"/>'
                     f'<circle cx="{x1}" cy="{Y(bv):.1f}" r="2.2" fill="{col}" fill-opacity="0.6"/>'
                     f'<circle cx="{x2}" cy="{Y(av):.1f}" r="2.2" fill="{col}" fill-opacity="0.6"/>')
    parts.append(f'<text x="{x1}" y="{H-mb+20}" text-anchor="middle" font-size="12">{before_label}</text>')
    parts.append(f'<text x="{x2}" y="{H-mb+20}" text-anchor="middle" font-size="12">{after_label}</text>')
    parts.append(f'<text x="{W-mr}" y="{mt+4}" text-anchor="end" font-size="11">n={len(before)} pairs</text>')
    parts.append('</svg>')
    return "\n".join(parts)

def svg_stacked(table, rlabels, clabels, title):
    W, H = 640, 420; ml, mr, mt, mb = 70, 20, 40, 60
    pw, ph = W-ml-mr, H-mt-mb
    colors = ["#3366aa", "#cc4422", "#339966", "#dd9922", "#7744aa", "#448888", "#aa4466", "#667733"]
    parts = _svg_head(W, H, title)
    slot = pw/len(rlabels)
    for i, row in enumerate(table):
        tot = sum(row) or 1
        x = ml + slot*i + slot*0.2; bw = slot*0.6
        ycur = mt + ph
        for j, v in enumerate(row):
            h = ph*v/tot
            ycur -= h
            parts.append(f'<rect x="{x:.1f}" y="{ycur:.1f}" width="{bw:.1f}" height="{h:.1f}" fill="{colors[j % len(colors)]}"/>')
            if h > 14:
                parts.append(f'<text x="{x+bw/2:.1f}" y="{ycur+h/2+4:.1f}" text-anchor="middle" font-size="11" fill="white">{v}</text>')
        parts.append(f'<text x="{x+bw/2:.1f}" y="{H-mb+20}" text-anchor="middle" font-size="12">{rlabels[i]} (n={tot})</text>')
    for j, cl in enumerate(clabels):
        ly = mt + 14*j
        parts.append(f'<rect x="{W-mr-150}" y="{ly-9}" width="10" height="10" fill="{colors[j % len(colors)]}"/>'
                     f'<text x="{W-mr-136}" y="{ly}" font-size="11">{cl}</text>')
    parts.append('</svg>')
    return "\n".join(parts)

# --------------------------------------------------------------------------
# Interpretation
# --------------------------------------------------------------------------

def _meaningful_reading(eff, meaningful):
    """Compare CI with a declared meaningful-effect threshold (raw units)."""
    if meaningful is None or not eff.get("ci95") or eff.get("estimate") is None:
        return None
    lo, hi = eff["ci95"]; thr = abs(meaningful)
    if lo > thr or hi < -thr:
        return (f"The whole 95% CI lies beyond the declared meaningful-effect threshold "
                f"(±{thr:g}), so the effect is not only detectable but practically important "
                f"by the plan's own criterion.")
    if -thr < lo and hi < thr:
        return (f"The whole 95% CI lies inside ±{thr:g}: the data are compatible only with "
                f"effects smaller than the declared meaningful threshold — an equivalence-style "
                f"reading (not a formal TOST), so 'no meaningful effect' is defensible here.")
    return (f"The 95% CI straddles the declared meaningful-effect threshold (±{thr:g}): "
            f"practical importance is undecided at this precision.")

def _gate_phrase(ev):
    if not ev:
        return "not assessed"
    dp = (ev.get("dagostino_pearson") or {}).get("p")
    sk = ev.get("skewness")
    bits = [f"gate {ev.get('gate','?')}"]
    if dp is not None:
        bits.append(f"D'Agostino–Pearson p={dp:.4g}")
    if sk is not None:
        bits.append(f"skew={sk:.2f}")
    if ev.get("borderline"):
        bits.append("borderline (p within [alpha, 2*alpha))")
    return ", ".join(bits)

def _assumption_chain(res, alpha):
    """Structured assumption/sensitivity/uncertainty evidence for one result.

    Returns (chain_lines, uncertainty_sources, what_would_change). Built only
    from fields the runners already recorded — no new computation, so the
    chain is exactly as recomputable as the headline numbers.
    """
    chain = []
    unc = []
    change = []
    kind = res.get("kind")
    ac = res.get("assumption_checks") or {}
    if kind == "two_group":
        for k, v in ac.items():
            if k.startswith("normality"):
                chain.append(f"{k}: {_gate_phrase(v)}")
                if v.get("borderline"):
                    unc.append(f"{k} is borderline — the parametric/nonparametric choice is near the gate boundary")
        bf = ac.get("variance_brown_forsythe") or {}
        if bf.get("p") is not None:
            chain.append(f"variance homogeneity (Brown–Forsythe): F={bf.get('statistic', float('nan')):.4g}, "
                         f"p={bf['p']:.4g} — Welch's test does not assume equal variances, so this informs "
                         "reading rather than switching the headline test")
            if bf["p"] < alpha:
                unc.append("group variances differ (Brown–Forsythe p < alpha); pooled-SD effect sizes (Cohen's d) are approximations here")
        chain.append("independence: rows are treated as independent observations; clustering or repeated measures cannot be detected from the table alone and would require a mixed model")
    elif kind == "k_group":
        gates = ac.get("normality") or {}
        npass = sum(1 for v in gates.values() if v.get("gate") == "pass")
        chain.append(f"per-group normality: {npass}/{len(gates)} groups pass the gate"
                     + ("" if npass == len(gates) else
                        " (failing: " + ", ".join(k for k, v in gates.items() if v.get("gate") != "pass") + ")"))
        rn = ac.get("residual_normality")
        if rn:
            chain.append(f"residual normality (the ANOVA-relevant check): {_gate_phrase(rn)}")
        bf = ac.get("variance_brown_forsythe") or {}
        if bf.get("p") is not None:
            chain.append(f"variance homogeneity (Brown–Forsythe): p={bf['p']:.4g} — "
                         + ("Welch ANOVA headline because variances differ" if bf["p"] < alpha
                            else "no evidence against equal variances"))
        chain.append("independence: rows treated as independent; repeated measures on the same units would need a mixed model")
    elif kind == "paired":
        ev = ac.get("normality_of_differences")
        if ev:
            chain.append(f"normality of paired differences: {_gate_phrase(ev)}")
        chain.append("pairing: complete pairs only; incomplete pairs are counted in the reconciliation, not imputed")
    elif kind == "categorical":
        if ac.get("min_expected_count") is not None:
            chain.append(f"expected counts: minimum {ac['min_expected_count']:.2f}, "
                         f"{ac.get('cells_expected_lt5','?')}/{ac.get('n_cells','?')} cells below 5 — "
                         "headline p uses " + ("the asymptotic chi-square" if (res.get("headline_test","").startswith("Pearson chi-square") and "Monte Carlo" not in res.get("headline_test",""))
                                               else "an exact/permutation route, so the small-expected-count approximation does not drive the conclusion"))
        chain.append("independence: each row contributes one count; clustered sampling would inflate the chi-square statistic")
    elif kind == "correlation":
        for kk in ("normality_x", "normality_y"):
            if ac.get(kk):
                chain.append(f"{kk}: {_gate_phrase(ac[kk])}")
        lc = res.get("linearity_check") or {}
        if lc.get("quadratic_term_p") is not None:
            chain.append(f"linearity: quadratic-term p={lc['quadratic_term_p']:.4g} "
                         f"(R² linear {lc.get('r_squared_linear', float('nan')):.3f} → quadratic {lc.get('r_squared_quadratic', float('nan')):.3f}) — "
                         + ("curvature detected; a single linear coefficient understates the shape — read the scatterplot" if lc["quadratic_term_p"] < alpha
                            else "no curvature signal; a linear summary is defensible"))
            if lc["quadratic_term_p"] < alpha:
                unc.append("relationship shows curvature; the linear coefficient is a summary, not the shape")
        ic = res.get("influence_check") or {}
        if ic.get("leave_one_out_max_abs_delta_r") is not None:
            chain.append(f"influence: largest leave-one-out change in r is {ic['leave_one_out_max_abs_delta_r']:.3f} "
                         f"(pair index {ic.get('most_influential_pair_index')})")
            if ic["leave_one_out_max_abs_delta_r"] > 0.1:
                unc.append("one observation moves r by more than 0.1 — inspect it before reporting the association")
    elif kind == "regression":
        rn = ac.get("residual_normality")
        if rn:
            chain.append(f"residual normality: {_gate_phrase(rn)}"
                         + (" — coefficient p-values/CIs are approximate" if rn.get("gate") == "fail" else ""))
            if rn.get("gate") == "fail":
                unc.append("residuals depart from normality; coefficient inference is approximate (large-sample behaviour may still support the headline, but borderline coefficients need care)")
        het = ac.get("heteroscedasticity_screen") or {}
        if het.get("p") is not None:
            chain.append(f"heteroscedasticity screen (Spearman |residual| vs fitted): rho={het.get('rho', float('nan')):.3f}, p={het['p']:.4g} — "
                         + ("screen fired, so headline inference uses HC3 robust SEs" if het["p"] < alpha
                            else "no signal; classical SEs headline, HC3 reported alongside"))
        vif = ac.get("collinearity_vif") or {}
        if vif:
            worst = max(vif.items(), key=lambda kv: kv[1] or 0)
            chain.append(f"collinearity: max VIF {worst[1]:.2f} ({worst[0]}); VIF>10 inflates that coefficient's SE — joint prediction is less affected than the individual coefficient")
            if worst[1] and worst[1] > 10:
                unc.append(f"predictor {worst[0]} is strongly collinear (VIF {worst[1]:.1f}); its individual coefficient is unstable")
        infl = res.get("influence") or {}
        if infl.get("n_cooks_above_threshold"):
            chain.append(f"influence: {infl['n_cooks_above_threshold']} observation(s) with Cook's D > 4/n (max {infl.get('max_cooks_d', float('nan')):.3f}); "
                         "sensitivity refit excluding the most influential point is reported — coefficients that move materially there are fragile")
            sens = res.get("sensitivity_excluding_most_influential") or {}
            if sens.get("coefficients"):
                base = {c["term"]: c["estimate"] for c in res.get("coefficients", [])}
                moved = [t for t, v in sens["coefficients"].items()
                         if t in base and base[t] and abs(v - base[t]) > 0.25 * abs(base[t])]
                if moved:
                    unc.append(f"coefficient(s) {', '.join(moved)} move by >25% when the most influential point is excluded — report with that caveat")
                    change.append("excluding the single most influential observation moves " + ", ".join(moved) + " materially; more data in that region would settle it")
        chain.append("linearity/independence: OLS assumes a linear mean structure and independent errors; residual plots are delivered for inspection; time-ordered or clustered sampling would need a different error model")
    # sensitivity summary (alternative test / outlier exclusion)
    sens_bits = []
    alt = res.get("sensitivity_alternative_test") or {}
    if alt.get("p") is not None:
        same = (alt["p"] < alpha) == (res.get("p_raw", 1) < alpha)
        sens_bits.append(f"alternative test ({alt.get('test','')}): p={alt['p']:.4g} — "
                         + ("same verdict as the headline" if same else "DIFFERENT verdict from the headline; the conclusion is method-sensitive"))
        if not same:
            unc.append("the verdict flips under the alternative (parametric/nonparametric) test — the conclusion is method-sensitive")
            change.append("the alternative test disagrees; a larger sample or a pre-registered primary test would resolve which reading stands")
    so = res.get("sensitivity_excluding_iqr_outliers") or {}
    if so.get("p") is not None:
        same = (so["p"] < alpha) == (res.get("p_raw", 1) < alpha)
        sens_bits.append(f"excluding IQR-flagged outliers: p={so['p']:.4g} — "
                         + ("conclusion unchanged" if same else "conclusion CHANGES — the finding depends on flagged values"))
        if not same:
            unc.append("the finding depends on IQR-flagged outliers; report as fragile")
            change.append("verifying whether the flagged values are genuine measurements (vs recording errors) would settle this conclusion")
    if sens_bits:
        chain.append("sensitivity: " + "; ".join(sens_bits))
    # baseline uncertainty sources — always enumerated, never left implicit
    _eff = res.get("headline_effect") or {}
    if _eff.get("ci95"):
        unc.append("sampling variability — the 95% CI is the precision statement; effects inside it remain compatible with the data")
    if kind in ("two_group", "k_group", "paired", "categorical", "correlation", "regression"):
        unc.append("independence/clustering cannot be verified from the table alone; if rows are clustered or repeated measures, standard errors are understated")
    if kind in ("two_group", "k_group", "paired", "correlation"):
        unc.append("test choice follows the declared normality gate; distributions near the gate boundary make the parametric/nonparametric verdict less stable")
    if kind == "regression":
        unc.append("model specification: omitted variables or a wrong functional form bias coefficients; the sensitivity models (log-age / ratio forms where applicable) bound this only partially")
    # generic uncertainty sources
    rec = res.get("n_reconciliation") or {}
    if rec.get("excluded_missing"):
        unc.append(f"{rec['excluded_missing']} row(s) excluded for missing values in this analysis (complete-case); if missingness is related to the outcome, estimates are biased")
    mbg = res.get("missingness_by_group") or {}
    if mbg.get("p") is not None and mbg["p"] < alpha:
        unc.append("missingness differs across groups — complete-case comparison may be biased")
    p = res.get("p_adj_family", res.get("p_raw"))
    sig = p is not None and p < alpha
    if not sig and res.get("minimum_detectable_effect"):
        change.append("a larger sample (or lower-variance measurement) narrowing the CI would distinguish a small real effect from none; at current precision only effects above the MDE are detectable")
    if sig:
        change.append("the detectable verdict would change only if the effect estimate moved outside its current CI under new data, or if the flagged sensitivity caveats above resolve against it")
    unc = list(dict.fromkeys(unc))
    return chain, unc, change

_FAMILY_RATIONALE = {
    "task_confirmatory": "the comparisons the task itself asks for, pre-declared from task.md; Holm controls the family-wise error rate across exactly these questions",
    "group_screen": "every numeric outcome screened across the grouping variable; Holm across the screen prevents cherry-picking the one variable that happens to look significant",
    "categorical_screen": "categorical associations screened against the grouping variable; Holm across the screen",
    "correlations": "exploratory all-pairs screen; Benjamini–Hochberg controls the false discovery rate — hits are hypothesis-generating, not confirmatory",
    "regression": "model-level F test; coefficient p-values are reported per-coefficient with robust/classical SEs stated",
    "paired": "paired comparisons declared in the plan; Holm within the paired family",
    "descriptive": "descriptive statistics; no multiplicity adjustment applies",
}

def interpret(res, alpha, causal_allowed, meaningful=None, tier="core"):
    if res.get("status") != "complete":
        return f"Not run: {res.get('reason','')}"
    if tier != "core" and res.get("kind") == "correlation":
        eff = res.get("headline_effect", {})
        p = res.get("p_adj_family", res.get("p_raw"))
        est = eff.get("estimate")
        ci = eff.get("ci95")
        s = f"Exploratory screen: {eff.get('measure','association')} = {est:.4g}" if est is not None else "Exploratory screen"
        if ci:
            s += f" (95% CI {ci[0]:.4g} to {ci[1]:.4g})"
        s += f", exact p = {res.get('p_raw', float('nan')):.4g}, BH-adjusted p = {p:.4g} (correlations family). "
        lc = res.get("linearity_check") or {}
        if lc.get("quadratic_term_p") is not None and lc["quadratic_term_p"] < alpha:
            s += "Curvature signal (quadratic term p < alpha) — read the scatterplot shape, not just the coefficient. "
        ic = res.get("influence_check") or {}
        if (ic.get("leave_one_out_max_abs_delta_r") or 0) > 0.1:
            s += f"One observation moves r by {ic['leave_one_out_max_abs_delta_r']:.3f} — inspect before reporting. "
        s += "Hypothesis-generating only (BH screen); confirm with a pre-declared analysis before treating as established."
        res["conclusion_strength"] = "exploratory signal (BH screen)" if (p is not None and p < alpha) else "no exploratory signal at FDR control"
        return s
    if res.get("kind") == "descriptive":
        bits = []
        for var, e in res["variables"].items():
            o = e.get("overall")
            if o:
                bits.append(f"{var}: n={o['n']}, mean {o['mean']:.4g} (SD {o['sd']:.4g}), "
                            f"median {o['median']:.4g} [Q1 {o['q1']:.4g}, Q3 {o['q3']:.4g}], "
                            f"range {o['min']:.4g}–{o['max']:.4g}, missing {e['n_missing']} "
                            f"({e['missing_percent']:.2f}%), IQR outliers {o['n_iqr_outliers']}.")
            elif e.get("frequency_table"):
                top = sorted(e["frequency_table"].items(), key=lambda kv: -kv[1]["count"])[:5]
                bits.append(f"{var}: categorical, {e['n_distinct']} level(s); most frequent: "
                            + ", ".join(f"{k} {v['count']}/{v['base']} ({v['percent']}%)" for k, v in top)
                            + f"; missing {e['n_missing']} ({e['missing_percent']:.2f}%).")
            elif e.get("date_summary"):
                ds = e["date_summary"]
                bits.append(f"{var}: dates n={ds['n']}, {ds['min']} to {ds['max']} "
                            f"(span {ds['span_days']} days), median {ds['median']}; missing {e['n_missing']}.")
            else:
                bits.append(f"{var}: no usable values ({e.get('note','')}).")
        res["assumption_chain"] = ["descriptive summaries are sample statistics (sample SD, type-7 quantiles); no distributional assumption is made or needed"]
        res["uncertainty_sources"] = ["sampling variability of the summaries themselves (means/quantiles estimate population values with error that shrinks with n)",
                                      "missing values are counted per variable, never imputed; a variable with heavy missingness describes its observed subset only"]
        res["what_would_change"] = ["a larger or more complete sample would narrow the summaries; nothing here is a test, so no verdict flips"]
        return " ".join(bits) + " Uncertainty sources: " + "; ".join(res["uncertainty_sources"]) + "."
    if res.get("kind") == "regression":
        m = res["model"]
        lines = [f"OLS model for {res['y']} on {', '.join(res['x'])} (n={m['n']}): "
                 f"R² = {m['r_squared']:.4f} (adjusted {m['adj_r_squared']:.4f}), "
                 f"overall F({m['f_df'][0]}, {m['f_df'][1]}) = {m['f_statistic']:.4g}, exact p = {m['f_p']:.4g}."]
        for c in res["coefficients"]:
            if c["term"] == "(intercept)":
                continue
            hp = c.get("headline_p", c["p"]); hci = c.get("headline_ci95", c["ci95"])
            sig = hp is not None and hp < alpha
            lines.append(f"{c['term']}: β = {c['estimate']:.4g} (95% CI {hci[0]:.4g} to {hci[1]:.4g}), "
                         f"standardized β = {c['standardized_beta']:.3f}, exact p = {hp:.4g}"
                         + (" — detectable at the declared alpha." if sig else " — not detectable at the declared alpha; read the CI width."))
        lines.append(f"Inference basis: {res.get('headline_inference','classical OLS standard errors')}.")
        infl = res.get("influence") or {}
        if infl.get("n_cooks_above_threshold"):
            lines.append(f"Influence: {infl['n_cooks_above_threshold']} observation(s) exceed Cook's D > 4/n "
                         f"(max D = {infl['max_cooks_d']:.3f}); the sensitivity refit excluding the most influential point "
                         "is reported alongside — conclusions that flip there are fragile.")
        ac = res["assumption_checks"]
        if ac["residual_normality"]["gate"] == "fail":
            lines.append("Residual normality gate failed: coefficient p-values/CIs are approximate; "
                         "large-sample behaviour or a transformation/robust approach should be considered before strong claims.")
        if ac["heteroscedasticity_screen"]["p"] is not None and ac["heteroscedasticity_screen"]["p"] < alpha:
            lines.append("Heteroscedasticity screen fired (|residual| correlates with fitted values): "
                         "headline coefficient inference therefore uses HC3 robust standard errors; "
                         "classical values are reported alongside for comparison.")
        if ac.get("max_vif") and ac["max_vif"] > 10:
            lines.append(f"Max VIF = {ac['max_vif']:.2f} > 10: collinearity inflates coefficient SEs; "
                         "individual coefficients should be read cautiously (joint prediction is less affected).")
        if not causal_allowed:
            lines.append("Design note: coefficients are associations adjusted for the other included variables, "
                         "not causal effects, unless the design as conducted supports causal reading.")
        if tier == "core":
            chain, unc, change = _assumption_chain(res, alpha)
            res["assumption_chain"] = chain
            res["uncertainty_sources"] = unc
            res["what_would_change"] = change
            fam = res.get("multiplicity_family", "regression")
            res["family_rationale"] = _FAMILY_RATIONALE.get(fam, "")
            if chain:
                lines.append("Assumption chain: " + "; ".join(chain) + ".")
            if unc:
                lines.append("Uncertainty sources: " + "; ".join(unc) + ".")
            if change:
                lines.append("What would change this conclusion: " + "; ".join(change) + ".")
        return " ".join(lines)
    eff = res.get("headline_effect", {})
    p = res.get("p_adj_family", res.get("p_adj_holm", res.get("p_raw")))
    sig = p is not None and p < alpha
    lines = []
    est = eff.get("estimate")
    ci = eff.get("ci95")
    if est is not None:
        s = f"Headline: {eff.get('measure','effect')} = {est:.4g}"
        if ci: s += f" (95% CI {ci[0]:.4g} to {ci[1]:.4g})"
        lines.append(s + ".")
    if "cohens_d" in eff:
        lines.append(f"Standardized effect: Cohen's d = {eff['cohens_d']:.3f} "
                     f"(95% CI {eff['d_ci95'][0]:.3f} to {eff['d_ci95'][1]:.3f}); "
                     "judge practical importance against the domain's meaningful difference, not against 0.2/0.5/0.8 conventions alone.")
    test = res.get("test", {})
    fam_note = (f", family-adjusted p = {p:.4g} ({res.get('multiplicity_family','declared family')})"
                if "p_adj_family" in res else
                (f", Holm-adjusted p = {res['p_adj_holm']:.4g} across the declared family" if "p_adj_holm" in res else ""))
    lines.append(f"Test: {res.get('headline_test', test.get('test',''))}, "
                 f"statistic = {test.get('statistic', float('nan')):.4g}, "
                 f"exact p = {res.get('p_raw', float('nan')):.4g}" + fam_note + ".")
    if res.get("kind") == "k_group":
        sig_pairs = [pr for pr in res.get("pairwise_followups_holm", []) if pr.get("p_holm", 1) < alpha]
        if sig:
            lines.append("The omnibus test detects group differences at the declared alpha"
                         + (f"; {len(sig_pairs)} pairwise contrast(s) survive Holm adjustment "
                            f"({'; '.join(' vs '.join(pr['pair']) for pr in sig_pairs)}) — "
                            "read each pair's effect and CI, not the omnibus alone."
                            if sig_pairs else
                            ", but no pairwise contrast survives Holm adjustment — the signal is diffuse; "
                            "do not name a winning pair."))
        else:
            lines.append("The omnibus test does not detect group differences at the declared alpha. "
                         "This is absence of evidence, not evidence of absence — read the effect-size CI and the precision statement.")
    elif res.get("kind") == "categorical":
        if sig:
            lines.append("The association is detectable at the declared alpha; Cramér's V and the row proportions "
                         "(counts, bases and Wilson CIs in the results table) carry the magnitude — a detectable "
                         "association is not automatically a practically important one.")
        else:
            lines.append("No association is detected at the declared alpha. This is absence of evidence, not "
                         "evidence of independence — read the Cramér's V interval and the expected-count diagnostics.")
        rd = eff.get("risk_difference")
        if rd:
            lines.append(f"Risk difference ({rd['contrast']}) = {rd['risk_difference']:.4g} "
                         f"(95% CI {rd['ci95'][0]:.4g} to {rd['ci95'][1]:.4g}).")
    elif sig:
        lines.append("The interval excludes the null value at the declared alpha; the effect is statistically detectable. "
                     "Statistical detectability is not practical importance — compare the CI with the smallest effect that would matter in this domain.")
    else:
        lines.append("The interval includes the null value: the data do not detect an effect at the declared alpha. "
                     "This is absence of evidence, not evidence of absence — read the CI width: effects inside the interval remain compatible with the data.")
    if not sig:
        mde = res.get("minimum_detectable_effect") or {}
        if mde.get("raw_units") is not None:
            lines.append(f"Precision: at 80% power this design detects effects of about {mde['raw_units']:.4g} "
                         f"(raw units; Cohen's d ≈ {mde.get('cohens_d', mde.get('cohens_dz', float('nan'))):.3f}) or larger; "
                         "smaller true effects would likely go undetected, which bounds what this null result can claim.")
        elif mde.get("r") is not None:
            lines.append(f"Precision: at 80% power this sample detects correlations of about |r| ≥ {mde['r']:.3f}; "
                         "weaker associations would likely go undetected.")
        elif mde.get("cohens_f") is not None:
            lines.append(f"Precision: at 80% power this design detects omnibus effects of about Cohen's f ≥ {mde['cohens_f']:.3f}; "
                         "smaller between-group differences would likely go undetected.")
    mr = _meaningful_reading(eff, meaningful)
    if mr:
        lines.append(mr)
    mbg = res.get("missingness_by_group") or {}
    if mbg.get("p") is not None and mbg["p"] < alpha:
        lines.append("Missingness differs across groups (differential-missingness screen p < alpha): "
                     "complete-case estimates may be biased; treat the comparison as provisional until the missing-data mechanism is understood.")
    sens = res.get("sensitivity_excluding_iqr_outliers")
    if sens:
        same = (sens["p"] < alpha) == (res.get("p_raw", 1) < alpha)
        lines.append(f"Outlier sensitivity: excluding IQR-flagged values (n={sens['n']}) gives p = {sens['p']:.4g} — "
                     + ("same conclusion; the finding does not depend on the flagged values." if same
                        else "the conclusion changes; the finding depends on flagged values and must be reported as fragile."))
    # conclusion strength: calibrated, never stronger than the evidence chain
    fragile = False
    if sens:
        fragile = (sens["p"] < alpha) != (res.get("p_raw", 1) < alpha)
    mbg_sig = bool(mbg.get("p") is not None and mbg["p"] < alpha)
    if sig and not fragile and not mbg_sig:
        strength = "supported (detectable, sensitivity-consistent, no differential-missingness warning)"
    elif sig:
        strength = "detectable but fragile (sensitivity or missingness caveats apply; report with the caveat attached)"
    else:
        strength = "inconclusive at this precision (not detectable; the CI/MDE bounds what can be claimed)"
    res["conclusion_strength"] = strength
    lines.append(f"Conclusion strength: {strength}.")
    if tier == "core":
        chain, unc, change = _assumption_chain(res, alpha)
        res["assumption_chain"] = chain
        res["uncertainty_sources"] = unc
        res["what_would_change"] = change
        fam = res.get("multiplicity_family", "")
        rationale = _FAMILY_RATIONALE.get(fam, "")
        res["family_rationale"] = rationale
        if rationale:
            lines.append(f"Multiplicity family: {fam} (size {res.get('family_size','?')}) — {rationale}.")
        if chain:
            lines.append("Assumption chain: " + "; ".join(chain) + ".")
        if unc:
            lines.append("Uncertainty sources: " + "; ".join(unc) + ".")
        if change:
            lines.append("What would change this conclusion: " + "; ".join(change) + ".")
        rt = res.get("required_test") or {}
        if rt:
            if rt.get("coincides_with_headline"):
                lines.append(f"Task-named test check: the task names {rt.get('named','')}; the rule-selected headline is the same test (p={rt.get('p', float('nan')):.4g}), so no substitution occurred.")
            elif rt.get("p") is not None:
                lines.append(f"Task-named test check: the task names {rt.get('named','')} (p={rt['p']:.4g}); the assumption-gated headline is {res.get('headline_test', test.get('test',''))} (p={res.get('p_raw', float('nan')):.4g}). Both are reported; the gated test is the defensible headline because the assumption evidence above does not support the named test's assumptions — the named result stands as the task-required sensitivity.")
            else:
                lines.append(f"Task-named test check: the task names {rt.get('named','')}, which is not computable for this data structure ({rt.get('note','')}); the rule-selected test is reported instead and the mismatch is named rather than hidden.")
    if not causal_allowed:
        lines.append("Design note: causal language is not licensed by this design; report as association/difference observed, not as proof that the grouping caused the outcome.")
    return " ".join(lines)

# --------------------------------------------------------------------------
# Auto-plan (fallback when no spec is supplied)
# --------------------------------------------------------------------------

_GROUP_HINTS = ("class", "group", "arm", "treatment", "species", "cultivar",
                "label", "category", "type", "variety", "condition", "类别", "组别", "分组")
_ID_HINTS = ("id", "index", "编号", "序号", "subject", "sample_id", "patient", "record")
_OUTCOME_HINTS = ("strength", "compressive", "outcome", "response", "target",
                  "y", "result", "score", "强度", "结果", "结局", "响应")
_PAIRED_HINTS = (("pre", "post"), ("before", "after"), ("baseline", "follow"),
                 ("t0", "t1"), ("前", "后"), ("基线", "随访"))

def _profile_columns(rows, columns, tokens):
    n = len(rows)
    prof = {}
    for col in columns:
        vals = [r.get(col) for r in rows if not is_missing(r.get(col), tokens)]
        if not vals:
            prof[col] = {"type": "empty"}
            continue
        nnum = sum(1 for v in vals if to_float(v) is not None)
        distinct = len({str(v).strip() for v in vals})
        ndates = sum(1 for v in vals if to_float(v) is None and _parse_date(v) is not None)
        low = col.lower()
        is_id_name = any(h in low for h in _ID_HINTS)
        # sequential integer id: 1..n or 0..n-1 in order
        seq_id = False
        if nnum == len(vals) and distinct == len(vals) and n > 20:
            nums = [to_float(v) for v in vals]
            if all(v == int(v) for v in nums) and nums == sorted(nums) and nums[-1]-nums[0] == len(nums)-1:
                seq_id = True
        if is_id_name and distinct >= 0.9*len(vals):
            typ = "id"
        elif seq_id:
            typ = "id"
        elif ndates >= 0.9*len(vals):
            typ = "date"
        elif nnum >= 0.9*len(vals) and distinct == 2:
            typ = "binary"
        elif nnum >= 0.9*len(vals) and distinct > 12:
            typ = "numeric"
        elif nnum >= 0.9*len(vals) and distinct >= 3:
            # few-level numeric quantity (e.g. curing age in days): a real
            # measurement that can act BOTH as regression predictor and as
            # grouping factor. Only class/label-named columns are pure
            # categorical. (v3 typed these categorical and silently dropped
            # age from the Concrete regression.)
            typ = "categorical" if _is_class_name(col) else "numeric_discrete"
        elif distinct <= 12:
            typ = "categorical"
        elif nnum >= 0.9*len(vals):
            typ = "numeric"
        else:
            typ = "text"
        entry = {"type": typ, "n_present": len(vals), "n_distinct": distinct,
                 "n_numeric": nnum}
        if typ in ("numeric", "numeric_discrete", "binary", "categorical"):
            dv = sorted({str(v).strip() for v in vals},
                        key=lambda s: (to_float(s) is None, to_float(s) if to_float(s) is not None else s))
            entry["distinct_values"] = dv[:20]
        prof[col] = entry
    return prof

_CLASS_NAME_HINTS = ("class", "label", "species", "cultivar", "variety",
                     "类别", "组别", "分组", "品种", "等级", "grade", "stage")

def _is_class_name(col):
    low = col.lower()
    return any(h in low for h in _CLASS_NAME_HINTS)

# --------------------------------------------------------------------------
# Task-text requirement parsing (v4: task-targeted core plan)
#
# The fixed cases state their questions in task.md. v1 let the replay agent
# hand-write a spec aimed at those questions; v3's generic auto-plan answered
# generic questions instead and scored lower. v4 parses the task text
# mechanically (before any outcome is computed) into pre-declared core
# analyses, so the plan is task-targeted AND delivery-safe.
# --------------------------------------------------------------------------

_REQ_PATTERNS = [
    ("regression", r"回归|预测|建模|regress|predict|forecast"),
    ("paired", r"配对|前后|paired|before.{0,12}after|pre.{0,6}post|变化量|change from baseline"),
    ("correlation", r"相关|关联|correlat|associat|relationship between|关系"),
    ("categorical", r"卡方|列联|构成比|chi.?square|contingency|proportion.{0,8}differ|率的差异|率比较"),
    ("comparison", r"差异|比较|不同|组间|differ|compare|comparison|between|across|显著性差异|显著差异"),
    ("descriptive", r"描述|分布|基本情况|descriptive|summary statistic|分布特征|概况"),
]
_NAMED_TESTS = [
    ("welch_t", r"welch|韦尔奇"),
    ("student_t", r"student|独立样本\s*t|两样本\s*t|t\s*检验|t-test|t test"),
    ("paired_t", r"配对\s*t|paired\s*t"),
    ("mann_whitney", r"mann.?whitney|秩和|u\s*检验"),
    ("wilcoxon", r"wilcoxon|符号秩"),
    ("anova", r"方差分析|anova|analysis of variance"),
    ("kruskal", r"kruskal|k.?w\s*检验"),
    ("chi_square", r"卡方|chi.?square|χ²|χ2"),
    ("fisher", r"fisher|费希尔|确切概率"),
    ("pearson", r"pearson|皮尔逊|积差"),
    ("spearman", r"spearman|斯皮尔曼|等级相关|秩相关"),
]
_RATIO_PATTERNS = [
    r"([\w\u4e00-\u9fff]{1,20}?)\s*(?:与|和|/)\s*([\w\u4e00-\u9fff]{1,20}?)\s*(?:之比|的比值|比值|ratio)",
    r"ratio of\s+([\w ]{1,30}?)\s+to\s+([\w ]{1,30})",
    r"([\w\u4e00-\u9fff]{1,20}?)\s*/\s*([\w\u4e00-\u9fff]{1,20}?)\s*(?:比|ratio)",
]

def _task_section(task_text):
    """Return the TASK portion of a combined context text (requirements source)."""
    t = task_text or ""
    if "## TASK" in t:
        t = t.split("## TASK", 1)[1]
        if "## DICTIONARY" in t:
            t = t.split("## DICTIONARY", 1)[0]
    return t

_TOKEN_ALIASES = {"strength": ["强度"], "compressive": ["抗压"], "age": ["龄期", "年龄"],
                  "cement": ["水泥"], "water": ["水"], "class": ["类别"],
                  "alcohol": ["酒精度", "酒精"], "species": ["物种", "种类"],
                  "sepal": ["萼片"], "petal": ["花瓣"], "length": ["长度"],
                  "width": ["宽度"], "slag": ["矿渣"], "ash": ["粉煤灰"],
                  "superplasticizer": ["减水剂"], "aggregate": ["骨料"],
                  "outcome": ["结局"], "score": ["评分", "分数"], "group": ["组别"]}

def _column_aliases(columns, full_text):
    """Map alias strings (incl. dictionary Chinese names) to column names."""
    import re as _re
    aliases = {}
    for col in columns:
        forms = {col.lower(), col.lower().replace("_", " "), col.lower().replace("_", "-"),
                 col.lower().replace("_", "")}
        toks = [t for t in _re.split(r"[^a-z]+", col.lower()) if t]
        zh_parts = []
        for t in toks:
            for zh in _TOKEN_ALIASES.get(t, []):
                forms.add(zh)
                zh_parts.append(zh)
        if len(zh_parts) >= 2:
            forms.add("".join(zh_parts[:2]))
        m = _re.search(_re.escape(col) + r"\s*[:：(（]\s*([^)）\n,，;；]{1,30})", full_text or "")
        if m:
            phrase = m.group(1).strip()
            if _re.search(r"[\u4e00-\u9fff]", phrase) or _re.search(r"[A-Za-z]{3,}", phrase):
                forms.add(phrase.lower())
        for f in forms:
            if len(f) >= 2:
                aliases[f] = col
    return aliases

def _mentioned_columns(text, columns, aliases):
    low = (text or "").lower()
    found = []
    for col in columns:
        forms = [a for a, c in aliases.items() if c == col]
        if any(f in low for f in forms):
            found.append(col)
    return found

def _parse_task_requirements(task_text, columns, prof):
    """Extract pre-declared analysis requirements from the task text.

    Returns (requirements, parsed) where parsed carries alpha /
    meaningful_effect / grouping hints / ratio derivations found in the
    text. Everything here is derived from the task statement and column
    profile only — no outcome has been examined, so primary labels stay
    honest.
    """
    import re as _re
    full = task_text or ""
    tsec = _task_section(full)
    aliases = _column_aliases(columns, full)
    parsed = {"alpha": None, "meaningful_effect": None, "grouping_hint": None,
              "ratios": []}
    m = _re.search(r"(?:显著性水平|检验水准|alpha|α)\s*[:：=]?\s*(0\.\d+)", full, _re.I)
    if m:
        try:
            a = float(m.group(1))
            if 0 < a < 0.5:
                parsed["alpha"] = a
        except ValueError:
            pass
    m = _re.search(r"(?:有意义(?:的)?(?:差异|效应)|最小重要(?:差异|效应)|meaningful(?:\s+effect)?|clinically important)[^0-9]{0,16}(\d+(?:\.\d+)?)", full, _re.I)
    if m:
        try:
            parsed["meaningful_effect"] = float(m.group(1))
        except ValueError:
            pass
    ratio_seen = set()
    for pat in _RATIO_PATTERNS:
        for mm in _re.finditer(pat, full, _re.I):
            a_cols = _mentioned_columns(mm.group(1), columns, aliases)
            b_cols = _mentioned_columns(mm.group(2), columns, aliases)
            if a_cols and b_cols and a_cols[0] != b_cols[0]:
                key = (a_cols[0], b_cols[0])
                if key not in ratio_seen:
                    ratio_seen.add(key)
                    parsed["ratios"].append({"numerator": a_cols[0], "denominator": b_cols[0],
                                             "label": mm.group(0).strip()[:60]})
    if "水灰比" in full and not parsed["ratios"]:
        wc = _mentioned_columns("water", columns, aliases)
        cc = _mentioned_columns("cement", columns, aliases)
        if wc and cc:
            parsed["ratios"].append({"numerator": wc[0], "denominator": cc[0],
                                     "label": "水灰比 (water-cement ratio)"})
    reqs = []
    seen_text = set()
    lines = [ln.strip(" \t-•*0123456789.、)）") for ln in tsec.splitlines()]
    for ln in lines:
        if len(ln) < 6:
            continue
        low = ln.lower()
        kinds = [k for k, pat in _REQ_PATTERNS if _re.search(pat, low, _re.I)]
        has_q = ("?" in ln) or ("？" in ln)
        named = next((name for name, pat in _NAMED_TESTS if _re.search(pat, low, _re.I)), None)
        if not kinds and not has_q and not named:
            continue
        key = _re.sub(r"\s+", "", low)[:80]
        if key in seen_text:
            continue
        seen_text.add(key)
        cols = _mentioned_columns(ln, columns, aliases)
        reqs.append({"text": ln[:300], "kind_hints": kinds, "named_test": named,
                     "columns_mentioned": cols, "question": has_q})
    for col in columns:
        if prof.get(col, {}).get("type") in ("categorical", "binary", "numeric_discrete"):
            forms = [a for a, c in aliases.items() if c == col]
            for f in forms:
                if _re.search(r"(按|根据|by|across|per)\s*" + _re.escape(f), full, _re.I) or \
                   _re.search(_re.escape(f) + r"\s*(分组|组间|groups|grouping)", full, _re.I):
                    parsed["grouping_hint"] = col
                    break
        if parsed["grouping_hint"]:
            break
    for i, r in enumerate(reqs, 1):
        r["id"] = f"R{i}"
        r["analyses"] = []
        r["coverage"] = "pending"
    return reqs, parsed

def build_auto_plan(rows, columns, tokens, task_text=""):
    n = len(rows)
    prof = _profile_columns(rows, columns, tokens)
    numeric = [c for c in columns if prof[c]["type"] == "numeric"]
    discrete = [c for c in columns if prof[c]["type"] == "numeric_discrete"]
    numeric_all = numeric + discrete
    binary = [c for c in columns if prof[c]["type"] == "binary"]
    categorical = [c for c in columns if prof[c]["type"] in ("categorical", "binary")]
    dates = [c for c in columns if prof[c]["type"] == "date"]
    id_col = next((c for c in columns if prof[c]["type"] == "id"), None)
    reqs, parsed = _parse_task_requirements(task_text, columns, prof)
    # grouping column: task-named grouping wins; else hint-named categorical;
    # else first categorical; else a few-level numeric_discrete (e.g. age)
    group_col = parsed.get("grouping_hint")
    if group_col is None:
        for hint in _GROUP_HINTS:
            for col in categorical:
                if hint in col.lower():
                    group_col = col; break
            if group_col: break
    if group_col is None and categorical:
        group_col = categorical[0]
    if group_col is None and discrete:
        group_col = discrete[0]
    # outcome for regression: TASK section only — the dictionary mentions
    # every column and must not drive this choice (v4 fix: dictionary text
    # previously made the first numeric column the "outcome")
    outcome_col = None
    tl = _task_section(task_text or "").lower()
    _aliases_o = _column_aliases(columns, task_text or "")
    def _outcome_like(col):
        cl = col.lower()
        forms = [a for a, c in _aliases_o.items() if c == col]
        for h in _OUTCOME_HINTS:
            if h == cl:
                return True
            if len(h) >= 4 and (h in cl or any(h in f for f in forms)):
                return True
            if any(ord(ch) > 127 for ch in h) and (h in col or any(h in f for f in forms)):
                return True
        return False
    # 1) a regression requirement naming its outcome
    for req in reqs:
        if "regression" in req["kind_hints"]:
            cands = [c for c in req["columns_mentioned"] if c in numeric_all]
            pick = next((c for c in cands if _outcome_like(c)), None) or (cands[0] if cands else None)
            if pick:
                outcome_col = pick; break
    # 2) any requirement mentioning an outcome-like column
    if outcome_col is None:
        for req in reqs:
            cands = [c for c in req["columns_mentioned"] if c in numeric_all and _outcome_like(c)]
            if cands:
                outcome_col = cands[0]; break
    # 3) outcome-like column named in the task alongside modelling words
    if outcome_col is None and any(h in tl for h in ("regress", "predict", "model", "回归", "预测", "建模")):
        for col in numeric_all:
            forms = [a for a, c in _aliases_o.items() if c == col]
            if _outcome_like(col) and any(f in tl for f in forms):
                outcome_col = col; break
    # 4) column-name hints alone
    if outcome_col is None:
        for hint in _OUTCOME_HINTS:
            for col in numeric_all:
                if hint == col.lower() or (len(hint) >= 4 and hint in col.lower()):
                    outcome_col = col; break
            if outcome_col: break
    def _levels(col):
        return sorted({str(r.get(col)).strip() for r in rows
                       if not is_missing(r.get(col), tokens)},
                      key=lambda s: (to_float(s) is None, to_float(s) if to_float(s) is not None else s))
    def _group_kind(col):
        return "two_group" if len(_levels(col)) == 2 else "k_group"
    analyses = []
    taken = set()  # (kind, key-tuple) already planned, to dedupe screens
    def _add(spec_a):
        _x = spec_a.get("x")
        if spec_a["kind"] == "correlation":
            # unordered pair: corr(a,b) and corr(b,a) are one analysis
            key = ("correlation", tuple(sorted([str(_x), str(spec_a.get("y"))])))
        else:
            key = (spec_a["kind"], spec_a.get("outcome"), spec_a.get("group"),
                   tuple(_x) if isinstance(_x, list) else _x, spec_a.get("y"),
                   spec_a.get("row"), spec_a.get("col"),
                   spec_a.get("before"), spec_a.get("after"))
        if key in taken:
            return None
        taken.add(key)
        analyses.append(spec_a)
        return spec_a
    # derived ratio columns named in the task
    derived_columns = []
    for rt in parsed["ratios"]:
        dname = f"{rt['numerator']}_per_{rt['denominator']}_ratio"
        derived_columns.append({"name": dname, "numerator": rt["numerator"],
                                "denominator": rt["denominator"], "label": rt["label"]})
    derived_names = [d["name"] for d in derived_columns]
    # ---- task-targeted core analyses (pre-declared from task text) ----
    for req in reqs:
        hints = req["kind_hints"]
        mentioned = [c for c in req["columns_mentioned"] if c in numeric_all]
        mentioned_cat = [c for c in req["columns_mentioned"]
                         if prof[c]["type"] in ("categorical", "binary", "numeric_discrete")]
        req_group = next((c for c in mentioned_cat if c != outcome_col), None) or group_col
        mapped = []
        if "regression" in hints and outcome_col:
            named_preds = [c for c in mentioned if c != outcome_col]
            if len(named_preds) >= 1:
                preds = named_preds
            else:
                preds = [c for c in numeric_all if c != outcome_col
                         and not (c == group_col and prof[c]["type"] in ("categorical", "binary"))]
            a = _add({"name": f"regression_{outcome_col}", "kind": "regression",
                      "y": outcome_col, "x": preds, "tier": "core",
                      "family": "task_confirmatory", "primary": True,
                      "requirement_ids": [req["id"]]})
            if a: mapped.append(a["name"])
        if "paired" in hints:
            pair_cols = [c for c in mentioned if c in numeric_all]
            if len(pair_cols) >= 2:
                a = _add({"name": f"paired_{pair_cols[0]}_to_{pair_cols[1]}", "kind": "paired",
                          "before": pair_cols[0], "after": pair_cols[1], "tier": "core",
                          "family": "task_confirmatory", "primary": True,
                          "requirement_ids": [req["id"]]})
                if a: mapped.append(a["name"])
        if "correlation" in hints:
            pair_cols = [c for c in mentioned if c in numeric_all]
            pairs = []
            if len(pair_cols) >= 2:
                pairs = [(pair_cols[i], pair_cols[j]) for i in range(len(pair_cols))
                         for j in range(i+1, len(pair_cols))]
            elif len(pair_cols) == 1 and outcome_col and pair_cols[0] != outcome_col:
                pairs = [(pair_cols[0], outcome_col)]
            for (x, y) in pairs:
                a = _add({"name": f"corr_{x}_vs_{y}", "kind": "correlation", "x": x, "y": y,
                          "tier": "core", "family": "task_confirmatory", "primary": True,
                          "requirement_ids": [req["id"]]})
                if a: mapped.append(a["name"])
        if "categorical" in hints:
            cat_cols = [c for c in req["columns_mentioned"]
                        if prof[c]["type"] in ("categorical", "binary")]
            if len(cat_cols) >= 2:
                a = _add({"name": f"{cat_cols[1]}_by_{cat_cols[0]}", "kind": "categorical",
                          "row": cat_cols[0], "col": cat_cols[1], "tier": "core",
                          "family": "task_confirmatory", "primary": True,
                          "requirement_ids": [req["id"]]})
                if a: mapped.append(a["name"])
            elif len(cat_cols) == 1 and group_col and cat_cols[0] != group_col:
                a = _add({"name": f"{cat_cols[0]}_by_{group_col}", "kind": "categorical",
                          "row": group_col, "col": cat_cols[0], "tier": "core",
                          "family": "task_confirmatory", "primary": True,
                          "requirement_ids": [req["id"]]})
                if a: mapped.append(a["name"])
        if "comparison" in hints and req_group:
            outcomes = [c for c in mentioned if c != req_group]
            named_outcomes = bool(outcomes)
            if not outcomes:
                outcomes = [c for c in numeric_all if c != req_group]
            for col in outcomes:
                a = _add({"name": f"{col}_by_{req_group}", "kind": _group_kind(req_group),
                          "outcome": col, "group": req_group, "tier": "core",
                          "family": "task_confirmatory",
                          "primary": named_outcomes,
                          "requirement_ids": [req["id"]]})
                if a: mapped.append(a["name"])
        if "descriptive" in hints:
            # descriptives_all is added by the standard layer below; the
            # requirement is covered by it (name recorded now)
            mapped.append("descriptives_all")
        if not mapped and (req.get("question") or req.get("named_test")):
            # fallback for a bare question / named-test-only requirement:
            # map by the columns it names, else by the detected outcome
            nt = req.get("named_test") or ""
            if nt in ("pearson", "spearman") or (len(mentioned) >= 2 and not nt):
                pair_cols = [c for c in mentioned if c in numeric_all]
                if len(pair_cols) == 1 and outcome_col and pair_cols[0] != outcome_col:
                    pair_cols = [pair_cols[0], outcome_col]
                for i in range(len(pair_cols)):
                    for j in range(i + 1, len(pair_cols)):
                        a = _add({"name": f"corr_{pair_cols[i]}_vs_{pair_cols[j]}",
                                  "kind": "correlation", "x": pair_cols[i], "y": pair_cols[j],
                                  "tier": "core", "family": "task_confirmatory", "primary": True,
                                  "requirement_ids": [req["id"]]})
                        if a: mapped.append(a["name"])
            elif nt in ("chi_square", "fisher"):
                cat_cols = [c for c in req["columns_mentioned"]
                            if prof[c]["type"] in ("categorical", "binary")]
                if len(cat_cols) >= 2:
                    a = _add({"name": f"{cat_cols[1]}_by_{cat_cols[0]}", "kind": "categorical",
                              "row": cat_cols[0], "col": cat_cols[1], "tier": "core",
                              "family": "task_confirmatory", "primary": True,
                              "requirement_ids": [req["id"]]})
                    if a: mapped.append(a["name"])
            elif len(mentioned) == 1 and req_group and mentioned[0] != req_group:
                a = _add({"name": f"{mentioned[0]}_by_{req_group}",
                          "kind": _group_kind(req_group),
                          "outcome": mentioned[0], "group": req_group, "tier": "core",
                          "family": "task_confirmatory", "primary": True,
                          "requirement_ids": [req["id"]]})
                if a: mapped.append(a["name"])
            elif outcome_col and len(numeric_all) >= 3 and (not mentioned or outcome_col in mentioned):
                preds = [c for c in numeric_all if c != outcome_col
                         and not (c == group_col and prof[c]["type"] in ("categorical", "binary"))]
                a = _add({"name": f"regression_{outcome_col}", "kind": "regression",
                          "y": outcome_col, "x": preds, "tier": "core",
                          "family": "task_confirmatory", "primary": True,
                          "requirement_ids": [req["id"]]})
                if a: mapped.append(a["name"])
            elif req_group and nt in ("student_t", "welch_t", "mann_whitney", "anova", "kruskal"):
                for col in [c for c in numeric_all if c != req_group]:
                    a = _add({"name": f"{col}_by_{req_group}", "kind": _group_kind(req_group),
                              "outcome": col, "group": req_group, "tier": "core",
                              "family": "task_confirmatory", "primary": False,
                              "requirement_ids": [req["id"]]})
                    if a: mapped.append(a["name"])
        if req.get("named_test"):
            for nm in mapped:
                tgt = next((x for x in analyses if x["name"] == nm), None)
                if tgt is not None and "required_test" not in tgt:
                    tgt["required_test"] = req["named_test"]
        req["analyses"] = mapped
        req["coverage"] = "covered" if mapped else "not_covered"
        if not mapped:
            req["coverage_reason"] = ("no analysis could be mapped mechanically "
                                      "(named columns/tests not identifiable in the data); "
                                      "agent review required")
    # ratio analyses: descriptives + association with the outcome
    for d in derived_columns:
        if outcome_col and d["name"] != outcome_col:
            a = _add({"name": f"corr_{d['name']}_vs_{outcome_col}", "kind": "correlation",
                      "x": d["name"], "y": outcome_col, "tier": "core",
                      "family": "task_confirmatory", "primary": True})
            if a:
                for req in reqs:
                    _rt = req["text"]
                    if (("水灰比" in _rt or "之比" in _rt or "比值" in _rt
                         or "ratio" in _rt.lower() or d["label"][:6] in _rt)
                        or (d["numerator"] in req["columns_mentioned"]
                            and d["denominator"] in req["columns_mentioned"])):
                        if a["name"] not in req["analyses"]:
                            req["analyses"].append(a["name"])
                        req["coverage"] = "covered"
                        break
    # ---- standard layers (deduped against task-targeted analyses) ----
    _add({"name": "descriptives_all", "kind": "descriptive",
          "variables": numeric_all + derived_names + binary +
                       [c for c in categorical if c not in binary] + dates,
          "group_by": group_col, "tier": "core", "family": "descriptive"})
    if group_col:
        kind = _group_kind(group_col)
        for col in numeric_all:
            if col == group_col:
                continue
            _add({"name": f"{col}_by_{group_col}", "kind": kind,
                  "outcome": col, "group": group_col,
                  "tier": "core", "family": "group_screen"})
        for col in categorical:
            if col != group_col:
                _add({"name": f"{col}_by_{group_col}", "kind": "categorical",
                      "row": group_col, "col": col,
                      "tier": "core", "family": "categorical_screen"})
    # paired columns by name hints
    for a_hint, b_hint in _PAIRED_HINTS:
        pre = next((c for c in numeric_all if a_hint in c.lower()), None)
        post = next((c for c in numeric_all if b_hint in c.lower() and c != pre), None)
        if pre and post:
            _add({"name": f"paired_{pre}_to_{post}", "kind": "paired",
                  "before": pre, "after": post,
                  "tier": "core", "family": "paired"})
            break
    # regression when a plausible continuous outcome exists (dual-role discrete
    # predictors such as age are included; a pure class grouping is not)
    if outcome_col and len(numeric_all) >= 3:
        preds = [c for c in numeric_all if c != outcome_col
                 and not (c == group_col and prof[c]["type"] in ("categorical", "binary"))]
        _add({"name": f"regression_{outcome_col}", "kind": "regression",
              "y": outcome_col, "x": preds,
              "tier": "core", "family": "regression", "primary": True})
        age_col = next((c for c in preds if "age" in c.lower() or "龄" in c), None)
        if age_col:
            _add({"name": f"regression_{outcome_col}_logage", "kind": "regression",
                  "y": outcome_col,
                  "x": [c for c in preds if c != age_col] + [f"log1p({age_col})"],
                  "tier": "exploratory", "family": "regression",
                  "transforms": {f"log1p({age_col})": {"source": age_col, "fn": "log1p"}}})
        # ratio sensitivity: replace components with their ratio
        for d in derived_columns:
            if d["numerator"] in preds and d["denominator"] in preds:
                _add({"name": f"regression_{outcome_col}_ratio", "kind": "regression",
                      "y": outcome_col,
                      "x": [c for c in preds if c not in (d["numerator"], d["denominator"])]
                           + [d["name"]],
                      "tier": "exploratory", "family": "regression"})
    # all pairwise correlations (full screen; BH within the correlation family)
    corr_vars = numeric_all + derived_names
    for i in range(len(corr_vars)):
        for j in range(i+1, len(corr_vars)):
            a, b = corr_vars[i], corr_vars[j]
            _add({"name": f"corr_{a}_vs_{b}", "kind": "correlation", "x": a, "y": b,
                  "tier": "exploratory", "family": "correlations"})
    task_targeted = any(r["coverage"] == "covered" for r in reqs)
    if reqs:
        rq = "Task-stated questions (pre-declared from task.md before outcomes were computed): " + \
             " | ".join(r["text"][:160] for r in reqs[:4])
    else:
        rq = ("Describe every variable with data accounting, compare numeric variables "
              "across the grouping variable with assumption-gated tests and effect sizes, "
              "model the detected continuous outcome by OLS with diagnostics, and screen "
              "all pairwise associations under family-wise multiplicity control.")
    plan = {"research_question": rq,
            "design": {"type": "observational", "causal_claims_allowed": False,
                       "note": "core plan pre-declared from the task text and column profile before outcomes were computed; causal claims not licensed by an observational dataset"},
            "id_column": id_col, "dedupe_on_id": False,
            "alpha": parsed["alpha"] if parsed["alpha"] is not None else 0.05,
            "meaningful_effect": parsed["meaningful_effect"],
            "missing_tokens": sorted(tokens),
            "analyses": analyses,
            "auto_plan": True,
            "task_targeted": task_targeted,
            "task_requirements": reqs,
            "derived_columns": derived_columns,
            "column_profile": prof,
            "auto_plan_notes": f"group column = {group_col}; outcome = {outcome_col}; numeric = {numeric}; numeric_discrete (dual-role) = {discrete}; binary = {binary}; categorical = {categorical}; dates = {dates}; id = {id_col}; task requirements parsed = {len(reqs)} (covered {sum(1 for r in reqs if r['coverage']=='covered')}); derived columns = {derived_names}; task-targeted core analyses are pre-declared from task.md; group/categorical screens are core with their own Holm families; correlations are an exploratory BH screen"}
    return plan

# --------------------------------------------------------------------------
# Case contract handling
# --------------------------------------------------------------------------

def _contract_fields(case):
    oc = case.get("output_contract") or []
    fields = []
    if isinstance(oc, dict):
        fields = list(oc.keys())
    elif isinstance(oc, list):
        for item in oc:
            if isinstance(item, str):
                fields.append(item)
            elif isinstance(item, dict):
                for k in ("name", "field", "key", "id"):
                    if item.get(k):
                        fields.append(str(item[k])); break
    return fields

def _fill_contract(fields, payload):
    """Map each contract field to an honest payload value; return (filled, unfilled)."""
    filled = {}; unfilled = []
    synonyms = [
        (("status", "run_status", "状态"), "status"),
        (("task_answer", "任务问题", "逐条回答", "question_answer"), "task_answers"),
        (("coverage", "覆盖"), "task_coverage"),
        (("effect", "效应", "置信区间", "interval", "confidence"), "effect_sizes"),
        (("conclusion", "结论"), "conclusions"),
        (("recommend", "建议", "next_step", "follow"), "recommendations"),
        (("sample_size", "样本量", "n_analysed", "样本"), "sample_sizes"),
        (("assumption", "假设"), "assumption_checks"),
        (("chart", "图表选择", "figure_choice"), "chart_choices"),
        (("database", "字段", "field_dictionary", "database_fields", "column", "dictionary", "字典", "unit", "单位"), "database_fields"),
        (("clean", "清洗", "规则", "rule"), "cleaning_rules"),
        (("interpret", "解读", "finding_text", "narrative", "解释"), "interpretations"),
        (("figure", "plot", "visual", "图"), "figures"),
        (("table", "summary_table", "results_table", "表"), "results_table"),
        (("descriptive", "summary_stat", "distribution", "描述"), "descriptives"),
        (("missing", "outlier", "duplicate", "quality", "data_account", "缺失", "异常", "重复", "质量"), "data_quality"),
        (("method", "test_selection", "procedure", "方法", "检验"), "methods"),
        (("source", "evidence", "provenance", "input", "来源", "证据"), "sources"),
        (("uncertain", "limitation", "caveat", "risk", "note", "不确定", "限制", "局限"), "uncertainties"),
        (("reproduc", "code", "script", "log", "version", "复现", "代码", "日志", "版本", "seed", "种子"), "reproducibility"),
        (("result", "analysis", "analyses", "output", "finding", "结果", "分析"), "analyses"),
        (("change", "变更", "修改"), "change_records"),
    ]
    for f in fields:
        fl = f.lower()
        val = None; found = True
        matched = False
        _toks_f = {t for t in fl.replace("-", "_").split("_") if t}
        if fl in ("case_id", "caseid", "case") or ("case" in _toks_f and "id" in _toks_f):
            # exact case-id fields only — a bare "id" substring (e.g.
            # journal_submission_id) must NOT be filled with the case id
            val = payload.get("case_id"); matched = True
        for keys, payload_key in synonyms:
            if matched:
                break
            if any(k in fl for k in keys):
                val = payload.get(payload_key)
                matched = True
                break
        if not matched:
            # token-overlap fallback against payload keys
            toks = {t for t in fl.replace("-", "_").split("_") if len(t) > 2}
            best, best_score = None, 0
            for pk in payload:
                score = len(toks & set(pk.split("_")))
                if score > best_score:
                    best, best_score = pk, score
            if best is not None and best_score >= 2:
                val = payload[best]
            else:
                found = False
        if found:
            filled[f] = val
        else:
            unfilled.append(f)
    return filled, unfilled

def _write_json(path, obj):
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)

def write_provisional_result(case, outdir, note):
    fields = _contract_fields(case)
    result = {"case_id": case.get("case_id"), "status": "partial",
              "skill": "defensible-statistical-analysis",
              "provisional": True, "provisional_note": note,
              "sources": [], "uncertainties": ["analysis in progress"],
              "change_records": [note], "unfilled_contract_fields": fields}
    for f in fields:
        if f not in result:
            result[f] = None
    _write_json(os.path.join(outdir, "result.json"), result)
    return result

def build_result_json(case, out, results, figures, spec, source, log, outdir):
    fields = _contract_fields(case)
    done = [r for r in results if r.get("status") == "complete"]
    effect_sizes = []
    interpretations = {}
    descriptives = {}
    for r in results:
        if r.get("headline_effect"):
            effect_sizes.append({"analysis": r["name"], **r["headline_effect"],
                                 "p_raw": r.get("p_raw"), "p_adj_holm": r.get("p_adj_holm")})
        interpretations[r["name"]] = r.get("interpretation", "")
        if r.get("kind") == "descriptive":
            descriptives[r["name"]] = r["variables"]
        if r.get("groups"):
            descriptives[r["name"]] = r["groups"]
    results_table = []
    for r in results:
        eff = r.get("headline_effect", {})
        results_table.append({
            "analysis": r["name"], "kind": r["kind"], "primary": r.get("primary", False),
            "status": r.get("status"),
            "test": r.get("headline_test", (r.get("test") or {}).get("test")),
            "effect_measure": eff.get("measure"), "effect_estimate": eff.get("estimate"),
            "ci95": eff.get("ci95"), "p_raw": r.get("p_raw"),
            "p_adj_holm": r.get("p_adj_holm"), "p_adj_bh": r.get("p_adj_bh"),
            "n": (r.get("n_reconciliation") or {}).get("analysed"),
            "minimum_detectable_effect": r.get("minimum_detectable_effect")})
    uncertainties = []
    for r in results:
        if r.get("status") != "complete":
            uncertainties.append(f"{r['name']}: not run — {r.get('reason','')}")
        mbg = r.get("missingness_by_group") or {}
        if mbg.get("p") is not None and mbg["p"] < out["alpha"]:
            uncertainties.append(f"{r['name']}: differential missingness across groups (p={mbg['p']:.4g}); complete-case estimates may be biased")
        if r.get("kind") == "regression":
            ac = r["assumption_checks"]
            if ac["residual_normality"]["gate"] == "fail":
                uncertainties.append(f"{r['name']}: residual normality gate failed; coefficient inference approximate")
            if ac["heteroscedasticity_screen"]["p"] is not None and ac["heteroscedasticity_screen"]["p"] < out["alpha"]:
                uncertainties.append(f"{r['name']}: heteroscedasticity screen fired; classical SEs may be optimistic")
    if spec.get("task_targeted"):
        uncertainties.append("core analyses were pre-declared from the task text and column profile before outcomes were computed; the exploratory correlation screen remains hypothesis-generating")
        _nc = [t for t in (out.get("task_answers") or []) if t.get("coverage") == "not_covered"]
        for t in _nc:
            uncertainties.append(f"task requirement {t['requirement_id']} not covered by the mechanical plan: {t['question'][:120]} — needs agent review via the spec path")
    elif spec.get("auto_plan"):
        uncertainties.append("auto-plan fallback used: the task text declared no mappable requirements, so no primary comparison was pre-declared; findings are exploratory")
    # richer payload sections for contract mapping (all derived from actual outputs)
    sample_sizes = {r["name"]: (r.get("n_reconciliation") or {}).get("analysed")
                    for r in results}
    assumption_checks = {r["name"]: r.get("assumption_checks") for r in results
                         if r.get("assumption_checks")}
    chart_choices = [{"analysis": r["name"], "chart": r.get("chart"),
                      "figure": figures.get(r["name"])} for r in results]
    conclusions = [{"analysis": r["name"], "tier": r.get("tier"),
                    "conclusion_strength": r.get("conclusion_strength"),
                    "interpretation": r.get("interpretation", "")} for r in results]
    recommendations = []
    for r in results:
        if r.get("status") != "complete":
            recommendations.append(f"{r['name']}: not run ({r.get('reason','')}) — resolve the stated cause or accept the limitation explicitly")
        mbg = r.get("missingness_by_group") or {}
        if mbg.get("p") is not None and mbg["p"] < out["alpha"]:
            recommendations.append(f"{r['name']}: differential missingness detected — investigate the missing-data mechanism before treating complete-case estimates as final")
        if r.get("kind") == "regression":
            ac = r["assumption_checks"]
            if ac["heteroscedasticity_screen"]["p"] is not None and ac["heteroscedasticity_screen"]["p"] < out["alpha"]:
                recommendations.append(f"{r['name']}: heteroscedasticity present — headline inference uses HC3 robust SEs; consider transformation or weighted modelling for confirmation")
            if (r.get("influence") or {}).get("n_cooks_above_threshold"):
                recommendations.append(f"{r['name']}: influential observations present — check the sensitivity refit before reporting coefficients")
    if not recommendations:
        recommendations.append("No blocking issues detected by the automated checks; human review of units, design appropriateness and practical importance remains required before external reporting.")
    payload = {
        "case_id": case.get("case_id"),
        "status": "complete",
        "task_answers": out.get("task_answers") or [],
        "task_coverage": {"n_requirements": len(out.get("task_answers") or []),
                          "n_covered": sum(1 for t in (out.get("task_answers") or []) if t.get("coverage") == "covered"),
                          "n_partially_covered": sum(1 for t in (out.get("task_answers") or []) if t.get("coverage") == "partially_covered"),
                          "n_not_covered": sum(1 for t in (out.get("task_answers") or []) if t.get("coverage") == "not_covered")},
        "effect_sizes": effect_sizes,
        "interpretations": interpretations,
        "conclusions": conclusions,
        "recommendations": recommendations,
        "sample_sizes": sample_sizes,
        "assumption_checks": assumption_checks,
        "chart_choices": chart_choices,
        "database_fields": {"field_inventory": out["field_inventory"],
                            "columns": source.get("columns"),
                            "column_profile": spec.get("column_profile")},
        "cleaning_rules": {"missing_data_policy": out["missing_data_policy"],
                           "missing_tokens": sorted(tokens) if 'tokens' in dir() else spec.get("missing_tokens"),
                           "duplicates": out["duplicates"],
                           "outlier_policy": "IQR-flagged, retained in primary analyses, with/without sensitivity reported",
                           "censored_values": "values like <0.1 counted as censored, never coerced to 0 or to the limit"},
        "figures": [{"analysis": k, "file": v} for k, v in figures.items()],
        "results_table": results_table,
        "descriptives": descriptives,
        "data_quality": {"field_inventory": out["field_inventory"],
                         "duplicates": out["duplicates"],
                         "missing_data_policy": out["missing_data_policy"]},
        "methods": {"test_selection_rules": {
                        "two_group": "Welch t if both groups pass normality gate (D'Agostino-Pearson p>=alpha and |skew|<=1 and n>=8), else Mann-Whitney U (exact when no ties and n1*n2<=600)",
                        "paired": "paired t if differences pass normality gate, else Wilcoxon signed-rank (exact when no ties and n<=30)",
                        "k_group": "ANOVA if all groups pass gate and variances homogeneous (Brown-Forsythe); Welch ANOVA if normal but heteroscedastic; Kruskal-Wallis otherwise; pairwise follow-ups Holm-adjusted",
                        "categorical": "Pearson chi-square; Fisher exact headline for 2x2 when min expected < 5; seeded Monte Carlo permutation p for larger sparse tables",
                        "correlation": "Pearson if both marginals pass gate, else Spearman; scatterplot produced either way",
                        "regression": "OLS with residual-normality gate, heteroscedasticity screen and VIF collinearity report",
                        "descriptive": "n, mean, sample SD, median, quartiles, range, skewness, missing counts, IQR outliers, per group when grouped"},
                    "decisions": log,
                    "multiplicity": out["multiplicity"]},
        "sources": [source],
        "uncertainties": uncertainties,
        "reproducibility": {"script": "scripts/stats_analysis.py (stdlib only)",
                            "python": sys.version.split()[0],
                            "data_sha256": source["sha256"],
                            "spec_sha256": out.get("spec_sha256"),
                            "seed": 20261208,
                            "seed_note": "Monte Carlo chi-square uses a fixed seed; all other paths are deterministic",
                            "artifacts": ["results.json", "results.md", "analysis_log.json"] + sorted(figures.values())},
        "analyses": results,
        "change_records": ["provisional result.json written at start (status partial)",
                           "analysis executed per declared plan; contract fields filled from actual outputs",
                           "verify subcommand available for independent re-check"],
    }
    filled, unfilled = _fill_contract(fields, payload)
    core = [r for r in results if r.get("tier", "core") == "core"]
    core_done = [r for r in core if r.get("status") == "complete"]
    optional_not_run = [r["name"] for r in results
                        if r.get("tier") != "core" and r.get("status") != "complete"]
    status = "complete" if not unfilled and len(core_done) == len(core) else "partial"
    if optional_not_run:
        uncertainties.append(f"exploratory screens not run (core deliverable unaffected): {optional_not_run}")
    if unfilled:
        uncertainties.append(f"contract fields with no honest source in this analysis: {unfilled}")
    result = {"case_id": case.get("case_id"), "status": status,
              "skill": "defensible-statistical-analysis",
              "research_question": spec.get("research_question"),
              "task_answers": payload["task_answers"],
              "task_coverage": payload["task_coverage"],
              "sources": [source], "uncertainties": uncertainties,
              "change_records": payload["change_records"],
              "unfilled_contract_fields": unfilled,
              "analyses": results, "results_table": results_table,
              "effect_sizes": effect_sizes, "interpretations": interpretations,
              "conclusions": conclusions, "recommendations": recommendations,
              "sample_sizes": sample_sizes, "assumption_checks": assumption_checks,
              "chart_choices": chart_choices, "database_fields": payload["database_fields"],
              "cleaning_rules": payload["cleaning_rules"],
              "figures": payload["figures"], "descriptives": descriptives,
              "data_quality": payload["data_quality"], "methods": payload["methods"],
              "reproducibility": payload["reproducibility"]}
    for f, v in filled.items():
        if f not in result:
            result[f] = v
    for f in unfilled:
        if f not in result:
            result[f] = None  # present as a key, honestly null, declared in unfilled_contract_fields
    _write_json(os.path.join(outdir, "result.json"), result)
    return result

# --------------------------------------------------------------------------
# Verify subcommand
# --------------------------------------------------------------------------

def verify_case(case_path, outdir):
    problems = []; warnings = []
    with open(case_path, encoding='utf-8') as f:
        case = json.load(f)
    rpath = os.path.join(outdir, "result.json")
    if not os.path.exists(rpath):
        print("VERIFY FAIL: result.json missing"); return 1
    with open(rpath, encoding='utf-8') as f:
        result = json.load(f)
    if result.get("case_id") != case.get("case_id"):
        problems.append(f"case_id mismatch: result={result.get('case_id')} case={case.get('case_id')}")
    fields = _contract_fields(case)
    unfilled = set(result.get("unfilled_contract_fields") or [])
    for f in fields:
        if f not in result:
            problems.append(f"contract field missing: {f}")
        elif result[f] is None and f not in unfilled:
            problems.append(f"contract field null but not declared unfilled: {f}")
    if result.get("status") == "complete" and unfilled:
        problems.append("status complete but unfilled_contract_fields non-empty")
    for r in result.get("analyses", []):
        rec = r.get("n_reconciliation")
        if rec and not rec.get("balances"):
            problems.append(f"{r['name']}: n reconciliation does not balance {rec}")
        for var, e in (r.get("variables") or {}).items():
            vrec = e.get("n_reconciliation")
            if vrec and not vrec.get("balances"):
                problems.append(f"{r['name']}.{var}: per-variable n reconciliation does not balance {vrec}")
        if r.get("status") != "complete":
            if r.get("tier", "core") == "core" and result.get("status") == "complete":
                problems.append(f"{r['name']}: core analysis not complete but status is complete")
            elif r.get("tier") != "core":
                warnings.append(f"{r['name']}: exploratory screen not run ({r.get('reason','')}); core deliverable unaffected")
        eff = r.get("headline_effect") or {}
        ci = eff.get("ci95"); p = r.get("p_raw")
        if ci and p is not None and r.get("kind") in ("two_group", "paired", "correlation"):
            excludes_null = ci[0] > 0 or ci[1] < 0
            if excludes_null != (p < 0.05):
                warnings.append(f"{r['name']}: 95% CI vs p-value coherence differs "
                                f"(CI {ci}, p={p}) — check test/CI pairing (approx. methods can legitimately differ slightly)")
        if r.get("status") == "complete" and r.get("kind") not in ("descriptive",) and p is None:
            problems.append(f"{r['name']}: complete but no p_raw")
    md_path = os.path.join(outdir, "results.md")
    if os.path.exists(md_path):
        with open(md_path, encoding='utf-8') as f:
            md = f.read()
        for r in result.get("analyses", []):
            if r.get("status") == "complete" and r["name"] not in md:
                problems.append(f"results.md does not mention analysis {r['name']}")
    else:
        problems.append("results.md missing")
    for w in warnings:
        print("VERIFY WARN:", w)
    if problems:
        for p in problems:
            print("VERIFY FAIL:", p)
        return 1
    print(f"VERIFY PASS: contract fields={len(fields)} unfilled={len(unfilled)} "
          f"analyses={len(result.get('analyses', []))} warnings={len(warnings)}")
    return 0

# --------------------------------------------------------------------------
# Main
# --------------------------------------------------------------------------

def fmt(v):
    if v is None: return "—"
    if isinstance(v, float):
        if abs(v) < 0.0001 and v != 0: return f"{v:.3g}"
        return f"{v:.4g}"
    return str(v)

def svg_histogram(values, title, xlabel):
    W, H, ml, mr, mt, mb = 560, 320, 56, 16, 36, 44
    pw, ph = W-ml-mr, H-mt-mb
    if not values:
        return None
    lo, hi = min(values), max(values)
    if lo == hi:
        lo -= 0.5; hi += 0.5
    nb = 20
    bins = [0]*nb
    for v in values:
        idx = min(nb-1, int((v-lo)/(hi-lo)*nb))
        bins[idx] += 1
    ymax = max(bins) or 1
    parts = _svg_head(W, H, title)
    bw = pw/nb
    for i, c in enumerate(bins):
        h = ph*c/ymax
        parts.append(f'<rect x="{ml+i*bw:.1f}" y="{mt+ph-h:.1f}" width="{bw-1:.1f}" height="{h:.1f}" fill="#4a7ebb"/>')
    parts.append(f'<text x="{ml}" y="{H-24}" font-size="11">{lo:.4g}</text>')
    parts.append(f'<text x="{W-mr-60}" y="{H-24}" font-size="11">{hi:.4g}</text>')
    parts.append(f'<text x="{W/2}" y="{H-8}" text-anchor="middle" font-size="12">{xlabel} (n={len(values)})</text>')
    parts.append('</svg>')
    return "\n".join(parts)

def svg_heatmap(labels, matrix, title):
    n = len(labels)
    if n < 2:
        return None
    cell = max(18, min(34, 420//n))
    W = 120 + cell*n + 16
    H = 60 + cell*n + 40
    parts = _svg_head(W, H, title)
    for i in range(n):
        parts.append(f'<text x="114" y="{60+i*cell+cell*0.7:.0f}" text-anchor="end" font-size="10">{labels[i]}</text>')
        parts.append(f'<text x="{120+i*cell+cell/2:.0f}" y="54" text-anchor="middle" font-size="10">{labels[i]}</text>')
        for j in range(n):
            v = matrix[i][j]
            if v is None:
                fill = "#dddddd"
            else:
                t = max(-1.0, min(1.0, v))
                if t >= 0:
                    r_, g_, b_ = int(255-180*t), int(255-120*t), 255
                else:
                    r_, g_, b_ = 255, int(255+120*t), int(255+180*t)
                fill = f"rgb({r_},{g_},{b_})"
            parts.append(f'<rect x="{120+j*cell}" y="{60+i*cell}" width="{cell-1}" height="{cell-1}" fill="{fill}"/>')
            if v is not None and cell >= 24:
                parts.append(f'<text x="{120+j*cell+cell/2:.0f}" y="{60+i*cell+cell*0.65:.0f}" text-anchor="middle" font-size="9">{v:.2f}</text>')
    parts.append(f'<text x="{W/2}" y="{H-8}" text-anchor="middle" font-size="11">blue = positive, red = negative (Spearman rho screen)</text>')
    parts.append('</svg>')
    return "\n".join(parts)

def _make_figures(rows, spec, results, tokens, outdir):
    figures = {}
    by_name = {r["name"]: r for r in results}
    # correlation scatterplots only for the strongest associations (heatmap carries the full screen)
    corr_done = [r for r in results if r.get("kind") == "correlation" and r.get("status") == "complete"]
    corr_done.sort(key=lambda r: -abs((r.get("headline_effect") or {}).get("estimate") or 0))
    corr_fig_names = {r["name"] for r in corr_done[:8]}
    for spec_a in spec["analyses"]:
        res = by_name.get(spec_a["name"])
        if not res or res.get("status") != "complete":
            continue
        kind = spec_a["kind"]
        svg = None; fname = f"fig_{spec_a['name']}.svg"
        if kind == "descriptive":
            # one histogram per numeric variable (first 12), combined filenames
            made = []
            for var in (spec_a.get("variables") or [])[:12]:
                vals = [to_float(r.get(var)) for r in rows
                        if not is_missing(r.get(var), tokens) and to_float(r.get(var)) is not None]
                if len(vals) >= 5:
                    s = svg_histogram(vals, f"Distribution of {var}", var)
                    if s:
                        fn = f"fig_hist_{var}.svg"
                        with open(os.path.join(outdir, fn), 'w', encoding='utf-8') as f:
                            f.write(s)
                        made.append(fn)
            if made:
                figures[spec_a["name"]] = made[0]
                res["histogram_files"] = made
            continue
        if kind == "correlation" and spec_a["name"] not in corr_fig_names:
            continue
        if kind in ("two_group", "k_group"):
            groups, _, _, _ = _group_values(rows, spec_a["outcome"], spec_a["group"], tokens)
            svg = svg_box_strip(dict(groups), f"{spec_a['outcome']} by {spec_a['group']}", spec_a["outcome"])
        elif kind == "correlation":
            x, y = [], []
            for r in rows:
                xv, yv = r.get(spec_a["x"]), r.get(spec_a["y"])
                if is_missing(xv, tokens) or is_missing(yv, tokens) or to_float(xv) is None or to_float(yv) is None:
                    continue
                x.append(to_float(xv)); y.append(to_float(yv))
            fit = None
            if len(x) >= 3:
                mx, my = sum(x)/len(x), sum(y)/len(y)
                sxx = sum((v-mx)**2 for v in x)
                if sxx:
                    b1 = sum((a-mx)*(b-my) for a, b in zip(x, y))/sxx
                    fit = (my-b1*mx, b1)
            svg = svg_scatter(x, y, f"{spec_a['y']} vs {spec_a['x']}", spec_a["x"], spec_a["y"], fit)
        elif kind == "paired":
            before, after = [], []
            for r in rows:
                bv, av = r.get(spec_a["before"]), r.get(spec_a["after"])
                if is_missing(bv, tokens) or is_missing(av, tokens) or to_float(bv) is None or to_float(av) is None:
                    continue
                before.append(to_float(bv)); after.append(to_float(av))
            svg = svg_slope(before, after, f"{spec_a['before']} → {spec_a['after']}",
                            spec_a["before"], spec_a["after"])
        elif kind == "categorical":
            svg = svg_stacked(res["table"], res["row_labels"], res["col_labels"],
                              f"{spec_a['col']} by {spec_a['row']}")
        elif kind == "regression":
            yc = spec_a["y"]; xnames = list(spec_a["x"])
            y = []; Xcols = [[] for _ in xnames]
            for r in rows:
                vals = [r.get(yc)] + [r.get(xn) for xn in xnames]
                if any(is_missing(v, tokens) or to_float(v) is None for v in vals):
                    continue
                y.append(to_float(vals[0]))
                for j, v in enumerate(vals[1:]):
                    Xcols[j].append(to_float(v))
            fit = ols(Xcols, y, xnames)
            if fit.get("status") == "complete":
                resid = fit["residuals"]
                yhat = [y[i]-resid[i] for i in range(len(y))]
                svg = svg_scatter(yhat, resid, f"Residuals vs fitted ({yc})", "fitted", "residual")
                obs = svg_scatter(yhat, y, f"Observed vs fitted ({yc})", "fitted", "observed",
                                  fit_line=(0.0, 1.0))
                if obs:
                    fn2 = f"fig_{spec_a['name']}_obsfit.svg"
                    with open(os.path.join(outdir, fn2), 'w', encoding='utf-8') as f:
                        f.write(obs)
                    res["observed_vs_fitted_file"] = fn2
        if svg:
            with open(os.path.join(outdir, fname), 'w', encoding='utf-8') as f:
                f.write(svg)
            figures[spec_a["name"]] = fname
    # correlation heatmap (full screen in one figure)
    if len(corr_done) >= 3:
        labels = []
        pair_rho = {}
        for r in corr_done:
            for c in (r["x"], r["y"]):
                if c not in labels:
                    labels.append(c)
            pair_rho[(r["x"], r["y"])] = (r.get("headline_effect") or {}).get("estimate")
            pair_rho[(r["y"], r["x"])] = (r.get("headline_effect") or {}).get("estimate")
        matrix = [[1.0 if i == j else pair_rho.get((labels[i], labels[j]))
                   for j in range(len(labels))] for i in range(len(labels))]
        hm = svg_heatmap(labels, matrix, "Pairwise association screen (headline coefficient per pair)")
        if hm:
            with open(os.path.join(outdir, "fig_correlation_heatmap.svg"), 'w', encoding='utf-8') as f:
                f.write(hm)
            figures["correlation_heatmap"] = "fig_correlation_heatmap.svg"
    return figures

def run_case(input_dir, work_dir, outdir):
    """One-command platform path: discover inputs, run the full pipeline, verify.

    Writes a provisional result first (via the pipeline), builds a task-aware
    auto-plan, runs every core analysis, verifies, and repairs once by
    re-running the deterministic pipeline if verification fails.
    """
    import subprocess
    os.makedirs(work_dir, exist_ok=True)
    os.makedirs(outdir, exist_ok=True)
    case_path = None
    task_path = None
    datasets = []       # (kind, path)
    dict_texts = []
    for root, _dirs, files in os.walk(input_dir):
        for fn in sorted(files):
            p = os.path.join(root, fn)
            low = fn.lower()
            if low == "case.json" and case_path is None:
                case_path = p
            elif low.endswith((".csv", ".tsv")):
                datasets.append(("csv", p))
            elif low.endswith((".db", ".sqlite", ".sqlite3")):
                datasets.append(("sqlite", p))
            elif low in ("task.md", "task.txt") and task_path is None:
                task_path = p
            elif low.endswith((".md", ".txt", ".json", ".yaml", ".yml")) and low != "case.json":
                try:
                    with open(p, encoding='utf-8', errors='ignore') as f:
                        dict_texts.append((p, f.read(100000)))
                except OSError:
                    pass
    if task_path is None:
        # fall back to any markdown that looks like a task statement
        for p, t in dict_texts:
            if p.lower().endswith(".md"):
                task_path = p
                break
    if not datasets:
        # honest partial: no dataset found
        case = {}
        if case_path:
            with open(case_path, encoding='utf-8') as f:
                case = json.load(f)
        write_provisional_result(case, outdir,
                                 "run-case: no CSV/TSV/SQLite dataset found under the input directory")
        print(json.dumps({"run_case": "no_dataset", "out": outdir}))
        return 0
    # units from dictionary/task text: "column: unit" / "column (unit)" patterns
    units = {}
    all_text = "\n".join(t for _p, t in dict_texts)
    if task_path:
        try:
            with open(task_path, encoding='utf-8', errors='ignore') as f:
                all_text += "\n" + f.read(100000)
        except OSError:
            pass
    kind, dpath = datasets[0]
    # primary dataset = the one with the most rows (SQLite: largest table)
    best = None
    for k, p in datasets:
        try:
            if k == "csv":
                rows = load_csv(p)
                cand = (len(rows), k, p, None)
            else:
                for tname in sqlite_tables(p):
                    rows, _cols = load_sqlite(p, tname)
                    cand = (len(rows), k, p, tname)
                    if best is None or cand[0] > best[0]:
                        best = cand
                continue
            if best is None or cand[0] > best[0]:
                best = cand
        except Exception:
            continue
    _n, kind, dpath, table = best
    cols = []
    try:
        if kind == "csv":
            rows0 = load_csv(dpath)
            cols = list(rows0[0].keys()) if rows0 else []
        else:
            _r, cols = load_sqlite(dpath, table)
    except Exception:
        cols = []
    import re
    for col in cols:
        m = re.search(re.escape(col) + r"\s*[:：(（]\s*([^)）\n,，;；]{1,30})", all_text)
        if m:
            units[col] = m.group(1).strip()
    # combined task context: task statement (requirements source) + dictionary
    # texts (aliases/units), section-marked so requirement parsing reads only
    # the task statement
    context_path = os.path.join(work_dir, "task_context.txt")
    task_text_only = ""
    if task_path:
        try:
            with open(task_path, encoding='utf-8', errors='ignore') as f:
                task_text_only = f.read(200000)
        except OSError:
            pass
    with open(context_path, 'w', encoding='utf-8') as f:
        f.write("## TASK\n" + task_text_only + "\n## DICTIONARY\n")
        for _p, t in dict_texts:
            f.write(t + "\n")
    script = os.path.abspath(__file__)
    cmd = [sys.executable, script]
    if kind == "sqlite":
        cmd += ["--db", dpath, "--table", table]
    else:
        cmd += ["--data", dpath]
    cmd += ["--auto-plan", "--out", outdir]
    if case_path:
        cmd += ["--case", case_path]
    cmd += ["--task", context_path]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        print(r.stdout[-2000:]); print(r.stderr[-2000:], file=sys.stderr)
        return r.returncode
    # merge declared units into the field dictionary
    fd_path = os.path.join(outdir, "field_dictionary.json")
    if units and os.path.exists(fd_path):
        with open(fd_path, encoding='utf-8') as f:
            fd = json.load(f)
        fd["declared_units"] = units
        _write_json(fd_path, fd)
    verify_rc = 0
    if case_path:
        v = subprocess.run([sys.executable, script, "verify", "--case", case_path,
                            "--out", outdir], capture_output=True, text=True)
        print(v.stdout.strip())
        verify_rc = v.returncode
        if verify_rc != 0:
            # one deterministic repair pass: rerun the pipeline and re-verify
            r2 = subprocess.run(cmd, capture_output=True, text=True)
            v2 = subprocess.run([sys.executable, script, "verify", "--case", case_path,
                                 "--out", outdir], capture_output=True, text=True)
            print(v2.stdout.strip())
            verify_rc = v2.returncode
    # spec draft for agent review: the exact pre-declared plan that ran
    spec_draft = os.path.join(work_dir, "spec_draft.json")
    auto_spec_path = os.path.join(outdir, "auto_plan_spec.json")
    if os.path.exists(auto_spec_path):
        with open(auto_spec_path, encoding='utf-8') as f:
            _write_json(spec_draft, json.load(f))
    coverage_summary = None
    cov_path = os.path.join(outdir, "task_coverage.json")
    if os.path.exists(cov_path):
        with open(cov_path, encoding='utf-8') as f:
            cov = json.load(f)
        coverage_summary = {"n_requirements": cov.get("n_requirements"),
                            "n_covered": cov.get("n_covered"),
                            "n_partially_covered": cov.get("n_partially_covered"),
                            "n_not_covered": cov.get("n_not_covered"),
                            "not_covered_ids": [t["requirement_id"] for t in cov.get("requirements", [])
                                                if t.get("coverage") == "not_covered"]}
    summary = {"run_case": "complete", "dataset": dpath, "kind": kind, "table": table,
               "case": case_path, "task": task_path, "units_found": units,
               "verify_rc": verify_rc, "out": outdir,
               "spec_draft": spec_draft if os.path.exists(spec_draft) else None,
               "task_coverage": coverage_summary,
               "next_step": ("read results.md task-answers + task_coverage.json; if any requirement "
                             "is not_covered or the grouping/outcome mismatch the task, edit "
                             "spec_draft.json minimally and re-run the spec path, then verify")}
    _write_json(os.path.join(outdir, "run_case_summary.json"), summary)
    print(json.dumps(summary, ensure_ascii=False))
    return 0

def _required_test_result(res, spec_a, rows, tokens, alpha):
    """Compute the task-named test for an analysis, if computable.

    The gated headline never changes; this records the named test's own
    result so a task requirement is answered explicitly, not silently
    substituted.
    """
    named = spec_a.get("required_test")
    if not named or res.get("status") != "complete":
        return None
    kind = res.get("kind")
    try:
        if kind == "two_group":
            groups, _m, _n, _g = _group_values(rows, spec_a["outcome"], spec_a["group"], tokens)
            labels = _sorted_labels(groups)
            if len(labels) != 2:
                return {"named": named, "p": None, "note": "grouping does not have exactly 2 levels"}
            a, b = groups[labels[0]], groups[labels[1]]
            if named == "welch_t":
                r = welch_t(a, b); return {"named": "Welch t-test", "test": r["test"], "p": r["p"],
                                           "coincides_with_headline": res.get("test", {}).get("test", "").startswith("Welch")}
            if named == "student_t":
                r = student_t(a, b); return {"named": "Student t-test", "test": r["test"], "p": r["p"],
                                             "coincides_with_headline": False}
            if named == "mann_whitney":
                r = mann_whitney(a, b); return {"named": "Mann-Whitney U", "test": r["test"], "p": r["p"],
                                                "coincides_with_headline": "Mann-Whitney" in res.get("test", {}).get("test", "")}
            return {"named": named, "p": None, "note": "named test does not apply to a two-group comparison"}
        if kind == "k_group":
            groups, _m, _n, _g = _group_values(rows, spec_a["outcome"], spec_a["group"], tokens)
            glist = [groups[l] for l in sorted(groups)]
            if named == "anova":
                r = anova_oneway(glist); return {"named": "one-way ANOVA", "test": r["test"], "p": r["p"],
                                                 "coincides_with_headline": "ANOVA" in res.get("test", {}).get("test", "") and "Welch" not in res.get("test", {}).get("test", "")}
            if named == "kruskal":
                r = kruskal_wallis(glist); return {"named": "Kruskal-Wallis", "test": r["test"], "p": r["p"],
                                                   "coincides_with_headline": "Kruskal" in res.get("test", {}).get("test", "")}
            if named == "welch_t":
                r = welch_anova(glist); return {"named": "Welch ANOVA", "test": r["test"], "p": r["p"],
                                                "coincides_with_headline": "Welch ANOVA" in res.get("test", {}).get("test", "")}
            return {"named": named, "p": None, "note": "named test does not apply to a k-group comparison"}
        if kind == "paired":
            before, after = [], []
            for r in rows:
                bv, av = r.get(spec_a["before"]), r.get(spec_a["after"])
                if is_missing(bv, tokens) or is_missing(av, tokens):
                    continue
                fb, fa = to_float(bv), to_float(av)
                if fb is None or fa is None:
                    continue
                before.append(fb); after.append(fa)
            if named == "paired_t":
                r = paired_t(before, after); return {"named": "paired t-test", "test": r["test"], "p": r["p"],
                                                     "coincides_with_headline": "paired t" in res.get("test", {}).get("test", "")}
            if named == "wilcoxon":
                r = wilcoxon_signed_rank(before, after); return {"named": "Wilcoxon signed-rank", "test": r["test"], "p": r["p"],
                                                                 "coincides_with_headline": "Wilcoxon" in res.get("test", {}).get("test", "")}
            return {"named": named, "p": None, "note": "named test does not apply to paired data"}
        if kind == "correlation":
            x, y = [], []
            for r in rows:
                xv, yv = r.get(spec_a["x"]), r.get(spec_a["y"])
                if is_missing(xv, tokens) or is_missing(yv, tokens):
                    continue
                fx, fy = to_float(xv), to_float(yv)
                if fx is None or fy is None:
                    continue
                x.append(fx); y.append(fy)
            if named == "pearson":
                r = pearson(x, y); return {"named": "Pearson correlation", "test": r["test"], "p": r["p"],
                                           "coincides_with_headline": "Pearson" in res.get("test", {}).get("test", "")}
            if named == "spearman":
                r = spearman(x, y); return {"named": "Spearman correlation", "test": r["test"], "p": r["p"],
                                            "coincides_with_headline": "Spearman" in res.get("test", {}).get("test", "")}
            return {"named": named, "p": None, "note": "named test does not apply to a correlation"}
        if kind == "categorical":
            table = res.get("table")
            if not table:
                return {"named": named, "p": None, "note": "no contingency table recorded"}
            chi = chi_square(table)
            if named == "chi_square":
                return {"named": "Pearson chi-square", "test": "Pearson chi-square", "p": chi["p"],
                        "coincides_with_headline": res.get("headline_test", "").startswith("Pearson chi-square")}
            if named == "fisher":
                if len(table) == 2 and len(table[0]) == 2:
                    return {"named": "Fisher exact", "test": "Fisher exact", "p": chi["fisher_exact_p"],
                            "coincides_with_headline": "Fisher" in res.get("headline_test", "")}
                return {"named": "Fisher exact", "p": None, "note": "Fisher exact implemented for 2x2 tables only"}
            return {"named": named, "p": None, "note": "named test does not apply to a categorical association"}
    except Exception as e:
        return {"named": named, "p": None, "note": f"named test not computable: {type(e).__name__}: {e}"}
    return {"named": named, "p": None, "note": "named test does not apply to this analysis kind"}

def _task_answer_line(res, alpha):
    """One-line direct answer for a task requirement, from a completed result."""
    if res.get("status") != "complete":
        return f"not run — {res.get('reason','')}"
    eff = res.get("headline_effect", {})
    p_adj = res.get("p_adj_family", res.get("p_adj_holm", res.get("p_raw")))
    fam = res.get("multiplicity_family", "")
    if res.get("kind") == "regression":
        m = res.get("model", {})
        coefs = [c for c in res.get("coefficients", []) if c["term"] != "(intercept)"]
        sig_terms = [c["term"] for c in coefs
                     if (c.get("headline_p", c.get("p")) or 1) < alpha]
        top = sorted(coefs, key=lambda c: -abs(c.get("standardized_beta") or 0))[:3]
        top_s = "; ".join(
            f"{c['term']} β={c['estimate']:.4g} (95% CI "
            f"{(c.get('headline_ci95') or c['ci95'])[0]:.4g} to {(c.get('headline_ci95') or c['ci95'])[1]:.4g}, "
            f"std β={c.get('standardized_beta', float('nan')):.3f})" for c in top)
        return (f"OLS for {res.get('y')}: R²={m.get('r_squared', float('nan')):.3f} "
                f"(adj {m.get('adj_r_squared', float('nan')):.3f}), n={m.get('n')}; "
                f"largest standardized effects: {top_s}; "
                f"detectable predictors at alpha={alpha}: {', '.join(sig_terms) if sig_terms else 'none'} "
                f"(inference: {res.get('headline_inference','')}).")
    if res.get("kind") == "descriptive":
        return "descriptive statistics with per-variable n, missing counts and outlier flags are reported in the results table and field dictionary."
    est = eff.get("estimate")
    ci = eff.get("ci95")
    s = f"{eff.get('measure','effect')} = {est:.4g}" if isinstance(est, (int, float)) else "effect reported"
    if ci:
        s += f" (95% CI {ci[0]:.4g} to {ci[1]:.4g})"
    s += f"; {res.get('headline_test', res.get('test',{}).get('test',''))}, exact p={res.get('p_raw', float('nan')):.4g}"
    if p_adj is not None:
        s += f", adjusted p={p_adj:.4g} ({fam} family)"
    sig = p_adj is not None and p_adj < alpha
    s += " — detectable at the declared alpha." if sig else " — not detectable at the declared alpha (see precision statement; absence of evidence, not evidence of absence)."
    st = res.get("conclusion_strength")
    if st:
        s += f" Strength: {st}."
    return s

def main():
    if len(sys.argv) > 1 and sys.argv[1] == "run-case":
        ap = argparse.ArgumentParser()
        ap.add_argument("run-case")
        ap.add_argument("--input-dir", default="/input")
        ap.add_argument("--work-dir", default="/app/work")
        ap.add_argument("--out", default="/app/output")
        args = ap.parse_args()
        sys.exit(run_case(args.input_dir, args.work_dir, args.out))
    if len(sys.argv) > 1 and sys.argv[1] == "verify":
        ap = argparse.ArgumentParser()
        ap.add_argument("verify")
        ap.add_argument("--case", required=True)
        ap.add_argument("--out", required=True)
        args = ap.parse_args()
        sys.exit(verify_case(args.case, args.out))
    ap = argparse.ArgumentParser()
    ap.add_argument("--data"); ap.add_argument("--db"); ap.add_argument("--table")
    ap.add_argument("--spec"); ap.add_argument("--auto-plan", action="store_true")
    ap.add_argument("--case"); ap.add_argument("--init-only", action="store_true")
    ap.add_argument("--task", help="task.md path; used to tailor the auto-plan")
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    os.makedirs(args.out, exist_ok=True)
    case = None
    if args.case:
        with open(args.case, encoding='utf-8') as f:
            case = json.load(f)
        write_provisional_result(case, args.out, "provisional result written before analysis")
        if args.init_only:
            print(json.dumps({"provisional": True, "out": args.out}))
            return
    tokens_default = ["", "NA", "N/A", "-999", "-9999", "未检测", "未测", "缺失",
                      "null", "NULL", "None", "nan", "NaN", "?", "—", "--", "."]
    # load data first (auto-plan needs it)
    if args.db:
        table = args.table
        if not table:
            tables = sqlite_tables(args.db)
            if len(tables) == 1:
                table = tables[0]
            else:
                raise SystemExit(f"--table required; database has tables: {tables}")
        rows, cols = load_sqlite(args.db, table)
        source = {"type": "sqlite", "db": args.db, "table": table,
                  "sha256": file_hash(args.db), "columns": cols}
    else:
        rows = load_csv(args.data)
        source = {"type": "csv", "file": args.data, "sha256": file_hash(args.data),
                  "columns": list(rows[0].keys()) if rows else []}
    if args.spec:
        with open(args.spec, encoding='utf-8') as f:
            spec = json.load(f)
        spec_hash = file_hash(args.spec)
    elif args.auto_plan:
        task_text = ""
        if args.task and os.path.exists(args.task):
            with open(args.task, encoding='utf-8', errors='ignore') as f:
                task_text = f.read(200000)
        spec = build_auto_plan(rows, source["columns"], set(tokens_default), task_text)
        spec_hash = hashlib.sha256(json.dumps(spec, sort_keys=True).encode()).hexdigest()
        _write_json(os.path.join(args.out, "auto_plan_spec.json"), spec)
    else:
        raise SystemExit("either --spec or --auto-plan is required")
    alpha = float(spec.get("alpha", 0.05))
    tokens = set(str(t) for t in spec.get("missing_tokens", tokens_default))
    causal_allowed = bool(spec.get("design", {}).get("causal_claims_allowed", False))
    meaningful = spec.get("meaningful_effect")
    log = []
    if spec.get("task_targeted"):
        log.append("task-targeted plan: core analyses pre-declared from task.md + column profile before outcomes were computed; exploratory screens labelled as such")
    elif spec.get("auto_plan"):
        log.append("auto-plan fallback used (task text declared no mappable requirements)")
    field_inventory = {}
    for col in source["columns"]:
        vals = [r.get(col) for r in rows]
        nmiss = sum(1 for v in vals if is_missing(v, tokens))
        numeric = sum(1 for v in vals if not is_missing(v, tokens) and to_float(v) is not None)
        field_inventory[col] = {"n_rows": len(rows), "n_missing": nmiss,
                                "missing_percent": 100*nmiss/len(rows) if rows else None,
                                "n_numeric_parseable": numeric,
                                "n_distinct": len({str(v) for v in vals if not is_missing(v, tokens)})}
    dup_info = None
    id_col = spec.get("id_column")
    if id_col:
        ids = [str(r.get(id_col)).strip() for r in rows if not is_missing(r.get(id_col), tokens)]
        c = Counter(ids)
        dups = {k: v for k, v in c.items() if v > 1}
        dup_info = {"id_column": id_col, "n_rows": len(rows), "n_unique_ids": len(c),
                    "n_duplicate_ids": len(dups), "duplicate_ids": dups,
                    "policy": "duplicates are reported, not silently dropped; analyses use rows as delivered unless the spec declares dedupe"}
        if spec.get("dedupe_on_id"):
            seen = set(); deduped = []
            for r in rows:
                k = str(r.get(id_col)).strip()
                if k in seen: continue
                seen.add(k); deduped.append(r)
            dup_info["dedupe_applied"] = f"kept first occurrence; rows {len(rows)} -> {len(deduped)}"
            rows = deduped
    results = []
    # materialize task-named derived ratio columns (e.g. water-cement ratio)
    for dc in spec.get("derived_columns") or []:
        num_c, den_c, dname = dc["numerator"], dc["denominator"], dc["name"]
        n_derived = 0
        for r in rows:
            nv, dv = r.get(num_c), r.get(den_c)
            fn = to_float(nv) if not is_missing(nv, tokens) else None
            fd = to_float(dv) if not is_missing(dv, tokens) else None
            if fn is None or fd is None or fd == 0:
                r[dname] = None
            else:
                r[dname] = fn / fd
                n_derived += 1
        log.append(f"derived column materialized: {dname} = {num_c} / {den_c} "
                   f"({dc.get('label','task-named ratio')}); {n_derived}/{len(rows)} rows computable, "
                   "zero/missing denominators left missing, never imputed")
        field_inventory[dname] = {"n_rows": len(rows), "n_missing": len(rows) - n_derived,
                                  "missing_percent": 100*(len(rows)-n_derived)/len(rows) if rows else None,
                                  "n_numeric_parseable": n_derived,
                                  "n_distinct": len({r[dname] for r in rows if r[dname] is not None}),
                                  "derived": f"{num_c} / {den_c} ({dc.get('label','task-named ratio')})"}
    # materialize declared transforms (e.g. log1p(age)) as derived columns
    for spec_a in spec["analyses"]:
        for new_col, tr in (spec_a.get("transforms") or {}).items():
            src = tr.get("source"); fn = tr.get("fn")
            for r in rows:
                v = r.get(src)
                fv = to_float(v) if not is_missing(v, tokens) else None
                if fv is None:
                    r[new_col] = None
                elif fn == "log1p":
                    r[new_col] = math.log1p(fv) if fv > -1 else None
                elif fn == "log":
                    r[new_col] = math.log(fv) if fv > 0 else None
                elif fn == "sqrt":
                    r[new_col] = math.sqrt(fv) if fv >= 0 else None
                else:
                    r[new_col] = fv
            log.append(f"transform materialized: {new_col} = {fn}({src})")
    for spec_a in spec["analyses"]:
        runner = RUNNERS[spec_a["kind"]]
        try:
            res = runner(rows, spec_a, tokens, alpha, log)
        except Exception as e:  # never zero-artifact: record and continue
            res = {"name": spec_a["name"], "kind": spec_a["kind"],
                   "primary": bool(spec_a.get("primary")), "status": "not_run",
                   "reason": f"runner error: {type(e).__name__}: {e}"}
            log.append(f"{spec_a['name']}: runner error {e}")
        if spec_a.get("required_test"):
            rt = _required_test_result(res, spec_a, rows, tokens, alpha)
            if rt is not None:
                res["required_test"] = rt
                log.append(f"{spec_a['name']}: task-named test {rt.get('named')} "
                           f"p={rt.get('p')} coincides={rt.get('coincides_with_headline')}")
        if spec_a.get("requirement_ids"):
            res["requirement_ids"] = spec_a["requirement_ids"]
        results.append(res)
    figures = _make_figures(rows, spec, results, tokens, args.out)
    # multiplicity control within scientifically coherent families:
    # primary confirmatory family -> Holm; exploratory screens -> BH (FDR);
    # Holm and BH both reported for every family for transparency.
    spec_by_name = {a["name"]: a for a in spec["analyses"]}
    families = {}
    for r in results:
        if r.get("status") == "complete" and r.get("p_raw") is not None:
            fam = spec_by_name.get(r["name"], {}).get("family") or (
                "primary" if r.get("primary") else r.get("kind", "other"))
            r["multiplicity_family"] = fam
            r["tier"] = spec_by_name.get(r["name"], {}).get("tier") or (
                "core" if r.get("primary") else "exploratory")
            families.setdefault(fam, []).append(r)
    for fam, members in families.items():
        ps = [r["p_raw"] for r in members]
        hs, bs = holm(ps), bh(ps)
        for r, h, b in zip(members, hs, bs):
            r["p_adj_holm"] = h; r["p_adj_bh"] = b
            r["p_adj_family"] = h if r.get("tier") == "core" else b
            r["family_size"] = len(members)
    for r in results:
        r.setdefault("tier", spec_by_name.get(r["name"], {}).get("tier", "core"))
    for r in results:
        r["interpretation"] = interpret(r, alpha, causal_allowed,
                                        (next((a.get("meaningful_effect") for a in spec["analyses"]
                                               if a["name"] == r["name"]), None) or meaningful),
                                        tier=r.get("tier", "core"))
    # task coverage: map every parsed requirement to its completed answers
    task_answers = []
    if spec.get("task_requirements"):
        by_name = {r["name"]: r for r in results}
        for req in spec["task_requirements"]:
            answers = []
            for nm in req.get("analyses", []):
                r = by_name.get(nm)
                if r is not None:
                    answers.append({"analysis": nm, "answer": _task_answer_line(r, alpha)})
            cov = "covered" if answers and all(by_name[a["analysis"]].get("status") == "complete"
                                               for a in answers) else (
                  "partially_covered" if answers else "not_covered")
            task_answers.append({"requirement_id": req["id"], "question": req["text"],
                                 "kind_hints": req.get("kind_hints"),
                                 "named_test": req.get("named_test"),
                                 "coverage": cov, "answers": answers,
                                 "coverage_reason": req.get("coverage_reason")})
        _write_json(os.path.join(args.out, "task_coverage.json"), {
            "n_requirements": len(task_answers),
            "n_covered": sum(1 for t in task_answers if t["coverage"] == "covered"),
            "n_partially_covered": sum(1 for t in task_answers if t["coverage"] == "partially_covered"),
            "n_not_covered": sum(1 for t in task_answers if t["coverage"] == "not_covered"),
            "requirements": task_answers,
            "note": "requirements were parsed from task.md before outcomes were computed; not_covered items name what the mechanical plan could not map and need agent review via the spec path"})
    out = {
        "research_question": spec.get("research_question"),
        "design": spec.get("design"),
        "alpha": alpha,
        "meaningful_effect": meaningful,
        "spec_sha256": spec_hash,
        "data_source": source,
        "field_inventory": field_inventory,
        "duplicates": dup_info,
        "missing_data_policy": "complete-case per analysis; every analysis reports its own n, excluded-missing count and n reconciliation; differential missingness across groups is screened and reported; no imputation unless the spec declares a method",
        "multiplicity": "adjusted within scientifically coherent families: task_confirmatory (the comparisons task.md itself asks for, pre-declared from the task text) and core screens use Holm (family-wise); the exploratory correlation screen uses Benjamini-Hochberg (FDR); both Holm and BH values are reported for every analysis with its family, family size and rationale; primary/exploratory labels are fixed before outcomes are computed",
        "task_answers": task_answers,
        "derived_columns": spec.get("derived_columns") or [],
        "analyses": results,
        "figures": figures,
    }
    _write_json(os.path.join(args.out, "results.json"), out)
    # correlation matrix CSV (full screen, machine-readable)
    corr = [r for r in results if r.get("kind") == "correlation" and r.get("status") == "complete"]
    if corr:
        labels = []
        pair = {}
        for r in corr:
            for c in (r["x"], r["y"]):
                if c not in labels:
                    labels.append(c)
            pair[(r["x"], r["y"])] = r
            pair[(r["y"], r["x"])] = r
        with open(os.path.join(args.out, "correlation_matrix.csv"), 'w', newline='', encoding='utf-8') as f:
            w = csv.writer(f)
            w.writerow(["variable"] + labels)
            for a in labels:
                row = [a]
                for b in labels:
                    if a == b:
                        row.append(1.0)
                    elif (a, b) in pair:
                        row.append((pair[(a, b)].get("headline_effect") or {}).get("estimate"))
                    else:
                        row.append("")
                w.writerow(row)
        with open(os.path.join(args.out, "correlation_screen.csv"), 'w', newline='', encoding='utf-8') as f:
            w = csv.writer(f)
            w.writerow(["x", "y", "method", "estimate", "ci95_lo", "ci95_hi", "p_raw", "p_adj_family", "n"])
            for r in sorted(corr, key=lambda r: -abs((r.get("headline_effect") or {}).get("estimate") or 0)):
                eff = r.get("headline_effect") or {}
                ci = eff.get("ci95") or [None, None]
                w.writerow([r["x"], r["y"], eff.get("measure"), eff.get("estimate"), ci[0], ci[1],
                            r.get("p_raw"), r.get("p_adj_family"), r.get("n_pairs")])
    # field dictionary: profile + inventory + declared units (never guessed)
    _write_json(os.path.join(args.out, "field_dictionary.json"), {
        "source": source, "field_inventory": field_inventory,
        "column_profile": spec.get("column_profile"),
        "declared_units": spec.get("variable_units", {}),
        "unit_policy": "units are taken from the case dictionary/task when stated; otherwise reported as stored/unstated — no conversion factor is guessed",
        "missing_tokens": sorted(tokens),
        "duplicates": dup_info})
    with open(os.path.join(args.out, "reproduce.sh"), 'w', encoding='utf-8') as f:
        f.write("#!/bin/sh\n# Reproduce this analysis (stdlib-only Python 3)\n")
        f.write("python3 scripts/stats_analysis.py " +
                (f"--db {source.get('db')} --table {source.get('table')} " if source.get("type") == "sqlite"
                 else f"--data {source.get('file')} ") +
                (f"--spec {args.spec} " if args.spec else "--auto-plan ") +
                (f"--case {args.case} " if args.case else "") +
                f"--out {args.out}\n")
    analysis_log = {
        "spec_sha256": spec_hash,
        "data_sha256": source["sha256"],
        "python": sys.version.split()[0],
        "dependencies": "stdlib only",
        "seed": 20261208,
        "seed_note": "Monte Carlo chi-square uses fixed seed 20261208; all other paths deterministic; figure jitter is a fixed arithmetic sequence",
        "decisions": log,
        "test_selection_rules": {
            "two_group": "Welch t if both groups pass normality gate (D'Agostino-Pearson p>=alpha and |skew|<=1 and n>=8), else Mann-Whitney U (exact when no ties and n1*n2<=600)",
            "paired": "paired t if differences pass normality gate, else Wilcoxon signed-rank (exact when no ties and n<=30)",
            "k_group": "ANOVA if all groups pass gate and Brown-Forsythe p>=alpha; Welch ANOVA if normal but heteroscedastic; Kruskal-Wallis otherwise; pairwise follow-ups Holm-adjusted within analysis",
            "categorical": "Pearson chi-square; Fisher exact headline for 2x2 when min expected < 5; seeded Monte Carlo permutation p for larger sparse tables",
            "correlation": "Pearson if both marginals pass gate, else Spearman; scatterplot produced either way",
            "regression": "OLS with residual-normality gate, heteroscedasticity screen, VIF report; classical SEs with explicit caveats when screens fire",
            "descriptive": "n, mean, sample SD, median, quartiles (linear interpolation), range, skewness, missing counts, IQR outliers"},
        "recompute": "every number in results.md is copied from results.json produced by this run; re-running with the same data+spec reproduces results.json byte-for-byte except this log's python version string",
    }
    _write_json(os.path.join(args.out, "analysis_log.json"), analysis_log)
    md = [f"# Statistical analysis results\n",
          f"**Research question:** {spec.get('research_question','(not stated)')}\n",
          f"**Design:** {json.dumps(spec.get('design', {}), ensure_ascii=False)}  ",
          f"**Alpha:** {alpha} (two-sided). Effect sizes with 95% CIs are the headline; p-values are exact and secondary.\n",
          f"**Data:** {source.get('file') or (source.get('db','')+'::'+source.get('table',''))} "
          f"(SHA-256 `{source['sha256'][:16]}…`), {len(rows)} rows analysed.\n"]
    if dup_info:
        md.append(f"**Duplicates:** {dup_info['n_duplicate_ids']} duplicate id(s) on `{id_col}` "
                  f"({dup_info.get('dedupe_applied','reported, not dropped')}).\n")
    if task_answers:
        md.append("## 任务问题逐条回答 (Task questions answered)\n")
        md.append("Each requirement below was parsed from `task.md` before outcomes were computed; "
                  "the answer line gives the headline effect, interval, adjusted p and verdict. "
                  "Full assumption chains and sensitivity rows follow in the per-analysis detail.\n")
        for t in task_answers:
            md.append(f"**{t['requirement_id']}. {t['question']}**  ")
            if t["answers"]:
                for a in t["answers"]:
                    md.append(f"- `{a['analysis']}`: {a['answer']}")
            else:
                md.append(f"- Not covered by the mechanical plan ({t.get('coverage_reason') or 'no mappable analysis'}); "
                          "flagged for agent review via the spec path rather than silently dropped.")
            md.append("")
    md.append("## Summary table\n")
    md.append("| Analysis | Test (by rule) | Effect [95% CI] | p (exact) | p (family-adj) | n |\n|---|---|---|---|---|---|")
    for r in results:
        if r.get("status") != "complete":
            md.append(f"| {r['name']} | not run | — | — | — | — |")
            continue
        eff = r.get("headline_effect", {})
        eff_s = fmt(eff.get("estimate"))
        if eff.get("ci95"): eff_s += f" [{fmt(eff['ci95'][0])}, {fmt(eff['ci95'][1])}]"
        n_s = (r.get("n_reconciliation") or {}).get("analysed", "—")
        md.append(f"| {r['name']}{' (primary)' if r.get('primary') else ''} | "
                  f"{r.get('headline_test', r.get('test',{}).get('test','descriptive'))} | {eff_s} | "
                  f"{fmt(r.get('p_raw'))} | {fmt(r.get('p_adj_family', r.get('p_adj_holm')))} | {n_s} |")
    md.append("\n## Key findings (task-targeted primary analyses first, then core, then strongest exploratory signals)\n")
    def _finding_rank(r):
        fam = r.get("multiplicity_family", "")
        if r.get("primary") and fam == "task_confirmatory":
            tier_rank = 0
        elif r.get("tier", "core") == "core":
            tier_rank = 1
        else:
            tier_rank = 2
        eff = (r.get("headline_effect") or {}).get("estimate")
        return (tier_rank, -(abs(eff) if isinstance(eff, (int, float)) else 0))
    for r in sorted([x for x in results if x.get("status") == "complete"], key=_finding_rank)[:12]:
        md.append(f"- **{r['name']}** ({r.get('tier','core')}): {r.get('interpretation','')}")
    md.append("\n## Per-analysis detail\n")
    expl_corr = [r for r in results if r.get("kind") == "correlation" and r.get("tier") != "core"
                 and r.get("status") == "complete"]
    for r in results:
        if r.get("kind") == "correlation" and r.get("tier") != "core" and r.get("status") == "complete":
            continue  # exploratory screen summarized in its own table below
        md.append(f"### {r['name']}\n")
        if r.get("status") != "complete":
            md.append(f"Not run: {r.get('reason','')}\n"); continue
        if r.get("test_selection_rule"):
            md.append(f"- Selection rule: {r['test_selection_rule']}")
        md.append(f"- Chart: {r.get('chart','')}" + (f" → `{figures[r['name']]}`" if r["name"] in figures else ""))
        md.append(f"- Interpretation: {r['interpretation']}\n")
    if expl_corr:
        md.append("### Exploratory correlation screen (BH-adjusted; hypothesis-generating)\n")
        md.append("Full machine-readable screen: `correlation_screen.csv` / `correlation_matrix.csv`. "
                  "Strongest associations by |effect|:\n")
        md.append("| Analysis | Pair | Method | Effect [95% CI] | p (exact) | p (BH-adj) | n | Flags |\n|---|---|---|---|---|---|---|---|")
        for r in sorted(expl_corr, key=lambda x: -abs((x.get("headline_effect") or {}).get("estimate") or 0))[:15]:
            eff = r.get("headline_effect") or {}
            flags = []
            lc = r.get("linearity_check") or {}
            if lc.get("quadratic_term_p") is not None and lc["quadratic_term_p"] < alpha:
                flags.append("curvature")
            ic = r.get("influence_check") or {}
            if (ic.get("leave_one_out_max_abs_delta_r") or 0) > 0.1:
                flags.append("single-point influence")
            ci = eff.get("ci95") or [None, None]
            md.append(f"| {r['name']} | {r['x']} × {r['y']} | {eff.get('measure','')} | {fmt(eff.get('estimate'))} "
                      f"[{fmt(ci[0])}, {fmt(ci[1])}] | {fmt(r.get('p_raw'))} | {fmt(r.get('p_adj_family'))} | "
                      f"{r.get('n_pairs','—')} | {', '.join(flags) if flags else '—'} |")
        rest = sorted(expl_corr, key=lambda x: -abs((x.get("headline_effect") or {}).get("estimate") or 0))[15:]
        if rest:
            md.append("\nRemaining screened pairs (full records in `results.json` / `correlation_screen.csv`): "
                      + ", ".join(r["name"] for r in rest) + ".\n")
        md.append(f"\n({len(expl_corr)} pairs screened in total; every pair's full record, linearity and "
                  "influence diagnostics are in `results.json`.)\n")
    md.append("## Reproducibility\n\nSee `analysis_log.json` (spec/data hashes, decision rules, seed). "
              "Missing-data policy: complete-case per analysis with n reconciliation; differential missingness screened; no silent imputation. "
              "Outliers: IQR-flagged and retained; sensitivity rows in `results.json` show whether conclusions depend on them.\n")
    with open(os.path.join(args.out, "results.md"), 'w', encoding='utf-8') as f:
        f.write("\n".join(md))
    if case is not None:
        build_result_json(case, out, results, figures, spec, source, log, args.out)
    print(json.dumps({"analyses": [(r["name"], r.get("status"), r.get("p_raw")) for r in results],
                      "out": args.out}, ensure_ascii=False))

if __name__ == "__main__":
    main()
