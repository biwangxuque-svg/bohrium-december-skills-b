#!/usr/bin/env python3
"""Defensible statistical analysis: plan-driven, assumption-gated, effect-size-first.

Stdlib only. Reads a dataset (CSV/TSV or SQLite table) plus an analysis
spec JSON that declares the research question, design, variables and
comparisons BEFORE outcomes are examined. For every declared analysis it:

  1. accounts for missing values, duplicate records and IQR outliers
     (flagged and retained; a with/without sensitivity is reported),
  2. runs the assumption checks that gate the test choice (normality via
     D'Agostino-Pearson omnibus + skewness; variance via Brown-Forsythe),
  3. selects the test by a fixed rule stated in the log (never by which
     test gives significance),
  4. reports the effect size with a confidence interval as the headline,
     the exact p-value second, and Holm/BH adjusted p across the family,
  5. writes results.json, results.md, analysis_log.json and SVG figures,
     so every number in the report is recomputable from the log.

Usage:
  python3 stats_analysis.py --data data.csv --spec spec.json --out outdir
  python3 stats_analysis.py --db case.db --table measurements --spec spec.json --out outdir

Spec schema (see templates/analysis-plan.template.json):
{
  "research_question": "...",
  "design": {"type": "independent_groups|paired|observational", "causal_claims_allowed": false},
  "id_column": "subject_id",            // optional; enables duplicate detection
  "alpha": 0.05,
  "missing_tokens": ["", "NA", "N/A", "-999", "未检测"],
  "analyses": [
    {"name": "primary_outcome_by_group", "kind": "two_group",
     "outcome": "score", "group": "arm", "primary": true},
    {"name": "pre_post", "kind": "paired", "before": "pre", "after": "post"},
    {"name": "three_arms", "kind": "k_group", "outcome": "score", "group": "arm"},
    {"name": "response_by_arm", "kind": "categorical", "row": "arm", "col": "response"},
    {"name": "dose_response", "kind": "correlation", "x": "dose", "y": "score"}
  ]
}
"""
import argparse, csv, hashlib, json, math, os, sqlite3, sys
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
            "iqr_outliers": outliers, "skewness": skew, "excess_kurtosis": kurt}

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

def brown_forsythe(groups):
    """Median-centred Levene (Brown-Forsythe) variance-homogeneity test."""
    zs = []
    for g in groups:
        med = quantile(sorted(g), .5)
        zs.append([abs(v-med) for v in g])
    return anova_oneway(zs, label="Brown-Forsythe (median Levene)")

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

def mann_whitney(a, b):
    na, nb = len(a), len(b)
    vals = list(a)+list(b)
    ranks = _ranks(vals)
    Ra = sum(ranks[:na])
    Ua = Ra - na*(na+1)/2
    Ub = na*nb - Ua
    U = min(Ua, Ub)
    mu = na*nb/2
    tie = _tie_correction(vals)
    var = na*nb/12 * ((na+nb+1) - tie/((na+nb)*(na+nb-1)))
    sd = math.sqrt(var) if var > 0 else 0.0
    z = (U - mu + 0.5)/sd if sd > 0 else 0.0  # continuity correction toward mu
    p = min(1.0, 2*norm_cdf(-abs(z))) if sd > 0 else 1.0
    # rank-biserial correlation oriented as P(a>b)-P(a<b)
    r_rb = 1 - 2*Ub/(na*nb)
    return {"test": "Mann-Whitney U (normal approx., tie-corrected)",
            "statistic": U, "U_a": Ua, "z": z, "p": p, "rank_biserial": r_rb}

def wilcoxon_signed_rank(before, after):
    diffs = [a-b for a, b in zip(after, before) if a-b != 0]
    n = len(diffs)
    if n == 0:
        return {"test": "Wilcoxon signed-rank", "statistic": 0, "p": 1.0, "note": "all differences zero"}
    ranks = _ranks([abs(d) for d in diffs])
    Wp = sum(r for r, d in zip(ranks, diffs) if d > 0)
    Wm = sum(r for r, d in zip(ranks, diffs) if d < 0)
    W = min(Wp, Wm)
    mu = n*(n+1)/4
    tie = _tie_correction([abs(d) for d in diffs])
    var = n*(n+1)*(2*n+1)/24 - tie/48
    sd = math.sqrt(var) if var > 0 else 0.0
    z = (W - mu + 0.5)/sd if sd > 0 else 0.0
    p = min(1.0, 2*norm_cdf(-abs(z))) if sd > 0 else 1.0
    r_rb = (Wp-Wm)/(Wp+Wm) if (Wp+Wm) else 0.0
    return {"test": "Wilcoxon signed-rank (normal approx., tie-corrected)",
            "statistic": W, "W_plus": Wp, "W_minus": Wm, "z": z, "p": p,
            "matched_rank_biserial": r_rb}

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
    out = {"test": "Pearson chi-square", "statistic": chi2, "df": df,
           "p": chi2_sf(chi2, df), "expected": expected, "min_expected": min_exp,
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
# Effect sizes and intervals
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

# --------------------------------------------------------------------------
# Analysis drivers
# --------------------------------------------------------------------------

def normality_gate(x, alpha):
    """Returns (ok, evidence). Rule: fail if omnibus p<alpha (n>=8) or |skew|>1."""
    dp = dagostino_pearson(x)
    d = describe(x)
    fail = False; reasons = []
    if dp["p"] is not None and dp["p"] < alpha:
        fail = True; reasons.append(f"D'Agostino-Pearson p={dp['p']:.4g} < {alpha}")
    if abs(d["skewness"]) > 1:
        fail = True; reasons.append(f"|skewness|={abs(d['skewness']):.2f} > 1")
    if len(x) < 8:
        reasons.append(f"n={len(x)} < 8: normality not assessable, nonparametric default")
        fail = True
    return (not fail), {"dagostino_pearson": dp, "skewness": d["skewness"],
                        "excess_kurtosis": d["excess_kurtosis"],
                        "gate": "pass" if not fail else "fail", "reasons": reasons}

def run_two_group(rows, spec_a, tokens, alpha, log):
    outcome, group = spec_a["outcome"], spec_a["group"]
    groups = defaultdict(list); missing = Counter(); nonnumeric = Counter()
    for r in rows:
        g = r.get(group)
        if is_missing(g, tokens):
            missing["group"] += 1; continue
        v = r.get(outcome)
        if is_missing(v, tokens):
            missing[str(g).strip()] += 1; continue
        fv = to_float(v)
        if fv is None:
            nonnumeric[str(g).strip()] += 1; continue
        groups[str(g).strip()].append(fv)
    labels = sorted(groups)
    res = {"name": spec_a["name"], "kind": "two_group", "outcome": outcome,
           "group": group, "primary": bool(spec_a.get("primary")),
           "missing_by_group": dict(missing), "nonnumeric_by_group": dict(nonnumeric),
           "groups": {}}
    if len(labels) != 2:
        res["status"] = "not_run"
        res["reason"] = f"two_group requires exactly 2 groups, found {len(labels)}: {labels}"
        return res
    a, b = groups[labels[0]], groups[labels[1]]
    for lab, vals in ((labels[0], a), (labels[1], b)):
        d = describe(vals)
        res["groups"][lab] = {k: d[k] for k in
                              ("n", "mean", "sd", "median", "q1", "q3", "min", "max",
                               "iqr", "skewness", "excess_kurtosis")}
        res["groups"][lab]["n_iqr_outliers"] = len(d["iqr_outliers"])
        res["groups"][lab]["iqr_outlier_values"] = d["iqr_outliers"]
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
    if ok_a and ok_b:
        chosen = welch_t(a, b)
        rule = "both groups pass normality gate -> Welch t (Welch is the default; it does not assume equal variances, so the Brown-Forsythe result is reported but does not switch the test)"
        eff = cohens_d(a, b)
        res["headline_effect"] = {"measure": f"mean difference ({labels[0]} - {labels[1]})",
                                  "estimate": chosen["mean_diff"],
                                  "ci95": mean_diff_ci(chosen, alpha),
                                  "cohens_d": eff["cohens_d"], "hedges_g": eff["hedges_g"],
                                  "d_ci95": eff["d_ci95"]}
    else:
        chosen = mann_whitney(a, b)
        rule = "normality gate failed for at least one group -> Mann-Whitney U by pre-declared rule (not by significance)"
        hl = median_diff_ci(a, b)
        res["headline_effect"] = {"measure": f"Hodges-Lehmann median difference ({labels[0]} - {labels[1]})",
                                  "estimate": hl["hodges_lehmann_median_diff"],
                                  "ci95": hl["ci95"],
                                  "rank_biserial_r": chosen["rank_biserial"]}
    res["test_selection_rule"] = rule
    res["test"] = {k: chosen[k] for k in chosen if k not in ("se",)}
    res["p_raw"] = chosen["p"]
    # sensitivity: re-run chosen test without IQR outliers
    def drop_out(vals):
        d = describe(vals); lo = d["q1"]-1.5*d["iqr"]; hi = d["q3"]+1.5*d["iqr"]
        return [v for v in vals if lo <= v <= hi]
    a2, b2 = drop_out(a), drop_out(b)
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
    if len(before) < 3:
        res["status"] = "not_run"; res["reason"] = "fewer than 3 complete pairs"
        return res
    diffs = [a-b for a, b in zip(after, before)]
    res["descriptives"] = {"before": {k: describe(before)[k] for k in ("n","mean","sd","median","q1","q3")},
                           "after": {k: describe(after)[k] for k in ("n","mean","sd","median","q1","q3")},
                           "differences": {k: describe(diffs)[k] for k in ("n","mean","sd","median","q1","q3","skewness")}}
    ok, ev = normality_gate(diffs, alpha)
    res["assumption_checks"] = {"normality_of_differences": ev}
    if ok:
        chosen = paired_t(before, after)
        rule = "differences pass normality gate -> paired t"
        dz = chosen["mean_diff"]/chosen["sd_diff"] if chosen["sd_diff"] else 0.0
        res["headline_effect"] = {"measure": "mean change (after - before)",
                                  "estimate": chosen["mean_diff"],
                                  "ci95": mean_diff_ci(chosen, alpha), "cohens_dz": dz}
    else:
        chosen = wilcoxon_signed_rank(before, after)
        rule = "differences fail normality gate -> Wilcoxon signed-rank by rule"
        hl = median_diff_ci(after, before)
        res["headline_effect"] = {"measure": "median change (Hodges-Lehmann, unpaired approx. on paired diffs via median)",
                                  "estimate": quantile(sorted(diffs), .5),
                                  "matched_rank_biserial": chosen.get("matched_rank_biserial")}
    res["test_selection_rule"] = rule
    res["test"] = {k: chosen[k] for k in chosen if k not in ("se", "sd_diff")}
    res["p_raw"] = chosen["p"]
    res["status"] = "complete"
    res["chart"] = "paired slope plot (one line per pair) + difference histogram"
    log.append(f"{spec_a['name']}: {rule}")
    return res

def run_k_group(rows, spec_a, tokens, alpha, log):
    outcome, group = spec_a["outcome"], spec_a["group"]
    groups = defaultdict(list); nmiss = 0
    for r in rows:
        g, v = r.get(group), r.get(outcome)
        if is_missing(g, tokens) or is_missing(v, tokens) or to_float(v) is None:
            nmiss += 1; continue
        groups[str(g).strip()].append(to_float(v))
    labels = sorted(groups)
    res = {"name": spec_a["name"], "kind": "k_group", "outcome": outcome, "group": group,
           "primary": bool(spec_a.get("primary")), "n_excluded_missing": nmiss, "groups": {}}
    if len(labels) < 3:
        res["status"] = "not_run"; res["reason"] = f"k_group requires >=3 groups, found {len(labels)}"
        return res
    glist = [groups[l] for l in labels]
    gates = {}
    all_ok = True
    for lab, vals in zip(labels, glist):
        d = describe(vals)
        res["groups"][lab] = {k: d[k] for k in ("n","mean","sd","median","q1","q3","min","max")}
        res["groups"][lab]["n_iqr_outliers"] = len(d["iqr_outliers"])
        ok, ev = normality_gate(vals, alpha); gates[lab] = ev; all_ok = all_ok and ok
    bf = brown_forsythe(glist)
    res["assumption_checks"] = {"normality": gates,
        "variance_brown_forsythe": {"statistic": bf["statistic"], "df": bf["df"], "p": bf["p"]}}
    if all_ok:
        chosen = anova_oneway(glist)
        rule = "all groups pass normality gate -> one-way ANOVA"
        eff = {"eta_squared": chosen["eta_squared"]}
    else:
        chosen = kruskal_wallis(glist)
        rule = "normality gate failed for at least one group -> Kruskal-Wallis by rule"
        eff = {"epsilon_squared": chosen["epsilon_squared"]}
    res["test_selection_rule"] = rule
    res["test"] = {k: chosen[k] for k in chosen if k not in ("ss_between", "ss_within")}
    res["headline_effect"] = {"measure": "omnibus effect size", **eff}
    res["p_raw"] = chosen["p"]
    # pairwise follow-ups with Holm within this analysis
    pairs = []
    for i in range(len(labels)):
        for j in range(i+1, len(labels)):
            if all_ok:
                t = welch_t(glist[i], glist[j]); pairs.append(
                    {"pair": [labels[i], labels[j]], "test": "Welch t", "p_raw": t["p"],
                     "mean_diff": t["mean_diff"], "ci95": mean_diff_ci(t, alpha)})
            else:
                t = mann_whitney(glist[i], glist[j]); pairs.append(
                    {"pair": [labels[i], labels[j]], "test": "Mann-Whitney U", "p_raw": t["p"],
                     "rank_biserial_r": t["rank_biserial"]})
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
    if len(rlabels) < 2 or len(clabels) < 2:
        res["status"] = "not_run"; res["reason"] = "need at least 2x2 table"
        return res
    chi = chi_square(table)
    res["assumption_checks"] = {"min_expected_count": chi["min_expected"],
        "rule": "chi-square approximation requires expected counts >= 5 in (nearly) all cells; for 2x2 with small expected counts Fisher exact is the headline p"}
    headline_p = chi["p"]; chosen = "Pearson chi-square"
    if len(rlabels) == 2 and len(clabels) == 2 and chi["min_expected"] < 5:
        headline_p = chi["fisher_exact_p"]; chosen = "Fisher exact (min expected < 5)"
    res["test"] = {k: chi[k] for k in chi if k != "expected"}
    res["expected_counts"] = chi["expected"]
    res["headline_test"] = chosen
    res["headline_effect"] = {"measure": "Cramér's V", "estimate": chi["cramers_v"]}
    if "odds_ratio" in chi:
        res["headline_effect"]["odds_ratio"] = chi["odds_ratio"]
        res["headline_effect"]["odds_ratio_ci95"] = chi["odds_ratio_ci95"]
    res["p_raw"] = headline_p
    # row percentages for interpretation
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
    if len(x) < 4:
        res["status"] = "not_run"; res["reason"] = "fewer than 4 complete pairs"
        return res
    okx, evx = normality_gate(x, alpha); oky, evy = normality_gate(y, alpha)
    res["assumption_checks"] = {"normality_x": evx, "normality_y": evy,
        "note": "Pearson requires approximate bivariate normality/linearity; the gate uses marginal normality as a screen and the scatterplot must be inspected"}
    if okx and oky:
        chosen = pearson(x, y); rule = "both marginals pass normality gate -> Pearson (inspect scatterplot for linearity)"
        res["headline_effect"] = {"measure": "Pearson r", "estimate": chosen["r"],
                                  "ci95": chosen["ci95_fisher_z"]}
    else:
        chosen = spearman(x, y); rule = "normality gate failed -> Spearman by rule"
        res["headline_effect"] = {"measure": "Spearman rho", "estimate": chosen["rho"],
                                  "ci95": chosen["ci95_fisher_z"]}
    res["test_selection_rule"] = rule
    res["test"] = {k: chosen[k] for k in chosen if k != "ci95_fisher_z"}
    res["p_raw"] = chosen["p"]
    res["status"] = "complete"
    res["chart"] = "scatterplot with marginal distributions; never a bar chart of means for a correlation"
    log.append(f"{spec_a['name']}: {rule}")
    return res

RUNNERS = {"two_group": run_two_group, "paired": run_paired, "k_group": run_k_group,
           "categorical": run_categorical, "correlation": run_correlation}

# --------------------------------------------------------------------------
# Figures (SVG, stdlib)
# --------------------------------------------------------------------------

def svg_box_strip(groups, title, ylabel):
    labels = sorted(groups)
    allv = [v for g in groups.values() for v in g]
    lo, hi = min(allv), max(allv); pad = (hi-lo)*0.08 or 1
    lo -= pad; hi += pad
    W, H = 640, 420; ml, mr, mt, mb = 70, 20, 40, 60
    pw, ph = W-ml-mr, H-mt-mb
    def Y(v): return mt + ph*(hi-v)/(hi-lo)
    parts = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" font-family="sans-serif">',
             f'<rect width="{W}" height="{H}" fill="white"/>',
             f'<text x="{W/2}" y="22" text-anchor="middle" font-size="15">{title}</text>',
             f'<text x="18" y="{H/2}" transform="rotate(-90 18 {H/2})" text-anchor="middle" font-size="12">{ylabel}</text>']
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

# --------------------------------------------------------------------------
# Interpretation
# --------------------------------------------------------------------------

def interpret(res, alpha, causal_allowed):
    if res.get("status") != "complete":
        return f"Not run: {res.get('reason','')}"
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
    if not causal_allowed:
        lines.append("Design note: causal language is not licensed by this design; report as association/difference observed, not as proof that the grouping caused the outcome.")
    return " ".join(lines)

# --------------------------------------------------------------------------
# Main
# --------------------------------------------------------------------------

def fmt(v):
    if v is None: return "—"
    if isinstance(v, float):
        if abs(v) < 0.0001 and v != 0: return f"{v:.3g}"
        return f"{v:.4g}"
    return str(v)

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data"); ap.add_argument("--db"); ap.add_argument("--table")
    ap.add_argument("--spec", required=True); ap.add_argument("--out", required=True)
    args = ap.parse_args()
    os.makedirs(args.out, exist_ok=True)
    with open(args.spec, encoding='utf-8') as f:
        spec = json.load(f)
    alpha = float(spec.get("alpha", 0.05))
    tokens = set(str(t) for t in spec.get("missing_tokens", ["", "NA", "N/A", "-999"]))
    causal_allowed = bool(spec.get("design", {}).get("causal_claims_allowed", False))
    log = []
    if args.db:
        rows, cols = load_sqlite(args.db, args.table)
        source = {"type": "sqlite", "db": args.db, "table": args.table,
                  "sha256": file_hash(args.db), "columns": cols}
    else:
        rows = load_csv(args.data)
        source = {"type": "csv", "file": args.data, "sha256": file_hash(args.data),
                  "columns": list(rows[0].keys()) if rows else []}
    # field inventory: database-field accounting (types as stored)
    field_inventory = {}
    for col in source["columns"]:
        vals = [r.get(col) for r in rows]
        nmiss = sum(1 for v in vals if is_missing(v, tokens))
        numeric = sum(1 for v in vals if not is_missing(v, tokens) and to_float(v) is not None)
        field_inventory[col] = {"n_rows": len(rows), "n_missing": nmiss,
                                "n_numeric_parseable": numeric,
                                "n_distinct": len({str(v) for v in vals if not is_missing(v, tokens)})}
    # duplicate accounting on declared id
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
    figures = {}
    for spec_a in spec["analyses"]:
        runner = RUNNERS[spec_a["kind"]]
        res = runner(rows, spec_a, tokens, alpha, log)
        results.append(res)
        if res.get("status") == "complete" and spec_a["kind"] in ("two_group", "k_group"):
            groups = defaultdict(list)
            for r in rows:
                g, v = r.get(spec_a["group"]), r.get(spec_a["outcome"])
                if is_missing(g, tokens) or is_missing(v, tokens) or to_float(v) is None: continue
                groups[str(g).strip()].append(to_float(v))
            svg = svg_box_strip(dict(groups), f"{spec_a['outcome']} by {spec_a['group']}", spec_a["outcome"])
            fname = f"fig_{spec_a['name']}.svg"
            with open(os.path.join(args.out, fname), 'w', encoding='utf-8') as f:
                f.write(svg)
            figures[spec_a["name"]] = fname
    # multiplicity across the declared family (all completed analyses)
    done = [r for r in results if r.get("status") == "complete"]
    if len(done) > 1:
        ps = [r["p_raw"] for r in done]
        for r, h, b in zip(done, holm(ps), bh(ps)):
            r["p_adj_holm"] = h; r["p_adj_bh"] = b
    for r in results:
        r["interpretation"] = interpret(r, alpha, causal_allowed)
    out = {
        "research_question": spec.get("research_question"),
        "design": spec.get("design"),
        "alpha": alpha,
        "data_source": source,
        "field_inventory": field_inventory,
        "duplicates": dup_info,
        "missing_data_policy": "complete-case per analysis; every analysis reports its own n and excluded-missing count; no imputation unless the spec declares a method",
        "multiplicity": "Holm (family-wise) and Benjamini-Hochberg (FDR) adjusted p reported across all completed declared analyses; primary/exploratory labels come from the spec, written before outcomes were examined",
        "analyses": results,
        "figures": figures,
    }
    with open(os.path.join(args.out, "results.json"), 'w', encoding='utf-8') as f:
        json.dump(out, f, ensure_ascii=False, indent=2)
    analysis_log = {
        "spec_sha256": file_hash(args.spec),
        "data_sha256": source["sha256"],
        "python": sys.version.split()[0],
        "dependencies": "stdlib only",
        "seed": None,
        "seed_note": "no randomness in the analysis path; figure jitter is deterministic",
        "decisions": log,
        "test_selection_rules": {
            "two_group": "Welch t if both groups pass normality gate (D'Agostino-Pearson p>=alpha and |skew|<=1 and n>=8), else Mann-Whitney U",
            "paired": "paired t if differences pass normality gate, else Wilcoxon signed-rank",
            "k_group": "ANOVA if all groups pass gate, else Kruskal-Wallis; pairwise follow-ups Holm-adjusted within analysis",
            "categorical": "Pearson chi-square; Fisher exact headline for 2x2 when min expected < 5",
            "correlation": "Pearson if both marginals pass gate, else Spearman; scatterplot inspection required either way"},
        "recompute": "every number in results.md is copied from results.json produced by this run; re-running with the same data+spec reproduces results.json byte-for-byte except this log's python version string",
    }
    with open(os.path.join(args.out, "analysis_log.json"), 'w', encoding='utf-8') as f:
        json.dump(analysis_log, f, ensure_ascii=False, indent=2)
    # results.md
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
        n_s = r.get("n_pairs") or r.get("test", {}).get("n") or \
            (sum(g["n"] for g in r.get("groups", {}).values()) if r.get("groups") else "—")
        md.append(f"| {r['name']}{' (primary)' if r.get('primary') else ''} | "
                  f"{r.get('headline_test', r.get('test',{}).get('test',''))} | {eff_s} | "
                  f"{fmt(r.get('p_raw'))} | {fmt(r.get('p_adj_holm'))} | {n_s} |")
    md.append("\n## Per-analysis detail\n")
    for r in results:
        md.append(f"### {r['name']}\n")
        if r.get("status") != "complete":
            md.append(f"Not run: {r.get('reason','')}\n"); continue
        md.append(f"- Selection rule: {r.get('test_selection_rule','see assumption checks')}")
        md.append(f"- Chart: {r.get('chart','')}" + (f" → `{figures[r['name']]}`" if r["name"] in figures else ""))
        md.append(f"- Interpretation: {r['interpretation']}\n")
    md.append("## Reproducibility\n\nSee `analysis_log.json` (spec/data hashes, decision rules). "
              "Missing-data policy: complete-case per analysis with n reported; no silent imputation. "
              "Outliers: IQR-flagged and retained; sensitivity rows in `results.json` show whether conclusions depend on them.\n")
    with open(os.path.join(args.out, "results.md"), 'w', encoding='utf-8') as f:
        f.write("\n".join(md))
    print(json.dumps({"analyses": [(r["name"], r.get("status"), r.get("p_raw")) for r in results],
                      "out": args.out}, ensure_ascii=False))

if __name__ == "__main__":
    main()
