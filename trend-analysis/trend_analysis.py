#!/usr/bin/env python3
"""Research frontier & trend analysis — driver (v5).

v5 is a defect-repair release on the v4 judgment layer (no new
artifact types): hex-encoded PDF text is decoded instead of
silently losing source papers; PDF publication years are
cue-anchored instead of first-year-in-text; corpora with no
baseline window stage as indeterminate instead of emerging;
verify recomputes stages against the effective config the
computation actually used; representative picks fix a reversed
velocity tie-break, stop calling a declining line's latest work
a frontier marker, and stop claiming a velocity criterion when
citation counts are absent; rename candidates require two
independent evidence channels with distinctive-token similarity
(generic head nouns no longer fake renames); abandoned-topic
detection uses the small-n support rule; open-question clusters
form on content tokens, not limitation boilerplate; frontier
novelty is gated on a comparison basis; trend claims quote
verbatim sentences mentioning the term, not just titles.

v3 adds a mechanical mining layer: init extracts analyzable
records from the case materials (JSON/CSV/BibTeX/RIS/Markdown/PDF
text), mines terms, protocol lines and open questions, and runs
the full computation immediately — the agent adjudicates via a
review checklist instead of hand-transcribing the corpus. New
evidence blocks: term x year matrix with per-term growth and
inflections, three-window hotspot migration, cooling signals,
method evolution, stage periods with per-period representatives,
term lifecycle, counter-records, rename candidates, graded
forecasts (data-supported / qualitative scenario / indeterminable),
and claims carrying data anchors + verbatim evidence quotes.

Computes the numbers behind every trend claim and assembles the case
deliverables: yearly volume/share/growth with slope CIs and gated
inflections, term bursts with rate CIs and signal grades, maturity
staging with stated criteria, saturation and changepoint candidates,
date-caliber and alias sensitivity, citation velocity, concentration,
per-stage representatives with rationale, gap *candidates* scored by
independence-surprise (never gap claims — those require the
exclusion-evidence procedure in SKILL.md), interval forecasts labelled
as extrapolations, a claims register anchoring every statement to
record ids, and an evidence matrix accounting for every input record
exactly once.

Subcommands:
    init    --case case.json --input-dir DIR --work-dir DIR
            --out-dir DIR
            Mine the materials, write records.json/config.json/
            mining.json/review_checklist.md to the work dir, and
            write the full provisional artifact set to out-dir.
    build   --records records.json [--config config.json]
            [--case case.json] [--mining mining.json]
            [--overrides overrides.json] --out-dir DIR
            Full computation -> result.json, trend_tables.json,
            trend_report.md, evidence_matrix.json, claims.json.
            Any failure still writes a field-complete partial set.
    verify  --out-dir DIR [--case case.json]
            Independently recompute from the delivered files and check
            contract completeness, conservation, claim anchors, stage
            criteria, gap-claim evidence, forecast grades, data
            anchors, mining accounting, and status honesty. Exit 0
            only if every check passes.

Legacy mode (v1 compatible):
    trend_analysis.py records.json [--config c.json]
        [--out-json trend_tables.json] [--out-md trend_report.md]

Standard library only. Deterministic: same input + same config ->
byte-identical output.
"""

import argparse
import json
import re
import math
import os
import sys
import traceback
from collections import Counter, defaultdict

T_CRIT_95 = {1: 12.706, 2: 4.303, 3: 3.182, 4: 2.776, 5: 2.571,
             6: 2.447, 7: 2.365, 8: 2.306, 9: 2.262, 10: 2.228,
             11: 2.201, 12: 2.179, 13: 2.160, 14: 2.145, 15: 2.131,
             16: 2.120, 17: 2.110, 18: 2.101, 19: 2.093, 20: 2.086,
             21: 2.080, 22: 2.074, 23: 2.069, 24: 2.064, 25: 2.060,
             26: 2.056, 27: 2.052, 28: 2.048, 29: 2.045, 30: 2.042}


def t_crit(df):
    if df <= 0:
        return 1.96
    return T_CRIT_95.get(df, 1.96)


def wilson_ci(k, n, z=1.96):
    """Wilson score interval for a binomial proportion."""
    if n <= 0:
        return (0.0, 1.0)
    p = k / n
    denom = 1.0 + z * z / n
    center = (p + z * z / (2 * n)) / denom
    half = (z / denom) * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return (max(0.0, center - half), min(1.0, center + half))


def diff_ci_newcombe(k1, n1, k2, n2):
    """CI for p1 - p2 by Newcombe's method from Wilson bounds."""
    p1 = k1 / n1 if n1 else 0.0
    p2 = k2 / n2 if n2 else 0.0
    l1, u1 = wilson_ci(k1, n1)
    l2, u2 = wilson_ci(k2, n2)
    d = p1 - p2
    lo = d - math.sqrt((p1 - l1) ** 2 + (u2 - p2) ** 2)
    hi = d + math.sqrt((u1 - p1) ** 2 + (p2 - l2) ** 2)
    return (round(lo, 4), round(hi, 4))


def ols_slope(xs, ys):
    """OLS slope with standard error and 95% CI. Returns dict or None."""
    n = len(xs)
    if n < 3:
        return None
    xbar = sum(xs) / n
    ybar = sum(ys) / n
    sxx = sum((x - xbar) ** 2 for x in xs)
    if sxx == 0:
        return None
    sxy = sum((x - xbar) * (y - ybar) for x, y in zip(xs, ys))
    slope = sxy / sxx
    intercept = ybar - slope * xbar
    sse = sum((y - (intercept + slope * x)) ** 2 for x, y in zip(xs, ys))
    if n > 2:
        s2 = sse / (n - 2)
        se = math.sqrt(s2 / sxx) if sxx > 0 else 0.0
    else:
        s2, se = 0.0, 0.0
    tc = t_crit(n - 2)
    return {"slope": round(slope, 6), "se": round(se, 6),
            "ci95": [round(slope - tc * se, 6), round(slope + tc * se, 6)],
            "intercept": round(intercept, 6), "n_points": n,
            "residual_sd": round(math.sqrt(s2), 6),
            "xbar": xbar, "sxx": sxx}


def predict_interval(fit, x0):
    """OLS prediction interval at x0 (normal approx via t)."""
    if fit is None:
        return None
    n = fit["n_points"]
    yhat = fit["intercept"] + fit["slope"] * x0
    if n <= 2 or fit["sxx"] == 0:
        return {"year": x0, "point": round(yhat, 4), "pi95": None}
    s = fit["residual_sd"]
    se_pred = s * math.sqrt(1 + 1 / n + (x0 - fit["xbar"]) ** 2 / fit["sxx"])
    tc = t_crit(n - 2)
    return {"year": x0, "point": round(yhat, 4),
            "pi95": [round(yhat - tc * se_pred, 4),
                     round(yhat + tc * se_pred, 4)]}


# ---------------------------------------------------------------- case I/O

def load_case(path):
    """Extract case_id and output_contract field names liberally."""
    case = {"case_id": None, "contract_fields": [], "raw_keys": [],
            "research_question": None, "protocol": None}
    if not path:
        return case
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    if not isinstance(data, dict):
        return case
    case["raw_keys"] = sorted(data.keys())
    for k in ("case_id", "caseId", "id", "caseID"):
        if data.get(k) is not None:
            case["case_id"] = str(data[k])
            break

    def find_contract(obj):
        if isinstance(obj, dict):
            for k, v in obj.items():
                if k in ("output_contract", "outputContract", "contract"):
                    return v
            for v in obj.values():
                r = find_contract(v)
                if r is not None:
                    return r
        elif isinstance(obj, list):
            for v in obj:
                r = find_contract(v)
                if r is not None:
                    return r
        return None

    contract = find_contract(data)
    fields = []
    if isinstance(contract, list):
        for item in contract:
            if isinstance(item, str):
                fields.append(item)
            elif isinstance(item, dict):
                for k in ("name", "field", "key", "id"):
                    if item.get(k):
                        fields.append(str(item[k]))
                        break
    elif isinstance(contract, dict):
        fields = [str(k) for k in contract.keys()]
    case["contract_fields"] = fields
    for k in ("research_question", "question", "task", "title"):
        if isinstance(data.get(k), str) and data[k].strip():
            case["research_question"] = data[k].strip()[:500]
            break
    for k in ("protocol", "screening_protocol", "search_protocol",
              "screening", "constraints"):
        if data.get(k) is not None:
            case["protocol"] = data[k]
            break
    return case


def _norm_key(s):
    return "".join(ch for ch in str(s).lower() if ch.isalnum())


def _tokens(s):
    """Tokenize for contract matching: ASCII words plus CJK bigrams
    (v2 treated a whole CJK string as one token, so Chinese contract
    fields could never token-match)."""
    out = set()
    s = str(s).lower()
    cur = ""
    cjk = ""

    def flush_cjk():
        nonlocal cjk
        if len(cjk) == 1:
            out.add(cjk)
        for i in range(len(cjk) - 1):
            out.add(cjk[i:i + 2])
        cjk = ""

    for ch in s:
        if "\u4e00" <= ch <= "\u9fff":
            if cur:
                out.add(cur)
                cur = ""
            cjk += ch
        elif ch.isalnum():
            flush_cjk()
            cur += ch
        else:
            flush_cjk()
            if cur:
                out.add(cur)
                cur = ""
    flush_cjk()
    if cur:
        out.add(cur)
    return out


FACT_ALIASES = {
    "trend": "yearly_trend", "timetrend": "yearly_trend",
    "yearlytrend": "yearly_trend", "temporaltrend": "yearly_trend",
    "trendanalysis": "trend_report_md", "trendresult": "trend_report_md",
    "trendreport": "trend_report_md", "report": "trend_report_md",
    "evolution": "topic_evolution", "topicevolution": "topic_evolution",
    "topicstages": "stages", "stages": "stages",
    "maturitystages": "stages",
    "emergingtopics": "emerging_topics", "emerging": "emerging_topics",
    "frontiers": "frontier_assessment", "frontier": "frontier_assessment",
    "frontiertopics": "frontier_assessment",
    "researchfrontiers": "frontier_assessment",
    "decliningtopics": "declining_topics", "decline": "declining_topics",
    "representatives": "representative_works",
    "representative": "representative_works",
    "representativeworks": "representative_works",
    "representativepapers": "representative_works",
    "keypapers": "representative_works",
    "keyfindings": "conclusions", "mainfindings": "conclusions",
    "growthrate": "yearly_trend", "growthrates": "yearly_trend",
    "growth": "yearly_trend",
    "gaps": "research_gaps", "gap": "research_gaps",
    "researchgaps": "research_gaps",
    "gapcandidates": "gap_candidates",
    "evidencematrix": "evidence_matrix", "evidence": "evidence_matrix",
    "uncertainty": "uncertainties", "uncertainties": "uncertainties",
    "limitations": "limitations", "boundary": "limitations",
    "forecast": "forecasts", "forecasts": "forecasts",
    "prediction": "forecasts", "projections": "forecasts",
    "counterevidence": "counter_evidence",
    "coverage": "coverage", "methods": "methods",
    "methodology": "methods", "conclusions": "conclusions",
    "findings": "conclusions", "summary": "summary",
    "corpus": "corpus_summary", "corpussummary": "corpus_summary",
    "claims": "claims", "claimregister": "claims",
    "tables": "trend_tables", "trendtables": "trend_tables",
    "aliastable": "alias_table", "aliases": "alias_table",
    "researchquestion": "research_question",
    "protocol": "screening_protocol",
    "screeningprotocol": "screening_protocol",
    "sources": "sources", "sourcelocators": "sources",
    "changelog": "change_log", "status": "status",
    "timeline": "timeline", "recordtimeline": "timeline",
    "frontierassessment": "frontier_assessment",
    "frontierverdict": "frontier_assessment",
    "frontierjudgment": "frontier_assessment",
    "evolutionchains": "evolution_chains",
    "topicchains": "evolution_chains",
    "drivercandidates": "driver_candidates",
    "evolutiondrivers": "driver_candidates",
    "drivers": "driver_candidates",
    "baselinecomparison": "baseline_comparison",
    "gaincomparison": "baseline_comparison",
    "baseline": "baseline_comparison",
    "forecastbacktest": "forecast_backtest",
    "backtest": "forecast_backtest",
    "sourcecomposition": "source_composition",
    "coveragebreaks": "source_composition",
    "hotspotmigration": "hotspot_migration",
    "hotspots": "hotspot_migration",
    "methodevolution": "method_evolution",
    "methodsEvolution": "method_evolution",
    "stageperiods": "stage_periods", "periods": "stage_periods",
    "periodization": "stage_periods",
    "termyearmatrix": "term_year_matrix",
    "yearlymatrix": "term_year_matrix",
    "miningreport": "mining_report", "mining": "mining_report",
    "protocoladherence": "protocol_adherence",
    "adherence": "protocol_adherence",
    "openquestions": "open_questions",
    "unansweredquestions": "open_questions",
    "coolingsignals": "cooling_signals",
    "lifecycle": "term_lifecycle", "termlifecycle": "term_lifecycle",
    # Chinese contract fields (normalized keys keep CJK characters)
    "时间趋势": "yearly_trend", "年度分布": "yearly_trend",
    "产出趋势": "yearly_trend", "发文趋势": "yearly_trend",
    "趋势分析": "trend_report_md", "趋势报告": "trend_report_md",
    "研究报告": "trend_report_md", "综述": "trend_report_md",
    "主题演化": "topic_evolution", "主题演进": "topic_evolution",
    "演化分析": "topic_evolution", "主题阶段": "stages",
    "阶段划分": "stage_periods", "发展阶段": "stage_periods",
    "新兴主题": "emerging_topics", "前沿方向": "frontier_assessment",
    "研究前沿": "frontier_assessment", "前沿判定": "frontier_assessment",
    "前沿评估": "frontier_assessment", "前沿识别": "frontier_assessment",
    "前沿主题": "frontier_assessment", "新兴方向": "emerging_topics",
    "增长率": "yearly_trend", "增速": "yearly_trend",
    "主要发现": "conclusions", "核心发现": "conclusions",
    "关键发现": "conclusions",
    "演化链": "evolution_chains", "主题演化链": "evolution_chains",
    "合并分裂": "evolution_chains", "主题合并": "evolution_chains",
    "主题分裂": "evolution_chains",
    "演化动因": "driver_candidates", "变化原因": "driver_candidates",
    "驱动因素": "driver_candidates", "动因": "driver_candidates",
    "基线对照": "baseline_comparison", "增益对照": "baseline_comparison",
    "增益验证": "baseline_comparison", "对照组": "baseline_comparison",
    "预测回测": "forecast_backtest", "回测": "forecast_backtest",
    "预测验证": "forecast_backtest",
    "来源构成": "source_composition", "数据口径": "source_composition",
    "覆盖变化": "source_composition",
    "热点": "hotspot_migration",
    "热点迁移": "hotspot_migration", "热点演变": "hotspot_migration",
    "衰退主题": "declining_topics", "降温": "cooling_signals",
    "降温信号": "cooling_signals",
    "代表性工作": "representative_works", "代表作": "representative_works",
    "代表性文献": "representative_works",
    "研究空白": "research_gaps", "空白": "research_gaps",
    "研究缺口": "research_gaps", "未解问题": "open_questions",
    "开放问题": "open_questions",
    "证据矩阵": "evidence_matrix", "证据": "evidence_matrix",
    "证据回链": "evidence_matrix",
    "不确定性": "uncertainties", "局限": "limitations",
    "边界": "limitations", "限制": "limitations",
    "预测": "forecasts", "趋势预测": "forecasts",
    "结论": "conclusions", "综合结论": "conclusions",
    "摘要": "summary", "总结": "summary",
    "方法": "methods", "方法说明": "methods",
    "方法演进": "method_evolution", "方法演化": "method_evolution",
    "覆盖": "coverage", "覆盖范围": "coverage",
    "反例": "counter_evidence", "反证": "counter_evidence",
    "反面证据": "counter_evidence",
    "时间线": "timeline", "文献时间线": "timeline",
    "语料": "corpus_summary", "语料概况": "corpus_summary",
    "文献集": "corpus_summary",
    "检索协议": "screening_protocol", "筛选协议": "screening_protocol",
    "协议": "screening_protocol", "纳排": "screening_protocol",
    "协议遵循": "protocol_adherence",
    "别名表": "alias_table", "术语归并": "alias_table",
    "来源": "sources", "来源定位": "sources",
    "主题年份矩阵": "term_year_matrix", "逐年统计": "term_year_matrix",
    "生命周期": "term_lifecycle",
    "挖掘报告": "mining_report", "材料清单": "mining_report",
    "变更记录": "change_log", "状态": "status",
    "研究问题": "research_question",
    "主张": "claims", "主张登记": "claims",
    "统计表": "trend_tables", "趋势表": "trend_tables",
}


def fill_contract(contract_fields, facts):
    """Fill each contract field from facts, two tiers:
    tier 1 exact / alias (longest alias first, so a short alias like
    'evidence' cannot greedily steal 'evidence_matrix' fields);
    tier 2 token overlap >= 0.5 (CJK bigrams included), then
    substring. Unfilled fields get null and are listed."""
    filled, unfilled = {}, []
    fact_norm = {_norm_key(k): k for k in facts}
    alias_items = sorted(FACT_ALIASES.items(),
                         key=lambda kv: -len(kv[0]))
    for field in contract_fields:
        nf = _norm_key(field)
        key = None
        if nf in fact_norm:
            key = fact_norm[nf]
        elif nf in FACT_ALIASES and FACT_ALIASES[nf] in facts:
            key = FACT_ALIASES[nf]
        else:
            # tier 1b: longest alias contained in (or containing) the
            # normalized field name
            for alias, target in alias_items:
                if target not in facts:
                    continue
                if alias and (alias in nf or nf in alias) \
                        and len(alias) >= 2:
                    key = target
                    break
        if key is None:
            ft = _tokens(field)
            best, best_score = None, 0.0
            for fk in facts:
                kt = _tokens(fk)
                if not ft or not kt:
                    continue
                j = len(ft & kt) / len(ft | kt)
                if j > best_score:
                    best, best_score = fk, j
            if best is not None and best_score >= 0.5:
                key = best
            else:
                for fk in facts:
                    if nf and (nf in _norm_key(fk) or _norm_key(fk) in nf):
                        key = fk
                        break
        if key is not None and facts.get(key) is not None:
            filled[field] = facts[key]
        else:
            filled[field] = None
            unfilled.append(field)
    return filled, unfilled


# ---------------------------------------------------------------- records

def _coerce_year(v):
    if isinstance(v, bool):
        return None
    if isinstance(v, int):
        return v
    if isinstance(v, float) and v.is_integer():
        return int(v)
    if isinstance(v, str):
        s = v.strip()
        if s.isdigit() or (s[:1] == "-" and s[1:].isdigit()):
            return int(s)
        # tolerate "2023-05" / "2023/05/01" style leading year
        head = s[:4]
        if head.isdigit() and 1900 <= int(head) <= 2100:
            return int(head)
    return None


def _coerce_int(v, default=0):
    try:
        return int(v)
    except (TypeError, ValueError):
        try:
            return int(float(v))
        except (TypeError, ValueError):
            return default


def _as_list(v):
    if v is None:
        return []
    if isinstance(v, list):
        return [str(x).strip() for x in v if str(x).strip()]
    if isinstance(v, str):
        parts = [p.strip() for p in v.replace(";", ",").split(",")]
        return [p for p in parts if p]
    return [str(v).strip()] if str(v).strip() else []


def load_records(path):
    """Returns (clean, problems, input_count). Never raises on row-level
    defects; raises only when the file itself is unreadable."""
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    if isinstance(data, dict):
        records = data.get("records", data.get("items", []))
        if not isinstance(records, list):
            records = []
    elif isinstance(data, list):
        records = data
    else:
        records = []
    clean, problems = [], []
    for i, r in enumerate(records):
        if not isinstance(r, dict):
            problems.append({"id": f"row{i}", "problem": "non_object_row",
                             "value": str(type(r).__name__)})
            continue
        rid = str(r.get("id", r.get("record_id", f"row{i}")))
        year = _coerce_year(r.get("year", r.get("publication_year")))
        if year is None:
            problems.append({"id": rid, "problem": "missing_or_bad_year",
                             "value": r.get("year")})
            continue
        anchor = ""
        for k in ("source_anchor", "anchor", "locator", "doi", "url",
                  "source", "file"):
            if r.get(k):
                anchor = str(r[k])
                break
        clean.append({
            "id": rid, "year": year,
            "terms": [t.lower() for t in _as_list(r.get("terms",
                        r.get("topics", r.get("keywords", []))))],
            "citations": _coerce_int(r.get("citations",
                        r.get("citation_count", 0))),
            "venue": str(r.get("venue", r.get("journal", "")) or "").strip(),
            "authors": _as_list(r.get("authors", r.get("author", []))),
            "title": str(r.get("title", "") or ""),
            "date_type": str(r.get("date_type", "") or "").strip().lower(),
            "anchor": anchor,
            # v3: verbatim evidence carried through for claim quotes
            # and open-question mining (optional, mined or supplied)
            "quote": str(r.get("quote", "") or "")[:400],
            "text": str(r.get("text", r.get("abstract", "")) or "")[:6000],
            "term_source": str(r.get("term_source", "") or ""),
        })
    return clean, problems, len(records)


def dedupe(records):
    """Dedupe by id, then normalized title+year. Returns (kept, merges).
    Conservation: input = kept + merged-away + rejected (rejected are
    handled in load_records)."""
    kept, merges = [], []
    seen_ids, seen_titles = {}, {}
    for r in records:
        if r["id"] in seen_ids:
            merges.append({"kept": seen_ids[r["id"]], "merged": r["id"],
                           "rule": "duplicate_id"})
            continue
        tkey = None
        if r["title"].strip():
            tkey = (_norm_key(r["title"]), r["year"])
            if tkey in seen_titles:
                merges.append({"kept": seen_titles[tkey],
                               "merged": r["id"],
                               "rule": "same_title_year"})
                continue
        seen_ids[r["id"]] = r["id"]
        if tkey:
            seen_titles[tkey] = r["id"]
        kept.append(r)
    return kept, merges


def apply_aliases(records, aliases):
    if not aliases:
        return []
    variant_to_canonical = {}
    for canonical, variants in aliases.items():
        c = str(canonical).strip().lower()
        for v in variants or []:
            variant_to_canonical[str(v).strip().lower()] = c
    log = []
    for r in records:
        merged = []
        for t in r["terms"]:
            c = variant_to_canonical.get(t, t)
            if c != t:
                log.append({"record": r["id"], "from": t, "to": c})
            if c not in merged:
                merged.append(c)
        r["terms"] = merged
    return log


# ---------------------------------------------------------------- mining
# v3: mechanical extraction of analyzable records from the case
# materials, so the replay agent never has to hand-transcribe the
# corpus (the v2 delivery-layer failure: nine hand-written steps,
# outcome partial). Every mined record carries a verbatim quote and
# a file locator; every unmined file is named with a repair action.

_YEAR_RE = re.compile(r"\b(19[5-9]\d|20[0-4]\d)\b")
_DOI_RE = re.compile(r"10\.\d{4,9}/[^\s\"'<>)\]]+")

_FIELD_ALIASES = {
    "year": ("year", "publication_year", "pubyear", "date", "年份",
             "发表年", "出版年", "py"),
    "title": ("title", "ti", "标题", "篇名", "题名"),
    "authors": ("authors", "author", "au", "作者"),
    "terms": ("terms", "topics", "keywords", "keyword", "kw",
              "关键词", "主题词", "主题"),
    "citations": ("citations", "citation_count", "cited_by_count",
                  "被引", "被引次数", "引用数"),
    "venue": ("venue", "journal", "source", "jo", "期刊", "会议",
              "来源", "出版物"),
    "doi": ("doi", "do"),
    "abstract": ("abstract", "ab", "摘要", "text", "full_text",
                 "body"),
    "date_type": ("date_type", "datetype", "日期类型"),
    "id": ("id", "record_id", "key", "编号"),
}


def _field_of(d, canon):
    if not isinstance(d, dict):
        return None
    low = {str(k).strip().lower(): v for k, v in d.items()}
    for alias in _FIELD_ALIASES[canon]:
        if alias in low and low[alias] not in (None, ""):
            return low[alias]
    return None


def _looks_like_record(d):
    if not isinstance(d, dict):
        return False
    has_year = _field_of(d, "year") is not None
    has_title = _field_of(d, "title") is not None
    has_terms = _field_of(d, "terms") is not None
    return has_year and (has_title or has_terms)


def _read_text(path):
    with open(path, "rb") as f:
        data = f.read()
    for enc in ("utf-8", "utf-8-sig", "gb18030", "latin-1"):
        try:
            return data.decode(enc)
        except Exception:
            continue
    return data.decode("utf-8", errors="replace")


def _pdf_unescape(inner):
    """Unescape a PDF literal-string body (bytes): standard escapes
    and octal \\ddd. v4 only handled \\\\( \\\\) \\\\\\\\ — octal escapes
    (common for non-ASCII glyphs) leaked through as literal digits."""
    out = bytearray()
    i = 0
    while i < len(inner):
        c = inner[i:i + 1]
        if c == b"\\" and i + 1 < len(inner):
            nxt = inner[i + 1:i + 2]
            if nxt in b"01234567":
                j = i + 1
                digits = b""
                while j < len(inner) and len(digits) < 3 \
                        and inner[j:j + 1] in b"01234567":
                    digits += inner[j:j + 1]
                    j += 1
                out.append(int(digits, 8) & 0xFF)
                i = j
                continue
            out += {b"n": b"\n", b"r": b"\r", b"t": b"\t",
                    b"b": b"\b", b"f": b"\f"}.get(nxt, nxt)
            i += 2
            continue
        out += c
        i += 1
    return bytes(out)


def _pdf_decode_bytes(raw):
    """Decode extracted string bytes: UTF-16 (BOM or NUL-patterned)
    for hex-encoded CJK text, else UTF-8 with latin-1 fallback."""
    if raw.startswith(b"\xfe\xff") or raw.startswith(b"\xff\xfe"):
        try:
            return raw.decode("utf-16")
        except Exception:
            pass
    if len(raw) >= 4 and len(raw) % 2 == 0:
        zeros_odd = sum(1 for k in range(1, len(raw), 2)
                        if raw[k] == 0)
        zeros_even = sum(1 for k in range(0, len(raw), 2)
                         if raw[k] == 0)
        try:
            if zeros_odd >= len(raw) // 4 and zeros_even == 0:
                return raw.decode("utf-16-le")
            if zeros_even >= len(raw) // 4 and zeros_odd == 0:
                return raw.decode("utf-16-be")
        except Exception:
            pass
    try:
        return raw.decode("utf-8")
    except Exception:
        return raw.decode("latin-1", errors="replace")


def _pdf_text(data):
    """Minimal PDF text extraction: FlateDecode streams with literal
    and hex string operands of Tj/TJ operators. Returns (text, note).
    Honest about failure. v5: hex strings (<...>) are decoded too —
    v4 silently extracted nothing from hex-encoded PDFs (common in
    publisher and CJK PDFs), losing whole source papers."""
    import zlib
    texts = []
    pos = 0
    streams = 0
    hex_ops = 0
    while True:
        i = data.find(b"stream", pos)
        if i < 0:
            break
        j = data.find(b"endstream", i)
        if j < 0:
            break
        raw = data[i + 6:j].strip(b"\r\n")
        pos = j + 9
        streams += 1
        try:
            dec = zlib.decompress(raw)
        except Exception:
            continue
        # text-showing operators: literal Tj, hex Tj, TJ arrays
        for m in re.finditer(rb"\((?:\\.|[^\\()])*\)\s*Tj", dec):
            texts.append(m.group(0))
        for m in re.finditer(rb"<([0-9A-Fa-f][0-9A-Fa-f\s]*)>\s*Tj",
                             dec):
            hex_ops += 1
            texts.append(b"<" + m.group(1) + b">")
        for m in re.finditer(rb"\[(.*?)\]\s*TJ", dec, re.S):
            texts.append(m.group(1))
    out = []
    for t in texts:
        buf = b""
        for m in re.finditer(
                rb"\((?:\\.|[^\\()])*\)|<([0-9A-Fa-f][0-9A-Fa-f\s]*)>",
                t):
            if m.group(1) is not None:
                h = re.sub(rb"\s+", b"", m.group(1))
                if len(h) % 2:
                    h += b"0"
                try:
                    buf += bytes.fromhex(h.decode("ascii"))
                except Exception:
                    continue
            else:
                buf += _pdf_unescape(m.group(0)[1:-1])
        if buf.strip():
            out.append(_pdf_decode_bytes(buf))
    text = "\n".join(out)
    note = f"pdf streams={streams} text_ops={len(out)} hex_ops={hex_ops}"
    if not text.strip():
        note += "; no extractable text layer (scanned or encoded)"
    return text, note


_PDF_YEAR_CUES = (
    (re.compile(r"(?:©|copyright)\s*(?:©\s*)?(19[5-9]\d|20[0-4]\d)",
                re.I), "copyright line"),
    (re.compile(r"(?:published|accepted|received|available online|"
                r"发表|刊出)[^\d]{0,24}(19[5-9]\d|20[0-4]\d)", re.I),
     "publication cue"),
)


def _pdf_year(text):
    """Publication year of a mined PDF paper. v4 took the first
    year-shaped number in the text — often a cited year or a
    reference entry, silently corrupting every trend. Prefer
    cue-anchored years (copyright / published / accepted), then a
    year on the title line, then the first year (basis recorded)."""
    head = text[:4000]
    for pat, basis in _PDF_YEAR_CUES:
        m = pat.search(head)
        if m:
            return int(m.group(1)), basis
    for ln in text.splitlines()[:12]:
        if len(ln.strip()) > 15:
            m = _YEAR_RE.search(ln)
            if m:
                return int(m.group(1)), "title line"
            break
    m = _YEAR_RE.search(text)
    if m:
        return int(m.group(1)), "first year in text (verify)"
    return None, "no year found"


def _pdf_title(text):
    """Title line of a mined PDF paper: first substantial line that
    is not a banner/header (copyright, URL, DOI, received/published
    stamp, or an all-caps journal banner carrying a year)."""
    for ln in text.splitlines()[:15]:
        s = ln.strip()
        if len(s) <= 15:
            continue
        low = s.lower()
        if low.startswith(("©", "copyright", "http", "doi",
                           "received", "accepted", "published",
                           "available online")):
            continue
        letters = [c for c in s if c.isalpha()]
        if letters and _YEAR_RE.search(s) and \
                sum(1 for c in letters if c.isupper()) \
                / len(letters) > 0.8:
            continue  # journal banner line, not the title
        return s[:200]
    return ""


def _mine_json_obj(obj, source, depth=0):
    found = []
    if depth > 6:
        return found
    if isinstance(obj, dict):
        if _looks_like_record(obj):
            found.append((obj, source))
            return found
        for v in obj.values():
            found.extend(_mine_json_obj(v, source, depth + 1))
    elif isinstance(obj, list):
        for item in obj:
            found.extend(_mine_json_obj(item, source, depth + 1))
    return found


def _mine_csv_text(text, source):
    lines = [ln for ln in text.splitlines() if ln.strip()]
    if len(lines) < 2:
        return [], "csv: fewer than 2 non-empty lines"
    delim = ","
    for cand in ("\t", ";", ","):
        if cand in lines[0]:
            delim = cand
            break
    import csv as _csv
    import io as _io
    rows = list(_csv.DictReader(_io.StringIO(text), delimiter=delim))
    out = []
    for r in rows:
        if _looks_like_record(r):
            out.append((r, source))
    return out, f"csv rows={len(rows)} record-like={len(out)}"


def _mine_bibtex(text, source):
    out = []
    for m in re.finditer(r"@\w+\s*\{\s*([^,\s]+)\s*,", text):
        key = m.group(1).strip()
        # scan to the matching closing brace (entries may be
        # single-line; a \n\} regex misses those)
        depth, i = 1, m.end()
        while i < len(text) and depth > 0:
            if text[i] == "{":
                depth += 1
            elif text[i] == "}":
                depth -= 1
            i += 1
        body = text[m.end():i - 1]
        rec = {"id": key}
        for fm in re.finditer(r"(\w+)\s*=\s*[\{\"](.*?)[\}\"]\s*(?:,|$)",
                              body, re.S):
            rec[fm.group(1).lower()] = re.sub(r"\s+", " ",
                                              fm.group(2)).strip()
        if _looks_like_record(rec):
            out.append((rec, source))
    return out, f"bibtex entries={len(out)}"


def _mine_ris(text, source):
    out, cur = [], {}

    def flush():
        if cur and _looks_like_record(cur):
            out.append((dict(cur), source))

    for line in text.splitlines():
        m = re.match(r"^([A-Z][A-Z0-9])\s+-\s*(.*)$", line)
        if not m:
            continue
        tag, val = m.group(1), m.group(2).strip()
        if tag == "TY":
            flush()
            cur = {}
        elif tag == "ER":
            flush()
            cur = {}
        elif tag in ("AU", "A1"):
            cur.setdefault("authors", []).append(val)
        elif tag in ("KW",):
            cur.setdefault("keywords", []).append(val)
        elif tag in ("PY", "Y1"):
            cur["year"] = val[:4]
        elif tag in ("TI", "T1"):
            cur["title"] = val
        elif tag in ("JO", "JF", "T2"):
            cur["venue"] = val
        elif tag == "DO":
            cur["doi"] = val
        elif tag == "AB":
            cur["abstract"] = val
    flush()
    return out, f"ris records={len(out)}"


def _mine_md_tables(text, source):
    out = []
    lines = text.splitlines()
    i = 0
    while i < len(lines) - 1:
        if lines[i].strip().startswith("|") and \
                re.match(r"^\s*\|[\s:|-]+\|\s*$", lines[i + 1]):
            header = [c.strip() for c in
                      lines[i].strip().strip("|").split("|")]
            j = i + 2
            while j < len(lines) and lines[j].strip().startswith("|"):
                cells = [c.strip() for c in
                         lines[j].strip().strip("|").split("|")]
                rec = dict(zip(header, cells))
                if _looks_like_record(rec):
                    out.append((rec, f"{source}:line{j + 1}"))
                j += 1
            i = j
        else:
            i += 1
    return out, f"md-table records={len(out)}"


_REF_LINE_RE = re.compile(
    r"^\s*(?:[-*•]|\[\d+\]|\(\d+\)|\d+[.)、])\s*(.+)$")


def _mine_ref_lines(text, source):
    """Reference-list entries: lines with a year and enough text.
    Extracts year, a title-ish segment, and keeps the verbatim line
    as the evidence quote."""
    out = []
    for ln_no, line in enumerate(text.splitlines(), 1):
        m = _REF_LINE_RE.match(line)
        body = m.group(1) if m else line.strip()
        if len(body) < 30:
            continue
        ym = _YEAR_RE.search(body)
        if not ym:
            continue
        if not m:
            # unmarked prose lines need author-year or DOI evidence,
            # else protocol/method sentences become fake records
            if not re.search(r"\((?:19|20)\d{2}\)", body) \
                    and not _DOI_RE.search(body):
                continue
        if not re.search(r"[A-Za-z\u4e00-\u9fff]{4,}", body):
            continue
        year = int(ym.group(1))
        # title-ish: longest segment between year/period boundaries
        segs = re.split(r"[.。]\s+", body)
        title = max(segs, key=len) if segs else body
        if len(title) < 12:
            continue
        rec = {"year": year, "title": title.strip()[:200],
               "quote": body.strip()[:400],
               "anchor": f"{source}:line{ln_no}"}
        dm = _DOI_RE.search(body)
        if dm:
            rec["doi"] = dm.group(0)
        out.append((rec, f"{source}:line{ln_no}"))
    return out, f"ref-line records={len(out)}"


def _date_type_cue(text):
    t = str(text).lower()
    if any(k in t for k in ("preprint", "arxiv", "预印本")):
        return "preprint"
    if any(k in t for k in ("online first", "online-first", "epub",
                            "在线发表", "网络首发")):
        return "online"
    if any(k in t for k in ("issue date", "见刊", "刊期")):
        return "issue"
    return ""


def _normalize_mined(raw, source, seq):
    year = _coerce_year(_field_of(raw, "year"))
    title = str(_field_of(raw, "title") or "").strip()
    terms = _as_list(_field_of(raw, "terms"))
    terms = [str(t).strip().lower() for t in
             re.split(r"[;,；、]", ";".join(terms)) if str(t).strip()]
    authors = _as_list(_field_of(raw, "authors"))
    authors = [a.strip() for a in
               re.split(r"[;,；、]| and ", ";".join(authors)) if a.strip()]
    doi = str(_field_of(raw, "doi") or "").strip()
    rid = str(_field_of(raw, "id") or "").strip()
    if not rid:
        rid = doi if doi else f"M{seq:03d}"
    text = str(_field_of(raw, "abstract") or "").strip()
    quote = str(raw.get("quote", "") or "").strip()
    if not quote:
        quote = (title + (f" ({year})" if year else ""))[:400]
    anchor = str(raw.get("anchor", "") or source)
    dt = str(_field_of(raw, "date_type") or "").strip().lower()
    if not dt:
        dt = _date_type_cue(f"{title} {text} {quote}")
    return {
        "id": rid, "year": year, "title": title,
        "terms": terms, "authors": authors,
        "citations": _coerce_int(_field_of(raw, "citations")),
        "venue": str(_field_of(raw, "venue") or "").strip(),
        "date_type": dt, "anchor": anchor, "quote": quote,
        "text": text[:6000],
        "term_source": "supplied" if terms else "",
        "_mined_from": source,
    }


_STOP_EN = set(
    "the a an of for and in on to with using based study studies "
    "research analysis approach method methods model models data "
    "paper review survey novel new towards toward via from".split())


def _mine_terms(records):
    """For records without supplied terms, mine candidate topic
    terms from titles/abstracts: EN 2-3 grams and CJK 2-4 char
    sequences with corpus document frequency >= 2 (>= 1 for
    title-only phrases in small corpora). Returns term candidates."""
    doc_terms = []
    df = Counter()
    for r in records:
        text = f"{r.get('title', '')}. {r.get('text', '')}".lower()
        cands = set()
        words = re.findall(r"[a-z][a-z\-]{2,}", text)
        for n in (3, 2):
            for i in range(len(words) - n + 1):
                gram = words[i:i + n]
                if any(w in _STOP_EN for w in gram):
                    continue
                cands.add(" ".join(gram))
        for seq in re.findall(r"[\u4e00-\u9fff]{4,}", text):
            for n in (4, 3, 2):
                for i in range(len(seq) - n + 1):
                    cands.add(seq[i:i + n])
        doc_terms.append(cands)
        for c in cands:
            df[c] += 1
    small = len(records) < 30
    min_df = 1 if small else 2
    assigned = 0
    for r, cands in zip(records, doc_terms):
        if r["terms"]:
            continue
        ranked = sorted((c for c in cands if df[c] >= min_df),
                        key=lambda c: (-df[c], -len(c), c))
        # prefer longer phrases; drop substrings of kept phrases
        kept = []
        for c in ranked:
            if any(c in k or k in c for k in kept):
                continue
            kept.append(c)
            if len(kept) >= 5:
                break
        if kept:
            r["terms"] = kept
            r["term_source"] = "mined_title_text"
            assigned += 1
    candidates = [{"term": t, "doc_freq": c}
                  for t, c in sorted(df.items(),
                                     key=lambda kv: (-kv[1], kv[0]))[:40]
                  if c >= min_df]
    return {"records_term_mined": assigned,
            "term_candidates": candidates,
            "min_doc_freq": min_df}


_PROTOCOL_CUES = {
    "databases": ("pubmed", "scopus", "web of science", "wos",
                  "embase", "ieee", "acm", "cnki", "知网", "万方",
                  "google scholar", "arxiv", "crossref", "openalex",
                  "semantic scholar"),
    "query": ("search string", "search terms", "query", "检索式",
              "检索词", "关键词组合"),
    "search_date": ("searched on", "searched", "search date",
                    "检索日期", "检索时间", "last searched",
                    "检索于", "检索截止"),
    "inclusion": ("inclusion criteria", "included if", "纳入标准",
                  "纳入条件"),
    "exclusion": ("exclusion criteria", "excluded if", "排除标准",
                  "排除条件"),
}


def _mine_protocol(texts):
    """Extract a screening/search protocol scaffold from materials:
    verbatim lines matching protocol cues. Used for protocol-
    adherence reporting and as partial gap exclusion evidence."""
    scaffold = {k: [] for k in _PROTOCOL_CUES}
    for source, text in texts:
        for ln_no, line in enumerate(str(text).splitlines(), 1):
            low = line.lower()
            if len(line.strip()) < 8:
                continue
            for kind, cues in _PROTOCOL_CUES.items():
                if any(c in low for c in cues):
                    scaffold[kind].append(
                        {"quote": line.strip()[:300],
                         "anchor": f"{source}:line{ln_no}"})
                    # no break: one line can evidence several
                    # protocol fields (e.g. databases + search date)
    found = {k: v[:5] for k, v in scaffold.items() if v}
    return {"found": bool(found), "fields": found,
            "note": "Verbatim protocol lines mined from the "
                    "materials; the agent verifies completeness "
                    "against the case protocol before relying on "
                    "them as exclusion evidence."}


_OPENQ_CUES = (
    "future work", "future research", "remains unclear",
    "remains unknown", "not yet", "open question", "limitation",
    "limitations", "unresolved", "gap in", "little is known",
    "poorly understood", "needs further", "further investigation",
    "尚不清楚", "仍不清楚", "有待", "局限", "不足", "未解决",
    "研究空白", "鲜有研究", "缺乏", "未来研究", "进一步研究",
)


def _mine_open_questions(records):
    """Sentences in record texts that raise unanswered questions or
    limitations — the 'repeatedly raised but unanswered' gap
    signal. Clustered by shared content tokens."""
    items = []
    for r in records:
        text = f"{r.get('text', '')} {r.get('quote', '')}"
        for sent in re.split(r"(?<=[.!?。！？])\s+", text):
            s = sent.strip()
            if len(s) < 25:
                continue
            if any(c in s.lower() for c in _OPENQ_CUES):
                items.append({"record_id": r["id"], "year": r["year"],
                              "quote": s[:300],
                              "anchor": r.get("anchor", "")})
    # cluster by shared CONTENT-token overlap. v5: cue words
    # ("remains", "unclear", "limitation", ...) are stripped first —
    # v4 clustered on them, so two different open questions phrased
    # with the same limitation boilerplate merged into one falsely
    # "repeatedly raised" cluster, inflating the strongest gap
    # signal.
    cue_toks = set()
    for cue in _OPENQ_CUES:
        cue_toks |= _tokens(cue)
    cue_toks |= _STOP_EN | {
        "remains", "remain", "unclear", "unknown", "limitation",
        "limitations", "future", "work", "research", "further",
        "investigation", "needed", "needs", "poorly", "understood",
        "little", "known", "unresolved", "gap", "yet", "not",
        "question", "questions", "open", "current", "currently",
        # function words: two questions sharing only "a/that/under"
        # are not the same question
        "that", "this", "these", "those", "whether", "what", "how",
        "why", "when", "which", "can", "could", "does", "are",
        "was", "were", "been", "being", "has", "have", "had",
        "will", "would", "may", "might", "should", "under",
        "over", "between", "within", "without", "across", "during",
        "through", "against", "per", "via", "its", "their", "our",
        "than", "then", "also", "such", "into", "onto", "upon",
        "about", "after", "before", "while", "because", "due"}
    clusters = []
    for it in items:
        toks = {t for t in _tokens(it["quote"]) - cue_toks
                if len(t) >= 3 or "\u4e00" <= t[:1] <= "\u9fff"}
        placed = False
        for cl in clusters:
            if len(toks & cl["_toks"]) >= 2:
                cl["items"].append(it)
                cl["_toks"] |= toks
                placed = True
                break
        if not placed:
            clusters.append({"_toks": set(toks), "items": [it]})
    out = []
    for cl in clusters:
        recs = sorted({i["record_id"] for i in cl["items"]})
        out.append({
            "raised_by_records": recs,
            "n_records": len(recs),
            "years": sorted({i["year"] for i in cl["items"]}),
            "quotes": cl["items"][:4],
            "repeated": len(recs) >= 2,
            "status": "candidate_open_question",
            "note": "Raised in the materials; whether later records "
                    "answer it must be checked before any gap claim.",
        })
    out.sort(key=lambda x: (-x["n_records"], x["raised_by_records"]))
    return out[:15]


def mine_inputs(input_dir, case_path=None):
    """Discover and mine all case materials under input_dir.
    Returns (records, mining_report, protocol_scaffold,
    open_questions). Records are in load_records schema."""
    files = []
    if input_dir and os.path.isdir(input_dir):
        for root, dirs, names in os.walk(input_dir):
            dirs[:] = [d for d in dirs
                       if d not in ("output", "work", "__pycache__")]
            for name in sorted(names):
                files.append(os.path.join(root, name))
    if case_path and os.path.isfile(case_path) \
            and case_path not in files:
        files.append(case_path)
    raw_records, file_reports, texts = [], [], []
    seq = [0]

    def add_records(pairs, source):
        n = 0
        for raw, src in pairs:
            seq[0] += 1
            rec = _normalize_mined(raw, src, seq[0])
            raw_records.append(rec)
            n += 1
        return n

    for path in files:
        name = os.path.basename(path)
        rel = os.path.relpath(path, input_dir) if input_dir else name
        ext = os.path.splitext(name)[1].lower()
        report = {"file": rel, "kind": ext or "none",
                  "records_found": 0, "notes": []}
        try:
            if ext == ".json":
                with open(path, encoding="utf-8") as f:
                    data = json.load(f)
                pairs = _mine_json_obj(data, rel)
                report["records_found"] = add_records(pairs, rel)
                texts.append((rel, json.dumps(data, ensure_ascii=False)
                              [:20000]))
                report["notes"].append(
                    f"json record-like objects: {len(pairs)}")
                if not pairs and (path == case_path or
                                  (isinstance(data, dict) and
                                   any(k in data for k in
                                       ("aliases", "recent_years",
                                        "output_contract")))):
                    report["notes"].append(
                        "case/config file; not a record source "
                        "(expected, no repair needed)")
                    report["not_a_record_source"] = True
            elif ext in (".csv", ".tsv"):
                text = _read_text(path)
                pairs, note = _mine_csv_text(text, rel)
                report["records_found"] = add_records(pairs, rel)
                report["notes"].append(note)
                texts.append((rel, text[:20000]))
            elif ext in (".bib", ".bibtex"):
                text = _read_text(path)
                pairs, note = _mine_bibtex(text, rel)
                report["records_found"] = add_records(pairs, rel)
                report["notes"].append(note)
            elif ext in (".ris",):
                text = _read_text(path)
                pairs, note = _mine_ris(text, rel)
                report["records_found"] = add_records(pairs, rel)
                report["notes"].append(note)
            elif ext == ".pdf":
                with open(path, "rb") as f:
                    data = f.read()
                text, note = _pdf_text(data)
                report["notes"].append(note)
                texts.append((rel, text[:30000]))
                n_found = 0
                # the PDF itself is a source paper: one record
                # carrying the full text (open-question mining and
                # evidence quotes depend on it). Year/title come
                # from cue-anchored extraction (v5): the first
                # year-shaped number in a paper is often a cited
                # year, not the publication year.
                year, year_basis = _pdf_year(text)
                first = _pdf_title(text)
                # reference-list entries only after a references
                # heading (body lines with years are not records);
                # numbered headings ("7. References") count too.
                # The paper record's text stops at the heading
                # (v5): cited titles in its own reference list
                # otherwise leak into its mined terms and quotes.
                refm = re.search(
                    r"(?im)^\s*(?:\d+\.?\s*)?"
                    r"(references|bibliography|参考文献)\s*:?\s*$",
                    text)
                paper_text = text[:refm.start()] if refm else text
                if year and first:
                    add_records([({"year": year,
                                   "title": first,
                                   "abstract": paper_text[:6000],
                                   "quote": first[:400],
                                   "anchor": rel}, rel)], rel)
                    n_found += 1
                    report["notes"].append(
                        f"paper record with full text attached "
                        f"(year {year} via {year_basis})")
                if refm:
                    pairs, rnote = _mine_ref_lines(
                        text[refm.end():], rel)
                    n_found += add_records(pairs, rel)
                    report["notes"].append(rnote)
                report["records_found"] = n_found
            elif ext in (".md", ".txt", ".text", ""):
                text = _read_text(path)
                texts.append((rel, text[:30000]))
                p1, n1 = _mine_md_tables(text, rel)
                p2, n2 = _mine_ref_lines(text, rel)
                report["records_found"] = add_records(p1 + p2, rel)
                report["notes"].append(n1 + "; " + n2)
            else:
                report["notes"].append(
                    f"unsupported extension {ext}; not mined")
                report["repair_action"] = (
                    "Extract records from this file manually into "
                    "records.json (title/year/terms per record) or "
                    "convert it to JSON/CSV/BibTeX and re-run init.")
        except Exception as e:
            report["notes"].append(f"mining failed: {type(e).__name__}: {e}")
            report["repair_action"] = (
                "Inspect this file and transcribe its records into "
                "records.json manually, then re-run build.")
        if report["records_found"] == 0 and "repair_action" not in report \
                and not report.get("not_a_record_source"):
            report["repair_action"] = (
                "No record-like content detected; if this file "
                "contains literature records in another layout, "
                "transcribe them into records.json and re-run build.")
        file_reports.append(report)
    term_mining = _mine_terms(raw_records)
    protocol = _mine_protocol(texts)
    open_questions = _mine_open_questions(raw_records)
    field_cov = {}
    for fld in ("year", "title", "terms", "authors", "venue",
                "citations", "date_type", "quote"):
        field_cov[fld] = sum(1 for r in raw_records
                             if r.get(fld) not in (None, "", [], 0))
    mining_report = {
        "input_dir": input_dir,
        "files": file_reports,
        "records_mined": len(raw_records),
        "field_coverage": field_cov,
        "term_mining": term_mining,
        "protocol_mined": protocol["found"],
        "open_questions_mined": len(open_questions),
        "note": "Mining is pattern-based: unconventional layouts "
                "may be missed or misread. Every record carries a "
                "verbatim quote + locator for verification; unmined "
                "files name an exact repair action. Verify mined "
                "years/terms against the quotes before final "
                "claims (review_checklist.md).",
    }
    return raw_records, mining_report, protocol, open_questions


# ---------------------------------------------------------------- metrics

def yearly_series(records):
    years = sorted({r["year"] for r in records})
    if not years:
        return [], {"span": [None, None], "total_records": 0,
                    "cagr": None, "candidate_inflections": [],
                    "claimed_inflections": [], "share_slope": None,
                    "count_slope": None}
    span = list(range(years[0], years[-1] + 1))
    counts = Counter(r["year"] for r in records)
    total = len(records)
    rows = []
    for y in span:
        rows.append({"year": y, "count": counts.get(y, 0),
                     "share": round(counts.get(y, 0) / total, 4) if total else 0.0})
    for i, row in enumerate(rows):
        prev = rows[i - 1]["count"] if i > 0 else None
        row["yoy"] = (round((row["count"] - prev) / prev, 4)
                      if prev else None)
    for i, row in enumerate(rows):
        window = [rows[j]["count"] for j in (i - 1, i, i + 1)
                  if 0 <= j < len(rows)]
        row["ma3"] = round(sum(window) / len(window), 2)
        row["ma3_edge"] = len(window) < 3
    # inflections: candidate = MA3 sign change; claimed additionally
    # needs persistence (>=2 later points in the new direction) and a
    # Poisson-scale magnitude gate so noise wiggles stay candidates.
    ma = [r["ma3"] for r in rows]
    cnts = [r["count"] for r in rows]
    candidates, claimed = [], []
    for i in range(1, len(ma) - 1):
        d_prev = ma[i] - ma[i - 1]
        d_next = ma[i + 1] - ma[i]
        if d_prev == 0 or d_next == 0:
            continue
        if (d_prev > 0) == (d_next > 0):
            continue
        kind = "peak" if d_prev > 0 else "trough"
        gate = max(1.0, 0.5 * math.sqrt(max(ma[i], 0.0)))
        # magnitude: 2-step MA3 movement into and out of the turn
        # (single-year MA3 diffs understate real turns by ~3x)
        lo_i = max(i - 2, 0)
        hi_i = min(i + 2, len(ma) - 1)
        move_in = abs(ma[i] - ma[lo_i])
        move_out = abs(ma[hi_i] - ma[i])
        magnitude_ok = move_in >= gate and move_out >= gate
        later = cnts[i + 1:i + 3]
        if kind == "peak":
            persists = len(later) >= 2 and sum(later) / len(later) < cnts[i]
        else:
            persists = len(later) >= 2 and sum(later) / len(later) > cnts[i]
        entry = {"year": rows[i]["year"], "kind": kind,
                 "ma3_before": ma[i - 1], "ma3_at": ma[i],
                 "ma3_after": ma[i + 1],
                 "magnitude_gate": round(gate, 2),
                 "magnitude_ok": bool(magnitude_ok),
                 "persistence_ok": bool(persists)}
        if magnitude_ok and persists:
            entry["tier"] = "claimed"
            claimed.append(entry)
        else:
            entry["tier"] = "candidate"
            reasons = []
            if not magnitude_ok:
                reasons.append("below noise-magnitude gate")
            if not persists:
                reasons.append("new direction not sustained over "
                               ">=2 later points")
            entry["candidate_reasons"] = reasons
            candidates.append(entry)
    nonzero = [r for r in rows if r["count"] > 0]
    cagr = None
    if len(nonzero) >= 2:
        n = nonzero[-1]["year"] - nonzero[0]["year"]
        if n > 0:
            cagr = round((nonzero[-1]["count"] / nonzero[0]["count"]) ** (1 / n) - 1, 4)
    xs = [r["year"] for r in rows]
    share_slope = ols_slope(xs, [r["share"] for r in rows])
    count_slope = ols_slope(xs, [float(r["count"]) for r in rows])
    summary = {"span": [span[0], span[-1]], "total_records": total,
               "cagr": cagr, "candidate_inflections": candidates,
               "claimed_inflections": claimed,
               "share_slope": share_slope, "count_slope": count_slope}
    return rows, summary


def _stage_for(recent, baseline, burst, ratio, cfg, burst_ci=None,
               baseline_records=None):
    """Maturity staging with base-effect guard. Emerging additionally
    requires either solid recent support (>=5) or a burst CI excluding
    zero, so a 1->3 record wobble cannot read as emergence.
    Returns (stage, flags).

    v5: when the corpus has NO baseline window at all (every record
    falls in the recent window, span <= recent_years), burst is just
    the recent rate minus an absent comparison — v4 still staged
    such terms emerging/growing. The honest stage is
    indeterminate_no_baseline: the term's recent presence is
    reported, its direction is not asserted."""
    min_recent = cfg.get("min_recent_support", 3)
    flags = []
    if baseline_records is not None and baseline_records <= 0:
        flags.append("no_baseline_window")
        return "indeterminate_no_baseline", flags
    low_baseline = 0 < baseline <= 3
    if low_baseline:
        flags.append("low_baseline")
    base_effect = low_baseline and recent < 5
    if base_effect:
        flags.append("base_effect_suspect")
    ci_supports = burst_ci is not None and burst_ci[0] > 0
    if (recent >= min_recent and burst > 0
            and (ratio is None or ratio >= 2.0) and not base_effect
            and (recent >= 5 or ci_supports)):
        return "emerging", flags
    if burst > 0.01:
        return "growing", flags
    if burst < -0.01:
        return "declining", flags
    return "mature/stable", flags


def _signal_grade(burst_ci, recent, n_venues, n_authors, slope=None,
                  burst=0.0):
    ci_excludes_zero = burst_ci is not None and (burst_ci[0] > 0 or burst_ci[1] < 0)
    slope_confirms = False
    if slope and slope.get("ci95"):
        lo, hi = slope["ci95"]
        if burst > 0 and lo > 0:
            slope_confirms = True
        if burst < 0 and hi < 0:
            slope_confirms = True
    diversity = n_venues if n_venues else n_authors
    if ci_excludes_zero and recent >= 5 and diversity >= 2:
        return "strong"
    if ci_excludes_zero or slope_confirms:
        return "moderate"
    return "weak"


def term_stats(records, cfg, small_n=False):
    years = sorted({r["year"] for r in records})
    if not years:
        return [], [], {"recent_window": None, "baseline_window": None,
                        "records_recent": 0, "records_baseline": 0,
                        "recent_years": cfg.get("recent_years", 3),
                        "baseline_years": 0}
    last = years[-1]
    recent_years = cfg.get("recent_years", 3)
    recent_start = last - recent_years + 1
    baseline_years_list = [y for y in years if y < recent_start]
    n_recent = sum(1 for r in records if r["year"] >= recent_start)
    n_baseline = sum(1 for r in records if r["year"] < recent_start)
    year_totals = Counter(r["year"] for r in records)

    per_term = defaultdict(lambda: {"total": 0, "recent": 0, "baseline": 0,
                                    "first_year": None, "last_year": None,
                                    "by_year": Counter(), "citations": 0,
                                    "venues": Counter(), "authors": Counter(),
                                    "recent_ids": [], "baseline_ids": [],
                                    "all_ids": []})
    for r in records:
        for t in set(r["terms"]):
            s = per_term[t]
            s["total"] += 1
            s["by_year"][r["year"]] += 1
            s["citations"] += r["citations"]
            if r["venue"]:
                s["venues"][r["venue"]] += 1
            for a in r["authors"]:
                s["authors"][a] += 1
            s["all_ids"].append(r["id"])
            if r["year"] >= recent_start:
                s["recent"] += 1
                s["recent_ids"].append(r["id"])
            else:
                s["baseline"] += 1
                s["baseline_ids"].append(r["id"])
            s["first_year"] = r["year"] if s["first_year"] is None else min(s["first_year"], r["year"])
            s["last_year"] = r["year"] if s["last_year"] is None else max(s["last_year"], r["year"])

    min_support = 2 if small_n else cfg.get("min_term_support", 5)
    span_years = list(range(years[0], years[-1] + 1))
    rows, insufficient = [], []
    for term, s in per_term.items():
        if s["total"] < min_support:
            insufficient.append({"term": term, "total": s["total"],
                                 "first_year": s["first_year"],
                                 "last_year": s["last_year"],
                                 "record_ids": sorted(s["all_ids"])})
            continue
        recent_rate = s["recent"] / n_recent if n_recent else 0.0
        baseline_rate = s["baseline"] / n_baseline if n_baseline else 0.0
        burst = round(recent_rate - baseline_rate, 4)
        burst_ci = diff_ci_newcombe(s["recent"], n_recent,
                                    s["baseline"], n_baseline)
        ratio = (round(recent_rate / baseline_rate, 3)
                 if baseline_rate > 0 else None)
        stage, flags = _stage_for(s["recent"], s["baseline"], burst,
                                  ratio, cfg, burst_ci=burst_ci,
                                  baseline_records=n_baseline)
        # yearly share slope
        shares = [(s["by_year"].get(y, 0) / year_totals[y])
                  if year_totals.get(y) else 0.0 for y in span_years]
        slope = ols_slope(span_years, shares)
        # saturation: tail-window share slope decays to <=25% of the
        # overall slope (or <=0) while share sits near its peak
        saturation = False
        if len(span_years) >= 7 and slope and slope["slope"] > 0:
            tail_years = span_years[-4:]
            tail = ols_slope(tail_years, shares[-4:])
            if tail and tail["slope"] <= 0.25 * slope["slope"]:
                if sum(shares[-4:]) / 4 >= 0.85 * max(shares):
                    saturation = True
        # changepoint: best single split (>=2 years each side) by
        # weighted rate difference
        changepoint = None
        if len(span_years) >= 5:
            best = None
            for k in range(2, len(span_years) - 1):
                pre_years, post_years = span_years[:k], span_years[k:]
                pre_n = sum(year_totals[y] for y in pre_years)
                post_n = sum(year_totals[y] for y in post_years)
                if pre_n == 0 or post_n == 0:
                    continue
                pre_c = sum(s["by_year"].get(y, 0) for y in pre_years)
                post_c = sum(s["by_year"].get(y, 0) for y in post_years)
                delta = abs(post_c / post_n - pre_c / pre_n)
                if best is None or delta > best["delta"]:
                    best = {"split_year": post_years[0],
                            "rate_before": round(pre_c / pre_n, 4),
                            "rate_after": round(post_c / post_n, 4),
                            "delta": round(delta, 4),
                            "tier": "candidate"}
            changepoint = best
        n_venues = len(s["venues"])
        n_authors = len(s["authors"])
        grade = _signal_grade(burst_ci, s["recent"], n_venues, n_authors,
                              slope=slope, burst=burst)
        if small_n and grade == "strong":
            grade = "moderate"
        # share-vs-absolute divergence. Denominators are window
        # SPAN years on both sides (v5: v4 divided the baseline by
        # years-present, inflating baseline_abs when the baseline
        # span had empty years and misjudging divergence).
        divergence = None
        recent_abs = s["recent"] / max(recent_years, 1)
        baseline_span_years = max(recent_start - years[0], 1)
        baseline_abs = s["baseline"] / baseline_span_years
        if burst < -0.01 and recent_abs > baseline_abs:
            divergence = "share_declining_absolute_rising"
        elif burst > 0.01 and recent_abs < baseline_abs:
            divergence = "share_rising_absolute_falling"
        rows.append({
            "term": term, "total": s["total"],
            "recent_count": s["recent"], "baseline_count": s["baseline"],
            "recent_rate": round(recent_rate, 4),
            "baseline_rate": round(baseline_rate, 4),
            "recent_rate_ci95": [round(x, 4) for x in
                                 wilson_ci(s["recent"], n_recent)],
            "baseline_rate_ci95": [round(x, 4) for x in
                                   wilson_ci(s["baseline"], n_baseline)],
            "burst": burst, "burst_ci95": list(burst_ci),
            "rate_ratio": ratio,
            "share_slope": slope,
            "first_year": s["first_year"], "last_year": s["last_year"],
            "by_year": {str(y): s["by_year"].get(y, 0) for y in span_years},
            "stage": stage, "flags": flags, "signal_grade": grade,
            "saturation_plateau": saturation,
            "changepoint": changepoint,
            "divergence": divergence,
            "distinct_venues": n_venues, "distinct_authors": n_authors,
            "anchors_recent": sorted(s["recent_ids"])[:10],
            "anchors_baseline": sorted(s["baseline_ids"])[:10],
            "statistical_basis": ("descriptive_only" if small_n
                                  else "inferential"),
        })
    rows.sort(key=lambda r: (-r["burst"], r["term"]))
    insufficient.sort(key=lambda r: (-r["total"], r["term"]))
    windows = {"recent_window": [recent_start, last],
               "baseline_window": [years[0], recent_start - 1]
               if baseline_years_list else None,
               "records_recent": n_recent, "records_baseline": n_baseline,
               "recent_years": recent_years,
               "baseline_years": max(len(baseline_years_list), 0)}
    return rows, insufficient, windows


def citation_velocity(records, cfg):
    years = sorted({r["year"] for r in records})
    current = cfg.get("current_year", years[-1] if years else 0)
    rows = []
    for r in records:
        age = max(current - r["year"] + 1, 1)
        rows.append({"id": r["id"], "year": r["year"], "title": r["title"],
                     "citations": r["citations"], "age_years": age,
                     "velocity": round(r["citations"] / age, 3),
                     "terms": r["terms"], "anchor": r.get("anchor", "")})
    rows.sort(key=lambda x: (-x["velocity"], -x["citations"], x["id"]))
    return rows


def concentration(records, field):
    counts = Counter()
    for r in records:
        if field == "venue":
            if r["venue"]:
                counts[r["venue"]] += 1
        else:
            for a in r["authors"]:
                counts[a] += 1
    total = sum(counts.values())
    if not total:
        return {"field": field, "hhi": None, "top": [], "n_categories": 0}
    hhi = round(sum((c / total) ** 2 for c in counts.values()), 4)
    top = [{"name": n, "count": c, "share": round(c / total, 4)}
           for n, c in sorted(counts.items(),
                              key=lambda kv: (-kv[1], kv[0]))[:5]]
    return {"field": field, "hhi": hhi, "top": top,
            "n_categories": len(counts), "assignments": total}


def stage_representatives(records, terms, cfg):
    years = sorted({r["year"] for r in records})
    current = cfg.get("current_year", years[-1] if years else 0)
    stage_terms = defaultdict(set)
    for t in terms:
        stage_terms[t["stage"]].add(t["term"])
    out = {}
    for stage, tset in stage_terms.items():
        pool = [r for r in records if set(r["terms"]) & tset]
        if not pool:
            continue
        for r in pool:
            age = max(current - r["year"] + 1, 1)
            r["_velocity"] = r["citations"] / age
            r["_coverage"] = len(set(r["terms"]) & tset)
        picks, seen = [], set()

        def add(r, why):
            if r["id"] in seen:
                return
            seen.add(r["id"])
            picks.append({"id": r["id"], "year": r["year"],
                          "title": r["title"],
                          "citations": r["citations"],
                          "velocity": round(r["_velocity"], 3),
                          "stage_terms_covered": sorted(set(r["terms"]) & tset),
                          "anchor": r.get("anchor", ""),
                          "rationale": why})

        by_velocity = sorted(pool, key=lambda r: (-r["_velocity"], r["id"]))
        by_coverage = sorted(pool, key=lambda r: (-r["_coverage"],
                                                  -r["_velocity"], r["id"]))
        # v5: when the materials carry no citation counts at all,
        # every velocity is 0 and the velocity pick degenerates to
        # id order while its rationale still claims "highest
        # citation velocity" — a criterion that did not
        # discriminate. Say so and let coverage carry the pick.
        citations_present = any(r["citations"] > 0 for r in pool)
        if by_velocity and citations_present:
            add(by_velocity[0], "highest citation velocity in stage")
        if by_coverage:
            add(by_coverage[0],
                "broadest coverage of stage terms"
                if citations_present else
                "broadest coverage of stage terms (citation counts "
                "absent from materials; velocity criterion cannot "
                "discriminate)")
        earliest = min(pool, key=lambda r: (r["year"], r["id"]))
        add(earliest, "earliest work in stage (originator candidate — "
                      "verify it introduced the method/term before "
                      "calling it a first)")
        # v5: latest-year tie-break was (year, -velocity) under max(),
        # i.e. the LOWEST-velocity record of the latest year — the
        # opposite of a frontier marker. For the declining stage,
        # prefer the latest work that does not also carry an
        # emerging/growing term, and do not call it a frontier
        # marker: it is the declining line's latest activity.
        latest_pool = pool
        if stage == "declining":
            rising = stage_terms.get("emerging", set()) | \
                stage_terms.get("growing", set())
            pure = [r for r in pool
                    if not (set(r["terms"]) & rising)]
            if pure:
                latest_pool = pure
        latest = max(latest_pool, key=lambda r: (r["year"],
                                                 r["_velocity"]))
        add(latest,
            "most recent work carrying a declining-stage term "
            "(latest activity of the declining line)"
            if stage == "declining" else
            "most recent work in stage (current frontier marker)")
        out[stage] = {"terms": sorted(tset), "pool_size": len(pool),
                      "representatives": picks}
    for r in records:
        r.pop("_velocity", None)
        r.pop("_coverage", None)
    # coverage check: stages present in terms but without picks
    missing = [s for s in stage_terms if s not in out]
    return out, missing


def gap_candidates(records, terms, cfg):
    """Candidates scored by independence-surprise: a pair absent despite
    high expected co-occurrence is a candidate; a pair absent with low
    expectation is expected absence, not a candidate."""
    top_n = cfg.get("top_n", 15)
    expected_min = cfg.get("gap_expected_min", 2.0)
    top_terms = [t["term"] for t in terms[:top_n]]
    term_counts = {t["term"]: t["total"] for t in terms}
    total_records = len(records)
    cooccur = Counter()
    for r in records:
        ts = sorted(set(r["terms"]) & set(top_terms))
        for i in range(len(ts)):
            for j in range(i + 1, len(ts)):
                cooccur[(ts[i], ts[j])] += 1
    never, expected_absent = [], 0
    for i in range(len(top_terms)):
        for j in range(i + 1, len(top_terms)):
            a, b = top_terms[i], top_terms[j]
            pair = tuple(sorted((a, b)))
            observed = cooccur.get(pair, 0)
            expected = (term_counts[a] * term_counts[b] / total_records
                        if total_records else 0.0)
            if observed == 0 and expected >= expected_min:
                never.append({
                    "pair": [a, b], "cooccurrences": 0,
                    "expected_under_independence": round(expected, 2),
                    "surprise_score": round(expected, 2),
                    "kind": "unexplored_intersection_candidate",
                    "exclusion_evidence_required": {
                        "search_sources": None, "query": None,
                        "search_date": None, "near_misses": None,
                        "claim_boundary": None}})
            elif observed == 0:
                expected_absent += 1
    never.sort(key=lambda x: -x["surprise_score"])
    abandoned = []
    years = sorted({r["year"] for r in records})
    last = years[-1] if years else 0
    # v5: same support rule as term_stats (2 in small-n mode) — v4
    # always required cfg min_term_support (5), so in the ~10-record
    # real cases no topic could ever read as abandoned.
    min_support = 2 if len(records) < cfg.get("small_n_threshold", 30) \
        else cfg.get("min_term_support", 5)
    for t in terms:
        if (t["total"] >= min_support
                and t["last_year"] <= last - 3):
            abandoned.append({
                "term": t["term"], "last_year": t["last_year"],
                "total": t["total"], "kind": "abandoned_topic_candidate",
                "exclusion_evidence_required": {
                    "search_sources": None, "query": None,
                    "search_date": None, "near_misses": None,
                    "claim_boundary": None,
                    "solved_refuted_or_superseded": None}})
    return {"unexplored_intersections": never[:20],
            "abandoned_topics": abandoned,
            "expected_absent_pairs_excluded": expected_absent,
            "note": "Candidates only — a candidate becomes a gap claim "
                    "only with documented exclusion evidence (search "
                    "that would have found the work, near-misses and "
                    "why they do not fill the gap, claim boundary). "
                    "Pairs absent with low independence expectation are "
                    "expected absence and are not candidates."}


def caliber_sensitivity(records, cfg, base_terms):
    """Recompute stages shifting online/preprint records +1 year
    (issue-date proxy). Reports terms whose stage flips."""
    shifted_types = {"online", "preprint", "online-first", "epub"}
    n_shifted = sum(1 for r in records
                    if r.get("date_type") in shifted_types)
    if n_shifted == 0:
        return {"computable": False,
                "reason": "no records carry date_type online/preprint; "
                          "caliber sensitivity cannot be computed from "
                          "the materials — treat recent-edge timing as "
                          "caliber-dependent and say so",
                "records_shifted": 0, "stage_flips": []}
    import copy
    shifted = copy.deepcopy(records)
    for r in shifted:
        if r.get("date_type") in shifted_types:
            r["year"] += 1
    # v5: pass the same small-n support rule the base staging used —
    # v4 recomputed with min_support=5, so in small-n corpora terms
    # vanished from the alt staging instead of flipping, and the
    # sensitivity silently under-reported caliber dependence.
    small_n = len(records) < cfg.get("small_n_threshold", 30)
    alt_terms, _, _ = term_stats(shifted, cfg, small_n=small_n)
    alt_stage = {t["term"]: t["stage"] for t in alt_terms}
    flips = []
    for t in base_terms:
        alt = alt_stage.get(t["term"])
        if alt and alt != t["stage"]:
            flips.append({"term": t["term"], "stage_base": t["stage"],
                          "stage_shifted": alt})
    return {"computable": True, "records_shifted": n_shifted,
            "shift": "online/preprint +1 year (issue-date proxy)",
            "stage_flips": flips}


def alias_sensitivity(records_noalias, cfg, aliases, base_terms):
    """Stage each merged canonical term's variants without the merge;
    report both readings where they differ."""
    if not aliases:
        return {"merges_applied": 0, "both_ways": []}
    small_n = len(records_noalias) < cfg.get("small_n_threshold", 30)
    alt_terms, _, _ = term_stats(records_noalias, cfg, small_n=small_n)
    alt = {t["term"]: t for t in alt_terms}
    base = {t["term"]: t for t in base_terms}
    both = []
    for canonical, variants in aliases.items():
        c = str(canonical).strip().lower()
        entry = {"canonical": c,
                 "stage_merged": base.get(c, {}).get("stage"),
                 "variants_unmerged": []}
        for v in variants or []:
            vv = str(v).strip().lower()
            entry["variants_unmerged"].append(
                {"term": vv, "stage": alt.get(vv, {}).get("stage"),
                 "burst": alt.get(vv, {}).get("burst"),
                 "rate_ratio": alt.get(vv, {}).get("rate_ratio")})
        entry["canonical_unmerged"] = {
            "stage": alt.get(c, {}).get("stage"),
            "burst": alt.get(c, {}).get("burst"),
            "rate_ratio": alt.get(c, {}).get("rate_ratio")}
        both.append(entry)
    return {"merges_applied": len(aliases), "both_ways": both}


def forecasts(records, terms, yearly_rows, cfg, small_n=False):
    """Interval forecasts labelled as extrapolations. Numeric forecasts
    only with >=5 yearly points and sufficient support; otherwise an
    explicit insufficient_data status (never a point destiny)."""
    horizon = cfg.get("forecast_horizon", 3)
    out = {"corpus": None, "terms": []}
    if len(yearly_rows) >= 5 and not small_n:
        xs = [r["year"] for r in yearly_rows]
        fit = ols_slope(xs, [float(r["count"]) for r in yearly_rows])
        if fit:
            last = xs[-1]
            preds = []
            for h in range(1, horizon + 1):
                p = predict_interval(fit, last + h)
                if p:
                    p["point"] = max(p["point"], 0.0)
                    if p["pi95"]:
                        p["pi95"] = [max(p["pi95"][0], 0.0), p["pi95"][1]]
                    preds.append(p)
            out["corpus"] = {
                "model": "OLS linear extrapolation on yearly counts",
                "fitted_window": [xs[0], xs[-1]],
                "assumptions": ["corpus coverage and inclusion rules "
                                "unchanged", "no coverage break "
                                "(backfile addition) in forecast years",
                                "recent-edge indexing lag not corrected"],
                "predictions": preds, "tier": "extrapolation",
                "grade": "data_supported_extrapolation",
                "uncertainty_sources": [
                    "coverage/composition change in future corpus "
                    "years", "regime change (new method/dataset) "
                    "outside the fitted window",
                    "recent-edge indexing lag in the fitted counts"],
                "invalidation_conditions": [
                    "a coverage break (new source/backfile) enters "
                    "the corpus",
                    "the next two yearly counts fall outside the "
                    "95% prediction interval on the same side",
                    "inclusion rules or date caliber change"]}
    if out["corpus"] is None:
        out["corpus"] = {"forecast_status": "insufficient_data",
                         "reason": "fewer than 5 yearly points or "
                                   "small-n descriptive mode; no "
                                   "quantitative corpus forecast is "
                                   "defensible",
                         "tier": "extrapolation",
                         "grade": "indeterminable",
                         "uncertainty_sources": [
                             "insufficient yearly points for a "
                             "defensible interval forecast"]}
    year_totals = Counter(r["year"] for r in records)
    span_years = sorted(year_totals)
    for t in terms:
        if small_n or len(span_years) < 5:
            # bounded qualitative scenario from stage + signal —
            # no invented magnitudes
            if t["signal_grade"] in ("strong", "moderate") and \
                    t["stage"] in ("emerging", "growing", "declining"):
                direction = ("keep gaining share" if t["stage"]
                             in ("emerging", "growing")
                             else "keep losing share")
                out["terms"].append({
                    "term": t["term"],
                    "forecast_status": "qualitative_scenario",
                    "grade": "qualitative_scenario",
                    "scenario": f"If corpus composition stays "
                                f"comparable, '{t['term']}' "
                                f"({t['stage']}, {t['signal_grade']} "
                                f"signal) is positioned to {direction}; "
                                f"magnitude is indeterminable at "
                                f"this corpus size.",
                    "assumptions": ["corpus composition comparable",
                                    "no regime change (new method/"
                                    "dataset) in the horizon"],
                    "uncertainty_sources": [
                        "small corpus: rates rest on few records",
                        "recent-edge indexing lag"],
                    "tier": "scenario"})
            else:
                out["terms"].append({
                    "term": t["term"],
                    "forecast_status": "insufficient_data",
                    "grade": "indeterminable",
                    "reason": "small-n descriptive mode or <5 yearly "
                              "points and weak signal; no defensible "
                              "direction statement",
                    "uncertainty_sources": [
                        "signal too weak to bound a scenario"],
                    "tier": "extrapolation"})
            continue
        shares = [(t["by_year"].get(str(y), 0) / year_totals[y])
                  if year_totals.get(y) else 0.0 for y in span_years]
        fit = ols_slope(span_years, shares)
        if not fit:
            out["terms"].append({
                "term": t["term"], "forecast_status": "insufficient_data",
                "grade": "indeterminable",
                "reason": "share series not fittable",
                "uncertainty_sources": ["share series not fittable"],
                "tier": "extrapolation"})
            continue
        last = span_years[-1]
        preds = []
        for h in range(1, horizon + 1):
            p = predict_interval(fit, last + h)
            if p:
                p["point"] = round(min(max(p["point"], 0.0), 1.0), 4)
                if p["pi95"]:
                    p["pi95"] = [round(min(max(p["pi95"][0], 0.0), 1.0), 4),
                                 round(min(max(p["pi95"][1], 0.0), 1.0), 4)]
                preds.append(p)
        ci = fit.get("ci95") or [None, None]
        slope_confirmed = ci[0] is not None and (ci[0] > 0 or ci[1] < 0)
        out["terms"].append({
            "term": t["term"], "model": "OLS linear extrapolation on "
                                        "yearly share",
            "fitted_window": [span_years[0], last],
            "slope": fit["slope"], "slope_ci95": fit["ci95"],
            "assumptions": ["term definition and alias merges unchanged",
                            "corpus composition comparable across years"],
            "predictions": preds, "tier": "extrapolation",
            "grade": "data_supported_extrapolation"
            if slope_confirmed else "qualitative_scenario",
            "uncertainty_sources": [
                "slope CI includes 0: direction not confirmed"
                if not slope_confirmed else
                "interval widens with horizon",
                "regime change outside fitted window",
                "alias/rename changes would redefine the series"],
            "invalidation_conditions": [
                "the term is renamed/merged (series redefined)",
                "the next two yearly shares fall outside the 95% "
                "prediction interval on the same side",
                "a successor method displaces it (see evolution "
                "chains)"]})
    return out


# ------------------------------------------------- v3 evidence blocks

def _series_inflections(years, counts):
    """MA3 inflection scan on one count series (same gate as the
    corpus-level scan): claimed needs magnitude + persistence."""
    if len(counts) < 5:
        return []
    ma = []
    for i in range(len(counts)):
        w = [counts[j] for j in (i - 1, i, i + 1) if 0 <= j < len(counts)]
        ma.append(sum(w) / len(w))
    out = []
    for i in range(1, len(ma) - 1):
        d_prev, d_next = ma[i] - ma[i - 1], ma[i + 1] - ma[i]
        if d_prev == 0 or d_next == 0 or (d_prev > 0) == (d_next > 0):
            continue
        kind = "peak" if d_prev > 0 else "trough"
        gate = max(1.0, 0.5 * math.sqrt(max(ma[i], 0.0)))
        move_in = abs(ma[i] - ma[max(i - 2, 0)])
        move_out = abs(ma[min(i + 2, len(ma) - 1)] - ma[i])
        later = counts[i + 1:i + 3]
        persists = len(later) >= 2 and (
            sum(later) / len(later) < counts[i] if kind == "peak"
            else sum(later) / len(later) > counts[i])
        out.append({"year": years[i], "kind": kind,
                    "tier": "claimed" if (move_in >= gate
                                          and move_out >= gate
                                          and persists)
                    else "candidate",
                    "ma3": [round(ma[i - 1], 2), round(ma[i], 2),
                            round(ma[i + 1], 2)],
                    "counts": counts[max(i - 1, 0):i + 2]})
    return out


def term_year_matrix(records, terms):
    """Term x year counts/shares with YoY growth, per-term CAGR and
    per-term inflection scan — the recomputable table behind every
    trend statement."""
    years = sorted({r["year"] for r in records})
    if not years:
        return {"years": [], "rows": []}
    span = list(range(years[0], years[-1] + 1))
    totals = Counter(r["year"] for r in records)
    rows = []
    for t in terms:
        counts = [t["by_year"].get(str(y), 0) for y in span]
        shares = [round(c / totals[y], 4) if totals.get(y) else 0.0
                  for c, y in zip(counts, span)]
        yoy = [None]
        for i in range(1, len(counts)):
            yoy.append(round((counts[i] - counts[i - 1]) / counts[i - 1], 4)
                       if counts[i - 1] else None)
        nz = [(y, c) for y, c in zip(span, counts) if c > 0]
        cagr = None
        if len(nz) >= 2 and nz[-1][0] > nz[0][0]:
            cagr = round((nz[-1][1] / nz[0][1]) ** (1 / (nz[-1][0] - nz[0][0])) - 1, 4)
        rows.append({"term": t["term"], "counts": counts,
                     "shares": shares, "yoy": yoy, "cagr": cagr,
                     "inflections": _series_inflections(span, counts),
                     "stage": t["stage"],
                     "signal_grade": t["signal_grade"]})
    return {"years": span,
            "corpus_counts": [totals.get(y, 0) for y in span],
            "rows": rows}


def hotspot_migration(records, terms, cfg):
    """Three-window hotspot comparison: early / mid / recent term
    rates with CIs, so migration and cooling (mid->recent drops)
    are visible, not just endpoints."""
    years = sorted({r["year"] for r in records})
    if not years:
        return {"windows": {}, "rows": []}
    span = list(range(years[0], years[-1] + 1))
    recent_years = cfg.get("recent_years", 3)
    recent = span[-recent_years:] if len(span) > recent_years else span[-1:]
    rest = [y for y in span if y not in recent]
    if len(rest) >= 2:
        half = len(rest) // 2
        early, mid = rest[:half], rest[half:]
    elif rest:
        early, mid = rest, []
    else:
        early, mid = [], []
    win = {"early": early, "mid": mid, "recent": recent}
    totals = {k: sum(1 for r in records if r["year"] in set(v))
              for k, v in win.items()}
    rows = []
    for t in terms:
        by = t["by_year"]
        counts = {k: sum(by.get(str(y), 0) for y in v)
                  for k, v in win.items()}
        rates = {k: (round(counts[k] / totals[k], 4) if totals[k] else 0.0)
                 for k in win}
        d_er = round(rates["recent"] - rates["early"], 4)
        d_mr = round(rates["recent"] - rates["mid"], 4) if mid else None
        ci_er = diff_ci_newcombe(counts["recent"], totals["recent"],
                                 counts["early"], totals["early"]) \
            if totals["early"] and totals["recent"] else [None, None]
        if d_er > 0.01 and (d_mr is None or d_mr >= -0.01):
            direction = "rising"
        elif d_er > 0.01 and d_mr is not None and d_mr < -0.01:
            direction = "rose_then_cooling"
        elif d_er < -0.01:
            direction = "falling"
        elif d_mr is not None and d_mr < -0.01:
            direction = "cooling"
        else:
            direction = "stable"
        rows.append({"term": t["term"], "counts": counts,
                     "rates": rates, "delta_recent_early": d_er,
                     "delta_recent_early_ci95": list(ci_er),
                     "delta_recent_mid": d_mr, "direction": direction,
                     "stage": t["stage"]})
    rows.sort(key=lambda r: (-abs(r["delta_recent_early"]), r["term"]))
    return {"windows": {k: ([v[0], v[-1]] if v else None)
                        for k, v in win.items()},
            "window_totals": totals, "rows": rows}


def cooling_signals(terms, migration):
    out = []
    mig = {r["term"]: r for r in migration.get("rows", [])}
    for t in terms:
        reasons = []
        m = mig.get(t["term"], {})
        if m.get("direction") in ("cooling", "rose_then_cooling"):
            reasons.append(
                f"recent rate below mid-window rate "
                f"(delta {m.get('delta_recent_mid')})")
        if t.get("saturation_plateau"):
            reasons.append("saturation plateau: tail share slope "
                           "decayed to <=25% of overall slope near peak")
        slope = t.get("share_slope") or {}
        ci = slope.get("ci95") or [None, None]
        if t["burst"] > 0.01 and ci[0] is not None and ci[0] <= 0 <= ci[1]:
            reasons.append("positive burst but share-slope CI "
                           "includes 0: growth not confirmed by slope")
        if t.get("divergence"):
            reasons.append(f"share/absolute divergence: {t['divergence']}")
        if reasons:
            out.append({"term": t["term"], "stage": t["stage"],
                        "burst": t["burst"],
                        "burst_ci95": t["burst_ci95"],
                        "signals": reasons})
    return out


_METHOD_CUES = ("method", "model", "algorithm", "framework",
                "approach", "technique", "network", "learning",
                "detection", "recognition", "generation",
                "optimization", "architecture", "方法", "模型",
                "算法", "框架", "网络", "学习", "检测", "识别",
                "生成", "优化", "架构", "技术")


def method_evolution(records, terms, migration):
    mig = {r["term"]: r for r in migration.get("rows", [])}
    methods = []
    for t in terms:
        low = t["term"].lower()
        if any(c in low for c in _METHOD_CUES):
            m = mig.get(t["term"], {})
            methods.append({
                "term": t["term"], "first_year": t["first_year"],
                "last_year": t["last_year"], "total": t["total"],
                "stage": t["stage"],
                "rates": m.get("rates"),
                "direction": m.get("direction"),
                "anchors": t["anchors_recent"][:3]
                + t["anchors_baseline"][:3]})
    methods.sort(key=lambda x: (x["first_year"], x["term"]))
    # successor candidates: method fading while another rises and
    # they share co-occurring records' other terms
    co = defaultdict(set)
    for r in records:
        for t in r["terms"]:
            co[t] |= (set(r["terms"]) - {t})
    successors = []
    fading = [m for m in methods if m["direction"] in
              ("falling", "cooling", "rose_then_cooling")]
    rising = [m for m in methods if m["direction"] == "rising"]
    for f in fading:
        for r_ in rising:
            shared = sorted(co[f["term"]] & co[r_["term"]])
            if shared:
                successors.append({
                    "fading": f["term"], "rising": r_["term"],
                    "shared_co_terms": shared[:5],
                    "tier": "candidate",
                    "note": "Co-term overlap suggests possible "
                            "succession; confirm by reading whether "
                            "the rising method replaces the fading "
                            "one on the same task."})
    return {"method_terms": methods, "successor_candidates": successors,
            "note": "Method-like terms identified by lexicon cues in "
                    "the term text; classification is a candidate "
                    "for agent confirmation, not a semantic proof."}


def stage_periods(records, yearly_summary, cfg):
    """Periodize the corpus span (claimed inflections / corpus
    changepoint, else equal thirds) and pick per-period
    representatives by combined criteria."""
    years = sorted({r["year"] for r in records})
    if not years:
        return {"periods": [], "basis": "empty corpus"}
    span = list(range(years[0], years[-1] + 1))
    bounds = sorted({inf["year"] for inf in
                     yearly_summary.get("claimed_inflections", [])})
    basis = "claimed corpus inflections"
    if not bounds:
        if len(span) >= 3:
            third = max(1, len(span) // 3)
            bounds = [span[third], span[2 * third]]
            basis = "equal thirds of span (no claimed inflection)"
        else:
            bounds = []
            basis = "single period (span < 3 years)"
    edges = [span[0]] + [b for b in bounds if span[0] < b <= span[-1]] \
        + [span[-1] + 1]
    edges = sorted(set(edges))
    periods = []
    velocity = {v["id"]: v["velocity"]
                for v in citation_velocity(records, cfg)}
    for i in range(len(edges) - 1):
        lo, hi = edges[i], edges[i + 1] - 1
        pool = [r for r in records if lo <= r["year"] <= hi]
        if not pool:
            continue
        tc = Counter()
        for r in pool:
            for t in set(r["terms"]):
                tc[t] += 1
        top_terms = [{"term": t, "count": c,
                      "share": round(c / len(pool), 4)}
                     for t, c in sorted(tc.items(),
                                        key=lambda kv: (-kv[1], kv[0]))[:5]]
        picks = []

        def add_pick(r, why):
            if r and all(p["id"] != r["id"] for p in picks):
                picks.append({"id": r["id"], "year": r["year"],
                              "citations": r["citations"],
                              "velocity": velocity.get(r["id"], 0),
                              "rationale": why,
                              "anchor": r.get("anchor", ""),
                              "quote": r.get("quote", "")[:200]})

        add_pick(max(pool, key=lambda r: (velocity.get(r["id"], 0),
                                          r["citations"])),
                 "highest citation velocity in period"
                 if any(r["citations"] > 0 for r in pool) else
                 "velocity pick (citation counts absent from "
                 "materials; criterion cannot discriminate — read "
                 "with the coverage pick)")
        add_pick(min(pool, key=lambda r: (r["year"], r["id"])),
                 "earliest record of the period")
        add_pick(max(pool, key=lambda r: (len(set(r["terms"])),
                                          velocity.get(r["id"], 0))),
                 "broadest term coverage in period")
        periods.append({"period": i + 1, "years": [lo, hi],
                        "n_records": len(pool),
                        "top_terms": top_terms,
                        "representatives": picks})
    return {"periods": periods, "basis": basis,
            "note": "Representatives combine velocity, earliness "
                    "and coverage — never total citations alone; "
                    "originator status requires reading."}


def term_lifecycle(records, terms, insufficient):
    years = sorted({r["year"] for r in records})
    span = [years[0], years[-1]] if years else [None, None]
    seq = {}
    for r in records:
        for t in set(r["terms"]):
            seq.setdefault(t, []).append((r["year"], r["id"]))
    out = []
    all_terms = [(t["term"], t["stage"]) for t in terms] + \
        [(t["term"], "insufficient_data") for t in insufficient]
    for term, stage in all_terms:
        s = sorted(seq.get(term, []))
        if not s:
            continue
        first, last = s[0][0], s[-1][0]
        if len(s) == 1:
            position = "single_appearance"
        elif span[1] and last == span[1] and first > span[0]:
            position = "newcomer_active"
        elif span[0] and first == span[0] and last < span[1]:
            position = "early_faded"
        elif first == span[0] and last == span[1]:
            position = "persistent"
        else:
            position = "mid_span"
        out.append({"term": term, "stage": stage,
                    "first_year": first, "last_year": last,
                    "n_records": len(s),
                    "record_sequence": [f"{rid}:{y}" for y, rid in s],
                    "lifecycle_position": position})
    out.sort(key=lambda x: (x["first_year"], x["term"]))
    return {"span": span, "terms": out,
            "note": "Lifecycle positions are descriptive (first/last "
                    "appearance in this corpus), not field-level "
                    "birth/death claims."}


def counter_records(records, terms, windows):
    """Records that run against each term's stage direction —
    named counter-examples, not hidden."""
    rw = windows.get("recent_window") or [None, None]
    by_id = {r["id"]: r for r in records}
    out = {}
    for t in terms:
        against = []
        if t["stage"] in ("emerging", "growing"):
            against = t["anchors_baseline"][:5]
            kind = "baseline_records_predating_the_rise"
        elif t["stage"] == "declining":
            against = t["anchors_recent"][:5]
            kind = "recent_records_against_the_decline"
        else:
            continue
        if against:
            out[t["term"]] = {
                "kind": kind,
                "records": [{"id": rid,
                             "year": by_id[rid]["year"],
                             "quote": by_id[rid].get("quote", "")[:200]}
                            for rid in against if rid in by_id]}
    return out


def _edit_ratio(a, b):
    if not a or not b:
        return 0.0
    la, lb = len(a), len(b)
    prev = list(range(lb + 1))
    for i in range(1, la + 1):
        cur = [i] + [0] * lb
        for j in range(1, lb + 1):
            cur[j] = min(prev[j] + 1, cur[j - 1] + 1,
                         prev[j - 1] + (0 if a[i - 1] == b[j - 1] else 1))
        prev = cur
    return 1 - prev[lb] / max(la, lb)


def rename_candidates(records, cfg):
    """Term pairs with complementary time profiles that may be one
    renamed line of work. Reported with both readings; merging
    requires agent justification (config aliases)."""
    years = sorted({r["year"] for r in records})
    if len(years) < 3:
        return []
    span_len = years[-1] - years[0] + 1
    stats = {}
    co = defaultdict(set)
    for r in records:
        for t in set(r["terms"]):
            s = stats.setdefault(t, {"years": [], "ids": [],
                                     "authors": set(), "venues": set()})
            s["years"].append(r["year"])
            s["ids"].append(r["id"])
            s["authors"] |= set(r["authors"])
            if r["venue"]:
                s["venues"].add(r["venue"])
            co[t] |= (set(r["terms"]) - {t})
    out = []
    terms = sorted(stats)
    # token document frequency across terms, for distinctive-token
    # similarity (generic head nouns shared by most terms carry no
    # rename evidence)
    token_df = Counter()
    for t in terms:
        for tok in set(t.split()):
            token_df[tok] += 1
    for i, a in enumerate(terms):
        for b in terms[i + 1:]:
            sa, sb = stats[a], stats[b]
            a_first, a_last = min(sa["years"]), max(sa["years"])
            b_first, b_last = min(sb["years"]), max(sb["years"])
            if a_last > b_first + 1 and b_last > a_first + 1:
                continue  # overlapping lifetimes: not a rename pair
            early, late = (a, b) if a_last <= b_last else (b, a)
            se, sl = stats[early], stats[late]
            # the early term must actually die as the late one is
            # born: at most one early record after the late term's
            # first appearance (kills coexisting-topic false pairs)
            if sum(1 for y in se["years"] if y > min(sl["years"])) > 1:
                continue
            combined = max(sl["years"]) - min(se["years"]) + 1
            if combined < 0.6 * span_len:
                continue
            if len(se["ids"]) < 2 or len(sl["ids"]) < 2:
                continue
            shared_co = sorted(co[early] & co[late])
            shared_auth = sorted(se["authors"] & sl["authors"])
            shared_ven = sorted(se["venues"] & sl["venues"])
            # v5: evidence must come from >=2 independent channels,
            # one of which is co-term overlap (Jaccard >= 0.25) or
            # distinctive-token text similarity. v4 fired on ANY
            # single channel: shared authors/venues alone (the same
            # community working a successor topic) and raw edit
            # similarity inflated by a generic head noun ("garnet
            # electrolyte" vs "sulfide electrolyte" = 0.63 from the
            # shared word "electrolyte") produced rename chains for
            # every declining->rising pair. Distinctive similarity
            # drops tokens carried by >50% of the corpus's terms
            # before comparing.
            union_co = co[early] | co[late]
            co_jaccard = round(len(shared_co) / len(union_co), 4) \
                if union_co else 0.0
            generic = {tok for tok, df in token_df.items()
                       if df > 0.5 * len(terms)}
            de = " ".join(t for t in early.split()
                          if t not in generic) or early
            dl = " ".join(t for t in late.split()
                          if t not in generic) or late
            sim = round(_edit_ratio(de, dl), 3)
            ch_co = bool(shared_co) and co_jaccard >= 0.25
            ch_sim = sim >= 0.5
            ch_auth = bool(shared_auth)
            ch_ven = bool(shared_ven)
            n_channels = sum((ch_co, ch_sim, ch_auth, ch_ven))
            if not ((ch_co or sim >= 0.6) and n_channels >= 2):
                continue
            evidence = []
            if shared_co:
                evidence.append(
                    f"shared co-terms: {shared_co[:4]} "
                    f"(Jaccard {co_jaccard})")
            if shared_auth:
                evidence.append(f"shared authors: {shared_auth[:3]}")
            if shared_ven:
                evidence.append(f"shared venues: {shared_ven[:3]}")
            if sim >= 0.5:
                evidence.append(
                    f"distinctive-token text similarity {sim}")
            out.append({
                "early_term": early, "late_term": late,
                "early_span": [min(se["years"]), max(se["years"])],
                "late_span": [min(sl["years"]), max(sl["years"])],
                "early_records": sorted(se["ids"])[:6],
                "late_records": sorted(sl["ids"])[:6],
                "similarity_evidence": evidence,
                "tier": "candidate",
                "action": "Confirm from the materials (a paper "
                          "using both names, a review noting the "
                          "rename) before merging via config "
                          "aliases; unmerged readings stay in the "
                          "report either way."})
    out.sort(key=lambda x: (x["early_term"], x["late_term"]))
    return out[:12]


# ------------------------------------------------- v4 quality blocks

def _median(xs):
    xs = sorted(xs)
    if not xs:
        return None
    m = len(xs) // 2
    return xs[m] if len(xs) % 2 else (xs[m - 1] + xs[m]) / 2.0


def _velocity_of(r, current_year):
    return r["citations"] / max(current_year - r["year"] + 1, 1)


def frontier_assessment(records, terms, cfg):
    """Explicit frontier rule (v4): a topic is a research frontier
    only when a growth signal is confirmed AND at least one of a
    novelty signal or a citation signal fires. Each signal is a
    computed, stated rule with its numbers — never a vibe.

    - growth: burst 95% CI excludes 0 from above, or share-slope
      95% CI entirely > 0.
    - novelty: first appearance in the later half of the corpus
      span, or >=30% of the term's recent records carry a co-term
      first seen in the recent window (new combinations).
    - citation: mean citation velocity of the term's recent
      records >= 1.2x the median velocity of all recent records.
    Verdicts: frontier (growth + novelty/citation),
    established_growth (growth only), watch (novelty or citation
    without confirmed growth), not_frontier, insufficient."""
    years = sorted({r["year"] for r in records})
    if not years or not terms:
        return {"rule": "growth confirmed AND (novelty OR citation)",
                "rows": [], "frontiers": []}
    current_year = cfg.get("current_year") or years[-1]
    recent_years = cfg.get("recent_years", 3)
    recent_start = years[-1] - recent_years + 1
    mid = (years[0] + years[-1]) / 2.0
    # first-seen year per term (for novelty co-term signal)
    first_seen = {}
    for r in records:
        for t in set(r["terms"]):
            if t not in first_seen or r["year"] < first_seen[t]:
                first_seen[t] = r["year"]
    recent_recs = [r for r in records if r["year"] >= recent_start]
    recent_vel_med = _median([_velocity_of(r, current_year)
                              for r in recent_recs])
    by_term_recent = defaultdict(list)
    for r in recent_recs:
        for t in set(r["terms"]):
            by_term_recent[t].append(r)
    rows = []
    for t in terms:
        term = t["term"]
        ci = t.get("burst_ci95") or [None, None]
        slope_ci = (t.get("share_slope") or {}).get("ci95") or [None, None]
        growth = bool((ci[0] is not None and ci[0] > 0) or
                      (slope_ci[0] is not None and slope_ci[0] > 0))
        recs = by_term_recent.get(term, [])
        new_combo = 0
        for r in recs:
            if any(u != term and first_seen.get(u, 0) >= recent_start
                   for u in set(r["terms"])):
                new_combo += 1
        new_combo_share = round(new_combo / len(recs), 4) if recs else 0.0
        # v5: novelty sub-signals are gated on a comparison basis.
        # When the recent window IS the whole span, recent
        # concentration is 1.0 for every term and "later half"
        # birth is meaningless — v4 fired novelty for all terms on
        # short-span corpora. Concentration novelty requires a
        # non-empty baseline window; late-birth requires >=4 span
        # years.
        span_years_n = years[-1] - years[0] + 1
        n_baseline_recs = sum(1 for r in records
                              if r["year"] < recent_start)
        late_birth = t["first_year"] >= mid and span_years_n >= 4
        # effective birth: a stray early record should not hide a
        # topic that effectively starts in the recent window
        recent_concentration = (round(t["recent_count"] / t["total"], 4)
                                if t["total"] else 0.0)
        concentration_novel = (recent_concentration >= 0.7
                               and n_baseline_recs > 0)
        novelty = bool(late_birth or new_combo_share >= 0.3
                       or concentration_novel)
        mean_vel = (round(sum(_velocity_of(r, current_year) for r in recs)
                          / len(recs), 4) if recs else None)
        vel_ratio = (round(mean_vel / recent_vel_med, 4)
                     if mean_vel is not None and recent_vel_med else None)
        citation = bool(vel_ratio is not None and vel_ratio >= 1.2)
        if growth and (novelty or citation):
            verdict = "frontier"
        elif growth:
            verdict = "established_growth"
        elif novelty or citation:
            verdict = "watch"
        else:
            verdict = "not_frontier"
        rows.append({
            "term": term, "stage": t["stage"],
            "signal_grade": t["signal_grade"],
            "growth_signal": growth,
            "growth_evidence": {"burst": t["burst"],
                                "burst_ci95": ci,
                                "share_slope_ci95": slope_ci},
            "novelty_signal": novelty,
            "novelty_evidence": {"first_year": t["first_year"],
                                 "late_birth": late_birth,
                                 "recent_concentration":
                                     recent_concentration,
                                 "new_combination_share": new_combo_share,
                                 "recent_records": len(recs)},
            "citation_signal": citation,
            "citation_evidence": {"recent_mean_velocity": mean_vel,
                                  "corpus_recent_median_velocity":
                                      recent_vel_med,
                                  "velocity_ratio": vel_ratio},
            "verdict": verdict,
            "anchors_recent": t["anchors_recent"][:5]})
    rows.sort(key=lambda r: ({"frontier": 0, "established_growth": 1,
                              "watch": 2, "not_frontier": 3}[r["verdict"]],
                             -(r["growth_evidence"]["burst"] or 0),
                             r["term"]))
    return {"rule": "frontier = growth confirmed (burst CI>0 or "
                    "share-slope CI>0) AND (novelty: late birth on a "
                    ">=4-year span, >=70% of the term's records in "
                    "the recent window with a non-empty baseline "
                    "window (effective birth), or >=30% recent "
                    "records with a co-term first seen in the "
                    "recent window; OR citation: recent mean "
                    "velocity >=1.2x corpus recent median)",
            "recent_window_start": recent_start,
            "rows": rows,
            "frontiers": [r["term"] for r in rows
                          if r["verdict"] == "frontier"]}


def evolution_chains(records, terms, cfg, rename_cands, method_ev):
    """Topic evolution chains (v4): merge and split candidates from
    co-term set movement across the span, plus rename/successor
    links assembled into chains with a change year. Mechanical
    candidates with stated evidence — reading confirms."""
    years = sorted({r["year"] for r in records})
    if len(years) < 4 or not terms:
        return {"chains": [], "merge_candidates": [],
                "split_candidates": [],
                "note": "span too short for merge/split detection"}
    mid_year = years[len(years) // 2]
    term_set = {t["term"] for t in terms}
    early_co, late_co = defaultdict(Counter), defaultdict(Counter)
    early_n, late_n = Counter(), Counter()
    for r in records:
        ts = [t for t in set(r["terms"]) if t in term_set]
        for t in ts:
            if r["year"] < mid_year:
                early_n[t] += 1
                for u in ts:
                    if u != t:
                        early_co[t][u] += 1
            else:
                late_n[t] += 1
                for u in ts:
                    if u != t:
                        late_co[t][u] += 1

    def jaccard(a, b):
        a, b = set(a), set(b)
        if not a and not b:
            return None
        return round(len(a & b) / len(a | b), 4) if (a | b) else None

    # direct co-occurrence per half — a merge must also show the
    # two topics increasingly appearing together, not only sharing
    # generic context terms
    cooc_early, cooc_late = Counter(), Counter()
    for r in records:
        ts = sorted(t for t in set(r["terms"]) if t in term_set)
        tgt = cooc_early if r["year"] < mid_year else cooc_late
        for i2, a2 in enumerate(ts):
            for b2 in ts[i2 + 1:]:
                tgt[(a2, b2)] += 1
    merges = []
    tlist = sorted(term_set)
    for i, a in enumerate(tlist):
        for b in tlist[i + 1:]:
            # both topics must exist in the early half — a term
            # born late has an empty early set, which would fake
            # convergence (birth artifact, not a merge)
            if early_n[a] < 2 or early_n[b] < 2:
                continue
            je = jaccard(early_co[a], early_co[b])
            jl = jaccard(late_co[a], late_co[b])
            if je is None or jl is None:
                continue
            cooc_growth = (cooc_late[(a, b)] >= 2
                           and cooc_late[(a, b)] > cooc_early[(a, b)])
            if jl >= 0.4 and jl - je >= 0.3 and cooc_growth:
                merges.append({
                    "terms": [a, b], "kind": "merge_candidate",
                    "co_term_jaccard_early": je,
                    "co_term_jaccard_late": jl,
                    "shared_late_co_terms":
                        sorted(set(late_co[a]) & set(late_co[b]))[:6],
                    "cooccurrence_early": cooc_early[(a, b)],
                    "cooccurrence_late": cooc_late[(a, b)],
                    "change_year": mid_year, "tier": "candidate",
                    "reading": "co-term sets converge in the late "
                               "half — the two topics increasingly "
                               "share methods/objects; confirm by "
                               "reading whether they are becoming "
                               "one line or merely co-cited"})
    merges.sort(key=lambda m: (-(m["co_term_jaccard_late"]
                                 - m["co_term_jaccard_early"]),
                               m["terms"]))
    splits = []
    for t in tlist:
        je_l = jaccard(early_co[t], late_co[t])
        if je_l is None or early_n[t] < 3 or late_n[t] < 3:
            continue
        if je_l <= 0.3 and len(late_co[t]) >= 4:
            # cluster late co-terms by co-occurrence among themselves
            late_terms = sorted(late_co[t])
            parent = {u: u for u in late_terms}

            def find(x):
                while parent[x] != x:
                    parent[x] = parent[parent[x]]
                    x = parent[x]
                return x

            for r in records:
                if r["year"] < mid_year or t not in set(r["terms"]):
                    continue
                us = [u for u in set(r["terms"]) if u in parent]
                for u in us[1:]:
                    parent[find(u)] = find(us[0])
            clusters = defaultdict(list)
            for u in late_terms:
                clusters[find(u)].append(u)
            big = [sorted(v) for v in clusters.values() if len(v) >= 2]
            if len(big) >= 2:
                splits.append({
                    "term": t, "kind": "split_candidate",
                    "co_term_jaccard_early_late": je_l,
                    "late_clusters": big[:4],
                    "change_year": mid_year, "tier": "candidate",
                    "reading": "the term's co-term set turned over "
                               "and its late co-terms form separate "
                               "clusters — possible fission into "
                               "sub-lines; confirm by reading"})
    chains = []
    for rc in rename_cands or []:
        chains.append({"kind": "rename_chain",
                       "from_term": rc["early_term"],
                       "to_term": rc["late_term"],
                       "change_year": rc["late_span"][0],
                       "evidence": rc["similarity_evidence"],
                       "tier": "candidate"})
    first_year_of = {t["term"]: t["first_year"] for t in terms}
    for sc in (method_ev or {}).get("successor_candidates", []):
        chains.append({"kind": "succession_chain",
                       "from_term": sc.get("fading"),
                       "to_term": sc.get("rising"),
                       "change_year": first_year_of.get(sc.get("rising")),
                       "evidence": [f"shared co-terms: "
                                    f"{sc.get('shared_co_terms', [])}"],
                       "tier": "candidate"})
    return {"chains": chains, "merge_candidates": merges[:10],
            "split_candidates": splits[:10],
            "mid_year": mid_year,
            "note": "merge = co-term Jaccard late>=0.4 and rises "
                    ">=0.3 vs early AND direct co-occurrence grows "
                    "(late>=2 and > early); split = own co-term "
                    "Jaccard early-vs-late <=0.3 with >=2 late "
                    "co-term clusters; all candidates require "
                    "reading"}


def driver_candidates(records, terms, cfg):
    """Evolution driver hypotheses (v4): for each term with a
    changepoint or claimed inflection, mechanically compare the
    windows before/after the change year — venues/authors entering,
    co-term shifts, citation-velocity shift — and state the
    observable correlates as hypothesized drivers with record
    anchors. The agent upgrades a hypothesis only with material
    evidence (overrides drivers); the lazy path still answers
    'when, and alongside what, did it change'."""
    out = []
    by_term = defaultdict(list)
    for r in records:
        for t in set(r["terms"]):
            by_term[t].append(r)
    years = sorted({r["year"] for r in records})
    if not years:
        return out
    current_year = cfg.get("current_year") or years[-1]
    for t in terms:
        cp = t.get("changepoint")
        change_year = cp["split_year"] if cp else None
        if change_year is None or cp.get("delta", 0) < 0.02:
            continue
        recs = by_term.get(t["term"], [])
        pre = [r for r in recs if r["year"] < change_year]
        post = [r for r in recs if r["year"] >= change_year]
        if len(pre) < 2 or len(post) < 2:
            continue
        pre_venues = {r["venue"] for r in pre if r["venue"]}
        post_venues = {r["venue"] for r in post if r["venue"]}
        pre_auth = {a for r in pre for a in r["authors"]}
        post_auth = {a for r in post for a in r["authors"]}
        pre_co = Counter(u for r in pre for u in set(r["terms"])
                         if u != t["term"])
        post_co = Counter(u for r in post for u in set(r["terms"])
                          if u != t["term"])
        gained_co = sorted(set(post_co) - set(pre_co))[:5]
        lost_co = sorted(set(pre_co) - set(post_co))[:5]
        pre_vel = round(sum(_velocity_of(r, current_year) for r in pre)
                        / len(pre), 4)
        post_vel = round(sum(_velocity_of(r, current_year) for r in post)
                         / len(post), 4)
        correlates = []
        new_venues = sorted(post_venues - pre_venues)
        if new_venues:
            correlates.append(f"venues entering after the change: "
                              f"{new_venues[:4]}")
        new_auth = sorted(post_auth - pre_auth)
        if new_auth:
            correlates.append(f"{len(new_auth)} authors first appear "
                              f"on this topic after the change "
                              f"(e.g. {new_auth[:3]})")
        if gained_co:
            correlates.append(f"co-terms gained: {gained_co}")
        if lost_co:
            correlates.append(f"co-terms lost: {lost_co}")
        if pre_vel and abs(post_vel - pre_vel) / pre_vel >= 0.5:
            correlates.append(f"mean citation velocity {pre_vel} -> "
                              f"{post_vel}")
        out.append({
            "term": t["term"], "change_year": change_year,
            "rate_before": cp["rate_before"],
            "rate_after": cp["rate_after"],
            "records_before": len(pre), "records_after": len(post),
            "observable_correlates": correlates,
            "tier": "hypothesized",
            "evidence_records": sorted(r["id"] for r in post)[:5],
            "note": "correlates are mechanical observations around "
                    "the changepoint, not causal proof; upgrade "
                    "via overrides drivers only with material "
                    "evidence (a paper/review stating the driver)"})
    out.sort(key=lambda d: (d["term"], d["change_year"]))
    return out


def baseline_comparison(records, terms, cfg, frontier):
    """Verifiable-gain evidence (v4): run the naive baselines a
    base agent would use — rank by total count, rank by raw count
    growth without share correction, representatives by total
    citations — on the SAME corpus, and tabulate where they
    disagree with the skill's computed judgments, with reason
    codes. Disagreements are the measurable gain."""
    years = sorted({r["year"] for r in records})
    if not years or not terms:
        return {"disagreements": [], "summary": {}}
    recent_years = cfg.get("recent_years", 3)
    recent_start = years[-1] - recent_years + 1
    n_recent = sum(1 for r in records if r["year"] >= recent_start)
    n_base = len(records) - n_recent
    # span years, symmetric with the recent denominator (v5: v4
    # counted only years present in the baseline)
    base_years_n = max(recent_start - years[0], 1)
    frontier_terms = set(frontier.get("frontiers", []))
    skill_emerging = {t["term"] for t in terms
                      if t["stage"] == "emerging"}
    disagreements = []
    for t in terms:
        # naive raw-growth baseline: annualized count ratio >= 2
        raw_ratio = None
        if t["baseline_count"] > 0:
            raw_ratio = round((t["recent_count"] / recent_years) /
                              (t["baseline_count"] / base_years_n), 3)
        naive_emerging = bool(raw_ratio is not None and raw_ratio >= 2
                              and t["recent_count"] >= 3)
        skill_em = t["term"] in skill_emerging
        if naive_emerging and not skill_em:
            reasons = []
            if "base_effect_suspect" in t["flags"]:
                reasons.append("base_effect: tiny baseline inflates "
                               "the raw ratio")
            ci = t.get("burst_ci95") or [None, None]
            if ci[0] is not None and ci[0] <= 0:
                reasons.append("share burst CI includes 0: growth "
                               "not separable from fluctuation")
            if t["burst"] <= 0.01:
                reasons.append("corpus-growth artifact: counts rose "
                               "with the corpus, share did not")
            disagreements.append({
                "term": t["term"], "kind": "baseline_false_emerging",
                "baseline_verdict": f"emerging (raw count ratio "
                                    f"{raw_ratio}x)",
                "skill_verdict": f"{t['stage']} (burst "
                                 f"{t['burst']:+.4f}, CI {ci})",
                "reasons": reasons or ["share-based criteria not met"]})
        if skill_em and not naive_emerging:
            disagreements.append({
                "term": t["term"], "kind": "baseline_missed_emerging",
                "baseline_verdict": f"not emerging (raw count ratio "
                                    f"{raw_ratio}x)",
                "skill_verdict": f"emerging (burst {t['burst']:+.4f}, "
                                 f"CI {t.get('burst_ci95')})",
                "reasons": ["share rose while raw counts were flat "
                            "or the corpus shrank — count ranking "
                            "cannot see it"]})
    # count-ranking baseline frontier list vs skill frontier set
    by_count = sorted(terms, key=lambda t: (-t["total"], t["term"]))
    naive_frontier = [t["term"] for t in by_count[:max(len(frontier_terms), 3)]]
    # citation-total representatives baseline
    by_cit = sorted(records, key=lambda r: (-r["citations"], r["id"]))
    naive_reps = [r["id"] for r in by_cit[:5]]
    disagreements.sort(key=lambda d: (d["kind"], d["term"]))
    return {
        "baselines": {
            "raw_growth": "annualized recent/baseline count ratio "
                          ">=2 and recent>=3, no share correction, "
                          "no CI",
            "count_ranking": "top terms by total record count",
            "citation_total": "top records by total citations"},
        "naive_frontier_by_count": naive_frontier,
        "skill_frontiers": sorted(frontier_terms),
        "naive_representatives_by_citations": naive_reps,
        "disagreements": disagreements,
        "summary": {
            "baseline_false_emerging":
                sum(1 for d in disagreements
                    if d["kind"] == "baseline_false_emerging"),
            "baseline_missed_emerging":
                sum(1 for d in disagreements
                    if d["kind"] == "baseline_missed_emerging"),
            "note": "same corpus, same records: every disagreement "
                    "is a judgment the naive baseline gets wrong "
                    "that the share/CI-based computation corrects "
                    "(or vice versa — reasons state which)"}}


def forecast_backtest(records, terms, yearly_rows, cfg):
    """Forecast skill evidence (v4): hold out the last 2 years,
    fit the same OLS models on the earlier window, and score the
    held-out predictions (PI coverage + absolute error). A
    forecast method that cannot backtest is labelled as such."""
    years = [r["year"] for r in yearly_rows]
    if len(years) < 7:
        return {"computable": False,
                "reason": f"{len(years)} yearly points; backtest "
                          f"needs >=7 (5 fit + 2 holdout)",
                "tier": "candidate"}
    holdout = years[-2:]
    fit_rows = yearly_rows[:-2]
    xs = [r["year"] for r in fit_rows]
    fit = ols_slope(xs, [float(r["count"]) for r in fit_rows])
    corpus_rows = []
    if fit:
        actual = {r["year"]: r["count"] for r in yearly_rows}
        for y in holdout:
            p = predict_interval(fit, y)
            if p:
                lo = max(p["pi95"][0], 0.0) if p["pi95"] else None
                hi = p["pi95"][1] if p["pi95"] else None
                corpus_rows.append({
                    "year": y, "predicted": round(max(p["point"], 0.0), 2),
                    "pi95": [lo, hi], "actual": actual[y],
                    "within_pi": bool(lo is not None
                                      and lo <= actual[y] <= hi),
                    "abs_error": round(abs(actual[y] - p["point"]), 2)})
    year_totals = Counter(r["year"] for r in records)
    term_rows = []
    for t in terms:
        shares_fit = [(t["by_year"].get(str(y), 0) / year_totals[y])
                      if year_totals.get(y) else 0.0 for y in xs]
        tfit = ols_slope(xs, shares_fit)
        if not tfit:
            continue
        for y in holdout:
            p = predict_interval(tfit, y)
            if not p:
                continue
            act = (t["by_year"].get(str(y), 0) / year_totals[y]) \
                if year_totals.get(y) else 0.0
            lo = max(p["pi95"][0], 0.0) if p["pi95"] else None
            hi = min(p["pi95"][1], 1.0) if p["pi95"] else None
            term_rows.append({
                "term": t["term"], "year": y,
                "predicted_share": round(min(max(p["point"], 0.0), 1.0), 4),
                "pi95": [lo, hi], "actual_share": round(act, 4),
                "within_pi": bool(lo is not None and lo <= act <= hi)})
    all_rows = corpus_rows + term_rows
    covered = sum(1 for r in all_rows if r["within_pi"])
    return {"computable": True,
            "fit_window": [xs[0], xs[-1]], "holdout_years": holdout,
            "corpus": corpus_rows, "terms": term_rows,
            "pi_coverage": (round(covered / len(all_rows), 4)
                            if all_rows else None),
            "predictions_scored": len(all_rows),
            "reading": "PI coverage near 0.95 supports the interval "
                       "method on this corpus; low coverage means "
                       "the forecasts' intervals are overconfident "
                       "and grades should be read down"}


def source_composition(records):
    """Per-period source composition (v4): which material sources
    and venues feed each period — a source entering mid-range is
    a coverage break that can manufacture trends."""
    years = sorted({r["year"] for r in records})
    if not years:
        return {"periods": [], "coverage_break_candidates": []}
    third = max(len(years) // 3, 1)
    periods = [("early", years[:third]),
               ("mid", years[third:2 * third] or years[third:]),
               ("recent", years[2 * third:] or years[-third:])]
    out, seen_sources = [], {}
    breaks = []
    for name, ys in periods:
        recs = [r for r in records if r["year"] in set(ys)]
        src = Counter()
        for r in recs:
            a = r.get("anchor", "") or ""
            src[a.split(":")[0].split("#")[0] or "(no anchor)"] += 1
        ven = Counter(r["venue"] for r in recs if r["venue"])
        for s in src:
            if s not in seen_sources and name != "early":
                breaks.append({
                    "source": s, "first_period": name,
                    "records": src[s],
                    "reading": "source appears only from this "
                               "period — absolute growth across "
                               "this boundary may be a coverage "
                               "artifact; prefer share trends"})
            seen_sources[s] = name
        out.append({"period": name, "years": [ys[0], ys[-1]],
                    "records": len(recs),
                    "sources": dict(sorted(src.items())),
                    "top_venues": dict(ven.most_common(5))})
    return {"periods": out, "coverage_break_candidates": breaks}


# ---------------------------------------------------------------- assembly

def build_claims(result, records=None):
    """Claims register: every quantitative statement the report makes,
    with numbers, window, anchors, method, and tier. v3: trend claims
    also carry a data_anchor (the recomputable table row), verbatim
    evidence quotes, and named counter-records. Gap entries stay
    candidates until exclusion evidence is completed (a protocol
    scaffold mined from the materials may prefill part of it)."""
    by_id = {r["id"]: r for r in (records or [])}

    def _term_sentence(r, term):
        """Verbatim sentence from the record's text that mentions
        the term (full phrase, or >=2 of its tokens). v5: v4's
        evidence quotes were the record's stored quote, which for
        mined records is usually just "Title (year)" — it proves
        the record exists, not what it says about the topic. A
        sentence-level quote is the 段落-level evidence link."""
        text = r.get("text", "") or ""
        if not text or not term:
            return None
        toks = [w for w in term.lower().split() if len(w) >= 3]

        def matches(s):
            low = s.lower()
            return term.lower() in low or (
                toks and sum(1 for w in toks if w in low) >= 2)

        # prefer a clean body line (PDF text joins title/author
        # lines into pseudo-sentences); fall back to sentences
        for ln in text.splitlines():
            s = " ".join(ln.split())
            if 25 <= len(s) <= 240 and matches(s) \
                    and s.lower() != (r.get("title", "") or "").lower():
                return s
        for sent in re.split(r"(?<=[.!?。！？])\s+",
                             " ".join(text.split())):
            s = sent.strip()
            if len(s) >= 20 and matches(s):
                return s[:240]
        return None

    def quotes_for(ids, cap=3, term=None):
        out = []
        for rid in ids:
            r = by_id.get(rid)
            if not r:
                continue
            sent = _term_sentence(r, term) if term else None
            if sent:
                out.append({"record_id": rid, "year": r["year"],
                            "quote": sent,
                            "quote_source": "record_text_sentence",
                            "anchor": r.get("anchor", "")})
            elif r.get("quote"):
                out.append({"record_id": rid, "year": r["year"],
                            "quote": r["quote"][:240],
                            "quote_source": "record_quote",
                            "anchor": r.get("anchor", "")})
            if len(out) >= cap:
                break
        return out

    claims = []
    n = [0]

    def add(type_, tier, statement, numbers, window, anchors, method,
            uncertainty, extra=None):
        n[0] += 1
        c = {"claim_id": f"C{n[0]:03d}", "type": type_, "tier": tier,
             "statement": statement, "numbers": numbers,
             "window": window, "anchors": anchors, "method": method,
             "uncertainty": uncertainty}
        if extra:
            c.update(extra)
        claims.append(c)
        return c

    ys = result["yearly_summary"]
    span = result["corpus"]["span"]
    slope = ys.get("share_slope") or {}
    add("corpus_trend", "supported",
        f"Corpus volume {span[0]}-{span[1]}: CAGR {ys.get('cagr')}, "
        f"share slope {slope.get('slope')} per year "
        f"(95% CI {slope.get('ci95')}).",
        {"cagr": ys.get("cagr"), "share_slope": slope.get("slope"),
         "share_slope_ci95": slope.get("ci95"),
         "total_records": ys.get("total_records")},
        span, ["corpus:yearly_table"],
        "yearly counts, CAGR first->last nonzero year, OLS share slope",
        "Corpus-coverage breaks (backfile additions) make absolute "
        "growth across the break uninterpretable; recent-edge years "
        "may be undercounted by indexing lag.")
    for inf in ys.get("claimed_inflections", []):
        add("inflection", "supported",
            f"Claimed {inf['kind']} inflection at {inf['year']} "
            f"(MA3 {inf['ma3_before']} -> {inf['ma3_at']} -> "
            f"{inf['ma3_after']}).",
            {"year": inf["year"], "kind": inf["kind"],
             "ma3": [inf["ma3_before"], inf["ma3_at"], inf["ma3_after"]]},
            span, ["corpus:yearly_table"],
            "MA3 sign change passing Poisson-scale magnitude gate and "
            ">=2-point persistence",
            "Inflection timing is caliber-dependent; see caliber "
            "sensitivity.")
    for inf in ys.get("candidate_inflections", []):
        add("inflection", "candidate",
            f"Candidate {inf['kind']} at {inf['year']} not claimed: "
            f"{'; '.join(inf.get('candidate_reasons', []))}.",
            {"year": inf["year"], "kind": inf["kind"]},
            span, ["corpus:yearly_table"],
            "MA3 sign change failing magnitude/persistence gate",
            "Discrete fluctuation cannot be separated from a real "
            "turn on current data.")
    w = result["windows"]
    matrix_rows = {r["term"]: r for r in
                   result.get("term_year_matrix", {}).get("rows", [])}
    mig_rows = {r["term"]: r for r in
                result.get("hotspot_migration", {}).get("rows", [])}
    for t in result["terms"]:
        anchors = (t["anchors_recent"][:5] + t["anchors_baseline"][:5])
        mr = matrix_rows.get(t["term"], {})
        extra = {
            "data_anchor": {
                "table": "term_year_matrix",
                "term": t["term"],
                "years": result.get("term_year_matrix", {}).get("years"),
                "counts": mr.get("counts"),
                "shares": mr.get("shares"),
                "cagr": mr.get("cagr"),
                "inflections": mr.get("inflections")},
            "evidence_quotes": quotes_for(anchors, term=t["term"]),
            "counter_records": result.get("counter_records", {})
            .get(t["term"], {}).get("records", []),
        }
        if t["stage"] == "indeterminate_no_baseline":
            statement = (
                f"Topic '{t['term']}' cannot be staged: the corpus "
                f"has no baseline window (all records fall in the "
                f"recent window {w['recent_window']}), so no "
                f"direction is asserted; recent rate "
                f"{t['recent_rate']} on {t['recent_count']} of "
                f"{t['total']} records, signal {t['signal_grade']}.")
        else:
            statement = (
                f"Topic '{t['term']}' staged {t['stage']} "
                f"(burst {t['burst']:+.4f}, 95% CI {t['burst_ci95']}, "
                f"ratio {t['rate_ratio']}, signal {t['signal_grade']}"
                f"{', flags: ' + ', '.join(t['flags']) if t['flags'] else ''}"
                f"{', saturation plateau' if t['saturation_plateau'] else ''}).")
        add("topic_stage",
            "supported" if t["signal_grade"] in ("strong", "moderate")
            else "candidate",
            statement,
            {"burst": t["burst"], "burst_ci95": t["burst_ci95"],
             "rate_ratio": t["rate_ratio"],
             "recent_count": t["recent_count"],
             "baseline_count": t["baseline_count"],
             "share_slope": (t["share_slope"] or {}).get("slope")},
            {"recent": w["recent_window"], "baseline": w["baseline_window"]},
            anchors,
            "recent-vs-baseline per-record rate difference (Newcombe "
            "CI), OLS share slope, stated stage criteria",
            "Stage thresholds are conventions; caliber and alias "
            "sensitivity reported separately. "
            + ("Small-n descriptive basis." if t["statistical_basis"]
               == "descriptive_only" else ""),
            extra=extra)
        mg = mig_rows.get(t["term"])
        if mg and mg["direction"] != "stable":
            add("hotspot_migration",
                "supported" if mg["delta_recent_early_ci95"][0] is not None
                and (mg["delta_recent_early_ci95"][0] > 0
                     or mg["delta_recent_early_ci95"][1] < 0)
                else "candidate",
                f"Hotspot migration '{t['term']}': {mg['direction']} "
                f"(early rate {mg['rates']['early']}, mid "
                f"{mg['rates']['mid']}, recent {mg['rates']['recent']}; "
                f"recent-early delta {mg['delta_recent_early']:+.4f} "
                f"CI {mg['delta_recent_early_ci95']}).",
                {"counts": mg["counts"], "rates": mg["rates"],
                 "delta_recent_early": mg["delta_recent_early"],
                 "delta_recent_mid": mg["delta_recent_mid"]},
                result.get("hotspot_migration", {}).get("windows"),
                anchors,
                "three-window per-record rates (early/mid/recent) "
                "with Newcombe CI on recent-early",
                "Window split is a stated convention; mid-window "
                "drops can reflect indexing lag at the recent edge.",
                extra={"data_anchor": {"table": "hotspot_migration",
                                       "term": t["term"]},
                       "evidence_quotes": quotes_for(
                           anchors, term=t["term"])})
        if t.get("divergence"):
            add("counter_evidence", "supported",
                f"Topic '{t['term']}' diverges: {t['divergence']} "
                f"(share burst {t['burst']:+.4f} vs absolute "
                f"{t['recent_count']} recent / {t['baseline_count']} "
                f"baseline records).",
                {"burst": t["burst"], "recent_count": t["recent_count"],
                 "baseline_count": t["baseline_count"]},
                {"recent": w["recent_window"],
                 "baseline": w["baseline_window"]},
                anchors,
                "share trend vs absolute-count trend comparison",
                "Share staging must not be reported as absolute "
                "shrinkage/growth without this pairing.",
                extra={"data_anchor": {"table": "term_year_matrix",
                                       "term": t["term"],
                                       "counts": mr.get("counts")}})
    for cs in result.get("cooling_signals", []):
        t = next((x for x in result["terms"] if x["term"] == cs["term"]),
                 None)
        add("cooling", "supported",
            f"Cooling signals for '{cs['term']}': "
            + "; ".join(cs["signals"]) + ".",
            {"burst": cs["burst"], "burst_ci95": cs["burst_ci95"]},
            {"recent": w["recent_window"],
             "baseline": w["baseline_window"]},
            (t["anchors_recent"][:5] if t else []),
            "mid->recent rate drop, saturation test, slope-CI "
            "confirmation check, share/absolute divergence",
            "Cooling is a signal bundle, not proof of field-level "
            "decline; recent-edge lag can mimic cooling.")
    for rc in result.get("rename_candidates", []):
        add("rename_candidate", "candidate",
            f"Possible rename: '{rc['early_term']}' "
            f"({rc['early_span']}) -> '{rc['late_term']}' "
            f"({rc['late_span']}); evidence: "
            + "; ".join(rc["similarity_evidence"]) + ".",
            {"early_span": rc["early_span"],
             "late_span": rc["late_span"]},
            span, rc["early_records"][:3] + rc["late_records"][:3],
            "complementary lifetime profiles + similarity evidence "
            "(co-terms/authors/venues/text)",
            "Unmerged readings are reported; merging requires "
            "material evidence of the rename (see action).",
            extra={"action": rc["action"],
                   "evidence_quotes": quotes_for(
                       rc["early_records"][:2] + rc["late_records"][:2],
                       term=rc["late_term"])})
    for stage, info in result["representatives"].items():
        for p in info["representatives"]:
            add("representative", "supported",
                f"Stage '{stage}' representative {p['id']} "
                f"({p['year']}): {p['rationale']}.",
                {"velocity": p["velocity"], "citations": p["citations"],
                 "year": p["year"]},
                span, [p["id"]],
                "combined criteria: citation velocity, term coverage, "
                "earliest, most recent (never total citations alone)",
                "Originator status requires reading verification; "
                "citation velocity only partly corrects age bias.")
    # v4: frontier verdicts, evolution chains, drivers, baselines,
    # forecast backtest — every quantitative statement registered
    for fr in result.get("frontier_assessment", {}).get("rows", []):
        if fr["verdict"] not in ("frontier", "established_growth",
                                 "watch"):
            continue
        ge, ne, ce = (fr["growth_evidence"], fr["novelty_evidence"],
                      fr["citation_evidence"])
        add("frontier_verdict",
            "supported" if fr["verdict"] == "frontier" else "candidate",
            f"Frontier verdict '{fr['term']}': {fr['verdict']} "
            f"(growth={'yes' if fr['growth_signal'] else 'no'} "
            f"burst {ge['burst']:+.4f} CI {ge['burst_ci95']}; "
            f"novelty={'yes' if fr['novelty_signal'] else 'no'} "
            f"first {ne['first_year']}, recent concentration "
            f"{ne.get('recent_concentration')}, new-combination "
            f"share {ne['new_combination_share']}; citation="
            f"{'yes' if fr['citation_signal'] else 'no'} velocity "
            f"ratio {ce['velocity_ratio']}).",
            {"burst": ge["burst"], "burst_ci95": ge["burst_ci95"],
             "new_combination_share": ne["new_combination_share"],
             "velocity_ratio": ce["velocity_ratio"]},
            {"recent": w["recent_window"],
             "baseline": w["baseline_window"]},
            fr["anchors_recent"],
            "explicit frontier rule: growth confirmed AND (novelty "
            "OR citation signal), each signal a stated computed rule",
            "Novelty/citation signals are corpus-relative; a "
            "frontier verdict is bounded by this corpus and window.",
            extra={"data_anchor": {"table": "frontier_assessment",
                                   "term": fr["term"]},
                   "evidence_quotes": quotes_for(
                       fr["anchors_recent"], term=fr["term"])})
    ec = result.get("evolution_chains", {})
    for ch in ec.get("chains", []):
        add("evolution_chain", "candidate",
            f"Evolution chain ({ch['kind']}): '{ch['from_term']}' -> "
            f"'{ch['to_term']}' around {ch['change_year']}; "
            f"evidence: {'; '.join(ch['evidence'])}.",
            {"change_year": ch["change_year"]}, span,
            [], "rename/successor candidates assembled into chains",
            "Mechanical candidate; confirm succession/rename by "
            "reading before narrating as fact.",
            extra={"data_anchor": {"table": "evolution_chains"}})
    for mc in ec.get("merge_candidates", []):
        add("evolution_chain", "candidate",
            f"Merge candidate {mc['terms']}: co-term Jaccard "
            f"{mc['co_term_jaccard_early']} -> "
            f"{mc['co_term_jaccard_late']} (shared late co-terms "
            f"{mc['shared_late_co_terms']}).",
            {"jaccard_early": mc["co_term_jaccard_early"],
             "jaccard_late": mc["co_term_jaccard_late"]},
            span, [], "co-term set convergence across span halves",
            "Convergence can reflect co-citation fashion, not "
            "topic fusion; reading required.",
            extra={"data_anchor": {"table": "evolution_chains"}})
    for sc_ in ec.get("split_candidates", []):
        add("evolution_chain", "candidate",
            f"Split candidate '{sc_['term']}': own co-term Jaccard "
            f"early-vs-late {sc_['co_term_jaccard_early_late']}, "
            f"late clusters {sc_['late_clusters']}.",
            {"jaccard": sc_["co_term_jaccard_early_late"]},
            span, [], "co-term turnover + late co-term clustering",
            "Cluster structure is co-occurrence-based; sub-lines "
            "require reading confirmation.",
            extra={"data_anchor": {"table": "evolution_chains"}})
    for dc in result.get("driver_candidates", []):
        add("evolution_driver", "candidate",
            f"Driver hypothesis '{dc['term']}' change at "
            f"{dc['change_year']} (rate {dc['rate_before']} -> "
            f"{dc['rate_after']}): "
            + ("; ".join(dc["observable_correlates"])
               or "no mechanical correlate observed") + ".",
            {"change_year": dc["change_year"],
             "rate_before": dc["rate_before"],
             "rate_after": dc["rate_after"]},
            span, dc["evidence_records"],
            "before/after changepoint comparison of venues, "
            "authors, co-terms, citation velocity",
            "Correlates are not causal proof; upgrade only with "
            "material evidence via overrides drivers.",
            extra={"data_anchor": {"table": "driver_candidates",
                                   "term": dc["term"]},
                   "evidence_quotes": quotes_for(
                       dc["evidence_records"], term=dc["term"])})
    bc = result.get("baseline_comparison", {})
    for d in bc.get("disagreements", []):
        add("baseline_disagreement", "supported",
            f"Baseline disagreement '{d['term']}' ({d['kind']}): "
            f"naive baseline says {d['baseline_verdict']}; skill "
            f"says {d['skill_verdict']}; reasons: "
            + "; ".join(d["reasons"]) + ".",
            {"kind": d["kind"]},
            {"recent": w["recent_window"],
             "baseline": w["baseline_window"]},
            (next((t["anchors_recent"][:3] for t in result["terms"]
                   if t["term"] == d["term"]), [])),
            "same-corpus naive baselines (raw count growth, count "
            "ranking, citation totals) vs share/CI computation",
            "Baseline definitions are stated conventions; the "
            "disagreement table is the verifiable-gain evidence.",
            extra={"data_anchor": {"table": "baseline_comparison",
                                   "term": d["term"]}})
    fb = result.get("forecast_backtest", {})
    if fb.get("computable"):
        add("forecast_backtest", "supported",
            f"Forecast backtest: fit {fb['fit_window']}, holdout "
            f"{fb['holdout_years']}; 95% PI coverage "
            f"{fb['pi_coverage']} over {fb['predictions_scored']} "
            f"scored predictions.",
            {"pi_coverage": fb["pi_coverage"],
             "predictions_scored": fb["predictions_scored"]},
            fb["holdout_years"], ["corpus:yearly_table"],
            "hold-out backtest of the same OLS interval models",
            "Backtest covers 2 holdout years on this corpus; "
            "regime change remains unforecastable.",
            extra={"data_anchor": {"table": "forecast_backtest"}})
    scaffold = result.get("protocol_scaffold") or {}
    scaffold_fields = scaffold.get("fields", {}) if scaffold.get("found") \
        else {}

    def exclusion_scaffold(required):
        ev = dict(required)
        prefilled = {}
        if scaffold_fields.get("databases"):
            prefilled["search_sources"] = [
                q["quote"] for q in scaffold_fields["databases"]][:3]
        if scaffold_fields.get("query"):
            prefilled["query"] = scaffold_fields["query"][0]["quote"]
        if scaffold_fields.get("search_date"):
            prefilled["search_date"] = \
                scaffold_fields["search_date"][0]["quote"]
        ev["scaffold_prefilled_from_materials"] = prefilled
        ev["scaffold_note"] = (
            "Fields prefilled verbatim from the case materials' "
            "protocol lines; the agent must verify they describe "
            "the actual search behind this corpus and complete "
            "near_misses + claim_boundary before this candidate "
            "can be upgraded (overrides.json).")
        return ev

    for g in result["gap_candidates"]["unexplored_intersections"]:
        add("gap", "candidate",
            f"Unexplored-intersection candidate: {g['pair'][0]} x "
            f"{g['pair'][1]} (0 co-occurrences, expected "
            f"{g['expected_under_independence']} under independence).",
            {"cooccurrences": 0,
             "expected_under_independence":
                 g["expected_under_independence"]},
            span, [], "independence-expectation surprise scoring",
            "Candidate only. A gap claim requires documented "
            "exclusion evidence: search sources/query/date, "
            "near-misses and why they do not fill the gap, and the "
            "claim boundary.",
            extra={"exclusion_evidence":
                   exclusion_scaffold(g["exclusion_evidence_required"]),
                   "gap_key": f"{g['pair'][0]} x {g['pair'][1]}"})
    for g in result["gap_candidates"]["abandoned_topics"]:
        add("gap", "candidate",
            f"Abandoned-topic candidate: {g['term']} (last seen "
            f"{g['last_year']}, {g['total']} records).",
            {"last_year": g["last_year"], "total": g["total"]},
            span, [], "last-appearance scan with support threshold",
            "Candidate only. Must distinguish solved / refuted / "
            "superseded / retrieval miss with exclusion evidence "
            "before claiming a gap.",
            extra={"exclusion_evidence":
                   exclusion_scaffold(g["exclusion_evidence_required"]),
                   "gap_key": f"abandoned:{g['term']}"})
    for oq in result.get("open_questions", []):
        add("open_question", "candidate",
            f"Open-question candidate raised by "
            f"{oq['n_records']} record(s) "
            f"({', '.join(oq['raised_by_records'][:4])}): "
            + (oq["quotes"][0]["quote"][:160] if oq["quotes"] else ""),
            {"n_records": oq["n_records"], "years": oq["years"],
             "repeated": oq["repeated"]},
            span, oq["raised_by_records"][:5],
            "limitation/future-work sentence mining with verbatim "
            "quotes, clustered by shared content tokens",
            "Candidate only: check whether later records in the "
            "corpus answer it before any gap claim; exclusion "
            "evidence still required.",
            extra={"evidence_quotes": oq["quotes"][:3],
                   "gap_key": "openq:" + "+".join(
                       oq["raised_by_records"][:3])})
    for per in result.get("stage_periods", {}).get("periods", []):
        for p in per["representatives"]:
            add("period_representative", "supported",
                f"Period {per['period']} ({per['years'][0]}-"
                f"{per['years'][1]}) representative {p['id']} "
                f"({p['year']}): {p['rationale']}.",
                {"velocity": p["velocity"],
                 "citations": p["citations"], "year": p["year"],
                 "period": per["period"]},
                per["years"], [p["id"]],
                "per-period combined criteria: velocity, "
                "earliness, term coverage",
                "Period boundaries follow the stated basis "
                f"({result['stage_periods'].get('basis')}); "
                "originator status requires reading.",
                extra={"evidence_quotes": quotes_for([p["id"]], cap=1)})
    fc = result["forecasts"]
    if fc.get("corpus", {}).get("predictions"):
        add("forecast", "extrapolation",
            "Corpus volume forecast (OLS extrapolation with 95% "
            "prediction intervals; see forecasts block).",
            {"predictions": fc["corpus"]["predictions"]},
            fc["corpus"].get("fitted_window"), ["corpus:yearly_table"],
            fc["corpus"].get("model"),
            "Extrapolation, not a finding: assumes unchanged corpus "
            "coverage and inclusion rules.",
            extra={"grade": fc["corpus"].get("grade"),
                   "uncertainty_sources":
                       fc["corpus"].get("uncertainty_sources", [])})
    for tf in fc.get("terms", []):
        if tf.get("predictions"):
            add("forecast", "extrapolation",
                f"Topic '{tf['term']}' share forecast (OLS "
                f"extrapolation with 95% prediction intervals).",
                {"predictions": tf["predictions"],
                 "slope": tf.get("slope")},
                tf.get("fitted_window"),
                next((t["anchors_recent"][:3] for t in result["terms"]
                      if t["term"] == tf["term"]), []),
                tf.get("model"),
                "Extrapolation under stated assumptions; intervals "
                "widen with horizon and do not cover regime change.",
                extra={"grade": tf.get("grade"),
                       "uncertainty_sources":
                           tf.get("uncertainty_sources", [])})
        elif tf.get("forecast_status") == "qualitative_scenario":
            add("forecast", "scenario",
                tf.get("scenario", ""),
                {"grade": "qualitative_scenario"},
                span,
                next((t["anchors_recent"][:3] for t in result["terms"]
                      if t["term"] == tf["term"]), []),
                "bounded qualitative scenario from stage + signal "
                "grade; no numeric extrapolation at this support",
                "Scenario, not a finding: assumes comparable corpus "
                "composition and no regime change.",
                extra={"grade": "qualitative_scenario",
                       "uncertainty_sources":
                           tf.get("uncertainty_sources", [])})
    return claims


def build_evidence_matrix(input_count, kept, merges, problems):
    merged_ids = {m["merged"]: m for m in merges}
    rows = []
    for r in kept:
        rows.append({"id": r["id"], "disposition": "used",
                     "reason": None, "year": r["year"],
                     "terms": r["terms"], "citations": r["citations"],
                     "venue": r["venue"], "title": r["title"],
                     "anchor": r.get("anchor", "")})
    for mid, m in merged_ids.items():
        rows.append({"id": mid, "disposition": "duplicate_merged",
                     "reason": f"{m['rule']} -> kept {m['kept']}",
                     "year": None, "terms": [], "citations": None,
                     "venue": "", "title": "", "anchor": ""})
    for p in problems:
        rows.append({"id": p["id"], "disposition": "rejected",
                     "reason": f"{p['problem']}: {p.get('value')}",
                     "year": None, "terms": [], "citations": None,
                     "venue": "", "title": "", "anchor": ""})
    rows.sort(key=lambda x: x["id"])
    counts = Counter(r["disposition"] for r in rows)
    return {"input_records": input_count,
            "accounted": len(rows),
            "conservation_ok": len(rows) == input_count,
            "counts": dict(counts), "records": rows}


def build_coverage(records, problems, insufficient, windows, cfg):
    years = sorted({r["year"] for r in records})
    span = [years[0], years[-1]] if years else [None, None]
    per_year = Counter(r["year"] for r in records)
    zero_years = [y for y in range(span[0], span[1] + 1)
                  if per_year.get(y, 0) == 0] if years else []
    return {
        "time_span": span,
        "records_per_year": {str(y): per_year.get(y, 0)
                             for y in range(span[0], span[1] + 1)}
        if years else {},
        "zero_record_years_in_span": zero_years,
        "records_rejected_bad_year": len(problems),
        "recent_window": windows.get("recent_window"),
        "baseline_window": windows.get("baseline_window"),
        "insufficient_data_terms": insufficient,
        "uncovered_areas_note": "Subfields/time ranges absent from "
                                "the provided corpus cannot support "
                                "trend or gap claims; absence here is "
                                "a coverage statement, not a finding.",
    }


def build_counter_evidence(result):
    items = []
    for t in result["terms"]:
        if t["stage"] == "declining":
            items.append({"kind": "declining_topic", "term": t["term"],
                          "burst": t["burst"],
                          "burst_ci95": t["burst_ci95"],
                          "recent_count": t["recent_count"],
                          "baseline_count": t["baseline_count"]})
        if t.get("divergence"):
            items.append({"kind": "share_absolute_divergence",
                          "term": t["term"], "divergence": t["divergence"],
                          "burst": t["burst"]})
        if "base_effect_suspect" in t["flags"]:
            items.append({"kind": "base_effect_suspect", "term": t["term"],
                          "baseline_count": t["baseline_count"],
                          "recent_count": t["recent_count"],
                          "rate_ratio": t["rate_ratio"]})
    for cs in result.get("cooling_signals", []):
        items.append({"kind": "cooling_signal", "term": cs["term"],
                      "signals": cs["signals"]})
    for term, cr in result.get("counter_records", {}).items():
        items.append({"kind": "counter_records", "term": term,
                      "counter_kind": cr["kind"],
                      "record_ids": [r["id"] for r in cr["records"]]})
    for rc in result.get("rename_candidates", []):
        items.append({"kind": "rename_candidate_unmerged",
                      "early_term": rc["early_term"],
                      "late_term": rc["late_term"],
                      "similarity_evidence":
                          rc["similarity_evidence"]})
    for flip in result["caliber_sensitivity"].get("stage_flips", []):
        items.append({"kind": "caliber_sensitive_stage", **flip})
    for bw in result["alias_sensitivity"].get("both_ways", []):
        items.append({"kind": "alias_sensitivity", **bw})
    for inf in result["yearly_summary"].get("candidate_inflections", []):
        items.append({"kind": "unclaimed_inflection_candidate",
                      "year": inf["year"], "inflection_kind": inf["kind"],
                      "reasons": inf.get("candidate_reasons", [])})
    return items


def build_uncertainties(result, cfg):
    u = []
    c = result["corpus"]
    if c["records_rejected"]:
        u.append(f"{c['records_rejected']} input record(s) rejected "
                 f"(bad/missing year or malformed rows); trend claims "
                 f"use the dated subset only.")
    if result["mode"] == "descriptive_small_n":
        u.append("Small corpus: stages and bursts are descriptive "
                 "groupings with wide intervals, not statistical "
                 "findings; quantitative forecasts withheld.")
    cs = result["caliber_sensitivity"]
    if not cs.get("computable"):
        u.append("Date caliber (online vs issue vs preprint) could "
                 "not be sensitivity-tested from the materials; "
                 "year assignments may shift topics by ~1 year.")
    elif cs.get("stage_flips"):
        u.append(f"{len(cs['stage_flips'])} topic stage(s) flip under "
                 f"the +1-year issue-date proxy; those stagings are "
                 f"caliber-dependent.")
    for conc in result["concentration"]:
        if conc.get("hhi") is not None and conc["hhi"] >= 0.25:
            u.append(f"High {conc['field']} concentration (HHI "
                     f"{conc['hhi']}): apparent trends may reflect one "
                     f"venue/group's output rather than a field "
                     f"movement.")
    yrs = result["yearly"]
    if len(yrs) >= 3 and yrs[-1]["count"] < yrs[-2]["count"]:
        u.append("Final-year count dips: recent-edge indexing lag "
                 "systematically undercounts the last 1-2 years in "
                 "most sources; recent declines are provisional "
                 "unless lag is excluded.")
    u.append("Method limits: burst/stage thresholds are stated "
             "conventions; citation velocity only partly corrects "
             "age bias; alias merges require agent justification "
             "from the materials; gap candidates are not gap claims "
             "without exclusion evidence; database coverage, "
             "language limits, and survivorship (indexed venues "
             "only) bound every claim to the provided corpus.")
    return u


def compute(records_path, cfg, case, mining=None, overrides=None):
    records, problems, input_count = load_records(records_path)
    records, merges = dedupe(records)
    # keep a no-alias copy for sensitivity before mutating terms
    import copy
    records_noalias = copy.deepcopy(records)
    merge_log = apply_aliases(records, cfg.get("aliases", {}))

    small_n = len(records) < cfg.get("small_n_threshold", 30)
    mode = "descriptive_small_n" if small_n else "inferential"
    eff_cfg = dict(cfg)
    if small_n:
        eff_cfg.setdefault("min_recent_support", 1)

    yearly, ysummary = yearly_series(records)
    terms, insufficient, windows = term_stats(records, eff_cfg,
                                              small_n=small_n)
    velocity = citation_velocity(records, cfg)
    representatives, rep_missing = stage_representatives(records, terms,
                                                         cfg)
    result = {
        "mode": mode,
        "corpus": {"input_records": input_count,
                   "records_used": len(records),
                   "records_rejected": len(problems),
                   "duplicates_merged": len(merges),
                   "problems": problems, "merge_log": merges,
                   "span": ysummary.get("span", [None, None]),
                   "alias_merges": merge_log},
        "windows": windows,
        "yearly": yearly,
        "yearly_summary": ysummary,
        "terms": terms,
        "insufficient_data_terms": insufficient,
        "velocity_leaders": velocity[: cfg.get("top_n", 15)],
        "concentration": [concentration(records, "venue"),
                          concentration(records, "authors")],
        "representatives": representatives,
        "representative_coverage_gaps": rep_missing,
        "gap_candidates": gap_candidates(records, terms, cfg),
        "caliber_sensitivity": caliber_sensitivity(records, eff_cfg,
                                                   terms),
        "alias_sensitivity": alias_sensitivity(records_noalias, eff_cfg,
                                               cfg.get("aliases", {}),
                                               terms),
        "forecasts": forecasts(records, terms, yearly, cfg,
                               small_n=small_n),
        "config_used": eff_cfg,
        "effective_thresholds": {
            "min_term_support": 2 if small_n
            else cfg.get("min_term_support", 5),
            "min_recent_support": eff_cfg.get("min_recent_support", 3),
            "recent_years": cfg.get("recent_years", 3),
            "stage_criteria": "emerging: recent>=min_recent, burst>0, "
                              "ratio>=2 or no baseline, not "
                              "base-effect-suspect, and (recent>=5 or "
                              "burst CI excludes 0); growing: "
                              "burst>0.01; declining: burst<-0.01; "
                              "else mature/stable; "
                              "indeterminate_no_baseline when the "
                              "corpus has no baseline window at all "
                              "(direction not asserted without a "
                              "comparison window)",
            "signal_grades": "strong: burst CI excludes 0, recent>=5, "
                             ">=2 venues/authors; moderate: burst CI "
                             "excludes 0 or share-slope CI confirms the "
                             "burst direction; weak: otherwise (point "
                             "estimate only)",
        },
    }
    result["evidence_matrix"] = build_evidence_matrix(input_count,
                                                      records, merges,
                                                      problems)
    result["coverage"] = build_coverage(records, problems, insufficient,
                                        windows, cfg)
    # v3 evidence blocks
    result["term_year_matrix"] = term_year_matrix(records, terms)
    result["hotspot_migration"] = hotspot_migration(records, terms, cfg)
    result["cooling_signals"] = cooling_signals(
        terms, result["hotspot_migration"])
    result["method_evolution"] = method_evolution(
        records, terms, result["hotspot_migration"])
    result["stage_periods"] = stage_periods(records, ysummary, cfg)
    result["term_lifecycle"] = term_lifecycle(records, terms,
                                              insufficient)
    result["counter_records"] = counter_records(records, terms, windows)
    result["rename_candidates"] = rename_candidates(records, cfg)
    mining = mining or {}
    result["mining_report"] = mining.get("report") or {
        "records_mined": None,
        "note": "Records were supplied directly (no mining pass "
                "in this run); run init to mine the case materials."}
    result["protocol_scaffold"] = mining.get("protocol") or {
        "found": False, "fields": {},
        "note": "No protocol lines mined in this run."}
    result["open_questions"] = mining.get("open_questions") or \
        _mine_open_questions(records)
    result["protocol_adherence"] = build_protocol_adherence(
        case, result["protocol_scaffold"], result)
    # v4 quality blocks
    result["frontier_assessment"] = frontier_assessment(
        records, terms, cfg)
    result["evolution_chains"] = evolution_chains(
        records, terms, cfg, result["rename_candidates"],
        result["method_evolution"])
    result["driver_candidates"] = driver_candidates(records, terms, cfg)
    result["baseline_comparison"] = baseline_comparison(
        records, terms, cfg, result["frontier_assessment"])
    result["forecast_backtest"] = forecast_backtest(
        records, terms, yearly, cfg)
    result["source_composition"] = source_composition(records)
    result["counter_evidence"] = build_counter_evidence(result)
    result["claims"] = build_claims(result, records)
    result["change_records"] = apply_overrides(result, overrides or {})
    result["uncertainties"] = build_uncertainties(result, cfg)
    result["timeline"] = build_timeline(records)
    return result


def build_timeline(records):
    """Per-record timeline with role flags (earliest/latest carrier
    of a term, sole carrier) — the primary small-n evidence."""
    first_of, last_of, carriers = {}, {}, Counter()
    for r in records:
        for t in set(r["terms"]):
            carriers[t] += 1
            if t not in first_of or r["year"] < first_of[t][0]:
                first_of[t] = (r["year"], r["id"])
            if t not in last_of or r["year"] > last_of[t][0]:
                last_of[t] = (r["year"], r["id"])
    out = []
    for r in sorted(records, key=lambda x: (x["year"], x["id"])):
        roles = []
        for t in set(r["terms"]):
            if first_of[t][1] == r["id"]:
                roles.append(f"earliest_carrier:{t}")
            if last_of[t][1] == r["id"] and carriers[t] > 1:
                roles.append(f"latest_carrier:{t}")
            if carriers[t] == 1:
                roles.append(f"sole_carrier:{t}")
        out.append({"id": r["id"], "year": r["year"],
                    "terms": r["terms"], "citations": r["citations"],
                    "venue": r["venue"], "title": r["title"],
                    "anchor": r.get("anchor", ""),
                    "quote": r.get("quote", "")[:240],
                    "roles": sorted(roles)})
    return out


def build_protocol_adherence(case, scaffold, result):
    """Criterion-by-criterion protocol adherence: what the case
    protocol demands vs what the mined materials evidence. Honest
    'not verifiable' where the materials do not speak."""
    criteria = []
    fields = scaffold.get("fields", {}) if scaffold.get("found") else {}
    checks = [
        ("search_sources_documented", "databases",
         "search sources named in the materials"),
        ("query_documented", "query",
         "search query/string recorded"),
        ("search_date_documented", "search_date",
         "search date recorded"),
        ("inclusion_criteria_documented", "inclusion",
         "inclusion criteria stated"),
        ("exclusion_criteria_documented", "exclusion",
         "exclusion criteria stated"),
    ]
    for name, key, desc in checks:
        ev = fields.get(key, [])
        criteria.append({
            "criterion": name, "description": desc,
            "status": "evidenced_in_materials" if ev
            else "not_verifiable_from_materials",
            "evidence": ev[:2]})
    criteria.append({
        "criterion": "corpus_accounting_complete",
        "description": "every input record accounted exactly once",
        "status": "evidenced_in_materials"
        if result["evidence_matrix"].get("conservation_ok")
        else "not_verifiable_from_materials",
        "evidence": [{"quote": f"input={result['corpus']['input_records']} "
                               f"used={result['corpus']['records_used']} "
                               f"merged={result['corpus']['duplicates_merged']} "
                               f"rejected={result['corpus']['records_rejected']}",
                      "anchor": "evidence_matrix.json"}]})
    return {"case_protocol_present": case.get("protocol") is not None,
            "criteria": criteria,
            "deviations": [],
            "note": "Deviations from the case protocol must be "
                    "logged by the agent in overrides.json "
                    "(protocol_deviations) with their effect on "
                    "conclusions; bounded-proposal constraints in "
                    "the case bound all recommendations."}


def apply_overrides(result, overrides):
    """Merge agent adjudications deterministically: gap exclusion
    evidence completions (upgrade candidate -> supported only when
    complete), evolution drivers, protocol deviations. Returns
    change records; never silently rewrites computed numbers."""
    changes = []
    gap_ev = overrides.get("gap_exclusion", {}) or {}
    drivers = overrides.get("drivers", {}) or {}
    required = ("search_sources", "query", "search_date",
                "near_misses", "claim_boundary")
    for c in result["claims"]:
        if c["type"] in ("gap", "open_question") and \
                c.get("gap_key") in gap_ev:
            supplied = gap_ev[c["gap_key"]] or {}
            ev = dict(c.get("exclusion_evidence") or {})
            pre = ev.get("scaffold_prefilled_from_materials", {})
            for k in required:
                if supplied.get(k):
                    ev[k] = supplied[k]
                elif pre.get(k):
                    ev[k] = pre[k]
            c["exclusion_evidence"] = ev
            if all(ev.get(k) for k in required):
                c["tier"] = "supported"
                c["type"] = "gap"
                changes.append({"claim_id": c["claim_id"],
                                "change": "gap_upgraded_to_supported",
                                "gap_key": c["gap_key"]})
            else:
                changes.append({"claim_id": c["claim_id"],
                                "change": "gap_exclusion_partial",
                                "gap_key": c["gap_key"],
                                "missing": [k for k in required
                                            if not ev.get(k)]})
        if c["type"] == "topic_stage":
            term = (c.get("data_anchor") or {}).get("term")
            if term in drivers:
                d = drivers[term] or {}
                c["evolution_driver"] = {
                    "driver": d.get("driver", ""),
                    "tier": d.get("tier", "hypothesized"),
                    "evidence_records": d.get("evidence_records", []),
                    "when": d.get("when", "")}
                changes.append({"claim_id": c["claim_id"],
                                "change": "evolution_driver_attached",
                                "term": term})
    devs = overrides.get("protocol_deviations") or []
    if devs:
        result["protocol_adherence"]["deviations"] = devs
        changes.append({"change": "protocol_deviations_logged",
                        "count": len(devs)})
    return changes


def make_facts(result, case, report_md):
    stages = {}
    for t in result["terms"]:
        stages.setdefault(t["stage"], []).append(
            {"term": t["term"], "burst": t["burst"],
             "rate_ratio": t["rate_ratio"],
             "signal_grade": t["signal_grade"]})
    conclusions = [c["statement"] for c in result["claims"]
                   if c["tier"] == "supported"]
    return {
        "case_id": case.get("case_id"),
        "research_question": case.get("research_question"),
        "corpus_summary": result["corpus"],
        "yearly_trend": {"yearly": result["yearly"],
                         "summary": result["yearly_summary"],
                         "windows": result["windows"]},
        "trend_tables": result,
        "trend_report_md": report_md,
        "topic_evolution": {"stages": stages,
                            "terms": result["terms"],
                            "alias_sensitivity":
                                result["alias_sensitivity"],
                            "caliber_sensitivity":
                                result["caliber_sensitivity"]},
        "stages": stages,
        "emerging_topics": stages.get("emerging", []),
        "declining_topics": stages.get("declining", []),
        "representative_works": result["representatives"],
        "gap_candidates": result["gap_candidates"],
        "research_gaps": {
            "candidates": result["gap_candidates"],
            "open_questions": result.get("open_questions", []),
            "claims": [c for c in result["claims"]
                       if c["type"] == "gap" and c["tier"] == "supported"],
            "note": "No gap is claimed without exclusion evidence; "
                    "candidates require the documented-search "
                    "procedure (SKILL.md Step 2) before upgrading. "
                    "Protocol lines mined from the materials "
                    "prefill part of the evidence scaffold."},
        "frontier_assessment": result.get("frontier_assessment"),
        "evolution_chains": result.get("evolution_chains"),
        "driver_candidates": result.get("driver_candidates"),
        "baseline_comparison": result.get("baseline_comparison"),
        "forecast_backtest": result.get("forecast_backtest"),
        "source_composition": result.get("source_composition"),
        "hotspot_migration": result.get("hotspot_migration"),
        "cooling_signals": result.get("cooling_signals"),
        "method_evolution": result.get("method_evolution"),
        "stage_periods": result.get("stage_periods"),
        "term_year_matrix": result.get("term_year_matrix"),
        "term_lifecycle": result.get("term_lifecycle"),
        "timeline": result.get("timeline"),
        "open_questions": result.get("open_questions"),
        "mining_report": result.get("mining_report"),
        "protocol_adherence": result.get("protocol_adherence"),
        "rename_candidates": result.get("rename_candidates"),
        "change_records": result.get("change_records"),
        "evidence_matrix": result["evidence_matrix"],
        "claims": result["claims"],
        "counter_evidence": result["counter_evidence"],
        "forecasts": result["forecasts"],
        "coverage": result["coverage"],
        "uncertainties": result["uncertainties"],
        "limitations": result["uncertainties"],
        "methods": {"config_used": result["config_used"],
                    "effective_thresholds":
                        result["effective_thresholds"],
                    "mode": result["mode"],
                    "metric_definitions": "rate = records with term / "
                    "records in window; burst = recent rate - "
                    "baseline rate (Newcombe 95% CI); slope = OLS on "
                    "yearly share with t-based 95% CI; inflection "
                    "claimed only with magnitude gate + >=2-point "
                    "persistence; velocity = citations / age years; "
                    "HHI = sum of squared category shares; gap "
                    "surprise = expected co-occurrence under "
                    "independence"},
        "conclusions": conclusions,
        "summary": conclusions[:8],
        "alias_table": {"aliases": result["config_used"].get("aliases", {}),
                        "merge_log": result["corpus"]["alias_merges"],
                        "both_ways": result["alias_sensitivity"]},
        "screening_protocol": case.get("protocol"),
        "sources": [{"id": r["id"], "anchor": r["anchor"],
                     "year": r["year"]}
                    for r in result["evidence_matrix"]["records"]
                    if r["disposition"] == "used"],
    }


# ---------------------------------------------------------------- report

def render_md(result):
    L = []
    L.append("# Trend analysis — computed tables")
    L.append("")
    c = result["corpus"]
    L.append(f"Mode: {result['mode']}. Corpus accounting: "
             f"{c['input_records']} input records = {c['records_used']} "
             f"used + {c['duplicates_merged']} duplicates merged + "
             f"{c['records_rejected']} rejected (see problems). "
             f"Span {c['span'][0]}-{c['span'][1]}. "
             f"Recent window {result['windows']['recent_window']}, "
             f"baseline {result['windows']['baseline_window']}.")
    if result["mode"] == "descriptive_small_n":
        L.append("")
        L.append("**Small-n descriptive mode**: stages and bursts are "
                 "descriptive groupings with wide intervals, not "
                 "statistical findings; quantitative forecasts are "
                 "withheld. The per-record timeline and evidence "
                 "matrix are the primary evidence.")
    L.append("")
    L.append("## Yearly volume")
    L.append("")
    L.append("| year | count | share | YoY | 3y MA |")
    L.append("|---|---|---|---|---|")
    for r in result["yearly"]:
        yoy = "—" if r["yoy"] is None else f"{r['yoy']:+.1%}"
        L.append(f"| {r['year']} | {r['count']} | {r['share']:.1%} | "
                 f"{yoy} | {r['ma3']} |")
    s = result["yearly_summary"]
    ss = s.get("share_slope") or {}
    L.append("")
    L.append(f"CAGR (first->last nonzero year): {s['cagr']}. "
             f"Share slope/year: {ss.get('slope')} "
             f"(95% CI {ss.get('ci95')}).")
    L.append(f"Claimed inflections (magnitude gate + persistence): "
             f"{s.get('claimed_inflections') or 'none'}.")
    L.append(f"Candidate inflections (not claimed): "
             f"{s.get('candidate_inflections') or 'none'}.")
    L.append("")
    L.append("## Terms by burst (recent rate - baseline rate)")
    L.append("")
    L.append("| term | total | recent | baseline | burst [95% CI] | "
             "ratio | slope/yr | grade | stage |")
    L.append("|---|---|---|---|---|---|---|---|---|")
    for t in result["terms"]:
        ratio = "—" if t["rate_ratio"] is None else f"{t['rate_ratio']}x"
        slope = (t["share_slope"] or {}).get("slope")
        extra = ""
        if t["saturation_plateau"]:
            extra += " [plateau]"
        if t["flags"]:
            extra += " [" + ",".join(t["flags"]) + "]"
        L.append(f"| {t['term']} | {t['total']} | {t['recent_count']} | "
                 f"{t['baseline_count']} | {t['burst']:+.4f} "
                 f"[{t['burst_ci95'][0]:+.4f}, {t['burst_ci95'][1]:+.4f}] "
                 f"| {ratio} | {slope} | {t['signal_grade']} | "
                 f"{t['stage']}{extra} |")
    L.append("")
    L.append("Stage criteria: emerging = recent support >= min_recent "
             "and rate ratio >= 2 (or no baseline presence) with "
             "positive burst, no base-effect flag, and (recent >= 5 "
             "or burst CI excludes 0); growing = burst > 0.01; "
             "declining = burst < -0.01; otherwise mature/stable; "
             "indeterminate_no_baseline when the corpus has no "
             "baseline window at all (no direction asserted without "
             "a comparison window). "
             "Rates are per-record shares within each "
             "window, so corpus growth alone cannot create a burst. "
             "Signal grades combine burst-CI exclusion of 0, recent "
             "support, and source diversity. Share-based stages are "
             "always paired with absolute counts above.")
    if result["insufficient_data_terms"]:
        L.append("")
        L.append("Insufficient-data terms (below support threshold; "
                 "listed, not silently dropped): " +
                 ", ".join(f"{t['term']} (n={t['total']})"
                           for t in result["insufficient_data_terms"]))
    L.append("")
    L.append("## Citation-velocity leaders (citations / age in years)")
    L.append("")
    L.append("| id | year | citations | velocity |")
    L.append("|---|---|---|---|")
    for r in result["velocity_leaders"][:10]:
        L.append(f"| {r['id']} | {r['year']} | {r['citations']} | "
                 f"{r['velocity']} |")
    L.append("")
    L.append("Velocity corrects the raw-citation age bias only partly; "
             "very recent papers have unstable velocities. Never rank "
             "representativeness by citations alone.")
    L.append("")
    for conc in result["concentration"]:
        L.append(f"## Concentration — {conc['field']} (HHI {conc['hhi']})")
        L.append("")
        for t in conc["top"]:
            L.append(f"- {t['name']}: {t['count']} ({t['share']:.1%})")
        L.append("")
    L.append("## Stage representatives")
    L.append("")
    for stage, info in result["representatives"].items():
        L.append(f"### {stage} (pool {info['pool_size']} papers; "
                 f"terms: {', '.join(info['terms'])})")
        for p in info["representatives"]:
            L.append(f"- {p['id']} ({p['year']}, {p['citations']} cit, "
                     f"velocity {p['velocity']}) — {p['rationale']}")
        L.append("")
    if result["representative_coverage_gaps"]:
        L.append("Stages without representatives: " +
                 ", ".join(result["representative_coverage_gaps"]))
        L.append("")
    mig = result.get("hotspot_migration") or {}
    if mig.get("rows"):
        L.append("## Hotspot migration (early / mid / recent rates)")
        L.append("")
        L.append(f"Windows: {mig.get('windows')} "
                 f"(totals {mig.get('window_totals')}). Rates are "
                 f"per-record shares; direction uses recent-early "
                 f"and recent-mid deltas.")
        L.append("")
        L.append("| term | early | mid | recent | Δ recent-early "
                 "[CI] | Δ recent-mid | direction |")
        L.append("|---|---|---|---|---|---|---|")
        for r in mig["rows"][:20]:
            ci = r["delta_recent_early_ci95"]
            ci_s = (f"[{ci[0]:+.4f}, {ci[1]:+.4f}]"
                    if ci[0] is not None else "—")
            dm = "—" if r["delta_recent_mid"] is None else \
                f"{r['delta_recent_mid']:+.4f}"
            L.append(f"| {r['term']} | {r['rates']['early']} | "
                     f"{r['rates']['mid']} | {r['rates']['recent']} | "
                     f"{r['delta_recent_early']:+.4f} {ci_s} | {dm} | "
                     f"{r['direction']} |")
        L.append("")
    if result.get("cooling_signals"):
        L.append("## Cooling signals (counter-trend watch)")
        L.append("")
        for cs in result["cooling_signals"]:
            L.append(f"- {cs['term']} ({cs['stage']}): "
                     + "; ".join(cs["signals"]))
        L.append("")
    sp = result.get("stage_periods") or {}
    if sp.get("periods"):
        L.append(f"## Stage periods (basis: {sp.get('basis')})")
        L.append("")
        for per in sp["periods"]:
            L.append(f"### Period {per['period']} "
                     f"({per['years'][0]}-{per['years'][1]}, "
                     f"{per['n_records']} records)")
            L.append("Top terms: " + ", ".join(
                f"{t['term']} ({t['count']}, {t['share']:.0%})"
                for t in per["top_terms"]))
            for p in per["representatives"]:
                L.append(f"- {p['id']} ({p['year']}, "
                         f"{p['citations']} cit, velocity "
                         f"{p['velocity']}) — {p['rationale']}")
            L.append("")
    me = result.get("method_evolution") or {}
    if me.get("method_terms"):
        L.append("## Method evolution")
        L.append("")
        for m in me["method_terms"]:
            L.append(f"- {m['term']}: first {m['first_year']}, "
                     f"last {m['last_year']}, n={m['total']}, "
                     f"{m['stage']}, direction {m['direction']}")
        for sc in me.get("successor_candidates", []):
            L.append(f"- Successor candidate: {sc['fading']} -> "
                     f"{sc['rising']} (shared co-terms: "
                     f"{', '.join(sc['shared_co_terms'])})")
        L.append("")
    if result["mode"] == "descriptive_small_n":
        lc = result.get("term_lifecycle") or {}
        if lc.get("terms"):
            L.append("## Term lifecycle (descriptive, small-n)")
            L.append("")
            for t in lc["terms"]:
                L.append(f"- {t['term']}: {t['first_year']}-"
                         f"{t['last_year']}, n={t['n_records']}, "
                         f"{t['lifecycle_position']} "
                         f"[{', '.join(t['record_sequence'])}]")
            L.append("")
        L.append("## Record timeline (primary small-n evidence)")
        L.append("")
        for r in result.get("timeline", []):
            L.append(f"- {r['id']} ({r['year']}) "
                     f"[{', '.join(r['terms'])}] "
                     f"{'; '.join(r['roles'])} — {r['quote'][:120]}")
        L.append("")
    if result.get("open_questions"):
        L.append("## Open-question candidates (raised in materials)")
        L.append("")
        for oq in result["open_questions"]:
            q = oq["quotes"][0]["quote"] if oq["quotes"] else ""
            L.append(f"- Raised by {oq['n_records']} record(s) "
                     f"{oq['raised_by_records']}: \"{q[:180]}\"")
        L.append("")
        L.append("Candidates only: check whether later records "
                 "answer them; a gap claim still needs exclusion "
                 "evidence.")
        L.append("")
    if result.get("rename_candidates"):
        L.append("## Rename candidates (unmerged; confirm first)")
        L.append("")
        for rc in result["rename_candidates"]:
            L.append(f"- '{rc['early_term']}' {rc['early_span']} -> "
                     f"'{rc['late_term']}' {rc['late_span']}: "
                     + "; ".join(rc["similarity_evidence"]))
        L.append("")
    mr = result.get("mining_report") or {}
    if mr.get("files"):
        L.append("## Material mining")
        L.append("")
        L.append(f"Mined {mr.get('records_mined')} records from "
                 f"{len(mr['files'])} files. Field coverage: "
                 f"{mr.get('field_coverage')}.")
        for f in mr["files"]:
            if not f.get("records_found"):
                L.append(f"- No records from `{f['file']}`: "
                         f"{f.get('repair_action', '')}")
        L.append("")
    pa = result.get("protocol_adherence") or {}
    if pa.get("criteria"):
        L.append("## Protocol adherence")
        L.append("")
        for crit in pa["criteria"]:
            L.append(f"- {crit['criterion']}: {crit['status']}")
        for d in pa.get("deviations", []):
            L.append(f"- Deviation: {json.dumps(d, ensure_ascii=False)}")
        L.append("")
    fa = result.get("frontier_assessment", {})
    if fa.get("rows"):
        L.append("## Frontier assessment (explicit three-signal rule)")
        L.append("")
        L.append(f"Rule: {fa.get('rule')}.")
        L.append("")
        L.append("| term | verdict | growth (burst CI) | novelty "
                 "(first year, new-combo share) | citation "
                 "(velocity ratio) |")
        L.append("|---|---|---|---|---|")
        for r in fa["rows"]:
            ge, ne, ce = (r["growth_evidence"], r["novelty_evidence"],
                          r["citation_evidence"])
            L.append(f"| {r['term']} | {r['verdict']} | "
                     f"{'yes' if r['growth_signal'] else 'no'} "
                     f"({ge['burst']:+.4f}, {ge['burst_ci95']}) | "
                     f"{'yes' if r['novelty_signal'] else 'no'} "
                     f"({ne['first_year']}, "
                     f"{ne['new_combination_share']}) | "
                     f"{'yes' if r['citation_signal'] else 'no'} "
                     f"({ce['velocity_ratio']}) |")
        L.append("")
    ec = result.get("evolution_chains", {})
    if ec.get("chains") or ec.get("merge_candidates") \
            or ec.get("split_candidates"):
        L.append("## Evolution chains (merge / split / succession)")
        L.append("")
        for ch in ec.get("chains", []):
            L.append(f"- {ch['kind']}: '{ch['from_term']}' -> "
                     f"'{ch['to_term']}' around {ch['change_year']} "
                     f"({'; '.join(ch['evidence'])})")
        for mc in ec.get("merge_candidates", []):
            L.append(f"- merge candidate {mc['terms']}: co-term "
                     f"Jaccard {mc['co_term_jaccard_early']} -> "
                     f"{mc['co_term_jaccard_late']}; shared late "
                     f"co-terms {mc['shared_late_co_terms']}")
        for sc_ in ec.get("split_candidates", []):
            L.append(f"- split candidate '{sc_['term']}': co-term "
                     f"Jaccard early-vs-late "
                     f"{sc_['co_term_jaccard_early_late']}; late "
                     f"clusters {sc_['late_clusters']}")
        L.append("")
        L.append("All chains are mechanical candidates; confirm by "
                 "reading before narrating as fact.")
        L.append("")
    if result.get("driver_candidates"):
        L.append("## Evolution driver hypotheses (when + alongside "
                 "what)")
        L.append("")
        for dc in result["driver_candidates"]:
            L.append(f"- '{dc['term']}' changed at "
                     f"{dc['change_year']} (rate "
                     f"{dc['rate_before']} -> {dc['rate_after']}): "
                     + ("; ".join(dc["observable_correlates"])
                        or "no mechanical correlate observed")
                     + " [hypothesized — upgrade only with material "
                       "evidence]")
        L.append("")
    bc = result.get("baseline_comparison", {})
    if bc.get("disagreements") is not None:
        L.append("## Baseline comparison (verifiable gain)")
        L.append("")
        L.append(f"Naive frontier by raw count: "
                 f"{bc.get('naive_frontier_by_count')}. Skill "
                 f"frontiers (three-signal rule): "
                 f"{bc.get('skill_frontiers')}. Naive "
                 f"representatives by total citations: "
                 f"{bc.get('naive_representatives_by_citations')}.")
        L.append("")
        if bc["disagreements"]:
            for d in bc["disagreements"]:
                L.append(f"- '{d['term']}' ({d['kind']}): baseline "
                         f"{d['baseline_verdict']} vs skill "
                         f"{d['skill_verdict']} — "
                         + "; ".join(d["reasons"]))
        else:
            L.append("- No disagreements: naive baselines and the "
                     "computed judgments agree on this corpus "
                     "(reported honestly, not manufactured).")
        L.append("")
    scp = result.get("source_composition", {})
    if scp.get("periods"):
        L.append("## Source composition by period (coverage breaks)")
        L.append("")
        for p in scp["periods"]:
            L.append(f"- {p['period']} {p['years']}: {p['records']} "
                     f"records; sources {p['sources']}; top venues "
                     f"{p['top_venues']}")
        for b in scp.get("coverage_break_candidates", []):
            L.append(f"- coverage-break candidate: source "
                     f"'{b['source']}' first appears in "
                     f"{b['first_period']} ({b['records']} records) "
                     f"— {b['reading']}")
        L.append("")
    L.append("## Forecasts (extrapolations, not findings)")
    L.append("")
    fc = result["forecasts"]
    corp = fc.get("corpus") or {}
    if corp.get("predictions"):
        L.append(f"Corpus ({corp.get('model')}, fitted "
                 f"{corp.get('fitted_window')}):")
        for p in corp["predictions"]:
            L.append(f"- {p['year']}: {p['point']} "
                     f"(95% PI {p['pi95']})")
    else:
        L.append(f"Corpus forecast withheld: "
                 f"{corp.get('reason', 'insufficient data')}.")
    for tf in fc.get("terms", []):
        if tf.get("predictions"):
            pts = "; ".join(f"{p['year']}: {p['point']} "
                            f"[{p['pi95'][0]}, {p['pi95'][1]}]"
                            for p in tf["predictions"])
            L.append(f"- {tf['term']} share "
                     f"[{tf.get('grade', 'extrapolation')}]: {pts}")
        elif tf.get("forecast_status") == "qualitative_scenario":
            L.append(f"- {tf['term']} [qualitative_scenario]: "
                     f"{tf.get('scenario', '')}")
        else:
            L.append(f"- {tf['term']} [indeterminable]: "
                     f"{tf.get('reason', 'insufficient data')}")
    L.append("")
    L.append("Forecast grades: data_supported_extrapolation = "
             "interval forecast with slope CI excluding 0; "
             "qualitative_scenario = bounded direction statement "
             "without invented magnitudes; indeterminable = no "
             "defensible direction at current support. Forecasts "
             "assume unchanged corpus coverage, inclusion rules, "
             "and term definitions; intervals do not cover regime "
             "change.")
    if corp.get("invalidation_conditions"):
        L.append("Corpus forecast invalidation conditions: "
                 + "; ".join(corp["invalidation_conditions"]) + ".")
    fb = result.get("forecast_backtest", {})
    if fb.get("computable"):
        L.append(f"Forecast backtest (fit {fb['fit_window']}, "
                 f"holdout {fb['holdout_years']}): 95% PI coverage "
                 f"{fb['pi_coverage']} over "
                 f"{fb['predictions_scored']} predictions. "
                 f"{fb['reading']}.")
        for r in fb.get("corpus", []):
            L.append(f"- backtest corpus {r['year']}: predicted "
                     f"{r['predicted']} PI {r['pi95']}, actual "
                     f"{r['actual']} "
                     f"({'inside' if r['within_pi'] else 'OUTSIDE'} "
                     f"PI, abs error {r['abs_error']})")
    else:
        L.append(f"Forecast backtest not computable: "
                 f"{fb.get('reason', 'insufficient yearly points')}.")
    L.append("")
    L.append("## Counter-evidence")
    L.append("")
    if result["counter_evidence"]:
        for item in result["counter_evidence"]:
            L.append(f"- {item['kind']}: {json.dumps(item, ensure_ascii=False)}")
    else:
        L.append("- None detected by the mechanical pass (declining "
                 "topics, divergences, caliber/alias flips, unclaimed "
                 "inflections). Absence here is a computation result, "
                 "not proof that no counter-evidence exists in the "
                 "materials.")
    L.append("")
    L.append("## Gap candidates (not gap claims)")
    L.append("")
    g = result["gap_candidates"]
    for nitem in g["unexplored_intersections"]:
        L.append(f"- Unexplored intersection candidate: "
                 f"{nitem['pair'][0]} x {nitem['pair'][1]} "
                 f"(0 co-occurrences, expected "
                 f"{nitem['expected_under_independence']} under "
                 f"independence)")
    for a in g["abandoned_topics"]:
        L.append(f"- Abandoned-topic candidate: {a['term']} "
                 f"(last seen {a['last_year']}, {a['total']} papers)")
    L.append(f"- Pairs absent with low independence expectation "
             f"(expected absence, not candidates): "
             f"{g['expected_absent_pairs_excluded']}")
    L.append("")
    L.append(g["note"])
    L.append("")
    L.append("## Coverage and uncertainty")
    L.append("")
    cov = result["coverage"]
    L.append(f"Time span {cov['time_span']}; zero-record years in "
             f"span: {cov['zero_record_years_in_span'] or 'none'}; "
             f"records rejected for bad year: "
             f"{cov['records_rejected_bad_year']}.")
    L.append(cov["uncovered_areas_note"])
    for u in result["uncertainties"]:
        L.append(f"- {u}")
    L.append("")
    L.append("## Claims register")
    L.append("")
    L.append("Every quantitative statement above is registered in "
             "claims.json with numbers, window, record anchors, "
             "method, and tier (supported / candidate / "
             "extrapolation). Gap entries remain candidates until "
             "exclusion evidence is filled in.")
    return "\n".join(L) + "\n"


# ---------------------------------------------------------------- commands

def _write_json(path, obj):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2, sort_keys=True)


def _write_text(path, text):
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


def _result_skeleton(case, status, unfilled, uncertainties, change_log,
                     filled=None):
    result = {"case_id": case.get("case_id"), "status": status}
    if filled:
        result.update(filled)
    for field in case.get("contract_fields", []):
        if field not in result:
            result[field] = None
    result["unfilled_contract_fields"] = unfilled
    result["uncertainties"] = uncertainties
    result["sources"] = []
    result["change_log"] = change_log
    return result


def _write_outputs(out_dir, case, result, change_log):
    os.makedirs(out_dir, exist_ok=True)
    report_md = render_md(result)
    facts = make_facts(result, case, report_md)
    filled, unfilled = fill_contract(case["contract_fields"], facts)
    status = "completed"
    status_reasons = []
    if unfilled:
        status = "partial"
        status_reasons.append(f"unfilled contract fields: {unfilled}")
    if result["corpus"]["records_used"] == 0:
        status = "partial"
        status_reasons.append("empty usable corpus")
    change_log = change_log + [{
        "step": "build",
        "detail": f"records_used={result['corpus']['records_used']} "
                  f"terms={len(result['terms'])} "
                  f"claims={len(result['claims'])} status={status}"}]
    out = _result_skeleton(case, status, unfilled,
                           result["uncertainties"] + status_reasons,
                           change_log, filled=filled)
    out["sources"] = facts["sources"]
    if "status" in case["contract_fields"]:
        out["status"] = status
    _write_json(os.path.join(out_dir, "result.json"), out)
    _write_json(os.path.join(out_dir, "trend_tables.json"), result)
    _write_text(os.path.join(out_dir, "trend_report.md"), report_md)
    _write_json(os.path.join(out_dir, "evidence_matrix.json"),
                result["evidence_matrix"])
    _write_json(os.path.join(out_dir, "claims.json"), result["claims"])
    return status, unfilled


def _review_checklist(case, result, mining_report):
    L = ["# Review checklist — agent adjudication items",
         "",
         "The init pass mined the materials and computed the full "
         "provisional artifact set. Work this list, then re-run "
         "build (with --overrides if you completed gap evidence "
         "or drivers). Items are ordered by scoring impact.", ""]
    mr = mining_report or {}
    L.append(f"## Corpus (mined {mr.get('records_mined')} records)")
    for fr in mr.get("files", []):
        if fr.get("records_found", 0) == 0 \
                and not fr.get("not_a_record_source"):
            L.append(f"- MISSING: file `{fr['file']}` yielded no "
                     f"records. Repair: {fr.get('repair_action', '')}")
    probs = result["corpus"].get("problems", [])
    for p in probs[:10]:
        L.append(f"- MISSING: record {p.get('id')} rejected "
                 f"({p.get('problem')}: {p.get('value')}). Fix its "
                 f"year in records.json if the materials state one.")
    tm = (mr.get("term_mining") or {})
    if tm.get("records_term_mined"):
        L.append(f"- Verify mined terms on "
                 f"{tm['records_term_mined']} record(s) "
                 f"(term_source=mined_title_text in records.json) "
                 f"against their quotes; correct wrong terms.")
    nodt = sum(1 for r in result["timeline"] if not r.get("date_type"))
    L.append(f"- Date caliber: {nodt} record(s) carry no date_type; "
             f"set online/issue/preprint in records.json where the "
             f"materials state it, else caliber sensitivity stays "
             f"not-computable and recent-edge timing is provisional.")
    L.append("")
    L.append("## Rename candidates (confirm before merging)")
    if result.get("rename_candidates"):
        for rc in result["rename_candidates"]:
            L.append(f"- '{rc['early_term']}' {rc['early_span']} -> "
                     f"'{rc['late_term']}' {rc['late_span']}: "
                     + "; ".join(rc["similarity_evidence"])
                     + ". If the materials evidence the rename, add "
                       "it to config.json aliases and re-run build.")
    else:
        L.append("- None detected mechanically. Still check "
                 "same-name-different-meaning splits by reading.")
    L.append("")
    L.append("## Gap candidates (exclusion evidence required)")
    for c in result["claims"]:
        if c["type"] in ("gap", "open_question") and \
                c["tier"] == "candidate":
            L.append(f"- {c['claim_id']} [{c.get('gap_key', '')}] "
                     f"{c['statement'][:140]}")
            L.append("  Complete via overrides.json gap_exclusion "
                     "with this gap_key: search_sources, query, "
                     "search_date, near_misses (each with why it "
                     "does not fill the gap), claim_boundary. "
                     "Protocol lines mined from the materials may "
                     "already prefill sources/query/date — verify "
                     "them, do not just accept.")
    L.append("")
    L.append("## Evolution drivers (when + because of what)")
    dc_by_term = {d["term"]: d
                  for d in result.get("driver_candidates", [])}
    for t in result["terms"]:
        if t["stage"] in ("emerging", "declining") or \
                t.get("saturation_plateau"):
            dc = dc_by_term.get(t["term"])
            mech = (f" Mechanical hypothesis at "
                    f"{dc['change_year']}: "
                    + ("; ".join(dc["observable_correlates"])
                       or "no correlate observed")
                    + " — confirm or refute it from the materials."
                    if dc else "")
            L.append(f"- '{t['term']}' ({t['stage']}): name the "
                     f"driver visible in the materials (method "
                     f"paper, dataset, rename, venue shift) via "
                     f"overrides.json drivers; label evidenced "
                     f"(record ids) or hypothesized.{mech}")
    L.append("")
    L.append("## Protocol adherence")
    for crit in result.get("protocol_adherence", {}).get("criteria", []):
        if crit["status"] != "evidenced_in_materials":
            L.append(f"- {crit['criterion']}: not verifiable from "
                     f"the materials. State this limit; log any "
                     f"deviation in overrides.json "
                     f"protocol_deviations with its effect.")
    L.append("")
    L.append("## Final gate")
    L.append("- Re-run build, then verify. Every number in your "
             "prose must recompute from trend_tables.json; every "
             "trend/gap statement must trace to claims.json.")
    return "\n".join(L) + "\n"


def cmd_init(args):
    out_dir = args.out_dir
    os.makedirs(out_dir, exist_ok=True)
    case = load_case(args.case) if args.case else load_case(None)
    input_dir = args.input_dir
    if not input_dir:
        input_dir = os.path.dirname(os.path.abspath(args.case)) \
            if args.case else "/input"
    work_dir = args.work_dir or "/app/work"
    os.makedirs(work_dir, exist_ok=True)
    change_log = [{"step": "init",
                   "detail": f"mining inputs under {input_dir}"}]
    try:
        records, mining_report, protocol, open_questions = \
            mine_inputs(input_dir, case_path=args.case)
    except Exception as e:
        traceback.print_exc(file=sys.stderr)
        _partial_fallback(out_dir, case,
                          f"mining failed: {type(e).__name__}: {e}",
                          change_log)
        print(f"init: partial fallback written ({e})")
        return 0
    mining = {"report": mining_report, "protocol": protocol,
              "open_questions": open_questions}
    records_path = os.path.join(work_dir, "records.json")
    _write_json(records_path, {"records": records})
    _write_json(os.path.join(work_dir, "mining.json"), mining)
    config_path = os.path.join(work_dir, "config.json")
    if not os.path.exists(config_path):
        _write_json(config_path, {"aliases": {}})
    if not records:
        result = _result_skeleton(
            case, "partial", list(case["contract_fields"]),
            ["Mining found no analyzable records in the materials; "
             "see mining report in the work directory and repair "
             "per-file actions, then re-run build with a "
             "hand-built records.json.",
             f"Files scanned: {len(mining_report['files'])}; "
             + "; ".join(f"{f['file']}: {'; '.join(f['notes'])}"
                         for f in mining_report["files"][:6])],
            change_log + [{"step": "init_no_records",
                           "detail": "0 records mined"}])
        _write_json(os.path.join(out_dir, "result.json"), result)
        _write_text(os.path.join(out_dir, "trend_report.md"),
                    "# Trend analysis — partial\n\nNo analyzable "
                    "records could be mined from the materials. "
                    "See mining.json in the work directory for "
                    "per-file repair actions.\n")
        _write_json(os.path.join(out_dir, "evidence_matrix.json"),
                    {"input_records": 0, "accounted": 0,
                     "conservation_ok": False, "counts": {},
                     "records": []})
        _write_json(os.path.join(out_dir, "claims.json"), [])
        print("init: 0 records mined; honest partial written; "
              f"see {work_dir}/mining.json")
        return 0
    cfg = {}
    try:
        with open(config_path, encoding="utf-8") as f:
            cfg = json.load(f)
    except Exception:
        cfg = {}
    try:
        result = compute(records_path, cfg, case, mining=mining)
    except Exception as e:
        traceback.print_exc(file=sys.stderr)
        _partial_fallback(out_dir, case,
                          f"{type(e).__name__}: {e}", change_log)
        print(f"init: partial fallback written ({e})")
        return 0
    status, unfilled = _write_outputs(out_dir, case, result,
                                      change_log)
    checklist = _review_checklist(case, result, mining_report)
    _write_text(os.path.join(work_dir, "review_checklist.md"), checklist)
    n_missing = checklist.count("MISSING:")
    print(f"init: mined {len(records)} records from "
          f"{len(mining_report['files'])} files; "
          f"records_used={result['corpus']['records_used']} "
          f"terms={len(result['terms'])} claims={len(result['claims'])} "
          f"status={status} unfilled={unfilled}; "
          f"review items in {work_dir}/review_checklist.md "
          f"(MISSING x{n_missing})")
    return 0


def _partial_fallback(out_dir, case, reason, change_log):
    os.makedirs(out_dir, exist_ok=True)
    unfilled = list(case.get("contract_fields", []))
    result = _result_skeleton(
        case, "partial", unfilled,
        [f"Computation failed or incomplete: {reason}",
         "No trend judgment is supported by this partial result."],
        change_log + [{"step": "fallback", "detail": reason}])
    _write_json(os.path.join(out_dir, "result.json"), result)
    _write_text(os.path.join(out_dir, "trend_report.md"),
                "# Trend analysis — partial\n\nComputation did not "
                f"complete: {reason}\n\nNo trend, evolution, "
                "representative, or gap judgment is supported. "
                "Fix the input problem and re-run build.\n")
    if not os.path.exists(os.path.join(out_dir, "evidence_matrix.json")):
        _write_json(os.path.join(out_dir, "evidence_matrix.json"),
                    {"input_records": 0, "accounted": 0,
                     "conservation_ok": False, "counts": {},
                     "records": []})
    if not os.path.exists(os.path.join(out_dir, "claims.json")):
        _write_json(os.path.join(out_dir, "claims.json"), [])


def cmd_build(args):
    out_dir = args.out_dir
    case = load_case(args.case) if args.case else load_case(None)
    change_log = [{"step": "build_start",
                   "detail": f"records={args.records}"}]
    cfg = {}
    if args.config:
        try:
            with open(args.config, encoding="utf-8") as f:
                cfg = json.load(f)
        except Exception as e:  # config unreadable -> partial, not crash
            _partial_fallback(out_dir, case,
                              f"config unreadable: {e}", change_log)
            print(f"build: partial (config unreadable: {e})")
            return 0
    try:
        mining = None
        mining_path = args.mining
        if not mining_path and args.records:
            cand = os.path.join(os.path.dirname(
                os.path.abspath(args.records)), "mining.json")
            if os.path.exists(cand):
                mining_path = cand
        if mining_path:
            with open(mining_path, encoding="utf-8") as f:
                mining = json.load(f)
        overrides = None
        if args.overrides:
            with open(args.overrides, encoding="utf-8") as f:
                overrides = json.load(f)
        result = compute(args.records, cfg, case, mining=mining,
                         overrides=overrides)
    except Exception as e:
        traceback.print_exc(file=sys.stderr)
        _partial_fallback(out_dir, case,
                          f"{type(e).__name__}: {e}", change_log)
        print(f"build: partial fallback written ({e})")
        return 0
    status, unfilled = _write_outputs(out_dir, case, result,
                                      change_log)
    if args.out_json:
        _write_json(args.out_json, result)
    if args.out_md:
        _write_text(args.out_md,
                    render_md(result))
    stages = Counter(t["stage"] for t in result["terms"])
    print(f"build: status={status} records="
          f"{result['corpus']['records_used']} rejected="
          f"{result['corpus']['records_rejected']} terms="
          f"{len(result['terms'])} stages={dict(stages)} "
          f"claims={len(result['claims'])} unfilled={unfilled}")
    return 0


def cmd_verify(args):
    checks = []

    def check(name, ok, detail=""):
        checks.append((name, bool(ok), detail))

    case = load_case(args.case) if args.case else load_case(None)
    out_dir = args.out_dir

    def load_json(name):
        path = os.path.join(out_dir, name)
        if not os.path.exists(path):
            return None, f"{name} missing"
        try:
            with open(path, encoding="utf-8") as f:
                return json.load(f), ""
        except Exception as e:
            return None, f"{name} unreadable: {e}"

    result, err = load_json("result.json")
    check("result_json_present", result is not None, err)
    tables, err_t = load_json("trend_tables.json")
    check("trend_tables_present", tables is not None, err_t)
    matrix, err_m = load_json("evidence_matrix.json")
    check("evidence_matrix_present", matrix is not None, err_m)
    claims, err_c = load_json("claims.json")
    check("claims_present", claims is not None, err_c)
    report_path = os.path.join(out_dir, "trend_report.md")
    check("trend_report_present", os.path.exists(report_path))

    if result is not None:
        if case.get("case_id") is not None:
            check("case_id_match",
                  str(result.get("case_id")) == str(case["case_id"]),
                  f"result={result.get('case_id')} case={case['case_id']}")
        missing = [f for f in case["contract_fields"] if f not in result]
        check("contract_fields_present", not missing,
              f"missing: {missing}")
        unfilled = result.get("unfilled_contract_fields", [])
        null_fields = [f for f in case["contract_fields"]
                       if result.get(f) is None]
        check("unfilled_honest",
              set(null_fields) == set(unfilled),
              f"null={null_fields} declared={unfilled}")
        if result.get("status") == "completed":
            check("status_completed_consistent", not unfilled,
                  "completed with unfilled fields")
    if matrix is not None:
        check("conservation", matrix.get("conservation_ok") is True,
              f"input={matrix.get('input_records')} "
              f"accounted={matrix.get('accounted')}")
        used_ids = {r["id"] for r in matrix.get("records", [])
                    if r.get("disposition") == "used"}
    else:
        used_ids = set()
    if tables is not None and matrix is not None:
        check("used_count_match",
              tables.get("corpus", {}).get("records_used") == len(used_ids),
              f"tables={tables.get('corpus', {}).get('records_used')} "
              f"matrix_used={len(used_ids)}")
        # recompute yearly counts from matrix
        yc = Counter(r["year"] for r in matrix.get("records", [])
                     if r.get("disposition") == "used")
        table_counts = {r["year"]: r["count"]
                        for r in tables.get("yearly", [])}
        mismatch = [y for y, c in table_counts.items()
                    if yc.get(y, 0) != c]
        check("yearly_counts_recompute", not mismatch,
              f"mismatched years: {mismatch}")
        # recompute term totals
        tc = Counter()
        for r in matrix.get("records", []):
            if r.get("disposition") == "used":
                for t in set(r.get("terms", [])):
                    tc[t] += 1
        term_mismatch = [t["term"] for t in tables.get("terms", [])
                         if tc.get(t["term"], 0) != t["total"]]
        check("term_totals_recompute", not term_mismatch,
              f"mismatched terms: {term_mismatch}")
        # stage criteria recompute (baseline_records from the
        # delivered windows, so the no-baseline indeterminate stage
        # recomputes identically)
        cfg = tables.get("config_used", {})
        stage_bad = []
        for t in tables.get("terms", []):
            expect, _ = _stage_for(
                t["recent_count"], t["baseline_count"], t["burst"],
                t["rate_ratio"], cfg, burst_ci=t.get("burst_ci95"),
                baseline_records=tables.get("windows", {})
                .get("records_baseline"))
            if expect != t["stage"]:
                stage_bad.append(t["term"])
        check("stage_criteria_recompute", not stage_bad,
              f"mismatched: {stage_bad}")
    if claims is not None:
        bad_anchor, bad_gap, bad_forecast = [], [], []
        for c in claims:
            anchors = c.get("anchors", [])
            real = [a for a in anchors
                    if not str(a).startswith("corpus:")]
            if c.get("tier") == "supported" and not anchors \
                    and c.get("type") not in ("gap", "open_question"):
                # gap claims anchor on their documented search
                # (exclusion evidence), not on corpus records
                bad_anchor.append(c.get("claim_id"))
            for a in real:
                if a not in used_ids:
                    bad_anchor.append(f"{c.get('claim_id')}:{a}")
            if c.get("type") == "gap" and c.get("tier") == "supported":
                ev = c.get("exclusion_evidence") or {}
                if not all(ev.get(k) for k in
                           ("search_sources", "query", "search_date",
                            "near_misses", "claim_boundary")):
                    bad_gap.append(c.get("claim_id"))
            if c.get("type") == "forecast" and c.get("tier") not in \
                    ("extrapolation", "scenario"):
                bad_forecast.append(c.get("claim_id"))
            if c.get("type") == "forecast" and not c.get("grade"):
                bad_forecast.append(f"{c.get('claim_id')}:no_grade")
        check("claim_anchors_valid", not bad_anchor,
              f"bad: {bad_anchor[:8]}")
        check("gap_claims_have_exclusion_evidence", not bad_gap,
              f"unsupported gap claims: {bad_gap}")
        check("forecasts_labelled_extrapolation", not bad_forecast,
              f"bad: {bad_forecast}")
        # v3: every trend claim carries a recomputable data anchor
        no_anchor = [c.get("claim_id") for c in claims
                     if c.get("type") in ("topic_stage",
                                          "hotspot_migration")
                     and not (c.get("data_anchor") or {}).get("table")]
        check("trend_claims_have_data_anchor", not no_anchor,
              f"missing data_anchor: {no_anchor[:8]}")
        # v3: supported trend claims carry verbatim evidence quotes
        # when any anchor record has one (checked structurally:
        # evidence_quotes key present on topic_stage claims)
        no_quotes_key = [c.get("claim_id") for c in claims
                         if c.get("type") == "topic_stage"
                         and "evidence_quotes" not in c]
        check("trend_claims_carry_evidence_quotes_key",
              not no_quotes_key, f"missing: {no_quotes_key[:8]}")
    if tables is not None:
        mr = tables.get("mining_report") or {}
        files = mr.get("files")
        if files is not None:
            unaccounted = [f.get("file") for f in files
                           if not f.get("records_found")
                           and not f.get("repair_action")
                           and not f.get("not_a_record_source")]
            check("mining_files_accounted", not unaccounted,
                  f"files without records or repair action: "
                  f"{unaccounted[:8]}")
        check("v3_blocks_present",
              all(k in tables for k in
                  ("term_year_matrix", "hotspot_migration",
                   "cooling_signals", "method_evolution",
                   "stage_periods", "term_lifecycle",
                   "counter_records", "rename_candidates",
                   "open_questions", "protocol_adherence")),
              "missing v3 evidence blocks")
        check("v4_blocks_present",
              all(k in tables for k in
                  ("frontier_assessment", "evolution_chains",
                   "driver_candidates", "baseline_comparison",
                   "forecast_backtest", "source_composition")),
              "missing v4 quality blocks")
        # frontier verdict recompute from stated signals
        bad_frontier = []
        for r in tables.get("frontier_assessment", {}).get("rows", []):
            g, nv, ct = (r["growth_signal"], r["novelty_signal"],
                         r["citation_signal"])
            expect = ("frontier" if g and (nv or ct) else
                      "established_growth" if g else
                      "watch" if (nv or ct) else "not_frontier")
            if expect != r["verdict"]:
                bad_frontier.append(r["term"])
        check("frontier_verdict_recompute", not bad_frontier,
              f"mismatched: {bad_frontier[:8]}")
        # baseline summary counts recompute
        bc = tables.get("baseline_comparison", {})
        dis = bc.get("disagreements", [])
        summ = bc.get("summary", {})
        check("baseline_summary_recompute",
              summ.get("baseline_false_emerging") == sum(
                  1 for d in dis
                  if d["kind"] == "baseline_false_emerging")
              and summ.get("baseline_missed_emerging") == sum(
                  1 for d in dis
                  if d["kind"] == "baseline_missed_emerging"),
              "baseline summary counts disagree with table")
        # backtest coverage recompute
        fb = tables.get("forecast_backtest", {})
        if fb.get("computable"):
            rows_bt = fb.get("corpus", []) + fb.get("terms", [])
            cov = (round(sum(1 for r in rows_bt if r["within_pi"])
                         / len(rows_bt), 4) if rows_bt else None)
            check("backtest_coverage_recompute",
                  cov == fb.get("pi_coverage")
                  and len(rows_bt) == fb.get("predictions_scored"),
                  f"coverage {cov} vs {fb.get('pi_coverage')}")
        # forecasts carry invalidation conditions when numeric
        fc = tables.get("forecasts", {})
        bad_inv = []
        corp_fc = fc.get("corpus") or {}
        if corp_fc.get("predictions") and not corp_fc.get(
                "invalidation_conditions"):
            bad_inv.append("corpus")
        for tf in fc.get("terms", []):
            if tf.get("predictions") and not tf.get(
                    "invalidation_conditions"):
                bad_inv.append(tf.get("term"))
        check("forecasts_carry_invalidation_conditions", not bad_inv,
              f"missing: {bad_inv[:8]}")
        if tables.get("mode") == "descriptive_small_n":
            check("smalln_timeline_complete",
                  len(tables.get("timeline", []))
                  == tables.get("corpus", {}).get("records_used"),
                  f"timeline={len(tables.get('timeline', []))} "
                  f"used={tables.get('corpus', {}).get('records_used')}")
        # term_year_matrix recompute spot-check
        matrix_rows = {r["term"]: r for r in
                       tables.get("term_year_matrix", {}).get("rows", [])}
        bad_matrix = []
        for t in tables.get("terms", []):
            mr_row = matrix_rows.get(t["term"])
            if mr_row is None or sum(mr_row.get("counts", [])) != t["total"]:
                bad_matrix.append(t["term"])
        check("term_year_matrix_recompute", not bad_matrix,
              f"mismatched: {bad_matrix[:8]}")
    all_ok = all(ok for _, ok, _ in checks)
    for name, ok, detail in checks:
        print(f"{'PASS' if ok else 'FAIL'} {name}"
              + (f" — {detail}" if detail and not ok else ""))
    print(f"SELF_CHECK: {'PASS' if all_ok else 'FAIL'} "
          f"({sum(1 for _, ok, _ in checks if ok)}/{len(checks)})")
    return 0 if all_ok else 1


def main():
    argv = sys.argv[1:]
    if argv and argv[0] in ("init", "build", "verify"):
        cmd = argv[0]
        ap = argparse.ArgumentParser()
        ap.add_argument("cmd")
        ap.add_argument("--case")
        ap.add_argument("--records")
        ap.add_argument("--config")
        ap.add_argument("--input-dir")
        ap.add_argument("--work-dir", default="/app/work")
        ap.add_argument("--mining")
        ap.add_argument("--overrides")
        ap.add_argument("--out-dir", default="/app/output")
        ap.add_argument("--out-json")
        ap.add_argument("--out-md")
        args = ap.parse_args(argv)
        if cmd == "init":
            return cmd_init(args)
        if cmd == "build":
            if not args.records:
                print("build requires --records", file=sys.stderr)
                return 2
            return cmd_build(args)
        return cmd_verify(args)
    # legacy v1 interface
    ap = argparse.ArgumentParser()
    ap.add_argument("records")
    ap.add_argument("--config")
    ap.add_argument("--case")
    ap.add_argument("--out-json", default="trend_tables.json")
    ap.add_argument("--out-md", default="trend_report.md")
    ap.add_argument("--out-dir")
    args = ap.parse_args(argv)
    args.out_dir = args.out_dir or os.path.dirname(
        os.path.abspath(args.out_json))
    args.mining = None
    args.overrides = None
    args.input_dir = None
    args.work_dir = "/app/work"
    return cmd_build(args)


if __name__ == "__main__":
    sys.exit(main())
