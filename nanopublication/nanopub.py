#!/usr/bin/env python3
"""Nanopublication builder + validator (stdlib only).

Reads claim records JSON, validates each claim (provenance, grounding,
atomicity, strength fidelity, source metadata, duplicates), and serializes
valid-or-flagged claims as nanopublications in TriG (Head / Assertion /
Provenance / PublicationInfo graphs) plus a JSON mirror and a validation
report.

Input schema (see templates/claim-record.template.json):
{
  "case_id": "…",
  "source": {"source_id": "paper-1", "title": "…", "authors": ["…"],
             "year": 2024, "doi": "10.…", "version": "…"},
  "claims": [
    {"id": "c001",
     "assertion_text": "one atomic claim, hedges preserved",
     "subject":   {"label": "…", "iri": "…", "grounding": "source|ontology|ungrounded"},
     "predicate": {"label": "increases", "iri": "…", "grounding": "vocabulary"},
     "object":    {"label": "…", "iri": "…", "grounding": "source"},
     "qualifiers": {"organism": "…", "conditions": "…", "hedge": "suggests"},
     "evidence": [{"source_id": "paper-1", "locator": "p-014",
                   "quote": "short verbatim fragment",
                   "evidence_type": "direct|indirect"}],
     "confidence": {"level": "high|medium|low", "basis": "why"}}
  ]
}

Local nanopub URIs use urn:nanopub:local:… — they are placeholders, NOT
minted trusty URIs. The report says so explicitly.

Exit codes: 0 = all claims clean; 1 = validation flags present (outputs
still written); 2 = input unreadable / schema-broken (no outputs faked).
"""
import argparse, hashlib, json, re, sys
from pathlib import Path

# Controlled predicate vocabulary (label -> IRI stub + direction note).
# IRIs use a local namespace unless the claim record supplies a real one;
# a supplied IRI always wins and is never rewritten.
PREDICATES = {
    "increases": "subject raises object (magnitude/direction per source)",
    "decreases": "subject lowers object",
    "inhibits": "subject inhibits object activity/process",
    "activates": "subject activates object",
    "associated_with": "correlation/association only; never upgrade to causes",
    "causes": "ONLY when the source itself makes a causal claim",
    "improves": "subject improves metric object (baseline in qualifiers)",
    "outperforms": "subject outperforms object on a metric (metric in qualifiers)",
    "measures": "subject (metric/method) measures object",
    "part_of": "subject is part of object (component -> whole)",
    "derived_from": "subject derived from object (derived -> origin)",
    "supports": "subject evidence/claim supports object claim",
    "contradicts": "subject claim contradicts object claim (keep both)",
    "binds": "subject binds object",
    "treats": "subject treats object condition (efficacy wording per source)",
}
STRONG_WORDS = ["proves", "proven", "causes", "caused", "always", "never",
                "demonstrates conclusively", "establishes that", "证明", "必然", "导致"]
HEDGE_WORDS = ["may", "might", "suggests", "suggested", "associated", "appears",
               "possibly", "could", "似乎", "可能", "提示", "相关"]
CONJUNCTION_HINTS = [" and ", "以及", "并且", "同时", "; ", "；"]


def term_iri(term, kind):
    if term.get("iri"):
        return term["iri"], "supplied"
    label = (term.get("label") or "").strip()
    slug = re.sub(r"[^A-Za-z0-9]+", "-", label).strip("-").lower() or "unnamed"
    return f"urn:nanopub:local:term:{slug}", "local-placeholder"


def esc(s):
    return str(s).replace("\\", "\\\\").replace('"', '\\"').replace("\n", " ")


def validate_claim(c, source, seen_keys):
    flags = []  # (severity, code, message)
    cid = c.get("id", "<missing-id>")
    if not c.get("id"):
        flags.append(("error", "missing_id", "claim has no id"))
    text = (c.get("assertion_text") or "").strip()
    if not text:
        flags.append(("error", "missing_assertion_text", "assertion_text is empty"))
    # --- structure / atomicity ---
    for part in ("subject", "predicate", "object"):
        t = c.get(part)
        if not isinstance(t, dict) or not (t.get("label") or "").strip():
            flags.append(("error", f"missing_{part}", f"{part} missing or unlabeled"))
    pred_label = ((c.get("predicate") or {}).get("label") or "").strip()
    if pred_label and pred_label not in PREDICATES:
        flags.append(("warning", "predicate_outside_vocabulary",
                      f"predicate '{pred_label}' not in controlled vocabulary; map it or justify it"))
    if c.get("extra_triples"):
        flags.append(("error", "compound_assertion",
                      f"claim carries {len(c['extra_triples'])} extra triple(s); split into one nanopub per assertion"))
    low = text.lower()
    hits = [p for p in PREDICATES if p.replace("_", " ") in low or p in low]
    conj = any(h in low or h in text for h in CONJUNCTION_HINTS)
    if conj and len(set(hits)) >= 2:
        flags.append(("warning", "possible_compound",
                      f"assertion text joins multiple predicates {sorted(set(hits))} with a conjunction; check atomization"))
    # --- grounding ---
    for part in ("subject", "object"):
        t = c.get(part) or {}
        g = t.get("grounding")
        if g == "ungrounded" or (g is None and not t.get("iri")):
            flags.append(("warning", "ungrounded_term",
                          f"{part} '{t.get('label','?')}' is not grounded to source vocabulary or an ontology IRI"))
        if g == "ontology" and not t.get("iri"):
            flags.append(("warning", "ontology_without_iri",
                          f"{part} claims ontology grounding but supplies no IRI"))
    # --- provenance / evidence ---
    ev = c.get("evidence")
    if not ev:
        flags.append(("error", "missing_provenance",
                      "no evidence anchors: assertion cannot be traced to the source"))
    else:
        for i, e in enumerate(ev):
            if not (e.get("locator") or "").strip():
                flags.append(("error", "evidence_without_locator",
                              f"evidence[{i}] has no locator (page/paragraph/table/figure)"))
            if not (e.get("quote") or "").strip():
                flags.append(("warning", "evidence_without_quote",
                              f"evidence[{i}] has no verbatim quote; minimal-sufficiency cannot be checked"))
            if e.get("source_id") and source.get("source_id") and e["source_id"] != source["source_id"]:
                flags.append(("warning", "evidence_source_mismatch",
                              f"evidence[{i}] cites {e['source_id']} but case source is {source['source_id']}"))
        types = {e.get("evidence_type") for e in ev}
        if types == {"indirect"}:
            flags.append(("warning", "indirect_evidence_only",
                          "only indirect evidence: mark the assertion as inferred, not directly stated"))
    # --- strength fidelity ---
    quotes = " ".join((e.get("quote") or "") for e in (ev or [])).lower()
    hedge_in_source = any(h in quotes for h in HEDGE_WORDS) or (c.get("qualifiers") or {}).get("hedge")
    strong_in_claim = [w for w in STRONG_WORDS if w in low]
    if hedge_in_source and strong_in_claim:
        flags.append(("error", "strength_upgrade",
                      f"source is hedged but assertion uses strong wording {strong_in_claim}; restore the hedge"))
    if pred_label == "causes" and "associated" in quotes and "caus" not in quotes:
        flags.append(("error", "causal_upgrade",
                      "predicate 'causes' but evidence only states association"))
    # --- source metadata ---
    for field in ("title", "authors", "year"):
        if not source.get(field):
            flags.append(("warning", "source_metadata_missing",
                          f"source.{field} missing; traceability chain is incomplete"))
            break
    # --- duplicate detection ---
    key = None
    if c.get("subject") and c.get("object") and pred_label:
        key = (str(c["subject"].get("label", "")).lower(), pred_label,
               str(c["object"].get("label", "")).lower())
        if key in seen_keys:
            flags.append(("warning", "duplicate_assertion",
                          f"same subject/predicate/object as {seen_keys[key]}; merge or differentiate by qualifiers"))
        else:
            seen_keys[key] = cid
    return flags


def build_trig(case_id, source, claims):
    out = []
    out.append("# Nanopublications generated by nanopub.py")
    out.append("# Local URIs (urn:nanopub:local:…) are placeholders, not minted trusty URIs.")
    out.append("@prefix np: <http://www.nanopub.org/nschema#> .")
    out.append("@prefix dcterms: <http://purl.org/dc/terms/> .")
    out.append("@prefix prov: <http://www.w3.org/ns/prov#> .")
    out.append("@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .")
    out.append("@prefix xsd: <http://www.w3.org/2001/XMLSchema#> .")
    out.append("")
    for c in claims:
        cid = c.get("id", "unnamed")
        base = f"urn:nanopub:local:{case_id}:{cid}"
        s_iri, _ = term_iri(c.get("subject") or {}, "subject")
        p_label = ((c.get("predicate") or {}).get("label") or "").strip()
        p_iri = (c.get("predicate") or {}).get("iri") or f"urn:nanopub:local:predicate:{p_label or 'unnamed'}"
        o_iri, _ = term_iri(c.get("object") or {}, "object")
        out.append(f"<{base}> {{")
        out.append(f"  <{base}> a np:Nanopublication ;")
        out.append(f"    np:hasAssertion <{base}#assertion> ;")
        out.append(f"    np:hasProvenance <{base}#provenance> ;")
        out.append(f"    np:hasPublicationInfo <{base}#pubinfo> .")
        out.append("}")
        out.append(f"<{base}#assertion> {{")
        out.append(f'  <{s_iri}> <{p_iri}> <{o_iri}> .')
        out.append(f'  <{s_iri}> rdfs:label "{esc((c.get("subject") or {}).get("label",""))}" .')
        out.append(f'  <{o_iri}> rdfs:label "{esc((c.get("object") or {}).get("label",""))}" .')
        out.append(f'  <{base}#assertion> dcterms:description "{esc(c.get("assertion_text",""))}" .')
        q = c.get("qualifiers") or {}
        for k, v in q.items():
            if v:
                out.append(f'  <{base}#assertion> <urn:nanopub:local:qualifier:{k}> "{esc(v)}" .')
        out.append("}")
        out.append(f"<{base}#provenance> {{")
        for e in c.get("evidence") or []:
            out.append(f"  <{base}#assertion> prov:wasDerivedFrom <urn:nanopub:local:source:{esc(e.get('source_id') or source.get('source_id','unknown'))}> ;")
            out.append(f'    <urn:nanopub:local:evidenceLocator> "{esc(e.get("locator",""))}" ;')
            out.append(f'    <urn:nanopub:local:evidenceQuote> "{esc(e.get("quote",""))}" ;')
            out.append(f'    <urn:nanopub:local:evidenceType> "{esc(e.get("evidence_type","direct"))}" .')
        if not c.get("evidence"):
            out.append(f'  <{base}#assertion> <urn:nanopub:local:provenanceStatus> "missing — flagged, not publishable as-is" .')
        out.append("}")
        out.append(f"<{base}#pubinfo> {{")
        out.append(f'  <{base}> dcterms:source "{esc(source.get("title",""))}" .')
        if source.get("doi"):
            out.append(f'  <{base}> <urn:nanopub:local:sourceDoi> "{esc(source["doi"])}" .')
        if source.get("year"):
            out.append(f'  <{base}> dcterms:issued "{esc(source["year"])}"^^xsd:gYear .')
        for a in source.get("authors") or []:
            out.append(f'  <{base}> dcterms:creator "{esc(a)}" .')
        conf = c.get("confidence") or {}
        if conf.get("level"):
            out.append(f'  <{base}> <urn:nanopub:local:confidenceLevel> "{esc(conf["level"])}" ;')
            out.append(f'    <urn:nanopub:local:confidenceBasis> "{esc(conf.get("basis",""))}" .')
        out.append("}")
        out.append("")
    return "\n".join(out)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("input", help="claim records JSON")
    ap.add_argument("--out-dir", default="out")
    args = ap.parse_args()
    try:
        data = json.loads(Path(args.input).read_text(encoding="utf-8"))
    except Exception as e:
        print(f"input unreadable: {e}", file=sys.stderr)
        return 2
    if not isinstance(data, dict) or not isinstance(data.get("claims"), list):
        print("input must be an object with a 'claims' list", file=sys.stderr)
        return 2
    case_id = data.get("case_id") or "case"
    source = data.get("source") or {}
    claims = data["claims"]
    seen = {}
    report_claims = []
    n_err = n_warn = 0
    for c in claims:
        flags = validate_claim(c, source, seen)
        errs = [f for f in flags if f[0] == "error"]
        warns = [f for f in flags if f[0] == "warning"]
        n_err += len(errs); n_warn += len(warns)
        report_claims.append({
            "id": c.get("id"), "assertion_text": c.get("assertion_text"),
            "status": "flagged" if flags else "clean",
            "publishable": not errs,
            "flags": [{"severity": s, "code": code, "message": m} for s, code, m in flags],
        })
    outdir = Path(args.out_dir); outdir.mkdir(parents=True, exist_ok=True)
    trig = build_trig(case_id, source, claims)
    (outdir / "nanopubs.trig").write_text(trig, encoding="utf-8")
    mirror = {"case_id": case_id, "source": source,
              "uri_note": "urn:nanopub:local URIs are placeholders, not minted trusty URIs",
              "nanopublications": [
                  {"id": c.get("id"), "uri": f"urn:nanopub:local:{case_id}:{c.get('id')}",
                   "assertion_text": c.get("assertion_text"),
                   "subject": c.get("subject"), "predicate": c.get("predicate"),
                   "object": c.get("object"), "qualifiers": c.get("qualifiers") or {},
                   "evidence": c.get("evidence") or [], "confidence": c.get("confidence") or {}}
                  for c in claims]}
    (outdir / "nanopubs.json").write_text(json.dumps(mirror, ensure_ascii=False, indent=2), encoding="utf-8")
    report = {"case_id": case_id, "claims_total": len(claims),
              "claims_clean": sum(1 for r in report_claims if r["status"] == "clean"),
              "claims_publishable": sum(1 for r in report_claims if r["publishable"]),
              "errors": n_err, "warnings": n_warn,
              "input_sha256": hashlib.sha256(Path(args.input).read_bytes()).hexdigest(),
              "claims": report_claims}
    (outdir / "validation_report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    lines = [f"# Nanopublication validation report — {case_id}", "",
             f"- claims: {report['claims_total']} (clean {report['claims_clean']}, publishable {report['claims_publishable']})",
             f"- errors: {n_err}, warnings: {n_warn}",
             "- Local URIs are placeholders, not minted trusty URIs.", ""]
    for r in report_claims:
        lines.append(f"## {r['id']} — {r['status']}")
        lines.append(f"> {r['assertion_text']}")
        for f in r["flags"]:
            lines.append(f"- [{f['severity']}] {f['code']}: {f['message']}")
        if not r["flags"]:
            lines.append("- no flags")
        lines.append("")
    (outdir / "validation_report.md").write_text("\n".join(lines), encoding="utf-8")
    print(f"claims={len(claims)} clean={report['claims_clean']} publishable={report['claims_publishable']} errors={n_err} warnings={n_warn}")
    print(f"wrote {outdir}/nanopubs.trig, nanopubs.json, validation_report.json/.md")
    return 1 if (n_err or n_warn) else 0


if __name__ == "__main__":
    sys.exit(main())
