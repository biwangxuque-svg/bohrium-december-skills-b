#!/usr/bin/env python3
"""v3 truth suite for trend_analysis.py.

Planted ground truth:
- 'rising topic' grows 2018-2025 (share 2% -> ~30%): must stage
  emerging/growing with a data anchor whose counts recompute.
- 'fading topic' declines: must stage declining and carry named
  counter-records (its recent stragglers).
- 'cooling topic' rises to 2022 then falls: hotspot migration must
  read rose_then_cooling and a cooling claim must exist.
- rename pair 'old method name' (2018-2021) -> 'new method name'
  (2022-2025) sharing a co-term: rename candidate must surface;
  after a config alias merge the merged line must not read as a
  fabricated birth+death.
- Materials arrive mixed: CSV export, BibTeX, markdown reference
  list + protocol lines, and a minimal text-layer PDF. init must
  mine all of them; a .docx placeholder must be reported unmined
  with a repair action.
- Chinese contract fields must fill (v2 tokenization failed CJK).
- Small-n case (10 records): descriptive mode, complete timeline
  with roles, graded forecasts (scenario/indeterminable, never
  numeric), verify PASS.
- Open questions: limitation sentences repeated across records
  become candidates; completing exclusion evidence via overrides
  upgrades to a supported gap claim; partial evidence does not.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import zlib

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DRIVER = os.path.join(ROOT, "trend_analysis.py")
PASS = []
FAIL = []


def check(name, cond, detail=""):
    (PASS if cond else FAIL).append(name)
    print(f"{'PASS' if cond else 'FAIL'} {name}"
          + (f" — {detail}" if detail and not cond else ""))


def run(args, cwd=None):
    r = subprocess.run([sys.executable, DRIVER] + args,
                       capture_output=True, text=True, cwd=cwd)
    return r


def load(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def make_pdf(path, lines):
    content = "BT /F1 12 Tf 72 720 Td "
    for ln in lines:
        esc = ln.replace("\\", "\\\\").replace("(", "\\(") \
                .replace(")", "\\)")
        content += f"({esc}) Tj 0 -16 Td "
    content += "ET"
    stream = zlib.compress(content.encode("latin-1"))
    objs = []
    objs.append(b"<< /Type /Catalog /Pages 2 0 R >>")
    objs.append(b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>")
    objs.append(b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
                b"/Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>")
    objs.append(b"<< /Length " + str(len(stream)).encode()
                + b" /Filter /FlateDecode >>\nstream\n" + stream
                + b"\nendstream")
    objs.append(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for i, body in enumerate(objs, 1):
        offsets.append(len(out))
        out += f"{i} 0 obj\n".encode() + body + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objs) + 1}\n".encode()
    out += b"0000000000 65535 f \n"
    for off in offsets:
        out += f"{off:010d} 00000 n \n".encode()
    out += (f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\n"
            f"startxref\n{xref}\n%%EOF\n").encode()
    with open(path, "wb") as f:
        f.write(bytes(out))


def build_materials(base):
    inp = os.path.join(base, "input")
    os.makedirs(inp)
    # CSV export: 120 records 2018-2025 with planted trajectories
    rows = ["id,year,title,keywords,citations,venue,authors"]
    seq = [0]

    def add(year, terms, title):
        seq[0] += 1
        rows.append(
            f"R{seq[0]:03d},{year},\"{title} #{seq[0]}\","
            f"\"{';'.join(terms)}\","
            f"{5 + seq[0] % 40},Venue{seq[0] % 4},"
            f"\"Author{seq[0] % 9}\"")
        return f"R{seq[0]:03d}"

    rising_ids, fading_recent = [], []
    plan = {2018: (0, 8, 0, 7), 2019: (1, 7, 2, 6), 2020: (2, 6, 4, 5),
            2021: (3, 5, 6, 4), 2022: (5, 4, 8, 3), 2023: (7, 2, 4, 3),
            2024: (9, 1, 2, 3), 2025: (11, 1, 1, 2)}
    for year, (nr, nf, nc, nb) in sorted(plan.items()):
        for _ in range(nr):
            rising_ids.append(add(year, ["rising topic", "benchmark"],
                                  f"Rising topic study {year}"))
        for _ in range(nf):
            rid = add(year, ["fading topic"],
                      f"Fading topic study {year}")
            if year >= 2023:
                fading_recent.append(rid)
        for _ in range(nc):
            add(year, ["cooling topic"], f"Cooling topic study {year}")
        for _ in range(nb):
            add(year, ["background theme"],
                f"Background theme study {year}")
    with open(os.path.join(inp, "export.csv"), "w") as f:
        f.write("\n".join(rows) + "\n")
    # BibTeX: rename pair
    bib = []
    for i, y in enumerate([2018, 2018, 2019, 2019, 2020, 2021]):
        bib.append("@article{old%d, title={Old method name for "
                   "widgets %d}, year={%d}, keywords={old method name; "
                   "widget task}, journal={J Widgets}, "
                   "author={Smith, A}}" % (i, i, y))
    for i, y in enumerate([2022, 2023, 2023, 2024, 2024, 2025]):
        bib.append("@article{new%d, title={New method name for "
                   "widgets %d}, year={%d}, keywords={new method name; "
                   "widget task}, journal={J Widgets}, "
                   "author={Smith, A}}" % (i, i, y))
    with open(os.path.join(inp, "refs.bib"), "w") as f:
        f.write("\n".join(bib) + "\n")
    # Markdown: protocol lines + reference list + limitation quotes
    md = """# Case materials

Search protocol: We searched PubMed and Scopus on 2025-11-02.
Search string: ("rising topic" OR "fading topic") AND widget.
Inclusion criteria: peer-reviewed studies 2018-2025.
Exclusion criteria: editorials and preprints without full text.

## References
- [1] Doe J. (2024). Rising topic advances in widget science. J Widgets.
- [2] Roe K. (2023). Fading topic revisited for widgets. J Widgets.
"""
    with open(os.path.join(inp, "materials.md"), "w") as f:
        f.write(md)
    # PDF paper with a limitation sentence
    make_pdf(os.path.join(inp, "paper.pdf"), [
        "Rising topic methods for widget science 2024",
        "A limitation of current rising topic methods is that "
        "calibration under drift remains unclear.",
        "Future work should test rising topic methods on larger "
        "widget cohorts."])
    # unminable placeholder
    with open(os.path.join(inp, "notes.docx"), "wb") as f:
        f.write(b"PK\x03\x04 placeholder")
    case = {
        "case_id": "V3-TRUTH-001",
        "research_question": "Which topics rise, fade, or cool, and "
                             "where are the gaps?",
        "output_contract": ["时间趋势", "主题演化", "代表性工作",
                            "研究空白", "证据矩阵", "不确定性",
                            "热点迁移", "阶段划分", "方法演进",
                            "预测", "反例", "时间线",
                            "journal_submission_id"],
    }
    with open(os.path.join(inp, "case.json"), "w") as f:
        json.dump(case, f, ensure_ascii=False)
    with open(os.path.join(inp, "task.md"), "w") as f:
        f.write("# Task\nAnalyze trends in the provided corpus.\n")
    return inp, rising_ids, fading_recent


def main():
    base = tempfile.mkdtemp(prefix="trend-v3-")
    inp, rising_ids, fading_recent = build_materials(base)
    work = os.path.join(base, "work")
    out = os.path.join(base, "out")
    case = os.path.join(inp, "case.json")

    r = run(["init", "--case", case, "--input-dir", inp,
             "--work-dir", work, "--out-dir", out])
    check("T1 init exit 0", r.returncode == 0, r.stderr[-300:])
    mining = load(os.path.join(work, "mining.json"))
    mr = mining["report"]
    check("T1 mining found records from csv+bib+md+pdf",
          mr["records_mined"] >= 120 + 8 + 2,
          f"mined={mr['records_mined']}")
    files = {f["file"]: f for f in mr["files"]}
    check("T1 docx unmined with repair action",
          files.get("notes.docx", {}).get("records_found") == 0
          and bool(files.get("notes.docx", {}).get("repair_action")))
    check("T1 protocol mined", mining["protocol"]["found"] is True)
    tables = load(os.path.join(out, "trend_tables.json"))
    result = load(os.path.join(out, "result.json"))
    claims = load(os.path.join(out, "claims.json"))

    terms = {t["term"]: t for t in tables["terms"]}
    check("T2 rising staged emerging/growing",
          terms.get("rising topic", {}).get("stage")
          in ("emerging", "growing"),
          str(terms.get("rising topic", {}).get("stage")))
    check("T2 fading staged declining",
          terms.get("fading topic", {}).get("stage") == "declining")
    mig = {x["term"]: x for x in tables["hotspot_migration"]["rows"]}
    check("T3 cooling direction rose_then_cooling/cooling",
          mig.get("cooling topic", {}).get("direction")
          in ("rose_then_cooling", "cooling"),
          str(mig.get("cooling topic", {}).get("direction")))
    check("T3 cooling claim exists",
          any(c["type"] == "cooling" for c in claims))
    check("T2 fading counter-records named",
          bool(tables["counter_records"].get("fading topic")))
    stage_claims = [c for c in claims if c["type"] == "topic_stage"
                    and c["data_anchor"]["term"] == "rising topic"]
    check("T2 rising claim data anchor recomputes",
          bool(stage_claims) and
          sum(stage_claims[0]["data_anchor"]["counts"])
          == terms["rising topic"]["total"])
    check("T2 rising claim has evidence quotes",
          bool(stage_claims and stage_claims[0]["evidence_quotes"]))

    rc = tables["rename_candidates"]
    check("T4 rename candidate surfaced",
          any(x["early_term"] == "old method name"
              and x["late_term"] == "new method name" for x in rc),
          str(rc))
    # apply alias merge and rebuild
    with open(os.path.join(work, "config.json"), "w") as f:
        json.dump({"aliases": {"new method name":
                               ["old method name"]}}, f)
    out2 = os.path.join(base, "out2")
    r = run(["build", "--case", case,
             "--records", os.path.join(work, "records.json"),
             "--config", os.path.join(work, "config.json"),
             "--mining", os.path.join(work, "mining.json"),
             "--out-dir", out2])
    check("T4 merged build exit 0", r.returncode == 0, r.stderr[-300:])
    t2 = load(os.path.join(out2, "trend_tables.json"))
    merged = {t["term"]: t for t in t2["terms"]}
    check("T4 merged line not fabricated birth/death",
          merged.get("new method name", {}).get("stage")
          in ("mature/stable", "growing"),
          str(merged.get("new method name", {}).get("stage")))
    check("T4 alias sensitivity both ways reported",
          bool(t2["alias_sensitivity"].get("both_ways")))

    cn_fields = ["时间趋势", "主题演化", "代表性工作", "研究空白",
                 "证据矩阵", "不确定性", "热点迁移", "阶段划分",
                 "方法演进", "预测", "反例", "时间线"]
    check("T10 Chinese contract fields filled",
          all(result.get(f) is not None for f in cn_fields),
          str([f for f in cn_fields if result.get(f) is None]))
    check("T10 unfillable field honestly unfilled",
          result.get("journal_submission_id") is None
          and "journal_submission_id"
          in result["unfilled_contract_fields"]
          and result["status"] == "partial")

    oq = tables["open_questions"]
    check("T6 open question mined from PDF limitation",
          any("calibration" in (q["quotes"][0]["quote"] if q["quotes"]
                                else "") for q in oq),
          str(oq)[:300])
    # overrides: complete one gap, leave another partial
    gap_claims = [c for c in claims if c["type"] == "gap"]
    check("T6 gap candidates exist", bool(gap_claims))
    if gap_claims:
        key = gap_claims[0]["gap_key"]
        ov = {"gap_exclusion": {key: {
            "near_misses": [{"record": "R001",
                             "why_not_filling": "different task"}],
            "claim_boundary": "corpus 2018-2025, English, "
                              "PubMed+Scopus as searched 2025-11-02"}},
            "drivers": {"rising topic": {
                "driver": "benchmark releases in 2022-2023 records",
                "tier": "hypothesized",
                "evidence_records": rising_ids[:2],
                "when": "2022-2023"}}}
        ovp = os.path.join(work, "overrides.json")
        with open(ovp, "w") as f:
            json.dump(ov, f)
        out3 = os.path.join(base, "out3")
        r = run(["build", "--case", case,
                 "--records", os.path.join(work, "records.json"),
                 "--config", os.path.join(work, "config.json"),
                 "--mining", os.path.join(work, "mining.json"),
                 "--overrides", ovp, "--out-dir", out3])
        c3 = load(os.path.join(out3, "claims.json"))
        upgraded = [c for c in c3 if c.get("gap_key") == key]
        check("T6 complete exclusion upgrades gap to supported",
              bool(upgraded) and upgraded[0]["tier"] == "supported",
              str(upgraded)[:300])
        drv = [c for c in c3 if c["type"] == "topic_stage"
               and c["data_anchor"]["term"] == "rising topic"]
        check("T6 evolution driver attached",
              bool(drv and drv[0].get("evolution_driver")))
        r = run(["verify", "--case", case, "--out-dir", out3])
        check("T6 verify PASS after overrides", r.returncode == 0,
              r.stdout[-400:])

    r = run(["verify", "--case", case, "--out-dir", out])
    check("T7 lazy-agent init artifacts verify PASS",
          r.returncode == 0, r.stdout[-400:])
    check("T7 review checklist written",
          os.path.exists(os.path.join(work, "review_checklist.md")))

    # determinism
    out_b = os.path.join(base, "out_b")
    work_b = os.path.join(base, "work_b")
    run(["init", "--case", case, "--input-dir", inp,
         "--work-dir", work_b, "--out-dir", out_b])
    same = True
    for name in ("result.json", "trend_tables.json", "claims.json",
                 "trend_report.md"):
        with open(os.path.join(out, name), "rb") as f:
            a = f.read()
        with open(os.path.join(out_b, name), "rb") as f:
            b = f.read()
        same = same and a == b
    check("T8 init deterministic byte-identical", same)

    # small-n case
    sn = os.path.join(base, "smalln")
    os.makedirs(sn)
    recs = []
    for i, (y, ts) in enumerate([
            (2019, ["alpha method"]), (2020, ["alpha method"]),
            (2021, ["alpha method", "beta task"]),
            (2022, ["beta task", "gamma model"]),
            (2023, ["gamma model"]), (2023, ["gamma model", "beta task"]),
            (2024, ["gamma model"]), (2024, ["delta approach"]),
            (2025, ["delta approach", "gamma model"]),
            (2025, ["delta approach"])]):
        recs.append({"id": f"S{i}", "year": y, "terms": ts,
                     "citations": 3 * i, "venue": "V",
                     "authors": ["A"], "title": f"Small study {i}",
                     "anchor": "smalln:fixture",
                     "quote": f"Small study {i} ({y})",
                     "text": "A limitation is that scaling remains "
                             "unclear for gamma model." if i in (4, 6)
                             else ""})
    with open(os.path.join(sn, "records.json"), "w") as f:
        json.dump({"records": recs}, f)
    sncase = {"case_id": "V3-SMALLN",
              "output_contract": ["topic_evolution",
                                  "representative_works",
                                  "research_gaps", "forecasts",
                                  "timeline", "uncertainty"]}
    with open(os.path.join(sn, "case.json"), "w") as f:
        json.dump(sncase, f)
    snout = os.path.join(sn, "out")
    r = run(["build", "--case", os.path.join(sn, "case.json"),
             "--records", os.path.join(sn, "records.json"),
             "--out-dir", snout])
    st = load(os.path.join(snout, "trend_tables.json"))
    check("T5 small-n descriptive mode",
          st["mode"] == "descriptive_small_n")
    check("T5 timeline complete with roles",
          len(st["timeline"]) == 10
          and any(r["roles"] for r in st["timeline"]))
    grades = {f.get("grade") for f in st["forecasts"]["terms"]}
    check("T5 forecasts graded, none numeric",
          grades <= {"qualitative_scenario", "indeterminable"}
          and all(not f.get("predictions")
                  for f in st["forecasts"]["terms"]),
          str(grades))
    check("T5 open question repeated across records",
          any(q["repeated"] for q in st["open_questions"]))
    check("T5 lifecycle positions present",
          bool(st["term_lifecycle"]["terms"]))
    r = run(["verify", "--case", os.path.join(sn, "case.json"),
             "--out-dir", snout])
    check("T5 small-n verify PASS", r.returncode == 0, r.stdout[-400:])

    # v2 regression on bundled sample
    sout = os.path.join(base, "sample_out")
    r = run(["build", "--case", os.path.join(ROOT, "sample/case.json"),
             "--records", os.path.join(ROOT, "sample/records.json"),
             "--config", os.path.join(ROOT, "sample/config.json"),
             "--out-dir", sout])
    st2 = load(os.path.join(sout, "trend_tables.json"))
    tm = {t["term"]: t for t in st2["terms"]}
    check("T11 v2 regression QML emerging burst +0.1412",
          tm["quantum machine learning"]["stage"] == "emerging"
          and abs(tm["quantum machine learning"]["burst"] - 0.1412)
          < 0.0001)
    check("T11 v2 regression expert systems declining",
          tm["expert systems"]["stage"] == "declining")
    check("T11 v2 regression automl merged mature/stable",
          tm["automl"]["stage"] == "mature/stable")

    # platform layout: isolated skill dir, foreign cwd, verbatim paths
    skill_dir = os.path.join(base, "weekly-skill")
    shutil.copytree(ROOT, skill_dir,
                    ignore=shutil.ignore_patterns("__pycache__"))
    pout = os.path.join(base, "platform_out")
    pwork = os.path.join(base, "platform_work")
    drv = os.path.join(skill_dir, "trend_analysis.py")
    r = subprocess.run([sys.executable, drv, "init", "--case", case,
                        "--input-dir", inp, "--work-dir", pwork,
                        "--out-dir", pout],
                       capture_output=True, text=True, cwd="/")
    ok = r.returncode == 0
    r2 = subprocess.run([sys.executable, drv, "verify", "--case", case,
                         "--out-dir", pout],
                        capture_output=True, text=True, cwd="/")
    check("T9 platform layout init+verify PASS",
          ok and r2.returncode == 0,
          (r.stderr + r2.stdout)[-400:])

    print(f"\n{len(PASS)}/{len(PASS) + len(FAIL)} passed")
    if FAIL:
        print("FAILURES:", FAIL)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
