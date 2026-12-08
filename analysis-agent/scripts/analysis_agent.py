#!/usr/bin/env python3
"""Checkpointed multi-step data-analysis agent driver (stdlib only).

v3: execution-first. The first command (`bootstrap`, also `init`/`run`/
`build`) does not stop at a provisional shell: it inventories the actual
materials, aligns fields and units, joins compatible tables, executes
cleaning/descriptive/inferential/modeling steps, precomputes decision
alternatives, writes charts/report/conclusions, fills the output
contract with derived content, and self-verifies. Agent decisions are
therefore reviews/overrides of a real baseline, not prerequisites for
producing one.

Subcommands:
  bootstrap/init/run/build
          Execute the complete baseline analysis with declared default
          decisions and write all deliverables.
  options Print the precomputed decision points and their effects.
  decide  Record explicit choices (outlier/missing/group/test/model)
          and rebuild the analysis under those choices.
  fill    Re-run contract filling (merges /app/work/manual_mappings.json
          if present) without recomputing the analysis.
  verify  Independently re-check the delivered output directory:
          contract completeness, conservation/join accounting, headline
          statistics recomputed from delivered tables, evidence pointers,
          chart previews, task coverage, and report consistency.

Exit codes: 0 = deliverable written (complete or honest partial);
1 = verify FAIL; 2 = output directory not writable.
"""

import argparse
import csv
import hashlib
import io
import json
import math
import os
import re
import sqlite3
import struct
import sys
import time
import zipfile
import zlib
from collections import Counter, defaultdict
from datetime import datetime
from xml.etree import ElementTree as ET

MISSING_TOKENS = {"", "na", "n/a", "null", "none", "nan", "-999", "未检测",
                  "missing", "unknown", "未知", "缺失", ".", "--", "—"}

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
    "NO_TARGET": "no regression/classification target identifiable from task/columns",
    "SINGULAR_DESIGN": "regression design matrix singular; ridge fallback used or degraded",
    "OUTLIER_EXCLUDED": "IQR outlier excluded under the selected outlier policy",
    "OUTLIER_WINSORIZED": "IQR outlier winsorized to the fence under the selected policy",
    "VALUE_IMPUTED": "missing value imputed under the selected missing-data policy",
    "JOIN_UNMATCHED": "row has no matching key on the other side of a join",
    "JOIN_DUPLICATE_KEY": "join key is duplicated; match multiplicity is recorded",
    "UNIT_CONVERTED": "value converted to the canonical unit during field alignment",
    "RANGE_VIOLATION": "value outside the dictionary-declared valid range",
    "TASK_NOT_COMPUTABLE": "task ask cannot be computed from the supplied materials",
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


def read_text_fallback(path):
    """Read text with UTF-8/GB18030/Latin-1 fallback (Chinese exports vary)."""
    raw = open(path, "rb").read()
    for enc in ("utf-8-sig", "utf-8", "gb18030", "latin-1"):
        try:
            return raw.decode(enc), enc
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace"), "utf-8-replace"


def normalize_name(name):
    s = str(name or "").strip().lower()
    s = s.replace("（", "(").replace("）", ")")
    s = re.sub(r"[^0-9a-z\u4e00-\u9fff]+", "_", s)
    return re.sub(r"_+", "_", s).strip("_")


FIELD_SYNONYMS = {
    "id": {"id", "identifier", "code", "编号", "序号", "样本编号", "受试者编号", "患者编号", "id号"},
    "group": {"group", "treatment", "arm", "condition", "组别", "分组", "处理组", "实验组"},
    "class": {"class", "label", "species", "category", "类别", "标签", "物种", "品种", "分类"},
    "target": {"target", "outcome", "response", "result", "y", "目标", "结局", "响应", "结果", "因变量"},
    "strength": {"strength", "compressive_strength", "抗压强度", "强度"},
    "dose": {"dose", "dosage", "concentration", "剂量", "浓度"},
    "age": {"age", "年龄", "龄期"},
    "batch": {"batch", "lot", "批次", "批号"},
    "date": {"date", "time", "timestamp", "datetime", "日期", "时间", "采样时间", "测量时间"},
    "sex": {"sex", "gender", "性别"},
    "value": {"value", "measurement", "reading", "值", "测量值", "观测值"},
}


def canonical_field(name):
    n = normalize_name(name)
    # Strip common unit suffixes before synonym lookup; the unit itself is
    # handled separately by detect_unit().
    base = re.sub(r"_(mg|g|kg|mm|cm|m|ml|l|pct|percent|%)$", "", n)
    for canon, aliases in FIELD_SYNONYMS.items():
        if base == canon or base in {normalize_name(a) for a in aliases}:
            return canon
    return base


UNIT_FACTORS = {
    # dimension -> {unit: factor to canonical}
    "mass": {"mg": 0.001, "g": 1.0, "kg": 1000.0, "ug": 1e-6, "µg": 1e-6},
    "length": {"mm": 0.001, "cm": 0.01, "m": 1.0, "km": 1000.0},
    "volume": {"ml": 0.001, "l": 1.0},
    "fraction": {"fraction": 1.0, "pct": 0.01, "percent": 0.01, "%": 0.01},
    "temperature": {"c": 1.0, "celsius": 1.0, "k": 1.0, "kelvin": 1.0},
}
UNIT_DIMENSION = {}
for _dim, _units in UNIT_FACTORS.items():
    for _u in _units:
        UNIT_DIMENSION[_u] = _dim


def detect_unit(name, dictionary_text=""):
    n = normalize_name(name)
    for unit in sorted(UNIT_DIMENSION, key=len, reverse=True):
        if n.endswith("_" + unit) or f"({unit})" in str(name).lower():
            return unit, UNIT_DIMENSION[unit]
    low = str(dictionary_text or "").lower()
    for unit in sorted(UNIT_DIMENSION, key=len, reverse=True):
        if re.search(r"(?<![a-z])" + re.escape(unit) + r"(?![a-z])", low):
            return unit, UNIT_DIMENSION[unit]
    return None, None


def convert_unit(value, from_unit, to_unit):
    if value is None or not from_unit or not to_unit or from_unit == to_unit:
        return value
    dim = UNIT_DIMENSION.get(from_unit)
    if dim is None or UNIT_DIMENSION.get(to_unit) != dim:
        return value
    if dim == "temperature":
        if from_unit in ("k", "kelvin") and to_unit in ("c", "celsius"):
            return value - 273.15
        if from_unit in ("c", "celsius") and to_unit in ("k", "kelvin"):
            return value + 273.15
        return value
    return value * UNIT_FACTORS[dim][from_unit] / UNIT_FACTORS[dim][to_unit]


DATE_FORMATS = ("%Y-%m-%d", "%Y/%m/%d", "%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S",
                "%Y-%m-%dT%H:%M:%S.%f", "%d/%m/%Y", "%m/%d/%Y", "%Y年%m月%d日")


def parse_date(v):
    if is_missing(v):
        return None
    s = str(v).strip()
    for fmt in DATE_FORMATS:
        try:
            return datetime.strptime(s, fmt)
        except ValueError:
            continue
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00")).replace(tzinfo=None)
    except ValueError:
        return None


def safe_sql_identifier(name):
    return '"' + str(name).replace('"', '""') + '"'


def json_pointer_exists(obj, pointer):
    if not pointer or pointer == "#":
        return True
    cur = obj
    for part in pointer.lstrip("#/").split("/"):
        part = part.replace("~1", "/").replace("~0", "~")
        if isinstance(cur, dict) and part in cur:
            cur = cur[part]
        elif isinstance(cur, list) and part.isdigit() and int(part) < len(cur):
            cur = cur[int(part)]
        else:
            return False
    return True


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


def load_contract_specs(case_path):
    """Return field -> spec text/type when the contract carries descriptions."""
    _cid, _fields, raw, _err = load_case(case_path)
    specs = {}
    if not isinstance(raw, dict):
        return specs
    contract = None
    for key in ("output_contract", "outputContract", "contract", "required_outputs",
                "outputs", "output_fields"):
        if key in raw:
            contract = raw[key]
            break
    if isinstance(contract, dict):
        inner = contract.get("fields") or contract.get("required")
        if isinstance(inner, list):
            contract = inner
        else:
            for k, v in contract.items():
                specs[str(k)] = v if isinstance(v, str) else json.dumps(v, ensure_ascii=False)
            return specs
    if isinstance(contract, list):
        for item in contract:
            if isinstance(item, dict):
                name = next((item[k] for k in ("name", "field", "key", "id")
                             if isinstance(item.get(k), str)), None)
                if name:
                    parts = [str(item[k]) for k in ("description", "desc", "type", "format", "notes")
                             if item.get(k) is not None]
                    specs[name] = " ".join(parts)
    return specs


def read_task_text(input_dir, case_raw):
    candidates = []
    if input_dir and os.path.isdir(input_dir):
        preferred = ("task.md", "task.txt", "prompt.md", "instructions.md", "question.md")
        for name in preferred:
            p = os.path.join(input_dir, name)
            if os.path.exists(p):
                candidates.append(p)
        for root, _dirs, names in os.walk(input_dir):
            for name in sorted(names):
                low = name.lower()
                if low in preferred:
                    continue
                if any(k in low for k in ("task", "prompt", "instruction", "question", "任务", "说明")) \
                        and os.path.splitext(low)[1] in (".md", ".txt"):
                    candidates.append(os.path.join(root, name))
    text = ""
    for p in candidates:
        try:
            txt, _enc = read_text_fallback(p)
            text += txt + "\n"
        except OSError:
            pass
    if case_raw:
        for key in ("task", "prompt", "description", "instructions", "question"):
            v = case_raw.get(key)
            if isinstance(v, str):
                text += v + "\n"
    return text


# ---------------------------------------------------------------- inventory

DATA_EXTS = {".csv", ".tsv", ".txt", ".dat", ".data", ".ssv", ".db", ".sqlite",
             ".sqlite3", ".json", ".jsonl", ".xlsx"}
DOC_EXTS = {".md", ".txt", ".yaml", ".yml", ".json"}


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
        if ext in (".csv", ".tsv", ".txt", ".dat", ".data", ".ssv"):
            # Do not mistake prose task/dictionary text for a table: a text
            # file becomes a table only if delimiter parsing yields >=2 cols.
            delim = "\t" if ext == ".tsv" else (";" if ext == ".ssv" else None)
            try:
                rows, cols = read_delimited(path, delim)
                if ext == ".txt" and len(cols) < 2:
                    rec["role"] = "document"
                else:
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
                    tables[name] = {"path": rel, "source": f"sqlite:{tname}", "rows": rows,
                                    "columns": cols, "db_path": path, "db_table": tname}
                rec["tables"] = sorted(db_tables.keys())
            except Exception as e:
                rec["error"] = f"{type(e).__name__}: {e}"
        elif ext in (".json", ".jsonl") and os.path.basename(path) not in ("case.json",):
            try:
                if ext == ".jsonl":
                    txt, _enc = read_text_fallback(path)
                    data = [json.loads(line) for line in txt.splitlines() if line.strip()]
                else:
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
        elif ext == ".xlsx":
            try:
                sheets = read_xlsx(path)
                rec["tables"] = []
                for sheet_name, (rows, cols) in sheets.items():
                    tname = unique_name(f"{os.path.splitext(os.path.basename(path))[0]}_{sheet_name}", tables)
                    tables[tname] = {"path": rel, "source": f"xlsx:{sheet_name}",
                                     "rows": rows, "columns": cols}
                    rec["tables"].append(tname)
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
    text, _enc = read_text_fallback(path)
    sample = text[:8192]
    if delim is None:
        try:
            delim = csv.Sniffer().sniff(sample, delimiters=",\t;|").delimiter
        except csv.Error:
            counts = {d: sample.count(d) for d in (",", "\t", ";", "|")}
            delim = max(counts, key=counts.get) if max(counts.values()) else ","
    reader = csv.DictReader(io.StringIO(text), delimiter=delim)
    cols = [str(c).strip() for c in (reader.fieldnames or [])]
    rows = []
    for row in reader:
        clean = {}
        for k, v in row.items():
            if k is None:
                continue
            clean[str(k).strip()] = "" if v is None else v
        rows.append(clean)
    return rows, cols


def _xlsx_col_index(ref):
    m = re.match(r"([A-Z]+)", ref or "")
    if not m:
        return 0
    n = 0
    for ch in m.group(1):
        n = n * 26 + (ord(ch) - 64)
    return n - 1


def read_xlsx(path):
    """Minimal XLSX reader (shared strings/inline strings/numbers)."""
    ns = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main",
          "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships"}
    out = {}
    with zipfile.ZipFile(path) as z:
        shared = []
        if "xl/sharedStrings.xml" in z.namelist():
            root = ET.fromstring(z.read("xl/sharedStrings.xml"))
            for si in root.findall("m:si", ns):
                shared.append("".join(t.text or "" for t in si.iterfind(".//m:t", ns)))
        wb = ET.fromstring(z.read("xl/workbook.xml"))
        rels = {}
        if "xl/_rels/workbook.xml.rels" in z.namelist():
            rroot = ET.fromstring(z.read("xl/_rels/workbook.xml.rels"))
            for rel in rroot:
                rels[rel.get("Id")] = rel.get("Target")
        for sheet in wb.findall(".//m:sheet", ns):
            name = sheet.get("name") or "sheet"
            rid = sheet.get("{%s}id" % ns["r"])
            target = rels.get(rid, "")
            member = target if target.startswith("xl/") else "xl/" + target.lstrip("/")
            if member not in z.namelist():
                continue
            sroot = ET.fromstring(z.read(member))
            grid = []
            max_col = 0
            for row_el in sroot.findall(".//m:sheetData/m:row", ns):
                vals = {}
                for c in row_el.findall("m:c", ns):
                    idx = _xlsx_col_index(c.get("r"))
                    max_col = max(max_col, idx + 1)
                    ctype = c.get("t")
                    v_el = c.find("m:v", ns)
                    is_el = c.find("m:is", ns)
                    if ctype == "s" and v_el is not None:
                        val = shared[int(float(v_el.text))] if v_el.text else ""
                    elif ctype == "inlineStr" and is_el is not None:
                        val = "".join(t.text or "" for t in is_el.iterfind(".//m:t", ns))
                    elif v_el is not None:
                        val = v_el.text or ""
                    else:
                        val = ""
                    vals[idx] = val
                grid.append([vals.get(i, "") for i in range(max_col)])
            if not grid:
                continue
            cols = [str(c).strip() or f"col_{i+1}" for i, c in enumerate(grid[0])]
            rows = [{cols[i]: (r[i] if i < len(r) else "") for i in range(len(cols))}
                    for r in grid[1:]]
            out[name] = (rows, cols)
    return out


def extract_sqlite(path, extract_dir):
    os.makedirs(extract_dir, exist_ok=True)
    con = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    schema = {}
    tables = {}
    cur = con.execute("SELECT name, type FROM sqlite_master WHERE type IN ('table','view') ORDER BY name")
    for tname, ttype in cur.fetchall():
        q = safe_sql_identifier(tname)
        cols = [r[1] for r in con.execute(f"PRAGMA table_info({q})").fetchall()]
        count = con.execute(f"SELECT COUNT(*) FROM {q}").fetchone()[0]
        fks = [dict(r) for r in con.execute(f"PRAGMA foreign_key_list({q})").fetchall()]
        schema[tname] = {"columns": cols, "row_count": count, "type": ttype,
                         "foreign_keys": fks}
        rows = [dict(r) for r in con.execute(f"SELECT * FROM {q}").fetchall()]
        rows = [{k: ("" if v is None else v) for k, v in r.items()} for r in rows]
        tables[tname] = rows
        out_csv = os.path.join(extract_dir, f"{tname}.csv")
        with open(out_csv, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=cols)
            w.writeheader()
            w.writerows(rows)
    con.close()
    return tables, schema


def _flatten_record(obj, prefix=""):
    out = {}
    if isinstance(obj, dict):
        for k, v in obj.items():
            key = f"{prefix}.{k}" if prefix else str(k)
            if isinstance(v, dict):
                out.update(_flatten_record(v, key))
            elif isinstance(v, list):
                out[key] = json.dumps(v, ensure_ascii=False)
            else:
                out[key] = "" if v is None else v
    else:
        out[prefix or "value"] = "" if obj is None else obj
    return out


def json_to_rows(data):
    if isinstance(data, list) and data and all(isinstance(x, dict) for x in data):
        return [_flatten_record(x) for x in data]
    if isinstance(data, dict):
        for key in ("rows", "data", "records", "items", "results"):
            v = data.get(key)
            if isinstance(v, list) and v and all(isinstance(x, dict) for x in v):
                return [_flatten_record(x) for x in v]
        # column-oriented {"col": [v1, v2]} tables
        if data and all(isinstance(v, list) for v in data.values()):
            n = max(len(v) for v in data.values())
            return [{k: (v[i] if i < len(v) and v[i] is not None else "")
                     for k, v in data.items()} for i in range(n)]
    return None


def parse_data_dictionary(input_dir, tables):
    """Extract field semantics/units/ranges/keys from dictionary-like files.

    This is intentionally transparent: every extracted fact keeps its
    source file and matched line, and unmatched fields simply have no
    dictionary entry rather than an invented meaning.
    """
    entries = {}
    sources = []
    if not input_dir or not os.path.isdir(input_dir):
        return {"entries": entries, "sources": sources}
    all_cols = []
    for t in tables.values():
        for c in t.get("columns", []):
            if c not in all_cols:
                all_cols.append(c)
    for root, _dirs, names in os.walk(input_dir):
        for name in sorted(names):
            low = name.lower()
            ext = os.path.splitext(low)[1]
            if ext not in (".md", ".txt", ".json", ".yaml", ".yml", ".csv"):
                continue
            is_dict = any(k in low for k in ("dictionary", "dict", "schema", "codebook",
                                             "metadata", "字段", "字典", "说明", "readme"))
            path = os.path.join(root, name)
            try:
                text, _enc = read_text_fallback(path)
            except OSError:
                continue
            if not is_dict and "字段" not in text and "field" not in text.lower():
                continue
            rel = os.path.relpath(path, input_dir)
            matched = 0
            for col in all_cols:
                # Find a line/table row mentioning the exact column name.
                pat = re.compile(r"(?<![A-Za-z0-9_])" + re.escape(str(col)) + r"(?![A-Za-z0-9_])")
                for line in text.splitlines():
                    if pat.search(line):
                        unit, dim = detect_unit(col, line)
                        rng = None
                        m = re.search(r"(-?\d+(?:\.\d+)?)\s*(?:-|–|~|to|至)\s*(-?\d+(?:\.\d+)?)", line)
                        if m:
                            rng = [float(m.group(1)), float(m.group(2))]
                        entries[col] = {
                            "source": rel, "line": line.strip()[:300],
                            "unit": unit, "dimension": dim, "valid_range": rng,
                            "is_key": bool(re.search(r"primary key|主键|唯一|unique|key", line, re.I)),
                            "canonical": canonical_field(col),
                        }
                        matched += 1
                        break
            if matched:
                sources.append({"path": rel, "fields_matched": matched})
    return {"entries": entries, "sources": sources}


# ---------------------------------------------------------------- profile/clean

def infer_column_role(col, vals, numeric, distinct, dictionary_entry=None):
    n = normalize_name(col)
    canon = canonical_field(col)
    non_missing = [v for v in vals if not is_missing(v)]
    dates = [parse_date(v) for v in non_missing]
    date_rate = (sum(d is not None for d in dates) / len(non_missing)) if non_missing else 0
    unique_rate = (len(distinct) / len(non_missing)) if non_missing else 0
    dict_key = bool(dictionary_entry and dictionary_entry.get("is_key"))
    if date_rate >= 0.8 and (canon == "date" or any(k in n for k in ("date", "time", "日期", "时间"))):
        return "datetime"
    # Identifier: dictionary key, id-like name, or near-unique INTEGER/string
    # keys. Continuous float measurements also have ~100% distinct values and
    # must NOT be classified as identifiers (that starves every numeric step
    # on Wine-shaped data).
    integer_like = bool(numeric) and all(float(v).is_integer() for v in numeric)
    if dict_key or canon == "id" or re.search(r"(^|_)(id|code|no|number|编号|序号)($|_)", n) \
            or (unique_rate >= 0.98 and len(non_missing) >= 10
                and canon not in ("target", "strength")
                and (integer_like or not numeric)):
        return "identifier"
    if canon in ("class",) or n in ("label", "species", "class", "类别", "标签"):
        return "classification_target"
    if canon in ("target", "strength"):
        return "outcome"
    if canon in ("group", "sex", "batch"):
        return "group"
    if numeric and len(distinct) <= 12 and all(float(v).is_integer() for v in numeric) \
            and canon in ("class", "group"):
        return "group"
    if numeric:
        return "measurement"
    if len(distinct) <= 30:
        return "group"
    return "text"


def profile_table(name, table, dictionary_entries=None):
    dictionary_entries = dictionary_entries or {}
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
        entry = dictionary_entries.get(col, {})
        unit, dim = entry.get("unit"), entry.get("dimension")
        if not unit:
            unit, dim = detect_unit(col)
        role = infer_column_role(col, vals, numeric, distinct, entry)
        info = {
            "type": "numeric" if is_num else "categorical",
            "role": role, "canonical": canonical_field(col),
            "unit": unit, "dimension": dim,
            "dictionary": entry or None,
            "n": len(vals), "missing": missing,
            "missing_rate": r6(missing / len(vals)) if vals else None,
            "distinct": len(distinct),
            "type_coerce_fail": non_missing - len(numeric),
        }
        if entry.get("valid_range") and numeric:
            lo, hi = entry["valid_range"]
            bad = [v for v in numeric if v < lo or v > hi]
            info["range_violations"] = len(bad)
            info["range_violation_examples"] = bad[:5]
        if role == "datetime":
            parsed = [parse_date(v) for v in vals if parse_date(v) is not None]
            if parsed:
                info["date_min"] = min(parsed).isoformat()
                info["date_max"] = max(parsed).isoformat()
                info["date_parse_fail"] = non_missing - len(parsed)
        if is_num and numeric:
            d = describe_values(numeric)
            info.update({k: d[k] for k in ("mean", "sd", "min", "median", "max", "skewness")})
        else:
            info["levels"] = distinct[:20]
            info["levels_truncated"] = len(distinct) > 20
        col_info[col] = info
    return {"table": name, "rows": len(rows), "columns": cols, "column_info": col_info}


def clean_table(name, table, dictionary_entries=None):
    """Remove exact duplicate rows; flag outliers/range/key issues; return accounting."""
    dictionary_entries = dictionary_entries or {}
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
    # Dictionary range violations and key-duplicate groups are flagged,
    # never silently deleted: resolution is a recorded decision.
    for col, entry in dictionary_entries.items():
        if col not in cols or not entry.get("valid_range"):
            continue
        lo, hi = entry["valid_range"]
        for i, r in enumerate(kept):
            v = to_float(r.get(col))
            if v is not None and (v < lo or v > hi):
                flags.append({"row_index_in_cleaned": i, "column": col, "value": v,
                              "code": "RANGE_VIOLATION", "valid_range": [lo, hi]})
    key_groups = []
    for col in cols:
        entry = dictionary_entries.get(col, {})
        if not (entry.get("is_key") or canonical_field(col) == "id"):
            continue
        counts = Counter(str(r.get(col)) for r in kept if not is_missing(r.get(col)))
        for key, cnt in counts.items():
            if cnt > 1:
                key_groups.append({"column": col, "key": key, "count": cnt,
                                   "code": "JOIN_DUPLICATE_KEY"})
    accounting = {
        "rows_in": len(rows), "rows_cleaned": len(kept),
        "excluded_by_code": {code: sum(1 for e in exclusions if e["code"] == code)
                             for code in {e["code"] for e in exclusions}},
        "flagged_by_code": {code: sum(1 for f in flags if f["code"] == code)
                            for code in {f["code"] for f in flags}},
        "key_duplicate_groups": key_groups,
        "conservation": f"{len(rows)} = {len(kept)} + {len(exclusions)}",
        "conservation_holds": len(rows) == len(kept) + len(exclusions),
    }
    return kept, exclusions, flags, accounting, numeric_cols


def numeric_values(rows, col):
    return [v for v in (to_float(r.get(col)) for r in rows) if v is not None]


def column_roles(profile):
    numeric, groups, ids, dates, targets, texts = [], [], [], [], [], []
    for col, info in profile.get("column_info", {}).items():
        role = info.get("role")
        if role == "identifier":
            ids.append(col)
        elif role == "datetime":
            dates.append(col)
        elif role in ("outcome", "classification_target"):
            targets.append(col)
            if info.get("type") == "numeric" and role == "outcome":
                numeric.append(col)
            else:
                groups.append(col)
        elif role == "measurement" and info.get("type") == "numeric":
            numeric.append(col)
        elif role == "group":
            groups.append(col)
        elif info.get("type") == "numeric":
            numeric.append(col)
        else:
            texts.append(col)
    return {"numeric": numeric, "group": groups, "identifier": ids,
            "datetime": dates, "target": targets, "text": texts}


def field_alignment(tables, profiles, dictionary_entries=None):
    """Cross-table field mapping + join candidates with value-overlap evidence."""
    dictionary_entries = dictionary_entries or {}
    mappings = []
    joins = []
    names = sorted(tables)
    for i, left in enumerate(names):
        for right in names[i + 1:]:
            lt, rt = tables[left], tables[right]
            for lc in lt["columns"]:
                for rc in rt["columns"]:
                    lcan, rcan = canonical_field(lc), canonical_field(rc)
                    lunit, ldim = detect_unit(lc, (dictionary_entries.get(lc) or {}).get("line", ""))
                    runit, rdim = detect_unit(rc, (dictionary_entries.get(rc) or {}).get("line", ""))
                    name_score = 0.0
                    if normalize_name(lc) == normalize_name(rc):
                        name_score = 1.0
                    elif lcan == rcan:
                        name_score = 0.85
                    elif tokens(lc) & tokens(rc):
                        name_score = 0.4
                    if name_score == 0:
                        continue
                    lvals = {str(r.get(lc)) for r in lt["rows"] if not is_missing(r.get(lc))}
                    rvals = {str(r.get(rc)) for r in rt["rows"] if not is_missing(r.get(rc))}
                    inter = lvals & rvals
                    containment = len(inter) / min(len(lvals), len(rvals)) if lvals and rvals else 0
                    lprof = profiles.get(left, {}).get("column_info", {}).get(lc, {})
                    rprof = profiles.get(right, {}).get("column_info", {}).get(rc, {})
                    type_match = lprof.get("type") == rprof.get("type")
                    rec = {
                        "left_table": left, "left_column": lc,
                        "right_table": right, "right_column": rc,
                        "canonical": lcan, "name_score": name_score,
                        "type_match": type_match,
                        "left_unit": lunit, "right_unit": runit,
                        "unit_dimension": ldim if ldim == rdim else None,
                        "value_overlap": len(inter),
                        "value_containment": r6(containment),
                        "left_distinct": len(lvals), "right_distinct": len(rvals),
                    }
                    mappings.append(rec)
                    keyish = (lcan == "id" or rcan == "id" or lprof.get("role") == "identifier"
                              or rprof.get("role") == "identifier" or containment >= 0.5)
                    if keyish and containment >= 0.3:
                        joins.append({**rec, "join_type": "left",
                                      "confidence": r6(0.5 * name_score + 0.5 * containment)})
    joins.sort(key=lambda x: -x["confidence"])
    return {"mappings": mappings, "join_candidates": joins}


def build_joined_table(tables, cleaned, alignment, task_text=""):
    """Left-join the largest fact table to high-confidence dimension tables."""
    candidates = [j for j in alignment.get("join_candidates", []) if j["confidence"] >= 0.55]
    if not candidates or len(cleaned) < 2:
        return None, {"performed": False, "reason": "no join candidate at confidence >=0.55"}
    fact = max(cleaned, key=lambda k: len(cleaned[k]))
    joined = [dict(r) for r in cleaned[fact]]
    used = []
    accounting = {}
    task_wants_join = bool(re.search(r"join|merge|合并|连接|关联|多表|跨表", task_text or "", re.I))
    for cand in candidates:
        if fact not in (cand["left_table"], cand["right_table"]):
            continue
        other = cand["right_table"] if cand["left_table"] == fact else cand["left_table"]
        if other in used:
            continue
        fact_key = cand["left_column"] if cand["left_table"] == fact else cand["right_column"]
        other_key = cand["right_column"] if cand["left_table"] == fact else cand["left_column"]
        index = defaultdict(list)
        for r in cleaned.get(other, []):
            if not is_missing(r.get(other_key)):
                index[str(r.get(other_key))].append(r)
        matched = unmatched = multi = 0
        new_rows = []
        for r in joined:
            key = str(r.get(fact_key)) if not is_missing(r.get(fact_key)) else None
            matches = index.get(key, []) if key is not None else []
            if not matches:
                unmatched += 1
                new_rows.append(dict(r))
                continue
            matched += 1
            if len(matches) > 1:
                multi += 1
            # Keep one row per fact row; duplicate dimension keys are
            # disclosed and the first match is used deterministically.
            merged = dict(r)
            for col, val in matches[0].items():
                if col == other_key:
                    continue
                out_col = col if col not in merged else f"{other}.{col}"
                merged[out_col] = val
            new_rows.append(merged)
        joined = new_rows
        used.append(other)
        accounting[other] = {"fact_table": fact, "fact_key": fact_key,
                             "other_key": other_key, "matched": matched,
                             "unmatched": unmatched, "duplicate_key_rows": multi,
                             "confidence": cand["confidence"]}
    if not used:
        return None, {"performed": False, "reason": "no candidate involves the largest table",
                      "task_wants_join": task_wants_join}
    cols = []
    for r in joined:
        for k in r:
            if k not in cols:
                cols.append(k)
    table = {"path": f"joined:{fact}+{'+'.join(used)}", "source": "joined",
             "rows": joined, "columns": cols}
    return table, {"performed": True, "fact_table": fact, "joined_tables": used,
                   "accounting": accounting, "rows": len(joined), "columns": cols,
                   "task_wants_join": task_wants_join}


def extract_task_asks(task_text, case_raw=None):
    asks = []
    text = task_text or ""
    for line in text.splitlines():
        s = line.strip(" -*\t")
        if len(s) < 6:
            continue
        if re.match(r"^(\d+[.)、]|[-*])\s*", line.strip()) or re.search(
                r"比较|差异|相关|预测|回归|分类|清洗|缺失|异常|重复|图表|可视化|查询|SQL|趋势|"
                r"compare|difference|correlation|predict|regression|classif|clean|missing|outlier|"
                r"duplicate|chart|plot|query|trend|analy[sz]e|report", s, re.I):
            if s not in asks:
                asks.append(s[:300])
    if not asks and text.strip():
        asks = [text.strip().splitlines()[0][:300]]
    return asks[:20]


def named_columns_in_task(task_text, columns):
    low = (task_text or "").lower()
    scored = []
    for idx, col in enumerate(columns):
        variants = {str(col).lower(), normalize_name(col), canonical_field(col)}
        positions = [low.find(v) for v in variants if v and low.find(v) >= 0]
        if positions:
            scored.append((min(positions), idx, col))
    scored.sort()
    return [col for _pos, _idx, col in scored]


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


def analyze_groups(rows, numeric_cols, cat_cols, max_comparisons=30, priority_cols=None):
    comparisons = []
    decisions = []
    priority = list(priority_cols or [])
    rank = {c: i for i, c in enumerate(priority)}
    cat_cols = sorted(cat_cols, key=lambda c: (rank.get(c, len(rank) + 1), cat_cols.index(c)))
    numeric_cols = sorted(numeric_cols, key=lambda c: (rank.get(c, len(rank) + 1), numeric_cols.index(c)))
    for gcol in cat_cols:
        levels = sorted({str(r.get(gcol)) for r in rows if not is_missing(r.get(gcol))})
        if not (2 <= len(levels) <= 12):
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
                "variance_homogeneity": levene_bf([groups[g] for g in names]),
            }
            if len(names) == 2:
                entry["mde_cohens_d_80pct_power"] = mde_two_group(groups[names[0]],
                                                                  groups[names[1]])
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
    # Family-wise Holm across all numeric-by-group tests in this run.
    fam_ps = [((e.get("test") or {}).get("p")) for e in comparisons]
    fam_adj = holm_adjust(fam_ps)
    for e, adj, raw_p in zip(comparisons, fam_adj, fam_ps):
        if e.get("test") and raw_p is not None:
            e["test"] = dict(e["test"])
            e["test"]["p_holm_family"] = adj
            e["significant_raw_0.05"] = raw_p < 0.05
            e["significant_holm_family_0.05"] = bool(adj is not None and adj < 0.05)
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


def analyze_correlations(rows, numeric_cols, top_k=50, priority_cols=None):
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
    # Multiplicity: BH-FDR over every computed pair's headline p-value.
    headline_ps = []
    for e in results:
        if e.get("code"):
            headline_ps.append(None)
        else:
            headline_ps.append((e.get(e["chosen"]) or {}).get("p"))
    qs = bh_fdr(headline_ps)
    for e, q, hp in zip(results, qs, headline_ps):
        if not e.get("code"):
            e["q_bh"] = q
            e["significant_raw_0.05"] = bool(hp is not None and hp < 0.05)
            e["significant_bh_0.05"] = bool(q is not None and q < 0.05)
    priority = set(priority_cols or [])
    results.sort(key=lambda e: (not (e["x"] in priority or e["y"] in priority),
                                -abs((e.get("spearman") or {}).get("rho") or 0)))
    return results[:top_k], len(results)


def levene_bf(groups):
    """Brown-Forsythe (median-based Levene) variance-homogeneity test."""
    gs = [g for g in groups if len(g) >= 3]
    if len(gs) < 2:
        return None
    zgroups = []
    for g in gs:
        sg = sorted(g)
        med = quantile(sg, 0.5)
        zgroups.append([abs(v - med) for v in g])
    res = anova_oneway(zgroups)
    if res is None:
        return None
    return {"method": "Brown-Forsythe (median Levene)", "f": res.get("f"),
            "df": res.get("df"), "p": res.get("p"),
            "homogeneous_at_0.05": (res.get("p") is not None and res["p"] >= 0.05)}


def bh_fdr(pvals):
    """Benjamini-Hochberg q-values aligned with input order (None passes through)."""
    idx = [i for i, p in enumerate(pvals) if p is not None]
    m = len(idx)
    out = [None] * len(pvals)
    if m == 0:
        return out
    ordered = sorted(idx, key=lambda i: pvals[i])
    prev = 1.0
    for rank in range(m, 0, -1):
        i = ordered[rank - 1]
        q = min(prev, pvals[i] * m / rank)
        out[i] = r6(min(1.0, q))
        prev = q
    return out


def holm_adjust(pvals):
    """Holm step-down adjusted p-values aligned with input order."""
    idx = [i for i, p in enumerate(pvals) if p is not None]
    m = len(idx)
    out = [None] * len(pvals)
    if m == 0:
        return out
    ordered = sorted(idx, key=lambda i: pvals[i])
    prev = 0.0
    for rank, i in enumerate(ordered):
        adj = max(prev, min(1.0, pvals[i] * (m - rank)))
        out[i] = r6(adj)
        prev = adj
    return out


def mde_two_group(a, b, power_z=0.8416):
    """Approximate minimum detectable standardized effect (Cohen's d) at
    alpha=0.05 two-sided, power=0.80, from group sizes alone."""
    na, nb = len(a), len(b)
    if na < 3 or nb < 3:
        return None
    return r6((1.959964 + power_z) * math.sqrt(1.0 / na + 1.0 / nb))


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


def _solve_linear(A, b):
    n = len(b)
    aug = [row[:] + [b[i]] for i, row in enumerate(A)]
    for col in range(n):
        piv = max(range(col, n), key=lambda r: abs(aug[r][col]))
        if abs(aug[piv][col]) < 1e-12:
            return None
        aug[col], aug[piv] = aug[piv], aug[col]
        pv = aug[col][col]
        aug[col] = [v / pv for v in aug[col]]
        for r in range(n):
            if r != col and aug[r][col] != 0:
                f = aug[r][col]
                aug[r] = [a - f * c for a, c in zip(aug[r], aug[col])]
    return [aug[i][n] for i in range(n)]


def _linear_fit_predict(Xtrain, ytrain, Xtest, lam=0.0):
    # X are predictor columns. Standardize using training moments; intercept unpenalized.
    p = len(Xtrain)
    means = [mean(c) for c in Xtrain]
    sds = [math.sqrt(variance(c)) or 1.0 for c in Xtrain]
    ym = mean(ytrain)
    Z = [[(v - means[j]) / sds[j] for v in Xtrain[j]] for j in range(p)]
    A = [[sum(Z[i][k] * Z[j][k] for k in range(len(ytrain))) + (lam if i == j else 0)
          for j in range(p)] for i in range(p)]
    b = [sum(Z[i][k] * (ytrain[k] - ym) for k in range(len(ytrain))) for i in range(p)]
    beta = _solve_linear(A, b)
    if beta is None:
        return None, None
    preds = []
    for k in range(len(Xtest[0]) if Xtest else 0):
        preds.append(ym + sum(beta[j] * (Xtest[j][k] - means[j]) / sds[j] for j in range(p)))
    return preds, {"standardized_coef": {f"x{j}": r6(beta[j]) for j in range(p)},
                   "means": means, "sds": sds, "y_mean": ym}


def analyze_regression_robust(rows, numeric_cols, task_text, target_hint=None):
    """OLS with ridge fallback + deterministic 5-fold model comparison."""
    base, dec = analyze_regression(rows, numeric_cols, task_text)
    target = target_hint or (base or {}).get("target")
    if target is None:
        # Re-derive target the same way analyze_regression does, for ridge-only path.
        low = (task_text or "").lower()
        for col in numeric_cols:
            if col.lower() in low and any(k in low for k in ("predict", "regress", "预测", "回归")):
                target = col
                break
        if target is None:
            for col in numeric_cols:
                if any(h == col.lower() or h in col.lower() for h in TARGET_HINTS):
                    target = col
                    break
    if target is None:
        return base, dec
    predictors = [c for c in numeric_cols if c != target]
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
    usable = [c for c in predictors if variance(Xcols[c]) > 0]
    if len(y) < max(12, len(usable) + 5) or not usable:
        return base, dec
    X = [Xcols[c] for c in usable]
    folds = 5
    candidates = {"ols": 0.0, "ridge_1": 1.0, "ridge_10": 10.0, "ridge_100": 100.0}
    cv = {}
    for name, lam in candidates.items():
        errors = []
        ok = True
        for f in range(folds):
            tr = [i for i in range(len(y)) if i % folds != f]
            te = [i for i in range(len(y)) if i % folds == f]
            Xtr = [[X[j][i] for i in tr] for j in range(len(usable))]
            Xte = [[X[j][i] for i in te] for j in range(len(usable))]
            preds, _meta = _linear_fit_predict(Xtr, [y[i] for i in tr], Xte, lam)
            if preds is None:
                ok = False
                break
            errors.extend((y[te[k]] - preds[k]) ** 2 for k in range(len(te)))
        cv[name] = {"lambda": lam, "cv_rmse": r6(math.sqrt(mean(errors))) if ok and errors else None,
                    "computable": ok}
    computable = {k: v for k, v in cv.items() if v["cv_rmse"] is not None}
    if not computable:
        return base, dec
    best_name = min(computable, key=lambda k: computable[k]["cv_rmse"])
    best_lam = candidates[best_name]
    preds, meta = _linear_fit_predict(X, y, X, best_lam)
    if preds is None:
        return base, dec
    ss_res = sum((y[i] - preds[i]) ** 2 for i in range(len(y)))
    ss_tot = sum((v - mean(y)) ** 2 for v in y)
    result = base or {}
    result.update({
        "target": target, "predictors": usable,
        "rows_dropped_incomplete": dropped,
        "method": f"linear regression with 5-fold CV model selection (selected {best_name})",
        "selected_model": best_name, "selected_lambda": best_lam,
        "cv_comparison": cv,
        "n": len(y), "r_squared": r6(1 - ss_res / ss_tot) if ss_tot else None,
        "rmse": r6(math.sqrt(ss_res / len(y))),
        "standardized_coefficients": {usable[j]: meta["standardized_coef"][f"x{j}"]
                                      for j in range(len(usable))},
        "residual_skewness": r6(skewness([y[i] - preds[i] for i in range(len(y))]))
        if skewness([y[i] - preds[i] for i in range(len(y))]) is not None else None,
    })
    if base is None:
        result["terms"] = [{"term": c, "coef": result["standardized_coefficients"][c],
                            "note": "standardized ridge coefficient; OLS was not computable"}
                           for c in usable]
        result["adj_r_squared"] = None
    return result, {"rule": f"target '{target}'; OLS/ridge compared by deterministic 5-fold CV",
                    "selected_model": best_name, "cv_comparison": cv}


def _corr_matrix(Xcols, names):
    k = len(names)
    M = [[1.0] * k for _ in range(k)]
    for i in range(k):
        for j in range(i + 1, k):
            pairs = list(zip(Xcols[names[i]], Xcols[names[j]]))
            r = (pearson(pairs) or {}).get("r")
            M[i][j] = M[j][i] = r if r is not None else 0.0
    return M


def vif_values(Xcols, names):
    """VIF from the inverse correlation-matrix diagonal (exact for OLS VIF)."""
    if len(names) < 2:
        return {n: 1.0 for n in names}
    M = _corr_matrix(Xcols, names)
    k = len(names)
    out = {}
    for j in range(k):
        e = [1.0 if i == j else 0.0 for i in range(k)]
        sol = _solve_linear([row[:] for row in M], e)
        out[names[j]] = r6(sol[j]) if sol is not None and sol[j] is not None else None
    return out


def breusch_pagan(Xcols, names, residuals):
    """Breusch-Pagan LM test: n*R^2 of squared residuals on predictors."""
    n = len(residuals)
    if n < len(names) + 5:
        return None
    sq = [r * r for r in residuals]
    if variance(sq) == 0:
        return None
    X = [Xcols[c] for c in names]
    preds, _meta = _linear_fit_predict(X, sq, X, 0.0)
    if preds is None:
        return None
    ss_res = sum((sq[i] - preds[i]) ** 2 for i in range(n))
    ss_tot = sum((v - mean(sq)) ** 2 for v in sq)
    if not ss_tot:
        return None
    lm = n * (1 - ss_res / ss_tot)
    p = 1 - chi2_cdf(lm, len(names))
    return {"method": "Breusch-Pagan LM", "lm": r6(lm), "df": len(names),
            "p": r6(p), "heteroscedastic_at_0.05": p < 0.05}


def cook_distances(Xcols, names, y, preds):
    """Cook's distance per row via hat values from the standardized design."""
    n = len(y)
    k = len(names)
    if n < k + 4:
        return None
    # standardized design with intercept; hat = z'(Z'Z)^-1 z
    Z = []
    means, sds = {}, {}
    for c in names:
        m = mean(Xcols[c])
        sd = math.sqrt(variance(Xcols[c])) or 1.0
        means[c], sds[c] = m, sd
    for i in range(n):
        Z.append([1.0] + [(Xcols[c][i] - means[c]) / sds[c] for c in names])
    p_dim = k + 1
    ZtZ = [[sum(Z[i][a] * Z[i][b] for i in range(n)) for b in range(p_dim)]
           for a in range(p_dim)]
    inv_cols = []
    for j in range(p_dim):
        e = [1.0 if i == j else 0.0 for i in range(p_dim)]
        sol = _solve_linear([row[:] for row in ZtZ], e)
        if sol is None:
            return None
        inv_cols.append(sol)
    resid = [y[i] - preds[i] for i in range(n)]
    mse = sum(r * r for r in resid) / max(1, n - p_dim)
    if mse <= 0:
        return None
    out = []
    for i in range(n):
        h = sum(Z[i][a] * inv_cols[a][b] * Z[i][b]
                for a in range(p_dim) for b in range(p_dim))
        h = min(max(h, 0.0), 0.999999)
        d = (resid[i] ** 2 / (p_dim * mse)) * (h / (1 - h) ** 2)
        out.append({"row_index": i, "cook_d": r6(d), "leverage": r6(h),
                    "residual": r6(resid[i])})
    out.sort(key=lambda e: -e["cook_d"])
    return {"threshold_4_over_n": r6(4.0 / n), "top": out[:5],
            "n_above_threshold": sum(1 for e in out if e["cook_d"] > 4.0 / n)}


def hc3_comparison(Xcols, names, y, base_terms):
    """HC3 robust SEs vs classical SEs for the OLS terms (when OLS ran)."""
    if not base_terms:
        return None
    n = len(y)
    k = len(names)
    if n < k + 4:
        return None
    Z = [[1.0] + [Xcols[c][i] for c in names] for i in range(n)]
    p_dim = k + 1
    ZtZ = [[sum(Z[i][a] * Z[i][b] for i in range(n)) for b in range(p_dim)]
           for a in range(p_dim)]
    inv_cols = []
    for j in range(p_dim):
        e = [1.0 if i == j else 0.0 for i in range(p_dim)]
        sol = _solve_linear([row[:] for row in ZtZ], e)
        if sol is None:
            return None
        inv_cols.append(sol)
    Zty = [sum(Z[i][a] * y[i] for i in range(n)) for a in range(p_dim)]
    beta = [sum(inv_cols[b][a] * Zty[b] for b in range(p_dim)) for a in range(p_dim)]
    resid = [y[i] - sum(Z[i][a] * beta[a] for a in range(p_dim)) for i in range(n)]
    hats = []
    for i in range(n):
        h = sum(Z[i][a] * inv_cols[a][b] * Z[i][b]
                for a in range(p_dim) for b in range(p_dim))
        hats.append(min(max(h, 0.0), 0.999999))
    # meat: sum_i (e_i/(1-h_i))^2 z_i z_i'
    meat = [[sum((resid[i] / (1 - hats[i])) ** 2 * Z[i][a] * Z[i][b]
                 for i in range(n)) for b in range(p_dim)] for a in range(p_dim)]
    cov = [[sum(inv_cols[m][a] * meat[m][b2] * inv_cols[b2][b]
                for m in range(p_dim) for b2 in range(p_dim))
            for b in range(p_dim)] for a in range(p_dim)]
    terms_by_name = {t["term"]: t for t in base_terms}
    out = {}
    for j, c in enumerate(names):
        se_hc3 = math.sqrt(max(cov[j + 1][j + 1], 0.0))
        t_hc3 = beta[j + 1] / se_hc3 if se_hc3 > 0 else None
        p_hc3 = None
        if t_hc3 is not None:
            p_hc3 = r6(2 * (1 - t_cdf(abs(t_hc3), n - p_dim)))
        classical = terms_by_name.get(c, {})
        out[c] = {"coef": r6(beta[j + 1]), "se_classical": classical.get("se"),
                  "p_classical": classical.get("p"),
                  "se_hc3": r6(se_hc3), "p_hc3": p_hc3,
                  "significance_flip": bool(classical.get("p") is not None and p_hc3 is not None
                                            and (classical["p"] < 0.05) != (p_hc3 < 0.05))}
    return out


def nonlinearity_screen(Xcols, names, y):
    """Per-predictor quadratic incremental test + log1p CV comparison for
    skewed predictors. Returns screen entries; transform model is a
    declared candidate, adopted only by the CV rule in the caller."""
    n = len(y)
    entries = []
    base_X = [Xcols[c] for c in names]
    base_preds, _ = _linear_fit_predict(base_X, y, base_X, 0.0)
    if base_preds is None:
        return {"entries": entries, "transform_candidate": None}
    ss_base = sum((y[i] - base_preds[i]) ** 2 for i in range(n))
    for c in names:
        vals = Xcols[c]
        entry = {"predictor": c, "skewness": r6(skewness(vals)) if skewness(vals) is not None else None}
        # quadratic incremental F
        Xq = base_X + [[v * v for v in vals]]
        pq, _ = _linear_fit_predict(Xq, y, Xq, 0.0)
        if pq is not None and n > len(names) + 3:
            ss_q = sum((y[i] - pq[i]) ** 2 for i in range(n))
            if ss_q > 0 and ss_base > ss_q:
                f_stat = (ss_base - ss_q) / (ss_q / (n - len(names) - 2))
                entry["quadratic_f"] = r6(f_stat)
                entry["quadratic_p"] = r6(1 - f_cdf(f_stat, 1, n - len(names) - 2))
                entry["quadratic_significant"] = entry["quadratic_p"] < 0.05
        entries.append(entry)
    # log1p transform candidate for right-skewed non-negative predictors
    transform_candidate = None
    skewed = [e["predictor"] for e in entries
              if e.get("skewness") is not None and e["skewness"] > 1.0
              and min(Xcols[e["predictor"]]) >= 0]
    if skewed:
        Xt = []
        for c in names:
            if c in skewed:
                Xt.append([math.log1p(v) for v in Xcols[c]])
            else:
                Xt.append(Xcols[c])
        folds = 5
        def cv_rmse(X):
            errs = []
            for f in range(folds):
                tr = [i for i in range(n) if i % folds != f]
                te = [i for i in range(n) if i % folds == f]
                Xtr = [[X[j][i] for i in tr] for j in range(len(names))]
                Xte = [[X[j][i] for i in te] for j in range(len(names))]
                pr, _ = _linear_fit_predict(Xtr, [y[i] for i in tr], Xte, 0.0)
                if pr is None:
                    return None
                errs.extend((y[te[k]] - pr[k]) ** 2 for k in range(len(te)))
            return math.sqrt(mean(errs)) if errs else None
        rmse_base = cv_rmse(base_X)
        rmse_log = cv_rmse(Xt)
        if rmse_base and rmse_log:
            transform_candidate = {
                "transformed_predictors": skewed,
                "transform": "log1p",
                "cv_rmse_linear": r6(rmse_base), "cv_rmse_log": r6(rmse_log),
                "improvement_pct": r6(100 * (rmse_base - rmse_log) / rmse_base),
                "adopt_rule": "adopt log model as sensitivity headline only if CV RMSE improves >=2%",
                "adopted": (rmse_base - rmse_log) / rmse_base >= 0.02,
            }
    return {"entries": entries, "transform_candidate": transform_candidate}


def regression_diagnostics(Xcols, names, y, preds, base_terms):
    resid = [y[i] - preds[i] for i in range(len(y))]
    jb = jarque_bera(resid)
    diag = {
        "vif": vif_values(Xcols, names),
        "vif_note": "VIF>5 moderate collinearity, >10 severe; ridge CV comparison already guards prediction",
        "residual_normality": jb,
        "heteroscedasticity": breusch_pagan(Xcols, names, resid),
        "influence": cook_distances(Xcols, names, y, preds),
        "hc3_vs_classical": hc3_comparison(Xcols, names, y, base_terms),
        "nonlinearity": nonlinearity_screen(Xcols, names, y),
    }
    # leave-most-influential-out sensitivity on the largest |standardized| term
    infl = diag.get("influence") or {}
    top = (infl.get("top") or [None])[0]
    if top is not None and len(y) > len(names) + 6:
        drop = top["row_index"]
        keep = [i for i in range(len(y)) if i != drop]
        Xk = [[Xcols[c][i] for i in keep] for c in names]
        pk, meta_k = _linear_fit_predict(Xk, [y[i] for i in keep], Xk, 0.0)
        p_all, meta_all = _linear_fit_predict([Xcols[c] for c in names], y,
                                              [Xcols[c] for c in names], 0.0)
        if pk is not None and p_all is not None:
            shifts = {}
            for j, c in enumerate(names):
                a = meta_all["standardized_coef"][f"x{j}"]
                b = meta_k["standardized_coef"][f"x{j}"]
                shifts[c] = {"coef_all": a, "coef_without_top_influence": b,
                             "shift": r6(b - a) if a is not None and b is not None else None}
            diag["influence_sensitivity"] = {
                "dropped_row_index": drop, "cook_d": top["cook_d"],
                "standardized_coef_shifts": shifts,
                "max_abs_shift": r6(max((abs(v["shift"]) for v in shifts.values()
                                         if v["shift"] is not None), default=0.0)),
            }
    return diag


def _stratified_folds(labels, folds=5):
    by_label = defaultdict(list)
    for i, lab in enumerate(labels):
        by_label[lab].append(i)
    fold_idx = [[] for _ in range(folds)]
    for lab in sorted(by_label):
        for j, i in enumerate(by_label[lab]):
            fold_idx[j % folds].append(i)
    return fold_idx


def _classification_metrics(y_true, y_pred, labels):
    n = len(y_true)
    acc = sum(a == b for a, b in zip(y_true, y_pred)) / n if n else 0
    recalls, f1s = [], []
    confusion = {a: {b: 0 for b in labels} for a in labels}
    for a, b in zip(y_true, y_pred):
        confusion[a][b] += 1
    for lab in labels:
        tp = confusion[lab][lab]
        fn = sum(confusion[lab].values()) - tp
        fp = sum(confusion[o][lab] for o in labels) - tp
        rec = tp / (tp + fn) if tp + fn else 0
        prec = tp / (tp + fp) if tp + fp else 0
        recalls.append(rec)
        f1s.append(2 * prec * rec / (prec + rec) if prec + rec else 0)
    return {"accuracy": r6(acc), "balanced_accuracy": r6(mean(recalls)),
            "macro_f1": r6(mean(f1s)), "confusion_matrix": confusion}


def analyze_classification(rows, numeric_cols, target_col):
    data = []
    for r in rows:
        if is_missing(r.get(target_col)):
            continue
        xs = [to_float(r.get(c)) for c in numeric_cols]
        if any(v is None for v in xs):
            continue
        data.append((xs, str(r.get(target_col))))
    labels = sorted({y for _x, y in data})
    if len(data) < 15 or len(labels) < 2 or not numeric_cols:
        return None, {"code": "INSUFFICIENT_N",
                      "detail": f"classification needs >=15 complete rows; got {len(data)}"}
    X = [[x[j] for x, _y in data] for j in range(len(numeric_cols))]
    y = [yy for _x, yy in data]
    folds = _stratified_folds(y, 5)

    def standardize(train_idx, test_idx):
        means, sds = [], []
        for j in range(len(numeric_cols)):
            vals = [X[j][i] for i in train_idx]
            means.append(mean(vals))
            sds.append(math.sqrt(variance(vals)) or 1.0)
        ztr = {i: [(X[j][i] - means[j]) / sds[j] for j in range(len(numeric_cols))] for i in train_idx}
        zte = {i: [(X[j][i] - means[j]) / sds[j] for j in range(len(numeric_cols))] for i in test_idx}
        return ztr, zte

    def predict_centroid(train_idx, test_idx):
        ztr, zte = standardize(train_idx, test_idx)
        cents = {}
        for lab in labels:
            members = [ztr[i] for i in train_idx if y[i] == lab]
            cents[lab] = [mean([m[j] for m in members]) for j in range(len(numeric_cols))]
        out = {}
        for i in test_idx:
            out[i] = min(labels, key=lambda lab: sum((zte[i][j] - cents[lab][j]) ** 2
                                                     for j in range(len(numeric_cols))))
        return out

    def predict_knn(k):
        def run(train_idx, test_idx):
            ztr, zte = standardize(train_idx, test_idx)
            out = {}
            for i in test_idx:
                dists = sorted(train_idx, key=lambda t: sum((zte[i][j] - ztr[t][j]) ** 2
                                                            for j in range(len(numeric_cols))))
                votes = Counter(y[t] for t in dists[:k])
                out[i] = max(labels, key=lambda lab: (votes.get(lab, 0), lab == y[dists[0]]))
            return out
        return run

    def predict_gnb(train_idx, test_idx):
        params = {}
        for lab in labels:
            members = [i for i in train_idx if y[i] == lab]
            params[lab] = []
            for j in range(len(numeric_cols)):
                vals = [X[j][i] for i in members]
                params[lab].append((mean(vals), variance(vals) or 1e-9))
        out = {}
        for i in test_idx:
            scores = {}
            for lab in labels:
                prior = sum(1 for t in train_idx if y[t] == lab) / len(train_idx)
                s = math.log(prior)
                for j in range(len(numeric_cols)):
                    mu, var = params[lab][j]
                    s += -0.5 * math.log(2 * math.pi * var) - (X[j][i] - mu) ** 2 / (2 * var)
                scores[lab] = s
            out[i] = max(labels, key=lambda lab: scores[lab])
        return out

    models = {"centroid": predict_centroid, "knn3": predict_knn(3),
              "knn5": predict_knn(5), "gaussian_nb": predict_gnb}
    results = {}
    predictions = {}
    for name, fn in models.items():
        pred_map = {}
        for f in range(len(folds)):
            test_idx = folds[f]
            train_idx = [i for g in range(len(folds)) if g != f for i in folds[g]]
            pred_map.update(fn(train_idx, test_idx))
        y_pred = [pred_map[i] for i in range(len(y))]
        predictions[name] = y_pred
        results[name] = _classification_metrics(y, y_pred, labels)
    best = max(results, key=lambda k: (results[k]["balanced_accuracy"], results[k]["accuracy"]))
    # Feature ranking by one-way ANOVA F (descriptive, all complete rows).
    ranking = []
    for j, col in enumerate(numeric_cols):
        groups = [[X[j][i] for i in range(len(y)) if y[i] == lab] for lab in labels]
        res = anova_oneway(groups)
        ranking.append({"feature": col, "anova_F": (res or {}).get("statistic_F"),
                        "eta_squared": (res or {}).get("eta_squared")})
    ranking.sort(key=lambda x: -(x["anova_F"] or 0))
    return {"target": target_col, "labels": labels, "n": len(y),
            "features": numeric_cols, "cv": "stratified 5-fold",
            "models": results, "selected_model": best,
            "selected_metrics": results[best], "feature_ranking": ranking,
            "method": "stratified 5-fold CV comparison of centroid/kNN/GaussianNB"}, \
           {"rule": f"categorical target '{target_col}'; models compared by stratified CV",
            "selected_model": best}


def analyze_time_series(rows, date_col, numeric_cols):
    points = []
    for r in rows:
        d = parse_date(r.get(date_col))
        if d is not None:
            points.append((d, r))
    if len(points) < 8 or not numeric_cols:
        return None
    points.sort(key=lambda x: x[0])
    span_days = (points[-1][0] - points[0][0]).days
    period = "day" if span_days <= 120 else ("month" if span_days <= 1500 else "year")
    out = {"date_column": date_col, "period": period, "n_dated_rows": len(points),
           "date_min": points[0][0].isoformat(), "date_max": points[-1][0].isoformat(),
           "series": {}}
    for col in numeric_cols[:6]:
        buckets = defaultdict(list)
        for d, r in points:
            v = to_float(r.get(col))
            if v is None:
                continue
            key = d.strftime("%Y-%m-%d" if period == "day" else "%Y-%m" if period == "month" else "%Y")
            buckets[key].append(v)
        keys = sorted(buckets)
        if len(keys) < 4:
            continue
        means = [mean(buckets[k]) for k in keys]
        xs = list(range(len(keys)))
        mx, my = mean(xs), mean(means)
        sxx = sum((x - mx) ** 2 for x in xs)
        slope = sum((x - mx) * (v - my) for x, v in zip(xs, means)) / sxx if sxx else 0
        intercept = my - slope * mx
        resid = [means[i] - (intercept + slope * xs[i]) for i in range(len(keys))]
        out["series"][col] = {
            "periods": keys, "means": [r6(v) for v in means],
            "counts": [len(buckets[k]) for k in keys],
            "trend_slope_per_period": r6(slope), "trend_intercept": r6(intercept),
            "residual_sd": r6(math.sqrt(variance(resid))) if len(resid) > 1 else None,
            "direction": "increasing" if slope > 0 else "decreasing" if slope < 0 else "flat",
        }
    return out if out["series"] else None


def run_sql_queries(tables, task_text, max_rows=200):
    """Execute transparent read-only SQL for SQLite inputs."""
    queries = []
    dbs = {}
    for name, table in tables.items():
        if table.get("db_path"):
            dbs.setdefault(table["db_path"], []).append(table)
    for db_path, db_tables in dbs.items():
        try:
            con = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
            con.row_factory = sqlite3.Row
        except sqlite3.Error as e:
            queries.append({"database": os.path.basename(db_path), "error": str(e)})
            continue
        for table in db_tables:
            tname = table["db_table"]
            sql = f"SELECT COUNT(*) AS n FROM {safe_sql_identifier(tname)}"
            try:
                rows = [dict(r) for r in con.execute(sql).fetchall()]
                queries.append({"database": os.path.basename(db_path), "table": tname,
                                "purpose": "row-count reconciliation", "sql": sql, "rows": rows})
            except sqlite3.Error as e:
                queries.append({"database": os.path.basename(db_path), "table": tname,
                                "sql": sql, "error": str(e)})
        # One explicit join query when two tables share an identically named column.
        if len(db_tables) >= 2:
            a, b = db_tables[0], db_tables[1]
            shared = [c for c in a["columns"] if c in b["columns"]]
            if shared:
                key = shared[0]
                sql = (f"SELECT COUNT(*) AS matched_rows FROM {safe_sql_identifier(a['db_table'])} a "
                       f"JOIN {safe_sql_identifier(b['db_table'])} b "
                       f"ON a.{safe_sql_identifier(key)} = b.{safe_sql_identifier(key)}")
                try:
                    rows = [dict(r) for r in con.execute(sql).fetchall()]
                    queries.append({"database": os.path.basename(db_path),
                                    "purpose": f"join match count on {key}", "sql": sql, "rows": rows})
                except sqlite3.Error as e:
                    queries.append({"database": os.path.basename(db_path), "sql": sql, "error": str(e)})
        con.close()
    return queries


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


def chart_errorbar(groups, gcol, vcol):
    """Group means with 95% CI error bars (t-based), SVG."""
    names = sorted(groups)
    stats = []
    for g in names:
        vals = groups[g]
        n = len(vals)
        m = mean(vals)
        sd = math.sqrt(variance(vals)) if n > 1 else 0.0
        half = t_ppf(0.975, n - 1) * sd / math.sqrt(n) if n > 1 else 0.0
        stats.append({"group": g, "n": n, "mean": r6(m), "sd": r6(sd),
                      "ci95": [r6(m - half), r6(m + half)]})
    lo = min(s["ci95"][0] for s in stats)
    hi = max(s["ci95"][1] for s in stats)
    if hi == lo:
        hi = lo + 1
    w, h, ml, mr, mt, mb = 720, 460, 70, 20, 40, 60
    pw, ph = w - ml - mr, h - mt - mb
    def Y(v):
        return mt + ph - (v - lo) / (hi - lo) * ph
    step = pw / max(1, len(stats))
    parts = [_svg_header(w, h, f"{vcol} mean by {gcol} (95% CI)")]
    parts.append(f'<line x1="{ml}" y1="{mt + ph}" x2="{ml + pw}" y2="{mt + ph}" stroke="#333"/>')
    parts.append(f'<line x1="{ml}" y1="{mt}" x2="{ml}" y2="{mt + ph}" stroke="#333"/>')
    for i, s in enumerate(stats):
        cx = ml + step * (i + 0.5)
        y1, y2, ym = Y(s["ci95"][1]), Y(s["ci95"][0]), Y(s["mean"])
        parts.append(f'<line x1="{cx:.1f}" y1="{y1:.1f}" x2="{cx:.1f}" y2="{y2:.1f}" stroke="#2563eb" stroke-width="2"/>')
        parts.append(f'<line x1="{cx - 8:.1f}" y1="{y1:.1f}" x2="{cx + 8:.1f}" y2="{y1:.1f}" stroke="#2563eb" stroke-width="2"/>')
        parts.append(f'<line x1="{cx - 8:.1f}" y1="{y2:.1f}" x2="{cx + 8:.1f}" y2="{y2:.1f}" stroke="#2563eb" stroke-width="2"/>')
        parts.append(f'<circle cx="{cx:.1f}" cy="{ym:.1f}" r="4" fill="#dc2626"/>')
        parts.append(f'<text x="{cx:.1f}" y="{mt + ph + 18}" font-size="11" text-anchor="middle">{_esc(s["group"])}</text>')
        parts.append(f'<text x="{cx:.1f}" y="{y1 - 6:.1f}" font-size="10" text-anchor="middle">{s["mean"]}</text>')
    parts.append(f'<text x="{ml - 8}" y="{mt + 4}" font-size="11" text-anchor="end">{hi:.3g}</text>')
    parts.append(f'<text x="{ml - 8}" y="{mt + ph}" font-size="11" text-anchor="end">{lo:.3g}</text>')
    parts.append("</svg>")
    data = {"group_column": gcol, "value_column": vcol, "stats": stats}
    spec = {"type": "errorbar_mean_ci95", "group_column": gcol, "value_column": vcol,
            "selection_rationale": "group comparison headline: means with 95% CI show effect size and precision, complementing the boxplot distribution view"}
    return "".join(parts), data, spec


def chart_residuals(fitted, residuals, target):
    """Fitted-vs-residual diagnostic scatter with zero line, SVG."""
    w, h, ml, mr, mt, mb = 720, 460, 70, 20, 40, 50
    pw, ph = w - ml - mr, h - mt - mb
    fx0, fx1 = min(fitted), max(fitted)
    ry0, ry1 = min(residuals), max(residuals)
    if fx1 == fx0:
        fx1 = fx0 + 1
    if ry1 == ry0:
        ry1 = ry0 + 1
    def X(v):
        return ml + (v - fx0) / (fx1 - fx0) * pw
    def Y(v):
        return mt + ph - (v - ry0) / (ry1 - ry0) * ph
    parts = [_svg_header(w, h, f"Residuals vs fitted ({target})")]
    parts.append(f'<line x1="{ml}" y1="{mt + ph}" x2="{ml + pw}" y2="{mt + ph}" stroke="#333"/>')
    parts.append(f'<line x1="{ml}" y1="{mt}" x2="{ml}" y2="{mt + ph}" stroke="#333"/>')
    parts.append(f'<line x1="{ml}" y1="{Y(0):.1f}" x2="{ml + pw}" y2="{Y(0):.1f}" stroke="#dc2626" stroke-dasharray="5,3"/>')
    for f, r in zip(fitted, residuals):
        parts.append(f'<circle cx="{X(f):.1f}" cy="{Y(r):.1f}" r="2.5" fill="#2563eb" fill-opacity="0.6"/>')
    parts.append(f'<text x="{ml + pw / 2}" y="{h - 12}" font-size="11" text-anchor="middle">fitted</text>')
    parts.append(f'<text x="16" y="{mt + ph / 2}" font-size="11" transform="rotate(-90 16 {mt + ph / 2})" text-anchor="middle">residual</text>')
    parts.append("</svg>")
    data = {"target": target, "n": len(fitted),
            "fitted_range": [r6(fx0), r6(fx1)], "residual_range": [r6(ry0), r6(ry1)],
            "residual_sd": r6(math.sqrt(variance(residuals))) if len(residuals) > 1 else None}
    spec = {"type": "residuals_vs_fitted", "target": target,
            "selection_rationale": "regression diagnostic: funnel/curvature in residuals exposes heteroscedasticity and nonlinearity that R² hides"}
    return "".join(parts), data, spec


def chart_heatmap(corr_entries, cols):
    """Correlation heatmap (chosen coefficients), SVG."""
    idx = {c: i for i, c in enumerate(cols)}
    M = [[None] * len(cols) for _ in cols]
    for i in range(len(cols)):
        M[i][i] = 1.0
    for e in corr_entries:
        if e.get("code") or e["x"] not in idx or e["y"] not in idx:
            continue
        res = e.get(e["chosen"]) or {}
        v = res.get("r") if e["chosen"] == "pearson" else res.get("rho")
        if v is not None:
            M[idx[e["x"]]][idx[e["y"]]] = v
            M[idx[e["y"]]][idx[e["x"]]] = v
    cell = max(26, min(52, 560 // max(1, len(cols))))
    ml, mt = 130, 46
    w = ml + cell * len(cols) + 16
    h = mt + cell * len(cols) + 30
    parts = [_svg_header(w, h, "Correlation heatmap (headline coefficients)")]
    def color(v):
        if v is None:
            return "#e5e7eb"
        a = min(1.0, abs(v))
        if v >= 0:
            return f"rgb({int(255 - 190 * a)},{int(255 - 150 * a)},255)"
        return f"rgb(255,{int(255 - 170 * a)},{int(255 - 190 * a)})"
    for i, c in enumerate(cols):
        parts.append(f'<text x="{ml - 6}" y="{mt + i * cell + cell / 2 + 4}" font-size="10" text-anchor="end">{_esc(c[:18])}</text>')
        parts.append(f'<text x="{ml + i * cell + cell / 2}" y="{mt - 6}" font-size="10" text-anchor="middle">{_esc(c[:10])}</text>')
        for j in range(len(cols)):
            v = M[i][j]
            parts.append(f'<rect x="{ml + j * cell}" y="{mt + i * cell}" width="{cell - 1}" height="{cell - 1}" fill="{color(v)}"/>')
            if v is not None:
                parts.append(f'<text x="{ml + j * cell + cell / 2}" y="{mt + i * cell + cell / 2 + 3}" font-size="9" text-anchor="middle">{v:.2f}</text>')
    parts.append("</svg>")
    data = {"columns": cols, "matrix": [[r6(v) if v is not None else None for v in row] for row in M]}
    spec = {"type": "correlation_heatmap", "columns": cols,
            "selection_rationale": ">=3 numeric variables: matrix view exposes collinearity blocks that pairwise tables hide"}
    return "".join(parts), data, spec


def chart_scatter_classes(rows, xcol, ycol, label_col):
    """Scatter of two features colored by class label, SVG."""
    pts = []
    for r in rows:
        x, y = to_float(r.get(xcol)), to_float(r.get(ycol))
        lab = r.get(label_col)
        if x is not None and y is not None and not is_missing(lab):
            pts.append((x, y, str(lab)))
    labels = sorted({p[2] for p in pts})
    palette = ["#2563eb", "#dc2626", "#059669", "#d97706", "#7c3aed", "#db2777"]
    cmap = {lab: palette[i % len(palette)] for i, lab in enumerate(labels)}
    w, h, ml, mr, mt, mb = 720, 460, 70, 130, 40, 50
    pw, ph = w - ml - mr, h - mt - mb
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
    if x1 == x0:
        x1 = x0 + 1
    if y1 == y0:
        y1 = y0 + 1
    def X(v):
        return ml + (v - x0) / (x1 - x0) * pw
    def Y(v):
        return mt + ph - (v - y0) / (y1 - y0) * ph
    parts = [_svg_header(w, h, f"{ycol} vs {xcol} by {label_col}")]
    parts.append(f'<line x1="{ml}" y1="{mt + ph}" x2="{ml + pw}" y2="{mt + ph}" stroke="#333"/>')
    parts.append(f'<line x1="{ml}" y1="{mt}" x2="{ml}" y2="{mt + ph}" stroke="#333"/>')
    for x, y, lab in pts:
        parts.append(f'<circle cx="{X(x):.1f}" cy="{Y(y):.1f}" r="3" fill="{cmap[lab]}" fill-opacity="0.65"/>')
    for i, lab in enumerate(labels):
        ly = mt + 14 + i * 18
        parts.append(f'<circle cx="{ml + pw + 16}" cy="{ly}" r="4" fill="{cmap[lab]}"/>')
        parts.append(f'<text x="{ml + pw + 26}" y="{ly + 4}" font-size="11">{_esc(lab)}</text>')
    parts.append(f'<text x="{ml + pw / 2}" y="{h - 12}" font-size="11" text-anchor="middle">{_esc(xcol)}</text>')
    parts.append(f'<text x="16" y="{mt + ph / 2}" font-size="11" transform="rotate(-90 16 {mt + ph / 2})" text-anchor="middle">{_esc(ycol)}</text>')
    parts.append("</svg>")
    data = {"x": xcol, "y": ycol, "label_column": label_col, "n": len(pts),
            "labels": labels,
            "per_label_n": {lab: sum(1 for p in pts if p[2] == lab) for lab in labels}}
    spec = {"type": "class_scatter", "x": xcol, "y": ycol, "label_column": label_col,
            "selection_rationale": "classification case: top-2 discriminating features colored by class show separability behind the CV metrics"}
    return "".join(parts), data, spec


def _png_chunk(kind, data):
    return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xffffffff)


def write_png(path, width, height, pixels):
    """pixels: list of rows, each row list of (r,g,b). Minimal PNG encoder."""
    raw = b"".join(b"\x00" + b"".join(struct.pack("BBB", *px) for px in row) for row in pixels)
    png = b"\x89PNG\r\n\x1a\n"
    png += _png_chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
    png += _png_chunk(b"IDAT", zlib.compress(raw))
    png += _png_chunk(b"IEND", b"")
    with open(path, "wb") as f:
        f.write(png)


def _blank_canvas(w=720, h=460):
    return [[(255, 255, 255) for _ in range(w)] for _ in range(h)]


def _draw_rect(px, x0, y0, x1, y1, color):
    h, w = len(px), len(px[0])
    for y in range(max(0, int(y0)), min(h, int(y1))):
        for x in range(max(0, int(x0)), min(w, int(x1))):
            px[y][x] = color


def _draw_line(px, x0, y0, x1, y1, color):
    steps = int(max(abs(x1 - x0), abs(y1 - y0))) or 1
    for i in range(steps + 1):
        x = int(x0 + (x1 - x0) * i / steps)
        y = int(y0 + (y1 - y0) * i / steps)
        if 0 <= y < len(px) and 0 <= x < len(px[0]):
            px[y][x] = color


def chart_png_histogram(path, vals, bins=12):
    px = _blank_canvas()
    lo, hi = min(vals), max(vals)
    if lo == hi:
        hi = lo + 1
    width = (hi - lo) / bins
    counts = [0] * bins
    for v in vals:
        counts[min(int((v - lo) / width), bins - 1)] += 1
    cmax = max(counts) or 1
    ml, mt, pw, ph = 60, 30, 620, 360
    bw = pw / bins
    for i, c in enumerate(counts):
        bh = ph * c / cmax
        _draw_rect(px, ml + i * bw + 2, mt + ph - bh, ml + (i + 1) * bw - 2, mt + ph, (74, 126, 187))
    _draw_line(px, ml, mt + ph, ml + pw, mt + ph, (0, 0, 0))
    write_png(path, 720, 460, px)
    return {"type": "histogram_png", "bins": bins, "counts": counts}


def chart_png_scatter(path, pairs):
    px = _blank_canvas()
    xs = [p[0] for p in pairs]
    ys = [p[1] for p in pairs]
    xlo, xhi, ylo, yhi = min(xs), max(xs), min(ys), max(ys)
    if xlo == xhi:
        xhi += 1
    if ylo == yhi:
        yhi += 1
    ml, mt, pw, ph = 60, 30, 620, 360

    def X(v):
        return ml + pw * (v - xlo) / (xhi - xlo)

    def Y(v):
        return mt + ph * (yhi - v) / (yhi - ylo)

    mx, my = mean(xs), mean(ys)
    sxx = sum((x - mx) ** 2 for x in xs)
    slope = sum((x - mx) * (y - my) for x, y in pairs) / sxx if sxx else 0
    intercept = my - slope * mx
    _draw_line(px, X(xlo), Y(intercept + slope * xlo), X(xhi), Y(intercept + slope * xhi), (192, 80, 77))
    for x, y in pairs:
        _draw_rect(px, X(x) - 2, Y(y) - 2, X(x) + 2, Y(y) + 2, (74, 126, 187))
    _draw_line(px, ml, mt + ph, ml + pw, mt + ph, (0, 0, 0))
    _draw_line(px, ml, mt, ml, mt + ph, (0, 0, 0))
    write_png(path, 720, 460, px)
    return {"type": "scatter_png", "n": len(pairs), "ols_slope": r6(slope)}


def chart_png_line(path, values):
    px = _blank_canvas()
    lo, hi = min(values), max(values)
    if lo == hi:
        hi = lo + 1
    ml, mt, pw, ph = 60, 30, 620, 360

    def X(i):
        return ml + pw * i / max(1, len(values) - 1)

    def Y(v):
        return mt + ph * (hi - v) / (hi - lo)

    for i in range(len(values) - 1):
        _draw_line(px, X(i), Y(values[i]), X(i + 1), Y(values[i + 1]), (74, 126, 187))
    for i, v in enumerate(values):
        _draw_rect(px, X(i) - 2, Y(v) - 2, X(i) + 2, Y(v) + 2, (192, 80, 77))
    _draw_line(px, ml, mt + ph, ml + pw, mt + ph, (0, 0, 0))
    write_png(path, 720, 460, px)
    return {"type": "line_png", "n_periods": len(values)}


# ---------------------------------------------------------------- conclusions/report

def fmt_p(p):
    if p is None:
        return "n/a"
    return "<0.001" if p < 0.001 else f"{p:.3f}"


def dual_path_checks(rows, numeric_cols, groups_res, corr_res, reg_res):
    """Independent second-path recomputation of headline statistics.
    Each check recomputes by a different formula/path than the primary
    implementation and reports agreement within tolerance."""
    checks = []
    def add(name, primary, second, tol=1e-4):
        if primary is None or second is None:
            checks.append({"check": name, "status": "not_computable",
                           "primary": primary, "second_path": second})
            return
        agree = abs(primary - second) <= tol * max(1.0, abs(primary))
        checks.append({"check": name, "status": "agree" if agree else "DISAGREE",
                       "primary": r6(primary), "second_path": r6(second),
                       "abs_diff": r6(abs(primary - second))})
    # means/variances: two-pass (primary helpers) vs one-pass sum-of-squares
    for col in numeric_cols[:6]:
        vals = numeric_values(rows, col)
        if len(vals) < 4:
            continue
        n = len(vals)
        s1 = sum(vals)
        s2 = sum(v * v for v in vals)
        m_one = s1 / n
        var_one = (s2 - n * m_one * m_one) / (n - 1)
        add(f"mean[{col}]", mean(vals), m_one)
        add(f"variance[{col}]", variance(vals), var_one, tol=1e-3)
    # Pearson via sum-of-products identity vs primary pearson()
    for e in corr_res[:4]:
        if e.get("code"):
            continue
        pairs = []
        for r in rows:
            x, y = to_float(r.get(e["x"])), to_float(r.get(e["y"]))
            if x is not None and y is not None:
                pairs.append((x, y))
        n = len(pairs)
        if n < 4:
            continue
        sx = sum(p[0] for p in pairs)
        sy = sum(p[1] for p in pairs)
        sxy = sum(p[0] * p[1] for p in pairs)
        sxx = sum(p[0] ** 2 for p in pairs)
        syy = sum(p[1] ** 2 for p in pairs)
        den = math.sqrt(max(0.0, (n * sxx - sx * sx) * (n * syy - sy * sy)))
        r_alt = (n * sxy - sx * sy) / den if den > 0 else None
        add(f"pearson[{e['x']}~{e['y']}]", (e.get("pearson") or {}).get("r"), r_alt)
    # Welch t statistic recomputed from group summaries
    for e in groups_res.get("numeric_by_group", [])[:4]:
        t = e.get("test") or {}
        if "mean_diff" in t and t.get("t") is not None:
            groups = group_values(rows, e["group_column"], e["value_column"])
            names = sorted(g for g in groups if len(groups[g]) >= 3)
            if len(names) == 2:
                a, b = groups[names[0]], groups[names[1]]
                se = math.sqrt(variance(a) / len(a) + variance(b) / len(b))
                t_alt = (mean(a) - mean(b)) / se if se > 0 else None
                add(f"welch_t[{e['value_column']} by {e['group_column']}]",
                    t.get("t"), t_alt, tol=1e-3)
    # regression R^2 via correlation-form identity: R^2 = corr(y, yhat)^2
    if reg_res and reg_res.get("r_squared") is not None:
        target = reg_res["target"]
        preds_cols = reg_res.get("predictors") or []
        y, Xcols = [], {c: [] for c in preds_cols}
        for r in rows:
            yv = to_float(r.get(target))
            xs = [to_float(r.get(c)) for c in preds_cols]
            if yv is None or any(v is None for v in xs):
                continue
            y.append(yv)
            for c, v in zip(preds_cols, xs):
                Xcols[c].append(v)
        if len(y) > len(preds_cols) + 3 and preds_cols:
            # refit with the SELECTED model (ridge lambda included); the
            # second path differs in the R² computation (corr(y,ŷ)² vs
            # sums-of-squares), not in the fitted model
            lam = reg_res.get("selected_lambda") or 0.0
            preds, _ = _linear_fit_predict([Xcols[c] for c in preds_cols], y,
                                           [Xcols[c] for c in preds_cols], lam)
            if preds is not None:
                r_yhat = (pearson(list(zip(y, preds))) or {}).get("r")
                add("regression_r_squared[corr(y,yhat)^2]", reg_res["r_squared"],
                    (r_yhat ** 2) if r_yhat is not None else None, tol=5e-3)
    disagree = [c for c in checks if c["status"] == "DISAGREE"]
    return {"checks": checks, "n_checks": len(checks),
            "n_disagree": len(disagree),
            "verdict": "all second-path recomputations agree" if not disagree
                       else f"{len(disagree)} disagreement(s) named above; treat affected statistics as suspect"}


def ablation_baseline(raw_rows, numeric_cols, cat_cols):
    """Naive baseline on the SAME data: no cleaning policies, no assumption
    checks, unadjusted p<0.05 significance, plain OLS. Compared against the
    full pipeline to evidence the gain (rubric: 增益可验证性)."""
    base = {"group_significant_raw": [], "corr_significant_raw": [],
            "method": "naive: raw rows, default Welch t / ANOVA without assumption checks, raw p<0.05, no multiplicity correction"}
    for gcol in cat_cols[:2]:
        for vcol in numeric_cols[:6]:
            groups = group_values(raw_rows, gcol, vcol)
            groups = {g: v for g, v in groups.items() if len(v) >= 3}
            if len(groups) < 2:
                continue
            names = sorted(groups)
            if len(names) == 2:
                res = welch_t(groups[names[0]], groups[names[1]])
            else:
                res = anova_oneway([groups[g] for g in names])
            if res and res.get("p") is not None and res["p"] < 0.05:
                base["group_significant_raw"].append(f"{vcol} by {gcol}")
    for i, c1 in enumerate(numeric_cols):
        for c2 in numeric_cols[i + 1:]:
            pairs = []
            for r in raw_rows:
                x, y = to_float(r.get(c1)), to_float(r.get(c2))
                if x is not None and y is not None:
                    pairs.append((x, y))
            if len(pairs) < 4:
                continue
            pe = pearson(pairs)
            if pe and pe.get("p") is not None and pe["p"] < 0.05:
                base["corr_significant_raw"].append(f"{c1}~{c2}")
    return base


def build_conclusions(groups_res, corr_res, reg_res, describe_res,
                      classification_res=None, time_res=None, sql_queries=None):
    conclusions = []
    for gi, entry in enumerate(groups_res.get("numeric_by_group", [])):
        test = entry.get("test")
        gcol, vcol = entry["group_column"], entry["value_column"]
        if not test or test.get("p") is None:
            conclusions.append({
                "claim": f"{vcol} by {gcol}: test not computable",
                "evidence_step": "group_comparisons",
                "artifact": "artifacts/group_comparisons.json",
                "evidence_pointer": f"#/numeric_by_group/{gi}",
                "code": entry.get("code", "INSUFFICIENT_N"),
                "n_per_group": entry["n_per_group"],
                "traceability": {"source": "analysis_dataset (cleaned primary table)",
                                 "group_column": gcol, "value_column": vcol,
                                 "groups": entry["groups"],
                                 "n_total": sum(entry["n_per_group"].values()),
                                 "recompute": "test not computable under declared rules; see failure_branches.json"},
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
        adj_sig = entry.get("significant_holm_family_0.05")
        mult = {"raw_p": p, "p_holm_family": test.get("p_holm_family"),
                "significant_raw": sig, "significant_holm_family": adj_sig}
        if sig and adj_sig is False:
            verdict += " (raw p<0.05 but NOT significant after Holm family correction)"
        vh = entry.get("variance_homogeneity") or {}
        rationale = ((entry.get("decision") or {}).get("rule", "declared rule")
                     + f"; variance homogeneity (Brown-Forsythe p={vh.get('p')}, "
                       f"homogeneous={vh.get('homogeneous_at_0.05')}); "
                       f"n per group {entry['n_per_group']}"
                     + (f"; MDE (Cohen's d, 80% power) {entry.get('mde_cohens_d_80pct_power')}"
                        if entry.get("mde_cohens_d_80pct_power") is not None else ""))
        conclusions.append({
            "claim": f"{vcol} across {gcol} groups ({', '.join(entry['groups'])}): {verdict} "
                     f"({test['method']}, p={fmt_p(p)}); {eff}",
            "evidence_step": "group_comparisons",
            "artifact": "artifacts/group_comparisons.json",
            "evidence_pointer": f"#/numeric_by_group/{gi}",
            "statistic": {k: v for k, v in test.items() if k != "method"},
            "method": test["method"],
            "method_rationale": rationale,
            "multiplicity": mult,
            "n_per_group": entry["n_per_group"],
            "significant_at_0.05": sig,
            "significant_adjusted": adj_sig,
            "traceability": {"source": "analysis_dataset (cleaned primary table)",
                             "group_column": gcol, "value_column": vcol,
                             "groups": entry["groups"],
                             "n_total": sum(entry["n_per_group"].values()),
                             "recompute": "group_values(analysis_dataset.csv) -> declared test; see assumptions.json"},
            "caveat": ("absence of significance is not proof of no effect; "
                       "read the effect size and CI" if not sig else
                       "check effect size/CI for practical importance"),
        })
    for ci, entry in enumerate(corr_res):
        if entry.get("code"):
            continue
        chosen = entry["chosen"]
        res = entry[chosen]
        coef = res.get("r") if chosen == "pearson" else res.get("rho")
        conclusions.append({
            "claim": f"{entry['x']} vs {entry['y']}: {chosen} coefficient {coef} "
                     f"(95% CI {res.get('ci95')}, p={fmt_p(res.get('p'))}, n={entry['n']})"
                     + (f"; BH q={entry.get('q_bh')}" if entry.get("q_bh") is not None else ""),
            "evidence_step": "correlations",
            "artifact": "artifacts/correlations.json",
            "evidence_pointer": f"#/top/{ci}",
            "statistic": res, "method": res.get("method", chosen),
            "method_rationale": (entry.get("decision") or {}).get("rule", ""),
            "multiplicity": {"raw_p": res.get("p"), "q_bh": entry.get("q_bh"),
                             "significant_raw": entry.get("significant_raw_0.05"),
                             "significant_bh": entry.get("significant_bh_0.05")},
            "significant_at_0.05": (res.get("p") is not None and res["p"] < 0.05),
            "significant_adjusted": entry.get("significant_bh_0.05"),
            "traceability": {"source": "analysis_dataset (cleaned primary table)",
                             "x": entry["x"], "y": entry["y"], "n_pairs": entry["n"],
                             "recompute": "pairwise complete pairs from analysis_dataset.csv; Pearson and Spearman both in correlations.json"},
            "caveat": "correlation does not establish causation",
        })
    if reg_res:
        sig_terms = [t for t in reg_res["terms"] if t["term"] != "(intercept)"
                     and t.get("p") is not None and t["p"] < 0.05]
        diag = reg_res.get("diagnostics") or {}
        diag_bits = []
        vif = diag.get("vif") or {}
        high_vif = [f"{c} VIF={v}" for c, v in vif.items() if v is not None and v > 5]
        if high_vif:
            diag_bits.append("collinearity: " + ", ".join(high_vif))
        bp = diag.get("heteroscedasticity") or {}
        if bp.get("heteroscedastic_at_0.05"):
            diag_bits.append(f"heteroscedasticity detected (Breusch-Pagan p={bp.get('p')}); HC3 robust SEs reported")
        tc = (diag.get("nonlinearity") or {}).get("transform_candidate") or {}
        if tc.get("adopted"):
            diag_bits.append(f"log1p transform of {tc.get('transformed_predictors')} improves CV RMSE by {tc.get('improvement_pct')}% (adopted as sensitivity headline)")
        infl = diag.get("influence_sensitivity") or {}
        if infl.get("max_abs_shift") is not None:
            diag_bits.append(f"removing the most influential row (Cook D={infl.get('cook_d')}) shifts standardized coefficients by at most {infl.get('max_abs_shift')}")
        conclusions.append({
            "claim": f"OLS regression of {reg_res['target']} on "
                     f"{', '.join(reg_res['predictors'])}: R²={reg_res['r_squared']} "
                     f"(adj. {reg_res['adj_r_squared']}), RMSE={reg_res['rmse']}, n={reg_res['n']}; "
                     f"significant predictors at 0.05: "
                     f"{', '.join(t['term'] for t in sig_terms) if sig_terms else 'none'}"
                     + ("; diagnostics: " + "; ".join(diag_bits) if diag_bits else ""),
            "evidence_step": "regression",
            "artifact": "artifacts/regression.json",
            "evidence_pointer": "#",
            "statistic": {"r_squared": reg_res["r_squared"],
                          "adj_r_squared": reg_res["adj_r_squared"],
                          "rmse": reg_res["rmse"]},
            "method": reg_res["method"],
            "method_rationale": "OLS/ridge compared by deterministic 5-fold CV; diagnostics (VIF, Breusch-Pagan, Cook influence, HC3, nonlinearity screen) in regression.json#/diagnostics",
            "traceability": {"source": "analysis_dataset (cleaned primary table)",
                             "target": reg_res["target"], "predictors": reg_res["predictors"],
                             "n": reg_res["n"],
                             "recompute": "complete cases from analysis_dataset.csv; CV folds deterministic (i mod 5)"},
            "caveat": "coefficients are associational; check residual diagnostics in regression.json",
        })
    if classification_res:
        m = classification_res["selected_metrics"]
        top_features = ", ".join(f["feature"] for f in classification_res["feature_ranking"][:3])
        conclusions.append({
            "claim": f"Classification of {classification_res['target']} "
                     f"({', '.join(classification_res['labels'])}): selected "
                     f"{classification_res['selected_model']} by stratified 5-fold CV, "
                     f"accuracy {m['accuracy']}, balanced accuracy {m['balanced_accuracy']}, "
                     f"macro-F1 {m['macro_f1']}, n={classification_res['n']}; "
                     f"strongest separating features: {top_features}",
            "evidence_step": "classification",
            "artifact": "artifacts/classification.json",
            "evidence_pointer": "#/selected_metrics",
            "statistic": m, "method": classification_res["method"],
            "caveat": "CV performance estimates generalization within this dataset; "
                      "external validity requires new samples",
        })
    if time_res:
        for col, series in time_res.get("series", {}).items():
            conclusions.append({
                "claim": f"{col} over {time_res['date_column']}: {series['direction']} trend, "
                         f"slope {series['trend_slope_per_period']} per {time_res['period']} "
                         f"across {len(series['periods'])} periods "
                         f"({time_res['date_min']} to {time_res['date_max']})",
                "evidence_step": "time_series",
                "artifact": "artifacts/time_series.json",
                "evidence_pointer": f"#/series/{col}",
                "statistic": {"slope_per_period": series["trend_slope_per_period"],
                              "residual_sd": series["residual_sd"]},
                "method": "period aggregation + OLS trend on period means",
                "caveat": "trend on aggregated means; within-period variation is in time_series.json",
            })
    if sql_queries:
        ok = [q for q in sql_queries if "rows" in q]
        if ok:
            conclusions.append({
                "claim": f"SQLite reconciliation: {len(ok)} read-only SQL queries executed "
                         f"successfully; row counts and join match counts are recorded verbatim",
                "evidence_step": "sql_queries",
                "artifact": "artifacts/sql_queries.json",
                "evidence_pointer": "#",
                "statistic": {"queries_executed": len(ok)},
                "method": "read-only SQL (SELECT) against supplied SQLite databases",
                "caveat": "queries are reconciliation checks; inferential results come from analysis steps",
            })
    for i, c in enumerate(conclusions, 1):
        c["id"] = f"C{i:02d}"
    return conclusions


# ---------------------------------------------------------------- v5 synthesis
# Turns statistical conclusions into decision-ready evidence: an explicit
# analysis plan (plan -> execute -> verify chain), per-conclusion
# interpretation (effect magnitude in practical terms + direct answer),
# a chart<->conclusion map, and a consolidated uncertainty grading.
# All rules are declared here and recorded in the artifacts they produce.

PLAN_STAGE = {
    "inventory": "1-数据导入与字段对齐", "dictionary": "1-数据导入与字段对齐",
    "profile": "1-数据导入与字段对齐", "field_alignment": "1-数据导入与字段对齐",
    "join": "1-数据导入与字段对齐",
    "clean": "2-清洗与异常处理", "decisions": "2-清洗与异常处理",
    "describe": "3-统计分析与假设校验", "assumptions": "3-统计分析与假设校验",
    "group_comparisons": "3-统计分析与假设校验", "correlations": "3-统计分析与假设校验",
    "regression": "3-统计分析与假设校验", "classification": "3-统计分析与假设校验",
    "time_series": "3-统计分析与假设校验", "sql_queries": "3-统计分析与假设校验",
    "sensitivity": "3-统计分析与假设校验", "ablation": "3-统计分析与假设校验",
    "verification": "3-统计分析与假设校验",
    "charts": "4-可视化与图表选型",
    "conclusions": "5-报告生成与数字回填", "synthesis": "5-报告生成与数字回填",
    "task_coverage": "5-报告生成与数字回填", "report": "5-报告生成与数字回填",
    "finalize": "5-报告生成与数字回填", "self_check": "5-报告生成与数字回填",
    "failure_branches": "5-报告生成与数字回填",
}

PLAN_DEPS = {
    "inventory": [], "dictionary": ["inventory"], "profile": ["inventory", "dictionary"],
    "field_alignment": ["profile", "dictionary"], "clean": ["profile"],
    "join": ["clean", "field_alignment"], "describe": ["join"],
    "decisions": ["describe"], "assumptions": ["describe", "decisions"],
    "group_comparisons": ["assumptions"], "correlations": ["assumptions"],
    "regression": ["assumptions"], "classification": ["assumptions"],
    "time_series": ["join"], "sql_queries": ["inventory"],
    "charts": ["group_comparisons", "correlations", "regression", "classification", "time_series"],
    "conclusions": ["group_comparisons", "correlations", "regression", "classification", "time_series", "sql_queries"],
    "sensitivity": ["conclusions", "decisions"], "ablation": ["group_comparisons", "correlations"],
    "verification": ["group_comparisons", "correlations", "regression"],
    "failure_branches": ["conclusions"], "task_coverage": ["conclusions"],
    "synthesis": ["conclusions", "charts", "task_coverage", "verification", "sensitivity"],
    "report": ["synthesis"], "finalize": ["report"], "self_check": ["finalize"],
}

PLAN_CRITERIA = {
    "inventory": "every input file inventoried with SHA-256; unparseable inputs named with reason",
    "dictionary": "dictionary entries matched to columns with source lines; unmatched columns get no invented meaning",
    "profile": "every column typed with missing/distinct counts and a declared role",
    "field_alignment": "cross-table mappings scored on name/type/unit/value evidence; join keys carry confidence",
    "clean": "rows_in = rows_cleaned + excluded holds per table; every exclusion carries a reason code",
    "join": "matched/unmatched/duplicate-key counts reconcile; duplicate dimension keys disclosed",
    "describe": "numeric summaries recomputable from cleaned tables (verify headline_stats_recompute)",
    "decisions": "each decision point carries precomputed alternatives with measured headline effects",
    "assumptions": "normality/variance-homogeneity/independence/MDE measured per comparison, not assumed",
    "group_comparisons": "every comparison reports effect size + 95% CI + raw and Holm-adjusted significance",
    "correlations": "Pearson and Spearman both reported; BH q-values over all computed pairs",
    "regression": "CV-selected model with VIF/Breusch-Pagan/Cook/HC3/nonlinearity diagnostics recorded",
    "classification": "stratified-CV metrics for all candidate models; outcome columns excluded from features",
    "time_series": "period aggregation with fitted slope and residual spread; too-few-periods degrades honestly",
    "sql_queries": "read-only SELECT reconciliation executed verbatim with row counts recorded",
    "charts": "every chart spec records selection_rationale; chart_data recomputable from analysis_dataset.csv",
    "conclusions": "every conclusion binds an artifact + JSON pointer and a traceability block",
    "sensitivity": "headline conclusions recomputed under alternative policies and labeled robust/fragile",
    "ablation": "naive baseline claims contrasted claim-by-claim against the corrected pipeline",
    "verification": "headline statistics recomputed by an independent second path; disagreements named",
    "failure_branches": "every degraded/skipped branch carries code + disposition + impact",
    "task_coverage": "every extracted task ask mapped to answered/partial/not_computable with evidence",
    "synthesis": "plan complete, every statistical conclusion interpreted and graded, chart map consistent",
    "report": "report numbers backfilled from artifacts; every conclusion claim present verbatim",
    "finalize": "every output_contract field present in result.json (derived content or honest null)",
    "self_check": "independent recomputation from delivered files passes (VERIFY: PASS)",
}


def _band(value, cuts, labels):
    if value is None:
        return None
    for cut, lab in zip(cuts, labels):
        if value < cut:
            return lab
    return labels[-1]


def _d_band(d):
    return _band(abs(d) if d is not None else None, [0.2, 0.5, 0.8],
                 ["negligible (|d|<0.2)", "small (0.2≤|d|<0.5)",
                  "medium (0.5≤|d|<0.8)", "large (|d|≥0.8)"])


def _eta_band(e):
    return _band(e, [0.01, 0.06, 0.14],
                 ["negligible (<0.01)", "small (0.01–0.06)",
                  "medium (0.06–0.14)", "large (≥0.14)"])


def _r_band(r):
    return _band(abs(r) if r is not None else None, [0.1, 0.3, 0.5, 0.7],
                 ["negligible (|r|<0.1)", "weak (0.1≤|r|<0.3)", "moderate (0.3≤|r|<0.5)",
                  "strong (0.5≤|r|<0.7)", "very strong (|r|≥0.7)"])


def _r2_band(r2):
    return _band(r2, [0.1, 0.3, 0.5, 0.7],
                 ["weak (R²<0.1)", "modest (0.1≤R²<0.3)", "substantial (0.3≤R²<0.5)",
                  "strong (0.5≤R²<0.7)", "very strong (R²≥0.7)"])


def _acc_band(a):
    return _band(a, [0.6, 0.75, 0.9],
                 ["weak (<0.6)", "moderate (0.6–0.75)", "good (0.75–0.9)", "excellent (≥0.9)"])


def _pct(x):
    return f"{x * 100:.1f}%" if x is not None else "n/a"


def _interpret_group(c, describe_numeric):
    t = c.get("statistic") or {}
    tr = c.get("traceability") or {}
    vcol, gcol = tr.get("value_column"), tr.get("group_column")
    d = describe_numeric.get(vcol) or {}
    sd, rng = d.get("sd"), None
    if d.get("max") is not None and d.get("min") is not None:
        rng = d["max"] - d["min"]
    mag_bits, band = [], None
    if t.get("cohens_d") is not None:
        band = _d_band(t["cohens_d"])
        mag_bits.append(f"Cohen's d={t['cohens_d']} → {band}")
    if t.get("eta_squared") is not None:
        band = _eta_band(t["eta_squared"])
        mag_bits.append(f"eta²={t['eta_squared']}（组间解释约 {_pct(t['eta_squared'])} 的总变异）→ {band}")
    if t.get("epsilon_squared") is not None:
        band = _eta_band(t["epsilon_squared"])
        mag_bits.append(f"epsilon²={t['epsilon_squared']} → {band}")
    if t.get("rank_biserial_r") is not None:
        band = _r_band(t["rank_biserial_r"])
        mag_bits.append(f"rank-biserial r={t['rank_biserial_r']} → {band}")
    practical = ""
    if t.get("mean_diff") is not None:
        practical = f"两组均值差 {t['mean_diff']}"
        if sd:
            practical += f"，约为该变量标准差（{sd}）的 {abs(t['mean_diff']) / sd:.2f} 倍"
        if rng:
            practical += f"、全距（{r6(rng)}）的 {_pct(abs(t['mean_diff']) / rng)}"
        practical += "；CI 宽度决定该差异估计的精确程度，见 claim 中的 95% CI。"
    elif t.get("hl_median_diff") is not None:
        practical = (f"中位数差（Hodges-Lehmann）{t['hl_median_diff']}；"
                     "非参数口径下该差值对异常值不敏感，适合偏态分布的组间对照。")
    elif t.get("eta_squared") is not None or t.get("epsilon_squared") is not None:
        _ev = t.get("eta_squared") if t.get("eta_squared") is not None else t.get("epsilon_squared")
        _kind = "eta²（均值口径）" if t.get("eta_squared") is not None else "epsilon²（秩口径）"
        practical = (f"分组因素（{gcol}）按 {_kind} 解释了 {vcol} 约 {_pct(_ev)} "
                     "的变异；逐对差异见 group_comparisons.json 的 Holm 校正两两比较。")
    adj = c.get("significant_adjusted")
    if adj is True:
        answer = (f"在多重比较校正后，{vcol} 在 {gcol} 各组间存在统计学差异"
                  f"（量级：{band or '见效应量'}）；该差异的实际大小见效应量与 CI，不等同于因果效应。")
    elif c.get("significant_at_0.05"):
        answer = (f"{vcol} 在 {gcol} 各组间的差异原始 p<0.05，但经 Holm 家族校正后不显著——"
                  "按本管线的校正口径，该差异证据不足，列为待更多样本验证的线索而非结论。")
    else:
        answer = (f"未检出 {vcol} 在 {gcol} 各组间的统计学差异；这不证明组间无差异，"
                  "效应量 CI 与 MDE（见 assumptions.json）给出当前样本能分辨的最小差异。")
    return {"effect_magnitude": "; ".join(mag_bits) or "effect size in claim",
            "magnitude_band": band, "practical_meaning": practical,
            "direct_answer": answer}


def _interpret_corr(c):
    tr = c.get("traceability") or {}
    stat = c.get("statistic") or {}
    coef = stat.get("r") if stat.get("r") is not None else stat.get("rho")
    band = _r_band(coef)
    direction = "正" if (coef or 0) > 0 else ("负" if (coef or 0) < 0 else "零")
    practical = ""
    if stat.get("r") is not None and coef is not None:
        practical = (f"标准化口径下，{tr.get('x')} 每升高 1 个标准差，{tr.get('y')} 平均伴随约 "
                     f"{coef} 个标准差的同向变化（共享变异 r²≈{_pct(coef ** 2)}）；关联不构成因果证据。")
    elif coef is not None:
        practical = (f"Spearman 口径下两变量呈{direction}向单调关联（秩相关 {coef}）；"
                     "该系数对异常值与非线性单调关系稳健，但不给出线性斜率。")
    adj = c.get("significant_adjusted")
    if adj is True:
        answer = f"{tr.get('x')} 与 {tr.get('y')} 存在{direction}向关联（{band}，BH 校正后仍显著）。"
    elif c.get("significant_at_0.05"):
        answer = (f"{tr.get('x')} 与 {tr.get('y')} 的关联原始 p<0.05，但 BH 校正后不显著——"
                  "多对比较下该信号与假阳性不可区分，按未证实处理。")
    else:
        answer = f"未检出 {tr.get('x')} 与 {tr.get('y')} 的显著关联（{band}）；CI 见 claim。"
    return {"effect_magnitude": f"coefficient={coef} → {band}",
            "magnitude_band": band, "practical_meaning": practical,
            "direct_answer": answer}


def _interpret_regression(c, reg_res, describe_numeric):
    r2 = (reg_res or {}).get("r_squared")
    band = _r2_band(r2)
    target = (reg_res or {}).get("target")
    sd_y = (describe_numeric.get(target) or {}).get("sd")
    practical = f"模型在样本内解释了 {target} 约 {_pct(r2)} 的变异"
    if sd_y and (reg_res or {}).get("rmse") is not None:
        practical += (f"；模型 RMSE={(reg_res or {}).get('rmse')}，约为 {target} 标准差（{sd_y}）的 "
                      f"{_pct((reg_res or {}).get('rmse') / sd_y)}，即典型拟合误差约为该比例的自然波动"
                      "（样本外误差以 regression.json 的 CV RMSE 为准）")
    practical += "。"
    # standardized importance: |coef| * sd_x / sd_y
    importance = []
    for t in (reg_res or {}).get("terms", []):
        if t["term"] == "(intercept)" or t.get("coef") is None:
            continue
        sd_x = (describe_numeric.get(t["term"]) or {}).get("sd")
        if sd_x and sd_y:
            importance.append((abs(t["coef"] * sd_x / sd_y), t["term"], t["coef"],
                               t.get("p")))
    importance.sort(reverse=True)
    top_txt = ""
    if importance:
        top_txt = "；标准化重要性排序（|β·sd_x/sd_y|）：" + "、".join(
            f"{name}（{r6(v)}）" for v, name, _cf, _p in importance[:4])
    diag = (reg_res or {}).get("diagnostics") or {}
    caveats = []
    vif = diag.get("vif") or {}
    severe = [k for k, v in vif.items() if v is not None and v > 10]
    if severe:
        caveats.append(f"{', '.join(severe)} 严重共线（VIF>10），其单独系数不可靠，应看联合效应或岭回归口径")
    if (diag.get("heteroscedasticity") or {}).get("heteroscedastic_at_0.05"):
        caveats.append("存在异方差，显著性判断以 HC3 稳健 SE 为准")
    tc = (diag.get("nonlinearity") or {}).get("transform_candidate") or {}
    if tc.get("adopted"):
        caveats.append(f"{tc.get('transformed_predictors')} 的 log1p 变换使 CV RMSE 改善 {tc.get('improvement_pct')}%，线性口径低估了该变量的边际效应形态")
    answer = (f"{target} 可由 {', '.join((reg_res or {}).get('predictors') or [])} 以 {band} 的强度建模"
              f"（R²={r2}）{top_txt}。系数为关联性估计，不构成因果结论"
              + (("；诊断保留：" + "；".join(caveats)) if caveats else "。"))
    return {"effect_magnitude": f"R²={r2} → {band}", "magnitude_band": band,
            "practical_meaning": practical, "direct_answer": answer,
            "predictor_importance_standardized": [
                {"predictor": name, "standardized_abs": r6(v), "coef": cf, "p": p}
                for v, name, cf, p in importance]}


def _interpret_classification(c, classification_res):
    m = (classification_res or {}).get("selected_metrics") or {}
    ba = m.get("balanced_accuracy")
    band = _acc_band(ba)
    top = [f["feature"] for f in (classification_res or {}).get("feature_ranking", [])[:3]]
    practical = (f"分层 5 折 CV 下平衡准确率 {ba}（{band}）；"
                 f"区分 {(classification_res or {}).get('target')} 的最强特征为 {', '.join(top)}，"
                 "其余特征的边际区分力见 classification.json 的 ANOVA-F 排序。")
    answer = (f"{(classification_res or {}).get('target')} 可由所测特征以 {band} 的水平分类"
              f"（{(classification_res or {}).get('selected_model')}，CV 口径）；"
              "该性能为同数据分布内的泛化估计，外推到新样本需独立验证。")
    return {"effect_magnitude": f"balanced_accuracy={ba} → {band}",
            "magnitude_band": band, "practical_meaning": practical,
            "direct_answer": answer}


def _interpret_time(c, describe_numeric):
    stat = c.get("statistic") or {}
    slope = stat.get("slope_per_period")
    col = (c.get("claim") or "").split(" over ")[0]
    d = describe_numeric.get(col) or {}
    practical = f"每周期平均变化 {slope}"
    if d.get("mean"):
        practical += f"，约为该变量均值（{d['mean']}）的 {_pct(abs(slope) / abs(d['mean']))}/周期"
    practical += "；趋势在周期聚合均值上拟合，周期内波动见 time_series.json。"
    return {"effect_magnitude": f"slope/period={slope}", "magnitude_band": None,
            "practical_meaning": practical,
            "direct_answer": f"{col} 呈{(c.get('claim') or '').split(': ')[-1].split(' trend')[0] if ': ' in (c.get('claim') or '') else ''}趋势（斜率 {slope}/周期，聚合口径）。"}


def _grade_conclusion(c, verification, assumptions):
    """Declared grading rules; returns (grade, factors, what_would_change)."""
    step = c.get("evidence_step")
    factors = []
    if c.get("code") or "not computable" in (c.get("claim") or ""):
        return "not_computable", ["test not computable under declared rules"], \
            "补齐样本量/变异后重跑即可重新判定（见 failure_branches.json 的处置）"
    sens = c.get("sensitivity") or {}
    robust = sens.get("robust")
    dual_ok = (verification or {}).get("n_disagree", 0) == 0
    indep_warn = bool(((assumptions or {}).get("independence") or {})
                      .get("repeated_measure_candidates"))
    if step in ("group_comparisons", "correlations"):
        adj, raw = c.get("significant_adjusted"), c.get("significant_at_0.05")
        factors.append(f"adjusted_significant={adj}")
        factors.append(f"raw_significant={raw}")
        if robust is not None:
            factors.append(f"sensitivity_robust={robust}")
        factors.append(f"dual_path_agree={dual_ok}")
        if step == "group_comparisons" and indep_warn:
            factors.append("independence_warning=repeated_keys_present")
        if adj is True and robust is not False and dual_ok:
            grade = "strong"
            change = "在备选清洗策略下校正显著性翻转（sensitivity.json）或双路径复算不一致时降级"
        elif adj is True:
            grade = "moderate"
            change = "消除脆弱来源（策略翻转/复算分歧/独立性问题）后可升 strong"
        elif raw is True:
            grade = "weak"
            change = "原始显著但校正后不显著；增加样本使校正 p<0.05 时可升 moderate/strong"
        else:
            grade = "weak"
            change = "当前样本未检出；CI 与 MDE 给出可分辨下限，样本量增大后可重新判定"
        if grade == "strong" and step == "group_comparisons" and indep_warn:
            grade = "moderate"
            change = "存在重复标识（重复测量候选）；按聚类/配对结构重分析且结论不变时可升 strong"
        return grade, factors, change
    if step == "regression":
        r2 = (c.get("statistic") or {}).get("r_squared") or 0
        factors.append(f"R²={r2}")
        factors.append(f"dual_path_agree={dual_ok}")
        grade = "strong" if r2 >= 0.7 else ("moderate" if r2 >= 0.4 else "weak")
        if not dual_ok and grade == "strong":
            grade = "moderate"
        return grade, factors, "外部验证集上 R² 保持同档且诊断无严重共线/异方差翻转时可升档；样本外衰减则降档"
    if step == "classification":
        ba = (c.get("statistic") or {}).get("balanced_accuracy") or 0
        factors.append(f"balanced_accuracy={ba} (stratified CV)")
        grade = "strong" if ba >= 0.9 else ("moderate" if ba >= 0.75 else "weak")
        return grade, factors, "独立新样本验证达到同档平衡准确率时可升档；分布漂移下衰减则降档"
    if step == "time_series":
        return "moderate", ["trend fitted on period-aggregated means"], \
            "更长的时间跨度与逐点（非聚合）建模一致时可升档"
    if step == "sql_queries":
        return "moderate", ["reconciliation queries executed verbatim"], \
            "与外部账目对账一致时可升 strong"
    return "weak", ["no grading rule for this evidence step"], "补充可核查证据后重新分级"


def _chart_supports(spec, c):
    """Return 'direct' (chart evidences the conclusion's statistic),
    'context' (distribution background for the same variables), or None."""
    step = c.get("evidence_step")
    tr = c.get("traceability") or {}
    t = spec.get("type")
    if step == "group_comparisons":
        if spec.get("group_column") == tr.get("group_column") and \
                spec.get("value_column") == tr.get("value_column"):
            return "direct"
        return "context" if (t == "histogram" and spec.get("column") == tr.get("value_column")) else None
    if step == "correlations":
        pair = {tr.get("x"), tr.get("y")}
        if t == "scatter" and {spec.get("x"), spec.get("y")} == pair:
            return "direct"
        if t == "correlation_heatmap" and pair <= set(spec.get("columns") or []):
            return "direct"
        return "context" if (t == "histogram" and spec.get("column") in pair) else None
    if step == "regression":
        if t == "residuals_vs_fitted" and spec.get("target") == tr.get("target"):
            return "direct"
        if t == "scatter" and spec.get("y") == tr.get("target"):
            return "direct"
        return "context" if t == "correlation_heatmap" else None
    if step == "classification":
        if t == "class_scatter":
            return "direct"
        if spec.get("group_column") is not None and t in ("boxplot", "errorbar_mean_ci95"):
            return "context"
        return None
    if step == "time_series":
        col = (c.get("claim") or "").split(" over ")[0]
        return "direct" if (t == "line" and spec.get("column") == col) else None
    return None


def build_synthesis(case_id, steps, lineage, conclusions, charts, task_coverage,
                    verification, sensitivity, assumptions, reg_res,
                    classification_res, describe_primary, accounting,
                    primary_table, decisions_input):
    """Enrich conclusions in place; return (plan, chart_map, uncertainty,
    headline_answers). Deterministic: no timestamps, sorted where order
    is not semantic."""
    describe_numeric = (describe_primary or {}).get("numeric", {})
    # --- interpretation + grading + chart links per conclusion
    for c in conclusions:
        step = c.get("evidence_step")
        if step == "group_comparisons" and not c.get("code"):
            c["interpretation"] = _interpret_group(c, describe_numeric)
        elif step == "correlations":
            c["interpretation"] = _interpret_corr(c)
        elif step == "regression":
            c["interpretation"] = _interpret_regression(c, reg_res, describe_numeric)
        elif step == "classification":
            c["interpretation"] = _interpret_classification(c, classification_res)
        elif step == "time_series":
            c["interpretation"] = _interpret_time(c, describe_numeric)
        elif step == "sql_queries":
            c["interpretation"] = {
                "effect_magnitude": "reconciliation (no effect size)",
                "magnitude_band": None,
                "practical_meaning": "只读 SQL 的行数/连接匹配计数与表级账目互证，证明数据库口径与连接结果一致；推断结论来自统计步骤。",
                "direct_answer": "数据库对账查询已按原文执行，结果逐字记录于 sql_queries.json。"}
        else:
            c["interpretation"] = {
                "effect_magnitude": "not computable", "magnitude_band": None,
                "practical_meaning": "该比较在声明规则下不可计算（样本量或变异不足）；n 与原因见结论与 failure_branches.json。",
                "direct_answer": "当前数据不足以判定该比较，已按不可计算如实报告，未作显著性断言。"}
        grade, factors, change = _grade_conclusion(c, verification, assumptions)
        c["strength_grade"] = grade
        c["grade_factors"] = factors
        c["what_would_change"] = change
    # --- chart <-> conclusion map
    chart_entries, concl_charts, concl_context = [], {}, {}
    for ch in charts:
        spec = ch.get("spec") or {}
        supports, context_for = [], []
        for c in conclusions:
            kind = _chart_supports(spec, c)
            if kind == "direct":
                supports.append(c["id"])
            elif kind == "context":
                context_for.append(c["id"])
        chart_entries.append({
            "file": ch.get("file"), "preview_png": ch.get("preview_png"),
            "type": spec.get("type"), "spec": spec,
            "supports_conclusions": supports,
            "context_for_conclusions": context_for,
            "role": "supporting" if supports else ("context" if context_for else "exploratory"),
            "data_pointer": f"artifacts/chart_data.json#/{os.path.basename(ch.get('file') or '')}",
            "consistency": "chart_data generated from analysis_dataset.csv in the same run; "
                           "verify recomputes error-bar means from the delivered dataset",
        })
        for cid in supports:
            concl_charts.setdefault(cid, []).append(ch.get("file"))
        for cid in context_for:
            concl_context.setdefault(cid, []).append(ch.get("file"))
    for c in conclusions:
        files = concl_charts.get(c["id"], [])
        c["supporting_charts"] = files
        c["context_charts"] = concl_context.get(c["id"], [])
        if not files:
            c["no_chart_reason"] = ("SQL 对账结论以查询结果表为证据，无图表对应"
                                    if c.get("evidence_step") == "sql_queries" else
                                    "无直接支撑图表（同变量分布图见 context_charts）；结论证据为统计产物 JSON（见 evidence_pointer）"
                                    if c["context_charts"] else
                                    "无同变量图表产物；结论证据为统计产物 JSON（见 evidence_pointer）")
    chart_map = {
        "charts": chart_entries,
        "conclusions": [{"id": c["id"], "supporting_charts": c["supporting_charts"],
                         "context_charts": c.get("context_charts", []),
                         "no_chart_reason": c.get("no_chart_reason")}
                        for c in conclusions],
        "coverage": {
            "charts_total": len(chart_entries),
            "charts_supporting": sum(1 for e in chart_entries if e["role"] == "supporting"),
            "charts_context": sum(1 for e in chart_entries if e["role"] == "context"),
            "charts_exploratory": sum(1 for e in chart_entries if e["role"] == "exploratory"),
            "conclusions_with_charts": sum(1 for c in conclusions if c["supporting_charts"]),
            "conclusions_total": len(conclusions),
        },
        "rule": "direct support: chart spec variables match the conclusion's statistic "
                "(group/value boxplot or errorbar, x/y scatter, heatmap pair, residual target, "
                "class scatter, time line); context: same-variable distribution charts "
                "(histograms) that ground the statistic without evidencing it directly",
    }
    # --- uncertainty summary
    grades = ["strong", "moderate", "weak", "not_computable"]
    counts = {g: sum(1 for c in conclusions if c.get("strength_grade") == g) for g in grades}
    uncertainty = {
        "grading_rules": {
            "strong": "校正后显著（或 R²≥0.7 / 平衡准确率≥0.9）且敏感性稳健、双路径复算一致、无独立性警告",
            "moderate": "校正后显著但存在脆弱来源，或中等强度模型/描述性趋势/对账结论",
            "weak": "原始显著但校正后不显著，或未检出，或弱模型——证据不足以支撑断言",
            "not_computable": "声明规则下不可计算（样本量/变异不足），如实报告而非断言",
        },
        "counts": counts,
        "conclusions": [{"id": c["id"], "grade": c.get("strength_grade"),
                         "factors": c.get("grade_factors"),
                         "what_would_change": c.get("what_would_change"),
                         "claim": c.get("claim")} for c in conclusions],
        "global_factors": {
            "dual_path_disagreements": (verification or {}).get("n_disagree"),
            "fragile_conclusions": (sensitivity or {}).get("fragile_conclusions"),
            "independence_warnings": ((assumptions or {}).get("independence") or {})
                                     .get("repeated_measure_candidates"),
        },
    }
    # --- headline answers (direct answer per task ask)
    by_id = {c["id"]: c for c in conclusions}
    def _ask_relevance(ask_text, c):
        """Rank evidence conclusions by ask intent + named variables."""
        low = (ask_text or "").lower()
        tr = c.get("traceability") or {}
        vars_ = [tr.get(k) for k in ("value_column", "group_column", "x", "y", "target")]
        vars_ += list(tr.get("predictors") or [])
        score = sum(1 for v in vars_ if v and str(v).lower() in low)
        intent = {
            "regression": r"回归|预测|regression|predict|model|模型",
            "classification": r"分类|classif|label|species|物种",
            "correlations": r"相关|correlation|关系",
            "group_comparisons": r"比较|差异|组间|compare|difference|group",
            "time_series": r"趋势|时间|trend|time",
        }
        pat = intent.get(c.get("evidence_step"))
        if pat and re.search(pat, low):
            score += 5
        return score
    headline = []
    for item in task_coverage:
        ev_ids = [e for e in item.get("evidence", []) if e in by_id]
        # artifact-only evidence (regression/classification) still maps to
        # its conclusion so the direct answer quotes the real result
        ev_set = set(item.get("evidence", []))
        if "artifacts/regression.json" in ev_set:
            ev_ids += [c["id"] for c in conclusions if c.get("evidence_step") == "regression"]
        if "artifacts/classification.json" in ev_set:
            ev_ids += [c["id"] for c in conclusions if c.get("evidence_step") == "classification"]
        ev_ids = sorted(set(ev_ids),
                        key=lambda i: (-_ask_relevance(item.get("ask"), by_id[i]), i))
        if ev_ids:
            # one best conclusion per evidence step, steps ordered by where
            # their intent first appears in the ask text
            low_ask = (item.get("ask") or "").lower()
            intent_pat = {
                "regression": r"回归|预测|regression|predict|model|模型",
                "classification": r"分类|classif|label|species|物种",
                "correlations": r"相关|correlation|关系",
                "group_comparisons": r"比较|差异|组间|compare|difference|group",
                "time_series": r"趋势|时间|trend|time",
            }
            def _step_pos(step):
                m = re.search(intent_pat.get(step, r"$^"), low_ask)
                return m.start() if m else 10 ** 6
            best_per_step = {}
            for i in ev_ids:
                st = by_id[i].get("evidence_step")
                if st not in best_per_step:
                    best_per_step[st] = i
            chosen = sorted(best_per_step.values(),
                            key=lambda i: (_step_pos(by_id[i].get("evidence_step")), i))[:3]
            answer = " ".join(by_id[i]["interpretation"]["direct_answer"] for i in chosen)
            extra = [by_id[i]["claim"] for i in chosen]
            answer += "（数值依据：" + "；".join(extra) + "）"
        elif any("anomalies" in e or "analysis_dataset" in e for e in item.get("evidence", [])):
            bits = []
            for tname, acc in sorted((accounting or {}).items()):
                bits.append(f"表 {tname}：{acc.get('conservation')}，排除 {acc.get('excluded_by_code') or '无'}，"
                            f"IQR 异常标记 {acc.get('outlier_flags', 0)} 个（保留不删）")
            answer = "清洗按声明规则执行且守恒对账成立：" + "；".join(bits) + "。逐步账目见 anomalies.json 与报告第 2 节。"
        elif any(e.startswith("artifacts/charts") for e in item.get("evidence", [])):
            types = sorted({(ch.get("spec") or {}).get("type") for ch in charts})
            answer = (f"已生成 {len(charts)} 张与统计产物同源的图表（{', '.join(t for t in types if t)}），"
                      "每张图的选择理由与所支撑的结论见 chart_conclusion_map.json；图形数值可由 chart_data.json 回算。")
        elif "report.md" in item.get("evidence", []):
            answer = "完整报告见 report.md：任务问题逐条回答、分析计划与逐步证据、结论解读与强度分级、图表对应与复现说明均在其中，数字全部由产物回填。"
        elif item.get("status") == "not_computable":
            answer = "该问题在当前材料下不可计算，原因与缺口已如实记录（见任务覆盖对账），未作推测性回答。"
        else:
            answer = "该问题已部分回答：现有证据见任务覆盖对账所列产物；未覆盖部分的原因（不可计算或证据不足）已在对账中标明。"
        headline.append({"ask": item.get("ask"), "status": item.get("status"),
                         "answer": answer, "evidence": item.get("evidence", [])})
    # --- analysis plan (plan -> execute -> verify)
    executed = {s["id"]: s for s in steps}
    planned_ids = list(executed.keys())
    for extra in ("synthesis", "report", "finalize", "self_check"):
        if extra not in planned_ids:
            planned_ids.append(extra)
    plan_steps = []
    for i, sid in enumerate(planned_ids, 1):
        rec = executed.get(sid) or {}
        purpose, method, effect = STEP_META.get(sid, (sid, "scripted step", "feeds later steps"))
        plan_steps.append({
            "order": i, "step": sid, "stage": PLAN_STAGE.get(sid, "5-报告生成与数字回填"),
            "purpose": purpose, "method": method, "effect_on_next": effect,
            "depends_on": [d for d in PLAN_DEPS.get(sid, []) if d in planned_ids],
            "completion_criteria": PLAN_CRITERIA.get(sid, "step completes or degrades with a reason code"),
            "status": rec.get("status", "planned"),
            "outputs": rec.get("outputs", []),
            "key_results": rec.get("key_results", {}),
        })
    stages = {}
    for ps in plan_steps:
        stages.setdefault(ps["stage"], []).append(ps["step"])
    plan = {
        "case_id": case_id,
        "objective": "把原始科研表格推进为可复核的分析报告：导入与字段对齐 → 清洗 → 统计分析与假设校验 → 可视化 → 报告与验证",
        "task_asks": [h["ask"] for h in headline],
        "stages": [{"stage": k, "steps": v} for k, v in sorted(stages.items())],
        "steps": plan_steps,
        "completion_standard": "全部步骤 passed（或降级带 reason code 且影响已声明）、verify 独立复算 PASS、"
                               "每条任务问题有 answered/partial/not_computable 对账、每条结论可回溯到产物与源数据",
        "automation": {
            "commands_required": 1,
            "entry_command": "python3 /skills/weekly-skill/scripts/analysis_agent.py bootstrap "
                             "--case /input/case.json --input-dir /input --out /app/output --work /app/work",
            "manual_interventions_required": 0,
            "optional_overrides": "options/decide 复核五个决策点（备选效果已预计算），不覆盖时按声明默认执行",
            "steps_total": len(plan_steps),
            "artifacts_total": len(lineage),
            "selected_decisions": decisions_input,
        },
        "checkpoint_semantics": "每步产物落盘后才进入下一步；失败步以 reason code 降级并继续链条，"
                                "partial 交付保留已完成步的全部证据，修复后重跑 bootstrap 即可恢复全链",
        "primary_table": primary_table,
    }
    return plan, chart_map, uncertainty, headline


def write_report(path, ctx):
    L = []
    L.append(f"# 数据分析报告 — case {ctx['case_id']}")
    L.append("")
    L.append("## 0. 任务问题逐条回答（直接答案）")
    for h in ctx.get("headline_answers", []):
        L.append(f"- **[{h.get('status')}] {h.get('ask')}**")
        L.append(f"  - 回答：{h.get('answer')}")
        L.append(f"  - 证据：{', '.join(h.get('evidence') or []) or '—'}")
    if not ctx.get("headline_answers"):
        L.append("- 未抽取到显式任务问题；结论见第 7 节，覆盖对账见第 5 节。")
    unc0 = ctx.get("uncertainty_summary") or {}
    if unc0.get("counts"):
        L.append(f"- 结论强度总览：{json.dumps(unc0['counts'], ensure_ascii=False)}"
                 "（分级规则与逐条依据见第 11.1 节与 uncertainty_summary.json）。")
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
    L.append("## 4. 分析链（逐步证据与对下一步的影响）")
    plan = ctx.get("analysis_plan") or {}
    if plan:
        L.append(f"分析计划（plan → execute → verify）：目标——{plan.get('objective', '')}")
        auto = plan.get("automation") or {}
        L.append(f"- 完成标准：{plan.get('completion_standard', '')}")
        L.append(f"- 自动化：一条命令完成全链（{auto.get('entry_command', '')}），"
                 f"必需人工干预 {auto.get('manual_interventions_required')} 次；"
                 f"{auto.get('optional_overrides', '')}。检查点语义：{plan.get('checkpoint_semantics', '')}")
        for ps in plan.get("steps", []):
            L.append(f"- 计划步骤 {ps['order']}. **{ps['step']}**（{ps['stage']}，状态 {ps['status']}）："
                     f"目的：{ps['purpose']}；依赖：{', '.join(ps['depends_on']) or '无'}；"
                     f"完成判据：{ps['completion_criteria']}；产物：{', '.join(ps.get('outputs') or []) or '—'}")
        L.append("")
        L.append("实际执行链（与计划逐步对照，key_results 为实测值）：")
    for s in ctx.get("analysis_chain", []):
        key = json.dumps(s.get("key_results", {}), ensure_ascii=False)
        L.append(f"- **{s['step']}**（{s['status']}）：目的：{s['purpose']}；方法：{s['method']}；"
                 f"关键结果：{key}；对下一步的影响：{s['effect_on_next']}；产物：{', '.join(s.get('outputs', [])) or '—'}")
    L.append("")
    L.append("## 5. 任务覆盖对账")
    for item in ctx.get("task_coverage", []):
        ev = ", ".join(item.get("evidence", [])) or "—"
        L.append(f"- [{item['status']}] {item['ask']}（证据：{ev}）")
    if not ctx.get("task_coverage"):
        L.append("- 未从任务文本抽取到显式子问题；全链产物见分析链。")
    L.append("")
    L.append("## 6. 决策点（已预计算备选与当前选择）")
    for d in ctx.get("decision_points", []):
        alts = "; ".join(f"{a['id']}: {json.dumps(a.get('effect', {}), ensure_ascii=False)}"
                         for a in d.get("alternatives", []))
        L.append(f"- **{d['id']}** 当前选择 `{d['selected']}`（{d['selection_basis']}）；备选效果：{alts}")
    L.append("")
    L.append("## 7. 组间比较、相关与模型结论")
    for c in ctx["conclusions"]:
        L.append(f"- [{c.get('id', '')}] {c['claim']}（证据：{c.get('artifact', c.get('evidence_step'))} "
                 f"{c.get('evidence_pointer', '')}）")
        interp = c.get("interpretation") or {}
        if interp:
            L.append(f"  - 解读：效应量级 {interp.get('effect_magnitude', '')}；"
                     f"实际含义：{interp.get('practical_meaning', '')}")
            L.append(f"  - 直接回答：{interp.get('direct_answer', '')}")
        L.append(f"  - 结论强度：{c.get('strength_grade', '未分级')}"
                 f"（依据：{'; '.join(c.get('grade_factors') or [])}）；"
                 f"何种新证据会改变等级：{c.get('what_would_change', '')}")
        sup = c.get("supporting_charts") or []
        if sup:
            L.append(f"  - 支撑图表：{', '.join(sup)}")
        elif c.get("no_chart_reason"):
            L.append(f"  - 支撑图表：无（{c['no_chart_reason']}）")
        ctx_ch = c.get("context_charts") or []
        if ctx_ch:
            L.append(f"  - 分布背景图：{', '.join(ctx_ch)}")
    if not ctx["conclusions"]:
        L.append("- 无可计算的比较/相关结论（见异常说明）。")
    L.append("")
    L.append("## 8. 图表清单（与统计产物同源）")
    for ch in ctx["charts"]:
        L.append(f"- `{ch['file']}`：{ch['spec']['type']}，数据见 chart_data，"
                 f"规格 {json.dumps(ch['spec'], ensure_ascii=False)}")
    if not ctx["charts"]:
        L.append("- 无图表产物。")
    L.append("")
    L.append("## 8.1 图表—结论对应（图形与结论同源核查）")
    cmap = ctx.get("chart_conclusion_map") or {}
    if cmap:
        cov = cmap.get("coverage") or {}
        L.append(f"- 对应规则：{cmap.get('rule', '')}")
        L.append(f"- 覆盖：图表 {cov.get('charts_total')} 张（直接支撑结论 {cov.get('charts_supporting')} 张、"
                 f"分布背景 {cov.get('charts_context')} 张、探索性 {cov.get('charts_exploratory')} 张）；"
                 f"有直接支撑图表的结论 {cov.get('conclusions_with_charts')}/{cov.get('conclusions_total')} 条。")
        for e in cmap.get("charts", []):
            sup = ", ".join(e.get("supports_conclusions") or []) or "—"
            ctx_for = ", ".join(e.get("context_for_conclusions") or []) or "—"
            L.append(f"- `{e.get('file')}`（{e.get('type')}，{e.get('role')}）：直接支撑结论 {sup}；"
                     f"分布背景对应 {ctx_for}；"
                     f"选型理由：{(e.get('spec') or {}).get('selection_rationale', '')}；"
                     f"数据指针：{e.get('data_pointer')}；一致性：{e.get('consistency', '')}")
        for ce in cmap.get("conclusions", []):
            if not ce.get("supporting_charts"):
                L.append(f"- 结论 {ce.get('id')} 无支撑图表：{ce.get('no_chart_reason')}")
    else:
        L.append("- 图表对应产物见 chart_conclusion_map.json。")
    L.append("")
    L.append("## 9. 方法选择依据")
    for d in ctx["decisions"]:
        L.append(f"- {d.get('comparison') or d.get('step')}: "
                 f"{(d.get('decision') or {}).get('rule', d.get('decision'))}")
    L.append("")
    L.append("## 10. 统计前提核查与多重比较校正")
    asm = ctx.get("assumptions") or {}
    if asm:
        L.append(f"- 方法选择规则：{asm.get('method_selection_rule', '')}")
        mp = asm.get("multiplicity_policy") or {}
        L.append(f"- 多重比较：组间比较 {mp.get('group_comparisons', '')}；相关 {mp.get('correlations', '')}；回归 {mp.get('regression_terms', '')}。")
        indep = (asm.get("independence") or {}).get("repeated_measure_candidates") or []
        if indep:
            for c in indep:
                L.append(f"- ⚠️ 独立性警告：列 `{c['column']}` 有 {c['repeated_keys']} 个重复标识（最多重复 {c['max_repeats']} 次），行间可能非独立（重复测量）；组间检验按独立样本解释时须带此保留。")
        else:
            L.append("- 独立性：未检出重复标识行（无重复测量候选）。")
        nonnormal = [c for c, v in (asm.get("normality_by_column") or {}).items()
                     if v.get("approx_normal_heuristic") is False]
        L.append(f"- 正态性启发未通过的列：{', '.join(nonnormal) if nonnormal else '无'}（逐列 JB/偏度/峰度见 assumptions.json）。")
    else:
        L.append("- 前提核查产物见 assumptions.json。")
    L.append("")
    L.append("## 11. 回归诊断与结论稳健性")
    reg = ctx.get("regression") or {}
    diag = reg.get("diagnostics") or {}
    if diag:
        vif = diag.get("vif") or {}
        L.append(f"- VIF：{json.dumps(vif, ensure_ascii=False)}（>5 中度共线、>10 严重）。")
        bp = diag.get("heteroscedasticity") or {}
        L.append(f"- 异方差：Breusch-Pagan LM={bp.get('lm')}，p={bp.get('p')}，异方差={bp.get('heteroscedastic_at_0.05')}；HC3 稳健 SE 与经典 SE 对照见 regression.json（显著性翻转项已标记）。")
        infl = diag.get("influence") or {}
        L.append(f"- 影响点：Cook D 超过 4/n 阈值的行 {infl.get('n_above_threshold')} 个（前五见 regression.json）；剔除最具影响行后标准化系数最大位移 {(diag.get('influence_sensitivity') or {}).get('max_abs_shift')}。")
        tc = (diag.get("nonlinearity") or {}).get("transform_candidate") or {}
        if tc:
            L.append(f"- 非线性筛查：log1p 变换 {tc.get('transformed_predictors')} 的 CV RMSE {tc.get('cv_rmse_log')} vs 线性 {tc.get('cv_rmse_linear')}（改善 {tc.get('improvement_pct')}%，采纳={tc.get('adopted')}，规则：{tc.get('adopt_rule')}）。")
    else:
        L.append("- 无回归诊断（回归未运行，原因见异常分支）。")
    sens = ctx.get("sensitivity") or {}
    if sens:
        L.append(f"- 结论稳健性：{sens.get('verdict', '')}（场景 {sorted((sens.get('scenarios') or {}).keys())}，逐条翻转表见 sensitivity.json）。")
    ver = ctx.get("verification") or {}
    if ver:
        L.append(f"- 双路径复算：{ver.get('n_checks')} 项标题统计量经异公式独立重算，{ver.get('verdict', '')}（明细见 verification.json）。")
    abl = ctx.get("ablation") or {}
    if abl:
        L.append(f"- 消融对照（朴素基线 vs 完整管线）：基线多报的组间结论 {abl.get('baseline_only_group_claims')}；基线多报的相关结论 {abl.get('baseline_only_corr_claims')}。{abl.get('interpretation', '')}")
    L.append("")
    L.append("## 11.1 不确定性汇总与结论强度分级")
    unc = ctx.get("uncertainty_summary") or {}
    if unc:
        for g, rule in (unc.get("grading_rules") or {}).items():
            L.append(f"- 分级规则 {g}：{rule}")
        L.append(f"- 分级计数：{json.dumps(unc.get('counts') or {}, ensure_ascii=False)}")
        gf = unc.get("global_factors") or {}
        L.append(f"- 全局不确定性因子：双路径复算不一致 {gf.get('dual_path_disagreements')} 项；"
                 f"策略脆弱结论 {gf.get('fragile_conclusions')}；"
                 f"独立性警告 {json.dumps(gf.get('independence_warnings'), ensure_ascii=False)}。")
        for ce in unc.get("conclusions", []):
            L.append(f"- [{ce.get('id')}] 强度 {ce.get('grade')}：依据 {'; '.join(ce.get('factors') or [])}；"
                     f"改变条件：{ce.get('what_would_change')}")
    else:
        L.append("- 不确定性汇总见 uncertainty_summary.json。")
    L.append("")
    L.append("## 12. 异常分支处置记录")
    for b in ctx.get("failure_branches") or []:
        L.append(f"- [{b.get('code', '')}] {b.get('step', '')} {b.get('comparison') or b.get('pair') or ''}：{b.get('disposition', '')}；影响：{b.get('impact', '')}")
    if not ctx.get("failure_branches"):
        L.append("- 无失败/降级分支。")
    L.append("")
    L.append("## 13. 异常、限制与不确定性")
    for note in ctx["limitations"]:
        L.append(f"- {note}")
    L.append("")
    L.append("## 14. 复现说明")
    L.append("- 每一步的输入/方法/输出/校验见 `step_ledger.json`；分析计划（依赖与完成判据）见 "
             "`artifacts/analysis_plan.json`；图表—结论对应见 `artifacts/chart_conclusion_map.json`；"
             "不确定性分级见 `artifacts/uncertainty_summary.json`；任务问题逐条回答见 "
             "`artifacts/headline_answers.json`；产物血缘见 `lineage.json`；"
             "运行日志见 `run_log.json`；自检结果见 `self_check.json`（verify 子命令可独立复核）。")
    L.append("- 本报告所有数字均由脚本从产物文件回填，与 `artifacts/` 下 JSON/CSV 同源。")
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(L) + "\n")


# ---------------------------------------------------------------- contract fill

ALIASES = {
    "analysis_summary": ["summary", "overview", "analysis_result", "result_summary",
                         "分析摘要", "摘要", "分析结果", "结果摘要", "总体结果"],
    "results": ["findings", "analysis_results", "outcome", "outcomes", "结果", "发现", "分析发现"],
    "conclusions": ["conclusion", "findings_summary", "结论", "分析结论", "主要结论"],
    "statistics": ["stats", "statistical_results", "descriptive_statistics", "summary_statistics",
                   "统计结果", "描述统计", "统计", "统计分析"],
    "group_comparisons": ["comparisons", "group_differences", "tests", "hypothesis_tests",
                          "组间比较", "分组比较", "假设检验", "差异分析"],
    "correlations": ["correlation", "correlation_results", "相关分析", "相关性", "相关结果"],
    "regression": ["regression_results", "model", "model_results", "回归结果", "模型结果", "预测模型"],
    "classification": ["classification_results", "classifier", "分类结果", "分类模型", "分类"],
    "time_series": ["trend", "trend_analysis", "时间序列", "趋势分析", "趋势"],
    "charts": ["visualizations", "visualisations", "figures", "plots", "chart",
               "图表", "可视化", "图形", "图", "可视化结果"],
    "cleaned_data": ["clean_data", "cleaned_table", "cleaned_dataset", "processed_data",
                     "清洗数据", "清洗表", "清洗结果", "处理后数据", "分析数据集"],
    "report": ["analysis_report", "final_report", "报告", "分析报告", "最终报告"],
    "quality_checks": ["quality", "checks", "validation", "qc", "self_check", "verification",
                       "质量检查", "质检", "自检", "验证结果", "质量"],
    "anomalies": ["exceptions", "anomaly", "issues", "abnormalities", "limitations_and_anomalies",
                  "异常说明", "异常", "异常处理", "问题说明"],
    "methods": ["method", "methodology", "approach", "rules", "cleaning_rules",
                "方法", "方法说明", "分析方法", "处理规则", "清洗规则"],
    "analysis_plan": ["plan", "analysis_plan", "execution_plan", "分析计划", "执行计划",
                      "分析方案", "步骤计划", "多步骤计划"],
    "chart_conclusion_map": ["chart_mapping", "figure_mapping", "图表对应", "图表结论对应",
                             "图表与结论对应", "图与结论", "图表证据对应"],
    "uncertainty_summary": ["uncertainty_summary", "confidence_summary", "不确定性汇总",
                            "结论强度", "可信度汇总", "不确定性总览"],
    "headline_answers": ["direct_answers", "task_answers", "问题回答", "任务回答",
                         "逐条回答", "直接答案", "任务问题回答"],
    "limitations": ["limitation", "uncertainty", "uncertainties", "caveats",
                    "限制", "局限", "不确定性", "限制与不确定性"],
    "evidence": ["sources", "provenance", "lineage", "reproduction", "reproducibility",
                 "证据", "来源", "复现证据", "计算依据", "依据"],
    "data_profile": ["profile", "data_dictionary", "schema", "数据画像", "数据字典", "字段说明", "结构"],
    "field_alignment": ["field_mapping", "column_mapping", "字段映射", "字段对齐", "列映射"],
    "step_ledger": ["ledger", "execution_log", "run_log", "log", "steps", "pipeline",
                    "步骤台账", "执行日志", "运行日志", "分析步骤", "流程记录"],
    "analysis_chain": ["chain", "analysis_steps", "分析链", "分析过程", "多步骤过程"],
    "task_coverage": ["coverage", "task_coverage_check", "任务覆盖", "覆盖对账", "完成情况"],
    "decision_points": ["decisions", "decision_log", "决策点", "决策记录", "分支决策"],
    "sql_queries": ["queries", "sql", "query_results", "查询", "查询结果", "数据库查询"],
    "code": ["script", "scripts", "代码", "脚本", "复现代码"],
    "reproduction": ["reproduce", "reproducibility_info", "复现说明", "复现", "重跑说明"],
    "assumptions": ["assumption_checks", "assumption", "前提核查", "假设校验", "统计假设", "前提", "假设检查"],
    "diagnostics": ["model_diagnostics", "residual_diagnostics", "诊断", "模型诊断", "残差诊断", "共线性", "影响点"],
    "sensitivity": ["sensitivity_analysis", "robustness", "敏感性", "稳健性", "敏感性分析"],
    "verification": ["dual_path_verification", "recomputation", "复算", "双路径复算", "独立复算", "交叉验证"],
    "ablation": ["ablation_study", "baseline_comparison", "消融", "消融对照", "基线对照", "增益验证"],
    "failure_branches": ["failure_modes", "degraded_steps", "异常分支", "失败分支", "降级记录", "异常处置"],
    "artifacts": ["artifact_manifest", "deliverables", "产物", "交付物", "产物清单"],
}


def tokens(name):
    s = str(name or "").lower()
    toks = set(re.split(r"[^a-z0-9\u4e00-\u9fff]+", s)) - {""}
    # Chinese bigrams make substring-style matching possible for CJK fields.
    for run in re.findall(r"[\u4e00-\u9fff]+", s):
        toks.add(run)
        toks.update(run[i:i + 2] for i in range(len(run) - 1))
    return toks


def fill_contract(fields, semantic, manual=None, specs=None):
    """semantic: dict key -> value. Returns (filled_dict, unfilled_list, how)."""
    filled, unfilled, how = {}, [], {}
    manual = manual or {}
    specs = specs or {}
    for field in fields:
        if field in manual:
            filled[field] = manual[field]
            how[field] = "manual_mapping"
            continue
        if field in semantic and semantic[field] is not None:
            filled[field] = semantic[field]
            how[field] = "exact"
            continue
        matched = None
        field_low = str(field).lower()
        spec_low = str(specs.get(field, "")).lower()
        # Longest-alias match wins: a specific alias (e.g. 图表结论对应)
        # must beat a generic substring (e.g. 图) from another key.
        best_len = -1
        for key, aliases in ALIASES.items():
            if key not in semantic or semantic[key] is None:
                continue
            alias_lows = [a.lower() for a in aliases] + [key.lower()]
            for a in alias_lows:
                if not a:
                    continue
                if field_low == a:
                    score = 10000 + len(a)
                elif a in field_low:
                    score = 1000 + len(a)
                elif a in spec_low:
                    score = len(a)
                else:
                    continue
                if score > best_len:
                    best_len = score
                    matched = key
        if matched is not None:
            how[field] = f"alias:{matched}"
        if matched is None:
            ft = tokens(field) | tokens(spec_low)
            best, best_score = None, 0
            for key in semantic:
                if semantic[key] is None:
                    continue
                key_toks = tokens(key)
                for alias in ALIASES.get(key, []):
                    key_toks |= tokens(alias)
                score = len(ft & key_toks)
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

DEFAULT_DECISIONS = {
    "outlier_policy": "keep_flagged",
    "missing_policy": "complete_case",
    "grouping_dimension": "auto",
    "test_family": "rule_selected",
    "model_choice": "cv_selected",
}

STEP_META = {
    "inventory": ("盘点全部输入并建立可复核的来源清单", "递归盘点、SHA-256、SQLite/XLSX/JSON/分隔文本解析", "决定哪些表进入后续分析"),
    "dictionary": ("读取数据字典与字段语义", "字典行匹配、单位/范围/主键抽取", "为字段对齐、范围检查与角色判定提供依据"),
    "profile": ("画像每张表的类型、缺失、分布与角色", "逐列类型/缺失/唯一值/日期/角色推断", "决定清洗规则与可用分析变量"),
    "field_alignment": ("对齐多表字段、单位与连接键", "规范名/同义词/类型/单位/取值重叠评分", "决定是否连接以及连接键"),
    "clean": ("清洗并保留守恒账目", "精确重复删除、IQR 异常标记、范围与键重复标记", "形成可复算的清洗表与异常账目"),
    "join": ("把多表连接成分析数据集", "高置信键左连接、匹配/未匹配/重复键对账", "决定主分析表"),
    "describe": ("描述分布与中心趋势", "均值/中位数/IQR/偏度/Jarque-Bera", "为方法选择与异常决策提供证据"),
    "decisions": ("预计算关键分支备选", "异常/缺失/分组/检验/模型敏感性复算", "让 Agent 只需复核或推翻默认选择"),
    "assumptions": ("逐项核查统计前提", "正态性(JB)/方差齐性(Brown-Forsythe)/独立性(重复测量)/样本量与 MDE", "为检验选择提供实测依据而非默认"),
    "sensitivity": ("检验结论对分支选择的稳健性", "备选异常/缺失/检验策略下复算标题结论", "标注 robust/fragile 结论"),
    "ablation": ("用朴素基线对照证明增益", "同数据无清洗无校正基线 vs 完整管线", "量化假阳性削减与结论翻转"),
    "failure_branches": ("汇总失败与降级分支", "reason code + 处置 + 对结论影响", "异常不静默、失败可定位"),
    "verification": ("双路径独立复算标题统计量", "异公式重算均值/相关/t/R² 并比对", "不一致点名、一致给证据"),
    "group_comparisons": ("检验组间差异并量化效应", "按假设规则选 Welch/Mann-Whitney/ANOVA/Kruskal-Wallis/卡方", "形成可追溯的组间结论"),
    "correlations": ("量化数值变量关联", "Pearson/Spearman 双报并按分布定标题系数", "形成关联结论与散点图依据"),
    "regression": ("建立可复核的回归模型", "OLS/岭回归 5 折 CV 比较", "形成预测与系数结论"),
    "classification": ("评估分类能力", "分层 5 折 CV 比较质心/kNN/高斯朴素贝叶斯", "形成分类性能与特征排序结论"),
    "time_series": ("分析时间趋势", "周期聚合与周期均值 OLS 趋势", "形成趋势结论与折线图依据"),
    "sql_queries": ("用只读 SQL 对账数据库", "SELECT 行数与连接匹配计数", "核验数据库口径与连接结果"),
    "charts": ("生成与统计同源的图表", "SVG + PNG（直方图/箱线图/散点图/折线图）", "让结论可视化且可回算"),
    "conclusions": ("把统计结果转成逐条可追溯结论", "结论绑定产物与 JSON 指针", "供报告与任务覆盖对账引用"),
    "task_coverage": ("逐项核对任务问题是否被回答", "任务子问题抽取与证据映射", "暴露未答项与不可计算项"),
    "synthesis": ("把结论升级为可决策的解读与证据总览", "分析计划显式化、效应量级与实际含义、图表-结论对应、不确定性分级、任务问题逐条直接回答", "供报告与契约直接引用"),
    "report": ("组装可交回报告", "数字全部从产物回填", "形成最终阅读版交付"),
    "finalize": ("填充输出契约并写台账", "语义映射（含中文别名与字段规格）", "形成 result.json"),
    "self_check": ("独立复算交付物", "从交付文件重算守恒/标题统计/证据指针", "决定是否需要修复重跑"),
}


class Pipeline:
    def __init__(self, case_path, input_dir, out_dir, work_dir, decisions=None):
        self.case_path = case_path
        self.input_dir = input_dir
        self.out_dir = os.path.abspath(out_dir)
        self.work_dir = os.path.abspath(work_dir)
        self.art_dir = os.path.join(self.out_dir, "artifacts")
        self.chart_dir = os.path.join(self.art_dir, "charts")
        self.case_id, self.fields, self.case_raw, self.case_error = load_case(case_path)
        self.contract_specs = load_contract_specs(case_path)
        self.decisions_input = dict(DEFAULT_DECISIONS)
        if decisions:
            self.decisions_input.update({k: v for k, v in decisions.items() if v})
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
        self.dictionary = {"entries": {}, "sources": []}
        self.alignment = {"mappings": [], "join_candidates": []}
        self.join_info = {"performed": False}
        self.decision_points = []
        self.task_coverage = []
        self.analysis_chain = []
        self.primary = None
        self.analysis_rows = []
        self.classification_res = None
        self.time_res = None
        self.sql_queries = []
        self.assumptions = {}
        self.sensitivity = {}
        self.ablation = {}
        self.verification = {}
        self.failure_branches = []
        self.analysis_plan = {}
        self.chart_conclusion_map = {}
        self.uncertainty_summary = {}
        self.headline_answers = []

    def step(self, sid, fn):
        purpose, method, effect = STEP_META.get(sid, (sid, "scripted step", "feeds later steps"))
        rec = {"id": sid, "status": "running", "purpose": purpose,
               "method": method, "effect_on_next": effect}
        before = set(self.lineage)
        t0 = time.time()
        try:
            detail = fn()
            rec["status"] = "passed"
            rec["detail"] = detail
            rec["key_results"] = detail if isinstance(detail, dict) else {"result": detail}
        except Exception as e:
            rec["status"] = "degraded"
            rec["code"] = "STEP_EXCEPTION"
            rec["error"] = f"{type(e).__name__}: {e}"
            rec["key_results"] = {"code": "STEP_EXCEPTION", "error": rec["error"]}
            self.limitations.append(f"步骤 {sid} 降级：{rec['error']}")
        rec["duration_s"] = round(time.time() - t0, 3)
        rec["outputs"] = [self.lineage[k]["artifact"] for k in self.lineage if k not in before]
        self.steps.append(rec)
        self.analysis_chain.append({
            "step": sid, "status": rec["status"], "purpose": purpose,
            "method": method, "key_results": rec.get("key_results", {}),
            "outputs": rec["outputs"], "effect_on_next": effect,
            "duration_s": rec["duration_s"],
        })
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
        filled, unfilled, how = fill_contract(self.fields, self.semantic, manual,
                                              self.contract_specs)
        status = extra_status or self.status
        if unfilled and status == "complete":
            status = "partial"
        result = {
            "case_id": self.case_id,
            "status": status,
            "steps": [{"id": s["id"], "status": s["status"]} for s in self.steps],
            "analysis_chain": self.analysis_chain,
            "task_coverage": self.task_coverage,
            "headline_answers": self.headline_answers or self.semantic.get("headline_answers", []),
            "analysis_plan": self.analysis_plan or self.semantic.get("analysis_plan", {}),
            "chart_conclusion_map": self.chart_conclusion_map or self.semantic.get("chart_conclusion_map", {}),
            "uncertainty_summary": self.uncertainty_summary or self.semantic.get("uncertainty_summary", {}),
            "decision_points": self.decision_points,
            "selected_decisions": self.decisions_input,
            "field_alignment": self.alignment,
            "join_info": self.join_info,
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

    def _apply_policies(self, rows, numeric_cols, outlier_policy, missing_policy):
        out = [dict(r) for r in rows]
        changes = []
        if missing_policy == "median_mode_impute":
            for col in numeric_cols:
                vals = numeric_values(out, col)
                if not vals:
                    continue
                med = quantile(sorted(vals), 0.5)
                for r in out:
                    if to_float(r.get(col)) is None:
                        r[col] = med
                        changes.append({"column": col, "code": "VALUE_IMPUTED", "value": r6(med)})
        if outlier_policy in ("exclude_iqr", "winsorize_iqr"):
            drop_idx = set()
            for col in numeric_cols:
                vals = numeric_values(out, col)
                if len(vals) < 4:
                    continue
                svals = sorted(vals)
                q1, q3 = quantile(svals, 0.25), quantile(svals, 0.75)
                lo, hi = q1 - 1.5 * (q3 - q1), q3 + 1.5 * (q3 - q1)
                for i, r in enumerate(out):
                    v = to_float(r.get(col))
                    if v is None or lo <= v <= hi:
                        continue
                    if outlier_policy == "exclude_iqr":
                        drop_idx.add(i)
                        changes.append({"row": i, "column": col, "code": "OUTLIER_EXCLUDED",
                                        "value": v, "fences": [r6(lo), r6(hi)]})
                    else:
                        r[col] = lo if v < lo else hi
                        changes.append({"row": i, "column": col, "code": "OUTLIER_WINSORIZED",
                                        "value": v, "replaced_with": r6(r[col])})
            if drop_idx:
                out = [r for i, r in enumerate(out) if i not in drop_idx]
        return out, changes

    def _headline_metrics(self, rows, numeric_cols, cat_cols, focus_col=None):
        metrics = {"n_rows": len(rows)}
        if numeric_cols:
            col = focus_col if focus_col in numeric_cols else numeric_cols[0]
            vals = numeric_values(rows, col)
            metrics[f"{col}_mean"] = r6(mean(vals)) if vals else None
            metrics[f"{col}_median"] = r6(quantile(sorted(vals), 0.5)) if vals else None
        if cat_cols and numeric_cols:
            groups = group_values(rows, cat_cols[0], col)
            groups = {g: v for g, v in groups.items() if len(v) >= 3}
            if len(groups) >= 2:
                names = sorted(groups)
                if len(names) == 2:
                    res, _d = choose_two_group(groups[names[0]], groups[names[1]])
                else:
                    res = kruskal([groups[g] for g in names])
                metrics["headline_group_p"] = (res or {}).get("p")
                metrics["headline_group_test"] = (res or {}).get("method")
        if len(numeric_cols) >= 2:
            pairs = [(to_float(r.get(numeric_cols[0])), to_float(r.get(numeric_cols[1])))
                     for r in rows]
            pairs = [(x, y) for x, y in pairs if x is not None and y is not None]
            sp = spearman(pairs) if len(pairs) >= 4 else None
            metrics["headline_spearman_rho"] = (sp or {}).get("rho")
        return metrics

    def _build_decision_points(self, base_rows, numeric_cols, cat_cols, task_text):
        points = []
        named = named_columns_in_task(task_text, numeric_cols)
        focus_col = next((c for c in numeric_cols
                          if canonical_field(c) in ("target", "strength")), None) \
            or (named[0] if named else (numeric_cols[0] if numeric_cols else None))
        # Outlier policy alternatives with real recomputed effects.
        outlier_alts = []
        for pol in ("keep_flagged", "exclude_iqr", "winsorize_iqr"):
            rows2, changes = self._apply_policies(base_rows, numeric_cols, pol, "complete_case")
            outlier_alts.append({"id": pol, "effect": self._headline_metrics(rows2, numeric_cols, cat_cols, focus_col),
                                 "rows_changed_or_dropped": len(changes)})
        points.append({"id": "outlier_policy", "question": "IQR 异常值如何处理？",
                       "selected": self.decisions_input["outlier_policy"],
                       "selection_basis": "declared default (flag-and-keep) unless the agent overrides",
                       "alternatives": outlier_alts})
        missing_alts = []
        for pol in ("complete_case", "median_mode_impute"):
            rows2, changes = self._apply_policies(base_rows, numeric_cols, "keep_flagged", pol)
            missing_alts.append({"id": pol, "effect": self._headline_metrics(rows2, numeric_cols, cat_cols, focus_col),
                                 "values_imputed": len(changes)})
        points.append({"id": "missing_policy", "question": "缺失值如何处理？",
                       "selected": self.decisions_input["missing_policy"],
                       "selection_basis": "declared default (complete-case) unless the agent overrides",
                       "alternatives": missing_alts})
        group_alts = []
        for gcol in cat_cols[:5]:
            if numeric_cols:
                groups = group_values(base_rows, gcol, focus_col)
                groups = {g: v for g, v in groups.items() if len(v) >= 3}
                p = None
                if len(groups) >= 2:
                    names = sorted(groups)
                    if len(names) == 2:
                        res, _d = choose_two_group(groups[names[0]], groups[names[1]])
                    else:
                        res = kruskal([groups[g] for g in names])
                    p = (res or {}).get("p")
                group_alts.append({"id": gcol, "effect": {"levels": len(groups), "headline_p": p}})
        selected_group = self.decisions_input["grouping_dimension"]
        if selected_group == "auto" and group_alts:
            named = named_columns_in_task(task_text, cat_cols)
            selected_group = named[0] if named else group_alts[0]["id"]
        if not group_alts:
            group_alts = [{"id": "none", "effect": {
                "detail": "no categorical grouping column with >=2 viable levels in the primary table; group comparisons degrade honestly"}}]
            if selected_group == "auto":
                selected_group = "none"
        points.append({"id": "grouping_dimension", "question": "以哪个分类维度做主分组？",
                       "selected": selected_group,
                       "selection_basis": "task-named grouping first, else first viable grouping",
                       "alternatives": group_alts})
        points.append({"id": "test_family", "question": "参数检验还是非参数检验？",
                       "selected": self.decisions_input["test_family"],
                       "selection_basis": "declared normality heuristic per comparison; both families are reported in sensitivity where computable",
                       "alternatives": [
                           {"id": "rule_selected", "effect": {"rule": "|skew|<=1 and |excess kurtosis|<=2 -> parametric"}},
                           {"id": "parametric", "effect": {"rule": "Welch/ANOVA regardless of heuristic"}},
                           {"id": "nonparametric", "effect": {"rule": "Mann-Whitney/Kruskal-Wallis regardless of heuristic"}},
                       ]})
        points.append({"id": "model_choice", "question": "回归/分类模型如何选？",
                       "selected": self.decisions_input["model_choice"],
                       "selection_basis": "deterministic cross-validation comparison",
                       "alternatives": [
                           {"id": "cv_selected", "effect": {"rule": "lowest CV error / highest balanced accuracy"}},
                           {"id": "ols_only", "effect": {"rule": "OLS without ridge fallback"}},
                           {"id": "ridge_only", "effect": {"rule": "ridge with CV lambda"}},
                       ]})
        self.decision_points = points
        return points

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

        def s_dictionary():
            self.dictionary = parse_data_dictionary(self.input_dir, self.tables)
            write_json(os.path.join(self.art_dir, "data_dictionary.json"), self.dictionary)
            self.artifact("data_dictionary", os.path.join(self.art_dir, "data_dictionary.json"),
                          "dictionary", [f["path"] for f in self.input_files])
            return {"fields_matched": len(self.dictionary["entries"]),
                    "sources": self.dictionary["sources"]}

        self.step("dictionary", s_dictionary)

        profiles = {}

        def s_profile():
            for name, table in self.tables.items():
                profiles[name] = profile_table(name, table, self.dictionary["entries"])
            write_json(os.path.join(self.art_dir, "profile.json"), profiles)
            self.artifact("profile", os.path.join(self.art_dir, "profile.json"),
                          "profile", sorted(self.tables.keys()))
            roles = {}
            for name, prof in profiles.items():
                roles[name] = column_roles(prof)
            return {"tables_profiled": sorted(profiles.keys()), "roles": roles}

        self.step("profile", s_profile)

        def s_alignment():
            self.alignment = field_alignment(self.tables, profiles, self.dictionary["entries"])
            write_json(os.path.join(self.art_dir, "field_alignment.json"), self.alignment)
            self.artifact("field_alignment", os.path.join(self.art_dir, "field_alignment.json"),
                          "field_alignment", sorted(self.tables.keys()))
            return {"mappings": len(self.alignment["mappings"]),
                    "join_candidates": len(self.alignment["join_candidates"]),
                    "top_join": self.alignment["join_candidates"][0]
                    if self.alignment["join_candidates"] else None}

        self.step("field_alignment", s_alignment)

        def s_clean():
            anomalies = {}
            for name, table in self.tables.items():
                kept, exclusions, flags, acc, _ = clean_table(name, table, self.dictionary["entries"])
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

        def s_join():
            joined_table, info = build_joined_table(self.tables, self.cleaned,
                                                    self.alignment, task_text)
            self.join_info = info
            if joined_table is not None:
                self.cleaned["joined_analysis"] = joined_table["rows"]
                self.tables["joined_analysis"] = joined_table
                profiles["joined_analysis"] = profile_table(
                    "joined_analysis", joined_table, self.dictionary["entries"])
                dest = os.path.join(self.art_dir, "joined_analysis.csv")
                with open(dest, "w", newline="", encoding="utf-8") as f:
                    w = csv.DictWriter(f, fieldnames=joined_table["columns"])
                    w.writeheader()
                    w.writerows(joined_table["rows"])
                self.artifact("joined_analysis", dest, "join", info.get("joined_tables", []))
            write_json(os.path.join(self.art_dir, "join_info.json"), info)
            self.artifact("join_info", os.path.join(self.art_dir, "join_info.json"),
                          "join", sorted(self.cleaned.keys()))
            return info

        self.step("join", s_join)

        # Primary table: joined table when a real join happened; otherwise
        # task-aware scoring (task-named columns, measurement richness, size).
        primary = None
        if self.cleaned:
            if "joined_analysis" in self.cleaned:
                primary = "joined_analysis"
            else:
                def _primary_score(name):
                    prof0 = profiles.get(name, {})
                    roles0 = column_roles(prof0)
                    named = len(named_columns_in_task(task_text, prof0.get("columns", [])))
                    return (named * 1000 + len(roles0["numeric"]) * 10
                            + len(roles0["target"]) * 50 + len(self.cleaned[name]))
                primary = max(self.cleaned, key=_primary_score)
        self.primary = primary
        base_rows = self.cleaned.get(primary, [])
        prof = profiles.get(primary, {})
        roles = column_roles(prof)
        numeric_cols = roles["numeric"]
        cat_cols = roles["group"]
        priority_cols = named_columns_in_task(task_text, prof.get("columns", []))

        def s_describe():
            for name, kept in self.cleaned.items():
                p = profiles[name]
                r0 = column_roles(p)
                self.describe_all[name] = analyze_describe(kept, r0["numeric"], r0["group"])
            write_json(os.path.join(self.art_dir, "describe.json"), self.describe_all)
            self.artifact("describe", os.path.join(self.art_dir, "describe.json"),
                          "describe", sorted(self.cleaned.keys()))
            return {"tables": sorted(self.describe_all.keys())}

        self.step("describe", s_describe)

        def s_decisions():
            points = self._build_decision_points(base_rows, numeric_cols, cat_cols, task_text)
            selected_group = next((p["selected"] for p in points
                                   if p["id"] == "grouping_dimension"), "auto")
            if selected_group in cat_cols:
                cat_cols[:] = [selected_group] + [c for c in cat_cols if c != selected_group]
            analysis_rows, changes = self._apply_policies(
                base_rows, numeric_cols,
                self.decisions_input["outlier_policy"], self.decisions_input["missing_policy"])
            self.analysis_rows = analysis_rows
            dest = os.path.join(self.art_dir, "analysis_dataset.csv")
            cols = list(prof.get("columns", []))
            if analysis_rows:
                for k in analysis_rows[0]:
                    if k not in cols:
                        cols.append(k)
            with open(dest, "w", newline="", encoding="utf-8") as f:
                w = csv.DictWriter(f, fieldnames=cols)
                w.writeheader()
                w.writerows(analysis_rows)
            self.artifact("analysis_dataset", dest, "decisions", [primary])
            write_json(os.path.join(self.art_dir, "decision_points.json"), points)
            self.artifact("decision_points", os.path.join(self.art_dir, "decision_points.json"),
                          "decisions", ["describe"])
            write_json(os.path.join(self.art_dir, "policy_changes.json"), changes)
            self.artifact("policy_changes", os.path.join(self.art_dir, "policy_changes.json"),
                          "decisions", [primary])
            return {"selected": self.decisions_input, "analysis_rows": len(analysis_rows),
                    "policy_changes": len(changes),
                    "headline": self._headline_metrics(analysis_rows, numeric_cols, cat_cols)}

        self.step("decisions", s_decisions)
        rows = self.analysis_rows or base_rows

        def s_assumptions():
            cols = {}
            for col in numeric_cols:
                vals = numeric_values(rows, col)
                if len(vals) < 4:
                    cols[col] = {"n": len(vals), "code": "INSUFFICIENT_N"}
                    continue
                cols[col] = {
                    "n": len(vals),
                    "skewness": r6(skewness(vals)) if skewness(vals) is not None else None,
                    "excess_kurtosis": r6(excess_kurtosis(vals)) if excess_kurtosis(vals) is not None else None,
                    "jarque_bera": jarque_bera(vals),
                    "approx_normal_heuristic": approx_normal(vals),
                }
            # independence: repeated identifier/key rows suggest repeated measures
            indep = {"repeated_measure_candidates": []}
            for col in prof.get("columns", []):
                info = prof.get("column_info", {}).get(col, {})
                if info.get("role") != "identifier":
                    continue
                seen = {}
                for r in rows:
                    v = r.get(col)
                    if not is_missing(v):
                        seen[str(v)] = seen.get(str(v), 0) + 1
                repeated = {k: c for k, c in seen.items() if c > 1}
                if repeated:
                    indep["repeated_measure_candidates"].append({
                        "column": col, "repeated_keys": len(repeated),
                        "max_repeats": max(repeated.values()),
                        "warning": "same identifier appears multiple times: rows may not be independent (repeated measures); group tests assume independence — interpret with this caveat"})
            self.assumptions = {
                "normality_by_column": cols,
                "independence": indep,
                "multiplicity_policy": {
                    "group_comparisons": "Holm step-down across all numeric-by-group tests in the run (family), plus Holm pairwise within significant omnibus tests",
                    "correlations": "Benjamini-Hochberg FDR across all computed pairs; conclusions report raw p and q",
                    "regression_terms": "classical p reported with HC3 robust p; flips flagged in diagnostics",
                },
                "sample_size_note": "per-group n and MDE (Cohen's d at 80% power) are recorded per comparison in group_comparisons.json",
                "method_selection_rule": "Welch t / ANOVA when every group passes the declared normality heuristic (|skew|<=1, |excess kurtosis|<=2) with Jarque-Bera reported alongside; otherwise Mann-Whitney / Kruskal-Wallis; variance homogeneity measured by Brown-Forsythe and recorded per comparison",
            }
            write_json(os.path.join(self.art_dir, "assumptions.json"), self.assumptions)
            self.artifact("assumptions", os.path.join(self.art_dir, "assumptions.json"),
                          "assumptions", ["describe"])
            return {"columns_checked": len(cols),
                    "repeated_measure_candidates": len(indep["repeated_measure_candidates"])}

        self.step("assumptions", s_assumptions)

        groups_res = {"numeric_by_group": [], "categorical_pairs": []}

        def s_groups():
            nonlocal groups_res
            if not rows:
                return {"code": "INSUFFICIENT_N", "detail": "no primary table rows"}
            groups_res, dec = analyze_groups(rows, numeric_cols, cat_cols,
                                             priority_cols=priority_cols)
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
            corr_res, corr_total = analyze_correlations(rows, numeric_cols,
                                                        priority_cols=priority_cols)
            write_json(os.path.join(self.art_dir, "correlations.json"),
                       {"top": corr_res, "pairs_computed": corr_total,
                        "pairs_reported": len(corr_res)})
            self.artifact("correlations", os.path.join(self.art_dir, "correlations.json"),
                          "correlations", [primary])
            return {"pairs_computed": corr_total, "reported": len(corr_res)}

        self.step("correlations", s_corr)

        reg_res, reg_dec = None, {}

        def s_reg():
            nonlocal reg_res, reg_dec
            if not rows:
                return {"code": "INSUFFICIENT_N"}
            reg_res, reg_dec = analyze_regression_robust(rows, numeric_cols, task_text)
            self.decisions.append({"step": "regression", "decision": reg_dec})
            if reg_res:
                # v4 diagnostics: VIF, heteroscedasticity, influence, HC3,
                # nonlinearity screen — computed on the same complete cases.
                target = reg_res["target"]
                preds_cols = reg_res.get("predictors") or []
                y, Xcols = [], {c: [] for c in preds_cols}
                for r in rows:
                    yv = to_float(r.get(target))
                    xs = [to_float(r.get(c)) for c in preds_cols]
                    if yv is None or any(v is None for v in xs):
                        continue
                    y.append(yv)
                    for c, v in zip(preds_cols, xs):
                        Xcols[c].append(v)
                if preds_cols and len(y) > len(preds_cols) + 4:
                    preds, _meta = _linear_fit_predict([Xcols[c] for c in preds_cols], y,
                                                       [Xcols[c] for c in preds_cols], 0.0)
                    if preds is not None:
                        reg_res["diagnostics"] = regression_diagnostics(
                            Xcols, preds_cols, y, preds, reg_res.get("terms"))
                        reg_res["fitted_vs_residual"] = {
                            "fitted": [r6(v) for v in preds],
                            "residuals": [r6(y[i] - preds[i]) for i in range(len(y))],
                        }
                write_json(os.path.join(self.art_dir, "regression.json"), reg_res)
                self.artifact("regression", os.path.join(self.art_dir, "regression.json"),
                              "regression", [primary])
                return {"target": reg_res["target"], "r_squared": reg_res["r_squared"]}
            self.limitations.append(f"回归未运行：{reg_dec.get('code')} — {reg_dec.get('detail')}")
            return {"code": reg_dec.get("code")}

        self.step("regression", s_reg)

        def s_classification():
            targets = [c for c in roles["target"]
                       if prof.get("column_info", {}).get(c, {}).get("role") == "classification_target"]
            if not targets:
                targets = [c for c in cat_cols
                            if canonical_field(c) in ("class", "group")
                            and re.search(r"classif|class|label|species|分类|类别|物种", task_text, re.I)]
            if not targets:
                return {"code": "NO_TARGET", "detail": "no categorical classification target identified"}
            # Exclude outcome/response columns from features: they are the
            # usual label source and would leak the answer into the model.
            features = [c for c in numeric_cols
                        if canonical_field(c) not in ("target", "strength")]
            res, dec = analyze_classification(rows, features, targets[0])
            self.decisions.append({"step": "classification", "decision": dec})
            if res:
                self.classification_res = res
                write_json(os.path.join(self.art_dir, "classification.json"), res)
                self.artifact("classification", os.path.join(self.art_dir, "classification.json"),
                              "classification", [primary])
                return {"target": res["target"], "selected_model": res["selected_model"],
                        "balanced_accuracy": res["selected_metrics"]["balanced_accuracy"],
                        "accuracy": res["selected_metrics"]["accuracy"]}
            return {"code": dec.get("code"), "detail": dec.get("detail")}

        self.step("classification", s_classification)

        def s_time():
            if not roles["datetime"]:
                return {"code": "NO_TARGET", "detail": "no datetime column identified"}
            res = analyze_time_series(rows, roles["datetime"][0], numeric_cols)
            if not res:
                return {"code": "INSUFFICIENT_N", "detail": "too few dated rows/periods"}
            self.time_res = res
            write_json(os.path.join(self.art_dir, "time_series.json"), res)
            self.artifact("time_series", os.path.join(self.art_dir, "time_series.json"),
                          "time_series", [primary])
            return {"date_column": res["date_column"], "series": sorted(res["series"].keys())}

        self.step("time_series", s_time)

        def s_sql():
            self.sql_queries = run_sql_queries(self.tables, task_text)
            if not self.sql_queries:
                return {"queries": 0, "detail": "no SQLite inputs"}
            write_json(os.path.join(self.art_dir, "sql_queries.json"), self.sql_queries)
            self.artifact("sql_queries", os.path.join(self.art_dir, "sql_queries.json"),
                          "sql_queries", [f["path"] for f in self.input_files])
            with open(os.path.join(self.art_dir, "queries.sql"), "w", encoding="utf-8") as f:
                for q in self.sql_queries:
                    f.write(f"-- {q.get('purpose', 'query')}\n{q.get('sql', '')};\n\n")
            self.artifact("queries_sql", os.path.join(self.art_dir, "queries.sql"),
                          "sql_queries", [f["path"] for f in self.input_files])
            return {"queries": len(self.sql_queries),
                    "successful": sum(1 for q in self.sql_queries if "rows" in q)}

        self.step("sql_queries", s_sql)

        def s_charts():
            # Rebuilds (decide) must not leave stale charts from a previous
            # policy run: clear the chart directory before generating.
            if os.path.isdir(self.chart_dir):
                for _fn in os.listdir(self.chart_dir):
                    if _fn.endswith((".svg", ".png")):
                        os.remove(os.path.join(self.chart_dir, _fn))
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
                png_fn = fn.replace(".svg", ".png")
                chart_png_histogram(os.path.join(self.chart_dir, png_fn), vals)
                self.charts.append({"file": f"artifacts/charts/{fn}",
                                    "preview_png": f"artifacts/charts/{png_fn}", "spec": spec})
                self.artifact(f"chart:{fn}", os.path.join(self.chart_dir, fn), "charts", [primary])
                self.artifact(f"chart:{png_fn}", os.path.join(self.chart_dir, png_fn), "charts", [primary])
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
                    png_fn = fn.replace(".svg", ".png")
                    chart_png_scatter(os.path.join(self.chart_dir, png_fn), pairs)
                    self.charts.append({"file": f"artifacts/charts/{fn}",
                                        "preview_png": f"artifacts/charts/{png_fn}", "spec": spec})
                    self.artifact(f"chart:{fn}", os.path.join(self.chart_dir, fn), "charts", [primary])
                    self.artifact(f"chart:{png_fn}", os.path.join(self.chart_dir, png_fn), "charts", [primary])
                break
            if self.time_res:
                for col, series in list(self.time_res.get("series", {}).items())[:2]:
                    png_fn = f"line_{col}.png"
                    chart_png_line(os.path.join(self.chart_dir, png_fn), series["means"])
                    spec = {"type": "line", "column": col, "period": self.time_res["period"],
                            "slope_per_period": series["trend_slope_per_period"]}
                    specs.append(spec)
                    self.charts.append({"file": f"artifacts/charts/{png_fn}",
                                        "preview_png": f"artifacts/charts/{png_fn}", "spec": spec})
                    self.artifact(f"chart:{png_fn}", os.path.join(self.chart_dir, png_fn),
                                  "charts", [primary])
            # v4: error-bar chart for the first group comparison (effect + precision)
            for entry in groups_res.get("numeric_by_group", [])[:1]:
                groups = group_values(rows, entry["group_column"], entry["value_column"])
                groups = {g: v for g, v in groups.items() if len(v) >= 3}
                if len(groups) < 2:
                    continue
                svg, data, spec = chart_errorbar(groups, entry["group_column"],
                                                 entry["value_column"])
                fn = f"errorbar_{entry['value_column']}_by_{entry['group_column']}.svg"
                with open(os.path.join(self.chart_dir, fn), "w", encoding="utf-8") as f:
                    f.write(svg)
                chart_data_all[fn] = data
                specs.append(spec)
                self.charts.append({"file": f"artifacts/charts/{fn}", "spec": spec})
                self.artifact(f"chart:{fn}", os.path.join(self.chart_dir, fn), "charts", [primary])
            # v4: residual diagnostic chart when regression ran
            if reg_res and reg_res.get("fitted_vs_residual"):
                fvr = reg_res["fitted_vs_residual"]
                svg, data, spec = chart_residuals(fvr["fitted"], fvr["residuals"],
                                                  reg_res["target"])
                fn = f"residuals_{reg_res['target']}.svg"
                with open(os.path.join(self.chart_dir, fn), "w", encoding="utf-8") as f:
                    f.write(svg)
                chart_data_all[fn] = data
                specs.append(spec)
                self.charts.append({"file": f"artifacts/charts/{fn}", "spec": spec})
                self.artifact(f"chart:{fn}", os.path.join(self.chart_dir, fn), "charts", ["regression"])
            # v4: correlation heatmap when >=3 numeric columns
            if len(numeric_cols) >= 3 and corr_res:
                svg, data, spec = chart_heatmap(corr_res, numeric_cols[:14])
                fn = "correlation_heatmap.svg"
                with open(os.path.join(self.chart_dir, fn), "w", encoding="utf-8") as f:
                    f.write(svg)
                chart_data_all[fn] = data
                specs.append(spec)
                self.charts.append({"file": f"artifacts/charts/{fn}", "spec": spec})
                self.artifact(f"chart:{fn}", os.path.join(self.chart_dir, fn), "charts", ["correlations"])
            # v4: class scatter on top-2 discriminating features
            if self.classification_res and self.classification_res.get("feature_ranking"):
                top2 = [f["feature"] for f in self.classification_res["feature_ranking"][:2]]
                if len(top2) == 2:
                    svg, data, spec = chart_scatter_classes(
                        rows, top2[0], top2[1], self.classification_res["target"])
                    fn = f"class_scatter_{top2[1]}_vs_{top2[0]}.svg"
                    with open(os.path.join(self.chart_dir, fn), "w", encoding="utf-8") as f:
                        f.write(svg)
                    chart_data_all[fn] = data
                    specs.append(spec)
                    self.charts.append({"file": f"artifacts/charts/{fn}", "spec": spec})
                    self.artifact(f"chart:{fn}", os.path.join(self.chart_dir, fn), "charts", ["classification"])
            write_json(os.path.join(self.art_dir, "chart_data.json"), chart_data_all)
            _rationale = {
                "histogram": "single numeric distribution: shape/skew/outliers before choosing tests",
                "boxplot": "group comparison distribution view: median/IQR/outliers per group, complements the test statistic",
                "scatter": "strongest correlation pair: linearity and leverage visible before trusting the coefficient",
                "line": "time-ordered period means: trend direction with the fitted slope",
            }
            for spec in specs:
                spec.setdefault("selection_rationale",
                                _rationale.get(spec.get("type"),
                                               "chosen from data shape and conclusion intent; data in chart_data.json"))
            write_json(os.path.join(self.art_dir, "chart_specs.json"), specs)
            self.artifact("chart_data", os.path.join(self.art_dir, "chart_data.json"),
                          "charts", [primary])
            return {"charts": len(self.charts)}

        self.step("charts", s_charts)

        def s_conclusions():
            self.conclusions = build_conclusions(
                groups_res, corr_res, reg_res, self.describe_all.get(primary, {}),
                self.classification_res, self.time_res, self.sql_queries)
            write_json(os.path.join(self.art_dir, "conclusions.json"), self.conclusions)
            self.artifact("conclusions", os.path.join(self.art_dir, "conclusions.json"),
                          "conclusions", ["group_comparisons", "correlations", "regression"])
            return {"conclusions": len(self.conclusions)}

        self.step("conclusions", s_conclusions)

        def s_sensitivity():
            """Recompute headline conclusions under alternative branch choices;
            a conclusion is 'robust' if its adjusted-significance verdict is
            unchanged, 'fragile' if it flips under any alternative."""
            alt_scenarios = []
            cur_out = self.decisions_input["outlier_policy"]
            cur_mis = self.decisions_input["missing_policy"]
            for name, op, mp in (("exclude_iqr", "exclude_iqr", cur_mis),
                                 ("winsorize_iqr", "winsorize_iqr", cur_mis),
                                 ("median_mode_impute", cur_out, "median_mode_impute")):
                if op == cur_out and mp == cur_mis:
                    continue
                alt_scenarios.append((name, op, mp))
            results = {}
            headline_groups = [e for e in groups_res.get("numeric_by_group", [])
                               if e.get("test") and e["test"].get("p") is not None][:6]
            for name, op, mp in alt_scenarios:
                alt_rows, _ch = self._apply_policies(base_rows, numeric_cols, op, mp)
                alt_groups, _dec = analyze_groups(alt_rows, numeric_cols, cat_cols,
                                                  priority_cols=priority_cols)
                alt_by_key = {(e["group_column"], e["value_column"]): e
                              for e in alt_groups.get("numeric_by_group", [])}
                flips = []
                for e in headline_groups:
                    key = (e["group_column"], e["value_column"])
                    ae = alt_by_key.get(key)
                    base_sig = bool(e.get("significant_holm_family_0.05"))
                    alt_sig = bool(ae.get("significant_holm_family_0.05")) if ae else None
                    flips.append({"comparison": f"{key[1]} by {key[0]}",
                                  "base_significant_holm": base_sig,
                                  "alt_significant_holm": alt_sig,
                                  "flipped": (alt_sig is not None and alt_sig != base_sig)})
                alt_corr, _tot = analyze_correlations(alt_rows, numeric_cols,
                                                      priority_cols=priority_cols)
                alt_corr_by_key = {(e["x"], e["y"]): e for e in alt_corr}
                corr_flips = []
                for e in corr_res[:6]:
                    if e.get("code"):
                        continue
                    ae = alt_corr_by_key.get((e["x"], e["y"]))
                    base_sig = bool(e.get("significant_bh_0.05"))
                    alt_sig = bool(ae.get("significant_bh_0.05")) if ae else None
                    corr_flips.append({"pair": f"{e['x']}~{e['y']}",
                                       "base_significant_bh": base_sig,
                                       "alt_significant_bh": alt_sig,
                                       "flipped": (alt_sig is not None and alt_sig != base_sig)})
                results[name] = {"outlier_policy": op, "missing_policy": mp,
                                 "group_flips": flips, "correlation_flips": corr_flips,
                                 "n_flipped": sum(1 for f in flips + corr_flips if f["flipped"])}
            fragile = []
            for sc in results.values():
                for f in sc["group_flips"] + sc["correlation_flips"]:
                    if f["flipped"]:
                        fragile.append(f.get("comparison") or f.get("pair"))
            self.sensitivity = {
                "scenarios": results,
                "fragile_conclusions": sorted(set(fragile)),
                "verdict": ("all headline conclusions robust to alternative cleaning policies"
                            if not fragile else
                            f"{len(set(fragile))} headline conclusion(s) flip under alternative policies — flagged fragile, read with the scenario table"),
            }
            # annotate conclusions with robustness
            fragile_set = set(fragile)
            for c in self.conclusions:
                tr = c.get("traceability") or {}
                key = None
                if c.get("evidence_step") == "group_comparisons":
                    key = f"{tr.get('value_column')} by {tr.get('group_column')}"
                elif c.get("evidence_step") == "correlations":
                    key = f"{tr.get('x')}~{tr.get('y')}"
                if key is not None:
                    c["sensitivity"] = {"robust": key not in fragile_set,
                                        "scenarios_tested": sorted(results.keys())}
            write_json(os.path.join(self.art_dir, "conclusions.json"), self.conclusions)
            write_json(os.path.join(self.art_dir, "sensitivity.json"), self.sensitivity)
            self.artifact("sensitivity", os.path.join(self.art_dir, "sensitivity.json"),
                          "sensitivity", ["conclusions", "decisions"])
            return {"scenarios": sorted(results.keys()),
                    "fragile": self.sensitivity["fragile_conclusions"]}

        self.step("sensitivity", s_sensitivity)

        def s_ablation():
            base = ablation_baseline(base_rows, numeric_cols, cat_cols)
            pipe_groups = [f"{e['value_column']} by {e['group_column']}"
                           for e in groups_res.get("numeric_by_group", [])
                           if e.get("significant_holm_family_0.05")]
            pipe_corr = [f"{e['x']}~{e['y']}" for e in corr_res
                         if e.get("significant_bh_0.05")]
            base_groups = set(base["group_significant_raw"])
            base_corr = set(base["corr_significant_raw"])
            self.ablation = {
                "baseline_method": base["method"],
                "baseline": base,
                "pipeline": {"group_significant_holm": sorted(pipe_groups),
                             "corr_significant_bh": sorted(pipe_corr)},
                "baseline_only_group_claims": sorted(base_groups - set(pipe_groups)),
                "baseline_only_corr_claims": sorted(base_corr - set(pipe_corr)),
                "interpretation": ("claims the naive baseline reports but the pipeline's assumption-checked, "
                                   "multiplicity-corrected analysis does not support — these are the "
                                   "false-positive-prone claims the pipeline removes; claims both report are "
                                   "supported under both readings"),
            }
            write_json(os.path.join(self.art_dir, "ablation.json"), self.ablation)
            self.artifact("ablation", os.path.join(self.art_dir, "ablation.json"),
                          "ablation", ["group_comparisons", "correlations"])
            return {"baseline_only_group": len(self.ablation["baseline_only_group_claims"]),
                    "baseline_only_corr": len(self.ablation["baseline_only_corr_claims"])}

        self.step("ablation", s_ablation)

        def s_verification():
            self.verification = dual_path_checks(rows, numeric_cols, groups_res,
                                                 corr_res, reg_res)
            write_json(os.path.join(self.art_dir, "verification.json"), self.verification)
            self.artifact("verification", os.path.join(self.art_dir, "verification.json"),
                          "verification", ["group_comparisons", "correlations", "regression"])
            return {"checks": self.verification["n_checks"],
                    "disagree": self.verification["n_disagree"]}

        self.step("verification", s_verification)

        def s_failure_branches():
            branches = []
            for s in self.steps:
                if s["status"] != "passed":
                    branches.append({"step": s["id"], "status": s["status"],
                                     "code": s.get("code", "STEP_EXCEPTION"),
                                     "detail": s.get("error", ""),
                                     "disposition": "step degraded; chain continued with remaining steps",
                                     "impact": "conclusions depending on this step are absent or partial; see limitations"})
            for e in groups_res.get("numeric_by_group", []):
                if e.get("code"):
                    branches.append({"step": "group_comparisons",
                                     "comparison": f"{e['value_column']} by {e['group_column']}",
                                     "code": e["code"],
                                     "disposition": "comparison reported as not computable with n per group",
                                     "impact": "no significance claim made for this comparison"})
            for e in corr_res:
                if e.get("code"):
                    branches.append({"step": "correlations",
                                     "pair": f"{e['x']}~{e['y']}", "code": e["code"],
                                     "disposition": "pair skipped with reason code",
                                     "impact": "pair excluded from BH family (no p-value exists)"})
            if reg_res is None:
                branches.append({"step": "regression", "code": reg_dec.get("code"),
                                 "detail": reg_dec.get("detail"),
                                 "disposition": "regression not run; reason recorded",
                                 "impact": "no predictive conclusion; group/correlation conclusions unaffected"})
            if not self.classification_res:
                branches.append({"step": "classification", "code": "NO_TARGET",
                                 "disposition": "no categorical classification target identified",
                                 "impact": "classification conclusions absent by design, not by failure"})
            if not self.time_res:
                branches.append({"step": "time_series", "code": "NO_TARGET",
                                 "disposition": "no datetime column identified or too few periods",
                                 "impact": "trend conclusions absent by design, not by failure"})
            self.failure_branches = branches
            write_json(os.path.join(self.art_dir, "failure_branches.json"), branches)
            self.artifact("failure_branches",
                          os.path.join(self.art_dir, "failure_branches.json"),
                          "failure_branches", ["conclusions"])
            return {"branches": len(branches)}

        self.step("failure_branches", s_failure_branches)

        def s_coverage():
            asks = extract_task_asks(task_text, self.case_raw)
            coverage = []
            for ask in asks:
                low = ask.lower()
                evidence = []
                status = "partial"
                if re.search(r"清洗|缺失|异常|重复|clean|missing|outlier|duplicate", low):
                    evidence += ["artifacts/anomalies.json", "artifacts/analysis_dataset.csv"]
                    status = "answered"
                if re.search(r"比较|差异|组间|compare|difference|group", low):
                    evidence += [c["id"] for c in self.conclusions
                                 if c.get("evidence_step") == "group_comparisons"][:3]
                    status = "answered" if evidence else "partial"
                if re.search(r"相关|correlation|关系", low):
                    evidence += [c["id"] for c in self.conclusions
                                 if c.get("evidence_step") == "correlations"][:3]
                    status = "answered" if evidence else "partial"
                if re.search(r"预测|回归|predict|regression|model", low):
                    if reg_res:
                        evidence.append("artifacts/regression.json")
                        status = "answered"
                    elif self.classification_res:
                        evidence.append("artifacts/classification.json")
                        status = "answered"
                if re.search(r"分类|classif|label|species|物种", low) and self.classification_res:
                    evidence.append("artifacts/classification.json")
                    status = "answered"
                if re.search(r"趋势|时间|trend|time", low) and self.time_res:
                    evidence.append("artifacts/time_series.json")
                    status = "answered"
                if re.search(r"图表|可视化|chart|plot|figure|图", low) and self.charts:
                    evidence += [c["file"] for c in self.charts[:3]]
                    status = "answered"
                if re.search(r"查询|sql|数据库|database", low) and self.sql_queries:
                    evidence.append("artifacts/sql_queries.json")
                    status = "answered"
                if re.search(r"报告|report|说明", low):
                    evidence.append("report.md")
                    status = "answered"
                if not evidence and self.conclusions:
                    evidence = [self.conclusions[0]["id"]]
                    status = "partial"
                if not self.conclusions and not evidence:
                    status = "not_computable"
                    evidence = ["TASK_NOT_COMPUTABLE: no computable conclusion from supplied materials"]
                coverage.append({"ask": ask, "status": status,
                                 "evidence": sorted(set(evidence))})
            self.task_coverage = coverage
            write_json(os.path.join(self.art_dir, "task_coverage.json"), coverage)
            self.artifact("task_coverage", os.path.join(self.art_dir, "task_coverage.json"),
                          "task_coverage", ["conclusions"])
            return {"asks": len(coverage),
                    "answered": sum(1 for c in coverage if c["status"] == "answered"),
                    "partial": sum(1 for c in coverage if c["status"] == "partial"),
                    "not_computable": sum(1 for c in coverage if c["status"] == "not_computable")}

        self.step("task_coverage", s_coverage)

        def s_synthesis():
            plan, chart_map, uncertainty, headline = build_synthesis(
                self.case_id, self.steps, self.lineage, self.conclusions,
                self.charts, self.task_coverage, self.verification,
                self.sensitivity, self.assumptions, reg_res,
                self.classification_res, self.describe_all.get(primary, {}),
                self.accounting, primary, self.decisions_input)
            self.analysis_plan = plan
            self.chart_conclusion_map = chart_map
            self.uncertainty_summary = uncertainty
            self.headline_answers = headline
            write_json(os.path.join(self.art_dir, "analysis_plan.json"), plan)
            self.artifact("analysis_plan", os.path.join(self.art_dir, "analysis_plan.json"),
                          "synthesis", ["conclusions", "task_coverage"])
            write_json(os.path.join(self.art_dir, "chart_conclusion_map.json"), chart_map)
            self.artifact("chart_conclusion_map",
                          os.path.join(self.art_dir, "chart_conclusion_map.json"),
                          "synthesis", ["charts", "conclusions"])
            write_json(os.path.join(self.art_dir, "uncertainty_summary.json"), uncertainty)
            self.artifact("uncertainty_summary",
                          os.path.join(self.art_dir, "uncertainty_summary.json"),
                          "synthesis", ["conclusions", "verification", "sensitivity"])
            write_json(os.path.join(self.art_dir, "headline_answers.json"), headline)
            self.artifact("headline_answers",
                          os.path.join(self.art_dir, "headline_answers.json"),
                          "synthesis", ["task_coverage", "conclusions"])
            # conclusions now carry interpretation/grading/chart links
            write_json(os.path.join(self.art_dir, "conclusions.json"), self.conclusions)
            return {"plan_steps": len(plan["steps"]),
                    "grade_counts": uncertainty["counts"],
                    "charts_supporting": chart_map["coverage"]["charts_supporting"],
                    "headline_answers": len(headline)}

        self.step("synthesis", s_synthesis)

        def s_report():
            ctx = {
                "case_id": self.case_id, "input_files": self.input_files,
                "accounting": self.accounting, "describe": self.describe_all,
                "conclusions": self.conclusions, "charts": self.charts,
                "decisions": self.decisions,
                "analysis_chain": self.analysis_chain,
                "task_coverage": self.task_coverage,
                "decision_points": self.decision_points,
                "analysis_plan": self.analysis_plan,
                "chart_conclusion_map": self.chart_conclusion_map,
                "uncertainty_summary": self.uncertainty_summary,
                "headline_answers": self.headline_answers,
                "assumptions": self.assumptions,
                "regression": reg_res,
                "sensitivity": self.sensitivity,
                "verification": self.verification,
                "ablation": self.ablation,
                "failure_branches": self.failure_branches,
                "limitations": self.limitations + [
                    "方法选择使用声明式启发规则（|skew|≤1 且 |超额峰度|≤2 视为近似正态），Jarque-Bera 结果一并报告；启发规则不是正态性证明。",
                    "异常与缺失处理按 decision_points.json 的已选策略执行；备选策略的标题指标已预计算，可据此复核敏感性。",
                ],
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
                "analysis_plan": self.analysis_plan,
                "reason_codes": REASON_CODES,
            })
            write_json(os.path.join(self.out_dir, "lineage.json"), self.lineage)
            write_json(os.path.join(self.out_dir, "run_log.json"), {
                "case_id": self.case_id, "status": self.status,
                "steps": self.steps, "input_files": self.input_files,
                "finished_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
            })
            anomalies_obj = {}
            anomalies_path = os.path.join(self.art_dir, "anomalies.json")
            if os.path.exists(anomalies_path):
                anomalies_obj = read_json(anomalies_path)
            report_text = ""
            report_path = os.path.join(self.out_dir, "report.md")
            if os.path.exists(report_path):
                report_text, _enc = read_text_fallback(report_path)
            artifact_manifest = []
            for name, lin in sorted(self.lineage.items()):
                p = os.path.join(self.out_dir, lin["artifact"])
                artifact_manifest.append({
                    "name": name, "file": lin["artifact"], "step": lin["step"],
                    "inputs": lin["inputs"],
                    "sha256": sha256_file(p) if os.path.exists(p) else None,
                    "size": os.path.getsize(p) if os.path.exists(p) else None,
                })
            reproduction = {
                "command": "python3 /skills/weekly-skill/scripts/analysis_agent.py bootstrap "
                           "--case /input/case.json --input-dir /input --out /app/output --work /app/work",
                "verify_command": "python3 /skills/weekly-skill/scripts/analysis_agent.py verify "
                                  "--case /input/case.json --input-dir /input --out /app/output --work /app/work",
                "selected_decisions": self.decisions_input,
                "input_files": self.input_files,
                "artifact_manifest": artifact_manifest,
            }
            self.semantic = {
                "analysis_summary": {
                    "primary_table": primary,
                    "tables": sorted(self.tables.keys()),
                    "analysis_rows": len(rows),
                    "conclusions": len(self.conclusions),
                    "charts": len(self.charts),
                    "headline": [c["claim"] for c in self.conclusions[:8]],
                    "headline_answers": self.headline_answers,
                    "conclusion_grade_counts": (self.uncertainty_summary or {}).get("counts"),
                    "task_coverage": self.task_coverage,
                },
                "results": self.conclusions,
                "conclusions": self.conclusions,
                "statistics": self.describe_all.get(primary, {}),
                "group_comparisons": groups_res,
                "correlations": {"top": corr_res, "pairs_computed": corr_total},
                "regression": reg_res if reg_res else {"code": reg_dec.get("code"),
                                                       "detail": reg_dec.get("detail")},
                "classification": self.classification_res or {"code": "NO_TARGET",
                                                               "detail": "no categorical classification target identified"},
                "time_series": self.time_res or {"code": "NO_TARGET",
                                                 "detail": "no datetime series identified"},
                "sql_queries": self.sql_queries,
                "charts": self.charts,
                "cleaned_data": {
                    "analysis_dataset": {"file": "artifacts/analysis_dataset.csv",
                                         "rows": len(rows),
                                         "preview": rows[:5]},
                    "tables": {name: {"file": f"artifacts/cleaned_{name}.csv",
                                      "accounting": acc,
                                      "preview": self.cleaned.get(name, [])[:3]}
                               for name, acc in self.accounting.items()},
                },
                "report": {"file": "report.md", "markdown": report_text},
                "quality_checks": {"file": "self_check.json",
                                   "note": "filled with recomputed checks after self-check step"},
                "anomalies": anomalies_obj,
                "methods": {"decisions": self.decisions,
                            "decision_points": self.decision_points,
                            "selected_decisions": self.decisions_input,
                            "reason_codes": REASON_CODES,
                            "field_alignment": self.alignment,
                            "join_info": self.join_info},
                "limitations": self.limitations,
                "evidence": {"lineage": self.lineage, "input_files": self.input_files,
                             "analysis_chain": self.analysis_chain,
                             "conclusion_evidence": [
                                 {"id": c.get("id"), "artifact": c.get("artifact"),
                                  "pointer": c.get("evidence_pointer")} for c in self.conclusions],
                             "reproduction": reproduction},
                "data_profile": profiles,
                "field_alignment": self.alignment,
                "step_ledger": {"steps": self.steps, "decisions": self.decisions,
                                "analysis_chain": self.analysis_chain},
                "analysis_chain": self.analysis_chain,
                "task_coverage": self.task_coverage,
                "decision_points": self.decision_points,
                "analysis_plan": self.analysis_plan,
                "chart_conclusion_map": self.chart_conclusion_map,
                "uncertainty_summary": self.uncertainty_summary,
                "headline_answers": self.headline_answers,
                "code": {"driver": "scripts/analysis_agent.py",
                         "reproduction": reproduction,
                         "sql_file": "artifacts/queries.sql" if self.sql_queries else None},
                "assumptions": self.assumptions,
                "diagnostics": (reg_res or {}).get("diagnostics") or
                               {"code": "NO_REGRESSION", "detail": "regression did not run; see failure_branches"},
                "sensitivity": self.sensitivity,
                "verification": self.verification,
                "ablation": self.ablation,
                "failure_branches": self.failure_branches,
                "reproduction": reproduction,
                "artifacts": artifact_manifest,
            }
            self.write_result()
            return {"status": self.status}

        self.step("finalize", s_finalize)

        def s_selfcheck():
            checks = run_self_checks(self.out_dir, self.case_path)
            write_json(os.path.join(self.out_dir, "self_check.json"), checks)
            self.semantic["quality_checks"] = checks
            self.semantic["step_ledger"] = {"steps": self.steps,
                                            "decisions": self.decisions,
                                            "analysis_chain": self.analysis_chain}
            self.write_result()
            # Refresh ledger/log so they include finalize + self_check steps.
            write_json(os.path.join(self.out_dir, "step_ledger.json"), {
                "case_id": self.case_id, "plan": [s["id"] for s in self.steps],
                "steps": self.steps, "decisions": self.decisions,
                "analysis_chain": self.analysis_chain,
                "decision_points": self.decision_points,
                "task_coverage": self.task_coverage,
                "analysis_plan": self.analysis_plan,
                "headline_answers": self.headline_answers,
                "reason_codes": REASON_CODES,
            })
            write_json(os.path.join(self.out_dir, "lineage.json"), self.lineage)
            write_json(os.path.join(self.out_dir, "run_log.json"), {
                "case_id": self.case_id, "status": self.status,
                "steps": self.steps, "input_files": self.input_files,
                "selected_decisions": self.decisions_input,
                "finished_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
            })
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
        # Evidence pointers must resolve inside the cited artifact files.
        bad_pointers = []
        artifact_cache = {}
        for c in conclusions:
            art = c.get("artifact")
            ptr = c.get("evidence_pointer")
            if not art or not ptr:
                continue
            apath = os.path.join(out_dir, art)
            if not os.path.exists(apath):
                bad_pointers.append(f"{c.get('id')}: missing {art}")
                continue
            if art.endswith(".json"):
                if art not in artifact_cache:
                    artifact_cache[art] = read_json(apath)
                if not json_pointer_exists(artifact_cache[art], ptr):
                    bad_pointers.append(f"{c.get('id')}: {art}{ptr}")
        add("evidence_pointers_resolve", not bad_pointers,
            "; ".join(bad_pointers[:5]) if bad_pointers else "all conclusion evidence pointers resolve")
    # v3 structural checks: real chain, decisions, coverage, PNG previews.
    chain = result.get("analysis_chain") or []
    add("analysis_chain_nonempty", len(chain) >= 5,
        f"{len(chain)} chained steps recorded")
    dps = result.get("decision_points") or []
    add("decision_points_precomputed",
        len(dps) >= 3 and all(d.get("alternatives") for d in dps),
        f"{len(dps)} decision points with alternatives")
    coverage = result.get("task_coverage") or []
    add("task_coverage_present", len(coverage) >= 1,
        f"{len(coverage)} task asks mapped")
    pngs = []
    charts_dir = os.path.join(out_dir, "artifacts", "charts")
    if os.path.isdir(charts_dir):
        pngs = [f for f in os.listdir(charts_dir) if f.endswith(".png")]
    png_ok = True
    for f in pngs:
        with open(os.path.join(charts_dir, f), "rb") as fh:
            if fh.read(8) != b"\x89PNG\r\n\x1a\n":
                png_ok = False
    add("chart_png_previews", png_ok and (len(pngs) >= 1 or not os.path.isdir(charts_dir)),
        f"{len(pngs)} PNG previews with valid signatures")
    nonnull = sum(1 for f in fields if result.get(f) is not None)
    add("contract_fields_derived", nonnull >= max(1, len(fields) - len(result.get("unfilled_contract_fields", []))),
        f"{nonnull}/{len(fields)} contract fields carry derived content")
    # v4 checks: multiplicity consistency, conclusion-number reconciliation,
    # dual-path agreement, errorbar chart recompute, traceability presence.
    groups_path = os.path.join(out_dir, "artifacts", "group_comparisons.json")
    if os.path.exists(groups_path):
        gres = read_json(groups_path)
        okm, detm = True, []
        for e in gres.get("numeric_by_group", []):
            t = e.get("test") or {}
            if t.get("p") is not None and t.get("p_holm_family") is not None:
                if t["p_holm_family"] + 1e-9 < t["p"]:
                    okm = False
                    detm.append(f"{e['value_column']} by {e['group_column']}: Holm < raw")
                expect = t["p_holm_family"] < 0.05
                if e.get("significant_holm_family_0.05") != expect:
                    okm = False
                    detm.append(f"{e['value_column']} by {e['group_column']}: Holm flag mismatch")
        add("multiplicity_consistency", okm,
            "; ".join(detm[:4]) if detm else "Holm-adjusted p >= raw p and flags consistent")
    corr_path = os.path.join(out_dir, "artifacts", "correlations.json")
    if os.path.exists(corr_path) and os.path.exists(concl_path):
        corr_obj = read_json(corr_path)
        conclusions = read_json(concl_path)
        by_pair = {(e["x"], e["y"]): e for e in corr_obj.get("top", [])}
        okn, detn = True, []
        for c in conclusions:
            if c.get("evidence_step") != "correlations":
                continue
            tr = c.get("traceability") or {}
            e = by_pair.get((tr.get("x"), tr.get("y")))
            if e is None:
                okn = False
                detn.append(f"{c.get('id')}: pair not in correlations.json")
                continue
            res = e.get(e["chosen"]) or {}
            stat = c.get("statistic") or {}
            coef_c = stat.get("r") if e["chosen"] == "pearson" else stat.get("rho")
            coef_e = res.get("r") if e["chosen"] == "pearson" else res.get("rho")
            if coef_c is None or coef_e is None or abs(coef_c - coef_e) > 1e-6:
                okn = False
                detn.append(f"{c.get('id')}: coefficient {coef_c} != artifact {coef_e}")
            if c.get("significant_adjusted") != e.get("significant_bh_0.05"):
                okn = False
                detn.append(f"{c.get('id')}: BH flag mismatch")
        add("conclusion_numbers_match", okn,
            "; ".join(detn[:4]) if detn else "conclusion coefficients/BH flags match correlations.json")
        missing_tr = [c.get("id") for c in conclusions
                      if c.get("evidence_step") in ("group_comparisons", "correlations", "regression")
                      and not c.get("traceability")]
        add("traceability_present", not missing_tr,
            f"missing traceability: {missing_tr}" if missing_tr
            else "all statistical conclusions carry traceability blocks")
    ver_path = os.path.join(out_dir, "artifacts", "verification.json")
    if os.path.exists(ver_path):
        ver = read_json(ver_path)
        add("dual_path_agreement", ver.get("n_disagree", 1) == 0,
            f"{ver.get('n_checks')} checks, {ver.get('n_disagree')} disagreements")
    chart_data_path = os.path.join(out_dir, "artifacts", "chart_data.json")
    dataset_path = os.path.join(out_dir, "artifacts", "analysis_dataset.csv")
    if os.path.exists(chart_data_path) and os.path.exists(dataset_path):
        chart_data = read_json(chart_data_path)
        eb_keys = [k for k in chart_data if k.startswith("errorbar_")]
        if eb_keys:
            rows_ds, _ = read_delimited(dataset_path)
            okc, detc = True, []
            for k in eb_keys:
                d = chart_data[k]
                groups = group_values(rows_ds, d["group_column"], d["value_column"])
                for s in d["stats"]:
                    vals = groups.get(s["group"], [])
                    if not vals or abs(mean(vals) - s["mean"]) > 1e-4 * max(1, abs(s["mean"])):
                        okc = False
                        detc.append(f"{k}:{s['group']} mean mismatch")
            add("errorbar_chart_recompute", okc,
                "; ".join(detc[:4]) if detc else "errorbar means recomputed from analysis_dataset.csv match")
    # v5 checks: plan completeness, interpretation, chart map, uncertainty
    # consistency, headline answers.
    plan_path = os.path.join(out_dir, "artifacts", "analysis_plan.json")
    if os.path.exists(plan_path):
        plan = read_json(plan_path)
        plan_steps = plan.get("steps") or []
        plan_ids = [p.get("step") for p in plan_steps]
        result_step_ids = [s.get("id") for s in result.get("steps") or []]
        missing_in_plan = [s for s in result_step_ids if s not in plan_ids]
        order = {sid: i for i, sid in enumerate(plan_ids)}
        bad_deps = []
        for p in plan_steps:
            for dep in p.get("depends_on") or []:
                if dep not in order or order[dep] >= order[p["step"]]:
                    bad_deps.append(f"{p['step']}->{dep}")
        criteria_ok = all(p.get("completion_criteria") for p in plan_steps)
        add("analysis_plan_complete",
            bool(plan_steps) and not missing_in_plan and not bad_deps and criteria_ok,
            f"{len(plan_steps)} planned steps; missing={missing_in_plan}; bad_deps={bad_deps[:4]}; criteria={'ok' if criteria_ok else 'missing'}")
    else:
        add("analysis_plan_complete", False, "artifacts/analysis_plan.json missing")
    if os.path.exists(concl_path):
        conclusions = read_json(concl_path)
        stat_steps = ("group_comparisons", "correlations", "regression",
                      "classification", "time_series")
        uninterpreted = [c.get("id") for c in conclusions
                         if c.get("evidence_step") in stat_steps
                         and not ((c.get("interpretation") or {}).get("effect_magnitude")
                                  and (c.get("interpretation") or {}).get("practical_meaning")
                                  and (c.get("interpretation") or {}).get("direct_answer")
                                  and c.get("strength_grade"))]
        add("conclusions_interpreted", not uninterpreted,
            f"missing interpretation/grade: {uninterpreted}" if uninterpreted
            else f"all {len(conclusions)} conclusions interpreted and graded")
        cmap_path = os.path.join(out_dir, "artifacts", "chart_conclusion_map.json")
        if os.path.exists(cmap_path):
            cmap = read_json(cmap_path)
            concl_ids = {c.get("id") for c in conclusions}
            bad_map = []
            mapped_files = set()
            for e in cmap.get("charts", []):
                mapped_files.add(e.get("file"))
                for cid in e.get("supports_conclusions") or []:
                    if cid not in concl_ids:
                        bad_map.append(f"{e.get('file')}->{cid}")
                if e.get("role") == "supporting" and not e.get("supports_conclusions"):
                    bad_map.append(f"{e.get('file')}: supporting without conclusions")
            specs_path = os.path.join(out_dir, "artifacts", "chart_specs.json")
            if os.path.exists(specs_path):
                spec_files = {f"artifacts/charts/{f}" for f in
                              (os.listdir(charts_dir) if os.path.isdir(charts_dir) else [])
                              if f.endswith(".svg")}
                unmapped = sorted(spec_files - mapped_files)
                if unmapped:
                    bad_map.append(f"unmapped charts: {unmapped[:4]}")
            for c in conclusions:
                for f in c.get("supporting_charts") or []:
                    if f not in mapped_files:
                        bad_map.append(f"{c.get('id')}: chart {f} not in map")
            add("chart_conclusion_map_consistent", not bad_map,
                "; ".join(bad_map[:4]) if bad_map
                else f"{len(mapped_files)} charts mapped; conclusion chart links resolve")
        else:
            add("chart_conclusion_map_consistent", False,
                "artifacts/chart_conclusion_map.json missing")
        unc_path = os.path.join(out_dir, "artifacts", "uncertainty_summary.json")
        if os.path.exists(unc_path):
            unc = read_json(unc_path)
            by_id = {c.get("id"): c.get("strength_grade") for c in conclusions}
            mism = [ce.get("id") for ce in unc.get("conclusions", [])
                    if by_id.get(ce.get("id")) != ce.get("grade")]
            counts = unc.get("counts") or {}
            counts_ok = sum(counts.values()) == len(conclusions)
            add("uncertainty_summary_consistent", not mism and counts_ok,
                f"grade mismatches={mism[:4]}; counts_sum={sum(counts.values())} vs conclusions={len(conclusions)}")
        else:
            add("uncertainty_summary_consistent", False,
                "artifacts/uncertainty_summary.json missing")
    headline = result.get("headline_answers") or []
    coverage = result.get("task_coverage") or []
    add("headline_answers_present",
        len(headline) == len(coverage) and all((h.get("answer") or "").strip() for h in headline)
        and (len(headline) >= 1 or not coverage),
        f"{len(headline)} headline answers for {len(coverage)} task asks")
    passed = all(c["passed"] for c in checks)
    return {"passed": passed, "checks": checks,
            "note": "recomputed from delivered files, not from in-memory state"}


# ---------------------------------------------------------------- CLI

def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("bootstrap", "init", "run", "build", "options", "decide", "fill", "verify"):
        p = sub.add_parser(name)
        p.add_argument("--case", default="/input/case.json")
        p.add_argument("--input-dir", default="/input")
        p.add_argument("--out", default="/app/output")
        p.add_argument("--work", default="/app/work")
        p.add_argument("--decisions", default=None,
                       help="JSON file with decision overrides")
        p.add_argument("--outlier-policy", default=None,
                       choices=["keep_flagged", "exclude_iqr", "winsorize_iqr"])
        p.add_argument("--missing-policy", default=None,
                       choices=["complete_case", "median_mode_impute"])
        p.add_argument("--grouping-dimension", default=None)
        p.add_argument("--test-family", default=None,
                       choices=["rule_selected", "parametric", "nonparametric"])
        p.add_argument("--model-choice", default=None,
                       choices=["cv_selected", "ols_only", "ridge_only"])
    args = ap.parse_args()

    decisions = {}
    decisions_path = args.decisions or os.path.join(args.work, "decisions.json")
    if decisions_path and os.path.exists(decisions_path):
        try:
            decisions.update(read_json(decisions_path))
        except Exception:
            pass
    for attr, key in (("outlier_policy", "outlier_policy"),
                      ("missing_policy", "missing_policy"),
                      ("grouping_dimension", "grouping_dimension"),
                      ("test_family", "test_family"),
                      ("model_choice", "model_choice")):
        val = getattr(args, attr)
        if val:
            decisions[key] = val

    try:
        os.makedirs(args.out, exist_ok=True)
        probe = os.path.join(args.out, ".write_probe")
        with open(probe, "w") as f:
            f.write("ok")
        os.remove(probe)
    except OSError as e:
        print(f"OUTPUT NOT WRITABLE: {e}", file=sys.stderr)
        return 2

    pipe = Pipeline(args.case, args.input_dir, args.out, args.work, decisions)
    if args.cmd in ("bootstrap", "init", "run", "build", "decide"):
        if args.cmd == "decide":
            os.makedirs(args.work, exist_ok=True)
            write_json(os.path.join(args.work, "decisions.json"), pipe.decisions_input)
        status = pipe.run()
        result = read_json(os.path.join(args.out, "result.json"))
        label = args.cmd.upper()
        print(f"{label}: status={result.get('status')} conclusions={len(pipe.conclusions)} "
              f"charts={len(pipe.charts)} steps="
              f"{[s['id'] + ':' + s['status'] for s in pipe.steps]} "
              f"unfilled={result.get('unfilled_contract_fields')}")
        print("DECISIONS: " + json.dumps(pipe.decisions_input, ensure_ascii=False))
        return 0
    if args.cmd == "options":
        dp_path = os.path.join(args.out, "artifacts", "decision_points.json")
        if not os.path.exists(dp_path):
            pipe.run()
        points = read_json(dp_path)
        for d in points:
            print(f"DECISION {d['id']}: selected={d['selected']}")
            for alt in d.get("alternatives", []):
                print(f"  - {alt['id']}: {json.dumps(alt.get('effect', {}), ensure_ascii=False)}")
        print("To override, run decide with e.g. --outlier-policy exclude_iqr "
              "--missing-policy median_mode_impute")
        return 0
    if args.cmd == "fill":
        # Re-fill contract from existing result semantic snapshot if present.
        result_path = os.path.join(args.out, "result.json")
        if os.path.exists(result_path):
            old = read_json(result_path)
            pipe.semantic = {k: old[k] for k in old if k in ALIASES or k in pipe.fields}
            pipe.status = old.get("status", "partial")
            pipe.limitations = old.get("limitations", [])
            # restore synthesis/coverage state so write_result keeps the
            # top-level evidence keys instead of blanking them
            pipe.analysis_plan = old.get("analysis_plan") or {}
            pipe.chart_conclusion_map = old.get("chart_conclusion_map") or {}
            pipe.uncertainty_summary = old.get("uncertainty_summary") or {}
            pipe.headline_answers = old.get("headline_answers") or []
            pipe.task_coverage = old.get("task_coverage") or []
            pipe.analysis_chain = old.get("analysis_chain") or []
            pipe.decision_points = old.get("decision_points") or []
            pipe.steps = [{"id": s.get("id"), "status": s.get("status")}
                          for s in old.get("steps") or []]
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
