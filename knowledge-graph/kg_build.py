#!/usr/bin/env python3
"""Driver for the literature knowledge-graph skill (v2).

Builds every deliverable mechanically from an agent-authored graph.json:
normalized graph.json, triples.csv, nodes.csv, graph.graphml,
graph.jsonld, graph.mmd (Mermaid text preview), graph-summary.md,
validation_report.json/.md and result.json with the case's
output_contract fields filled at top level.

Commands:
  --init    --case /input/case.json --out /app/output
            Write a provisional complete artifact set immediately
            (case_id + contract fields present, status=partial).
  --build   --graph /app/work/graph.json [--case ...] [--queries q.json]
            [--base old_graph.json] --out /app/output
            Normalize, check, execute queries, export, self-check.
  --verify  --out /app/output
            Re-read artifacts and recompute counts/coverage/contract
            presence from the files themselves; print PASS/FAIL lines.

Design rules:
- Never exit with zero artifacts: any failure writes a field-complete
  partial set naming the cause. Exit 2 only when --out is unwritable.
- Missing confidence / evidence_strength are filled by a declared
  deterministic rule and logged in change_log; never silently invented
  beyond that rule. Agent-supplied values are kept when valid.
- Stated relations without anchors are kept but flagged and force
  status=partial; they are never deleted or upgraded.
- Merge candidates are detected mechanically; only decisions recorded
  in merge_decisions[] (merged + basis + anchors) merge anything.
  Undecided candidates stay separate and are reported.

Pure standard library. Deterministic output (sorted keys, stable order).
"""
import argparse, csv, json, os, re, sys, unicodedata
from collections import defaultdict, deque

ENTITY_TYPES = {"concept", "method", "material", "dataset", "metric",
                "claim", "task", "author", "institution", "paper"}
REL_TYPES = {"uses", "improves", "outperforms", "measures",
             "contradicts", "supports", "part_of", "derived_from",
             "cites", "authored_by", "affiliated_with", "addresses",
             "same_as_candidate"}
# Hard type constraints (violations are flags). Everything else is a note.
TYPE_RULES = {
    "authored_by": ({"paper"}, {"author"}),
    "affiliated_with": ({"author"}, {"institution"}),
    "improves": ({"method", "material", "concept", "dataset"}, {"metric"}),
    "measures": ({"metric"}, {"concept", "claim", "material", "method", "task"}),
    "addresses": ({"paper", "method", "task"}, {"task", "concept"}),
}
ACYCLIC = {"part_of", "derived_from"}


def norm(name):
    s = unicodedata.normalize("NFKC", str(name)).lower()
    return re.sub(r"[\s\-_/().,;:：、（）\[\]{}'\"“”‘’]+", "", s)


def anchor_ok(a):
    return bool(a.get("source_id")) and bool(a.get("locator")) and bool((a.get("quote") or "").strip())


def load_json(path, default=None):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def dump(obj, path):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2, sort_keys=True)
        f.write("\n")


# ---------------------------------------------------------------- checks
def run_checks(g):
    """Return (flags, notes, stats). Flags block status=ok."""
    flags, notes = [], []
    entities = g.get("entities", []) or []
    rels = g.get("relations", []) or []
    ids = {}
    for e in entities:
        eid = e.get("id")
        if not eid:
            flags.append("entity without id"); continue
        if eid in ids:
            flags.append(f"duplicate entity id {eid}")
        ids[eid] = e
        if e.get("type") not in ENTITY_TYPES:
            flags.append(f"entity {eid}: type {e.get('type')!r} not in closed set")
        if not (e.get("name") or "").strip():
            flags.append(f"entity {eid}: empty name")
        anchors = e.get("anchors") or []
        if not anchors:
            flags.append(f"entity {eid} ({e.get('name')}): no anchor")
        for a in anchors:
            if not anchor_ok(a):
                flags.append(f"entity {eid}: anchor missing source_id/locator/quote")
        if e.get("type") == "claim" and not (e.get("conditions") or "").strip():
            flags.append(f"claim {eid} ({e.get('name')}): no conditions recorded")
        if e.get("type") == "claim" and not (e.get("values") or []):
            notes.append(f"claim {eid} ({e.get('name')}): no values recorded")

    degree = defaultdict(int)
    seen_triples = set()
    pair_types = defaultdict(set)          # unordered pair -> relation types
    directed = defaultdict(set)            # (from,to) -> types
    for r in rels:
        frm, to, typ = r.get("from"), r.get("to"), r.get("type")
        label = f"relation {frm}->{to} [{typ}]"
        if frm not in ids or to not in ids:
            flags.append(f"{label}: dangling endpoint"); continue
        degree[frm] += 1; degree[to] += 1
        pair_types[frozenset((frm, to))].add(typ)
        directed[(frm, to)].add(typ)
        if frm == to:
            flags.append(f"{label}: self-loop")
        if typ not in REL_TYPES:
            flags.append(f"{label}: type not in closed set")
        basis = r.get("basis")
        if basis not in ("stated", "inferred"):
            flags.append(f"{label}: basis {basis!r} not stated/inferred")
        anchors = r.get("anchors") or []
        if basis == "stated" and not anchors:
            flags.append(f"{label}: stated relation without anchor (evidence missing)")
        for a in anchors:
            if not anchor_ok(a):
                flags.append(f"{label}: anchor missing source_id/locator/quote")
        if basis == "inferred" and not (r.get("inference_note") or "").strip():
            flags.append(f"{label}: inferred relation without inference_note")
        if typ == "same_as_candidate" and basis != "inferred":
            flags.append(f"{label}: same_as_candidate must be basis=inferred")
        conf = r.get("confidence")
        if not isinstance(conf, (int, float)) or not (0 <= conf <= 1):
            flags.append(f"{label}: confidence missing or outside [0,1]")
        if r.get("evidence_strength") not in ("strong", "moderate", "weak"):
            flags.append(f"{label}: evidence_strength missing/invalid")
        trip = (frm, typ, to)
        if trip in seen_triples:
            flags.append(f"{label}: duplicate triple")
        seen_triples.add(trip)
        rule = TYPE_RULES.get(typ)
        if rule:
            st, tt = ids[frm].get("type"), ids[to].get("type")
            if st not in rule[0] or tt not in rule[1]:
                flags.append(f"{label}: type constraint violation ({st} -> {tt})")
        if typ == "outperforms" and not (r.get("conditions") or "").strip():
            flags.append(f"{label}: outperforms without metric/baseline in conditions")
        if typ == "improves" and not (r.get("conditions") or "").strip():
            notes.append(f"{label}: improves without baseline in conditions")

    # contradiction pairs: supports + contradicts on same unordered pair
    for pair, types in sorted(pair_types.items(), key=lambda kv: sorted(kv[0])):
        if "supports" in types and "contradicts" in types:
            flags.append(f"contradiction pair {sorted(pair)}: both supports and contradicts asserted — record in conflicts[] with both anchors or remove one")
    # claim value conflicts: same metric + same normalized conditions, different values
    claim_groups = defaultdict(list)
    for e in entities:
        if e.get("type") == "claim":
            for v in (e.get("values") or []):
                key = (norm(v.get("metric", "")), norm(e.get("conditions", "")))
                claim_groups[key].append((e.get("id"), str(v.get("value", "")).strip()))
    recorded_conflicts = {frozenset(c.get("between", [])) for c in (g.get("conflicts") or [])}
    for (metric, cond), vals in sorted(claim_groups.items()):
        distinct = {v for _, v in vals}
        owners = {i for i, _ in vals}
        if len(distinct) > 1 and len(owners) > 1:
            if frozenset(owners) not in recorded_conflicts and not any(owners <= set(c) for c in recorded_conflicts):
                flags.append(f"claim value conflict: metric {metric!r} under same conditions has values {sorted(distinct)} across {sorted(owners)} — record in conflicts[] (graph records, never adjudicates)")

    # acyclicity for part_of / derived_from
    for rel_type in sorted(ACYCLIC):
        adj = defaultdict(list)
        for r in rels:
            if r.get("type") == rel_type and r.get("from") in ids and r.get("to") in ids:
                adj[r["from"]].append(r["to"])
        color = {}
        def dfs(u, stack):
            color[u] = 1
            for w in adj.get(u, []):
                if color.get(w) == 1:
                    flags.append(f"cycle in {rel_type}: {' -> '.join(stack + [u, w])}")
                    return
                if color.get(w, 0) == 0:
                    dfs(w, stack + [u])
            color[u] = 2
        for n in sorted(adj):
            if color.get(n, 0) == 0:
                dfs(n, [])

    for e in entities:
        if degree.get(e.get("id"), 0) == 0:
            notes.append(f"orphan entity {e.get('id')} ({e.get('name')}): degree 0 — connect, justify, or remove")

    # merges & decisions
    for m in g.get("merges", []) or []:
        if not (m.get("merge_basis") or "").strip():
            flags.append(f"merge into {m.get('into')}: no merge_basis recorded")
        if not (m.get("anchors") or []):
            flags.append(f"merge into {m.get('into')}: no anchors")
    for d in g.get("merge_decisions", []) or []:
        dec = d.get("decision")
        if dec not in ("merged", "rejected", "candidate"):
            flags.append(f"merge_decision {d.get('pair')}: decision {dec!r} not merged/rejected/candidate")
        if dec == "merged" and not (d.get("basis") or "").strip():
            flags.append(f"merge_decision {d.get('pair')}: merged without basis")
        if dec in ("rejected", "candidate") and not (d.get("reason") or "").strip():
            flags.append(f"merge_decision {d.get('pair')}: {dec} without reason")

    # undecided merge candidates (normalized-name collisions not decided)
    decided = set()
    for d in g.get("merge_decisions", []) or []:
        p = d.get("pair") or []
        if len(p) == 2:
            decided.add(frozenset(p))
    for m in g.get("merges", []) or []:
        decided.add(frozenset([m.get("into")]))
    by_norm = defaultdict(set)
    for e in entities:
        names = [e.get("name", "")] + [a.get("name", "") for a in (e.get("aliases") or [])]
        for n in names:
            if n and n.strip():
                by_norm[norm(n)].add(e.get("id"))
    candidates = []
    for key, owners in sorted(by_norm.items()):
        if len(owners) > 1:
            owners = sorted(owners)
            undecided = [o for o in owners]
            pair_decided = all(frozenset([owners[i], owners[j]]) in decided
                               for i in range(len(owners)) for j in range(i + 1, len(owners)))
            candidates.append({"normalized_name": key, "entities": owners, "decided": pair_decided})
            if not pair_decided:
                flags.append(f"undecided merge candidate: normalized name {key!r} shared by {owners} — record merge_decisions[] (merged+basis / rejected+reason / candidate+reason)")

    # coverage per source (section field preferred, locator substring fallback)
    coverage = {}
    for s in g.get("sources", []) or []:
        sid = s.get("source_id")
        headings = [h for h in (s.get("source_headings") or []) if h]
        covered = []
        for h in headings:
            hit = False
            for e in entities:
                for a in (e.get("anchors") or []):
                    if a.get("source_id") == sid and (a.get("section") == h or h in str(a.get("locator", ""))):
                        hit = True
            for r in rels:
                for a in (r.get("anchors") or []):
                    if a.get("source_id") == sid and (a.get("section") == h or h in str(a.get("locator", ""))):
                        hit = True
            if hit:
                covered.append(h)
        uncovered = [h for h in headings if h not in covered]
        coverage[sid] = {"headings": headings, "covered": covered, "uncovered": uncovered,
                         "rate": round(len(covered) / len(headings), 4) if headings else None}
        for h in uncovered:
            flags.append(f"coverage: source {sid} heading {h!r} not referenced by any anchor — extract from it or list as deliberately excluded")

    queries = g.get("queries")
    if queries is not None and len(queries) < 3:
        flags.append(f"only {len(queries)} executed queries recorded (need >= 3)")

    ent_anchored = sum(1 for e in entities if any(anchor_ok(a) for a in (e.get("anchors") or [])))
    stated = [r for r in rels if r.get("basis") == "stated"]
    stated_anchored = sum(1 for r in stated if any(anchor_ok(a) for a in (r.get("anchors") or [])))
    stats = {
        "entity_count": len(entities), "relation_count": len(rels),
        "entities_by_type": dict(sorted(_count(entities, "type").items())),
        "relations_by_type": dict(sorted(_count(rels, "type").items())),
        "relations_by_basis": dict(sorted(_count(rels, "basis").items())),
        "entity_anchor_coverage": round(ent_anchored / len(entities), 4) if entities else None,
        "stated_relation_anchor_coverage": round(stated_anchored / len(stated), 4) if stated else None,
        "orphan_count": sum(1 for e in entities if degree.get(e.get("id"), 0) == 0),
        "merge_candidate_count": len(candidates),
        "coverage": coverage,
    }
    return flags, notes, stats, candidates


def _count(items, key):
    c = defaultdict(int)
    for it in items:
        c[it.get(key) or ""] += 1
    return c


# ------------------------------------------------------------- normalize
def derive_confidence(r):
    """Declared deterministic rule; returns (confidence, strength, note)."""
    anchors = [a for a in (r.get("anchors") or []) if anchor_ok(a)]
    if r.get("basis") == "inferred":
        return 0.4, "weak", "inferred relation: fixed weak prior 0.4"
    srcs = {a.get("source_id") for a in anchors}
    has_table = any(re.search(r"table|figure|fig\.|表|图", str(a.get("locator", "")), re.I) for a in anchors)
    if len(anchors) >= 2 and (len(srcs) >= 2 or has_table):
        return 0.9, "strong", "stated, >=2 anchors incl. cross-source or table/figure anchor"
    if len(anchors) >= 2:
        return 0.8, "strong", "stated, >=2 anchors"
    if len(anchors) == 1:
        return 0.7, "moderate", "stated, single anchor"
    return 0.3, "weak", "stated but anchor missing: downgraded, flagged"


def normalize(g):
    """Fill derivable fields; log every change. Returns change list."""
    changes = list(g.get("change_log") or [])
    for e in g.get("entities", []) or []:
        e.setdefault("aliases", [])
        if e.get("type") == "claim":
            e.setdefault("conditions", "")
            e.setdefault("values", [])
    for r in g.get("relations", []) or []:
        conf, strength, note = derive_confidence(r)
        if not isinstance(r.get("confidence"), (int, float)):
            r["confidence"] = conf
            changes.append({"kind": "confidence_filled", "relation": f"{r.get('from')}->{r.get('to')} [{r.get('type')}]",
                            "value": conf, "rule": note})
        if r.get("evidence_strength") not in ("strong", "moderate", "weak"):
            r["evidence_strength"] = strength
            changes.append({"kind": "evidence_strength_filled", "relation": f"{r.get('from')}->{r.get('to')} [{r.get('type')}]",
                            "value": strength, "rule": note})
        r.setdefault("conditions", "")
        r.setdefault("anchors", [])
    g["change_log"] = changes
    return changes


def apply_base(g, base):
    """Incremental update: preserve base IDs, append new, log changes."""
    changes = []
    base_ids = {e.get("id") for e in base.get("entities", [])}
    max_n = 0
    for eid in base_ids:
        m = re.match(r"e(\d+)$", str(eid))
        if m:
            max_n = max(max_n, int(m.group(1)))
    base_by_id = {e.get("id"): e for e in base.get("entities", [])}
    merged_entities = list(base.get("entities", []))
    id_map = {}
    for e in g.get("entities", []) or []:
        be = base_by_id.get(e.get("id"))
        if be is not None and be.get("name") == e.get("name") and be.get("type") == e.get("type"):
            id_map[e["id"]] = e["id"]
            have = {(a.get("source_id"), a.get("locator"), a.get("quote")) for a in (be.get("anchors") or [])}
            added = [a for a in (e.get("anchors") or [])
                     if (a.get("source_id"), a.get("locator"), a.get("quote")) not in have]
            if added:
                be["anchors"] = list(be.get("anchors") or []) + added
            changes.append({"kind": "kept", "entity": e["id"], "anchors_added": len(added)})
        else:
            max_n += 1
            new_id = f"e{max_n:03d}"
            id_map[e.get("id")] = new_id
            e2 = dict(e); e2["id"] = new_id
            merged_entities.append(e2)
            changes.append({"kind": "added", "entity": new_id, "name": e.get("name"),
                            "remapped_from": e.get("id")})
    merged_rels = list(base.get("relations", []))
    existing = {(r.get("from"), r.get("type"), r.get("to")) for r in merged_rels}
    for r in g.get("relations", []) or []:
        r2 = dict(r)
        r2["from"] = id_map.get(r.get("from"), r.get("from"))
        r2["to"] = id_map.get(r.get("to"), r.get("to"))
        if (r2["from"], r2.get("type"), r2["to"]) in existing:
            changes.append({"kind": "duplicate_skipped", "relation": f"{r2['from']}->{r2['to']} [{r2.get('type')}]"})
            continue
        merged_rels.append(r2)
        changes.append({"kind": "added", "relation": f"{r2['from']}->{r2['to']} [{r2.get('type')}]"})
    out = dict(base)
    out["entities"] = merged_entities
    out["relations"] = merged_rels
    for k in ("merges", "merge_decisions", "conflicts", "sources"):
        out[k] = list(base.get(k) or []) + list(g.get(k) or [])
    out["change_log"] = list(base.get("change_log") or []) + changes
    return out, changes


# --------------------------------------------------------------- queries
def build_adj(g, stated_only=True):
    adj = defaultdict(list)
    for r in g.get("relations", []) or []:
        if stated_only and r.get("basis") != "stated":
            continue
        adj[r["from"]].append((r["to"], r))
        adj[r["to"]].append((r["from"], r))
    return adj


def resolve_entity(g, ref):
    ids = {e.get("id"): e for e in g.get("entities", []) or []}
    if ref in ids:
        return ref
    nref = norm(ref)
    for e in g.get("entities", []) or []:
        names = [e.get("name", "")] + [a.get("name", "") for a in (e.get("aliases") or [])]
        if any(norm(n) == nref for n in names if n):
            return e.get("id")
    return None


def q_neighborhood(g, ref, depth=1):
    eid = resolve_entity(g, ref)
    if not eid:
        return {"kind": "neighborhood", "question": f"邻域查询：{ref} 参与了哪些关系？",
                "result": "实体未找到（诚实无结果）", "edges": [], "anchors": []}
    adj = build_adj(g, stated_only=False)
    seen, frontier, edges = {eid}, [eid], []
    for _ in range(max(1, depth)):
        nxt = []
        for u in frontier:
            for w, r in adj.get(u, []):
                edges.append(r)
                if w not in seen:
                    seen.add(w); nxt.append(w)
        frontier = nxt
    uniq = {(r["from"], r["type"], r["to"]): r for r in edges}
    edges = [uniq[k] for k in sorted(uniq)]
    anchors = [a for r in edges for a in (r.get("anchors") or [])]
    return {"kind": "neighborhood", "question": f"邻域查询：{ref}（{eid}）参与了哪些关系？",
            "result": f"{len(edges)} 条关系，涉及 {len(seen)} 个实体",
            "edges": [_edge_view(r) for r in edges], "anchors": anchors}


def q_path(g, a_ref, b_ref):
    a, b = resolve_entity(g, a_ref), resolve_entity(g, b_ref)
    q = f"路径查询：{a_ref} 到 {b_ref} 的最短路径？"
    if not a or not b:
        return {"kind": "path", "question": q, "result": "端点实体未找到（诚实无结果）", "path": [], "anchors": []}
    for stated_only, label in ((True, "stated"), (False, "含 inferred")):
        adj = build_adj(g, stated_only=stated_only)
        prev = {a: None}
        dq = deque([a])
        while dq:
            u = dq.popleft()
            if u == b:
                break
            for w, r in adj.get(u, []):
                if w not in prev:
                    prev[w] = (u, r); dq.append(w)
        if b in prev:
            path, cur = [], b
            while prev[cur] is not None:
                u, r = prev[cur]
                path.append(_edge_view(r)); cur = u
            path.reverse()
            anchors = []
            return {"kind": "path", "question": q,
                    "result": f"找到 {label} 路径，共 {len(path)} 跳" + ("" if stated_only else "（无 stated 路径，以下含 inferred 边，已标注）"),
                    "path": path, "anchors": anchors}
    return {"kind": "path", "question": q, "result": "无 stated 路径，亦无含 inferred 的路径（诚实无结果）", "path": [], "anchors": []}


def q_evidence_audit(g, metric_ref):
    mid = resolve_entity(g, metric_ref)
    q = f"证据审计：关于指标 {metric_ref} 的全部结论（按来源分组，不合并）？"
    claims = []
    for e in g.get("entities", []) or []:
        if e.get("type") != "claim":
            continue
        hit = False
        for v in (e.get("values") or []):
            if mid and norm(v.get("metric", "")) == norm(_name(g, mid)):
                hit = True
            if norm(v.get("metric", "")) == norm(metric_ref):
                hit = True
        if hit:
            claims.append(e)
    by_src = defaultdict(list)
    for c in claims:
        srcs = sorted({a.get("source_id") for a in (c.get("anchors") or [])})
        for s in srcs or ["unknown"]:
            by_src[s].append({"id": c.get("id"), "name": c.get("name"),
                              "conditions": c.get("conditions"), "values": c.get("values"),
                              "anchors": c.get("anchors") or []})
    anchors = [a for c in claims for a in (c.get("anchors") or [])]
    return {"kind": "evidence_audit", "question": q,
            "result": f"{len(claims)} 条 claim，分布于 {len(by_src)} 个来源（条件与数值分开呈现，不合成结论）",
            "by_source": dict(sorted(by_src.items())), "anchors": anchors}


def q_cross_source(g):
    q = "跨篇对齐视图：哪些实体被多个来源共同锚定？"
    multi = []
    for e in g.get("entities", []) or []:
        srcs = sorted({a.get("source_id") for a in (e.get("anchors") or []) if a.get("source_id")})
        if len(srcs) >= 2:
            multi.append({"id": e.get("id"), "name": e.get("name"), "sources": srcs})
    return {"kind": "cross_source", "question": q,
            "result": f"{len(multi)} 个实体被 ≥2 个来源锚定",
            "entities": multi, "anchors": []}


def _name(g, eid):
    for e in g.get("entities", []) or []:
        if e.get("id") == eid:
            return e.get("name", "")
    return eid


def _edge_view(r):
    return {"from": r.get("from"), "to": r.get("to"), "type": r.get("type"),
            "basis": r.get("basis"), "confidence": r.get("confidence"),
            "evidence_strength": r.get("evidence_strength"),
            "conditions": r.get("conditions", ""), "anchors": r.get("anchors") or []}


def execute_queries(g, spec):
    results = []
    if spec:
        for item in spec:
            kind = item.get("kind")
            if kind == "neighborhood":
                results.append(q_neighborhood(g, item.get("entity", ""), item.get("depth", 1)))
            elif kind == "path":
                results.append(q_path(g, item.get("from", ""), item.get("to", "")))
            elif kind == "evidence_audit":
                results.append(q_evidence_audit(g, item.get("metric", "")))
            elif kind == "cross_source":
                results.append(q_cross_source(g))
    if len(results) < 3:
        degree = defaultdict(int)
        for r in g.get("relations", []) or []:
            degree[r.get("from")] += 1; degree[r.get("to")] += 1
        ranked = sorted(degree, key=lambda x: (-degree[x], x))
        metrics = [e for e in (g.get("entities") or []) if e.get("type") == "metric"]
        if ranked:
            results.append(q_neighborhood(g, ranked[0]))
        if len(ranked) >= 2:
            results.append(q_path(g, ranked[0], ranked[-1]))
        if metrics:
            results.append(q_evidence_audit(g, metrics[0].get("id")))
        results.append(q_cross_source(g))
    # dedupe by question, keep order
    seen, out = set(), []
    for r in results:
        if r["question"] not in seen:
            seen.add(r["question"]); out.append(r)
    return out


def key_paths(g, limit=5):
    """Load-bearing stated chains: longest simple paths up to length 4 via BFS tree from top-degree nodes."""
    adj = build_adj(g, stated_only=True)
    degree = defaultdict(int)
    for r in g.get("relations", []) or []:
        if r.get("basis") == "stated":
            degree[r.get("from")] += 1; degree[r.get("to")] += 1
    starts = sorted(degree, key=lambda x: (-degree[x], x))[:3]
    paths = []
    for s in starts:
        # BFS tree paths to farthest nodes
        prev = {s: None}
        dq = deque([s])
        order = []
        while dq:
            u = dq.popleft(); order.append(u)
            for w, r in adj.get(u, []):
                if w not in prev:
                    prev[w] = (u, r); dq.append(w)
        far = [n for n in order if n != s][-2:]
        for t in far:
            chain, cur = [], t
            while prev.get(cur) is not None:
                u, r = prev[cur]
                chain.append(f"{u} -{r.get('type')}-> {cur}" if r.get("from") == u else f"{cur} -{r.get('type')}-> {u}")
                cur = u
            if chain:
                paths.append(" ; ".join(reversed(chain)))
    return paths[:limit]


# --------------------------------------------------------------- exports
def esc_xml(s):
    return (str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            .replace('"', "&quot;"))


def write_graphml(g, path):
    lines = ['<?xml version="1.0" encoding="UTF-8"?>',
             '<graphml xmlns="http://graphml.graphdrawing.org/xmlns">',
             '<key id="name" for="node" attr.name="name" attr.type="string"/>',
             '<key id="type" for="node" attr.name="type" attr.type="string"/>',
             '<key id="relation" for="edge" attr.name="relation" attr.type="string"/>',
             '<key id="basis" for="edge" attr.name="basis" attr.type="string"/>',
             '<key id="confidence" for="edge" attr.name="confidence" attr.type="double"/>',
             '<graph id="kg" edgedefault="directed">']
    for e in g.get("entities", []) or []:
        lines.append(f'<node id="{esc_xml(e.get("id"))}"><data key="name">{esc_xml(e.get("name"))}</data><data key="type">{esc_xml(e.get("type"))}</data></node>')
    for i, r in enumerate(g.get("relations", []) or []):
        lines.append(f'<edge id="r{i}" source="{esc_xml(r.get("from"))}" target="{esc_xml(r.get("to"))}">'
                     f'<data key="relation">{esc_xml(r.get("type"))}</data><data key="basis">{esc_xml(r.get("basis"))}</data>'
                     f'<data key="confidence">{r.get("confidence")}</data></edge>')
    lines += ["</graph>", "</graphml>"]
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")


def write_jsonld(g, path):
    graph = []
    for e in g.get("entities", []) or []:
        graph.append({"@id": f"kg:{e.get('id')}", "@type": f"kg:{e.get('type')}",
                      "kg:name": e.get("name"),
                      "kg:aliases": [a.get("name") for a in (e.get("aliases") or [])],
                      "kg:anchors": e.get("anchors") or []})
    for i, r in enumerate(g.get("relations", []) or []):
        graph.append({"@id": f"kg:rel{i}", "@type": "kg:Relation",
                      "kg:from": {"@id": f"kg:{r.get('from')}"}, "kg:to": {"@id": f"kg:{r.get('to')}"},
                      "kg:relationType": r.get("type"), "kg:basis": r.get("basis"),
                      "kg:confidence": r.get("confidence"), "kg:evidenceStrength": r.get("evidence_strength"),
                      "kg:conditions": r.get("conditions", ""), "kg:anchors": r.get("anchors") or []})
    dump({"@context": {"kg": "https://example.invalid/kg#"}, "@graph": graph}, path)


def write_mermaid(g, path):
    lines = ["graph LR"]
    for e in g.get("entities", []) or []:
        label = str(e.get("name", "")).replace('"', "'")
        lines.append(f'  {e.get("id")}["{label} ({e.get("type")})"]')
    for r in g.get("relations", []) or []:
        style = "-.->" if r.get("basis") == "inferred" else "-->"
        lines.append(f'  {r.get("from")} {style}|{r.get("type")}| {r.get("to")}')
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")


def write_csvs(g, out):
    ids = {e.get("id"): e for e in g.get("entities", []) or []}
    with open(os.path.join(out, "triples.csv"), "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["subject_id", "subject", "relation", "object_id", "object", "basis",
                    "confidence", "evidence_strength", "conditions", "source_id", "locator", "quote"])
        for r in g.get("relations", []) or []:
            anchors = r.get("anchors") or [{}]
            for a in anchors:
                w.writerow([r.get("from"), (ids.get(r.get("from")) or {}).get("name", ""), r.get("type"),
                            r.get("to"), (ids.get(r.get("to")) or {}).get("name", ""), r.get("basis"),
                            r.get("confidence"), r.get("evidence_strength"), r.get("conditions", ""),
                            a.get("source_id", ""), a.get("locator", ""), a.get("quote", "")])
    with open(os.path.join(out, "nodes.csv"), "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["id", "name", "type", "aliases", "anchor_count", "sources", "conditions", "values"])
        for e in g.get("entities", []) or []:
            w.writerow([e.get("id"), e.get("name"), e.get("type"),
                        ";".join(a.get("name", "") for a in (e.get("aliases") or [])),
                        len(e.get("anchors") or []),
                        ";".join(sorted({a.get("source_id", "") for a in (e.get("anchors") or [])})),
                        e.get("conditions", ""), json.dumps(e.get("values") or [], ensure_ascii=False)])


def write_summary(g, stats, flags, notes, queries, paths, path):
    L = [f"# {g.get('title') or '文献知识图谱'}", "",
         f"主题：{g.get('theme') or ''}", "",
         "## 规模与对账（脚本复算）", "",
         f"- 实体 {stats['entity_count']}（按类型：{stats['entities_by_type']}）",
         f"- 关系 {stats['relation_count']}（按类型：{stats['relations_by_type']}；按 basis：{stats['relations_by_basis']}）",
         f"- 实体锚点覆盖率 {stats['entity_anchor_coverage']}；stated 关系锚点覆盖率 {stats['stated_relation_anchor_coverage']}",
         f"- 孤儿实体 {stats['orphan_count']}；合并候选 {stats['merge_candidate_count']}", "",
         "## 来源覆盖", ""]
    for sid, cov in sorted((stats.get("coverage") or {}).items()):
        L.append(f"- {sid}: 覆盖率 {cov['rate']}，未覆盖标题 {cov['uncovered']}")
    L += ["", "## 关键路径（stated 边）", ""]
    L += [f"- {p}" for p in paths] or ["- 无 stated 路径"]
    L += ["", "## 合并与决策记录", ""]
    for m in g.get("merges", []) or []:
        L.append(f"- 合并入 {m.get('into')}：{m.get('merged_names')}，依据：{m.get('merge_basis')}")
    for d in g.get("merge_decisions", []) or []:
        L.append(f"- 决策 {d.get('pair')}：{d.get('decision')}，{d.get('basis') or d.get('reason') or ''}")
    L += ["", "## 冲突记录（图谱记录，不裁决）", ""]
    for c in g.get("conflicts", []) or []:
        L.append(f"- {c.get('between')}（{c.get('kind')}）：{c.get('note')}")
    L += ["", "## 已执行查询", ""]
    for q in queries:
        L.append(f"- {q['question']} → {q['result']}")
    L += ["", "## 校验", "", f"- FLAGS {len(flags)}；NOTES {len(notes)}（详见 validation_report.md）",
          "", "导出：graph.json / triples.csv / nodes.csv / graph.graphml / graph.jsonld / graph.mmd（Mermaid 文本预览；PNG 需外部渲染器，本包不伪造渲染结果）。"]
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(L) + "\n")


# ----------------------------------------------------------- contract fill
ALIASES = {
    "graph": ["knowledge_graph", "kg", "graph_data", "图谱"],
    "entities": ["nodes", "entity_list", "实体"],
    "relations": ["edges", "triples", "relation_list", "关系"],
    "queries": ["query_results", "executed_queries", "查询"],
    "merges": ["merge_records", "entity_merges", "合并"],
    "conflicts": ["conflict_records", "冲突"],
    "counts": ["statistics", "stats", "graph_statistics", "统计"],
    "coverage": ["source_coverage", "evidence_coverage", "覆盖"],
    "key_paths": ["paths", "key_chains", "关键路径"],
    "sources": ["papers", "source_list", "来源"],
    "summary": ["graph_summary", "overview", "摘要"],
}


def fill_contract(case, canonical):
    contract = []
    if isinstance(case, dict):
        contract = case.get("output_contract") or []
        if isinstance(contract, dict):
            contract = list(contract.keys())
    result = dict(canonical)
    unfilled = []
    for field in contract:
        if not isinstance(field, str):
            continue
        if field in canonical:
            result[field] = canonical[field]; continue
        placed = False
        for canon_key, aliases in ALIASES.items():
            if field in aliases or canon_key == field:
                result[field] = canonical.get(canon_key); placed = True; break
        if placed:
            continue
        toks = [t for t in re.split(r"[_\s]+", field.lower()) if t]
        for canon_key in canonical:
            if any(t in canon_key for t in toks) or any(t in field.lower() for t in re.split(r"[_\s]+", canon_key)):
                result[field] = canonical[canon_key]; placed = True; break
        if not placed:
            result[field] = None
            unfilled.append(field)
    return result, unfilled


# ------------------------------------------------------------------ main
def write_artifacts(g, case, out, queries_spec=None, cause=None):
    os.makedirs(out, exist_ok=True)
    normalize(g)
    queries = execute_queries(g, queries_spec)
    g["queries"] = queries
    flags, notes, stats, candidates = run_checks(g)
    paths = key_paths(g)
    dump(g, os.path.join(out, "graph.json"))
    write_csvs(g, out)
    write_graphml(g, os.path.join(out, "graph.graphml"))
    write_jsonld(g, os.path.join(out, "graph.jsonld"))
    write_mermaid(g, os.path.join(out, "graph.mmd"))
    write_summary(g, stats, flags, notes, queries, paths, os.path.join(out, "graph-summary.md"))
    dump({"flags": flags, "notes": notes, "stats": stats, "merge_candidates": candidates},
         os.path.join(out, "validation_report.json"))
    with open(os.path.join(out, "validation_report.md"), "w", encoding="utf-8") as f:
        f.write(f"# Validation report\n\nFLAGS ({len(flags)}):\n" + "".join(f"- {x}\n" for x in flags)
                + f"\nNOTES ({len(notes)}):\n" + "".join(f"- {x}\n" for x in notes))
    case_id = (case or {}).get("case_id") or g.get("case_id") or "unknown"
    status = "ok" if not flags else "partial"
    if cause:
        status = "partial"
    uncertainties = [f"校验 flag：{x}" for x in flags]
    if cause:
        uncertainties.append(f"兜底原因：{cause}")
    for c in candidates:
        if not c["decided"]:
            uncertainties.append(f"未决合并候选：{c['normalized_name']} -> {c['entities']}")
    canonical = {
        "case_id": case_id, "status": status,
        "graph": g, "knowledge_graph": g,
        "entities": g.get("entities", []), "relations": g.get("relations", []),
        "sources": g.get("sources", []), "merges": g.get("merges", []),
        "merge_decisions": g.get("merge_decisions", []),
        "merge_candidates": candidates, "conflicts": g.get("conflicts", []),
        "queries": queries, "key_paths": paths,
        "counts": stats, "coverage": stats.get("coverage"),
        "summary": {"title": g.get("title"), "theme": g.get("theme"),
                    "entity_count": stats["entity_count"], "relation_count": stats["relation_count"]},
        "evidence": {"validation_flags": flags, "validation_notes": notes,
                     "anchor_scheme": "source_id + locator（JATS 段落 ID/章节/图表）+ 原文短引；不虚构 PDF 页码",
                     "confidence_rule": "stated≥2锚含跨源或图表=0.9/strong；stated≥2锚=0.8/strong；stated单锚=0.7/moderate；stated缺锚=0.3/weak；inferred=0.4/weak（脚本填充均记 change_log）",
                     "query_log": [q["question"] for q in queries]},
        "uncertainties": uncertainties,
        "change_log": g.get("change_log", []),
        "artifacts": ["result.json", "graph.json", "triples.csv", "nodes.csv",
                      "graph.graphml", "graph.jsonld", "graph.mmd",
                      "graph-summary.md", "validation_report.json", "validation_report.md"],
        "validation": {"flags": flags, "notes": notes, "self_check": "PASS" if not flags else "FAIL"},
    }
    result, unfilled = fill_contract(case, canonical)
    if unfilled:
        result["status"] = "partial"
        result["unfilled_contract_fields"] = unfilled
        result["uncertainties"] = uncertainties + [f"契约字段无诚实来源，未填充：{unfilled}"]
    dump(result, os.path.join(out, "result.json"))
    return result, flags, notes, stats


def empty_graph(case, cause):
    return {"title": "", "theme": "", "sources": [], "entities": [], "relations": [],
            "merges": [], "merge_decisions": [], "conflicts": [], "queries": [],
            "change_log": [{"kind": "fallback", "cause": cause}]}


def cmd_init(args):
    case = load_json(args.case, {}) if args.case else {}
    g = empty_graph(case, "provisional init before extraction")
    result, flags, _, _ = write_artifacts(g, case, args.out, cause="provisional: extraction not yet run")
    print(f"INIT: provisional artifact set written to {args.out} (status={result['status']})")
    return 0


def cmd_build(args):
    case = load_json(args.case, {}) if args.case else {}
    try:
        with open(args.graph, encoding="utf-8") as f:
            g = json.load(f)
        if not isinstance(g, dict):
            raise ValueError("graph root is not an object")
    except Exception as e:
        result, flags, _, _ = write_artifacts(empty_graph(case, f"graph unreadable: {e}"), case, args.out,
                                              cause=f"graph.json 不可读：{e}")
        print(f"BUILD FALLBACK: {e}; partial artifact set written")
        return 0
    if args.base:
        base = load_json(args.base)
        if isinstance(base, dict):
            g, changes = apply_base(g, base)
            print(f"BASE MERGE: {len(changes)} change(s) logged")
    spec = load_json(args.queries) if args.queries else None
    if isinstance(spec, dict):
        spec = spec.get("queries")
    result, flags, notes, stats = write_artifacts(g, case, args.out, queries_spec=spec)
    print(f"BUILD: {stats['entity_count']} entities, {stats['relation_count']} relations, "
          f"FLAGS {len(flags)}, NOTES {len(notes)}, status={result['status']}")
    for x in flags:
        print(" FLAG:", x)
    return 0 if result["status"] == "ok" else 1


def cmd_verify(args):
    out = args.out
    checks = []
    result = load_json(os.path.join(out, "result.json"))
    g = load_json(os.path.join(out, "graph.json"))
    if not isinstance(result, dict) or not isinstance(g, dict):
        print("VERIFY FAIL: result.json/graph.json unreadable"); return 1
    checks.append(("case_id present", bool(result.get("case_id"))))
    checks.append(("status present", bool(result.get("status"))))
    flags, notes, stats, _ = run_checks(g)
    checks.append(("graph mechanical checks clean", not flags))
    counts = result.get("counts") or {}
    checks.append(("entity count reconciles", counts.get("entity_count") == stats["entity_count"]))
    checks.append(("relation count reconciles", counts.get("relation_count") == stats["relation_count"]))
    # CSV reconciliation: distinct (subject,relation,object) rows == relations
    try:
        with open(os.path.join(out, "triples.csv"), encoding="utf-8") as f:
            rows = list(csv.DictReader(f))
        triples = {(r["subject_id"], r["relation"], r["object_id"]) for r in rows}
        checks.append(("triples.csv reconciles", len(triples) == stats["relation_count"]))
        with open(os.path.join(out, "nodes.csv"), encoding="utf-8") as f:
            nrows = list(csv.DictReader(f))
        checks.append(("nodes.csv reconciles", len(nrows) == stats["entity_count"]))
    except Exception as e:
        checks.append((f"csv readable ({e})", False))
    try:
        import xml.etree.ElementTree as ET
        ET.parse(os.path.join(out, "graph.graphml"))
        checks.append(("graphml parseable", True))
    except Exception as e:
        checks.append((f"graphml parseable ({e})", False))
    ld = load_json(os.path.join(out, "graph.jsonld"))
    checks.append(("jsonld present", isinstance(ld, dict) and "@graph" in ld))
    queries = result.get("queries") or []
    checks.append((">=3 executed queries", len(queries) >= 3 and all(q.get("result") for q in queries)))
    checks.append(("no unfilled contract fields", not result.get("unfilled_contract_fields")))
    ok = True
    for name, passed in checks:
        print(f"{'PASS' if passed else 'FAIL'}: {name}")
        ok = ok and passed
    if flags:
        for x in flags:
            print(" FLAG:", x)
    print("VERIFY:", "PASS" if ok else "FAIL")
    return 0 if ok else 1


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--init", action="store_true")
    p.add_argument("--build", action="store_true")
    p.add_argument("--verify", action="store_true")
    p.add_argument("--case", default="/input/case.json")
    p.add_argument("--graph", default="/app/work/graph.json")
    p.add_argument("--queries", default=None)
    p.add_argument("--base", default=None)
    p.add_argument("--out", default="/app/output")
    args = p.parse_args()
    try:
        os.makedirs(args.out, exist_ok=True)
        probe = os.path.join(args.out, ".write_probe")
        with open(probe, "w") as f:
            f.write("ok")
        os.remove(probe)
    except Exception as e:
        print(f"OUTPUT UNWRITABLE: {e}"); return 2
    if args.init:
        return cmd_init(args)
    if args.verify:
        return cmd_verify(args)
    return cmd_build(args)


if __name__ == "__main__":
    sys.exit(main())
