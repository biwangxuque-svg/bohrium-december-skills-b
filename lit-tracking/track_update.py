#!/usr/bin/env python3
"""Incremental literature-tracking engine (stdlib only).

Diffs a window batch of records against a baseline snapshot:
dedup + preprint/published version linking, date-window
filtering with late-indexed backfill detection, triage into
genuinely_new / version_update / retraction_correction /
late_indexed / previously_seen / duplicate / out_of_window,
keyword-block relevance pre-screen with reasons, alert
decisions with idempotent keys, change-summary counts and a
watermark-advance decision. Deterministic: same inputs ->
same output. Emits a JSON run record and a Markdown report.

Usage:
  track_update.py --baseline baseline.json --update update.json \
      --spec watch_spec.json --out-json run.json --out-md report.md
Records are JSON lists of objects with fields (all optional
except id/title): id, title, authors[], year, doi, arxiv_id,
type (preprint|article|correction|retraction|...), journal,
abstract, published_date, indexed_date, source.
Dates are ISO dates or datetimes; comparison is by instant
after timezone normalization (naive = spec timezone).
"""
import argparse, hashlib, json, re, sys, unicodedata
from datetime import datetime, timezone, timedelta

PREPRINT_TYPES = {"preprint", "posted-content"}
RETRACTION_TYPES = {"retraction", "retraction-notice"}
CORRECTION_TYPES = {"correction", "erratum", "corrigendum"}


def fold(s):
    s = unicodedata.normalize("NFKD", s or "")
    s = "".join(c for c in s if not unicodedata.combining(c))
    return s.lower()


def norm_title(t):
    return re.sub(r"[^a-z0-9 ]+", " ", fold(t)).split()


def norm_doi(d):
    if not d:
        return None
    d = fold(d).strip()
    d = re.sub(r"^(https?://)?(dx\.)?doi\.org/", "", d)
    d = re.sub(r"^doi:\s*", "", d)
    return d or None


def norm_arxiv(a):
    if not a:
        return None
    a = fold(a).strip()
    a = re.sub(r"^arxiv:\s*", "", a)
    a = re.sub(r"v\d+$", "", a)
    return a or None


def first_author_surname(rec):
    authors = rec.get("authors") or []
    if not authors:
        return ""
    name = fold(authors[0])
    parts = re.split(r"[\s,]+", name.strip())
    return parts[-1] if parts else ""


def parse_instant(s, tz_offset_hours):
    """ISO date/datetime -> aware datetime (UTC). None if missing/bad."""
    if not s:
        return None
    s = str(s).strip()
    try:
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", s):
            dt = datetime.fromisoformat(s)
            return dt.replace(tzinfo=timezone(timedelta(hours=tz_offset_hours))).astimezone(timezone.utc)
        dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone(timedelta(hours=tz_offset_hours)))
        return dt.astimezone(timezone.utc)
    except ValueError:
        return None


def record_keys(rec):
    keys = {}
    d = norm_doi(rec.get("doi"))
    if d:
        keys["doi"] = d
    a = norm_arxiv(rec.get("arxiv_id"))
    if a:
        keys["arxiv"] = a
    toks = norm_title(rec.get("title", ""))
    if toks:
        keys["title_author"] = " ".join(toks) + "|" + first_author_surname(rec)
    return keys


def jaccard(a, b):
    sa, sb = set(a), set(b)
    if not sa or not sb:
        return 0.0
    return len(sa & sb) / len(sa | sb)


def is_preprint(rec):
    return fold(rec.get("type", "")) in PREPRINT_TYPES or (
        norm_arxiv(rec.get("arxiv_id")) and not norm_doi(rec.get("doi")))


def version_rank(rec):
    t = fold(rec.get("type", ""))
    if t in RETRACTION_TYPES:
        return 4
    if t in CORRECTION_TYPES:
        return 3
    if is_preprint(rec):
        return 1
    return 2  # published article


def match_baseline(rec, base_index, base_records, jaccard_min):
    """Return (baseline_record, match_basis) or (None, None)."""
    keys = record_keys(rec)
    for kind in ("doi", "arxiv"):
        if kind in keys and keys[kind] in base_index[kind]:
            return base_index[kind][keys[kind]], f"{kind} exact"
    if "title_author" in keys and keys["title_author"] in base_index["title_author"]:
        return base_index["title_author"][keys["title_author"]], "title+author exact"
    toks = norm_title(rec.get("title", ""))
    surname = first_author_surname(rec)
    year = rec.get("year")
    for b in base_records:
        if first_author_surname(b) != surname or not surname:
            continue
        by = b.get("year")
        if year and by and abs(int(year) - int(by)) > 1:
            continue
        if jaccard(toks, norm_title(b.get("title", ""))) >= jaccard_min:
            return b, "title fuzzy + author + year"
    return None, None


def relevance_prescreen(rec, facets):
    """Keyword-block matching over title+abstract, with reasons."""
    text = fold((rec.get("title", "") + " " + (rec.get("abstract") or "")))
    has_abstract = bool((rec.get("abstract") or "").strip())
    matched, missing, details = [], [], {}
    for facet in facets:
        hits = []
        for term in facet.get("terms", []):
            t = fold(term)
            if t in text:
                neg = facet.get("negation_guards", {}).get(term)
                if neg and fold(neg) in text:
                    continue
                hits.append(term)
        details[facet["name"]] = hits
        (matched if hits else missing).append(facet["name"])
    required = [f["name"] for f in facets if f.get("required")]
    req_hit = [n for n in required if n in matched]
    if required and len(req_hit) == len(required) and len(matched) >= max(2, len(facets) - 1):
        grade = "high"
    elif req_hit and len(req_hit) == len(required):
        grade = "medium"
    elif matched:
        grade = "low"
    else:
        grade = "noise"
    reason_bits = [f"{n}: {', '.join(details[n])}" for n in matched]
    reason = ("matched blocks [" + "; ".join(reason_bits) + "]") if reason_bits else "no facet block matched"
    if missing:
        reason += f"; missing blocks: {', '.join(missing)}"
    if not has_abstract:
        reason += "; abstract missing — grade provisional (title-only)"
    return grade, reason, details


def alert_decision(triage, grade, spec):
    rules = spec.get("alert_rules", {})
    if triage == "retraction_correction":
        return "immediate"
    if triage in ("previously_seen", "duplicate", "out_of_window"):
        return "suppressed"
    if grade == "noise":
        return "suppressed"
    if triage == "version_update":
        return rules.get("version_update", "digest")
    if grade == "high":
        return rules.get("alert_high", "digest")
    if grade == "medium":
        return "digest"
    return "digest" if rules.get("include_low_in_digest") else "suppressed"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--baseline", required=True)
    ap.add_argument("--update", required=True)
    ap.add_argument("--spec", required=True)
    ap.add_argument("--out-json", required=True)
    ap.add_argument("--out-md", required=True)
    args = ap.parse_args()

    baseline = json.load(open(args.baseline, encoding="utf-8"))
    update = json.load(open(args.update, encoding="utf-8"))
    spec = json.load(open(args.spec, encoding="utf-8"))

    tz_off = float(spec.get("timezone_offset_hours", 8))
    w_start = parse_instant(spec["window_start"], tz_off)
    w_end = parse_instant(spec["window_end"], tz_off)
    jaccard_min = float(spec.get("dedup", {}).get("title_jaccard_min", 0.9))
    facets = spec.get("facets", [])
    sources_ok = spec.get("sources_succeeded", None)  # list or None=all

    # baseline index
    base_index = {"doi": {}, "arxiv": {}, "title_author": {}}
    for b in baseline:
        for kind, val in record_keys(b).items():
            base_index[kind].setdefault(val, b)

    # within-batch dedup: canonical = highest version_rank, then richest
    def richness(r):
        return (version_rank(r), 1 if r.get("abstract") else 0,
                1 if norm_doi(r.get("doi")) else 0, len(r.get("abstract") or ""))

    clusters = []  # list of record lists
    for rec in update:
        placed = False
        for cl in clusters:
            rep = cl[0]
            k1, k2 = record_keys(rec), record_keys(rep)
            same = any(k1.get(k) and k1[k] == k2.get(k) for k in ("doi", "arxiv", "title_author"))
            if not same:
                same = (first_author_surname(rec) == first_author_surname(rep)
                        and first_author_surname(rec)
                        and jaccard(norm_title(rec.get("title", "")), norm_title(rep.get("title", ""))) >= jaccard_min)
            if same:
                cl.append(rec)
                placed = True
                break
        if not placed:
            clusters.append([rec])

    items = []
    for cl in clusters:
        cl_sorted = sorted(cl, key=richness, reverse=True)
        canon = cl_sorted[0]
        dup_ids = [r["id"] for r in cl_sorted[1:]]
        indexed = parse_instant(canon.get("indexed_date"), tz_off)
        published = parse_instant(canon.get("published_date"), tz_off)
        date_missing = indexed is None
        in_window = (indexed is not None and w_start < indexed <= w_end)
        base_match, basis = match_baseline(canon, base_index, baseline, jaccard_min)
        rtype = fold(canon.get("type", ""))
        chain = [{"id": r["id"], "type": r.get("type"), "doi": norm_doi(r.get("doi")),
                  "arxiv_id": norm_arxiv(r.get("arxiv_id"))} for r in cl_sorted]
        if base_match is not None:
            chain.append({"id": base_match["id"], "type": base_match.get("type"),
                          "doi": norm_doi(base_match.get("doi")),
                          "arxiv_id": norm_arxiv(base_match.get("arxiv_id")),
                          "in_baseline": True})

        if not in_window and not date_missing:
            triage, why = "out_of_window", f"indexed {canon.get('indexed_date')} outside ({spec['window_start']}, {spec['window_end']}]"
        elif rtype in RETRACTION_TYPES or rtype in CORRECTION_TYPES:
            triage = "retraction_correction"
            why = f"{rtype} record" + (f" touching baseline {base_match['id']} ({basis})" if base_match else " in window batch")
        elif base_match is not None:
            if version_rank(canon) > version_rank(base_match):
                triage = "version_update"
                why = f"newer version of baseline {base_match['id']} ({basis}); chain linked, not a new discovery"
            else:
                triage = "previously_seen"
                why = f"matches baseline {base_match['id']} ({basis}), same version level"
        elif published is not None and published <= w_start and in_window:
            triage = "late_indexed"
            why = f"published {canon.get('published_date')} before window but indexed {canon.get('indexed_date')} inside it — database-lag backfill"
        else:
            triage = "genuinely_new"
            why = "no baseline match by DOI/arXiv/title keys; indexed inside window" if in_window else \
                  "no baseline match; indexed date missing — in-window status unproven"
        if dup_ids and triage not in ("out_of_window",):
            why += f"; absorbed {len(dup_ids)} duplicate export(s): {', '.join(dup_ids)}"

        grade, greason, gdetails = (None, None, None)
        if triage in ("genuinely_new", "version_update", "late_indexed", "retraction_correction"):
            grade, greason, gdetails = relevance_prescreen(canon, facets)
        alert = alert_decision(triage, grade, spec)
        dkey = record_keys(canon).get("doi") or record_keys(canon).get("arxiv") or record_keys(canon).get("title_author", canon["id"])
        alert_key = f"{dkey}|{triage}|{spec['window_end']}" if alert != "suppressed" else None
        items.append({
            "id": canon["id"], "title": canon.get("title"), "triage": triage,
            "triage_reason": why, "relevance_grade": grade,
            "relevance_reason": greason, "facet_matches": gdetails,
            "alert": alert, "alert_key": alert_key,
            "date_missing": date_missing, "version_chain": chain,
            "duplicate_ids": dup_ids,
            "metadata": {"doi": norm_doi(canon.get("doi")), "arxiv_id": norm_arxiv(canon.get("arxiv_id")),
                         "year": canon.get("year"), "journal": canon.get("journal"),
                         "type": canon.get("type"), "published_date": canon.get("published_date"),
                         "indexed_date": canon.get("indexed_date"), "source": canon.get("source")},
        })

    counts = {}
    for it in items:
        counts[it["triage"]] = counts.get(it["triage"], 0) + 1
    total_records = len(update)
    absorbed = sum(len(it["duplicate_ids"]) for it in items)
    reconciles = (len(items) + absorbed == total_records)

    all_sources = spec.get("sources", [])
    failed = [s for s in all_sources if sources_ok is not None and s not in sources_ok]
    if failed:
        watermark_decision = {"advance": False, "new_watermark": spec["window_start"],
                              "basis": f"sources failed: {', '.join(failed)} — watermark holds, interval stays open"}
    else:
        watermark_decision = {"advance": True, "new_watermark": spec["window_end"],
                              "basis": "all sources in spec succeeded"}

    run_id = hashlib.sha256(json.dumps(
        {"baseline": baseline, "update": update, "spec": spec},
        sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:16]

    run = {
        "run_id": run_id, "tracking_question": spec.get("tracking_question"),
        "window": {"start_exclusive": spec["window_start"], "end_inclusive": spec["window_end"],
                   "timezone_offset_hours": tz_off},
        "baseline_size": len(baseline), "window_records": total_records,
        "canonical_items": len(items), "duplicates_absorbed": absorbed,
        "counts_reconcile": reconciles, "triage_counts": counts,
        "items": items, "watermark_decision": watermark_decision,
        "alert_keys_emitted": [it["alert_key"] for it in items if it["alert_key"]],
    }
    with open(args.out_json, "w", encoding="utf-8") as f:
        json.dump(run, f, ensure_ascii=False, indent=2)

    lines = [f"# Tracking report — window ({spec['window_start']}, {spec['window_end']}]",
             f"\nQuestion: {spec.get('tracking_question')}",
             f"\nRun ID: `{run_id}` · baseline {len(baseline)} records · window batch {total_records} records "
             f"→ {len(items)} canonical items ({absorbed} duplicates absorbed) · counts reconcile: {reconciles}",
             "\n## Change summary\n"]
    for k in ("genuinely_new", "version_update", "retraction_correction", "late_indexed",
              "previously_seen", "duplicate", "out_of_window"):
        if counts.get(k):
            lines.append(f"- {k}: {counts[k]}")
    lines.append("\n## Items\n")
    for it in items:
        lines.append(f"### [{it['triage']}] {it['id']} — {it['title']}")
        lines.append(f"- Why: {it['triage_reason']}")
        if it["relevance_grade"]:
            lines.append(f"- Relevance: **{it['relevance_grade']}** — {it['relevance_reason']}")
        lines.append(f"- Alert: {it['alert']}" + (f" (key `{it['alert_key']}`)" if it["alert_key"] else ""))
        if len(it["version_chain"]) > 1:
            lines.append(f"- Version chain: {json.dumps(it['version_chain'], ensure_ascii=False)}")
        if it["date_missing"]:
            lines.append("- ⚠ indexed date missing — in-window status unproven")
    lines.append(f"\n## Watermark decision\n\nAdvance: {watermark_decision['advance']} → "
                 f"{watermark_decision['new_watermark']} ({watermark_decision['basis']})")
    with open(args.out_md, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")

    print(f"run {run_id}: {total_records} records -> {len(items)} items, counts={counts}, "
          f"reconcile={reconciles}, watermark_advance={watermark_decision['advance']}")


if __name__ == "__main__":
    main()
