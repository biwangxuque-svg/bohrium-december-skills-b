#!/usr/bin/env python3
"""v2 truth suite for literature-auto-classification (constructed sample)."""
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

PKG = Path(__file__).resolve().parent.parent
SCRIPT = PKG / "classify_library.py"
CASE = PKG / "sample" / "case.json"
INPUT = PKG / "sample" / "input"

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


def main():
    tmp = Path(tempfile.mkdtemp(prefix="acv2-"))
    work, out = tmp / "work", tmp / "out"

    # --- lazy agent: init + build with no review edits -------------------
    r = run(["init", "--case", str(CASE), "--input-dir", str(INPUT),
             "--work-dir", str(work), "--output-dir", str(out)])
    check("init_exit0", r.returncode == 0, r.stderr[-300:])
    check("init_prints_missing", "MISSING:" in r.stdout)
    result = load(out / "result.json")
    check("contract_fields_present",
          all(f in result for f in load(CASE)["output_contract"]))
    check("case_id", result["case_id"] == "sample-auto-classification-v2")
    check("unfilled_honest", result["unfilled_contract_fields"] == ["journal_submission_id"]
          and result["journal_submission_id"] is None)
    check("status_partial_honest", result["status"] == "partial")
    counts = result["summary_counts"]
    check("coverage_counts", counts == {"input_items": 15, "classified": 7,
                                        "provisional": 0,
                                        "needs_human": 5, "rejected": 3,
                                        "clusters": 2, "collisions": 0,
                                        "organized_files": 15}, str(counts))

    cls = load(out / "classification.json")
    items = {x["id"]: x for x in cls["items"]}
    check("every_item_one_disposition",
          all(x["disposition"] in ("classified", "needs_human", "rejected") for x in items.values())
          and len(items) == 15)
    check("boundary_veto_needs_human",
          items["animal_model"]["disposition"] == "needs_human"
          and "vetoed_by_exclusion" in items["animal_model"]["disposition_reason"])
    check("competing_multilabel",
          items["catalyst_therapy"]["classification"]["labels"]
          == ["materials-chemistry", "clinical-medicine", "machine-learning"]
          and items["catalyst_therapy"]["adjudication"]["margin"] >= 0
          and len(items["catalyst_therapy"]["adjudication"]["competing_categories"]) == 3)
    check("evidence_anchors_have_quotes",
          all(a["quote"] and a["locator"] for x in items.values()
              if x["disposition"] == "classified" for a in x["evidence_anchors"]))
    check("scan_needs_human_not_invented",
          items["scan_0042"]["disposition"] == "needs_human"
          and items["scan_0042"]["metadata"]["title"] is None
          and "unknown-author-unknown-year" in items["scan_0042"]["proposed_name"])
    check("broken_rejected", items["broken"]["disposition"] == "rejected"
          and "unsupported" in items["broken"]["disposition_reason"])
    check("sidecars_rejected_as_evidence",
          items["metadata"]["disposition_reason"] == "sidecar_evidence_file_not_a_document"
          and items["admin_notes"]["disposition"] == "rejected")
    roles = {k: v["cluster_role"] for k, v in items.items() if v["cluster_role"]}
    check("version_roles", roles.get("ml_published") == "canonical"
          and roles.get("ml_preprint") == "preprint_version"
          and roles.get("ml_published_copy") == "duplicate"
          and roles.get("catalyst_supplement") == "supplement", str(roles))
    check("preprint_archived_versions",
          items["ml_preprint"]["target_path"].startswith("_archive/versions/"))
    check("duplicate_archived", items["ml_published_copy"]["target_path"].startswith("_archive/duplicates/"))
    check("supplement_stays_filed",
          items["catalyst_supplement"]["target_path"].startswith("03-Materials-Chemistry/"))
    check("admin_conflict_detected_once",
          len(cls["conflicts"]) == 1
          and cls["conflicts"][0]["item_id"] == "ml_published_copy"
          and cls["conflicts"][0]["identical_to"] == ["ml_published"], str(cls["conflicts"]))
    props = cls["new_category_proposals"]
    check("new_category_threshold",
          any(p["item_ids"] == ["econ1", "econ2", "econ3"] and p["support"] >= p["threshold"]
              for p in props), str(props))
    check("consistency_clean", cls["consistency"]["problems"] == [])
    base = cls["summary"]["baseline_comparison"]
    check("baseline_comparison_honest",
          base["full_pipeline_classified"] == 7 and base["full_pipeline_evidence_anchored"] == 7
          and base["baseline_title_filename_only_decided"] < 7, str(base))

    searches = load(out / "search_results.json")
    by_q = {s["question"]: s for s in searches}
    check("search_catalyst_therapy_first",
          by_q["Which items discuss catalyst therapy?"]["hits"][0]["item_id"] == "catalyst_therapy")
    pub = by_q["Find the published version of Deep Neural Networks for Image Classification"]
    check("search_published_first", pub["hits"][0]["item_id"] == "ml_published"
          and all(h["item_id"] not in ("metadata", "admin_notes") for h in pub["hits"]))
    check("search_no_hit_honest",
          by_q["Which items discuss quantum gravity?"]["answer_status"] == "no_hit_in_library")

    manifest = load(out / "manifest.json")["entries"]
    check("manifest_covers_once", len(manifest) == 15
          and len({m["item_id"] for m in manifest}) == 15)
    hashes_ok = True
    for m in manifest:
        p = out / m["to"]
        if m["op"] == "copy":
            if not p.exists() or hashlib.sha256(p.read_bytes()).hexdigest() != m["sha256_before"]:
                hashes_ok = False
    check("organized_copies_hash_verified", hashes_ok)
    check("originals_untouched", (INPUT / "inbox" / "ml_published.txt").exists())

    r = run(["build", "--case", str(CASE), "--work-dir", str(work), "--output-dir", str(out)])
    check("lazy_build_exit0", r.returncode == 0, r.stderr[-300:])
    r = run(["verify", "--case", str(CASE), "--work-dir", str(work), "--output-dir", str(out)])
    check("verify_pass", r.returncode == 0 and "SELF_CHECK: PASS" in r.stdout, r.stdout[-400:])

    # Determinism: rebuild into a second output dir, byte-identical JSON.
    out2 = tmp / "out2"
    run(["build", "--case", str(CASE), "--work-dir", str(work), "--output-dir", str(out2)])
    same = all((out / f).read_bytes() == (out2 / f).read_bytes()
               for f in ("result.json", "classification.json", "manifest.json", "audit_report.md"))
    check("deterministic_rebuild", same)

    # --- reviewed agent: approve the economics category ------------------
    review = load(work / "review.json")
    review["taxonomy_changes"] = [{
        "action": "add_category",
        "category": {"id": "economics", "label": "Economics", "path": "05-Economics",
                     "definition": "Monetary policy, inflation, and macroeconomic modeling.",
                     "boundary_rule": "Assign with monetary/inflation evidence; no veto terms.",
                     "inclusion": ["monetary policy", "inflation", "open economies"],
                     "exclusion": [],
                     "positive_examples": ["Monetary Policy and Inflation Dynamics in Open Economies"],
                     "negative_examples": ["Deep Neural Networks for Image Classification"]},
        "rationale": "three unclassified items meet the proposal threshold"}]
    review["item_decisions"]["animal_model"] = {
        "decision": "reject", "rationale": "animal-model-only work is outside the clinical taxonomy and no other category fits"}
    (work / "review.json").write_text(json.dumps(review, ensure_ascii=False, indent=2), encoding="utf-8")
    r = run(["build", "--case", str(CASE), "--work-dir", str(work), "--output-dir", str(out)])
    check("review_build_exit0", r.returncode == 0, r.stderr[-300:])
    cls2 = load(out / "classification.json")
    items2 = {x["id"]: x for x in cls2["items"]}
    check("approved_category_applied",
          all(items2[e]["disposition"] == "classified"
              and items2[e]["classification"]["primary_category"] == "economics"
              for e in ("econ1", "econ2", "econ3")))
    check("review_reject_applied", items2["animal_model"]["disposition"] == "rejected"
          and items2["animal_model"]["review_override"]["decision"] == "reject")
    check("taxonomy_change_logged",
          any("review_applied" in str(c) for c in cls2["taxonomy"]["change_log"]))
    r = run(["verify", "--case", str(CASE), "--work-dir", str(work), "--output-dir", str(out)])
    check("verify_after_review", r.returncode == 0, r.stdout[-300:])

    # --- tamper detection -------------------------------------------------
    res = load(out / "result.json")
    res["summary_counts"]["classified"] = 999
    (out / "result.json").write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
    r = run(["verify", "--case", str(CASE), "--work-dir", str(work), "--output-dir", str(out)])
    check("tamper_detected", r.returncode == 1 and "FAIL" in r.stdout, r.stdout[-300:])

    # --- platform layout simulation --------------------------------------
    skill_dir = tmp / "skills" / "weekly-skill"
    shutil.copytree(PKG, skill_dir, ignore=shutil.ignore_patterns("__pycache__", "output", "edge-output"))
    sim_work, sim_out = tmp / "app" / "work" / "classify", tmp / "app" / "output"
    sim_script = skill_dir / "classify_library.py"
    r1 = subprocess.run([sys.executable, str(sim_script), "init", "--case", str(CASE),
                         "--input-dir", str(INPUT), "--work-dir", str(sim_work),
                         "--output-dir", str(sim_out)], capture_output=True, text=True, cwd="/")
    r2 = subprocess.run([sys.executable, str(sim_script), "build", "--case", str(CASE),
                         "--work-dir", str(sim_work), "--output-dir", str(sim_out)],
                        capture_output=True, text=True, cwd="/")
    r3 = subprocess.run([sys.executable, str(sim_script), "verify", "--case", str(CASE),
                         "--work-dir", str(sim_work), "--output-dir", str(sim_out)],
                        capture_output=True, text=True, cwd="/")
    check("platform_layout_simulation",
          r1.returncode == 0 and r2.returncode == 0 and r3.returncode == 0
          and "SELF_CHECK: PASS" in r3.stdout,
          (r1.stdout + r2.stdout + r3.stdout)[-500:])

    # --- legacy regression -------------------------------------------------
    legacy_out = tmp / "legacy"
    r = run(["--items", str(PKG / "sample" / "items.json"),
             "--taxonomy", str(PKG / "sample" / "taxonomy.json"),
             "--gold", str(PKG / "sample" / "gold.json"),
             "--out-dir", str(legacy_out)])
    check("legacy_regression", r.returncode == 1
          and "items=14 decided=10 uncertain=4" in r.stdout
          and (legacy_out / "classification.json").read_bytes()
          == (PKG / "sample" / "output" / "classification.json").read_bytes(),
          r.stdout[-300:])

    print(f"{passed}/{passed + failed} passed")
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
