#!/usr/bin/env python3
"""v5 truth suite for trend_analysis.py (defect-repair release).

Main truth corpus (2016-2025, corpus grows 20/yr -> 40/yr in 2023):
- 'rising topic' share climbs steadily -> growing/emerging with a
  recomputable data anchor and sentence-level evidence quotes;
  frontier or established_growth by the three-signal rule.
- 'declining topic' share falls -> declining.
- 'weak signal topic' appears in 2 recent records only -> NOT
  emerging, NOT frontier (discrete fluctuation, not a trend).
- 'pseudo trend' counts track corpus growth exactly (share flat)
  -> mature/stable, and the naive raw-growth baseline false-flags
  it (baseline_false_emerging disagreement tabulated).

Defect regressions (each fails on v4):
- hex-encoded PDF text is mined; copyright year wins over the
  first cited year; numbered "7. References" heading mined.
- no-baseline corpus (span <= recent window): stages are
  indeterminate_no_baseline, novelty concentration gated off,
  verify PASS.
- small-n emerging under effective min_recent_support=1 verifies
  (v4 verify recomputed against raw config and failed its own
  output).
- rename false positives blocked (generic head noun "electrolyte"
  + shared authors/venues alone); true rename still surfaces.
- abandoned-topic detection works at small-n support.
- distinct open questions sharing limitation boilerplate do not
  merge into a falsely "repeated" cluster; the same question does.
- declining-stage representative is not a rising-topic paper;
  citations-absent rationale is honest; latest-year tie-break
  picks the higher-velocity record.
- caliber sensitivity reports flips at small-n support.
- new contract aliases fill (frontier/growth_rate/key_findings
  and Chinese equivalents).
- determinism + platform-layout simulation.
"""

import json
import os
import subprocess
import sys
import tempfile
import zlib

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DRV = os.path.join(ROOT, "trend_analysis.py")
PASS, FAIL = [], []


def check(name, cond, detail=""):
    (PASS if cond else FAIL).append(name)
    print(f"{'PASS' if cond else 'FAIL'} {name}"
          + (f" — {detail}" if detail and not cond else ""))


def run(args, cwd=None):
    return subprocess.run([sys.executable, DRV] + args,
                          capture_output=True, text=True, cwd=cwd)


def load(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def build_case(base, name, records, contract=None, extra_files=None):
    inp = os.path.join(base, name)
    os.makedirs(inp)
    case = {"case_id": f"V5-{name}",
            "research_question": "Where is the field heading?",
            "output_contract": contract or [
                "trend_analysis", "topic_evolution",
                "representative_works", "research_gaps",
                "evidence_matrix", "uncertainty",
                "frontier_assessment"]}
    with open(os.path.join(inp, "case.json"), "w") as f:
        json.dump(case, f, ensure_ascii=False)
    with open(os.path.join(inp, "records.json"), "w") as f:
        json.dump({"records": records}, f)
    for fn, content in (extra_files or {}).items():
        mode = "wb" if isinstance(content, bytes) else "w"
        with open(os.path.join(inp, fn), mode) as f:
            f.write(content)
    work = os.path.join(base, name + "-work")
    out = os.path.join(base, name + "-out")
    r = run(["init", "--case", os.path.join(inp, "case.json"),
             "--input-dir", inp, "--work-dir", work,
             "--out-dir", out])
    tables = load(os.path.join(out, "trend_tables.json")) \
        if os.path.exists(os.path.join(out, "trend_tables.json")) \
        else {}
    return inp, out, tables, r


def make_hex_pdf(path, lines):
    def hexs(s):
        return "<" + s.encode("utf-8").hex().upper() + ">"
    content = "BT /F1 12 Tf 72 720 Td "
    for i, ln in enumerate(lines):
        content += f"{hexs(ln)} Tj " + ("0 -20 Td " if i < len(lines) - 1
                                        else "")
    content += "ET"
    stream = zlib.compress(content.encode())
    objs = [b"<< /Type /Catalog /Pages 2 0 R >>",
            b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            b"/Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
            b"<< /Length %d /Filter /FlateDecode >>\nstream\n%s\n"
            b"endstream" % (len(stream), stream),
            b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    pdf = b"%PDF-1.4\n"
    offsets = []
    for i, o in enumerate(objs, 1):
        offsets.append(len(pdf))
        pdf += b"%d 0 obj\n%s\nendobj\n" % (i, o)
    xref = len(pdf)
    pdf += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1)
    for off in offsets:
        pdf += b"%010d 00000 n \n" % off
    pdf += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n" \
           b"%%%%EOF" % (len(objs) + 1, xref)
    with open(path, "wb") as f:
        f.write(pdf)
    return pdf


def main():
    base = tempfile.mkdtemp(prefix="trend-v5-")

    # ---------- A: main truth corpus ----------
    recs = []
    seq = [0]

    def add(year, terms, cit=10, venue="V1", authors=("A1",),
            text=""):
        seq[0] += 1
        recs.append({"id": f"A{seq[0]:03d}", "year": year,
                     "terms": terms, "citations": cit,
                     "venue": venue, "authors": list(authors),
                     "title": f"Study {seq[0]} on {terms[0]}",
                     "anchor": "v5:fixture",
                     "quote": f"Study {seq[0]} on {terms[0]} ({year})",
                     "text": text})

    rising_text = ("The rising topic shows clear gains on the "
                   "benchmark suite. Rising topic methods now "
                   "outperform prior baselines.")
    for year in range(2016, 2026):
        n_corpus = 20 if year < 2023 else 40
        n_rising = {2016: 1, 2017: 1, 2018: 2, 2019: 2, 2020: 3,
                    2021: 3, 2022: 4, 2023: 8, 2024: 10,
                    2025: 12}[year]
        n_declining = {2016: 6, 2017: 6, 2018: 5, 2019: 5, 2020: 4,
                       2021: 3, 2022: 3, 2023: 3, 2024: 2,
                       2025: 2}[year]
        n_pseudo = 2 if year < 2023 else 4  # exactly 10% share
        n_weak = 1 if year in (2024, 2025) else 0
        planted = n_rising + n_declining + n_pseudo + n_weak
        for _ in range(n_rising):
            add(year, ["rising topic"], cit=50, text=rising_text)
        for _ in range(n_declining):
            add(year, ["declining topic"], cit=30)
        for _ in range(n_pseudo):
            add(year, ["pseudo trend"], cit=20)
        for _ in range(n_weak):
            add(year, ["weak signal topic"], cit=5)
        for _ in range(n_corpus - planted):
            add(year, ["background theme"], cit=8)
    inp, out, tables, r = build_case(base, "main", recs)
    check("A init exit 0", r.returncode == 0, r.stderr[-300:])
    terms = {t["term"]: t for t in tables.get("terms", [])}
    check("A rising staged growing/emerging",
          terms.get("rising topic", {}).get("stage")
          in ("growing", "emerging"),
          str(terms.get("rising topic", {}).get("stage")))
    check("A declining staged declining",
          terms.get("declining topic", {}).get("stage") == "declining",
          str(terms.get("declining topic", {}).get("stage")))
    check("A weak signal NOT emerging",
          terms.get("weak signal topic", {}).get("stage")
          != "emerging",
          str(terms.get("weak signal topic", {}).get("stage")))
    check("A pseudo trend share-flat staged mature/stable",
          terms.get("pseudo trend", {}).get("stage")
          == "mature/stable",
          str(terms.get("pseudo trend", {}).get("stage")))
    dis = tables.get("baseline_comparison", {}).get("disagreements", [])
    check("A pseudo trend baseline false-emerging tabulated",
          any(d["term"] == "pseudo trend"
              and d["kind"] == "baseline_false_emerging"
              for d in dis), str(dis))
    fa = {row["term"]: row for row in
          tables.get("frontier_assessment", {}).get("rows", [])}
    check("A weak signal NOT frontier",
          fa.get("weak signal topic", {}).get("verdict") != "frontier",
          str(fa.get("weak signal topic", {}).get("verdict")))
    check("A rising frontier or established_growth",
          fa.get("rising topic", {}).get("verdict")
          in ("frontier", "established_growth"),
          str(fa.get("rising topic", {}).get("verdict")))
    claims = tables.get("claims", [])
    sc = [c for c in claims if c["type"] == "topic_stage"
          and "rising topic" in c["statement"]]
    check("A rising claim data anchor sums to term total",
          bool(sc) and sum(sc[0]["data_anchor"]["counts"])
          == terms["rising topic"]["total"])
    check("A rising claim quotes a verbatim text sentence",
          bool(sc) and any(
              q.get("quote_source") == "record_text_sentence"
              and "rising topic" in q["quote"].lower()
              for q in sc[0]["evidence_quotes"]),
          str(sc[0]["evidence_quotes"] if sc else None))
    fc = {f["term"]: f for f in tables.get("forecasts", {})
          .get("terms", [])}
    rf = fc.get("rising topic", {})
    check("A rising forecast graded with invalidation conditions",
          rf.get("grade") in ("data_supported_extrapolation",
                              "qualitative_scenario")
          and (not rf.get("predictions")
               or bool(rf.get("invalidation_conditions"))),
          str(rf.get("grade")))
    rv = run(["verify", "--case", os.path.join(inp, "case.json"),
              "--out-dir", out])
    check("A verify PASS", rv.returncode == 0, rv.stdout[-400:])
    # determinism
    out2 = os.path.join(base, "main-out2")
    work2 = os.path.join(base, "main-work2")
    run(["init", "--case", os.path.join(inp, "case.json"),
         "--input-dir", inp, "--work-dir", work2, "--out-dir", out2])
    same = all(open(os.path.join(out, n), "rb").read()
               == open(os.path.join(out2, n), "rb").read()
               for n in ("result.json", "trend_tables.json",
                         "trend_report.md", "claims.json",
                         "evidence_matrix.json"))
    check("A determinism byte-identical", same)

    # ---------- B1: hex PDF + copyright year + numbered refs ----------
    pdf = make_hex_pdf(os.path.join(base, "paper.pdf"), [
        "Hex encoded paper on widget calibration",
        "Copyright 2023 Widget Press",
        "Prior work (Smith, 2015) left calibration unresolved.",
        "A limitation is that calibration drift under load "
        "remains unclear.",
        "7. References",
        "Smith J. (2015). Early widget calibration. J Widgets."])
    inp, out, tables, r = build_case(base, "hexpdf", [], extra_files={
        "paper.pdf": pdf})
    mining = load(os.path.join(base, "hexpdf-work", "mining.json"))
    mined = load(os.path.join(base, "hexpdf-work", "records.json"))[
        "records"]
    paper = [x for x in mined
             if "Hex encoded paper" in (x.get("title") or "")]
    check("B1 hex PDF paper record mined", bool(paper),
          str([x.get("title") for x in mined]))
    check("B1 copyright year 2023 wins over cited 2015",
          bool(paper) and paper[0]["year"] == 2023,
          str(paper[0]["year"] if paper else None))
    check("B1 numbered references heading mined",
          any(x.get("year") == 2015 for x in mined),
          str([(x.get("id"), x.get("year")) for x in mined]))
    check("B1 open question mined from hex PDF limitation",
          any("calibration drift" in q["quotes"][0]["quote"]
              for q in mining["open_questions"]),
          str(mining["open_questions"]))

    # ---------- B2: no-baseline corpus ----------
    recs = [{"id": f"N{i}", "year": y, "terms": ts, "citations": 5,
             "venue": "V", "authors": ["A"], "title": f"NB {i}",
             "anchor": "v5:nb", "quote": f"NB {i} ({y})", "text": ""}
            for i, (y, ts) in enumerate([
                (2023, ["alpha topic"]), (2023, ["alpha topic"]),
                (2024, ["alpha topic", "beta topic"]),
                (2024, ["beta topic"]), (2025, ["alpha topic"]),
                (2025, ["beta topic"]), (2025, ["alpha topic"]),
                (2025, ["gamma topic"])])]
    inp, out, tables, r = build_case(base, "nobase", recs)
    stages = {t["term"]: t["stage"] for t in tables.get("terms", [])}
    check("B2 all stages indeterminate_no_baseline",
          bool(stages) and all(
              s == "indeterminate_no_baseline"
              for s in stages.values()), str(stages))
    fa = {row["term"]: row for row in
          tables.get("frontier_assessment", {}).get("rows", [])}
    check("B2 novelty concentration gated off (no frontier)",
          all(row["verdict"] != "frontier" for row in fa.values())
          and fa.get("alpha topic", {}).get("novelty_signal")
          is False, str(fa.get("alpha topic")))
    sc = [c for c in tables.get("claims", [])
          if c["type"] == "topic_stage"]
    check("B2 claim states cannot-be-staged",
          bool(sc) and all("cannot be staged" in c["statement"]
                           for c in sc))
    rv = run(["verify", "--case", os.path.join(inp, "case.json"),
              "--out-dir", out])
    check("B2 verify PASS", rv.returncode == 0, rv.stdout[-400:])

    # ---------- B3: small-n emerging verify consistency ----------
    recs = []
    for i in range(7):
        recs.append({"id": f"S{i}", "year": 2019 + i % 4,
                     "terms": ["background"], "citations": 3,
                     "venue": "V", "authors": ["A"],
                     "title": f"BG {i}", "anchor": "v5:s",
                     "quote": f"BG {i}", "text": ""})
    recs += [
        {"id": "S7", "year": 2024, "terms": ["new topic"],
         "citations": 9, "venue": "V", "authors": ["A"],
         "title": "New 1", "anchor": "v5:s", "quote": "New 1",
         "text": ""},
        {"id": "S8", "year": 2025, "terms": ["new topic"],
         "citations": 9, "venue": "V", "authors": ["A"],
         "title": "New 2", "anchor": "v5:s", "quote": "New 2",
         "text": ""},
        {"id": "S9", "year": 2025, "terms": ["background"],
         "citations": 3, "venue": "V", "authors": ["A"],
         "title": "BG 9", "anchor": "v5:s", "quote": "BG 9",
         "text": ""}]
    inp, out, tables, r = build_case(base, "smallnemerge", recs)
    terms = {t["term"]: t for t in tables.get("terms", [])}
    check("B3 small-n new topic staged emerging (effective "
          "min_recent=1)",
          terms.get("new topic", {}).get("stage") == "emerging",
          str(terms.get("new topic", {}).get("stage")))
    check("B3 config_used echoes effective min_recent_support=1",
          tables.get("config_used", {})
          .get("min_recent_support") == 1,
          str(tables.get("config_used")))
    rv = run(["verify", "--case", os.path.join(inp, "case.json"),
              "--out-dir", out])
    check("B3 verify PASS (v4 failed its own stage recompute)",
          rv.returncode == 0, rv.stdout[-400:])

    # ---------- B4: rename false positives blocked, true fires ---
    recs = []
    def add4(rid, year, terms, venue, authors):
        recs.append({"id": rid, "year": year, "terms": terms,
                     "citations": 10, "venue": venue,
                     "authors": authors, "title": f"{rid} study",
                     "anchor": "v5:r", "quote": f"{rid} study",
                     "text": ""})
    add4("R1", 2017, ["liquid electrolyte", "interface coating"],
         "JPS", ["A One"])
    add4("R2", 2018, ["garnet electrolyte", "interface coating"],
         "SSI", ["B Two"])
    add4("R3", 2019, ["liquid electrolyte", "additives"], "JES",
         ["A One"])
    add4("R4", 2020, ["garnet electrolyte", "sintering"], "SSI",
         ["B Two"])
    add4("R5", 2021, ["interface coating", "liquid electrolyte"],
         "ACS", ["C Three"])
    add4("R6", 2022, ["sulfide electrolyte", "interface coating"],
         "NatE", ["D Four"])
    add4("R7", 2023, ["LLZO electrolyte", "sintering"], "SSI",
         ["B Two"])
    add4("R8", 2024, ["sulfide electrolyte", "manufacturing"],
         "NatE", ["D Four"])
    add4("R9", 2025, ["sulfide electrolyte", "pouch cell"], "Joule",
         ["E Five"])
    add4("R10", 2025, ["halide electrolyte", "sulfide electrolyte"],
         "Joule", ["F Six"])
    for i, y in enumerate([2018, 2019, 2020, 2021]):
        add4(f"O{i}", y, ["old method name", "widget task"],
             "J Widgets", ["Smith A"])
    for i, y in enumerate([2022, 2023, 2024, 2025]):
        add4(f"W{i}", y, ["new method name", "widget task"],
             "J Widgets", ["Smith A"])
    inp, out, tables, r = build_case(base, "rename", recs)
    pairs = {(x["early_term"], x["late_term"])
             for x in tables.get("rename_candidates", [])}
    check("B4 generic-head-noun rename false positives blocked",
          ("garnet electrolyte", "sulfide electrolyte") not in pairs
          and ("liquid electrolyte", "sulfide electrolyte")
          not in pairs
          and ("interface coating", "sulfide electrolyte")
          not in pairs, str(pairs))
    check("B4 true rename still surfaces",
          ("old method name", "new method name") in pairs,
          str(pairs))

    # ---------- B5: abandoned at small-n support ----------
    recs = [{"id": f"D{i}", "year": y, "terms": ts, "citations": 4,
             "venue": "V", "authors": ["A"], "title": f"D {i}",
             "anchor": "v5:d", "quote": f"D {i}", "text": ""}
            for i, (y, ts) in enumerate([
                (2018, ["faded topic"]), (2019, ["faded topic"]),
                (2020, ["faded topic"]), (2021, ["live topic"]),
                (2022, ["live topic"]), (2023, ["live topic"]),
                (2024, ["live topic"]), (2025, ["live topic"]),
                (2025, ["live topic"]), (2024, ["live topic"])])]
    inp, out, tables, r = build_case(base, "abandoned", recs)
    ab = {a["term"] for a in
          tables.get("gap_candidates", {}).get("abandoned_topics", [])}
    check("B5 abandoned topic detected at small-n support",
          "faded topic" in ab, str(ab))

    # ---------- B6: open-question clustering ----------
    recs = [
        {"id": "Q1", "year": 2022, "terms": ["t"], "citations": 1,
         "venue": "V", "authors": ["A"], "title": "Q1",
         "anchor": "v5:q", "quote": "Q1",
         "text": "A limitation is that degradation under stack "
                 "pressure remains poorly understood."},
        {"id": "Q2", "year": 2023, "terms": ["t"], "citations": 1,
         "venue": "V", "authors": ["A"], "title": "Q2",
         "anchor": "v5:q", "quote": "Q2",
         "text": "A limitation is that long-term stability under "
                 "high voltage remains unclear."},
        {"id": "Q3", "year": 2024, "terms": ["t"], "citations": 1,
         "venue": "V", "authors": ["A"], "title": "Q3",
         "anchor": "v5:q", "quote": "Q3",
         "text": "Moisture sensitivity remains a limitation for "
                 "scale-up."},
        {"id": "Q4", "year": 2025, "terms": ["t"], "citations": 1,
         "venue": "V", "authors": ["A"], "title": "Q4",
         "anchor": "v5:q", "quote": "Q4",
         "text": "Whether moisture sensitivity can be solved at "
                 "manufacturing scale remains unclear."}]
    inp, out, tables, r = build_case(base, "openq", recs)
    oqs = tables.get("open_questions", [])
    rep = [q for q in oqs if q["repeated"]]
    check("B6 distinct questions do not merge on boilerplate",
          len(rep) == 1
          and set(rep[0]["raised_by_records"]) == {"Q3", "Q4"},
          str([(q["raised_by_records"], q["repeated"])
               for q in oqs]))

    # ---------- B7: representatives ----------
    recs = []
    def add7(rid, year, terms, cit):
        recs.append({"id": rid, "year": year, "terms": terms,
                     "citations": cit, "venue": "V",
                     "authors": ["A"], "title": f"{rid} study",
                     "anchor": "v5:rep", "quote": f"{rid} study",
                     "text": ""})
    add7("D1", 2018, ["declining topic"], 200)
    add7("D2", 2019, ["declining topic"], 80)
    add7("D3", 2021, ["declining topic"], 70)
    add7("G1", 2022, ["growing topic", "declining topic"], 5)
    add7("G2", 2024, ["growing topic"], 500)
    add7("G3", 2025, ["growing topic"], 10)
    add7("G4", 2025, ["growing topic"], 200)
    # background share roughly flat (growing by a hair) so the
    # declining stage contains only the declining topic
    for i, y in enumerate([2018, 2018, 2019, 2019, 2020, 2021,
                           2022, 2023, 2023, 2024, 2024, 2025, 2025]):
        add7(f"B{i}", y, ["background"], 5)
    inp, out, tables, r = build_case(base, "reps", recs)
    reps = tables.get("representatives", {})
    dec = reps.get("declining", {}).get("representatives", [])
    latest_dec = [p for p in dec
                  if "declining line" in p["rationale"]]
    check("B7 declining latest is pure declining work, not the "
          "rising-topic paper",
          bool(latest_dec) and latest_dec[0]["id"] == "D3",
          str(dec))
    gro = reps.get("growing", {}).get("representatives", [])
    latest_gro = [p for p in gro
                  if "most recent" in p["rationale"]]
    check("B7 latest-year tie-break picks higher velocity",
          bool(latest_gro) and latest_gro[0]["id"] == "G4",
          str(gro))
    recs0 = [dict(x, citations=0) for x in recs]
    inp, out, tables0, r = build_case(base, "reps0", recs0)
    rats = [p["rationale"] for blk in
            tables0.get("representatives", {}).values()
            for p in blk["representatives"]]
    check("B7 citations-absent rationale is honest",
          any("citation counts absent" in x for x in rats)
          and not any(x == "highest citation velocity in stage"
                      for x in rats), str(rats))

    # ---------- B8: caliber sensitivity at small-n support -----
    recs = []
    for i, y in enumerate([2019, 2020, 2021, 2022, 2022, 2022]):
        recs.append({"id": f"C{i}", "year": y,
                     "terms": ["flip topic"] if y == 2022
                     else ["background"],
                     "citations": 5, "venue": "V", "authors": ["A"],
                     "title": f"C {i}", "anchor": "v5:c",
                     "quote": f"C {i}", "text": "",
                     "date_type": "online" if y == 2022 else ""})
    for i, y in enumerate([2023, 2024, 2025, 2025]):
        recs.append({"id": f"C{6 + i}", "year": y,
                     "terms": ["flip topic"] if i < 2
                     else ["background"],
                     "citations": 5, "venue": "V", "authors": ["A"],
                     "title": f"C {6 + i}", "anchor": "v5:c",
                     "quote": f"C {6 + i}", "text": ""})
    inp, out, tables, r = build_case(base, "caliber", recs)
    cs = tables.get("caliber_sensitivity", {})
    check("B8 caliber flip reported at small-n support",
          cs.get("computable") and any(
              f["term"] == "flip topic"
              and f["stage_shifted"] == "emerging"
              for f in cs.get("stage_flips", [])), str(cs))

    # ---------- B9: contract aliases ----------
    inp, out, tables, r = build_case(
        base, "aliases", recs,
        contract=["frontier", "growth_rate", "key_findings",
                  "前沿主题", "增长率", "主要发现"])
    result = load(os.path.join(out, "result.json"))
    check("B9 new contract aliases all fill",
          result.get("unfilled_contract_fields") == [],
          str(result.get("unfilled_contract_fields")))

    # ---------- B10: platform layout ----------
    skill_dir = os.path.join(base, "weekly-skill")
    os.makedirs(skill_dir)
    for name in os.listdir(ROOT):
        if name.endswith(".py"):
            with open(os.path.join(ROOT, name), "rb") as fsrc, \
                    open(os.path.join(skill_dir, name), "wb") as fdst:
                fdst.write(fsrc.read())
    pout = os.path.join(base, "plat-out")
    pwork = os.path.join(base, "plat-work")
    r1 = subprocess.run(
        [sys.executable,
         os.path.join(skill_dir, "trend_analysis.py"), "init",
         "--case", os.path.join(inp, "case.json"),
         "--input-dir", inp, "--work-dir", pwork,
         "--out-dir", pout], capture_output=True, text=True, cwd="/")
    r2 = subprocess.run(
        [sys.executable,
         os.path.join(skill_dir, "trend_analysis.py"), "verify",
         "--case", os.path.join(inp, "case.json"),
         "--out-dir", pout], capture_output=True, text=True, cwd="/")
    check("B10 platform-layout init+verify PASS",
          r1.returncode == 0 and r2.returncode == 0,
          (r1.stdout + r2.stdout)[-300:])

    print(f"\n{len(PASS)}/{len(PASS) + len(FAIL)} passed")
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
