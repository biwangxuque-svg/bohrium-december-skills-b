#!/usr/bin/env python3
"""v4 truth suite for trend_analysis.py (quality blocks).

Planted ground truth (corpus A, 2016-2025, corpus grows 30/yr ->
60/yr in 2023):
- 'frontier topic': born 2022, recent-concentrated, high citation
  velocity -> frontier verdict (growth + novelty + citation).
- 'steady grower': old topic, confirmed growth, low velocity, not
  recent-concentrated -> established_growth, NOT frontier.
- 'watch topic': weak/unconfirmed growth but high velocity ->
  watch, NOT frontier.
- 'count mirage': raw counts double exactly with the corpus
  (share flat) -> naive raw-growth baseline calls it emerging,
  skill must not; a baseline_false_emerging disagreement with a
  corpus-growth/CI reason must exist.
- merge pair 'alpha method'/'beta method': separate co-terms
  early, co-occurring with shared co-terms late -> merge
  candidate with co-occurrence growth.
- split 'umbrella topic': early co-terms {u1,u2}, late co-terms
  form two clusters {v1,v2}/{w1,w2} -> split candidate.
- driver 'shifting topic': rate jump at 2022 with a new venue
  entering -> driver candidate naming the venue correlate.
- backtest: 10 yearly points -> computable, PI coverage
  recomputes from rows.
- source composition: a second input file contributing only
  2024-2025 records -> coverage-break candidate.
Corpus B (shrinking corpus 40/yr -> 16/yr):
- 'quiet riser': flat raw counts, share 5% -> 12.5% -> skill
  emerging, naive baseline misses it ->
  baseline_missed_emerging disagreement.
Also: lazy-agent init path produces all v4 blocks + claims;
Chinese v4 contract fields fill; verify PASS; determinism.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DRIVER = os.path.join(ROOT, "trend_analysis.py")
PASS = []
FAIL = []


def check(name, cond, detail=""):
    (PASS if cond else FAIL).append(name)
    print(f"{'PASS' if cond else 'FAIL'} {name}"
          + (f" — {detail}" if detail and not cond else ""))


def run(args, cwd=None):
    return subprocess.run([sys.executable, DRIVER] + args,
                          capture_output=True, text=True, cwd=cwd)


def load(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def build_corpus_a(base):
    inp = os.path.join(base, "input")
    os.makedirs(inp)
    recs, late_recs = [], []
    seq = [0]

    def add(year, terms, cit=3, venue="VenueA", authors=None, late=False):
        seq[0] += 1
        r = {"id": f"A{seq[0]:04d}", "year": year,
             "title": f"Study {seq[0]} on {' and '.join(terms)}",
             "terms": terms, "citations": cit, "venue": venue,
             "authors": authors or [f"Auth{seq[0] % 11}"]}
        (late_recs if late else recs).append(r)
        return r["id"]

    totals = {y: 30 for y in range(2016, 2023)}
    totals.update({2023: 60, 2024: 60, 2025: 60})
    used = {y: 0 for y in totals}

    def plant(year, terms, n, **kw):
        for _ in range(n):
            add(year, terms, **kw)
        used[year] += n

    # frontier topic: 2022:1, 2023:4, 2024:6, 2025:8, high citations
    plant(2022, ["frontier topic"], 1, cit=40)
    plant(2023, ["frontier topic"], 4, cit=60)
    plant(2024, ["frontier topic"], 6, cit=60)
    plant(2025, ["frontier topic"], 8, cit=60)
    # steady grower: old, growing, low citations
    for y, n in zip(range(2016, 2026), [1, 1, 2, 2, 3, 3, 4, 6, 7, 8]):
        plant(y, ["steady grower"], n, cit=2)
    # watch topic: share flat/falling (growth unconfirmed) but
    # high citations -> citation signal only -> watch
    plant(2022, ["watch topic"], 2, cit=80)
    plant(2023, ["watch topic"], 2, cit=80)
    plant(2024, ["watch topic"], 1, cit=80)
    plant(2025, ["watch topic"], 1, cit=80)
    # count mirage: share flat at 10%, counts double with corpus
    for y in range(2016, 2023):
        plant(y, ["count mirage"], 3)
    for y in (2023, 2024, 2025):
        plant(y, ["count mirage"], 6)
    # merge pair: early separate, late together + shared co-terms
    for y in range(2016, 2021):
        plant(y, ["alpha method", "a1 term", "a2 term"], 2)
        plant(y, ["beta method", "b1 term", "b2 term"], 2)
    for y in range(2021, 2026):
        plant(y, ["alpha method", "beta method", "shared x",
                  "shared y"], 2)
    # split: umbrella early {u1,u2}; late {v1,v2} / {w1,w2}
    for y in range(2016, 2021):
        plant(y, ["umbrella topic", "u1 term", "u2 term"], 3)
    for y in range(2021, 2026):
        plant(y, ["umbrella topic", "v1 term", "v2 term"], 2)
        plant(y, ["umbrella topic", "w1 term", "w2 term"], 2)
    # driver: shifting topic jumps 2022, venue changes
    for y in range(2016, 2022):
        plant(y, ["shifting topic"], 1, venue="OldVenue",
              authors=["OldAuth"])
    for y in range(2022, 2026):
        plant(y, ["shifting topic"], 5, venue="NewVenue",
              authors=["NewAuth"])
    # filler to reach year totals; 2024-2025 filler goes to the
    # second source file (coverage-break plant)
    for y, tot in sorted(totals.items()):
        n = tot - used[y]
        if y >= 2024:
            for _ in range(n):
                add(y, ["background"], late=True)
        else:
            plant(y, ["background"], n)
    case = {"case_id": "v4-case-a",
            "research_question": "Where is the frontier heading?",
            "output_contract": ["frontier_assessment",
                                "evolution_chains",
                                "baseline_comparison",
                                "forecast_backtest",
                                "driver_candidates",
                                "source_composition",
                                "前沿判定", "演化链", "基线对照",
                                "预测回测", "演化动因", "来源构成",
                                "journal_submission_id"]}
    with open(os.path.join(inp, "case.json"), "w") as f:
        json.dump(case, f)
    with open(os.path.join(inp, "records.json"), "w") as f:
        json.dump(recs, f)
    with open(os.path.join(inp, "records-late.json"), "w") as f:
        json.dump(late_recs, f)
    return inp


def build_corpus_b(base):
    inp = os.path.join(base, "input")
    os.makedirs(inp)
    recs = []
    seq = [0]

    def add(year, terms):
        seq[0] += 1
        recs.append({"id": f"B{seq[0]:04d}", "year": year,
                     "title": f"Study {seq[0]} on {' and '.join(terms)}",
                     "terms": terms, "citations": 3,
                     "venue": "VenueB",
                     "authors": [f"Auth{seq[0] % 7}"]})

    # shrinking corpus: 2018-2022: 40/yr, 2023-2025: 16/yr
    for y in range(2018, 2023):
        for _ in range(2):
            add(y, ["quiet riser"])
        for _ in range(38):
            add(y, ["background"])
    for y in (2023, 2024, 2025):
        for _ in range(2):
            add(y, ["quiet riser"])
        for _ in range(14):
            add(y, ["background"])
    case = {"case_id": "v4-case-b",
            "research_question": "What is rising quietly?",
            "output_contract": ["baseline_comparison",
                                "frontier_assessment"]}
    with open(os.path.join(inp, "case.json"), "w") as f:
        json.dump(case, f)
    with open(os.path.join(inp, "records.json"), "w") as f:
        json.dump(recs, f)
    return inp


def run_init(base, inp):
    work = os.path.join(base, "work")
    out = os.path.join(base, "out")
    os.makedirs(work, exist_ok=True)
    os.makedirs(out, exist_ok=True)
    r = run(["init", "--case", os.path.join(inp, "case.json"),
             "--input-dir", inp, "--work-dir", work, "--out-dir", out])
    return r, out


def main():
    base = tempfile.mkdtemp(prefix="trend-v4-")
    try:
        # ---- corpus A
        inp = build_corpus_a(os.path.join(base, "a"))
        r, out = run_init(os.path.join(base, "a"), inp)
        check("A init exit 0", r.returncode == 0, r.stderr[-500:])
        tables = load(os.path.join(out, "trend_tables.json"))
        claims = load(os.path.join(out, "claims.json"))
        result = load(os.path.join(out, "result.json"))

        fa = {row["term"]: row
              for row in tables["frontier_assessment"]["rows"]}
        check("A frontier topic is frontier",
              fa.get("frontier topic", {}).get("verdict") == "frontier",
              str(fa.get("frontier topic")))
        check("A steady grower is established_growth",
              fa.get("steady grower", {}).get("verdict")
              == "established_growth",
              str(fa.get("steady grower")))
        check("A watch topic is watch",
              fa.get("watch topic", {}).get("verdict") == "watch",
              str(fa.get("watch topic")))
        check("A count mirage not frontier",
              fa.get("count mirage", {}).get("verdict") != "frontier")

        bc = tables["baseline_comparison"]
        false_em = [d for d in bc["disagreements"]
                    if d["kind"] == "baseline_false_emerging"]
        check("A baseline false-emerging catches count mirage",
              any(d["term"] == "count mirage" for d in false_em),
              str(bc["disagreements"]))
        mirage = next((d for d in false_em
                       if d["term"] == "count mirage"), {})
        check("A mirage reason cites CI or corpus growth",
              any("CI" in x or "corpus" in x
                  for x in mirage.get("reasons", [])),
              str(mirage))

        ec = tables["evolution_chains"]
        check("A merge candidate alpha+beta",
              any(set(m["terms"]) == {"alpha method", "beta method"}
                  and m["cooccurrence_late"] > m["cooccurrence_early"]
                  for m in ec["merge_candidates"]),
              str(ec["merge_candidates"]))
        check("A split candidate umbrella",
              any(s["term"] == "umbrella topic"
                  and len(s["late_clusters"]) >= 2
                  for s in ec["split_candidates"]),
              str(ec["split_candidates"]))

        dc = {d["term"]: d for d in tables["driver_candidates"]}
        check("A driver candidate shifting topic @2022 with venue",
              dc.get("shifting topic", {}).get("change_year") == 2022
              and any("NewVenue" in c for c in
                      dc["shifting topic"]["observable_correlates"]),
              str(dc.get("shifting topic")))

        fb = tables["forecast_backtest"]
        rows_bt = fb.get("corpus", []) + fb.get("terms", [])
        cov = (round(sum(1 for x in rows_bt if x["within_pi"])
                     / len(rows_bt), 4) if rows_bt else None)
        check("A backtest computable + coverage recomputes",
              fb.get("computable") is True and cov == fb["pi_coverage"]
              and len(fb.get("corpus", [])) == 2,
              str({k: fb.get(k) for k in
                   ("computable", "pi_coverage")}))

        sc = tables["source_composition"]
        check("A coverage break candidate for late source",
              any("records-late" in b["source"]
                  for b in sc["coverage_break_candidates"]),
              str(sc["coverage_break_candidates"]))

        fc = tables["forecasts"]
        check("A forecasts carry invalidation conditions",
              bool((fc.get("corpus") or {}).get(
                  "invalidation_conditions"))
              and all(tf.get("invalidation_conditions")
                      for tf in fc.get("terms", [])
                      if tf.get("predictions")))

        types = {c["type"] for c in claims}
        check("A v4 claim types present",
              {"frontier_verdict", "evolution_chain",
               "evolution_driver", "baseline_disagreement",
               "forecast_backtest"} <= types, str(sorted(types)))

        cn = ["前沿判定", "演化链", "基线对照", "预测回测",
              "演化动因", "来源构成"]
        check("A Chinese v4 contract fields filled",
              all(result.get(f) is not None for f in cn),
              str([f for f in cn if result.get(f) is None]))
        check("A unfillable field honest null",
              result.get("journal_submission_id") is None
              and "journal_submission_id"
              in result.get("unfilled_contract_fields", []))

        rv = run(["verify", "--case",
                  os.path.join(inp, "case.json"), "--out-dir", out])
        check("A verify PASS", rv.returncode == 0
              and "SELF_CHECK: PASS" in rv.stdout, rv.stdout[-800:])

        # determinism: second init byte-identical tables
        out2 = os.path.join(base, "a", "out2")
        work2 = os.path.join(base, "a", "work2")
        os.makedirs(out2)
        os.makedirs(work2)
        run(["init", "--case", os.path.join(inp, "case.json"),
             "--input-dir", inp, "--work-dir", work2,
             "--out-dir", out2])
        same = all(open(os.path.join(out, f), "rb").read()
                   == open(os.path.join(out2, f), "rb").read()
                   for f in ("trend_tables.json", "claims.json",
                             "result.json"))
        check("A determinism byte-identical", same)

        # ---- corpus B
        inp_b = build_corpus_b(os.path.join(base, "b"))
        rb, out_b = run_init(os.path.join(base, "b"), inp_b)
        check("B init exit 0", rb.returncode == 0, rb.stderr[-500:])
        tables_b = load(os.path.join(out_b, "trend_tables.json"))
        missed = [d for d in
                  tables_b["baseline_comparison"]["disagreements"]
                  if d["kind"] == "baseline_missed_emerging"]
        check("B baseline missed-emerging catches quiet riser",
              any(d["term"] == "quiet riser" for d in missed),
              str(tables_b["baseline_comparison"]["disagreements"]))
        qr = next((t for t in tables_b["terms"]
                   if t["term"] == "quiet riser"), {})
        check("B quiet riser staged emerging by skill",
              qr.get("stage") == "emerging", str(qr.get("stage")))
        rvb = run(["verify", "--case",
                   os.path.join(inp_b, "case.json"), "--out-dir", out_b])
        check("B verify PASS", rvb.returncode == 0
              and "SELF_CHECK: PASS" in rvb.stdout, rvb.stdout[-800:])
    finally:
        shutil.rmtree(base, ignore_errors=True)
    print(f"\n{len(PASS)}/{len(PASS) + len(FAIL)} passed")
    if FAIL:
        print("FAILURES:", FAIL)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
