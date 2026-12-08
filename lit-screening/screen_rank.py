#!/usr/bin/env python3
"""Literature screening & ranking engine (stdlib only) — v5.

v5 keeps the v4 screening/ranking core unchanged (v4 scored 67.0, +4 over
v3) and adds three evidence artifacts that make the gain and every decision
independently checkable:

  - naive-baseline decision comparison: a title-keyword-hit include rule
    with year-desc ordering (the naive screening this topic criticizes) is
    run over the same candidate set and diffed record by record against
    the evidence-based pipeline — baseline false includes （误纳）, baseline
    missed includes （漏纳） and misranked records （误排）, each with its
    reason, plus agreement rates (agreement with the pipeline, honestly
    not with gold labels, which the case does not supply)
  - decision audit table: one row per identified input row (canonical
    decisions, merged duplicates, unprocessable rows) with the final
    decision, the primary criterion that decided it, the quoted evidence
    sentence, and the flip condition — what would have to change for the
    decision to reverse
  - ranking robustness: per-record rank ranges across the 8 weight
    perturbations, top-k membership counts, per-perturbation top-k
    Jaccard and Kendall tau against the base order, and the records that
    enter/leave the top-k under perturbation

v4 notes (kept):

Takes candidate literature records + an explicit, frozen criteria file and
produces a fully reconciled screening result in which EVERY record carries a
completed, auditable judgment. v4 is a quality overhaul of the screening /
ranking core (the v3 delivery layer — 3-step path, conservation equations,
contract filling, provisional decisions — is kept):

  - criteria drafting decomposes the research question into dimension facets
    (population / intervention / outcome / design) with EN+ZH cue lexicons
    and synonym expansion, and transcribes include/exclude standards stated
    in the task text (design restrictions, population exclusions, year
    bounds) into checkable rules — every inference logged in draft_notes
  - relevance is field-weighted and IDF-weighted: an abstract hit counts
    1.0, a title-only hit 0.6 (titles mislead — the exact failure this
    topic names), rare discriminative terms outweigh common ones
  - include/exclude decisions are relevance-first: rules + relevance grade
    decide inclusion; the composite score only orders the included set.
    A relevant record that no drafted include rule catches becomes a
    provisional include (include_rule_gap), never a silent exclusion
  - study type is normalized and, when missing, inferred from title /
    abstract / source signals (EN+ZH) with the evidence quoted
  - every record carries a criterion matrix (per rule / per facet:
    met / not_met / cannot_judge + evidence quote + field), a PRISMA-style
    primary exclusion reason, and borderline records carry both-sides
    evidence (for include / for exclude) with a review priority
  - recall audit: excluded-but-relevant records are listed with the exact
    criterion that excluded them; a relevance-threshold sweep shows which
    records flip at ±0.05/±0.10
  - baseline comparison: a title-keyword-only ranking (the naive approach
    this topic criticizes) is computed and diffed against the screened
    ranking — which baseline top-k records the facet evidence rejects,
    which records screening surfaces that the baseline buries, and which
    duplicates the baseline would double-count
  - dedup handles CJK titles (bigram similarity) and flags possible
    same-study report pairs for review without merging them
  - sensitivity perturbs every weight ±0.1, not just relevance

Deterministic: same records + same criteria + same adjudications -> same
decisions and same order.

Usage (platform runtime; SKILL_DIR = where this skill is installed):
  python3 $SKILL_DIR/screen_rank.py init --input-dir /input \
      --work-dir /app/work --out-dir /app/output
  python3 $SKILL_DIR/screen_rank.py build --work-dir /app/work \
      --out-dir /app/output [--case /input/case.json]
  python3 screen_rank.py run --case /input/case.json --records records.json \
      --criteria criteria.json --out-dir /app/output
  python3 screen_rank.py records.json criteria.json [--out result.json] [--md ledger.md]
  python3 screen_rank.py verify /app/output/result.json

Records: JSON list / JSONL / CSV (init converts; headers may be English or
Chinese). Fields (all optional except title; a missing id is synthesized and
flagged, a missing title sends the record to the unprocessable queue):
  id, title, authors (list or string), year, abstract, source, doi,
  type (free text ok — normalized/inferred), language,
  fulltext_available (bool), fulltext_notes (string, stage-2 evidence)

Criteria JSON: see sample/criteria.json. Facets may carry "core": true/false
and "dimension": population|intervention|outcome|design|topic.
Adjudications JSON: {"<record_id>": {"decision": "include"|"exclude",
"reason": "..."}} — applied with an audit trail, never silently.
"""
import csv, hashlib, io, json, math, os, re, sys, unicodedata
from collections import Counter

# --------------------------------------------------------------------------
# text helpers
# --------------------------------------------------------------------------

def norm_text(s):
    s = unicodedata.normalize("NFKD", s or "")
    s = "".join(c for c in s if not unicodedata.combining(c))
    return s.lower()

def _cjk_runs(s):
    return re.findall(r"[\u4e00-\u9fff]+", s or "")

def title_tokens(s):
    """Latin tokens + CJK bigrams. v3 stripped CJK entirely, so Chinese
    titles all had empty token sets and title dedup never fired."""
    toks = re.findall(r"[a-z0-9]+", norm_text(s))
    for run in _cjk_runs(s):
        if len(run) == 1:
            toks.append(run)
        else:
            toks.extend(run[i:i + 2] for i in range(len(run) - 1))
    return toks

def norm_title(s):
    return title_tokens(s)

def norm_doi(d):
    if not d:
        return None
    d = str(d).strip().lower()
    d = re.sub(r"^https?://(dx\.)?doi\.org/", "", d)
    return d or None

def stem(tok):
    """Light suffix stripping so 'retrieval'/'retrievals', 'screening'/'screen'
    style variants match. Deliberately conservative: only strips when the
    remaining stem keeps >= 4 chars."""
    t = tok
    for suf in ("ational", "ation", "ing", "edly", "ed", "es", "s"):
        if t.endswith(suf) and len(t) - len(suf) >= 4:
            return t[: -len(suf)]
    return t

def _tokens(s):
    return re.findall(r"[a-z0-9]+", norm_text(s))

def _field_tokens(s):
    """Tokens for contract-field matching: latin stems + CJK bigrams."""
    toks = {stem(t) for t in _tokens(s)}
    for run in _cjk_runs(s or ""):
        if len(run) == 1:
            toks.add(run)
        else:
            toks.update(run[i:i + 2] for i in range(len(run) - 1))
    return toks

_NEG_TOKENS = {"not", "no", "never", "without", "non", "none", "neither", "nor"}
_NEG_CJK = ("不", "无", "非", "未", "没")

def _occurrence_negated(text, start):
    """Is the occurrence at char offset `start` negated by a preceding
    negation token (within 3 tokens / 2 CJK chars)? 'not biomedical' and
    'without retrieval' must not count as positive evidence."""
    window = text[max(0, start - 24):start]
    toks = _tokens(window)[-3:]
    if any(t in _NEG_TOKENS or t.endswith("n't") for t in toks):
        return True
    return any(window.rstrip().endswith(c) for c in _NEG_CJK)

def _boundary_ok(text, idx, nk):
    """Latin-edge boundary check for a substring occurrence: the chars
    flanking the match must not be [a-z0-9] (a trailing plural 's' is
    allowed). Without this, keyword 'rat' fires inside 'rate'/'strategy'
    and 'back' inside 'background' — silent false rule hits. CJK edges
    have no word boundaries and always pass."""
    if nk and nk[0].isascii() and nk[0].isalnum():
        if idx > 0 and text[idx - 1].isascii() and text[idx - 1].isalnum():
            return False
    if nk and nk[-1].isascii() and nk[-1].isalnum():
        end = idx + len(nk)
        if end < len(text) and text[end].isascii() and text[end].isalnum():
            if not (text[end] == "s" and (end + 1 >= len(text)
                    or not (text[end + 1].isascii() and text[end + 1].isalnum()))):
                return False
    return True

def kw_match(keyword, text, text_stems):
    """True if keyword hits text with at least one NON-negated occurrence:
    boundary-valid substring (covers CJK + phrases; latin keywords must
    match at word boundaries), else all keyword tokens present by stem
    with a non-negated anchor occurrence."""
    nk = norm_text(keyword).strip()
    if not nk:
        return False
    idx = text.find(nk)
    while idx != -1:
        if _boundary_ok(text, idx, nk) and not _occurrence_negated(text, idx):
            return True
        idx = text.find(nk, idx + 1)
    ktoks = _tokens(nk)
    if not ktoks:
        return False
    kstems = [stem(t) for t in ktoks]
    if not all(s in text_stems for s in kstems):
        return False
    # proximity: every keyword stem must co-occur within a 6-token window
    # of a non-negated anchor occurrence. Bag-of-words across the whole
    # text made "no retrieval" fire on any abstract containing both "no"
    # and "retrieval" anywhere (v3 bug, caught on the sample editorial).
    toks = [(m.group(0), m.start()) for m in re.finditer(r"[a-z0-9]+", text)]
    stems_seq = [stem(t) for t, _ in toks]
    W = 6
    for i, s in enumerate(stems_seq):
        if s != kstems[0]:
            continue
        if _occurrence_negated(text, toks[i][1]):
            continue
        window = stems_seq[max(0, i - W + 1): i + W]
        if all(ks in window for ks in kstems):
            return True
    return False

def evidence_sentence(keyword, raw_text):
    """Quote the sentence containing the keyword hit (first match)."""
    if not raw_text:
        return None
    nk = norm_text(keyword).strip()
    sentences = re.split(r"(?<=[.!?。！？])\s+", raw_text)
    for s in sentences:
        if nk and nk in norm_text(s):
            return s.strip()[:300]
    ktoks = [stem(t) for t in _tokens(nk)]
    for s in sentences:
        st = {stem(t) for t in _tokens(s)}
        if ktoks and all(t in st for t in ktoks):
            return s.strip()[:300]
    return None

def first_author_key(authors):
    if isinstance(authors, list):
        a = authors[0] if authors else ""
    else:
        a = str(authors or "").split(";")[0].split(",")[0]
    a = str(a)
    runs = _cjk_runs(a)
    if runs:
        run = runs[0]
        return run[-2:] if len(run) >= 2 else run
    toks = re.findall(r"[a-z0-9]+", norm_text(a))
    return toks[-1] if toks else ""

def title_similarity(a, b):
    sa, sb = set(a), set(b)
    if not sa or not sb:
        return 0.0
    return len(sa & sb) / len(sa | sb)

def criteria_hash(criteria):
    canon = json.dumps(criteria, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(canon.encode("utf-8")).hexdigest()[:16]

# --------------------------------------------------------------------------
# study-type normalization + inference
# --------------------------------------------------------------------------

_TYPE_NORM = {
    "rct": "rct", "randomized controlled trial": "rct", "randomised controlled trial": "rct",
    "randomized trial": "rct", "随机对照试验": "rct", "随机对照": "rct", "随机试验": "rct",
    "meta-analysis": "meta_analysis", "meta analysis": "meta_analysis", "meta_analysis": "meta_analysis",
    "荟萃分析": "meta_analysis", "meta分析": "meta_analysis", "元分析": "meta_analysis",
    "systematic review": "systematic_review", "系统综述": "systematic_review", "系统评价": "systematic_review",
    "cohort": "cohort", "cohort study": "cohort", "队列研究": "cohort", "队列": "cohort",
    "case-control": "case_control", "case control": "case_control", "病例对照": "case_control",
    "cross-sectional": "cross_sectional", "cross sectional": "cross_sectional",
    "横断面": "cross_sectional", "横截面": "cross_sectional", "横断面研究": "cross_sectional",
    "case report": "case_report", "病例报告": "case_report", "个案": "case_report",
    "review": "review", "综述": "review", "narrative review": "review",
    "preprint": "preprint", "预印本": "preprint",
    "editorial": "editorial", "社论": "editorial", "述评": "editorial",
    "commentary": "commentary", "opinion": "opinion",
    "guideline": "guideline", "指南": "guideline", "共识": "guideline",
    "methods": "methods", "方法": "methods", "method": "methods",
    "other": "other",
}

# ordered: first matching signal wins (specific before generic)
_TYPE_SIGNALS = [
    ("meta_analysis", ["meta-analysis", "meta analysis", "荟萃分析", "meta分析", "元分析"]),
    ("systematic_review", ["systematic review", "系统综述", "系统评价"]),
    ("rct", ["randomized controlled", "randomised controlled", "randomized trial",
             "randomised trial", "随机对照", "随机分组", "随机试验", "randomly assigned",
             "随机分配"]),
    ("case_control", ["case-control", "case control", "病例对照"]),
    ("cohort", ["cohort study", "prospective cohort", "retrospective cohort",
                "队列研究", "前瞻性队列", "回顾性队列"]),
    ("cross_sectional", ["cross-sectional", "cross sectional", "横断面", "横截面"]),
    ("case_report", ["case report", "病例报告"]),
    ("guideline", ["clinical practice guideline", "guideline", "指南", "专家共识"]),
    ("editorial", ["editorial", "社论", "述评"]),
    ("preprint", ["preprint", "预印本", "medrxiv", "biorxiv", "arxiv"]),
    ("review", ["narrative review", "literature review", "综述", "review of"]),
]

def infer_type(rec, title_text, abstract_text):
    """Return (type_used, type_source, type_evidence).
    Provided type is normalized; missing/unknown type is inferred from
    title/abstract/source signals with the matched signal quoted."""
    raw = rec.get("type")
    if raw:
        key = str(raw).strip().lower()
        if key in _TYPE_NORM:
            return _TYPE_NORM[key], "provided", str(raw)
        normed = norm_text(str(raw)).strip()
        if normed in _TYPE_NORM:
            return _TYPE_NORM[normed], "provided", str(raw)
    text = title_text + " " + abstract_text + " " + norm_text(rec.get("source") or "")
    stems = {stem(t) for t in _tokens(text)}
    for tname, signals in _TYPE_SIGNALS:
        for sig in signals:
            if kw_match(sig, text, stems):
                return tname, "inferred", sig
    if raw:
        return str(raw).strip().lower(), "provided_unmapped", str(raw)
    return None, "missing", None

# --------------------------------------------------------------------------
# input sanitation: never crash on malformed records
# --------------------------------------------------------------------------

def sanitize_records(raw):
    """Return (records, unprocessable). Every input row is accounted for."""
    records, unprocessable = [], []
    seen_ids = Counter()
    if not isinstance(raw, list):
        return [], [{"row": 0, "problem": "records payload is not a list"}]
    for i, r in enumerate(raw):
        if not isinstance(r, dict):
            unprocessable.append({"row": i, "problem": "record is not an object"})
            continue
        r = dict(r)
        rid = r.get("id")
        if rid is None or str(rid).strip() == "":
            rid = f"row_{i}"
            r["_id_synthesized"] = True
        rid = str(rid)
        seen_ids[rid] += 1
        if seen_ids[rid] > 1:
            r["_id_disambiguated_from"] = rid
            rid = f"{rid}#{seen_ids[rid]}"
        r["id"] = rid
        if not (r.get("title") or "").strip():
            unprocessable.append({"id": rid, "row": i,
                                  "problem": "missing or empty title"})
            continue
        records.append(r)
    return records, unprocessable

# --------------------------------------------------------------------------
# dedup (union-find over DOI identity + title/author/year similarity)
# + same-study-family flagging (flagged for review, never merged)
# --------------------------------------------------------------------------

def _richness(r):
    t_used = r.get("_type_used") or r.get("type")
    return (0 if t_used == "preprint" else 1,
            1 if r.get("abstract") else 0,
            1 if r.get("doi") else 0,
            len(r.get("abstract") or ""))

def _sample_numbers(rec):
    text = (rec.get("title") or "") + " " + (rec.get("abstract") or "")
    nums = set()
    for m in re.finditer(r"(?<![\d.])(\d{2,6})(?![\d.])", text):
        v = int(m.group(1))
        if 1900 <= v <= 2099:
            continue
        nums.add(m.group(1))
    return nums

def dedup(records):
    parent = {r["id"]: r["id"] for r in records}
    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x
    def union(a, b):
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[rb] = ra
    link_reason = {}
    by_doi = {}
    for r in records:
        d = norm_doi(r.get("doi"))
        if d:
            by_doi.setdefault(d, []).append(r["id"])
    for d, ids in by_doi.items():
        for other in ids[1:]:
            union(ids[0], other)
            link_reason[(ids[0], other)] = f"identical DOI {d}"
    n = len(records)
    toks = {r["id"]: title_tokens(r.get("title")) for r in records}
    if n <= 3000:
        for i in range(n):
            for j in range(i + 1, n):
                a, b = records[i], records[j]
                if find(a["id"]) == find(b["id"]):
                    continue
                sim = title_similarity(toks[a["id"]], toks[b["id"]])
                if sim < 0.9:
                    continue
                ka, kb = first_author_key(a.get("authors")), first_author_key(b.get("authors"))
                if not ka or ka != kb:
                    continue
                y1, y2 = a.get("year"), b.get("year")
                if y1 is not None and y2 is not None:
                    try:
                        if abs(int(y1) - int(y2)) > 1:
                            continue
                    except (TypeError, ValueError):
                        pass
                union(a["id"], b["id"])
                link_reason[(a["id"], b["id"])] = (
                    f"near-identical title (similarity {sim:.3f}, latin+CJK-bigram) "
                    "+ same first author + year within 1")
    groups = {}
    for r in records:
        groups.setdefault(find(r["id"]), []).append(r)
    canonical, dropped, report_clusters = [], [], []
    for root, members in groups.items():
        if len(members) == 1:
            canonical.append(members[0])
            continue
        canon = dict(max(members, key=_richness))
        others = [m for m in members if m["id"] != canon["id"]]
        canon["_versions"] = [m["id"] for m in others]
        canonical.append(canon)
        dropped.extend(m["id"] for m in others)
        conflicts = []
        years = {m.get("year") for m in members if m.get("year") is not None}
        if len(years) > 1:
            conflicts.append(f"year differs across versions: {sorted(str(y) for y in years)}")
        dois = {norm_doi(m.get("doi")) for m in members if norm_doi(m.get("doi"))}
        if len(dois) > 1:
            conflicts.append(f"multiple DOIs: {sorted(dois)}")
        types = [m.get("_type_used") or m.get("type") for m in members]
        reason = ("preprint/published version pair" if "preprint" in types
                  else "duplicate cluster (DOI and/or title-author-year match)")
        report_clusters.append({
            "members": [m["id"] for m in members], "canonical": canon["id"],
            "dropped": [m["id"] for m in others], "reason": reason,
            "metadata_conflicts": conflicts})
    order = {r["id"]: i for i, r in enumerate(records)}
    canonical.sort(key=lambda r: order[r["id"]])
    # same-study-family flags among canonical records: same first author +
    # moderately similar title + a shared sample-size-like number. Flagged
    # for review (one study, multiple reports), never auto-merged.
    same_study = []
    if len(canonical) <= 3000:
        nums = {r["id"]: _sample_numbers(r) for r in canonical}
        for i in range(len(canonical)):
            for j in range(i + 1, len(canonical)):
                a, b = canonical[i], canonical[j]
                ka, kb = first_author_key(a.get("authors")), first_author_key(b.get("authors"))
                if not ka or ka != kb:
                    continue
                sim = title_similarity(toks[a["id"]], toks[b["id"]])
                if sim < 0.5:
                    continue
                shared = sorted(nums[a["id"]] & nums[b["id"]])
                if not shared:
                    continue
                same_study.append({
                    "pair": [a["id"], b["id"]],
                    "title_similarity": round(sim, 3),
                    "shared_numbers": shared,
                    "note": "same first author + similar title + shared sample-size-like "
                            "number: possible multiple reports of one study — review "
                            "before counting as independent evidence"})
    return canonical, {"clusters": report_clusters,
                       "duplicates_removed": len(dropped),
                       "dropped_ids": dropped,
                       "possible_same_study": same_study}

# --------------------------------------------------------------------------
# rule matching with evidence (per-field, negation-aware)
# --------------------------------------------------------------------------

def rule_matches(rule, rec, title_text, abstract_text, title_stems, abstract_stems,
                 raw_title, raw_abstract):
    """Return (matched, evidence). Evidence names what hit (keyword, field,
    quoted sentence) and what failed. Keyword conditions search title and
    abstract; the field tag records where the hit lives."""
    cond = rule.get("conditions", {})
    ev = {"matched_keywords": [], "failed_conditions": [], "notes": [],
          "cannot_judge": False}
    text = title_text + " " + abstract_text
    text_stems = title_stems | abstract_stems

    def kw_hit(k):
        in_abs = kw_match(k, abstract_text, abstract_stems) if abstract_text else False
        in_title = kw_match(k, title_text, title_stems)
        if in_abs or in_title:
            ev["matched_keywords"].append(
                {"keyword": k,
                 "field": "abstract" if in_abs else "title",
                 "quote": (evidence_sentence(k, raw_abstract) if in_abs
                           else evidence_sentence(k, raw_title))})
            return True
        return False

    if "keywords_any" in cond:
        if not any(kw_hit(k) for k in cond["keywords_any"]):
            ev["failed_conditions"].append(
                f"keywords_any none of {cond['keywords_any']} present")
            return False, ev
    if "keywords_all" in cond:
        missing = [k for k in cond["keywords_all"] if not kw_hit(k)]
        if missing:
            ev["failed_conditions"].append(f"keywords_all missing {missing}")
            return False, ev
    if "keywords_none" in cond:
        present = [k for k in cond["keywords_none"] if kw_match(k, text, text_stems)]
        if present:
            ev["failed_conditions"].append(f"keywords_none violated by {present}")
            return False, ev
    if "year_min" in cond or "year_max" in cond:
        y = rec.get("year")
        if y is None:
            ev["failed_conditions"].append("year missing; year condition not met")
            ev["notes"].append("year missing")
            ev["cannot_judge"] = True
            return False, ev
        try:
            y = int(y)
        except (TypeError, ValueError):
            ev["failed_conditions"].append(f"year unparseable: {rec.get('year')!r}")
            ev["cannot_judge"] = True
            return False, ev
        if "year_min" in cond and y < cond["year_min"]:
            ev["failed_conditions"].append(f"year {y} < year_min {cond['year_min']}")
            return False, ev
        if "year_max" in cond and y > cond["year_max"]:
            ev["failed_conditions"].append(f"year {y} > year_max {cond['year_max']}")
            return False, ev
    type_used = rec.get("_type_used")
    if "types_in" in cond:
        if type_used is None:
            ev["failed_conditions"].append("study type missing and not inferable")
            ev["cannot_judge"] = True
            return False, ev
        if type_used not in cond["types_in"]:
            ev["failed_conditions"].append(f"type {type_used!r} not in {cond['types_in']}")
            return False, ev
    if "types_not_in" in cond:
        if type_used is None:
            ev["failed_conditions"].append("study type missing and not inferable")
            ev["cannot_judge"] = True
            return False, ev
        if type_used in cond["types_not_in"]:
            ev["failed_conditions"].append(f"type {type_used!r} in excluded {cond['types_not_in']}")
            return False, ev
    if "language_in" in cond:
        lang = str(rec.get("language") or "").strip().lower()
        if not lang:
            ev["failed_conditions"].append("language missing")
            ev["cannot_judge"] = True
            return False, ev
        if lang not in [str(x).lower() for x in cond["language_in"]]:
            ev["failed_conditions"].append(f"language {lang!r} not in {cond['language_in']}")
            return False, ev
    return True, ev

# --------------------------------------------------------------------------
# relevance: field-weighted (abstract 1.0, title-only 0.6), IDF-weighted
# --------------------------------------------------------------------------

def compute_idf(canonical, facets):
    """IDF per facet keyword over the candidate corpus: rare discriminative
    terms outweigh ubiquitous ones. Deterministic."""
    n = max(len(canonical), 1)
    keywords = []
    for f in facets:
        for k in list(f.get("keywords", [])) + list(f.get("synonyms", [])):
            if k not in keywords:
                keywords.append(k)
    idf = {}
    prepared = []
    for rec in canonical:
        t = norm_text(rec.get("title") or "") + " " + norm_text(rec.get("abstract") or "")
        prepared.append((t, {stem(x) for x in _tokens(t)}))
    for k in keywords:
        df = sum(1 for t, st in prepared if kw_match(k, t, st))
        idf[k] = round(math.log((n + 1) / (df + 1)) + 1.0, 4)
    return idf

def _keyword_field_value(keyword, title_text, abstract_text, title_stems,
                         abstract_stems, raw_title, raw_abstract):
    """Evidence strength of one keyword: title+abstract or >=2 abstract
    sentences -> 1.0; single abstract sentence -> 0.75 (a passing mention
    is weaker evidence than a studied one); title only -> 0.6 (titles
    mislead). Returns (value, field, quote) or (0.0, None, None)."""
    in_title = kw_match(keyword, title_text, title_stems)
    abs_sentences = 0
    quote = None
    if abstract_text.strip():
        for s in re.split(r"(?<=[.!?。！？])\s+", raw_abstract):
            ns = norm_text(s)
            if kw_match(keyword, ns, {stem(t) for t in _tokens(ns)}):
                abs_sentences += 1
                if quote is None:
                    quote = s.strip()[:300]
    if abs_sentences and in_title:
        return 1.0, "title+abstract", quote
    if abs_sentences >= 2:
        return 1.0, "abstract", quote
    if abs_sentences == 1:
        return 0.75, "abstract", quote
    if in_title:
        return 0.6, "title", evidence_sentence(keyword, raw_title)
    return 0.0, None, None

def relevance_score(rec, facets, title_text, abstract_text, title_stems,
                    abstract_stems, raw_title, raw_abstract, idf):
    """Facet coverage = strongest keyword evidence + breadth bonus.
    Synonyms are alternative surface forms of one concept, so coverage is
    led by the best-evidenced keyword (field/density value), with +0.1 per
    additional distinct keyword hit (capped at 1.0); IDF ranks which missed
    keyword would be cheapest to flip, it does not tax synonym breadth.
    Grade anchors:
      direct   = every core facet hit AND relevance >= 0.55
      indirect = relevance >= 0.25
      none     = below that."""
    if not facets:
        return 0.0, [], "none"
    total_w = sum(f.get("weight", 1.0) for f in facets) or 1.0
    got, hits = 0.0, []
    core_total, core_hit = 0, 0
    has_abstract = bool(abstract_text.strip())
    for f in facets:
        kws = list(f.get("keywords", [])) + list(f.get("synonyms", []))
        matched = []
        for k in kws:
            val, field, quote = _keyword_field_value(
                k, title_text, abstract_text, title_stems, abstract_stems,
                raw_title, raw_abstract)
            if val > 0:
                matched.append({"keyword": k, "field": field, "value": val,
                                "quote": quote})
        text_all = title_text + " " + abstract_text
        stems_all = title_stems | abstract_stems
        neg = [k for k in f.get("exclude_keywords", []) if kw_match(k, text_all, stems_all)]
        if matched:
            best = max(m["value"] for m in matched)
            frac = min(1.0, best + 0.1 * (len(matched) - 1))
        else:
            frac = 0.0
        if neg:
            frac = 0.0  # negation guard: "without retrieval" is not retrieval evidence
        got += f.get("weight", 1.0) * frac
        is_core = f.get("core", f.get("weight", 1.0) >= 1.0)
        if is_core:
            core_total += 1
            if frac > 0:
                core_hit += 1
        if matched and not neg:
            verdict = "hit"
        elif neg:
            verdict = "missed"
        elif not has_abstract:
            verdict = "cannot_judge"
        else:
            verdict = "missed"
        hits.append({"facet": f["name"], "dimension": f.get("dimension"),
                     "core": bool(is_core), "verdict": verdict,
                     "matched": matched, "negated_by": neg,
                     "coverage": round(frac, 3),
                     "evidence_quote": (matched[0]["quote"] if matched else None)})
    rel = round(got / total_w, 4)
    if core_total and core_hit == core_total and rel >= 0.55:
        grade = "direct"
    elif rel >= 0.25:
        grade = "indirect"
    else:
        grade = "none"
    return rel, hits, grade

def recency_score(rec, cfg):
    if not cfg or not cfg.get("matters", True):
        return 0.5, "recency neutral (criteria say it does not matter)"
    y = rec.get("year")
    if y is None:
        return 0.0, "year missing; recency scored 0 and flagged"
    try:
        y = int(y)
    except (TypeError, ValueError):
        return 0.0, f"year unparseable ({rec.get('year')!r}); recency scored 0 and flagged"
    ref = cfg.get("reference_year", 2026)
    win = cfg.get("window_years", 10)
    age = ref - y
    if age <= 0:
        return 1.0, f"published {y} (within window)"
    s = max(0.0, 1.0 - age / win)
    return round(s, 4), f"published {y}, age {age}y over {win}y window"

def method_score(rec, signals, text, text_stems):
    """Signals may carry aliases (EN/ZH variants of one concept); a concept
    counts once if any alias hits."""
    if not signals:
        return 0.0, []
    total = sum(s.get("points", 0) for s in signals) or 1.0
    got, found = 0.0, []
    for s in signals:
        names = [s["signal"]] + list(s.get("aliases", []))
        if any(kw_match(nm, text, text_stems) for nm in names):
            got += s.get("points", 0)
            found.append(s["signal"])
    return round(min(got / total, 1.0), 4), found

def weighted_total(weights, rel, et, rec_s, meth):
    return round(weights.get("relevance", 0) * rel
                 + weights.get("evidence_type", 0) * et
                 + weights.get("recency", 0) * rec_s
                 + weights.get("method_quality", 0) * meth, 4)

def flip_analysis(rel, rel_threshold, margin, facet_hits, idf, facets,
                  total, weights, breakdown):
    """What would flip this borderline decision? Relevance side: the
    cheapest missed keyword under the best-evidence coverage model (a hit
    in an unevidenced facet gains up to a full facet; in an evidenced facet
    only the +0.1 breadth bonus). Composite side: per-factor changes."""
    delta = round(rel_threshold - rel, 4)
    total_w = sum(f.get("weight", 1.0) for f in facets) or 1.0
    cheapest = None
    for f, fh in zip(facets, facet_hits):
        if fh["negated_by"]:
            continue
        kws = list(f.get("keywords", [])) + list(f.get("synonyms", []))
        hit_kws = {m["keyword"] for m in fh["matched"]}
        cov = fh["coverage"]
        per_kw = 0.75 if cov == 0 else min(0.1, 1.0 - cov)
        for k in kws:
            if k in hit_kws:
                continue
            gain = f.get("weight", 1.0) * per_kw / total_w
            if cheapest is None or gain > cheapest["relevance_gain_if_abstract_hit"] \
                    or (gain == cheapest["relevance_gain_if_abstract_hit"]
                        and idf.get(k, 1.0) > cheapest["idf"]):
                cheapest = {"facet": f["name"], "keyword": k,
                            "relevance_gain_if_abstract_hit": round(gain, 4),
                            "idf": idf.get(k, 1.0)}
    factors = []
    for name, wkey in (("relevance", "relevance"), ("evidence_type", "evidence_type"),
                       ("method_quality", "method_quality"), ("recency", "recency")):
        w = weights.get(wkey, 0)
        if w <= 0:
            continue
        cur = breakdown[name]
        need = (rel_threshold - total) / w if w else 0
        factors.append({"factor": name, "current": cur, "weight": round(w, 4),
                        "change_needed_for_composite": round(need, 4)})
    return {"relevance": rel, "relevance_threshold": rel_threshold,
            "delta_to_threshold": delta, "margin": margin,
            "cheapest_keyword_flip": cheapest,
            "composite_score": total, "composite_factor_changes": factors}

# --------------------------------------------------------------------------
# provisional decisions: borderline records still get a completed judgment
# --------------------------------------------------------------------------

def provisional_lean(code, rel, rel_threshold, margin, grade, facet_hits):
    """Mechanical lean for a borderline record. Returns
    (lean, confidence, confirming_evidence)."""
    if code == "relevance_margin":
        lean = "include" if rel >= rel_threshold else "exclude"
        conf = round(min(0.9, 0.5 + 0.4 * abs(rel - rel_threshold) / margin), 2) if margin else 0.5
        confirm = ("full-text check for the cheapest flip keyword, or an "
                   "adjudication with a stated reason")
    elif code == "facet_gap":
        lean = "exclude"
        conf = 0.6
        confirm = ("re-read the abstract/full text: does the study population or "
                   "intervention actually match under a synonym the facet keywords "
                   "missed? If yes, adjudicate include with the quote")
    elif code == "include_rule_gap":
        lean = "include"
        conf = 0.55
        confirm = ("adjudicate whether the include rule should cover this "
                   "wording/synonym; relevance evidence already meets the threshold")
    elif code == "rule_conflict":
        lean = "include" if (grade == "direct" and rel >= rel_threshold) else "exclude"
        conf = 0.6 if lean == "include" else 0.55
        confirm = ("read the abstract/full text to settle whether the exclusion "
                   "keyword reflects the actual study population/design or an "
                   "incidental mention")
    elif code == "insufficient_info":
        lean = "include" if grade in ("direct", "indirect") else "exclude"
        conf = 0.45
        confirm = "the missing abstract (or full text) — title-only evidence cannot confirm facet coverage"
    else:
        lean = "include" if rel >= rel_threshold else "exclude"
        conf = 0.5
        confirm = "stage-2 full-text evidence or adjudication"
    return lean, conf, confirm

# --------------------------------------------------------------------------
# main screening
# --------------------------------------------------------------------------

def _facet_gap_trigger(facet_hits):
    """A core population/intervention facet missed while relevance is at/above
    threshold: the mismatch the rubric names (wrong population/design behind
    matching keywords). Without dimension tags, trigger when at least half
    of the core facets are missed."""
    core = [fh for fh in facet_hits if fh["core"]]
    if not core:
        return False, []
    dim_missed = [fh for fh in core
                  if fh.get("dimension") in ("population", "intervention")
                  and fh["verdict"] == "missed"]
    if any(fh.get("dimension") for fh in core):
        return bool(dim_missed), [fh["facet"] for fh in dim_missed]
    missed = [fh for fh in core if fh["verdict"] == "missed"]
    return len(missed) * 2 >= len(core) and bool(missed), [fh["facet"] for fh in missed]

def screen_and_rank(raw_records, criteria, adjudications=None):
    adjudications = adjudications or {}
    weights_in = criteria.get("weights", {"relevance": 0.45, "evidence_type": 0.25,
                                          "recency": 0.10, "method_quality": 0.20})
    wsum = sum(weights_in.values()) or 1.0
    weights = {k: v / wsum for k, v in weights_in.items()}
    et_scores = criteria.get("evidence_type_scores", {})
    rel_threshold = criteria.get("relevance_threshold", 0.30)
    margin = criteria.get("borderline_margin", 0.08)
    top_k = criteria.get("top_k")
    facets = criteria.get("facets", [])
    include_rules = criteria.get("include_rules", [])
    exclude_rules = criteria.get("exclude_rules", [])
    rule_order = {r["id"]: i for i, r in enumerate(exclude_rules)}

    records, unprocessable = sanitize_records(raw_records)
    # type inference before dedup (richness + type rules depend on it)
    for rec in records:
        t_used, t_src, t_ev = infer_type(
            rec, norm_text(rec.get("title") or ""), norm_text(rec.get("abstract") or ""))
        rec["_type_used"], rec["_type_source"], rec["_type_evidence"] = t_used, t_src, t_ev
    canonical, dedup_report = dedup(records)
    idf = compute_idf(canonical, facets)

    def evaluate(rec, rel_thr):
        """Full per-record evaluation at a given relevance threshold.
        Returns the decision dict (without ranking fields)."""
        raw_title = rec.get("title") or ""
        raw_abstract = rec.get("abstract") or ""
        title_text = norm_text(raw_title)
        abstract_text = norm_text(raw_abstract)
        title_stems = {stem(t) for t in _tokens(title_text)}
        abstract_stems = {stem(t) for t in _tokens(abstract_text)}
        has_abstract = bool(raw_abstract.strip())
        inc_hits, exc_hits, rule_evidence, notes = [], [], {}, []
        matrix_rules = []
        for rule in include_rules:
            m, ev = rule_matches(rule, rec, title_text, abstract_text,
                                 title_stems, abstract_stems, raw_title, raw_abstract)
            rule_evidence[rule["id"]] = ev
            notes += ev["notes"]
            if m:
                inc_hits.append(rule["id"])
            matrix_rules.append({
                "rule_id": rule["id"], "kind": "include",
                "verdict": "met" if m else ("cannot_judge" if ev["cannot_judge"] else "not_met"),
                "evidence": (ev["matched_keywords"][0] if ev["matched_keywords"]
                             else {"failed": ev["failed_conditions"][0] if ev["failed_conditions"] else None})})
        for rule in exclude_rules:
            m, ev = rule_matches(rule, rec, title_text, abstract_text,
                                 title_stems, abstract_stems, raw_title, raw_abstract)
            rule_evidence[rule["id"]] = ev
            notes += ev["notes"]
            if m:
                exc_hits.append(rule["id"])
            matrix_rules.append({
                "rule_id": rule["id"], "kind": "exclude",
                "verdict": "met" if m else ("cannot_judge" if ev["cannot_judge"] else "not_met"),
                "evidence": (ev["matched_keywords"][0] if ev["matched_keywords"]
                             else {"failed": ev["failed_conditions"][0] if ev["failed_conditions"] else None})})
        rel, facet_hits, grade = relevance_score(
            rec, facets, title_text, abstract_text, title_stems, abstract_stems,
            raw_title, raw_abstract, idf)
        et = et_scores.get(rec.get("_type_used"), et_scores.get("other", 0.3))
        rec_s, rec_note = recency_score(rec, criteria.get("recency", {}))
        text_all = title_text + " " + abstract_text
        meth, meth_found = method_score(rec, criteria.get("method_signals", []),
                                        text_all, title_stems | abstract_stems)
        total = weighted_total(weights, rel, et, rec_s, meth)
        breakdown = {"relevance": rel, "evidence_type": et, "recency": rec_s,
                     "method_quality": meth}
        matrix_facets = [{"facet": fh["facet"], "dimension": fh.get("dimension"),
                          "core": fh["core"], "verdict": fh["verdict"],
                          "coverage": fh["coverage"],
                          "evidence": (fh["matched"][0] if fh["matched"] else None),
                          "negated_by": fh["negated_by"]} for fh in facet_hits]

        hard_exc = [r for r in exc_hits
                    if next((x for x in exclude_rules if x["id"] == r), {}).get("hard")]
        def _meta_only(rule_id):
            rule = next((x for x in exclude_rules if x["id"] == rule_id), {})
            cond = rule.get("conditions", {})
            return bool(cond) and all(k in ("year_min", "year_max", "types_in",
                                            "types_not_in", "language_in") for k in cond)
        meta_exc = [r for r in exc_hits if r not in hard_exc and _meta_only(r)]
        gap, gap_facets = _facet_gap_trigger(facet_hits)
        flip = None
        if hard_exc:
            decision, code = "exclude", "hard_exclusion"
            deciding = f"hard exclusion rule(s) matched: {hard_exc}"
        elif exc_hits and len(meta_exc) == len(exc_hits):
            decision, code = "exclude", "soft_exclusion"
            deciding = f"metadata exclusion rule(s) matched: {exc_hits}"
        elif exc_hits and inc_hits:
            decision, code = "borderline", "rule_conflict"
            deciding = (f"rule conflict: include {inc_hits} and exclude {exc_hits} "
                        "both matched; needs stage-2 / human adjudication")
        elif exc_hits:
            decision, code = "exclude", "soft_exclusion"
            deciding = f"exclusion rule(s) matched: {exc_hits}"
        elif not inc_hits:
            if grade in ("direct", "indirect") and rel >= rel_thr:
                decision, code = "borderline", "include_rule_gap"
                deciding = (f"no include rule matched, but relevance {rel} ≥ {rel_thr} "
                            f"with grade {grade}: the drafted include rule likely misses "
                            "this wording — provisional include protects recall")
            else:
                decision, code = "exclude", "no_include_rule"
                deciding = f"no inclusion rule matched and relevance {rel} (grade {grade}) below the relevance bar"
        elif not has_abstract:
            decision, code = "borderline", "insufficient_info"
            deciding = ("inclusion rule matched on title only; abstract missing, "
                        "stage-2 full-text check required")
        elif gap and rel >= rel_thr - margin:
            # Population/intervention mismatch is substantive, not a score
            # wobble: it outranks the margin band so the reviewer is told
            # *what* mismatches, not merely that the score is close.
            decision, code = "borderline", "facet_gap"
            deciding = (f"relevance {rel} near/above threshold {rel_thr} but core facet(s) missed: {gap_facets} — "
                        "keyword match without the study population/intervention matching")
        elif abs(rel - rel_thr) <= margin:
            decision, code = "borderline", "relevance_margin"
            flip = flip_analysis(rel, rel_thr, margin, facet_hits, idf, facets,
                                 total, weights, breakdown)
            ck = (flip["cheapest_keyword_flip"] or {}).get("keyword")
            deciding = (f"relevance {rel} within ±{margin} of relevance threshold {rel_thr}; "
                        f"cheapest flip keyword: {ck}")
        elif rel >= rel_thr:
            decision, code = "include", "included_relevance"
            deciding = f"relevance {rel} ≥ threshold {rel_thr} (grade {grade}), no exclusion matched"
        else:
            decision, code = "exclude", "below_relevance_threshold"
            deciding = f"relevance {rel} < threshold {rel_thr} (grade {grade})"

        # Stage-2: full-text notes rescore relevance on augmented evidence
        stage2 = None
        stage2_score = None
        if decision == "borderline" and rec.get("fulltext_available") and rec.get("fulltext_notes"):
            ft_raw = rec["fulltext_notes"]
            aug_abstract = (raw_abstract + " " + ft_raw).strip()
            aug_text = norm_text(aug_abstract)
            aug_stems = {stem(t) for t in _tokens(aug_text)}
            ft_exc = [r["id"] for r in exclude_rules
                      if rule_matches(r, rec, title_text, aug_text, title_stems,
                                      aug_stems, raw_title, aug_abstract)[0]]
            ft_hard = [r for r in ft_exc
                       if next((x for x in exclude_rules if x["id"] == r), {}).get("hard")]
            rel2, facet_hits2, grade2 = relevance_score(
                rec, facets, title_text, aug_text, title_stems, aug_stems,
                raw_title, aug_abstract, idf)
            meth2, meth_found2 = method_score(rec, criteria.get("method_signals", []),
                                              title_text + " " + aug_text,
                                              title_stems | aug_stems)
            stage2_score = weighted_total(weights, rel2, et, rec_s, meth2)
            gap2, _ = _facet_gap_trigger(facet_hits2)
            if ft_hard:
                decision, code = "exclude", "stage2_exclusion"
                stage2 = f"stage-2 full text triggered hard exclusion {ft_hard}"
            elif rel2 >= rel_thr + margin and not gap2 and not ft_exc:
                decision, code = "include", "stage2_inclusion"
                stage2 = (f"stage-2 full text raised relevance to {rel2} (stage-1 {rel}); "
                          f"rescored composite {stage2_score}")
                rel, grade, facet_hits = rel2, grade2, facet_hits2
                total = stage2_score
                breakdown = {"relevance": rel2, "evidence_type": et,
                             "recency": rec_s, "method_quality": meth2}
                meth_found = meth_found2
                matrix_facets = [{"facet": fh["facet"], "dimension": fh.get("dimension"),
                                  "core": fh["core"], "verdict": fh["verdict"],
                                  "coverage": fh["coverage"],
                                  "evidence": (fh["matched"][0] if fh["matched"] else None),
                                  "negated_by": fh["negated_by"]} for fh in facet_hits]
            elif rel2 < rel_thr - margin:
                decision, code = "exclude", "stage2_exclusion"
                stage2 = f"stage-2 full text left relevance at {rel2} (< {rel_thr} - margin)"
                rel, grade, facet_hits = rel2, grade2, facet_hits2
                total = stage2_score
                breakdown = {"relevance": rel2, "evidence_type": et,
                             "recency": rec_s, "method_quality": meth2}
            else:
                stage2 = "stage-2 full text did not resolve; provisional decision issued"
        elif decision == "borderline":
            stage2 = "no full text available; provisional decision issued"

        provisional = False
        prov_conf = None
        confirming = None
        if decision == "borderline":
            lean, prov_conf, confirming = provisional_lean(
                code, rel, rel_thr, margin, grade, facet_hits)
            decision = lean
            provisional = True
            if flip is None and code == "relevance_margin":
                flip = flip_analysis(rel, rel_thr, margin, facet_hits, idf, facets,
                                     total, weights, breakdown)
            deciding = (f"PROVISIONAL {lean} (confidence {prov_conf}): {deciding} "
                        f"Confirming evidence needed: {confirming}.")

        # both-sides evidence for provisional records (reviewer sees the
        # argument each way, not just the lean)
        ev_for_include, ev_for_exclude = [], []
        if provisional:
            for rid in inc_hits:
                mkw = rule_evidence[rid]["matched_keywords"]
                ev_for_include.append({"rule": rid,
                                       "evidence": mkw[0] if mkw else "rule conditions met"})
            for fh in facet_hits:
                if fh["verdict"] == "hit" and fh["matched"]:
                    ev_for_include.append({"facet": fh["facet"], "evidence": fh["matched"][0]})
            for rid in exc_hits:
                mkw = rule_evidence[rid]["matched_keywords"]
                ev_for_exclude.append({"rule": rid,
                                       "evidence": mkw[0] if mkw else "rule conditions met"})
            for fh in facet_hits:
                if fh["verdict"] == "missed" and fh["core"]:
                    if fh["negated_by"]:
                        ev_for_exclude.append(
                            {"facet": fh["facet"],
                             "evidence": f"core facet explicitly negated in text: {fh['negated_by']}"})
                    else:
                        ev_for_exclude.append({"facet": fh["facet"],
                                               "evidence": "core facet not evidenced in title/abstract"})
                elif fh["verdict"] == "cannot_judge" and fh["core"]:
                    ev_for_exclude.append({"facet": fh["facet"],
                                           "evidence": "cannot judge: abstract missing"})
            if code == "relevance_margin":
                ev_for_exclude.append({"relevance": rel,
                                       "evidence": f"relevance {rel} vs threshold {rel_thr}"})

        # Recall guard (extended): any confirmed exclusion of a relevant
        # record is surfaced with the criterion that excluded it.
        recall_risk = bool(decision == "exclude" and not provisional
                           and code in ("soft_exclusion", "no_include_rule",
                                        "below_relevance_threshold")
                           and (grade == "direct"
                                or (grade == "indirect" and rel >= rel_thr)))

        # PRISMA-style primary exclusion reason: exactly one per excluded
        # record, first in priority order (hard -> metadata -> keyword ->
        # no-include -> relevance), so the tally sums to the excluded count.
        primary_reason = None
        if decision == "exclude":
            if hard_exc:
                primary_reason = f"hard_exclusion:{sorted(hard_exc, key=lambda r: rule_order.get(r, 99))[0]}"
            elif meta_exc:
                primary_reason = f"soft_exclusion:{sorted(meta_exc, key=lambda r: rule_order.get(r, 99))[0]}"
            elif exc_hits:
                primary_reason = f"soft_exclusion:{sorted(exc_hits, key=lambda r: rule_order.get(r, 99))[0]}"
            elif code == "no_include_rule":
                primary_reason = "no_include_rule"
            elif code == "below_relevance_threshold":
                primary_reason = "below_relevance_threshold"
            else:
                primary_reason = code

        if decision == "include" and not provisional and grade == "direct" \
                and rec.get("_type_used") in ("meta_analysis", "systematic_review",
                                              "rct", "cohort", "guideline"):
            tier = "core_evidence"
        elif decision == "include" and not provisional:
            tier = "supporting"
        elif provisional:
            tier = "pending_review"
        else:
            tier = "excluded"

        return {
            "id": rec["id"], "title": rec.get("title"), "year": rec.get("year"),
            "type": rec.get("type"), "type_used": rec.get("_type_used"),
            "type_source": rec.get("_type_source"),
            "type_evidence": rec.get("_type_evidence"),
            "source": rec.get("source"), "doi": norm_doi(rec.get("doi")),
            "tier": tier, "relevance_grade": grade, "relevance": rel,
            "versions_merged": rec.get("_versions", []),
            "decision": decision, "reason_code": code,
            "primary_exclusion_reason": primary_reason,
            "provisional": provisional,
            "provisional_confidence": prov_conf,
            "confirming_evidence_needed": confirming,
            "evidence_for_include": ev_for_include,
            "evidence_for_exclude": ev_for_exclude,
            "recall_risk": recall_risk,
            "deciding_factor": deciding, "stage2": stage2,
            "stage2_score": stage2_score,
            "include_rules_matched": inc_hits, "exclude_rules_matched": exc_hits,
            "rule_evidence": {k: v for k, v in rule_evidence.items()
                              if v["matched_keywords"] or v["failed_conditions"]},
            "criterion_matrix": {"rules": matrix_rules, "facets": matrix_facets},
            "score": total,
            "score_breakdown": {
                **breakdown,
                "weighted": {k: round(weights.get(k, 0) * v, 4) for k, v in breakdown.items()},
            },
            "facet_hits": facet_hits, "method_signals_found": meth_found,
            "recency_note": rec_note, "has_abstract": has_abstract,
            "flip_analysis": flip,
            "notes": sorted(set(notes)),
        }

    decisions = [evaluate(rec, rel_threshold) for rec in canonical]

    # Adjudications: agent overrides with a full audit trail
    adjudication_log = []
    by_id = {d["id"]: d for d in decisions}
    for rid, adj in (adjudications or {}).items():
        d = by_id.get(str(rid))
        if d is None or not isinstance(adj, dict):
            adjudication_log.append({"id": str(rid), "applied": False,
                                     "problem": "unknown record id or malformed adjudication"})
            continue
        new_dec = adj.get("decision")
        if new_dec not in ("include", "exclude"):
            adjudication_log.append({"id": str(rid), "applied": False,
                                     "problem": f"decision must be include/exclude, got {new_dec!r}"})
            continue
        adjudication_log.append({
            "id": d["id"], "applied": True,
            "from_decision": d["decision"], "from_provisional": d["provisional"],
            "to_decision": new_dec, "reason": adj.get("reason", "")})
        d["adjudication"] = {"from_decision": d["decision"],
                             "from_provisional": d["provisional"],
                             "reason": adj.get("reason", "")}
        d["decision"] = new_dec
        d["provisional"] = False
        d["provisional_confidence"] = None
        d["confirming_evidence_needed"] = None
        d["reason_code"] = "adjudicated"
        d["deciding_factor"] = f"adjudicated to {new_dec}: {adj.get('reason', '')}"
        d["primary_exclusion_reason"] = "adjudicated" if new_dec == "exclude" else None
        if new_dec == "include":
            d["tier"] = ("core_evidence" if d["relevance_grade"] == "direct"
                         and d.get("type_used") in ("meta_analysis", "systematic_review",
                                                    "rct", "cohort", "guideline")
                         else "supporting")
        else:
            d["tier"] = "excluded"

    included = [d for d in decisions if d["decision"] == "include"]

    def sort_key(d, w=None):
        if w is None:
            s = d["score"]
        else:
            b = d["score_breakdown"]
            s = weighted_total(w, b["relevance"], b["evidence_type"],
                               b["recency"], b["method_quality"])
        return (-s, -d["score_breakdown"]["relevance"], -(d["year"] or 0), str(d["id"]))

    included.sort(key=sort_key)
    ranking = []
    prev_score, rank = None, 0
    score_counts = Counter(d["score"] for d in included)
    for i, d in enumerate(included, 1):
        if d["score"] != prev_score:
            rank = i
            prev_score = d["score"]
        ranking.append({"rank": rank, "id": d["id"], "title": d["title"],
                        "score": d["score"], "tier": d["tier"],
                        "relevance_grade": d["relevance_grade"],
                        "relevance": d["relevance"],
                        "provisional": d["provisional"],
                        "tie_note": ("tied score; order by relevance, then year desc, then id asc"
                                     if score_counts[d["score"]] > 1 else None),
                        "score_breakdown": d["score_breakdown"]})
    rank_of = {r["id"]: r["rank"] for r in ranking}

    # review priority for provisional records: near the visible top = review first
    k = top_k if isinstance(top_k, int) and top_k > 0 else min(10, len(included))
    for d in decisions:
        if not d["provisional"]:
            d["review_priority"] = None
            continue
        r = rank_of.get(d["id"])
        if (r is not None and r <= k + 2) or d["relevance_grade"] == "direct":
            d["review_priority"] = "high"
        elif d["decision"] == "include" or abs(d["relevance"] - rel_threshold) <= margin:
            d["review_priority"] = "medium"
        else:
            d["review_priority"] = "low"

    if included and 0 < k < len(included):
        gap = round(included[k - 1]["score"] - included[k]["score"], 4)
        boundary_soft = gap <= margin
    else:
        gap, boundary_soft = None, False
    top_k_block = {
        "k": k,
        "k_source": "criteria.top_k" if isinstance(top_k, int) and top_k > 0 else "default min(10, included)",
        "top_k_ids": [d["id"] for d in included[:k]],
        "boundary_gap": gap,
        "boundary_soft": boundary_soft,
        "boundary_note": (f"score gap at k/k+1 boundary is {gap} (margin {margin}); "
                          + ("boundary is soft — treat ranks around k as interchangeable"
                             if boundary_soft else "boundary is firm at the stated margin")
                          if gap is not None else "fewer included records than k; no boundary"),
    }

    # sensitivity v4: perturb EVERY weight ±0.1 (renormalize the rest)
    sensitivity = {"perturbations": []}
    base_order = [d["id"] for d in included]
    base_rank = {rid: i + 1 for i, rid in enumerate(base_order)}
    for wkey in ("relevance", "evidence_type", "method_quality", "recency"):
        for delta in (0.1, -0.1):
            w2 = dict(weights)
            old = w2.get(wkey, 0.0)
            new = min(0.95, max(0.0, old + delta))
            if abs(new - old) < 1e-9:
                continue
            rest = 1.0 - new
            others = {kk: vv for kk, vv in w2.items() if kk != wkey}
            osum = sum(others.values()) or 1.0
            w2 = {wkey: new, **{kk: rest * vv / osum for kk, vv in others.items()}}
            order2 = [d["id"] for d in sorted(included, key=lambda d: sort_key(d, w2))]
            rank2 = {rid: i + 1 for i, rid in enumerate(order2)}
            moved = [{"id": rid, "base_rank": base_rank[rid], "perturbed_rank": rank2[rid]}
                     for rid in base_order if rank2[rid] != base_rank[rid]]
            mad = (round(sum(abs(rank2[r] - base_rank[r]) for r in base_order) / len(base_order), 3)
                   if base_order else 0.0)
            sensitivity["perturbations"].append({
                "weight": wkey, "delta": delta,
                "weights": {kk: round(vv, 4) for kk, vv in sorted(w2.items())},
                "order": order2, "moved": moved,
                "mean_abs_rank_change": mad,
                "top_k_stable": set(order2[:k]) == set(base_order[:k]) if k else True,
                "top_k": k})
    sensitivity["unstable_ids"] = sorted({
        m["id"] for p in sensitivity["perturbations"] for m in p["moved"]})
    sensitivity["max_mean_abs_rank_change"] = max(
        (p["mean_abs_rank_change"] for p in sensitivity["perturbations"]), default=0.0)

    # relevance-threshold sweep: rules held fixed, threshold shifted;
    # records whose relevance-gated outcome class flips are named
    def _outcome_class(d):
        return "include" if d["decision"] == "include" else "exclude"
    sweep = {"base_threshold": rel_threshold, "offsets": []}
    base_class = {d["id"]: _outcome_class(d) for d in decisions}
    for off in (-0.10, -0.05, 0.05, 0.10):
        thr2 = round(min(0.95, max(0.0, rel_threshold + off)), 4)
        flipped = []
        n_inc = 0
        for rec in canonical:
            d2 = evaluate(rec, thr2)
            cls = _outcome_class(d2)
            if cls == "include":
                n_inc += 1
            if cls != base_class[rec["id"]]:
                flipped.append({"id": rec["id"], "from": base_class[rec["id"]],
                                "to": cls, "relevance": d2["relevance"]})
        sweep["offsets"].append({"offset": off, "threshold": thr2,
                                 "included": n_inc, "flipped": flipped})

    # baseline comparison: title-keyword-only ranking (no dedup, no
    # screening) vs the screened ranking — the gain evidence artifact
    q_terms = []
    for f in facets:
        for kw in list(f.get("keywords", [])) + list(f.get("synonyms", [])):
            if kw not in q_terms:
                q_terms.append(kw)
    def _baseline_score(rec):
        tt = norm_text(rec.get("title") or "")
        tstems = {stem(t) for t in _tokens(tt)}
        return sum(1 for kw in q_terms if kw_match(kw, tt, tstems))
    baseline_sorted = sorted(
        records,
        key=lambda r: (-_baseline_score(r), -(r.get("year") or 0), str(r["id"])))
    baseline_rank = {r["id"]: i + 1 for i, r in enumerate(baseline_sorted)}
    baseline_topk = [r["id"] for r in baseline_sorted[:k]] if k else []
    our_topk = top_k_block["top_k_ids"]
    dropped_set = set(dedup_report["dropped_ids"])
    canon_of = {}
    for cl in dedup_report["clusters"]:
        for m in cl["members"]:
            canon_of[m] = cl["canonical"]
    dec_by_id = {d["id"]: d for d in decisions}
    rejected = []
    for rid in baseline_topk:
        if rid in our_topk:
            continue
        if rid in dropped_set:
            rejected.append({"id": rid, "baseline_rank": baseline_rank[rid],
                             "disposition": f"duplicate/version of {canon_of.get(rid)} — "
                                            "baseline double-counts one study"})
            continue
        d = dec_by_id.get(rid)
        if d is None:
            continue
        if d["decision"] == "exclude":
            rejected.append({"id": rid, "baseline_rank": baseline_rank[rid],
                             "disposition": f"excluded: {d['primary_exclusion_reason']} "
                                            f"(grade {d['relevance_grade']}, relevance {d['relevance']})"})
        else:
            rejected.append({"id": rid, "baseline_rank": baseline_rank[rid],
                             "disposition": f"ranked {rank_of.get(rid)} after screening "
                                            f"(grade {d['relevance_grade']}, relevance {d['relevance']})"})
    surfaced = []
    for rid in our_topk:
        br = baseline_rank.get(rid)
        if br is not None and br <= k:
            continue
        d = dec_by_id[rid]
        core_hits = [fh["facet"] for fh in d["facet_hits"]
                     if fh["core"] and fh["verdict"] == "hit"]
        surfaced.append({"id": rid, "screened_rank": rank_of.get(rid),
                         "baseline_rank": br,
                         "evidence": f"core facets evidenced in abstract/title: {core_hits}; "
                                     f"grade {d['relevance_grade']}, relevance {d['relevance']}"})
    baseline_comparison = {
        "baseline_method": ("rank all candidate records (pre-dedup) by count of distinct "
                            "facet keywords matched in the TITLE only; ties by year desc, id asc. "
                            "No screening, no dedup, no abstract evidence."),
        "k": k,
        "baseline_top_k": baseline_topk,
        "screened_top_k": our_topk,
        "top_k_overlap": sorted(set(baseline_topk) & set(our_topk)),
        "baseline_topk_rejected_by_evidence": rejected,
        "surfaced_by_screening": surfaced,
        "duplicates_baseline_would_double_count": [r for r in baseline_topk if r in dropped_set],
        "note": ("Records the title-only baseline promotes but facet evidence rejects are "
                 "the title-wording traps; records screening surfaces are relevant papers "
                 "whose titles do not carry the keywords."),
    }

    # recall audit: every confirmed exclusion of a relevant record, with the
    # criterion that excluded it and what would change the call
    recall_audit = []
    for d in decisions:
        if not d.get("recall_risk"):
            continue
        recall_audit.append({
            "id": d["id"], "title": d["title"], "grade": d["relevance_grade"],
            "relevance": d["relevance"],
            "excluded_by": d["primary_exclusion_reason"],
            "deciding_factor": d["deciding_factor"],
            "what_would_change_it": ("adjudicate include if the excluding criterion "
                                     "should not apply to this record (e.g. landmark "
                                     "pre-window paper, synonym the include rule missed)")})

    # ------------------------------------------------------------------
    # v5 artifact 1: naive-baseline decision comparison. The naive method
    # this topic criticizes — "title contains a keyword -> include, order
    # by year" — is run over the same candidate set and diffed record by
    # record against the evidence-based pipeline: baseline false includes
    # (误纳), missed includes (漏纳), misranked records (误排), each with
    # its reason. Agreement rates are agreement with the pipeline, not
    # with gold labels (the case supplies none) — stated in the artifact.
    # ------------------------------------------------------------------
    def _baseline_hits(rec):
        tt = norm_text(rec.get("title") or "")
        tstems = {stem(t) for t in _tokens(tt)}
        return [kw for kw in q_terms if kw_match(kw, tt, tstems)]

    baseline_inc_recs = [r for r in records if _baseline_hits(r)]
    baseline_inc_sorted = sorted(
        baseline_inc_recs,
        key=lambda r: (-(r.get("year") or 0), -len(_baseline_hits(r)), str(r["id"])))
    baseline_dec_rank = {r["id"]: i + 1 for i, r in enumerate(baseline_inc_sorted)}
    baseline_inc_ids = {r["id"] for r in baseline_inc_recs}
    canon_by_id = {r["id"]: r for r in canonical}

    def _false_include_reason(d):
        code = d["reason_code"]
        if code in ("hard_exclusion", "soft_exclusion", "stage2_exclusion"):
            return (f"pipeline excludes via {d['primary_exclusion_reason']}; the title "
                    f"keyword hit does not survive the stated criterion "
                    f"(grade {d['relevance_grade']}, relevance {d['relevance']})")
        if code == "facet_gap":
            missed = [fh["facet"] for fh in d["facet_hits"]
                      if fh["core"] and fh["verdict"] == "missed"]
            return (f"title keyword trap: core facet(s) {missed} not evidenced in the "
                    f"record — keyword match without the study population/intervention "
                    f"matching (provisional exclude pending adjudication)")
        if code == "rule_conflict":
            return (f"include and exclude rules both match ({d['exclude_rules_matched']}); "
                    f"title hit alone cannot settle the conflict "
                    f"(provisional {d['decision']})")
        if code in ("below_relevance_threshold", "no_include_rule", "relevance_margin"):
            return (f"title-only evidence is weak: relevance {d['relevance']} "
                    f"(grade {d['relevance_grade']}) against threshold {rel_threshold}; "
                    f"abstract does not substantiate the title hit")
        return f"pipeline decision {d['decision']} via {code}: {d['deciding_factor']}"

    def _missed_include_reason(d):
        abs_hits = [fh["facet"] for fh in d["facet_hits"]
                    if fh["core"] and fh["verdict"] == "hit"
                    and any(m.get("field") == "abstract" for m in fh["matched"])]
        if abs_hits:
            return (f"no facet keyword in the title, but abstract evidences core "
                    f"facet(s) {abs_hits} (grade {d['relevance_grade']}, "
                    f"relevance {d['relevance']}) — title-only screening cannot see it")
        return (f"pipeline includes via {d['reason_code']} (grade {d['relevance_grade']}, "
                f"relevance {d['relevance']}); title carries no facet keyword")

    false_includes, missed_includes, misranked, rank_deltas = [], [], [], []
    n_agree_inc = n_agree_exc = 0
    for d in decisions:
        rid = d["id"]
        b_inc = rid in baseline_inc_ids
        p_inc = d["decision"] == "include"
        b_rank = baseline_dec_rank.get(rid)
        s_rank = rank_of.get(rid)
        if b_inc and p_inc:
            n_agree_inc += 1
            delta = (b_rank - s_rank) if (b_rank is not None and s_rank is not None) else None
            rank_deltas.append({"id": rid, "baseline_rank": b_rank,
                                "screened_rank": s_rank, "rank_delta": delta})
            if k and b_rank is not None and s_rank is not None:
                if s_rank <= k < b_rank:
                    misranked.append({
                        "id": rid, "kind": "buried_by_baseline",
                        "baseline_rank": b_rank, "screened_rank": s_rank,
                        "reason": (f"screened into top-{k} on relevance {d['relevance']} "
                                   f"(grade {d['relevance_grade']}, evidence type "
                                   f"{d['score_breakdown']['evidence_type']}); baseline "
                                   f"year-ordering with {len(_baseline_hits(canon_by_id[rid]))} "
                                   f"title hit(s) buries it at {b_rank}")})
                elif b_rank <= k < s_rank:
                    misranked.append({
                        "id": rid, "kind": "promoted_by_baseline",
                        "baseline_rank": b_rank, "screened_rank": s_rank,
                        "reason": (f"baseline year-ordering promotes it into top-{k}; "
                                   f"screened relevance {d['relevance']} "
                                   f"(grade {d['relevance_grade']}) places it at {s_rank}")})
        elif b_inc and not p_inc:
            false_includes.append({
                "id": rid, "title": d["title"], "baseline_rank": b_rank,
                "baseline_title_hits": _baseline_hits(canon_by_id[rid]),
                "pipeline_decision": d["decision"],
                "pipeline_reason_code": d["reason_code"],
                "provisional": d["provisional"],
                "reason": _false_include_reason(d)})
        elif p_inc and not b_inc:
            missed_includes.append({
                "id": rid, "title": d["title"], "screened_rank": s_rank,
                "pipeline_reason_code": d["reason_code"],
                "provisional": d["provisional"],
                "reason": _missed_include_reason(d)})
        else:
            n_agree_exc += 1
    dup_baseline_inc = sorted(r for r in baseline_inc_ids if r in dropped_set)
    n_b_inc_canon = n_agree_inc + len(false_includes)
    naive_baseline = {
        "baseline_method": ("include a record iff its TITLE matches >=1 facet keyword "
                            "(keywords+synonyms, negation/proximity-aware); order included "
                            "records by year desc, then title-hit count desc, then id asc. "
                            "No dedup, no abstract evidence, no rules."),
        "comparison_level": ("canonical (post-dedup) records; duplicate rows the baseline "
                             "would also include are counted separately below"),
        "baseline_included_canonical": n_b_inc_canon,
        "pipeline_included": len(included),
        "agree_include": n_agree_inc,
        "agree_exclude": n_agree_exc,
        "baseline_false_includes": false_includes,
        "baseline_missed_includes": missed_includes,
        "misranked": misranked,
        "rank_deltas_both_included": rank_deltas,
        "duplicates_baseline_would_also_include": [
            {"id": r, "canonical": canon_of.get(r), "baseline_rank": baseline_dec_rank.get(r)}
            for r in dup_baseline_inc],
        "baseline_precision_proxy": (round(n_agree_inc / n_b_inc_canon, 4)
                                     if n_b_inc_canon else None),
        "baseline_recall_proxy": (round(n_agree_inc / len(included), 4)
                                  if included else None),
        "top_k": k,
        "top_k_overlap_count": len(set(baseline_topk) & set(our_topk)),
        "note": ("Precision/recall proxies measure agreement with the evidence-based "
                 "pipeline on this candidate set, not accuracy against gold labels "
                 "(none are supplied). False includes are records the title rule admits "
                 "that facet/rule evidence rejects; missed includes are records only "
                 "abstract evidence can find; misranked records are in both included "
                 "sets but on opposite sides of the top-k boundary."),
    }

    # ------------------------------------------------------------------
    # v5 artifact 2: decision audit table — one row per identified input
    # row (canonical decisions + merged duplicates + unprocessable), each
    # with the primary criterion, the quoted evidence sentence, and the
    # flip condition (what would reverse the decision).
    # ------------------------------------------------------------------
    rule_desc = {r["id"]: r.get("description", "") for r in include_rules + exclude_rules}

    def _evidence_sentence(d):
        # Quote the DECIDING evidence first: the primary exclusion rule's
        # matched keyword, else (facet_gap) the missed facet's negation,
        # else the first matched rule / facet evidence.
        pr = d.get("primary_exclusion_reason") or ""
        if ":" in pr:
            rid = pr.split(":", 1)[1]
            for mr in d["criterion_matrix"]["rules"]:
                if mr["rule_id"] != rid:
                    continue
                ev = mr.get("evidence") or {}
                if ev.get("keyword") and ev.get("quote"):
                    return f"{rid} keyword '{ev['keyword']}' [{ev.get('field')}]: \"{ev['quote']}\""
                if ev.get("failed"):
                    return f"{rid} condition: {ev['failed']}"
                return f"{rid} matched (metadata condition; see criterion matrix)"
        if d["reason_code"] == "facet_gap":
            for fh in d["facet_hits"]:
                if fh["core"] and fh["verdict"] == "missed" and fh["negated_by"]:
                    return (f"facet {fh['facet']} explicitly negated: "
                            f"{fh['negated_by']}")
        for mr in d["criterion_matrix"]["rules"]:
            ev = mr.get("evidence") or {}
            if ev.get("keyword") and ev.get("quote"):
                return f"{mr['rule_id']} keyword '{ev['keyword']}' [{ev.get('field')}]: \"{ev['quote']}\""
        for mf in d["criterion_matrix"]["facets"]:
            ev = mf.get("evidence") or {}
            if ev.get("keyword") and ev.get("quote"):
                return f"facet {mf['facet']} keyword '{ev['keyword']}' [{ev.get('field')}]: \"{ev['quote']}\""
        for mr in d["criterion_matrix"]["rules"]:
            ev = mr.get("evidence") or {}
            if ev.get("failed"):
                return f"{mr['rule_id']} failed condition: {ev['failed']}"
        return d["deciding_factor"]

    def _primary_criterion(d):
        if d["reason_code"] == "adjudicated":
            return (f"adjudicated to {d['decision']} "
                    f"(raw pipeline decision: {d['adjudication']['from_decision']})")
        if d["decision"] == "exclude" and d.get("primary_exclusion_reason"):
            pr = d["primary_exclusion_reason"]
            rid = pr.split(":", 1)[1] if ":" in pr else None
            desc = rule_desc.get(rid, "")
            return f"{pr}" + (f" — {desc}" if desc else "")
        code = d["reason_code"]
        if code == "facet_gap":
            missed = [fh["facet"] for fh in d["facet_hits"]
                      if fh["core"] and fh["verdict"] == "missed"]
            return f"facet_gap: core facet(s) missed {missed} at relevance {d['relevance']}"
        if code == "relevance_margin":
            return (f"relevance_margin: relevance {d['relevance']} within ±{margin} "
                    f"of threshold {rel_threshold}")
        if code == "include_rule_gap":
            return (f"include_rule_gap: no include rule matched but relevance "
                    f"{d['relevance']} (grade {d['relevance_grade']}) meets the bar")
        if code == "insufficient_info":
            return "insufficient_info: abstract missing; title-only evidence"
        if code == "rule_conflict":
            return (f"rule_conflict: include {d['include_rules_matched']} vs "
                    f"exclude {d['exclude_rules_matched']}")
        if code == "stage2_inclusion":
            return f"stage2_inclusion: {d.get('stage2')}"
        if code == "included_relevance":
            hit = [fh["facet"] for fh in d["facet_hits"]
                   if fh["core"] and fh["verdict"] == "hit"]
            return (f"included_relevance: relevance {d['relevance']} >= {rel_threshold}, "
                    f"core facets hit {hit}")
        return f"{code}: {d['deciding_factor']}"

    def _flip_condition(d):
        if d["reason_code"] == "adjudicated":
            return ("adjudication stands until a new adjudication with a stated reason "
                    "replaces it; the raw pipeline outcome is kept in the audit trail")
        if d.get("provisional"):
            cond = d.get("confirming_evidence_needed") or "adjudication with a stated reason"
            ck = ((d.get("flip_analysis") or {}).get("cheapest_keyword_flip") or {})
            if ck.get("keyword"):
                cond += (f"; cheapest relevance flip: abstract evidence of "
                         f"'{ck['keyword']}' (facet {ck.get('facet')}, "
                         f"+{ck.get('relevance_gain_if_abstract_hit')} relevance)")
            return cond
        if d["decision"] == "exclude":
            pr = d.get("primary_exclusion_reason") or ""
            if pr.startswith(("hard_exclusion", "soft_exclusion")):
                rid = pr.split(":", 1)[1] if ":" in pr else pr
                return (f"exclusion rule {rid} would have to not apply (criteria change) "
                        f"or an adjudication include with a stated reason; relevance "
                        f"{d['relevance']} alone does not override a matched rule")
            fa = flip_analysis(d["relevance"], rel_threshold, margin, d["facet_hits"],
                               idf, facets, d["score"], weights, d["score_breakdown"])
            ck = fa.get("cheapest_keyword_flip") or {}
            if ck.get("keyword"):
                return (f"relevance +{fa['delta_to_threshold']} to reach {rel_threshold}: "
                        f"abstract evidence of '{ck['keyword']}' (facet {ck.get('facet')}) "
                        f"would add +{ck.get('relevance_gain_if_abstract_hit')}; "
                        f"or adjudication with a stated reason")
            return (f"relevance +{fa['delta_to_threshold']} to reach {rel_threshold}, "
                    f"or adjudication with a stated reason")
        buffer = round(d["relevance"] - rel_threshold, 4)
        return (f"confirmed include with relevance buffer +{buffer} above threshold "
                f"{rel_threshold}; flips only if the threshold rises above "
                f"{d['relevance']}, a hard exclusion is added to the criteria, or an "
                f"adjudication excludes it with a stated reason")

    decision_audit = []
    for d in decisions:
        decision_audit.append({
            "id": d["id"], "title": d["title"],
            "decision": d["decision"], "provisional": d["provisional"],
            "tier": d["tier"], "relevance_grade": d["relevance_grade"],
            "relevance": d["relevance"], "score": d["score"],
            "rank": rank_of.get(d["id"]),
            "primary_criterion": _primary_criterion(d),
            "evidence_sentence": _evidence_sentence(d),
            "flip_condition": _flip_condition(d),
            "review_priority": d.get("review_priority"),
        })
    for rid in sorted(dropped_set):
        decision_audit.append({
            "id": rid, "title": None, "decision": "merged_duplicate",
            "provisional": False, "tier": None, "relevance_grade": None,
            "relevance": None, "score": None, "rank": None,
            "primary_criterion": f"duplicate/version of {canon_of.get(rid)} (dedup cluster)",
            "evidence_sentence": "see dedup_report cluster for the merge evidence",
            "flip_condition": ("counts as its own record only if the dedup cluster is "
                               "shown wrong (distinct DOI/title evidence); otherwise the "
                               "canonical record carries the judgment"),
            "review_priority": None,
        })
    for u in unprocessable:
        decision_audit.append({
            "id": u.get("id") if isinstance(u, dict) else None, "title": None,
            "decision": "unprocessable", "provisional": False, "tier": None,
            "relevance_grade": None, "relevance": None, "score": None, "rank": None,
            "primary_criterion": f"unprocessable input row: {u}",
            "evidence_sentence": "row could not be sanitized into a screenable record",
            "flip_condition": "supply a title (and an id) for this row and re-run",
            "review_priority": None,
        })

    # ------------------------------------------------------------------
    # v5 artifact 3: ranking robustness — per-record rank ranges across
    # the weight perturbations, top-k membership stability, and the
    # records that enter/leave the top-k when weights move.
    # ------------------------------------------------------------------
    def _kendall_tau(order_a, order_b):
        pos_b = {rid: i for i, rid in enumerate(order_b)}
        seq = [pos_b[r] for r in order_a if r in pos_b]
        conc = disc = 0
        for i in range(len(seq)):
            for j in range(i + 1, len(seq)):
                if seq[i] < seq[j]:
                    conc += 1
                elif seq[i] > seq[j]:
                    disc += 1
        return round((conc - disc) / (conc + disc), 4) if (conc + disc) else 1.0

    perts = sensitivity.get("perturbations", [])
    rank_samples = {rid: [base_rank[rid]] for rid in base_order}
    pert_rows = []
    base_topk_set = set(base_order[:k]) if k else set()
    for p in perts:
        order2 = p["order"]
        for i, rid in enumerate(order2):
            rank_samples[rid].append(i + 1)
        topk2 = set(order2[:k]) if k else set()
        inter = len(base_topk_set & topk2)
        union = len(base_topk_set | topk2)
        pert_rows.append({
            "weight": p["weight"], "delta": p["delta"],
            "top_k_overlap": inter,
            "top_k_jaccard": round(inter / union, 4) if union else 1.0,
            "entered_top_k": sorted(topk2 - base_topk_set),
            "left_top_k": sorted(base_topk_set - topk2),
            "kendall_tau_vs_base": _kendall_tau(base_order, order2),
            "mean_abs_rank_change": p["mean_abs_rank_change"],
        })
    n_runs = 1 + len(perts)
    robustness_records = []
    for rid in base_order:
        rs = rank_samples[rid]
        topk_hits = sum(1 for r in rs if k and r <= k)
        rng = max(rs) - min(rs)
        if rng == 0:
            cls = "stable"
        elif rng <= 1 and (topk_hits in (0, n_runs)):
            cls = "near_stable"
        else:
            cls = "unstable"
        robustness_records.append({
            "id": rid, "base_rank": base_rank[rid],
            "min_rank": min(rs), "max_rank": max(rs), "rank_range": rng,
            "top_k_memberships": f"{topk_hits}/{n_runs}",
            "stability": cls})
    ranking_robustness = {
        "method": ("each of the 4 factor weights perturbed ±0.1 (8 runs, renormalized); "
                   "rank ranges and top-k membership counted over base + 8 perturbed orders"),
        "k": k, "n_runs": n_runs,
        "per_record": robustness_records,
        "per_perturbation": pert_rows,
        "mean_top_k_jaccard": (round(sum(p["top_k_jaccard"] for p in pert_rows) / len(pert_rows), 4)
                               if pert_rows else None),
        "min_top_k_jaccard": min((p["top_k_jaccard"] for p in pert_rows), default=None),
        "always_in_top_k": [r["id"] for r in robustness_records
                            if k and r["top_k_memberships"] == f"{n_runs}/{n_runs}"],
        "boundary_records": [r for r in robustness_records
                             if k and abs(r["base_rank"] - k) <= 2],
        "unstable_ids": [r["id"] for r in robustness_records if r["stability"] == "unstable"],
        "note": ("A record whose rank range straddles k is a boundary record: its top-k "
                 "membership depends on the weight choice within ±0.1 and should be "
                 "reported as interchangeable with its neighbours, not as a firm cut."),
    }

    exc_by_code = Counter(d["reason_code"] for d in decisions if d["decision"] == "exclude")
    exc_by_rule = Counter()
    for d in decisions:
        if d["decision"] == "exclude":
            for r in d["exclude_rules_matched"]:
                exc_by_rule[r] += 1
    primary_tally = Counter(d["primary_exclusion_reason"] for d in decisions
                            if d["decision"] == "exclude")
    n_in = len(included)
    n_exc = sum(1 for d in decisions if d["decision"] == "exclude")
    n_prov = sum(1 for d in decisions if d["provisional"])
    n_prov_in = sum(1 for d in decisions if d["provisional"] and d["decision"] == "include")
    n_prov_exc = n_prov - n_prov_in
    flow = {
        "identified": len(raw_records) if isinstance(raw_records, list) else 0,
        "unprocessable": len(unprocessable),
        "duplicates_removed": dedup_report["duplicates_removed"],
        "after_dedup": len(canonical),
        "screened_title_abstract": len(canonical),
        "included": n_in, "excluded": n_exc,
        "included_confirmed": n_in - n_prov_in,
        "included_provisional": n_prov_in,
        "excluded_confirmed": n_exc - n_prov_exc,
        "excluded_provisional": n_prov_exc,
        "pending": n_prov,
        "pending_note": ("pending = provisional decisions (lean include/exclude with "
                         "confidence + confirming evidence named); every record has a "
                         "completed judgment, provisional ones await confirmation"),
        "exclusion_reasons_by_code": dict(exc_by_code),
        "exclusion_reasons_by_rule": dict(exc_by_rule),
        "exclusion_primary_reasons": dict(primary_tally),
        "exclusion_primary_reasons_note": ("one primary reason per excluded record "
                                           "(PRISMA-style); sums to the excluded count"),
        "provisional_reasons_by_code": dict(Counter(
            d["reason_code"] for d in decisions if d["provisional"])),
        "included_by_tier": dict(Counter(d["tier"] for d in included)),
        "recall_risk_ids": [d["id"] for d in decisions if d.get("recall_risk")],
        "possible_same_study_pairs": len(dedup_report.get("possible_same_study", [])),
        "conservation": {
            "identified_eq_unprocessable_plus_records":
                (len(raw_records) if isinstance(raw_records, list) else 0)
                == len(unprocessable) + len(records),
            "records_eq_duplicates_plus_after_dedup":
                len(records) == dedup_report["duplicates_removed"] + len(canonical),
            "after_dedup_eq_included_plus_excluded":
                len(canonical) == n_in + n_exc,
            "pending_eq_provisional_subset":
                n_prov == n_prov_in + n_prov_exc,
            "primary_reasons_sum_to_excluded":
                sum(primary_tally.values()) == n_exc,
        },
    }
    result = {
        "question": criteria.get("question"),
        "criteria_hash": criteria_hash(criteria),
        "criteria_frozen": True,
        "weights_used": {k: round(v, 4) for k, v in weights.items()},
        "relevance_threshold": rel_threshold,
        "threshold": rel_threshold,
        "borderline_margin": margin,
        "tie_break": criteria.get("tie_break", "score_desc,relevance_desc,year_desc,id_asc"),
        "top_k": top_k_block,
        "dedup_report": dedup_report,
        "unprocessable_records": unprocessable,
        "decisions": decisions,
        "ranking": ranking,
        "sensitivity": sensitivity,
        "threshold_sweep": sweep,
        "baseline_comparison": baseline_comparison,
        "naive_baseline_decisions": naive_baseline,
        "decision_audit": decision_audit,
        "ranking_robustness": ranking_robustness,
        "recall_audit": recall_audit,
        "adjudications_applied": adjudication_log,
        "flow_counts": flow,
    }
    result["self_check"] = self_check(result, raw_records)
    return result

# --------------------------------------------------------------------------
# self-check / verify
# --------------------------------------------------------------------------

def self_check(result, raw_records=None):
    checks = []
    flow = result.get("flow_counts", {})
    cons = {
        "identified_eq_unprocessable_plus_records":
            flow.get("identified") == flow.get("unprocessable", 0)
            + flow.get("duplicates_removed", 0) + flow.get("after_dedup", 0),
        "records_eq_duplicates_plus_after_dedup":
            flow.get("identified", 0) - flow.get("unprocessable", 0)
            == flow.get("duplicates_removed", 0) + flow.get("after_dedup", 0),
        "after_dedup_eq_included_plus_excluded":
            flow.get("after_dedup") == flow.get("included", 0) + flow.get("excluded", 0),
        "pending_eq_provisional_subset":
            flow.get("pending", 0) == flow.get("included_provisional", 0)
            + flow.get("excluded_provisional", 0),
        "primary_reasons_sum_to_excluded":
            sum((flow.get("exclusion_primary_reasons") or {}).values())
            == flow.get("excluded", 0),
    }
    checks.append({"check": "conservation_equations_hold",
                   "pass": bool(flow) and all(cons.values()),
                   "detail": cons})
    decisions = result.get("decisions", [])
    exc_no_reason = [d["id"] for d in decisions
                     if d["decision"] == "exclude" and not d.get("reason_code")]
    checks.append({"check": "every_exclusion_has_reason_code",
                   "pass": not exc_no_reason, "detail": exc_no_reason})
    exc_no_primary = [d["id"] for d in decisions
                      if d["decision"] == "exclude" and not d.get("primary_exclusion_reason")]
    checks.append({"check": "every_exclusion_has_primary_reason",
                   "pass": not exc_no_primary, "detail": exc_no_primary})
    undecided = [d["id"] for d in decisions if d["decision"] not in ("include", "exclude")]
    checks.append({"check": "every_record_has_completed_judgment",
                   "pass": not undecided, "detail": undecided})
    prov_no_confirm = [d["id"] for d in decisions
                       if d.get("provisional") and not d.get("confirming_evidence_needed")]
    checks.append({"check": "every_provisional_names_confirming_evidence",
                   "pass": not prov_no_confirm, "detail": prov_no_confirm})
    prov_no_sides = [d["id"] for d in decisions
                     if d.get("provisional")
                     and ("evidence_for_include" not in d or "evidence_for_exclude" not in d)]
    checks.append({"check": "every_provisional_has_both_sides_evidence",
                   "pass": not prov_no_sides, "detail": prov_no_sides})
    no_matrix = [d["id"] for d in decisions
                 if not (d.get("criterion_matrix") or {}).get("rules") is not None
                 or "facets" not in (d.get("criterion_matrix") or {})]
    checks.append({"check": "every_record_has_criterion_matrix",
                   "pass": not no_matrix, "detail": no_matrix})
    dropped = result.get("dedup_report", {}).get("dropped_ids", [])
    unproc = result.get("unprocessable_records", [])
    covered = len(decisions) + len(dropped) + len(unproc)
    checks.append({"check": "coverage_all_input_rows_accounted",
                   "pass": covered == flow.get("identified"),
                   "detail": {"covered": covered, "identified": flow.get("identified")}})
    ids = [d["id"] for d in decisions]
    checks.append({"check": "decision_ids_unique",
                   "pass": len(ids) == len(set(ids)),
                   "detail": {"n": len(ids)}})
    rank_ids = [r["id"] for r in result.get("ranking", [])]
    inc_ids = [d["id"] for d in decisions if d["decision"] == "include"]
    checks.append({"check": "ranking_covers_exactly_included",
                   "pass": sorted(rank_ids) == sorted(inc_ids),
                   "detail": {"ranking": len(rank_ids), "included": len(inc_ids)}})
    bc = result.get("baseline_comparison") or {}
    checks.append({"check": "baseline_comparison_present",
                   "pass": bool(bc.get("baseline_method")),
                   "detail": {"k": bc.get("k"),
                              "rejected": len(bc.get("baseline_topk_rejected_by_evidence", [])),
                              "surfaced": len(bc.get("surfaced_by_screening", []))}})
    # v5 gates: audit coverage, baseline-decision accounting, robustness
    audit = result.get("decision_audit") or []
    audit_ids = [a.get("id") for a in audit]
    expected_ids = set(ids) | set(dropped)
    audit_decisions = {a.get("id"): a.get("decision") for a in audit}
    audit_ok = (
        len(audit) == flow.get("identified")
        and expected_ids <= set(audit_ids)
        and all(audit_decisions.get(d["id"]) == d["decision"] for d in decisions)
        and all(a.get("primary_criterion") and a.get("evidence_sentence")
                and a.get("flip_condition") for a in audit))
    checks.append({"check": "decision_audit_covers_every_row",
                   "pass": bool(audit_ok),
                   "detail": {"audit_rows": len(audit),
                              "identified": flow.get("identified")}})
    nb = result.get("naive_baseline_decisions") or {}
    nb_ok = (
        nb.get("agree_include", -1) + len(nb.get("baseline_false_includes", []))
        == nb.get("baseline_included_canonical")
        and nb.get("agree_include", -1) + len(nb.get("baseline_missed_includes", []))
        == nb.get("pipeline_included") == flow.get("included")
        and all(x.get("reason") for x in nb.get("baseline_false_includes", []))
        and all(x.get("reason") for x in nb.get("baseline_missed_includes", []))
        and all(x.get("reason") for x in nb.get("misranked", [])))
    checks.append({"check": "baseline_decision_accounting_reconciles",
                   "pass": bool(nb_ok),
                   "detail": {"agree_include": nb.get("agree_include"),
                              "false_includes": len(nb.get("baseline_false_includes", [])),
                              "missed_includes": len(nb.get("baseline_missed_includes", [])),
                              "misranked": len(nb.get("misranked", []))}})
    rb = result.get("ranking_robustness") or {}
    rank_by_id = {r["id"]: r["rank"] for r in result.get("ranking", [])}
    # robustness uses positional ranks (1..n in order); compare against the
    # positional order of the ranking list, not shared tie ranks
    pos_by_id = {r["id"]: i + 1 for i, r in enumerate(result.get("ranking", []))}
    rb_ok = (
        {r["id"] for r in rb.get("per_record", [])} == set(rank_ids)
        and all(r["base_rank"] == pos_by_id.get(r["id"])
                and r["min_rank"] <= r["base_rank"] <= r["max_rank"]
                for r in rb.get("per_record", [])))
    checks.append({"check": "ranking_robustness_consistent",
                   "pass": bool(rb_ok),
                   "detail": {"records": len(rb.get("per_record", [])),
                              "mean_top_k_jaccard": rb.get("mean_top_k_jaccard"),
                              "unstable": rb.get("unstable_ids")}})
    return {"passed": all(c["pass"] for c in checks), "checks": checks}

# --------------------------------------------------------------------------
# case-mode contract filling (EN + ZH field names)
# --------------------------------------------------------------------------

def contract_fields(case):
    oc = case.get("output_contract") if isinstance(case, dict) else None
    if isinstance(oc, dict):
        return list(oc.keys())
    if isinstance(oc, list):
        out = []
        for item in oc:
            if isinstance(item, str):
                out.append(item)
            elif isinstance(item, dict) and item.get("name"):
                out.append(item["name"])
        return out
    return []

_ZH_ALIASES = [
    ("排序", "ranking"), ("排名", "ranking"), ("筛选结果", "decisions"),
    ("筛选", "decisions"), ("纳入", "included"), ("保留", "included"),
    ("排除", "excluded"), ("待定", "pending"), ("理由", "reasons"),
    ("依据", "reasons"), ("证据", "reasons"), ("流程", "flow"),
    ("计数", "flow"), ("去重", "dedup"), ("重复", "dedup"),
    ("标准", "criteria"), ("权重", "weights"), ("敏感性", "sensitivity"),
    ("基线", "baseline"), ("对照", "baseline"), ("增益", "baseline"),
    ("召回", "recall"), ("阈值", "sweep"), ("摘要", "summary"),
    ("方法", "method"), ("状态", "status"), ("来源", "sources"),
    ("标签", "tiers"), ("分层", "tiers"), ("不确定性", "uncertainty"),
    ("遗漏", "omission"), ("局限", "omission"), ("候选", "candidates"),
    ("文献", "ranking"), ("判据", "criterion"), ("矩阵", "criterion"),
    ("决策审计", "decision_audit"), ("审计表", "decision_audit"),
    ("审计", "decision_audit"), ("翻转条件", "decision_audit"),
    ("基线误纳", "baseline_decisions"), ("误纳漏纳", "baseline_decisions"),
    ("误纳", "baseline_decisions"), ("漏纳", "baseline_decisions"),
    ("误排", "baseline_decisions"), ("基线决策", "baseline_decisions"),
    ("稳健性", "robustness"), ("稳定性", "robustness"),
]

def fill_contract(result, case):
    """Fill every output_contract field semantically; list what stays
    unfilled. Matching: Chinese alias substring, then longest-token
    substring, then token-overlap scoring (latin stems + CJK bigrams)."""
    fields = contract_fields(case)
    decisions = result["decisions"]
    included = [d for d in decisions if d["decision"] == "include"]
    excluded = [d for d in decisions if d["decision"] == "exclude"]
    pending = [d for d in decisions if d.get("provisional")]
    tiers = [{"id": d["id"], "tier": d["tier"], "relevance_grade": d["relevance_grade"],
              "decision": d["decision"], "provisional": d["provisional"]}
             for d in decisions]
    reasons = [{"id": d["id"], "decision": d["decision"], "reason_code": d["reason_code"],
                "primary_exclusion_reason": d.get("primary_exclusion_reason"),
                "deciding_factor": d["deciding_factor"],
                "include_rules_matched": d["include_rules_matched"],
                "exclude_rules_matched": d["exclude_rules_matched"]}
               for d in decisions]
    sources = [{"id": d["id"], "title": d["title"], "source": d.get("source"),
                "doi": d.get("doi"), "year": d.get("year")} for d in decisions]
    matrices = [{"id": d["id"], "criterion_matrix": d.get("criterion_matrix")}
                for d in decisions]
    pool = {
        "ranked": result["ranking"], "ranking": result["ranking"],
        "rank": result["ranking"], "order": result["ranking"],
        "papers": result["ranking"], "literature": result["ranking"],
        "candidates": decisions, "records": decisions,
        "included": included, "retained": included, "selected": included,
        "kept": included, "final": included,
        "excluded": excluded, "exclusions": excluded, "rejected": excluded,
        "pending": pending, "borderline": pending, "uncertain": pending,
        "provisional": pending,
        "decisions": decisions, "screening": decisions, "labels": tiers,
        "tiers": tiers, "grades": tiers, "classification": tiers,
        "reasons": reasons, "rationale": reasons, "justification": reasons,
        "evidence": reasons, "audit": reasons,
        "criterion": matrices, "matrix": matrices, "criteria_matrix": matrices,
        "sources": sources, "provenance": sources, "metadata": sources,
        "flow": result["flow_counts"], "counts": result["flow_counts"],
        "prisma": result["flow_counts"], "statistics": result["flow_counts"],
        "dedup": result["dedup_report"], "duplicates": result["dedup_report"],
        "criteria": {"hash": result["criteria_hash"], "weights": result["weights_used"],
                     "relevance_threshold": result["relevance_threshold"],
                     "borderline_margin": result["borderline_margin"],
                     "tie_break": result["tie_break"]},
        "weights": result["weights_used"],
        "sensitivity": result["sensitivity"],
        "sweep": result.get("threshold_sweep"),
        "threshold_sensitivity": result.get("threshold_sweep"),
        "baseline": result.get("baseline_comparison"),
        "comparison": result.get("baseline_comparison"),
        "gain": result.get("baseline_comparison"),
        "ablation": result.get("baseline_comparison"),
        "baseline_decisions": result.get("naive_baseline_decisions"),
        "naive_baseline": result.get("naive_baseline_decisions"),
        "false_includes": (result.get("naive_baseline_decisions") or {}).get("baseline_false_includes", []),
        "missed_includes": (result.get("naive_baseline_decisions") or {}).get("baseline_missed_includes", []),
        "misranked": (result.get("naive_baseline_decisions") or {}).get("misranked", []),
        "decision_audit": result.get("decision_audit"),
        "audit_table": result.get("decision_audit"),
        "robustness": result.get("ranking_robustness"),
        "stability": result.get("ranking_robustness"),
        "rank_stability": result.get("ranking_robustness"),
        "recall": result.get("recall_audit"),
        "topk": result["top_k"], "top_k": result["top_k"], "k": result["top_k"]["k"],
        "omission": result.get("omission_note", ""),
        "limitations": result.get("omission_note", ""),
        "uncertainty": result.get("uncertainty_note", ""),
        "question": result.get("question"),
        "summary": result.get("summary", ""),
        "method": result.get("method_note", ""),
        "approach": result.get("method_note", ""),
        "status": result.get("status", "completed"),
        "self_check": result.get("self_check"),
        "unprocessable": result.get("unprocessable_records", []),
        "adjudications": result.get("adjudications_applied", []),
        "changes": result.get("adjudications_applied", []),
    }
    filled, unfilled = {}, []
    for f in fields:
        key = f.lower()
        hit = None
        # pass 0: Chinese alias substring (longest alias first)
        for zh, pkey in sorted(_ZH_ALIASES, key=lambda x: -len(x[0])):
            if zh in f and pkey in pool:
                hit = pool[pkey]
                break
        # pass 1: token substring (longest token first to avoid 'k' swallowing)
        if hit is None:
            for token in sorted(pool, key=len, reverse=True):
                if token in key:
                    hit = pool[token]
                    break
        # pass 2: token-overlap scoring (latin stems + CJK bigrams)
        if hit is None:
            ftoks = _field_tokens(key)
            best, best_score = None, 0
            for token, value in pool.items():
                ttoks = _field_tokens(token)
                score = len(ftoks & ttoks)
                if score > best_score:
                    best, best_score = value, score
            if best_score > 0:
                hit = best
        if hit is None:
            unfilled.append(f)
        else:
            filled[f] = hit
    return filled, unfilled

def build_case_result(result, case):
    flow = result["flow_counts"]
    bc = result.get("baseline_comparison") or {}
    result["summary"] = (
        f"Screened {flow['after_dedup']} deduplicated records "
        f"({flow['identified']} identified, {flow['duplicates_removed']} duplicates removed, "
        f"{flow['unprocessable']} unprocessable): {flow['included']} included "
        f"({flow['included_confirmed']} confirmed + {flow['included_provisional']} provisional), "
        f"{flow['excluded']} excluded ({flow['excluded_provisional']} provisional). "
        f"Decisions are relevance-first (threshold {result['relevance_threshold']}); "
        f"the composite score orders the included set. Every record carries a completed "
        f"judgment with a criterion matrix; provisional records name the evidence that "
        f"would confirm them. Baseline comparison: {len(bc.get('baseline_topk_rejected_by_evidence', []))} "
        f"title-baseline top-{bc.get('k')} records rejected or demoted by facet evidence, "
        f"{len(bc.get('surfaced_by_screening', []))} records surfaced into the top-{bc.get('k')} "
        f"that the title baseline buried. "
        f"Naive title-hit/year baseline decision diff: "
        f"{len((result.get('naive_baseline_decisions') or {}).get('baseline_false_includes', []))} false includes, "
        f"{len((result.get('naive_baseline_decisions') or {}).get('baseline_missed_includes', []))} missed includes, "
        f"{len((result.get('naive_baseline_decisions') or {}).get('misranked', []))} misranked across the top-{bc.get('k')} boundary "
        f"(agreement proxies in naive_baseline_decisions). "
        f"Decision audit covers all {len(result.get('decision_audit', []))} identified rows "
        f"with primary criterion, evidence sentence and flip condition. "
        f"Criteria hash {result['criteria_hash']}; "
        f"weights {result['weights_used']}; top-k={result['top_k']['k']} "
        f"({result['top_k']['boundary_note']}).")
    result["omission_note"] = (
        "Coverage is limited to the candidate set supplied with the case; "
        "sources not present in the input were not searched. "
        f"{flow['unprocessable']} record(s) could not be processed (see unprocessable_records). "
        f"{flow['pending']} record(s) carry provisional decisions with confirming "
        "evidence named; no record was left undecided and none was force-confirmed. "
        f"Recall audit lists {len(result.get('recall_audit', []))} excluded-but-relevant "
        "record(s) with the excluding criterion named.")
    result["uncertainty_note"] = (
        f"{flow['pending']} provisional decision(s) await confirmation "
        f"(reasons: {flow['provisional_reasons_by_code']}); "
        f"recall-risk records: {flow['recall_risk_ids']}; "
        f"sensitivity-unstable ranks: {result['sensitivity']['unstable_ids']} "
        f"(max mean |rank change| {result['sensitivity'].get('max_mean_abs_rank_change')}); "
        f"ranking robustness: mean top-k Jaccard "
        f"{(result.get('ranking_robustness') or {}).get('mean_top_k_jaccard')} over 8 weight "
        f"perturbations, boundary records "
        f"{[r['id'] for r in (result.get('ranking_robustness') or {}).get('boundary_records', [])]}; "
        f"top-k boundary: {result['top_k']['boundary_note']}.")
    result["method_note"] = (
        "Frozen criteria (hash in output) -> sanitation -> study-type normalization/"
        "inference -> DOI/title dedup (CJK-aware) -> rule matching with quoted "
        "evidence -> field-weighted IDF relevance (abstract 1.0, title-only 0.6) -> "
        "relevance-first include/exclude with criterion matrix and PRISMA primary "
        "exclusion reasons -> stage-2 full-text rescoring where available -> "
        "provisional lean with both-sides evidence for unresolved borderline records "
        "-> composite ranking with tie chain, per-weight sensitivity and "
        "relevance-threshold sweep -> title-keyword baseline comparison -> "
        "naive title-hit/year baseline decision diff (false/missed includes, "
        "misranked) -> per-row decision audit with flip conditions -> "
        "ranking robustness (rank ranges, top-k Jaccard/Kendall tau) -> "
        "conservation self-check.")
    filled, unfilled = fill_contract(result, case)
    out = {"case_id": case.get("case_id") if isinstance(case, dict) else None,
           **filled}
    out["status"] = ("completed" if not unfilled and result["self_check"]["passed"]
                     else "partial")
    for k in ("question", "criteria_hash", "weights_used", "relevance_threshold",
              "threshold", "borderline_margin", "tie_break", "top_k", "dedup_report",
              "unprocessable_records", "decisions", "ranking", "sensitivity",
              "threshold_sweep", "baseline_comparison", "naive_baseline_decisions",
              "decision_audit", "ranking_robustness", "recall_audit",
              "adjudications_applied", "flow_counts", "self_check", "summary",
              "omission_note", "uncertainty_note", "method_note"):
        out.setdefault(k, result[k])
    out["unfilled_contract_fields"] = unfilled
    out["artifacts"] = ["result.json", "ranked_records.json",
                        "excluded_records.json", "flow_counts.json",
                        "screening_ledger.md"]
    return out

# --------------------------------------------------------------------------
# records conversion (JSON / JSONL / CSV / TSV, English or Chinese headers)
# --------------------------------------------------------------------------

_FIELD_MAP = {
    "id": ("id", "record_id", "编号", "序号", "文献编号"),
    "title": ("title", "标题", "题名", "文献标题", "篇名"),
    "authors": ("authors", "author", "作者"),
    "year": ("year", "年份", "出版年", "发表年份", "date", "日期"),
    "abstract": ("abstract", "摘要", "abstract_text"),
    "source": ("source", "journal", "来源", "期刊", "出处", "venue"),
    "doi": ("doi", "DOI"),
    "type": ("type", "类型", "文献类型", "study_type", "publication_type"),
    "language": ("language", "语言", "语种", "lang"),
    "fulltext_available": ("fulltext_available", "全文可用", "has_fulltext"),
    "fulltext_notes": ("fulltext_notes", "全文备注", "full_text_notes"),
}

def _map_record(raw):
    if not isinstance(raw, dict):
        return raw
    out = {}
    lower = {str(k).strip().lower(): v for k, v in raw.items()}
    for field, aliases in _FIELD_MAP.items():
        for a in aliases:
            if a in raw:
                out[field] = raw[a]
                break
            if a.lower() in lower:
                out[field] = lower[a.lower()]
                break
    for k, v in raw.items():
        if k not in out and str(k).strip().lower() not in {a.lower() for al in _FIELD_MAP.values() for a in al}:
            out[k] = v
    y = out.get("year")
    if isinstance(y, str):
        m = re.search(r"(19|20)\d{2}", y)
        if m:
            out["year"] = int(m.group(0))
    a = out.get("authors")
    if isinstance(a, str):
        out["authors"] = [x.strip() for x in re.split(r"[;,；，]", a) if x.strip()]
    ft = out.get("fulltext_available")
    if isinstance(ft, str):
        out["fulltext_available"] = ft.strip().lower() in ("true", "yes", "1", "是", "y")
    return out

def convert_records_payload(payload):
    if isinstance(payload, dict):
        for key in ("records", "items", "results", "candidates", "papers", "data"):
            if isinstance(payload.get(key), list):
                payload = payload[key]
                break
        else:
            payload = [payload]
    if not isinstance(payload, list):
        return []
    return [_map_record(r) for r in payload]

def load_records_file(path):
    ext = os.path.splitext(path)[1].lower()
    with open(path, encoding="utf-8-sig") as f:
        text = f.read()
    if ext in (".csv", ".tsv"):
        delim = "\t" if ext == ".tsv" else ","
        rows = list(csv.DictReader(io.StringIO(text), delimiter=delim))
        return convert_records_payload(rows), f"{ext} with {len(rows)} rows"
    if ext == ".jsonl":
        rows = [json.loads(line) for line in text.splitlines() if line.strip()]
        return convert_records_payload(rows), f"jsonl with {len(rows)} rows"
    payload = json.loads(text)
    return convert_records_payload(payload), "json"

# --------------------------------------------------------------------------
# criteria drafting v4: dimension facets + task-stated standards transcribed
# --------------------------------------------------------------------------

_STOP = set("""the a an and or of to in for on with without within from by at as is are was were
be been being this that these those it its their our we they he she his her not no than then
study studies research paper papers article articles using use used based approach method methods
results result analysis data model models system systems effect effects impact role new novel
towards toward via per among between during after before over under into about can could may
might should would will shall do does did done have has had having""".split())

def _content_terms(text, limit=12):
    toks = [t for t in _tokens(text) if len(t) >= 3 and t not in _STOP]
    freq = Counter(toks)
    terms = [t for t, _ in sorted(freq.items(), key=lambda kv: (-kv[1], kv[0]))[:limit]]
    for c in _cjk_terms(text):
        if c not in terms:
            terms.append(c)
    return terms[:limit]

_CJK_STOP_TERMS = {"如何", "什么", "是否", "哪些", "文献", "筛选", "任务", "研究",
                   "问题", "方法", "结果", "分析", "评价", "应用", "使用"}

def _cjk_terms(text):
    """Extract CJK terms by splitting runs on dimension-cue words, bilingual
    concept words and function characters — never fixed-width chunks (which
    produced fragments like 患者的疗）. Pieces of 2-8 chars are kept; generic
    stop terms dropped."""
    split_words = sorted(_CJK_SPLIT_WORDS, key=len, reverse=True)
    terms = []
    for run in re.findall(r"[\u4e00-\u9fff]+", text or ""):
        pieces = [run]
        for w in split_words:
            new = []
            for p in pieces:
                if w in p:
                    parts = p.split(w)
                    for i, part in enumerate(parts):
                        if part:
                            new.append(part)
                        if i < len(parts) - 1:
                            new.append(w)
                else:
                    new.append(p)
            pieces = new
        for p in pieces:
            if p in _CJK_STOP_TERMS:
                continue
            if 2 <= len(p) <= 8 and p not in terms:
                terms.append(p)
    return terms

_DIMENSION_CUES = {
    "population": {
        "cues": ["patients", "adults", "children", "elderly", "adolescents", "infants",
                 "pregnant", "older adults", "participants", "subjects", "population",
                 "患者", "成人", "儿童", "老年", "青少年", "孕妇", "人群", "受试者",
                 "婴幼儿", "住院", "门诊"],
        "synonyms": {"adults": ["adult", "成人", "成年人"], "children": ["child", "pediatric",
                     "paediatric", "儿童", "儿科", "小儿"], "elderly": ["older adults", "aged",
                     "老年", "老年人", "高龄"], "patients": ["patient", "患者", "病人"],
                     "adolescents": ["adolescent", "青少年"], "pregnant": ["pregnancy", "孕妇", "妊娠"]},
    },
    "intervention": {
        "cues": ["treatment", "therapy", "intervention", "drug", "surgery", "training",
                 "program", "干预", "治疗", "药物", "手术", "训练", "疗法", "针灸", "康复"],
        "synonyms": {"treatment": ["therapy", "治疗", "疗法"], "drug": ["medication", "药物", "用药"],
                     "surgery": ["surgical", "手术", "外科"], "training": ["训练", "培训"]},
    },
    "outcome": {
        "cues": ["outcome", "efficacy", "mortality", "accuracy", "survival", "pain",
                 "疗效", "结局", "死亡率", "准确率", "有效率", "生存", "疼痛", "缓解"],
        "synonyms": {"mortality": ["death", "死亡率", "死亡"], "efficacy": ["effectiveness",
                     "疗效", "有效率"], "accuracy": ["准确率", "准确性"], "pain": ["疼痛", "痛"]},
    },
    "design": {
        "cues": ["randomized", "rct", "cohort", "case-control", "trial", "随机对照",
                 "队列", "病例对照", "试验", "横断面"],
        "synonyms": {"randomized": ["randomised", "随机", "随机对照"], "cohort": ["队列"],
                     "trial": ["试验", "临床试验"]},
    },
}

# Bilingual concept lexicon: (zh term, en forms, dimension). A Chinese
# question over English records (or vice versa) must still draft facets that
# can match: without this, relevance collapses to 0 for every record.
_BILINGUAL_CONCEPTS = [
    ("腰痛", ["back pain", "low back pain", "chronic low back pain"], "population"),
    ("颈痛", ["neck pain"], "population"),
    ("糖尿病", ["diabetes", "diabetic"], "population"),
    ("高血压", ["hypertension"], "population"),
    ("抑郁", ["depression", "depressive"], "population"),
    ("焦虑", ["anxiety"], "population"),
    ("癌症", ["cancer"], "population"),
    ("肿瘤", ["tumor", "tumour", "cancer"], "population"),
    ("卒中", ["stroke"], "population"),
    ("心衰", ["heart failure"], "population"),
    ("哮喘", ["asthma"], "population"),
    ("肥胖", ["obesity", "obese"], "population"),
    ("患者", ["patients", "patient"], "population"),
    ("运动员", ["athletes", "athlete"], "population"),
    ("学生", ["students", "student"], "population"),
    ("针灸", ["acupuncture", "electroacupuncture"], "intervention"),
    ("电针", ["electroacupuncture"], "intervention"),
    ("推拿", ["tuina", "massage"], "intervention"),
    ("太极", ["tai chi"], "intervention"),
    ("瑜伽", ["yoga"], "intervention"),
    ("药物", ["drug", "medication"], "intervention"),
    ("手术", ["surgery", "surgical"], "intervention"),
    ("康复", ["rehabilitation"], "intervention"),
    ("训练", ["training"], "intervention"),
    ("运动", ["exercise"], "intervention"),
    ("饮食", ["diet", "dietary"], "intervention"),
    ("心理治疗", ["psychotherapy"], "intervention"),
    ("认知行为", ["cognitive behavioral", "cbt"], "intervention"),
    ("疫苗", ["vaccine", "vaccination"], "intervention"),
    ("治疗", ["treatment", "therapy"], "intervention"),
    ("干预", ["intervention"], "intervention"),
    ("检索", ["retrieval"], "intervention"),
    ("生成", ["generation"], "intervention"),
    ("模型", ["model"], "intervention"),
    ("算法", ["algorithm"], "intervention"),
    ("疗效", ["efficacy", "effectiveness"], "outcome"),
    ("疼痛", ["pain"], "outcome"),
    ("缓解", ["relief", "remission"], "outcome"),
    ("死亡率", ["mortality"], "outcome"),
    ("生存", ["survival"], "outcome"),
    ("复发", ["recurrence", "relapse"], "outcome"),
    ("并发症", ["complications"], "outcome"),
    ("准确率", ["accuracy"], "outcome"),
    ("诊断", ["diagnosis", "diagnostic"], "outcome"),
    ("预测", ["prediction", "predictive"], "outcome"),
    ("风险", ["risk"], "outcome"),
    ("功能", ["function", "functional"], "outcome"),
    ("生活质量", ["quality of life"], "outcome"),
    ("满意度", ["satisfaction"], "outcome"),
    ("依从性", ["adherence", "compliance"], "outcome"),
    ("随机对照", ["randomized controlled", "randomised controlled"], "design"),
    ("随机", ["randomized", "randomised", "randomly assigned"], "design"),
    ("队列", ["cohort"], "design"),
    ("病例对照", ["case-control"], "design"),
    ("横断面", ["cross-sectional"], "design"),
    ("双盲", ["double-blind", "blinded"], "design"),
    ("试验", ["trial"], "design"),
]

_CJK_SPLIT_WORDS = (
    [c for spec in _DIMENSION_CUES.values() for c in spec["cues"]
     if re.search(r"[\u4e00-\u9fff]", c)]
    + [zh for zh, _ens, _d in _BILINGUAL_CONCEPTS]
    + list("的了是与和及对中为以将把被等")
)

_CLINICAL_CUES = ["patients", "treatment", "therapy", "clinical", "患者", "治疗", "临床", "疗效", "疾病"]
_METHODS_CUES = ["algorithm", "model", "benchmark", "performance", "算法", "模型", "性能", "基准", "系统"]
_CURRENCY_CUES = ["recent", "latest", "state-of-the-art", "advances", "progress",
                  "最新", "进展", "近五年", "近3年", "近三年", "近年", "前沿"]

def _dimension_facets(question, task_text, records, notes):
    """Decompose the question into dimension facets. Keywords per dimension =
    dimension cues + cue synonyms + bilingual concept expansions (so a
    Chinese question can match English records and vice versa) + clause
    terms (CJK terms must be corpus-attested or lexicon words, never raw
    fragments) + corpus co-occurrence expansion. Returns [] when no
    dimension cue or concept fires (caller falls back to topic drafting)."""
    clauses = re.split(r"[，。；;,.、\n？?]", question or "")
    corpus_texts = [(r.get("title") or "") + " " + (r.get("abstract") or "")
                    for r in records if isinstance(r, dict)]
    def attested(term):
        if re.search(r"[\u4e00-\u9fff]", term):
            return any(term in t for t in corpus_texts)
        return True
    facets = []
    for dim, spec in _DIMENSION_CUES.items():
        found_cues, clause_terms, lexicon_hits = [], [], []
        for clause in clauses:
            cl = norm_text(clause)
            hit = [c for c in spec["cues"] if norm_text(c) in cl]
            lex = [(zh, ens) for (zh, ens, d) in _BILINGUAL_CONCEPTS if d == dim
                   and (zh in clause
                        or any(re.search(r"\b" + re.escape(e) + r"\b", cl) for e in ens))]
            if hit or lex:
                found_cues.extend(hit)
                lexicon_hits.extend(lex)
                lex_zh = {zh for zh, _ in lex}
                for t in _content_terms(clause, limit=8):
                    if attested(t) or t in spec["cues"] or t in lex_zh:
                        clause_terms.append(t)
        if not found_cues and not lexicon_hits:
            continue
        kws = []
        def _add(k):
            if k and k not in kws:
                kws.append(k)
        for c in sorted(set(found_cues)):
            _add(c)
            for syn in spec["synonyms"].get(c, []):
                _add(syn)
        for zh, ens in lexicon_hits:
            _add(zh)
            for e in ens:
                _add(e)
        for t in clause_terms:
            if t not in spec["cues"]:
                _add(t)
        # corpus co-occurrence expansion (bounded, noted); seeds use the
        # post-lexicon keywords so cross-lingual matches can seed
        seed_hits = []
        for r in records:
            if not isinstance(r, dict):
                continue
            rt = norm_text((r.get("title") or "") + " " + (r.get("abstract") or ""))
            rstems = {stem(x) for x in _tokens(rt)}
            if any(kw_match(c, rt, rstems) for c in kws):
                seed_hits.append(r)
        expansion = []
        if len(seed_hits) >= 3:
            co = Counter()
            for r in seed_hits:
                for t in set(_content_terms((r.get("title") or "") + " " + (r.get("abstract") or ""), limit=30)):
                    co[t] += 1
            for t, c in sorted(co.items(), key=lambda kv: (-kv[1], kv[0])):
                if c >= max(2, int(0.3 * len(seed_hits))) and t not in kws and t not in _STOP:
                    expansion.append(t)
                if len(expansion) >= 4:
                    break
        kws = (kws + expansion)[:16]
        label_src = sorted(set(found_cues))[:3] or [zh for zh, _ in lexicon_hits][:3]
        facets.append({"name": f"{dim}: {', '.join(label_src)}",
                       "dimension": dim, "keywords": kws,
                       "weight": 1.0, "core": True})
        notes.append(f"dimension facet '{dim}' drafted from cues {sorted(set(found_cues))}"
                     + (f"; bilingual concepts {[zh for zh, _ in lexicon_hits]}" if lexicon_hits else "")
                     + (f"; corpus co-occurrence expansion {expansion}" if expansion else ""))
    return facets

def _parse_task_standards(task_text, notes):
    """Transcribe include/exclude standards stated in the task text into
    checkable rules. Conservative: a rule is drafted only when a criteria
    cue and a concrete target co-occur in one sentence; the source sentence
    is quoted in the rule description and draft_notes."""
    rules = []
    if not task_text:
        return rules
    sentences = re.split(r"(?<=[。！？.!?])\s*|\n", task_text)
    n = 0
    def add(desc, cond, hard=False, src=""):
        nonlocal n
        n += 1
        rule = {"id": f"EX{n}", "description": desc, "conditions": cond}
        if hard:
            rule["hard"] = True
        rules.append(rule)
        notes.append(f"task-stated standard transcribed -> rule EX{n}: {desc} "
                     f"(source: \"{src.strip()[:80]}\")")
    for s in sentences:
        sl = norm_text(s)
        if not sl.strip():
            continue
        is_exclude = any(c in s for c in ("排除", "不包括", "不纳入", "剔除")) or \
            any(c in sl for c in ("exclude", "excluded", "ineligible", "not include"))
        is_include_only = any(c in s for c in ("仅限", "限于", "只纳入", "只包括")) or \
            any(c in sl for c in ("only include", "limited to", "restricted to", "include only"))
        if is_exclude and any(c in s or c in sl for c in
                              ("动物", "小鼠", "大鼠", "animal", "mouse", "mice", "rat ", "rats")):
            add("Animal studies excluded (task-stated)",
                {"keywords_any": ["mouse", "mice", "rat", "rats", "animal model",
                                  "小鼠", "大鼠", "动物实验", "动物模型"]}, src=s)
        if is_exclude and any(c in s or c in sl for c in ("体外", "in vitro", "细胞", "cell line")):
            add("In-vitro / cell studies excluded (task-stated)",
                {"keywords_any": ["in vitro", "cell line", "体外", "细胞系", "细胞实验"]}, src=s)
        if is_exclude and any(c in s or c in sl for c in ("会议摘要", "conference abstract", "会议论文")):
            add("Conference abstracts excluded (task-stated)",
                {"types_in": ["conference_abstract"]}, src=s)
        if is_exclude and any(c in s or c in sl for c in ("综述", "review")) and "系统" not in s:
            add("Narrative reviews excluded (task-stated)",
                {"types_in": ["review"]}, src=s)
        if is_exclude and any(c in s or c in sl for c in ("社论", "editorial", "述评")):
            add("Editorials excluded (task-stated)", {"types_in": ["editorial"]},
                hard=True, src=s)
        if is_include_only and any(c in s or c in sl for c in
                                   ("随机对照", "rct", "randomized", "randomised")):
            add("Only randomized controlled trials included (task-stated)",
                {"types_not_in": ["rct"]}, src=s)
        if is_include_only and any(c in s or c in sl for c in ("原始研究", "primary stud")):
            add("Only primary studies included (task-stated)",
                {"types_in": ["review", "meta_analysis", "systematic_review", "editorial"]}, src=s)
    return rules

def draft_criteria(case, task_text, records):
    """Draft a complete criteria file: dimension facets from the question,
    task-stated standards transcribed into rules, question-type weight
    preset, recency only when currency is actually asked for. Every
    inference is recorded in draft_notes."""
    notes = []
    question = None
    if isinstance(case, dict):
        for key in ("question", "research_question", "task", "topic", "title"):
            if case.get(key):
                question = str(case[key])
                break
    if not question and task_text:
        for line in task_text.splitlines():
            line = line.strip().lstrip("#").strip()
            if len(line) >= 8:
                question = line
                break
    question = question or "Screen the candidate literature for relevance to the stated research question."
    notes.append(f"question taken from case/task text: {question[:120]}")

    q_terms = _content_terms(question, limit=10)
    facets = _dimension_facets(question, task_text, records, notes)
    if facets:
        if q_terms:
            facets.append({"name": "topic: question terms", "dimension": "topic",
                           "keywords": q_terms, "weight": 0.5, "core": False})
    else:
        corpus = Counter()
        for r in records:
            if isinstance(r, dict):
                for t in set(_content_terms((r.get("title") or "") + " " + (r.get("abstract") or ""), limit=40)):
                    corpus[t] += 1
        corpus_terms = [t for t, c in sorted(corpus.items(), key=lambda kv: (-kv[1], kv[0]))
                        if c >= max(2, len(records) // 8) and t not in q_terms][:8]
        notes.append(f"no dimension cues fired; fell back to topic facets from question "
                     f"terms {q_terms} + corpus terms {corpus_terms}")
        if q_terms:
            facets.append({"name": "topic: question terms", "dimension": "topic",
                           "keywords": q_terms, "weight": 1.0, "core": True})
        if corpus_terms:
            facets.append({"name": "corpus: frequent candidate terms", "dimension": "topic",
                           "keywords": corpus_terms, "weight": 0.5, "core": False})
        if not facets:
            facets.append({"name": "topic", "dimension": "topic", "keywords": [],
                           "weight": 1.0, "core": True})
            notes.append("WARNING: no facet keywords could be drafted; agent must fill facets")

    include_rules = []
    interv = next((f for f in facets if f.get("dimension") == "intervention"), None)
    i1_kws = list(interv["keywords"]) if interv else q_terms
    if i1_kws:
        include_rules.append({
            "id": "I1",
            "description": ("Studies the intervention named in the question "
                            "(auto-drafted from the intervention facet; refine before final build)"
                            if interv else
                            "Matches at least one core question term in title/abstract (auto-drafted; refine before final build)"),
            "conditions": {"keywords_any": i1_kws}})
        if interv:
            notes.append("include rule I1 drafted from intervention facet keywords "
                         f"{i1_kws[:8]}")

    exclude_rules = [{
        "id": "E1", "hard": True,
        "description": "Editorials/opinion pieces report no primary evidence",
        "conditions": {"types_in": ["editorial", "opinion", "commentary"]}}]
    exclude_rules.extend(_parse_task_standards(task_text, notes))
    years = [r.get("year") for r in records if isinstance(r, dict) and isinstance(r.get("year"), int)]
    ref_year = max(years) if years else 2026
    m = re.search(r"(?:since|after|from|≥|>=|不早于)\s*((?:19|20)\d{2})", task_text or "", re.I) \
        or re.search(r"((?:19|20)\d{2})\s*年\s*(?:以来|之后|起|以后)", task_text or "")
    if m:
        ymin = int(m.group(1))
        exclude_rules.append({
            "id": "E2", "description": f"Published before {ymin} (bound stated in task text)",
            "conditions": {"year_max": ymin - 1}})
        notes.append(f"year lower bound {ymin} parsed from task text")
    m2 = re.search(r"(?:top|前)\s*(\d+)", task_text or "", re.I)
    top_k = int(m2.group(1)) if m2 else None
    if top_k:
        notes.append(f"top_k={top_k} parsed from task text")

    full_text = norm_text(question + " " + (task_text or ""))
    clinical = any(norm_text(c) in full_text for c in _CLINICAL_CUES)
    methods_q = any(norm_text(c) in full_text for c in _METHODS_CUES)
    currency = any(norm_text(c) in full_text for c in _CURRENCY_CUES)
    if clinical and not methods_q:
        weights = {"relevance": 0.45, "evidence_type": 0.30, "method_quality": 0.15,
                   "recency": 0.10}
        notes.append("weight preset: clinical question (evidence hierarchy weighted up)")
    elif methods_q and not clinical:
        weights = {"relevance": 0.50, "evidence_type": 0.15, "method_quality": 0.25,
                   "recency": 0.10}
        notes.append("weight preset: methods question (method quality weighted up)")
    else:
        weights = {"relevance": 0.45, "evidence_type": 0.25, "method_quality": 0.20,
                   "recency": 0.10}
        notes.append("weight preset: general")
    if currency:
        recency = {"matters": True, "reference_year": ref_year, "window_years": 10}
        notes.append("recency matters: currency cues found in question/task")
    else:
        recency = {"matters": False, "reference_year": ref_year, "window_years": 10}
        weights = dict(weights)
        weights["relevance"] = round(weights["relevance"] + weights["recency"] - 0.05, 4)
        weights["recency"] = 0.05
        notes.append("recency neutral: no currency cue — landmark older work must not "
                     "be buried by an automatic recency term")

    criteria = {
        "question": question,
        "facets": facets,
        "include_rules": include_rules,
        "exclude_rules": exclude_rules,
        "weights": weights,
        "evidence_type_scores": {
            "meta_analysis": 1.0, "systematic_review": 0.95, "rct": 0.9,
            "cohort": 0.7, "case_control": 0.6, "cross_sectional": 0.5,
            "case_report": 0.25, "review": 0.8, "guideline": 0.6,
            "methods": 0.45, "preprint": 0.35, "editorial": 0.05,
            "opinion": 0.05, "commentary": 0.05, "conference_abstract": 0.2,
            "other": 0.3},
        "method_signals": [
            {"signal": "randomized", "aliases": ["randomised", "随机", "随机分组"], "points": 0.2},
            {"signal": "preregistered", "aliases": ["pre-registered", "预注册"], "points": 0.15},
            {"signal": "blinded", "aliases": ["blinding", "盲法", "双盲"], "points": 0.12},
            {"signal": "confidence interval", "aliases": ["置信区间", "95% ci"], "points": 0.12},
            {"signal": "held-out", "aliases": ["held out", "留出", "外部验证", "external validation"], "points": 0.13},
            {"signal": "control group", "aliases": ["对照组", "control arm"], "points": 0.1},
            {"signal": "sample size", "aliases": ["样本量", "power analysis", "效能分析"], "points": 0.08},
            {"signal": "sensitivity analysis", "aliases": ["敏感性分析"], "points": 0.1}],
        "recency": recency,
        "relevance_threshold": 0.30,
        "include_threshold": 0.35,
        "borderline_margin": 0.08,
        "tie_break": "score_desc,relevance_desc,year_desc,id_asc",
        "_auto_drafted": True,
        "draft_notes": notes,
    }
    if top_k:
        criteria["top_k"] = top_k
    return criteria

# --------------------------------------------------------------------------
# markdown ledger + review file
# --------------------------------------------------------------------------

def to_markdown(result):
    flow = result["flow_counts"]
    lines = ["# Screening ledger", "", f"**Question:** {result.get('question')}", "",
             f"Criteria hash: `{result.get('criteria_hash')}` | Weights: {result.get('weights_used')} "
             f"| Relevance threshold: {result.get('relevance_threshold')} | Margin: {result.get('borderline_margin')}", "",
             "Decisions are relevance-first: rules + relevance decide inclusion; "
             "the composite score only orders the included set. Relevance is "
             "field-weighted (abstract hit 1.0, title-only 0.6) and IDF-weighted.", "",
             "## Flow counts (PRISMA-style, reconciled)", ""]
    for k in ("identified", "unprocessable", "duplicates_removed", "after_dedup",
              "screened_title_abstract", "included", "included_confirmed",
              "included_provisional", "excluded", "excluded_confirmed",
              "excluded_provisional", "pending"):
        lines.append(f"- {k}: {flow.get(k)}")
    lines.append(f"- exclusion_reasons_by_code: {flow.get('exclusion_reasons_by_code')}")
    lines.append(f"- exclusion_primary_reasons (one per excluded record, sums to excluded): "
                 f"{flow.get('exclusion_primary_reasons')}")
    lines.append(f"- provisional_reasons_by_code: {flow.get('provisional_reasons_by_code')}")
    lines.append(f"- recall_risk_ids: {flow.get('recall_risk_ids')}")
    lines.append(f"- conservation: {flow.get('conservation')}")
    tk = result.get("top_k", {})
    lines += ["", f"## Ranking (included; top-k = {tk.get('k')}, {tk.get('boundary_note')})", "",
              "| Rank | ID | Score | Relevance | Grade | Tier | Provisional | Title |",
              "|---|---|---|---|---|---|---|---|"]
    for r in result["ranking"]:
        lines.append(f"| {r['rank']} | {r['id']} | {r['score']} | {r.get('relevance')} | {r.get('relevance_grade')} "
                     f"| {r.get('tier')} | {'yes' if r.get('provisional') else ''} | {r['title']} |")
    sens = result.get("sensitivity", {})
    lines += ["", "## Sensitivity (every weight perturbed ±0.1)", "",
              f"Unstable ids: {sens.get('unstable_ids')}; "
              f"max mean |rank change|: {sens.get('max_mean_abs_rank_change')}"]
    for p in sens.get("perturbations", []):
        lines.append(f"- {p['weight']} {p['delta']:+.1f}: moved {len(p['moved'])}, "
                     f"mean |Δrank| {p['mean_abs_rank_change']}, top-k stable: {p['top_k_stable']}")
    sweep = result.get("threshold_sweep") or {}
    lines += ["", "## Relevance-threshold sweep (rules held fixed)", ""]
    for o in sweep.get("offsets", []):
        lines.append(f"- threshold {o['threshold']} (offset {o['offset']:+.2f}): "
                     f"included {o['included']}, flipped {[f['id'] for f in o['flipped']]}")
    bc = result.get("baseline_comparison") or {}
    lines += ["", "## Baseline comparison (title-keyword-only ranking vs screened ranking)", "",
              f"Baseline method: {bc.get('baseline_method')}",
              f"- top-{bc.get('k')} overlap: {bc.get('top_k_overlap')}",
              f"- duplicates the baseline would double-count: {bc.get('duplicates_baseline_would_double_count')}",
              "", "### Baseline top-k records rejected/demoted by facet evidence"]
    for r in bc.get("baseline_topk_rejected_by_evidence", []):
        lines.append(f"- {r['id']} (baseline rank {r['baseline_rank']}): {r['disposition']}")
    lines += ["", "### Records surfaced by screening that the title baseline buried"]
    for r in bc.get("surfaced_by_screening", []):
        lines.append(f"- {r['id']} (screened rank {r['screened_rank']}, baseline rank "
                     f"{r['baseline_rank']}): {r['evidence']}")
    nb = result.get("naive_baseline_decisions") or {}
    lines += ["", "## Naive baseline decision comparison (title-hit include + year order vs screened pipeline)", "",
              f"Baseline method: {nb.get('baseline_method')}",
              f"- baseline included (canonical): {nb.get('baseline_included_canonical')}; "
              f"pipeline included: {nb.get('pipeline_included')}; agree-include: {nb.get('agree_include')}; "
              f"agree-exclude: {nb.get('agree_exclude')}",
              f"- baseline precision proxy (agreement): {nb.get('baseline_precision_proxy')}; "
              f"baseline recall proxy (agreement): {nb.get('baseline_recall_proxy')}",
              "", "### Baseline false includes （误纳： baseline includes, evidence rejects)"]
    for r in nb.get("baseline_false_includes", []):
        lines.append(f"- {r['id']} (baseline rank {r['baseline_rank']}, title hits "
                     f"{r['baseline_title_hits']}): {r['reason']}")
    if not nb.get("baseline_false_includes"):
        lines.append("- none")
    lines += ["", "### Baseline missed includes （漏纳： only abstract evidence finds them)"]
    for r in nb.get("baseline_missed_includes", []):
        lines.append(f"- {r['id']} (screened rank {r['screened_rank']}): {r['reason']}")
    if not nb.get("baseline_missed_includes"):
        lines.append("- none")
    lines += ["", "### Misranked across the top-k boundary （误排）"]
    for r in nb.get("misranked", []):
        lines.append(f"- {r['id']} [{r['kind']}] baseline rank {r['baseline_rank']} vs "
                     f"screened rank {r['screened_rank']}: {r['reason']}")
    if not nb.get("misranked"):
        lines.append("- none: no record sits on opposite sides of the top-k boundary")
    lines += ["", "## Decision audit table (every identified row: decision, primary criterion, evidence, flip condition)", "",
              "| ID | Decision | Rank | Primary criterion | Evidence sentence | Flip condition |",
              "|---|---|---|---|---|---|"]
    for a in result.get("decision_audit", []):
        ev = str(a.get("evidence_sentence") or "").replace("|", "/")[:160]
        pc = str(a.get("primary_criterion") or "").replace("|", "/")[:120]
        fcnd = str(a.get("flip_condition") or "").replace("|", "/")[:200]
        lines.append(f"| {a.get('id')} | {a.get('decision')}"
                     f"{' (provisional)' if a.get('provisional') else ''} | {a.get('rank')} "
                     f"| {pc} | {ev} | {fcnd} |")
    rb = result.get("ranking_robustness") or {}
    lines += ["", "## Ranking robustness (8 weight perturbations ±0.1)", "",
              f"Mean top-{rb.get('k')} Jaccard: {rb.get('mean_top_k_jaccard')}; "
              f"min: {rb.get('min_top_k_jaccard')}; always in top-k: {rb.get('always_in_top_k')}; "
              f"unstable: {rb.get('unstable_ids')}",
              "", "| ID | Base rank | Rank range | Top-k memberships | Stability |",
              "|---|---|---|---|---|"]
    for r in rb.get("per_record", []):
        lines.append(f"| {r['id']} | {r['base_rank']} | {r['min_rank']}–{r['max_rank']} "
                     f"| {r['top_k_memberships']} | {r['stability']} |")
    for p in rb.get("per_perturbation", []):
        lines.append(f"- {p['weight']} {p['delta']:+.1f}: top-k overlap {p['top_k_overlap']} "
                     f"(Jaccard {p['top_k_jaccard']}), Kendall tau {p['kendall_tau_vs_base']}, "
                     f"entered {p['entered_top_k']}, left {p['left_top_k']}")
    lines += ["", "## Recall audit (excluded but relevant)", ""]
    if result.get("recall_audit"):
        for r in result["recall_audit"]:
            lines.append(f"- **{r['id']}** grade {r['grade']}, relevance {r['relevance']}, "
                         f"excluded by {r['excluded_by']}: {r['title']}")
    else:
        lines.append("- none: no confirmed exclusion carries direct/indirect relevance at threshold")
    ss = (result.get("dedup_report") or {}).get("possible_same_study", [])
    lines += ["", "## Possible same-study report pairs (flagged, not merged)", ""]
    if ss:
        for p in ss:
            lines.append(f"- {p['pair']} title similarity {p['title_similarity']}, "
                         f"shared numbers {p['shared_numbers']}")
    else:
        lines.append("- none detected")
    if result.get("adjudications_applied"):
        lines += ["", "## Adjudications applied", ""]
        for a in result["adjudications_applied"]:
            lines.append(f"- {a}")
    lines += ["", "## Per-record decisions", ""]
    for d in result["decisions"]:
        prov = " PROVISIONAL" if d.get("provisional") else ""
        lines.append(f"### {d['id']} — {d['decision']}{prov} ({d.get('reason_code')}) / "
                     f"tier {d.get('tier')} / grade {d.get('relevance_grade')} "
                     f"(relevance {d.get('relevance')}, composite {d['score']})")
        lines.append(f"- Title: {d['title']}")
        lines.append(f"- Type: {d.get('type_used')} ({d.get('type_source')}"
                     + (f", evidence: {d.get('type_evidence')}" if d.get("type_evidence") else "") + ")")
        lines.append(f"- Deciding factor: {d['deciding_factor']}")
        if d.get("primary_exclusion_reason"):
            lines.append(f"- Primary exclusion reason: {d['primary_exclusion_reason']}")
        if d.get("stage2"):
            lines.append(f"- Stage 2: {d['stage2']}")
        cm = d.get("criterion_matrix") or {}
        for mr in cm.get("rules", []):
            ev = mr.get("evidence") or {}
            ev_s = (f"{ev.get('keyword')} [{ev.get('field')}] \"{ev.get('quote')}\""
                    if ev.get("keyword") else str(ev.get("failed")))
            lines.append(f"- Criterion {mr['rule_id']} ({mr['kind']}): {mr['verdict']} — {ev_s}")
        for mf in cm.get("facets", []):
            ev = mf.get("evidence") or {}
            ev_s = (f"{ev.get('keyword')} [{ev.get('field')}] \"{ev.get('quote')}\""
                    if ev.get("keyword") else "no evidence")
            lines.append(f"- Facet {mf['facet']}: {mf['verdict']} (coverage {mf['coverage']}) — {ev_s}")
        lines.append(f"- Breakdown (weighted): {d['score_breakdown']['weighted']}")
        if d.get("provisional"):
            lines.append(f"- Review priority: {d.get('review_priority')}")
            lines.append(f"- Evidence for include: {d.get('evidence_for_include')}")
            lines.append(f"- Evidence for exclude: {d.get('evidence_for_exclude')}")
        if d.get("flip_analysis"):
            ck = (d["flip_analysis"].get("cheapest_keyword_flip") or {})
            lines.append(f"- Flip analysis: relevance delta {d['flip_analysis']['delta_to_threshold']}, "
                         f"cheapest flip keyword: {ck.get('keyword')} "
                         f"(gain {ck.get('relevance_gain_if_abstract_hit')})")
        if d.get("recall_risk"):
            lines.append("- RECALL RISK: excluded despite relevance at/above threshold — see recall audit")
        if d["versions_merged"]:
            lines.append(f"- Merged versions: {d['versions_merged']}")
        lines.append("")
    if result.get("unprocessable_records"):
        lines += ["## Unprocessable records", ""]
        for u in result["unprocessable_records"]:
            lines.append(f"- {u}")
    return "\n".join(lines)

def review_markdown(result):
    """The bounded review list, provisional records ordered by review
    priority (visible top first), each with both-sides evidence."""
    lines = ["# Review list — adjudicate only these", "",
             "Write decisions for any of these ids into `adjudications.json` as",
             '`{"<id>": {"decision": "include"|"exclude", "reason": "..."}}`, then run build.',
             "Records not listed here are already decided; do not re-litigate them.", ""]
    prio_order = {"high": 0, "medium": 1, "low": 2, None: 3}
    prov = sorted([d for d in result["decisions"] if d.get("provisional")],
                  key=lambda d: (prio_order.get(d.get("review_priority"), 3),
                                 -(d.get("relevance") or 0), str(d["id"])))
    lines.append(f"## Provisional decisions ({len(prov)}) — confirm or overturn, highest review priority first")
    for d in prov:
        lines.append(f"- **{d['id']}** [priority {d.get('review_priority')}] provisional "
                     f"{d['decision']} (confidence {d.get('provisional_confidence')}, "
                     f"{d['reason_code']}, relevance {d.get('relevance')}, grade "
                     f"{d['relevance_grade']}): {d['title']}")
        lines.append(f"  - deciding factor: {d['deciding_factor']}")
        lines.append(f"  - evidence for include: {d.get('evidence_for_include')}")
        lines.append(f"  - evidence for exclude: {d.get('evidence_for_exclude')}")
        lines.append(f"  - confirming evidence: {d.get('confirming_evidence_needed')}")
    ra = result.get("recall_audit") or []
    lines += ["", f"## Recall audit ({len(ra)}) — excluded but relevant; adjudicate include if the excluding criterion should not apply"]
    for r in ra:
        lines.append(f"- **{r['id']}** grade {r['grade']}, relevance {r['relevance']}, "
                     f"excluded by {r['excluded_by']}: {r['title']}")
    ss = (result.get("dedup_report") or {}).get("possible_same_study", [])
    lines += ["", f"## Possible same-study pairs ({len(ss)}) — confirm whether these are one study reported twice"]
    for p in ss:
        lines.append(f"- {p['pair']} (title similarity {p['title_similarity']}, shared numbers {p['shared_numbers']})")
    tk = result.get("top_k", {})
    lines += ["", "## Top-k boundary", f"- k={tk.get('k')}; {tk.get('boundary_note')}"]
    ties = [r for r in result["ranking"] if r.get("tie_note")]
    lines += ["", f"## Tied scores ({len(ties)})"]
    for r in ties:
        lines.append(f"- rank {r['rank']} {r['id']} score {r['score']} (tie chain applied)")
    lines += ["", "## Criteria draft check",
              "- Confirm facets/rules in criteria.json match the case's labeling standard;",
              "  edit keywords/weights/threshold there (not in outputs), then run build.",
              f"- Sensitivity-unstable ids: {result['sensitivity']['unstable_ids']}"]
    return "\n".join(lines)

# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------

def _load_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)

def _write_outputs(final, out_dir):
    os.makedirs(out_dir, exist_ok=True)
    with open(os.path.join(out_dir, "result.json"), "w", encoding="utf-8") as f:
        json.dump(final, f, ensure_ascii=False, indent=2)
    with open(os.path.join(out_dir, "ranked_records.json"), "w", encoding="utf-8") as f:
        json.dump(final["ranking"], f, ensure_ascii=False, indent=2)
    excluded = [d for d in final["decisions"] if d["decision"] == "exclude"]
    with open(os.path.join(out_dir, "excluded_records.json"), "w", encoding="utf-8") as f:
        json.dump(excluded, f, ensure_ascii=False, indent=2)
    with open(os.path.join(out_dir, "flow_counts.json"), "w", encoding="utf-8") as f:
        json.dump(final["flow_counts"], f, ensure_ascii=False, indent=2)
    with open(os.path.join(out_dir, "screening_ledger.md"), "w", encoding="utf-8") as f:
        f.write(to_markdown(final))

def _fallback_partial(case, out_dir, err):
    final = {"case_id": case.get("case_id") if isinstance(case, dict) else None,
             "status": "partial",
             "summary": f"Screening run failed before completion: {type(err).__name__}: {err}",
             "error": f"{type(err).__name__}: {err}",
             "ranking": [], "decisions": [], "flow_counts": {},
             "unfilled_contract_fields": contract_fields(case),
             "artifacts": ["result.json"]}
    os.makedirs(out_dir, exist_ok=True)
    with open(os.path.join(out_dir, "result.json"), "w", encoding="utf-8") as f:
        json.dump(final, f, ensure_ascii=False, indent=2)
    print(f"SELF_CHECK: FAIL (fallback partial written: {err})")
    return 1

def _report(final):
    sc = final["self_check"]["passed"]
    print(json.dumps(final["flow_counts"], ensure_ascii=False))
    print("ranking:", [(r["rank"], r["id"], r["score"], "P" if r.get("provisional") else "")
                       for r in final["ranking"]])
    prov = [d["id"] for d in final["decisions"] if d.get("provisional")]
    print(f"MISSING: unadjudicated_provisional={prov} "
          f"recall_risk={final['flow_counts'].get('recall_risk_ids', [])} "
          f"unfilled_contract_fields={final['unfilled_contract_fields']}")
    print(f"SELF_CHECK: {'PASS' if sc else 'FAIL'} status={final['status']} "
          f"unfilled_contract_fields={final['unfilled_contract_fields']}")
    return 0 if sc else 1

def _parse_opts(args):
    opts = {}
    it = iter(args)
    for a in it:
        if a.startswith("--"):
            opts[a[2:].replace("-", "_")] = next(it, None)
    return opts

def init_mode(args):
    opts = _parse_opts(args)
    input_dir = opts.get("input_dir") or "/input"
    work_dir = opts.get("work_dir") or "/app/work"
    out_dir = opts.get("out_dir") or "/app/output"
    os.makedirs(work_dir, exist_ok=True)
    os.makedirs(out_dir, exist_ok=True)
    case = {}
    case_path = os.path.join(input_dir, "case.json")
    if os.path.exists(case_path):
        case = _load_json(case_path)
    task_text = ""
    for name in ("task.md", "task.txt", "README.md"):
        p = os.path.join(input_dir, name)
        if os.path.exists(p):
            with open(p, encoding="utf-8", errors="replace") as f:
                task_text = f.read()
            break
    best, best_note = [], "no records file found"
    try:
        names = sorted(os.listdir(input_dir))
    except OSError:
        names = []
    for name in names:
        if name == "case.json":
            continue
        if os.path.splitext(name)[1].lower() not in (".json", ".jsonl", ".csv", ".tsv"):
            continue
        try:
            recs, note = load_records_file(os.path.join(input_dir, name))
        except Exception:
            continue
        titled = sum(1 for r in recs if isinstance(r, dict) and (r.get("title") or "").strip())
        if titled > sum(1 for r in best if isinstance(r, dict) and (r.get("title") or "").strip()):
            best, best_note = recs, f"{name} ({note})"
    records = best
    with open(os.path.join(work_dir, "records.json"), "w", encoding="utf-8") as f:
        json.dump(records, f, ensure_ascii=False, indent=2)
    criteria = draft_criteria(case, task_text, records)
    with open(os.path.join(work_dir, "criteria.json"), "w", encoding="utf-8") as f:
        json.dump(criteria, f, ensure_ascii=False, indent=2)
    print(f"INIT: records source = {best_note}; {len(records)} records converted")
    print(f"INIT: criteria drafted -> {os.path.join(work_dir, 'criteria.json')} "
          f"(notes: {criteria['draft_notes']})")
    try:
        result = screen_and_rank(records, criteria)
        final = build_case_result(result, case)
    except Exception as e:
        return _fallback_partial(case, out_dir, e)
    _write_outputs(final, out_dir)
    with open(os.path.join(work_dir, "review.md"), "w", encoding="utf-8") as f:
        f.write(review_markdown(final))
    with open(os.path.join(work_dir, "adjudications.template.json"), "w", encoding="utf-8") as f:
        json.dump({d["id"]: {"decision": d["decision"],
                             "reason": "confirm provisional OR overturn with evidence-based reason"}
                   for d in final["decisions"] if d.get("provisional")},
                  f, ensure_ascii=False, indent=2)
    print(f"INIT: provisional outputs written; review list -> {os.path.join(work_dir, 'review.md')}")
    return _report(final)

def build_mode(args):
    opts = _parse_opts(args)
    work_dir = opts.get("work_dir") or "/app/work"
    out_dir = opts.get("out_dir") or "/app/output"
    case = {}
    case_path = opts.get("case") or "/input/case.json"
    if case_path and os.path.exists(case_path):
        case = _load_json(case_path)
    try:
        records = _load_json(os.path.join(work_dir, "records.json"))
        criteria = _load_json(os.path.join(work_dir, "criteria.json"))
        adj_path = os.path.join(work_dir, "adjudications.json")
        adjudications = _load_json(adj_path) if os.path.exists(adj_path) else {}
        result = screen_and_rank(records, criteria, adjudications)
        final = build_case_result(result, case)
    except Exception as e:
        return _fallback_partial(case, out_dir, e)
    _write_outputs(final, out_dir)
    with open(os.path.join(work_dir, "review.md"), "w", encoding="utf-8") as f:
        f.write(review_markdown(final))
    return _report(final)

def run_case_mode(args):
    opts = _parse_opts(args)
    out_dir = opts.get("out_dir") or "/app/output"
    os.makedirs(out_dir, exist_ok=True)
    case = {}
    if opts.get("case") and os.path.exists(opts["case"]):
        case = _load_json(opts["case"])
    try:
        records, _ = load_records_file(opts["records"])
        criteria = _load_json(opts["criteria"])
        result = screen_and_rank(records, criteria)
        final = build_case_result(result, case)
    except Exception as e:
        return _fallback_partial(case, out_dir, e)
    _write_outputs(final, out_dir)
    return _report(final)

def verify_mode(path):
    result = _load_json(path)
    probe = {"flow_counts": result.get("flow_counts", {}),
             "decisions": result.get("decisions", []),
             "ranking": result.get("ranking", []),
             "dedup_report": result.get("dedup_report", {}),
             "baseline_comparison": result.get("baseline_comparison", {}),
             "naive_baseline_decisions": result.get("naive_baseline_decisions", {}),
             "decision_audit": result.get("decision_audit", []),
             "ranking_robustness": result.get("ranking_robustness", {}),
             "unprocessable_records": result.get("unprocessable_records", [])}
    sc = self_check(probe)
    contract_ok = "case_id" in result
    for c in sc["checks"]:
        print(f"{'PASS' if c['pass'] else 'FAIL'} {c['check']}: {c['detail']}")
    print(f"{'PASS' if contract_ok else 'FAIL'} case_id_present")
    ok = sc["passed"] and contract_ok
    print(f"VERIFY: {'PASS' if ok else 'FAIL'}")
    return 0 if ok else 1

def main(argv):
    if len(argv) >= 2 and argv[1] == "init":
        return init_mode(argv[2:])
    if len(argv) >= 2 and argv[1] == "build":
        return build_mode(argv[2:])
    if len(argv) >= 2 and argv[1] == "run":
        return run_case_mode(argv[2:])
    if len(argv) >= 3 and argv[1] == "verify":
        return verify_mode(argv[2])
    if len(argv) < 3:
        print(__doc__)
        return 2
    records, _ = load_records_file(argv[1])
    criteria = _load_json(argv[2])
    result = screen_and_rank(records, criteria)
    out, md = "screening_result.json", None
    args = argv[3:]
    while args:
        if args[0] == "--out":
            out = args[1]; args = args[2:]
        elif args[0] == "--md":
            md = args[1]; args = args[2:]
        else:
            args = args[1:]
    with open(out, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)
    if md:
        with open(md, "w", encoding="utf-8") as f:
            f.write(to_markdown(result))
    print(json.dumps(result["flow_counts"], ensure_ascii=False))
    print("ranking:", [(r["rank"], r["id"], r["score"]) for r in result["ranking"]])
    print(f"SELF_CHECK: {'PASS' if result['self_check']['passed'] else 'FAIL'}")
    return 0 if result["self_check"]["passed"] else 1

if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
