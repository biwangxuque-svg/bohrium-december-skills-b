#!/usr/bin/env python3
"""Paper-to-slides builder/validator (stdlib only).

Modes:
  inspect  TEMPLATE.pptx                 -> template inventory JSON
  validate SPEC.json FACTS.json          -> validation report JSON (exit 1 on errors)
  build    SPEC.json FACTS.json OUTDIR [--template TEMPLATE.pptx]
           -> editable .pptx (template-injected when --template given,
              otherwise a minimal 16:9 deck), outline.md, speaker_notes.md,
              evidence_map.json/.csv, per-slide SVG previews, build_report.json.
              If LibreOffice (soffice) is on PATH, also renders PDF + PNG
              previews and records the result; otherwise records that
              rendering was not performed.

Spec schema (see templates/slide-spec.template.json):
  {deck_title, audience, talk_minutes, slide_budget,
   slides: [{id, role, assertion_title, bullets[], figure_ref (optional),
             table_ref (optional), evidence: [{anchor, kind, note}],
             speaker_notes, anticipated_qa: [{q, a, anchor}], minutes}]}
Facts schema (see templates/paper-facts.template.json):
  {paper_title, contribution, quantities: [{id,label,value,unit,anchor}],
   figures: [{id, caption, anchor}], tables: [...], claims: [{id,text,anchor}]}
"""
import argparse, csv, hashlib, io, json, os, re, shutil, subprocess, sys, zipfile
import xml.etree.ElementTree as ET

NS = {
    "p": "http://schemas.openxmlformats.org/presentationml/2006/main",
    "a": "http://schemas.openxmlformats.org/drawingml/2006/main",
    "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
    "rel": "http://schemas.openxmlformats.org/package/2006/relationships",
    "ct": "http://schemas.openxmlformats.org/package/2006/content-types",
}
for k, v in NS.items():
    ET.register_namespace("" if k in ("rel", "ct") else k, v)

GENERIC_TITLES = {"results", "result", "methods", "method", "introduction",
                  "conclusion", "conclusions", "discussion", "background",
                  "overview", "summary", "实验结果", "研究方法", "引言", "结论",
                  "讨论", "背景", "总结", "概述", "方法", "结果"}
NUM_RE = re.compile(r"(?<![A-Za-z0-9_.\-§])(\d+(?:,\d{3})*(?:\.\d+)?(?:\s?±\s?\d+(?:\.\d+)?)?\s?(?:%|mg/L|g/L|μg/mL|ug/mL|eV|min-1|°C|K|h|min|s|mm|cm|m|nm|μm|um|kg|g|mg|mol/L|M|pH)?)")

# ---------------------------------------------------------------- validation
def load_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)

def norm_num(tok):
    tok = tok.replace(",", "").strip()
    m = re.match(r"(-?\d+(?:\.\d+)?)(?:\s?±\s?(\d+(?:\.\d+)?))?\s?(.*)", tok)
    if not m:
        return None
    val = float(m.group(1))
    err = float(m.group(2)) if m.group(2) else None
    unit = (m.group(3) or "").strip()
    return (val, err, unit)

def numbers_in(text):
    out = []
    for m in NUM_RE.finditer(text or ""):
        n = norm_num(m.group(0))
        if n and (abs(n[0]) >= 0 or True):
            # skip bare integers that are clearly slide/figure numbering
            ctx = text[max(0, m.start()-6):m.start()].lower()
            if any(w in ctx for w in ("fig", "figure", "table", "slide", "图", "表", "第")) and n[2] == "":
                continue
            out.append((m.group(0).strip(), n))
    return out

def validate(spec, facts, cfg=None):
    cfg = cfg or {}
    max_bullets = cfg.get("max_bullets", 6)
    max_bullet_chars = cfg.get("max_bullet_chars", 110)
    max_title_chars = cfg.get("max_title_chars", 120)
    errors, warnings = [], []
    def err(code, slide, msg): errors.append({"code": code, "slide": slide, "message": msg})
    def warn(code, slide, msg): warnings.append({"code": code, "slide": slide, "message": msg})

    slides = spec.get("slides", [])
    budget = spec.get("slide_budget")
    if budget and len(slides) > budget:
        err("slide_budget_exceeded", None, f"{len(slides)} slides > budget {budget}")
    total_min = sum(s.get("minutes", 0) for s in slides)
    talk = spec.get("talk_minutes")
    if talk and total_min > talk * 1.15:
        warn("time_overrun", None, f"allocated {total_min} min vs talk {talk} min (>15% over)")

    fact_nums = []
    for q in facts.get("quantities", []):
        fact_nums.append((q.get("id"), norm_num(str(q.get("value", "")) + (" " + q["unit"] if q.get("unit") else "")), q))
    fig_ids = {f["id"] for f in facts.get("figures", [])}
    tab_ids = {t["id"] for t in facts.get("tables", [])}
    anchors = set()
    for coll in ("quantities", "figures", "tables", "claims"):
        for it in facts.get(coll, []):
            if it.get("anchor"):
                anchors.add(it["anchor"])
            if it.get("id"):
                anchors.add(it["id"])

    seen_titles = {}
    for i, s in enumerate(slides, 1):
        sid = s.get("id", f"S{i}")
        title = (s.get("assertion_title") or "").strip()
        if not title:
            err("missing_assertion_title", sid, "slide has no assertion title")
        else:
            if title.lower().rstrip(".:：") in GENERIC_TITLES:
                err("generic_title", sid, f"title '{title}' is a section label, not an assertion")
            if len(title) > max_title_chars:
                warn("title_too_long", sid, f"title {len(title)} chars > {max_title_chars}; risk of overflow")
            if title in seen_titles:
                warn("duplicate_title", sid, f"same title as {seen_titles[title]}")
            seen_titles[title] = sid
        bullets = s.get("bullets", [])
        if s.get("role") not in ("title", "section", "closing") and not bullets:
            warn("no_bullets", sid, "content slide has no bullets")
        if len(bullets) > max_bullets:
            err("too_many_bullets", sid, f"{len(bullets)} bullets > {max_bullets}")
        for b in bullets:
            if len(b) > max_bullet_chars:
                warn("bullet_too_long", sid, f"bullet {len(b)} chars > {max_bullet_chars}: '{b[:40]}…'")
            if b.count("。") + b.count(". ") > 2:
                warn("bullet_is_paragraph", sid, f"bullet looks like a paragraph: '{b[:40]}…'")
        ev = s.get("evidence", [])
        if s.get("role") not in ("title", "section", "closing") and not ev:
            err("missing_evidence", sid, "content slide has no evidence anchor")
        for e in ev:
            a = e.get("anchor", "")
            if a and a not in anchors:
                err("unresolved_anchor", sid, f"evidence anchor '{a}' not in paper facts")
        for refkey, ids in (("figure_ref", fig_ids), ("table_ref", tab_ids)):
            ref = s.get(refkey)
            if ref and ref not in ids:
                err("unresolved_ref", sid, f"{refkey} '{ref}' not in paper facts")
        # number fidelity over title + bullets + qa answers
        texts = [title] + bullets + [qa.get("a", "") for qa in s.get("anticipated_qa", [])]
        for t in texts:
            for raw, n in numbers_in(t):
                if n is None:
                    continue
                val, errv, unit = n
                if unit == "" and float(val).is_integer() and 1900 <= val <= 2100:
                    continue  # year
                matched = False
                for qid, fn, q in fact_nums:
                    if fn is None:
                        continue
                    if abs(fn[0] - val) < 1e-9 and (not unit or not fn[2] or unit == fn[2]):
                        matched = True
                        break
                if not matched:
                    err("number_not_in_paper", sid,
                        f"number '{raw}' on slide does not match any paper quantity")
        notes = (s.get("speaker_notes") or "").strip()
        if s.get("role") not in ("title",) and not notes:
            warn("missing_speaker_notes", sid, "no speaker notes")
        if notes and bullets:
            joined = " ".join(bullets)
            overlap = len(set(notes.split()) & set(joined.split()))
            denom = max(1, len(set(notes.split())))
            if overlap / denom > 0.7:
                warn("notes_repeat_slide", sid, "speaker notes mostly repeat slide bullets")
    return {"errors": errors, "warnings": warnings,
            "slides": len(slides), "allocated_minutes": total_min,
            "ok": not errors}

# ---------------------------------------------------------------- template inspect
def inspect_template(path):
    z = zipfile.ZipFile(path)
    names = z.namelist()
    pres = ET.fromstring(z.read("ppt/presentation.xml"))
    size = pres.find(".//p:sldSz", NS)
    info = {"file": os.path.basename(path),
            "slide_size_emu": [int(size.get("cx")), int(size.get("cy"))] if size is not None else None,
            "existing_slides": len([n for n in names if re.match(r"ppt/slides/slide\d+\.xml$", n)]),
            "layouts": [], "theme_fonts": [], "theme_colors": {}}
    for n in sorted(x for x in names if re.match(r"ppt/slideLayouts/slideLayout\d+\.xml$", x)):
        root = ET.fromstring(z.read(n))
        cname = root.find(".//p:cSld", NS)
        phs = []
        for sp in root.findall(".//p:sp", NS):
            ph = sp.find(".//p:ph", NS)
            if ph is not None:
                phs.append({"type": ph.get("type", "body"), "idx": ph.get("idx", "0")})
        info["layouts"].append({"part": n, "name": cname.get("name") if cname is not None else "",
                                "placeholders": phs})
    for n in names:
        if re.match(r"ppt/theme/theme\d+\.xml$", n):
            root = ET.fromstring(z.read(n))
            for tag in ("latin", "ea"):
                el = root.find(f".//a:fontScheme/a:majorFont/a:{tag}", NS)
                if el is not None and el.get("typeface"):
                    info["theme_fonts"].append(el.get("typeface"))
            scheme = root.find(".//a:clrScheme", NS)
            if scheme is not None:
                for child in scheme:
                    srgb = child.find(".//a:srgbClr", NS)
                    if srgb is not None:
                        info["theme_colors"][child.tag.split("}")[-1]] = srgb.get("val")
    return info

# ---------------------------------------------------------------- pptx writing
def xesc(s):
    return (s or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")

def slide_xml(title, bullets, footer, use_placeholders):
    body_paras = []
    for b in bullets:
        body_paras.append(
            f'<a:p><a:pPr lvl="0"><a:buChar char="•"/></a:pPr><a:r><a:rPr lang="en-US"/><a:t>{xesc(b)}</a:t></a:r></a:p>')
    body = "".join(body_paras) or '<a:p><a:endParaRPr lang="en-US"/></a:p>'
    if use_placeholders:
        shapes = f'''
    <p:sp><p:nvSpPr><p:cNvPr id="2" name="Title"/><p:cNvSpPr><a:spLocks noGrp="1"/></p:cNvSpPr><p:nvPr><p:ph type="title"/></p:nvPr></p:nvSpPr>
      <p:txBody><a:bodyPr/><a:lstStyle/><a:p><a:r><a:rPr lang="en-US"/><a:t>{xesc(title)}</a:t></a:r></a:p></p:txBody></p:sp>
    <p:sp><p:nvSpPr><p:cNvPr id="3" name="Content"/><p:cNvSpPr><a:spLocks noGrp="1"/></p:cNvSpPr><p:nvPr><p:ph type="body" idx="1"/></p:nvPr></p:nvSpPr>
      <p:txBody><a:bodyPr/><a:lstStyle/>{body}</p:txBody></p:sp>'''
    else:
        shapes = f'''
    <p:sp><p:nvSpPr><p:cNvPr id="2" name="Title"/><p:cNvSpPr/><p:nvPr/></p:nvSpPr>
      <p:spPr><a:xfrm><a:off x="457200" y="274320"/><a:ext cx="11277600" cy="914400"/></a:xfrm><a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr>
      <p:txBody><a:bodyPr wrap="square"><a:normAutofit/></a:bodyPr><a:lstStyle/><a:p><a:r><a:rPr lang="en-US" sz="2800" b="1"/><a:t>{xesc(title)}</a:t></a:r></a:p></p:txBody></p:sp>
    <p:sp><p:nvSpPr><p:cNvPr id="3" name="Body"/><p:cNvSpPr/><p:nvPr/></p:nvSpPr>
      <p:spPr><a:xfrm><a:off x="457200" y="1463040"/><a:ext cx="11277600" cy="4572000"/></a:xfrm><a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr>
      <p:txBody><a:bodyPr wrap="square"><a:normAutofit/></a:bodyPr><a:lstStyle/>{body}</p:txBody></p:sp>'''
    footer_xml = ""
    if footer:
        footer_xml = f'''
    <p:sp><p:nvSpPr><p:cNvPr id="4" name="Footer"/><p:cNvSpPr/><p:nvPr/></p:nvSpPr>
      <p:spPr><a:xfrm><a:off x="457200" y="6309360"/><a:ext cx="11277600" cy="274320"/></a:xfrm><a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr>
      <p:txBody><a:bodyPr wrap="square"><a:normAutofit/></a:bodyPr><a:lstStyle/><a:p><a:r><a:rPr lang="en-US" sz="900"/><a:t>{xesc(footer)}</a:t></a:r></a:p></p:txBody></p:sp>'''
    return f'''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<p:sld xmlns:a="{NS['a']}" xmlns:r="{NS['r']}" xmlns:p="{NS['p']}">
  <p:cSld><p:spTree>
    <p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr>
    <p:grpSpPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="0" cy="0"/><a:chOff x="0" y="0"/><a:chExt cx="0" cy="0"/></a:xfrm></p:grpSpPr>
    {shapes}{footer_xml}
  </p:spTree></p:cSld>
  <p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr>
</p:sld>'''

def notes_xml(text, slide_rid):
    paras = "".join(
        f'<a:p><a:r><a:rPr lang="en-US"/><a:t>{xesc(line)}</a:t></a:r></a:p>'
        for line in (text or "").split("\n"))
    return f'''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<p:notes xmlns:a="{NS['a']}" xmlns:r="{NS['r']}" xmlns:p="{NS['p']}">
  <p:cSld><p:spTree>
    <p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr>
    <p:grpSpPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="0" cy="0"/><a:chOff x="0" y="0"/><a:chExt cx="0" cy="0"/></a:xfrm></p:grpSpPr>
    <p:sp><p:nvSpPr><p:cNvPr id="2" name="Notes"/><p:cNvSpPr><a:spLocks noGrp="1"/></p:cNvSpPr><p:nvPr><p:ph type="body" idx="1"/></p:nvPr></p:nvSpPr>
      <p:txBody><a:bodyPr/><a:lstStyle/>{paras}</p:txBody></p:sp>
  </p:spTree></p:cSld>
</p:notes>'''

MIN_THEME = f'''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<a:theme xmlns:a="{NS['a']}" name="Minimal">
  <a:themeElements>
    <a:clrScheme name="Minimal">
      <a:dk1><a:sysClr val="windowText" lastClr="000000"/></a:dk1>
      <a:lt1><a:sysClr val="window" lastClr="FFFFFF"/></a:lt1>
      <a:dk2><a:srgbClr val="44546A"/></a:dk2><a:lt2><a:srgbClr val="E7E6E6"/></a:lt2>
      <a:accent1><a:srgbClr val="4472C4"/></a:accent1><a:accent2><a:srgbClr val="ED7D31"/></a:accent2>
      <a:accent3><a:srgbClr val="A5A5A5"/></a:accent3><a:accent4><a:srgbClr val="FFC000"/></a:accent4>
      <a:accent5><a:srgbClr val="5B9BD5"/></a:accent5><a:accent6><a:srgbClr val="70AD47"/></a:accent6>
      <a:hlink><a:srgbClr val="0563C1"/></a:hlink><a:folHlink><a:srgbClr val="954F72"/></a:folHlink>
    </a:clrScheme>
    <a:fontScheme name="Minimal">
      <a:majorFont><a:latin typeface="Calibri"/><a:ea typeface=""/><a:cs typeface=""/></a:majorFont>
      <a:minorFont><a:latin typeface="Calibri"/><a:ea typeface=""/><a:cs typeface=""/></a:minorFont>
    </a:fontScheme>
    <a:fmtScheme name="Minimal">
      <a:fillStyleLst><a:solidFill><a:schemeClr val="phClr"/></a:solidFill><a:gradFill rotWithShape="1"><a:gsLst><a:gs pos="0"><a:schemeClr val="phClr"><a:lumMod val="110000"/></a:schemeClr></a:gs><a:gs pos="100000"><a:schemeClr val="phClr"><a:lumMod val="90000"/></a:schemeClr></a:gs></a:gsLst><a:lin ang="5400000" scaled="0"/></a:gradFill><a:gradFill rotWithShape="1"><a:gsLst><a:gs pos="0"><a:schemeClr val="phClr"><a:lumMod val="102000"/></a:schemeClr></a:gs><a:gs pos="100000"><a:schemeClr val="phClr"><a:lumMod val="80000"/></a:schemeClr></a:gs></a:gsLst><a:lin ang="5400000" scaled="0"/></a:gradFill></a:fillStyleLst>
      <a:lnStyleLst><a:ln w="9525"><a:solidFill><a:schemeClr val="phClr"/></a:solidFill></a:ln><a:ln w="25400"><a:solidFill><a:schemeClr val="phClr"/></a:solidFill></a:ln><a:ln w="38100"><a:solidFill><a:schemeClr val="phClr"/></a:solidFill></a:ln></a:lnStyleLst>
      <a:effectStyleLst><a:effectStyle><a:effectLst/></a:effectStyle><a:effectStyle><a:effectLst/></a:effectStyle><a:effectStyle><a:effectLst/></a:effectStyle></a:effectStyleLst>
      <a:bgFillStyleLst><a:solidFill><a:schemeClr val="phClr"/></a:solidFill><a:solidFill><a:schemeClr val="phClr"><a:tint val="95000"/></a:schemeClr></a:solidFill><a:gradFill rotWithShape="1"><a:gsLst><a:gs pos="0"><a:schemeClr val="phClr"><a:tint val="93000"/></a:schemeClr></a:gs><a:gs pos="100000"><a:schemeClr val="phClr"><a:tint val="100000"/></a:schemeClr></a:gs></a:gsLst><a:lin ang="5400000" scaled="0"/></a:gradFill></a:bgFillStyleLst>
    </a:fmtScheme>
  </a:themeElements>
</a:theme>'''

MIN_MASTER = f'''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<p:sldMaster xmlns:a="{NS['a']}" xmlns:r="{NS['r']}" xmlns:p="{NS['p']}">
  <p:cSld><p:bg><p:bgPr><a:solidFill><a:schemeClr val="bg1"/></a:solidFill><a:effectLst/></p:bgPr></p:bg>
    <p:spTree>
      <p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr>
      <p:grpSpPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="0" cy="0"/><a:chOff x="0" y="0"/><a:chExt cx="0" cy="0"/></a:xfrm></p:grpSpPr>
      <p:sp><p:nvSpPr><p:cNvPr id="2" name="Title"/><p:cNvSpPr><a:spLocks noGrp="1"/></p:cNvSpPr><p:nvPr><p:ph type="title"/></p:nvPr></p:nvSpPr>
        <p:spPr><a:xfrm><a:off x="457200" y="274320"/><a:ext cx="11277600" cy="914400"/></a:xfrm><a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr>
        <p:txBody><a:bodyPr/><a:lstStyle/><a:p><a:r><a:rPr lang="en-US"/><a:t>Title</a:t></a:r></a:p></p:txBody></p:sp>
      <p:sp><p:nvSpPr><p:cNvPr id="3" name="Body"/><p:cNvSpPr><a:spLocks noGrp="1"/></p:cNvSpPr><p:nvPr><p:ph type="body" idx="1"/></p:nvPr></p:nvSpPr>
        <p:spPr><a:xfrm><a:off x="457200" y="1463040"/><a:ext cx="11277600" cy="4572000"/></a:xfrm><a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr>
        <p:txBody><a:bodyPr/><a:lstStyle/><a:p><a:r><a:rPr lang="en-US"/><a:t>Body</a:t></a:r></a:p></p:txBody></p:sp>
    </p:spTree></p:cSld>
  <p:clrMap bg1="lt1" tx1="dk1" bg2="lt2" tx2="dk2" accent1="accent1" accent2="accent2" accent3="accent3" accent4="accent4" accent5="accent5" accent6="accent6" hlink="hlink" folHlink="folHlink"/>
  <p:sldLayoutIdLst><p:sldLayoutId id="2147483649" r:id="rId1"/></p:sldLayoutIdLst>
  <p:txStyles>
    <p:titleStyle><a:lvl1pPr><a:defRPr sz="2800" b="1"><a:solidFill><a:schemeClr val="tx1"/></a:solidFill><a:latin typeface="+mj-lt"/></a:defRPr></a:lvl1pPr></p:titleStyle>
    <p:bodyStyle><a:lvl1pPr><a:defRPr sz="1800"><a:solidFill><a:schemeClr val="tx1"/></a:solidFill><a:latin typeface="+mn-lt"/></a:defRPr></a:lvl1pPr></p:bodyStyle>
    <p:otherStyle><a:lvl1pPr><a:defRPr sz="1200"><a:solidFill><a:schemeClr val="tx1"/></a:solidFill><a:latin typeface="+mn-lt"/></a:defRPr></a:lvl1pPr></p:otherStyle>
  </p:txStyles>
</p:sldMaster>'''

MIN_LAYOUT = f'''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<p:sldLayout xmlns:a="{NS['a']}" xmlns:r="{NS['r']}" xmlns:p="{NS['p']}" type="obj">
  <p:cSld name="Title and Content"><p:spTree>
    <p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr>
    <p:grpSpPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="0" cy="0"/><a:chOff x="0" y="0"/><a:chExt cx="0" cy="0"/></a:xfrm></p:grpSpPr>
    <p:sp><p:nvSpPr><p:cNvPr id="2" name="Title"/><p:cNvSpPr><a:spLocks noGrp="1"/></p:cNvSpPr><p:nvPr><p:ph type="title"/></p:nvPr></p:nvSpPr>
      <p:spPr><a:xfrm><a:off x="457200" y="274320"/><a:ext cx="11277600" cy="914400"/></a:xfrm><a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr>
      <p:txBody><a:bodyPr/><a:lstStyle/><a:p><a:r><a:rPr lang="en-US"/><a:t>Title</a:t></a:r></a:p></p:txBody></p:sp>
    <p:sp><p:nvSpPr><p:cNvPr id="3" name="Body"/><p:cNvSpPr><a:spLocks noGrp="1"/></p:cNvSpPr><p:nvPr><p:ph type="body" idx="1"/></p:nvPr></p:nvSpPr>
      <p:spPr><a:xfrm><a:off x="457200" y="1463040"/><a:ext cx="11277600" cy="4572000"/></a:xfrm><a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr>
      <p:txBody><a:bodyPr/><a:lstStyle/><a:p><a:r><a:rPr lang="en-US"/><a:t>Body</a:t></a:r></a:p></p:txBody></p:sp>
  </p:spTree></p:cSld>
  <p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr>
</p:sldLayout>'''

MIN_NOTES_MASTER = f'''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<p:notesMaster xmlns:a="{NS['a']}" xmlns:r="{NS['r']}" xmlns:p="{NS['p']}">
  <p:cSld><p:spTree>
    <p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr>
    <p:grpSpPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="0" cy="0"/><a:chOff x="0" y="0"/><a:chExt cx="0" cy="0"/></a:xfrm></p:grpSpPr>
    <p:sp><p:nvSpPr><p:cNvPr id="2" name="Notes"/><p:cNvSpPr><a:spLocks noGrp="1"/></p:cNvSpPr><p:nvPr><p:ph type="body" idx="1"/></p:nvPr></p:nvSpPr>
      <p:spPr><a:xfrm><a:off x="457200" y="457200"/><a:ext cx="6858000" cy="4572000"/></a:xfrm><a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr>
      <p:txBody><a:bodyPr/><a:lstStyle/><a:p><a:r><a:rPr lang="en-US"/><a:t>Notes</a:t></a:r></a:p></p:txBody></p:sp>
  </p:spTree></p:cSld>
  <p:clrMap bg1="lt1" tx1="dk1" bg2="lt2" tx2="dk2" accent1="accent1" accent2="accent2" accent3="accent3" accent4="accent4" accent5="accent5" accent6="accent6" hlink="hlink" folHlink="folHlink"/>
  <p:txStyles><p:bodyStyle><a:lvl1pPr><a:defRPr sz="1200"><a:latin typeface="+mn-lt"/></a:defRPr></a:lvl1pPr></p:bodyStyle></p:txStyles>
</p:notesMaster>'''

def rels_xml(rels):
    items = "".join(f'<Relationship Id="{i}" Type="{t}" Target="{g}"/>' for i, t, g in rels)
    return f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<Relationships xmlns="{NS["rel"]}">{items}</Relationships>'

RT = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/"
def build_minimal_pptx(spec, out_path):
    slides = spec["slides"]
    n = len(slides)
    ct_over = []
    pres_rels = [("rId1", RT + "slideMaster", "slideMasters/slideMaster1.xml"),
                 ("rId2", RT + "theme", "theme/theme1.xml"),
                 ("rId3", RT + "notesMaster", "notesMasters/notesMaster1.xml")]
    sld_ids = []
    for i in range(n):
        pres_rels.append((f"rId{10+i}", RT + "slide", f"slides/slide{i+1}.xml"))
        sld_ids.append(f'<p:sldId id="{256+i}" r:id="rId{10+i}"/>')
        ct_over.append(f'<Override PartName="/ppt/slides/slide{i+1}.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.slide+xml"/>')
        ct_over.append(f'<Override PartName="/ppt/notesSlides/notesSlide{i+1}.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.notesSlide+xml"/>')
    pres = f'''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<p:presentation xmlns:a="{NS['a']}" xmlns:r="{NS['r']}" xmlns:p="{NS['p']}">
  <p:sldMasterIdLst><p:sldMasterId id="2147483648" r:id="rId1"/></p:sldMasterIdLst>
  <p:notesMasterIdLst><p:notesMasterId r:id="rId3"/></p:notesMasterIdLst>
  <p:sldIdLst>{''.join(sld_ids)}</p:sldIdLst>
  <p:sldSz cx="12192000" cy="6858000"/><p:notesSz cx="6858000" cy="9144000"/>
</p:presentation>'''
    ct = f'''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Types xmlns="{NS['ct']}">
  <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
  <Default Extension="xml" ContentType="application/xml"/>
  <Override PartName="/ppt/presentation.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.presentation.main+xml"/>
  <Override PartName="/ppt/slideMasters/slideMaster1.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.slideMaster+xml"/>
  <Override PartName="/ppt/slideLayouts/slideLayout1.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.slideLayout+xml"/>
  <Override PartName="/ppt/theme/theme1.xml" ContentType="application/vnd.openxmlformats-officedocument.theme+xml"/>
  <Override PartName="/ppt/notesMasters/notesMaster1.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.notesMaster+xml"/>
  {''.join(ct_over)}
</Types>'''
    footer_base = spec.get("footer", "")
    with zipfile.ZipFile(out_path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", ct)
        z.writestr("_rels/.rels", rels_xml([("rId1", RT + "officeDocument", "ppt/presentation.xml")]))
        z.writestr("ppt/presentation.xml", pres)
        z.writestr("ppt/_rels/presentation.xml.rels", rels_xml(pres_rels))
        z.writestr("ppt/slideMasters/slideMaster1.xml", MIN_MASTER)
        z.writestr("ppt/slideMasters/_rels/slideMaster1.xml.rels", rels_xml([
            ("rId1", RT + "slideLayout", "../slideLayouts/slideLayout1.xml"),
            ("rId2", RT + "theme", "../theme/theme1.xml")]))
        z.writestr("ppt/slideLayouts/slideLayout1.xml", MIN_LAYOUT)
        z.writestr("ppt/slideLayouts/_rels/slideLayout1.xml.rels", rels_xml([
            ("rId1", RT + "slideMaster", "../slideMasters/slideMaster1.xml")]))
        z.writestr("ppt/theme/theme1.xml", MIN_THEME)
        z.writestr("ppt/notesMasters/notesMaster1.xml", MIN_NOTES_MASTER)
        z.writestr("ppt/notesMasters/_rels/notesMaster1.xml.rels", rels_xml([
            ("rId1", RT + "theme", "../theme/theme1.xml")]))
        for i, s in enumerate(slides, 1):
            footer = f"{footer_base}  |  {i}/{n}" if footer_base else f"{i}/{n}"
            z.writestr(f"ppt/slides/slide{i}.xml",
                       slide_xml(s.get("assertion_title", ""), s.get("bullets", []), footer, False))
            z.writestr(f"ppt/slides/_rels/slide{i}.xml.rels", rels_xml([
                ("rId1", RT + "slideLayout", "../slideLayouts/slideLayout1.xml"),
                ("rId2", RT + "notesSlide", f"../notesSlides/notesSlide{i}.xml")]))
            z.writestr(f"ppt/notesSlides/notesSlide{i}.xml", notes_xml(notes_text(s), "rId1"))
            z.writestr(f"ppt/notesSlides/_rels/notesSlide{i}.xml.rels", rels_xml([
                ("rId1", RT + "slide", f"../slides/slide{i}.xml"),
                ("rId2", RT + "notesMaster", "../notesMasters/notesMaster1.xml")]))
    return {"mode": "minimal", "slides": n}

def notes_text(s):
    parts = []
    if s.get("speaker_notes"):
        parts.append(s["speaker_notes"])
    ev = s.get("evidence", [])
    if ev:
        parts.append("Evidence: " + "; ".join(
            f"{e.get('anchor','')}" + (f" ({e['note']})" if e.get("note") else "") for e in ev))
    for qa in s.get("anticipated_qa", []):
        parts.append(f"Q: {qa.get('q','')}\nA: {qa.get('a','')}" +
                     (f" [{qa['anchor']}]" if qa.get("anchor") else ""))
    return "\n\n".join(parts)

def build_from_template(spec, template_path, out_path):
    """Inject new slides into a copy of the template, preserving master/theme.
    Existing template slides are removed; notes master added if absent."""
    src = zipfile.ZipFile(template_path)
    names = src.namelist()
    info = inspect_template(template_path)
    # choose layout with title + body placeholders, else first layout
    layout_part = None
    for lay in info["layouts"]:
        types = {p["type"] for p in lay["placeholders"]}
        if "title" in types and ("body" in types or "obj" in types or "content" in types):
            layout_part = lay["part"]; break
    if not layout_part:
        layout_part = info["layouts"][0]["part"]
    layout_rel = "../slideLayouts/" + os.path.basename(layout_part)

    pres = ET.fromstring(src.read("ppt/presentation.xml"))
    pres_rels_root = ET.fromstring(src.read("ppt/_rels/presentation.xml.rels"))
    # drop existing slide rels and sldIdLst entries
    old_slide_parts = set()
    for rel in list(pres_rels_root):
        if rel.get("Type", "").endswith("/slide"):
            old_slide_parts.add("ppt/" + rel.get("Target").lstrip("/").replace("ppt/", "", 1)
                                if rel.get("Target").startswith("/") else "ppt/" + rel.get("Target"))
            pres_rels_root.remove(rel)
    sld_lst = pres.find("p:sldIdLst", NS)
    if sld_lst is None:
        sld_lst = ET.SubElement(pres, f"{{{NS['p']}}}sldIdLst")
    for child in list(sld_lst):
        sld_lst.remove(child)
    used_rids = {rel.get("Id") for rel in pres_rels_root}
    def next_rid():
        i = 1
        while f"rId{i}" in used_rids:
            i += 1
        used_rids.add(f"rId{i}")
        return f"rId{i}"
    # notes master
    has_notes_master = any(re.match(r"ppt/notesMasters/notesMaster\d+\.xml$", x) for x in names)
    notes_master_part = None
    if has_notes_master:
        notes_master_part = sorted(x for x in names if re.match(r"ppt/notesMasters/notesMaster\d+\.xml$", x))[0]
    else:
        notes_master_part = "ppt/notesMasters/notesMaster1.xml"
        rid = next_rid()
        ET.SubElement(pres_rels_root, f"{{{NS['rel']}}}Relationship",
                      {"Id": rid, "Type": RT + "notesMaster", "Target": "notesMasters/notesMaster1.xml"})
        nm_lst = ET.SubElement(pres, f"{{{NS['p']}}}notesMasterIdLst")
        ET.SubElement(nm_lst, f"{{{NS['p']}}}notesMasterId", {f"{{{NS['r']}}}id": rid})
    slides = spec["slides"]
    n = len(slides)
    footer_base = spec.get("footer", "")
    new_parts = {}
    for i, s in enumerate(slides, 1):
        rid = next_rid()
        ET.SubElement(pres_rels_root, f"{{{NS['rel']}}}Relationship",
                      {"Id": rid, "Type": RT + "slide", "Target": f"slides/slide{i}.xml"})
        ET.SubElement(sld_lst, f"{{{NS['p']}}}sldId",
                      {"id": str(255 + i), f"{{{NS['r']}}}id": rid})
        footer = f"{footer_base}  |  {i}/{n}" if footer_base else f"{i}/{n}"
        new_parts[f"ppt/slides/slide{i}.xml"] = slide_xml(
            s.get("assertion_title", ""), s.get("bullets", []), footer, True)
        new_parts[f"ppt/slides/_rels/slide{i}.xml.rels"] = rels_xml([
            ("rId1", RT + "slideLayout", layout_rel),
            ("rId2", RT + "notesSlide", f"../notesSlides/notesSlide{i}.xml")])
        new_parts[f"ppt/notesSlides/notesSlide{i}.xml"] = notes_xml(notes_text(s), "rId1")
        new_parts[f"ppt/notesSlides/_rels/notesSlide{i}.xml.rels"] = rels_xml([
            ("rId1", RT + "slide", f"../slides/slide{i}.xml"),
            ("rId2", RT + "notesMaster", "../" + notes_master_part.replace("ppt/", "", 1))])
    # content types
    ct_root = ET.fromstring(src.read("[Content_Types].xml"))
    for ov in list(ct_root):
        pn = ov.get("PartName", "")
        if re.match(r"/ppt/(slides/slide|notesSlides/notesSlide)\d+\.xml$", pn):
            ct_root.remove(ov)
    for i in range(1, n + 1):
        ET.SubElement(ct_root, f"{{{NS['ct']}}}Override",
                      {"PartName": f"/ppt/slides/slide{i}.xml",
                       "ContentType": "application/vnd.openxmlformats-officedocument.presentationml.slide+xml"})
        ET.SubElement(ct_root, f"{{{NS['ct']}}}Override",
                      {"PartName": f"/ppt/notesSlides/notesSlide{i}.xml",
                       "ContentType": "application/vnd.openxmlformats-officedocument.presentationml.notesSlide+xml"})
    if not has_notes_master:
        ET.SubElement(ct_root, f"{{{NS['ct']}}}Override",
                      {"PartName": "/ppt/notesMasters/notesMaster1.xml",
                       "ContentType": "application/vnd.openxmlformats-officedocument.presentationml.notesMaster+xml"})
        new_parts["ppt/notesMasters/notesMaster1.xml"] = MIN_NOTES_MASTER
        new_parts["ppt/notesMasters/_rels/notesMaster1.xml.rels"] = rels_xml([
            ("rId1", RT + "theme", "../theme/theme1.xml")])
    skip = set(old_slide_parts)
    skip |= {x for x in names if re.match(r"ppt/(slides/_rels/slide|notesSlides/notesSlide|notesSlides/_rels/notesSlide)\d+\.xml(\.rels)?$", x)}
    skip |= {"ppt/presentation.xml", "ppt/_rels/presentation.xml.rels", "[Content_Types].xml"}
    with zipfile.ZipFile(out_path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", ET.tostring(ct_root, xml_declaration=True, encoding="UTF-8"))
        z.writestr("ppt/presentation.xml", ET.tostring(pres, xml_declaration=True, encoding="UTF-8"))
        z.writestr("ppt/_rels/presentation.xml.rels", ET.tostring(pres_rels_root, xml_declaration=True, encoding="UTF-8"))
        for name in names:
            if name in skip or name in new_parts:
                continue
            z.writestr(name, src.read(name))
        for name, data in new_parts.items():
            z.writestr(name, data)
    return {"mode": "template", "template": os.path.basename(template_path),
            "layout_used": layout_part, "slides": n,
            "template_info": info}

# ---------------------------------------------------------------- previews
def svg_preview(s, idx, total):
    title = xesc(s.get("assertion_title", ""))
    lines = []
    y = 120
    for b in s.get("bullets", []):
        lines.append(f'<text x="70" y="{y}" font-size="17" fill="#222">• {xesc(b[:95])}</text>')
        y += 30
    ev = "; ".join(e.get("anchor", "") for e in s.get("evidence", []))
    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="960" height="540" viewBox="0 0 960 540">
<rect width="960" height="540" fill="#ffffff"/>
<text x="40" y="60" font-size="24" font-weight="bold" fill="#111">{title[:80]}</text>
{''.join(lines)}
<text x="40" y="505" font-size="12" fill="#666">Evidence: {xesc(ev)}</text>
<text x="880" y="505" font-size="12" fill="#666">{idx}/{total}</text>
</svg>'''

def try_render(pptx_path, outdir):
    soffice = shutil.which("soffice") or shutil.which("libreoffice")
    if not soffice:
        return {"rendered": False, "reason": "LibreOffice (soffice) not on PATH; SVG previews provided instead"}
    try:
        r = subprocess.run([soffice, "--headless", "--convert-to", "pdf", "--outdir", outdir, pptx_path],
                           capture_output=True, text=True, timeout=300)
        pdf = os.path.join(outdir, os.path.splitext(os.path.basename(pptx_path))[0] + ".pdf")
        if r.returncode != 0 or not os.path.exists(pdf):
            return {"rendered": False, "reason": f"soffice failed: {r.stderr.strip()[:300]}"}
        pngs = []
        pdftoppm = shutil.which("pdftoppm")
        if pdftoppm:
            prefix = os.path.join(outdir, "slide")
            subprocess.run([pdftoppm, "-png", "-r", "80", pdf, prefix],
                           capture_output=True, text=True, timeout=300)
            pngs = sorted(f for f in os.listdir(outdir) if f.startswith("slide") and f.endswith(".png"))
        return {"rendered": True, "pdf": os.path.basename(pdf), "png_previews": pngs,
                "engine": "LibreOffice headless"}
    except Exception as e:
        return {"rendered": False, "reason": f"render error: {e}"}

# ---------------------------------------------------------------- build outputs
def build(spec, facts, outdir, template=None):
    os.makedirs(outdir, exist_ok=True)
    report = validate(spec, facts)
    pptx_path = os.path.join(outdir, "deck.pptx")
    if template:
        build_info = build_from_template(spec, template, pptx_path)
    else:
        build_info = build_minimal_pptx(spec, pptx_path)
    # outline
    ol = [f"# {spec.get('deck_title','Deck')} — outline",
          f"Audience: {spec.get('audience','')} · Talk: {spec.get('talk_minutes','')} min · Slides: {len(spec['slides'])}",
          f"Paper contribution: {facts.get('contribution','')}", ""]
    for i, s in enumerate(spec["slides"], 1):
        ol.append(f"## {i}. {s.get('assertion_title','')}  ({s.get('minutes','?')} min, role: {s.get('role','')})")
        for b in s.get("bullets", []):
            ol.append(f"- {b}")
        if s.get("figure_ref"):
            ol.append(f"- Figure: {s['figure_ref']}")
        if s.get("table_ref"):
            ol.append(f"- Table: {s['table_ref']}")
        ol.append("")
    with open(os.path.join(outdir, "outline.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(ol))
    # speaker notes doc
    sn = [f"# Speaker notes — {spec.get('deck_title','Deck')}", ""]
    for i, s in enumerate(spec["slides"], 1):
        sn.append(f"## Slide {i}: {s.get('assertion_title','')}")
        sn.append(s.get("speaker_notes", ""))
        for qa in s.get("anticipated_qa", []):
            sn.append(f"- **Q:** {qa.get('q','')}\n  **A:** {qa.get('a','')}" +
                      (f" [{qa['anchor']}]" if qa.get("anchor") else ""))
        sn.append("")
    with open(os.path.join(outdir, "speaker_notes.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(sn))
    # evidence map
    emap = []
    for i, s in enumerate(spec["slides"], 1):
        for e in s.get("evidence", []):
            emap.append({"slide": i, "slide_id": s.get("id", f"S{i}"),
                         "assertion": s.get("assertion_title", ""),
                         "anchor": e.get("anchor", ""), "kind": e.get("kind", ""),
                         "note": e.get("note", "")})
        if s.get("figure_ref"):
            emap.append({"slide": i, "slide_id": s.get("id", f"S{i}"),
                         "assertion": s.get("assertion_title", ""),
                         "anchor": s["figure_ref"], "kind": "figure", "note": "figure shown"})
        if s.get("table_ref"):
            emap.append({"slide": i, "slide_id": s.get("id", f"S{i}"),
                         "assertion": s.get("assertion_title", ""),
                         "anchor": s["table_ref"], "kind": "table", "note": "table shown"})
    with open(os.path.join(outdir, "evidence_map.json"), "w", encoding="utf-8") as f:
        json.dump(emap, f, ensure_ascii=False, indent=2)
    with open(os.path.join(outdir, "evidence_map.csv"), "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["slide", "slide_id", "assertion", "anchor", "kind", "note"])
        w.writeheader(); w.writerows(emap)
    # previews
    prev_dir = os.path.join(outdir, "previews")
    os.makedirs(prev_dir, exist_ok=True)
    for i, s in enumerate(spec["slides"], 1):
        with open(os.path.join(prev_dir, f"slide-{i:02d}.svg"), "w", encoding="utf-8") as f:
            f.write(svg_preview(s, i, len(spec["slides"])))
    render = try_render(pptx_path, prev_dir)
    build_report = {"validation": report, "build": build_info, "render": render,
                    "pptx": "deck.pptx",
                    "pptx_sha256": hashlib.sha256(open(pptx_path, "rb").read()).hexdigest(),
                    "outputs": ["deck.pptx", "outline.md", "speaker_notes.md",
                                "evidence_map.json", "evidence_map.csv", "previews/"]}
    with open(os.path.join(outdir, "build_report.json"), "w", encoding="utf-8") as f:
        json.dump(build_report, f, ensure_ascii=False, indent=2)
    return build_report

def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="mode", required=True)
    p = sub.add_parser("inspect"); p.add_argument("template")
    p = sub.add_parser("validate"); p.add_argument("spec"); p.add_argument("facts")
    p = sub.add_parser("build"); p.add_argument("spec"); p.add_argument("facts")
    p.add_argument("outdir"); p.add_argument("--template", default=None)
    args = ap.parse_args()
    try:
        if args.mode == "inspect":
            print(json.dumps(inspect_template(args.template), ensure_ascii=False, indent=2))
            return 0
        spec, facts = load_json(args.spec), load_json(args.facts)
        if args.mode == "validate":
            rep = validate(spec, facts)
            print(json.dumps(rep, ensure_ascii=False, indent=2))
            return 0 if rep["ok"] else 1
        rep = build(spec, facts, args.outdir, args.template)
        print(json.dumps({"ok": rep["validation"]["ok"],
                          "errors": len(rep["validation"]["errors"]),
                          "warnings": len(rep["validation"]["warnings"]),
                          "render": rep["render"], "build": rep["build"]["mode"]},
                         ensure_ascii=False, indent=2))
        return 0 if rep["validation"]["ok"] else 1
    except (OSError, json.JSONDecodeError, KeyError, zipfile.BadZipFile, ET.ParseError) as e:
        print(f"bad input: {e}", file=sys.stderr)
        return 2

if __name__ == "__main__":
    sys.exit(main())
