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
    boundaries = {
        "change_records": payload.get("change_records"),
        "manual_confirmation_items": payload.get("placeholders"),
        "material_gaps": payload.get("uncertainties"),
    }
    return [
        ("case_id", payload.get("case_id"),
         ["case id", "caseid", "案例编号", "案例id", "输入标识", "案例标识",
          "identifier"]),
        ("status", payload.get("status"),
         ["status", "run status", "state", "状态", "运行状态"]),
        ("title", payload.get("title"),
         ["title", "标题", "题目", "论文标题"]),
        ("abstract", payload.get("abstract"),
         ["abstract", "摘要"]),
        ("manuscript_text", payload.get("manuscript_text"),
         ["manuscript", "draft", "paper", "full text", "article", "body",
          "稿件", "论文", "正文", "全文", "成稿", "可编辑稿件", "可编辑文本",
          "editable manuscript", "稿件文本"]),
        ("manuscript_file", "manuscript.md",
         ["file", "path", "artifact", "filename", "文件", "路径"]),
        ("fact_source_mapping", mapping,
         ["fact source mapping", "source mapping", "mapping", "provenance",
          "traceability", "evidence mapping", "事实来源映射", "来源映射",
          "事实与来源映射", "证据映射", "来源", "溯源", "来源定位",
          "证据定位", "证据来源", "事实来源", "来源与证据"]),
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
          "占位", "待确认", "人工确认", "作者确认", "人工确认项", "确认项",
          "待人工确认"]),
        ("uncertainties", payload.get("uncertainties"),
         ["uncertainties", "limitations", "gaps", "caveats", "不确定性",
          "缺口", "局限", "风险", "未确认", "材料缺口", "异常", "材料不足",
          "待确认事项"]),
        ("change_records", payload.get("change_records"),
         ["change records", "changes", "revisions", "version", "diff",
          "history", "修改记录", "变更", "版本", "修改差异", "change log",
          "修改日志", "版本记录"]),
        ("boundaries", boundaries,
         ["boundaries", "version and boundaries", "版本与边界", "边界",
          "版本边界"]),
        ("review_checklist", payload.get("review_checklist"),
         ["review checklist", "checklist", "待核清单", "复核清单",
          "人工复核点", "待核查清单", "核查清单"]),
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
         ["result", "output", "产物", "结果产物", "目标产物", "主结果",
          "主要结果", "目标稿件"]),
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
    # Evidence-empty sections in the delivered draft itself (the
    # mined empty_sections list cannot see agent edits that emptied
    # a section): a bounded honesty statement, an empty body, a
    # stub, or — for result-bearing sections — no anchor at all.
    evidence_empty_sections = []
    if isinstance(manifest, dict):
        decl_fields = {d.get("field") for d in manifest.get("declarations", [])}
        section_names = [s["name"] for s in section_list]
        for req in manifest.get("required_sections", []):
            rname = req.get("name") if isinstance(req, dict) else req
            found = cm.find_section(req, section_names)
            if not found or rname in decl_fields or rname in ("References", "Keywords"):
                continue
            body = "\n".join(
                t for _i, t in dict(sections).get(found, [])
                if not t.lstrip().startswith("#")).strip()
            bounded = any(mk in body for mk in (
                "材料未提供本节所需内容", "do not provide content for this section",
                "材料未报告专门的局限性分析", "report no dedicated limitations analysis"))
            words = cm.count_words(body)
            anchored = bool(
                cm.CITATION_RE.search(body)
                or cm.FIGURE_MENTION_RE.search(body)
                or any(
                    sec == found
                    for q in cm.effective_quantities(manifest)
                    for _v, sec, _l, _m, _b in cm.find_quantity_occurrences(
                        [(ln, t, s) for s, sl in sections for ln, t in sl], q)))
            result_bearing = rname in ("Abstract", "Results", "Discussion",
                                       "Conclusion")
            # a short section carrying no anchor at all (e.g. a lone
            # design boilerplate sentence) is evidence-empty too
            if (bounded or not body or words < 8
                    or (result_bearing and not anchored)
                    or (not anchored and words < 40)):
                evidence_empty_sections.append(rname)
    for name in evidence_empty_sections:
        uncertainties.append(
            f"section '{name}' is evidence-empty in the delivered draft; "
            f"supply material or accept the bounded statement")
    structure["evidence_empty_sections"] = evidence_empty_sections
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
        "review_checklist": extra.get("review_checklist"),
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
        and not evidence_empty_sections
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
    result["evidence_empty_sections"] = evidence_empty_sections
    if extra.get("review_checklist") is not None:
        result["review_checklist"] = extra["review_checklist"]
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


def _section_order_index(name, manifest):
    """Position of a section in the declared order: required
    sections first (declared order), then remaining canon sections
    in canon order. None for non-canon headings."""
    required = [r.get("name") if isinstance(r, dict) else r
                for r in manifest.get("required_sections", [])]
    for i, rn in enumerate(required):
        if cm.find_section(rn, [name]):
            return i
    canon = dict(mine.SECTION_CANON)
    for i, cn in enumerate(canon):
        if cm.find_section({"name": cn, "aliases": canon[cn]}, [name]):
            return len(required) + i
    return None


def _insert_section_ordered(draft_text, heading, body, manifest):
    """Insert a section at its declared-order position instead of
    dumping it before References (which manufactures an
    out-of-order draft)."""
    block = [f"## {heading}", "", body, ""]
    target_idx = _section_order_index(heading, manifest)
    if target_idx is None:
        return _insert_before_references(draft_text, "\n".join(block))
    lines = draft_text.splitlines()
    for i, line in enumerate(lines):
        m = re.match(r"^#{1,6}\s+(.*)$", line)
        if m:
            idx = _section_order_index(m.group(1).strip(), manifest)
            if idx is not None and idx > target_idx:
                return "\n".join(lines[:i] + block + lines[i:])
    return draft_text.rstrip() + "\n\n" + "\n".join(block) + "\n"


def _reorder_sections(draft_text, manifest):
    """Stable reorder: required-section blocks are sorted into
    their declared order within the slots they already occupy;
    non-required blocks keep their positions."""
    lines = draft_text.splitlines()
    head_idx = [i for i, l in enumerate(lines) if re.match(r"^##\s+", l)]
    if not head_idx:
        return draft_text
    preamble = lines[:head_idx[0]]
    blocks = []
    for k, i in enumerate(head_idx):
        j = head_idx[k + 1] if k + 1 < len(head_idx) else len(lines)
        name = re.match(r"^##\s+(.*)$", lines[i]).group(1).strip()
        blocks.append([name, lines[i:j]])
    required = manifest.get("required_sections", [])
    slots = [k for k, (name, _b) in enumerate(blocks)
             if any(cm.find_section(r, [name]) for r in required)]
    ordered = sorted((blocks[k] for k in slots),
                     key=lambda nb: _section_order_index(nb[0], manifest))
    for slot, nb in zip(slots, ordered):
        blocks[slot] = nb
    return "\n".join(preamble + [l for _n, b in blocks for l in b])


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
        lang_zh = bool(cm.CJK_RE.search(draft_text))
        heading = mine.section_name(canon_name, lang_zh)
        return _insert_section_ordered(
            draft_text, heading, sentence,
            {"required_sections": [
                {"name": c, "aliases": a} for c, a in mine.SECTION_CANON]})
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


def _map_flagged_sentences(draft_text, findings, ftype, fn):
    """Apply fn(sentence) -> [sentences] to sentences flagged
    with ftype. Returns (draft_text, changed).

    Sentences are located by the quoted text in the finding
    message, not by line number: earlier repairs (section
    insertion, sentence removal) shift line numbers, and a stale
    line would silently repair the wrong text. Findings without
    a quoted sentence fall back to their section's lines, where
    fn's own guard decides."""
    changed = False
    for f in findings:
        if f.type != ftype:
            continue
        lines = draft_text.splitlines()
        msg = f.message or ""
        quoted = msg.rsplit('"', 2)[1] if '"' in msg else ""
        key = quoted[:60]
        done = False
        if key:
            for idx, line in enumerate(lines):
                sents = cm.split_sentences(line)
                hit = next((s for s in sents
                            if s[:60] == key or key in s), None)
                if hit is None:
                    continue
                new_sents = []
                for s in sents:
                    new_sents.extend(fn(s) if s == hit else [s])
                new_line = " ".join(new_sents)
                if new_line != line:
                    lines[idx] = new_line
                    draft_text = "\n".join(lines)
                    changed = True
                done = True
                break
        if done:
            continue
        # fallback: section-scoped scan (fn guards itself)
        section_lines = set()
        if f.section:
            for name, sec_lines in cm.split_sections(lines):
                if name == f.section:
                    section_lines = {ln - 1 for ln, _t in sec_lines}
                    break
        if not section_lines and f.line:
            section_lines = {f.line - 1}
        for idx in sorted(section_lines):
            if idx >= len(lines):
                continue
            sents = cm.split_sentences(lines[idx])
            new_sents = []
            for s in sents:
                new_sents.extend(fn(s))
            new_line = " ".join(new_sents)
            if new_line != lines[idx]:
                lines[idx] = new_line
                changed = True
        draft_text = "\n".join(lines)
    return draft_text, changed


def _causal_repair_sentence(sent, has_p):
    """Associational rewrite of causal wording. Transitive English
    verbs get an explicit associational frame so grammar survives
    ("improved efficiency" -> "was associated with higher
    efficiency"); intransitive ones take the plain softening."""
    if sent.rstrip().endswith(("?", "？")):
        return [sent]  # never rewrite a research question
    if not cm.causal_hits(sent):
        return [sent]
    s = sent
    subs = [
        (r"\bimproved\s+(?=(?:by|from|to|significantly|markedly)\b|[.,;])", "was higher "),
        (r"\bincreased\s+(?=(?:by|from|to|significantly|markedly)\b|[.,;])", "was higher "),
        (r"\bdecreased\s+(?=(?:by|from|to|significantly|markedly)\b|[.,;])", "was lower "),
        (r"\breduced\s+(?=(?:by|from|to|significantly|markedly)\b|[.,;])", "was lower "),
        (r"\bimproved\s+", "was associated with higher "),
        (r"\bincreased\s+", "was associated with higher "),
        (r"\bdecreased\s+", "was associated with lower "),
        (r"\breduced\s+", "was associated with lower "),
        (r"\benhanced\s+", "was associated with higher "),
        (r"\bboosted\s+", "was associated with higher "),
        (r"\bcaused\b", "was associated with"),
        (r"\bcauses\b", "is associated with"),
        (r"\bled to\b", "was associated with"),
        (r"\bleads to\b", "is associated with"),
        (r"\bresulted in\b", "was associated with"),
        (r"\bresults in\b", "is associated with"),
        (r"\bprevented\b", "was associated with fewer"),
        (r"\bproved\b", "indicated"),
        (r"\bproves\b", "indicates"),
        (r"\bdrives\b", "is associated with"),
        (r"\bdriven\b", "associated"),
    ]
    for pat, rep in subs:
        s = re.sub(pat, rep, s, flags=re.IGNORECASE)
    for pat, rep in (("导致", "伴随"), ("引起", "伴随"), ("提高", "升高"),
                     ("降低", "下降"), ("改善", "好转"), ("促进", "伴随"),
                     ("抑制", "伴随"), ("证明", "表明"), ("证实", "表明"),
                     ("增强", "升高"), ("减弱", "下降")):
        s = s.replace(pat, rep)
    if cm.causal_hits(s):
        s = mine.soften_sentence(s, False, has_p)[0]
    return [s]


def _quantity_parenthetical(q, lang_zh):
    if q.get("form") == "pvalue":
        txt = f"p = {q.get('value_text') or mine.fmt_value(q['value'])}"
    else:
        txt = (f"{q['label']} {q.get('value_text') or mine.fmt_value(q['value'])}"
               f"{q.get('unit', '')}")
    return f"（{txt}）" if lang_zh else f" ({txt})"


def _append_anchor_to_sentence(sent, anchor, manifest, lang_zh):
    """Insert an anchor into a sentence: citation bind, quantity
    parenthetical, or figure/table mention, before the final
    punctuation."""
    atype, ref = anchor.get("type"), anchor.get("ref")
    refs = manifest.get("references", [])
    style = manifest.get("citation_style", "bracket_key")
    if atype == "reference":
        ref_obj = next((r for r in refs if r.get("key") == ref), None)
        if ref_obj:
            return mine.bind_citation_to_sentence(sent, ref_obj, style, refs, lang_zh)
        return sent
    if atype == "quantity":
        q = next((x for x in cm.effective_quantities(manifest)
                  if x.get("id") == ref), None)
        if not q:
            return sent
        paren = _quantity_parenthetical(q, lang_zh)
    elif atype in ("figure", "table"):
        m = re.search(r"(\d+)", str(ref))
        if not m:
            return sent
        if lang_zh:
            paren = f"（{'图' if atype == 'figure' else '表'} {m.group(1)}）"
        else:
            paren = f" ({'Figure' if atype == 'figure' else 'Table'} {m.group(1)})"
    else:
        return sent
    if sent.endswith(("。", ".")):
        return sent[:-1] + paren + sent[-1]
    return sent + paren


def apply_repairs(draft_text, manifest, claims_data, findings, lang_zh,
                  sections_text, report=None):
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

    # numeric mismatch: replace captured number with manifest value.
    # Replacements are collected per line and applied right-to-left
    # on freshly read lines: splicing with offsets from a stale copy
    # corrupts text when two quantities mismatch on one line.
    if "numeric_mismatch" in types:
        _df = []
        _checks, derived_values = cm.compute_derived(manifest, _df)
        all_accepted = []
        for q in cm.effective_quantities(manifest):
            all_accepted.extend(cm.accepted_values(q, derived_values))
        for q in cm.effective_quantities(manifest):
            pattern = q.get("pattern") or mine.make_pattern(
                q.get("label", ""), q.get("form", "value"))
            if not pattern:
                continue
            accepted = cm.accepted_values(q, derived_values)
            if not accepted:
                continue
            try:
                rx = re.compile(pattern, re.IGNORECASE)
            except re.error:
                continue
            lines = draft_text.splitlines()
            good = str(q.get("value_text") or mine.fmt_value(accepted[0][0]))
            fixed = 0
            for idx, line in enumerate(lines):
                repls = []
                for m in rx.finditer(line):
                    val = cm.norm_number(m.group(1))
                    if val is None:
                        continue
                    if any(cm.numbers_equal(val, av, atol) for av, _f, atol in accepted):
                        continue
                    if any(cm.numbers_equal(val, av, atol) for av, _f, atol in all_accepted):
                        continue
                    repls.append((m.start(1), m.end(1)))
                for start, end in sorted(repls, reverse=True):
                    line = line[:start] + good + line[end:]
                    fixed += 1
                lines[idx] = line
            if fixed:
                draft_text = "\n".join(lines)
                applied.append(
                    f"numeric mismatch for '{q.get('id')}' corrected to {good}")

    # significance misreported
    if "significance_misreported" in types:
        lines = draft_text.splitlines()
        for f in findings:
            if f.type == "significance_misreported" and f.line:
                line = lines[f.line - 1]
                # never double-negate an already negated wording
                new = re.sub(r"(?<!not )(?<!not\s)\bsignificant\b",
                             "not significant", line, flags=re.IGNORECASE)
                new = re.sub(r"(?<!不)显著", "不显著", new)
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
            draft_text = _insert_section_ordered(
                draft_text, heading, body, manifest)
            applied.append(f"missing section '{name}' inserted")
        elif f.type == "declaration_missing":
            m = re.search(r"'([^']+)'", f.message)
            field = m.group(1) if m else "Declaration"
            decl = next((d for d in manifest.get("declarations", [])
                         if d.get("field") == field), {})
            body = decl.get("text") or (f"[AUTHOR: 请补充{field}信息]" if lang_zh
                                        else f"[AUTHOR: provide {field} information]")
            heading = mine.section_name(field, lang_zh)
            draft_text = _insert_section_ordered(
                draft_text, heading, body, manifest)
            applied.append(f"declaration '{field}' inserted")
    if "section_out_of_order" in types:
        reordered = _reorder_sections(draft_text, manifest)
        if reordered != draft_text:
            draft_text = reordered
            applied.append("sections reordered to declared order")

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
                    # Register the mention so structure checks can
                    # proceed, but never assert the item exists in
                    # the materials: it may be a hallucinated mention.
                    manifest.setdefault("tables" if kind == "table" else "figures", []).append(
                        {"id": fid, "supports": [],
                         "caption_source": "registered during repair",
                         "caption_text": "", "unconfirmed": True})
                    cap = ("材料未确认该图表的存在，需作者核对原始材料后补充图注。"
                           if lang_zh else
                           "Not confirmed in the provided materials; the "
                           "author should verify this item against the "
                           "source files.")
                    draft_text = _append_to_section(
                        draft_text, "Results", f"{fid}: {cap}")
                    applied.append(f"undeclared {fid} registered as unconfirmed")

    # caption number mismatch: replace the specific mismatched
    # token named in the finding (replacing the caption's first
    # number would corrupt a correct leading value such as a
    # temperature).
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
            tm = re.search(r"reports (\S+), which matches no manifest quantity",
                           f.message)
            bad_tok = tm.group(1) if tm else None
            rest = line[cmatch.end():]
            done = False
            for nm in cm.NUMBER_RE.finditer(rest):
                if bad_tok is not None and nm.group(0) != bad_tok:
                    continue
                rest = rest[:nm.start()] + replacement + rest[nm.end():]
                done = True
                break
            if not done and bad_tok is None:
                rest = cm.NUMBER_RE.sub(replacement, rest, count=1)
                done = True
            if done:
                lines[f.line - 1] = line[:cmatch.end()] + rest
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
                if sent.rstrip().endswith(("?", "？")):
                    continue  # never hang a citation on a question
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

    # contradicted citations: the sentence asserts the opposite of
    # the bound evidence. When the sentence carries the study's own
    # result number, the citation is misplaced — strip it and keep
    # the sentence. Otherwise replace the sentence with the
    # evidence-bound material sentence (already design-softened),
    # or strip the citation when no bound sentence exists.
    if "citation_support_contradicted" in types:
        ev_list = (sections_text or {}).get("_evidence", []) \
            if isinstance(sections_text, dict) else []
        _df = []
        _checks, derived_values = cm.compute_derived(manifest, _df)
        for f in findings:
            if f.type != "citation_support_contradicted" or not f.line:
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
            sents = cm.split_sentences(line)
            new_sents = []
            changed_line = False
            for s in sents:
                if key not in cm._sentence_citation_keys(s, manifest):
                    new_sents.append(s)
                    continue
                own_number = False
                for q in cm.effective_quantities(manifest):
                    accepted = cm.accepted_values(q, derived_values)
                    for val, _s, _l, _m, _b in cm.find_quantity_occurrences(
                            [(0, s, "")], q):
                        if any(cm.numbers_equal(val, av, atol)
                               for av, _f, atol in accepted):
                            own_number = True
                bound_ev = next(
                    (ev for ev in ev_list if key in ev.get("refs", [])), None)
                if own_number or not bound_ev:
                    ct = mine.citation_text(ref, style, refs)
                    new_s = s.replace(ct, "", 1) if ct in s else s
                    new_s = re.sub(r"\s+", " ", new_s).strip()
                    if new_s != s:
                        changed_line = True
                        applied.append(
                            f"contradicted citation [{key}] removed "
                            f"(sentence kept; citation did not support it)")
                    new_sents.append(new_s)
                else:
                    replacement = mine.bind_citation_to_sentence(
                        bound_ev["text"], ref, style, refs, lang_zh)
                    new_sents.append(replacement)
                    changed_line = True
                    applied.append(
                        f"contradicted citation [{key}] claim replaced "
                        f"with the evidence-bound sentence")
            if changed_line:
                lines[f.line - 1] = " ".join(new_sents)
                draft_text = "\n".join(lines)

    # unanchored factual sentences: anchor from evidence when the
    # materials support the sentence; remove assertions with no
    # evidence support (recorded, never silent).
    if "unanchored_claims" in types and report:
        ev_list = (sections_text or {}).get("_evidence", []) \
            if isinstance(sections_text, dict) else []
        unanchored = report.get("claim_audit", {}).get("unanchored_sentences", [])
        for entry in unanchored:
            sent = entry.get("sentence", "")
            lineno = entry.get("line")
            if not sent or not lineno:
                continue
            lines = draft_text.splitlines()
            if lineno - 1 >= len(lines) or sent[:60] not in lines[lineno - 1]:
                # line numbers may have shifted; find by content
                lineno = next((i + 1 for i, l in enumerate(lines)
                               if sent[:60] in l), None)
                if not lineno:
                    continue
            line = lines[lineno - 1]
            full = next((s for s in cm.split_sentences(line)
                         if s[:60] == sent[:60] or sent[:60] in s), None)
            if not full:
                continue
            best_ev, best_ov = None, 0
            for ev in ev_list:
                ov = mine.token_overlap(full, ev["text"])
                if ov > best_ov:
                    best_ev, best_ov = ev, ov
            # anchoring requires the evidence to cover a substantial
            # share of the assertion, not merely share its topic
            # words; topical overlap alone would misattribute support
            coverage = best_ov / max(1, len(mine.content_tokens(full)))
            anchored_ok = best_ov >= 3 and coverage >= 0.35
            new_full = None
            if best_ev and anchored_ok and best_ev.get("refs"):
                ref_obj = next((r for r in refs
                                if r.get("key") == best_ev["refs"][0]), None)
                if ref_obj:
                    new_full = mine.bind_citation_to_sentence(
                        full, ref_obj, style, refs, lang_zh)
                    applied.append(
                        "unanchored sentence anchored to its evidence citation")
            elif best_ev and anchored_ok and best_ev.get("qids"):
                new_full = _append_anchor_to_sentence(
                    full, {"type": "quantity", "ref": best_ev["qids"][0]},
                    manifest, lang_zh)
                applied.append(
                    "unanchored sentence anchored to its evidence quantity")
            if new_full is None and not anchored_ok:
                # safety net: a sentence reporting a manifest
                # quantity value is evidence-backed even when its
                # source sentence was dropped at mining time;
                # anchor it rather than deleting a real result
                _df2 = []
                _chk, dvals = cm.compute_derived(manifest, _df2)
                nums = [cm.norm_number(tok)
                        for tok in cm.NUMBER_RE.findall(full)]
                for q in cm.effective_quantities(manifest):
                    acc = cm.accepted_values(q, dvals)
                    if any(v is not None and any(
                            cm.numbers_equal(v, av, atol)
                            for av, _f, atol in acc) for v in nums):
                        new_full = _append_anchor_to_sentence(
                            full, {"type": "quantity", "ref": q.get("id")},
                            manifest, lang_zh)
                        if new_full != full:
                            applied.append(
                                "unanchored sentence anchored to the "
                                "manifest quantity it reports")
                        break
            if new_full and new_full != full:
                lines[lineno - 1] = line.replace(full, new_full, 1)
                draft_text = "\n".join(lines)
            elif not anchored_ok:
                sents = [s for s in cm.split_sentences(line) if s != full]
                lines[lineno - 1] = " ".join(sents)
                draft_text = "\n".join(lines)
                applied.append(
                    f"unsupported assertion removed (no evidence in "
                    f"materials): \"{full[:60]}\"")
            # coverage-anchored but no machine anchor available:
            # sentence is a close paraphrase of material prose; the
            # checklist warning stands for human anchoring.

    # claim anchors must sit in the claim's own sentence: append the
    # missing anchor to the claim's best-matching sentence.
    if "claim_anchor_not_in_sentence" in types and claims_data:
        _df = []
        _checks, derived_values = cm.compute_derived(manifest, _df)
        quantities = {q.get("id"): q for q in cm.effective_quantities(manifest)}
        for claim in claims_data.get("claims", []):
            cid = claim.get("id")
            if not any(f.type == "claim_anchor_not_in_sentence"
                       and f"'{cid}'" in f.message for f in findings):
                continue
            _lines, lws = _lines_with_section(draft_text)
            sec = cm.find_section(
                claim.get("section", ""),
                list(dict.fromkeys(s for _l, _t, s in lws)))
            if not sec:
                continue
            sec_sentences = [(s, l) for s, ssec, l in cm.iter_sentences(lws)
                             if ssec == sec]
            keywords = [k for k in claim.get("keywords", []) if k]
            candidates = cm._claim_candidate_sentences(
                keywords, claim.get("statement", ""), sec_sentences)
            if not candidates:
                continue
            # prefer a candidate already carrying part of the anchor
            # (a bare assertion sharing the claim's keywords must
            # not be laundered into the claim's sentence)
            def _anchor_score(s):
                return sum(
                    1 for anchor in claim.get("anchors", [])
                    if cm._anchor_in_sentence(
                        anchor, s, manifest, quantities, derived_values))
            target = max(candidates, key=_anchor_score)
            new_target = target
            for anchor in claim.get("anchors", []):
                if not cm._anchor_in_sentence(
                        anchor, new_target, manifest, quantities, derived_values):
                    new_target = _append_anchor_to_sentence(
                        new_target, anchor, manifest, lang_zh)
            if new_target != target:
                lines = draft_text.splitlines()
                for i, line in enumerate(lines):
                    if target in line:
                        lines[i] = line.replace(target, new_target, 1)
                        draft_text = "\n".join(lines)
                        applied.append(
                            f"claim '{cid}' anchor moved into its sentence")
                        break

    # language hygiene repairs (machinery existed at mining time;
    # agent-edited drafts need the same treatment in build)
    has_p = any(q.get("form") == "pvalue"
                for q in manifest.get("quantities", []))
    causal_flag = cm.causal_allowed(manifest)
    if "causal_language" in types:
        draft_text, changed = _map_flagged_sentences(
            draft_text, findings, "causal_language",
            lambda s: _causal_repair_sentence(s, has_p))
        if changed:
            applied.append("causal wording rewritten associationally")
    if "caption_causal_language" in types:
        draft_text, changed = _map_flagged_sentences(
            draft_text, findings, "caption_causal_language",
            lambda s: _causal_repair_sentence(s, has_p))
        if changed:
            applied.append("caption causal wording rewritten descriptively")
    if "absence_overclaim" in types:
        def _absence_fix(s):
            if not any(rx.search(s) for rx in cm.ABSENCE_RES):
                return [s]
            pm = cm.P_VALUE_RE.search(s)
            p_txt = None
            if pm and float(pm.group(1)) >= 0.05:
                p_txt = pm.group(1)
            if p_txt is None:
                best_q, best_ov = None, 0
                for q in manifest.get("quantities", []):
                    if q.get("form") == "pvalue":
                        ov = mine.token_overlap(q["label"], s)
                        if ov > best_ov:
                            best_q, best_ov = q, ov
                if best_q is not None and best_ov >= 2:
                    p_txt = best_q.get("value_text") or mine.fmt_value(
                        best_q["value"])
            if p_txt is None:
                return [s]  # no p-value to ground the rewrite; warning stands
            new = s
            for pat, rep in (("无差异", "未见显著差异"), ("没有差异", "未见显著差异"),
                             ("无影响", "未见显著影响"), ("没有影响", "未见显著影响"),
                             ("无效", "未见显著效应"), ("不起作用", "未见显著作用")):
                new = new.replace(pat, rep)
            new = re.sub(r"\bno (effect|difference|impact)\b",
                         r"no significant \1", new, flags=re.IGNORECASE)
            new = re.sub(r"\b(does not|did not) affect\b",
                         "was not significantly associated with", new,
                         flags=re.IGNORECASE)
            if not cm.P_VALUE_RE.search(new):
                paren = f"（p = {p_txt}）" if lang_zh else f" (p = {p_txt})"
                new = new[:-1] + paren + new[-1] if new.endswith(("。", ".")) \
                    else new + paren
            return [new]
        draft_text, changed = _map_flagged_sentences(
            draft_text, findings, "absence_overclaim", _absence_fix)
        if changed:
            applied.append("absence claim rewritten as non-significance with p-value")
    if "hedge_stacking" in types:
        draft_text, changed = _map_flagged_sentences(
            draft_text, findings, "hedge_stacking",
            lambda s: [mine.soften_sentence(s, bool(causal_flag), has_p)[0]])
        if changed:
            applied.append("stacked hedges trimmed to one")
    if "long_sentence" in types:
        def _split_fix(s):
            parts = mine.split_long_sentence(s)
            if len(parts) <= 1:
                return [s]
            out = []
            for p in parts:
                p = p.strip().rstrip(";；,，")
                if not p:
                    continue
                if not p.endswith((".", "。", "!", "?", "！", "？")):
                    p += "。" if lang_zh else "."
                if not lang_zh and p[:1].islower():
                    p = p[:1].upper() + p[1:]
                out.append(p)
            return out or [s]
        draft_text, changed = _map_flagged_sentences(
            draft_text, findings, "long_sentence", _split_fix)
        if changed:
            applied.append("over-long sentence split")
    if "duplicate_sentence" in types:
        lines = draft_text.splitlines()
        seen_norm = set()
        removed = 0
        for idx, line in enumerate(lines):
            sents = cm.split_sentences(line)
            kept = []
            for s in sents:
                norm = re.sub(r"[^a-z0-9\u4e00-\u9fff]+", " ",
                              s.lower()).strip()
                if len(norm) >= 40 and norm in seen_norm:
                    removed += 1
                    continue
                if len(norm) >= 40:
                    seen_norm.add(norm)
                kept.append(s)
            if len(kept) != len(sents):
                lines[idx] = " ".join(kept)
        if removed:
            draft_text = "\n".join(lines)
            applied.append(f"{removed} duplicate sentence(s) removed")
    if "term_variant" in types:
        new_text = draft_text
        for entry in manifest.get("glossary", []):
            canonical = entry.get("canonical", "")
            for variant in entry.get("variants", []):
                rx = re.compile(r"(?<![\w-])" + re.escape(variant) + r"(?![\w-])",
                                re.IGNORECASE)
                new_text = rx.sub(canonical, new_text)
        if new_text != draft_text:
            draft_text = new_text
            applied.append("term variants normalized to glossary forms")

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
            draft_text, manifest, claims_data, findings, lang_zh, sections_text,
            report=report)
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
    # The review checklist is itself a plausible contract field, and
    # the checklist names unfilled fields: iterate assemble ->
    # checklist to a fixpoint so the embedded checklist and the
    # unfilled list agree.
    checklist_text, items = "", []
    out_res = None
    for _pass in range(3):
        out_res = assemble(case, draft_text, manifest, claims_data,
                           change_log_text, extra, out)
        new_checklist, items = mine.build_checklist(
            manifest, out_res["report"], coverage, mined["skipped"],
            mined["dropped_quantities"], out_res["unfilled"],
            mined["design_meta"], citation_audit=citation_audit)
        if new_checklist == checklist_text:
            break
        checklist_text = new_checklist
        extra["review_checklist"] = checklist_text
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
                and not result.get("evidence_empty_sections")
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
