#!/usr/bin/env python3
"""v4 truth suite for literature-auto-classification (constructed cases).

Covers the v4 changes: per-item evidence chains (criteria hit/missed,
score decomposition, decision path), boundary adjudication records,
taxonomy justification with mutual-exclusivity audit, consistency
self-verification (anchor re-matching, score recomputation, category
cohesion, isolated filings), baseline diff classes with a naive
keyword baseline and dedup/naming gain evidence, CJK-bigram search,
and PDF Info/XMP metadata plus hex-string text extraction.
All sample data is constructed for testing.
"""
import importlib.util
import json
import re
import shutil
import subprocess
import sys
import tempfile
import zlib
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


def doc(title, abstract, keywords="", authors="Doe, Jane", year="2024"):
    return (f"Title: {title}\nAuthors: {authors}\nYear: {year}\n"
            f"Keywords: {keywords}\nAbstract: {abstract}\n")


def make_pdf(info_pairs, content_ops, xmp=None):
    """Minimal constructed PDF (regex-scannable; no xref needed)."""
    stream = zlib.compress(content_ops.encode("latin-1"))
    objs = [b"<< /Type /Catalog /Pages 2 0 R >>",
            b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            b"<< /Type /Page /Parent 2 0 R /Contents 4 0 R >>",
            b"<< /Length %d /Filter /FlateDecode >>\nstream\n" % len(stream) + stream + b"\nendstream"]
    info = b" ".join(b"/%s (%s)" % (k.encode(), v.encode()) for k, v in info_pairs)
    objs.append(b"<< " + info + b" >>")
    if xmp:
        xstream = zlib.compress(xmp.encode("utf-8"))
        objs.append(b"<< /Type /Metadata /Subtype /XML /Length %d /Filter /FlateDecode >>\nstream\n"
                    % len(xstream) + xstream + b"\nendstream")
    out = [b"%PDF-1.4"]
    for i, body in enumerate(objs, 1):
        out.append(b"%d 0 obj\n" % i + body + b"\nendobj")
    out.append(b"trailer\n<< /Info 5 0 R >>\n%%EOF")
    return b"\n".join(out)


def case_c(root):
    """Supplied multi-label taxonomy: v4 evidence/boundary/justification."""
    case = {
        "case_id": "v4-case-c",
        "mode": "multi_label",
        "output_contract": ["case_id", "status", "类目论证", "证据链", "边界处理",
                            "一致性检查", "taxonomy_justification", "evidence_chain",
                            "boundary_adjudications", "consistency_check",
                            "baseline_comparison", "journal_submission_id"],
        "taxonomy": {"categories": [
            {"id": "quantum-sensing", "label": "Quantum Sensing", "path": "01-Quantum-Sensing",
             "definition": "Quantum sensors and magnetometers.",
             "boundary_rule": "Assign on quantum sensor / magnetometer evidence.",
             "inclusion": ["quantum sensor", "magnetometer", "sensor"], "exclusion": [],
             "positive_examples": ["Quantum Sensor Arrays"], "negative_examples": ["Ocean Buoy Networks"]},
            {"id": "ocean-observing", "label": "Ocean Observing", "path": "02-Ocean-Observing",
             "definition": "Ocean buoys and wave gliders.",
             "boundary_rule": "Assign on ocean buoy / wave glider evidence.",
             "inclusion": ["ocean buoy", "wave glider", "sensor"], "exclusion": [],
             "positive_examples": ["Ocean Buoy Networks"], "negative_examples": ["Quantum Sensor Arrays"]},
            {"id": "clinical-therapy", "label": "Clinical Therapy", "path": "03-Clinical-Therapy",
             "definition": "Human clinical therapy studies.",
             "boundary_rule": "Assign on therapy evidence in human studies; animal-model work is vetoed.",
             "inclusion": ["therapy", "clinical trial"], "exclusion": ["animal model"],
             "positive_examples": ["Therapy Outcomes in Patients"], "negative_examples": ["Animal Model Studies"]},
            {"id": "materials-chemistry", "label": "Materials Chemistry", "path": "04-Materials-Chemistry",
             "definition": "Catalysts, synthesis, and materials characterization.",
             "boundary_rule": "Assign on catalyst/synthesis/materials evidence.",
             "inclusion": ["catalyst", "synthesis", "nanoparticle", "spectroscopy", "催化"],
             "exclusion": [],
             "positive_examples": ["Catalyst Synthesis Routes"], "negative_examples": ["Ocean Buoy Networks"]},
        ]},
        "questions": ["哪些文件讨论了催化治疗？", "深海热泉微生物群落的分布",
                      "Which items discuss magnetometer readout?"],
    }
    inp = root / "input"
    inp.mkdir(parents=True)
    files = {
        "strong.txt": doc("Quantum Sensor Arrays with Magnetometer Readout",
                          "We present a quantum sensor array whose magnetometer channels use spin readout.",
                          "quantum sensor; magnetometer"),
        "abstract_only.txt": doc("Field Deployment Notes",
                                 "The ocean buoy network reports wave glider tracks each season."),
        "therapy_notes.txt": doc("Therapy Delivery Notes",
                                 "A catalyst carrier delivers therapy in an animal model cohort; "
                                 "catalyst synthesis is described."),
        "tie.txt": doc("Quantum Sensor Ocean Buoy Joint Deployment",
                       "A quantum sensor mounted on an ocean buoy was deployed for one season."),
        "title_only.txt": doc("Magnetometer Calibration Notes",
                              "Calibration procedures are summarized for field teams."),
        "mat_a.txt": doc("Catalyst Synthesis Routes",
                         "Catalyst synthesis via nanoparticle seeds is reported."),
        "mat_b.txt": doc("Nanoparticle Catalyst Design",
                         "Nanoparticle catalyst performance is evaluated."),
        "mat_c.txt": doc("Optical Characterization Methods",
                         "Spectroscopy measurements are reported.", "spectroscopy"),
        "zh_therapy.txt": doc("催化治疗载体研究",
                              "本研究讨论催化治疗在肿瘤模型中的应用，催化剂合成方法见正文。",
                              "催化治疗；催化剂", authors="王小明"),
    }
    for name, text in files.items():
        (inp / name).write_text(text, encoding="utf-8")
    (inp / "sub_a").mkdir()
    (inp / "sub_b").mkdir()
    (inp / "sub_a" / "report.txt").write_text(
        doc("Ocean Buoy Telemetry", "Ocean buoy telemetry and wave glider coordination."), encoding="utf-8")
    (inp / "sub_b" / "report.txt").write_text(
        doc("Wave Glider Operations", "Wave glider operations near ocean buoy arrays."), encoding="utf-8")
    hex_text = "magnetometer calibration".encode().hex().upper()
    (inp / "quantum_guide.pdf").write_bytes(make_pdf(
        [("Title", "Quantum Sensor Field Guide"), ("Author", "Doe, Jane"),
         ("CreationDate", "D:20240315093000Z")],
        f"BT /F1 12 Tf <{hex_text}> Tj [(quantum ) 120 (sensor)] TJ ET"))
    xmp = ('<x:xmpmeta xmlns:x="adobe:ns:meta/"><rdf:RDF '
           'xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#" '
           'xmlns:dc="http://purl.org/dc/elements/1.1/" '
           'xmlns:prism="http://prismstandard.org/namespaces/basic/2.0/">'
           '<rdf:Description><dc:title><rdf:Alt><rdf:li xml:lang="en">Ocean Buoy XMP Title</rdf:li></rdf:Alt></dc:title>'
           '<dc:creator><rdf:Seq><rdf:li>Smith, John</rdf:li></rdf:Seq></dc:creator>'
           '<prism:doi>10.1000/xmp.1</prism:doi></rdf:Description></rdf:RDF></x:xmpmeta>')
    (inp / "xmp_doc.pdf").write_bytes(make_pdf([], "BT /F1 12 Tf (wave glider) Tj ET", xmp=xmp))
    (inp / "locked.pdf").write_bytes(
        b"%PDF-1.4\n1 0 obj\n<< /Type /Catalog >>\nendobj\n"
        b"trailer\n<< /Encrypt << /Filter /Standard /V 2 >> >>\n%%EOF")
    case_path = root / "case.json"
    case_path.write_text(json.dumps(case, ensure_ascii=False, indent=2), encoding="utf-8")
    work, out = root / "work", root / "out"
    r = run(["init", "--case", str(case_path), "--input-dir", str(inp),
             "--work-dir", str(work), "--output-dir", str(out)])
    check("c_init_exit0", r.returncode == 0, r.stderr[-300:])
    result = load(out / "result.json")
    counts = result["summary_counts"]
    check("c_counts", counts["input_items"] == 14 and counts["classified"] == 13
          and counts["provisional"] == 1 and counts["needs_human"] == 1
          and counts["rejected"] == 0, str(counts))
    check("c_new_contract_fields_filled",
          all(result[f] is not None for f in ("类目论证", "证据链", "边界处理", "一致性检查",
                                              "taxonomy_justification", "evidence_chain",
                                              "boundary_adjudications", "consistency_check",
                                              "baseline_comparison"))
          and result["unfilled_contract_fields"] == ["journal_submission_id"],
          str(result["unfilled_contract_fields"]))

    cls = load(out / "classification.json")
    items = {x["id"]: x for x in cls["items"]}

    # --- taxonomy justification & mutual exclusivity -------------------
    just = cls["taxonomy_justification"]
    me = just["mutual_exclusivity"]
    check("c_justification_basis_covers",
          {b["category_id"] for b in just["category_basis"]}
          == {"quantum-sensing", "ocean-observing", "clinical-therapy", "materials-chemistry"})
    check("c_shared_term_named",
          any(s["term"] == "sensor" and s["categories"] == ["ocean-observing", "quantum-sensing"]
              for s in me["shared_inclusion_terms"]), str(me["shared_inclusion_terms"]))
    check("c_subset_pair_named",
          any(p["broader_term"] == "sensor" and p["narrower_term"] == "quantum sensor"
              for p in me["term_subset_pairs"]), str(me["term_subset_pairs"]))
    check("c_empirical_overlap",
          any(set(e["pair"]) == {"ocean-observing", "quantum-sensing"} and e["items_passing_both"] >= 2
              for e in me["empirical_overlap"]), str(me["empirical_overlap"]))
    check("c_no_veto_contradictions", me["veto_contradictions"] == [])
    mat_basis = next(b for b in just["category_basis"] if b["category_id"] == "materials-chemistry")
    check("c_basis_member_counts", mat_basis["members"]["classified"] == 5, str(mat_basis["members"]))
    check("c_basis_term_stats",
          any(t["term"] == "catalyst" and t["members_matching"] >= 3 for t in mat_basis["inclusion_terms"]))

    # --- evidence chains ------------------------------------------------
    chain = items["strong"]["evidence_chain"]
    check("c_chain_primary_verdict",
          chain["primary_category"] == "quantum-sensing"
          and any(c["category_id"] == "quantum-sensing" and c["verdict"] == "primary"
                  for c in chain["categories"]))
    ocean_entry = next(c for c in chain["categories"] if c["category_id"] == "ocean-observing")
    check("c_chain_label_verdict_and_missed",
          ocean_entry["verdict"] == "label"
          and ocean_entry["criteria_missed"] == ["ocean buoy", "wave glider"],
          str(ocean_entry["criteria_missed"]))
    check("c_chain_score_decomposition",
          all(sum(c["score_by_field"].values()) == c["score"] for c in chain["categories"]))
    qs_hit = next(h for c in chain["categories"] if c["category_id"] == "quantum-sensing"
                  for h in c["criteria_hit"] if h["term"] == "quantum sensor")
    check("c_chain_hit_quotes",
          any("quantum sensor" in f["quote"].casefold() for f in qs_hit["fields"])
          and all(f["locator"] for f in qs_hit["fields"]))
    check("c_chain_decision_path",
          any(p.startswith("assign_threshold") for p in chain["decision_path"])
          and any(p.startswith("margin:") for p in chain["decision_path"])
          and any(p.startswith("confidence: high") for p in chain["decision_path"]),
          str(chain["decision_path"]))
    veto_chain = items["therapy_notes"]["evidence_chain"]
    clinical_entry = next(c for c in veto_chain["categories"] if c["category_id"] == "clinical-therapy")
    check("c_chain_veto_recorded",
          clinical_entry["verdict"] == "vetoed"
          and any(v["term"] == "animal model" and "animal model" in v["quote"].casefold()
                  for v in clinical_entry["vetoed_by"])
          and any(p.startswith("exclusion_veto:") for p in veto_chain["decision_path"]),
          str(clinical_entry["vetoed_by"]))

    # --- boundary adjudications -----------------------------------------
    bounds = {b["item_id"]: b for b in cls["boundary_adjudications"]}
    check("c_boundary_tie",
          "near_tie" in bounds["tie"]["boundary_kinds"]
          and "multi_label_overlap" in bounds["tie"]["boundary_kinds"]
          and any("margin 0" in f for f in bounds["tie"]["deciding_factors"]),
          str(bounds.get("tie")))
    check("c_boundary_provisional_specific_settling",
          "provisional_filing" in bounds["title_only"]["boundary_kinds"]
          and "quantum-sensing" in bounds["title_only"]["settling_evidence"]
          and "quantum sensor" in bounds["title_only"]["settling_evidence"],
          str(bounds.get("title_only")))
    check("c_boundary_veto",
          "veto_decided_outcome" in bounds["therapy_notes"]["boundary_kinds"]
          and any("animal model" in f for f in bounds["therapy_notes"]["deciding_factors"]))
    check("c_boundary_candidates_named",
          {c["category_id"] for c in bounds["tie"]["candidates"]} >= {"quantum-sensing", "ocean-observing"})

    # --- consistency self-verification ----------------------------------
    cons = cls["consistency"]
    check("c_consistency_clean", cons["problems"] == [], str(cons["problems"]))
    check("c_anchor_verification",
          cons["anchor_verification"]["checked"] > 0
          and cons["anchor_verification"]["mismatches"] == [])
    check("c_score_recomputation",
          cons["score_recomputation"]["checked"] == 14
          and cons["score_recomputation"]["mismatches"] == [])
    check("c_isolated_filing_flagged",
          any(x["item_id"] == "mat_c" for x in cons["isolated_filings"]),
          str(cons["isolated_filings"]))
    check("c_cohesion_reported",
          "materials-chemistry" in cons["category_cohesion"]
          and cons["category_cohesion"]["materials-chemistry"]["members"] == 5)

    # --- baseline diffs ---------------------------------------------------
    base = cls["summary"]["baseline_comparison"]
    diffs = {a["item_id"]: a for a in base["per_item_agreement"]}
    check("c_diff_missed_filing", diffs["abstract_only"]["diff_class"] == "baseline_missed_filing",
          str(diffs["abstract_only"]))
    check("c_diff_wrong_top_veto", diffs["therapy_notes"]["diff_class"] == "baseline_wrong_top"
          and "vetoed" in diffs["therapy_notes"]["diff_reason"], str(diffs["therapy_notes"]))
    check("c_diff_summary_balanced", sum(base["diff_summary"].values()) == 14)
    check("c_naive_vetoed_filing_counted",
          "therapy_notes" in base["naive_keyword_baseline"]["would_file_into_vetoed_item_ids"],
          str(base["naive_keyword_baseline"]))
    check("c_basename_collision_gain",
          base["dedup_and_naming_gain"]["basename_collision_groups"] >= 1
          and "report.txt" in base["dedup_and_naming_gain"]["basename_collisions"],
          str(base["dedup_and_naming_gain"]))

    # --- PDF metadata & text ---------------------------------------------
    qg = items["quantum_guide"]
    check("c_pdf_info_metadata",
          qg["metadata"]["title"] == "Quantum Sensor Field Guide"
          and qg["metadata"]["authors"] == ["Doe, Jane"] and qg["metadata"]["year"] == 2024
          and qg["metadata_sources"].get("title") == "pdf_info_dict",
          str(qg["metadata"]))
    check("c_pdf_hex_text_classified",
          qg["disposition"] == "classified"
          and qg["classification"]["primary_category"] == "quantum-sensing")
    xd = items["xmp_doc"]
    check("c_pdf_xmp_metadata",
          xd["metadata"]["title"] == "Ocean Buoy XMP Title"
          and xd["metadata"]["authors"] == ["Smith, John"]
          and xd["metadata"]["doi_normalized"] == "10.1000/xmp.1"
          and xd["metadata_sources"].get("title") == "pdf_xmp", str(xd["metadata"]))
    check("c_pdf_encrypted_honest",
          items["locked"]["extraction"] == "pdf-encrypted-no-text"
          and items["locked"]["disposition"] == "needs_human")

    # --- CJK search ---------------------------------------------------------
    searches = {s["question"]: s for s in load(out / "search_results.json")}
    zh_hit = searches["哪些文件讨论了催化治疗？"]
    check("c_search_cjk_hit", zh_hit["answer_status"] == "answered_from_library"
          and zh_hit["hits"][0]["item_id"] == "zh_therapy", str(zh_hit)[:300])
    check("c_search_cjk_no_hit_honest",
          searches["深海热泉微生物群落的分布"]["answer_status"] == "no_hit_in_library")
    check("c_search_english_still_works",
          searches["Which items discuss magnetometer readout?"]["hits"][0]["item_id"] == "strong")

    r = run(["verify", "--case", str(case_path), "--work-dir", str(work), "--output-dir", str(out)])
    check("c_verify_pass", r.returncode == 0 and "SELF_CHECK: PASS" in r.stdout, r.stdout[-600:])
    check("c_verify_new_checks",
          all(f"PASS {n}" in r.stdout for n in ("evidence_chains_present", "boundary_records_consistent",
                                                "taxonomy_justification_present",
                                                "baseline_diff_consistent", "self_verification_clean")),
          r.stdout[-800:])

    # Determinism.
    out2 = root / "out2"
    run(["build", "--case", str(case_path), "--work-dir", str(work), "--output-dir", str(out2)])
    check("c_deterministic_rebuild",
          all((out / f).read_bytes() == (out2 / f).read_bytes()
              for f in ("result.json", "classification.json", "manifest.json", "audit_report.md")))

    # Reviewer confirms the provisional filing; review anchor appears.
    review = load(work / "review.json")
    review["item_decisions"]["title_only"] = {
        "decision": "accept", "primary_category": "quantum-sensing", "labels": ["quantum-sensing"],
        "rationale": "title names the instrument class",
        "evidence_quote": "Magnetometer Calibration Notes"}
    (work / "review.json").write_text(json.dumps(review, ensure_ascii=False, indent=2), encoding="utf-8")
    r = run(["build", "--case", str(case_path), "--work-dir", str(work), "--output-dir", str(out)])
    check("c_review_build_exit0", r.returncode == 0, r.stderr[-300:])
    items2 = {x["id"]: x for x in load(out / "classification.json")["items"]}
    check("c_review_anchor_present",
          any(a["field"] == "review" and a["quote"] for a in items2["title_only"]["evidence_anchors"])
          and items2["title_only"]["classification"]["status"] == "decided")
    check("c_review_chain_path",
          any(p.startswith("review_override") for p in items2["title_only"]["evidence_chain"]["decision_path"]))
    r = run(["verify", "--case", str(case_path), "--work-dir", str(work), "--output-dir", str(out)])
    check("c_verify_after_review", r.returncode == 0, r.stdout[-400:])

    # Tamper: drop boundary records -> verify must FAIL.
    cls_t = load(out / "classification.json")
    del cls_t["boundary_adjudications"]
    (out / "classification.json").write_text(json.dumps(cls_t, ensure_ascii=False, indent=2), encoding="utf-8")
    r = run(["verify", "--case", str(case_path), "--work-dir", str(work), "--output-dir", str(out)])
    check("c_tamper_boundary_detected", r.returncode == 1 and "FAIL boundary_records_consistent" in r.stdout,
          r.stdout[-400:])


def case_d(root):
    """Derived taxonomy: justification reports derivation honestly."""
    case = {"case_id": "v4-case-d",
            "output_contract": ["case_id", "status", "taxonomy_justification",
                                "boundary_adjudications", "evidence_chains"],
            "questions": []}
    inp = root / "input"
    inp.mkdir(parents=True)
    files = {
        "ml_a.txt": doc("Neural Network Models for Image Recognition",
                        "We train a neural network for image recognition.", "neural network"),
        "ml_b.txt": doc("Neural Network Training at Scale",
                        "A neural network training study.", "neural network; training"),
        "econ_a.txt": doc("Monetary Policy and Inflation Dynamics",
                          "Monetary policy transmission shapes inflation dynamics.", "monetary policy; inflation"),
        "econ_b.txt": doc("Inflation Targeting under Monetary Policy Rules",
                          "Inflation targeting under monetary policy rules.", "inflation; monetary policy"),
    }
    for name, text in files.items():
        (inp / name).write_text(text, encoding="utf-8")
    case_path = root / "case.json"
    case_path.write_text(json.dumps(case, ensure_ascii=False, indent=2), encoding="utf-8")
    work, out = root / "work", root / "out"
    r = run(["init", "--case", str(case_path), "--input-dir", str(inp),
             "--work-dir", str(work), "--output-dir", str(out)])
    check("d_init_exit0", r.returncode == 0, r.stderr[-300:])
    result = load(out / "result.json")
    just = result["taxonomy_justification"]
    check("d_justification_derived", just["derived"] is True
          and all(b["derivation"] for b in just["category_basis"])
          and any("derived" in v for v in just["verdicts"]), str(just["verdicts"]))
    check("d_evidence_chains_fact", set(result["evidence_chains"].keys())
          == {"ml_a", "ml_b", "econ_a", "econ_b"})
    r = run(["verify", "--case", str(case_path), "--work-dir", str(work), "--output-dir", str(out)])
    check("d_verify_pass", r.returncode == 0 and "SELF_CHECK: PASS" in r.stdout, r.stdout[-400:])


def unit_tamper():
    """Consistency self-verification catches tampered scores/anchors."""
    spec = importlib.util.spec_from_file_location("classify_library", SCRIPT)
    cl = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(cl)

    def mk_item(iid, title, abstract):
        return {"id": iid, "filename": f"{iid}.txt", "path": f"{iid}.txt",
                "abs_path": f"/tmp/{iid}.txt", "title": title, "authors": ["Doe, Jane"],
                "year": 2024, "venue": None, "doi": None, "abstract": abstract,
                "keywords": [], "doc_type": None, "version_hint": None,
                "category_hint": None, "project": None, "aliases": [],
                "admin_note": None, "sha256": "0" * 64, "source": ".",
                "text_available": True, "body_text": abstract, "text_excerpt": abstract,
                "ext": ".txt", "is_sidecar": False, "size_bytes": 100,
                "mode_octal": "0o644", "writable": True, "readable": True,
                "extraction": "text:utf-8", "recovery_attempts": [],
                "metadata_sources": {}, "record_matched_by": None,
                "line_count": 3, "admin_notes": []}

    taxonomy = {"mode": "multi_label",
                "confidence": {"assign_min": 4, "high_min": 7, "high_margin": 3},
                "categories": [
                    {"id": "quantum-sensing", "label": "Quantum Sensing", "path": "01-QS",
                     "definition": "Quantum sensors.", "boundary_rule": "Assign on sensor evidence.",
                     "inclusion": ["quantum sensor", "magnetometer"], "exclusion": [],
                     "positive_examples": ["Quantum Sensor Arrays"],
                     "negative_examples": ["Ocean Buoy Networks"]},
                    {"id": "ocean-observing", "label": "Ocean Observing", "path": "02-OO",
                     "definition": "Ocean buoys.", "boundary_rule": "Assign on buoy evidence.",
                     "inclusion": ["ocean buoy"], "exclusion": [],
                     "positive_examples": ["Ocean Buoy Networks"],
                     "negative_examples": ["Quantum Sensor Arrays"]}],
                "synonyms": {}, "tags": {"max_tags": 8},
                "naming": {"template": "{first_author}-{year}-{title_slug}", "max_len": 120}}
    items = [mk_item("u1", "Quantum Sensor Study", "quantum sensor magnetometer readout")]
    records, clusters, _c, _m, _cf = cl.build_records(items, taxonomy, {})
    cons = cl.consistency_checks(records, taxonomy, clusters, items)
    check("u_clean_baseline", cons["problems"] == [], str(cons["problems"]))
    records["u1"]["classification"]["scores"][0]["score"] += 5
    cons2 = cl.consistency_checks(records, taxonomy, clusters, items)
    check("u_score_tamper_detected",
          any(p.startswith("score_recomputation_mismatch") for p in cons2["problems"]),
          str(cons2["problems"]))
    records["u1"]["classification"]["scores"][0]["score"] -= 5
    records["u1"]["evidence_anchors"].append(
        {"category_id": "quantum-sensing", "term": "nonexistentterm",
         "field": "title", "quote": "x", "locator": "u1.txt#title"})
    cons3 = cl.consistency_checks(records, taxonomy, clusters, items)
    check("u_anchor_tamper_detected",
          any(p.startswith("anchor_field_mismatch") for p in cons3["problems"]),
          str(cons3["problems"]))


def frontmatter_sane():
    text = (PKG / "SKILL.md").read_text(encoding="utf-8")
    m = re.match(r"^---\n(.*?)\n---\n", text, re.S)
    ok = bool(m) and re.search(r"^name:\s*\S+", m.group(1), re.M) is not None
    desc = re.search(r"^description:\s*(.*)$", m.group(1), re.M) if m else None
    ok = ok and desc is not None and len(desc.group(1)) > 50 and ": " not in desc.group(1)
    try:
        import yaml  # noqa
        yaml.safe_load(m.group(1))
    except ImportError:
        pass
    except Exception as e:  # pragma: no cover
        ok = False
        print(f"yaml parse error: {e}")
    check("frontmatter_sane", ok)


def main():
    tmp = Path(tempfile.mkdtemp(prefix="acv4-"))
    case_c(tmp / "c")
    case_d(tmp / "d")
    unit_tamper()
    frontmatter_sane()

    # Platform layout: skill copied under weekly-skill, run from /.
    skill_dir = tmp / "skills" / "weekly-skill"
    shutil.copytree(PKG, skill_dir, ignore=shutil.ignore_patterns("__pycache__", "output", "edge-output"))
    sim_script = skill_dir / "classify_library.py"
    sim_work, sim_out = tmp / "app" / "work", tmp / "app" / "output"
    case_path = tmp / "c" / "case.json"
    inp = tmp / "c" / "input"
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
