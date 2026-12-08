#!/usr/bin/env python3
"""Deep-research ledger driver (v2).

Modes:
  init   --case /input/case.json --work-dir /app/work --out-dir /app/output
         Write a provisional, contract-complete artifact set immediately.
  build  --case /input/case.json --ledger /app/work/ledger.json \
         --tool-log /app/work/tool-log.jsonl --out-dir /app/output
         Validate the ledger, derive coverage/conflicts/gaps/metrics,
         fill result.json from output_contract, and write all artifacts.
  verify --case /input/case.json --out-dir /app/output
         Re-read the delivered artifacts and check integrity/honesty.
  <ledger.json> --out-dir DIR   (legacy v1 mode: coverage.json + report.md)

Design rules: never zero-output when the output directory is writable;
never invent evidence; unknown contract fields stay null and are named in
unfilled_contract_fields; coverage counts distinct usable sources, not
passage fragments. Stdlib only, deterministic output.
"""

import argparse
import csv
import hashlib
import io
import json
import re
import sys
from pathlib import Path

QUALITY_RANK = {"high": 3, "moderate": 2, "low": 1, "unrated": 0}
DIRECTIONS = {"supports", "contradicts", "mixed", "descriptive"}
CLAIM_STATUSES = {"established", "contested", "unknown"}
CLAIM_KINDS = {"direct", "descriptive", "inference", "proposal"}
TOOL_STATUSES = {"ok", "empty", "error", "retry", "degraded"}
RECORD_DISPOSITIONS = {"included", "excluded", "duplicate", "unreadable"}
REASON_CODES = {
    "included", "duplicate", "out_of_scope", "wrong_population",
    "wrong_method", "no_relevant_evidence", "unreadable",
    "superseded_version", "insufficient_metadata", "other",
}

# Fixed source-credibility standard. Credibility grades the source class;
# evidence quality additionally grades fit for the sub-question.
SOURCE_TYPES = {
    "peer_reviewed_primary": ("A", 4, "peer-reviewed primary study"),
    "peer_reviewed_meta_analysis": ("A", 4, "peer-reviewed meta-analysis"),
    "peer_reviewed_systematic_review": ("A", 4, "peer-reviewed systematic review"),
    "dataset_record": ("B", 3, "curated dataset / registry record"),
    "institutional_report": ("B", 3, "institutional or agency report"),
    "preprint": ("B", 2, "preprint (not yet peer reviewed)"),
    "peer_reviewed_review": ("C", 2, "narrative review (secondary)"),
    "review": ("C", 2, "review (secondary)"),
    "secondary_report": ("C", 1, "secondary reporting of primary work"),
    "conference_abstract": ("C", 1, "conference abstract (limited detail)"),
    "vendor_claim": ("D", 0, "vendor / marketing claim"),
    "other": ("U", 0, "unclassified source"),
    "unknown": ("U", 0, "source type not recorded"),
}
SOURCE_TYPE_ALIASES = {
    "primary-study": "peer_reviewed_primary",
    "primary_study": "peer_reviewed_primary",
    "primary": "peer_reviewed_primary",
    "meta-analysis": "peer_reviewed_meta_analysis",
    "systematic-review": "peer_reviewed_systematic_review",
    "dataset": "dataset_record",
    "registry": "dataset_record",
    "report": "institutional_report",
    "vendor": "vendor_claim",
    "marketing": "vendor_claim",
}


def norm_key(s):
    return re.sub(r"[^a-z0-9]+", "_", str(s).strip().lower()).strip("_")


def identity_key(s):
    """Source-identity key that preserves CJK (norm_key would collapse
    distinct Chinese titles onto their latin suffixes)."""
    return re.sub(r"[^a-z0-9一-鿿]+", "_", str(s).strip().lower()).strip("_")


def as_list(v):
    if v is None:
        return []
    return v if isinstance(v, list) else [v]


def read_json_loose(path):
    """Return (data, error). Never raises."""
    try:
        text = Path(path).read_text(encoding="utf-8")
    except OSError as exc:
        return None, f"cannot read {path}: {exc}"
    try:
        return json.loads(text), None
    except json.JSONDecodeError as exc:
        return None, f"{path} is not valid JSON: {exc}"


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def extract_contract_fields(raw):
    fields = []

    def add(name):
        if isinstance(name, str) and name.strip() and name not in fields:
            fields.append(name)

    def walk(node):
        if isinstance(node, dict):
            for key, val in node.items():
                if norm_key(key) in ("output_contract", "outputcontract", "contract"):
                    if isinstance(val, dict):
                        for k in val:
                            add(k)
                    elif isinstance(val, list):
                        for item in val:
                            if isinstance(item, str):
                                add(item)
                            elif isinstance(item, dict):
                                for alias in ("name", "field", "key", "id"):
                                    if alias in item:
                                        add(item[alias])
                                        break
                else:
                    walk(val)
        elif isinstance(node, list):
            for item in node:
                walk(item)

    walk(raw)
    return fields


def extract_case_id(raw):
    if isinstance(raw, dict):
        for key in ("case_id", "caseId", "id", "task_id", "taskId"):
            if raw.get(key) not in (None, ""):
                return str(raw[key])
        for val in raw.values():
            found = extract_case_id(val)
            if found:
                return found
    elif isinstance(raw, list):
        for item in raw:
            found = extract_case_id(item)
            if found:
                return found
    return None


def extract_question(raw):
    if isinstance(raw, dict):
        for key in ("research_question", "question", "task", "title"):
            val = raw.get(key)
            if isinstance(val, str) and val.strip():
                return val.strip()
    return ""


def parse_case(case_path):
    info = {"case_id": None, "contract_fields": [], "question": "",
            "raw": None, "error": None}
    if not case_path:
        info["error"] = "no case path given"
        return info
    raw, err = read_json_loose(case_path)
    if err:
        info["error"] = err
        return info
    info["raw"] = raw
    info["case_id"] = extract_case_id(raw)
    info["contract_fields"] = extract_contract_fields(raw)
    info["question"] = extract_question(raw)
    return info


def inventory_inputs(input_dir):
    items = []
    root = Path(input_dir)
    if not root.exists():
        return items
    for path in sorted(p for p in root.rglob("*") if p.is_file()):
        rel = str(path.relative_to(root))
        try:
            digest = sha256_file(path)
            size = path.stat().st_size
        except OSError:
            digest, size = None, None
        items.append({"path": rel, "bytes": size, "sha256": digest,
                      "suffix": path.suffix.lower()})
    return items


def default_ledger(case_info, inventory):
    return {
        "research_question": case_info.get("question", ""),
        "scope": {"in": [], "out": []},
        "sub_questions": [],
        "sources": [],
        "records": [],
        "evidence": [],
        "claims": [],
        "conflicts": [],
        "assertions": [],
        "proposals": [],
        "limitations": [],
        "uncovered_scope": [],
        "input_inventory": inventory,
        "contract_values": {},
    }


def index_by_id(items, kind, problems, id_field="id"):
    out = {}
    for it in items or []:
        if not isinstance(it, dict) or not it.get(id_field):
            problems.append(f"{kind} entry without {id_field}: {it!r}")
            continue
        if it[id_field] in out:
            problems.append(f"duplicate {kind} id: {it[id_field]}")
        out[it[id_field]] = it
    return out


def topo_order(sqs, problems):
    order, state = [], {}

    def visit(sid, stack):
        if state.get(sid) == "done":
            return
        if state.get(sid) == "visiting":
            problems.append(
                f"dependency cycle involving {sid}: {' -> '.join(stack + [sid])}")
            return
        state[sid] = "visiting"
        for dep in sqs[sid].get("depends_on", []) or []:
            if dep not in sqs:
                problems.append(f"{sid} depends on unknown sub-question {dep}")
                continue
            visit(dep, stack + [sid])
        state[sid] = "done"
        order.append(sid)

    for sid in sqs:
        visit(sid, [])
    return order


def source_credibility(source):
    raw_type = norm_key(source.get("source_type") or source.get("kind") or "unknown")
    stype = SOURCE_TYPE_ALIASES.get(raw_type, raw_type)
    tier, score, label = SOURCE_TYPES.get(stype, SOURCE_TYPES["unknown"])
    return stype, tier, score, label


def evidence_usable(ev, sources):
    """Usable = adequate quality AND adequate source credibility."""
    src = sources.get(ev.get("source_id"), {})
    _, _, cred, _ = source_credibility(src)
    return QUALITY_RANK.get(ev.get("quality"), 0) >= 2 and cred >= 2


def distinct_sources(ev_list):
    return {e.get("source_id") for e in ev_list if e.get("source_id")}


def coverage_state(ev_list, search, sources):
    executed = bool((search or {}).get("executed"))
    if not ev_list:
        return "searched_no_evidence" if executed else "not_searched"
    usable = [e for e in ev_list if evidence_usable(e, sources)]
    sup = [e for e in usable if e.get("direction") == "supports"]
    con = [e for e in usable if e.get("direction") == "contradicts"]
    desc = [e for e in usable if e.get("direction") == "descriptive"]
    if sup and con:
        return "conflicting"
    same = sup or con
    if len(distinct_sources(same)) >= 2:
        return "sufficient"
    if len(distinct_sources(desc)) >= 2 and not same:
        return "sufficient"
    # One clear directional source (plus any mixed/descriptive
    # corroboration) is a single-source state, not weak-only. Mixed-only
    # evidence from one source is likewise single-source.
    if len(distinct_sources(same)) == 1:
        return "thin_single_source"
    mixed = [e for e in usable if e.get("direction") == "mixed"]
    if not same and len(distinct_sources(mixed)) == 1:
        return "thin_single_source"
    if len(distinct_sources(usable)) == 1:
        return "thin_single_source"
    return "thin_weak_only"


def claim_strength(ev_list, sources):
    if not ev_list:
        return "unanchored"
    usable = [e for e in ev_list if evidence_usable(e, sources)]
    sup = [e for e in usable if e.get("direction") == "supports"]
    con = [e for e in usable if e.get("direction") == "contradicts"]
    if sup and con:
        return "conflicting"
    same = sup or con or [e for e in usable
                          if e.get("direction") in ("mixed", "descriptive")]
    n = len(distinct_sources(same))
    if n >= 2:
        return "multi_source_consistent"
    if n == 1:
        return "single_source"
    return "weak_only"


def parse_tool_log(path):
    entries, errors = [], []
    if not path or not Path(path).exists():
        return entries, [f"tool log not found: {path}"]
    try:
        lines = Path(path).read_text(encoding="utf-8").splitlines()
    except OSError as exc:
        return entries, [f"cannot read tool log: {exc}"]
    for i, line in enumerate(lines, 1):
        if not line.strip():
            continue
        try:
            obj = json.loads(line)
            if not isinstance(obj, dict):
                errors.append(f"tool-log line {i} is not a JSON object")
                continue
            entries.append(obj)
        except json.JSONDecodeError as exc:
            errors.append(f"tool-log line {i} invalid JSON: {exc}")
    return entries, errors


def analyse(ledger, tool_entries=None, tool_errors=None):
    problems, warnings = [], []
    if not isinstance(ledger, dict):
        ledger = {}
        problems.append("ledger root is not a JSON object")
    sqs = index_by_id(ledger.get("sub_questions"), "sub_question", problems)
    sources = index_by_id(ledger.get("sources"), "source", problems,
                          id_field="source_id")
    evidence = index_by_id(ledger.get("evidence"), "evidence", problems)
    claims = index_by_id(ledger.get("claims"), "claim", problems)
    records = index_by_id(ledger.get("records"), "record", problems)
    conflicts_in = index_by_id(ledger.get("conflicts"), "conflict", problems)
    assertions = index_by_id(ledger.get("assertions"), "assertion", problems)
    proposals = index_by_id(ledger.get("proposals"), "proposal", problems)

    if not ledger.get("research_question"):
        problems.append("research_question is empty")
    if not sqs:
        problems.append("no sub-questions: decomposition missing")
    scope = ledger.get("scope") or {}
    if not scope.get("in") and not scope.get("out"):
        warnings.append("scope in/out not declared")

    # --- sources: credibility + duplicate identity -----------------
    source_report = {}
    seen_identity = {}
    for sid, src in sources.items():
        stype, tier, cred, label = source_credibility(src)
        source_report[sid] = {
            "title": src.get("title", ""), "source_type": stype,
            "credibility_tier": tier, "credibility_score": cred,
            "credibility_basis": src.get("credibility_basis") or label,
            "year": src.get("year"), "identifier": src.get("identifier", ""),
            "locator_scheme": src.get("locator_scheme", ""),
        }
        if not src.get("title"):
            warnings.append(f"source {sid} has no title")
        ident = identity_key(src.get("identifier") or src.get("title") or "")
        if ident:
            if ident in seen_identity:
                problems.append(
                    f"sources {seen_identity[ident]} and {sid} share identity "
                    f"{src.get('identifier') or src.get('title')!r} -- merge or "
                    f"distinguish versions")
            seen_identity[ident] = sid

    # --- records / screening reconciliation ------------------------
    record_report = {}
    for rid, rec in records.items():
        disp = rec.get("disposition")
        reason = rec.get("reason_code")
        if disp not in RECORD_DISPOSITIONS:
            problems.append(f"record {rid} disposition {disp!r} not in "
                            f"{sorted(RECORD_DISPOSITIONS)}")
        if reason not in REASON_CODES:
            problems.append(f"record {rid} reason_code {reason!r} not in "
                            f"{sorted(REASON_CODES)}")
        if disp == "excluded" and reason in (None, "included"):
            problems.append(f"record {rid} excluded without an exclusion reason")
        if reason == "other" and not rec.get("reason_note"):
            problems.append(f"record {rid} reason 'other' without reason_note")
        if disp == "included" and rec.get("source_id") not in sources:
            problems.append(f"record {rid} included but source_id "
                            f"{rec.get('source_id')!r} not in sources[]")
        for sq in as_list(rec.get("sub_questions")):
            if sq not in sqs:
                problems.append(f"record {rid} points at unknown sub-question {sq!r}")
        record_report[rid] = {
            "source_id": rec.get("source_id"), "title": rec.get("title", ""),
            "disposition": disp, "reason_code": reason,
            "reason_note": rec.get("reason_note", ""),
            "sub_questions": as_list(rec.get("sub_questions")),
        }
    if sqs and not records:
        problems.append("screening ledger (records[]) is empty -- every "
                        "corpus record needs a disposition")

    # --- evidence link + anchor checks -----------------------------
    ev_by_sq = {sid: [] for sid in sqs}
    for eid, ev in evidence.items():
        sq = ev.get("sub_question")
        if sq not in sqs:
            problems.append(f"evidence {eid} points at unknown sub-question {sq!r}")
        else:
            ev_by_sq[sq].append(ev)
        if ev.get("source_id") not in sources:
            problems.append(f"evidence {eid} points at unknown source "
                            f"{ev.get('source_id')!r}")
        if not ev.get("locator"):
            problems.append(f"evidence {eid} has no locator (unanchored)")
        if not ev.get("quote"):
            problems.append(f"evidence {eid} has no verbatim quote (unanchored)")
        if not ev.get("finding"):
            problems.append(f"evidence {eid} has no finding")
        if ev.get("direction") not in DIRECTIONS:
            problems.append(f"evidence {eid} direction {ev.get('direction')!r} "
                            f"not in {sorted(DIRECTIONS)}")
        if ev.get("quality") not in QUALITY_RANK:
            problems.append(f"evidence {eid} quality {ev.get('quality')!r} "
                            f"not in {sorted(QUALITY_RANK)}")
        elif ev["quality"] != "unrated" and not ev.get("quality_basis"):
            problems.append(f"evidence {eid} graded {ev['quality']} "
                            f"without quality_basis")

    # --- sub-questions: protocol + coverage ------------------------
    order = topo_order(sqs, problems)
    sq_report = {}
    for sid in order:
        sq = sqs[sid]
        search = sq.get("search") or {}
        ev_list = sorted(ev_by_sq[sid], key=lambda e: e["id"])
        state = coverage_state(ev_list, search, sources)
        if not sq.get("question"):
            problems.append(f"{sid} has no question text")
        if not sq.get("evidence_requirement"):
            problems.append(f"{sid} has no evidence_requirement "
                            f"(what evidence would answer it)")
        for dep in sq.get("depends_on", []) or []:
            if dep in sq_report and search.get("executed") \
                    and sq_report[dep]["state"] in ("not_searched",
                                                    "searched_no_evidence"):
                warnings.append(
                    f"{sid} was searched although dependency {dep} has state "
                    f"{sq_report[dep]['state']} -- check whether {sid}'s "
                    f"queries assumed {dep}'s answer")
        if search.get("executed"):
            for field in ("sources", "queries", "stopping",
                          "inclusion_rules", "exclusion_rules"):
                if not search.get(field):
                    problems.append(f"{sid} search executed but {field} "
                                    f"not recorded (protocol incomplete)")
            hits, screened = search.get("hits"), search.get("screened")
            inc, exc = search.get("included"), search.get("excluded")
            if isinstance(hits, int) and isinstance(screened, int) and hits < screened:
                problems.append(f"{sid} hits {hits} < screened {screened}")
            if all(isinstance(x, int) for x in (screened, inc, exc)) \
                    and screened != inc + exc:
                problems.append(f"{sid} screening does not reconcile: screened "
                                f"{screened} != included {inc} + excluded {exc}")
            for chg in search.get("protocol_changes") or []:
                if not chg.get("rescreened"):
                    problems.append(f"{sid} protocol change {chg.get('id','?')} "
                                    f"without re-screening recorded")
        elif ev_list:
            problems.append(f"{sid} has evidence but search.executed is false")
        usable = [e for e in ev_list if evidence_usable(e, sources)]
        # Cross-source consistency matrix: pairwise relations between
        # distinct usable sources carrying directional evidence.
        by_source = {}
        for e in usable:
            if e.get("direction") in ("supports", "contradicts"):
                by_source.setdefault(e.get("source_id"), []).append(e)
        cross_pairs = []
        src_ids = sorted(by_source)
        for i in range(len(src_ids)):
            for j in range(i + 1, len(src_ids)):
                a, b = src_ids[i], src_ids[j]
                da = {e.get("direction") for e in by_source[a]}
                db = {e.get("direction") for e in by_source[b]}
                ca = sorted({str(e.get("conditions") or "") for e in by_source[a]
                             if e.get("conditions")})
                cb = sorted({str(e.get("conditions") or "") for e in by_source[b]
                             if e.get("conditions")})
                if da & db and not (da ^ db):
                    relation = "consistent"
                elif da & db:
                    relation = "mixed_within_source"
                elif ca and cb and set(ca) != set(cb):
                    relation = "conflicting_condition_differing"
                else:
                    relation = "conflicting"
                cross_pairs.append({
                    "source_a": a, "source_b": b,
                    "directions_a": sorted(da), "directions_b": sorted(db),
                    "conditions_a": ca, "conditions_b": cb,
                    "relation": relation,
                })
        sq_report[sid] = {
            "question": sq.get("question", ""),
            "depends_on": sq.get("depends_on", []) or [],
            "evidence_requirement": sq.get("evidence_requirement", ""),
            "state": state,
            "cross_source_pairs": cross_pairs,
            "evidence_ids": [e["id"] for e in ev_list],
            "evidence_count": len(ev_list),
            "distinct_sources": sorted(distinct_sources(ev_list)),
            "distinct_usable_sources": sorted(distinct_sources(usable)),
            "quality_counts": {q: sum(1 for e in ev_list if e.get("quality") == q)
                               for q in QUALITY_RANK},
            "direction_counts": {d: sum(1 for e in ev_list
                                        if e.get("direction") == d)
                                 for d in sorted(DIRECTIONS)},
            "search": {
                "executed": bool(search.get("executed")),
                "sources": search.get("sources", []),
                "queries": search.get("queries", []),
                "inclusion_rules": search.get("inclusion_rules", []),
                "exclusion_rules": search.get("exclusion_rules", []),
                "stopping": search.get("stopping", ""),
                "hits": search.get("hits"), "screened": search.get("screened"),
                "included": search.get("included"),
                "excluded": search.get("excluded"),
                "protocol_changes": search.get("protocol_changes", []),
            },
        }

    # --- conflicts: derived + adjudication records -----------------
    conflict_report = {}
    derived_conflict_sqs = [sid for sid in order
                            if sq_report[sid]["state"] == "conflicting"]
    for sid in derived_conflict_sqs:
        ev_list = [evidence[e] for e in sq_report[sid]["evidence_ids"]]
        sup = [e["id"] for e in ev_list if e.get("direction") == "supports"]
        con = [e["id"] for e in ev_list if e.get("direction") == "contradicts"]
        rec = next((c for c in conflicts_in.values()
                    if c.get("sub_question") == sid), None)
        entry = {"sub_question": sid, "supporting_evidence": sup,
                 "contradicting_evidence": con, "adjudication_record": None}
        if rec is None:
            problems.append(f"{sid} has conflicting evidence but no "
                            f"adjudication record in conflicts[]")
        else:
            entry["adjudication_record"] = rec.get("id")
            for field in ("condition_differences", "quality_comparison",
                          "comparability", "adjudication",
                          "residual_uncertainty", "settling_evidence"):
                if not rec.get(field):
                    problems.append(f"conflict {rec.get('id')} missing {field}")
                entry[field] = rec.get(field, "")
        conflict_report[sid] = entry
    for cid, rec in conflicts_in.items():
        if rec.get("sub_question") not in derived_conflict_sqs:
            warnings.append(f"conflict record {cid} names {rec.get('sub_question')} "
                            f"which is not in a conflicting state")

    # --- claims ------------------------------------------------------
    claim_report = {}
    for cid, cl in claims.items():
        ev_ids = cl.get("evidence", []) or []
        missing = [e for e in ev_ids if e not in evidence]
        if missing:
            problems.append(f"claim {cid} cites unknown evidence {missing}")
        ev_list = [evidence[e] for e in ev_ids if e in evidence]
        status = cl.get("status")
        kind = cl.get("claim_kind", "direct")
        strength = claim_strength(ev_list, sources)
        if status not in CLAIM_STATUSES:
            problems.append(f"claim {cid} status {status!r} not in "
                            f"{sorted(CLAIM_STATUSES)}")
        if kind not in CLAIM_KINDS:
            problems.append(f"claim {cid} claim_kind {kind!r} not in "
                            f"{sorted(CLAIM_KINDS)}")
        if cl.get("sub_question") not in sqs:
            problems.append(f"claim {cid} points at unknown sub-question "
                            f"{cl.get('sub_question')!r}")
        for e in ev_list:
            if e.get("sub_question") != cl.get("sub_question"):
                warnings.append(f"claim {cid} cites {e['id']} from "
                                f"{e.get('sub_question')}, not "
                                f"{cl.get('sub_question')}")
        if status == "established":
            if not ev_list:
                problems.append(f"claim {cid} is 'established' with no evidence")
            if strength == "conflicting":
                problems.append(f"claim {cid} is 'established' but its usable "
                                f"evidence conflicts -- downgrade to 'contested'")
            if strength == "weak_only":
                problems.append(f"claim {cid} is 'established' on weak evidence only")
            if strength == "single_source":
                top = max(ev_list, key=lambda e: QUALITY_RANK.get(e.get("quality"), 0),
                          default={})
                _, tier, _, _ = source_credibility(sources.get(top.get("source_id"), {}))
                if not (top.get("quality") == "high" and tier in ("A", "B")
                        and cl.get("scope_bounded")):
                    problems.append(
                        f"claim {cid} is 'established' on a single source without "
                        f"a high-quality A/B-tier source and scope_bounded=true")
            if kind == "inference":
                premises = cl.get("premise_claims") or []
                if not premises or not cl.get("reasoning"):
                    problems.append(f"claim {cid} is an inference without "
                                    f"premise_claims/reasoning")
                for p in premises:
                    if claims.get(p, {}).get("status") != "established":
                        problems.append(f"claim {cid} inference rests on "
                                        f"non-established premise {p}")
        elif status == "contested":
            if strength != "conflicting":
                problems.append(f"claim {cid} is 'contested' but cited usable "
                                f"evidence does not show both sides "
                                f"(strength: {strength})")
            if cl.get("sub_question") not in conflict_report:
                problems.append(f"claim {cid} is 'contested' without a conflict "
                                f"adjudication record")
        elif status == "unknown":
            if sq_report.get(cl.get("sub_question"), {}).get("state") == "sufficient":
                warnings.append(f"claim {cid} is 'unknown' although its "
                                f"sub-question has sufficient evidence")
            if not cl.get("needed_evidence"):
                warnings.append(f"claim {cid} is 'unknown' without "
                                f"needed_evidence named")
        claim_report[cid] = {
            "text": cl.get("text", ""), "sub_question": cl.get("sub_question"),
            "status": status, "claim_kind": kind, "strength": strength,
            "evidence_ids": ev_ids,
            "distinct_usable_sources": sorted(distinct_sources(
                [e for e in ev_list if evidence_usable(e, sources)])),
            "scope": cl.get("scope", ""), "scope_bounded": bool(cl.get("scope_bounded")),
            "uncertainty": cl.get("uncertainty", ""),
            "needed_evidence": cl.get("needed_evidence", ""),
            "sub_question_state": sq_report.get(cl.get("sub_question"), {}).get("state"),
        }

    # --- assertions audit -------------------------------------------
    unanchored = []
    blocking_unanchored = []
    for cid, cl in claims.items():
        if not (cl.get("evidence") or cl.get("premise_claims")):
            unanchored.append({"id": cid, "kind": "claim",
                               "text": cl.get("text", "")})
            # An honest 'unknown' claim asserts no fact and is audited
            # through its needed_evidence; it stays listed for visibility
            # but does not block completion. An unknown claim that names
            # no needed evidence blocks like any unanchored assertion.
            if not (cl.get("status") == "unknown"
                    and cl.get("needed_evidence")):
                blocking_unanchored.append(cid)
    for aid, a in assertions.items():
        ev_ids = [e for e in (a.get("evidence") or []) if e in evidence]
        if a.get("evidence") and len(ev_ids) != len(a.get("evidence")):
            problems.append(f"assertion {aid} cites unknown evidence")
        if not ev_ids and not a.get("premise_claims"):
            unanchored.append({"id": aid, "kind": "assertion",
                               "text": a.get("text", "")})
            blocking_unanchored.append(aid)
    if blocking_unanchored:
        problems.append(f"{len(blocking_unanchored)} unanchored "
                        f"assertion(s): {blocking_unanchored}")

    # --- proposals ----------------------------------------------------
    proposal_report = {}
    status_rank = {"established": 3, "contested": 2, "unknown": 1}
    for pid, pr in proposals.items():
        supports = pr.get("supporting_claims") or []
        if not supports:
            problems.append(f"proposal {pid} has no supporting_claims")
        if not pr.get("constraints"):
            problems.append(f"proposal {pid} names no constraints")
        weakest = None
        for c in supports:
            st = claims.get(c, {}).get("status")
            if st is None:
                problems.append(f"proposal {pid} cites unknown claim {c}")
            elif weakest is None or status_rank.get(st, 0) < status_rank.get(weakest, 9):
                weakest = st
        proposal_report[pid] = {
            "text": pr.get("text", ""), "supporting_claims": supports,
            "constraints": pr.get("constraints", []),
            "inherited_status": weakest,
            "risks": pr.get("risks", []),
        }

    # --- tool log ------------------------------------------------------
    tool_report = {"entries": 0, "errors": list(tool_errors or []),
                   "unique_retrievals": 0, "duplicate_retrieval_steps": 0,
                   "failed_steps": 0, "empty_steps": 0}
    if tool_entries is not None:
        tool_report["entries"] = len(tool_entries)
        seqs = []
        retrieval_keys = {}
        for i, entry in enumerate(tool_entries, 1):
            seq = entry.get("seq", i)
            seqs.append(seq)
            if entry.get("status") not in TOOL_STATUSES:
                problems.append(f"tool-log seq {seq} status "
                                f"{entry.get('status')!r} not in {sorted(TOOL_STATUSES)}")
            served = as_list(entry.get("serves") or entry.get("sub_question"))
            for sq in served:
                if sq != "shared" and sq not in sqs:
                    problems.append(f"tool-log seq {seq} serves unknown "
                                    f"sub-question {sq!r}")
            if entry.get("status") in ("error", "degraded") and not entry.get("note"):
                problems.append(f"tool-log seq {seq} failed without a note")
            if entry.get("status") == "error":
                tool_report["failed_steps"] += 1
            if entry.get("status") == "empty":
                tool_report["empty_steps"] += 1
            if norm_key(entry.get("tool", "")) in ("search", "fetch", "retrieve"):
                key = json.dumps({"tool": norm_key(entry.get("tool", "")),
                                  "params": entry.get("params", {})},
                                 sort_keys=True, ensure_ascii=False)
                retrieval_keys[key] = retrieval_keys.get(key, 0) + 1
        if seqs != sorted(seqs) or len(set(seqs)) != len(seqs):
            problems.append("tool-log seq values are not unique and increasing")
        tool_report["unique_retrievals"] = len(retrieval_keys)
        tool_report["duplicate_retrieval_steps"] = sum(
            c - 1 for c in retrieval_keys.values() if c > 1)
        for err in tool_report["errors"]:
            problems.append(err)
        searched_sqs = {sid for sid, r in sq_report.items() if r["search"]["executed"]}
        logged_sqs = set()
        for entry in tool_entries:
            for sq in as_list(entry.get("serves") or entry.get("sub_question")):
                if sq in sqs:
                    logged_sqs.add(sq)
        for sid in sorted(searched_sqs - logged_sqs):
            warnings.append(f"{sid} search executed but no tool-log step serves it")

    # --- gaps ------------------------------------------------------------
    gaps = []
    for sid in order:
        st = sq_report[sid]["state"]
        sq = sqs[sid]
        needed = sq.get("needed_evidence") or sq.get("evidence_requirement", "")
        if st == "not_searched":
            gaps.append({"sub_question": sid, "kind": "retrieval_gap",
                         "basis": "sub-question not yet searched",
                         "needed_evidence": needed})
        elif st == "searched_no_evidence":
            gaps.append({"sub_question": sid, "kind": "searched_empty",
                         "basis": "search executed under stated protocol, "
                                  "no admissible evidence found",
                         "needed_evidence": needed})
        elif st == "thin_weak_only":
            gaps.append({"sub_question": sid, "kind": "weak_evidence_only",
                         "basis": "only low-credibility or low-quality evidence; "
                                  "treat as open",
                         "needed_evidence": needed})
        elif st == "thin_single_source":
            gaps.append({"sub_question": sid, "kind": "single_source",
                         "basis": "one usable source; corroboration missing",
                         "needed_evidence": needed})
        elif st == "conflicting":
            gaps.append({"sub_question": sid, "kind": "unresolved_conflict",
                         "basis": "usable evidence on both sides; see adjudication",
                         "needed_evidence": conflict_report.get(sid, {}).get(
                             "settling_evidence", needed)})

    limitations = list(ledger.get("limitations") or [])
    if not limitations:
        limitations = ["Evidence universe is bounded to the searched corpus "
                       "and the stated stopping rules; no global completeness "
                       "is claimed."]
    uncovered = list(ledger.get("uncovered_scope") or [])
    for g in gaps:
        uncovered.append(f"{g['sub_question']}: {g['kind']}")

    # --- metrics ----------------------------------------------------------
    n_claims = len(claims)
    # Backlink rate is measured over factual (established/contested)
    # claims; honest unknown claims assert no fact and are audited via
    # needed_evidence instead.
    factual_claims = [c for c in claim_report.values()
                      if c["status"] in ("established", "contested")]
    anchored_claims = sum(1 for c in factual_claims if c["evidence_ids"])
    anchored_ev = sum(1 for e in evidence.values()
                      if e.get("locator") and e.get("quote")
                      and e.get("source_id") in sources)
    metrics = {
        "claim_backlink_rate": (anchored_claims / len(factual_claims))
                               if factual_claims else None,
        "evidence_anchor_rate": (anchored_ev / len(evidence)) if evidence else None,
        "sub_questions_total": len(sqs),
        "sub_questions_sufficient": sum(
            1 for r in sq_report.values() if r["state"] == "sufficient"),
        "sub_questions_conflicting": len(derived_conflict_sqs),
        "adjudications_complete": sum(
            1 for c in conflict_report.values() if c.get("adjudication")),
        "records_total": len(records),
        "records_included": sum(1 for r in record_report.values()
                                if r["disposition"] == "included"),
        "distinct_sources": len(sources),
        "evidence_entries": len(evidence),
        "claims_total": n_claims,
        "unanchored_assertions": len(unanchored),
        "tool_steps": tool_report["entries"],
        "unique_retrievals": tool_report["unique_retrievals"],
        "duplicate_retrieval_steps": tool_report["duplicate_retrieval_steps"],
        "failed_tool_steps": tool_report["failed_steps"],
        "validation_problems_blocked": len(problems),
    }
    # Ablation baseline on the same ledger evidence: a naive single-passage
    # path (best passage per sub-question, no screening reconciliation, no
    # credibility gating, no conflict adjudication) vs the full pipeline.
    naive_picks = {}
    for sid in order:
        evs = [evidence[e] for e in sq_report[sid]["evidence_ids"]]
        if evs:
            naive_picks[sid] = max(
                evs, key=lambda e: (QUALITY_RANK.get(e.get("quality"), 0),
                                    e["id"]))
    metrics["baseline_comparison"] = {
        "naive_single_passage": {
            "sub_questions_answered": len(naive_picks),
            "distinct_sources": len({e.get("source_id")
                                     for e in naive_picks.values()}),
            "conflicts_detected": 0,
            "claims_with_backlink": len(naive_picks),
            "screening_reconciled": False,
            "overclaimed_answers": sum(
                1 for sid in naive_picks
                if sq_report[sid]["state"] != "sufficient"),
        },
        "full_pipeline": {
            "sub_questions_answered": sum(
                1 for r in sq_report.values()
                if r["state"] in ("sufficient", "conflicting")),
            "distinct_usable_sources": len({
                s for r in sq_report.values()
                for s in r["distinct_usable_sources"]}),
            "conflicts_detected": len(derived_conflict_sqs),
            "claims_with_backlink": anchored_claims,
            "screening_reconciled": all(
                (r["search"].get("screened") or 0)
                == (r["search"].get("included") or 0)
                + (r["search"].get("excluded") or 0)
                for r in sq_report.values()),
            "overclaimed_answers": 0,
        },
        "note": ("Naive baseline = best single passage per sub-question "
                 "from the same evidence pool, without screening, "
                 "credibility gating or adjudication. It 'answers' "
                 "more sub-questions only because it never detects "
                 "conflicts or insufficiency: overclaimed_answers "
                 "counts its answers on sub-questions whose full "
                 "coverage state is not sufficient. Computed "
                 "deterministically on this case's ledger."),
    }

    coverage = {
        "research_question": ledger.get("research_question", ""),
        "scope": scope,
        "sub_question_order": order,
        "sub_questions": sq_report,
        "sources": source_report,
        "records": record_report,
        "claims": claim_report,
        "conflicts": conflict_report,
        "gaps": gaps,
        "unanchored_assertions": unanchored,
        "proposals": proposal_report,
        "limitations": limitations,
        "uncovered_scope": uncovered,
        "tool_log": tool_report,
        "metrics": metrics,
        "problems": problems,
        "warnings": warnings,
        "summary": {
            "sub_questions": len(sqs), "sources": len(sources),
            "records": len(records), "evidence": len(evidence),
            "claims": n_claims,
            "states": {st: sum(1 for r in sq_report.values() if r["state"] == st)
                       for st in sorted({r["state"] for r in sq_report.values()})},
        },
    }
    return coverage, sources, evidence


def derive_status(coverage, unfilled):
    if coverage["problems"] or unfilled:
        return "partial"
    if not coverage["sub_questions"]:
        return "partial"
    if coverage["summary"]["evidence"] == 0:
        searched = any(r["search"]["executed"]
                       for r in coverage["sub_questions"].values())
        return "unable_to_judge" if searched else "partial"
    return "complete"


def esc(text):
    return str(text or "").replace("|", "\\|").replace("\n", " ")


def render_report(ledger, coverage, sources, evidence):
    lines = []
    lines.append(f"# Deep research report — {coverage['research_question']}")
    lines.append("")
    lines.append("## Answer first — 综合结论")
    lines.append("")
    by_status = {"established": [], "contested": [], "unknown": []}
    for cid, cl in coverage["claims"].items():
        if cl["status"] in by_status:
            by_status[cl["status"]].append((cid, cl))
    labels = {
        "established": "Established — 已确立 (evidence supports, no live conflict)",
        "contested": "Contested — 有争议 (usable evidence on both sides)",
        "unknown": "Unknown — 无法确定 (evidence insufficient)",
    }
    for status in ("established", "contested", "unknown"):
        lines.append(f"### {labels[status]}")
        lines.append("")
        if not by_status[status]:
            lines.append("- (none)")
        for cid, cl in sorted(by_status[status]):
            ev = ", ".join(cl["evidence_ids"]) or "no evidence cited"
            lines.append(
                f"- **{cid}** ({cl['sub_question']}, strength: {cl['strength']}, "
                f"kind: {cl['claim_kind']}): {cl['text']} [evidence: {ev}]")
            if cl.get("uncertainty"):
                lines.append(f"  - Uncertainty: {cl['uncertainty']}")
            if cl.get("needed_evidence"):
                lines.append(f"  - Needed evidence: {cl['needed_evidence']}")
        lines.append("")
    if coverage["proposals"]:
        lines.append("### Bounded proposals — 有界建议")
        lines.append("")
        for pid, pr in sorted(coverage["proposals"].items()):
            lines.append(
                f"- **{pid}** (inherits: {pr['inherited_status']}): {pr['text']} "
                f"[claims: {', '.join(pr['supporting_claims'])}; "
                f"constraints: {'; '.join(map(str, pr['constraints']))}]")
        lines.append("")

    lines.append("## Decomposition — 问题拆解")
    lines.append("")
    scope = coverage.get("scope") or {}
    lines.append(f"- Scope in: {'; '.join(map(str, scope.get('in', []))) or '—'}")
    lines.append(f"- Scope out: {'; '.join(map(str, scope.get('out', []))) or '—'}")
    lines.append("")
    for sid in coverage["sub_question_order"]:
        rep = coverage["sub_questions"][sid]
        lines.append(
            f"- **{sid}** (depends on: {', '.join(rep['depends_on']) or '—'}): "
            f"{rep['question']}  Evidence requirement: "
            f"{rep['evidence_requirement'] or '—'}")
    lines.append("")

    lines.append("## Search coverage — 检索覆盖")
    lines.append("")
    lines.append("| SQ | Executed | Hits | Screened | Included | Excluded | Stopping rule |")
    lines.append("|---|---|---|---|---|---|---|")
    for sid in coverage["sub_question_order"]:
        s = coverage["sub_questions"][sid]["search"]
        lines.append(
            f"| {sid} | {s['executed']} | {s['hits']} | {s['screened']} | "
            f"{s['included']} | {s['excluded']} | {esc(s['stopping'])} |")
    lines.append("")
    lines.append(f"- Records in screening ledger: {coverage['summary']['records']} "
                 f"(included: {coverage['metrics']['records_included']})")
    lines.append(f"- Tool steps: {coverage['tool_log']['entries']}; unique "
                 f"retrievals: {coverage['tool_log']['unique_retrievals']}; "
                 f"duplicate retrieval steps: "
                 f"{coverage['tool_log']['duplicate_retrieval_steps']}; "
                 f"failed steps: {coverage['tool_log']['failed_steps']}")
    lines.append("")

    lines.append("## Evidence backlinks — 证据回链")
    lines.append("")
    for sid in coverage["sub_question_order"]:
        rep = coverage["sub_questions"][sid]
        lines.append(f"### {sid} — {rep['question']}")
        lines.append("")
        lines.append(
            f"- Coverage state: **{rep['state']}** ({rep['evidence_count']} "
            f"entries; distinct usable sources: "
            f"{', '.join(rep['distinct_usable_sources']) or '—'})")
        lines.append("")
        if rep["evidence_ids"]:
            lines.append("| ID | Source (tier) | Locator | Finding | Direction | Quality |")
            lines.append("|---|---|---|---|---|---|")
            for eid in rep["evidence_ids"]:
                ev = evidence[eid]
                srep = coverage["sources"].get(ev.get("source_id"), {})
                lines.append(
                    f"| {eid} | {esc(srep.get('title') or ev.get('source_id'))} "
                    f"({srep.get('credibility_tier','U')}) | "
                    f"{esc(ev.get('locator',''))} | {esc(ev.get('finding',''))} | "
                    f"{ev.get('direction','')} | {ev.get('quality','')} |")
            lines.append("")
            for eid in rep["evidence_ids"]:
                ev = evidence[eid]
                if ev.get("quote"):
                    lines.append(f"> {eid} ({ev.get('source_id')}, "
                                 f"{ev.get('locator','')}): “{ev['quote']}”")
            lines.append("")
        else:
            lines.append("No evidence entries. See gaps below for the basis.")
            lines.append("")

    lines.append("### 结论→证据→原文 回链总表 (claim backlink chain)")
    lines.append("")
    lines.append("| Claim | Status | Evidence | Source | Locator | Verbatim quote |")
    lines.append("|---|---|---|---|---|---|")
    any_chain = False
    for cid, cl in sorted(coverage["claims"].items()):
        for eid in cl["evidence_ids"]:
            ev = evidence.get(eid, {})
            srep = coverage["sources"].get(ev.get("source_id"), {})
            quote = str(ev.get("quote", ""))
            if len(quote) > 160:
                quote = quote[:160] + "…"
            lines.append(
                f"| {cid} | {cl['status']} | {eid} | "
                f"{esc(srep.get('title') or ev.get('source_id'))} "
                f"({srep.get('credibility_tier', 'U')}) | "
                f"{esc(ev.get('locator', ''))} | {esc(quote)} |")
            any_chain = True
    if not any_chain:
        lines.append("| — | — | — | — | — | (no anchored claims yet) |")
    lines.append("")

    lines.append("## Conflicts — 冲突证据")
    lines.append("")
    if not coverage["conflicts"]:
        lines.append("- No sub-question currently shows conflicting usable evidence.")
    for sid, conf in coverage["conflicts"].items():
        lines.append(f"### {sid}")
        lines.append("")
        lines.append(f"- Supporting: {conf['supporting_evidence']}")
        lines.append(f"- Contradicting: {conf['contradicting_evidence']}")
        for field in ("condition_differences", "quality_comparison",
                      "comparability", "adjudication", "residual_uncertainty",
                      "settling_evidence"):
            lines.append(f"- {field}: {conf.get(field) or 'MISSING — adjudication incomplete'}")
        lines.append("")
    lines.append("### 跨源一致性矩阵 (cross-source consistency)")
    lines.append("")
    any_pair = False
    for sid in coverage["sub_question_order"]:
        pairs = coverage["sub_questions"][sid].get("cross_source_pairs", [])
        for p in pairs:
            any_pair = True
            lines.append(
                f"- {sid}: {p['source_a']} ({'/'.join(p['directions_a'])}) × "
                f"{p['source_b']} ({'/'.join(p['directions_b'])}) → "
                f"**{p['relation']}**"
                + (f"; conditions A: {'; '.join(p['conditions_a'])}; "
                   f"B: {'; '.join(p['conditions_b'])}"
                   if p["conditions_a"] or p["conditions_b"] else ""))
    if not any_pair:
        lines.append("- Fewer than two usable sources carry directional "
                     "evidence for any sub-question; no pairwise relation "
                     "can be derived.")
    lines.append("")

    lines.append("## Research gaps — 研究空白")
    lines.append("")
    if not coverage["gaps"]:
        lines.append("- No gaps derived from the ledger.")
    for g in coverage["gaps"]:
        lines.append(f"- **{g['sub_question']}** [{g['kind']}]: {g['basis']} "
                     f"Needed: {g.get('needed_evidence') or '—'}")
    lines.append("")

    lines.append("## Limitations — 局限与未覆盖范围")
    lines.append("")
    for item in coverage["limitations"]:
        lines.append(f"- {item}")
    for item in coverage["uncovered_scope"]:
        lines.append(f"- Uncovered: {item}")
    lines.append("")

    lines.append("## Methods — 方法与工具日志")
    lines.append("")
    for sid in coverage["sub_question_order"]:
        s = coverage["sub_questions"][sid]["search"]
        lines.append(
            f"- **{sid}**: executed={s['executed']}; sources={s['sources']}; "
            f"queries={s['queries']}; inclusion={s['inclusion_rules']}; "
            f"exclusion={s['exclusion_rules']}; stopping={s['stopping']!r}")
    lines.append("")
    lines.append("## Metrics — 可核验指标")
    lines.append("")
    for key, val in coverage["metrics"].items():
        if isinstance(val, (dict, list)):
            val = json.dumps(val, ensure_ascii=False)
        lines.append(f"- {key}: {val}")
    lines.append("")
    bc = coverage["metrics"].get("baseline_comparison") or {}
    if bc:
        lines.append("### 增益对照 (ablation vs naive single-passage baseline)")
        lines.append("")
        lines.append(f"- Naive: {json.dumps(bc.get('naive_single_passage'), ensure_ascii=False)}")
        lines.append(f"- Full pipeline: {json.dumps(bc.get('full_pipeline'), ensure_ascii=False)}")
        lines.append(f"- {bc.get('note', '')}")
        lines.append("")
    lines.append("## Ledger validation — 台账校验")
    lines.append("")
    lines.append(f"- Problems: {coverage['problems'] or 'none'}")
    lines.append(f"- Warnings: {coverage['warnings'] or 'none'}")
    lines.append(f"- Unanchored assertions: "
                 f"{[u['id'] for u in coverage['unanchored_assertions']] or 'none'}")
    lines.append("")
    return "\n".join(lines)


def evidence_matrix_csv(coverage, evidence):
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(["evidence_id", "sub_question", "source_id", "source_title",
                     "source_type", "credibility_tier", "locator", "quote",
                     "finding", "direction", "quality", "quality_basis",
                     "conditions", "usable"])
    for eid in sorted(evidence):
        ev = evidence[eid]
        srep = coverage["sources"].get(ev.get("source_id"), {})
        writer.writerow([
            eid, ev.get("sub_question", ""), ev.get("source_id", ""),
            srep.get("title", ""), srep.get("source_type", ""),
            srep.get("credibility_tier", ""), ev.get("locator", ""),
            ev.get("quote", ""), ev.get("finding", ""), ev.get("direction", ""),
            ev.get("quality", ""), ev.get("quality_basis", ""),
            ev.get("conditions", ""),
            str(evidence_usable(ev, {k: {"source_type": v["source_type"]}
                                     for k, v in coverage["sources"].items()})).lower(),
        ])
    return buf.getvalue()


def screening_csv(coverage):
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(["record_id", "source_id", "title", "disposition",
                     "reason_code", "reason_note", "sub_questions"])
    for rid in sorted(coverage["records"]):
        r = coverage["records"][rid]
        writer.writerow([rid, r["source_id"] or "", r["title"], r["disposition"],
                         r["reason_code"], r["reason_note"],
                         ";".join(r["sub_questions"])])
    return buf.getvalue()


FIELD_ALIASES = {
    "research_question": ["research_question", "研究问题"],
    "sub_questions": ["sub_question", "decomposition", "子问题", "问题拆解",
                      "拆解树", "拆解"],
    "search_protocol": ["search_protocol", "retrieval_plan", "search_plan",
                        "retrieval_protocol", "检索计划", "检索方案",
                        "检索策略", "检索式"],
    "search_coverage": ["search_coverage", "retrieval_coverage", "检索覆盖",
                        "覆盖情况"],
    "evidence_matrix": ["evidence_matrix", "证据矩阵", "证据表"],
    "evidence_backlinks": ["evidence_backlink", "backlink", "证据回链",
                           "回链"],
    "cross_source_matrix": ["cross_source", "consistency_matrix", "交叉验证",
                            "一致性矩阵", "多源对照"],
    "evidence": ["evidence", "证据"],
    "conclusions": ["conclusion", "finding", "synthesis", "answer",
                    "综合结论", "研究结论", "结论"],
    "claims": ["claim", "主张"],
    "conflicts": ["conflict", "冲突证据", "冲突", "争议"],
    "research_gaps": ["research_gap", "gap", "研究空白", "空白", "缺口",
                      "未解决问题"],
    "limitations": ["limitation", "局限", "限制", "不足"],
    "uncertainties": ["uncertaint", "不确定性", "不确定"],
    "proposals": ["proposal", "recommendation", "建议", "方案", "对策"],
    "metrics": ["metric", "指标", "度量"],
    "sources": ["source", "bibliography", "文献来源", "来源", "参考文献",
                "文献清单"],
    "screening": ["screening", "筛选", "纳排", "纳入排除"],
    "methods": ["method", "方法", "流程"],
    "tool_log": ["tool_log", "工具日志", "调用记录", "工具调用"],
    "report": ["report", "报告", "综述", "研究报告"],
    "summary": ["summary", "摘要", "概要", "概述"],
    "question": ["question", "问题"],
    "coverage": ["coverage", "覆盖"],
}


def field_tokens(text):
    """Latin tokens + CJK bigrams, for contract-field matching."""
    low = str(text).lower()
    toks = set(re.findall(r"[a-z][a-z0-9]+", low))
    for run in re.findall(r"[一-鿿]+", low):
        for i in range(len(run) - 1):
            toks.add(run[i:i + 2])
        if len(run) == 1:
            toks.add(run)
    return toks


def contract_value_for(field, generated, explicit):
    if field in explicit and explicit[field] is not None:
        return explicit[field], True
    key = norm_key(field)
    if key in generated:
        return generated[key], True
    raw = str(field).lower()
    # Level 1: alias substring, longest alias first (so 证据矩阵 beats 证据).
    alias_hits = []
    for gkey, aliases in FIELD_ALIASES.items():
        if gkey not in generated:
            continue
        for alias in aliases:
            if alias and alias in raw:
                alias_hits.append((len(alias), gkey))
    if alias_hits:
        alias_hits.sort(reverse=True)
        return generated[alias_hits[0][1]], True
    # Level 2: token overlap (latin tokens + CJK bigrams).
    ftoks = field_tokens(field)
    if ftoks:
        best, best_score = None, 0.0
        for gkey in generated:
            gtoks = field_tokens(gkey)
            for alias in FIELD_ALIASES.get(gkey, []):
                gtoks |= field_tokens(alias)
            if not gtoks:
                continue
            inter = len(ftoks & gtoks)
            if not inter:
                continue
            score = inter / min(len(ftoks), len(gtoks))
            if score > best_score:
                best, best_score = gkey, score
        if best is not None and best_score >= 0.5:
            return generated[best], True
    # Level 3: legacy substring containment on normalized keys.
    for gkey in sorted(generated, key=len, reverse=True):
        if gkey and (gkey in key or key in gkey):
            return generated[gkey], True
    return None, False


def build_generated_values(ledger, coverage, report_text):
    claims = [coverage["claims"][c] for c in sorted(coverage["claims"])]
    conclusions = [{
        "claim_id": cid, "text": cl["text"], "status": cl["status"],
        "strength": cl["strength"], "evidence": cl["evidence_ids"],
        "sub_question": cl["sub_question"],
    } for cid, cl in sorted(coverage["claims"].items())]
    sq_list = [coverage["sub_questions"][s]
               for s in coverage["sub_question_order"]]
    decomposition = [{
        "id": sid,
        "question": coverage["sub_questions"][sid]["question"],
        "depends_on": coverage["sub_questions"][sid]["depends_on"],
        "evidence_requirement":
            coverage["sub_questions"][sid]["evidence_requirement"],
        "state": coverage["sub_questions"][sid]["state"],
    } for sid in coverage["sub_question_order"]]
    evidence_by_id = {e.get("id"): e for e in ledger.get("evidence", []) or []
                      if isinstance(e, dict)}
    backlinks = []
    for cid, cl in sorted(coverage["claims"].items()):
        chain = []
        for eid in cl["evidence_ids"]:
            ev = evidence_by_id.get(eid, {})
            chain.append({
                "evidence_id": eid,
                "source_id": ev.get("source_id"),
                "source_title": coverage["sources"].get(
                    ev.get("source_id"), {}).get("title", ""),
                "locator": ev.get("locator", ""),
                "quote": ev.get("quote", ""),
                "finding": ev.get("finding", ""),
                "direction": ev.get("direction", ""),
            })
        backlinks.append({
            "claim_id": cid, "text": cl["text"], "status": cl["status"],
            "strength": cl["strength"], "sub_question": cl["sub_question"],
            "evidence_chain": chain,
        })
    cross_source = {sid: coverage["sub_questions"][sid].get(
        "cross_source_pairs", []) for sid in coverage["sub_question_order"]}
    screening_summary = {
        "records_total": coverage["summary"]["records"],
        "records_included": coverage["metrics"]["records_included"],
        "per_sub_question": {
            sid: {k: coverage["sub_questions"][sid]["search"].get(k)
                  for k in ("hits", "screened", "included", "excluded")}
            for sid in coverage["sub_question_order"]},
        "reconciles": all(
            (coverage["sub_questions"][sid]["search"].get("screened") or 0)
            == (coverage["sub_questions"][sid]["search"].get("included") or 0)
            + (coverage["sub_questions"][sid]["search"].get("excluded") or 0)
            for sid in coverage["sub_question_order"]),
    }
    six_sections = {
        "问题拆解": decomposition,
        "检索覆盖": screening_summary,
        "证据回链": backlinks,
        "冲突证据": coverage["conflicts"],
        "综合结论": conclusions,
        "研究空白": coverage["gaps"],
    }
    return {
        "research_question": coverage["research_question"],
        "question": coverage["research_question"],
        "sub_questions": sq_list,
        "decomposition": decomposition,
        "question_decomposition": decomposition,
        "search_protocol": {s: coverage["sub_questions"][s]["search"]
                            for s in coverage["sub_question_order"]},
        "retrieval_plan": {s: coverage["sub_questions"][s]["search"]
                           for s in coverage["sub_question_order"]},
        "search_coverage": coverage["sub_questions"],
        "coverage": coverage["summary"],
        "screening_summary": screening_summary,
        "evidence": backlinks,
        "evidence_backlinks": backlinks,
        "evidence_matrix": "evidence-matrix.csv",
        "cross_source_matrix": cross_source,
        "sources": coverage["sources"],
        "bibliography": coverage["sources"],
        "screening": coverage["records"],
        "records": coverage["records"],
        "claims": claims,
        "conclusions": conclusions,
        "findings": conclusions,
        "synthesis": conclusions,
        "conflicts": coverage["conflicts"],
        "adjudications": coverage["conflicts"],
        "research_gaps": coverage["gaps"],
        "gaps": coverage["gaps"],
        "limitations": coverage["limitations"],
        "uncertainties": {
            "gaps": coverage["gaps"],
            "contested_claims": [c for c in conclusions if c["status"] == "contested"],
            "unknown_claims": [c for c in conclusions if c["status"] == "unknown"],
            "uncovered_scope": coverage["uncovered_scope"],
        },
        "proposals": coverage["proposals"],
        "recommendations": coverage["proposals"],
        "metrics": coverage["metrics"],
        "baseline_comparison": coverage["metrics"].get("baseline_comparison"),
        "methods": coverage["tool_log"],
        "tool_log": "tool-log.jsonl",
        "six_required_sections": six_sections,
        "report": report_text,
        "summary": conclusions,
        "answer": conclusions,
    }


def write_artifacts(out_dir, case_info, ledger, coverage, sources, evidence,
                    tool_entries, extra_problems=None):
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    report_text = render_report(ledger, coverage, sources, evidence)
    generated = build_generated_values(ledger, coverage, report_text)
    explicit = ledger.get("contract_values") or {}
    result = {}
    unfilled = []
    case_id = case_info.get("case_id") or ledger.get("case_id")
    result["case_id"] = case_id
    for field in case_info.get("contract_fields", []):
        if norm_key(field) == "case_id":
            continue
        value, ok = contract_value_for(field, generated, explicit)
        result[field] = value
        if not ok:
            unfilled.append(field)
    problems = list(coverage["problems"]) + list(extra_problems or [])
    status = derive_status({**coverage, "problems": problems}, unfilled)
    result["status"] = status
    result["evidence"] = {
        "ledger": "ledger.json", "coverage": "coverage.json",
        "evidence_matrix": "evidence-matrix.csv",
        "screening_ledger": "screening-ledger.csv",
        "tool_log": "tool-log.jsonl", "report": "research-report.md",
        "metrics": coverage["metrics"],
        "validation_problems": problems,
        "warnings": coverage["warnings"],
    }
    result["uncertainties"] = generated["uncertainties"]
    result["unfilled_contract_fields"] = unfilled
    result["change_log"] = ledger.get("change_log", [])
    if case_info.get("error"):
        result["case_read_error"] = case_info["error"]

    files = {
        "result.json": json.dumps(result, ensure_ascii=False, indent=2) + "\n",
        "research-report.md": report_text,
        "ledger.json": json.dumps(ledger, ensure_ascii=False, indent=2) + "\n",
        "coverage.json": json.dumps(coverage, ensure_ascii=False, indent=2) + "\n",
        "evidence-matrix.csv": evidence_matrix_csv(coverage, evidence),
        "screening-ledger.csv": screening_csv(coverage),
        "metrics.json": json.dumps(coverage["metrics"], ensure_ascii=False,
                                   indent=2) + "\n",
        "tool-log.jsonl": "".join(
            json.dumps(e, ensure_ascii=False) + "\n" for e in tool_entries),
    }
    for name, text in files.items():
        (out / name).write_text(text, encoding="utf-8")
    hashes = {name: sha256_file(out / name) for name in files}
    verification = {
        "case_id": case_id, "status": status,
        "integrity_pass": None,  # filled by verify pass below
        "unfilled_contract_fields": unfilled,
        "problems": problems, "warnings": coverage["warnings"],
        "artifact_sha256": hashes,
    }
    (out / "verification.json").write_text(
        json.dumps(verification, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8")
    ok, details = verify_artifacts(out, case_info, check_hashes=True)
    verification["integrity_pass"] = ok
    verification["checks"] = details
    (out / "verification.json").write_text(
        json.dumps(verification, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8")
    return result, verification


def verify_artifacts(out_dir, case_info, check_hashes=True):
    out = Path(out_dir)
    checks = []
    ok_all = True

    def check(name, ok, detail=""):
        nonlocal ok_all
        checks.append({"check": name, "pass": bool(ok), "detail": detail})
        ok_all = ok_all and bool(ok)

    required = ["result.json", "research-report.md", "ledger.json",
                "coverage.json", "evidence-matrix.csv", "screening-ledger.csv",
                "metrics.json", "tool-log.jsonl", "verification.json"]
    for name in required:
        check(f"exists:{name}", (out / name).exists())
    if not ok_all:
        return False, checks

    result, err = read_json_loose(out / "result.json")
    check("result.json parses", err is None, err or "")
    ledger, err = read_json_loose(out / "ledger.json")
    check("ledger.json parses", err is None, err or "")
    coverage_stored, err = read_json_loose(out / "coverage.json")
    check("coverage.json parses", err is None, err or "")
    verification, err = read_json_loose(out / "verification.json")
    check("verification.json parses", err is None, err or "")
    if not ok_all:
        return False, checks

    expected_case = case_info.get("case_id")
    if expected_case:
        check("case_id matches", result.get("case_id") == expected_case,
              f"result={result.get('case_id')} case={expected_case}")
    for field in case_info.get("contract_fields", []):
        check(f"contract field present:{field}", field in result)
    check("status present", result.get("status") in
          ("complete", "partial", "unable_to_judge"))
    check("evidence present", "evidence" in result)
    check("uncertainties present", "uncertainties" in result)

    tool_entries, tool_errors = parse_tool_log(out / "tool-log.jsonl")
    coverage2, sources2, evidence2 = analyse(ledger, tool_entries, tool_errors)
    check("coverage recomputes identically", coverage2 == coverage_stored)

    report = (out / "research-report.md").read_text(encoding="utf-8")
    for heading in ("综合结论", "问题拆解", "检索覆盖", "证据回链",
                    "冲突证据", "研究空白"):
        check(f"report section:{heading}", heading in report)
    report_lower = report.lower()
    for cid, cl in coverage2["claims"].items():
        check(f"report carries claim:{cid}",
              cid in report and str(cl["status"]).lower() in report_lower)

    matrix_rows = list(csv.DictReader(
        io.StringIO((out / "evidence-matrix.csv").read_text(encoding="utf-8"))))
    matrix_ids = [r.get("evidence_id") for r in matrix_rows]
    check("evidence matrix rows match ledger",
          sorted(matrix_ids) == sorted(evidence2.keys()),
          f"matrix={sorted(matrix_ids)} ledger={sorted(evidence2.keys())}")
    screening_rows = list(csv.DictReader(
        io.StringIO((out / "screening-ledger.csv").read_text(encoding="utf-8"))))
    check("screening rows match ledger",
          sorted(r.get("record_id") for r in screening_rows)
          == sorted(coverage2["records"].keys()))

    recomputed_status = derive_status(
        coverage2, result.get("unfilled_contract_fields") or [])
    check("status honest", result.get("status") == recomputed_status,
          f"result={result.get('status')} recomputed={recomputed_status}")

    if check_hashes and isinstance(verification, dict):
        for name, digest in (verification.get("artifact_sha256") or {}).items():
            path = out / name
            check(f"hash:{name}", path.exists() and sha256_file(path) == digest)
    return ok_all, checks


# ---------------------------------------------------------------------------
# v3: mechanical mining (run-case) + ledger repair.
# The driver reads the provided materials itself: decomposition drafts,
# screening dispositions, anchored evidence candidates, claim drafts and
# adjudication skeletons are derived mechanically and marked provisional
# in review_checklist.md for the agent to confirm or overturn. Nothing
# here invents sources or findings: quotes are verbatim substrings of the
# material text, counts reconcile by construction, and every provisional
# judgement names the signal it rests on.
# ---------------------------------------------------------------------------

STOP_WORDS = {
    "the", "and", "for", "with", "that", "this", "from", "were", "was",
    "are", "been", "has", "have", "not", "but", "can", "all", "than",
    "then", "into", "over", "under", "between", "study", "studies",
    "research", "paper", "results", "result", "using", "used", "use",
    "based", "show", "shows", "shown", "found", "also", "more", "less",
}
STOP_BIGRAMS = {
    "研究", "问题", "材料", "证据", "结论", "分析", "进行", "通过", "可以",
    "以及", "或者", "但是", "因此", "然而", "同时", "其中", "对于", "关于",
    "一个", "一种", "不同", "相关", "表明", "显示", "发现", "结果", "方法",
    "使用", "采用", "基于", "主要", "重要", "显著", "影响", "作用", "效果",
    "方面", "情况", "条件", "过程", "系统", "工作", "本文", "本研究", "作者",
    "数据", "实验", "观察", "比较", "说明", "提出", "认为", "可能", "需要",
    "目前", "已经", "具有", "存在", "水平", "程度", "范围", "之间", "以上",
    "以下", "之后", "之前", "是否", "什么", "如何", "哪些", "这个", "这些",
}
NUMBER_RE = re.compile(
    r"\d+(?:\.\d+)?\s*(?:%|mg/L|g/L|mg·L|ppm|ppb|°C|℃|K\b|min|h\b|s\b|"
    r"天|倍|mg|g\b|kg|mL|L\b|mol|nm|μm|mm|cm|Pa|kPa|MPa|W\b|kW|Hz|"
    r"个|例|人|次|项|篇)?")
CONCLUSION_CUES = ["结果表明", "研究发现", "结果显示", "表明", "显示", "发现",
                   "证实", "观察到", "得出", "结论", "we found", "results show",
                   "showed", "demonstrat", "indicat", "suggest", "conclud",
                   "observed", "reported"]
SUPPORT_CUES = ["提高", "增加", "改善", "有效", "优于", "显著高于", "促进",
                "增强", "支持", "一致", "提升", "increas", "improv",
                "effective", "higher", "enhanc", "support", "consistent"]
CONTRA_CUES = ["降低", "减少", "无效", "劣于", "未观察到", "无显著差异",
               "无显著", "下降", "不支持", "失败", "未发现", "decreas",
               "ineffective", "no significant", "lower", "fail", "not observ"]
QUALITY_STRONG = ["随机", "randomi", "双盲", "double-blind", "多中心",
                  "multicenter", "multi-center", "对照组", "control group",
                  "荟萃", "meta-analysis", "系统综述", "systematic review",
                  "重复实验", "replicat", "样本量", "sample size"]
QUALITY_MODERATE = ["实验", "experiment", "测量", "measur", "样本", "sample",
                    "统计", "statistic", "置信区间", "confidence interval",
                    "p <", "p<", "p =", "p=", "显著性", "significan"]
CONDITION_PATTERNS = [
    re.compile(r"在([^，。；;]{2,40}?)(?:条件下|条件时)"),
    re.compile(r"(温度|pH|浓度|剂量|压力|时间|湿度|盐度)[^，。；;]{0,24}"),
    re.compile(r"at\s+\d+(?:\.\d+)?\s*(?:°C|K|mg/L|g/L|ppm)", re.I),
    re.compile(r"pH\s*(?:=|of)?\s*\d+(?:\.\d+)?", re.I),
    re.compile(r"under\s+[^，。；;]{3,40}?\s+conditions", re.I),
]


def content_terms(text):
    terms = set()
    low = str(text).lower()
    for w in re.findall(r"[a-z][a-z0-9\-]{2,}", low):
        if w not in STOP_WORDS:
            terms.add(w)
    for run in re.findall(r"[一-鿿]+", low):
        for i in range(len(run) - 1):
            bg = run[i:i + 2]
            if bg not in STOP_BIGRAMS:
                terms.add(bg)
    return terms


def split_sentences(text):
    parts = re.split(r"(?<=[。！？!?])\s*|(?<=\.)\s+(?=[A-Z0-9\"“])|\n+",
                     str(text))
    return [p.strip() for p in parts if p and p.strip()]


def extract_numbers(text):
    out = []
    for m in NUMBER_RE.finditer(str(text)):
        tok = m.group(0).strip()
        if tok and tok not in out:
            out.append(tok)
    # Prefer unit-bearing results; bare numbers are often condition
    # values (pH 6.5) or sample sizes, not findings.
    unit_bearing = [t for t in out if re.search(r"[a-zA-Z%°℃/]", t)]
    if unit_bearing:
        return unit_bearing[:6]
    return out[:6]


def extract_conditions(text):
    conds = []
    for pat in CONDITION_PATTERNS:
        for m in pat.finditer(str(text)):
            val = (m.group(1) if m.groups() else m.group(0)).strip()
            val = re.sub(r"\s+", " ", val)
            if val and val not in conds and len(val) <= 60:
                conds.append(val)
    # Drop bare fragments subsumed by a fuller condition ("pH" < "pH 6.5").
    conds = [c for c in conds
             if not any(c != o and c in o for o in conds)]
    return conds[:3]


def _pdf_text(data):
    """Best-effort PDF text-layer extraction (FlateDecode streams)."""
    import zlib
    chunks = []
    for m in re.finditer(rb"stream\r?\n(.*?)endstream", data, re.S):
        raw = m.group(1)
        try:
            dec = zlib.decompress(raw)
        except Exception:
            dec = raw
        for tm in re.finditer(rb"\((?:\\.|[^\\()])*\)\s*Tj", dec):
            s = tm.group(0)
            inner = s[1:s.rfind(b")")]
            inner = inner.replace(b"\\(", b"(").replace(b"\\)", b")") \
                         .replace(b"\\\\", b"\\")
            try:
                chunks.append(inner.decode("utf-8", "replace"))
            except Exception:
                pass
        for tm in re.finditer(rb"\[(.*?)\]\s*TJ", dec, re.S):
            parts = re.findall(rb"\((?:\\.|[^\\()])*\)", tm.group(1))
            joined = b"".join(p[1:-1] for p in parts)
            try:
                chunks.append(joined.decode("utf-8", "replace"))
            except Exception:
                pass
    return "\n".join(chunks)


def extract_text(path):
    """Return (text, method, ok). Never raises."""
    p = Path(path)
    suffix = p.suffix.lower()
    try:
        data = p.read_bytes()
    except OSError as exc:
        return "", f"read_error:{exc}", False
    if suffix == ".pdf":
        text = _pdf_text(data)
        if text.strip():
            return text, "pdf_text_layer", True
        return "", "pdf_no_text_layer", False
    if suffix == ".docx":
        try:
            import zipfile
            with zipfile.ZipFile(p) as zf:
                xml = zf.read("word/document.xml").decode("utf-8", "replace")
            text = re.sub(r"<[^>]+>", "\n", xml)
            text = re.sub(r"\n{3,}", "\n\n", text)
            return text, "docx_xml", bool(text.strip())
        except Exception as exc:
            return "", f"docx_error:{exc}", False
    try:
        return data.decode("utf-8"), "utf8", True
    except UnicodeDecodeError:
        try:
            return data.decode("gb18030"), "gb18030", True
        except Exception:
            return "", "decode_error", False


def segment_passages(text, filename):
    """Paragraph blocks with file:line locators and heading context."""
    lines = str(text).splitlines()
    passages = []
    heading = ""
    block, start = [], None

    def flush(end_line):
        if block:
            body = "\n".join(block).strip()
            if len(body) >= 20:
                loc = f"{filename}:{start}-{end_line}"
                if heading:
                    loc = f"{filename} §{heading} ({start}-{end_line})"
                passages.append({"locator": loc, "text": body,
                                 "heading": heading})

    for i, line in enumerate(lines, 1):
        stripped = line.strip()
        if re.match(r"^#{1,6}\s+\S", stripped) or \
                re.match(r"^(第[一二三四五六七八九十\d]+[章节]|\d+(\.\d+)*\s+\S)",
                         stripped):
            flush(i - 1)
            block, start = [], None
            heading = stripped.lstrip("#").strip()[:60]
            continue
        if not stripped:
            flush(i - 1)
            block, start = [], None
            continue
        if start is None:
            start = i
        block.append(stripped)
    flush(len(lines))
    if not passages and str(text).strip():
        passages.append({"locator": f"{filename}:1-{len(lines)}",
                         "text": str(text).strip()[:4000], "heading": ""})
    return passages


def classify_source(text, filename):
    """Mechanical credibility classification from text signals."""
    low = (str(text)[:4000] + " " + filename).lower()
    signals = []
    if re.search(r"10\.\d{4,}/", low):
        signals.append("DOI present")
    if any(k in low for k in ["meta-analysis", "荟萃分析", "meta 分析"]):
        return "peer_reviewed_meta_analysis", signals + ["meta-analysis signal"]
    if any(k in low for k in ["systematic review", "系统综述", "系统评价"]):
        return "peer_reviewed_systematic_review", signals + ["systematic-review signal"]
    if any(k in low for k in ["preprint", "预印本", "arxiv", "biorxiv",
                              "medrxiv", "ssrn"]):
        return "preprint", signals + ["preprint signal"]
    if any(k in low for k in ["期刊", "journal", "学报", "peer-reviewed",
                              "同行评审", "proceedings", "会议论文集"]):
        return "peer_reviewed_primary", signals + ["journal/peer-review signal"]
    if any(k in low for k in ["数据集", "dataset", "registry", "登记",
                              "数据库", "database"]):
        return "dataset_record", signals + ["dataset/registry signal"]
    if any(k in low for k in ["报告", "report", "机构", "institute",
                              "白皮书", "white paper"]):
        return "institutional_report", signals + ["institutional-report signal"]
    if any(k in low for k in ["综述", "review", "进展", "述评"]):
        return "narrative_review", signals + ["review signal"]
    if any(k in low for k in ["产品", "公司", "vendor", "marketing",
                              "宣传", "厂商", "解决方案"]):
        return "vendor_claim", signals + ["vendor/marketing signal"]
    if signals:
        return "peer_reviewed_primary", signals + ["identifier signal only"]
    return "unknown", ["no type signal in provided material — agent to confirm"]


def decompose_question(question, task_text):
    """Sub-question drafts: explicit task questions first, else facets."""
    candidates = []
    for line in str(task_text).splitlines():
        s = line.strip().lstrip("-*0123456789.、)） ").strip()
        if (s.endswith("？") or s.endswith("?")) and 8 <= len(s) <= 200:
            if s not in candidates:
                candidates.append(s)
    q_terms = content_terms(question)
    if len(candidates) >= 2:
        sqs = []
        for i, q in enumerate(candidates[:6], 1):
            sqs.append({
                "id": f"SQ{i}", "question": q,
                "depends_on": ["SQ1"] if i > 1 else [],
                "evidence_requirement":
                    "直接回答该子问题的证据：带数值/条件的结果陈述，"
                    "且能回链到原文段落",
                "needed_evidence": "至少两个独立可用来源的一致证据，"
                                   "或带明确适用范围的高质量单一来源",
                "_terms": sorted(content_terms(q) | q_terms),
                "_focus": q[:24], "_facet_terms": [],
            })
        return sqs, "explicit_task_questions"
    core = re.sub(r"[？?。\s]+$", "", str(question).strip()) or "研究问题"
    sqs = [{
        "id": "SQ1",
        "question": f"关于「{core}」，现有证据给出的总体结论是什么？",
        "depends_on": [],
        "evidence_requirement": "直接回答研究问题的结果性证据：效应/结论陈述"
                                "带数值、单位与成立条件",
        "needed_evidence": "至少两个独立可用来源的一致证据，"
                           "或带明确适用范围的高质量单一来源",
        "_terms": sorted(q_terms), "_focus": "总体结论", "_facet_terms": [],
    }, {
        "id": "SQ2",
        "question": "哪些机制或影响因素决定了上述结论的方向与强度？",
        "depends_on": ["SQ1"],
        "evidence_requirement": "机制/因素证据：变量关系、剂量-反应、"
                                "中介或调节因素的实测或分析陈述",
        "needed_evidence": "报告关键影响因素及其方向的可用来源",
        "_terms": sorted(q_terms | {"机制", "因素", "影响", "原因", "mechanism",
                                    "factor", "effect"}),
        "_focus": "机制与影响因素",
        "_facet_terms": ["机制", "络合", "表面", "因素", "机理", "路径",
                         "中介", "调节", "mechanism", "factor", "pathway"],
    }, {
        "id": "SQ3",
        "question": "结论在哪些条件下成立、在哪些条件下失效或反转？",
        "depends_on": ["SQ1"],
        "evidence_requirement": "条件/边界证据：不同条件下的结果对照，"
                                "或明确的适用范围与失效情形",
        "needed_evidence": "跨条件对照或边界情形的可用来源",
        "_terms": sorted(q_terms | {"条件", "边界", "适用", "失效", "反转",
                                    "condition", "boundary"}),
        "_focus": "适用条件与边界",
        "_facet_terms": ["条件", "边界", "适用", "失效", "反转", "离子",
                         "基质", "衰减", "condition", "boundary", "matrix"],
    }]
    blob = (str(question) + " " + str(task_text)).lower()
    if any(k in blob for k in ["相比", "比较", "优于", "劣于", "差异", "对比",
                               "versus", " vs ", "compared", "difference"]):
        sqs.append({
            "id": "SQ4",
            "question": "与对照方案相比，差异有多大、证据是否一致？",
            "depends_on": ["SQ1"],
            "evidence_requirement": "头对头比较证据：同一指标下双方数值"
                                    "与可比性说明",
            "needed_evidence": "直接比较的可用来源（同指标、同条件）",
            "_terms": sorted(q_terms | {"相比", "比较", "差异", "对照",
                                        "compared", "versus"}),
            "_focus": "与对照方案的比较",
            "_facet_terms": ["相比", "比较", "传统", "差异", "优于", "劣于",
                             "高于", "低于", "versus", "compared",
                             "higher than", "lower than"],
        })
    sqs.append({
        "id": f"SQ{len(sqs) + 1}",
        "question": "哪些关键问题尚无可用证据或证据互相冲突？",
        "depends_on": [s["id"] for s in sqs],
        "evidence_requirement": "空白判定依据：各子问题的检索覆盖与"
                                "冲突状态本身即是证据",
        "needed_evidence": "针对空白子问题的新增可用来源",
        "_terms": sorted(q_terms | {"空白", "未知", "争议", "gap", "unknown"}),
        "_focus": "证据空白", "_facet_terms": [], "_gap_inventory": True,
    })
    return sqs, "facet_decomposition"


def passage_score(passage_text, sq_terms):
    p_terms = content_terms(passage_text)
    overlap = len(p_terms & set(sq_terms))
    score = overlap * 2
    if extract_numbers(passage_text):
        score += 3
    low = passage_text.lower()
    if any(c in low for c in CONCLUSION_CUES):
        score += 2
    return score, overlap


def best_sentence(passage_text, sq_terms):
    sentences = split_sentences(passage_text)
    if not sentences:
        return str(passage_text).strip()[:300]
    def key(s):
        sc, ov = passage_score(s, sq_terms)
        return (sc, ov, -abs(len(s) - 120))
    return max(sentences, key=key).strip()


def judge_direction(sentence, passage_text):
    low = (sentence + " " + passage_text[:400]).lower()
    sup = sum(1 for c in SUPPORT_CUES if c in low)
    con = sum(1 for c in CONTRA_CUES if c in low)
    if sup and con:
        return "mixed", f"support cues {sup}, contra cues {con}"
    if sup:
        return "supports", f"support cues {sup}"
    if con:
        return "contradicts", f"contra cues {con}"
    return "descriptive", "no directional cue; descriptive finding"


def judge_quality(passage_text, source_type):
    low = passage_text.lower()
    strong = [k for k in QUALITY_STRONG if k in low]
    moderate = [k for k in QUALITY_MODERATE if k in low]
    has_num = bool(extract_numbers(passage_text))
    if len(strong) >= 2 or (strong and has_num):
        return "high", f"design signals: {', '.join(strong[:4])}"
    if strong or (moderate and has_num):
        return "moderate", f"method signals: {', '.join((strong + moderate)[:4])}"
    if has_num:
        return "low", "numeric result without recorded design signals"
    return "unrated", "no design or numeric signal in passage"


def build_adjudication(sid, ev_list, sources, needed_evidence=""):
    sup = [e for e in ev_list if e.get("direction") == "supports"]
    con = [e for e in ev_list if e.get("direction") == "contradicts"]
    def conds(evs):
        out = []
        for e in evs:
            for c in extract_conditions(
                    (e.get("conditions") or "") + " " + (e.get("quote") or "")):
                if c not in out:
                    out.append(c)
        return out
    sup_c, con_c = conds(sup), conds(con)
    def side_desc(evs):
        parts = []
        for e in evs:
            _, tier, _, _ = source_credibility(sources.get(e.get("source_id"), {}))
            parts.append(f"{e['id']}({e.get('source_id')}, tier {tier}, "
                         f"{e.get('quality')})")
        return ", ".join(parts) or "—"
    cond_differ = bool(sup_c and con_c and set(sup_c) != set(con_c))
    if cond_differ:
        adjudication = (
            f"方向差异与条件差异对应：支持证据条件为{'；'.join(sup_c)}，"
            f"反驳证据条件为{'；'.join(con_c)}。结论应按条件分别表述，"
            f"暂不合并为单一结论（机械初裁，待复核）。")
        comparability = "两组证据条件不同，直接合并不可比；按条件分层后可比。"
    else:
        adjudication = ("两组证据条件相近或条件信息不足以解释方向差异，"
                        "现有材料无法裁定，保留争议并等待定论证据"
                        "（机械初裁，待复核）。")
        comparability = "条件信息不足以建立分层可比性；暂按不可直接合并处理。"
    return {
        "id": f"CF-{sid}", "sub_question": sid,
        "supporting_evidence": [e["id"] for e in sup],
        "contradicting_evidence": [e["id"] for e in con],
        "condition_differences":
            f"支持侧条件：{'；'.join(sup_c) or '材料未明示'}；"
            f"反驳侧条件：{'；'.join(con_c) or '材料未明示'}",
        "quality_comparison":
            f"支持侧 {side_desc(sup)}；反驳侧 {side_desc(con)}",
        "comparability": comparability,
        "adjudication": adjudication,
        "residual_uncertainty":
            "机械初裁基于条件词与质量信号；实质裁定需复核原文语境后确认。",
        "settling_evidence": needed_evidence or
            "在相同条件下重复并报告完整方法与数值的可用来源",
    }


def mine_ledger(case_info, input_dir):
    """Mechanically pre-fill a ledger from /input materials."""
    input_root = Path(input_dir)
    task_text = ""
    for cand in ("task.md", "task.txt"):
        if (input_root / cand).exists():
            task_text, _, _ = extract_text(input_root / cand)
            break
    question = case_info.get("question") or ""
    if not question:
        for line in task_text.splitlines():
            s = line.strip().lstrip("# ").strip()
            if s:
                question = s
                break
    inventory = inventory_inputs(input_dir)
    skip_names = {"case.json", "task.md", "task.txt"}
    materials = []
    for item in inventory:
        name = Path(item["path"]).name
        if name in skip_names:
            continue
        text, method, ok = extract_text(input_root / item["path"])
        materials.append({"file": item["path"], "text": text,
                          "method": method, "ok": ok,
                          "sha256": item.get("sha256")})
    raw = case_info.get("raw") or {}
    if isinstance(raw, dict):
        for key, val in raw.items():
            if isinstance(val, list) and any(
                    k in norm_key(key) for k in
                    ("source", "record", "material", "literature", "reference")):
                for idx, rec in enumerate(val):
                    if isinstance(rec, dict):
                        text = "\n".join(
                            f"{k}: {v}" for k, v in rec.items()
                            if isinstance(v, (str, int, float)))
                        materials.append({
                            "file": f"case.json#{key}[{idx}]", "text": text,
                            "method": "embedded_record", "ok": bool(text),
                            "sha256": None})
    sqs, decomp_method = decompose_question(question, task_text)
    sources, records, evidence = [], [], []
    tool_entries = []
    seq = 0

    def log(tool, serves, params, result, status="ok", note=""):
        nonlocal seq
        seq += 1
        tool_entries.append({
            "seq": seq, "serves": serves, "tool": tool, "params": params,
            "result": result, "status": status, "note": note})

    log("init", "shared", {"input_dir": str(input_dir)},
        {"input_files": len(inventory), "materials": len(materials)},
        note="inventory + text extraction (PDF text layer / docx xml / utf8)")
    log("decompose", "shared", {"method": decomp_method},
        {"sub_questions": [s["id"] for s in sqs]},
        note="question decomposition draft; agent to sharpen wording")

    seen_hash = {}
    per_sq_relevant = {s["id"]: [] for s in sqs}
    material_passages = []
    material_source = {}
    src_counter = 0
    for mi, mat in enumerate(materials, 1):
        title = ""
        for line in mat["text"].splitlines():
            s = line.strip().lstrip("#").strip()
            if s:
                title = s[:80]
                break
        norm_hash = hashlib.sha256(
            re.sub(r"\s+", " ", mat["text"]).strip().encode("utf-8")).hexdigest()
        is_dup = mat["ok"] and norm_hash in seen_hash
        if is_dup:
            # Duplicate material reuses the original source registration;
            # registering it again would manufacture a second source.
            sid_src = seen_hash[norm_hash]
        else:
            src_counter += 1
            sid_src = f"S{src_counter}"
            stype, signals = classify_source(mat["text"], mat["file"])
            year_m = re.search(r"(19|20)\d{2}", mat["text"][:800])
            doi_m = re.search(r"10\.\d{4,}/[^\s\"']+", mat["text"])
            sources.append({
                "source_id": sid_src,
                "title": title or Path(mat["file"]).stem,
                "source_type": stype,
                "credibility_basis": "; ".join(signals),
                "year": int(year_m.group(0)) if year_m else None,
                "identifier": doi_m.group(0) if doi_m else "",
                "locator_scheme": "file:line-range",
            })
            if mat["ok"]:
                seen_hash[norm_hash] = sid_src
        material_source[mi] = sid_src
        passages = segment_passages(mat["text"], mat["file"]) if mat["ok"] else []
        material_passages.append(passages)
        relevant_sqs = []
        for sq in sqs:
            if sq.get("_gap_inventory"):
                continue
            facet_terms = sq.get("_facet_terms") or []
            best = 0
            for p in passages:
                sc, ov = passage_score(p["text"], sq["_terms"])
                if ov < 2:
                    continue
                if facet_terms and not any(
                        t in p["text"].lower() for t in facet_terms):
                    continue
                best = max(best, sc)
            if best > 0:
                relevant_sqs.append(sq["id"])
        if not mat["ok"]:
            disp, reason = "unreadable", "unreadable"
            note = f"text extraction failed ({mat['method']}); record retained"
        elif is_dup:
            disp, reason = "duplicate", "duplicate"
            note = f"same normalized content as source {sid_src}"
        elif relevant_sqs:
            disp, reason = "included", "included"
            note = "passage term-overlap meets inclusion rule"
        else:
            disp, reason = "excluded", "no_relevant_evidence"
            note = "no passage meets the inclusion rule for any sub-question"
        for sqid in relevant_sqs:
            if disp == "included":
                per_sq_relevant[sqid].append(sid_src)
        records.append({
            "id": f"R{mi}", "source_id": sid_src,
            "title": title or Path(mat["file"]).stem,
            "disposition": disp, "reason_code": reason, "reason_note": note,
            "sub_questions": relevant_sqs or [s["id"] for s in sqs],
        })
    sources_by_id = {s["source_id"]: s for s in sources}
    ev_counter = 0
    ev_by_sq = {s["id"]: [] for s in sqs}
    for sq in sqs:
        if sq.get("_gap_inventory"):
            continue  # gap SQ is derived from coverage states, not passages
        facet_terms = sq.get("_facet_terms") or []
        cands = []
        for mi, passages in enumerate(material_passages, 1):
            if records[mi - 1]["disposition"] != "included":
                continue
            scored = []
            for p in passages:
                sc, ov = passage_score(p["text"], sq["_terms"])
                if ov < 2:
                    continue
                # Facet sub-questions retrieve facet-bearing passages:
                # borrowing the main question's generic evidence would
                # repeat the same retrieval under a new label.
                facet_hits = sum(1 for t in facet_terms
                                 if t in p["text"].lower())
                if facet_terms and facet_hits == 0:
                    continue
                scored.append((sc + 4 * facet_hits, p))
            scored.sort(key=lambda x: -x[0])
            for sc, p in scored[:2]:
                cands.append((sc, material_source[mi], p))
        cands.sort(key=lambda x: -x[0])
        seen_quotes = set()
        for sc, src_id, p in cands[:10]:
            quote = best_sentence(p["text"], sq["_terms"])
            qkey = (src_id, quote[:80])
            if qkey in seen_quotes or len(quote) < 8:
                continue
            seen_quotes.add(qkey)
            ev_counter += 1
            direction, dir_basis = judge_direction(quote, p["text"])
            quality, q_basis = judge_quality(
                p["text"], sources_by_id[src_id]["source_type"])
            nums = extract_numbers(quote) or extract_numbers(p["text"])
            conds = extract_conditions(quote) or extract_conditions(p["text"])
            if nums and any(re.search(r"[a-zA-Z%°℃/]", n) for n in nums):
                finding = f"报告数值 {'、'.join(nums)}"
                if conds:
                    finding += f"（条件：{'；'.join(conds)}）"
            else:
                finding = f"材料陈述：{quote[:120]}"
            ev = {
                "id": f"E{ev_counter}", "sub_question": sq["id"],
                "source_id": src_id, "locator": p["locator"],
                "quote": quote, "finding": finding,
                "direction": direction, "quality": quality,
                "quality_basis": q_basis + f"; direction basis: {dir_basis}"
                                 " (provisional — agent to confirm)",
                "conditions": "；".join(conds),
            }
            evidence.append(ev)
            ev_by_sq[sq["id"]].append(ev)
    total_included = sum(1 for r in records
                         if r["disposition"] == "included")
    for sq in sqs:
        included_n = (total_included if sq.get("_gap_inventory")
                      else len(per_sq_relevant[sq["id"]]))
        sq["search"] = {
            "executed": True,
            "sources": [m["file"] for m in materials],
            "queries": [" ".join(sq["_terms"][:10])],
            "inclusion_rules": [
                "passage shares ≥2 content terms with the sub-question "
                "and states a finding (numeric result or explicit "
                "conclusion sentence)"],
            "exclusion_rules": [
                "no passage meets the inclusion rule",
                "duplicate normalized content",
                "unreadable after text-layer fallback"],
            "stopping": "provided corpus exhausted — every record screened "
                        "against every sub-question",
            "hits": len(records), "screened": len(records),
            "included": included_n,
            "excluded": len(records) - included_n,
            "protocol_changes": [],
        }
        log("search", [sq["id"]],
            {"queries": sq["search"]["queries"],
             "corpus_records": len(records)},
            {"screened": len(records), "included": included_n,
             "evidence_candidates": len(ev_by_sq[sq["id"]])},
            status="ok" if ev_by_sq[sq["id"]] else "empty",
            note="" if ev_by_sq[sq["id"]] else
            ("gap inventory derived from coverage states"
             if sq.get("_gap_inventory") else
             "no passage met the inclusion rule; gap classified, "
             "not treated as absence of evidence in the world"))
    claims, conflicts, assertions = [], [], []
    sq_states = {}
    for sq in sqs:
        sq_states[sq["id"]] = coverage_state(
            ev_by_sq[sq["id"]], sq["search"], sources_by_id)
    for i, sq in enumerate(sqs, 1):
        ev_list = ev_by_sq[sq["id"]]
        state = sq_states[sq["id"]]
        usable = [e for e in ev_list if evidence_usable(e, sources_by_id)]
        strength = claim_strength(ev_list, sources_by_id)
        titles = []
        for e in usable:
            t = sources_by_id[e["source_id"]]["title"]
            if t not in titles:
                titles.append(t)
        cid = f"C{i}"
        focus = sq.get("_focus") or sq["question"][:24]
        if sq.get("_gap_inventory"):
            gap_lines = []
            for other in sqs:
                if other["id"] == sq["id"]:
                    continue
                st = sq_states[other["id"]]
                if st == "conflicting":
                    gap_lines.append(
                        f"{other['id']}（{other.get('_focus', '')}）证据冲突"
                        f"未裁定，定论证据：{other['needed_evidence']}")
                elif st in ("thin_single_source", "thin_weak_only",
                            "searched_no_evidence", "not_searched"):
                    st_zh = {"thin_single_source": "仅单一可用来源",
                             "thin_weak_only": "仅有弱证据",
                             "searched_no_evidence": "检索后无可用证据",
                             "not_searched": "尚未检索"}[st]
                    gap_lines.append(
                        f"{other['id']}（{other.get('_focus', '')}）{st_zh}，"
                        f"所需证据：{other['needed_evidence']}")
            text = ("证据空白清单（基于各子问题检索覆盖派生）："
                    + ("；".join(gap_lines) if gap_lines else
                       "各子问题均有足够证据，无空白项。"))
            claims.append({
                "id": cid, "text": text, "sub_question": sq["id"],
                "evidence": [], "status": "unknown",
                "claim_kind": "direct", "scope": "", "scope_bounded": False,
                "uncertainty": "gap inventory derived from coverage states",
                "needed_evidence": sq["needed_evidence"],
            })
            continue
        if strength == "conflicting":
            conflicts.append(build_adjudication(
                sq["id"], usable, sources_by_id, sq["needed_evidence"]))
            sup = [e for e in usable if e["direction"] == "supports"]
            con = [e for e in usable if e["direction"] == "contradicts"]
            text = (f"关于{focus}，证据互相冲突：支持侧"
                    f"（{', '.join(sources_by_id[e['source_id']]['title'] for e in sup)}）"
                    f"{sup[0]['finding'] if sup else ''}；反驳侧"
                    f"（{', '.join(sources_by_id[e['source_id']]['title'] for e in con)}）"
                    f"{con[0]['finding'] if con else ''}。"
                    f"裁定前不合并为单一结论。")
            status, uncertainty = "contested", \
                "usable evidence on both sides; see adjudication record"
            scope_bounded, scope = False, ""
        elif strength == "multi_source_consistent":
            top = max(usable, key=lambda e: QUALITY_RANK.get(e["quality"], 0))
            text = (f"关于{focus}：{top['finding']}。该结论由 {len(titles)} "
                    f"个可用来源（{'、'.join(titles)}）一致支持"
                    + (f"，适用条件：{top['conditions']}。" if top["conditions"]
                       else "，材料未明示适用条件。"))
            status, uncertainty = "established", \
                "multi-source consistent within the searched corpus"
            scope_bounded, scope = bool(top["conditions"]), top["conditions"]
        elif strength == "single_source":
            top = max(usable, key=lambda e: QUALITY_RANK.get(e["quality"], 0))
            _, tier, _, _ = source_credibility(sources_by_id[top["source_id"]])
            if top["quality"] == "high" and tier in ("A", "B"):
                text = (f"关于{focus}：{top['finding']}（单一高质量来源："
                        f"{sources_by_id[top['source_id']]['title']}；"
                        f"适用范围限于：{top['conditions'] or '该来源报告条件'}）。")
                status = "established"
                uncertainty = "single source; corroboration missing"
                scope_bounded = True
                scope = top["conditions"] or "conditions as reported by the source"
            else:
                text = (f"关于{focus}，现有材料不足以确立结论："
                        f"仅 {sources_by_id[top['source_id']]['title']} "
                        f"一个可用来源（{top['finding']}），尚待独立佐证。")
                status, uncertainty = "unknown", \
                    "single usable source below the established bar"
                scope_bounded, scope = False, ""
        else:
            gap_kind = {"searched_no_evidence": "检索已执行但无可用证据",
                        "thin_weak_only": "仅有弱证据（低可信或低质量）",
                        "thin_single_source": "仅单一可用来源",
                        "not_searched": "尚未检索"}.get(state, state)
            text = (f"关于{focus}，现有材料不足以回答：{gap_kind}。"
                    f"所需证据：{sq['needed_evidence']}。")
            status, uncertainty = "unknown", f"coverage state: {state}"
            scope_bounded, scope = False, ""
        claims.append({
            "id": cid, "text": text, "sub_question": sq["id"],
            "evidence": [e["id"] for e in (usable or ev_list)],
            "status": status, "claim_kind": "direct",
            "scope": scope, "scope_bounded": scope_bounded,
            "uncertainty": uncertainty,
            "needed_evidence": sq["needed_evidence"] if status != "established" else "",
        })
        if usable or ev_list:
            assertions.append({"id": f"A{i}", "text": text,
                               "evidence": [e["id"] for e in (usable or ev_list)]})
    proposals = []
    constraint_sents = [s for s in split_sentences(task_text)
                        if any(k in s for k in
                               ["约束", "限制", "预算", "不得", "必须", "上限",
                                "constraint", "budget", "must"])]
    prop_sents = [s for s in split_sentences(task_text)
                  if any(k in s for k in
                         ["建议", "方案", "推荐", "应当", "应采用",
                          "propose", "recommend"]) and len(s) >= 10]
    for pi, sent in enumerate(prop_sents[:4], 1):
        p_terms = content_terms(sent)
        supports = [c["id"] for c in claims
                    if c["status"] != "unknown" and
                    len(p_terms & content_terms(c["text"])) >= 2]
        if not supports:
            continue
        proposals.append({
            "id": f"P{pi}", "text": sent, "supporting_claims": supports,
            "constraints": constraint_sents[:3] or
            ["仅使用台账内证据；不超出证据范围扩展结论"],
            "risks": ["结论强度继承最弱支持主张；超出证据范围的应用需另行验证"],
        })
    log("extract", "shared", {"method": "term-overlap + numeric/conclusion cues"},
        {"evidence_entries": len(evidence),
         "claims_drafted": len(claims), "conflicts": len(conflicts)},
        note="provisional directions/qualities recorded with signal basis")
    degradations = [f"{m['file']}: {m['method']}" for m in materials
                    if not m["ok"]]
    ledger = {
        "research_question": question,
        "scope": {"in": [question] if question else [],
                  "out": ["未在所给材料中出现的来源与结论"]},
        "sub_questions": [{k: v for k, v in s.items() if not k.startswith("_")}
                          for s in sqs],
        "sources": sources, "records": records, "evidence": evidence,
        "claims": claims, "conflicts": conflicts,
        "assertions": assertions, "proposals": proposals,
        "limitations": [
            "Evidence universe is bounded to the provided corpus and the "
            "stated stopping rules; no global completeness is claimed.",
            "Evidence directions and quality grades are mechanical drafts "
            "with recorded signal bases, pending agent confirmation "
            "(see review_checklist.md).",
        ] + ([f"Extraction degradations: {'; '.join(degradations)}"]
             if degradations else []),
        "uncovered_scope": [],
        "input_inventory": inventory,
        "contract_values": {},
        "change_log": [{"kind": "mechanical_mining",
                        "detail": f"run-case mined {len(materials)} materials, "
                                  f"{len(evidence)} evidence candidates, "
                                  f"{len(claims)} claim drafts"}],
    }
    checklist = ["# Review checklist — provisional items to confirm or overturn",
                 "",
                 "Edit `/app/work/ledger.json`, then re-run build + verify. "
                 "Every item below is a mechanical draft with its signal "
                 "basis recorded in the ledger.",
                 "", "## Decomposition （问题拆解）"]
    for s in sqs:
        checklist.append(f"- {s['id']}: {s['question']} "
                         f"(depends_on={s['depends_on']}) — sharpen wording "
                         f"if the facet split misses the task's joints.")
    checklist += ["", "## Source credibility （来源分级）"]
    for s in sources:
        checklist.append(f"- {s['source_id']} {s['title']}: "
                         f"{s['source_type']} ({s['credibility_basis']}) — "
                         f"confirm type; U-tier sources stay unusable until "
                         f"classified.")
    checklist += ["", "## Evidence direction & quality （证据方向/质量）"]
    for e in evidence:
        checklist.append(f"- {e['id']} [{e['sub_question']}] "
                         f"{e['direction']}/{e['quality']} — {e['quality_basis']}")
    checklist += ["", "## Conflicts & claims （冲突裁定/结论措辞）"]
    for c in conflicts:
        checklist.append(f"- {c['id']}: mechanical adjudication drafted; "
                         f"rewrite adjudication prose after reading both "
                         f"sides in context.")
    for c in claims:
        checklist.append(f"- {c['id']} ({c['status']}): confirm the claim "
                         f"sentence faithfully states its evidence; keep "
                         f"status at or below the derived strength.")
    checklist += ["", "## Rebuild",
                  "python3 /skills/weekly-skill/research_ledger.py build "
                  "--case /input/case.json --ledger /app/work/ledger.json "
                  "--tool-log /app/work/tool-log.jsonl --out-dir /app/output",
                  "python3 /skills/weekly-skill/research_ledger.py verify "
                  "--case /input/case.json --out-dir /app/output"]
    return ledger, tool_entries, "\n".join(checklist) + "\n"


def repair_ledger(ledger, tool_entries=None):
    """Mechanically repair bookkeeping inconsistencies; log every repair.

    Repairs never invent evidence: counts are recomputed from records,
    illegal claim labels are downgraded to the derived legal label,
    missing adjudications get evidence-derived skeletons, and grades
    without a recorded basis are demoted to unrated.
    """
    repairs = []
    ledger = json.loads(json.dumps(ledger, ensure_ascii=False))
    sources = {s.get("source_id"): s for s in ledger.get("sources", []) or []
               if isinstance(s, dict) and s.get("source_id")}
    records = [r for r in ledger.get("records", []) or []
               if isinstance(r, dict)]
    evidence = {e.get("id"): e for e in ledger.get("evidence", []) or []
                if isinstance(e, dict) and e.get("id")}
    for rec in records:
        if rec.get("disposition") == "excluded" and \
                rec.get("reason_code") in (None, "included"):
            rec["reason_code"] = "other"
            rec["reason_note"] = (rec.get("reason_note") or
                                  "driver repair: exclusion reason not "
                                  "recorded by author")
            repairs.append(f"record {rec.get('id')}: exclusion reason "
                           f"recorded as other")
    for ev in evidence.values():
        if ev.get("quality") not in (None, "unrated") and \
                not ev.get("quality_basis"):
            ev["quality"] = "unrated"
            repairs.append(f"evidence {ev['id']}: grade without basis "
                           f"demoted to unrated")
    logged_queries = {}
    for entry in tool_entries or []:
        for sqid in as_list(entry.get("serves") or entry.get("sub_question")):
            q = (entry.get("params") or {}).get("queries")
            if q and sqid not in logged_queries:
                logged_queries[sqid] = q
    ev_by_sq = {}
    for ev in evidence.values():
        ev_by_sq.setdefault(ev.get("sub_question"), []).append(ev)
    sq_states = {}
    for sq in ledger.get("sub_questions", []) or []:
        if not isinstance(sq, dict) or not sq.get("id"):
            continue
        sid = sq["id"]
        search = sq.setdefault("search", {})
        ev_list = ev_by_sq.get(sid, [])
        if ev_list and not search.get("executed"):
            search["executed"] = True
            repairs.append(f"{sid}: search.executed set (evidence exists)")
        if search.get("executed"):
            for field in ("sources", "queries", "stopping",
                          "inclusion_rules", "exclusion_rules"):
                if not search.get(field):
                    if field == "queries" and sid in logged_queries:
                        search["queries"] = logged_queries[sid]
                        repairs.append(f"{sid}: queries restored from tool log")
                    elif field == "sources" and sources:
                        search["sources"] = sorted(sources)
                        repairs.append(f"{sid}: sources restored from "
                                       f"source registry")
                    elif field == "stopping":
                        search["stopping"] = ("corpus exhausted (driver "
                                              "repair: stopping rule not "
                                              "recorded by author)")
                        repairs.append(f"{sid}: stopping rule recorded "
                                       f"by repair")
                    elif field in ("inclusion_rules", "exclusion_rules"):
                        search[field] = ["driver repair: rule not recorded "
                                         "by author; screening dispositions "
                                         "in records[] are authoritative"]
                        repairs.append(f"{sid}: {field} placeholder recorded "
                                       f"by repair")
            if records:
                screened = len(records)
                included = sum(
                    1 for r in records
                    if r.get("disposition") == "included"
                    and sid in as_list(r.get("sub_questions")))
                excluded = screened - included
                if (search.get("screened"), search.get("included"),
                        search.get("excluded")) != (screened, included, excluded):
                    search["screened"], search["included"], \
                        search["excluded"] = screened, included, excluded
                    search["hits"] = max(search.get("hits") or 0, screened)
                    repairs.append(f"{sid}: screening counts recomputed "
                                   f"from records ({screened}="
                                   f"{included}+{excluded})")
        sq_states[sid] = coverage_state(ev_list, search, sources)
    conflicts = ledger.setdefault("conflicts", [])
    have_adj = {c.get("sub_question") for c in conflicts
                if isinstance(c, dict)}
    for sid, state in sq_states.items():
        if state == "conflicting" and sid not in have_adj:
            sq = next(s for s in ledger["sub_questions"] if s.get("id") == sid)
            usable = [e for e in ev_by_sq.get(sid, [])
                      if evidence_usable(e, sources)]
            conflicts.append(build_adjudication(
                sid, usable, sources, sq.get("needed_evidence", "")))
            repairs.append(f"{sid}: adjudication skeleton derived from "
                           f"evidence conditions")
    for cl in ledger.get("claims", []) or []:
        if not isinstance(cl, dict):
            continue
        ev_list = [evidence[e] for e in (cl.get("evidence") or [])
                   if e in evidence]
        strength = claim_strength(ev_list, sources)
        status = cl.get("status")
        legal = None
        if strength == "conflicting":
            legal = "contested"
        elif strength == "multi_source_consistent":
            legal = "established"
        elif strength == "single_source":
            top = max(ev_list, key=lambda e: QUALITY_RANK.get(
                e.get("quality"), 0), default={})
            _, tier, _, _ = source_credibility(
                sources.get(top.get("source_id"), {}))
            legal = "established" if (
                top.get("quality") == "high" and tier in ("A", "B")
                and cl.get("scope_bounded")) else "unknown"
        else:
            legal = "unknown"
        rank = {"established": 3, "contested": 2, "unknown": 1}
        if status in rank and rank[status] > rank[legal]:
            cl["status"] = legal
            repairs.append(f"claim {cl.get('id')}: status {status} -> "
                           f"{legal} (derived strength: {strength})")
            status = legal
        if status == "unknown" and not cl.get("needed_evidence"):
            sq = next((s for s in ledger.get("sub_questions", []) or []
                       if s.get("id") == cl.get("sub_question")), {})
            cl["needed_evidence"] = sq.get("needed_evidence") or \
                sq.get("evidence_requirement", "")
            if cl["needed_evidence"]:
                repairs.append(f"claim {cl.get('id')}: needed_evidence "
                               f"filled from sub-question")
    if repairs:
        ledger.setdefault("change_log", []).append(
            {"kind": "driver_repair", "repairs": repairs})
    return ledger, repairs


def cmd_run_case(args):
    case_info = parse_case(args.case)
    input_dir = args.input_dir or (
        str(Path(args.case).parent) if args.case else "/input")
    work = Path(args.work_dir)
    work.mkdir(parents=True, exist_ok=True)
    ledger, tool_entries, checklist = mine_ledger(case_info, input_dir)
    ledger, repairs = repair_ledger(ledger, tool_entries)
    (work / "ledger.json").write_text(
        json.dumps(ledger, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8")
    (work / "tool-log.jsonl").write_text(
        "".join(json.dumps(e, ensure_ascii=False) + "\n"
                for e in tool_entries), encoding="utf-8")
    (work / "review_checklist.md").write_text(checklist, encoding="utf-8")
    coverage, sources, evidence = analyse(ledger, tool_entries, [])
    result, verification = write_artifacts(
        args.out_dir, case_info, ledger, coverage, sources, evidence,
        tool_entries)
    print(f"RUN-CASE case_id={result.get('case_id')} "
          f"status={result['status']} "
          f"problems={len(result['evidence']['validation_problems'])} "
          f"unfilled={result['unfilled_contract_fields']}")
    for p in result["evidence"]["validation_problems"]:
        print(f"PROBLEM: {p}")
    print(f"VERIFY integrity_pass={verification['integrity_pass']}")
    print(f"review checklist: {work / 'review_checklist.md'}")
    return 0


def cmd_init(args):
    case_info = parse_case(args.case)
    input_dir = args.input_dir or (str(Path(args.case).parent) if args.case else "/input")
    inventory = inventory_inputs(input_dir)
    work = Path(args.work_dir)
    work.mkdir(parents=True, exist_ok=True)
    ledger_path = work / "ledger.json"
    if ledger_path.exists():
        ledger, err = read_json_loose(ledger_path)
        if err or not isinstance(ledger, dict):
            ledger = default_ledger(case_info, inventory)
    else:
        ledger = default_ledger(case_info, inventory)
        ledger_path.write_text(json.dumps(ledger, ensure_ascii=False, indent=2) + "\n",
                               encoding="utf-8")
    tool_path = work / "tool-log.jsonl"
    if not tool_path.exists():
        entry = {"seq": 1, "sub_question": "shared", "tool": "init",
                 "params": {"case": args.case},
                 "result": {"input_files": len(inventory)},
                 "status": "ok", "note": "provisional artifact set written"}
        tool_path.write_text(json.dumps(entry, ensure_ascii=False) + "\n",
                             encoding="utf-8")
    tool_entries, tool_errors = parse_tool_log(tool_path)
    coverage, sources, evidence = analyse(ledger, tool_entries, tool_errors)
    result, verification = write_artifacts(
        args.out_dir, case_info, ledger, coverage, sources, evidence, tool_entries)
    print(f"INIT case_id={result.get('case_id')} status={result['status']} "
          f"unfilled={result['unfilled_contract_fields']}")
    print(f"ledger skeleton: {ledger_path}")
    return 0


def cmd_build(args):
    case_info = parse_case(args.case)
    ledger, err = read_json_loose(args.ledger)
    extra = []
    if err or not isinstance(ledger, dict):
        input_dir = args.input_dir or (str(Path(args.case).parent) if args.case else "/input")
        ledger = default_ledger(case_info, inventory_inputs(input_dir))
        extra.append(f"ledger unreadable, provisional ledger used: {err}")
    tool_entries, tool_errors = parse_tool_log(args.tool_log)
    ledger, repairs = repair_ledger(ledger, tool_entries)
    for r in repairs:
        print(f"REPAIR: {r}")
    try:
        coverage, sources, evidence = analyse(ledger, tool_entries, tool_errors)
        result, verification = write_artifacts(
            args.out_dir, case_info, ledger, coverage, sources, evidence,
            tool_entries, extra_problems=extra)
    except Exception as exc:  # last-resort fallback: still deliver artifacts
        ledger = default_ledger(case_info, [])
        coverage, sources, evidence = analyse(ledger, [], [])
        result, verification = write_artifacts(
            args.out_dir, case_info, ledger, coverage, sources, evidence, [],
            extra_problems=[f"build fallback after internal error: {exc}"])
    print(f"BUILD status={result['status']} "
          f"problems={len(result['evidence']['validation_problems'])} "
          f"unfilled={result['unfilled_contract_fields']}")
    for p in result["evidence"]["validation_problems"]:
        print(f"PROBLEM: {p}")
    for w in result["evidence"]["warnings"]:
        print(f"warning: {w}")
    print(f"VERIFY integrity_pass={verification['integrity_pass']}")
    return 0


def cmd_verify(args):
    case_info = parse_case(args.case)
    ok, checks = verify_artifacts(args.out_dir, case_info, check_hashes=True)
    for c in checks:
        mark = "PASS" if c["pass"] else "FAIL"
        detail = f" — {c['detail']}" if c["detail"] and not c["pass"] else ""
        print(f"{mark} {c['check']}{detail}")
    print(f"VERIFY {'PASS' if ok else 'FAIL'} ({sum(c['pass'] for c in checks)}/{len(checks)})")
    return 0 if ok else 1


def cmd_legacy(args):
    ledger, err = read_json_loose(args.ledger)
    if err:
        print(f"error: {err}", file=sys.stderr)
        return 2
    if not isinstance(ledger, dict):
        print("error: ledger root must be a JSON object", file=sys.stderr)
        return 2
    coverage, sources, evidence = analyse(ledger)
    out = Path(args.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    (out / "coverage.json").write_text(
        json.dumps(coverage, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (out / "report.md").write_text(
        render_report(ledger, coverage, sources, evidence), encoding="utf-8")
    s = coverage["summary"]
    print(f"sub_questions={s['sub_questions']} sources={s['sources']} "
          f"evidence={s['evidence']} claims={s['claims']}")
    print(f"states={s['states']}")
    print(f"gaps={len(coverage['gaps'])} problems={len(coverage['problems'])} "
          f"warnings={len(coverage['warnings'])}")
    for p in coverage["problems"]:
        print(f"PROBLEM: {p}")
    for w in coverage["warnings"]:
        print(f"warning: {w}")
    return 1 if coverage["problems"] else 0


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv and argv[0] in ("init", "build", "verify", "run-case"):
        mode = argv[0]
        ap = argparse.ArgumentParser(description=f"deep research {mode}")
        ap.add_argument("--case", default="/input/case.json")
        ap.add_argument("--input-dir", default=None)
        ap.add_argument("--work-dir", default="/app/work")
        ap.add_argument("--ledger", default="/app/work/ledger.json")
        ap.add_argument("--tool-log", default="/app/work/tool-log.jsonl")
        ap.add_argument("--out-dir", default="/app/output")
        args = ap.parse_args(argv[1:])
        return {"init": cmd_init, "build": cmd_build, "verify": cmd_verify,
                "run-case": cmd_run_case}[mode](args)
    ap = argparse.ArgumentParser(description="deep research ledger (legacy)")
    ap.add_argument("ledger", help="path to ledger JSON")
    ap.add_argument("--out-dir", default=".")
    args = ap.parse_args(argv)
    return cmd_legacy(args)


if __name__ == "__main__":
    sys.exit(main())
