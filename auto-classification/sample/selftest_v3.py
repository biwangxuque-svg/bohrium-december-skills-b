#!/usr/bin/env python3
"""v3 truth suite for literature-auto-classification (constructed cases).

Covers the v3 changes: provisional filing instead of unfiled queue
entries, rescue categories under a derived taxonomy, CJK contract
filling with longest-alias priority, directory hierarchy / file-type /
version-relation / tag-vocabulary facts, and the enriched baseline
comparison. All sample data is constructed for testing.
"""
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

PKG = Path(__file__).resolve().parent.parent
SCRIPT = PKG / "classify_library.py"

passed = failed = 0


def check(name, cond, detail=""):
    global passed, failed
    if cond:
        passed += 1
        print(f"PASS {name}")
    else:
        failed += 1
        print(f"FAIL {name} {detail}")


def run(args, cwd=None):
    return subprocess.run([sys.executable, str(SCRIPT)] + args,
                          capture_output=True, text=True, cwd=cwd)


def load(p):
    return json.loads(Path(p).read_text(encoding="utf-8"))


def write_case(root, case, files):
    inp = root / "input"
    inp.mkdir(parents=True)
    for name, text in files.items():
        (inp / name).write_text(text, encoding="utf-8")
    case_path = root / "case.json"
    case_path.write_text(json.dumps(case, ensure_ascii=False, indent=2), encoding="utf-8")
    return case_path, inp


def doc(title, abstract, keywords="", authors="Doe, Jane", year="2024"):
    return (f"Title: {title}\nAuthors: {authors}\nYear: {year}\n"
            f"Keywords: {keywords}\nAbstract: {abstract}\n")


def case_a(root):
    """Supplied taxonomy, single-label: provisional paths + CJK contract."""
    case = {
        "case_id": "v3-case-a",
        "mode": "single_label",
        "output_contract": ["case_id", "status", "目录层级", "文件类型", "版本关系",
                            "标签词表", "分类体系", "权限", "暂定归类",
                            "journal_submission_id"],
        "taxonomy": {"categories": [
            {"id": "quantum-sensing", "label": "Quantum Sensing", "path": "01-Quantum-Sensing",
             "definition": "Quantum sensors and magnetometers.",
             "boundary_rule": "Assign on quantum sensor / magnetometer evidence.",
             "inclusion": ["quantum sensor", "magnetometer", "spin qubit"], "exclusion": [],
             "positive_examples": ["Quantum Sensor Arrays"], "negative_examples": ["Ocean Buoy Networks"]},
            {"id": "ocean-observing", "label": "Ocean Observing", "path": "02-Ocean-Observing",
             "definition": "Ocean buoys and wave gliders.",
             "boundary_rule": "Assign on ocean buoy / wave glider evidence.",
             "inclusion": ["ocean buoy", "wave glider"], "exclusion": [],
             "positive_examples": ["Ocean Buoy Networks"], "negative_examples": ["Quantum Sensor Arrays"]},
            {"id": "clinical-therapy", "label": "Clinical Therapy", "path": "03-Clinical-Therapy",
             "definition": "Human clinical therapy studies.",
             "boundary_rule": "Assign on therapy evidence in human studies; animal-model work is vetoed.",
             "inclusion": ["therapy", "clinical trial"], "exclusion": ["animal model"],
             "positive_examples": ["Therapy Outcomes in Patients"], "negative_examples": ["Animal Model Studies"]},
        ]},
        "questions": ["Which items discuss quantum sensor deployment?"],
    }
    files = {
        "strong.txt": doc("Quantum Sensor Arrays with Spin Qubit Readout",
                          "We present a quantum sensor array whose magnetometer channels use spin qubit readout.",
                          "quantum sensor; magnetometer"),
        "title_only.txt": doc("Magnetometer Calibration Notes",
                              "Calibration procedures are summarized for field teams."),
        "title_pass.txt": doc("Quantum Sensor Magnetometer Review",
                               "This review surveys recent deployments."),
        "tie.txt": doc("Quantum Sensor Ocean Buoy Joint Deployment",
                       "A quantum sensor mounted on an ocean buoy was deployed for one season."),
        "vetoed.txt": doc("Therapy Outcomes in Animal Model Studies",
                          "This therapy study reports a clinical trial in an animal model cohort."),
        "zero.txt": doc("Medieval Poetry Anthology",
                        "A collection of medieval poems with commentary."),
    }
    case_path, inp = write_case(root, case, files)
    work, out = root / "work", root / "out"
    r = run(["init", "--case", str(case_path), "--input-dir", str(inp),
             "--work-dir", str(work), "--output-dir", str(out)])
    check("a_init_exit0", r.returncode == 0, r.stderr[-300:])
    check("a_init_prints_provisional", "provisional:" in r.stdout, r.stdout[-400:])
    result = load(out / "result.json")
    counts = result["summary_counts"]
    check("a_counts", counts["input_items"] == 6 and counts["classified"] == 4
          and counts["provisional"] == 3 and counts["needs_human"] == 2
          and counts["rejected"] == 0, str(counts))
    check("a_coverage_balanced",
          counts["input_items"] == counts["classified"] + counts["needs_human"] + counts["rejected"])
    check("a_cjk_contract_filled",
          all(result[f] is not None for f in ("目录层级", "文件类型", "版本关系", "标签词表",
                                              "分类体系", "权限", "暂定归类"))
          and result["unfilled_contract_fields"] == ["journal_submission_id"],
          str(result["unfilled_contract_fields"]))
    check("a_hierarchy_axes", result["目录层级"]["axes"] == ["topic_category", "document_type", "year"])
    check("a_file_types", result["文件类型"]["by_extension"].get(".txt") == 6)
    check("a_permissions_mode", all(p.get("mode_octal") for p in result["权限"]))

    cls = load(out / "classification.json")
    items = {x["id"]: x for x in cls["items"]}
    check("a_strong_decided", items["strong"]["classification"]["status"] == "decided"
          and items["strong"]["classification"]["primary_category"] == "quantum-sensing"
          and not items["strong"]["provisional"])
    check("a_below_threshold_provisional_filed",
          items["title_only"]["disposition"] == "classified" and items["title_only"]["provisional"]
          and "below_assign_threshold" in items["title_only"]["classification"]["provisional_reasons"]
          and items["title_only"]["target_path"].startswith("01-Quantum-Sensing/"),
          str(items["title_only"]["target_path"]))
    check("a_title_only_pass_provisional",
          items["title_pass"]["provisional"]
          and "low_confidence_title_only" in items["title_pass"]["classification"]["provisional_reasons"])
    check("a_tie_provisional_boundary_named",
          items["tie"]["provisional"]
          and "ambiguous_tie_single_label" in items["tie"]["classification"]["provisional_reasons"]
          and items["tie"]["classification"]["primary_category"] in ("quantum-sensing", "ocean-observing"))
    check("a_vetoed_needs_human", items["vetoed"]["disposition"] == "needs_human"
          and "vetoed_by_exclusion" in items["vetoed"]["disposition_reason"])
    check("a_zero_evidence_needs_human", items["zero"]["disposition"] == "needs_human"
          and "no_category_evidence" in items["zero"]["disposition_reason"])
    check("a_provisional_in_review_queue",
          {r["id"] for r in result["暂定归类"]} == {"title_only", "title_pass", "tie", "vetoed", "zero"})
    check("a_provisional_anchors_present",
          all(items[i]["evidence_anchors"] for i in ("title_only", "title_pass", "tie")))
    base = cls["summary"]["baseline_comparison"]
    check("a_baseline_enriched",
          base["full_pipeline_classified"] == 4
          and "per_item_agreement" in base and len(base["per_item_agreement"]) == 6
          and "baseline_folder_only_decided" in base, str(base)[:300])
    check("a_status_partial_honest", result["status"] == "partial")

    r = run(["verify", "--case", str(case_path), "--work-dir", str(work), "--output-dir", str(out)])
    check("a_verify_pass_lazy", r.returncode == 0 and "SELF_CHECK: PASS" in r.stdout, r.stdout[-400:])

    # Reviewer confirms one provisional filing -> decided after build.
    review = load(work / "review.json")
    check("a_review_prefills_provisional",
          review["item_decisions"].get("title_only", {}).get("provisional_filed_under") == "quantum-sensing")
    review["item_decisions"]["title_only"] = {
        "decision": "accept", "primary_category": "quantum-sensing", "labels": ["quantum-sensing"],
        "rationale": "title names the instrument class; abstract confirms calibration scope",
        "evidence_quote": "Magnetometer Calibration Notes"}
    (work / "review.json").write_text(json.dumps(review, ensure_ascii=False, indent=2), encoding="utf-8")
    r = run(["build", "--case", str(case_path), "--work-dir", str(work), "--output-dir", str(out)])
    check("a_review_build_exit0", r.returncode == 0, r.stderr[-300:])
    cls2 = load(out / "classification.json")
    items2 = {x["id"]: x for x in cls2["items"]}
    check("a_provisional_confirmed_decided",
          items2["title_only"]["classification"]["status"] == "decided"
          and not items2["title_only"]["provisional"]
          and load(out / "result.json")["summary_counts"]["provisional"] == 2)
    r = run(["verify", "--case", str(case_path), "--work-dir", str(work), "--output-dir", str(out)])
    check("a_verify_after_review", r.returncode == 0, r.stdout[-300:])

    # Determinism.
    out2 = root / "out2"
    run(["build", "--case", str(case_path), "--work-dir", str(work), "--output-dir", str(out2)])
    check("a_deterministic_rebuild",
          all((out / f).read_bytes() == (out2 / f).read_bytes()
              for f in ("result.json", "classification.json", "manifest.json")))


def case_b(root):
    """Derived taxonomy on a 9-document-style batch: rescue categories."""
    ml = doc("Neural Network Models for Image Recognition",
             "We train a neural network for image recognition and report accuracy gains.",
             "neural network; image recognition")
    case = {
        "case_id": "v3-case-b",
        "output_contract": ["case_id", "status", "classification", "manifest",
                            "duplicates_and_versions", "review_queue", "index",
                            "baseline_comparison", "uncertainties"],
        "questions": ["Find the neural network papers"],
    }
    files = {
        "ml_a.txt": ml,
        "ml_b.txt": doc("Neural Network Training at Scale",
                        "A neural network training study with distributed optimization.",
                        "neural network; training"),
        "ml_dup.txt": ml,
        "econ_a.txt": doc("Monetary Policy and Inflation Dynamics",
                          "Monetary policy transmission shapes inflation dynamics in open economies.",
                          "monetary policy; inflation"),
        "econ_b.txt": doc("Inflation Targeting under Monetary Policy Rules",
                          "Inflation targeting is evaluated under alternative monetary policy rules.",
                          "inflation; monetary policy"),
        "geo.txt": doc("Volcanic Ash Stratigraphy of Island Arcs",
                       "Volcanic ash layers are correlated across island arc sections.",
                       "volcanic ash; stratigraphy"),
        "scan_0099.txt": "scan_0099\n",
    }
    case_path, inp = write_case(root, case, files)
    work, out = root / "work", root / "out"
    r = run(["init", "--case", str(case_path), "--input-dir", str(inp),
             "--work-dir", str(work), "--output-dir", str(out)])
    check("b_init_exit0", r.returncode == 0, r.stderr[-300:])
    result = load(out / "result.json")
    counts = result["summary_counts"]
    check("b_coverage_balanced",
          counts["input_items"] == 7
          and counts["input_items"] == counts["classified"] + counts["needs_human"] + counts["rejected"],
          str(counts))
    cls = load(out / "classification.json")
    items = {x["id"]: x for x in cls["items"]}
    check("b_ml_classified", all(items[i]["disposition"] == "classified" for i in ("ml_a", "ml_b", "ml_dup")))
    check("b_duplicate_clustered", items["ml_dup"]["cluster_role"] == "duplicate"
          and items["ml_dup"]["target_path"].startswith("_archive/duplicates/"))
    check("b_econ_filed_not_queued",
          all(items[i]["disposition"] == "classified" for i in ("econ_a", "econ_b")),
          str({i: items[i]["disposition"] for i in ("econ_a", "econ_b")}))
    check("b_geo_rescue_provisional",
          items["geo"]["disposition"] == "classified" and items["geo"]["provisional"],
          str(items["geo"]["disposition"]))
    check("b_rescue_logged",
          any("rescue category" in str(c.get("change", "")) for c in cls["taxonomy"]["change_log"]),
          str(cls["taxonomy"]["change_log"]))
    check("b_scan_honest_needs_human", items["scan_0099"]["disposition"] == "needs_human")
    check("b_taxonomy_derived_flag", cls["taxonomy"].get("derived") is True)
    r = run(["verify", "--case", str(case_path), "--work-dir", str(work), "--output-dir", str(out)])
    check("b_verify_pass", r.returncode == 0 and "SELF_CHECK: PASS" in r.stdout, r.stdout[-400:])


def main():
    tmp = Path(tempfile.mkdtemp(prefix="acv3-"))
    case_a(tmp / "a")
    case_b(tmp / "b")

    # Platform layout: skill copied under weekly-skill, run from /.
    skill_dir = tmp / "skills" / "weekly-skill"
    shutil.copytree(PKG, skill_dir, ignore=shutil.ignore_patterns("__pycache__", "output", "edge-output"))
    sim_script = skill_dir / "classify_library.py"
    sim_work, sim_out = tmp / "app" / "work", tmp / "app" / "output"
    case_path = tmp / "a" / "case.json"
    inp = tmp / "a" / "input"
    outs = []
    for cmd in ("init", "build", "verify"):
        args = [sys.executable, str(sim_script), cmd, "--case", str(case_path),
                "--work-dir", str(sim_work), "--output-dir", str(sim_out)]
        if cmd == "init":
            args += ["--input-dir", str(inp)]
        outs.append(subprocess.run(args, capture_output=True, text=True, cwd="/"))
    check("platform_layout_simulation",
          all(o.returncode == 0 for o in outs) and "SELF_CHECK: PASS" in outs[-1].stdout,
          "".join(o.stdout for o in outs)[-500:])

    print(f"{passed}/{passed + failed} passed")
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
