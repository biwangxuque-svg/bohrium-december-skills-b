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
    same = sup or con or [e for e in usable if e.get("direction") == "descriptive"]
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
        ident = norm_key(src.get("identifier") or src.get("title") or "")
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
        sq_report[sid] = {
            "question": sq.get("question", ""),
            "depends_on": sq.get("depends_on", []) or [],
            "evidence_requirement": sq.get("evidence_requirement", ""),
            "state": state,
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
    for cid, cl in claims.items():
        if not (cl.get("evidence") or cl.get("premise_claims")):
            unanchored.append({"id": cid, "kind": "claim",
                               "text": cl.get("text", "")})
    for aid, a in assertions.items():
        ev_ids = [e for e in (a.get("evidence") or []) if e in evidence]
        if a.get("evidence") and len(ev_ids) != len(a.get("evidence")):
            problems.append(f"assertion {aid} cites unknown evidence")
        if not ev_ids and not a.get("premise_claims"):
            unanchored.append({"id": aid, "kind": "assertion",
                               "text": a.get("text", "")})
    if unanchored:
        problems.append(f"{len(unanchored)} unanchored assertion(s): "
                        f"{[u['id'] for u in unanchored]}")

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
    anchored_claims = sum(1 for c in claim_report.values() if c["evidence_ids"])
    anchored_ev = sum(1 for e in evidence.values()
                      if e.get("locator") and e.get("quote")
                      and e.get("source_id") in sources)
    metrics = {
        "claim_backlink_rate": (anchored_claims / n_claims) if n_claims else None,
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
        lines.append(f"- {key}: {val}")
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


def contract_value_for(field, generated, explicit):
    if field in explicit and explicit[field] is not None:
        return explicit[field], True
    key = norm_key(field)
    if key in generated:
        return generated[key], True
    # token containment mapping, longest generated key first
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
    return {
        "research_question": coverage["research_question"],
        "question": coverage["research_question"],
        "sub_questions": [coverage["sub_questions"][s]
                          for s in coverage["sub_question_order"]],
        "decomposition": [coverage["sub_questions"][s]
                          for s in coverage["sub_question_order"]],
        "search_protocol": {s: coverage["sub_questions"][s]["search"]
                            for s in coverage["sub_question_order"]},
        "retrieval_plan": {s: coverage["sub_questions"][s]["search"]
                           for s in coverage["sub_question_order"]},
        "search_coverage": coverage["sub_questions"],
        "coverage": coverage["summary"],
        "evidence": coverage["claims"],
        "evidence_matrix": "evidence-matrix.csv",
        "sources": coverage["sources"],
        "bibliography": coverage["sources"],
        "screening": coverage["records"],
        "records": coverage["records"],
        "claims": claims,
        "conclusions": conclusions,
        "findings": conclusions,
        "synthesis": conclusions,
        "conflicts": coverage["conflicts"],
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
        "methods": coverage["tool_log"],
        "tool_log": "tool-log.jsonl",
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
    if argv and argv[0] in ("init", "build", "verify"):
        mode = argv[0]
        ap = argparse.ArgumentParser(description=f"deep research {mode}")
        ap.add_argument("--case", default="/input/case.json")
        ap.add_argument("--input-dir", default=None)
        ap.add_argument("--work-dir", default="/app/work")
        ap.add_argument("--ledger", default="/app/work/ledger.json")
        ap.add_argument("--tool-log", default="/app/work/tool-log.jsonl")
        ap.add_argument("--out-dir", default="/app/output")
        args = ap.parse_args(argv[1:])
        return {"init": cmd_init, "build": cmd_build, "verify": cmd_verify}[mode](args)
    ap = argparse.ArgumentParser(description="deep research ledger (legacy)")
    ap.add_argument("ledger", help="path to ledger JSON")
    ap.add_argument("--out-dir", default=".")
    args = ap.parse_args(argv)
    return cmd_legacy(args)


if __name__ == "__main__":
    sys.exit(main())
