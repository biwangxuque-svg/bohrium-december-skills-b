#!/usr/bin/env python3
"""Driver for the evidence-grounded paper-writing skill (v2).

Subcommands:

  init              Write the provisional deliverable set immediately:
                    /app/output/result.json (case_id + every
                    output_contract field present, status partial)
                    and a skeleton manuscript.md, plus manifest and
                    claim-ledger templates in the work directory.
                    A timed-out run still leaves an honest partial.
  validate-manifest Structural gate on the materials manifest
                    before drafting budget is spent (sources present,
                    derived formulas recompute, design declared).
  check             Run the consistency checker and write
                    consistency_report.json/.md. Unreadable inputs
                    still produce a partial report, never silence.
  finalize          Assemble /app/output: manuscript.md,
                    manifest.json, claims.json, consistency
                    reports, change_log.md, and result.json with
                    every output_contract field filled from the
                    actual artifacts (fields with no honest source
                    stay null, are listed in
                    unfilled_contract_fields, and force
                    status partial). The manuscript SHA-256 binds
                    the report to the delivered draft.
  verify            Independently re-check the delivered set in
                    /app/output: contract completeness, case_id,
                    manuscript hash, checker re-run agreement,
                    status honesty. Exit 0 = PASS.

Exit codes: 0 = ok (finalize may still report status partial),
1 = completed with problems / verify FAIL, 2 = output directory
unwritable. Standard library only. Deterministic output.
"""

import argparse
import hashlib
import json
import os
import re
import shutil
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import check_manuscript as cm  # noqa: E402

SKILL_NAME = "evidence-grounded-paper-writing"
DEFAULT_SECTIONS = [
    "Abstract", "Introduction", "Methods", "Results", "Discussion",
    "Conclusion", "Data availability", "Funding", "References",
]


# ------------------------------------------------------------------ helpers

def write_json(path, obj):
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(obj, fh, indent=2, ensure_ascii=False, sort_keys=False)
        fh.write("\n")


def read_json(path):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def contract_fields(case):
    oc = (case or {}).get("output_contract") or []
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
                        fields.append(str(item[k]))
                        break
    return fields


def case_id_of(case):
    if not isinstance(case, dict):
        return None
    return case.get("case_id") or case.get("id")


def ensure_outdir(outdir):
    try:
        os.makedirs(outdir, exist_ok=True)
        probe = os.path.join(outdir, ".write_probe")
        with open(probe, "w", encoding="utf-8") as fh:
            fh.write("ok")
        os.remove(probe)
        return True
    except OSError:
        return False


def skeleton_manuscript(manifest=None):
    sections = []
    if manifest:
        for req in manifest.get("required_sections", []):
            sections.append(req.get("name") if isinstance(req, dict) else req)
    if not sections:
        sections = list(DEFAULT_SECTIONS)
    lines = ["# [PENDING: title]", ""]
    for name in sections:
        lines.append(f"## {name}")
        lines.append("")
        lines.append("[PENDING: draft this section from the manifest]")
        lines.append("")
    return "\n".join(lines)


def provisional_result(case, note):
    fields = contract_fields(case)
    result = {
        "case_id": case_id_of(case),
        "status": "partial",
        "skill": SKILL_NAME,
        "provisional": True,
        "provisional_note": note,
        "manuscript": {"file": "manuscript.md", "sha256": None,
                       "title": None, "word_count": 0, "sections": []},
        "fact_source_mapping": {"quantities": [], "references": [],
                                "figures_tables": [], "claims": []},
        "consistency": {"errors": None, "warnings": None,
                        "placeholders": None,
                        "note": "consistency check not run yet"},
        "structure": {"required_sections": [], "order_ok": None,
                      "declarations": []},
        "placeholders": [],
        "uncertainties": [note],
        "change_records": [note],
        "unfilled_contract_fields": fields,
    }
    for f in fields:
        if f not in result:
            result[f] = None
    return result


# ------------------------------------------------------------------ init

def cmd_init(args):
    if not ensure_outdir(args.out):
        print(f"cannot write output directory: {args.out}", file=sys.stderr)
        return 2
    os.makedirs(args.work, exist_ok=True)
    case = {}
    case_note = "provisional deliverable written before drafting"
    try:
        case = read_json(args.case)
    except (OSError, json.JSONDecodeError) as exc:
        case_note = f"case file unreadable ({exc}); provisional partial written"
    manifest = None
    manifest_path = args.manifest or os.path.join(args.work, "manifest.json")
    if os.path.exists(manifest_path):
        try:
            manifest = read_json(manifest_path)
        except (OSError, json.JSONDecodeError):
            manifest = None
    result_path = os.path.join(args.out, "result.json")
    existing_final = False
    if os.path.exists(result_path):
        try:
            existing = read_json(result_path)
            existing_final = not existing.get("provisional", False)
        except (OSError, json.JSONDecodeError):
            existing_final = False
    if not existing_final:
        write_json(result_path, provisional_result(case, case_note))
    manuscript_path = os.path.join(args.out, "manuscript.md")
    if not os.path.exists(manuscript_path):
        with open(manuscript_path, "w", encoding="utf-8") as fh:
            fh.write(skeleton_manuscript(manifest))
    # Templates into the work directory (never overwrite agent work).
    skill_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    for template_name, dest_name in (
        ("manifest.template.json", "manifest.json"),
        ("claims.template.json", "claims.json"),
    ):
        src = os.path.join(skill_dir, "templates", template_name)
        dest = os.path.join(args.work, dest_name)
        if os.path.exists(src) and not os.path.exists(dest):
            shutil.copyfile(src, dest)
    print(f"provisional deliverable written to {args.out} "
          f"(result.json + skeleton manuscript.md); templates in {args.work}")
    return 0


# ------------------------------------------------------------------ validate

def validate_manifest(manifest):
    errors, warnings = [], []
    if not isinstance(manifest, dict):
        return ["manifest is not a JSON object"], []
    seen_ids = set()
    for q in manifest.get("quantities", []):
        qid = q.get("id")
        if not qid:
            errors.append("a quantity has no id")
            continue
        if qid in seen_ids:
            errors.append(f"duplicate quantity id '{qid}'")
        seen_ids.add(qid)
        if not isinstance(q.get("value"), (int, float)):
            errors.append(f"quantity '{qid}' has no numeric value")
        if not str(q.get("source", "")).strip():
            errors.append(
                f"quantity '{qid}' has no source location; every "
                f"number the draft may state needs a material source"
            )
        if q.get("conflicted") and not q.get("alt_values"):
            errors.append(
                f"quantity '{qid}' is marked conflicted but lists no "
                f"alt_values with their sources"
            )
        if q.get("pattern"):
            try:
                re.compile(q["pattern"])
            except re.error as exc:
                errors.append(f"quantity '{qid}' pattern does not compile: {exc}")
    derived_findings = []
    checks, _vals = cm.compute_derived(manifest, derived_findings)
    for f in derived_findings:
        errors.append(f.message)
    ref_keys = set()
    for ref in manifest.get("references", []):
        key = ref.get("key")
        if not key:
            errors.append("a reference has no key")
            continue
        if key in ref_keys:
            errors.append(f"duplicate reference key '{key}'")
        ref_keys.add(key)
        for field in ("authors", "year", "title"):
            if not ref.get(field):
                warnings.append(
                    f"reference '{key}' lacks '{field}' in the "
                    f"materials; cite with what is provided and flag "
                    f"it, do not reconstruct"
                )
    design = manifest.get("design") or {}
    if not design:
        warnings.append(
            "no design block declared; causal-language gating will "
            "be off — declare design.type and "
            "design.causal_claims_allowed"
        )
    elif "causal_claims_allowed" not in design:
        warnings.append(
            "design.causal_claims_allowed not declared; treated as "
            "false (causal wording will be flagged)"
        )
    if not manifest.get("required_sections"):
        warnings.append("required_sections is empty; structure cannot be checked")
    for entry in manifest.get("glossary", []):
        if not entry.get("canonical"):
            errors.append("a glossary entry has no canonical form")
    return errors, warnings


def cmd_validate_manifest(args):
    try:
        manifest = read_json(args.manifest)
    except (OSError, json.JSONDecodeError) as exc:
        print(f"manifest unreadable: {exc}", file=sys.stderr)
        return 1
    errors, warnings = validate_manifest(manifest)
    report = {"manifest": args.manifest, "errors": errors, "warnings": warnings}
    if args.out:
        write_json(args.out, report)
    for e in errors:
        print(f"ERROR: {e}")
    for w in warnings:
        print(f"warning: {w}")
    print(f"manifest validation: {len(errors)} error(s), {len(warnings)} warning(s)")
    return 1 if errors else 0


# ------------------------------------------------------------------ check

def run_check(draft_path, manifest_path, claims_path):
    """Return (report, findings, draft_text, manifest, claims_data).
    Unreadable inputs degrade to a partial report, never a crash."""
    problems = []
    draft_text = ""
    manifest = {}
    claims_data = None
    try:
        with open(draft_path, encoding="utf-8") as fh:
            draft_text = fh.read()
    except OSError as exc:
        problems.append(f"draft unreadable: {exc}")
    try:
        manifest = read_json(manifest_path)
    except (OSError, json.JSONDecodeError) as exc:
        problems.append(f"manifest unreadable: {exc}")
        manifest = {}
    if claims_path:
        try:
            claims_data = read_json(claims_path)
        except (OSError, json.JSONDecodeError) as exc:
            problems.append(f"claims ledger unreadable: {exc}")
    report, findings, placeholders = cm.run_checks(
        draft_text, manifest, claims_data,
        draft_name=draft_path, manifest_name=manifest_path,
    )
    for p in problems:
        findings.insert(0, cm.Finding("error", "input_unreadable", p))
    report["findings"] = [f.to_dict() for f in findings]
    report["summary"]["errors"] = sum(
        1 for f in findings if f.severity == "error"
    )
    report["summary"]["warnings"] = sum(
        1 for f in findings if f.severity == "warning"
    )
    by_type = {}
    for f in findings:
        by_type[f.type] = by_type.get(f.type, 0) + 1
    report["summary"]["findings_by_type"] = dict(sorted(by_type.items()))
    return report, findings, draft_text, manifest, claims_data


def cmd_check(args):
    if not ensure_outdir(args.out_dir):
        print(f"cannot write output directory: {args.out_dir}", file=sys.stderr)
        return 2
    report, findings, _dt, _m, _c = run_check(args.draft, args.manifest, args.claims)
    write_json(os.path.join(args.out_dir, "consistency_report.json"), report)
    md_text = cm.render_markdown(report, findings)
    with open(os.path.join(args.out_dir, "consistency_report.md"), "w",
              encoding="utf-8") as fh:
        fh.write(md_text)
    s = report["summary"]
    print(f"consistency check: {s['errors']} error(s), {s['warnings']} "
          f"warning(s), {s['placeholders']} placeholder(s); "
          f"claims {s['claims_written']}/{s['claims_total']} written, "
          f"{s['claims_anchored']} anchored; "
          f"unanchored sentences: {s['unanchored_claims']}")
    return 1 if s["errors"] else 0


# ------------------------------------------------------------------ finalize

def extract_title(draft_text):
    for line in draft_text.splitlines():
        m = re.match(r"^#\s+(.*)$", line)
        if m:
            return m.group(1).strip()
    for line in draft_text.splitlines():
        if line.strip():
            return line.strip()[:200]
    return None


def section_text(draft_text, wanted):
    lines = draft_text.splitlines()
    sections = cm.split_sections(lines)
    names = [n for n, _ in sections]
    found = cm.find_section(wanted, names)
    if found is None:
        return None
    for name, sec_lines in sections:
        if name == found:
            body = [t for _i, t in sec_lines if not t.lstrip().startswith("#")]
            return "\n".join(body).strip()
    return None


def build_fact_source_mapping(manifest, report, draft_text):
    lines = draft_text.splitlines()
    sections = cm.split_sections(lines)
    lines_with_section = []
    for name, sec_lines in sections:
        for lineno, text in sec_lines:
            lines_with_section.append((lineno, text, name))
    derived_findings = []
    _checks, derived_values = cm.compute_derived(manifest, derived_findings)
    quantities = []
    for q in cm.effective_quantities(manifest):
        qid = q.get("id")
        accepted = cm.accepted_values(q, derived_values)
        reported = report.get("quantity_sections", {}).get(qid, {})
        entry = {
            "id": qid,
            "label": q.get("label"),
            "value": accepted[0][0] if accepted else q.get("value"),
            "unit": q.get("unit", ""),
            "source": q.get("source"),
            "reported_in": reported,
        }
        if q.get("derived"):
            entry["derived"] = True
            entry["formula"] = next(
                (d.get("formula") for d in manifest.get("derived", [])
                 if d.get("id") == qid), None,
            )
        if q.get("conflicted"):
            entry["conflicted"] = True
            entry["alt_values"] = q.get("alt_values", [])
        quantities.append(entry)
    cited, entries = cm.check_citations(lines_with_section, manifest, [])
    references = []
    for ref in manifest.get("references", []):
        key = ref.get("key")
        references.append({
            "key": key,
            "authors": ref.get("authors"),
            "year": ref.get("year"),
            "title": ref.get("title"),
            "venue": ref.get("venue"),
            "doi": ref.get("doi"),
            "cited_in": sorted({s for s, _l in cited.get(key, [])}),
            "in_reference_list": key in entries,
        })
    captions = cm.check_captions(lines_with_section, manifest, derived_values, [])
    figures_tables = []
    for kind in ("figures", "tables"):
        for item in manifest.get(kind, []):
            m = re.search(r"(\d+)", str(item.get("id", "")))
            num = int(m.group(1)) if m else None
            kind_singular = kind[:-1]
            mentioned = sorted({
                s for _l, t, s in lines_with_section
                if not cm.CAPTION_RE.match(t)
                and any(
                    (("table" if w in ("Table", "表") else "figure") == kind_singular
                     and int(n) == num)
                    for w, n in cm.FIGURE_MENTION_RE.findall(t)
                )
            })
            figures_tables.append({
                "id": item.get("id"),
                "kind": kind_singular,
                "caption_source": item.get("caption_source"),
                "supports": item.get("supports", []),
                "caption_present": (kind_singular, num) in captions,
                "mentioned_in": mentioned,
            })
    return {
        "quantities": quantities,
        "references": references,
        "figures_tables": figures_tables,
        "claims": report.get("claim_audit", {}).get("claims", []),
    }


def fill_contract(fields, payload):
    filled, unfilled = {}, []
    for f in fields:
        fl = f.lower()
        val, found = None, True
        if "case" in fl and "id" in fl:
            val = payload["case_id"]
        elif fl in ("status", "run_status", "state") or "status" in fl:
            val = payload["status"]
        elif "title" in fl:
            val = payload["title"]
        elif "abstract" in fl:
            val = payload["abstract"]
            found = val is not None
        elif any(k in fl for k in ("file", "path", "artifact", "filename")):
            val = "manuscript.md"
        elif "claim" in fl:
            val = payload["fact_source_mapping"]["claims"]
        elif any(k in fl for k in ("manuscript", "draft", "paper", "full_text",
                                   "article", "body", "text")):
            val = payload["manuscript_text"]
        elif any(k in fl for k in ("mapping", "source", "evidence", "trace",
                                   "provenance", "anchor")):
            val = payload["fact_source_mapping"]
        elif any(k in fl for k in ("citation", "reference", "bibliograph")):
            val = payload["fact_source_mapping"]["references"]
        elif any(k in fl for k in ("consistency", "check", "verif", "valid",
                                   "quality", "audit")):
            val = payload["consistency"]
        elif any(k in fl for k in ("placeholder", "author", "confirm",
                                   "pending", "todo", "manual")):
            val = payload["placeholders"]
        elif any(k in fl for k in ("change", "revision", "version", "diff",
                                   "history", "log")):
            val = payload["change_records"]
        elif any(k in fl for k in ("uncertain", "limitation", "gap", "caveat",
                                   "risk", "note", "missing")):
            val = payload["uncertainties"]
        elif any(k in fl for k in ("section", "structure", "outline", "heading")):
            val = payload["structure"]
        elif any(k in fl for k in ("figure", "table", "chart", "caption")):
            val = payload["fact_source_mapping"]["figures_tables"]
        elif any(k in fl for k in ("word", "length", "count")):
            val = payload["word_count"]
        elif any(k in fl for k in ("summary", "overview")):
            val = payload["abstract"] or payload["consistency_text"]
        elif any(k in fl for k in ("result", "output")):
            val = payload["manuscript_text"]
        else:
            found = False
        if found:
            filled[f] = val
        else:
            unfilled.append(f)
    return filled, unfilled


def cmd_finalize(args):
    if not ensure_outdir(args.out):
        print(f"cannot write output directory: {args.out}", file=sys.stderr)
        return 2
    case = {}
    case_problem = None
    try:
        case = read_json(args.case)
    except (OSError, json.JSONDecodeError) as exc:
        case_problem = f"case file unreadable: {exc}"
    report, findings, draft_text, manifest, claims_data = run_check(
        args.draft, args.manifest, args.claims
    )
    is_skeleton = "[PENDING:" in draft_text or not draft_text.strip()
    if not draft_text.strip():
        draft_text = skeleton_manuscript(manifest if manifest else None)
        is_skeleton = True
        # Re-check the skeleton actually being delivered, so the
        # recorded report, hash and manuscript.md all describe the
        # same text (verify re-runs the checker on the file).
        report, findings, _ph = cm.run_checks(
            draft_text, manifest if isinstance(manifest, dict) else {},
            claims_data,
            draft_name=os.path.basename(args.draft),
            manifest_name=os.path.basename(args.manifest),
        )
    manuscript_bytes = draft_text.encode("utf-8")
    sha = hashlib.sha256(manuscript_bytes).hexdigest()
    title = extract_title(draft_text)
    if title and title.startswith("[PENDING"):
        title = None
    lines = draft_text.splitlines()
    sections = cm.split_sections(lines)
    section_list = [
        {"name": name,
         "word_count": sum(cm.count_words(t) for _i, t in sec_lines
                           if not t.lstrip().startswith("#"))}
        for name, sec_lines in sections if name != "(preamble)"
    ]
    word_count = report["summary"].get("word_count_excl_references") or 0
    mapping = build_fact_source_mapping(manifest, report, draft_text)
    placeholders = [
        {"text": f.message, "section": f.section, "line": f.line}
        for f in findings if f.type == "placeholder"
    ]
    placeholder_texts = []
    for _ln, text, section in [
        (ln, t, s) for name, sec_lines in sections for ln, t in sec_lines
        for s in [name]
    ]:
        for rx in cm.PLACEHOLDER_RES:
            for m in rx.finditer(text):
                placeholder_texts.append(
                    {"placeholder": m.group(0), "section": section, "line": _ln}
                )
    uncertainties = []
    if case_problem:
        uncertainties.append(case_problem)
    if is_skeleton:
        uncertainties.append(
            "manuscript is a skeleton: prose drafting did not complete"
        )
    for gap in manifest.get("gaps", []) if isinstance(manifest, dict) else []:
        uncertainties.append(f"material gap: {gap}")
    for q in (manifest.get("quantities", []) if isinstance(manifest, dict) else []):
        if q.get("conflicted"):
            uncertainties.append(
                f"materials conflict on '{q.get('id')}': value "
                f"{q.get('value')} vs alt {q.get('alt_values')}; "
                f"author must adjudicate"
            )
    for f in findings:
        if f.severity == "warning":
            uncertainties.append(f"[{f.type}] {f.message}")
    if len(uncertainties) > 100:
        uncertainties = uncertainties[:100] + [
            f"... and {len(uncertainties) - 100} more (see consistency report)"
        ]
    change_records = []
    change_log_text = None
    if args.change_log and os.path.exists(args.change_log):
        with open(args.change_log, encoding="utf-8") as fh:
            change_log_text = fh.read()
        change_records = [
            line.lstrip("-* ").strip()
            for line in change_log_text.splitlines()
            if line.strip().startswith(("-", "*"))
        ]
    if not change_records:
        change_records = [
            "Initial draft assembled from the provided materials "
            "against the materials manifest; see consistency report."
        ]
        change_log_text = "# Change log\n\n" + "\n".join(
            f"- {r}" for r in change_records
        ) + "\n"
    consistency = {
        "errors": report["summary"]["errors"],
        "warnings": report["summary"]["warnings"],
        "placeholders": report["summary"]["placeholders"],
        "findings_by_type": report["summary"]["findings_by_type"],
        "claims_total": report["summary"]["claims_total"],
        "claims_written": report["summary"]["claims_written"],
        "claims_anchored": report["summary"]["claims_anchored"],
        "unanchored_claims": report["summary"]["unanchored_claims"],
        "manuscript_sha256": sha,
        "report_files": ["consistency_report.json", "consistency_report.md"],
    }
    consistency_text = (
        f"Consistency check on the delivered manuscript: "
        f"{consistency['errors']} error(s), {consistency['warnings']} "
        f"warning(s), {consistency['placeholders']} placeholder(s); "
        f"claims {consistency['claims_written']}/{consistency['claims_total']} "
        f"written and {consistency['claims_anchored']} anchored; "
        f"{consistency['unanchored_claims']} unanchored factual sentence(s)."
    )
    structure = {
        "sections": section_list,
        "required_sections": [
            {"name": (r.get("name") if isinstance(r, dict) else r),
             "present": cm.find_section(r, [s["name"] for s in section_list]) is not None}
            for r in (manifest.get("required_sections", [])
                      if isinstance(manifest, dict) else [])
        ],
        "order_ok": report.get("structure_detail", {}).get("order_ok"),
        "declarations": report.get("structure_detail", {}).get("declarations", []),
        "word_count_excl_references": word_count,
        "word_limit": (manifest.get("limits", {}) if isinstance(manifest, dict)
                       else {}).get("word_count_max"),
    }
    payload = {
        "case_id": case_id_of(case),
        "status": "partial",  # refined below
        "title": title,
        "abstract": section_text(draft_text, "Abstract"),
        "manuscript_text": draft_text,
        "fact_source_mapping": mapping,
        "consistency": consistency,
        "consistency_text": consistency_text,
        "structure": structure,
        "placeholders": placeholder_texts,
        "uncertainties": uncertainties,
        "change_records": change_records,
        "word_count": word_count,
    }
    fields = contract_fields(case)
    filled, unfilled = fill_contract(fields, payload)
    missing_sections = [
        r["name"] for r in structure["required_sections"] if not r["present"]
    ]
    complete = (
        consistency["errors"] == 0
        and not unfilled
        and not missing_sections
        and not placeholder_texts
        and not is_skeleton
        and case_problem is None
    )
    status = "complete" if complete else "partial"
    payload["status"] = status
    filled, unfilled = fill_contract(fields, payload)  # status field now honest
    if unfilled:
        uncertainties.append(
            "output_contract fields with no honest source: "
            + ", ".join(unfilled)
        )
    result = {
        "case_id": payload["case_id"],
        "status": status,
        "skill": SKILL_NAME,
        "provisional": False,
        "title": title,
        # The contract field "manuscript" carries the full text so
        # the deliverable is readable from result.json alone; the
        # file/hash/sections ride alongside under distinct keys.
        "manuscript": draft_text,
        "manuscript_file": "manuscript.md",
        "manuscript_sha256": sha,
        "manuscript_sections": section_list,
        "fact_source_mapping": mapping,
        "consistency": consistency,
        "structure": structure,
        "placeholders": placeholder_texts,
        "uncertainties": uncertainties,
        "change_records": change_records,
        "unfilled_contract_fields": unfilled,
    }
    for f, v in filled.items():
        if f not in result:
            result[f] = v
    for f in unfilled:
        if f not in result:
            result[f] = None
    # Write the deliverable set.
    with open(os.path.join(args.out, "manuscript.md"), "w", encoding="utf-8") as fh:
        fh.write(draft_text)
    write_json(os.path.join(args.out, "manifest.json"), manifest)
    if claims_data is not None:
        write_json(os.path.join(args.out, "claims.json"), claims_data)
    write_json(os.path.join(args.out, "consistency_report.json"), report)
    with open(os.path.join(args.out, "consistency_report.md"), "w",
              encoding="utf-8") as fh:
        fh.write(cm.render_markdown(report, findings))
    with open(os.path.join(args.out, "change_log.md"), "w", encoding="utf-8") as fh:
        fh.write(change_log_text)
    write_json(os.path.join(args.out, "result.json"), result)
    print(f"finalized: status={status}, errors={consistency['errors']}, "
          f"warnings={consistency['warnings']}, "
          f"placeholders={len(placeholder_texts)}, "
          f"unfilled={unfilled if unfilled else 'none'}")
    return 0


# ------------------------------------------------------------------ verify

def cmd_verify(args):
    checks = []

    def record(name, ok, detail=""):
        checks.append((name, ok, detail))

    outdir = args.out
    result_path = os.path.join(outdir, "result.json")
    if not os.path.exists(result_path):
        print("FAIL result.json missing")
        return 1
    try:
        result = read_json(result_path)
        record("result.json parses", True)
    except (OSError, json.JSONDecodeError) as exc:
        print(f"FAIL result.json unparseable: {exc}")
        return 1
    case = {}
    try:
        case = read_json(args.case)
    except (OSError, json.JSONDecodeError):
        record("case.json readable", False, "case file unreadable")
    expected_id = case_id_of(case)
    if expected_id is not None:
        record("case_id matches", result.get("case_id") == expected_id,
               f"result={result.get('case_id')} case={expected_id}")
    fields = contract_fields(case)
    unfilled = result.get("unfilled_contract_fields", [])
    missing = [f for f in fields if f not in result]
    record("all contract fields present", not missing,
           f"missing: {missing}" if missing else "")
    null_filled = [
        f for f in fields
        if f in result and result[f] is None and f not in unfilled
    ]
    record("no silent null contract fields", not null_filled,
           f"null but not declared unfilled: {null_filled}" if null_filled else "")
    manuscript_path = os.path.join(outdir, "manuscript.md")
    if os.path.exists(manuscript_path):
        with open(manuscript_path, "rb") as fh:
            sha = hashlib.sha256(fh.read()).hexdigest()
        recorded = result.get("manuscript_sha256") or (
            (result.get("manuscript") or {}).get("sha256")
            if isinstance(result.get("manuscript"), dict) else None
        )
        record("manuscript hash matches result.json", sha == recorded,
               "" if sha == recorded else "manuscript changed after finalize")
    else:
        record("manuscript.md present", False, "missing")
    manifest_path = os.path.join(outdir, "manifest.json")
    claims_path = os.path.join(outdir, "claims.json")
    if os.path.exists(manuscript_path) and os.path.exists(manifest_path):
        report, _findings, _dt, _m, _c = run_check(
            manuscript_path, manifest_path,
            claims_path if os.path.exists(claims_path) else None,
        )
        recorded_consistency = result.get("consistency") or {}
        agree = (
            report["summary"]["errors"] == recorded_consistency.get("errors")
            and report["summary"]["warnings"] == recorded_consistency.get("warnings")
        )
        record("checker re-run agrees with recorded summary", agree,
               f"re-run errors={report['summary']['errors']} "
               f"warnings={report['summary']['warnings']}; recorded "
               f"errors={recorded_consistency.get('errors')} "
               f"warnings={recorded_consistency.get('warnings')}")
        if result.get("status") == "complete":
            honest = (
                report["summary"]["errors"] == 0
                and not unfilled
                and not result.get("placeholders")
            )
            record("complete status is earned", honest,
                   "status=complete but errors/unfilled/placeholders remain"
                   if not honest else "")
    else:
        record("checker re-run", False, "manuscript or manifest missing")
    for name, ok, detail in checks:
        print(f"{'PASS' if ok else 'FAIL'} {name}" + (f" — {detail}" if detail else ""))
    all_ok = all(ok for _n, ok, _d in checks)
    print(f"verify: {'PASS' if all_ok else 'FAIL'} "
          f"(status={result.get('status')})")
    return 0 if all_ok else 1


# ------------------------------------------------------------------ main

def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("init")
    p.add_argument("--case", default="/input/case.json")
    p.add_argument("--out", default="/app/output")
    p.add_argument("--work", default="/app/work")
    p.add_argument("--manifest", default=None)
    p.set_defaults(fn=cmd_init)

    p = sub.add_parser("validate-manifest")
    p.add_argument("--manifest", required=True)
    p.add_argument("--out", default=None)
    p.set_defaults(fn=cmd_validate_manifest)

    p = sub.add_parser("check")
    p.add_argument("--draft", required=True)
    p.add_argument("--manifest", required=True)
    p.add_argument("--claims", default=None)
    p.add_argument("--out-dir", default="/app/output")
    p.set_defaults(fn=cmd_check)

    p = sub.add_parser("finalize")
    p.add_argument("--case", default="/input/case.json")
    p.add_argument("--draft", required=True)
    p.add_argument("--manifest", required=True)
    p.add_argument("--claims", default=None)
    p.add_argument("--change-log", default=None)
    p.add_argument("--out", default="/app/output")
    p.set_defaults(fn=cmd_finalize)

    p = sub.add_parser("verify")
    p.add_argument("--case", default="/input/case.json")
    p.add_argument("--out", default="/app/output")
    p.set_defaults(fn=cmd_verify)

    args = parser.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
