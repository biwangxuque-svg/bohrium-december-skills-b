#!/usr/bin/env python3
"""Patent & technical-literature search: mechanical analysis engine.

Takes a JSON list of patent / technical-literature records and produces:
  - exact-duplicate detection by normalized publication number, with
    field-level merge provenance and conflict listing;
  - family grouping with stated basis (family_id > shared priority >
    provisional normalized-title + first-inventor), simple-family
    semantics, same-title/different-inventor guard;
  - counts by jurisdiction and document type (kind-code aware);
  - timeline summaries (families by earliest priority year,
    publications by year, technical literature by year);
  - keyword and IPC/CPC frequency tables (with subclass rollup);
  - assignee landscape at family level;
  - legal-status table (values only as stated in the records,
    conflicts and unknowns flagged, never inferred);
  - a dedup report and a human-readable search report.

Standard library only. Deterministic: same input -> byte-identical
output. Usage:

    python3 patent_search.py analyze sample/patent_records.json \
        --out-dir out/

Outputs in --out-dir: families.json, analysis.json, search_report.md.
"""

import argparse
import json
import re
import sys
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path

# ---------------------------------------------------------------------------
# Normalization helpers
# ---------------------------------------------------------------------------

NUMBER_RE = re.compile(r"^([A-Z]{2})(\d{4,})")


def normalize_number(raw):
    """Normalize a patent number for matching.

    Returns dict(jurisdiction, serial, kind_code, key, parseable).
    The display form is never altered; this is a match key only.
    """
    if not raw:
        return {"jurisdiction": None, "serial": None, "kind_code": None,
                "key": None, "parseable": False}
    cleaned = re.sub(r"[\s\-./]", "", str(raw)).upper()
    m = NUMBER_RE.match(cleaned)
    if not m:
        return {"jurisdiction": None, "serial": None, "kind_code": None,
                "key": cleaned, "parseable": False}
    juris, serial = m.group(1), m.group(2)
    rest = cleaned[m.end():]
    kind = rest if re.fullmatch(r"[A-Z]\d?", rest or "") else (rest or None)
    key = f"{juris}{serial}{kind or ''}"
    return {"jurisdiction": juris, "serial": serial, "kind_code": kind,
            "key": key, "parseable": True}


def fold_text(text):
    """Unicode-fold, lowercase, punctuation -> space. Match keys only."""
    if not text:
        return ""
    folded = unicodedata.normalize("NFKD", str(text))
    folded = "".join(c for c in folded if not unicodedata.combining(c))
    folded = re.sub(r"[^a-z0-9]+", " ", folded.lower())
    return re.sub(r"\s+", " ", folded).strip()


def first_inventor_surname(record):
    inventors = record.get("inventors") or []
    if not inventors:
        return ""
    name = str(inventors[0]).strip()
    # "Zhang Wei" / "ZHANG, Wei" / "Wei Zhang" -> take first token, folded.
    token = re.split(r"[\s,]+", name)[0]
    return fold_text(token)


def year_of(date_str):
    if not date_str:
        return None
    m = re.search(r"(19|20)\d{2}", str(date_str))
    return int(m.group(0)) if m else None


def doc_type_of(record):
    """Kind-code aware document type. Never pools grants with publications."""
    kind = (normalize_number(record.get("publication_number"))["kind_code"] or "")
    juris = record.get("jurisdiction") or ""
    if kind == "U":
        return "utility_model"
    if kind == "S":
        return "design"
    if kind.startswith("B"):
        return "granted_patent"
    if kind.startswith("A"):
        if juris == "WO":
            return "pct_publication"
        return "published_application"
    return "unknown_type"


# ---------------------------------------------------------------------------
# Union-find with basis tracking
# ---------------------------------------------------------------------------

class UnionFind:
    def __init__(self):
        self.parent = {}
        self.basis = {}  # root -> set of bases used inside the component

    def find(self, x):
        self.parent.setdefault(x, x)
        root = x
        while self.parent[root] != root:
            root = self.parent[root]
        while self.parent[x] != root:
            self.parent[x], x = root, self.parent[x]
        return root

    def union(self, a, b, basis):
        ra, rb = self.find(a), self.find(b)
        if ra == rb:
            self.basis.setdefault(ra, set()).add(basis)
            return
        self.parent[rb] = ra
        merged = self.basis.get(ra, set()) | self.basis.get(rb, set()) | {basis}
        self.basis[ra] = merged


BASIS_STRENGTH = {"family_id": 3, "priority": 2, "title_inventor": 1}


def group_basis(bases):
    if not bases:
        return "singleton"
    return max(bases, key=lambda b: BASIS_STRENGTH.get(b, 0))


# ---------------------------------------------------------------------------
# Exact-duplicate merge
# ---------------------------------------------------------------------------

MERGE_FIELDS = ["title", "abstract", "assignee", "filing_date",
                "publication_date", "grant_date", "legal_status",
                "legal_status_date", "family_id"]


def merge_duplicates(records):
    """Merge records sharing a normalized publication number.

    Returns (merged_records, dedup_audit). Field conflicts are listed,
    never silently resolved (legal_status conflicts are kept visible).
    """
    by_key = {}
    order = []
    audit = []
    for rec in records:
        num = normalize_number(rec.get("publication_number"))
        key = num["key"] if num["parseable"] else None
        if key is None or key not in by_key:
            merged = dict(rec)
            merged["_members"] = [rec.get("record_id")]
            merged["_provenance"] = {}
            merged["_conflicts"] = []
            if key is not None:
                by_key[key] = merged
            order.append(merged)
            continue
        base = by_key[key]
        base["_members"].append(rec.get("record_id"))
        audit.append({
            "publication_number_key": key,
            "kept_record": base.get("record_id"),
            "merged_record": rec.get("record_id"),
            "reason": "identical normalized publication number "
                      "(jurisdiction + serial + kind code)",
        })
        for field in MERGE_FIELDS:
            old, new = base.get(field), rec.get(field)
            if new in (None, "", []):
                continue
            if old in (None, "", []):
                base[field] = new
                base["_provenance"][field] = rec.get("record_id")
            elif str(old).strip().lower() != str(new).strip().lower():
                base["_conflicts"].append({
                    "field": field,
                    "values": [
                        {"record_id": base.get("record_id"), "value": old,
                         "source_db": base.get("source_db")},
                        {"record_id": rec.get("record_id"), "value": new,
                         "source_db": rec.get("source_db")},
                    ],
                })
        for field in ["inventors", "priority_numbers", "ipc", "cpc", "keywords"]:
            seen = {str(v).lower() for v in (base.get(field) or [])}
            for v in rec.get(field) or []:
                if str(v).lower() not in seen:
                    base.setdefault(field, []).append(v)
                    seen.add(str(v).lower())
    return order, audit


# ---------------------------------------------------------------------------
# Family grouping
# ---------------------------------------------------------------------------

def group_families(records):
    """Group merged patent records into families (simple-family semantics).

    Basis order: family_id, then shared priority number, then provisional
    normalized-title + first-inventor. Same title with a different first
    inventor is a guard case: kept separate and flagged.
    """
    uf = UnionFind()
    ids = [r.get("record_id") for r in records]
    for rid in ids:
        uf.find(rid)

    by_family_id = defaultdict(list)
    by_priority = defaultdict(list)
    by_title_inv = defaultdict(list)
    by_title_only = defaultdict(list)

    for rec in records:
        rid = rec.get("record_id")
        if rec.get("family_id"):
            by_family_id[str(rec["family_id"])].append(rid)
        for prio in rec.get("priority_numbers") or []:
            pkey = normalize_number(prio)["key"] or fold_text(prio)
            by_priority[pkey].append(rid)
        title_key = fold_text(rec.get("title"))
        surname = first_inventor_surname(rec)
        if title_key and surname:
            by_title_inv[(title_key, surname)].append(rid)
        if title_key:
            by_title_only[title_key].append(rid)

    for group in by_family_id.values():
        for other in group[1:]:
            uf.union(group[0], other, "family_id")
    for group in by_priority.values():
        for other in group[1:]:
            uf.union(group[0], other, "priority")
    for group in by_title_inv.values():
        for other in group[1:]:
            # Provisional basis only links records not already linked by a
            # stronger basis into different components is impossible here;
            # union is still recorded with its own basis so the group is
            # flagged if title_inventor is its strongest link.
            uf.union(group[0], other, "title_inventor")

    components = defaultdict(list)
    for rid in ids:
        components[uf.find(rid)].append(rid)

    rec_by_id = {r.get("record_id"): r for r in records}
    families = []
    for root, members in sorted(components.items(),
                                key=lambda kv: sorted(kv[1])[0]):
        members = sorted(members)
        bases = uf.basis.get(root, set())
        basis = group_basis(bases)
        member_records = [rec_by_id[m] for m in members]
        jurisdictions = sorted({r.get("jurisdiction") for r in member_records
                                if r.get("jurisdiction")})
        prio_years = [y for r in member_records
                      for y in (year_of(d) for d in (r.get("priority_dates") or []))
                      if y]
        if not prio_years:
            prio_years = [y for r in member_records
                          for y in [year_of(r.get("filing_date"))] if y]
        families.append({
            "family_index": len(families) + 1,
            "members": members,
            "grouping_basis": basis,
            "all_bases": sorted(bases),
            "provisional": basis == "title_inventor" and len(members) > 1,
            "jurisdictions": jurisdictions,
            "earliest_priority_year": min(prio_years) if prio_years else None,
            "representative_title": member_records[0].get("title"),
            "assignees": sorted({r.get("assignee") for r in member_records
                                 if r.get("assignee")}),
            "scope_note": "observed linkage within the provided record set; "
                          "not a certified complete family",
        })

    guard_flags = []
    for title_key, group in sorted(by_title_only.items()):
        if len(group) < 2:
            continue
        surnames = {first_inventor_surname(rec_by_id[g]) for g in group}
        roots = {uf.find(g) for g in group}
        if len(surnames) > 1 and len(roots) > 1:
            guard_flags.append({
                "title_key": title_key,
                "records": sorted(group),
                "reason": "identical normalized title but different first "
                          "inventors — kept separate, human arbitration "
                          "required before any family merge",
            })
    return families, guard_flags


# ---------------------------------------------------------------------------
# Statistics
# ---------------------------------------------------------------------------

def classification_rollup(symbol):
    """Roll an IPC/CPC symbol up to subclass (e.g. H01M10/0525 -> H01M)."""
    if not symbol:
        return None
    s = re.sub(r"\s+", "", str(symbol)).upper()
    m = re.match(r"^([A-HY]\d{2}[A-Z])", s)
    return m.group(1) if m else s[:4]


def build_analysis(patents, techlit, families, dedup_audit, guard_flags,
                   records_in):
    juris_counts = Counter(r.get("jurisdiction") or "unknown" for r in patents)
    type_counts = Counter(doc_type_of(r) for r in patents)

    fam_by_year = Counter()
    for fam in families:
        if fam["earliest_priority_year"]:
            fam_by_year[fam["earliest_priority_year"]] += 1
    pub_by_year = Counter()
    for r in patents:
        y = year_of(r.get("publication_date"))
        if y:
            pub_by_year[y] += 1
    tech_by_year = Counter()
    for r in techlit:
        y = year_of(r.get("publication_date"))
        if y:
            tech_by_year[y] += 1

    keyword_freq = Counter()
    for r in patents + techlit:
        for kw in r.get("keywords") or []:
            keyword_freq[fold_text(kw)] += 1

    ipc_freq, cpc_freq, ipc_sub, cpc_sub = Counter(), Counter(), Counter(), Counter()
    for r in patents:
        for sym in r.get("ipc") or []:
            ipc_freq[str(sym).strip()] += 1
            ipc_sub[classification_rollup(sym)] += 1
        for sym in r.get("cpc") or []:
            cpc_freq[str(sym).strip()] += 1
            cpc_sub[classification_rollup(sym)] += 1

    assignee_families = Counter()
    for fam in families:
        for a in fam["assignees"]:
            assignee_families[a] += 1

    status_rows = []
    status_counts = Counter()
    for r in patents:
        status = r.get("legal_status") or "unknown"
        status_counts[status] += 1
        conflicts = [c for c in r.get("_conflicts", [])
                     if c["field"] in ("legal_status", "legal_status_date")]
        status_rows.append({
            "record_id": r.get("record_id"),
            "publication_number": r.get("publication_number"),
            "legal_status": status,
            "legal_status_date": r.get("legal_status_date"),
            "source_db": r.get("source_db"),
            "conflict": bool(conflicts),
            "grade": "D — conflict, register check required" if conflicts
                     else ("D — unknown, no status in materials"
                           if status == "unknown"
                           else "B — as stated in provided materials"),
        })

    provisional = [f for f in families if f["provisional"]]
    dedup_report = {
        "records_in": records_in,
        "patent_records": len(patents) + len(dedup_audit),
        "exact_duplicates_merged": len(dedup_audit),
        "patent_records_after_dedup": len(patents),
        "technical_literature_records": len(techlit),
        "families": len(families),
        "multi_member_families": sum(1 for f in families if len(f["members"]) > 1),
        "provisional_groups": len(provisional),
        "guard_flags": len(guard_flags),
        "family_scope": "simple-family semantics (shared priority set); "
                        "observed linkage within the provided record set only",
    }

    def sorted_counter(counter):
        return dict(sorted(counter.items(), key=lambda kv: (-kv[1], str(kv[0]))))

    return {
        "dedup_report": dedup_report,
        "dedup_audit": dedup_audit,
        "guard_flags": guard_flags,
        "jurisdiction_counts": sorted_counter(juris_counts),
        "document_type_counts": sorted_counter(type_counts),
        "timeline": {
            "families_by_earliest_priority_year": dict(sorted(fam_by_year.items())),
            "publications_by_year": dict(sorted(pub_by_year.items())),
            "technical_literature_by_year": dict(sorted(tech_by_year.items())),
        },
        "keyword_frequency": sorted_counter(keyword_freq),
        "classification_frequency": {
            "ipc": sorted_counter(ipc_freq),
            "cpc": sorted_counter(cpc_freq),
            "ipc_subclass_rollup": sorted_counter(ipc_sub),
            "cpc_subclass_rollup": sorted_counter(cpc_sub),
        },
        "assignee_family_counts": sorted_counter(assignee_families),
        "legal_status": {
            "counts": sorted_counter(status_counts),
            "rows": status_rows,
            "note": "statuses are reported only as stated in the input "
                    "records; unknown is never inferred",
        },
    }


# ---------------------------------------------------------------------------
# Report rendering
# ---------------------------------------------------------------------------

def render_report(analysis, families, patents, techlit):
    d = analysis["dedup_report"]
    lines = []
    lines.append("# Patent search report (mechanical sections)\n")
    lines.append("Generated by `patent_search.py` from the supplied record "
                 "set. Judgment sections (purpose, classification "
                 "justification, relevance calls) are completed by the "
                 "searcher per SKILL.md Step 10.\n")

    lines.append("## Dedup and family grouping\n")
    lines.append(f"- Records in: {d['records_in']} "
                 f"(patent {d['patent_records']}, technical literature "
                 f"{d['technical_literature_records']})")
    lines.append(f"- Exact duplicates merged: {d['exact_duplicates_merged']} "
                 f"→ patent records after dedup: {d['patent_records_after_dedup']}")
    lines.append(f"- Families: {d['families']} "
                 f"({d['multi_member_families']} multi-member, "
                 f"{d['provisional_groups']} provisional)")
    lines.append(f"- Family scope: {d['family_scope']}")
    lines.append(f"- Guard flags (same title, different inventor): "
                 f"{d['guard_flags']}\n")

    lines.append("| # | Members | Basis | Provisional | Jurisdictions | Earliest priority year |")
    lines.append("|---|---|---|---|---|---|")
    for fam in families:
        lines.append(
            f"| {fam['family_index']} | {', '.join(fam['members'])} | "
            f"{fam['grouping_basis']} | {'YES' if fam['provisional'] else 'no'} | "
            f"{', '.join(fam['jurisdictions'])} | "
            f"{fam['earliest_priority_year'] or 'unknown'} |")
    lines.append("")

    if analysis["dedup_audit"]:
        lines.append("### Exact-duplicate merges\n")
        for a in analysis["dedup_audit"]:
            lines.append(f"- `{a['publication_number_key']}`: kept "
                         f"{a['kept_record']}, merged {a['merged_record']} "
                         f"— {a['reason']}")
        lines.append("")

    if analysis["guard_flags"]:
        lines.append("### Arbitration queue\n")
        for g in analysis["guard_flags"]:
            lines.append(f"- Records {', '.join(g['records'])}: {g['reason']}")
        lines.append("")

    lines.append("## Counts\n")
    lines.append(f"- By jurisdiction: {json.dumps(analysis['jurisdiction_counts'], ensure_ascii=False)}")
    lines.append(f"- By document type (kind-code aware): "
                 f"{json.dumps(analysis['document_type_counts'], ensure_ascii=False)}")
    lines.append(f"- Assignees (family-level): "
                 f"{json.dumps(analysis['assignee_family_counts'], ensure_ascii=False)}\n")

    lines.append("## Timeline\n")
    tl = analysis["timeline"]
    lines.append(f"- Families by earliest priority year: "
                 f"{json.dumps(tl['families_by_earliest_priority_year'])}")
    lines.append(f"- Publications by year: {json.dumps(tl['publications_by_year'])}")
    lines.append(f"- Technical literature by year: "
                 f"{json.dumps(tl['technical_literature_by_year'])}\n")

    lines.append("## Classification and keyword frequency\n")
    cf = analysis["classification_frequency"]
    lines.append(f"- IPC: {json.dumps(cf['ipc'], ensure_ascii=False)}")
    lines.append(f"- CPC: {json.dumps(cf['cpc'], ensure_ascii=False)}")
    lines.append(f"- IPC subclass rollup: {json.dumps(cf['ipc_subclass_rollup'])}")
    lines.append(f"- Keywords: {json.dumps(analysis['keyword_frequency'], ensure_ascii=False)}\n")

    lines.append("## Legal status (as stated in the records)\n")
    lines.append("| Record | Publication number | Status | Status date | Source | Grade |")
    lines.append("|---|---|---|---|---|---|")
    for row in analysis["legal_status"]["rows"]:
        lines.append(
            f"| {row['record_id']} | {row['publication_number']} | "
            f"{row['legal_status']} | {row['legal_status_date'] or '—'} | "
            f"{row['source_db']} | {row['grade']} |")
    lines.append("")
    lines.append("Statuses are reported only as stated in the input "
                 "records. `unknown` means no status was supplied; it "
                 "is never inferred from document age or kind code. "
                 "This report describes a landscape; it is not legal "
                 "advice and concludes nothing about validity, "
                 "infringement, or freedom to operate.\n")

    if techlit:
        lines.append("## Technical literature (kept out of family counting)\n")
        for r in techlit:
            lines.append(f"- {r.get('record_id')} [{r.get('source_type')}] "
                         f"{r.get('title')} ({r.get('publication_date') or 'n.d.'})")
        lines.append("")

    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def load_records(path):
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if isinstance(data, dict):
        data = data.get("records", [])
    if not isinstance(data, list):
        raise ValueError("input must be a JSON list of records (or {records: [...]})")
    return data


def cmd_analyze(args):
    records = load_records(args.input)
    patents_in = [r for r in records
                  if (r.get("source_type") or "patent") == "patent"]
    techlit = [r for r in records
               if (r.get("source_type") or "patent") != "patent"]

    patents, dedup_audit = merge_duplicates(patents_in)
    families, guard_flags = group_families(patents)
    analysis = build_analysis(patents, techlit, families, dedup_audit,
                              guard_flags, len(records))

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "families.json").write_text(
        json.dumps({"families": families,
                    "records": [{k: v for k, v in r.items()
                                 if not k.startswith("_")}
                                for r in patents]},
                   ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8")
    (out_dir / "analysis.json").write_text(
        json.dumps(analysis, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8")
    (out_dir / "search_report.md").write_text(
        render_report(analysis, families, patents, techlit), encoding="utf-8")

    d = analysis["dedup_report"]
    print(f"records_in={d['records_in']} patents={d['patent_records']} "
          f"techlit={d['technical_literature_records']}")
    print(f"exact_duplicates_merged={d['exact_duplicates_merged']} "
          f"patents_after_dedup={d['patent_records_after_dedup']}")
    print(f"families={d['families']} multi_member={d['multi_member_families']} "
          f"provisional={d['provisional_groups']} guard_flags={d['guard_flags']}")
    print(f"outputs: {out_dir}/families.json, analysis.json, search_report.md")
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("analyze", help="group families and analyze a record set")
    p.add_argument("input", help="JSON file with patent/technical records")
    p.add_argument("--out-dir", default="out", help="output directory")
    p.set_defaults(func=cmd_analyze)
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
