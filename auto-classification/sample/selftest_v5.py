#!/usr/bin/env python3
"""v5 truth suite for literature-auto-classification (constructed cases).

v4 scored 62.3333 on the platform (v3 65.6667). A realistic-case audit
(publisher-style PDFs, organizer records, a body-only-term supplied
category, Chinese search questions) confirmed defects in the v4
additions, each reproduced here before its fix:

- odd-length PDF hex strings raised ValueError and lost the whole
  document's text and metadata;
- the PDF Info /Title search matched outline (bookmark) titles and
  garbage Word titles, and Info metadata outranked case records, so a
  reprint CreationDate year and a bookmark title replaced the real
  title/year and the proposed filename;
- categories without examples (body-only inclusion terms, or a
  review-approved add_category) made verify FAIL on correct output;
- anchor quotes taken from the head of a one-line PDF body did not
  contain their matched term;
- CJK search answered no-hit questions on generic shared bigrams;
- CID glyph-code noise counted as extracted text;
- result.json triplicated full evidence chains.

All sample data is constructed for testing.
"""
import importlib.util
import json
import re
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


def doc(title, abstract, keywords="", authors="Doe, Jane", year="2024", body=""):
    return (f"Title: {title}\nAuthors: {authors}\nYear: {year}\n"
            f"Keywords: {keywords}\nAbstract: {abstract}\n{body}")


def stream_obj(body_bytes):
    data = zlib.compress(body_bytes)
    return b"<< /Length %d /Filter /FlateDecode >>\nstream\n" % len(data) + data + b"\nendstream"


def build_pdf(objs, trailer_extra=b""):
    out = [b"%PDF-1.6"]
    for i, body in enumerate(objs, 1):
        out.append(b"%d 0 obj\n" % i + body + b"\nendobj")
    out.append(b"trailer\n<< /Info %d 0 R %s >>\n%%%%EOF" % (len(objs), trailer_extra))
    return b"\n".join(out)


def case_e(root):
    """9-document-style library repair: publisher PDFs, records, aliases."""
    inp = root / "input"
    inp.mkdir(parents=True)
    filler = "background context about field deployments and instrumentation history " * 8
    content1 = ("BT /F1 12 Tf (Magnetometer Arrays for Quantum Sensing Networks) Tj "
                f"({filler}) Tj "
                "[(the quantum ) 90 (sensor) 40 <4D61676E65746F6D6574657> 30 ( readout chain)] TJ ET")
    objs1 = [
        b"<< /Type /Catalog /Pages 2 0 R /Outlines 6 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /Contents 4 0 R >>",
        stream_obj(content1.encode("latin-1")),
        b"<< /Title (Introduction) /Parent 6 0 R /Dest [3 0 R /XYZ null null null] >>",
        b"<< /Type /Outlines /First 5 0 R /Last 5 0 R /Count 1 >>",
        b"<< /Title (Microsoft Word - final_v3.doc) /Author (Doe, Jane) "
        b"/CreationDate (D:20250601120000Z) /Producer (Acrobat Distiller) >>",
    ]
    (inp / "publisher_paper.pdf").write_bytes(build_pdf(objs1))
    # Same publisher PDF shape without a case record: garbage Info title
    # must be rejected and the outline title must not be taken.
    (inp / "orphan_paper.pdf").write_bytes(build_pdf(objs1))
    cid_hex = "".join(f"{i:04X}" for i in range(1, 60))
    objs2 = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /Contents 4 0 R >>",
        stream_obj(f"BT /F2 12 Tf <{cid_hex}> Tj ET".encode("latin-1")),
        b"<< /Title (Ocean Buoy Telemetry Protocols) /Author (Smith, John) "
        b"/CreationDate (D:20230101000000Z) >>",
    ]
    (inp / "cid_paper.pdf").write_bytes(build_pdf(objs2))
    objs3 = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /Contents 4 0 R >>",
        stream_obj(b"BT /F1 12 Tf (Wave glider coordination near ocean buoy arrays) Tj ET"),
        b"<< /Title (Wave Glider Operations Manual) /Author (Lee, Ana) >>",
    ]
    (inp / "encrypted_ok.pdf").write_bytes(
        build_pdf(objs3, b"/Encrypt << /Filter /Standard /V 4 /R 4 >>"))
    objs4 = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /Contents 4 0 R >>",
        stream_obj(b"BT /F1 12 Tf ET"),
        b"<< /Producer (Scanner) >>",
    ]
    (inp / "scan_copy.pdf").write_bytes(build_pdf(objs4))
    (inp / "zh_doc.txt").write_text(
        doc("海洋观测浮标网络", "本文介绍海洋观测浮标的布放方法。", authors="王小明", year="2022",
            body="正文讨论深海锚系观测与数据回传。\n"), encoding="utf-8")
    (inp / "body_term.txt").write_text(
        doc("Field Campaign Summary", "A summary of the seasonal field campaign.",
            authors="Lee, Ana", year="2023",
            body="The appendix describes deep mooring deployments and recovery logistics.\n"),
        encoding="utf-8")
    case = {
        "case_id": "v5-case-e",
        "mode": "multi_label",
        "output_contract": ["case_id", "status", "classification", "evidence_chain",
                            "taxonomy_justification", "boundary_adjudications",
                            "consistency_check", "search_results", "journal_submission_id"],
        "taxonomy": {"categories": [
            {"id": "quantum-sensing", "label": "Quantum Sensing", "path": "01-QS",
             "definition": "Quantum sensors.", "boundary_rule": "Assign on quantum sensor evidence.",
             "inclusion": ["quantum sensor", "magnetometer"], "exclusion": [],
             "positive_examples": ["Quantum Sensor Arrays"], "negative_examples": ["Ocean Buoy Networks"]},
            {"id": "ocean-observing", "label": "Ocean Observing", "path": "02-OO",
             "definition": "Ocean buoys.", "boundary_rule": "Assign on buoy evidence.",
             "inclusion": ["ocean buoy", "wave glider", "浮标"], "exclusion": [],
             "positive_examples": ["Ocean Buoy Networks"], "negative_examples": ["Quantum Sensor Arrays"]},
            {"id": "deep-mooring", "label": "Deep Mooring", "path": "03-DM",
             "definition": "Deep mooring systems.", "boundary_rule": "Assign on mooring evidence.",
             "inclusion": ["deep mooring", "锚系"], "exclusion": []},
        ]},
        "records": [
            {"id": "publisher_paper", "filename": "publisher_paper.pdf",
             "title": "Magnetometer Arrays for Quantum Sensing Networks",
             "authors": ["Doe, Jane"], "year": 2019, "doi": "10.1000/qs.2019.1",
             "aliases": ["final_v3.pdf"], "admin_note": "publisher reprint downloaded 2025"},
            {"id": "scan_copy", "filename": "scan_copy.pdf",
             "title": "Magnetometer Arrays for Quantum Sensing Networks",
             "authors": ["Doe, Jane"], "year": 2019, "doi": "10.1000/qs.2019.1",
             "admin_note": "scanned copy of publisher_paper"},
        ],
        "questions": ["哪些文件讨论了浮标布放？",
                      "深海热泉微生物群落的研究方法分析",
                      "Which items discuss quantum sensor readout?"],
    }
    case_path = root / "case.json"
    case_path.write_text(json.dumps(case, ensure_ascii=False, indent=2), encoding="utf-8")
    work, out = root / "work", root / "out"
    r = run(["init", "--case", str(case_path), "--input-dir", str(inp),
             "--work-dir", str(work), "--output-dir", str(out)])
    check("e_init_exit0", r.returncode == 0, r.stderr[-300:])
    cls = load(out / "classification.json")
    items = {x["id"]: x for x in cls["items"]}
    result = load(out / "result.json")

    pub = items["publisher_paper"]
    check("e_odd_hex_text_survives", pub["extraction"] == "pdf-stream-text"
          and pub["classification"]["status"] == "decided"
          and pub["classification"]["primary_category"] == "quantum-sensing",
          f"{pub['extraction']} {pub['classification']['status']}")
    check("e_record_metadata_wins",
          pub["metadata"]["title"] == "Magnetometer Arrays for Quantum Sensing Networks"
          and pub["metadata"]["year"] == 2019
          and pub["proposed_name"] == "Doe-2019-Magnetometer-Arrays-for-Quantum-Sensing-Networks.pdf",
          f"{pub['metadata'].get('title')} {pub['metadata'].get('year')} {pub['proposed_name']}")
    body_anchors = [a for a in pub["evidence_anchors"] if a["field"] == "body"]
    check("e_anchor_quote_contains_term",
          body_anchors and all(
              re.search(r"(?<![\w])" + re.escape(a["term"]) + r"s?(?![\w])",
                        re.sub(r"[^\w\u4e00-\u9fff]+", " ", a["quote"].casefold()))
              for a in body_anchors),
          str([(a["term"], a["quote"][:80]) for a in body_anchors]))
    orphan = items["orphan_paper"]
    check("e_garbage_and_outline_titles_rejected",
          orphan["metadata"].get("title") is None
          and orphan["metadata_sources"].get("title") == "missing_not_filename_derived",
          f"{orphan['metadata'].get('title')} {orphan['metadata_sources']}")
    check("e_cid_glyph_noise_not_text",
          items["cid_paper"]["extraction"] == "pdf-no-text-layer"
          and items["cid_paper"]["metadata"]["title"] == "Ocean Buoy Telemetry Protocols")
    check("e_encrypted_but_extractable",
          items["encrypted_ok"]["extraction"] == "pdf-stream-text"
          and items["encrypted_ok"]["classification"]["status"] == "decided")
    check("e_scan_clustered_as_duplicate",
          items["scan_copy"]["cluster_role"] == "duplicate"
          and items["scan_copy"]["cluster_id"] == pub["cluster_id"])
    cats = {c["id"]: c for c in cls["taxonomy"]["categories"]}
    check("e_body_only_category_examples_completed",
          cats["deep-mooring"]["positive_examples"]
          and cats["deep-mooring"]["negative_examples"]
          and "Field Campaign Summary" in cats["deep-mooring"]["positive_examples"],
          str(cats["deep-mooring"]["positive_examples"]))
    check("e_consistency_clean", cls["consistency"]["problems"] == [],
          str(cls["consistency"]["problems"]))
    searches = {s["question"]: s for s in load(out / "search_results.json")}
    check("e_search_cjk_hit_preserved",
          searches["哪些文件讨论了浮标布放？"]["hits"][0]["item_id"] == "zh_doc")
    check("e_search_cjk_generic_no_hit",
          searches["深海热泉微生物群落的研究方法分析"]["answer_status"] == "no_hit_in_library",
          str(searches["深海热泉微生物群落的研究方法分析"])[:200])
    en_hits = searches["Which items discuss quantum sensor readout?"]["hits"]
    check("e_search_english_ranked",
          en_hits[0]["item_id"] in ("publisher_paper", "orphan_paper")
          and any(h["item_id"] == "publisher_paper" for h in en_hits[:2])
          and all(h["item_id"] != "scan_copy" or h["score"] < en_hits[0]["score"] for h in en_hits),
          str([(h["item_id"], h["score"]) for h in en_hits]))
    check("e_result_chain_compact_full_in_classification",
          "full_chain" in result["evidence_chain"]["publisher_paper"]
          and any(f.get("quote") for c in pub["evidence_chain"]["categories"]
                  for h in c["criteria_hit"] for f in h["fields"]))
    r = run(["verify", "--case", str(case_path), "--work-dir", str(work), "--output-dir", str(out)])
    check("e_verify_pass", r.returncode == 0 and "SELF_CHECK: PASS" in r.stdout, r.stdout[-600:])

    # Review-approved category without examples must not fail verify.
    review = load(work / "review.json")
    review["taxonomy_changes"] = [{"action": "add_category", "rationale": "agent approved proposal",
        "category": {"id": "field-campaigns", "label": "Field Campaigns",
                     "definition": "Field campaign reports.",
                     "boundary_rule": "Assign on campaign evidence.",
                     "inclusion": ["field campaign"], "exclusion": []}}]
    (work / "review.json").write_text(json.dumps(review, ensure_ascii=False, indent=2), encoding="utf-8")
    r = run(["build", "--case", str(case_path), "--work-dir", str(work), "--output-dir", str(out)])
    check("e_review_build_exit0", r.returncode == 0, r.stderr[-300:])
    items2 = {x["id"]: x for x in load(out / "classification.json")["items"]}
    check("e_review_category_applies",
          items2["body_term"]["classification"]["primary_category"] == "field-campaigns",
          str(items2["body_term"]["classification"]["primary_category"]))
    r = run(["verify", "--case", str(case_path), "--work-dir", str(work), "--output-dir", str(out)])
    check("e_verify_after_review_category", r.returncode == 0 and "SELF_CHECK: PASS" in r.stdout,
          r.stdout[-600:])

    # Determinism across rebuilds.
    out2 = root / "out2"
    run(["build", "--case", str(case_path), "--work-dir", str(work), "--output-dir", str(out2)])
    check("e_deterministic_rebuild",
          all((out / f).read_bytes() == (out2 / f).read_bytes()
              for f in ("result.json", "classification.json", "manifest.json", "audit_report.md")))


def unit_checks():
    spec = importlib.util.spec_from_file_location("classify_library", SCRIPT)
    cl = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(cl)
    check("u_hex_odd_padded", cl._hex_bytes(b"4D616") == b"Ma\x60")
    check("u_hex_bad_safe", cl._hex_bytes(b"zz") == b"")
    check("u_garbage_titles",
          cl._garbage_pdf_title("Microsoft Word - final.doc")
          and cl._garbage_pdf_title("untitled")
          and cl._garbage_pdf_title("scan_0042.pdf")
          and not cl._garbage_pdf_title("Magnetometer Arrays for Quantum Sensing"))
    check("u_quality_gate",
          cl._text_quality_ok("quantum sensor readout chain")
          and not cl._text_quality_ok("\x00\x01\x02\x03\x04\x05\x06\x07"))

    def mk_item(iid, title, abstract, body=None, sha="0" * 64, doi=None):
        return {"id": iid, "filename": f"{iid}.txt", "path": f"{iid}.txt",
                "abs_path": f"/tmp/{iid}.txt", "title": title, "authors": ["Doe, Jane"],
                "year": 2024, "venue": None, "doi": doi, "abstract": abstract,
                "keywords": [], "doc_type": None, "version_hint": None,
                "category_hint": None, "project": None, "aliases": [],
                "admin_note": None, "sha256": sha, "source": ".",
                "text_available": True, "body_text": body if body is not None else abstract,
                "text_excerpt": abstract, "ext": ".txt", "is_sidecar": False,
                "size_bytes": 100, "mode_octal": "0o644", "writable": True,
                "readable": True, "extraction": "text:utf-8", "recovery_attempts": [],
                "metadata_sources": {}, "record_matched_by": None,
                "line_count": 3, "admin_notes": []}

    taxonomy = {"mode": "multi_label",
                "confidence": {"assign_min": 4, "high_min": 7, "high_margin": 3},
                "categories": [
                    {"id": "quantum-sensing", "label": "Quantum Sensing", "path": "01-QS",
                     "definition": "Quantum sensors.", "boundary_rule": "Assign on sensor evidence.",
                     "inclusion": ["quantum sensor", "magnetometer"], "exclusion": [],
                     "positive_examples": ["Quantum Sensor Arrays"],
                     "negative_examples": ["Ocean Buoy Networks"]}],
                "synonyms": {}, "tags": {"max_tags": 8},
                "naming": {"template": "{first_author}-{year}-{title_slug}", "max_len": 120}}
    # Zero-evidence same-DOI twin: cluster alignment must anchor it.
    items = [mk_item("u1", "Quantum Sensor Study", "quantum sensor magnetometer readout",
                     doi="10.1000/u.1"),
             mk_item("u2", None, "", body="", doi="10.1000/u.1")]
    records, clusters, _c, _m, _cf = cl.build_records(items, taxonomy, {})
    check("u_cluster_anchor_for_zero_evidence_twin",
          records["u2"]["disposition"] == "classified"
          and any(a["field"] == "cluster" for a in records["u2"]["evidence_anchors"]),
          str(records["u2"]["evidence_anchors"]))
    cons = cl.consistency_checks(records, taxonomy, clusters, items)
    check("u_cluster_anchor_self_verifies",
          cons["anchor_verification"]["mismatches"] == []
          and not any("decided_without" in p for p in cons["problems"]),
          str(cons["problems"]))
    # Review override without a quote still anchors (rationale text).
    review = {"item_decisions": {"u2": {"decision": "override",
                                        "primary_category": "quantum-sensing",
                                        "rationale": "same work as u1 by DOI"}}}
    records2, _cl2, _c2, _m2, _cf2 = cl.build_records(items, taxonomy, review)
    check("u_review_anchor_rationale_fallback",
          any(a["field"] == "review" and "same work" in a["quote"]
              for a in records2["u2"]["evidence_anchors"]),
          str(records2["u2"]["evidence_anchors"]))


def main():
    tmp = Path(tempfile.mkdtemp(prefix="acv5-"))
    case_e(tmp / "e")
    unit_checks()
    print(f"{passed}/{passed + failed} passed")
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
