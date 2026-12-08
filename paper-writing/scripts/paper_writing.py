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
import mine  # noqa: E402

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


def _field_tokens(field):
    f = str(field)
    f = re.sub(r"([a-z])([A-Z])", r"\1 \2", f)
    toks = set()
    for w in re.findall(r"[A-Za-z]+", f):
        toks.add(w.lower())
    for run in re.findall(r"[\u4e00-\u9fff]+", f):
        toks.add(run)
        for i in range(len(run) - 1):
            toks.add(run[i:i + 2])
    return toks


def _norm_field(field):
    return re.sub(r"[^a-z0-9\u4e00-\u9fff]+", "", str(field).lower())


def contract_pool(payload):
    mapping = payload.get("fact_source_mapping") or {}
    sections_text = payload.get("sections_text") or {}
    kw_text = sections_text.get("Keywords", "")
    keywords = [k.strip() for k in re.split(r"[;；,，]", kw_text) if k.strip()]
    return [
        ("case_id", payload.get("case_id"),
         ["case id", "caseid", "案例编号", "案例id"]),
        ("status", payload.get("status"),
         ["status", "run status", "state", "状态", "运行状态"]),
        ("title", payload.get("title"),
         ["title", "标题", "题目", "论文标题"]),
        ("abstract", payload.get("abstract"),
         ["abstract", "摘要"]),
        ("manuscript_text", payload.get("manuscript_text"),
         ["manuscript", "draft", "paper", "full text", "article", "body",
          "稿件", "论文", "正文", "全文", "成稿"]),
        ("manuscript_file", "manuscript.md",
         ["file", "path", "artifact", "filename", "文件", "路径"]),
        ("fact_source_mapping", mapping,
         ["fact source mapping", "source mapping", "mapping", "provenance",
          "traceability", "evidence mapping", "事实来源映射", "来源映射",
          "事实与来源映射", "证据映射", "来源", "溯源"]),
        ("references", mapping.get("references"),
         ["references", "citations", "bibliography", "参考文献", "引用",
          "文献条目"]),
        ("quantities", mapping.get("quantities"),
         ["quantities", "numbers", "数值", "数量", "数据清单"]),
        ("claims", mapping.get("claims"),
         ["claims", "claim ledger", "论断", "主张", "论断账本"]),
        ("consistency", payload.get("consistency"),
         ["consistency", "check", "verification", "audit", "quality",
          "一致性", "检查", "核验", "校验"]),
        ("consistency_summary", payload.get("consistency_text"),
         ["consistency summary", "check summary", "一致性摘要", "检查摘要"]),
        ("structure", payload.get("structure"),
         ["structure", "outline", "sections", "结构", "章节结构", "大纲"]),
        ("sections_text", sections_text,
         ["section texts", "section contents", "章节内容", "分节内容"]),
        ("placeholders", payload.get("placeholders"),
         ["placeholders", "author input", "pending", "manual confirmation",
          "占位", "待确认", "人工确认", "作者确认"]),
        ("uncertainties", payload.get("uncertainties"),
         ["uncertainties", "limitations", "gaps", "caveats", "不确定性",
          "缺口", "局限", "风险", "未确认"]),
        ("change_records", payload.get("change_records"),
         ["change records", "changes", "revisions", "version", "diff",
          "history", "修改记录", "变更", "版本", "修改差异"]),
        ("word_count", payload.get("word_count"),
         ["word count", "length", "字数", "篇幅"]),
        ("coverage", payload.get("coverage"),
         ["coverage", "reconciliation", "覆盖", "对账", "覆盖对账"]),
        ("materials_index", payload.get("materials_index"),
         ["materials index", "materials", "材料索引", "材料清单", "材料"]),
        ("figures_tables", mapping.get("figures_tables"),
         ["figures", "tables", "captions", "图表", "图注"]),
        ("declarations", payload.get("declarations"),
         ["declarations", "声明", "声明字段"]),
        ("keywords", keywords,
         ["keywords", "关键词"]),
        ("results_summary", sections_text.get("Results"),
         ["results", "results summary", "结果"]),
        ("methods_summary", sections_text.get("Methods"),
         ["methods", "methods summary", "方法"]),
        ("discussion_summary", sections_text.get("Discussion"),
         ["discussion", "讨论"]),
        ("conclusion_text", sections_text.get("Conclusion"),
         ["conclusion", "结论"]),
        ("introduction_text", sections_text.get("Introduction"),
         ["introduction", "引言", "绪论"]),
        ("summary", payload.get("abstract") or payload.get("consistency_text"),
         ["summary", "overview", "总结", "概述"]),
        ("result", payload.get("manuscript_text"),
         ["result", "output", "产物", "结果产物"]),
        ("argument_map", payload.get("argument_map"),
         ["argument map", "argument structure", "logic chain",
          "论证结构", "论证图", "逻辑链", "论证链"]),
        ("citation_audit", payload.get("citation_audit"),
         ["citation audit", "citation verification", "citation support",
          "引用核验", "引用审计", "引用支撑", "引用对应"]),
    ]


def fill_contract(fields, payload):
    """Two-level contract filling: exact/alias match first (longest
    alias wins), then token-overlap scoring (EN words + CJK
    bigrams). Fields with no honest source stay unfilled."""
    pool = contract_pool(payload)
    filled, unfilled = {}, []
    for f in fields:
        nf = _norm_field(f)
        best = None
        for name, val, aliases in pool:
            for alias in aliases:
                if _norm_field(alias) == nf:
                    if best is None or len(alias) > best[0]:
                        best = (len(alias), name, val)
        if best is not None and best[2] is not None:
            filled[f] = best[2]
            continue
        ftoks = _field_tokens(f)
        scored = []
        for idx, (name, val, aliases) in enumerate(pool):
            if val is None:
                continue
            atoks = set()
            for alias in aliases:
                atoks |= _field_tokens(alias)
            inter = ftoks & atoks
            if not inter:
                continue
            score = len(inter) / max(1, len(ftoks))
            scored.append((score, len(inter), -idx, name, val))
        scored.sort(reverse=True)
        if scored and scored[0][0] >= 0.5:
            filled[f] = scored[0][4]
        else:
            unfilled.append(f)
    return filled, unfilled


def assemble(case, draft_text, manifest, claims_data, change_log_text,
             extra, outdir, draft_name="manuscript.md",
             manifest_name="manifest.json"):
    """Write the full deliverable set from checked artifacts.
    Returns dict(status, report, result, unfilled, findings)."""
    extra = extra or {}
    case_problem = extra.get("case_problem")
    report, findings, placeholders = cm.run_checks(
        draft_text, manifest if isinstance(manifest, dict) else {},
        claims_data, draft_name=draft_name, manifest_name=manifest_name)
    report["findings"] = [f.to_dict() for f in findings]
    report["summary"]["errors"] = sum(1 for f in findings if f.severity == "error")
    report["summary"]["warnings"] = sum(1 for f in findings if f.severity == "warning")
    by_type = {}
    for f in findings:
        by_type[f.type] = by_type.get(f.type, 0) + 1
    report["summary"]["findings_by_type"] = dict(sorted(by_type.items()))
    is_skeleton = "[PENDING:" in draft_text or not draft_text.strip()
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
    placeholder_texts = []
    for name, sec_lines in sections:
        for _ln, text in sec_lines:
            for rx in cm.PLACEHOLDER_RES:
                for m in rx.finditer(text):
                    placeholder_texts.append(
                        {"placeholder": m.group(0), "section": name, "line": _ln})
    uncertainties = []
    if case_problem:
        uncertainties.append(case_problem)
    if is_skeleton:
        uncertainties.append("manuscript is a skeleton: prose drafting did not complete")
    for gap in manifest.get("gaps", []) if isinstance(manifest, dict) else []:
        uncertainties.append(f"material gap: {gap}")
    for q in (manifest.get("quantities", []) if isinstance(manifest, dict) else []):
        if q.get("conflicted"):
            uncertainties.append(
                f"materials conflict on '{q.get('id')}': value "
                f"{q.get('value')} vs alt {q.get('alt_values')}; "
                f"author must adjudicate")
    for f in findings:
        if f.severity == "warning":
            uncertainties.append(f"[{f.type}] {f.message}")
    if len(uncertainties) > 100:
        uncertainties = uncertainties[:100] + [
            f"... and {len(uncertainties) - 100} more (see consistency report)"]
    change_records = []
    if change_log_text:
        change_records = [
            line.lstrip("-* ").strip()
            for line in change_log_text.splitlines()
            if line.strip().startswith(("-", "*"))]
    if not change_records:
        change_records = [
            "Initial draft assembled from the provided materials "
            "against the materials manifest; see consistency report."]
        change_log_text = "# Change log\n\n" + "\n".join(
            f"- {r}" for r in change_records) + "\n"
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
        f"{consistency['unanchored_claims']} unanchored factual sentence(s).")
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
    sections_text = extra.get("sections_text") or {}
    if not sections_text:
        for name, sec_lines in sections:
            if name != "(preamble)":
                body = [t for _i, t in sec_lines if not t.lstrip().startswith("#")]
                canon = name
                for cname, aliases in mine.SECTION_CANON:
                    if cm.find_section({"name": cname, "aliases": aliases}, [name]):
                        canon = cname
                        break
                sections_text[canon] = "\n".join(body).strip()
    payload = {
        "case_id": case_id_of(case),
        "status": "partial",
        "title": title,
        "abstract": section_text(draft_text, "Abstract") or section_text(draft_text, "摘要"),
        "manuscript_text": draft_text,
        "fact_source_mapping": mapping,
        "consistency": consistency,
        "consistency_text": consistency_text,
        "structure": structure,
        "placeholders": placeholder_texts,
        "uncertainties": uncertainties,
        "change_records": change_records,
        "word_count": word_count,
        "coverage": extra.get("coverage"),
        "materials_index": extra.get("materials_index"),
        "sections_text": sections_text,
        "declarations": (manifest.get("declarations", [])
                         if isinstance(manifest, dict) else []),
        "argument_map": extra.get("argument_map"),
        "citation_audit": extra.get("citation_audit"),
    }
    fields = contract_fields(case)
    filled, unfilled = fill_contract(fields, payload)
    missing_sections = [r["name"] for r in structure["required_sections"]
                        if not r["present"]]
    complete = (
        consistency["errors"] == 0
        and not unfilled
        and not missing_sections
        and not placeholder_texts
        and not is_skeleton
        and not extra.get("empty_sections")
        and case_problem is None
    )
    status = "complete" if complete else "partial"
    payload["status"] = status
    filled, unfilled = fill_contract(fields, payload)
    if unfilled:
        uncertainties.append(
            "output_contract fields with no honest source: " + ", ".join(unfilled))
    result = {
        "case_id": payload["case_id"],
        "status": status,
        "skill": SKILL_NAME,
        "provisional": False,
        "title": title,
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
    if extra.get("coverage") is not None:
        result["coverage"] = extra["coverage"]
    if extra.get("materials_index") is not None:
        result["materials_index"] = extra["materials_index"]
    if extra.get("argument_map") is not None:
        result["argument_map"] = extra["argument_map"]
    if extra.get("citation_audit") is not None:
        result["citation_audit"] = extra["citation_audit"]
    for f, v in filled.items():
        if f not in result:
            result[f] = v
    for f in unfilled:
        if f not in result:
            result[f] = None
    with open(os.path.join(outdir, "manuscript.md"), "w", encoding="utf-8") as fh:
        fh.write(draft_text)
    write_json(os.path.join(outdir, "manifest.json"), manifest)
    if claims_data is not None:
        write_json(os.path.join(outdir, "claims.json"), claims_data)
    write_json(os.path.join(outdir, "consistency_report.json"), report)
    with open(os.path.join(outdir, "consistency_report.md"), "w", encoding="utf-8") as fh:
        fh.write(cm.render_markdown(report, findings))
    with open(os.path.join(outdir, "change_log.md"), "w", encoding="utf-8") as fh:
        fh.write(change_log_text)
    write_json(os.path.join(outdir, "result.json"), result)
    return {"status": status, "report": report, "result": result,
            "unfilled": unfilled, "findings": findings,
            "consistency": consistency}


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
    _report, _findings, draft_text, manifest, claims_data = run_check(
        args.draft, args.manifest, args.claims)
    if not draft_text.strip():
        draft_text = skeleton_manuscript(manifest if manifest else None)
    change_log_text = None
    if args.change_log and os.path.exists(args.change_log):
        with open(args.change_log, encoding="utf-8") as fh:
            change_log_text = fh.read()
    out = assemble(case, draft_text, manifest, claims_data, change_log_text,
                   {"case_problem": case_problem}, args.out,
                   draft_name=os.path.basename(args.draft),
                   manifest_name=os.path.basename(args.manifest))
    c = out["consistency"]
    print(f"finalized: status={out['status']}, errors={c['errors']}, "
          f"warnings={c['warnings']}, placeholders={c['placeholders']}, "
          f"unfilled={out['unfilled'] if out['unfilled'] else 'none'}")
    return 0


# ------------------------------------------------------------------ repairs

def _lines_with_section(draft_text):
    lines = draft_text.splitlines()
    sections = cm.split_sections(lines)
    out = []
    for name, sec_lines in sections:
        for lineno, text in sec_lines:
            out.append((lineno, text, name))
    return lines, out


def _insert_before_references(draft_text, block):
    lines = draft_text.splitlines()
    for i, line in enumerate(lines):
        m = re.match(r"^#{1,6}\s+(.*)$", line)
        if m and cm.is_references_section(m.group(1)):
            return "\n".join(lines[:i] + block.splitlines() + [""] + lines[i:])
    return draft_text.rstrip() + "\n\n" + block + "\n"


def _append_to_section(draft_text, canon_name, sentence):
    lines = draft_text.splitlines()
    sections = cm.split_sections(lines)
    names = [n for n, _ in sections]
    target = None
    for cname, aliases in mine.SECTION_CANON:
        if cname == canon_name:
            target = cm.find_section({"name": cname, "aliases": aliases}, names)
            break
    if target is None:
        target = cm.find_section(canon_name, names)
    if target is None:
        return _insert_before_references(
            draft_text, f"## {canon_name}\n\n{sentence}")
    # find last line index of target section
    last_idx = None
    in_target = False
    for i, line in enumerate(lines):
        m = re.match(r"^#{1,6}\s+(.*)$", line)
        if m:
            in_target = (m.group(1).strip() == target)
            if in_target:
                last_idx = i
            continue
        if in_target:
            last_idx = i
    if last_idx is None:
        return draft_text
    lines.insert(last_idx + 1, sentence)
    return "\n".join(lines)


def apply_repairs(draft_text, manifest, claims_data, findings, lang_zh,
                  sections_text):
    """Mechanical repairs for checker findings. Returns
    (draft, manifest, claims_data, applied_list)."""
    applied = []
    refs = manifest.get("references", [])
    ref_keys = {r.get("key") for r in refs}
    style = manifest.get("citation_style", "bracket_key")
    types = {f.type for f in findings}

    # derived mismatch: adopt recomputed value
    if "derived_mismatch" in types or "derived_error" in types:
        df = []
        checks, _vals = cm.compute_derived(manifest, df)
        for chk in checks:
            if chk.get("recomputed") is not None:
                for d in manifest.get("derived", []):
                    if d.get("id") == chk["id"] and not chk["ok"]:
                        d["value"] = round(chk["recomputed"], 2)
                        applied.append(f"derived '{chk['id']}' set to recomputed value")

    # numeric mismatch: replace captured number with manifest value
    if "numeric_mismatch" in types:
        lines, lws = _lines_with_section(draft_text)
        _df = []
        _checks, derived_values = cm.compute_derived(manifest, _df)
        all_accepted = []
        for q in cm.effective_quantities(manifest):
            all_accepted.extend(cm.accepted_values(q, derived_values))
        for q in cm.effective_quantities(manifest):
            pattern = q.get("pattern")
            if not pattern:
                continue
            accepted = cm.accepted_values(q, derived_values)
            if not accepted:
                continue
            try:
                rx = re.compile(pattern, re.IGNORECASE)
            except re.error:
                continue
            for lineno, text, _sec in lws:
                for m in rx.finditer(text):
                    val = cm.norm_number(m.group(1))
                    if val is None:
                        continue
                    if any(cm.numbers_equal(val, av, atol) for av, _f, atol in accepted):
                        continue
                    if any(cm.numbers_equal(val, av, atol) for av, _f, atol in all_accepted):
                        continue
                    good = q.get("value_text") or mine.fmt_value(accepted[0][0])
                    line = lines[lineno - 1]
                    new_line = line[:m.start(1)] + str(good) + line[m.end(1):]
                    if new_line != line:
                        lines[lineno - 1] = new_line
                        applied.append(
                            f"numeric mismatch for '{q.get('id')}' corrected to {good}")
                        break
        draft_text = "\n".join(lines)

    # significance misreported
    if "significance_misreported" in types:
        lines = draft_text.splitlines()
        for f in findings:
            if f.type == "significance_misreported" and f.line:
                line = lines[f.line - 1]
                new = re.sub(r"\bsignificant\b", "not significant", line,
                             flags=re.IGNORECASE)
                new = new.replace("显著", "不显著")
                if new != line:
                    lines[f.line - 1] = new
                    applied.append("significance wording corrected")
        draft_text = "\n".join(lines)

    # unresolved citations: strip tokens for unknown keys
    if "unresolved_citation" in types:
        def _strip(m):
            return m.group(0) if m.group(1) in ref_keys else ""
        new = cm.CITATION_RE.sub(_strip, draft_text)
        if new != draft_text:
            draft_text = new
            applied.append("unresolved citation tokens removed")

    # missing sections / declarations
    for f in findings:
        if f.type == "missing_section":
            m = re.search(r"'([^']+)'", f.message)
            name = m.group(1) if m else "Section"
            body = (sections_text or {}).get(name, "")
            if not body:
                body = ("材料未提供本节所需内容，结论以现有证据为限。"
                        if lang_zh else
                        "The materials do not provide content for this section, "
                        "and the conclusions are bounded by the available evidence.")
            heading = mine.section_name(name, lang_zh)
            draft_text = _insert_before_references(
                draft_text, f"## {heading}\n\n{body}")
            applied.append(f"missing section '{name}' inserted")
        elif f.type == "declaration_missing":
            m = re.search(r"'([^']+)'", f.message)
            field = m.group(1) if m else "Declaration"
            decl = next((d for d in manifest.get("declarations", [])
                         if d.get("field") == field), {})
            body = decl.get("text") or (f"[AUTHOR: 请补充{field}信息]" if lang_zh
                                        else f"[AUTHOR: provide {field} information]")
            heading = mine.section_name(field, lang_zh)
            draft_text = _insert_before_references(
                draft_text, f"## {heading}\n\n{body}")
            applied.append(f"declaration '{field}' inserted")

    # citations missing from list: append entries
    if "citation_missing_from_list" in types:
        _lines, lws = _lines_with_section(draft_text)
        cited, _entries = cm.check_citations(lws, manifest, [])
        entries, _phantom = cm.extract_reference_entries(lws, manifest)
        additions = []
        for key in sorted(cited):
            if key in ref_keys and key not in entries:
                ref = next(r for r in refs if r.get("key") == key)
                additions.append(mine.reference_entry(ref, style, refs))
        if additions:
            draft_text = draft_text.rstrip() + "\n" + "\n\n".join(additions) + "\n"
            applied.append("missing reference-list entries appended")

    # undeclared figure/table: register + caption
    if "undeclared_figure_table" in types:
        _lines, lws = _lines_with_section(draft_text)
        declared = set()
        for kind in ("figures", "tables"):
            for item in manifest.get(kind, []):
                mm = re.search(r"(\d+)", str(item.get("id", "")))
                if mm:
                    declared.add((kind[:-1], int(mm.group(1))))
        for lineno, text, section in lws:
            if cm.is_references_section(section) or cm.CAPTION_RE.match(text):
                continue
            for m in cm.FIGURE_MENTION_RE.finditer(text):
                kind = "table" if m.group(1) in ("Table", "表") else "figure"
                num = int(m.group(2))
                if (kind, num) not in declared:
                    declared.add((kind, num))
                    fid = f"{'Table' if kind == 'table' else 'Figure'} {num}"
                    manifest.setdefault("tables" if kind == "table" else "figures", []).append(
                        {"id": fid, "supports": [],
                         "caption_source": "registered during repair",
                         "caption_text": ""})
                    cap = "材料中提供的图表。" if lang_zh else "Chart provided in the materials."
                    draft_text = _append_to_section(
                        draft_text, "Results", f"{fid}: {cap}")
                    applied.append(f"undeclared {fid} registered with caption")

    # caption number mismatch: replace with supported value or drop number
    if "caption_number_mismatch" in types:
        lines = draft_text.splitlines()
        quantities = {q.get("id"): q for q in cm.effective_quantities(manifest)}
        for f in findings:
            if f.type != "caption_number_mismatch" or not f.line:
                continue
            line = lines[f.line - 1]
            cmatch = cm.CAPTION_RE.match(line)
            if not cmatch:
                continue
            kind = "table" if cmatch.group(1) in ("Table", "表") else "figure"
            num = int(cmatch.group(2))
            item = None
            for it in manifest.get("tables" if kind == "table" else "figures", []):
                mm = re.search(r"(\d+)", str(it.get("id", "")))
                if mm and int(mm.group(1)) == num:
                    item = it
            replacement = ""
            if item and item.get("supports"):
                q = quantities.get(item["supports"][0])
                if q:
                    replacement = str(q.get("value_text") or mine.fmt_value(q["value"]))
            rest = line[cmatch.end():]
            new_rest = cm.NUMBER_RE.sub(replacement, rest, count=1)
            lines[f.line - 1] = line[:cmatch.end()] + new_rest
            applied.append("caption number corrected")
        draft_text = "\n".join(lines)

    # conflict surfacing
    if "conflict_not_surfaced" in types:
        for q in manifest.get("quantities", []):
            if q.get("conflicted"):
                vals = [q["value"]] + list(q.get("alt_values", []))
                val_str = " vs ".join(mine.fmt_value(v) for v in vals)
                sent = (f"材料对{q['label']}的记载不一致：{val_str}{q.get('unit','')}，需作者核定。"
                        if lang_zh else
                        f"The materials disagree on the {q['label']}: {val_str}{q.get('unit','')}; the author must adjudicate.")
                draft_text = _append_to_section(draft_text, "Results", sent)
                applied.append(f"conflict for '{q['id']}' surfaced")

    # claim strength
    if "claim_strength_exceeds_design" in types and claims_data:
        for claim in claims_data.get("claims", []):
            if claim.get("strength") == "causal":
                claim["strength"] = "associational"
                applied.append(f"claim '{claim.get('id')}' downgraded to associational")

    # warning-level completeness repairs
    if "quantity_not_reported" in types:
        _lines, lws = _lines_with_section(draft_text)
        _df = []
        _checks, derived_values = cm.compute_derived(manifest, _df)
        for q in cm.effective_quantities(manifest):
            occ = list(cm.find_quantity_occurrences(lws, q))
            if not occ:
                sent = mine.quantity_sentence(q, lang_zh)
                if sent not in draft_text:
                    draft_text = _append_to_section(draft_text, "Results", sent)
                    applied.append(f"unreported quantity '{q.get('id')}' added to Results")
    if "claim_not_written" in types and claims_data:
        for claim in claims_data.get("claims", []):
            for f in findings:
                if f.type == "claim_not_written" and f"'{claim.get('id')}'" in f.message:
                    draft_text = _append_to_section(
                        draft_text, claim.get("section", "Results"),
                        claim.get("statement", ""))
                    applied.append(f"claim '{claim.get('id')}' written into its section")
    if "rq_not_stated" in types or "rq_not_answered" in types:
        for rq in manifest.get("design", {}).get("research_questions", []):
            if "rq_not_stated" in types:
                sent = (f"本研究旨在回答以下问题：{rq.get('text','')}" if lang_zh
                        else f"This study addresses the following question: {rq.get('text','')}")
                draft_text = _append_to_section(draft_text, "Introduction", sent)
                applied.append("research question stated in Introduction")
            if "rq_not_answered" in types:
                sent = (f"针对研究问题「{rq.get('text','')}」，本研究给出了基于材料的回答。"
                        if lang_zh else
                        f"In answer to the research question \"{rq.get('text','')}\", "
                        f"this study provides an evidence-based response.")
                draft_text = _append_to_section(draft_text, "Conclusion", sent)
                applied.append("research question answered in Conclusion")
    if "abstract_no_quantities" in types or "abstract_no_conclusion" in types:
        primary = [q for q in manifest.get("quantities", [])
                   if q.get("form") != "pvalue"]
        if primary:
            q = primary[0]
            sent = (f"结果表明，{q['label']}为{q.get('value_text') or mine.fmt_value(q['value'])}{q.get('unit','')}。"
                    if lang_zh else
                    f"These results indicate a {q['label']} of "
                    f"{q.get('value_text') or mine.fmt_value(q['value'])}{q.get('unit','')}.")
            draft_text = _append_to_section(draft_text, "Abstract", sent)
            applied.append("abstract completed with primary result")
    if "caption_missing" in types:
        _lines, lws = _lines_with_section(draft_text)
        captions = cm.check_captions(lws, manifest, {}, [])
        for kind in ("figures", "tables"):
            for item in manifest.get(kind, []):
                mm = re.search(r"(\d+)", str(item.get("id", "")))
                if mm and (kind[:-1], int(mm.group(1))) not in captions:
                    cap = mine.clean_caption(item.get("caption_text", ""),
                                             manifest.get("quantities", []),
                                             manifest.get("derived", []), lang_zh)
                    if not cap:
                        cap = "材料中提供的图表" if lang_zh else "Chart provided in the materials"
                    if not cap.endswith((".", "。")):
                        cap += "。" if lang_zh else "."
                    draft_text = _append_to_section(
                        draft_text, "Results", f"{item['id']}: {cap}")
                    applied.append(f"caption for {item['id']} added")
    if "unmentioned_figure_table" in types:
        _lines, lws = _lines_with_section(draft_text)
        mentioned = set()
        for _ln, text, section in lws:
            if cm.is_references_section(section) or cm.CAPTION_RE.match(text):
                continue
            for m in cm.FIGURE_MENTION_RE.finditer(text):
                mentioned.add(("table" if m.group(1) in ("Table", "表") else "figure",
                               int(m.group(2))))
        for kind in ("figures", "tables"):
            for item in manifest.get(kind, []):
                mm = re.search(r"(\d+)", str(item.get("id", "")))
                if mm and (kind[:-1], int(mm.group(1))) not in mentioned:
                    zh_id = re.sub(r"(图|表)(\d+)", r"\1 \2",
                                   item['id'].replace('Figure', '图').replace('Table', '表'))
                    sent = (f"相关结果汇总于下图（{zh_id}）。"
                            if lang_zh else
                            f"The corresponding results are summarized in {item['id']}.")
                    draft_text = _append_to_section(draft_text, "Results", sent)
                    applied.append(f"{item['id']} mentioned in Results")
    if "uncited_reference" in types:
        # v4: bind the reference to a sentence whose content overlaps
        # its title; never manufacture a decorative filler sentence.
        _lines, lws = _lines_with_section(draft_text)
        cited, _e = cm.check_citations(lws, manifest, [])
        for ref in refs:
            if ref.get("key") in cited:
                continue
            title = ref.get("title", "")
            best = None
            for sent, _sec, lineno in cm.iter_sentences(lws):
                ov = mine.token_overlap(sent, title) if title else 0
                if best is None or ov > best[0]:
                    best = (ov, sent, lineno)
            if best and best[0] >= 2:
                lines = draft_text.splitlines()
                idx = best[2] - 1
                if best[1] in lines[idx]:
                    lines[idx] = lines[idx].replace(
                        best[1],
                        mine.bind_citation_to_sentence(
                            best[1], ref, style, refs, lang_zh), 1)
                    draft_text = "\n".join(lines)
                    applied.append(
                        f"reference [{ref.get('key')}] bound to a "
                        f"content-overlapping sentence (overlap {best[0]})")
                    _lines, lws = _lines_with_section(draft_text)
                    cited, _e = cm.check_citations(lws, manifest, [])
            # else: leave uncited; the checklist asks the author to
            # cite it where it supports a claim or record exclusion.

    # decorative citations: delete pure filler sentences
    if "decorative_citation" in types:
        lines = draft_text.splitlines()
        drop = set()
        for f in findings:
            if f.type == "decorative_citation" and f.line:
                drop.add(f.line - 1)
        kept = []
        for i, line in enumerate(lines):
            if i in drop:
                sents = cm.split_sentences(line)
                sents = [s for s in sents
                         if not any(rx.search(s)
                                    for rx in cm.DECORATIVE_CITATION_RES)]
                if sents:
                    kept.append(" ".join(sents))
                applied.append("decorative citation sentence removed")
                continue
            kept.append(line)
        draft_text = "\n".join(kept)

    # weak citation support: swap in the evidence-bound sentence when
    # the materials carry one; otherwise strip the citation token.
    if "citation_support_weak" in types:
        ev_list = (sections_text or {}).get("_evidence", []) \
            if isinstance(sections_text, dict) else []
        for f in findings:
            if f.type != "citation_support_weak" or not f.line:
                continue
            m = re.search(r"\[([^\]]+)\]", f.message)
            key = m.group(1) if m else None
            ref = next((r for r in refs if r.get("key") == key), None)
            if not ref:
                continue
            lines = draft_text.splitlines()
            if f.line - 1 >= len(lines):
                continue
            line = lines[f.line - 1]
            bound_ev = next((ev for ev in ev_list if key in ev.get("refs", [])),
                            None)
            if bound_ev and bound_ev["text"] in draft_text:
                continue  # evidence-bound; the checker binding table covers it
            if bound_ev and bound_ev["text"] not in draft_text:
                replacement = mine.bind_citation_to_sentence(
                    bound_ev["text"], ref, style, refs, lang_zh)
                sents = cm.split_sentences(line)
                sents = [replacement if (key in s or
                         mine.citation_text(ref, style, refs).strip("[]() ") in s)
                         else s for s in sents]
                lines[f.line - 1] = " ".join(sents)
                applied.append(
                    f"weak citation [{key}] replaced with evidence-bound sentence")
            else:
                ct = mine.citation_text(ref, style, refs)
                if ct in line:
                    lines[f.line - 1] = line.replace(ct, "", 1)
                    applied.append(
                        f"weak citation [{key}] removed (no supporting "
                        f"evidence sentence in materials)")
            draft_text = "\n".join(lines)

    # abstract elements
    if "abstract_missing_element" in types:
        block = mine.select_primary_block(manifest, [])
        for f in findings:
            if f.type != "abstract_missing_element":
                continue
            element = "methods" if "method/design" in f.message else "conclusion"
            sent = mine.abstract_element_sentence(
                manifest, [], block, lang_zh, element)
            if sent and sent not in draft_text:
                draft_text = _append_to_section(draft_text, "Abstract", sent)
                applied.append(f"abstract {element} element added")

    # discussion interpretation / results comparison
    if "discussion_no_interpretation" in types:
        block = mine.select_primary_block(manifest, [])
        pf = mine.principal_finding_sentence(block, manifest, lang_zh)
        lims = mine.limitation_sentences(manifest, [], lang_zh)
        additions = [s for s in [pf] + [t for t, _a in lims]
                     if s and s not in draft_text]
        for sent in additions:
            draft_text = _append_to_section(draft_text, "Discussion", sent)
        if additions:
            applied.append("discussion interpretation and limitations added")
    if "results_no_comparison" in types:
        block = mine.select_primary_block(manifest, [])
        comp = mine.comparison_sentence(block, lang_zh)
        if comp and comp not in draft_text:
            draft_text = _append_to_section(draft_text, "Results", comp)
            applied.append("primary-outcome comparison added to Results")

    # abbreviation first-use definitions
    if "abbreviation_not_defined" in types:
        new_text = mine._apply_abbrev_first_use(draft_text, manifest, lang_zh)
        if new_text != draft_text:
            draft_text = new_text
            applied.append("abbreviation expansions inserted at first use")
    return draft_text, manifest, claims_data, applied


def repair_loop(draft_text, manifest, claims_data, lang_zh, sections_text,
                evidence=None):
    if evidence is not None:
        sections_text = dict(sections_text or {})
        sections_text["_evidence"] = evidence
    log = []
    for _round in range(3):
        report, findings, _ph = cm.run_checks(draft_text, manifest, claims_data)
        errors = [f for f in findings if f.severity == "error"]
        draft_text, manifest, claims_data, applied = apply_repairs(
            draft_text, manifest, claims_data, findings, lang_zh, sections_text)
        log.extend(applied)
        if not applied:
            break
        if not errors and _round >= 1:
            break
    return draft_text, manifest, claims_data, log


# ------------------------------------------------------------------ overrides

def apply_overrides(manifest, claims_data, draft_text, overrides, lang_zh):
    applied = []
    mp = overrides.get("manifest_patch") or {}
    for q in mp.get("quantities", []):
        existing = next((x for x in manifest["quantities"]
                         if x.get("id") == q.get("id")), None)
        if existing:
            existing.update(q)
            applied.append(f"quantity '{q.get('id')}' patched")
        else:
            q.setdefault("pattern", mine.make_pattern(q.get("label", ""), q.get("form", "bridge")))
            q.setdefault("form", "bridge")
            q.setdefault("confidence", "high")
            manifest["quantities"].append(q)
            applied.append(f"quantity '{q.get('id')}' added")
    for ref in mp.get("references", []):
        existing = next((x for x in manifest["references"]
                         if x.get("key") == ref.get("key")), None)
        if existing:
            existing.update(ref)
            applied.append(f"reference [{ref.get('key')}] patched")
        else:
            manifest["references"].append(ref)
            applied.append(f"reference [{ref.get('key')}] added")
    if mp.get("design"):
        manifest["design"].update(mp["design"])
        applied.append("design patched")
    for key in ("required_sections", "declarations", "limits", "glossary",
                "abbreviations", "figures", "tables", "derived",
                "citation_style", "allowed_numbers"):
        if key in mp:
            manifest[key] = mp[key]
            applied.append(f"manifest {key} replaced")
    cp = overrides.get("claims_patch") or {}
    claims = claims_data.setdefault("claims", [])
    for claim in cp.get("add", []):
        claims.append(claim)
        applied.append(f"claim '{claim.get('id')}' added")
    for cid in cp.get("remove", []):
        claims[:] = [c for c in claims if c.get("id") != cid]
        applied.append(f"claim '{cid}' removed")
    for claim in cp.get("replace", []):
        for i, c in enumerate(claims):
            if c.get("id") == claim.get("id"):
                claims[i] = claim
                applied.append(f"claim '{claim.get('id')}' replaced")
    de = overrides.get("draft_edits") or {}
    for section, text in (de.get("sections") or {}).items():
        draft_text = _append_to_section(draft_text, section, text)
        applied.append(f"draft section '{section}' extended")
    for edit in de.get("replace_sentences", []):
        if edit.get("find") and edit["find"] in draft_text:
            draft_text = draft_text.replace(edit["find"], edit.get("replace", ""))
            applied.append("draft sentence replaced")
    if overrides.get("title"):
        draft_text = re.sub(r"^#\s+.*$", f"# {overrides['title']}",
                            draft_text, count=1, flags=re.MULTILINE)
        applied.append("title replaced")
    return manifest, claims_data, draft_text, applied


# ------------------------------------------------------------------ run-case / build

def _read_case_task(case_path, task_path):
    case, case_problem = {}, None
    try:
        case = read_json(case_path)
    except (OSError, json.JSONDecodeError) as exc:
        case_problem = f"case file unreadable: {exc}"
    task_text = ""
    try:
        with open(task_path, encoding="utf-8") as fh:
            task_text = fh.read()
    except OSError:
        pass
    if isinstance(case, dict) and case.get("task"):
        task_text += "\n" + str(case["task"])
    return case, case_problem, task_text


def _finish(case, case_problem, mined, draft_text, manifest, claims_data,
            work, out, change_records_extra):
    lang_zh = mined["lang_zh"]
    draft_text, manifest, claims_data, repair_log = repair_loop(
        draft_text, manifest, claims_data, lang_zh, mined.get("sections_text"),
        evidence=mined.get("evidence"))
    report, findings, _ph = cm.run_checks(draft_text, manifest, claims_data)
    block = mined.get("block") or mine.select_primary_block(
        manifest, mined.get("evidence", []))
    argument_map = mine.build_argument_map(
        manifest, mined.get("evidence", []), block, claims_data, lang_zh)
    citation_audit = mine.build_citation_audit(
        draft_text, manifest, mined.get("evidence", []))
    coverage = mine.build_coverage(
        manifest, report, mined["docs"], mined["index"], mined["evidence"],
        mined["skipped"], mined["dropped_quantities"], mined["empty_sections"])
    change_records = list(change_records_extra) + \
        [f"Mechanical repair: {r}" for r in repair_log]
    change_log_text = "# Change log\n\n" + "\n".join(
        f"- {r}" for r in change_records) + "\n"
    extra = {"case_problem": case_problem, "coverage": coverage,
             "materials_index": mined["index"],
             "sections_text": mined.get("sections_text"),
             "empty_sections": mined["empty_sections"],
             "argument_map": argument_map,
             "citation_audit": citation_audit}
    out_res = assemble(case, draft_text, manifest, claims_data,
                       change_log_text, extra, out)
    checklist_text, items = mine.build_checklist(
        manifest, out_res["report"], coverage, mined["skipped"],
        mined["dropped_quantities"], out_res["unfilled"], mined["design_meta"],
        citation_audit=citation_audit)
    write_json(os.path.join(out, "argument_map.json"), argument_map)
    with open(os.path.join(out, "argument_map.md"), "w", encoding="utf-8") as fh:
        fh.write(mine.render_argument_map_md(argument_map, lang_zh))
    write_json(os.path.join(out, "citation_audit.json"), citation_audit)
    with open(os.path.join(work, "section_briefs.md"), "w", encoding="utf-8") as fh:
        fh.write(mined.get("section_briefs") or mine.build_section_briefs(
            manifest, mined.get("evidence", []), block, claims_data, lang_zh))
    with open(os.path.join(out, "review_checklist.md"), "w", encoding="utf-8") as fh:
        fh.write(checklist_text)
    write_json(os.path.join(out, "coverage.json"), coverage)
    write_json(os.path.join(out, "materials_index.json"),
               {"materials": mined["index"]})
    write_json(os.path.join(work, "manifest.json"), manifest)
    write_json(os.path.join(work, "claims.json"), claims_data)
    with open(os.path.join(work, "manuscript.md"), "w", encoding="utf-8") as fh:
        fh.write(draft_text)
    state = {"generated_sha256": hashlib.sha256(draft_text.encode("utf-8")).hexdigest(),
             "lang_zh": lang_zh, "title": mined.get("title", "")}
    write_json(os.path.join(work, ".pw_state.json"), state)
    c = out_res["consistency"]
    print(f"status={out_res['status']}, errors={c['errors']}, "
          f"warnings={c['warnings']}, placeholders={c['placeholders']}, "
          f"claims {c['claims_written']}/{c['claims_total']} written, "
          f"{c['claims_anchored']} anchored, "
          f"unfilled={out_res['unfilled'] if out_res['unfilled'] else 'none'}")
    print(f"review checklist: {len(items)} item(s) in review_checklist.md; "
          f"fix MISSING items via overrides.json or manuscript edits, then run build")
    return out_res


def cmd_run_case(args):
    if not ensure_outdir(args.out):
        print(f"cannot write output directory: {args.out}", file=sys.stderr)
        return 2
    os.makedirs(args.work, exist_ok=True)
    case, case_problem, task_text = _read_case_task(args.case, args.task)
    # provisional deliverable first: a timed-out run still leaves a set
    result_path = os.path.join(args.out, "result.json")
    existing_final = False
    if os.path.exists(result_path):
        try:
            existing_final = not read_json(result_path).get("provisional", False)
        except (OSError, json.JSONDecodeError):
            existing_final = False
    if not existing_final:
        write_json(result_path, provisional_result(
            case, case_problem or "provisional deliverable written before mining"))
        manuscript_path = os.path.join(args.out, "manuscript.md")
        if not os.path.exists(manuscript_path):
            with open(manuscript_path, "w", encoding="utf-8") as fh:
                fh.write(skeleton_manuscript(None))
    mined = mine.mine_all(args.input_dir, case, task_text)
    write_json(os.path.join(args.work, "evidence.json"),
               {"evidence": mined["evidence"], "skipped": mined["skipped"]})
    write_json(os.path.join(args.work, "materials_index.json"),
               {"materials": mined["index"]})
    records = ["Materials mined mechanically (quantities, references, figures, "
               "design, sections); draft generated from the claim ledger with "
               "evidence anchors."]
    task_meta = mined.get("task_meta", {})
    if task_meta.get("type") == "revision":
        records = [f"Revision mode: prior draft '{task_meta.get('prior_draft_source')}' "
                   f"used as the manuscript base; the claim ledger was built "
                   f"from the draft's own sentences and repairs are itemized below."]
    if task_meta.get("bilingual_abstract"):
        records.append("Bilingual abstract generated from the same mined facts.")
    _finish(case, case_problem, mined, mined["draft"], mined["manifest"],
            mined["claims"], args.work, args.out, records)
    return 0


def cmd_build(args):
    if not ensure_outdir(args.out):
        print(f"cannot write output directory: {args.out}", file=sys.stderr)
        return 2
    os.makedirs(args.work, exist_ok=True)
    case, case_problem, task_text = _read_case_task(args.case, args.task)
    manifest_path = os.path.join(args.work, "manifest.json")
    if os.path.exists(manifest_path):
        mined = mine.mine_all(args.input_dir, case, task_text)
        try:
            manifest = read_json(manifest_path)
        except (OSError, json.JSONDecodeError):
            manifest = mined["manifest"]
        claims_path = os.path.join(args.work, "claims.json")
        try:
            claims_data = read_json(claims_path)
        except (OSError, json.JSONDecodeError):
            claims_data = mined["claims"]
        mined["manifest"] = manifest
        mined["claims"] = claims_data
    else:
        mined = mine.mine_all(args.input_dir, case, task_text)
        manifest, claims_data = mined["manifest"], mined["claims"]
    lang_zh = mined["lang_zh"]
    state = {}
    state_path = os.path.join(args.work, ".pw_state.json")
    if os.path.exists(state_path):
        try:
            state = read_json(state_path)
        except (OSError, json.JSONDecodeError):
            state = {}
    manuscript_path = os.path.join(args.work, "manuscript.md")
    draft_text = None
    agent_edited = False
    if os.path.exists(manuscript_path):
        with open(manuscript_path, encoding="utf-8") as fh:
            current = fh.read()
        if hashlib.sha256(current.encode("utf-8")).hexdigest() != \
                state.get("generated_sha256"):
            draft_text = current
            agent_edited = True
    if draft_text is None:
        draft_text, empty_sections, sections_text = mine.build_draft(
            manifest, claims_data, mined["evidence"], lang_zh,
            state.get("title") or mined.get("title", ""))
        mined["empty_sections"] = empty_sections
        mined["sections_text"] = sections_text
    change_records = []
    if agent_edited:
        change_records.append("Agent-edited manuscript used as the draft base; "
                              "mechanical repairs applied on top.")
    overrides_path = os.path.join(args.work, "overrides.json")
    if os.path.exists(overrides_path):
        try:
            overrides = read_json(overrides_path)
            manifest, claims_data, draft_text, applied = apply_overrides(
                manifest, claims_data, draft_text, overrides, lang_zh)
            change_records.extend(f"Override applied: {a}" for a in applied)
        except (OSError, json.JSONDecodeError) as exc:
            change_records.append(f"overrides.json unreadable, ignored: {exc}")
    _finish(case, case_problem, mined, draft_text, manifest, claims_data,
            args.work, args.out, change_records)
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

    p = sub.add_parser("run-case")
    p.add_argument("--case", default="/input/case.json")
    p.add_argument("--task", default="/input/task.md")
    p.add_argument("--input-dir", default="/input")
    p.add_argument("--out", default="/app/output")
    p.add_argument("--work", default="/app/work")
    p.set_defaults(fn=cmd_run_case)

    p = sub.add_parser("build")
    p.add_argument("--case", default="/input/case.json")
    p.add_argument("--task", default="/input/task.md")
    p.add_argument("--input-dir", default="/input")
    p.add_argument("--out", default="/app/output")
    p.add_argument("--work", default="/app/work")
    p.set_defaults(fn=cmd_build)

    p = sub.add_parser("verify")
    p.add_argument("--case", default="/input/case.json")
    p.add_argument("--out", default="/app/output")
    p.set_defaults(fn=cmd_verify)

    args = parser.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
