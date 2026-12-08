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

def ols(Xcols, y, xnames):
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
    # VIF per predictor (regress each on the others)
    vifs = {}
    if p >= 2:
        for j in range(p):
            others = [Xcols[m] for m in range(p) if m != j]
            sub = ols(others, Xcols[j], [xnames[m] for m in range(p) if m != j])
            r2j = sub.get("r_squared", 0.0)
            vifs[xnames[j]] = 1/(1-r2j) if r2j < 1 else float('inf')
    return {"status": "complete", "n": n, "n_predictors": p,
            "r_squared": r2, "adj_r_squared": adj_r2,
            "f_statistic": F, "f_df": [p, df_res],
            "f_p": f_sf(F, p, df_res) if df_res > 0 else None,
            "residual_sd": math.sqrt(sigma2),
            "coefficients": coefs, "vif": vifs,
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

def run_descriptive(rows, spec_a, tokens, alpha, log):
    variables = spec_a.get("variables") or []
    group_by = spec_a.get("group_by")
    res = {"name": spec_a["name"], "kind": "descriptive",
           "primary": bool(spec_a.get("primary")),
           "variables": {}, "group_by": group_by,
           "conventions": "sample SD (n-1); quartiles by linear interpolation; missing excluded from denominators and counted separately; percentages carry count and base"}
    any_ok = False
    for var in variables:
        entry = {"overall": None, "by_group": None}
        vals_all = []
        nmiss = nnon = 0
        groups = defaultdict(list)
        for r in rows:
            v = r.get(var)
            if is_missing(v, tokens):
                nmiss += 1; continue
            fv = to_float(v)
            if fv is None:
                nnon += 1; continue
            vals_all.append(fv)
            if group_by and not is_missing(r.get(group_by), tokens):
                groups[str(r.get(group_by)).strip()].append(fv)
        entry["n_missing"] = nmiss
        entry["n_nonnumeric"] = nnon
        entry["missing_percent"] = 100*nmiss/len(rows) if rows else None
        if vals_all:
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
        else:
            entry["note"] = "no numeric values; descriptive statistics not computable"
        res["variables"][var] = entry
    res["status"] = "complete" if any_ok else "not_run"
    if not any_ok:
        res["reason"] = "none of the declared variables has numeric values"
    res["n_reconciliation"] = _recon(len(rows), len(rows), 0)
    res["chart"] = "histogram per variable (overall) and box+strip by group when grouped"
    log.append(f"{spec_a['name']}: descriptive statistics for {len(variables)} variable(s)"
               + (f" by {group_by}" if group_by else ""))
    return res

def run_two_group(rows, spec_a, tokens, alpha, log):
    outcome, group = spec_a["outcome"], spec_a["group"]
    groups, missing, nonnumeric, group_missing = _group_values(rows, outcome, group, tokens)
    labels = sorted(groups)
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
    labels = sorted(groups)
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
    res["assumption_checks"] = {"normality": gates,
        "variance_brown_forsythe": {"statistic": bf["statistic"], "df": bf["df"], "p": bf["p"]}}
    N = sum(len(g) for g in glist)
    res["minimum_detectable_effect"] = mde_k_group(len(labels), N, alpha)
    if all_ok and bf["p"] >= alpha:
        chosen = anova_oneway(glist)
        rule = "all groups pass normality gate and Brown-Forsythe does not reject equal variances -> one-way ANOVA"
        eff = {"eta_squared": chosen["eta_squared"]}
        pair_test = "welch"
    elif all_ok:
        chosen = welch_anova(glist)
        rule = "all groups pass normality gate but Brown-Forsythe rejects equal variances -> Welch ANOVA (heteroscedastic) by rule"
        base = anova_oneway(glist)
        eff = {"eta_squared_from_classic_decomposition": base["eta_squared"]}
        pair_test = "welch"
    else:
        chosen = kruskal_wallis(glist)
        rule = "normality gate failed for at least one group -> Kruskal-Wallis by rule"
        eff = {"epsilon_squared": chosen["epsilon_squared"]}
        pair_test = "mw"
    res["test_selection_rule"] = rule
    res["test"] = {k: chosen[k] for k in chosen if k not in ("ss_between", "ss_within")}
    res["headline_effect"] = {"measure": "omnibus effect size", **eff}
    res["p_raw"] = chosen["p"]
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
    res["headline_effect"] = {"measure": "Cramér's V", "estimate": chi["cramers_v"]}
    if "odds_ratio" in chi:
        res["headline_effect"]["odds_ratio"] = chi["odds_ratio"]
        res["headline_effect"]["odds_ratio_ci95"] = chi["odds_ratio_ci95"]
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
    res["headline_effect"] = {"measure": "R-squared (variance explained)", "estimate": fit["r_squared"],
                              "adj_r_squared": fit["adj_r_squared"]}
    res["p_raw"] = fit["f_p"]
    res["test"] = {"test": "OLS overall F test", "statistic": fit["f_statistic"],
                   "df": fit["f_df"], "p": fit["f_p"]}
    res["test_selection_rule"] = ("OLS by design (continuous outcome, declared predictors); "
        "residual normality and heteroscedasticity screens reported with the model; "
        "coefficient inference uses classical SEs — if the heteroscedasticity screen fires, "
        "treat borderline coefficient p-values as optimistic")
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
    labels = sorted(groups)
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

def interpret(res, alpha, causal_allowed, meaningful=None):
    if res.get("status") != "complete":
        return f"Not run: {res.get('reason','')}"
    if res.get("kind") == "descriptive":
        bits = []
        for var, e in res["variables"].items():
            o = e.get("overall")
            if o:
                bits.append(f"{var}: n={o['n']}, mean {o['mean']:.4g} (SD {o['sd']:.4g}), "
                            f"median {o['median']:.4g} [Q1 {o['q1']:.4g}, Q3 {o['q3']:.4g}], "
                            f"range {o['min']:.4g}–{o['max']:.4g}, missing {e['n_missing']} "
                            f"({e['missing_percent']:.2f}%), IQR outliers {o['n_iqr_outliers']}.")
            else:
                bits.append(f"{var}: no numeric values ({e.get('note','')}).")
        return " ".join(bits)
    if res.get("kind") == "regression":
        m = res["model"]
        lines = [f"OLS model for {res['y']} on {', '.join(res['x'])} (n={m['n']}): "
                 f"R² = {m['r_squared']:.4f} (adjusted {m['adj_r_squared']:.4f}), "
                 f"overall F({m['f_df'][0]}, {m['f_df'][1]}) = {m['f_statistic']:.4g}, exact p = {m['f_p']:.4g}."]
        for c in res["coefficients"]:
            if c["term"] == "(intercept)":
                continue
            sig = c["p"] is not None and c["p"] < alpha
            lines.append(f"{c['term']}: β = {c['estimate']:.4g} (95% CI {c['ci95'][0]:.4g} to {c['ci95'][1]:.4g}), "
                         f"standardized β = {c['standardized_beta']:.3f}, exact p = {c['p']:.4g}"
                         + (" — detectable at the declared alpha." if sig else " — not detectable at the declared alpha; read the CI width."))
        ac = res["assumption_checks"]
        if ac["residual_normality"]["gate"] == "fail":
            lines.append("Residual normality gate failed: coefficient p-values/CIs are approximate; "
                         "large-sample behaviour or a transformation/robust approach should be considered before strong claims.")
        if ac["heteroscedasticity_screen"]["p"] is not None and ac["heteroscedasticity_screen"]["p"] < alpha:
            lines.append("Heteroscedasticity screen fired (|residual| correlates with fitted values): "
                         "classical SEs may be optimistic; borderline coefficient claims need robust-SE confirmation.")
        if ac.get("max_vif") and ac["max_vif"] > 10:
            lines.append(f"Max VIF = {ac['max_vif']:.2f} > 10: collinearity inflates coefficient SEs; "
                         "individual coefficients should be read cautiously (joint prediction is less affected).")
        if not causal_allowed:
            lines.append("Design note: coefficients are associations adjusted for the other included variables, "
                         "not causal effects, unless the design as conducted supports causal reading.")
        return " ".join(lines)
    eff = res.get("headline_effect", {})
    p = res.get("p_adj_holm", res.get("p_raw"))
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
    lines.append(f"Test: {res.get('headline_test', test.get('test',''))}, "
                 f"statistic = {test.get('statistic', float('nan')):.4g}, "
                 f"exact p = {res.get('p_raw', float('nan')):.4g}"
                 + (f", Holm-adjusted p = {res['p_adj_holm']:.4g} across the declared family" if "p_adj_holm" in res else "") + ".")
    if sig:
        lines.append("The interval excludes the null value at the declared alpha; the effect is statistically detectable. "
                     "Statistical detectability is not practical importance — compare the CI with the smallest effect that would matter in this domain.")
    else:
        lines.append("The interval includes the null value: the data do not detect an effect at the declared alpha. "
                     "This is absence of evidence, not evidence of absence — read the CI width: effects inside the interval remain compatible with the data.")
        mde = res.get("minimum_detectable_effect") or {}
        if mde.get("raw_units") is not None:
            lines.append(f"Precision: at 80% power this design detects effects of about {mde['raw_units']:.4g} "
                         f"(raw units; Cohen's d ≈ {mde.get('cohens_d', mde.get('cohens_dz', float('nan'))):.3f}) or larger; "
                         "smaller true effects would likely go undetected, which bounds what this null result can claim.")
        elif mde.get("r") is not None:
            lines.append(f"Precision: at 80% power this sample detects correlations of about |r| ≥ {mde['r']:.3f}; "
                         "weaker associations would likely go undetected.")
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
    if not causal_allowed:
        lines.append("Design note: causal language is not licensed by this design; report as association/difference observed, not as proof that the grouping caused the outcome.")
    return " ".join(lines)

# --------------------------------------------------------------------------
# Auto-plan (fallback when no spec is supplied)
# --------------------------------------------------------------------------

_GROUP_HINTS = ("class", "group", "arm", "treatment", "species", "cultivar",
                "label", "category", "type", "variety", "condition")

def build_auto_plan(rows, columns, tokens):
    n = len(rows)
    numeric, categorical = [], []
    id_col = None
    for col in columns:
        vals = [r.get(col) for r in rows if not is_missing(r.get(col), tokens)]
        if not vals:
            continue
        nnum = sum(1 for v in vals if to_float(v) is not None)
        distinct = len({str(v) for v in vals})
        if distinct == len(vals) and n > 20 and (nnum == len(vals) or "id" in col.lower()):
            id_col = col
            continue
        if nnum >= 0.9*len(vals) and distinct > 10:
            numeric.append(col)
        elif distinct <= 12:
            categorical.append(col)
        elif nnum >= 0.9*len(vals):
            numeric.append(col)
    group_col = None
    for hint in _GROUP_HINTS:
        for col in categorical:
            if hint in col.lower():
                group_col = col; break
        if group_col: break
    if group_col is None and categorical:
        group_col = categorical[0]
    analyses = [{"name": "descriptives_all_numeric", "kind": "descriptive",
                 "variables": numeric, "group_by": group_col}]
    if group_col:
        levels = sorted({str(r.get(group_col)).strip() for r in rows
                         if not is_missing(r.get(group_col), tokens)})
        kind = "two_group" if len(levels) == 2 else "k_group"
        for col in numeric:
            analyses.append({"name": f"{col}_by_{group_col}", "kind": kind,
                             "outcome": col, "group": group_col})
        for col in categorical:
            if col != group_col:
                analyses.append({"name": f"{col}_by_{group_col}", "kind": "categorical",
                                 "row": group_col, "col": col})
    pairs = [(numeric[i], numeric[j]) for i in range(len(numeric))
             for j in range(i+1, len(numeric))]
    for a, b in pairs[:45]:
        analyses.append({"name": f"corr_{a}_vs_{b}", "kind": "correlation", "x": a, "y": b})
    plan = {"research_question": "Auto-plan: describe all numeric variables, compare them across the grouping variable, and screen pairwise associations (no primary comparison declared).",
            "design": {"type": "observational", "causal_claims_allowed": False,
                       "note": "auto-plan fallback; causal claims not licensed"},
            "id_column": id_col, "dedupe_on_id": False, "alpha": 0.05,
            "meaningful_effect": None,
            "missing_tokens": sorted(tokens),
            "analyses": analyses,
            "auto_plan": True,
            "auto_plan_notes": f"group column = {group_col}; numeric = {numeric}; categorical = {categorical}; "
                               "all analyses exploratory (no primary declared before outcomes); "
                               "replace with a task-written plan when the case states specific questions"}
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
    for f in fields:
        fl = f.lower()
        val = None; found = True
        if "case" in fl and "id" in fl:
            val = payload["case_id"]
        elif fl in ("status", "run_status", "state"):
            val = payload["status"]
        elif any(k in fl for k in ("effect",)):
            val = payload["effect_sizes"]
        elif any(k in fl for k in ("interpret", "conclusion", "finding_text", "narrative")):
            val = payload["interpretations"]
        elif any(k in fl for k in ("figure", "chart", "plot", "visual")):
            val = payload["figures"]
        elif any(k in fl for k in ("table", "summary_table", "results_table")):
            val = payload["results_table"]
        elif any(k in fl for k in ("descriptive", "summary_stat", "distribution")):
            val = payload["descriptives"]
        elif any(k in fl for k in ("missing", "outlier", "duplicate", "quality", "clean", "data_account")):
            val = payload["data_quality"]
        elif any(k in fl for k in ("method", "test_selection", "assumption", "procedure")):
            val = payload["methods"]
        elif any(k in fl for k in ("source", "evidence", "provenance", "input")):
            val = payload["sources"]
        elif any(k in fl for k in ("uncertain", "limitation", "caveat", "risk", "note")):
            val = payload["uncertainties"]
        elif any(k in fl for k in ("reproduc", "code", "script", "log", "version")):
            val = payload["reproducibility"]
        elif any(k in fl for k in ("result", "analysis", "analyses", "output", "finding")):
            val = payload["analyses"]
        elif "change" in fl:
            val = payload["change_records"]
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
    if spec.get("auto_plan"):
        uncertainties.append("auto-plan fallback used: no primary comparison was declared before outcomes; all findings are exploratory")
    payload = {
        "case_id": case.get("case_id"),
        "status": "complete",
        "effect_sizes": effect_sizes,
        "interpretations": interpretations,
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
    status = "complete" if not unfilled and len(done) == len(results) else "partial"
    if unfilled:
        uncertainties.append(f"contract fields with no honest source in this analysis: {unfilled}")
    result = {"case_id": case.get("case_id"), "status": status,
              "skill": "defensible-statistical-analysis",
              "research_question": spec.get("research_question"),
              "sources": [source], "uncertainties": uncertainties,
              "change_records": payload["change_records"],
              "unfilled_contract_fields": unfilled,
              "analyses": results, "results_table": results_table,
              "effect_sizes": effect_sizes, "interpretations": interpretations,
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

def _make_figures(rows, spec, results, tokens, outdir):
    figures = {}
    by_name = {r["name"]: r for r in results}
    for spec_a in spec["analyses"]:
        res = by_name.get(spec_a["name"])
        if not res or res.get("status") != "complete":
            continue
        kind = spec_a["kind"]
        svg = None; fname = f"fig_{spec_a['name']}.svg"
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
        if svg:
            with open(os.path.join(outdir, fname), 'w', encoding='utf-8') as f:
                f.write(svg)
            figures[spec_a["name"]] = fname
    return figures

def main():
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
    tokens_default = ["", "NA", "N/A", "-999", "未检测"]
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
        spec = build_auto_plan(rows, source["columns"], set(tokens_default))
        spec_hash = hashlib.sha256(json.dumps(spec, sort_keys=True).encode()).hexdigest()
        _write_json(os.path.join(args.out, "auto_plan_spec.json"), spec)
    else:
        raise SystemExit("either --spec or --auto-plan is required")
    alpha = float(spec.get("alpha", 0.05))
    tokens = set(str(t) for t in spec.get("missing_tokens", tokens_default))
    causal_allowed = bool(spec.get("design", {}).get("causal_claims_allowed", False))
    meaningful = spec.get("meaningful_effect")
    log = []
    if spec.get("auto_plan"):
        log.append("auto-plan fallback used (no task-written spec supplied)")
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
    for spec_a in spec["analyses"]:
        runner = RUNNERS[spec_a["kind"]]
        try:
            res = runner(rows, spec_a, tokens, alpha, log)
        except Exception as e:  # never zero-artifact: record and continue
            res = {"name": spec_a["name"], "kind": spec_a["kind"],
                   "primary": bool(spec_a.get("primary")), "status": "not_run",
                   "reason": f"runner error: {type(e).__name__}: {e}"}
            log.append(f"{spec_a['name']}: runner error {e}")
        results.append(res)
    figures = _make_figures(rows, spec, results, tokens, args.out)
    done = [r for r in results if r.get("status") == "complete" and r.get("p_raw") is not None]
    if len(done) > 1:
        ps = [r["p_raw"] for r in done]
        for r, h, b in zip(done, holm(ps), bh(ps)):
            r["p_adj_holm"] = h; r["p_adj_bh"] = b
    for r in results:
        r["interpretation"] = interpret(r, alpha, causal_allowed,
                                        (next((a.get("meaningful_effect") for a in spec["analyses"]
                                               if a["name"] == r["name"]), None) or meaningful))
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
        "multiplicity": "Holm (family-wise) and Benjamini-Hochberg (FDR) adjusted p reported across all completed declared analyses with p-values; primary/exploratory labels come from the spec, written before outcomes were examined",
        "analyses": results,
        "figures": figures,
    }
    _write_json(os.path.join(args.out, "results.json"), out)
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
    md.append("| Analysis | Test (by rule) | Effect [95% CI] | p (exact) | p (Holm) | n |\n|---|---|---|---|---|---|")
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
                  f"{fmt(r.get('p_raw'))} | {fmt(r.get('p_adj_holm'))} | {n_s} |")
    md.append("\n## Per-analysis detail\n")
    for r in results:
        md.append(f"### {r['name']}\n")
        if r.get("status") != "complete":
            md.append(f"Not run: {r.get('reason','')}\n"); continue
        if r.get("test_selection_rule"):
            md.append(f"- Selection rule: {r['test_selection_rule']}")
        md.append(f"- Chart: {r.get('chart','')}" + (f" → `{figures[r['name']]}`" if r["name"] in figures else ""))
        md.append(f"- Interpretation: {r['interpretation']}\n")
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
