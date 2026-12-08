#!/usr/bin/env python3
"""Driver for citation & fact verification (stdlib only).

Subcommands:
  init    --case /input/case.json --out-dir /app/output
          Write a provisional, contract-complete result.json (status
          partial) plus an empty ledger skeleton, so a deliverable
          exists from the first minute.
  extract --manuscript <file> --out <claims_draft.json>
          Sentence-level claim candidates with manuscript anchors,
          citation markers, number inventory and trigger flags
          (attribution/causal/superlative/significance wording).
          The reviewer confirms, splits or merges candidates into
          the ledger; the draft fixes the coverage denominator.
  audit   --manuscript <file> [--refs <file>] --out <audit.json>
          Mechanical citation-integrity audit (citation_audit.py)
          plus extended checks: probable duplicate references,
          bibliography completeness, DOI syntax, marker placement
          covering several numeric claims, narrative citations,
          and possible sample-size inconsistencies.
  build   --case <case.json> --ledger <ledger.json>
          [--audit <audit.json>] [--claims <claims_draft.json>]
          --out-dir /app/output
          Validate the ledger against hard verdict gates, recompute
          every numeric check arithmetically (rounding, percent
          base, unit, p/CI coherence), recompute the summary,
          fill every output_contract field into result.json, and
          write the artifact set. Any failure still writes a
          field-complete partial set; exit 2 only when the output
          directory is unwritable.
  verify  --out-dir /app/output [--case <case.json>]
          Independent recomputation: summary counts, verdict gates,
          contract completeness, correction traceability, and the
          no-invented-DOI rule. Exit 0 = PASS, 1 = FAIL.

Verdict gates (machine-enforced, see SKILL.md):
  supported        -> source anchor + verbatim excerpt present,
                      all four sub-checks recorded, cited source
                      existence not "not_found".
  partially_supported -> excerpt present + unsupported part named.
  unsupported      -> searched_scope lists the provided sources
                      actually searched; if a cited source was not
                      provided, unsupported is rejected (that is
                      unverifiable, not unsupported).
  contradicted     -> opposing excerpt present.
  unverifiable     -> missing material named explicitly.
  S1/S2 findings   -> endangered conclusion named.
  corrections      -> every S1/S2 claim carries a correction;
                      DOI strings in corrections must already
                      appear in the bibliography/sources.

Honest limits: the driver checks structure, arithmetic and
consistency of the ledger; it cannot judge whether an excerpt
semantically supports a claim — that remains the reviewer's
recorded judgment, made re-checkable by the anchors.
"""
import argparse
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import citation_audit as ca

VERDICTS = ["supported", "partially_supported", "unsupported",
            "contradicted", "unverifiable_from_provided_sources"]
SEVERITIES = ["S1", "S2", "S3", "S4"]
COVERAGE_CLASSES = ["factual_verification", "citation_support",
                    "method_design", "statistical_reporting",
                    "argument_chain", "academic_norms"]
DOI_RE = re.compile(r"10\.\d{4,9}/[^\s\"'<>)\]]+")

ATTRIBUTION = ["showed", "shows", "demonstrated", "demonstrates", "proved",
               "proves", "found", "reported", "reports", "revealed",
               "表明", "证明", "发现", "报道", "证实", "指出"]
CAUSAL = ["reduces", "reduced", "improves", "improved", "causes", "caused",
          "leads to", "led to", "increases", "increased", "decreases",
          "decreased", "prevents", "降低", "提高", "导致", "引起", "改善",
          "减少", "增加", "预防"]
SUPERLATIVE = ["first", "largest", "only", "highest", "lowest", "best",
               "首次", "最大", "唯一", "最高", "最低", "首个"]
SIGNIFICANCE = ["significant", "significantly", "显著"]


def load_json(path, default=None):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def write_json(path, obj):
    with open(path, "w", encoding="utf-8") as f:
        f.write(json.dumps(obj, ensure_ascii=False, indent=2) + "\n")


def case_contract(case):
    if not isinstance(case, dict):
        return "unknown", []
    case_id = case.get("case_id") or case.get("id") or "unknown"
    oc = case.get("output_contract") or case.get("output_fields") or []
    fields = []
    if isinstance(oc, dict):
        fields = list(oc.keys())
    elif isinstance(oc, list):
        for item in oc:
            if isinstance(item, str):
                fields.append(item)
            elif isinstance(item, dict):
                name = item.get("name") or item.get("field") or item.get("key")
                if name:
                    fields.append(name)
    return case_id, fields


# ---------------------------------------------------------------- extract

def split_sentences(text):
    protected = re.sub(r"(\d)\.(\d)", r"\1<DEC>\2", text)
    parts = re.split(r"(?<=[.!?。！？])\s+", protected)
    return [p.replace("<DEC>", ".").strip() for p in parts if p.strip()]


def extract_claims(text):
    body, _refs = ca.split_refs(text)
    sections = []
    current = {"title": "(preamble)", "paragraphs": []}
    sections.append(current)
    para = []
    for line in body.splitlines():
        m = re.match(r"^#{1,6}\s+(.*)$", line.strip())
        if m:
            if para:
                current["paragraphs"].append(" ".join(para))
                para = []
            current = {"title": m.group(1).strip(), "paragraphs": []}
            sections.append(current)
        elif line.strip():
            para.append(line.strip())
        else:
            if para:
                current["paragraphs"].append(" ".join(para))
                para = []
    if para:
        current["paragraphs"].append(" ".join(para))

    claims = []
    total_sentences = 0
    for sec in sections:
        for pi, ptext in enumerate(sec["paragraphs"], 1):
            for si, sent in enumerate(split_sentences(ptext), 1):
                total_sentences += 1
                markers = []
                for m in ca.NUMERIC_MARKER.finditer(sent):
                    markers.extend("[" + k + "]"
                                   for k in ca.expand_numeric(m.group(1)))
                for m in ca.AUTHOR_YEAR.finditer(sent):
                    markers.append(f"({m.group(1)}, {m.group(2)})")
                bare = ca.AUTHOR_YEAR.sub(" ", ca.NUMERIC_MARKER.sub(" ", sent))
                numbers = [n.strip().rstrip(",")
                           for n in ca.NUMBER_TOKEN.findall(bare) if n.strip()]
                numbers = [n for n in numbers
                           if not re.fullmatch(r"(?:19|20)\d{2}", n)]
                low = sent.lower()
                flags = []
                if markers:
                    flags.append("has_marker")
                if numbers:
                    flags.append("has_number")
                if any(w in low for w in ATTRIBUTION):
                    flags.append("attribution_verb")
                if any(w in low for w in CAUSAL):
                    flags.append("causal_verb")
                if any(w in low for w in SUPERLATIVE):
                    flags.append("superlative")
                if any(w in low for w in SIGNIFICANCE):
                    flags.append("significance_wording")
                if flags:
                    claims.append({
                        "claim_id": f"C{len(claims) + 1:03d}",
                        "claim_text": sent,
                        "manuscript_anchor":
                            f"MS §{sec['title']} ¶{pi} S{si}",
                        "markers": markers,
                        "numbers": numbers,
                        "flags": flags,
                        "status": "candidate",
                    })
    return {"total_sentences": total_sentences,
            "candidate_claims": len(claims), "claims": claims}


# ---------------------------------------------------------------- audit+

def extended_audit(body, refs_text, base):
    entries = ca.parse_entries(refs_text)
    extra_warnings = []
    extra_errors = []

    def norm_tokens(t):
        return set(re.findall(r"[a-z0-9]+", t.lower()))

    for i in range(len(entries)):
        for j in range(i + 1, len(entries)):
            a, b = entries[i], entries[j]
            if a["key"] == b["key"]:
                continue
            ta, tb = norm_tokens(a["text"]), norm_tokens(b["text"])
            if not ta or not tb:
                continue
            jac = len(ta & tb) / len(ta | tb)
            if jac >= 0.8:
                extra_warnings.append({
                    "type": "probable_duplicate_reference",
                    "keys": [a["key"], b["key"]],
                    "detail": f"entry texts are {jac:.2f} token-similar; "
                              "confirm whether one work is listed twice"})
    dois = []
    for e in entries:
        if not e["year"]:
            extra_warnings.append({
                "type": "incomplete_entry", "key": e["key"],
                "detail": "no year found in bibliography entry"})
        if len(e["text"].split()) < 6:
            extra_warnings.append({
                "type": "incomplete_entry", "key": e["key"],
                "detail": "entry is too short to identify a work "
                          "(authors/year/title/venue expected)"})
        for d in DOI_RE.findall(e["text"]):
            dois.append({"key": e["key"], "doi": d.rstrip(".,;")})
    for row in base.get("number_inventory", []):
        if len(row["numbers"]) >= 2 and len(set(row["markers"])) == 1:
            extra_warnings.append({
                "type": "marker_covers_multiple_numeric_claims",
                "sentence": row["sentence"][:160],
                "detail": "one marker group carries "
                          f"{len(row['numbers'])} numbers; confirm each "
                          "number is supported by that source"})
    narrative = re.findall(
        r"\b([A-Z][A-Za-z'’\-]+)\s*\(((?:19|20)\d{2})\)", body)
    if narrative:
        extra_warnings.append({
            "type": "narrative_citations_present",
            "count": len(narrative),
            "detail": "narrative citations (Surname (Year)) are not "
                      "resolved by the script layer; check them manually"})
    n_values = {}
    for m in re.finditer(r"\bn\s*=\s*(\d[\d,]*)", body):
        n_values.setdefault(m.group(1).replace(",", ""), []).append(
            body[max(0, m.start() - 40):m.start() + 12].replace("\n", " "))
    if len(n_values) > 1:
        extra_warnings.append({
            "type": "possible_sample_size_inconsistency",
            "values": {k: v[:3] for k, v in sorted(n_values.items())},
            "detail": "several distinct n values appear; adjudicate "
                      "whether they are subgroups or a contradiction"})
    base["extended"] = {"warnings": extra_warnings, "errors": extra_errors,
                        "dois_found": dois}
    return base


# ---------------------------------------------------------------- numeric

def parse_number(s):
    if s is None:
        return None
    m = re.search(r"-?\d[\d,]*(?:\.\d+)?", str(s))
    if not m:
        return None
    return float(m.group(0).replace(",", ""))


def decimals_of(s):
    m = re.search(r"\d+\.(\d+)", str(s))
    return len(m.group(1)) if m else 0


def norm_unit(u):
    return re.sub(r"\s+", "", str(u or "").lower())


def check_number(entry):
    """Recompute one number comparison. Returns (result, detail)."""
    claim_v = parse_number(entry.get("claim_value"))
    source_v = parse_number(entry.get("source_value"))
    if claim_v is None or source_v is None:
        return "unverifiable", "claim or source value missing/non-numeric"
    dec = entry.get("rounding_decimals")
    if dec is None:
        dec = decimals_of(entry.get("claim_value"))
    cu, su = norm_unit(entry.get("claim_unit")), norm_unit(entry.get("source_unit"))
    if cu and su and cu != su:
        return "mismatch", f"unit differs: claim '{cu}' vs source '{su}'"
    counts = entry.get("counts") or {}
    num, den = parse_number(counts.get("numerator")), parse_number(counts.get("denominator"))
    if num is not None and den:
        recomputed = 100.0 * num / den
        if round(recomputed, dec) != round(claim_v, dec):
            return ("mismatch",
                    f"percent base: {num:g}/{den:g} = {recomputed:.4g}%, "
                    f"claim says {claim_v:g}%")
        return "match", f"percent recomputed {num:g}/{den:g} = {recomputed:.4g}%"
    if round(source_v, dec) == round(claim_v, dec):
        return "match", f"source {source_v:g} rounds to claim {claim_v:g} at {dec} dp"
    return ("mismatch",
            f"source {source_v:g} does not round to claim {claim_v:g} at {dec} dp")


def check_p_ci(entry):
    """p/CI coherence for a significance assertion. (result, detail)"""
    sig = entry.get("claim_significant")
    if sig is None:
        return "na", "no significance assertion recorded"
    p = parse_number(entry.get("p_value"))
    ci = entry.get("ci") or []
    null_v = parse_number(entry.get("null_value"))
    if null_v is None:
        null_v = 0.0
    evidence = []
    coherent = None
    if p is not None:
        evidence.append(f"p={p:g}")
        coherent = (p < 0.05) == bool(sig)
    if len(ci) == 2:
        lo, hi = parse_number(ci[0]), parse_number(ci[1])
        if lo is not None and hi is not None:
            excludes = hi < null_v or lo > null_v
            evidence.append(f"CI [{lo:g}, {hi:g}] vs null {null_v:g}")
            ci_ok = excludes == bool(sig)
            coherent = ci_ok if coherent is None else (coherent and ci_ok)
    if coherent is None:
        return "unverifiable", "significance asserted but no p or CI recorded"
    if coherent:
        return "match", "significance wording coheres with " + ", ".join(evidence)
    return ("mismatch",
            "significance wording contradicts " + ", ".join(evidence))


# ---------------------------------------------------------------- gates

def run_gates(ledger):
    failures = []
    warnings = []
    sources = {s.get("source_id"): s for s in ledger.get("sources", [])}
    claims = ledger.get("claims", [])
    seen_ids = set()
    for c in claims:
        cid = c.get("claim_id", "?")
        if cid in seen_ids:
            failures.append(f"{cid}: duplicate claim_id")
        seen_ids.add(cid)
        if not (c.get("claim_text") or "").strip():
            failures.append(f"{cid}: claim_text empty")
        if not (c.get("manuscript_anchor") or "").strip():
            failures.append(f"{cid}: manuscript_anchor missing")
        verdict = c.get("verdict")
        if verdict is None:
            if not (c.get("unchecked_reason") or "").strip():
                failures.append(f"{cid}: no verdict and no unchecked_reason")
            continue
        if verdict not in VERDICTS:
            failures.append(f"{cid}: verdict '{verdict}' not in taxonomy")
            continue
        excerpt = (c.get("source_excerpt") or "").strip()
        anchor = (c.get("source_anchor") or "").strip()
        checks = c.get("checks") or {}
        if verdict in ("supported", "partially_supported", "contradicted"):
            if not excerpt:
                failures.append(f"{cid}: {verdict} without source_excerpt")
            if not anchor:
                failures.append(f"{cid}: {verdict} without source_anchor")
        if verdict == "supported":
            for name in ("scope_match", "strength_match",
                         "number_match", "quotation_match"):
                sub = checks.get(name) or {}
                if sub.get("result") not in ("match", "na"):
                    failures.append(
                        f"{cid}: supported but {name}="
                        f"{sub.get('result')!r} (must be match/na)")
            for sid in c.get("cited_sources", []):
                src = sources.get(sid)
                if src and src.get("existence_status") == "not_found_in_provided_material":
                    failures.append(
                        f"{cid}: supported cites {sid} whose existence "
                        "is not_found_in_provided_material")
        if verdict == "partially_supported":
            if not (c.get("unsupported_part") or "").strip():
                failures.append(
                    f"{cid}: partially_supported without unsupported_part")
        if verdict == "unsupported":
            searched = c.get("searched_scope") or []
            if not searched:
                failures.append(
                    f"{cid}: unsupported without searched_scope "
                    "(evidence of absence must name searched sources)")
            for sid in c.get("cited_sources", []):
                src = sources.get(sid)
                if src and src.get("material_available") == "not_provided":
                    failures.append(
                        f"{cid}: unsupported but cited source {sid} was "
                        "not provided — verdict must be unverifiable")
        if verdict == "unverifiable_from_provided_sources":
            if not (c.get("missing_material") or "").strip():
                failures.append(
                    f"{cid}: unverifiable without missing_material named")
        sev = c.get("severity")
        if sev in ("S1", "S2"):
            if not (c.get("endangered_conclusion") or "").strip():
                failures.append(
                    f"{cid}: {sev} without endangered_conclusion")
            if not (c.get("correction") or "").strip():
                failures.append(f"{cid}: {sev} without correction")
        if verdict == "contradicted" and sev in ("S3", "S4"):
            warnings.append(
                f"{cid}: contradicted graded {sev}; confirm the claim "
                "is not load-bearing")
        # numeric recomputation overrides the recorded number result
        nm = (checks.get("number_match") or {}).get("numbers") or []
        for i, entry in enumerate(nm):
            result, detail = check_number(entry)
            entry["recomputed_result"] = result
            entry["recomputed_detail"] = detail
            if result == "mismatch" and verdict == "supported":
                failures.append(
                    f"{cid}: number[{i}] recomputes as mismatch "
                    f"({detail}) but verdict is supported")
        pci = (checks.get("number_match") or {}).get("p_ci") or {}
        if pci:
            result, detail = check_p_ci(pci)
            pci["recomputed_result"] = result
            pci["recomputed_detail"] = detail
            if result == "mismatch":
                warnings.append(f"{cid}: p/CI incoherence — {detail}")
        # timeliness: claim period beyond source data period
        cp, sid0 = c.get("claim_period") or {}, (c.get("cited_sources") or [None])[0]
        src = sources.get(sid0) if sid0 else None
        if src and cp.get("end_year") and (src.get("data_period") or {}).get("end_year"):
            if cp["end_year"] > src["data_period"]["end_year"]:
                warnings.append(
                    f"{cid}: claim period ends {cp['end_year']} but "
                    f"{sid0} data ends {src['data_period']['end_year']}")
    # quantity-key conflicts across claims
    by_q = {}
    for c in claims:
        qk = c.get("quantity_key")
        if not qk:
            continue
        for entry in ((c.get("checks") or {}).get("number_match") or {}).get("numbers") or []:
            v = parse_number(entry.get("claim_value"))
            if v is not None:
                by_q.setdefault(qk, {})[c.get("claim_id")] = v
    for qk, vals in by_q.items():
        if len(set(vals.values())) > 1:
            warnings.append(
                f"quantity '{qk}' carries conflicting claim values: {vals}")
    # coverage resolution
    cov = ledger.get("coverage_checklist") or {}
    for cls in COVERAGE_CLASSES:
        v = cov.get(cls)
        if v is None:
            failures.append(f"coverage: class '{cls}' unresolved")
        elif isinstance(v, str) and v.startswith("not_checked") and ":" not in v:
            failures.append(f"coverage: '{cls}' not_checked without reason")
    # corrections must not invent DOIs
    known_dois = set()
    for s in ledger.get("sources", []):
        known_dois.update(d.rstrip(".,;") for d in DOI_RE.findall(
            json.dumps(s, ensure_ascii=False)))
    for c in claims:
        for d in DOI_RE.findall(c.get("correction") or ""):
            if d.rstrip(".,;") not in known_dois:
                failures.append(
                    f"{c.get('claim_id')}: correction cites DOI {d} "
                    "absent from provided sources (invented citation)")
    return failures, warnings


def compute_summary(ledger, claims_draft=None):
    claims = ledger.get("claims", [])
    verdict_counts = {v: 0 for v in VERDICTS}
    severity_counts = {s: 0 for s in SEVERITIES}
    unchecked = []
    numbers_total = numbers_dispositioned = 0
    for c in claims:
        v = c.get("verdict")
        if v in verdict_counts:
            verdict_counts[v] += 1
        else:
            unchecked.append(c.get("claim_id"))
        if c.get("severity") in severity_counts:
            severity_counts[c["severity"]] += 1
        for entry in ((c.get("checks") or {}).get("number_match") or {}).get("numbers") or []:
            numbers_total += 1
            if entry.get("recomputed_result") in ("match", "mismatch"):
                numbers_dispositioned += 1
    findings = ledger.get("findings", [])
    for f in findings:
        if f.get("severity") in severity_counts:
            severity_counts[f["severity"]] += 1
    summary = {
        "claims_total": len(claims),
        "claims_with_verdict": len(claims) - len(unchecked),
        "unchecked_claims": unchecked,
        "verdict_counts": verdict_counts,
        "severity_counts": severity_counts,
        "findings_total": len(findings),
        "numbers_total": numbers_total,
        "numbers_dispositioned": numbers_dispositioned,
        "sources_total": len(ledger.get("sources", [])),
        "sources_by_material": {},
    }
    for s in ledger.get("sources", []):
        k = s.get("material_available", "unknown")
        summary["sources_by_material"][k] = \
            summary["sources_by_material"].get(k, 0) + 1
    if claims_draft:
        summary["candidate_claims_extracted"] = claims_draft.get("candidate_claims")
        summary["total_sentences"] = claims_draft.get("total_sentences")
    return summary


# ---------------------------------------------------------------- contract

ALIASES = {
    "ledger": ["verification_ledger", "claims", "claim_ledger", "ledger_rows"],
    "findings": ["issues", "problems", "finding_list", "review_findings"],
    "corrections": ["correction_list", "fixes", "recommendations",
                    "suggested_corrections", "revisions"],
    "coverage": ["coverage_checklist", "coverage", "checklist"],
    "report": ["review_report", "report_markdown", "report", "audit_report"],
    "summary": ["summary", "statistics", "counts", "overview"],
    "sources": ["sources", "source_inventory", "references_checked"],
    "uncertainties": ["uncertainties", "uncertainty", "limitations"],
    "unchecked": ["unchecked_items", "pending_review", "to_review"],
    "status": ["status", "completion_status", "result_status"],
    "audit": ["mechanical_audit", "citation_audit", "integrity_audit"],
}


def fill_contract(payload, fields):
    """Return (filled_dict, unfilled). Exact -> alias -> substring."""
    filled, unfilled = {}, []
    canon = {}
    for key, val in payload.items():
        canon[key] = val
        for alias in ALIASES.get(key, []):
            canon.setdefault(alias, val)
    for field in fields:
        if field in canon:
            filled[field] = canon[field]
            continue
        low = field.lower()
        hit = None
        for key, val in canon.items():
            if key.lower() in low or low in key.lower():
                hit = val
                break
        if hit is not None:
            filled[field] = hit
        else:
            unfilled.append(field)
    return filled, unfilled


def findings_markdown(ledger, summary):
    lines = ["# Citation & fact verification — findings", ""]
    lines.append(f"Claims: {summary['claims_total']} "
                 f"(with verdict: {summary['claims_with_verdict']}); "
                 f"verdicts: {summary['verdict_counts']}; "
                 f"severity: {summary['severity_counts']}.")
    lines.append("")
    lines.append("## Claim ledger (summary view)")
    lines.append("")
    lines.append("| ID | Anchor | Verdict | Severity | Correction |")
    lines.append("|---|---|---|---|---|")
    for c in ledger.get("claims", []):
        lines.append(
            f"| {c.get('claim_id')} | {c.get('manuscript_anchor','')} | "
            f"{c.get('verdict') or 'unchecked'} | {c.get('severity') or '—'} | "
            f"{(c.get('correction') or '—')[:120]} |")
    lines.append("")
    lines.append("## Findings")
    lines.append("")
    for f in ledger.get("findings", []):
        lines.append(
            f"- **{f.get('finding_id')}** [{f.get('severity')}] "
            f"{f.get('type')}: {f.get('detail','')} "
            f"(anchors: {'; '.join(f.get('anchors') or [])}; "
            f"claims: {', '.join(f.get('related_claims') or [])}) "
            f"Correction: {f.get('correction','')}")
    lines.append("")
    lines.append("## Coverage checklist")
    lines.append("")
    for cls in COVERAGE_CLASSES:
        lines.append(f"- {cls}: {(ledger.get('coverage_checklist') or {}).get(cls)}")
    return "\n".join(lines) + "\n"


def corrections_markdown(ledger):
    lines = ["# Correction list (traceable to ledger rows)", ""]
    order = {"S1": 0, "S2": 1, "S3": 2, "S4": 3}
    items = []
    for c in ledger.get("claims", []):
        if (c.get("correction") or "").strip():
            items.append((order.get(c.get("severity"), 4),
                          f"- [{c.get('severity')}] {c.get('claim_id')} "
                          f"({c.get('manuscript_anchor','')}): "
                          f"{c.get('correction')}"))
    for f in ledger.get("findings", []):
        if (f.get("correction") or "").strip():
            items.append((order.get(f.get("severity"), 4),
                          f"- [{f.get('severity')}] {f.get('finding_id')}: "
                          f"{f.get('correction')}"))
    lines.extend(t for _o, t in sorted(items))
    if not items:
        lines.append("No corrections required by the recorded verdicts.")
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------- commands

def cmd_init(args):
    case = load_json(args.case, {}) if args.case else {}
    case_id, fields = case_contract(case)
    os.makedirs(args.out_dir, exist_ok=True)
    result = {"case_id": case_id, "status": "partial",
              "provisional": True,
              "unfilled_contract_fields": fields,
              "note": "provisional result written by init; run extract, "
                      "audit, fill the ledger, then build"}
    for f in fields:
        result[f] = None
    write_json(os.path.join(args.out_dir, "result.json"), result)
    skeleton = {"case_id": case_id,
                "manuscript": {"id": "MS", "title": "", "version_or_file": ""},
                "sources": [], "claims": [], "findings": [],
                "coverage_checklist": {c: None for c in COVERAGE_CLASSES},
                "uncertainties": [], "unchecked_items": []}
    write_json(os.path.join(args.out_dir, "ledger.json"), skeleton)
    print(f"init: provisional result.json + ledger skeleton in {args.out_dir} "
          f"(case_id={case_id}, contract fields={len(fields)})")
    return 0


def cmd_extract(args):
    with open(args.manuscript, encoding="utf-8") as f:
        text = f.read()
    draft = extract_claims(text)
    draft["manuscript"] = args.manuscript
    write_json(args.out, draft)
    print(f"extract: {draft['candidate_claims']} candidate claims from "
          f"{draft['total_sentences']} sentences -> {args.out}")
    return 0


def cmd_audit(args):
    with open(args.manuscript, encoding="utf-8") as f:
        text = f.read()
    if args.refs:
        with open(args.refs, encoding="utf-8") as f:
            refs_text = f.read()
        body = text
    else:
        body, refs_text = ca.split_refs(text)
    report = ca.audit(body, refs_text)
    report = extended_audit(body, refs_text, report)
    report["manuscript"] = args.manuscript
    write_json(args.out, report)
    print(f"audit: pass={report['pass']} errors={len(report['errors'])} "
          f"warnings={len(report['warnings'])} "
          f"extended_warnings={len(report['extended']['warnings'])} -> {args.out}")
    return 0 if report["pass"] else 1


def build_payload(ledger, audit, summary, status):
    return {
        "ledger": ledger.get("claims", []),
        "findings": ledger.get("findings", []),
        "corrections": corrections_markdown(ledger),
        "coverage": ledger.get("coverage_checklist", {}),
        "report": findings_markdown(ledger, summary),
        "summary": summary,
        "sources": ledger.get("sources", []),
        "uncertainties": ledger.get("uncertainties", []),
        "unchecked": ledger.get("unchecked_items", []) +
                     summary.get("unchecked_claims", []),
        "status": status,
        "audit": audit or {},
    }


def cmd_build(args):
    try:
        os.makedirs(args.out_dir, exist_ok=True)
        probe = os.path.join(args.out_dir, ".writable")
        with open(probe, "w") as f:
            f.write("x")
        os.remove(probe)
    except Exception as e:
        print(f"build: output directory unwritable: {e}", file=sys.stderr)
        return 2
    case = load_json(args.case, {}) if args.case else {}
    case_id, fields = case_contract(case)
    ledger = load_json(args.ledger)
    problems = []
    if ledger is None:
        ledger = {"sources": [], "claims": [], "findings": [],
                  "coverage_checklist": {}, "uncertainties": [],
                  "unchecked_items": []}
        problems.append(f"ledger {args.ledger} unreadable; empty ledger used")
    audit = load_json(args.audit) if args.audit else None
    draft = load_json(args.claims) if args.claims else None

    failures, warnings = run_gates(ledger)
    failures = problems + failures
    summary = compute_summary(ledger, draft)
    if draft and summary["claims_total"] < (draft.get("candidate_claims") or 0):
        warnings.append(
            f"ledger has {summary['claims_total']} claims but extraction "
            f"found {draft.get('candidate_claims')} candidates; merged/"
            "dropped candidates must be accounted for")
    payload = build_payload(ledger, audit, summary, "partial")
    filled, unfilled = fill_contract(payload, fields)
    status = "completed" if (not failures and not unfilled
                              and not summary["unchecked_claims"]) else "partial"
    payload["status"] = status
    filled, unfilled = fill_contract(payload, fields)

    result = {"case_id": case_id, "status": status,
              "summary": summary,
              "ledger": ledger.get("claims", []),
              "findings": ledger.get("findings", []),
              "sources": ledger.get("sources", []),
              "coverage_checklist": ledger.get("coverage_checklist", {}),
              "uncertainties": ledger.get("uncertainties", []),
              "unchecked_items": payload["unchecked"],
              "gate_failures": failures, "gate_warnings": warnings,
              "unfilled_contract_fields": unfilled}
    result.update(filled)
    result["case_id"] = case_id
    result["status"] = status
    write_json(os.path.join(args.out_dir, "result.json"), result)
    write_json(os.path.join(args.out_dir, "ledger.json"), ledger)
    if audit is not None:
        write_json(os.path.join(args.out_dir, "audit.json"), audit)
    with open(os.path.join(args.out_dir, "findings.md"), "w", encoding="utf-8") as f:
        f.write(findings_markdown(ledger, summary))
    with open(os.path.join(args.out_dir, "corrections.md"), "w", encoding="utf-8") as f:
        f.write(corrections_markdown(ledger))
    with open(os.path.join(args.out_dir, "verification_report.md"), "w",
              encoding="utf-8") as f:
        f.write(findings_markdown(ledger, summary))
        f.write("\n## Gate failures\n\n")
        f.write("\n".join(f"- {x}" for x in failures) or "- none")
        f.write("\n\n## Gate warnings\n\n")
        f.write("\n".join(f"- {x}" for x in warnings) or "- none")
        f.write(f"\n\nStatus: {status}; unfilled contract fields: "
                f"{unfilled or 'none'}.\n")
    ok = not failures and not unfilled
    print(f"SELF_CHECK: {'PASS' if ok else 'FAIL'} status={status} "
          f"claims={summary['claims_total']} "
          f"verdicts={summary['verdict_counts']} "
          f"gate_failures={len(failures)} unfilled={unfilled}")
    for x in failures:
        print(f"  FAIL {x}")
    for x in warnings:
        print(f"  WARN {x}")
    return 0


def cmd_verify(args):
    result = load_json(os.path.join(args.out_dir, "result.json"))
    ledger = load_json(os.path.join(args.out_dir, "ledger.json"))
    if result is None or ledger is None:
        print("VERIFY: FAIL result.json or ledger.json unreadable")
        return 1
    problems = []
    failures, _warnings = run_gates(ledger)
    problems.extend(failures)
    summary = compute_summary(ledger)
    stored = result.get("summary") or {}
    for key in ("claims_total", "claims_with_verdict", "verdict_counts",
                "severity_counts", "numbers_total", "numbers_dispositioned"):
        if stored.get(key) != summary.get(key):
            problems.append(
                f"summary.{key}: stored {stored.get(key)!r} != "
                f"recomputed {summary.get(key)!r}")
    if args.case:
        case = load_json(args.case, {})
        _cid, fields = case_contract(case)
        for f in fields:
            if f not in result:
                problems.append(f"contract field '{f}' missing from result.json")
    if result.get("status") == "completed" and problems:
        problems.append("status=completed but verification problems exist")
    for name in ("findings.md", "corrections.md", "verification_report.md"):
        if not os.path.exists(os.path.join(args.out_dir, name)):
            problems.append(f"artifact {name} missing")
    if problems:
        print("VERIFY: FAIL")
        for p in problems:
            print(f"  FAIL {p}")
        return 1
    print(f"VERIFY: PASS claims={summary['claims_total']} "
          f"verdicts={summary['verdict_counts']} status={result.get('status')}")
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("init")
    p.add_argument("--case", default=None)
    p.add_argument("--out-dir", required=True)
    p = sub.add_parser("extract")
    p.add_argument("--manuscript", required=True)
    p.add_argument("--out", required=True)
    p = sub.add_parser("audit")
    p.add_argument("--manuscript", required=True)
    p.add_argument("--refs", default=None)
    p.add_argument("--out", required=True)
    p = sub.add_parser("build")
    p.add_argument("--case", default=None)
    p.add_argument("--ledger", required=True)
    p.add_argument("--audit", default=None)
    p.add_argument("--claims", default=None)
    p.add_argument("--out-dir", required=True)
    p = sub.add_parser("verify")
    p.add_argument("--out-dir", required=True)
    p.add_argument("--case", default=None)
    args = ap.parse_args()
    return {"init": cmd_init, "extract": cmd_extract, "audit": cmd_audit,
            "build": cmd_build, "verify": cmd_verify}[args.cmd](args)


if __name__ == "__main__":
    sys.exit(main())
